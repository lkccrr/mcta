"""CIF 归档工具（GEWUM common/cif_archive.py）。

每个化学式目录打成 ``structures.zip``（保留空间群子目录与 CIF/CSV），
ZIP 校验通过后删除原文件；支持 ``unpack`` 解包、``migrate`` 迁移到 structures.db，
以及 ZIP/DB 感知的文件查找（复用 mcta.seek._db.entries）。
旧版 tar.gz 打包保留为 ``--tar`` 选项。
"""
from __future__ import annotations

import os
import sys
import zipfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ARCHIVE_NAME = "structures.zip"
DB_NAME = "structures.db"
TOP_LEVEL_SKIP = {"final_cifs", ".energy_temp"}


def _is_formula_dir(dirpath: str | Path) -> bool:
    p = Path(dirpath)
    if p.name in TOP_LEVEL_SKIP or p.name.startswith("0_"):
        return False
    return p.is_dir()


def pack_directory(formula_dir: str | Path) -> int:
    """把一个化学式目录打成 structures.zip，校验后删除原文件与空子目录。"""
    fd = Path(formula_dir)
    zip_path = fd / ARCHIVE_NAME
    files_to_pack = []
    for root, dirs, files in os.walk(fd):
        dirs[:] = [d for d in dirs if not d.startswith("0_")]
        for fname in files:
            if fname == ARCHIVE_NAME:
                continue
            full = Path(root) / fname
            rel = full.relative_to(fd)
            if full.parent == fd and fname.startswith("0_"):
                continue
            files_to_pack.append((full, rel.as_posix()))
    if not files_to_pack:
        return 0
    with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as zf:
        for full, rel in files_to_pack:
            zf.write(full, rel)
    try:
        with zipfile.ZipFile(zip_path, "r") as zf:
            if zf.testzip() is not None:
                raise zipfile.BadZipFile("CRC check failed")
    except zipfile.BadZipFile:
        print(f"ERROR: ZIP 校验失败，保留原文件：{zip_path}", file=sys.stderr)
        zip_path.unlink(missing_ok=True)
        return 0

    def _rm(p: Path):
        try:
            p.unlink()
        except OSError:
            pass

    with ThreadPoolExecutor(max_workers=32) as ex:
        list(ex.map(_rm, [full for full, _ in files_to_pack]))
    for root, dirs, files in os.walk(fd, topdown=False):
        if Path(root) == fd:
            continue
        try:
            if not os.listdir(root):
                os.rmdir(root)
        except OSError:
            pass
    print(f"  packed {len(files_to_pack)} files → {zip_path}")
    return len(files_to_pack)


def unpack_directory(formula_dir: str | Path) -> int:
    """解包 structures.zip 后删除 zip。"""
    fd = Path(formula_dir)
    zip_path = fd / ARCHIVE_NAME
    if not zip_path.is_file():
        return 0
    with zipfile.ZipFile(zip_path, "r") as zf:
        data = {name: zf.read(name) for name in zf.namelist()}
    for name in data:
        (fd / name).parent.mkdir(parents=True, exist_ok=True)

    def _write(name):
        with open(fd / name, "wb") as f:
            f.write(data[name])

    with ThreadPoolExecutor(max_workers=32) as ex:
        list(ex.map(_write, data.keys()))
    zip_path.unlink()
    print(f"  unpacked {len(data)} files ← {zip_path}")
    return len(data)


def migrate_zip_to_db(formula_dir: str | Path, remove_zip: bool = False) -> int:
    """把 structures.zip 中的 CIF 迁移到 structures.db（GEWUM migrate_zip_to_db）。"""
    from mcta.seek._db.db import CifDatabase
    fd = Path(formula_dir)
    zip_path = fd / ARCHIVE_NAME
    if not zip_path.is_file():
        return 0
    count = 0
    with zipfile.ZipFile(zip_path, "r") as zf:
        with CifDatabase(str(fd)) as db:
            db.init_db()
            for name in zf.namelist():
                if not name.lower().endswith(".cif"):
                    continue
                content = zf.read(name).decode("utf-8", errors="replace")
                parts = Path(name).parts
                try:
                    sg = int(parts[0]) if parts and parts[0].isdigit() else 1
                except ValueError:
                    sg = 1
                db.insert(sg, Path(name).name, content, stage="initial")
                count += 1
    if remove_zip:
        zip_path.unlink()
    print(f"  migrated {count} CIFs from {zip_path} → {DB_NAME}")
    return count


def _tar_pack(cif_dir: str, out: str | None) -> int:
    import tarfile
    src = Path(cif_dir)
    if not src.is_dir():
        print(f"ERROR: {cif_dir} 不是目录", file=sys.stderr)
        return 1
    out = out or f"{src.name}.tar.gz"
    files = list(src.rglob("*.cif")) + list(src.rglob("*.vasp"))
    if not files:
        print(f"ERROR: {cif_dir} 中无 CIF/VASP 文件", file=sys.stderr)
        return 1
    with tarfile.open(out, "w:gz") as tar:
        for f in files:
            tar.add(f, arcname=f.relative_to(src.parent))
    size = Path(out).stat().st_size / 1024
    print(f"✅ archive (tar.gz): {len(files)} files → {out} ({size:.1f} KB)")
    return 0


def cmd_archive(cif_dir: str = ".", action: str = "pack", *,
                out: str | None = None, tar: bool = False,
                remove_zip: bool = False, recursive: bool = False) -> int:
    """GEWUM CIF Archive：pack / unpack / migrate，或 --tar 旧版 tar.gz。"""
    if tar:
        return _tar_pack(cif_dir, out)
    action = action.lower()
    if action not in ("pack", "unpack", "migrate"):
        print(f"ERROR: 未知归档动作 {action!r}（可选 pack / unpack / migrate）",
              file=sys.stderr)
        return 1
    base = Path(cif_dir)
    if not base.is_dir():
        print(f"ERROR: {cif_dir} 不是目录", file=sys.stderr)
        return 1
    targets = ([base] if recursive else
               ([base] if (base / ARCHIVE_NAME).is_file() or (base / DB_NAME).is_file()
                else sorted(d for d in base.iterdir() if _is_formula_dir(d))))
    if not targets:
        targets = [base]
    total = 0
    for t in targets:
        if action == "pack":
            total += pack_directory(t)
        elif action == "unpack":
            total += unpack_directory(t)
        else:
            total += migrate_zip_to_db(t, remove_zip=remove_zip)
    print(f"✅ archive {action}: {total} 个文件，{len(targets)} 个目录")
    return 0

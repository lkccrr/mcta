"""CIF 打包归档"""
from __future__ import annotations
import sys
from pathlib import Path


def cmd_archive(cif_dir: str, out: str = None) -> int:
    """打包 CIF 目录为 tar.gz"""
    import tarfile
    src = Path(cif_dir)
    if not src.is_dir():
        print(f"ERROR: {cif_dir} 不是目录", file=sys.stderr)
        return 1
    if out is None:
        out = f"{src.name}.tar.gz"
    files = list(src.rglob("*.cif")) + list(src.rglob("*.vasp"))
    if not files:
        print(f"ERROR: {cif_dir} 中无 CIF/VASP 文件", file=sys.stderr)
        return 1
    with tarfile.open(out, "w:gz") as tar:
        for f in files:
            tar.add(f, arcname=f.relative_to(src.parent))
    size = Path(out).stat().st_size / 1024
    print(f"✅ archive: {len(files)} files → {out} ({size:.1f} KB)")
    return 0

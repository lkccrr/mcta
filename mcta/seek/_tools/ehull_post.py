"""GEWUM ``Ehull_post.py``: filter hull results and materialize selected CIFs.

Supports three sources for ``Relaxed_CIF_Path``:
  1. plain filesystem path (legacy disk layout)
  2. ``db://<sg>/<cif_name>`` URI (stage-2 zero-disk layout)
  3. archived path inside ``structures.db`` / ``structures.zip`` (legacy layout)
"""
from __future__ import annotations

import csv
import os
import shutil
import sqlite3
import sys
import zipfile
from pathlib import Path


def _unique_path(path: Path) -> Path:
    if not path.exists():
        return path
    stem, ext = path.stem, path.suffix
    i = 1
    while True:
        cand = path.with_name(f"{stem}_{i}{ext}")
        if not cand.exists():
            return cand
        i += 1


def _collect_db_dirs(base_dir: str | Path) -> list[Path]:
    base = Path(base_dir).resolve()
    found: set[Path] = set()
    if (base / "structures.db").is_file():
        found.add(base)
    try:
        for p in base.rglob("structures.db"):
            found.add(p.parent)
    except OSError:
        pass
    for p in list(found):
        for sub in (p.parent, p):
            if sub.is_dir():
                found.add(sub)
    return sorted(found)


def _read_db_uri(sg_number: int, cif_name: str, db_dirs: list[Path]) -> str | None:
    for d in db_dirs:
        db_path = (d / "structures.db") if d.name != "structures.db" else d
        if not db_path.is_file():
            continue
        try:
            conn = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
            conn.row_factory = sqlite3.Row
            try:
                row = conn.execute(
                    "SELECT cif_content FROM structures WHERE sg_number = ? AND cif_name = ?",
                    (sg_number, cif_name),
                ).fetchone()
                if row:
                    return row["cif_content"]
            finally:
                conn.close()
        except (sqlite3.Error, OSError):
            continue
    return None


def _parse_db_uri(uri: str) -> tuple[int | None, str | None]:
    """Parse ``db://<sg>/<cif_name>``."""
    rest = uri.split("://", 1)[-1].strip("/")
    parts = rest.split("/", 1)
    if len(parts) != 2:
        return None, None
    try:
        return int(parts[0]), parts[1]
    except ValueError:
        return None, None


def _extract_from_archive(source_path: str) -> str | None:
    """Recover a CIF from a parent ``structures.db`` or ``structures.zip``."""
    parts = Path(os.path.normpath(source_path)).parts
    for i in range(len(parts) - 1, 0, -1):
        candidate = Path(*parts[:i])
        db_path = candidate / "structures.db"
        if db_path.is_file():
            rel = Path(os.path.relpath(source_path, candidate))
            rel_parts = rel.parts
            try:
                sg = int(rel_parts[0])
            except (ValueError, IndexError):
                continue
            cif_name = rel_parts[-1]
            try:
                conn = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
                conn.row_factory = sqlite3.Row
                try:
                    row = conn.execute(
                        "SELECT cif_content FROM structures WHERE sg_number = ? AND cif_name = ?",
                        (sg, cif_name),
                    ).fetchone()
                    if row:
                        extracted = candidate / rel
                        extracted.parent.mkdir(parents=True, exist_ok=True)
                        extracted.write_text(row["cif_content"], encoding="utf-8")
                        return str(extracted)
                finally:
                    conn.close()
            except (sqlite3.Error, OSError):
                pass
        zip_path = candidate / "structures.zip"
        if zip_path.is_file():
            rel_zip = Path(os.path.relpath(source_path, candidate)).as_posix()
            try:
                with zipfile.ZipFile(zip_path, "r") as zf:
                    if rel_zip in zf.namelist():
                        zf.extract(rel_zip, candidate)
                        extracted = candidate / rel_zip
                        if extracted.is_file():
                            return str(extracted)
            except (zipfile.BadZipFile, OSError, KeyError):
                pass
    return None


def filter_and_save_csv(input_file: str, output_file: str, threshold: float) -> int:
    """Filter ``Hull_result.csv`` by ``e_above_hull < threshold``."""
    p = Path(input_file)
    if not p.is_file():
        print(f"ERROR: 找不到输入 CSV {input_file}", file=sys.stderr)
        return 1
    with p.open(newline="", encoding="utf-8-sig") as fh:
        reader = csv.DictReader(fh)
        rows = list(reader)
        fields = reader.fieldnames or []
    if not rows:
        print(f"ERROR: {input_file} 为空", file=sys.stderr)
        return 1
    col = next((c for c in ("e_above_hull", "e_above_hull_eV", "ehull_ev_per_atom")
                if c in fields), None)
    if col is None:
        print(f"ERROR: {input_file} 缺少 e_above_hull 列（可用列：{', '.join(fields)}）",
              file=sys.stderr)
        return 1
    kept = []
    for r in rows:
        try:
            v = float(r.get(col, ""))
        except (TypeError, ValueError):
            continue
        if v < threshold:
            kept.append(r)
    out = Path(output_file)
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=fields)
        w.writeheader()
        w.writerows(kept)
    print(f"Filtered {len(kept)}/{len(rows)} structures with {col} < {threshold} eV -> {out}")
    return 0


def process_compositions(input_file: str, output_dir: str) -> int:
    """Materialize CIFs referenced by ``Relaxed_CIF_Path`` in a filtered CSV."""
    p = Path(input_file)
    if not p.is_file():
        print(f"ERROR: 找不到输入 CSV {input_file}", file=sys.stderr)
        return 1
    dest_dir = Path(output_dir)
    dest_dir.mkdir(parents=True, exist_ok=True)
    db_dirs = _collect_db_dirs(p.parent.resolve())
    extracted_files: list[str] = []
    copied = 0
    with p.open(newline="", encoding="utf-8-sig") as fh:
        for row in csv.DictReader(fh):
            source = (row.get("Relaxed_CIF_Path") or row.get("relaxed_cif_path") or "").strip()
            if not source:
                print("Warning: Empty Relaxed_CIF_Path")
                continue
            cif_text: str | None = None
            cif_name = Path(source).name
            if source.startswith("db://"):
                sg, cif_name = _parse_db_uri(source)
                if sg is None:
                    print(f"Warning: malformed db URI: {source}")
                    continue
                cif_text = _read_db_uri(sg, cif_name, db_dirs)
                if cif_text is None:
                    print(f"Warning: db URI not found in any structures.db: {source}")
                    continue
            else:
                actual = source
                if not os.path.isfile(actual):
                    extracted = _extract_from_archive(source)
                    if extracted:
                        actual = extracted
                        extracted_files.append(extracted)
                    else:
                        print(f"Warning: Invalid or missing Relaxed_CIF_Path: {source}")
                        continue
                cif_name = Path(actual).name
                dest = _unique_path(dest_dir / cif_name)
                try:
                    shutil.copy(actual, dest)
                    copied += 1
                    print(f"Copied: {source} -> {dest}")
                except OSError as e:
                    print(f"Error copying {source}: {e}")
                continue
            dest = _unique_path(dest_dir / cif_name)
            try:
                dest.write_text(cif_text, encoding="utf-8")
                copied += 1
                print(f"Resolved: {source} -> {dest}")
            except OSError as e:
                print(f"Error writing {dest}: {e}")
    for tmp in extracted_files:
        try:
            os.remove(tmp)
        except OSError:
            pass
    print(f"Successfully copied {copied} CIF files to {dest_dir}")
    return 0 if copied else 1


def cmd_ehull_post(input_csv: str = "Hull_result.csv",
                   output_csv: str = "final_result_02.csv",
                   threshold: float = 0.2, cif_dir: str = "0_cif",
                   no_hull: bool = False,
                   raw_input: str = "0_final_result_tot.txt") -> int:
    """GEWUM ``Ehull_post.py``: filter by e_above_hull and extract selected CIFs."""
    if no_hull:
        print(f"Mode: No hull filtering. Extracting all CIFs from {raw_input}")
        return process_compositions(raw_input, cif_dir)
    rc = filter_and_save_csv(input_csv, output_csv, threshold)
    if rc:
        return rc
    return process_compositions(output_csv, cif_dir)

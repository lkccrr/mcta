"""结构条目寻址与读取（文件 / zip / structures.db 三种来源，mt.srss 子模块）。"""
from __future__ import annotations

import os
import sqlite3
import zipfile

from mcta.seek._select.state import read_cif_from_db, read_cif_from_zip
from .._pipeline.settings import ARCHIVE_NAME, DB_NAME


def entry_to_path(entry):
    """
    Convert a CIF entry to a virtual file path string.

    Args:
        entry: File path (str), 2-tuple (zip_path, member_name),
               3-tuple (db_path, sg_number, cif_name),
               or 4-tuple (db_path, sg_number, cif_name, column).
               When column == 'cif_content_initial' the path gets an
               '__initial__' marker dir to make it distinct from the
               relaxed counterpart of the same row.

    Returns:
        A path string usable for path-based logic (e.g., extracting space group from directory).
    """
    if isinstance(entry, tuple):
        if len(entry) == 4:
            db_path, sg_number, cif_name, column = entry
            base_dir = os.path.dirname(db_path)
            if column == 'cif_content_initial':
                return os.path.join(base_dir, '__initial__', str(sg_number), cif_name)
            return os.path.join(base_dir, str(sg_number), cif_name)
        if len(entry) == 3:
            db_path, sg_number, cif_name = entry
            return os.path.join(os.path.dirname(db_path), str(sg_number), cif_name)
        zip_path, member = entry
        return os.path.join(os.path.dirname(zip_path), member)
    return str(entry)


def entry_basename(entry):
    """
    Get the file basename from a CIF entry.

    Args:
        entry: File path (str), 2-tuple (zip_path, member_name),
               3-tuple (db_path, sg_number, cif_name),
               or 4-tuple (db_path, sg_number, cif_name, column).

    Returns:
        File basename string.
    """
    if isinstance(entry, tuple):
        if len(entry) == 4:
            return entry[2]
        if len(entry) == 3:
            return entry[2]
        return os.path.basename(entry[1])
    return os.path.basename(str(entry))


def load_structure(entry):
    """
    Load a pymatgen Structure from a CIF entry.

    Args:
        entry: File path (str), 2-tuple (zip_path, member_name),
               3-tuple (db_path, sg_number, cif_name),
               or 4-tuple (db_path, sg_number, cif_name, column)
               where column selects which DB column carries the CIF text
               (e.g. 'cif_content' or 'cif_content_initial').

    Returns:
        pymatgen Structure object.
    """
    from pymatgen.core.structure import Structure

    if isinstance(entry, tuple):
        if len(entry) == 4:
            db_path, sg_number, cif_name, column = entry
            content = read_cif_from_db(db_path, sg_number, cif_name, column=column)
            return Structure.from_str(content, fmt='cif')
        if len(entry) == 3:
            db_path, sg_number, cif_name = entry
            content = read_cif_from_db(db_path, sg_number, cif_name)
            return Structure.from_str(content, fmt='cif')
        zip_path, member = entry
        content = read_cif_from_zip(zip_path, member)
        return Structure.from_str(content, fmt='cif')
    else:
        from mcta.seek._cli import read_structure
        return read_structure(entry)


def find_cifs_zip_aware(directory, mode=None):
    """
    Find CIF files in a directory, transparently reading from structures.zip if present.

    Uses the same mode-based filtering as the original _find_cif_files functions.

    Args:
        directory: Root directory to search.
        mode: 'total', 'selected', 'relaxed', or None (all).

    Returns:
        Sorted list of entries: str paths for loose files, or (zip_path, member) tuples for ZIP.
    """
    from pathlib import Path as _Path

    EXCLUDE_DIRS = {'bond_mis'}
    zip_path = os.path.join(directory, ARCHIVE_NAME)

    if os.path.isfile(zip_path):
        entries = []
        with zipfile.ZipFile(zip_path, 'r') as zf:
            for member in zf.namelist():
                if not member.lower().endswith('.cif'):
                    continue
                parts = _Path(member).parts

                if EXCLUDE_DIRS & set(parts):
                    continue

                if mode == 'total':
                    if 'relaxed' in parts:
                        continue
                elif mode == 'selected':
                    if 'remove' in parts or 'relaxed' in parts:
                        continue
                elif mode == 'relaxed':
                    if 'relaxed' not in parts:
                        continue

                entries.append((zip_path, member))

        return sorted(entries, key=lambda e: e[1])
    else:
        structure_files = []
        for root, _, files in os.walk(directory):
            for f in files:
                low = f.lower()
                if not (low.endswith('.cif') or low.endswith('.poscar')
                        or low.endswith('.vasp') or low.endswith('.xyz')
                        or low in ('poscar', 'contcar')):
                    continue
                full_path = os.path.join(root, f)
                parts = _Path(full_path).parts

                if EXCLUDE_DIRS & set(parts):
                    continue

                if mode == 'total':
                    if 'relaxed' in parts:
                        continue
                elif mode == 'selected':
                    if 'remove' in parts or 'relaxed' in parts:
                        continue
                elif mode == 'relaxed':
                    if 'relaxed' not in parts:
                        continue

                structure_files.append(full_path)

        return sorted(structure_files)


def detect_stages_zip_aware(cif_dir):
    """
    Detect workflow stages (remove/relaxed) in a directory, works with both
    loose files and structures.zip.

    Args:
        cif_dir: Path to a formula directory.

    Returns:
        dict with keys 'remove' and 'relaxed' (bool).
    """
    from pathlib import Path as _Path

    zip_path = os.path.join(cif_dir, ARCHIVE_NAME)
    has_remove = False
    has_relaxed = False

    if os.path.isfile(zip_path):
        with zipfile.ZipFile(zip_path, 'r') as zf:
            for member in zf.namelist():
                parts = _Path(member).parts
                if 'remove' in parts:
                    has_remove = True
                if 'relaxed' in parts:
                    has_relaxed = True
                if has_remove and has_relaxed:
                    break
    else:
        for root, dirs, _ in os.walk(cif_dir):
            if 'remove' in dirs:
                has_remove = True
            if 'relaxed' in dirs:
                has_relaxed = True
            if has_remove and has_relaxed:
                break

    return {'remove': has_remove, 'relaxed': has_relaxed}


def find_cifs_db_aware(directory, mode=None):
    """
    Find CIF files in a directory, transparently reading from structures.db
    or structures.zip if present. Falls back to filesystem walk if neither exists.

    Uses the same mode-based filtering as _find_cif_files functions.

    Args:
        directory: Root directory to search.
        mode: 'total', 'selected', 'relaxed', or None (all).

    Returns:
        Sorted list of entries:
          - 3-tuple (db_path, sg_number, cif_name) for DB entries
          - 2-tuple (zip_path, member) for ZIP entries (backward compat)
          - str paths for loose files (backward compat)
    """
    db_path = os.path.join(directory, DB_NAME)
    if os.path.isfile(db_path):
        if mode == 'initial':
            conn = sqlite3.connect(db_path)
            conn.row_factory = sqlite3.Row
            try:
                cols = {r['name'] for r in conn.execute(
                    "PRAGMA table_info(structures)"
                ).fetchall()}
                if 'cif_content_initial' not in cols:
                    return []
                rows = conn.execute(
                    "SELECT sg_number, cif_name FROM structures "
                    "WHERE stage = 'relaxed' AND cif_content_initial IS NOT NULL "
                    "ORDER BY sg_number, cif_name"
                ).fetchall()
                return [(db_path, r['sg_number'], r['cif_name'], 'cif_content_initial')
                        for r in rows]
            finally:
                conn.close()

        if mode == 'selected':
            conn = sqlite3.connect(db_path)
            conn.row_factory = sqlite3.Row
            try:
                cols = {r['name'] for r in conn.execute(
                    "PRAGMA table_info(structures)"
                ).fetchall()}
                has_snapshot_col = 'cif_content_initial' in cols

                rows = conn.execute(
                    "SELECT sg_number, cif_name, stage "
                    "FROM structures WHERE stage != 'removed' "
                    "ORDER BY sg_number, cif_name"
                ).fetchall()

                entries = []
                for r in rows:
                    sg = r['sg_number']
                    name = r['cif_name']
                    if has_snapshot_col and r['stage'] == 'relaxed':
                        snap = conn.execute(
                            "SELECT 1 FROM structures "
                            "WHERE sg_number=? AND cif_name=? "
                            "AND cif_content_initial IS NOT NULL "
                            "LIMIT 1", (sg, name)
                        ).fetchone()
                        if snap:
                            entries.append((db_path, sg, name,
                                            'cif_content_initial'))
                        else:
                            entries.append((db_path, sg, name))
                    else:
                        entries.append((db_path, sg, name))
                return entries
            finally:
                conn.close()

        if mode == 'total':
            conn = sqlite3.connect(db_path)
            conn.row_factory = sqlite3.Row
            try:
                cols = {r['name'] for r in conn.execute(
                    "PRAGMA table_info(structures)"
                ).fetchall()}
                has_snapshot_col = 'cif_content_initial' in cols

                rows = conn.execute(
                    "SELECT sg_number, cif_name, stage "
                    "FROM structures ORDER BY sg_number, cif_name"
                ).fetchall()

                entries = []
                for r in rows:
                    sg = r['sg_number']
                    name = r['cif_name']
                    if has_snapshot_col and r['stage'] == 'relaxed':
                        snap = conn.execute(
                            "SELECT 1 FROM structures "
                            "WHERE sg_number=? AND cif_name=? "
                            "AND cif_content_initial IS NOT NULL "
                            "LIMIT 1", (sg, name)
                        ).fetchone()
                        if snap:
                            entries.append((db_path, sg, name,
                                            'cif_content_initial'))
                        else:
                            entries.append((db_path, sg, name))
                    else:
                        entries.append((db_path, sg, name))
                return entries
            finally:
                conn.close()

        stage_filter = {
            None:       None,
            'all':      None,
            'relaxed':  "stage = 'relaxed'",
        }.get(mode)

        conn = sqlite3.connect(db_path)
        conn.row_factory = sqlite3.Row
        try:
            if stage_filter:
                rows = conn.execute(
                    f"SELECT sg_number, cif_name FROM structures WHERE {stage_filter} ORDER BY sg_number, cif_name"
                ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT sg_number, cif_name FROM structures ORDER BY sg_number, cif_name"
                ).fetchall()
            return [(db_path, r['sg_number'], r['cif_name']) for r in rows]
        finally:
            conn.close()

    return find_cifs_zip_aware(directory, mode)


def detect_stages_db_aware(cif_dir):
    """
    Detect workflow stages (remove/relaxed/initial) in a directory, works with
    structures.db, structures.zip, or loose files.

    Args:
        cif_dir: Path to a formula directory.

    Returns:
        dict with keys 'remove', 'relaxed' and 'initial' (bool).
        'initial' is True only when the DB has a non-empty cif_content_initial
        snapshot for at least one relaxed row (i.e. true pre-vs-post comparison
        data is available).
    """
    db_path = os.path.join(cif_dir, DB_NAME)
    if os.path.isfile(db_path):
        conn = sqlite3.connect(db_path)
        conn.row_factory = sqlite3.Row
        try:
            stages = {r['stage'] for r in conn.execute(
                "SELECT DISTINCT stage FROM structures"
            ).fetchall()}
            cols = {r['name'] for r in conn.execute(
                "PRAGMA table_info(structures)"
            ).fetchall()}
            has_initial_snapshot = False
            if 'cif_content_initial' in cols and 'relaxed' in stages:
                row = conn.execute(
                    "SELECT 1 FROM structures "
                    "WHERE stage = 'relaxed' AND cif_content_initial IS NOT NULL "
                    "LIMIT 1"
                ).fetchone()
                has_initial_snapshot = row is not None
            return {
                'remove':  'removed' in stages,
                'relaxed': 'relaxed' in stages,
                'initial': has_initial_snapshot,
            }
        finally:
            conn.close()

    info = detect_stages_zip_aware(cif_dir)
    info.setdefault('initial', False)
    return info

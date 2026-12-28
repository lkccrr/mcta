"""状态层：检索与导出事件落 SQLite，中断可恢复、决策可回放。"""
import logging

logger = logging.getLogger(__name__)

import fnmatch
import json
import os
import shutil
import sqlite3
import time
import zipfile
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Iterator, List, Optional, Sequence, Tuple

from mcta.seek import config


@contextmanager
def _db():
    """打开连接、提交事务、**关闭连接**。

    注意 sqlite3.Connection 的 `with` 只负责事务（commit/rollback），
    并不关闭连接；早期版本直接 `with _conn() as c` 会让每个事件泄漏一个
    文件句柄，长会话下可能把 Windows 上的 db 文件锁住。
    """
    config.ensure_dirs()
    c = sqlite3.connect(config.DB_PATH)
    try:
        c.execute(
            """CREATE TABLE IF NOT EXISTS events(
                   id INTEGER PRIMARY KEY AUTOINCREMENT,
                   ts TEXT, kind TEXT, payload TEXT, result TEXT)"""
        )
        c.execute(
            """CREATE TABLE IF NOT EXISTS structures(
                   id INTEGER PRIMARY KEY AUTOINCREMENT,
                   ts TEXT, mp_id TEXT UNIQUE, formula TEXT,
                   export_dir TEXT, status TEXT, meta TEXT)"""
        )
        with c:                      # 事务边界
            yield c
    finally:
        c.close()


def log_event(kind: str, payload: dict, result=None) -> None:
    with _db() as c:
        c.execute(
            "INSERT INTO events(ts,kind,payload,result) VALUES (?,?,?,?)",
            (time.strftime("%Y-%m-%d %H:%M:%S"), kind,
             json.dumps(payload, ensure_ascii=False, default=str),
             json.dumps(result, ensure_ascii=False, default=str)),
        )


def register_structure(mp_id: str, formula: str, export_dir: str,
                       status: str = "exported", meta: dict = None) -> None:
    with _db() as c:
        c.execute(
            "INSERT OR REPLACE INTO structures(ts,mp_id,formula,export_dir,status,meta)"
            " VALUES (?,?,?,?,?,?)",
            (time.strftime("%Y-%m-%d %H:%M:%S"), mp_id, formula, export_dir,
             status, json.dumps(meta or {}, ensure_ascii=False, default=str)),
        )


# ==========================================================================
# structures.db 只读查询层（原 scripts/query.py）
# ==========================================================================

DB_NAME = "structures.db"


CORE_COLUMNS = (
    "sg_number", "cif_name", "stage", "energy", "energy_per_atom",
    "formula", "created_at",
)


OPTIONAL_COLUMNS = (
    "final_pressure", "enthalpy_per_atom", "corrected_enthalpy_per_atom",
)


COLUMN_ALIASES = {
    "epa": "energy_per_atom",
    "name": "cif_name",
    "sg":   "sg_number",
    "p":    "final_pressure",
    "h":    "enthalpy_per_atom",
}


def _resolve_column(name: str) -> str:
    return COLUMN_ALIASES.get(name, name)


def open_ro(db_path: str) -> sqlite3.Connection:
    """Open a structures.db read-only.

    Using the URI form with mode=ro guarantees that any write attempt
    raises sqlite3.OperationalError ('attempt to write a readonly database').
    """
    if not os.path.isfile(db_path):
        raise FileNotFoundError(f"structures.db not found: {db_path}")
    uri = "file:" + os.path.abspath(db_path).replace("\\", "/") + "?mode=ro"
    conn = sqlite3.connect(uri, uri=True)
    conn.row_factory = sqlite3.Row
    return conn


def list_columns(conn: sqlite3.Connection) -> List[str]:
    return [r["name"] for r in conn.execute("PRAGMA table_info(structures)").fetchall()]


def _parse_sg_spec(spec: str) -> List[Tuple[int, int]]:
    """Parse '225,227,100-150' into list of inclusive (lo, hi) ranges."""
    out: List[Tuple[int, int]] = []
    for part in spec.split(","):
        part = part.strip()
        if not part:
            continue
        if "-" in part:
            a, b = part.split("-", 1)
            lo, hi = int(a), int(b)
            if lo > hi:
                lo, hi = hi, lo
            out.append((lo, hi))
        else:
            v = int(part)
            out.append((v, v))
    return out


@dataclass
class FilterSpec:
    """User-supplied filter for SELECT queries.

    All fields are optional; an empty spec selects every row.
    """
    formula_glob: Optional[str] = None        
    sg_spec: Optional[str] = None            
    name_glob: Optional[str] = None          
    stages: Optional[List[str]] = None        
    energy_min: Optional[float] = None
    energy_max: Optional[float] = None
    epa_min: Optional[float] = None
    epa_max: Optional[float] = None
    order_by: Optional[str] = None            
    limit: Optional[int] = None
    offset: int = 0

    def matches_formula(self, formula_name: str) -> bool:
        if not self.formula_glob:
            return True
        return fnmatch.fnmatch(formula_name, self.formula_glob)

    def to_sql(self, available_cols: Sequence[str]) -> Tuple[str, list]:
        """Return (where_clause, params). Where clause is empty string if no filter."""
        clauses: List[str] = []
        params: list = []

        if self.sg_spec:
            ranges = _parse_sg_spec(self.sg_spec)
            if ranges:
                ors = []
                for lo, hi in ranges:
                    if lo == hi:
                        ors.append("sg_number = ?")
                        params.append(lo)
                    else:
                        ors.append("sg_number BETWEEN ? AND ?")
                        params.extend([lo, hi])
                clauses.append("(" + " OR ".join(ors) + ")")

        if self.name_glob:
            clauses.append("cif_name GLOB ?")
            params.append(self.name_glob)

        if self.stages:
            placeholders = ",".join("?" * len(self.stages))
            clauses.append(f"stage IN ({placeholders})")
            params.extend(self.stages)

        if self.energy_min is not None:
            clauses.append("energy >= ?")
            params.append(self.energy_min)
        if self.energy_max is not None:
            clauses.append("energy <= ?")
            params.append(self.energy_max)
        if self.epa_min is not None:
            clauses.append("energy_per_atom >= ?")
            params.append(self.epa_min)
        if self.epa_max is not None:
            clauses.append("energy_per_atom <= ?")
            params.append(self.epa_max)

        where = ("WHERE " + " AND ".join(clauses)) if clauses else ""
        return where, params

    def order_clause(self, available_cols: Sequence[str]) -> str:
        if not self.order_by:
            return "ORDER BY sg_number, cif_name"
        col, _, direction = self.order_by.partition(":")
        col = _resolve_column(col.strip())
        direction = (direction or "asc").strip().lower()
        if col not in available_cols:
            raise ValueError(
                f"--order-by column '{col}' not present in DB "
                f"(available: {', '.join(available_cols)})"
            )
        if direction not in ("asc", "desc"):
            raise ValueError("order direction must be 'asc' or 'desc'")
        return f"ORDER BY {col} {direction.upper()}"

    def limit_clause(self) -> str:
        if self.limit is None:
            return ""
        return f"LIMIT {int(self.limit)} OFFSET {int(self.offset)}"


def _select_columns_for(conn: sqlite3.Connection, requested: Optional[Sequence[str]]) -> List[str]:
    """Resolve which columns to project.

    Filters out columns that don't exist on this particular DB so HP-only
    columns are silently skipped on non-HP databases.
    """
    available = set(list_columns(conn))
    if requested:
        cols = []
        for raw in requested:
            c = _resolve_column(raw)
            if c in available:
                cols.append(c)
        for ident in ("sg_number", "cif_name"):
            if ident not in cols:
                cols.insert(0, ident)
        return cols
    cols = [c for c in CORE_COLUMNS if c in available]
    for c in OPTIONAL_COLUMNS:
        if c in available:
            cols.append(c)
    return cols


def iter_rows(
    dbs: Sequence[Tuple[str, str]],
    spec: FilterSpec,
    columns: Optional[Sequence[str]] = None,
    include_cif_content: bool = False,
    cif_source: str = "relaxed",
) -> Iterator[dict]:
    """Yield filtered rows across all given DBs as plain dicts.

    Each yielded dict is augmented with:
      formula_name -- the parent directory name (a.k.a. formula folder)
      db_path      -- absolute path to the source DB

    cif_source controls which CIF text is returned in the 'cif_content' key
    when include_cif_content=True:
      'relaxed' (default) -- the live cif_content column
      'initial'           -- the cif_content_initial snapshot if present;
                              falls back to cif_content for rows that have
                              never been relaxed (their live column still
                              holds the initial CIF).
    """
    if cif_source not in ("relaxed", "initial"):
        raise ValueError("cif_source must be 'relaxed' or 'initial'")
    for formula_name, db_path in dbs:
        if not spec.matches_formula(formula_name):
            continue
        conn = open_ro(db_path)
        try:
            available = list_columns(conn)
            cols = _select_columns_for(conn, columns)
            if include_cif_content:
                if cif_source == "initial" and "cif_content_initial" in available:
                    extra = ("COALESCE(cif_content_initial, cif_content) AS cif_content",)
                else:
                    extra = ("cif_content",)
                cols = [c for c in cols if c not in ("cif_content",)] + list(extra)
            where, params = spec.to_sql(available)
            order = spec.order_clause(available)
            limit = spec.limit_clause()
            sql = f"SELECT {', '.join(cols)} FROM structures {where} {order} {limit}".strip()
            for row in conn.execute(sql, params):
                rec = {k: row[k] for k in row.keys()}
                rec["formula_name"] = formula_name
                rec["db_path"] = db_path
                yield rec
        finally:
            conn.close()


def count_rows(dbs: Sequence[Tuple[str, str]], spec: FilterSpec) -> int:
    """Return total matching rows across all DBs (ignores LIMIT/OFFSET)."""
    total = 0
    spec_no_limit = FilterSpec(
        formula_glob=spec.formula_glob,
        sg_spec=spec.sg_spec,
        name_glob=spec.name_glob,
        stages=spec.stages,
        energy_min=spec.energy_min,
        energy_max=spec.energy_max,
        epa_min=spec.epa_min,
        epa_max=spec.epa_max,
    )
    for formula_name, db_path in dbs:
        if not spec_no_limit.matches_formula(formula_name):
            continue
        conn = open_ro(db_path)
        try:
            available = list_columns(conn)
            where, params = spec_no_limit.to_sql(available)
            sql = f"SELECT COUNT(*) FROM structures {where}"
            total += conn.execute(sql, params).fetchone()[0]
        finally:
            conn.close()
    return total


# --------------------------------------------------------------------------
# 离线结构读取层（原 structure_io.py → state.py，mt.sqs / mt.srss 共用）
# 只依赖标准库，导入无副作用。
# --------------------------------------------------------------------------

def list_cifs_in_zip(zip_path):
    """列出 ZIP 包内所有 CIF 成员名，按名字排序。"""
    with zipfile.ZipFile(zip_path, 'r') as zf:
        return sorted(m for m in zf.namelist() if m.lower().endswith('.cif'))


def read_cif_from_zip(zip_path, member_name):
    """从 ZIP 读取指定 CIF 成员，返回 UTF-8 文本。"""
    with zipfile.ZipFile(zip_path, 'r') as zf:
        return zf.read(member_name).decode('utf-8')


def read_cif_from_db(db_path, sg_number, cif_name, column='cif_content'):
    """从 SQLite structures.db 读取 CIF 文本。

    column 默认 ``'cif_content'``（可能是弛豫后的结构）；
    传 ``'cif_content_initial'`` 读弛豫前快照，老库无该列时
    用 COALESCE 回退到 ``cif_content``。
    """
    if column not in ('cif_content', 'cif_content_initial'):
        raise ValueError(
            "read_cif_from_db: unsupported column %r; "
            "expected 'cif_content' or 'cif_content_initial'" % column
        )
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    try:
        if column == 'cif_content_initial':
            cols = {r['name'] for r in conn.execute(
                "PRAGMA table_info(structures)"
            ).fetchall()}
            if 'cif_content_initial' in cols:
                sql = (
                    "SELECT COALESCE(cif_content_initial, cif_content) AS cif "
                    "FROM structures WHERE sg_number = ? AND cif_name = ?"
                )
            else:
                sql = (
                    "SELECT cif_content AS cif "
                    "FROM structures WHERE sg_number = ? AND cif_name = ?"
                )
        else:
            sql = (
                "SELECT cif_content AS cif "
                "FROM structures WHERE sg_number = ? AND cif_name = ?"
            )
        row = conn.execute(sql, (sg_number, cif_name)).fetchone()
        if row is None:
            raise KeyError(f"CIF not found in DB: SG={sg_number}, {cif_name}")
        return row['cif']
    finally:
        conn.close()


def copy_db_into(root: Path) -> None:
    """把 SQLite 状态库复制一份到导出包根（文件名为 mt.seek.db）。

    仅当真库存在时才复制；复制前先 WAL checkpoint 保证数据已落盘。
    从 tools.py 迁入（状态库归 state 层管理），供 make_bundle 调用。
    """
    src = config.DB_PATH
    if not src.exists():
        return
    try:
        con = sqlite3.connect(str(src))
        try:
            con.execute("PRAGMA wal_checkpoint(TRUNCATE)")
        finally:
            con.close()
    except sqlite3.Error:
        logger.debug("忽略异常：copy_db_into", exc_info=True)
    _copy_file_no_metadata(src, Path(root) / "mt.seek.db")


def _copy_times(src: Path, dst: Path) -> None:
    """尽量保留时间戳，但不调用 chmod。

    WSL 的 DrvFs 挂载（/mnt/c、/mnt/d 等）通常不允许 chmod，
    shutil.copy2/copytree 内部的 copystat 会因此报 Errno 1。
    """
    try:
        st = os.stat(src)
        os.utime(dst, ns=(st.st_atime_ns, st.st_mtime_ns))
    except OSError:
        logger.debug("忽略异常：_copy_times", exc_info=True)


def _copy_file_no_metadata(src: Path, dst: Path) -> None:
    """复制文件内容；时间戳能保留就保留，权限跟随新文件默认值。"""
    shutil.copyfile(src, dst)
    _copy_times(src, dst)


def _copy_tree_no_metadata(src: Path, dst: Path) -> None:
    """递归复制目录，避开 copystat/chmod 在不允许改权限的文件系统上的失败。"""
    if dst.is_symlink() or dst.is_file():
        dst.unlink()
    elif dst.exists():
        shutil.rmtree(dst)
    dst.mkdir(parents=True, exist_ok=True)
    for entry in sorted(os.scandir(src), key=lambda e: e.name):
        s = Path(entry.path)
        d = dst / entry.name
        if entry.is_symlink():
            target = os.readlink(s)
            if d.is_symlink() or d.is_file():
                d.unlink()
            elif d.exists():
                shutil.rmtree(d)
            os.symlink(target, d)
        elif entry.is_dir(follow_symlinks=False):
            _copy_tree_no_metadata(s, d)
        else:
            _copy_file_no_metadata(s, d)
    _copy_times(src, dst)

"""CIF 数据库：structures.db 的 SQLite 读写封装（mt.srss 子模块）。"""
from __future__ import annotations
import logging

logger = logging.getLogger(__name__)


import os
import shutil
import sqlite3
from datetime import datetime
from .._pipeline.settings import DB_NAME



class CifDatabase:
    """SQLite-backed CIF storage for a single formula directory."""

    def __init__(self, formula_dir):
        """
        Args:
            formula_dir: Path to a formula directory (e.g., Na2Cl2/)
        """
        self.formula_dir = os.path.abspath(formula_dir)
        self.db_path = os.path.join(self.formula_dir, DB_NAME)
        self._conn = None

    @property
    def conn(self):
        if self._conn is None:
            self._conn = sqlite3.connect(self.db_path)
            self._conn.row_factory = sqlite3.Row
            # P0-2-A: 关 WAL 改 FULL 同步 + 独占锁，避免 WSL 崩溃时索引页损坏
            self._conn.execute("PRAGMA journal_mode=OFF")
            self._conn.execute("PRAGMA synchronous=FULL")
            self._conn.execute("PRAGMA locking_mode=EXCLUSIVE")
            self._conn.execute("PRAGMA busy_timeout=30000")
        return self._conn

    def close(self):
        if self._conn:
            self._conn.close()
            self._conn = None

    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.close()

    _OPTIONAL_COLUMNS = {
        'final_pressure':              'REAL',
        'enthalpy_per_atom':           'REAL',
        'corrected_enthalpy_per_atom': 'REAL',
        'cif_content_initial':         'TEXT',
    }

    def _ensure_columns(self, columns=None):
        """Add any missing columns to structures table (SQLite-safe idempotent ALTER)."""
        columns = columns or self._OPTIONAL_COLUMNS
        existing = {r['name'] for r in self.conn.execute(
            "PRAGMA table_info(structures)"
        ).fetchall()}
        for name, type_ in columns.items():
            if name not in existing:
                self.conn.execute(f"ALTER TABLE structures ADD COLUMN {name} {type_}")
        self.conn.commit()

    def init_db(self):
        """Create tables and indexes if they don't exist."""
        self.conn.executescript("""
            CREATE TABLE IF NOT EXISTS structures (
                sg_number   INTEGER NOT NULL,
                cif_name    TEXT    NOT NULL,
                cif_content TEXT    NOT NULL,
                stage       TEXT    NOT NULL DEFAULT 'initial',
                energy      REAL,
                energy_per_atom REAL,
                formula     TEXT,
                created_at  TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                PRIMARY KEY (sg_number, cif_name)
            );
            CREATE INDEX IF NOT EXISTS idx_structures_sg
                ON structures(sg_number);
            CREATE INDEX IF NOT EXISTS idx_structures_formula
                ON structures(formula);
        """)
        self.conn.commit()
        self._ensure_columns()
        # P0-2-A: init 后强制 REINDEX，保证索引页与主表一致
        try:
            self.conn.execute("REINDEX idx_structures_sg")
            self.conn.execute("REINDEX idx_structures_formula")
            self.conn.commit()
        except Exception:
            logger.debug("忽略异常：CifDatabase.init_db", exc_info=True)

    def check_integrity(self, quick: bool = True) -> bool:
        """Check SQLite structural integrity (PRAGMA quick_check by default)."""
        pragma = "PRAGMA quick_check" if quick else "PRAGMA integrity_check"
        try:
            rows = self.conn.execute(pragma).fetchall()
            return bool(rows) and all(str(r[0]).lower() == 'ok' for r in rows)
        except sqlite3.DatabaseError:
            return False

    def repair(self) -> bool:
        """Rebuild a corrupted DB from recoverable rows, keeping a backup.

        The original file is copied to ``<db>.corrupt.<timestamp>`` before any
        write; recoverable rows are exported from the backup into a fresh DB
        with the full schema, which atomically replaces the damaged file.
        Returns True when the rebuilt DB passes integrity check.
        """
        self.close()
        if not os.path.isfile(self.db_path):
            return False
        ts = datetime.now().strftime("%Y%m%d_%H%M%S")
        backup = f"{self.db_path}.corrupt.{ts}"
        shutil.copy2(self.db_path, backup)
        tmp_path = self.db_path + ".repair.tmp"
        for suffix in ("", "-wal", "-shm"):
            path = tmp_path + suffix
            if os.path.exists(path):
                os.remove(path)

        # 1. Extract whatever rows can still be read from the backup.
        recovered = []
        cols = []
        try:
            src = sqlite3.connect(f"file:{backup}?mode=ro", uri=True)
            src.row_factory = sqlite3.Row
            try:
                cur = src.execute("SELECT * FROM structures")
                cols = [d[0] for d in cur.description]
                for row in cur:
                    rec = dict(row)
                    if rec.get("sg_number") is None or not rec.get("cif_name"):
                        continue
                    if not rec.get("cif_content"):
                        continue
                    recovered.append(rec)
            except sqlite3.DatabaseError:
                logger.debug("忽略异常：CifDatabase.repair", exc_info=True)
            finally:
                src.close()
        except sqlite3.DatabaseError:
            logger.debug("忽略异常：CifDatabase.repair", exc_info=True)

        # 2. Rebuild with the canonical schema in a fresh database.
        dst = sqlite3.connect(tmp_path)
        try:
            dst.execute("PRAGMA journal_mode=WAL")
            dst.execute("PRAGMA synchronous=NORMAL")
            dst.executescript("""
                CREATE TABLE structures (
                    sg_number   INTEGER NOT NULL,
                    cif_name    TEXT    NOT NULL,
                    cif_content TEXT    NOT NULL,
                    stage       TEXT    NOT NULL DEFAULT 'initial',
                    energy      REAL,
                    energy_per_atom REAL,
                    formula     TEXT,
                    created_at  TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    PRIMARY KEY (sg_number, cif_name)
                );
                CREATE INDEX idx_structures_stage ON structures(stage);
                CREATE INDEX idx_structures_sg ON structures(sg_number);
                CREATE INDEX idx_structures_formula ON structures(formula);
            """)
            allowed = {'sg_number', 'cif_name', 'cif_content', 'stage',
                       'energy', 'energy_per_atom', 'formula'}
            use_cols = [c for c in cols if c in allowed] or list(allowed)
            placeholders = ', '.join('?' for _ in use_cols)
            sql = (f"INSERT INTO structures ({', '.join(use_cols)}) "
                   f"VALUES ({placeholders}) "
                   "ON CONFLICT(sg_number, cif_name) DO UPDATE SET "
                   "cif_content=excluded.cif_content, stage=excluded.stage, "
                   "energy=excluded.energy, energy_per_atom=excluded.energy_per_atom, "
                   "formula=excluded.formula")
            with dst:
                dst.executemany(sql, [[rec.get(c) for c in use_cols] for rec in recovered])
            # Restore optional columns if the recovered rows had them.
            opt_cols = {c: ctype for c, ctype in self._OPTIONAL_COLUMNS.items()
                        if c in cols}
            if opt_cols:
                for c, ctype in opt_cols.items():
                    dst.execute(f"ALTER TABLE structures ADD COLUMN {c} {ctype}")
                set_clause = ', '.join(f"{c}=?" for c in opt_cols)
                dst.executemany(
                    f"UPDATE structures SET {set_clause} "
                    "WHERE sg_number=? AND cif_name=?",
                    [[rec.get(c) for c in opt_cols] + [rec['sg_number'], rec['cif_name']]
                     for rec in recovered],
                )
            dst.commit()
            dst.execute("VACUUM")
            ok = dst.execute("PRAGMA integrity_check").fetchone()[0].lower() == 'ok'
        except sqlite3.DatabaseError:
            ok = False
        finally:
            dst.close()

        if ok:
            os.replace(tmp_path, self.db_path)
            for suffix in ("-wal", "-shm"):
                path = self.db_path + suffix
                if os.path.exists(path):
                    os.remove(path)
        else:
            for suffix in ("", "-wal", "-shm"):
                path = tmp_path + suffix
                if os.path.exists(path):
                    os.remove(path)
        return ok

    def repair_and_vacuum(self) -> tuple[bool, bool]:
        """Ensure the DB is healthy: check -> repair if needed -> VACUUM.

        Returns ``(repaired, healthy)``.
        """
        if self.check_integrity():
            repaired = False
        else:
            repaired = self.repair()
        try:
            self._ensure_columns()
            self.conn.execute("VACUUM")
            healthy = self.check_integrity()
        except sqlite3.DatabaseError:
            healthy = False
        return repaired, healthy

    def drop_db(self):
        """Delete the database file."""
        self.close()
        if os.path.isfile(self.db_path):
            os.remove(self.db_path)

    def insert(self, sg_number, cif_name, cif_content, stage='initial',
               energy=None, energy_per_atom=None, formula=None):
        """Insert or replace a CIF record."""
        self.conn.execute("""
            INSERT INTO structures
                (sg_number, cif_name, cif_content, stage, energy, energy_per_atom, formula)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(sg_number, cif_name) DO UPDATE SET
                cif_content=excluded.cif_content,
                stage=excluded.stage,
                energy=excluded.energy,
                energy_per_atom=excluded.energy_per_atom,
                formula=excluded.formula
        """, (sg_number, cif_name, cif_content, stage, energy, energy_per_atom, formula))
        self.conn.commit()

    def insert_batch(self, records):
        """Insert multiple records in a single transaction.
        
        Args:
            records: List of (sg_number, cif_name, cif_content, stage, energy, energy_per_atom, formula)
        """
        with self.conn:
            self.conn.executemany("""
                INSERT INTO structures
                    (sg_number, cif_name, cif_content, stage, energy, energy_per_atom, formula)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(sg_number, cif_name) DO UPDATE SET
                    cif_content=excluded.cif_content,
                    stage=excluded.stage,
                    energy=excluded.energy,
                    energy_per_atom=excluded.energy_per_atom,
                    formula=excluded.formula
            """, records)

    def get(self, sg_number, cif_name):
        """Get a single CIF record by primary key."""
        row = self.conn.execute(
            "SELECT * FROM structures WHERE sg_number = ? AND cif_name = ?",
            (sg_number, cif_name)
        ).fetchone()
        return dict(row) if row else None

    def get_content(self, sg_number, cif_name):
        """Get just the CIF content string."""
        row = self.conn.execute(
            "SELECT cif_content FROM structures WHERE sg_number = ? AND cif_name = ?",
            (sg_number, cif_name)
        ).fetchone()
        return row['cif_content'] if row else None

    def query(self, stage=None, sg_number=None):
        """Query CIF records with optional filters.
        
        Returns:
            List of dict rows.
        """
        conditions = []
        params = []
        if stage is not None:
            conditions.append("stage = ?")
            params.append(stage)
        if sg_number is not None:
            conditions.append("sg_number = ?")
            params.append(sg_number)

        if conditions:
            where = "WHERE " + " AND ".join(conditions)
        else:
            where = ""

        rows = self.conn.execute(
            f"SELECT * FROM structures {where} ORDER BY sg_number, cif_name",
            params
        ).fetchall()
        return [dict(r) for r in rows]

    def list_entries(self, mode=None):
        """List CIF entries with optional stage filtering.

        DB-era semantics (stage is a single label per row, not a directory copy):
          - None / 'all': every row, regardless of stage
          - 'total':      every row (DB has no 'redundant' relaxed copy to exclude)
          - 'selected':   rows that survived the selection step (stage != 'removed').
                          Includes 'initial' (waiting for relax), 'relaxed' (done) and
                          'bond_mis' (relax done but flagged). |selected| >= |relaxed|.
          - 'relaxed':    only stage='relaxed' (excludes 'bond_mis' and 'initial')

        Returns:
            List of (db_path, sg_number, cif_name) 3-tuples.
        """
        stage_filter = {
            None:       None,
            'all':      None,
            'total':    None,
            'selected': "stage != 'removed'",
            'relaxed':  "stage = 'relaxed'",
        }.get(mode)

        if stage_filter:
            rows = self.conn.execute(
                f"SELECT sg_number, cif_name FROM structures WHERE {stage_filter} ORDER BY sg_number, cif_name"
            ).fetchall()
        else:
            rows = self.conn.execute(
                "SELECT sg_number, cif_name FROM structures ORDER BY sg_number, cif_name"
            ).fetchall()

        return [(self.db_path, r['sg_number'], r['cif_name']) for r in rows]

    def count(self, stage=None):
        """Count CIF records, optionally filtered by stage."""
        if stage:
            row = self.conn.execute(
                "SELECT COUNT(*) as cnt FROM structures WHERE stage = ?", (stage,)
            ).fetchone()
        else:
            row = self.conn.execute(
                "SELECT COUNT(*) as cnt FROM structures"
            ).fetchone()
        return row['cnt']

    def update_stage(self, sg_number, cif_name, new_stage):
        """Change the stage of a CIF record."""
        self.conn.execute(
            "UPDATE structures SET stage = ? WHERE sg_number = ? AND cif_name = ?",
            (new_stage, sg_number, cif_name)
        )
        self.conn.commit()

    def update_stage_batch(self, items, new_stage):
        """Batch update stage for multiple (sg_number, cif_name) pairs."""
        with self.conn:
            self.conn.executemany(
                "UPDATE structures SET stage = ? WHERE sg_number = ? AND cif_name = ?",
                [(new_stage, sg, name) for sg, name in items]
            )

    def update_energy(self, sg_number, cif_name, energy, energy_per_atom=None):
        """Update energy data for a CIF record."""
        self.conn.execute(
            "UPDATE structures SET energy = ?, energy_per_atom = ? WHERE sg_number = ? AND cif_name = ?",
            (energy, energy_per_atom, sg_number, cif_name)
        )
        self.conn.commit()

    def update_relaxed(self, sg_number, cif_name, cif_content,
                       energy=None, energy_per_atom=None):
        """Write back relaxation result atomically and mark stage='relaxed'.

        Before overwriting cif_content with the relaxed structure, the
        existing (initial) cif_content is snapshotted into cif_content_initial
        via COALESCE so the pre-relax CIF text is preserved. COALESCE makes
        the snapshot a no-op on subsequent re-relaxations.
        """
        self._ensure_columns()
        self.conn.execute(
            "UPDATE structures SET "
            "cif_content_initial=COALESCE(cif_content_initial, cif_content), "
            "cif_content=?, energy=?, energy_per_atom=?, stage='relaxed' "
            "WHERE sg_number=? AND cif_name=?",
            (cif_content, energy, energy_per_atom, sg_number, cif_name)
        )
        self.conn.commit()

    def update_relaxed_batch(self, records):
        """Batch write back relaxation results in a single transaction.

        Args:
            records: iterable of dicts with required keys
                sg, name, cif_content, energy, energy_per_atom
            and optional keys
                formula, final_pressure, enthalpy_per_atom, corrected_enthalpy_per_atom

        Behaviour:
            - stage is always set to 'relaxed'
            - formula is overwritten only when provided (COALESCE keeps the
              existing DB value if the caller passed None)
            - HP columns are written verbatim (NULL when not provided)
        """
        self._ensure_columns()

        def _f(x):
            if x is None:
                return None
            if isinstance(x, (bytes, bytearray)):
                import struct
                try:
                    if len(x) == 4:
                        return float(struct.unpack('<f', x)[0])
                    if len(x) == 8:
                        return float(struct.unpack('<d', x)[0])
                except struct.error:
                    return None
                return None
            try:
                return float(x)
            except (TypeError, ValueError):
                return None

        rows = [
            (
                r['cif_content'], _f(r['energy']), _f(r['energy_per_atom']),
                r.get('formula'),
                _f(r.get('final_pressure')),
                _f(r.get('enthalpy_per_atom')),
                _f(r.get('corrected_enthalpy_per_atom')),
                r['sg'], r['name'],
            )
            for r in records
        ]
        with self.conn:
            self.conn.executemany(
                "UPDATE structures SET "
                "cif_content_initial=COALESCE(cif_content_initial, cif_content), "
                "cif_content=?, energy=?, energy_per_atom=?, "
                "formula=COALESCE(?, formula), "
                "final_pressure=?, enthalpy_per_atom=?, corrected_enthalpy_per_atom=?, "
                "stage='relaxed' "
                "WHERE sg_number=? AND cif_name=?",
                rows,
            )

    def query_initial_tasks(self, sg_number=None):
        """Return pending relaxation tasks (stage='initial') with their CIF content.

        Returns:
            List of (sg_number, cif_name, cif_content) tuples.
        """
        if sg_number is not None:
            rows = self.conn.execute(
                "SELECT sg_number, cif_name, cif_content FROM structures "
                "WHERE stage='initial' AND sg_number=? ORDER BY sg_number, cif_name",
                (sg_number,)
            ).fetchall()
        else:
            rows = self.conn.execute(
                "SELECT sg_number, cif_name, cif_content FROM structures "
                "WHERE stage='initial' ORDER BY sg_number, cif_name"
            ).fetchall()
        return [(r['sg_number'], r['cif_name'], r['cif_content']) for r in rows]

    def query_relaxed_for_post(self):
        """Return relaxed records (stage='relaxed') for energy post-processing.

        Returns:
            List of dicts with keys sg_number/cif_name/cif_content/energy/
            energy_per_atom/formula/final_pressure/enthalpy_per_atom/
            corrected_enthalpy_per_atom.
            Only entries with non-NULL energy_per_atom are returned.
        """
        self._ensure_columns()
        rows = self.conn.execute(
            "SELECT sg_number, cif_name, cif_content, energy, energy_per_atom, formula, "
            "final_pressure, enthalpy_per_atom, corrected_enthalpy_per_atom "
            "FROM structures WHERE stage='relaxed' AND energy_per_atom IS NOT NULL "
            "ORDER BY sg_number, cif_name"
        ).fetchall()
        return [dict(r) for r in rows]

    def delete(self, sg_number, cif_name):
        """Delete a single CIF record."""
        self.conn.execute(
            "DELETE FROM structures WHERE sg_number = ? AND cif_name = ?",
            (sg_number, cif_name)
        )
        self.conn.commit()

    def get_stages(self):
        """Get set of distinct stages in the database."""
        rows = self.conn.execute("SELECT DISTINCT stage FROM structures").fetchall()
        return {r['stage'] for r in rows}

    def stats(self):
        """Return summary statistics."""
        total = self.count()
        stages = {}
        for row in self.conn.execute(
            "SELECT stage, COUNT(*) as cnt FROM structures GROUP BY stage"
        ).fetchall():
            stages[row['stage']] = row['cnt']
        return {'total': total, 'stages': stages}

"""SRSS 管线：各阶段执行、断点续跑、导出与相图输出（mt.srss 子模块）。"""
from __future__ import annotations

import atexit
import csv
import json
import logging

logger = logging.getLogger(__name__)
import os
import signal
import subprocess
import sys
import tempfile
import threading
import time
from datetime import datetime, timezone
from pathlib import Path

from mcta.seek._pipeline.parallel import get_scheduler
from .._db.db import CifDatabase
from .settings import DB_NAME, _version, _yamlable


def _relax_one(task: dict):
    """可在子进程执行的单条 DB 弛豫任务（模块级函数，便于 pickle）。"""
    from mcta.seek._calc_engine.umlip import parse_calc_spec
    from mcta.seek._calc_engine.relax import optimize_from_content

    sg, name, cif_text = task["sg"], task["name"], task["cif_text"]
    try:
        calc_name, model = parse_calc_spec(task.get("calculator", "mattersim"),
                                           task.get("model"))
        relaxed_text, energy, energy_per_atom, hp = optimize_from_content(
            cif_text, name, mode=int(task["mode"]), fmax=float(task["fmax"]),
            max_steps=int(task["max_steps"]), pressure=float(task["pressure"]),
            calculator=calc_name or "mattersim", model=model,
            device=task.get("device", "cpu"))
        return (sg, name, (relaxed_text, energy, energy_per_atom, hp), None)
    except Exception as e:  # noqa: BLE001
        return (sg, name, None, f"{type(e).__name__}: {e}")


def _phase_out_path(cfg: dict, workdir: Path) -> Path:
    """相图输出路径。

    未指定 ``--phase-out`` 时默认写到 ``<workdir>/phase_diagram.png``；
    显式给出的相对路径与 ``mt.sqs --hull`` 一致，锚定工作根
    （``--home`` / ``MT_SEEK_HOME`` / 当前目录），而不是包目录。
    """
    out = cfg.get("phase_out")
    path = Path(out).expanduser() if out else Path(workdir) / "phase_diagram.png"
    if not path.is_absolute():
        root = Path(cfg.get("workroot") or Path.cwd()).expanduser()
        path = root / path
    return path


def _setup_logging(log_path: Path) -> logging.Logger:
    log_path.parent.mkdir(parents=True, exist_ok=True)
    logger = logging.getLogger("srss")
    logger.setLevel(logging.INFO)
    logger.propagate = False
    logger.handlers.clear()
    fmt = logging.Formatter("[%(asctime)s] [%(levelname)s] %(message)s",
                            datefmt="%Y-%m-%d %H:%M:%S")
    fh = logging.FileHandler(log_path, encoding="utf-8")
    fh.setFormatter(fmt)
    logger.addHandler(fh)
    sh = logging.StreamHandler(sys.stderr)
    sh.setFormatter(fmt)
    logger.addHandler(sh)
    return logger


# Subprocess entry points after seek reorganization (old package mcta.seek._calc was split).
_SUBRUN_MODULES = {
    "generation": "mcta.seek._gen.generation",
    "selection": "mcta.seek._select.selection",
    "relax": "mcta.seek._calc_engine.relax",
}

class SRSSPipeline:
    STEPS = ["generate", "dedup", "select", "relax", "bond_check", "rank", "ehull", "phonon", "viz"]

    def __init__(self, cfg: dict):
        self.cfg = cfg
        self.workdir = Path(cfg["workdir"])
        self.workdir.mkdir(parents=True, exist_ok=True)
        self.logger = _setup_logging(self.workdir / "srss.log")
        log_cfg = dict(cfg)
        if log_cfg.get("mp_api_key"):
            log_cfg["mp_api_key"] = "***"
        self.logger.info("mt.srss 启动: %s", json.dumps(log_cfg, default=str, ensure_ascii=False))
        self._start = time.time()
        self._done_steps = set()
        self._done_steps_file = self.workdir / ".done_steps.json"
        self._active_procs = set()
        self._proc_lock = threading.Lock()
        atexit.register(self._kill_active_procs)
        self._install_signal_handlers()

    # --- 子进程生命周期管理（P1-3 / P2-2）---
    @staticmethod
    def _terminate_proc(proc):
        """Kill a subprocess and its whole process group (no orphan workers)."""
        try:
            if proc.poll() is not None:
                return
            killpg = getattr(os, "killpg", None)
            if killpg is not None:
                try:
                    killpg(os.getpgid(proc.pid), signal.SIGTERM)
                except ProcessLookupError:
                    logger.debug("忽略异常：SRSSPipeline._terminate_proc", exc_info=True)
            else:
                proc.terminate()
            try:
                proc.wait(timeout=3)
            except subprocess.TimeoutExpired:
                if killpg is not None:
                    try:
                        killpg(os.getpgid(proc.pid), signal.SIGKILL)
                    except ProcessLookupError:
                        logger.debug("忽略异常：SRSSPipeline._terminate_proc", exc_info=True)
                else:
                    proc.kill()
                proc.wait(timeout=3)
        except Exception:  # noqa: BLE001
            logger.debug("忽略异常：SRSSPipeline._terminate_proc", exc_info=True)

    def _kill_active_procs(self):
        with self._proc_lock:
            procs = list(self._active_procs)
        for proc in procs:
            self._terminate_proc(proc)

    def _install_signal_handlers(self):
        """Ensure child process groups are killed on SIGINT/SIGTERM."""
        if threading.current_thread() is not threading.main_thread():
            return
        pipeline = self
        for sig in (signal.SIGINT, signal.SIGTERM):
            prev = signal.getsignal(sig)

            def _handler(signum, frame, _prev=prev, _sig=sig):
                pipeline._kill_active_procs()
                if callable(_prev):
                    _prev(signum, frame)
                elif _sig == signal.SIGTERM:
                    raise SystemExit(128 + signum)

            try:
                signal.signal(sig, _handler)
            except (ValueError, OSError):
                logger.debug("忽略异常：SRSSPipeline._install_signal_handlers", exc_info=True)

    # --- 公开静态方法 ---
    @staticmethod
    def resume(workdir: str | Path, workers: int | None = None, *, cli_args=None):
        """从 run_srss.yaml 读取原参数续跑；仅在 CLI 显式给出新参数时覆盖。"""
        wd = Path(workdir).expanduser().resolve()
        cfg_path = wd / "run_srss.yaml"
        if not cfg_path.is_file():
            raise SystemExit(f"resume 需要 {cfg_path}（第一次 run 时生成）")
        try:
            import yaml
            base_cfg = yaml.safe_load(cfg_path.read_text(encoding="utf-8")) or {}
        except ImportError:
            raise SystemExit("pyyaml is required; install with: pip install pyyaml")

        if cli_args is not None:
            from .settings import resolve
            try:
                cfg = resolve(cli_args, base_cfg=base_cfg, workdir_override=wd)
            except (ValueError, OSError, ImportError, UnicodeDecodeError) as e:
                raise SystemExit(f"ERROR: {e}")
        else:
            cfg = dict(base_cfg)
            cfg["workdir"] = wd
            cfg["workroot"] = wd.parent
        if workers is not None:
            cfg["workers"] = workers

        if getattr(cli_args, "dry_run", False):
            print("SRSS resume preview (dry run):")
            for key in ("package", "workdir", "elements", "stoichiometry",
                        "dimension", "per_group", "target_per_group", "workers",
                        "calculator", "model", "device", "pressure",
                        "ehull_threshold", "supercell", "phonon_top", "self_hull", "offline",
                        "phase", "no_ehull", "min_bond_length", "format", "mode",
                        "gen_timeout", "gen_attempt_timeout", "step_timeout"):
                print(f"  {key}: {cfg.get(key)}")
            return

        # 写回合并后的有效配置，使后续 resume 默认沿用本次显式覆盖的参数
        try:
            cfg_dump = {k: v for k, v in cfg.items() if k != "mp_api_key"}
            cfg_path.write_text(
                yaml.dump(_yamlable(cfg_dump), default_flow_style=False,
                          allow_unicode=True, sort_keys=False),
                encoding="utf-8",
            )
        except ImportError:
            logger.debug("忽略异常：SRSSPipeline.resume", exc_info=True)

        p = SRSSPipeline(cfg)
        done_file = wd / ".done_steps.json"
        done = set()
        if done_file.is_file():
            try:
                done = set(json.loads(done_file.read_text(encoding="utf-8")))
            except Exception:
                logger.debug("忽略异常：SRSSPipeline.resume", exc_info=True)
        # 同步已完成的步骤集合，避免 _mark_step_done 覆盖历史断点
        p._done_steps = set(done)
        p._done_steps_file = done_file
        for step in SRSSPipeline.STEPS:
            if step in done:
                p.logger.info("[%s] 已完成，跳过", step)
                continue
            p._run_step(step)
        p._write_manifest()

    @staticmethod
    def export(workdir: str | Path, top_n: int = 10, formt: str = "poscar,cif"):
        """从已有 ranked.csv 与 structures.db 导出 Top N 结构（多格式）。"""
        from pymatgen.core import Structure
        from mcta.seek.seek import write_structure
        wd = Path(workdir)
        ranked = wd / "3_ranked" / "ranked.csv"
        if not ranked.is_file():
            raise SystemExit(f"找不到 {ranked}；先跑完整 mt.srss 管线")
        out = wd / "3_ranked" / f"Top{top_n}"
        out.mkdir(parents=True, exist_ok=True)
        fmts = [f.strip().lower() for f in formt.split(",") if f.strip()]

        with open(ranked, encoding="utf-8") as f:
            rows = list(csv.DictReader(f))[:top_n]

        # 从所有 structures.db 收集 relaxed 阶段的 CIF 文本，按 cif_name / name 索引
        by_name = {}
        for db_path in sorted(wd.rglob(DB_NAME)):
            db = CifDatabase(str(db_path.parent))
            try:
                for rec in db.query_relaxed_for_post():
                    key = str(rec.get("cif_name") or rec.get("name") or "").strip()
                    if key and key not in by_name:
                        by_name[key] = rec
            finally:
                db.close()

        written = 0
        for i, row in enumerate(rows, 1):
            name = str(row.get("name") or f"rank{i}").strip()
            base = name[:-4] if name.lower().endswith(".cif") else name
            rec = by_name.get(name) or by_name.get(base)
            print(f"  {i}. {row.get('formula', '?')} sg={row.get('sg', '?')} "
                  f"ehull={row.get('ehull_ev_per_atom', '?')}")
            if not rec or not rec.get("cif_content"):
                print(f"     警告：structures.db 中找不到 {name} 的 CIF，跳过写盘")
                continue
            try:
                struct = Structure.from_str(rec["cif_content"], fmt="cif")
            except Exception as e:  # noqa: BLE001
                print(f"     警告：解析 {name} 失败：{e}")
                continue
            for fmt in (f.lower() for f in fmts):  # P1: 大小写归一化
                if fmt in ("cif",):
                    write_structure(struct, out / f"{base}.cif")
                elif fmt in ("poscar", "vasp"):
                    write_structure(struct, out / f"{base}.vasp")
                elif fmt == "json":
                    (out / f"{base}.json").write_text(
                        json.dumps(struct.as_dict(), indent=2), encoding="utf-8")
                elif fmt == "xyz":
                    write_structure(struct, out / f"{base}.xyz")
                else:
                    print(f"     警告：不支持的格式 {fmt}")
                    continue
                written += 1
        print(f"exported {written} files for {len(rows)} structures to {out}")

    # --- 调度 ---
    def run(self):
        # 存运行时参数快照（供 resume 用）
        try:
            import yaml
            cfg_dump = {k: v for k, v in self.cfg.items() if k != "mp_api_key"}
            (self.workdir / "run_srss.yaml").write_text(
                yaml.dump(_yamlable(cfg_dump), default_flow_style=False,
                          allow_unicode=True, sort_keys=False),
                encoding="utf-8",
            )
        except ImportError:
            logger.debug("忽略异常：SRSSPipeline.run", exc_info=True)

        self.db = CifDatabase(str(self.cfg["cache_root"]))
        self.db.init_db()

        for step in self.STEPS:
            self._run_step(step)

        self._write_manifest()
        elapsed = time.time() - self._start
        self.logger.info("完成！耗时 %.1fs (%.1fmin)", elapsed, elapsed / 60)

    def _run_step(self, step: str):
        self.logger.info("[%s] 开始", step)
        fn = getattr(self, f"_step_{step}", None)
        if fn is None:
            self.logger.warning("[%s] 没有实现，跳过", step)
            return
        result = fn()  # 返回 True=真执行, False/None=跳过
        if result is not False:
            self._mark_step_done(step)
            self.logger.info("[%s] 完成", step)
        else:
            self.logger.info("[%s] 跳过", step)

    def _mark_step_done(self, step: str):
        """持久化标记步骤完成（用 JSON 文件，不碰 DB）。"""
        self._done_steps.add(step)
        try:
            self._done_steps_file.parent.mkdir(parents=True, exist_ok=True)
            self._done_steps_file.write_text(
                json.dumps(sorted(self._done_steps), indent=2),
                encoding="utf-8",
            )
        except Exception:
            logger.debug("忽略异常：SRSSPipeline._mark_step_done", exc_info=True)

    # --- 各阶段实现（subprocess 调原始模块的 main()）---
    def _subrun(self, mod_name: str, args: list[str], cwd=None, timeout=None):
        """subprocess 调某个 srss 模块的 main()，带硬超时与进程组清理。

        用 PYTHONPATH + 设 sys.argv 后调 main()，同时强制 fork start method
        修复 Python 3.14 默认 forkserver 在 WSL/Linux 上崩的问题。
        ``start_new_session=True`` 让子进程独立成组，异常/超时/中断时整组
        终止，避免残留高 CPU 子进程。
        """
        args_json = json.dumps(args)  # 安全传递 args 列表
        wrapper = "\n".join([
            "import sys, json, multiprocessing",
            "if 'fork' in multiprocessing.get_all_start_methods():",
            "    multiprocessing.set_start_method('fork', force=True)",
            f"args = json.loads({args_json!r})",
            "sys.argv = [sys.argv[0]] + args",
            f"from {_SUBRUN_MODULES[mod_name]} import main",
            "main()",
        ])
        cmd = [sys.executable, "-c", wrapper]
        env = os.environ.copy()
        if timeout is None:
            timeout = float(self.cfg.get("step_timeout") or 0)
        proc = subprocess.Popen(
            cmd, cwd=str(cwd) if cwd else None,
            stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            text=True, env=env, start_new_session=True,
        )
        with self._proc_lock:
            self._active_procs.add(proc)
        try:
            try:
                stdout, stderr = proc.communicate(
                    timeout=timeout if timeout and timeout > 0 else None)
            except subprocess.TimeoutExpired:
                self._terminate_proc(proc)
                stdout, stderr = proc.communicate()
                self.logger.error("%s timed out after %gs", mod_name, timeout)
                raise RuntimeError(f"{mod_name} timed out after {timeout:g}s") from None
            if proc.returncode != 0:
                self.logger.error("%s failed:\n%s\n%s", mod_name,
                                  stdout[-2000:], stderr[-2000:])
                raise RuntimeError(f"{mod_name} exited {proc.returncode}")
            if stdout:
                self.logger.debug("%s stdout: %s", mod_name, stdout[-500:])
            return subprocess.CompletedProcess(cmd, proc.returncode, stdout, stderr)
        finally:
            with self._proc_lock:
                self._active_procs.discard(proc)

    def _step_generate(self):
        """PyXtal 全空间群均匀采样 — subprocess 调 generator.main()。"""
        # P1: 不再写 cifgen.inp，直接传命令行参数给 generate 子进程
        max_atoms = self.cfg.get("max_atoms") or max(self.cfg["stoichiometry"]) * 5
        per_group = self.cfg.get("per_group", 200)
        elems_str = ",".join(self.cfg["elements"])
        stoich_str = ",".join(str(x) for x in self.cfg["stoichiometry"])
        self.logger.info("[generate] elements=%s ratio=%s per_group=%d max_atoms=%d",
                         self.cfg["elements"], self.cfg["stoichiometry"], per_group, max_atoms)

        self._subrun("generation", [
            "generate",
            "--dim", str(self.cfg["dimension"]),
            "--elements", elems_str,
            "--ratio", stoich_str,
            "--per-group", str(per_group),
            "--max-atoms", str(max_atoms),
            "-W", str(self.cfg["workers"]),
            "--timeout", str(self.cfg.get("gen_timeout", 600)),
            "--attempt-timeout", str(self.cfg.get("gen_attempt_timeout", 120)),
        ], cwd=self.workdir)

        # 统计生成的结构：DB 模式下不写 CIF 文件，以 structures.db 的 initial 数为准
        db_count = 0
        for db_path in self.workdir.rglob(DB_NAME):
            db = CifDatabase(str(db_path.parent))
            try:
                db_count += db.count("initial")
            finally:
                db.close()
        cif_count = sum(1 for _ in self.workdir.rglob("*.cif"))
        total = max(db_count, cif_count)
        self.logger.info("[generate] 生成 %d 个结构（DB initial=%d, CIF 文件=%d）",
                         total, db_count, cif_count)
        if total == 0:
            raise RuntimeError(
                "[generate] 生成 0 个结构；请检查元素/化学计量比、"
                "--max-atoms、--max-attempts 与超时设置（--timeout）")

        # DB 完整性校验 + 必要时重建 + VACUUM（根治索引/文件损坏）
        for db_path in sorted(self.workdir.rglob(DB_NAME)):
            db = CifDatabase(str(db_path.parent))
            try:
                repaired, healthy = db.repair_and_vacuum()
                if repaired:
                    self.logger.warning("[generate] DB 损坏已重建: %s",
                                        db_path.relative_to(self.workdir))
                if not healthy:
                    self.logger.warning("[generate] DB 仍不健康: %s",
                                        db_path.relative_to(self.workdir))
                else:
                    self.logger.info("[generate] DB 完整性检查通过: %s",
                                     db_path.relative_to(self.workdir))
            except Exception as e:
                self.logger.warning("[generate] DB 维护失败: %s", e)
            finally:
                db.close()

    def _step_dedup(self):
        """GEWUM RD dedup：按 (约简化学式, 空间群) 分组，用 StructureMatcher 精确去重，
        可选 RDF 指纹在组内合并相似构型；直接对 structures.db 的 initial 记录生效。
        """
        from collections import defaultdict
        from pymatgen.analysis.structure_matcher import StructureMatcher
        from pymatgen.core import Structure
        from mcta.seek._gen.generation import get_standard_structure
        from mcta.seek._select.curate import merge_similar_by_fingerprint

        rdf_merge = bool(self.cfg.get("dedup_rdf", False))
        sim_t = float(self.cfg.get("dedup_sim_t", 0.2))
        matcher = StructureMatcher(ltol=0.1, stol=0.1, angle_tol=1.0,
                                   primitive_cell=True)
        total = removed = 0
        for db_path in sorted(self.workdir.rglob(DB_NAME)):
            with CifDatabase(str(db_path.parent)) as db:
                rows = db.query(stage="initial")
                if not rows:
                    continue
                groups = defaultdict(lambda: defaultdict(list))
                for r in rows:
                    try:
                        struct = Structure.from_str(r["cif_content"], fmt="cif")
                        std, _ = get_standard_structure(struct)
                        sg = int(r["sg_number"])
                        groups[std.composition.reduced_formula][sg].append(
                            (r["cif_name"], std, sg))
                    except Exception as e:  # noqa: BLE001
                        self.logger.warning("[dedup] 解析失败 %s: %s", r["cif_name"], e)
                to_remove = []
                for formula, sg_map in groups.items():
                    for sg, entries in sg_map.items():
                        unique = []
                        for name, std, sg_num in entries:
                            dup = False
                            for _, ref_std, _ in unique:
                                try:
                                    if matcher.fit(ref_std, std):
                                        dup = True
                                        break
                                except Exception:
                                    continue
                            if dup:
                                to_remove.append((sg, name))
                            else:
                                unique.append((name, std, sg_num))
                        if rdf_merge and len(unique) > 1:
                            kept, merged = merge_similar_by_fingerprint(unique, sim_t)
                            for idx, _ridx, _dist in merged:
                                to_remove.append((sg, unique[idx][0]))
                if to_remove:
                    db.update_stage_batch(to_remove, "removed")
                total += len(rows)
                removed += len(to_remove)
                self.logger.info("[dedup] %s: %d -> %d (rdf=%s)",
                                 db_path.parent.name, len(rows), len(rows) - len(to_remove),
                                 rdf_merge)
        # 若工作目录存在松散 CIF（非 DB 模式），同样调用 GEWUM dedup_main 完整移植
        loose = list(self.workdir.glob("*.cif"))
        if loose:
            self._subrun("generation", ["dedup", "-d", str(self.workdir),
                                        "-o", str(self.workdir / "0_s_cif")],
                         cwd=self.workdir)
        self.logger.info("[dedup] 完成：共 %d 条 initial，标记去重 %d 条", total, removed)

    def _step_select(self):
        """K-means medoid / HDBSCAN 选簇 — subprocess 调 select_structure.main()。"""
        dim_map = {3: "3d", 2: "2d", 1: "1d", 0: "0d"}
        args = [
            "--dim", dim_map[self.cfg["dimension"]],
            "--method", self.cfg.get("method", "medoid"),
            "--target", str(self.cfg["target_per_group"]),
            "--descriptor", self.cfg.get("descriptor", "simple"),
            "--workers", str(self.cfg["workers"]),
        ]
        self._subrun("selection", args, cwd=self.workdir)
        self.logger.info("[select] 完成")

    def _step_relax(self):
        """uMLIP 高通量弛豫。

        优先走 DB 驱动（generation/selection 已在 structures.db 里筛好 stage='initial'），
        这与 RD relax 的行为一致；没有 DB 时才退回旧的 CIF 目录逐文件跑。
        """
        from mcta.seek._calc_engine.umlip import parse_calc_spec

        calc_name, model = parse_calc_spec(self.cfg.get("calculator", "mattersim"),
                                           self.cfg.get("model"))
        calc_name = calc_name or "mattersim"
        mode = 3 if self.cfg.get("pressure", 0) > 0 else 2
        fmax = self.cfg["fmax"]
        max_steps = self.cfg["max_steps"]
        pressure = self.cfg.get("pressure", 0.0)
        device = self.cfg.get("device", "cpu")
        sched = get_scheduler(mode=self.cfg.get("mode", "local"),
                              workers=self.cfg.get("workers"))

        db_paths = sorted(self.workdir.rglob(DB_NAME))
        total = 0
        for db_path in db_paths:
            db = CifDatabase(str(db_path.parent))
            tasks = db.query_initial_tasks()
            if not tasks:
                db.close()
                continue
            self.logger.info("[relax] %s 待弛豫 %d 个", db_path.parent.name, len(tasks))
            jobs = [{
                "sg": sg, "name": name, "cif_text": cif_text,
                "calculator": calc_name, "model": model, "device": device,
                "mode": mode, "fmax": fmax, "max_steps": max_steps,
                "pressure": pressure,
            } for sg, name, cif_text in tasks]
            results = sched.map(_relax_one, jobs, desc="uMLIP 弛豫")
            records = []
            for item in results:
                sg, name, result = item[:3]
                if len(item) > 3 and item[3]:
                    self.logger.warning("[relax] SG%s/%s 失败：%s", sg, name, item[3])
                if result is None:
                    continue
                relaxed_text, energy, energy_per_atom, hp = result
                hp = hp or {}
                records.append({
                    "sg": sg, "name": name, "cif_content": relaxed_text,
                    "energy": energy, "energy_per_atom": energy_per_atom,
                    "formula": None,
                    "final_pressure": hp.get("final_pressure"),
                    "enthalpy_per_atom": hp.get("enthalpy_per_atom"),
                    "corrected_enthalpy_per_atom": hp.get("corrected_enthalpy_per_atom"),
                })
            if records:
                db.update_relaxed_batch(records)
                total += len(records)
            db.close()

        if db_paths:
            self.logger.info("[relax] 完成 %d 个（DB 驱动）", total)
            return

        # --- 兼容旧目录模式 ---
        cif_dirs = list(self.workdir.rglob("1_selected")) or list(self.workdir.rglob("0_cif"))
        if not cif_dirs:
            self.logger.warning("[relax] 找不到 structures.db 或 CIF 目录，跳过")
            return False
        relaxed_dir = self.workdir / "2_relaxed"
        relaxed_dir.mkdir(parents=True, exist_ok=True)
        cifs = list(cif_dirs[0].rglob("*.cif"))
        for cif in cifs:
            relax_args = [
                str(cif), str(relaxed_dir),
                "--mode", str(mode),
                "--fmax", str(fmax),
                "--max-steps", str(max_steps),
                "--pressure", str(pressure),
                "--calc", calc_name, "--device", device,
            ]
            if model:
                relax_args += ["--model", str(model)]
            self._subrun("relax", relax_args)
        self.logger.info("[relax] 松弛 %d 个（目录模式）", len(cifs))

    def _step_bond_check(self):
        """最小键长检查（DB 驱动，--min-bond > 0 时启用）。"""
        threshold = float(self.cfg.get("min_bond_length", 0.0) or 0.0)
        if threshold <= 0:
            self.logger.info("[bond_check] 跳过（未设置 --min-bond）")
            return False
        from mcta.seek._tools.cif_post import check_bonds
        checked, marked = check_bonds(
            self.workdir, threshold=threshold,
            log=lambda msg: self.logger.info("[bond_check] %s", msg))
        self.logger.info("[bond_check] 检查 %d 个，标记 bond_mis %d 个（阈值 %.3f Å）",
                         checked, marked, threshold)

    def _step_rank(self):
        """按能量排序，导出 ranked.csv + Top N 结构（多格式）。"""
        from pymatgen.core import Structure
        from mcta.seek.seek import write_structure

        wd = self.workdir
        rank_dir = wd / "3_ranked"
        rank_dir.mkdir(parents=True, exist_ok=True)
        # P1: 导出数量用 target_per_group(-k)，不再用 phonon_top
        top_n = int(self.cfg.get("target_per_group") or 10)
        top_dir = rank_dir / f"Top{top_n}"
        top_dir.mkdir(parents=True, exist_ok=True)

        # 兼容多个化学式目录：汇总 workdir 下所有 structures.db
        rows = []
        for db_path in sorted(self.workdir.rglob(DB_NAME)):
            db = CifDatabase(str(db_path.parent))
            rows.extend(db.query_relaxed_for_post())
            db.close()
        rows.sort(key=lambda r: r.get("energy_per_atom", 1e9))

        csv_path = rank_dir / "ranked.csv"
        header = ["rank", "name", "formula", "sg", "sg_number",
                  "n_atoms", "energy_ev", "energy_per_atom_ev",
                  "ehull_ev_per_atom", "ehull_bin", "ph_stable"]
        with open(csv_path, "w", newline="", encoding="utf-8") as f:
            w = csv.writer(f)
            w.writerow(header)
            for i, r in enumerate(rows, 1):
                n_atoms = r.get("n_atoms")
                if n_atoms in (None, ""):
                    try:
                        n_atoms = len(Structure.from_str(r["cif_content"], fmt="cif"))
                    except Exception:  # noqa: BLE001
                        n_atoms = "?"
                w.writerow([i, r.get("cif_name", "?"),
                            r.get("formula", "?"),
                            r.get("sg") or r.get("sg_number", "?"),
                            r.get("sg_number", "?"),
                            n_atoms,
                            r.get("energy", "?"),
                            r.get("energy_per_atom", "?"),
                            r.get("ehull", ""),
                            "",  # ehull_bin 等 ehull 阶段填
                            ""])  # ph_stable 等 phonon 阶段填

        # 导出 Top N 结构（CLI 指定的格式）
        fmts = [f.strip() for f in self.cfg["format"].split(",") if f.strip()]
        for i, r in enumerate(rows[:top_n], 1):
            try:
                struct = Structure.from_str(r["cif_content"], fmt="cif")
            except Exception as e:
                self.logger.warning("Top%d 解析 CIF 失败: %s", i, e)
                continue
            base = r.get("cif_name", f"rank{i}").replace(".cif", "")
            fmts_lower = [f.lower() for f in fmts]  # P1: 大小写归一化（POSCAR/poscar 都识别）
            if "cif" in fmts_lower:
                write_structure(struct, top_dir / f"{base}.cif")
            if "poscar" in fmts_lower:
                write_structure(struct, top_dir / f"{base}.vasp")
            if "json" in fmts_lower:
                (top_dir / f"{base}.json").write_text(
                    json.dumps(struct.as_dict(), indent=2), encoding="utf-8")
            if "xyz" in fmts_lower:
                write_structure(struct, top_dir / f"{base}.xyz")

        # P4: 目录名用实际导出数量（CIF 解析失败可能少于 top_n）
        actual = len(list(top_dir.glob("*.vasp"))) + len(list(top_dir.glob("*.cif")))
        if actual < top_n and actual > 0:
            new_dir = rank_dir / f"Top{actual}"
            if not new_dir.exists():
                top_dir.rename(new_dir)
                top_dir = new_dir
        self.logger.info("[rank] %d 个结构排序，Top %d 导出到 %s",
                         len(rows), actual, top_dir)

    def _step_ehull(self):
        """形成能 / E_above_hull 计算（对应 RD --mode Ehull）。

        输入是 _step_rank 产出的 ranked.csv（含 formula / energy / energy_per_atom），
        复用 scripts/energy.py 的计算核心（该函数是 Ehull_compatibility 的移植）：
          1. 从 ranked.csv 生成能量输入 0_final_result_tot.txt；
          2. 标准模式用 MP 参考（离线 mp_data_path 或在线 api_key），
             --self-hull 模式仅凭输入数据自建凸包；
          3. 把 formation_energy / e_above_hull 回填 ranked.csv，按 ehull 重排序，
             另写 Hull_result.csv（供后续 viz / phonon 使用）。
        """
        if self.cfg.get("no_ehull"):
            self.logger.info("[ehull] 跳过（--no-ehull）")
            return False  # P3: 跳过不记录 done
        csv_path = self.workdir / "3_ranked" / "ranked.csv"
        if not csv_path.is_file():
            self.logger.warning("[ehull] ranked.csv 不存在，跳过")
            return False

        import csv as _csv
        with open(csv_path, newline="", encoding="utf-8") as f:
            rows = list(_csv.DictReader(f))
        if not rows:
            self.logger.warning("[ehull] ranked.csv 为空，跳过")
            return False

        # 1. 生成能量输入（约定的三列格式）
        ehull_input = self.workdir / "0_final_result_tot.txt"
        with open(ehull_input, "w", newline="", encoding="utf-8") as f:
            w = _csv.writer(f)
            w.writerow(["Chemical_Formula", "Energy_per_Atom_eV", "Total_Energy_eV"])
            for r in rows:
                w.writerow([r.get("formula", ""),
                            r.get("energy_per_atom_ev", ""),
                            r.get("energy_ev", "")])

        # 2. 参考源判定：self-hull 不需要 MP；标准模式要有离线库或在线 key
        self_hull = bool(self.cfg.get("self_hull", False))
        mp_path = self.cfg.get("mp_data_path")
        mp_path = str(mp_path) if mp_path else None
        # 文件不存在时一律视为无离线库：否则 get_self_hull 会尝试用 ijson
        # 流式读取一个不存在/占位的 mp2020.json 而报错。
        if mp_path and not Path(mp_path).is_file():
            mp_path = None
        has_mp = bool(mp_path) or bool(self.cfg.get("mp_api_key"))
        if not self_hull and not has_mp:
            self.logger.warning(
                "[ehull] 无 MP 参考（mp2020.json 不存在且无 MP_API_KEY），"
                "跳过形成能计算；可用 --offline self 仅凭输入数据自建凸包")
            return False

        # self-hull 必须有纯元素端点（或 --element-dir / 离线 MP 库），
        # 否则 PhaseDiagram 会抛 "Missing terminal entries"。提前给出可操作提示。
        if self_hull and not self.cfg.get("element_dir") and not mp_path:
            try:
                from pymatgen.core import Composition
                pure = any(
                    len(Composition(r.get("Chemical_Formula", "")).elements) == 1
                    for r in rows if r.get("Chemical_Formula")
                )
            except Exception:  # noqa: BLE001
                pure = False
            if not pure:
                self.logger.warning(
                    "[ehull] self-hull 需要纯元素端点，但输入结构全是化合物；"
                    "已跳过形成能计算。可用 --element-dir <目录>（内含 Na.cif / Cl.cif 等，"
                    "以同一 uMLIP 弛豫）提供元素参考，或在输入中包含纯元素结构，"
                    "或提供离线 MP 数据（--mp-data mp2020.json）")
                return False

        from mcta.seek._calc_engine import ehull as energy_mod
        try:
            if self_hull:
                df = energy_mod.get_self_hull(
                    file_path=str(ehull_input), mp_data_path=mp_path,
                    use_compatibility=bool(self.cfg.get("use_compatibility", False)),
                    element_dir=self.cfg.get("element_dir"),
                    calculator=self.cfg.get("calculator"),
                    model=self.cfg.get("model"),
                    device=self.cfg.get("device", "cpu"))
            else:
                df = energy_mod.get_above_hull_and_formation_energy(
                    file_path=str(ehull_input),
                    mp_api_key=self.cfg.get("mp_api_key") or None,
                    mp_data_path=mp_path,
                    use_compatibility=bool(self.cfg.get("use_compatibility", False)))
        except Exception as e:  # noqa: BLE001
            self.logger.error("[ehull] 计算失败：%s: %s", type(e).__name__, e)
            return False

        # 3. 回填 ranked.csv：按 Chemical_Formula 对齐（同名化学式可能多条，按顺序取）
        hull_by_formula = {}
        if hasattr(df, "iterrows"):
            for _, r in df.iterrows():
                key = str(r.get("Chemical_Formula", "")).strip()
                hull_by_formula.setdefault(key, []).append(
                    (r.get("e_above_hull"), r.get("formation_energy_per_atom")))
        seen = {}
        for r in rows:
            key = str(r.get("formula", "")).strip()
            idx = seen.get(key, 0)
            seen[key] = idx + 1
            vals = hull_by_formula.get(key, [])
            if idx < len(vals):
                eh, fe = vals[idx]
                r["ehull_ev_per_atom"] = "" if eh is None else eh
                r["formation_energy_per_atom"] = "" if fe is None else fe
                r["ehull_bin"] = "1" if (eh is not None and float(eh) <=
                                          float(self.cfg.get("ehull_threshold", 0.05))) else "0"

        # 按 ehull 从小到大重排（无 ehull 的排末尾）
        def _ehull_key(r):
            v = r.get("ehull_ev_per_atom", "")
            try:
                return (0, float(v))
            except (TypeError, ValueError):
                return (1, 0.0)

        rows.sort(key=_ehull_key)
        fieldnames = list(rows[0].keys())
        with open(csv_path, "w", newline="", encoding="utf-8") as f:
            w = _csv.DictWriter(f, fieldnames=fieldnames)
            w.writeheader()
            w.writerows(rows)
        hull_out = self.workdir / "Hull_result.csv"
        df.to_csv(hull_out, index=False)

        n_ok = sum(1 for r in rows if r.get("ehull_ev_per_atom") not in ("", None))
        self.logger.info("[ehull] 完成：%d/%d 个结构得到 ehull，结果 %s",
                         n_ok, len(rows), hull_out.name)

        if self.cfg.get("phase") and hull_out.is_file():
            try:
                from mcta.seek._calc_engine.ehull import plot_phase_diagram
                phase_mp = self.cfg.get("mp_data_path")
                phase_mp = str(phase_mp) if phase_mp and Path(phase_mp).is_file() else None
                out_png = _phase_out_path(self.cfg, self.workdir)
                out_png.parent.mkdir(parents=True, exist_ok=True)
                png = plot_phase_diagram(str(hull_out), mp_data=phase_mp,
                                         output=str(out_png))
                self.logger.info("[ehull] 凸包相图：%s", png)
            except Exception as e:  # noqa: BLE001
                self.logger.warning("[ehull] 相图绘制失败：%s: %s", type(e).__name__, e)

    def _step_phonon(self):
        # P2: --no-plot 也跳过 phonon（phonon 图属于可视化）
        if self.cfg.get("no_viz") or self.cfg.get("no_phonon") \
           or int(self.cfg.get("phonon_top", 0) or 0) <= 0:
            self.logger.info("[phonon] 跳过（--no-plot 或 --phonon-top 0）")
            return False  # P3: 跳过不记录 done
        from mcta.seek._calc_engine.phonon import compute_phonon
        # P4: 找到实际 Top 目录（可能是 Top{actual} 而非 Top{phonon_top}）
        rank_base = self.workdir / "3_ranked"
        top_dirs = sorted(rank_base.glob("Top*"))
        top_dir = top_dirs[0] if top_dirs else rank_base / f"Top{self.cfg.get('target_per_group', 10)}"
        # _step_rank 按 -F/--formats 导出，默认 poscar；这里收集 ASE 可读的全部格式
        # （json 为 pymatgen 字典，ASE 无法直接 read，故不含）。
        struct_files = sorted({
            p for pat in ("*.cif", "*.poscar", "*.vasp", "*.xyz", "POSCAR")
            for p in top_dir.glob(pat) if p.is_file()
        })
        if not struct_files:
            self.logger.warning(
                "[phonon] %s 下没有可计算的结构文件（当前导出格式 %s）；"
                "请用 -F 包含 cif/poscar/xyz 后再运行声子步骤",
                top_dir, self.cfg.get("format"))
            return False
        # 声子谱图直接落在 Top*/phonon/，用结构文件名区分；中间文件放临时目录
        phonon_dir = top_dir / "phonon"
        phonon_dir.mkdir(parents=True, exist_ok=True)
        n_stable = 0
        for struct_file in struct_files:
            png_name = f"{struct_file.stem}_phonon_band.png"
            if (phonon_dir / png_name).exists():
                png_name = (f"{struct_file.stem}_{struct_file.suffix.lstrip('.').lower()}"
                            f"_phonon_band.png")
            output_png = phonon_dir / png_name
            try:
                with tempfile.TemporaryDirectory(prefix=".ph-work-", dir=str(phonon_dir)) as tmp_dir:
                    has_imag, _ = compute_phonon(
                        cif_file=str(struct_file),
                        work_directory=tmp_dir,
                        output_png=str(output_png),
                        model_path=self.cfg.get("model") or "MatterSim-v1.0.0-5M.pth",
                        device=self.cfg.get("device", "cpu"),
                        supercell_matrix=self.cfg["supercell"],
                        calculator=self.cfg.get("calculator"),
                    )
                stable = not has_imag
                if stable:
                    n_stable += 1
                    self.logger.info("[phonon] %s 动力学稳定", struct_file.stem)
                else:
                    self.logger.info("[phonon] %s 有虚频，不稳定", struct_file.stem)
            except Exception as e:
                self.logger.warning("[phonon] %s 失败: %s", struct_file.stem, e)
        self.logger.info("[phonon] Top %d 中 %d 个动力学稳定", len(struct_files), n_stable)

    def _step_viz(self):
        if self.cfg.get("viz") is False or self.cfg.get("no_viz"):
            self.logger.info("[viz] 跳过（--no-plot）")
            return False  # P3: 跳过不记录 done
        from mcta.seek.config import generate_all
        generate_all(self.workdir)
        self.logger.info("[viz] 图表生成到 %s", self.workdir / "viz")

    # --- manifest ---
    def _write_manifest(self):
        db_paths = sorted(self.workdir.rglob(DB_NAME))
        counts = {}
        for db_path in db_paths:
            db = CifDatabase(str(db_path.parent))
            for stage, n in db.stats().get("stages", {}).items():
                counts[stage] = counts.get(stage, 0) + int(n)
            db.close()
        elapsed = time.time() - self._start
        manifest = {
            "package": self.cfg["package"],
            "tool": "mt.srss",
            "tool_version": _version(),
            "created_at": datetime.now(timezone.utc).isoformat(),
            "seek_style": True,
            "config": {
                k: v for k, v in self.cfg.items()
                if k not in ("workroot", "workdir", "cache_root", "mp_api_key")
            },
            "counts": counts,
            "run": {
                "workers": self.cfg["workers"],
                "duration_s": round(elapsed, 1),
            },
        }
        (self.workdir / "manifest.json").write_text(
            json.dumps(manifest, indent=2, ensure_ascii=False, default=str), encoding="utf-8")
        self.logger.info("[manifest] 写入 manifest.json")

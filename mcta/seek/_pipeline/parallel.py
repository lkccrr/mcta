"""并行度探测与本地调度（mt.sqs / mt.srss 共用）。

只依赖标准库，导入无副作用；线程池/进程池按需惰性创建。
``--mode slurm`` 在 SLURM 作业内改用 ``srun`` 派发，作业外自动退回本地并行。
"""
from __future__ import annotations
import logging

logger = logging.getLogger(__name__)


import os
import re
import sys
from concurrent.futures import ProcessPoolExecutor
from typing import Any, Callable, Iterable


def _pos_int(value) -> int | None:
    try:
        n = int(value)
        return n if n > 0 else None
    except (TypeError, ValueError):
        return None


def _slurm_cpu_limit() -> int | None:
    """SLURM 分配给本作业/步骤的 CPU 核数上限（不在 SLURM 中返回 None）。

    不能只看 SLURM_CPUS_PER_TASK：``--ntasks-per-node=32 --cpus-per-task=1``
    的作业实际有 32 核，若仅以 CPT=1 为上限会退化为串行。综合
    SLURM_JOB_CPUS_PER_NODE（支持 ``32(x2)`` 记法）与
    SLURM_NTASKS/SLURM_NPROCS × SLURM_CPUS_PER_TASK；在 srun 步骤内
    再由 sched_getaffinity 收敛到步骤实际绑核范围，避免超订。
    """
    env = os.environ
    if not (env.get("SLURM_JOB_ID") or env.get("SLURM_STEP_ID")):
        return None
    cpt = _pos_int(env.get("SLURM_CPUS_PER_TASK")) or 1
    limits = [cpt]
    jcpn = env.get("SLURM_JOB_CPUS_PER_NODE", "")
    m = re.match(r"\s*(\d+)", jcpn or "")
    if m:
        limits.append(int(m.group(1)))
    ntasks = _pos_int(env.get("SLURM_NTASKS")) or _pos_int(env.get("SLURM_NPROCS"))
    if ntasks:
        limits.append(ntasks * cpt)
    return max(limits) if limits else None


def _auto_workers() -> int:
    """探测可用 CPU 核数，并受 SLURM 分配核数限制。

    优先用 sched_getaffinity（容器/绑核场景下比 cpu_count 准），
    不可用时退回 multiprocessing.cpu_count()。SLURM 作业里以该作业
    实际分配的核数为上限（含多任务 × 每任务核数），默认即可跑满。
    """
    try:
        n = max(1, len(os.sched_getaffinity(0)))
    except AttributeError:  # Windows / macOS 无 sched_getaffinity
        import multiprocessing
        n = multiprocessing.cpu_count() or 4
    slurm = _slurm_cpu_limit()
    if slurm:
        n = min(n, slurm)
    return max(1, n)


def _worker_init() -> None:
    """每个子进程仅用 1 个 BLAS/torch 线程，避免 workers × 线程数超订。"""
    for key in ("OMP_NUM_THREADS", "MKL_NUM_THREADS", "OPENBLAS_NUM_THREADS",
                "NUMEXPR_NUM_THREADS", "VECLIB_MAXIMUM_THREADS"):
        os.environ[key] = "1"
    if "torch" in sys.modules:
        try:
            sys.modules["torch"].set_num_threads(1)
        except Exception:  # noqa: BLE001
            logger.debug("忽略异常：_worker_init", exc_info=True)


class LocalParallel:
    """multiprocessing 并行，和 SLURM 分配核数自动适配。"""

    def __init__(self, workers: int | None = None):
        if workers is None:
            self.workers = _auto_workers()
        else:
            self.workers = max(1, int(workers))
            slurm = _slurm_cpu_limit()
            if slurm:
                self.workers = min(self.workers, slurm)

    def map(self, fn: Callable, items: Iterable, desc: str = "") -> list[Any]:
        """并行映射；只有 items 很多时才开 Pool，否则串行（省进程开销）。"""
        items = list(items)
        if len(items) == 0:
            return []
        if len(items) <= max(2, self.workers // 4):
            return [fn(it) for it in items]
        # Python 3.14 起默认用 forkserver，在部分 SSH/受限环境下起不来
        # （OSError: Errno 22）。有 fork 就用它（与旧版行为一致），
        # 没有（Windows）则退回默认上下文。
        try:
            import multiprocessing as _mp
            ctx = _mp.get_context("fork")
        except ValueError:
            ctx = None
        with ProcessPoolExecutor(max_workers=self.workers, mp_context=ctx,
                                 initializer=_worker_init) as ex:
            if desc:
                from tqdm import tqdm
                return list(tqdm(ex.map(fn, items), total=len(items), desc=desc))
            return list(ex.map(fn, items))


def _in_slurm() -> bool:
    """当前是否在 SLURM 作业里，且 srun 可用。"""
    if not os.environ.get("SLURM_JOB_ID"):
        return False
    try:
        import shutil
        return shutil.which("srun") is not None
    except Exception:  # noqa: BLE001
        return False


class SlurmParallel(LocalParallel):
    """SLURM 模式：用 `srun` 派发任务，让 SLURM 负责节点与核的分配。

    * 已在 SLURM 作业里（有 ``SLURM_JOB_ID`` 且能找到 ``srun``）：
      任务按 ``workers`` 轮询分块，并发提交多条 ``srun --ntasks=1``，
      每块处理完把结果回传，最终按原顺序返回；
    * 不在 SLURM 作业里（本地机器 / 交互式 shell）：自动退回本地进程池，
      与 ``--mode local`` 行为一致，不会因为没有 srun 而失败。
    """

    def map(self, fn: Callable, items: Iterable, desc: str = "") -> list[Any]:
        items = list(items)
        if not items:
            return []
        if not _in_slurm():
            return super().map(fn, items, desc)
        try:
            return self._map_srun(fn, items, desc)
        except Exception as e:  # noqa: BLE001
            if desc:
                print(f"[slurm] srun 派发失败（{type(e).__name__}: {e}），"
                      f"退回本地并行", file=sys.stderr)
            return super().map(fn, items, desc)

    def _map_srun(self, fn: Callable, items: list, desc: str) -> list[Any]:
        import pickle
        import shutil
        import subprocess
        import tempfile
        from concurrent.futures import ThreadPoolExecutor, as_completed

        # 每个 srun 步骤处理一块任务（避免每个 item 都起一次 srun 的开销）。
        runner = (
            "import pickle, sys\n"
            "fn, tasks = pickle.load(open(sys.argv[1], 'rb'))\n"
            "res = [(idx, fn(item)) for idx, item in tasks]\n"
            "open(sys.argv[2], 'wb').write(pickle.dumps(res))\n"
        )
        n_jobs = max(1, min(self.workers, len(items)))
        # 轮询分块而非连续切片：各块耗时更均衡，块内记录原下标用于恢复顺序。
        chunks = [[(i, items[i]) for i in range(k, len(items), n_jobs)]
                  for k in range(n_jobs)]
        tmpdir = tempfile.mkdtemp(prefix="mcta_srun_")
        results: list[Any] = [None] * len(items)

        cpus_per_step = max(1, self.workers // max(1, n_jobs))
        step_env = os.environ.copy()
        for key in ("OMP_NUM_THREADS", "MKL_NUM_THREADS", "OPENBLAS_NUM_THREADS",
                    "NUMEXPR_NUM_THREADS", "VECLIB_MAXIMUM_THREADS"):
            step_env[key] = "1"

        def _launch(job_id: int, tasks: list):
            task_file = os.path.join(tmpdir, f"task_{job_id}.pkl")
            out_file = task_file + ".out"
            with open(task_file, "wb") as fh:
                pickle.dump((fn, tasks), fh)
            cmd = ["srun", "--ntasks=1", "--ntasks-per-node=1",
                   "--cpus-per-task=" + str(cpus_per_step),
                   sys.executable, "-c", runner, task_file, out_file]
            subprocess.run(cmd, check=True, env=step_env)
            with open(out_file, "rb") as fh:
                return pickle.load(fh)

        done = 0
        try:
            with ThreadPoolExecutor(max_workers=n_jobs) as pool:
                futures = [pool.submit(_launch, j, chunk)
                           for j, chunk in enumerate(chunks)]
                for fut in as_completed(futures):
                    for idx, value in fut.result():
                        results[idx] = value
                    done += 1
                    if desc:
                        print(f"[slurm] {desc} {done}/{n_jobs} 批",
                              file=sys.stderr)
        finally:
            shutil.rmtree(tmpdir, ignore_errors=True)
        return results


def get_scheduler(mode: str = "local", workers: int | None = None):
    """返回并行调度器；``mode="slurm"`` 走 SlurmParallel，其余走本地。"""
    if mode == "slurm":
        return SlurmParallel(workers)
    return LocalParallel(workers)

"""并行度探测与本地调度（mt.sqs / mt.srss 共用）。

只依赖标准库，导入无副作用；线程池/进程池按需惰性创建。
``--mode slurm`` 在 SLURM 作业内改用 ``srun`` 派发，作业外自动退回本地并行。
"""
from __future__ import annotations

import os
import sys
from concurrent.futures import ProcessPoolExecutor
from typing import Any, Callable, Iterable


def _auto_workers() -> int:
    """探测可用 CPU 核数，并受 SLURM_CPUS_PER_TASK 限制。

    优先用 sched_getaffinity（容器/绑核场景下比 cpu_count 准），
    不可用时退回 multiprocessing.cpu_count()。SLURM 作业里以
    SLURM_CPUS_PER_TASK 为上限，避免超订。
    """
    try:
        n = max(1, len(os.sched_getaffinity(0)))
    except AttributeError:  # Windows / macOS 无 sched_getaffinity
        import multiprocessing
        n = multiprocessing.cpu_count() or 4
    slurm = os.environ.get("SLURM_CPUS_PER_TASK")
    if slurm:
        try:
            n = min(n, max(1, int(slurm)))
        except ValueError:
            pass
    return max(1, n)


class LocalParallel:
    """multiprocessing 并行，和 SLURM_CPUS_PER_TASK 自动适配。"""

    def __init__(self, workers: int | None = None):
        if workers is None:
            self.workers = _auto_workers()
        else:
            self.workers = max(1, int(workers))
            slurm = os.environ.get("SLURM_CPUS_PER_TASK")
            if slurm:
                try:
                    self.workers = min(self.workers, max(1, int(slurm)))
                except ValueError:
                    pass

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
        with ProcessPoolExecutor(max_workers=self.workers, mp_context=ctx) as ex:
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

        def _launch(job_id: int, tasks: list):
            task_file = os.path.join(tmpdir, f"task_{job_id}.pkl")
            out_file = task_file + ".out"
            with open(task_file, "wb") as fh:
                pickle.dump((fn, tasks), fh)
            cmd = ["srun", "--ntasks=1", "--ntasks-per-node=1",
                   sys.executable, "-c", runner, task_file, out_file]
            subprocess.run(cmd, check=True)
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

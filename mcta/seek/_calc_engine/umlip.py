"""统一 uMLIP 计算器工厂（mattersim / dpa3）。

`mt.sqs --hull --calc ...`、`mt.srss --model ...` 与结构弛豫共用这里的入口。
依赖全部惰性导入：只装 mattersim 时 dpa3 分支不会报错，反之亦然。

MatterSim 权重缺失时按需从 GitHub 获取；DPA 系列（DPA3/DPA4）通过
``dp pretrained download <MODEL>`` 获取（含 3 个国内/海外源与 SHA256 校验），
支持注册表模型名（如 ``DPA-3.1-3M``）或本地 ``.pt``/``.pth``/``.pt2`` 路径。
"""
from __future__ import annotations
import logging

logger = logging.getLogger(__name__)


import os
from pathlib import Path
import re

SUPPORTED = ("mattersim", "dpa3")


def ensure_torch_jit_shim() -> None:
    """PyTorch 2.6+ / torch_geometric 与 mattersim 的兼容垫片。"""
    try:
        import torch
    except ImportError:
        return
    if not hasattr(torch.jit, "script"):
        torch.jit.script = lambda fn, *args, **kwargs: fn


def parse_calc_spec(spec=None, model=None):
    """把 ``--calc`` / ``--model`` 归一成 ``(calc, model)``。

    支持以下写法：
      * ``--calc mattersim``、``--calc dpa3``
      * ``--calc dpa3:/path/to/model.pth``
      * ``--calc mattersim --model mattersim-v1.0.0-1M``
      * 旧写法 ``-m mattersim-v1.0.0-1M``（自动识别为 mattersim）
    """
    try:
        from mcta.seek._calc_engine import model_fetch
        dpa_name = model_fetch.canonical_name(model)
    except Exception:  # noqa: BLE001
        dpa_name = None

    if spec is None or str(spec).strip() == "":
        if model is None:
            return None, None
        if dpa_name:
            return "dpa3", dpa_name
        return parse_calc_spec(model, None)

    text = str(spec).strip()
    if text.lower() == "none":
        return None, model

    m = re.match(r"^(mattersim|dpa3)\s*[:=]\s*(.+)$", text, re.I)
    if m:
        calc_name, model_path = m.group(1).lower(), m.group(2).strip()
        try:
            from mcta.seek._calc_engine import model_fetch
            canonical = model_fetch.canonical_name(model_path)
            if canonical:
                model_path = canonical
        except Exception:  # noqa: BLE001
            logger.debug("忽略异常：parse_calc_spec", exc_info=True)
        return calc_name, model_path

    low = text.lower()
    if low in SUPPORTED:
        return low, dpa_name or model
    if low.startswith("mattersim") or ("mattersim" in low and low.endswith((".pth", ".pt"))):
        return "mattersim", model or text
    if "dpa3" in low or ("dpa" in low and low.endswith((".pth", ".pt", ".pt2"))):
        return "dpa3", model or text
    try:
        from mcta.seek._calc_engine import model_fetch
        canonical = model_fetch.canonical_name(text)
        if canonical:
            return "dpa3", canonical
    except Exception:  # noqa: BLE001
        logger.debug("忽略异常：parse_calc_spec", exc_info=True)
    raise ValueError(f"无法识别的 uMLIP 计算器：{spec}（可选 {', '.join(SUPPORTED)}）")


def availability(name: str) -> dict:
    """只检查依赖是否可导入，不加载模型权重。"""
    name = (name or "").lower()
    if name == "mattersim":
        ensure_torch_jit_shim()
        try:
            __import__("mattersim.forcefield")
            return {"available": True, "name": name}
        except Exception as e:  # noqa: BLE001
            return {"available": False, "name": name,
                    "error": f"mattersim 导入失败：{type(e).__name__}: {e}"}
    if name == "dpa3":
        errors = []
        for mod in ("deepmd.calculator", "deepmd.pt.utils.ase_calc"):
            try:
                __import__(mod, fromlist=["DP"])
                return {"available": True, "name": name}
            except Exception as e:  # noqa: BLE001
                errors.append(f"{mod}: {type(e).__name__}: {e}")
        return {"available": False, "name": name,
                "error": "DPA3 需要 deepmd-kit（pip install 'deepmd-kit[torch]>=3.1'）；"
                         + "；".join(errors)}
    return {"available": False, "name": name, "error": f"未知计算器：{name}"}


def _model_candidates(model) -> list:
    if model is None:
        return [None]
    text = str(model).strip()
    out = [text]
    if text and not text.lower().endswith((".pth", ".pt", ".ckpt")):
        out.append(text + ".pth")
        # 大小写别名：mattersim-v1.0.0-1M ↔ MatterSim-v1.0.0-1M.pth
        if text[:1].islower():
            out.append(text[0].upper() + text[1:] + ".pth")
    seen, uniq = set(), []
    for x in out:
        if x not in seen:
            seen.add(x)
            uniq.append(x)
    return uniq


def build_calculator(name: str, model=None, device: str = "cpu"):
    """构建一个 ASE Calculator。"""
    name = (name or "").lower()
    if name not in SUPPORTED:
        raise ValueError(f"不支持的 uMLIP：{name}（可选 {', '.join(SUPPORTED)}）")

    if name == "mattersim":
        ensure_torch_jit_shim()
        # 缺失权重时按需从 GitHub 仓库获取（本地已有则完全不联网）
        try:
            from mcta.seek._calc_engine import model_fetch
            model = model_fetch.resolve_model_arg("mattersim", model)
        except Exception:  # noqa: BLE001  下载模块异常不应阻断已有本地模型
            logger.debug("忽略异常：build_calculator", exc_info=True)
        try:
            from mattersim.forcefield import MatterSimCalculator
        except ImportError:
            from mattersim.forcefield.potential import MatterSimCalculator
        candidates = _model_candidates(model)
        # MatterSimCalculator 在显式权重路径不存在时会静默回退到内置默认权重，
        # 因此这里先校验显式指定的模型确实存在，避免“换模型”变成无声降级。
        if model is not None and not any(
            c is None or Path(str(c)).expanduser().is_file() for c in candidates
        ):
            raise ValueError(
                f"找不到 MatterSim 模型文件：{model}"
                f"（候选：{', '.join(str(c) for c in candidates)}）"
            )
        errors = []
        for candidate in candidates:
            if candidate is None:
                factories = [lambda: MatterSimCalculator(device=device)]
            else:
                factories = [
                    lambda c=candidate: MatterSimCalculator(load_path=c, device=device),
                    lambda c=candidate: MatterSimCalculator(model_path=c, device=device),
                    lambda c=candidate: MatterSimCalculator(model=c, device=device),
                ]
            for make in factories:
                try:
                    return make()
                except Exception as e:  # noqa: BLE001  不同版本签名不同
                    errors.append(f"{candidate or '<default>'}: {type(e).__name__}: {e}")
        raise RuntimeError("MatterSim 计算器创建失败：" + "；".join(errors[:4]))

    # dpa3 —— DeePMD-kit 3.x 的 ASE 接口（覆盖 DPA3 / DPA4 预训练模型）
    requested = model
    if model is None:
        raise ValueError("DPA3 需要 --model 指向 dp pretrained 模型名（如 DPA-3.1-3M，"
                         "由 `dp pretrained download DPA-3.1-3M` 获取）或本地模型路径")
    # 预训练名缺失时按需调用 dp pretrained download（本地已有则完全不联网）
    try:
        from mcta.seek._calc_engine import model_fetch
        model = model_fetch.ensure_dpa_pretrained(model)
    except Exception:  # noqa: BLE001
        logger.debug("忽略异常：build_calculator", exc_info=True)
    if model is None:
        raise RuntimeError(f"无法获取 DPA 模型：{requested}")

    try:
        from deepmd.calculator import DP as DPCalculator
    except ImportError:
        try:
            from deepmd.pt.utils.ase_calc import DPCalculator
        except ImportError as e:
            raise RuntimeError(
                "DPA3 需要 deepmd-kit：pip install 'deepmd-kit[torch]>=3.1'"
            ) from e
    head = os.environ.get("MT_DPA_HEAD", "").strip() or None
    errors = []
    for kw in ([{"head": head}] if head else []) + [{}]:
        for make in (
            lambda kw=kw: DPCalculator(model=model, device=device, **kw),
            lambda kw=kw: DPCalculator(model=model, **kw),
            lambda kw=kw: DPCalculator(model, **kw),
        ):
            try:
                return make()
            except Exception as e:  # noqa: BLE001
                msg = str(e)
                errors.append(f"{type(e).__name__}: {msg}")
                if "Head must be set for multitask model" in msg:
                    try:
                        from mcta.seek._calc_engine import model_fetch
                        auto = model_fetch.pick_multitask_head(msg)
                    except Exception:  # noqa: BLE001
                        auto = None
                    if auto and auto != kw.get("head"):
                        return DPCalculator(model=model, head=auto, device=device)
    raise RuntimeError("DPA3 计算器创建失败：" + "；".join(errors[:3]))


def _natural_key(text):
    return [int(x) if x.isdigit() else x.lower()
            for x in re.split(r"(\d+)", str(text))]


def _energy_job(job: dict) -> dict:
    """单结构能量任务；在子进程中重新构建计算器，避免跨进程传模型。"""
    path = job["path"]
    try:
        from mcta.seek.seek import read_atoms, write_atoms
        from pymatgen.core import Composition

        atoms = read_atoms(path)
        calc = build_calculator(job["calc"], job.get("model"), job.get("device", "cpu"))
        atoms.calc = calc

        if job.get("relax"):
            from ase.filters import UnitCellFilter
            from ase.optimize import BFGS, LBFGS

            real_atoms = atoms
            mode = int(job.get("mode", 2))
            pressure = float(job.get("pressure", 0.0))
            if mode == 1:
                dyn = BFGS(real_atoms)
            elif mode == 2:
                ucf = UnitCellFilter(real_atoms, mask=[True, True, True,
                                                       False, False, False])
                dyn = LBFGS(ucf)
            elif mode == 3:
                ucf = UnitCellFilter(real_atoms,
                                     scalar_pressure=pressure / 160.21766208)
                dyn = LBFGS(ucf)
            else:
                raise ValueError(f"未知弛豫模式：{mode}（应为 1/2/3）")
            dyn.run(fmax=float(job.get("fmax", 0.05)),
                    steps=int(job.get("max_steps", 200)))
            atoms = real_atoms

        energy = float(atoms.get_potential_energy())
        symbols = [str(s) for s in atoms.get_chemical_symbols()]
        counts = {s: symbols.count(s) for s in set(symbols)}
        comp = Composition(counts)
        row = {
            "Chemical_Formula": comp.formula.replace(" ", ""),
            "Energy_per_Atom_eV": round(energy / max(1, len(atoms)), 8),
            "Total_Energy_eV": round(energy, 8),
            "Structure_Path": path,
            "Relaxed_Structure_Path": "",
        }
        if job.get("relax") and job.get("out_dir"):
            out_dir = Path(job["out_dir"])
            out_dir.mkdir(parents=True, exist_ok=True)
            out_path = out_dir / (Path(path).stem + "_relaxed.cif")
            write_atoms(atoms, str(out_path))
            row["Relaxed_Structure_Path"] = str(out_path)
        return {"ok": True, "row": row}
    except Exception as e:  # noqa: BLE001
        return {"ok": False, "path": path, "error": f"{type(e).__name__}: {e}"}


def compute_energies(paths, calc, model=None, device="cpu", relax=False,
                     fmax=0.05, max_steps=200, mode=2, pressure=0.0,
                     workers=None, out_dir=None, scheduler_mode="local"):
    """批量计算结构能量，返回 ``(rows, errors)``。"""
    from mcta.seek._pipeline.parallel import get_scheduler

    paths = sorted((str(p) for p in paths), key=_natural_key)
    jobs = [{
        "path": p, "calc": calc, "model": model, "device": device,
        "relax": bool(relax), "fmax": fmax, "max_steps": max_steps,
        "mode": mode, "pressure": pressure, "out_dir": out_dir,
    } for p in paths]
    sched = get_scheduler(mode=scheduler_mode, workers=workers)
    results = sched.map(_energy_job, jobs, desc="uMLIP 能量计算")
    rows, errors = [], []
    for result in results:
        if result.get("ok"):
            rows.append(result["row"])
        else:
            errors.append(f"{result.get('path', '?')}: {result.get('error', '?')}")
    return rows, errors

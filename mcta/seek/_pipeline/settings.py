"""配置解析：默认值、工作根/缓存路径、化学计量解析与 YAML 加载（mt.srss 子模块）。"""
from __future__ import annotations

import logging
import os
import re
from pathlib import Path

from mcta.seek._pipeline.parallel import LocalParallel, _auto_workers


logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')


try:
    import yaml as _yaml
except ImportError:
    _yaml = None


DB_NAME = "structures.db"
ARCHIVE_NAME = "structures.zip"


DEFAULTS = {
    "dimension": 3,
    "per_group": 200,
    "target_per_group": 50,
    "method": "medoid",
    "descriptor": "simple",
    "model": "mattersim-v1.0.0-1M",
    "calculator": "mattersim",
    "device": "cpu",
    "fmax": 0.05,
    "max_steps": 200,
    "pressure": 0.0,
    "ehull_threshold": 0.05,
    "phonon_top": 0,  # P5: 默认 0（不跑声子）；--phonon-top 不带数字时为 10
    "supercell": [2, 2, 2],
    "workers": None,
    "format": "poscar",
    "viz": True,
    "no_ehull": False,
    "self_hull": False,      # 仅凭输入结构自建凸包（RD --mode Ehull --self-hull）
    "use_compatibility": False,  # MP2020 能量兼容修正（--compat）
    "element_dir": None,     # self-hull 元素参考 CIF 目录
    "phase": False,          # 绘制形成能凸包相图
    "phase_out": None,       # 相图输出文件（默认 <workdir>/phase_diagram.png；相对路径基于 workroot）
    "min_bond_length": 0.0,  # >0 时启用最小键长检查，过短结构标记 bond_mis
    "gen_timeout": 600.0,        # 每个空间群生成硬超时（秒，0=禁用）
    "gen_attempt_timeout": 120.0,  # 单次 pyxtal 尝试硬超时（秒，0=禁用）
    "step_timeout": 7200.0,      # 单个子进程阶段总超时（秒，0=禁用）
}


def _cache_root() -> Path:
    """和 mt.seek 共用缓存根。"""
    root = os.environ.get("MT_XDG_CACHE_HOME")
    base = Path(root).expanduser() if root else Path.home() / ".cache" / "mcta"
    return (base / "seek" / "srss").resolve()


def _workroot(cli_home: str | None = None) -> Path:
    """工作根：CLI --home > MT_SEEK_HOME > cwd。"""
    if cli_home:
        return Path(cli_home).expanduser().resolve()
    env = os.environ.get("MT_SEEK_HOME")
    if env:
        return Path(env).expanduser().resolve()
    return Path.cwd()


def _resolve_mp_api_key() -> str:
    """MP 密钥：环境变量 > 配置文件（MT_SEEK_CONFIG / ~/.config/mcta/config /
    工作目录 mt.seek.conf）。

    与 mt.seek 共用 config._read_conf_file()，保证 MT_SEEK_CONFIG 指定的
    配置文件同样对 mt.srss 生效；额外再查一次当前工作目录的 mt.seek.conf
    （config 的兜底路径用的是 MT_SEEK_HOME 工作根）。
    """
    if os.environ.get("MP_API_KEY"):
        return os.environ["MP_API_KEY"]
    from mcta.seek import config as _config
    key = _config._read_conf_file("MP_API_KEY")
    if key:
        return key
    conf = Path.cwd() / "mt.seek.conf"
    if conf.is_file():
        for line in conf.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if not line or line[0] in "#;=" or "=" not in line:
                continue
            k, v = line.split("=", 1)
            if k.strip() == "MP_API_KEY":
                return v.strip().strip("'\"")
    return ""


def _parse_chems(text: str) -> tuple[list[str], list[int] | None]:
    """'Th-H' → (['Th', 'H'], None)。"""
    parts = re.split(r"[-_ ]+", text.strip())
    return parts, None


def _parse_stoich(text: str) -> list[int]:
    """'1-10' → [1, 10]；'1,10' → [1, 10]。"""
    parts = re.split(r"[-_, ]+", str(text).strip())
    try:
        return [int(p) for p in parts if p]
    except ValueError:
        raise ValueError(f"invalid stoichiometry {text!r}; expected e.g. '1-10' or '1,10'") from None


def _parse_formula(text: str) -> tuple[list[str], list[int]]:
    """'ThH10' → (['Th', 'H'], [1, 10])；保留化学式中的元素顺序。"""
    from pymatgen.core import Composition

    raw = str(text).strip()
    try:
        comp = Composition(raw)
    except ValueError:
        raise ValueError(f"invalid formula {raw!r}; expected e.g. 'ThH10'") from None
    amt = comp.get_el_amt_dict()
    if not amt:
        raise ValueError(f"无法解析化学式：{raw}")
    els = []
    for sym, _ in re.findall(r"([A-Z][a-z]?)(\d*\.?\d*)", raw):
        if sym in amt and sym not in els:
            els.append(sym)
    for sym in amt:
        if sym not in els:
            els.append(sym)
    vals = [int(round(amt[e])) for e in els]
    from math import gcd
    from functools import reduce
    g = reduce(gcd, vals)
    return els, [v // g for v in vals]


def _auto_package_name(elements: list[str], stoich: list[int]) -> str:
    """['Th','H'], [1,10] → 'ThH10'。"""
    return "".join(f"{e}{n}" if n > 1 else e for e, n in zip(elements, stoich))


def _yamlable(value):
    """把 Path 等对象转成 YAML 安全标量，避免 resume 时构造 Python 对象。"""
    if isinstance(value, Path):
        return str(value)
    if isinstance(value, dict):
        return {str(k): _yamlable(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_yamlable(v) for v in value]
    return value


def load_yaml(path: str | Path) -> dict:
    if _yaml is None:
        raise ImportError("pyyaml is required for YAML config; install with: pip install pyyaml")
    p = Path(path).expanduser()
    if not p.is_file():
        raise FileNotFoundError(f"config file not found: {p}")
    with open(p, "r", encoding="utf-8") as f:
        return _yaml.safe_load(f) or {}


def _parse_cifgen_line(line: str, source: str, lineno: int) -> dict:
    """Parse one GEWUM ``cifgen.inp`` row into a config entry.

    Supported row forms (Python literals, ``#`` comments allowed):
        ["Mg", "Sn"], [1, 1], 20
        ["Cu", "Sn", "S"], [2, 1, 3], 3, 48
    i.e. ``[elements], [stoichiometry], per_group[, max_atoms]``.
    """
    import ast

    code = line.split("#", 1)[0].strip()
    try:
        data = ast.literal_eval(code)
    except (ValueError, SyntaxError):
        raise ValueError(f"{source}:{lineno}: invalid cifgen.inp line: {line.strip()!r}") from None
    if not isinstance(data, (tuple, list)) or len(data) not in (3, 4):
        raise ValueError(
            f"{source}:{lineno}: expected [elements], [stoichiometry], per_group[, max_atoms]")
    elements, stoich, per_group = data[:3]
    max_atoms = data[3] if len(data) == 4 else None
    if not (isinstance(elements, (list, tuple)) and elements
            and all(isinstance(e, str) for e in elements)):
        raise ValueError(f"{source}:{lineno}: elements must be a non-empty list of symbols")
    if not (isinstance(stoich, (list, tuple)) and len(stoich) == len(elements)
            and all(isinstance(v, int) and not isinstance(v, bool) and v > 0 for v in stoich)):
        raise ValueError(f"{source}:{lineno}: stoichiometry must match elements with positive integers")
    if not (isinstance(per_group, int) and not isinstance(per_group, bool) and per_group > 0):
        raise ValueError(f"{source}:{lineno}: per_group must be a positive integer")
    if max_atoms is not None and not (
            isinstance(max_atoms, int) and not isinstance(max_atoms, bool) and max_atoms > 0):
        raise ValueError(f"{source}:{lineno}: max_atoms must be a positive integer")
    try:
        from pymatgen.core import Element
        for sym in elements:
            Element(str(sym))
    except Exception:  # noqa: BLE001
        raise ValueError(f"{source}:{lineno}: unknown element symbol in {elements!r}") from None
    return {"elements": list(elements), "stoichiometry": list(stoich),
            "per_group": per_group, "max_atoms": max_atoms,
            "formula": _auto_package_name(list(elements), list(stoich))}


def load_cifgen_input(path: str | Path) -> list[dict]:
    """Read a GEWUM ``cifgen.inp`` composition list (one SRSS run per row)."""
    p = Path(path).expanduser()
    if not p.is_file():
        raise FileNotFoundError(f"cifgen input file not found: {p}")
    entries = []
    with open(p, "r", encoding="utf-8") as f:
        for lineno, raw in enumerate(f, 1):
            code = raw.split("#", 1)[0].strip()
            if not code:
                continue
            entries.append(_parse_cifgen_line(code, str(p), lineno))
    if not entries:
        raise ValueError(f"no compositions found in {p}")
    return entries


def is_cifgen_input(path: str | Path) -> bool:
    """Detect ``cifgen.inp`` by extension or by its first data line."""
    p = Path(path).expanduser()
    if not p.is_file():
        return False
    if p.suffix.lower() in (".inp", ".in") or p.name == "cifgen.inp":
        return True
    with open(p, "r", encoding="utf-8", errors="replace") as f:
        for lineno, raw in enumerate(f, 1):
            code = raw.split("#", 1)[0].strip()
            if not code:
                continue
            try:
                _parse_cifgen_line(code, str(p), lineno)
            except ValueError:
                return False
            return True
    return False


def _parse_timeouts(tokens) -> list[float]:
    """把 --timeout 的 1-3 个时间值解析为 [每空间群, 单次尝试, 每阶段]。"""
    vals = []
    for tok in tokens or ():
        for part in re.split(r"[,;\s]+", str(tok).strip()):
            if not part:
                continue
            try:
                v = float(part)
            except ValueError:
                raise SystemExit(f"ERROR: --timeout 必须是非负秒数，当前为 {part!r}") from None
            if v < 0:
                raise SystemExit(f"ERROR: --timeout 必须是非负秒数，当前为 {v}")
            vals.append(v)
    if not vals or len(vals) > 3:
        raise SystemExit("ERROR: --timeout 需要 1-3 个时间值（空格或逗号分隔）："
                         "每空间群 / 单次尝试 / 每阶段")
    return vals


def _apply_offline(cfg: dict, ref) -> None:
    """--offline [auto|self|key|FILE] 归一 MP 参考源配置。"""
    if ref is None:
        return
    ref = str(ref).strip()
    if ref == "key":
        cfg["offline"] = False
        cfg["self_hull"] = False
        cfg["mp_data_path"] = None
        cfg["mp_api_key"] = _resolve_mp_api_key()
        return
    cfg["offline"] = True
    cfg["mp_api_key"] = None
    if ref == "self":
        cfg["self_hull"] = True
    elif ref in ("auto", ""):
        # 无离线库时在第 5 步自动启用 self_hull
        cfg["self_hull"] = False
    else:
        cfg["mp_data_path"] = ref
        if not Path(ref).is_file():
            raise SystemExit(f"ERROR: 离线 MP 数据文件不存在：{ref}")


def resolve(cli_args, *, base_cfg: dict | None = None,
            workdir_override: str | Path | None = None) -> dict:
    """解析配置：默认值 < 已保存配置 < YAML 文件 < 显式 CLI 参数。

    ``--resume`` 时传入 ``base_cfg``（run_srss.yaml 保存的参数）与
    ``workdir_override``，仅当命令行显式给出选项时才覆盖保存值。
    """
    cfg = dict(DEFAULTS)
    if base_cfg:
        cfg.update(base_cfg)

    # 1. YAML 文件
    yaml_cfg = {}
    yaml_path = getattr(cli_args, "input", None)
    if yaml_path:
        yaml_cfg = load_yaml(yaml_path)
        cfg.update(yaml_cfg)

    # 2. 化学体系 / 化学式（-f/--formula 唯一 CLI 入口，优先于 YAML）
    frmla = getattr(cli_args, "formula", None) or yaml_cfg.get("frmla") or yaml_cfg.get("formula")
    f_elements, f_stoich = _parse_formula(frmla) if frmla else (None, None)
    elements = (f_elements or yaml_cfg.get("elements") or yaml_cfg.get("chems")
                or cfg.get("elements"))
    stoich = (f_stoich or yaml_cfg.get("stoichiometry") or cfg.get("stoichiometry"))

    if elements and isinstance(elements, str):
        elements, _ = _parse_chems(elements)
    if stoich and isinstance(stoich, str):
        stoich = _parse_stoich(stoich)

    cfg["elements"] = elements or []
    cfg["stoichiometry"] = stoich or []

    # 3. CLI 参数（显式指定的覆盖）
    cli_overrides = [
        ("dim", "dimension"),
        ("init_per_sg", "per_group"),
        ("top_count", "target_per_group"),
        ("pressure", "pressure"),
        ("max_ehull", "ehull_threshold"),
        ("phonon_top", "phonon_top"),
        ("formats", "format"),
        ("min_bond", "min_bond_length"),
    ]
    for cli_key, cfg_key in cli_overrides:
        val = getattr(cli_args, cli_key, None)
        if val is not None:
            cfg[cfg_key] = val

    # --timeout 1-3 个值：每空间群 / 单次尝试 / 每阶段
    timeouts = getattr(cli_args, "timeout", None)
    if timeouts is not None:
        vals = _parse_timeouts(timeouts)
        for key, val in zip(("gen_timeout", "gen_attempt_timeout", "step_timeout"), vals):
            cfg[key] = val

    # --calc 显式指定 mattersim/dpa3；否则沿用 YAML/base 配置中的计算器与模型。
    from mcta.seek._calc_engine.umlip import parse_calc_spec
    cli_calc = getattr(cli_args, "calc", None)
    cli_model = getattr(cli_args, "model", None)
    if cli_calc is not None:
        calc_name, model_path = parse_calc_spec(cli_calc, cli_model)
    elif cli_model is not None:
        calc_name, model_path = parse_calc_spec(cli_model, None)
    else:
        calc_name, model_path = cfg.get("calculator", "mattersim"), cfg.get("model")
    cfg["calculator"] = calc_name or "mattersim"
    cfg["model"] = model_path
    cli_device = getattr(cli_args, "device", None)
    if cli_device is not None:
        cfg["device"] = cli_device

    # -x/--supercell：与 mt.sqs 一致的扩胞写法（3,3,3 / 3 / 2x2x1）
    supcl = getattr(cli_args, "supercell", None)
    if supcl is not None:
        parts = [p for p in re.split(r"[-_,xX*\s]+", str(supcl).strip()) if p]
        try:
            dims = [int(p) for p in parts]
        except ValueError:
            raise SystemExit(f"ERROR: 扩胞倍数写法不对：{supcl}；应形如 2,2,2")
        if len(dims) == 1:
            dims *= 3
        if len(dims) != 3 or any(d < 1 for d in dims):
            raise SystemExit(f"ERROR: 扩胞倍数要 3 个正整数：{supcl}；应形如 2,2,2")
        cfg["supercell"] = dims

    if getattr(cli_args, "no_ehull", False):
        cfg["no_ehull"] = True
    _apply_offline(cfg, getattr(cli_args, "offline", None))
    if getattr(cli_args, "compat", False):
        cfg["use_compatibility"] = True
    element_dir = getattr(cli_args, "element_dir", None)
    if element_dir is not None:
        cfg["element_dir"] = element_dir
    if getattr(cli_args, "phase", False):
        cfg["phase"] = True
    phase_out = getattr(cli_args, "phase_out", None)
    if phase_out:
        cfg["phase_out"] = phase_out
    if getattr(cli_args, "no_plot", False):
        cfg["no_viz"] = True
    if getattr(cli_args, "exec_mode", None) is not None:
        cfg["mode"] = cli_args.exec_mode

    # 4. workers：CLI -W > YAML > 自动检测；受 SLURM 分配总核数约束
    workers = getattr(cli_args, "workers", None)
    if workers is not None:
        cfg["workers"] = workers
    elif cfg.get("workers") is None:
        cfg["workers"] = _auto_workers()
    # 必须先校验再交给 LocalParallel（后者会把小数静默截断）
    try:
        wnum = float(cfg["workers"])
    except (TypeError, ValueError):
        raise SystemExit(f"ERROR: workers 必须是整数，当前为 {cfg['workers']!r}")
    if wnum != int(wnum) or int(wnum) < 1:
        raise SystemExit(f"ERROR: workers 必须是 ≥1 的整数，当前为 {cfg['workers']!r}")
    cfg["workers"] = LocalParallel(int(wnum)).workers

    # 5. 路径
    if workdir_override is not None:
        cfg["workdir"] = Path(workdir_override).expanduser().resolve()
        cli_home = getattr(cli_args, "home", None)
        cfg["workroot"] = _workroot(cli_home) if cli_home else cfg["workdir"].parent
    else:
        cfg["workroot"] = _workroot(getattr(cli_args, "home", None))
    cfg["cache_root"] = Path(cfg["cache_root"]) if cfg.get("cache_root") else _cache_root()
    if cfg.get("offline"):
        cfg["mp_api_key"] = None
    elif not cfg.get("mp_api_key"):
        cfg["mp_api_key"] = _resolve_mp_api_key()
    if not cfg.get("mp_data_path") and str(getattr(cli_args, "offline", None)).strip() != "key":
        cfg["mp_data_path"] = cfg["cache_root"] / "mp2020.json"
    if cfg.get("offline") and cfg.get("mp_data_path") and not Path(cfg["mp_data_path"]).is_file():
        cfg["self_hull"] = True

    # 6. 完整性与一致性校验（避免空 stoich / 空包名污染当前目录）
    if not cfg["elements"] or not cfg["stoichiometry"]:
        missing = "化学计量比（stoichiometry）" if cfg["elements"] else "化学体系（elements）与化学计量比（stoichiometry）"
        raise SystemExit(f"ERROR: 缺少{missing}；请用 -f/--formula 指定化学式，"
                         "或用 -i 提供完整 YAML 配置。")
    if len(cfg["elements"]) != len(cfg["stoichiometry"]):
        raise SystemExit(
            f"ERROR: 元素数（{len(cfg['elements'])}）与化学计量比个数"
            f"（{len(cfg['stoichiometry'])}）不一致。")
    try:
        from pymatgen.core import Element
        for sym in cfg["elements"]:
            Element(str(sym))
    except Exception:  # noqa: BLE001
        raise SystemExit(f"ERROR: 无法识别的元素符号：{cfg['elements']}")
    # 化学计量比：必须是正整数（小数 / 非数字直接报错，避免后续按整数使用时崩）
    stoich = []
    for v in cfg["stoichiometry"]:
        try:
            num = float(v)
        except (TypeError, ValueError):
            raise SystemExit(f"ERROR: 化学计量比必须是正整数，当前为 {v!r}")
        if num != int(num):
            raise SystemExit(f"ERROR: 化学计量比必须是正整数，当前为 {v!r}")
        if int(num) <= 0:
            raise SystemExit(f"ERROR: 化学计量比必须为正整数：{cfg['stoichiometry']}")
        stoich.append(int(num))
    cfg["stoichiometry"] = stoich

    # 整数项：必须是 ≥1 的整数（小数会被静默截断，这里提前拦下）
    int_limits = [
        ("per_group", 1), ("target_per_group", 1),
        ("workers", 1), ("phonon_top", 0),
    ]
    for key, low in int_limits:
        val = cfg.get(key)
        if val is None:
            continue
        try:
            num = float(val)
        except (TypeError, ValueError):
            raise SystemExit(f"ERROR: {key} 必须是整数，当前为 {val!r}")
        if num != int(num):
            raise SystemExit(f"ERROR: {key} 必须是整数，当前为 {val!r}")
        if num < low:
            raise SystemExit(f"ERROR: {key} 必须 ≥ {low}，当前为 {val}")
        cfg[key] = int(num)

    # 浮点项：非负数
    for key, low in (("pressure", 0.0), ("ehull_threshold", 0.0), ("min_bond_length", 0.0),
                     ("gen_timeout", 0.0), ("gen_attempt_timeout", 0.0), ("step_timeout", 0.0)):
        val = cfg.get(key)
        if val is None:
            continue
        try:
            num = float(val)
        except (TypeError, ValueError):
            raise SystemExit(f"ERROR: {key} 必须是数值，当前为 {val!r}")
        if num < low:
            raise SystemExit(f"ERROR: {key} 必须 ≥ {low:g}，当前为 {val}")
        cfg[key] = num

    # 7. 包名
    explicit_chem = bool(getattr(cli_args, "formula", None))
    outdr = (getattr(cli_args, "name", None) or yaml_cfg.get("package")
             or (base_cfg.get("package") if base_cfg and not explicit_chem else None))
    cfg["package"] = outdr or _auto_package_name(cfg["elements"], cfg["stoichiometry"])
    if workdir_override is None:
        cfg["workdir"] = cfg["workroot"] / cfg["package"]

    cfg["cache_root"].mkdir(parents=True, exist_ok=True)
    return cfg


# ============================================================================
# _torch_compat.py
# ============================================================================

_patched = False


def ensure_torch_jit_shim() -> None:
    """给缺失的 torch.jit.script 打一个 no-op shim。"""
    global _patched
    if _patched:
        return
    try:
        import torch as _torch
    except ImportError:
        return
    if not hasattr(_torch.jit, "script"):
        # PyTorch 2.6+ 移除了 torch.jit.script，
        # torch_geometric 2.6.x 还在用它装饰模型 —— 用 identity 替代。
        _torch.jit.script = lambda fn, *args, **kwargs: fn
    _patched = True


def _version() -> str:
    from mcta import version_string
    return version_string()

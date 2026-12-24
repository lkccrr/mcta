"""自定义晶胞 → 扩胞 → 准随机结构（SQS）。

引擎是 sqsgenerator（C++ 核心 + Python 接口），它不属于 pymatgen，但已作为
`mcta[seek]` 的依赖一并安装（`pip install "mcta[seek]"` 即可，无需另装）。

pymatgen 里的 run_mcsqs / SQSTransformation 只是调度器，真正干活的是 ATAT 的
mcsqs 可执行文件或 icet 包，两者都得另外装，因此这里直接对接 sqsgenerator。

本模块只做四件事：
  1. 读自定义晶胞（POSCAR / CIF / JSON 等 pymatgen 能读的格式）；
  2. 决定哪些位点参与随机化（子晶格）以及各元素占几个；
  3. 组装 sqsgenerator 配置、跑优化、把结果转回 pymatgen 结构；
  4. 落盘并汇总成导出包目录（复用 tools.write_structure_files / make_bundle）。

本模块同时是 `mt.sqs` 的命令行入口：`main()` / `build_parser()` 直接从这里导出。

`--hull` 模式：对给定的能量 CSV 计算形成能 / E_above_hull 并绘制凸包相图，
复用 scripts/energy.py 的现成实现（需离线 MP 数据或在线 API key）。
若 `--hull` 与 SQS 输入参数（-i/-a）同时出现，则先生成 SQS 结构，再直接在
生成结构上用 uMLIP 算能量并计算形成能 / E_above_hull。

`--adsorb` 模式：复用 mcta.seek._gen.adsorb 做表面切面与吸附结构生成。给定块体结构
（或先由 -i/-a 生成 SQS 合金块体），按 Miller 指数切 slab、识别高对称位点、
放置吸附质并固定底部若干层；输出 VASP POSCAR（含 Selective dynamics）等文件。
"""
import argparse

class _ShortHelpFormatter(argparse.RawDescriptionHelpFormatter):
    """Help formatter that keeps option text and description on one line."""
    def __init__(self, prog):
        super().__init__(prog, max_help_position=30)

import json
import math
import re
import shutil
import sys
from pathlib import Path

from mcta.seek import config
from mcta.seek._select import state
from mcta.seek._pipeline.parallel import (_auto_workers, get_scheduler)
from mcta.seek._calc_engine.umlip import (SUPPORTED as UMLIP_CALCULATORS,
                                           availability, compute_energies,
                                           parse_calc_spec)
from mcta.seek._select.state import (list_cifs_in_zip, read_cif_from_db,
                             read_cif_from_zip)
from mcta.seek._data.fetch import (_safe_name, make_bundle, pad,
                             write_structure_files)

# 迭代次数低于这个值基本搜不到像样的 SQS，直接拦掉比让用户等半天更好
MIN_ITERATIONS = 1000
DEFAULT_ITERATIONS = 100000
MAX_ITERATIONS = 50_000_000
# SQS 模式的默认扩胞倍数（--adsorb 模式默认不扩胞，只有显式 -x 才扩）
DEFAULT_SUPERCELL = "3,3,3"


# ---------------------------------------------------------------- 引擎探测
def engine_info() -> dict:
    """返回 sqsgenerator 是否可用及版本号。"""
    try:
        import sqsgenerator
    except ImportError:
        return {"available": False, "error": "未安装 sqsgenerator"}
    except Exception as e:  # noqa: BLE001  某些平台会因缺少运行库导入失败
        return {"available": False, "error": f"导入 sqsgenerator 失败：{e}"}
    ver = getattr(sqsgenerator, "__version__", "")
    if isinstance(ver, tuple):
        ver = ".".join(str(x) for x in ver)
    return {"available": True, "version": str(ver)}


def engine_missing_hint() -> str:
    """装不上时给一条可操作的路，而不是一句 ImportError。"""
    return (
        "未安装 sqsgenerator（mt.sqs 扩胞需要它）。\n"
        "  pip install \"mcta[seek]\"   # 随 seek 一并安装（推荐）\n"
        "  或：pip install sqsgenerator  # 仅补装引擎\n"
        "  自检：python -c \"import sqsgenerator\""
    )


# ---------------------------------------------------------------- 输入解析
def _load_cell_zip(archive: str, member: str) -> dict:
    """从 ZIP 里的 CIF 成员构造 Structure，返回与 load_cell 同构的 dict。"""
    try:
        text = read_cif_from_zip(archive, member)
    except Exception as e:  # noqa: BLE001
        return {"error": f"读取 ZIP 成员 {member} 失败：{type(e).__name__}: {e}"}
    try:
        from pymatgen.core import Structure
        st = Structure.from_str(text, fmt="cif")
    except Exception as e:  # noqa: BLE001
        return {"error": f"解析 ZIP 成员 {member} 为 CIF 失败：{type(e).__name__}: {e}"}
    if not len(st):
        return {"error": f"ZIP 成员 {member} 里没有原子"}
    return {"structure": st, "path": f"{archive}::{member}",
            "name": Path(member).stem}


def _load_cell_db(db_path: str, sg_number: str, cif_name: str) -> dict:
    """从 structures.db 的某条 CIF 记录构造 Structure。"""
    try:
        text = read_cif_from_db(db_path, int(sg_number), cif_name)
    except Exception as e:  # noqa: BLE001
        return {"error": f"读取 DB 记录 SG={sg_number}/{cif_name} 失败："
                         f"{type(e).__name__}: {e}"}
    try:
        from pymatgen.core import Structure
        st = Structure.from_str(text, fmt="cif")
    except Exception as e:  # noqa: BLE001
        return {"error": f"解析 DB 记录 {cif_name} 为 CIF 失败：{type(e).__name__}: {e}"}
    if not len(st):
        return {"error": f"DB 记录 {cif_name} 里没有原子"}
    return {"structure": st, "path": f"{db_path}::{sg_number}::{cif_name}",
            "name": Path(cif_name).stem}


def load_cell(path: str) -> dict:
    """读自定义晶胞文件，返回 pymatgen 的 Structure。

    支持三种写法：
      * 普通文件：POSCAR / CONTCAR / CIF / JSON（pymatgen 能识别的格式）
      * ZIP 内 CIF：``archive.zip::member.cif``（只给 .zip 则列出成员让调用方挑）
      * 离线库 CIF：``structures.db::<sg_number>::<cif_name>``
    """
    text = str(path).strip()
    if "::" in text:
        parts = text.split("::")
        src = Path(parts[0]).expanduser()
        if not src.is_file():
            return {"error": f"找不到离线结构源：{src}"}
        if src.suffix.lower() == ".zip":
            if len(parts) < 2 or not parts[1]:
                members = list_cifs_in_zip(str(src))
                return {"error": f"{src.name} 里有 {len(members)} 个 CIF，"
                                 f"请用 -c '{src}::<成员名>' 指定，例如：\n"
                                 + "\n".join("  " + m for m in members[:20])}
            return _load_cell_zip(str(src), parts[1])
        if src.suffix.lower() in (".db", ".sqlite", ".sqlite3"):
            if len(parts) < 3:
                return {"error": f"DB 晶胞写法：'{src}::<sg_number>::<cif_name>'"}
            return _load_cell_db(str(src), parts[1], parts[2])
        return {"error": f"不支持的离线结构源：{src.suffix}（可用 .zip 或 .db）"}

    p = Path(text).expanduser()
    if not p.is_file():
        return {"error": f"找不到晶胞文件：{p}"}
    # 单独给 .zip / .db 而无 :: 成员时，给出可操作的写法提示
    if p.suffix.lower() == ".zip":
        members = list_cifs_in_zip(str(p))
        return {"error": f"{p.name} 是 ZIP 包，请用 -c '{p}::<成员名>' 指定晶胞，"
                         f"可用成员：\n" + "\n".join("  " + m for m in members[:20])}
    if p.suffix.lower() in (".db", ".sqlite", ".sqlite3"):
        return {"error": f"{p.name} 是结构库，请用 -c '{p}::<sg>::<cif_name>' 指定晶胞"}
    try:
        from mcta.seek._cli import read_structure
        st = read_structure(p)
    except Exception as e:  # noqa: BLE001
        return {"error": f"读取 {p.name} 失败：{type(e).__name__}: {e}\n"
                         f"  支持 POSCAR/CONTCAR、CIF、XSD/XTD、XYZ 及 pymatgen JSON 等格式"}
    if not len(st):
        return {"error": f"{p.name} 里没有原子"}
    return {"structure": st, "path": str(p), "name": p.stem}


def parse_supercell(spec) -> dict:
    """'3,3,3' / '3' / '2x2x1' → [3, 3, 3]。"""
    if spec is None:
        return {"dims": [3, 3, 3]}
    if isinstance(spec, (list, tuple)):
        parts = list(spec)
    else:
        parts = [x for x in re.split(r"[,\sxX*]+", str(spec).strip()) if x]
    try:
        dims = [int(x) for x in parts]
    except ValueError:
        return {"error": f"扩胞倍数写法不对：{spec}；应形如 3,3,3"}
    if len(dims) == 1:
        dims *= 3
    if len(dims) != 3:
        return {"error": f"扩胞倍数要 3 个数：{spec}；应形如 3,3,3"}
    if any(d < 1 for d in dims):
        return {"error": f"扩胞倍数必须 ≥1：{spec}"}
    if dims[0] * dims[1] * dims[2] > 20000:
        return {"error": f"扩胞后位点过多（{dims[0]*dims[1]*dims[2]} 倍），"
                         f"SQS 搜索会很慢，请减小倍数"}
    return {"dims": dims}


def _scale_miller_for_supercell(miller, dims) -> tuple[int, int, int]:
    """Map unit-cell Miller (h k l) to supercell indices after -x expansion.

    With bulk supercell repeats (nx, ny, nz), the reciprocal lattice scales
    by 1/n, so physical plane (h k l) of the unit cell is (h*nx, k*ny, l*nz)
    in supercell coordinates. Using unscaled Miller indices on the supercell
    cleaves a different, wrong family of planes (e.g. fcc Cu (111) on a
    2x2x1 supercell gives 0.74 A interlayer spacing and loses hcp hollows).
    """
    return tuple(int(h) * int(d) for h, d in zip(miller, dims))


def _site_counts(st) -> dict:
    out = {}
    for site in st:
        sym = site.specie.symbol if hasattr(site, "specie") else str(site.specie)
        out[sym] = out.get(sym, 0) + 1
    return out


def pick_host(st, host: str = None) -> dict:
    """决定随机化哪个元素的位点。

    晶胞里只有一种元素时自动选它；有多种元素时必须显式给 --host，
    否则很难猜对（把 O 位随机化这种事一旦发生，算出来的东西没意义）。
    """
    counts = _site_counts(st)
    if host:
        want = str(host).strip()
        for sym in counts:
            if sym.lower() == want.lower():
                return {"host": sym, "n_host_cell": counts[sym], "all_species": counts}
        return {"error": f"晶胞里没有元素 {want}；可选：{', '.join(sorted(counts))}"}
    if len(counts) == 1:
        sym = next(iter(counts))
        return {"host": sym, "n_host_cell": counts[sym], "all_species": counts}
    listing = "  ".join(f"{k}×{v}" for k, v in sorted(counts.items()))
    return {"error": f"晶胞里有多种元素（{listing}），请用 --host 指定要随机化的位点。\n"
                     f"  例如：--host {sorted(counts)[0]} "
                     f"-a \"{sorted(counts)[0]}:0.5,X:0.5\""}


def parse_alloy(spec: str) -> dict:
    """解析合金成分写法：'Cu:0.5,Au:0.5' / 'Cu,Au' / 'Cu:27,Au:27'。

    值 ≤1 视为分数，>1 视为原子个数；不写值即等分。
    """
    if not spec:
        return {"error": "缺少 --alloy：请给出该位点上的合金成分，"
                         "如 -a \"Cu:0.5,Au:0.5\""}
    entries = []
    for chunk in re.split(r"[,;]+", str(spec).strip()):
        chunk = chunk.strip()
        if not chunk:
            continue
        m = re.fullmatch(r"([A-Za-z]{1,3})\s*[:=]?\s*([0-9]*\.?[0-9]*)", chunk)
        if not m:
            return {"error": f"成分写法不对：{chunk}；应形如 Cu:0.5 或 Cu:27"}
        sym = m.group(1)
        sym = sym[0].upper() + sym[1:].lower()
        val = m.group(2)
        entries.append((sym, None if val == "" else float(val)))
    if not entries:
        return {"error": f"成分写法不对：{spec}"}
    try:
        from pymatgen.core import Element
        for sym, _ in entries:
            Element(sym)          # 拼错的元素符号在这里就拦下
    except Exception:  # noqa: BLE001
        return {"error": f"成分里有无法识别的元素：{spec}"}
    syms = [s for s, _ in entries]
    if len(set(syms)) != len(syms):
        return {"error": f"成分里元素重复：{spec}"}
    if len(syms) < 2:
        return {"error": f"SQS 至少需要两种元素（当前只有 {syms[0]}）"}
    return {"entries": entries, "species": syms}


def _largest_remainder(fractions, total: int) -> list:
    """按分数分配整数个数，用最大余数法保证和恰好等于 total。"""
    raw = [f * total for f in fractions]
    base = [int(x) for x in raw]
    rest = total - sum(base)
    order = sorted(range(len(raw)), key=lambda i: raw[i] - base[i], reverse=True)
    for i in range(rest):
        base[order[i % len(order)]] += 1
    return base


def composition_counts(entries: list, n_sites: int) -> dict:
    """把 parse_alloy 的结果折算成该子晶格上的原子个数。"""
    vals = [v for _, v in entries]
    if all(v is None for v in vals):
        fracs = [1 / len(entries)] * len(entries)
    elif all(v is not None for v in vals):
        s = sum(vals)
        if not math.isfinite(s) or s <= 0:
            return {"error": "成分比例总和必须为正的有限数值"}
        fracs = [v / s for v in vals]         # 个数和分数都统一按比例归一
    else:
        return {"error": "成分里有的写了数值、有的没写；请统一，如 Cu:0.5,Au:0.5"}
    if any(f <= 0 for f in fracs):
        return {"error": "成分比例必须为正"}
    counts = _largest_remainder(fracs, n_sites)
    out = {sym: c for (sym, _), c in zip(entries, counts)}
    zero = [s for s, c in out.items() if c == 0]
    if zero:
        return {"error": f"{'/'.join(zero)} 在这个超胞里分到 0 个原子："
                         f"位点数 {n_sites} 太少，请加大 --supercell 或调整比例"}
    return {"counts": out, "fractions": dict(zip((s for s, _ in entries), fracs))}


def plan(cell: dict, host: str, alloy: str, supercell, iterations: int,
         number: int, seed=None, workers: int = None) -> dict:
    """把命令行输入整理成 sqsgenerator 的配置，并给出人类可读的摘要。"""
    if number < 1:
        return {"error": "--number 必须是正整数"}
    st = cell["structure"]
    hp = pick_host(st, host)
    if "error" in hp:
        return hp
    al = parse_alloy(alloy)
    if "error" in al:
        return al
    dims = parse_supercell(supercell)
    if "error" in dims:
        return dims

    dims = dims["dims"]
    n_cell = len(st)
    mult = dims[0] * dims[1] * dims[2]
    n_super = n_cell * mult
    n_host = hp["n_host_cell"] * mult
    comp = composition_counts(al["entries"], n_host)
    if "error" in comp:
        return comp

    all_host = n_host == n_super
    cfg = {
        "structure": {
            "lattice": [[float(x) for x in row] for row in st.lattice.matrix],
            "coords": [[float(c) for c in site.frac_coords] for site in st],
            "species": [site.specie.symbol for site in st],
            "supercell": dims,
        },
        "iterations": int(iterations),
        "max_results_per_objective": max(1, int(number)),
    }
    if all_host:
        # 整个晶胞都是随机化对象：interact 模式，给出全局个数
        cfg["composition"] = dict(comp["counts"])
        cfg["sublattice_mode"] = "interact"
    else:
        # 只有部分位点参与：split 模式，按元素标签指定子晶格
        cfg["sublattice_mode"] = "split"
        cfg["composition"] = [{**{"sites": hp["host"]}, **comp["counts"]}]
    if seed is not None:
        # 带种子的运行要求单线程，否则每次结果都不一样
        cfg["seed"] = [int(seed)]
        cfg["thread_config"] = [1]

    # sqsgenerator 的 C++ 核心用 thread_config 控制并行；无种子时按探测到的
    # 核数设置，带种子时上面已强制 [1]。另外记录 workers 供 --number 多候选
    # 的并行后处理（evaluate_candidates）复用。
    if seed is None:
        cfg["thread_config"] = [max(1, int(workers or _auto_workers()))]
    n_workers = 1 if seed is not None else max(1, int(workers or _auto_workers()))

    return {
        "config": cfg,
        "host": hp["host"],
        "n_host_cell": hp["n_host_cell"],
        "all_species": hp["all_species"],
        "dims": dims,
        "n_cell": n_cell,
        "n_super": n_super,
        "n_host": n_host,
        "counts": comp["counts"],
        "fractions": comp["fractions"],
        "all_host": all_host,
        "formula_in": st.composition.reduced_formula,
        "iterations": int(iterations),
        "seed": None if seed is None else int(seed),
        "workers": n_workers,
        "scheduler": get_scheduler(workers=n_workers),
    }


# ---------------------------------------------------------------- 优化
def _parse_error_text(err) -> str:
    """sqsgenerator 的 ParseError 只带 msg/key，拼成一句人话。"""
    msg = getattr(err, "msg", "") or str(err)
    key = getattr(err, "key", "")
    return f"{key}: {msg}" if key else msg


def run_optimization(cfg: dict) -> dict:
    """调用 sqsgenerator，返回按目标函数排序的 pymatgen 结构列表。"""
    try:
        import sqsgenerator as sg
        from sqsgenerator.core import ParseError
    except ImportError:
        return {"error": engine_missing_hint()}
    try:
        parsed = sg.parse_config(cfg)
    except Exception as e:  # noqa: BLE001
        return {"error": f"SQS 配置无效：{type(e).__name__}: {e}"}
    if isinstance(parsed, ParseError):
        return {"error": "SQS 配置被 sqsgenerator 拒绝：" + _parse_error_text(parsed)}
    try:
        pack = sg.optimize(parsed)
    except Exception as e:  # noqa: BLE001
        return {"error": f"SQS 优化失败：{type(e).__name__}: {e}"}

    rows = []
    try:
        for _objective, results in pack:
            for item in results:
                st = item.structure()
                rows.append((float(item.objective), st))
    except Exception as e:  # noqa: BLE001
        return {"error": f"读取 SQS 结果失败：{type(e).__name__}: {e}"}
    if not rows:
        return {"error": "sqsgenerator 没有返回任何结果：请加大 --iterations 后重试"}
    rows.sort(key=lambda t: t[0])

    out, seen = [], set()
    for obj, st in rows:
        try:
            ps = sg.to_pymatgen(st)
        except Exception:  # noqa: BLE001  老版本没有适配器时手工转
            from pymatgen.core import Element, Structure
            ps = Structure(st.lattice, [Element.from_Z(int(z)) for z in st.species],
                           st.frac_coords)
        # 去重键必须带上元素：同一批候选常常是"同坐标、不同占位"的不同解，
        # 只用坐标去重会把它们当成同一个结构丢掉
        key = tuple((site.specie.symbol,
                     *(round(float(c), 4) for c in site.frac_coords))
                    for site in ps)
        if key in seen:
            continue
        seen.add(key)
        out.append({"structure": ps, "objective": obj})
    return {"candidates": out}


def _candidate_metrics(cand: dict) -> dict:
    """单个候选的轻量评估（可在子进程运行，不依赖共享状态）。

    返回每原子体积与化学式，作为 --number 多候选批量评估的示例指标；
    将来要加 SRO / 形成能等更重的计算时，替换本函数即可，调度不变。
    """
    st = cand["structure"]
    comp = st.composition
    return {"tag": cand.get("_tag", ""), "objective": round(float(cand["objective"]), 6),
            "formula": comp.reduced_formula, "n_sites": len(st),
            "volume_per_atom": round(float(st.volume) / max(1, len(st)), 4)}


def evaluate_candidates(candidates: list, workers: int = None,
                        desc: str = "") -> list:
    """并行评估多个 SQS 候选，返回与输入等序的指标列表。

    复用 srss 的 ``get_scheduler()`` / ``LocalParallel.map()``：
    - items 少时自动串行，省进程开销；多时开进程池并行。
    - 注意 sqsgenerator 内部带 ``seed`` 时必须单线程，否则结果不可复现；
      调用方应当传 ``workers=1``（run() 在 seed 时已经强制如此）。
    """
    if not candidates:
        return []
    sched = get_scheduler(workers=workers)
    return sched.map(_candidate_metrics, candidates, desc=desc)


# ---------------------------------------------------------------- 导出
def _tag(i: int) -> str:
    return f"sqs-{i:02d}"


def export(name: str, candidates: list, info: dict, formats=None,
           jobtm: bool = False) -> dict:
    """把 SQS 候选逐个落盘，打成包裹，并写入 SQS 元信息。"""
    entries, failed, exported = [], [], []
    for i, cand in enumerate(candidates, 1):
        tag = _tag(i)
        # 每个候选固定用 seek/staging/<tag> 中转；先把旧内容清掉，
        # 否则上一次用 -F poscar 跑出来的 POSCAR 会被这次的 -F cif 一起打包进去
        out_dir = config.STAGING_CACHE / tag
        if out_dir.exists():
            shutil.rmtree(out_dir, ignore_errors=True)
        # 按元素排一下：SQS 的位点顺序是随机的，直接写 POSCAR 会出现
        # 几十个单原子元素块（VASP 能读但很难看）
        st = cand["structure"].get_sorted_structure()
        w = write_structure_files(tag, st.as_dict(), formats=formats,
                                  out_dir=str(out_dir),
                                  jobtm=jobtm)
        if "error" in w:
            failed.append({"tag": tag, "error": w["error"]})
            continue
        meta = w["meta"]
        meta["sqs_objective"] = round(cand["objective"], 6)
        entries.append({"mp_id": tag, "export_dir": w["export_dir"], "meta": meta,
                        "e_above_hull_eV": "", "band_gap_eV": ""})
        exported.append({**cand, "_tag": tag})
    if not entries:
        return {"error": "SQS 结构全部写文件失败", "failed": failed}

    extra = {"sqs.json": json.dumps(_summary_json(name, info, exported),
                                    ensure_ascii=False, indent=1),
             "sqs_summary.csv": _summary_csv(info, exported, formats)}
    b = make_bundle(name, entries, source="自定义晶胞 + sqsgenerator（SQS）",
                    extra_files=extra)
    if "error" in b:
        return {"error": b["error"], "failed": failed}
    return {"bundle": b, "n_ok": len(entries), "failed": failed,
            "candidates": exported,
            "sqs_json": str(Path(b["bundle_dir"]) / "sqs.json")}


def _summary_json(name: str, info: dict, candidates: list) -> dict:
    return {
        "name": name,
        "engine": "sqsgenerator",
        "engine_version": engine_info().get("version", ""),
        "cell": {"file": info.get("path", ""), "formula": info["formula_in"],
                 "n_sites": info["n_cell"]},
        "sublattice": {"host": info["host"], "n_sites_cell": info["n_host_cell"],
                       "mode": "interact" if info["all_host"] else "split"},
        "supercell": info["dims"],
        "n_sites_total": info["n_super"],
        "composition_target": info["counts"],
        "fractions": info["fractions"],
        "iterations": info["iterations"],
        "seed": info.get("seed"),
        "workers": info.get("workers"),
        "candidate_evaluation": info.get("evaluation"),
        "candidates": [
            {"index": c.get("_tag", _tag(i)), "objective": round(c["objective"], 6),
             "formula": c["structure"].composition.reduced_formula,
             "n_sites": len(c["structure"])}
            for i, c in enumerate(candidates, 1)
        ],
        "note": "objective 是关联函数偏差的加权平方和，越小越接近理想随机固溶体；"
                "弛豫后建议用 SRO 复核无序度。",
    }


def _summary_csv(info: dict, candidates: list, formats=None) -> str:
    requested = set(formats or config.DEFAULT_FORMATS)
    if "poscar" in requested or "vasp" in requested:
        filename = "POSCAR"
    elif "cif" in requested:
        filename = "structure.cif"
    elif "json" in requested:
        filename = "structure.json"
    else:
        filename = "structure.xyz"
    lines = ["index,objective,formula,n_sites,file"]
    for i, c in enumerate(candidates, 1):
        tag = c.get("_tag", _tag(i))
        lines.append(f"{tag},{c['objective']:.6f},"
                     f"{c['structure'].composition.reduced_formula},"
                     f"{len(c['structure'])},{tag}/{filename}")
    return "\n".join(lines) + "\n"


def format_report(res: dict, info: dict) -> str:
    """给用户看的 SQS 导出报告。"""
    if "error" in res:
        return f"失败：{res['error']}"
    b = res.get("bundle") or {}
    comp = " ".join(f"{k}{v}" for k, v in info["counts"].items())
    lines = ["== mt.seek SQS 报告 ==",
             f"晶胞：      {info['formula_in']}（{info['n_cell']} 原子，"
             f"{Path(info.get('path', '')).name}）",
             f"随机化位点：{info['host']} 位（原胞 {info['n_host_cell']} 个）"
             f"  模式={'interact' if info['all_host'] else 'split'}",
             f"扩胞：      {info['dims'][0]}×{info['dims'][1]}×{info['dims'][2]}"
             f" → {info['n_super']} 原子（其中随机化 {info['n_host']} 个）",
             f"目标成分：  {comp}",
             f"迭代次数：  {info['iterations']}"
             + (f"  种子={info['seed']}" if info.get("seed") is not None else ""),
             "",
             pad("编号", 10) + pad("objective", 12) + pad("化学式", 16) + "原子数"]
    for i, cand in enumerate(res["candidates"], 1):
        st = cand["structure"]
        lines.append(pad(cand.get("_tag", _tag(i)), 10) + pad(f"{cand['objective']:.5f}", 12)
                     + pad(st.composition.reduced_formula, 16) + str(len(st)))
    if res.get("failed"):
        for f in res["failed"]:
            lines.append(f"{f['tag']}: 写文件失败 {f['error']}")
    want = info.get("n_requested", 1)
    if want > len(res["candidates"]):
        lines.append(f"\n提示：只拿到 {len(res['candidates'])} 个互不相同的候选"
                     f"（请求 {want} 个）；加大 --iterations 或换扩胞倍数可再多些。")
    if res.get("dry_run"):
        lines += ["", "（--dry-run 预览：只搜索、未写盘、未打包）"]
        return "\n".join(lines)
    lines += ["", f"导出目录：{b['bundle_dir']}",
              f"清单：    {b['manifest']}",
              f"数据库：  {b['db']}",
              f"SQS 信息：{res['sqs_json']}",
              "", "包内 <编号>/ 目录默认只放该 id 的 POSCAR（显式指定格式时另有 CIF/JSON/XYZ），"
                  "作业模板若生成也直接放编号目录；已在服务器就地生成，无需上传或解压。",
              "", "提示：SQS 不唯一，objective 越小越接近理想随机固溶体；",
              "      弛豫时建议固定体积（ISIF=2），弛豫后再算一次 SRO 确认无序度未退化。"]
    return "\n".join(lines)


# ---------------------------------------------------------------- 入口
def run(cell_path: str, host: str = None, alloy: str = None, supercell=None,
        iterations: int = DEFAULT_ITERATIONS, number: int = 1, seed=None,
        name: str = None, formats=None, jobtm: bool = False,
        dry_run: bool = False, progress=None, workers: int = None) -> dict:
    """CLI 调用入口：读晶胞 → 规划 → 优化 → 落盘打包。"""
    info = engine_info()
    if not info["available"]:
        return {"error": engine_missing_hint()}

    if iterations < MIN_ITERATIONS:
        return {"error": f"--iterations 太小（{iterations}），"
                         f"至少 {MIN_ITERATIONS}；建议 100000 起步"}
    if iterations > MAX_ITERATIONS:
        return {"error": f"--iterations 过大（{iterations}）"}
    if number < 1:
        return {"error": "--number 必须是正整数"}

    cell = load_cell(cell_path)
    if "error" in cell:
        return cell

    p = plan(cell, host, alloy, supercell, iterations, number, seed,
             workers=workers)
    if "error" in p:
        return p
    p["path"] = cell["path"]

    if progress:
        progress("plan", p)
    got = run_optimization(p["config"])
    if "error" in got:
        return got
    cands = got["candidates"][:max(1, int(number))]
    for i, cand in enumerate(cands, 1):
        cand["_tag"] = _tag(i)
    p["n_requested"] = max(1, int(number))
    # 多候选批量评估：无 seed 时按探测到的核数并行，带 seed 时强制单线程
    # （sqsgenerator 带种子要求单线程，评估侧也一致规避）。
    if len(cands) > 1:
        p["evaluation"] = evaluate_candidates(cands, workers=p["workers"],
                                               desc="评估 SQS 候选")
    if dry_run:
        return {"candidates": cands, "info": p, "dry_run": True}

    bname = _safe_name(name or f"sqs-{p['formula_in']}-{p['n_super']}")
    res = export(bname, cands, p, formats=formats,
                 jobtm=jobtm)
    if "error" in res:
        return res
    res.update({"info": p})
    state.log_event("sqs", {"cell": cell["path"], "host": p["host"],
                            "supercell": p["dims"], "alloy": alloy},
                    {"n": len(res["candidates"]),
                     "best": res["candidates"][0]["objective"]})
    return res


# ---------------------------------------------------------------- CLI 入口
def _version() -> str:
    from mcta import version_string
    return version_string()


# ---------------------------------------------------------------- --hull 模式
def _hull_structure_paths(args) -> list:
    """--calc 模式下收集结构文件：目录递归 / 输入 CSV 的路径列。"""
    import csv as _csv

    src_arg = args.struct_dir or args.input or '0_final_result_tot.txt'
    src = _resolve_out(src_arg).expanduser()
    if src.is_dir():
        patterns = [p.strip() for p in args.pattern.split(",") if p.strip()]
        found = []
        for pat in patterns:
            found.extend(str(p) for p in src.rglob(pat) if p.is_file())
        return sorted(set(found))

    if not src.is_file():
        raise ValueError(f"找不到结构源：{src_arg}")

    # CSV 里可以有 Structure_Path / CIF_Path 等列（相对路径相对 CSV 所在目录）
    with src.open(newline="", encoding="utf-8") as f:
        reader = _csv.DictReader(f)
        keys = [k for k in (reader.fieldnames or [])]
        path_col = next((k for k in keys
                         if k.lower() in ("structure_path", "cif_path",
                                          "poscar_path", "structure", "file")),
                        None)
        if path_col is None:
            raise ValueError(
                f"{src.name} 里没有结构路径列（Structure_Path / CIF_Path / ...），"
                "请改用 --struct-dir 指向结构目录")
        found = []
        for row in reader:
            val = (row.get(path_col) or "").strip()
            if not val:
                continue
            p = Path(val).expanduser()
            if not p.is_absolute():
                p = src.parent / p
            if p.is_file():
                found.append(str(p))
            else:
                print(f"提示：跳过不存在的结构 {p}", file=sys.stderr)
    return sorted(set(found))


def _hull_refs(args):
    """解析形成能参考相设置；缺参考源时返回 None（已打印错误）。"""
    # --offline 禁用在线 MP 查询；未给 --mp-data 时自动转 self-hull。
    self_hull = args.self_hull or (args.offline and not args.mp_data)
    mp_key = None if args.offline else (args.mp_key or config.MP_API_KEY or None)

    # self-hull 模式从输入数据自身推导元素参考（或用 --element-dir），
    # 不需要 MP 参考源；只有混合 MP 数据的标准模式才强制要求。
    if not self_hull and not mp_key and not args.mp_data:
        print("ERROR: 需给 --mp-data（离线）或 --mp-key / MP_API_KEY（在线）之一"
              "作为参考相来源；或用 --self-hull / --offline 仅凭输入数据自建凸包。",
              file=sys.stderr)
        return None
    return self_hull, mp_key


def _write_energy_csv(rows: list, dest: str) -> str:
    """把 uMLIP 算出的能量写成形成能模块要求的 CSV。"""
    p = Path(dest).expanduser()
    p.parent.mkdir(parents=True, exist_ok=True)
    import csv as _csv
    with p.open("w", newline="", encoding="utf-8") as f:
        w = _csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        w.writeheader()
        w.writerows(rows)
    print(f"uMLIP 能量：{p}")
    return str(p)


def _finalize_hull(args, input_path: str, calc_name, model, device,
                   self_hull, mp_key, rows=None) -> int:
    """从能量 CSV 计算形成能 / E_above_hull，并可选绘制凸包相图。"""
    mp_path = args.mp_data
    if mp_path and not Path(mp_path).expanduser().is_file():
        if self_hull:
            mp_path = None
        else:
            print(f"ERROR: 找不到离线 MP 数据：{mp_path}", file=sys.stderr)
            return 1

    # self-hull 必须有纯元素端点；--element-dir 会用同一 uMLIP 弛豫元素 CIF。
    if self_hull and not args.element_dir and not args.mp_data:
        formula_rows = rows
        if formula_rows is None:
            # 输入是既有能量 CSV：读取 Chemical_Formula 列判断端点
            try:
                import csv as _csv
                with open(input_path, newline="", encoding="utf-8") as f:
                    formula_rows = list(_csv.DictReader(f))
            except Exception:  # noqa: BLE001
                formula_rows = []
        try:
            from pymatgen.core import Composition
            pure = any(len(Composition(r.get("Chemical_Formula", "")).elements) == 1
                       for r in formula_rows if r.get("Chemical_Formula"))
        except Exception:  # noqa: BLE001
            pure = False
        if not pure:
            print("ERROR: self-hull 需要纯元素端点，但输入结构全是化合物。"
                  "请给 --element-dir <目录>（内含 U.cif / Si.cif 等）"
                  "用同一 uMLIP 计算参考能量，或在输入中包含纯元素结构。",
                  file=sys.stderr)
            return 2

    from mcta.seek._calc_engine import ehull as energy

    try:
        if self_hull:
            df = energy.get_self_hull(
                file_path=input_path, mp_data_path=mp_path,
                use_compatibility=args.compat, element_dir=args.element_dir,
                calculator=calc_name, model=model, device=device)
        else:
            df = energy.get_above_hull_and_formation_energy(
                file_path=input_path, mp_api_key=mp_key,
                mp_data_path=mp_path, use_compatibility=args.compat)
    except Exception as e:  # noqa: BLE001
        print(f"ERROR: 形成能/hull 计算失败：{type(e).__name__}: {e}", file=sys.stderr)
        return 1

    out = _resolve_out(args.out_csv)
    out.parent.mkdir(parents=True, exist_ok=True)
    df.to_csv(out, index=False)
    print(f"形成能/hull 结果：{out}")

    if args.phase:
        # 绘图要求 CSV 里有 Chemical_Formula / formation_energy_per_atom
        try:
            png = energy.plot_phase_diagram(str(out), mp_data=mp_path,
                                            output=str(_resolve_out(args.phase_out)))
            print(f"凸包相图：{png}")
        except Exception as e:  # noqa: BLE001
            print(f"提示：相图绘制跳过（{type(e).__name__}: {e}）", file=sys.stderr)
    return 0


def _resolve_out(path: str) -> Path:
    """相对输出路径落在 --home / MT_SEEK_HOME 工作根下。"""
    p = Path(path).expanduser()
    return p if p.is_absolute() else config.WORKROOT / p


def _resolve_input(path: str) -> Path:
    """输入文件解析：绝对路径原样；相对路径优先当前目录，其次工作根。

    输入是用户给的位置，不能像输出那样一律拼到 --home 下，否则
    ``--home /elsewhere`` 时相对路径的晶胞/吸附质文件会找不到。
    """
    p = Path(path).expanduser()
    if p.is_absolute() or p.exists():
        return p
    alt = config.WORKROOT / p
    return alt if alt.exists() else p


def run_hull(args) -> int:
    """独立 --hull 模式：从能量 CSV 或结构目录算形成能/hull。"""
    if getattr(args, "home", None):
        config.set_home(args.home)
    refs = _hull_refs(args)
    if refs is None:
        return 2
    self_hull, mp_key = refs
    calc_name, model = parse_calc_spec(getattr(args, "calc", "none"),
                                       getattr(args, "model", None))
    device = getattr(args, "device", "cpu")
    input_path = str(_resolve_out(args.input or '0_final_result_tot.txt').expanduser())
    rows = None

    if calc_name:
        avail = availability(calc_name)
        if not avail["available"]:
            print(f"ERROR: {avail['error']}", file=sys.stderr)
            return 2
        if calc_name == "dpa3" and not model:
            print("ERROR: DPA3 需要 --model 指向冻结模型（.pth/.pt）。",
                  file=sys.stderr)
            return 2
        try:
            paths = _hull_structure_paths(args)
        except Exception as e:  # noqa: BLE001
            print(f"ERROR: {e}", file=sys.stderr)
            return 1
        if not paths:
            src_display = _resolve_out(args.struct_dir or args.input
                                       or '0_final_result_tot.txt')
            print(f"ERROR: 没找到结构文件（{src_display}，"
                  f"模式 {args.pattern}）", file=sys.stderr)
            return 1
        calc_csv = _resolve_out(args.calc_csv)
        print(f"uMLIP：{calc_name}  结构 {len(paths)} 个"
              f"{'（先弛豫）' if args.relax else '（单点能）'}", file=sys.stderr)
        try:
            rows, errors = compute_energies(
                paths, calc_name, model=model, device=device,
                relax=args.relax, fmax=args.fmax, max_steps=args.max_steps,
                workers=args.workers, out_dir=str(calc_csv.parent))
        except Exception as e:  # noqa: BLE001
            print(f"ERROR: uMLIP 能量计算失败：{type(e).__name__}: {e}", file=sys.stderr)
            return 1
        for err in errors[:10]:
            print(f"提示：{err}", file=sys.stderr)
        if not rows:
            print("ERROR: 所有结构能量计算均失败", file=sys.stderr)
            return 1
        input_path = _write_energy_csv(rows, str(calc_csv))
    elif not Path(input_path).is_file():
        print(f"ERROR: 找不到能量 CSV：{input_path}", file=sys.stderr)
        return 1

    return _finalize_hull(args, input_path, calc_name, model, device,
                          self_hull, mp_key, rows=rows)


def _plan_progress(stage, p):
    """SQS 规划摘要（SQS 生成与 SQS + --hull 模式共用）。"""
    comp = " ".join(f"{k}{v}" for k, v in p["counts"].items())
    print(f"晶胞 {p['formula_in']}（{p['n_cell']} 原子）→ "
          f"{p['dims'][0]}×{p['dims'][1]}×{p['dims'][2]} = "
          f"{p['n_super']} 原子；随机化 {p['host']} 位 {p['n_host']} 个，"
          f"目标 {comp}；迭代 {p['iterations']}…",
          file=sys.stderr, flush=True)


def _validate_sqs_options(args):
    """校验 SQS 生成侧的格式与引擎；返回 (formats, error_message)。"""
    formats, err = _parse_formats(args.formats)
    if err:
        return None, err
    eng = engine_info()
    if not eng["available"]:
        return None, engine_missing_hint()
    print(f"SQS 引擎：sqsgenerator {eng['version']}", file=sys.stderr, flush=True)
    return formats, None


def run_hull_from_sqs(args) -> int:
    """--hull 与 SQS 输入参数同现：先生成 SQS，再在生成结构上算形成能/hull。"""
    if getattr(args, "home", None):
        config.set_home(args.home)
    refs = _hull_refs(args)
    if refs is None:
        return 2
    self_hull, mp_key = refs
    formats, err = _validate_sqs_options(args)
    if err:
        _print_err(err)
        return 1
    if args.struct_dir:
        print("提示：--hull 与 SQS 输入同用时忽略 --struct-dir/--pattern，"
              "直接在生成的 SQS 结构上算能量。", file=sys.stderr)

    r = run(args.input, host=args.host, alloy=args.alloy,
            supercell=args.supercell or DEFAULT_SUPERCELL, iterations=args.iterations,
            number=args.top_count, seed=args.seed, name=args.name,
            formats=formats, jobtm=args.job_template,
            dry_run=args.dry_run, progress=_plan_progress,
            workers=args.workers)
    if "error" in r:
        _print_err(r["error"])
        return 1
    print(format_report(r, r["info"]))
    if args.dry_run:
        print("（--dry-run 预览：未计算形成能/hull；去掉 --dry-run 将在生成的 SQS 结构上继续计算。）")
        return 0

    calc_name, model = parse_calc_spec(args.calc, args.model)
    if calc_name is None:
        calc_name = "mattersim"
        print("提示：--hull 与 SQS 输入同用需对生成结构算能量，默认 --calc mattersim"
              "（可用 --calc dpa3 --model ... 切换）", file=sys.stderr)
    avail = availability(calc_name)
    if not avail["available"]:
        print(f"ERROR: {avail['error']}", file=sys.stderr)
        return 2
    if calc_name == "dpa3" and not model:
        print("ERROR: DPA3 需要 --model 指向冻结模型（.pth/.pt）。",
              file=sys.stderr)
        return 2

    # 生成的 SQS 候选统一写成 CIF，交给与独立 --hull 模式相同的能量计算链路
    calc_csv = _resolve_out(args.calc_csv)
    struct_dir = calc_csv.parent / "sqs_structures"
    struct_dir.mkdir(parents=True, exist_ok=True)
    paths = []
    for i, cand in enumerate(r["candidates"], 1):
        p = struct_dir / f"{cand.get('_tag', _tag(i))}.cif"
        from mcta.seek._cli import write_structure
        write_structure(cand["structure"].get_sorted_structure(), p)
        paths.append(str(p))
    device = getattr(args, "device", "cpu")
    print(f"uMLIP：{calc_name}  SQS 结构 {len(paths)} 个"
          f"{'（先弛豫）' if args.relax else '（单点能）'}", file=sys.stderr)
    try:
        rows, errors = compute_energies(
            paths, calc_name, model=model, device=device,
            relax=args.relax, fmax=args.fmax, max_steps=args.max_steps,
            workers=args.workers, out_dir=str(calc_csv.parent))
    except Exception as e:  # noqa: BLE001
        print(f"ERROR: uMLIP 能量计算失败：{type(e).__name__}: {e}", file=sys.stderr)
        return 1
    for err in errors[:10]:
        print(f"提示：{err}", file=sys.stderr)
    if not rows:
        print("ERROR: 所有 SQS 结构能量计算均失败", file=sys.stderr)
        return 1
    input_path = _write_energy_csv(rows, str(calc_csv))
    return _finalize_hull(args, input_path, calc_name, model, device,
                          self_hull, mp_key, rows=rows)


def _parse_formats(formt):
    """解析 -F/--formats，返回 (formats, error)。"""
    formats = [f.strip().lower() for f in formt.split(",") if f.strip()]
    unknown = [f for f in formats if f not in config.STRUCT_FORMATS]
    if not formats or unknown:
        return None, (f"ERROR: 无效的结构格式：{', '.join(unknown) or '(空)'}；"
                      f"可选 {', '.join(config.STRUCT_FORMATS_HELP)}")
    return formats, None


def _adsorb_summary_csv(rows: list) -> str:
    lines = ["index,adsorbate,site,site_x,site_y,height_A,bulk,formula,n_sites,file"]
    for r in rows:
        xyz = r["site_xyz"]
        sx = "" if xyz is None else f"{xyz[0]:.4f}"
        sy = "" if xyz is None else f"{xyz[1]:.4f}"
        lines.append(",".join(str(r[k]) for k in
                              ("index", "adsorbate", "site")) + f",{sx},{sy},"
                     + ",".join(str(r[k]) for k in
                                ("height", "bulk", "formula", "n_sites", "file")))
    return "\n".join(lines) + "\n"


def _format_adsorb_report(bundle, slabs: list, entries: list, dry_run: bool = False,
                          summary_csv: str = "", info_json: str = "") -> str:
    lines = ["== mt.sqs 切面与吸附结构报告 =="]
    for s in slabs:
        lines.append(f"块体 {s['tag']}: {s['bulk_formula']} → "
                     f"({','.join(str(x) for x in s['miller'])}) slab "
                     f"{s['slab_formula']}（{s['n_slab']} 原子，{s['layers']} 层），"
                     f"位点 {'/'.join(s['sites']) or '无'} → {s['n_structures']} 个结构")
    lines.append(f"合计 {len(entries)} 个吸附结构")
    if dry_run:
        lines += ["", "（--dry-run 预览：仅列出位点与结构，未写盘、未打包）",
                  "位点示例：" + "  ".join(f"{e['name']}({e['site']})" for e in entries[:12])]
        return "\n".join(lines)
    lines += ["", f"导出目录：{bundle['bundle_dir']}",
              f"清单：    {bundle['manifest']}",
              f"吸附汇总：{summary_csv}",
              f"吸附信息：{info_json}",
              "", "包内 <编号>/ 目录的 POSCAR 已写入 Selective dynamics（底部固定层）；"
                  "CIF/JSON/XYZ 按 -F 指定一并生成。"]
    return "\n".join(lines)


def run_adsorb(args) -> int:
    """--adsorb 模式：切面 + 高对称位点 + 吸附质放置，复用 mcta.seek._gen.adsorb。"""
    from mcta.seek._gen import adsorb
    if getattr(args, "home", None):
        config.set_home(args.home)
    if getattr(args, "hull", False):
        print("ERROR: --adsorb 不能与 --hull 同时使用",
              file=sys.stderr)
        return 2
    formats, err = _parse_formats(args.formats)
    if err:
        _print_err(err)
        return 1
    if args.layers < 1 or args.fix_layers < 0 or args.max_sites < 1 \
            or args.vacuum <= 0 or args.height < 0:
        print("ERROR: --layers/--max-sites 须为正整数，--fix-layers 须为非负整数，"
              "--vacuum 须为正数，--height 须为非负数", file=sys.stderr)
        return 1
    try:
        miller = adsorb.parse_int_tuple(args.miller, 3, "--miller")
        repeat = (adsorb.parse_int_tuple(args.surf_repeat, 3, "--surf-repeat")
                  if args.surf_repeat else None)
    except (TypeError, ValueError) as e:
        print(f"ERROR: {e}", file=sys.stderr)
        return 1

    site_names = [s.strip().lower() for s in args.site.split(",") if s.strip()] or ["all"]
    valid_sites = set(adsorb.ALL_SITES) | set(adsorb.SITE_ALIASES) | {"all"}
    bad_sites = [s for s in site_names if s not in valid_sites]
    if bad_sites:
        print(f"ERROR: 无效位点 {', '.join(bad_sites)}；"
              f"可选 {', '.join(adsorb.ALL_SITES)} 或 all", file=sys.stderr)
        return 1

    custom_mol = None
    if args.ads_file:
        try:
            custom_mol = adsorb.make_molecule_from_file(
                _resolve_input(args.ads_file))
        except Exception as e:  # noqa: BLE001
            print(f"ERROR: 读取自定义吸附质失败：{type(e).__name__}: {e}",
                  file=sys.stderr)
            return 1
        adsorbate_names = [custom_mol.formula]
        print(f"自定义吸附质：{custom_mol.formula}（{args.ads_file}）",
              file=sys.stderr)
    else:
        adsorbate_names = [s.strip() for s in args.adsorbate.split(",") if s.strip()] or ["H"]
        for n in adsorbate_names:
            if n.lower() in ("none", "clean", "bare"):
                continue
            try:
                adsorb.make_molecule(n)
            except ValueError as e:
                print(f"ERROR: {e}", file=sys.stderr)
                return 1

    # 1) 确定块体来源：SQS 合金（-i + -a）或直接读块体文件（-i）
    try:
        if args.input and args.alloy:
            _, err = _validate_sqs_options(args)
            if err:
                _print_err(err)
                return 1
            # 只取 SQS 候选结构，不单独打 SQS 包：最终统一输出吸附结构包，
            # 避免两个 make_bundle 互相覆盖同一导出目录。
            r = run(args.input, host=args.host, alloy=args.alloy,
                    supercell=args.supercell or DEFAULT_SUPERCELL, iterations=args.iterations,
                    number=args.top_count, seed=args.seed, name=args.name,
                    formats=formats, jobtm=args.job_template,
                    dry_run=True, progress=_plan_progress,
                    workers=args.workers)
            if "error" in r:
                _print_err(r["error"])
                return 1
            sqs_info = r["info"]
            slab_miller = _scale_miller_for_supercell(miller, sqs_info["dims"])
            comp = " ".join(f"{k}{v}" for k, v in sqs_info["counts"].items())
            print(f"SQS 块体：{sqs_info['formula_in']} → "
                  f"{sqs_info['dims'][0]}×{sqs_info['dims'][1]}×{sqs_info['dims'][2]}，"
                  f"目标 {comp}，候选 {len(r['candidates'])} 个"
                  f"（objective {r['candidates'][0]['objective']:.5f}）",
                  file=sys.stderr, flush=True)
            bulks = [(cand.get("_tag", _tag(i)),
                      adsorb.load_structure(cand["structure"]))
                     for i, cand in enumerate(r["candidates"], 1)]
        elif args.input:
            st = adsorb.load_structure(_resolve_input(args.input))
            # -x 只在用户显式给出时生效（默认不扩胞）；倍数全为 1 视为不扩胞
            if args.supercell:
                rep = parse_supercell(args.supercell)
                if rep.get("error"):
                    print(f"ERROR: {rep['error']}", file=sys.stderr)
                    return 1
                if rep["dims"] != [1, 1, 1]:
                    st = st * tuple(rep["dims"])
            slab_miller = _scale_miller_for_supercell(miller, rep["dims"]) \
                if args.supercell else miller
            bulks = [("bulk", st)]
            sqs_info = None
        else:
            print("ERROR: --adsorb 需要 -i/--input 指定块体结构文件；"
                  "配合 -a/--alloy 可先生成 SQS 合金块体再切面",
                  file=sys.stderr)
            return 2

        # 2) 切面 → 位点 → 吸附结构
        all_entries, slab_summaries = [], []
        for tag, bulk in bulks:
            slab = adsorb.make_slab(bulk, miller=slab_miller, layers=args.layers,
                                    vacuum=args.vacuum, shift=args.slab_shift)
            if repeat is not None:
                slab = slab * repeat
            entries = adsorb.build_adsorption_structures(
                slab, adsorbates=adsorbate_names, sites=site_names,
                height=args.height, fix_layers=args.fix_layers,
                max_per_kind=args.max_sites, molecule=custom_mol, tag=tag)
            slab_summaries.append({
                "tag": tag, "bulk_formula": bulk.formula,
                "slab_formula": slab.formula, "n_slab": len(slab),
                "miller": list(miller), "layers": args.layers,
                "sites": adsorb.available_sites(slab),
                "n_structures": len(entries),
            })
            for e in entries:
                e.update({"bulk_tag": tag, "miller": list(miller),
                          "layers": args.layers, "vacuum": args.vacuum,
                          "fix_layers": args.fix_layers})
                all_entries.append(e)
    except Exception as e:  # noqa: BLE001
        print(f"ERROR: 构建吸附结构失败：{type(e).__name__}: {e}",
              file=sys.stderr)
        return 1

    if not all_entries:
        avail = sorted({s for summary in slab_summaries for s in summary.get("sites", [])})
        hint = f"；当前表面可用位点：{'/'.join(avail)}" if avail else ""
        print(f"ERROR: 没有生成任何吸附结构（检查 --site / --adsorbate）{hint}",
              file=sys.stderr)
        return 1

    if args.dry_run:
        print(_format_adsorb_report(None, slab_summaries, all_entries, dry_run=True))
        return 0

    # 3) 落盘打包（复用 seek 的导出链路，POSCAR 保留 Selective dynamics）
    exported, rows = [], []
    for i, e in enumerate(all_entries, 1):
        mp_id = _safe_name(f"{i:02d}-{e['name']}")
        out_dir = config.STAGING_CACHE / mp_id
        if out_dir.exists():
            shutil.rmtree(out_dir, ignore_errors=True)
        w = write_structure_files(mp_id, e["structure"].as_dict(),
                                  formats=formats, out_dir=str(out_dir),
                                  jobtm=args.job_template)
        if "error" in w:
            print(f"提示：{mp_id} 写文件失败：{w['error']}", file=sys.stderr)
            continue
        meta = w["meta"]
        exported.append({"mp_id": mp_id, "export_dir": w["export_dir"],
                         "meta": meta, "e_above_hull_eV": "", "band_gap_eV": ""})
        poscar = w["files"].get("poscar") or next(iter(w["files"].values()), "")
        rows.append({"index": mp_id, "adsorbate": e["adsorbate"],
                     "site": e["site"], "site_xyz": e["site_xyz"],
                     "height": e["height"], "bulk": e["bulk_tag"],
                     "formula": meta.get("formula", ""),
                     "n_sites": meta.get("n_sites", ""),
                     "file": Path(poscar).name})
    if not exported:
        print("ERROR: 吸附结构全部写文件失败", file=sys.stderr)
        return 1

    bname = _safe_name(args.name or f"ads-{len(bulks)}-{'-'.join(adsorbate_names)}")
    extra = {
        "adsorption.json": json.dumps({
            "module": "mcta.seek._gen.adsorb",
            "miller": list(miller), "layers": args.layers,
            "vacuum": args.vacuum, "height": args.height,
            "fix_layers": args.fix_layers, "max_sites": args.max_sites,
            "surface_repeat": args.surf_repeat, "adsorbates": adsorbate_names,
            "sites": site_names, "slabs": slab_summaries,
            "sqs": {"input": sqs_info.get("path"), "dims": sqs_info.get("dims"),
                    "counts": sqs_info.get("counts"),
                    "iterations": sqs_info.get("iterations"),
                    "seed": sqs_info.get("seed")} if sqs_info else None,
            "structures": [{k: v for k, v in e.items() if k != "structure"}
                           for e in all_entries],
        }, ensure_ascii=False, indent=1),
        "adsorption_summary.csv": _adsorb_summary_csv(rows),
    }
    if sqs_info:
        extra["sqs.json"] = json.dumps(
            _summary_json(bname, sqs_info, r["candidates"]),
            ensure_ascii=False, indent=1)
    b = make_bundle(bname, exported, source="mcta.seek._gen.adsorb 切面 + 吸附结构",
                    extra_files=extra)
    if "error" in b:
        print(f"ERROR: {b['error']}", file=sys.stderr)
        return 1
    state.log_event("adsorb", {"name": bname, "n": len(exported),
                               "miller": list(miller), "adsorbates": adsorbate_names},
                    {"dir": b["bundle_dir"]})
    print(_format_adsorb_report(
        b, slab_summaries, all_entries,
        summary_csv=str(Path(b["bundle_dir"]) / "adsorption_summary.csv"),
        info_json=str(Path(b["bundle_dir"]) / "adsorption.json")))
    return 0


_SUB_HELP = (
    ("run", "special quasirandom structure (SQS) generation (default)"),
    ("hull", "formation energy / E_above_hull + convex hull phase diagram"),
    ("adsorb", "slab + adsorbate generation (via mcta.seek._gen.adsorb)"),
    ("tools", "structure utilities: perturb / md / ela / qha / tc / doping / mutate / am-order"),
)

_TOP_DESCRIPTION = """mt.sqs: special quasirandom structures, formation-energy hull and slab adsorption

    Without a subcommand it runs as `run`, e.g. mt.sqs -i POSCAR -a Cu,Au equals mt.sqs run -i POSCAR -a Cu,Au.
    The options below are `run` options; use
    mt.sqs <subcommand> -h for subcommand-specific options."""

_TOP_EPILOG = """
Example:
  mt.sqs -i POSCAR -a Cu,Au -x 3,3,3          # default: SQS generation
  mt.sqs hull -i 0_final_result_tot.txt -p    # formation energy / hull + phase diagram
  mt.sqs adsorb -i POSCAR --miller 1,1,1 --adsorbate CO
"""


def _base_parser(prog, description, epilog=None) -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(
        prog=prog,
        add_help=False,
        allow_abbrev=False,
        description=description,
        epilog=epilog,
        formatter_class=_ShortHelpFormatter,
    )
    ap.add_argument('-h', '-H', "--help", action="help",
                    help='show this help message and exit')
    ap.add_argument('-v', '-V', "--version", action="version", version=_version())
    return ap


def _add_sqs_input(ap, *, input_help, supercell_help) -> None:
    inp = ap.add_argument_group("Input and alloy")
    inp.add_argument('-i', "--input", type=str, metavar="PATH", default=None,
                     help=input_help)
    inp.add_argument("--host", type=str, metavar="SYM", default=None,
                     help="atomic site to randomize; auto-selected for one element, required explicitly for multiple")
    inp.add_argument('-a', "--alloy", type=str, metavar="SPEC", default=None,
                     help="alloy composition on that site, at least two species: fractions Cu:0.5,Au:0.5; equal Cu,Au; counts Cu:27,Au:27")
    inp.add_argument('-x', '--supercell', type=str, default=None, metavar="D",
                     help=supercell_help)

    srch = ap.add_argument_group("SQS search")
    srch.add_argument("--iterations", type=int, default=DEFAULT_ITERATIONS,
                      metavar="N",
                      help=f"number of SQS search iterations (default {DEFAULT_ITERATIONS}; "
                           f"min {MIN_ITERATIONS}, max {MAX_ITERATIONS})")
    srch.add_argument('-k', '--top-count', type=int, default=1, metavar="K",
                      help="export K distinct candidates sorted by objective ascending (default 1)")
    srch.add_argument('-S', '--seed', type=int, default=None, metavar="N",
                      help="random seed for reproducible results (forces single-thread execution)")


def _add_output(ap) -> None:
    out = ap.add_argument_group("Output and execution")
    out.add_argument('-W', "--workers", type=int, default=None, metavar="N",
                     help="number of parallel threads/processes (forced to 1 with -S)")
    out.add_argument('-n', '--name', type=str, metavar="NAME",
                     help="export bundle name (default sqs-formula-natoms)")
    out.add_argument('-F', '--formats', type=str, metavar="FMTS",
                     default=",".join(config.DEFAULT_FORMATS_HELP),
                     help="comma-separated structure formats (case-insensitive): "
                          + ", ".join(config.STRUCT_FORMATS_HELP)
                          + f" (default {','.join(config.DEFAULT_FORMATS_HELP)})")
    out.add_argument('-j', '--job-template', action="store_true",
                     help="also generate INCAR / KPOINTS / slurm templates")
    out.add_argument('--dry-run', action="store_true",
                     help="preview only: search without writing/archiving, print candidate objectives")
    out.add_argument("--home", type=str, metavar="DIR",
                     help="working root directory, default current directory")


def build_run_parser() -> argparse.ArgumentParser:
    """`mt.sqs run`：自定义晶胞 -> 特殊准随机结构（SQS）。"""
    ap = _base_parser("mt.sqs run",
                      "mt.sqs run — custom cell -> special quasirandom structure (SQS) generation. "
                      "The SQS engine is sqsgenerator (C++), offline, with no Materials Project key needed.")
    _add_sqs_input(ap,
                   input_help="input: unit-cell file (POSCAR / CONTCAR / CIF / JSON, etc.)",
                   supercell_help=f"supercell repeats such as 3,3,3 / 3 / 2x2x1; default {DEFAULT_SUPERCELL}")
    _add_output(ap)
    return ap


def build_hull_parser() -> argparse.ArgumentParser:
    """`mt.sqs hull`：形成能 / E_above_hull 与凸包相图。"""
    ap = _base_parser("mt.sqs hull",
                      "mt.sqs hull — formation energy / E_above_hull + convex hull phase diagram. "
                      "With -i/-a, SQS structures are generated first and energies are computed on them.")
    _add_sqs_input(ap,
                   input_help="input: energy CSV or structure directory "
                              "(default 0_final_result_tot.txt); with -a/--alloy, generate SQS first",
                   supercell_help=f"supercell repeats such as 3,3,3 / 3 / 2x2x1; "
                                  f"default {DEFAULT_SUPERCELL} when generating SQS with -a")
    hull = ap.add_argument_group("Formation energy and reference phases")
    hull.add_argument('--mp-data', default=None, metavar="JSON",
                      help="offline MP data JSON (recommended for offline mode)")
    hull.add_argument('--mp-key', default=None, metavar="KEY",
                      help="Materials Project API key (online mode; default: MP_API_KEY)")
    hull.add_argument('--offline', action='store_true',
                      help="disable online MP queries; auto-enables --self-hull when --mp-data is absent")
    hull.add_argument('-C', '--compat', action='store_true',
                      help="apply MP2020 energy compatibility corrections")
    hull.add_argument('--self-hull', action='store_true',
                      help="build convex hull from input structures + elemental references only (no MP mixing)")
    hull.add_argument('--element-dir', default=None, metavar="DIR",
                      help="elemental reference CIF directory (self-hull mode, <Symbol>.cif)")
    hull.add_argument('-o', '--out-csv', default='Hull_result.csv', metavar="CSV",
                      help="CSV of --hull results (default Hull_result.csv)")
    hull.add_argument('-p', '--phase', action='store_true',
                      help="also plot the convex hull phase diagram (binary/ternary/quaternary)")
    hull.add_argument('--phase-out', default='phase_diagram.png', metavar="PNG",
                      help="phase diagram output file (default phase_diagram.png; "
                           "relative paths are anchored at the working root --home/MT_SEEK_HOME/current dir)")

    calc = ap.add_argument_group("Energy source and uMLIP")
    calc.add_argument('--calc', metavar='CALC', choices=("none",) + UMLIP_CALCULATORS, default='none',
                      help="energy source for formation energy/hull: none reads the CSV from -i (--hull only, no -a); "
                           "mattersim/dpa3 evaluate energies on-the-fly with uMLIP; "
                           "defaults to mattersim when combined with -i/-a (can be changed to dpa3)")
    calc.add_argument('--model', default=None, metavar="MODEL",
                      help="uMLIP model: mattersim name/path, or dp pretrained DPA model name/path")
    calc.add_argument('--device', metavar='DEV', choices=('cpu', 'cuda'), default='cpu',
                      help="uMLIP device (default cpu)")
    calc.add_argument('--struct-dir', default=None, metavar="DIR",
                      help="structure directory (--hull only, no -a; defaults to -i; recursively finds CIF/POSCAR)")
    calc.add_argument('--pattern', default='*.cif', metavar="GLOB",
                      help="structure file glob pattern (default *.cif)")
    calc.add_argument('--relax', action='store_true',
                      help="relax structures before evaluating energies (default: single-point)")
    calc.add_argument('--fmax', type=float, default=0.05, metavar="F",
                      help="relaxation force convergence threshold in eV/Angstrom (default 0.05)")
    calc.add_argument('--max-steps', type=int, default=200, metavar="N",
                      help="maximum relaxation steps (default 200)")
    calc.add_argument('--calc-csv', default='uMLIP_energy.csv', metavar="CSV",
                      help="intermediate CSV of uMLIP energies (default uMLIP_energy.csv)")


    _add_output(ap)
    return ap


def build_tools_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="mt.sqs tools", description="Structure utilities")
    sub = p.add_subparsers(dest="tool")
    # perturb
    pp = sub.add_parser("perturb", help="Structure perturbation")
    pp.add_argument("cif", nargs="?", default="POSCAR")
    pp.add_argument("--post", action="store_true", help="Perturb energy post-processing")
    pp.add_argument("--viz", action="store_true", help="Perturb RDF visualization")
    # md
    mp = sub.add_parser("md", help="NVT molecular dynamics")
    mp.add_argument("cif", nargs="?", default="POSCAR")
    mp.add_argument("--post", action="store_true", help="MD trajectory post-processing")
    # ela
    ep = sub.add_parser("ela", help="Elastic constants")
    ep.add_argument("cif", nargs="?", default="POSCAR")
    ep.add_argument("--post", action="store_true", help="ELA result summary")
    # qha
    qp = sub.add_parser("qha", help="Quasi-harmonic approximation")
    qp.add_argument("cif", nargs="?", default="POSCAR")
    qp.add_argument("--phonon", action="store_true", help="Embedded phonon")
    # tc
    tp = sub.add_parser("tc", help="Thermal conductivity")
    tp.add_argument("cif", nargs="?", default="POSCAR")
    tp.add_argument("--forces", action="store_true", help="Force calculation + kappa")
    # doping
    dp = sub.add_parser("doping", help="Doped structure")
    dp.add_argument("cif")
    dp.add_argument("dopant")
    # mutate
    up = sub.add_parser("mutate", help="Structure mutation")
    up.add_argument("cif", nargs="?", default="POSCAR")
    # am-order
    ap2 = sub.add_parser("am-order", help="Order parameter sorting")
    ap2.add_argument("dir", nargs="?", default=".")
    return p


def build_adsorb_parser() -> argparse.ArgumentParser:
    """`mt.sqs adsorb`：切面 + 吸附质放置。"""
    ap = _base_parser("mt.sqs adsorb",
                      "mt.sqs adsorb — slab cleavage + adsorbate placement (via mcta.seek._gen.adsorb). "
                      "With -i/-a, an SQS alloy bulk is generated first, then cleaved and decorated.")
    _add_sqs_input(ap,
                   input_help="input: bulk structure file (POSCAR / CONTCAR / CIF / JSON, etc.); "
                              "with -a/--alloy, generate an SQS alloy bulk first",
                   supercell_help="bulk supercell repeats such as 3,3,3 / 3 / 2x2x1; no expansion by default")
    surf = ap.add_argument_group("Surface cleavage and adsorption")
    surf.add_argument("--miller", default="1,1,1", metavar="HKL",
                      help="surface Miller indices in unit-cell coordinates, e.g. 1,1,1 / "
                           "1,0,0 / 1,1,0 (auto-scaled when -x expands the bulk; default 1,1,1)")
    surf.add_argument("--layers", type=int, default=4, metavar="N",
                      help="number of atomic layers in the slab (default 4)")
    surf.add_argument("--vacuum", type=float, default=14.0, metavar="A",
                      help="slab vacuum thickness in Angstrom (default 14.0)")
    surf.add_argument("--adsorbate", default="H", metavar="SPEC",
                      help="adsorbate, comma-separated: H,O,N,C,S,OH,CO,NO,H2O,NH3,CH3,CO2,H2,O2,N2; "
                           "none outputs a clean slab only (default H)")
    surf.add_argument("--ads-file", default=None, metavar="FILE",
                      help="custom adsorbate structure file (first atom is the binding atom, oriented toward +z; overrides --adsorbate)")
    surf.add_argument("--site", default="all", metavar="SITES",
                      help="adsorption sites: top,bridge,fcc,hcp,hollow,all (default all)")
    surf.add_argument("--height", type=float, default=2.0, metavar="A",
                      help="height of the binding atom above the surface in Angstrom (default 2.0)")
    surf.add_argument("--fix-layers", type=int, default=2, metavar="N",
                      help="fix the bottom N atomic layers via POSCAR Selective dynamics (default 2)")
    surf.add_argument("--max-sites", type=int, default=1, metavar="N",
                      help="maximum N representative sites per site type (default 1; increase for disordered alloys)")
    surf.add_argument("--surf-repeat", default=None, metavar="D",
                      help="surface supercell repeats, e.g. 2,2,1 (default: no expansion)")
    surf.add_argument("--slab-shift", type=float, default=0.0, metavar="F",
                      help="fractional shift of the cleavage plane along its normal (default 0.0)")


    _add_output(ap)
    return ap


def build_parser() -> argparse.ArgumentParser:
    """顶层入口：`-h` 展示 `run` 全部参数与子命令（与 mt.seek -h 一致）。"""
    ap = build_run_parser()
    ap.prog = "mt.sqs"
    ap.description = _TOP_DESCRIPTION
    ap.epilog = _TOP_EPILOG
    subs = ap.add_subparsers(metavar="{run,hull,adsorb,tools}")
    for name, text in _SUB_HELP:
        subs.add_parser(name, help=text, add_help=False)
    return ap


def _print_err(msg) -> None:
    """统一错误输出前缀（与 mt.seek / mt.srss 一致），避免重复 ERROR:。"""
    text = str(msg)
    if not text.startswith("ERROR:"):
        text = "ERROR: " + text
    print(text, file=sys.stderr)


def _ensure_utf8_output() -> None:
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:  # noqa: BLE001
            try:
                stream.reconfigure(errors="replace")
            except Exception:  # noqa: BLE001
                pass


def main(argv=None) -> int:
    _ensure_utf8_output()
    raw = list(sys.argv[1:] if argv is None else argv)
    if not raw:
        build_parser().print_help()
        return 0

    if raw[0] in ("run", "hull", "adsorb", "tools"):
        subcmd, rest, has_subcmd = raw[0], raw[1:], True
    else:
        subcmd, rest, has_subcmd = "run", raw, False

    if subcmd == "perturb":
        from mcta.seek._gen.generation_tools import cmd_perturb
        if "--post" in rest:
            from mcta.seek._calc_engine.energy_calc import cmd_perturb_post
            csv_p = [r for r in rest if r != "--post" and not r.startswith("-")]
            return cmd_perturb_post(csv_p[0] if csv_p else "energy_results.csv")
        if "--viz" in rest:
            from mcta.seek._viz.perturb_viz import cmd_perturb_viz
            cif_dir = [r for r in rest if r != "--viz" and not r.startswith("-")]
            return cmd_perturb_viz(cif_dir[0] if cif_dir else "perturbed")
        cif = rest[0] if rest else "POSCAR"
        return cmd_perturb(cif)
    if subcmd == "md":
        from mcta.seek._calc_engine.md import cmd_md
        if "--post" in rest:
            from mcta.seek._calc_engine.md import cmd_md_post
            traj = [r for r in rest if r != "--post" and not r.startswith("-")]
            return cmd_md_post(traj[0] if traj else "md.traj")
        cif = rest[0] if rest else "POSCAR"
        return cmd_md(cif, steps=1000, temp=300)
    if subcmd == "md-post":
        from mcta.seek._calc_engine.md import cmd_md_post
        traj = rest[0] if rest else "md/md.traj"
        return cmd_md_post(traj)
    if subcmd == "ela":
        from mcta.seek._calc_engine.mechanical import cmd_ela
        if "--post" in rest:
            from mcta.seek._calc_engine.mechanical import cmd_ela_post
            ela_dat = [r for r in rest if r != "--post" and not r.startswith("-")]
            return cmd_ela_post(ela_dat[0] if ela_dat else "ela_tot.dat")
        cif = rest[0] if rest else "POSCAR"
        return cmd_ela(cif)
    if subcmd == "qha":
        from mcta.seek._calc_engine.mechanical import cmd_qha
        cif = rest[0] if rest and not rest[0].startswith("--") else "POSCAR"
        with_phonon = "--phonon" in rest
        return cmd_qha(cif, with_phonon=with_phonon)
    if subcmd == "tc":
        from mcta.seek._calc_engine.mechanical import cmd_tc
        cif = rest[0] if rest and not rest[0].startswith("--") else "POSCAR"
        run_forces = "--forces" in rest
        return cmd_tc(cif, run_forces=run_forces)
    if subcmd == "doping":
        from mcta.seek._gen.generation_tools import cmd_doping
        cif = rest[0] if rest else "POSCAR"
        dopant = rest[1] if len(rest) > 1 else "Fe"
        return cmd_doping(cif, dopant)
    if subcmd == "perturb-post":
        from mcta.seek._calc_engine.energy_calc import cmd_perturb_post
        csv_p = rest[0] if rest else "energy_results.csv"
        return cmd_perturb_post(csv_p)
    if subcmd == "perturb-viz":
        from mcta.seek._viz.perturb_viz import cmd_perturb_viz
        cif_dir = rest[0] if rest else "perturbed"
        return cmd_perturb_viz(cif_dir)
    # ela --post 已在 ela 主分支处理
    if subcmd == "am-order":
        from mcta.seek._select.ordering import cmd_am_order
        cif_dir = rest[0] if rest else "."
        return cmd_am_order(cif_dir)
    if subcmd == "mutate":
        from mcta.seek._gen.generation_tools import cmd_mutate
        cif = rest[0] if rest else "POSCAR"
        return cmd_mutate(cif)
    if subcmd == "hull":
        ap = build_hull_parser()
        args = ap.parse_args(rest)
        args.hull = True
        args.adsorb = False
        _, fmt_err = _parse_formats(args.formats)
        if fmt_err:
            _print_err(fmt_err)
            return 1
        if args.input and args.alloy:
            return run_hull_from_sqs(args)
        return run_hull(args)

    if subcmd == "tools":
        ap = build_tools_parser()
        args = ap.parse_args(rest)
        tool = args.tool
        if tool == "perturb":
            if args.post:
                from mcta.seek._calc_engine.energy_calc import cmd_perturb_post
                return cmd_perturb_post("energy_results.csv")
            if args.viz:
                from mcta.seek._viz.perturb_viz import cmd_perturb_viz
                return cmd_perturb_viz("perturbed")
            from mcta.seek._gen.generation_tools import cmd_perturb
            return cmd_perturb(args.cif)
        elif tool == "md":
            if args.post:
                from mcta.seek._calc_engine.md import cmd_md_post
                return cmd_md_post("md.traj")
            from mcta.seek._calc_engine.md import cmd_md
            return cmd_md(args.cif)
        elif tool == "ela":
            if args.post:
                from mcta.seek._calc_engine.mechanical import cmd_ela_post
                return cmd_ela_post("ela_tot.dat")
            from mcta.seek._calc_engine.mechanical import cmd_ela
            return cmd_ela(args.cif)
        elif tool == "qha":
            from mcta.seek._calc_engine.mechanical import cmd_qha
            return cmd_qha(args.cif, with_phonon=args.phonon)
        elif tool == "tc":
            from mcta.seek._calc_engine.mechanical import cmd_tc
            return cmd_tc(args.cif, run_forces=args.forces)
        elif tool == "doping":
            from mcta.seek._gen.generation_tools import cmd_doping
            return cmd_doping(args.cif, args.dopant)
        elif tool == "mutate":
            from mcta.seek._gen.generation_tools import cmd_mutate
            return cmd_mutate(args.cif)
        elif tool == "am-order":
            from mcta.seek._select.ordering import cmd_am_order
            return cmd_am_order(args.dir)
        else:
            ap.print_help()
            return 0

    if subcmd == "adsorb":
        ap = build_adsorb_parser()
        args = ap.parse_args(rest)
        args.hull = False
        args.adsorb = True
        _, fmt_err = _parse_formats(args.formats)
        if fmt_err:
            _print_err(fmt_err)
            return 1
        return run_adsorb(args)

    ap = build_run_parser() if has_subcmd else build_parser()
    args = ap.parse_args(rest)
    args.hull = False
    args.adsorb = False

    _, fmt_err = _parse_formats(args.formats)
    if fmt_err:
        _print_err(fmt_err)
        return 1

    if not (args.input and args.alloy):
        print("ERROR: SQS generation requires -i/--input and -a/--alloy; "
              "use 'mt.sqs hull' for formation energy / E_above_hull calculations "
              "or 'mt.sqs adsorb' for slab + adsorbate generation", file=sys.stderr)
        return 1

    if args.home:
        config.set_home(args.home)

    formats, err = _validate_sqs_options(args)
    if err:
        _print_err(err)
        return 1

    r = run(args.input, host=args.host, alloy=args.alloy,
            supercell=args.supercell or DEFAULT_SUPERCELL, iterations=args.iterations,
            number=args.top_count, seed=args.seed, name=args.name,
            formats=formats, jobtm=args.job_template,
            dry_run=args.dry_run, progress=_plan_progress, workers=args.workers)
    if "error" in r:
        _print_err(r["error"])
        return 1
    print(format_report(r, r["info"]))
    return 0


if __name__ == "__main__":
    sys.exit(main())

"""MP 连接、检索与单个结构下载（mcta.seek._data 子模块）。"""
from __future__ import annotations  # Python 3.9 也能解析 dict | None 等注解
import logging

logger = logging.getLogger(__name__)


import atexit
import importlib.util
import json
import os
import re
import sys
import time
import warnings
from pathlib import Path

from mcta.seek import config
from mcta.seek._select import state


_MPR = {"key": None, "client": None}

# C++ ABI 自动修复只重试一次，避免 libstdc++ 路径本身有问题时无限 exec。
_CXXABI_ENV = "MTA_SEEK_CXXABI_FIX"


def _is_cxx_abi_error(exc: ImportError) -> bool:
    """是否是 libstdc++ / CXXABI / GLIBC 版本不匹配。"""
    msg = str(exc) or ""
    return any(k in msg for k in ("CXXABI", "GLIBC", "libstdc++"))


def _restart_with_env_libstdcxx() -> bool:
    """用当前 Python 环境的 libstdc++ 原地重启命令。

    LD_LIBRARY_PATH 是动态链接器在进程启动时读取的，运行中改 os.environ
    对已加载的扩展无效，所以这里用 os.execve 重启；标记环境变量保证只重试
    一次。仅 posix 且当前环境确实带有 libstdc++.so.6 时才尝试。
    """
    if os.name != "posix" or os.environ.get(_CXXABI_ENV):
        return False
    lib_dir = Path(sys.prefix) / "lib"
    if not (lib_dir / "libstdc++.so.6").exists():
        return False
    env = os.environ.copy()
    current = env.get("LD_LIBRARY_PATH", "")
    parts = [item for item in current.split(os.pathsep) if item]
    if str(lib_dir) in parts:
        return False
    env["LD_LIBRARY_PATH"] = str(lib_dir) + (os.pathsep + current if current else "")
    env[_CXXABI_ENV] = "1"
    # 只有真实的脚本入口才能原样重启；python -c / -m 无法从 argv 重建，
    # 这种情况下保留错误提示，让用户按提示手动设置环境变量。
    script = sys.argv[0] if sys.argv and sys.argv[0] else ""
    if not script or script.startswith("-") or not os.path.isfile(script):
        return False
    argv = [sys.executable, os.path.abspath(script), *sys.argv[1:]]
    print("检测到 C++ 运行库版本不匹配，已自动使用当前环境的 libstdc++ 重启命令…",
          file=sys.stderr, flush=True)
    try:
        os.execve(sys.executable, argv, env)
    except OSError:
        return False
    return True


def _rester():
    """取复用的 MPRester（一个进程一个连接）。

    实测（MP 官方 API，20 个结构）：每个结构新建连接 19.4s，复用后 10.4s
    —— 每结构省约 0.45s，20 个结构就要白等 9 秒。
    """
    from mp_api.client import MPRester
    key = config.MP_API_KEY
    if _MPR["client"] is None or _MPR["key"] != key:
        close_rester()
        _MPR["client"] = MPRester(key)
        _MPR["key"] = key
    return _MPR["client"]


def close_rester() -> None:
    """关闭复用的连接（进程退出时自动调用）。"""
    client = _MPR["client"]
    _MPR["client"] = None
    _MPR["key"] = None
    if client is not None:
        try:
            client.__exit__(None, None, None)
        except Exception:  # noqa: BLE001
            logger.debug("忽略异常：close_rester", exc_info=True)


atexit.register(close_rester)


def _format_mp_import_error(exc: ImportError) -> str:
    """把 mp_api.client 导入失败翻译成可定位的报错，而不是笼统说没装。"""
    msg = str(exc) or exc.name or type(exc).__name__
    hint = ""
    if _is_cxx_abi_error(exc):
        lib_dir = Path(sys.prefix) / "lib"
        hint = (f"\n  提示：这是 C++ 运行库版本不匹配（常见于 scipy/numpy 的二进制扩展）。"
                f"\n  若自动重启后仍失败，可手动执行："
                f"export LD_LIBRARY_PATH={lib_dir}:$LD_LIBRARY_PATH 后重试")
    return f"mp-api 依赖导入失败：{type(exc).__name__}: {msg}{hint}"


def _check_mp_api() -> dict | None:
    """探测 mp_api.client 能否导入；返回错误 dict 或 None。"""
    try:
        __import__("mp_api.client")
    except ImportError as exc:
        if exc.name == "mp_api" or importlib.util.find_spec("mp_api") is None:
            return {"error": "未安装 mp-api：pip install mp-api"}
        if _is_cxx_abi_error(exc):
            _restart_with_env_libstdcxx()  # 成功时不会返回；失败则给出下方提示
        return {"error": _format_mp_import_error(exc)}
    return None


# 网络抖动/限流时可重试的特征
_TRANSIENT = ("429", "500", "502", "503", "504", "timed out", "timeout",
              "connection reset", "connection aborted", "temporarily unavailable")


def _is_transient(exc: Exception) -> bool:
    s = f"{type(exc).__name__}: {exc}".lower()
    return any(t in s for t in _TRANSIENT)


def _with_retry(fn, *args, attempts: int = 3, **kwargs):
    """对瞬时错误做指数退避重试；非瞬时错误立即抛出。

    fn 每次重试都会被重新调用，所以传进来的应是"自己取连接"的闭包
    （如 lambda: _rester().xxx(...)），否则重连后仍在用已关闭的旧客户端。
    """
    delay = 1.0
    for i in range(attempts):
        try:
            return fn(*args, **kwargs)
        except Exception as e:  # noqa: BLE001
            if i == attempts - 1 or not _is_transient(e):
                raise
            time.sleep(delay)
            delay *= 2
            close_rester()          # 连接可能已损坏，下次调用会重连
    raise RuntimeError("unreachable")


# ---------------------------------------------------------------- 内部工具
# Windows 保留设备名：即使带扩展名也不能作为文件名/目录名
_RESERVED = {"con", "prn", "aux", "nul",
             *(f"com{i}" for i in range(1, 10)),
             *(f"lpt{i}" for i in range(1, 10))}


def _safe_name(text: str) -> str:
    """把任意输入压成单层、安全的目录名。

    首尾的点一律剥掉，因此 "." 与 ".." 不可能作为结果返回（两者会把
    导出目录指向工作根本身），剩下的字符不含路径分隔符。
    """
    name = re.sub(r"[^A-Za-z0-9._-]+", "-", str(text or "")).strip(".-")
    stem, dot, tail = name.partition(".")
    if stem.lower() in _RESERVED:      # 跨平台：Windows 上 CON/NUL 等不可用
        name = f"{stem}-x{dot}{tail}"
    return name or "batch"


def _checked_export_dir(name: str) -> Path:
    """返回 EXPORT_ROOT/<name>，并确认它确实是 EXPORT_ROOT 的直接子目录。

    这是 rmtree 之前的最后一道闸：任何能跳出工作根目录的名字都被拒绝，
    避免把工作根本身或别的导出包当成待清理目标。
    """
    root = config.export_dir_for(name)
    if root.resolve().parent != config.EXPORT_ROOT.resolve():
        raise ValueError(f"非法的包裹名：{name!r}（会写到导出目录之外）")
    return root


def _to_structure(structure_dict: dict):
    from pymatgen.core import Structure
    return Structure.from_dict(structure_dict)


_DIMS = ("3D", "2D", "1D", "0D")


def _dimensionality(st) -> str:
    """结构的成键维度：'3D' / '2D' / '1D' / '0D'，无法判断时返回 '?'。

    先用 Larsen 的图方法做快路径：它只处理一个晶胞的成键图，判定为 3D 时
    可直接返回（大晶胞上比 Cheon 快 5～7 倍，实测 72 原子 160ms vs 1066ms）。
    非 3D 时再用 Cheon 的成键网络复核 —— 层状结构（含 c≈a 的菱面体堆垛）
    只有 Cheon 判得准，不会漏判 3R-MoS2 这类结构。

    小晶胞（<=24 原子）跳过 Larsen：Cheon 在几十个原子上本来就只要几毫秒，
    而 CrystalNN 首次调用要花 1 秒多做导入，反而拖慢最常见的 3 原子体系。

    注意：两种方法对离子晶体（NaCl、MgO）都会给出非标准标签
    （Cheon 返回 "intercalated ion"，Larsen 返回 0），一律退回晶格判据归一化，
    否则 manifest 里会出现 3D/2D 之外的野值。
    """
    if len(st) > 24:
        try:
            from pymatgen.analysis.dimensionality import get_dimensionality_larsen
            from pymatgen.analysis.graphs import StructureGraph
            from pymatgen.analysis.local_env import CrystalNN
            with warnings.catch_warnings():      # CrystalNN 缺氧化态会刷警告
                warnings.simplefilter("ignore")
                graph = StructureGraph.from_local_env_strategy(st, CrystalNN())
            if int(get_dimensionality_larsen(graph)) == 3:
                return "3D"
        except Exception:  # noqa: BLE001
            logger.debug("忽略异常：_dimensionality", exc_info=True)
    try:
        from pymatgen.analysis.dimensionality import get_dimensionality_cheon
        dim = str(get_dimensionality_cheon(st)).strip()
        if dim in _DIMS:
            return dim
    except Exception:  # noqa: BLE001
        logger.debug("忽略异常：_dimensionality", exc_info=True)
    try:
        a, b, c = sorted(st.lattice.abc)
        if c > 2.2 * b:      # 两个短轴 + 一个长轴 -> 层状
            return "2D"
        if b > 2.2 * a:      # 一个短轴 + 两个长轴 -> 链状
            return "1D"
        return "3D"
    except Exception:  # noqa: BLE001
        return "?"


def describe_structure(structure_dict: dict) -> dict:
    """给出结构的基本元信息，供 manifest 与报告使用。"""
    try:
        st = _to_structure(structure_dict)
        info = {
            "formula": st.composition.reduced_formula,
            "n_sites": len(st),
            "elements": sorted({str(el) for el in st.composition.elements}),
            "volume_A3": round(st.volume, 3),
            "lattice": [round(x, 4) for x in st.lattice.abc],
        }
        try:
            from pymatgen.symmetry.analyzer import SpacegroupAnalyzer
            info["spacegroup"] = SpacegroupAnalyzer(st, symprec=0.1).get_space_group_symbol()
        except Exception:  # noqa: BLE001
            info["spacegroup"] = "?"
        mag = sorted(set(info["elements"]) & config.MAGNETIC_ELEMENTS)
        info["magnetic_elements"] = mag
        info["note_magnetic"] = ("含磁性元素，服务器端建议 FM/AFM/NM 多初态" if mag else "")
        # 判断维度：优先用成键网络分析（能识别 3R 堆垛这类 c≈a 的层状结构），
        # 失败时退回"某一晶格矢量显著偏长"的粗略判据
        info["dimensionality"] = _dimensionality(st)
        info["likely_2d"] = info["dimensionality"] == "2D"
        return info
    except Exception as e:  # noqa: BLE001
        return {"error": f"{type(e).__name__}: {e}"}


# ---------------------------------------------------------------- 检索
def search_mp(chemsys: str = None, formula: str = None, max_ehull: float = 0.05,
              limit: int = 10, refresh: bool = False) -> dict:
    """在 Materials Project 检索近稳定相。

    chemsys: 化学体系，如 "Ti-C"、"Li-Fe-P-O"
    formula: 精确化学式，如 "MoS2"（与 chemsys 二选一）
    refresh: 忽略本地检索缓存，强制重新查询
    """
    try:
        if not config.MP_API_KEY:
            return {"error": "未设置环境变量 MP_API_KEY（materialsproject.org 免费注册）"}
        err = _check_mp_api()
        if err:
            return err
        query = {}
        if formula:
            query["formula"] = formula
        elif chemsys:
            query["chemsys"] = chemsys
        else:
            return {"error": "必须提供 chemsys 或 formula"}

        # mp-api 各版本字段名有差异：优先取含对称性信息的字段集，失败则退化
        field_sets = [
            ["material_id", "formula_pretty", "energy_above_hull",
             "band_gap", "nsites", "is_stable", "symmetry"],
            ["material_id", "formula_pretty", "energy_above_hull",
             "band_gap", "nsites"],
        ]
        # 同一查询 12 小时内直接复用本地结果：检索一次要 2～7 秒，
        # 而策展/补下载往往要对同一体系反复跑，没必要每次重查。
        cpath = _search_cache_path(chemsys, formula, max_ehull)
        if not refresh:
            hit = _load_search_cache(cpath)
            if hit:
                cands = hit["candidates"][:limit]
                return {"query": chemsys or formula, "n_found": len(cands),
                        "n_matched": hit.get("n_matched", len(hit["candidates"])),
                        "candidates": cands, "cached": True}

        docs, last_err = None, None

        def _search(**kw):
            return _rester().materials.summary.search(**kw)

        for fields in field_sets:
            try:
                docs = _with_retry(_search, **query,
                                   energy_above_hull=(None, max_ehull),
                                   fields=fields)
                break
            except Exception as e:  # noqa: BLE001
                last_err = e
        if docs is None:
            return {"error": _query_error(last_err, chemsys or formula)}

        def _sg(d):
            sym = getattr(d, "symmetry", None)
            return getattr(sym, "symbol", "?") if sym else "?"

        n_matched = len(docs)
        ordered = sorted(docs, key=lambda d: (not getattr(d, "is_stable", False),
                                              d.energy_above_hull))
        # 缓存完整候选（上限 300），否则先用 --top-count 5 缓存、再用 --top-count 20 就取不全
        all_cands = [{
            "mp_id": str(d.material_id),
            "formula": d.formula_pretty,
            "e_above_hull_eV": round(float(d.energy_above_hull), 4),
            "band_gap_eV": round(float(d.band_gap), 3),
            "n_sites": d.nsites,
            "stable": bool(getattr(d, "is_stable", False)),
            "spacegroup": _sg(d),
        } for d in ordered[:300]]
        cands = all_cands[:limit]
        state.log_event("search_mp", {"chemsys": chemsys, "formula": formula,
                                       "max_ehull": max_ehull}, {"n": len(cands)})
        _save_search_cache(cpath, n_matched, all_cands)
        return {"query": chemsys or formula, "n_found": len(cands),
                "n_matched": n_matched, "candidates": cands}
    except Exception as e:  # noqa: BLE001
        return {"error": _query_error(e, chemsys or formula)}


_SEARCH_TTL = 12 * 3600        # 检索结果缓存有效期（MP 数据库按月更新，12h 足够）


def _search_cache_path(chemsys, formula, max_ehull) -> Path:
    key = f"{chemsys or ''}_{formula or ''}_{max_ehull}"
    return config.STRUCT_CACHE / "search" / f"{_safe_name(key)}.json"


def _load_search_cache(path: Path):
    try:
        if not path.is_file():
            return None
        age = time.time() - path.stat().st_mtime
        if age > _SEARCH_TTL:
            return None
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def _save_search_cache(path: Path, n_matched: int, cands: list) -> None:
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps({"n_matched": n_matched, "candidates": cands},
                                   ensure_ascii=False), encoding="utf-8")
    except OSError:
        logger.debug("忽略异常：_save_search_cache", exc_info=True)


def _query_error(err, query: str) -> str:
    """把 mp-api 的原始异常翻译成用户能据此动手的提示。"""
    if err is None:
        return f"检索「{query}」失败：未知错误"
    msg = str(err)
    low = msg.lower()
    if "does not support the request" in msg or "no valid" in low:
        return (f"检索「{query}」没有结果：Materials Project 不认识这个查询。"
                f"\n  化学式用标准写法（MoS2、LiFePO4），化学体系用连字符（Li-Fe-P-O）；"
                f"确认元素符号拼写正确。")
    if "401" in msg or "no api key" in low or "invalid api key" in low:
        return ("MP_API_KEY 无效或已过期。到 materialsproject.org 重新获取后，"
                "写入 ~/.config/mcta/config（MP_API_KEY=你的key）或导出环境变量。")
    if "429" in msg or "rate limit" in low:
        return "请求过于频繁（429）：等几十秒再跑，或把 --top-count 调小、少跑几个体系。"
    return f"{type(err).__name__}: {msg}"


def get_structure(mp_id: str) -> dict:
    """按 mp_id 取结构，落本地缓存；返回 structure_dict 与元信息。"""
    mp_id = _safe_name(mp_id)
    cache = config.STRUCT_JSON_CACHE / f"{mp_id}.json"
    try:
        if cache.exists():
            d = json.loads(cache.read_text(encoding="utf-8"))
            return {"mp_id": mp_id, "structure_dict": d["structure"],
                    "meta": d.get("meta", {}), "cached": True}
        if not config.MP_API_KEY:
            return {"error": "未设置 MP_API_KEY"}
        try:
            st = _with_retry(lambda mid: _rester().get_structure_by_material_id(mid),
                             mp_id)
        except ImportError as exc:
            err = _check_mp_api()
            return err or {"error": _format_mp_import_error(exc)}
        except Exception as e:  # noqa: BLE001
            if "404" in str(e):
                return {"error": f"Materials Project 上没有 {mp_id}（检查 ID 拼写）"}
            return {"error": f"下载 {mp_id} 失败：{type(e).__name__}: {e}"}
        if st is None:
            return {"error": f"Materials Project 上没有 {mp_id}："
                             f"检查 ID 拼写，或在 next-gen.materialsproject.org 确认该结构是否公开"}
        config.ensure_dirs()
        info = describe_structure(st.as_dict())
        cache.write_text(json.dumps({"structure": st.as_dict(), "meta": info},
                                    ensure_ascii=False), encoding="utf-8")
        state.log_event("get_structure", {"mp_id": mp_id}, {"cached": False})
        return {"mp_id": mp_id, "structure_dict": st.as_dict(),
                "meta": info, "cached": False}
    except Exception as e:  # noqa: BLE001
        return {"error": f"{type(e).__name__}: {e}"}

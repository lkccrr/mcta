"""Command-line entry point installed as `mt.seek`.

Three subcommands:
    mt.seek run  — Materials Project search, curation and analysis (original mt.seek options)
    mt.seek db   — structures.db inspection, query, statistics and export (moved from mt.srss)
    mt.seek ml   — random-forest analysis of exported manifests (moved from --ml-analysis)

After `pip install .`:
    mt.seek run --offline
    mt.seek run --system Mo-S --top-count 5
    mt.seek ml
    mt.seek db --db-action query --db ./ThH10 --sg 225

Invocations without an explicit subcommand are forwarded to `run` for backward compatibility.
"""
import argparse

class _ShortHelpFormatter(argparse.RawDescriptionHelpFormatter):
    """Help formatter that keeps option text and description on one line."""
    def __init__(self, prog):
        super().__init__(prog, max_help_position=30)

import re
import sys
from pathlib import Path

from mcta._structure_convert import JSON_EXTS, _read_atoms, convert_structure

from ._data import agent
from ._select import curate
from . import config
from ._data.fetch import (_disp_width, _safe_name, describe_structure, list_exports,
                    make_bundle, pad, write_structure_files)


def _table(rows, gap: int = 2) -> list:
    """Align (left, right) pairs in two columns using terminal display width.

    Uses pad() so mixed CJK/ASCII text aligns correctly.
    """
    if not rows:
        return []
    width = max(_disp_width(left) for left, _ in rows) + gap
    return ["  " + pad(left, width) + right for left, right in rows]


def _epilog() -> str:
    envs = _table([
        ("MP_API_KEY", "Materials Project API key (required for search; also read from config)"),
        ("MT_SEEK_CONFIG", "config file path, default ~/.config/mcta/config"),
        ("MT_SEEK_HOME", "working root directory, default current directory"),
        ("MT_SEEK_API_KEY", "LLM API key (shared by all providers; only for -t/--tasks)"),
        ("MT_SEEK_PROVIDER", "LLM provider: openai (default)/deepseek/qwen/glm/kimi/"),
        ("", "siliconflow/gemini/openrouter/ollama/vllm"),
        ("MT_SEEK_BASE_URL", "override the preset API endpoint"),
        ("MT_SEEK_MODEL", "override the preset model"),
    ])
    return "\n".join(
        ["Environment variables:"] + envs
        + ["", "See README (LLM provider options) for built-in presets; switch with MT_SEEK_PROVIDER,",
           "and set the API key in MT_SEEK_API_KEY."]
    )


def _version() -> str:
    """-V 输出统一用 mcta.version_string()（单一来源，格式全局一致）。

    早先优先读安装元数据，结果源码已是新版、机器上还留着旧版安装时，
    `-V` 会报出与实际运行的代码不一致的版本号。这里改成单一来源。
    """
    from mcta import version_string
    return version_string()


# ---- 统一结构文件 I/O（复用 mcta._structure_convert）----
# 读取经 _read_atoms（按扩展名显式 format + ASE auto 两遍尝试链），
# 写出与格式转换经 convert_structure（VASP 精度、Selective dynamics、
# XSD 约束、MD 速度块等）。pymatgen 序列化 JSON 单列例外由 pymatgen 读取。
# seek 内部算法仍以 pymatgen Structure 为载体，本段负责两者之间的桥接。

def read_atoms(path):
    """读取结构文件为 ASE Atoms（复用 _read_atoms）；失败抛 ValueError。"""
    p = Path(path).expanduser()
    atoms = _read_atoms(str(p))
    if atoms is None:
        # P9: 附带文件行数和前几行内容，帮助定位格式错误
        try:
            lines = p.read_text(encoding="utf-8", errors="replace").splitlines()
            n = len(lines)
            preview = "\n".join(f"  L{i+1}: {line}" for i, line in enumerate(lines[:8]))
            raise ValueError(
                f"无法读取结构文件：{p}（共 {n} 行）\n前 8 行：\n{preview}"
            ) from None
        except OSError:
            raise ValueError(f"无法读取结构文件：{p}") from None
    return atoms


def write_atoms(atoms, out_path, *, src_path=None):
    """写出 ASE Atoms（复用 convert_structure）；失败抛 ValueError。"""
    out = str(out_path)
    ok, msg, _, _ = convert_structure(src_path or out, out, atoms=atoms)
    if not ok:
        raise ValueError(msg)
    return out


def read_structure(path):
    """读取结构文件并返回 pymatgen Structure；失败抛 ValueError。"""
    from pymatgen.core import Structure
    from pymatgen.io.ase import AseAtomsAdaptor

    p = Path(path).expanduser()
    if p.suffix.lower() in JSON_EXTS:
        return Structure.from_file(str(p))
    return AseAtomsAdaptor.get_structure(read_atoms(p))


def write_structure(struct, out_path, *, src_path=None):
    """把 pymatgen Structure / ASE Atoms 写出为结构文件（统一走 convert_structure）。

    src_path 省略时以 out_path 作为格式推断源；写出前目标文件不存在，
    仅用于格式判定，不改变输出内容。返回写出路径字符串。
    """
    from pymatgen.core import Structure
    from pymatgen.io.ase import AseAtomsAdaptor

    atoms = AseAtomsAdaptor.get_atoms(struct) if isinstance(struct, Structure) else struct
    return write_atoms(atoms, out_path, src_path=src_path)


def demo_structures() -> list:
    """内置示例结构，离线自检用（不联网）。"""
    from pymatgen.core import Lattice, Structure
    # 1) 2H-MoS2 单层，20 A 真空 —— 二维示例
    mos2 = Structure(Lattice.hexagonal(3.16, 20.0),
                     ["Mo", "S", "S"],
                     [[0, 0, 0.5], [1 / 3, 2 / 3, 0.545], [2 / 3, 1 / 3, 0.455]])
    # 2) NaCl 岩盐结构 —— 三维绝缘体示例
    nacl = Structure(Lattice.cubic(5.64), ["Na", "Cl"],
                     [[0, 0, 0], [0.5, 0.5, 0.5]])
    # 3) bcc Fe —— 磁性金属示例（触发 magnetic_elements 标记）
    fe = Structure(Lattice.cubic(2.87), ["Fe", "Fe"],
                   [[0, 0, 0], [0.5, 0.5, 0.5]])
    return [("demo-MoS2", mos2), ("demo-NaCl", nacl), ("demo-Fe", fe)]


def offline_demo(jobtm: bool = False, fmts=None) -> None:
    print("== mt.seek 离线自检（不联网，结构为内置示例）==")
    entries = []
    potcar_notes = []
    for mp_id, st in demo_structures():
        sd = st.as_dict()
        info = describe_structure(sd)
        w = write_structure_files(mp_id, sd, formats=fmts,
                                  jobtm=jobtm)
        if "error" in w:
            print(f"[{mp_id}] 写文件失败: {w['error']}")
            continue
        print(f"[{mp_id}] {info['formula']:<6} {info['n_sites']:>2} 原子  "
              f"{info['spacegroup']:<8} {info.get('dimensionality', '?'):<4}  "
              f"磁性={''.join(info['magnetic_elements']) or '-'}")
        print(f"          文件: {', '.join(w['files'].keys())}  ->  {w['export_dir']}")
        note = w.get("potcar", "")
        if note and note != "ok" and note not in potcar_notes:
            potcar_notes.append(note)
        if not w["export_dir"]:
            print(f"[{mp_id}] 导出目录为空，跳过该条目")
            continue
        entries.append({"mp_id": mp_id, "export_dir": w["export_dir"], "meta": info})

    b = make_bundle("offline-demo", entries)
    if "error" in b:
        print("打包失败:", b["error"])
        return
    print(f"\n导出目录: {b['bundle_dir']}")
    print(f"清单:     {b['manifest']}")
    print(f"数据库:   {b['db']}")
    if potcar_notes:
        print("POTCAR：" + "；".join(potcar_notes))
    print("\n自检通过：检索之外的写文件/汇总链路可用（就地生成，不打包、不上传）。")


_SUB_HELP = (
    ("run", "search structures from the Materials Project and export structure bundles in place (default)"),
    ("db",  "inspect, query, analyze and export structures.db databases"),
    ("ml",  "random-forest analysis of exported manifests (ehull / band gap)"),
    ("tools", "CIF utilities: archive (-z) / oxidation convert (-c)"),
)

_TOP_DESCRIPTION = """mt.seek: Materials Project structure search, curation and structures.db management

    Without a subcommand it runs as `run`, e.g. mt.seek -c Ti-C equals mt.seek run -c Ti-C.
    The options below are `run` options; use
    mt.seek <subcommand> -h for subcommand-specific options."""

_TOP_EPILOG = """
Example:
  mt.seek -c Ti-C -k 3                       # default: run
  mt.seek run --offline                      # offline self-test
  mt.seek ml                                 # descriptor analysis of exported manifests
  mt.seek db --db-action query --db ./ThH10 --sg 225
"""


def build_parser() -> argparse.ArgumentParser:
    """顶层入口：`-h` 展示 `run` 全部参数与子命令（与 mt.plot -h 一致）。"""
    ap = build_run_parser()
    ap.prog = "mt.seek"
    ap.description = _TOP_DESCRIPTION
    ap.epilog = _TOP_EPILOG
    subs = ap.add_subparsers(metavar="{run,db,ml,tools}")
    for name, text in _SUB_HELP:
        subs.add_parser(name, help=text, add_help=False)
    return ap


def build_db_parser() -> argparse.ArgumentParser:
    """`mt.seek db`：structures.db 只读管理与批量导出 CLI。"""
    ap = argparse.ArgumentParser(
        prog="mt.seek db",
        add_help=False,
        allow_abbrev=False,
        description="mt.seek db — inspect, query, analyze and export structures.db databases",
        formatter_class=_ShortHelpFormatter,
    )
    ap.add_argument('-h', '-H', "--help", action="help",
                    help='show this help message and exit')
    ap.add_argument('-v', '-V', "--version", action="version",
                    version=_version())

    act = ap.add_argument_group("DB actions")
    act.add_argument("--db-action", choices=["info", "query", "stats", "show", "export"],
                     metavar="ACT", default=argparse.SUPPRESS,
                     help="structures.db management: info / query / stats / show / export")
    src = ap.add_argument_group("Sources")
    src.add_argument("--db", metavar="FILE", action="append", default=argparse.SUPPRESS,
                     help="structures.db path or directory to discover (repeatable, comma-separated allowed)")
    src.add_argument("--db-formula", metavar='GLOB', default=argparse.SUPPRESS,
                     help="glob on formula folder name, e.g. 'Na*Cl*'")
    src.add_argument("--sg", metavar='SG', default=argparse.SUPPRESS,
                     help="space group filter: '225', '225,227', '100-150'; a single number for show")
    src.add_argument("--db-name", metavar='GLOB', default=argparse.SUPPRESS,
                     help="glob/exact cif_name, e.g. 'xtal_*'")
    filt = ap.add_argument_group("Filters")
    filt.add_argument("--stage", metavar='STAGE', default=argparse.SUPPRESS,
                      help="comma-separated stages, e.g. 'relaxed,bond_mis'")
    filt.add_argument("--energy", metavar='MIN:MAX', default=argparse.SUPPRESS,
                      help="total energy range, e.g. '-10:0', ':0', '-10:'")
    filt.add_argument("--epa", metavar='MIN:MAX', default=argparse.SUPPRESS,
                      help="energy_per_atom range, e.g. '-2:0.05', ':0', '-2:'")
    filt.add_argument("--order-by", metavar='COL', default=argparse.SUPPRESS,
                      help="order by 'col[:asc|desc]' (aliases epa/sg/name allowed)")
    filt.add_argument("--limit", type=int, default=argparse.SUPPRESS, metavar='N',
                      help="max rows for --db-action query (default unlimited)")
    filt.add_argument("--offset", type=int, default=argparse.SUPPRESS, metavar='N',
                      help="skip first N rows for --db-action query")
    out = ap.add_argument_group("Output")
    out.add_argument("--db-format", choices=["table", "csv", "tsv", "json"],
                     default=argparse.SUPPRESS, metavar="FMT",
                     help="--db-action query output format (default table)")
    out.add_argument("--columns", metavar='COLS', default=argparse.SUPPRESS,
                     help="comma-separated columns for --db-action query")
    out.add_argument("--by", metavar='DIM', default=argparse.SUPPRESS,
                     help="group dimensions for --db-action stats: formula, stage, sg (max 2)")
    out.add_argument("--no-epa", action="store_true", default=argparse.SUPPRESS,
                     help="suppress epa min/avg/max in 1-D --db-action stats")
    out.add_argument("--to", metavar="FILE", default=argparse.SUPPRESS,
                     help="write --db-action show CIF to this path (default: stdout)")
    out.add_argument("--out", metavar='DIR', default=argparse.SUPPRESS,
                     help="output directory (or .zip archive) for DB batch export")
    out.add_argument("--layout", metavar='LAYOUT', default=argparse.SUPPRESS,
                     help="DB export layout: flat, by-formula, by-sg, by-stage, nested")
    out.add_argument("--name-template", metavar='TPL', default=argparse.SUPPRESS,
                     help="DB export filename template, default '{name}.cif'")
    out.add_argument("--overwrite", metavar='MODE', default=argparse.SUPPRESS,
                     help="DB export overwrite mode: skip, replace, fail")
    out.add_argument("--manifest", metavar='CSV', default=argparse.SUPPRESS,
                     help="optional CSV manifest for DB export")
    out.add_argument("--max-files", metavar='N', type=int, default=argparse.SUPPRESS,
                     help="safety cap for DB export (default 5000)")
    out.add_argument("--confirm", action="store_true", default=argparse.SUPPRESS,
                     help="confirm DB export above --max-files")
    out.add_argument("--source", metavar='SRC', default=argparse.SUPPRESS,
                     help="CIF snapshot source: relaxed or initial (for show/export)")
    rungrp = ap.add_argument_group("Execution")
    rungrp.add_argument("-W", "--workers", type=int, metavar="N", default=1,
                        help="parallel workers for DB export (default 1)")
    rungrp.add_argument("--dry-run", action="store_true", default=False,
                        help="preview DB export without writing files")
    return ap


def build_run_parser() -> argparse.ArgumentParser:
    """`mt.seek run`：Materials Project 检索、策展与分析（原 mt.seek 全部参数）。"""
    ap = argparse.ArgumentParser(
        prog="mt.seek run",
        add_help=False,
        allow_abbrev=False,
        description="mt.seek run — search structures from the Materials Project and export structure bundles in place "
                    "(no calculations; no archiving or uploading)",
        epilog=_epilog(),
        formatter_class=_ShortHelpFormatter,
    )
    ap.add_argument('-h', '-H', "--help", action="help",
                    help='show this help message and exit')
    ap.add_argument('-v', '-V', "--version", action="version",
                    version=_version())
    ap.add_argument("--offline", action="store_true",
                    help="offline self-test with built-in structures")
    ap.add_argument('-c', '--system', type=str, metavar="SYSTEM", help="chemical system, e.g. Ti-C")
    ap.add_argument('-f', '--formula', type=str, metavar="FORM", help="formula, e.g. MoS2")
    ap.add_argument('-I', '--mp-ids', nargs="+", metavar="ID", help="explicit mp_id values (one or more, space or comma separated)")
    ap.add_argument('-n', '--name', type=str, metavar="NAME",
                    help="export bundle name (default: generated from input)")
    ap.add_argument('-k', '--top-count', type=int, default=5, metavar="K",
                    help="keep top K search results (default 5)")
    ap.add_argument('-Q', '--refresh', action="store_true",
                    help="ignore local search cache and re-query Materials Project")
    ap.add_argument('-F', '--formats', type=str, metavar="FMTS",
                    default=",".join(config.DEFAULT_FORMATS_HELP),
                    help="comma-separated structure formats (case-insensitive): "
                         + ", ".join(config.STRUCT_FORMATS_HELP)
                         + " (default: POSCAR)")
    ap.add_argument('-j', '--job-template', action="store_true",
                    help="also generate INCAR/KPOINTS/slurm templates; auto-build POTCAR if pseudopotentials are available")
    ap.add_argument('-t', '--task', type=str, help="natural-language task (LLM mode)")
    ap.add_argument('-p', '--provider', metavar='NAME', type=str, default=None,
                    choices=sorted(config.LLM_PROVIDERS),
                    help="LLM provider (default openai; use ollama/vllm for local models)")
    ap.add_argument('-L', '--list-bundles', action="store_true", help="list previously exported bundles")
    # --- 本地数据集策展（对已下载数据筛选/去重/补下载）---
    cur = ap.add_argument_group("Local curation (filter / dedup / top-up)")
    cur.add_argument('-d', '--data-summary', action="store_true",
                     help="show local dataset summary (count, dimensionality, magnetism, stability)")
    cur.add_argument('-w', "--where", type=str, metavar="EXPR",
                     help="rule-based filter on ehull/gap/n_sites/is_2d/mag, supports has('Mn')")
    cur.add_argument('-r', '--deduplicate', action="store_true",
                     help="structure-level deduplication (StructureMatcher; keeps distinct phases of the same formula)")
    cur.add_argument('-D', '--diversity', type=int, default=0, metavar="K",
                     help="select K diverse structures with sklearn (farthest-point sampling)")
    cur.add_argument("--outliers", action="store_true",
                     help="flag outliers with IsolationForest (report only, no deletion)")
    cur.add_argument('-u', '--curate', type=str, metavar="TASK",
                     help="natural-language curation request (LLM builds a filter plan; requires API key)")
    cur.add_argument('-T', '--top-up', type=int, default=0, metavar="N",
                     help="download N more structures (requires -c/-f); uppercase -T, lowercase -t is --task")
    cur.add_argument('-m', '--max-ehull', type=float, default=0.05, metavar="E",
                     help="maximum Ehull for top-up downloads, default 0.05 eV/atom")
    cur.add_argument('-o', '--out-dir', type=str, metavar="NAME",
                     help="curated bundle name (default curated-MMDD-HHMM)")
    cur.add_argument('--dry-run', action="store_true",
                     help="preview only, do not export")
    ap.add_argument("--home", type=str, metavar="DIR",
                    help="working root directory (state DB/cache in ~/.cache/mcta/seek), default current directory")
    return ap


def build_tools_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="mt.seek tools", description="CIF utilities: archive / oxidation convert")
    p.add_argument("dir", nargs="?", default=".", help="CIF 目录 (default: .)")
    p.add_argument("-z", "--zip", metavar="OUT.tar.gz", help="打包 CIF 为 tar.gz")
    p.add_argument("-c", "--convert-oxidation", metavar="OUT_DIR", help="oxidation state CIF conversion output directory")
    return p


def build_ml_parser() -> argparse.ArgumentParser:
    """`mt.seek ml`：对已导出清单做随机森林分析（原 --ml-analysis）。"""
    ap = argparse.ArgumentParser(
        prog="mt.seek ml",
        add_help=False,
        allow_abbrev=False,
        description="mt.seek ml — random-forest analysis of exported manifests "
                    "(ehull / band gap; output in <home>/ml/)",
        formatter_class=_ShortHelpFormatter,
    )
    ap.add_argument('-h', '-H', "--help", action="help",
                    help='show this help message and exit')
    ap.add_argument('-v', '-V', "--version", action="version",
                    version=_version())
    ap.add_argument("--home", type=str, metavar="DIR",
                    help="working root directory (state DB/cache in ~/.cache/mcta/seek), default current directory")
    return ap


def _llm_unavailable_hint(d: dict) -> str:
    """根据 get_client 的真实失败原因给出对应提示。

    no_key 是"没配密钥"的内部标记，不能直接抛给用户看，
    要落到下面的可操作提示里。
    """
    err = d.get("last_error", "")
    if err == "no_package":
        return ("缺少 openai 客户端包：pip install \"mcta[seek]\""
                "（或 pip install openai）。")
    if err and err != "no_key":
        return f"LLM 客户端创建失败：{err}"
    return (f"LLM 模式不可用：引擎 {d['provider']}（{d['model']}）未配置密钥。"
            "\n  设置 MT_SEEK_API_KEY（所有引擎共用这一把密钥）；"
            "\n  只跑一次可临时用 -p 指定引擎；本地模型用 -p ollama（无需密钥）。"
            "\n  不打算用自然语言模式的话，改用 -c / -f / -I。")


def _all_cached(mp_ids) -> bool:
    """所有 mp_id 都已在本地缓存时，无需 MP_API_KEY 也能重跑导出。"""
    if not mp_ids:
        return False
    return all((config.STRUCT_JSON_CACHE / f"{_safe_name(m)}.json").exists()
               for m in mp_ids)


def _ensure_utf8_output() -> None:
    """让中文输出在非 UTF-8 locale 下也不崩。

    HPC 集群常见 LANG=C/POSIX，此时 stdout 编码是 ascii，
    直接 print 中文会抛 UnicodeEncodeError。这里优先切成 UTF-8，
    切不动就退化为 errors="replace"（显示成 ? 但流程照常跑完）。
    """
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
    raw = sys.argv[1:] if argv is None else list(argv)
    if not raw:
        build_parser().print_help()
        return 0
    if raw[0] in ("-h", "-H", "--help", "-v", "-V", "--version"):
        build_parser().parse_args(raw)
        return 0

    # 子命令：run（默认，兼容旧调用）/ db（structures.db 管理）/ ml（描述符分析）
    if raw[0] in ("run", "db", "ml", "tools"):
        subcmd, rest = raw[0], raw[1:]
    else:
        subcmd, rest = "run", raw

    if subcmd == "tools":
        from mcta.seek._data.archive import cmd_archive
        from mcta.seek._data.oxidation_convert import cmd_convert_oxidation
        ap = build_tools_parser()
        args = ap.parse_args(rest)
        rc = 0
        if args.zip:
            rc |= cmd_archive(args.dir, args.zip)
        if args.convert_oxidation:
            rc |= cmd_convert_oxidation(args.dir, args.convert_oxidation)
        if not args.zip and not args.convert_oxidation:
            ap.print_help()
        return rc
    if subcmd == "db":
        db_ap = build_db_parser()
        args = db_ap.parse_args(rest)
        if getattr(args, "db_action", None) is None:
            db_ap.print_help()
            return 0
        if args.workers < 1:
            print("ERROR: -W/--workers must be >= 1", file=sys.stderr)
            return 2
        from mcta.seek._db import admin as db_admin
        try:
            return db_admin.run(args)
        except (ValueError, OSError, RuntimeError) as e:
            print(f"ERROR: {e}", file=sys.stderr)
            return 2

    if subcmd == "ml":
        ml_ap = build_ml_parser()
        args = ml_ap.parse_args(rest)
        if args.home:
            config.set_home(args.home)
        # scikit-learn 清单分析：延迟导入，避免核心检索路径依赖 sklearn
        try:
            from mcta.seek._db import ml
        except ImportError as e:  # noqa: BLE001
            print("ERROR: 缺少 scikit-learn / joblib / pymatgen。请：", file=sys.stderr)
            print('    pip install "mcta[seek]"', file=sys.stderr)
            print("原始错误：%s" % e, file=sys.stderr)
            return 1
        r = ml.run_ml()
        if "error" in r:
            print(r["error"], file=sys.stderr)
            return 1
        print(r["report"])
        return 0

    ap = build_run_parser()
    args = ap.parse_args(rest)

    # 工作根目录优先级：--home > MT_SEEK_HOME > 当前目录
    if args.home:
        config.set_home(args.home)

    # 格式校验前置：除 --offline 外的任何路径都必须先过这一关，
    # 否则 `--offline --formats bogus` 会静默用默认格式
    formats = [f.strip().lower() for f in args.formats.split(",") if f.strip()]
    unknown = [f for f in formats if f not in config.STRUCT_FORMATS]
    if not formats or unknown:
        print(f"ERROR: 无效的结构格式：{', '.join(unknown) or '(空)'}；"
              f"可选 {', '.join(config.STRUCT_FORMATS_HELP)}", file=sys.stderr)
        return 1

    if args.top_count < 1:
        print("ERROR: --top-count 必须是正整数", file=sys.stderr)
        return 1
    if args.diversity < 0 or args.top_up < 0:
        print("ERROR: --diversity/--top-up 不能为负数（0 表示不启用）", file=sys.stderr)
        return 1
    if args.max_ehull < 0:
        print("ERROR: --max-ehull 不能为负数", file=sys.stderr)
        return 1
    selectors = sum(bool(x) for x in (args.system, args.formula, args.mp_ids))
    if selectors > 1:
        print("ERROR: --system、--formula、--mp-ids 只能选一种", file=sys.stderr)
        return 1

    if args.list_bundles:
        r = list_exports()
        if not r["exports"]:
            print(f"暂无导出包（根目录：{config.WORKROOT}）")
        for e in r["exports"]:
            print(f"{e['name']:<20} {e['dir']}")
        return 0

    if args.offline:
        offline_demo(jobtm=args.job_template, fmts=formats)
        return 0

    # --- 本地策展：筛选 / 去重 / 多样性 / 补下载 ---
    curate_actions = (args.where or args.deduplicate or args.diversity or args.outliers
                      or args.curate or args.top_up)
    if args.data_summary and not curate_actions:
        r = curate.summary()
        print(r.get("report") or r.get("error", ""))
        return 0 if "report" in r else 1
    if curate_actions:
        client = None
        if args.curate:
            client = config.get_client(args.provider)
            if client is None:
                print(_llm_unavailable_hint(config.describe()), file=sys.stderr)
                return 1
            print(f"LLM 引擎：{config.describe()['provider']}  "
                  f"model={config.LLM_MODEL}")
        r = curate.run(task=args.curate, where=args.where, do_dedup=args.deduplicate,
                       diverse_k=args.diversity, outliers=args.outliers,
                       top_n=args.top_up, chemsys=args.system,
                       formula=args.formula, out=args.out_dir, dry_run=args.dry_run,
                       client=client, formats=formats,
                       jobtm=args.job_template,
                       max_ehull=args.max_ehull)
        if "error" in r:
            print(r["error"], file=sys.stderr)
            if r.get("report"):
                print(r["report"], file=sys.stderr)
            return 1
        print(r["report"])
        return 1 if "error" in (r.get("bundle") or {}) else 0

    if args.task:
        client = config.get_client(args.provider)
        if client is None:
            print(_llm_unavailable_hint(config.describe()), file=sys.stderr)
            return 1
        d = config.describe()
        print(f"LLM 引擎：{d['provider']}  model={d['model']}  {d['base_url']}")
        print(agent.run_with_llm(client, args.task))
        return 0

    if not (args.system or args.formula or args.mp_ids):
        ap.print_help()
        return 0

    # --mp-ids 同时接受空格与逗号分隔（逗号写法很常见，直接拒绝会让人困惑）
    mp_ids = None
    if args.mp_ids:
        mp_ids = [x for chunk in args.mp_ids for x in re.split(r"[,\s]+", chunk) if x]
        bad = [m for m in mp_ids if not re.fullmatch(r"mp-\d+", m)]
        if bad:
            print(f"mp_id 格式不对：{', '.join(bad)}"
                  f"\n  应形如 mp-149（Materials Project 页面上的编号），"
                  f"可用空格或逗号分隔多个", file=sys.stderr)
            return 1

    if not config.MP_API_KEY and not _all_cached(mp_ids):
        cfgdir = config.CONFIG_FILE.parent
        if sys.platform.startswith("win"):
            howto = (f"\n      New-Item -ItemType Directory -Force '{cfgdir}' | Out-Null"
                     f"\n      'MP_API_KEY=你的key' | Set-Content '{config.CONFIG_FILE}'"
                     "\n  或设环境变量：setx MP_API_KEY \"你的key\"（重开终端生效）")
        else:
            howto = (f"\n      mkdir -p {cfgdir}"
                     f"\n      echo 'MP_API_KEY=你的key' >> {config.CONFIG_FILE}"
                     "\n  或设环境变量：export MP_API_KEY=你的key")
        print("未设置 MP_API_KEY：到 https://next-gen.materialsproject.org 免费注册后，"
              "\n  写进配置文件（推荐，cron/远程执行也能用）：" + howto,
              file=sys.stderr)
        return 1

    def _progress(i, total, mp_id, cached):
        tag = "缓存" if cached else "下载"
        print(f"[{i}/{total}] {mp_id} {tag}…", file=sys.stderr, flush=True)

    result = agent.pipeline(chemsys=args.system, formula=args.formula,
                            mp_ids=mp_ids, name=args.name,
                            top_k=args.top_count, formats=formats,
                            jobtm=args.job_template,
                            progress=_progress, refresh=args.refresh)
    print(agent.format_report(result))
    return 1 if "error" in result or "error" in (result.get("bundle") or {}) else 0


if __name__ == "__main__":
    sys.exit(main())

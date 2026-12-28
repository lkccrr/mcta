"""
Jiexi Song, Diwei Shi, Aixian She, Yuanhui Sun, Chongde Cao, Fengyuan Xuan; Selective Random Structure Search (SRSS): Diversity-Oriented Exploration of Polymorphs in Crystals. Crystal Growth & Design 18 November 2026; 26 (22): 9234–9244. https://doi.org/10.1021/acs.cgd.6c00574

mt.srss CLI 入口（子命令：run / resume / plot，缺省 run）：
  - run    完整 SRSS 管线（-f/-N/-k/-W/-P 等全部为选项），另含 --export [DIR]
  - resume 从断点继续（run_srss.yaml + .done_steps.json；显式选项可覆盖原参数）
  - plot   对已有输出做可视化（structures.db 或 3_ranked/Top*/）
  - structures.db 管理已收拢至 mt.tools db（-i/--info、-q/--query、-l/--list、
    -t/--stats、-s/--show、-e/--export）
  - 结构前后处理工具已收拢至 mcta/seek/_tools/，由 mt.tools 调用

实现模块见 mcta.seek._pipeline / _db / _calc_engine / _gen / _select / _data；
本文件统一重导出公共 API 并提供 mt.srss CLI 入口。

用法：
  mt.srss -f ThH10 -N 200
  mt.srss -i srss.yaml -P 150
  mt.srss resume ./ThH10
  mt.srss plot ./ThH10
  mt.srss --export ./ThH10 -X 10
  mt.tools db -q --db ./ThH10 --sg 225
  mt.tools analyze -a ./ThH10 -m chiral
"""
from __future__ import annotations

import argparse

class _ShortHelpFormatter(argparse.RawDescriptionHelpFormatter):
    """Help formatter that keeps option text and description on one line."""
    def __init__(self, prog):
        super().__init__(prog, max_help_position=30)

import sys

from mcta.seek._pipeline.settings import (
    _version,
    DB_NAME,
    ARCHIVE_NAME,
    DEFAULTS,
    _cache_root,
    _workroot,
    _resolve_mp_api_key,
    _parse_chems,
    _parse_stoich,
    _parse_formula,
    _auto_package_name,
    _yamlable,
    load_yaml,
    load_cifgen_input,
    is_cifgen_input,
    resolve,
    _patched,
    ensure_torch_jit_shim,
)
from mcta.seek._db.db import (
    CifDatabase,
)
from mcta.seek._db.entries import (
    entry_to_path,
    entry_basename,
    load_structure,
    find_cifs_zip_aware,
    detect_stages_zip_aware,
    find_cifs_db_aware,
    detect_stages_db_aware,
)
from mcta.seek._pipeline.pipeline import (
    _relax_one,
    _phase_out_path,
    _setup_logging,
    SRSSPipeline,
)

__all__ = [
    "_version",
    "DB_NAME",
    "ARCHIVE_NAME",
    "DEFAULTS",
    "_cache_root",
    "_workroot",
    "_resolve_mp_api_key",
    "_parse_chems",
    "_parse_stoich",
    "_parse_formula",
    "_auto_package_name",
    "_yamlable",
    "load_yaml",
    "resolve",
    "_patched",
    "ensure_torch_jit_shim",
    "CifDatabase",
    "entry_to_path",
    "entry_basename",
    "load_structure",
    "find_cifs_zip_aware",
    "detect_stages_zip_aware",
    "find_cifs_db_aware",
    "detect_stages_db_aware",
    "_relax_one",
    "_phase_out_path",
    "_setup_logging",
    "SRSSPipeline",
    "build_parser",
    "main",
]


_SUB_HELP = (
    ("run",    "run the full SRSS pipeline (default)"),
    ("resume", "resume from checkpoint (run_srss.yaml + .done_steps.json)"),
    ("plot",   "visualize existing output (structures.db or 3_ranked/Top*/)"),
)

_TOP_DESCRIPTION = """SRSS — Selective Random Structure Search (diversity-driven crystal structure prediction)

    Without a subcommand it runs as `run`, e.g. mt.srss -f ThH10 equals mt.srss run -f ThH10. The options below are `run` options; use mt.srss <subcommand> -h for subcommand-specific options."""

_TOP_EPILOG = """
Example:
  mt.srss -f ThH10 -N 200                 # default: full pipeline
  mt.srss -i cifgen.inp                   # GEWUM cifgen.inp (one run per composition)
  mt.srss resume --home ./ThH10 --timeout 1,2,3  # resume with overrides
  mt.srss plot --home ./ThH10                    # visualize existing output
  mt.srss --export ./ThH10 -X 10          # export Top N structures
"""


def _base_parser(prog, description) -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(
        prog=prog,
        description=description,
        formatter_class=_ShortHelpFormatter,
        add_help=False,
        allow_abbrev=False,
    )
    ap.add_argument("-h", "-H", "--help", action="help",
                    help="show this help message and exit")
    ap.add_argument("-v", "-V", "--version", action="version", version=_version())
    return ap


def build_run_parser() -> argparse.ArgumentParser:
    """`mt.srss run`：完整 SRSS 管线 + Top N 导出。"""
    ap = _base_parser("mt.srss run",
                      "mt.srss run — Selective Random Structure Search "
                      "(diversity-driven crystal structure prediction)")
    # ========== 缺省动作：完整 SRSS 管线 ==========
    inp = ap.add_argument_group("Input")
    inp.add_argument('-f', '--formula', type=str, metavar="FORM", default=argparse.SUPPRESS,
                     help="chemical formula, e.g. ThH10 (defines both elements and stoichiometry)")
    inp.add_argument("-i", "--input-file", type=str, metavar="PATH", default=argparse.SUPPRESS,
                     help="full YAML config file, or GEWUM cifgen.inp composition list "
                          "(one SRSS run per row; CLI options override)")

    core = inp
    core.add_argument('-d', '--dim', type=int, choices=[3, 2, 1, 0], metavar="DIM",
                      default=argparse.SUPPRESS,
                      help="dimension: 3=bulk 2=layered 1=nanotube 0=molecule, default 3")
    core.add_argument('-N', '--init-per-sg', type=int, metavar="N", default=argparse.SUPPRESS,
                      help="initial structures per space group, default 200")
    core.add_argument('-k', '--top-count', type=int, metavar="K", default=argparse.SUPPRESS,
                      help="structures kept per space group (K-means medoid), default 50")
    core.add_argument('-x', '--supercell', type=str, metavar="D", default=argparse.SUPPRESS,
                      help="phonon supercell repeats, e.g. 2,2,2 / 2 / 2x2x1 (default 2,2,2)")
    core.add_argument("-W", "--workers", type=int, metavar="N", default=argparse.SUPPRESS,
                      help="parallel workers for generate/select/relax, auto-detected "
                           "and capped by available memory")
    core.add_argument("--timeout", nargs="+", metavar="SEC", default=argparse.SUPPRESS,
                      help="1-3 timeouts (space/comma separated): per space group / "
                           "per pyxtal attempt / per pipeline step (default 600 120 7200; 0=off)")
    core.add_argument('--dry-run', action="store_true", default=argparse.SUPPRESS,
                      help="preview resolved configuration and workflow without running")

    # --- uMLIP 计算器 ---
    calc = ap.add_argument_group("uMLIP calculator")
    calc.add_argument("-c", "--calc", choices=["mattersim", "dpa3"], metavar="CALC",
                      default=argparse.SUPPRESS,
                      help="uMLIP calculator, default mattersim")
    calc.add_argument("-M", "--model", metavar='MODEL', type=str, default=argparse.SUPPRESS,
                      help="mattersim name/path, or dp pretrained DPA model name/path")
    calc.add_argument("--device", choices=["cpu", "cuda"], default=argparse.SUPPRESS, metavar="DEV",
                      help="uMLIP device, default cpu")

    # --- 稳定性过滤 ---
    stab = ap.add_argument_group("Stability and reference phases")
    stab.add_argument("-P", "--pressure", type=float, metavar="GPA", default=argparse.SUPPRESS,
                      help="pressure in GPa, default 0")
    stab.add_argument('-m', '--max-ehull', metavar='E', type=float, default=argparse.SUPPRESS,
                      help="Ehull threshold in eV/atom, default 0.05")
    stab.add_argument("--phonon-top", type=int, metavar="N", nargs="?", const=10,
                      default=argparse.SUPPRESS,
                      help="run phonon for Top N; 0=skip (default), bare --phonon-top=10")
    stab.add_argument("--no-ehull", action="store_true", default=argparse.SUPPRESS,
                      help="skip Ehull (energy ranking only)")
    stab.add_argument("--offline", nargs="?", const="auto", metavar="REF",
                      default=argparse.SUPPRESS,
                      help="MP reference: auto (offline cache or self-hull), self (input-only hull), "
                           "key (online MP API key), or FILE (offline MP JSON)")
    stab.add_argument('--compat', action="store_true", default=argparse.SUPPRESS,
                      help="apply MP2020 energy compatibility corrections")
    stab.add_argument("--element-dir", metavar="DIR", default=argparse.SUPPRESS,
                      help="elemental reference CIF directory (self-hull mode, <Symbol>.cif)")
    stab.add_argument("--phase", action="store_true", default=argparse.SUPPRESS,
                      help="plot the formation-energy convex hull phase diagram (binary/ternary/quaternary)")
    stab.add_argument("--phase-out", metavar="PNG", default=argparse.SUPPRESS,
                      help="phase diagram output file, default <bundle>/phase_diagram.png; "
                           "relative paths are anchored at the working root (--home/MT_SEEK_HOME/current dir)")
    stab.add_argument("--min-bond", type=float, metavar="A", default=argparse.SUPPRESS,
                      help="minimum bond length in Angstrom (default 0 = disabled); "
                           "when > 0, relaxed structures below threshold are marked bond_mis")

    # --- 输出 ---
    out = ap.add_argument_group("Output and execution")
    out.add_argument('-n', '--name', type=str, metavar="NAME", default=argparse.SUPPRESS,
                     help="bundle name, default generated from formula")
    out.add_argument('-F', '--formats', type=str, metavar="FMTS", default=argparse.SUPPRESS,
                     help="comma-separated structure formats: cif,POSCAR,vasp,json,xyz "
                          "(default POSCAR; POSCAR,cif for --export)")
    out.add_argument("--export", nargs="?", const="", metavar="DIR", default=argparse.SUPPRESS,
                     help="export Top N structures from DIR (use mt.tools db for structures.db export)")
    out.add_argument("-X", "--export-top", type=int, metavar="N", default=argparse.SUPPRESS,
                     help="Top N to export with --export (default 10)")
    out.add_argument("--no-plot", action="store_true", default=argparse.SUPPRESS,
                     help="skip visualization")
    out.add_argument("--exec-mode", choices=["local", "slurm"], default=argparse.SUPPRESS,
                     help="parallel execution mode, default local")
    out.add_argument("--home", metavar="DIR", default=argparse.SUPPRESS,
                     help="working root directory (overrides MT_SEEK_HOME)")

    return ap


def build_resume_parser() -> argparse.ArgumentParser:
    """`mt.srss resume --home DIR`：从断点继续；原 run 参数均可用于覆盖已保存配置。"""
    ap = build_run_parser()
    ap.prog = "mt.srss resume"
    ap.description = ("mt.srss resume — resume from checkpoint (run_srss.yaml + .done_steps.json); "
                      "saved parameters are reused unless overridden by explicit options")
    for a in ap._actions:
        if "--home" in a.option_strings:
            a.required = True
            a.help = "checkpoint directory containing run_srss.yaml (required)"
            break
    return ap


def build_plot_parser() -> argparse.ArgumentParser:
    """`mt.srss plot --home DIR`：可视化已有输出。"""
    ap = _base_parser("mt.srss plot",
                      "mt.srss plot — visualize existing output (structures.db or 3_ranked/Top*/); "
                      "diversity UMAP/t-SNE requires >=10 samples and umap-learn")
    ap.add_argument("--home", metavar="DIR", help="existing SRSS output directory")
    return ap


def build_parser() -> argparse.ArgumentParser:
    """顶层入口：`-h` 展示 `run` 全部参数与子命令（与 mt.seek -h 一致）。"""
    ap = build_run_parser()
    ap.prog = "mt.srss"
    ap.description = _TOP_DESCRIPTION
    ap.epilog = _TOP_EPILOG
    subs = ap.add_subparsers(metavar="{run,resume,plot}")
    for name, text in _SUB_HELP:
        subs.add_parser(name, help=text, add_help=False)
    return ap


def _check_formats(args) -> int:
    """校验 -F/--formats（POSCAR/poscar 等价，仅在会消费该参数的动作中执行）。"""
    formt = getattr(args, "formats", None)
    if formt is None:
        return 0
    from mcta.seek import config as _cfg
    fmts = [f.strip().lower() for f in formt.split(",") if f.strip()]
    unknown = [f for f in fmts if f not in _cfg.STRUCT_FORMATS]
    if not fmts or unknown:
        print(f"ERROR: 无效的结构格式：{', '.join(unknown) or '(空)'}；"
              f"可选 {', '.join(_cfg.STRUCT_FORMATS_HELP)}", file=sys.stderr)
        return 2
    return 0


_PREVIEW_KEYS = (
    "package", "workdir", "elements", "stoichiometry",
    "dimension", "per_group", "target_per_group", "max_atoms", "workers",
    "calculator", "model", "device", "pressure",
    "ehull_threshold", "supercell", "self_hull", "offline", "phase",
    "min_bond_length", "mp_data_path", "format", "mode",
    "gen_timeout", "gen_attempt_timeout", "step_timeout",
)


def _print_preview(cfg) -> None:
    print("SRSS preview (dry run):")
    for key in _PREVIEW_KEYS:
        print(f"  {key}: {cfg.get(key)}")


def _run_cifgen_entries(args, entries) -> int:
    """Run one SRSS pipeline per row of a GEWUM ``cifgen.inp``."""
    from copy import copy
    name_opt = getattr(args, "name", None)
    multiple = len(entries) > 1
    failed = []
    for idx, entry in enumerate(entries, 1):
        pkg = f"{name_opt}_{entry['formula']}" if (multiple and name_opt) else entry["formula"]
        base_cfg = {
            "elements": entry["elements"],
            "stoichiometry": entry["stoichiometry"],
            "per_group": entry["per_group"],
            "package": pkg,
        }
        if entry["max_atoms"] is not None:
            base_cfg["max_atoms"] = entry["max_atoms"]
        ns = copy(args)
        ns.input = None
        ns.formula = None
        ns.name = None if multiple else name_opt
        extra = f" max_atoms={entry['max_atoms']}" if entry["max_atoms"] is not None else ""
        print(f"[{idx}/{len(entries)}] {entry['formula']}: elements={entry['elements']} "
              f"ratio={entry['stoichiometry']} per_group={entry['per_group']}{extra}")
        try:
            cfg = resolve(ns, base_cfg=base_cfg)
            if getattr(args, "dry_run", False):
                _print_preview(cfg)
                continue
            SRSSPipeline(cfg).run()
        except (ValueError, OSError, ImportError, UnicodeDecodeError, SystemExit) as e:
            print(f"ERROR: {entry['formula']}: {e}", file=sys.stderr)
            failed.append(entry["formula"])
    if failed:
        print(f"ERROR: {len(failed)}/{len(entries)} compositions failed: {', '.join(failed)}",
              file=sys.stderr)
        return 2
    return 0


def main(argv=None) -> int:
    raw = list(sys.argv[1:] if argv is None else argv)
    if not raw:
        build_parser().print_help()
        return 0

    if raw[0] in ("run", "resume", "plot"):
        subcmd, rest, has_subcmd = raw[0], raw[1:], True
    else:
        subcmd, rest, has_subcmd = "run", raw, False

    if subcmd == "resume":
        ap = build_resume_parser()
        args = ap.parse_args(rest)
        workers = getattr(args, "workers", None)
        if workers is not None and workers < 1:
            raise SystemExit(f"ERROR: -W/--workers must be >= 1, got {workers}")
        SRSSPipeline.resume(args.home, cli_args=args)
        return 0

    if subcmd == "plot":
        ap = build_plot_parser()
        args = ap.parse_args(rest)
        from mcta.seek.config import generate_all
        generate_all(args.home)
        return 0

    ap = build_run_parser() if has_subcmd else build_parser()
    args = ap.parse_args(raw if not has_subcmd else rest)
    export_dir = getattr(args, "export", None)

    input_path = getattr(args, "input", None)
    cifgen_entries = None
    if input_path and is_cifgen_input(input_path):
        try:
            cifgen_entries = load_cifgen_input(input_path)
        except (OSError, ValueError) as e:
            print(f"ERROR: {e}", file=sys.stderr)
            return 2

    if export_dir is None and cifgen_entries is not None:
        if getattr(args, "formula", None):
            print("ERROR: -f/--formula cannot be combined with -i <cifgen.inp>; "
                  "specify compositions in the file instead", file=sys.stderr)
            return 2
        return _run_cifgen_entries(args, cifgen_entries)

    if export_dir is not None:
        rc = _check_formats(args)
        if rc:
            return rc
        if not export_dir:
            print("ERROR: --export requires DIR (use mt.tools db for structures.db export)",
                  file=sys.stderr)
            return 2
        top_n = getattr(args, "export_top", 10)
        if top_n < 1:
            raise SystemExit(f"ERROR: -X/--export-top must be >= 1, got {top_n}")
        SRSSPipeline.export(export_dir,
                            top_n=top_n,
                            formt=getattr(args, "formats", "poscar,cif"))
        return 0

    # --- 缺省动作：完整 SRSS 管线 ---
    if not (getattr(args, "formula", None) or getattr(args, "input", None)):
        print("ERROR: no action specified; a full search requires -f / --formula or -i / --input, "
              "or use 'mt.srss resume / plot' "
              "(structures.db management: mt.tools db)", file=sys.stderr)
        return 1
    rc = _check_formats(args)
    if rc:
        return rc
    try:
        cfg = resolve(args)
    except (ValueError, OSError, ImportError, UnicodeDecodeError) as e:
        print(f"ERROR: {e}", file=sys.stderr)
        return 2
    if getattr(args, "dry_run", False):
        _print_preview(cfg)
        return 0
    SRSSPipeline(cfg).run()
    return 0


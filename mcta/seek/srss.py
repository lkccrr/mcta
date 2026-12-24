"""
Jiexi Song, Diwei Shi, Aixian She, Yuanhui Sun, Chongde Cao, Fengyuan Xuan; Selective Random Structure Search (SRSS): Diversity-Oriented Exploration of Polymorphs in Crystals. Crystal Growth & Design 18 November 2026; 26 (22): 9234–9244. https://doi.org/10.1021/acs.cgd.6c00574

mt.srss CLI 入口（子命令：run / resume / plot / analyze，缺省 run）：
  - run    完整 SRSS 管线（-f/-N/-k/-W/-p 等全部为选项），另含 --export [DIR]
  - resume 从断点继续（run_srss.yaml + .done_steps.json；显式选项可覆盖原参数）
  - plot   对已有输出做可视化（structures.db 或 3_ranked/Top*/）
  - analyze 对 CIF 做后处理分析（chiral / layergroup / sym_rename / oxidation）
  - structures.db 管理已收拢至 mt.seek db --db-action info|query|stats|show|export

实现模块见 mcta.seek._pipeline / _db / _calc_engine / _gen / _select / _data；
本文件统一重导出公共 API 并提供 mt.srss CLI 入口。

用法：
  mt.srss -f ThH10 -N 200
  mt.srss -i srss.yaml -p 150
  mt.srss resume ./ThH10
  mt.srss plot ./ThH10
  mt.srss analyze ./ThH10 --analyze-mode chiral
  mt.srss --export ./ThH10 -X 10
  mt.seek db --db-action query --db ./ThH10 --sg 225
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
    ("analyze", "post-processing analysis on CIFs (chiral / layergroup / sym_rename / oxidation)"),
    ("tools", "analysis utilities: calc / refine / reorder / select / ehull-corr"),
)

_TOP_DESCRIPTION = """SRSS — Selective Random Structure Search (diversity-driven crystal structure prediction)

    Without a subcommand it runs as `run`, e.g. mt.srss -f ThH10 equals mt.srss run -f ThH10.
    The options below are `run` options; use
    mt.srss <subcommand> -h for subcommand-specific options."""

_TOP_EPILOG = """
Example:
  mt.srss -f ThH10 -N 200                 # default: full pipeline
  mt.srss resume ./ThH10 --timeout 1,2,3  # resume with overrides
  mt.srss plot ./ThH10                    # visualize existing output
  mt.srss analyze ./ThH10 --analyze-mode chiral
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
    inp.add_argument("-i", "--input", type=str, metavar="PATH", default=argparse.SUPPRESS,
                     help="full YAML config file (CLI options override)")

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
    calc.add_argument("--calc", choices=["mattersim", "dpa3"], metavar="CALC",
                      default=argparse.SUPPRESS,
                      help="uMLIP calculator, default mattersim")
    calc.add_argument("--model", metavar='MODEL', type=str, default=argparse.SUPPRESS,
                      help="mattersim name/path, or dp pretrained DPA model name/path")
    calc.add_argument("--device", choices=["cpu", "cuda"], default=argparse.SUPPRESS, metavar="DEV",
                      help="uMLIP device, default cpu")

    # --- 稳定性过滤 ---
    stab = ap.add_argument_group("Stability and reference phases")
    stab.add_argument("-p", "--pressure", type=float, metavar="GPA", default=argparse.SUPPRESS,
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
    stab.add_argument('-C', '--compat', action="store_true", default=argparse.SUPPRESS,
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
                     help="export Top N structures from DIR (use mt.seek db for structures.db export)")
    out.add_argument("-X", "--export-top", type=int, metavar="N", default=argparse.SUPPRESS,
                     help="Top N to export with --export (default 10)")
    out.add_argument("--no-viz", action="store_true", default=argparse.SUPPRESS,
                     help="skip visualization")
    out.add_argument("--exec-mode", choices=["local", "slurm"], default=argparse.SUPPRESS,
                     help="parallel execution mode, default local")
    out.add_argument("--home", metavar="DIR", default=argparse.SUPPRESS,
                     help="working root directory (overrides MT_SEEK_HOME)")

    return ap


def build_resume_parser() -> argparse.ArgumentParser:
    """`mt.srss resume DIR`：从断点继续；原 run 参数均可用于覆盖已保存配置。"""
    ap = build_run_parser()
    ap.prog = "mt.srss resume"
    ap.description = ("mt.srss resume — resume from checkpoint (run_srss.yaml + .done_steps.json); "
                      "saved parameters are reused unless overridden by explicit options")
    ap.add_argument("dir", metavar="DIR",
                    help="checkpoint directory containing run_srss.yaml")
    return ap


def build_tools_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="mt.srss tools", description="Analysis utilities")
    sub = p.add_subparsers(dest="tool")
    # calc
    cp = sub.add_parser("calc", help="Single-point energy calculation")
    cp.add_argument("dir", nargs="?", default=".")
    # refine
    rp = sub.add_parser("refine", help="Second relaxation")
    rp.add_argument("dir", nargs="?", default=".")
    # reorder
    rrp = sub.add_parser("reorder", help="Reorder energy by composition")
    rrp.add_argument("csv", nargs="?", default="energy_results.csv")
    # select
    sp = sub.add_parser("select", help="Selection and ranking")
    sp.add_argument("dir", nargs="?", default=".")
    sp.add_argument("--rdf", action="store_true", help="RDF deduplication")
    sp.add_argument("--priority", action="store_true", help="Priority sorting")
    sp.add_argument("dim", nargs="?", default="3d", choices=["1d", "2d", "3d"])
    # ehull-corr
    ep2 = sub.add_parser("ehull-corr", help="MP2020 corrected Ehull")
    ep2.add_argument("csv", nargs="?", default="ehull.csv")
    return p


def build_plot_parser() -> argparse.ArgumentParser:
    """`mt.srss plot DIR`：可视化已有输出。"""
    ap = _base_parser("mt.srss plot",
                      "mt.srss plot — visualize existing output (structures.db or 3_ranked/Top*/); "
                      "diversity UMAP/t-SNE requires >=10 samples and umap-learn")
    ap.add_argument("dir", metavar="DIR", help="existing SRSS output directory")
    return ap


def build_analyze_parser() -> argparse.ArgumentParser:
    """`mt.srss analyze DIR`：后处理分析。"""
    ap = _base_parser("mt.srss analyze",
                      "mt.srss analyze — post-processing analysis on CIFs: "
                      "chiral / layergroup / sym_rename / oxidation")
    ap.add_argument("dir", metavar="DIR", help="directory containing CIF files to analyze")
    ana = ap.add_argument_group("Post-processing analysis")
    ana.add_argument("--analyze-mode", choices=["chiral", "layergroup", "sym_rename",
                                                "oxidation", "all"], metavar="MODE",
                     default="all",
                     help="analysis mode (default: all)")
    ana.add_argument("--analyze-move", action="store_true", default=False,
                     help="move/rename CIFs into category folders (default: report only)")
    ana.add_argument("--symprec", metavar='P', type=float, default=0.05,
                     help="symmetry precision (default 0.05)")
    ana.add_argument("--analyze-per-group", metavar='N', type=int, default=50,
                     help="structures per group for oxidation-derived cifgen.inp (default 50)")

    return ap


def build_parser() -> argparse.ArgumentParser:
    """顶层入口：`-h` 展示 `run` 全部参数与子命令（与 mt.seek -h 一致）。"""
    ap = build_run_parser()
    ap.prog = "mt.srss"
    ap.description = _TOP_DESCRIPTION
    ap.epilog = _TOP_EPILOG
    subs = ap.add_subparsers(metavar="{run,resume,plot,analyze,tools}")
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


def main(argv=None) -> int:
    raw = list(sys.argv[1:] if argv is None else argv)
    if not raw:
        build_parser().print_help()
        return 0

    if raw[0] in ("run", "resume", "plot", "analyze", "tools"):
        subcmd, rest, has_subcmd = raw[0], raw[1:], True
    else:
        subcmd, rest, has_subcmd = "run", raw, False

    if subcmd == "resume":
        ap = build_resume_parser()
        args = ap.parse_args(rest)
        workers = getattr(args, "workers", None)
        if workers is not None and workers < 1:
            raise SystemExit(f"ERROR: -W/--workers must be >= 1, got {workers}")
        SRSSPipeline.resume(args.dir, cli_args=args)
        return 0

    if subcmd == "plot":
        if rest and rest[0] == "--phase":
            from mcta.seek._viz.phase import cmd_phase
            ehull = rest[1] if len(rest) > 1 else "ehull.csv"
            return cmd_phase(ehull)
        ap = build_plot_parser()
        args = ap.parse_args(rest)
        from mcta.seek.config import generate_all
        generate_all(args.dir)
        return 0

    if subcmd == "calc":
        from mcta.seek._calc_engine.energy_calc import cmd_calc
        cif_dir = rest[0] if rest else "."
        return cmd_calc(cif_dir, calc="mattersim", device="cpu")
    if subcmd == "refine":
        from mcta.seek._calc_engine.energy_calc import cmd_refine
        cif_dir = rest[0] if rest else "."
        return cmd_refine(cif_dir, fmax=0.01, max_steps=500)
    if subcmd == "reorder":
        from mcta.seek._calc_engine.energy_calc import cmd_reorder
        energy_file = rest[0] if rest else "energy_final.txt"
        return cmd_reorder(energy_file)
    if subcmd == "select":
        from mcta.seek._select.ordering import cmd_selector_dim, cmd_rdf_dedup, cmd_cif_priority
        cif_dir = rest[0] if rest and not rest[0].startswith("--") else "."
        if "--rdf" in rest:
            return cmd_rdf_dedup(cif_dir)
        if "--priority" in rest:
            return cmd_cif_priority(cif_dir)
        dim = "3d"
        for r in rest:
            if r in ("1d", "2d", "3d"):
                dim = r
        return cmd_selector_dim(cif_dir, dim=dim)
    if subcmd == "ehull-corr":
        from mcta.seek._calc_engine.energy_calc import cmd_ehull_corrected
        csv_p = rest[0] if rest else "ehull.csv"
        return cmd_ehull_corrected(csv_p)
# viz2 已合并到 plot --viz2
# priority 已合并到 select --priority
    if subcmd == "tools":
        ap = build_tools_parser()
        args = ap.parse_args(rest)
        tool = args.tool
        if tool == "calc":
            from mcta.seek._calc_engine.energy_calc import cmd_calc
            return cmd_calc(args.dir)
        elif tool == "refine":
            from mcta.seek._calc_engine.energy_calc import cmd_refine
            return cmd_refine(args.dir)
        elif tool == "reorder":
            from mcta.seek._calc_engine.energy_calc import cmd_reorder
            return cmd_reorder(args.csv)
        elif tool == "select":
            from mcta.seek._select.ordering import cmd_selector_dim, cmd_rdf_dedup, cmd_cif_priority
            if args.rdf:
                return cmd_rdf_dedup(args.dir)
            if args.priority:
                return cmd_cif_priority(args.dir)
            return cmd_selector_dim(args.dir, dim=args.dim)
        elif tool == "ehull-corr":
            from mcta.seek._calc_engine.energy_calc import cmd_ehull_corrected
            return cmd_ehull_corrected(args.csv)
        else:
            ap.print_help()
            return 0

    if subcmd == "analyze":
        if rest and rest[0] == "--hp":
            from mcta.seek._calc_engine.energy_calc import cmd_energy_post_hp
            csv_path = rest[1] if len(rest) > 1 else "energy_results.csv"
            return cmd_energy_post_hp(csv_path)
        ap = build_analyze_parser()
        args = ap.parse_args(rest)
        import json as _json
        from mcta.seek._calc_engine.cif_post import run_analysis
        try:
            res = run_analysis(
                args.dir,
                mode=args.analyze_mode,
                move_files=args.analyze_move,
                symprec=args.symprec,
                per_group=args.analyze_per_group,
            )
        except (ValueError, OSError) as e:
            print(f"ERROR: {e}", file=sys.stderr)
            return 2
        print("analysis summary:", _json.dumps(res, ensure_ascii=False))
        return 0

    ap = build_run_parser() if has_subcmd else build_parser()
    args = ap.parse_args(raw if not has_subcmd else rest)
    export_dir = getattr(args, "export", None)

    if export_dir is not None:
        rc = _check_formats(args)
        if rc:
            return rc
        if not export_dir:
            print("ERROR: --export requires DIR (use mt.seek db for structures.db export)",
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
              "or use 'mt.srss resume / plot / analyze' "
              "(structures.db management: mt.seek db)", file=sys.stderr)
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
        print("SRSS preview (dry run):")
        for key in ("package", "workdir", "elements", "stoichiometry",
                    "dimension", "per_group", "target_per_group", "workers",
                    "calculator", "model", "device", "pressure",
                    "ehull_threshold", "supercell", "self_hull", "offline", "phase",
                    "min_bond_length", "mp_data_path", "format", "mode",
                    "gen_timeout", "gen_attempt_timeout", "step_timeout"):
            print(f"  {key}: {cfg.get(key)}")
        return 0
    SRSSPipeline(cfg).run()
    return 0


if __name__ == "__main__":
    sys.exit(main())

"""
Jiexi Song, Aixian She, Changpeng Song, Diwei Shi, Fengyuan Xuan, Chongde Cao; GEWUM: General exploration workflow for the utopia of materials: A unified platform for automated structure generation, selection, and validation. Computational Materials Science 275 (2026): 115049. https://doi.org/10.1016/j.commatsci.2026.115049

mt.tools: structure pre/post-processing utilities (outside SRSS computation).

Installed entry point `mt.tools`::

    mt.tools -h
    mt.tools db -q --db ./ThH10 --sg 225
    mt.tools -O -i chem_input
    mt.tools gen -p -i POSCAR -n 10
    mt.tools analyze -m -i ./cifs --template crystal.cif
    mt.tools cal -e -i POSCAR

All pre/post-processing commands live under ``mcta/seek/_tools/``; ``mt.seek`` /
``mt.sqs`` / ``mt.srss`` no longer expose them, and ``structures.db`` management
has moved from ``mt.seek db`` to ``mt.tools db``.
"""
from __future__ import annotations

import argparse
import logging
import sys

logger = logging.getLogger(__name__)


class _ShortHelpFormatter(argparse.RawDescriptionHelpFormatter):
    """Help formatter that keeps option text and description on one line."""
    def __init__(self, prog):
        super().__init__(prog, max_help_position=30)


def _version() -> str:
    from mcta import version_string
    return version_string()


def _ensure_utf8_output() -> None:
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:  # noqa: BLE001
            try:
                stream.reconfigure(errors="replace")
            except Exception:  # noqa: BLE001
                logger.debug("忽略异常：_ensure_utf8_output", exc_info=True)


def _base_parser(prog, description, epilog=None) -> argparse.ArgumentParser:
    """Unified `-h/-H/--help` and `-v/-V/--version` base parser."""
    ap = argparse.ArgumentParser(
        prog=prog,
        description=description,
        epilog=epilog,
        formatter_class=_ShortHelpFormatter,
        add_help=False,
        allow_abbrev=False,
    )
    ap.add_argument("-h", "-H", "--help", action="help",
                    help="show this help message and exit")
    ap.add_argument("-v", "-V", "--version", action="version", version=_version())
    return ap


def _tool_parser(sub, name, description, examples="", *, aliases=()):
    """Register a tool with `Example:` epilog and unified help flags."""
    epilog = "\nExample:\n" + examples.rstrip() if examples else None
    sp = sub.add_parser(
        name,
        aliases=aliases,
        help=_MODE_HELP.get(name, ""),
        prog=f"mt.tools {name}",
        description=description,
        epilog=epilog,
        formatter_class=_ShortHelpFormatter,
        add_help=False,
        allow_abbrev=False,
    )
    sp.add_argument("-h", "-H", "--help", action="help",
                    help="show this help message and exit")
    sp.add_argument("-v", "-V", "--version", action="version", version=_version())
    return sp


_MODE_HELP = {
    "info": "show structures.db metadata (formula / rows / columns)",
    "query": "query structures.db rows (alias: list)",
    "list": "alias of query",
    "stats": "grouped statistics over structures.db rows",
    "show": "print or save one CIF from structures.db",
    "export": "batch-export CIF / zip from structures.db",
    "perturb": "random atomic displacement (+ --post / --viz)",
    "perturb": "random atomic displacement (+ --post / --viz)",
    "mutate": "GEWUM mutate structure generation",
    "doping": "GEWUM doping.yaml / fast doped structure generation",
    "substitute": "GEWUM replacements.yaml element-group substitution",
    "oxidation": "GEWUM oxidation: chem_input -> possible oxidation states -> cifgen.inp",
    "all": "GEWUM cifgen --mode all: chem_input -> cifgen.inp without oxidation-state filtering",
    "supercell": "batch CIF supercell generation (3 or 9 integer scaling matrix)",
    "oxi_annotate": "annotate oxidation states in CIF files (oxi_annotate mode of analyze)",
    "archive": "GEWUM CIF Archive pack / unpack / migrate (+ --tar)",
    "am-order": "Lechner-Dellago Q6 / q6_frac / SOAP crystalline gate",
    "select": "GEWUM selection.py / RDF dedup / priority ranking",
    "dedup": "GEWUM (formula, SG) exact + RDF-fingerprint deduplication",
    "calc": "single-point energy calculation",
    "refine": "tighter structural relaxation",
    "md": "Langevin NVT molecular dynamics (+ --post)",
    "ela": "6x6 elastic constants + Voigt-Reuss-Hill moduli (+ --post)",
    "qha": "quasi-harmonic volume scan + phonopy + EOS/Gibbs",
    "tc": "phono3py FC3 + BTE thermal conductivity",
    "tc-fc3": "phono3py 3rd-order displacements, forces and FC3",
    "tc-post": "phono3py BTE thermal conductivity from FC3",
    "sq-am": "stochastic quenching amorphous ensemble generation",
    "sq-refine": "stochastic quenching amorphous ensemble refinement",
    "reorder": "GEWUM reorder_energy.py by composition",
    "energy-post": "DB-driven energy post-processing and CIF export",
    "energy-post-hp": "high-pressure enthalpy post-processing",
    "ehull-corr": "MP2020 corrected Ehull",
    "ehull-post": "Ehull threshold filter + CIF extraction from path / zip / db://",
    "perturb-post": "perturbation energy post-processing (0_final_result_tot.txt)",
    "md-post": "GEWUM *_md.log / ASE md.traj post-processing",
    "ela-post": "GEWUM ela_tot.dat / VPKIT ela.dat summary",
    "ph": "standalone phonon dispersion (GEWUM 1ph_uMLIP.py / ph_uMLIP.py)",
    "split-dirs": "copy each CIF into its own directory (GEWUM ELA/QHA --mode pre)",
    "analyze": "CIF analysis: chiral / layergroup / sym_rename / oxidation",
    "sym2d": "2D layer-group / space-group symmetry table",
    "phpost": "phonon log imaginary-frequency post-processing",
    "cif-pri": "CIF -> primitive POSCAR",
    "phase": "convex hull phase diagram",
    "viz2": "GEWUM viz2_analysis (Sankey / chord / Ehull / RDF / funnel / violin)",
    "viz": "GEWUM visualization.py (UMAP / t-SNE diversity plots and word cloud)",
    "perturb-viz": "PT Sankey / energy violin / RDF comparison",
}

# Six top-level tool groups; `gen` is the default and comes first.
_SHORT_HELP = {
    "gen":     "structure generation and preparation (perturb / mutate / doping / substitution / oxidation / all / supercell) (default)",
    "db":      "structures.db management and CIF archive (pack / unpack / migrate)",
    "cal":     "energy, MD, elastic, QHA, TC, phonon and SQ calculations",
    "post":    "energy / trajectory / elastic post-processing",
    "analyze": "CIF analysis, oxidation-state annotation, symmetry, ordering and selection",
    "viz":     "phase diagram and structure / PT visualizations",
}

# Each function is selected by a short + long flag (or its bare name as first argument).
_MODE_FLAGS = {
    "gen": (
        ("-p", "--perturb", "perturb"),
        ("-m", "--mutate", "mutate"),
        ("-d", "--doping", "doping"),
        ("-s", "--substitute", "substitute"),
        ("-O", "--oxidation", "oxidation"),
        ("-a", "--all", "all"),
        ("-x", "--supercell", "supercell"),
    ),
    "db": (
        ("-i", "--info", "info"),
        ("-q", "--query", "query"),
        ("-l", "--list", "list"),
        ("-t", "--stats", "stats"),
        ("-s", "--show", "show"),
        ("-e", "--export", "export"),
        ("-a", "--archive", "archive"),
    ),
    "cal": (
        ("-c", "--calc", "calc"),
        ("-r", "--refine", "refine"),
        ("-m", "--md", "md"),
        ("-e", "--ela", "ela"),
        ("-q", "--qha", "qha"),
        ("-t", "--tc", "tc"),
        ("-f", "--tc-fc3", "tc-fc3"),
        ("-b", "--tc-post", "tc-post"),
        ("-s", "--sq-am", "sq-am"),
        ("-S", "--sq-refine", "sq-refine"),
        ("-p", "--ph", "ph"),
        ("-d", "--split-dirs", "split-dirs"),
    ),
    "post": (
        ("-r", "--reorder", "reorder"),
        ("-e", "--energy", "energy-post"),
        ("-p", "--energy-hp", "energy-post-hp"),
        ("-c", "--ehull-corr", "ehull-corr"),
        ("-u", "--ehull", "ehull-post"),
        ("-t", "--perturb", "perturb-post"),
        ("-m", "--md", "md-post"),
        ("-a", "--ela", "ela-post"),
    ),
    "analyze": (
        ("-a", "--analyze", "analyze"),
        ("-O", "--oxi-annotate", "oxi_annotate"),
        ("-s", "--sym2d", "sym2d"),
        ("-p", "--phpost", "phpost"),
        ("-c", "--cif-pri", "cif-pri"),
        ("-m", "--am-order", "am-order"),
        ("-l", "--select", "select"),
        ("-d", "--dedup", "dedup"),
    ),
    "viz": (
        ("-2", "--viz2", "viz2"),
        ("-d", "--diversity", "viz"),
        ("-p", "--perturb-viz", "perturb-viz"),
        ("", "--phase", "phase"),
    ),
}

_DB_ACTIONS = frozenset({"info", "query", "list", "stats", "show", "export"})
_MODE_LONG = {g: {mode: long for _, long, mode in flags}
              for g, flags in _MODE_FLAGS.items()}

_GROUPS = {
    "gen": {
        "desc": "mt.tools gen — structure generation and preparation",
        "modes": tuple(m for _, _, m in _MODE_FLAGS["gen"]),
        "examples": (
            "  mt.tools gen -p -i POSCAR -n 10 --displacement 0.1\n"
            "  mt.tools gen -d -i doping.yaml\n"
            "  mt.tools gen --oxidation -i chem_input -o ./out --per-group 50\n"
            "  mt.tools gen --all -i chem_input -o ./out\n"
            "  mt.tools gen -x -i ./cifs --matrix 2,2,2 --out-dir supercell_structures\n"
            "  mt.tools -O -i chem_input                  # default: gen"
        ),
    },
    "db": {
        "desc": "mt.tools db — structures.db management and GEWUM CIF archive",
        "modes": tuple(m for _, _, m in _MODE_FLAGS["db"]),
        "examples": (
            "  mt.tools db -q --db ./ThH10 --sg 225 --epa -2:0.05 --limit 10\n"
            "  mt.tools db -e --db ./ThH10 --stage relaxed --out ./cifs\n"
            "  mt.tools db -a -i ./cifs pack\n"
            "  mt.tools db -a -i ./cifs --tar -o structs.tar.gz"
        ),
    },
    "cal": {
        "desc": "mt.tools cal — energy, MD, elastic, QHA, TC, phonon and SQ calculations",
        "modes": tuple(m for _, _, m in _MODE_FLAGS["cal"]),
        "examples": (
            "  mt.tools cal -c -i POSCAR\n"
            "  mt.tools cal -m -i POSCAR --steps 1000 --temp 300\n"
            "  mt.tools cal -e -i POSCAR\n"
            "  mt.tools cal -p -i ./cifs\n"
            "  mt.tools cal -d -i ./cifs\n"
            "  mt.tools cal -t -i POSCAR --mesh 5,5,5\n"
            "  mt.tools cal -s -i POSCAR -n 20"
        ),
    },
    "post": {
        "desc": "mt.tools post — energy, trajectory and elastic post-processing",
        "modes": tuple(m for _, _, m in _MODE_FLAGS["post"]),
        "examples": (
            "  mt.tools post -r -i ./0_final_result_tot.txt\n"
            "  mt.tools post -e -i ./ThH10 --gap 0.005 --max-structures 5\n"
            "  mt.tools post -p -i ./energy_results.csv -P 100\n"
            "  mt.tools post -u -i Hull_result.csv -t 0.2 -d 0_cif\n"
            "  mt.tools post -t -i ./energy_results.csv"
        ),
    },
    "analyze": {
        "desc": "mt.tools analyze — CIF analysis, oxidation-state annotation, symmetry, ordering and selection",
        "modes": tuple(m for _, _, m in _MODE_FLAGS["analyze"]),
        "examples": (
            "  mt.tools analyze -a -i ./cifs -m chiral\n"
            "  mt.tools analyze --oxi-annotate -i ./cifs -o oxidized\n"
            "  mt.tools analyze -s -i ./cifs --move\n"
            "  mt.tools analyze -m -i ./cifs --template crystal.cif"
        ),
    },
    "viz": {
        "desc": "mt.tools viz — phase diagram and structure / PT visualizations",
        "modes": tuple(m for _, _, m in _MODE_FLAGS["viz"]),
        "examples": (
            "  mt.tools viz -2 -i ./ThH10 --plot sankey\n"
            "  mt.tools viz -d -i ./cifs --dim 3d --reduction umap\n"
            "  mt.tools viz -p -i ./perturbed -o viz_pt_output\n"
            "  mt.tools viz --phase -i ./ehull.csv -o phase.png"
        ),
    },
}

# Populated while build_parser() registers each mode parser.
_MODE_REGISTRY: dict[str, argparse.ArgumentParser] = {}


class _Collector:
    """Collect mode parsers without registering them as top-level subcommands."""
    def __init__(self):
        self.choices: dict[str, argparse.ArgumentParser] = {}

    def add_parser(self, name, **kwargs):
        kwargs.pop("help", None)
        kwargs.pop("aliases", None)
        p = argparse.ArgumentParser(**kwargs)
        self.choices[name] = p
        return p


def _add_mode_flags(ap: argparse.ArgumentParser, group: str, *, title: str | None = None) -> None:
    """Register short + long flags selecting one function of ``group``."""
    g = ap.add_argument_group(title or f"{group} functions")
    for short, long, mode in _MODE_FLAGS[group]:
        args = (short, long) if short else (long,)
        g.add_argument(*args, action="store_true", default=None,
                       help=_MODE_HELP.get(mode, ""))


def _group_help(group: str) -> str:
    g = _GROUPS[group]
    return (g["desc"] + "\n\n"
            f"    Run `mt.tools {group} <FLAG> -h` for full options.")


def _add_calc_args(ap, *, out: str | None = None) -> None:
    g = ap.add_argument_group("uMLIP calculator")
    g.add_argument("-c", "--calc", choices=["mattersim", "dpa3"], default="mattersim",
                   metavar="CALC", help="uMLIP calculator, default mattersim")
    g.add_argument("-M", "--model", metavar="MODEL", default=None,
                   help="mattersim name/path, or dp pretrained DPA model name/path")
    g.add_argument("--device", choices=["cpu", "cuda"], default="cpu", metavar="DEV",
                   help="uMLIP device, default cpu")
    if out:
        o = ap.add_argument_group("Output")
        o.add_argument("-o", "--out-csv", default=out, metavar="CSV",
                       help=f"output file (default: {out})")


def _add_supercell(ap, default="2,2,2") -> None:
    ap.add_argument("-x", "--supercell", default=default, metavar="DIMS",
                    help=f"supercell repeats, e.g. 2,2,2 / 2 (default: {default})")


def _parse_supercell(s: str) -> tuple[int, int, int]:
    parts = [int(x.strip()) for x in str(s).replace("x", ",").replace("X", ",").split(",") if x.strip()]
    if len(parts) == 1:
        return parts[0], parts[0], parts[0]
    if len(parts) == 3:
        return parts[0], parts[1], parts[2]
    raise ValueError(f"invalid supercell {s!r}; expected 1 or 3 integers")


_TOP_DESCRIPTION = """mt.tools: structure pre/post-processing utilities (outside SRSS computation)

    Without a subcommand it runs as `gen`, e.g. mt.tools --perturb POSCAR equals mt.tools gen --perturb POSCAR. The options below are `gen` options; use mt.tools <subcommand> -h for subcommand-specific options."""

_TOP_EPILOG = """Example:
  mt.tools --oxidation chem_input -o ./out  # default: gen
  mt.tools --perturb POSCAR -n 10           # default: gen
  mt.tools db -q --db ./ThH10 --sg 225
  mt.tools gen --oxidation chem_input -o ./out
  mt.tools analyze --oxi-annotate ./cifs -o oxidized
  mt.tools cal -e POSCAR
  mt.tools <GROUP> -h                       # functions of one group
  mt.tools <GROUP> <FLAG> -h                # full options of one function"""


def build_parser() -> argparse.ArgumentParser:
    """顶层入口：`-h` 展示默认 `gen` 的参数与六个工具组（与 mt.seek/mt.srss 一致）。"""
    p = _base_parser("mt.tools", _TOP_DESCRIPTION, epilog=_TOP_EPILOG)
    _add_mode_flags(p, "gen", title="gen functions (default)")
    sub = _Collector()

    # =======================================================================
    # database & structure preparation
    # =======================================================================
    from ._tools.db_cli import build_db_parser
    sp = sub.add_parser(
        "db",
        help=_SHORT_HELP["db"],
        prog="mt.tools db",
        add_help=False,
        allow_abbrev=False,
        formatter_class=_ShortHelpFormatter,
        epilog=(
            "\nExample:\n"
            "  mt.tools db -i --db ./ThH10\n"
            "  mt.tools db -q --db ./ThH10 --sg 225 --epa -2:0.05 --limit 10\n"
            "  mt.tools db -t --db ./ThH10 --by stage\n"
            "  mt.tools db -s --db ./ThH10 --sg 225 --db-name xtal_12.cif --to out.cif\n"
            "  mt.tools db -e --db ./ThH10 --stage relaxed --out ./cifs"
        ),
    )
    db_ap = build_db_parser()
    for grp in db_ap._action_groups:
        if grp.title in ("positional arguments", "optional arguments", "options"):
            continue
        new_grp = sp.add_argument_group(grp.title, grp.description)
        for act in grp._group_actions:
            new_grp._add_action(act)
    for act in db_ap._actions:
        if act.option_strings and any(s in ("-h", "-H", "--help", "-v", "-V", "--version")
                                      for s in act.option_strings):
            sp._add_action(act)

    sp = _tool_parser(sub,
        "perturb",
        "mt.tools gen --perturb — GEWUM-style perturbation: generate randomly displaced structures "
        "from a CIF/POSCAR using the full mutate engine; --post runs perturbation energy "
        "post-processing, --viz plots PT Sankey / violin / RDF.",
        "  mt.tools gen --perturb -i POSCAR -n 10 --displacement 0.1 --out-dir perturbed\n"
        "  mt.tools gen --perturb --post --csv perturbed/energy_results.csv\n"
        "  mt.tools gen --perturb --viz --viz-work-dir perturbed -o viz_pt_output")
    io = sp.add_argument_group("Input and output")
    io.add_argument("-i", "--structure", default="input.cif", metavar="PATH",
                    help="input structure file (default: input.cif)")
    io.add_argument("-n", type=int, default=10, metavar="N",
                    help="number of perturbed structures (default: 10)")
    io.add_argument("--displacement", type=float, default=0.1, metavar="A",
                    help="maximum random displacement in Angstrom (default: 0.1)")
    io.add_argument("--out-dir", default="perturbed", metavar="DIR",
                    help="output directory (default: perturbed)")
    io.add_argument("--seed", type=int, default=None, metavar="N",
                    help="random seed for reproducible perturbation")
    alt = sp.add_argument_group("Alternative actions (skip perturbation)")
    alt.add_argument("--post", action="store_true",
                     help="run GEWUM perturbation energy post-processing")
    alt.add_argument("--csv", default="energy_results.csv", metavar="CSV",
                     help="energy CSV for --post (default: energy_results.csv)")
    alt.add_argument("--result-txt", default="0_final_result_tot.txt", metavar="TXT",
                     help="6-col global result table for --post (default: 0_final_result_tot.txt)")
    alt.add_argument("--out-csv", default="perturb_post.csv", metavar="CSV",
                     help="output sorted CSV for --post (default: perturb_post.csv)")
    alt.add_argument("--viz", action="store_true",
                     help="plot PT Sankey / energy violin / RDF comparison")
    alt.add_argument("--viz-work-dir", default="perturbed", metavar="DIR",
                     help="PT work directory for --viz (default: perturbed)")
    alt.add_argument("-W", "--workers", type=int, default=1, metavar="N",
                     help="parallel workers for --viz (default: 1)")
    alt.add_argument("-o", "--viz-out-dir", default="viz_pt_output", metavar="DIR",
                     help="output directory for --viz (default: viz_pt_output)")

    sp = _tool_parser(sub,
        "mutate",
        "mt.tools gen --mutate — GEWUM mutate.py full engine: random Gaussian displacements, "
        "lattice strain and atom rotations, driven by an INPUT parameter file or CLI overrides.",
        "  mt.tools gen --mutate -i POSCAR --mutations 5 --out-dir mutated_structures\n"
        "  mt.tools gen --mutate POSCAR --params-file INPUT --min-distance 1.5")
    io = sp.add_argument_group("Input and output")
    io.add_argument("-i", "--structure", default="input.cif", metavar="PATH",
                    help="input structure file (default: input.cif)")
    io.add_argument("--mutations", type=int, default=None, metavar="N",
                    help="number of mutated structures (overrides INPUT)")
    io.add_argument("--out-dir", default="mutated_structures", metavar="DIR",
                    help="output directory (default: mutated_structures)")
    op = sp.add_argument_group("GEWUM INPUT overrides")
    op.add_argument("--params-file", default="INPUT", metavar="FILE",
                    help="GEWUM mutate parameter file (default: INPUT)")
    op.add_argument("--min-distance", type=float, default=None, metavar="A",
                    help="minimum interatomic distance filter")
    op.add_argument("--stdev-min", type=float, default=None, metavar="A",
                    help="minimum displacement stdev")
    op.add_argument("--stdev-max", type=float, default=None, metavar="A",
                    help="maximum displacement stdev")
    op.add_argument("--max-strain", type=float, default=None, metavar="F",
                    help="maximum lattice strain")
    op.add_argument("--threshold", type=float, default=None, metavar="TOL",
                    help="StructureMatcher tolerance for duplicate filtering")
    op.add_argument("--seed", type=int, default=None, metavar="N",
                    help="random seed")

    sp = _tool_parser(sub,
        "doping",
        "mt.tools gen --doping — GEWUM doping.py / substitute.py full engine: YAML rules, "
        "symmetry-equivalent site filtering and element-group expansion; quick mode also "
        "supports source -> target substitution.",
        "  mt.tools gen --doping --yaml-file doping.yaml --out-dir doped_structures\n"
        "  mt.tools gen --doping NaCl.cif --source Na --target Ag --count 2\n"
        "  mt.tools gen --doping NaCl.cif Ag -n 5 --concentration 0.25")
    io = sp.add_argument_group("Input and output")
    io.add_argument("-i", "--structure", default=None, metavar="PATH",
                    help="input CIF (quick mode)")
    io.add_argument("dopant", nargs="?", default=None, metavar="SYM",
                    help="dopant element symbol (quick mode)")
    io.add_argument("-n", type=int, default=None, metavar="N",
                    help="number of substituted sites (quick mode)")
    io.add_argument("--out-dir", default="doped_structures", metavar="DIR",
                    help="output directory (default: doped_structures)")
    op = sp.add_argument_group("Doping options")
    op.add_argument("--yaml-file", default=None, metavar="YAML",
                    help="GEWUM doping.yaml rules (default if no cif: doping.yaml)")
    op.add_argument("--source", default=None, metavar="SYM",
                    help="host element to replace (quick mode)")
    op.add_argument("--target", default=None, metavar="SYM",
                    help="dopant element (quick mode, alias of positional dopant)")
    op.add_argument("--count", type=int, default=None, metavar="N",
                    help="number of substitutions (quick mode)")
    op.add_argument("--site", default="random", metavar="MODE",
                    help="site selection mode (default: random)")
    op.add_argument("--concentration", type=float, default=None, metavar="X",
                    help="dopant concentration fraction (quick mode)")
    op.add_argument("--max-configs", type=int, default=None, metavar="N",
                    help="maximum symmetry-inequivalent configurations")
    op.add_argument("--symprec", type=float, default=1e-5, metavar="EPS",
                    help="symmetry precision for equivalent-site filtering (default: 1e-5)")

    sp = _tool_parser(sub,
        "substitute",
        "mt.tools gen --substitute — GEWUM substitute.py full engine: element-group expansion "
        "from replacements.yaml.",
        "  mt.tools gen --substitute replacements.yaml --out-dir substituted_structures")
    io = sp.add_argument_group("Input and output")
    io.add_argument("-i", "--input-file", default="replacements.yaml", metavar="YAML",
                    help="replacements.yaml (default: replacements.yaml)")
    io.add_argument("--out-dir", default="substituted_structures", metavar="DIR",
                    help="output directory (default: substituted_structures)")

    sp = _tool_parser(sub,
        "oxidation",
        "mt.tools gen --oxidation — full GEWUM oxidation workflow: parse chem_input (element "
        "groups + numeric specs '6' / '=6' / '2-6'), enumerate reduced chemical formulas "
        "into 'oxidation', guess oxidation states into possible_oxidation_states.txt, filter "
        "compounds with valid oxidation states and write cifgen.inp.",
        "  mt.tools gen --oxidation chem_input                     # write cifgen.inp in current dir\n"
        "  mt.tools gen --oxidation -i chem_input -o ./out --per-group 50\n"
        "  mt.tools gen --oxidation chem_input --keep-intermediate")
    io = sp.add_argument_group("Input and output")
    io.add_argument("-i", "--input-file", default="chem_input", metavar="FILE",
                    help="chem_input file (also tries .txt/.inp/.in/.dat; default: chem_input)")
    io.add_argument("-o", "--out-dir", default=".", metavar="DIR",
                    help="working directory for outputs (default: .)")
    op = sp.add_argument_group("Workflow")
    op.add_argument("--per-group", type=int, default=50, metavar="N",
                    help="max number of CIFs generated per space group in cifgen.inp (default: 50)")
    op.add_argument("--keep-intermediate", action="store_true",
                    help="keep intermediate 'oxidation' and 'filtered_oxidation' files")
    op.add_argument("--skip-oxidation", action="store_true",
                    help="skip chem_input parsing and reuse existing 'oxidation' file")

    sp = _tool_parser(sub,
        "all",
        "mt.tools gen --all — GEWUM cifgen --mode all (conv_all_cifgen.py): parse chem_input, "
        "enumerate reduced chemical formulas into 'oxidation' and write every formula to "
        "cifgen.inp without oxidation-state filtering.",
        "  mt.tools gen --all chem_input -o ./out --per-group 50\n"
        "  mt.tools --all chem_input -o ./out")
    io = sp.add_argument_group("Input and output")
    io.add_argument("-i", "--input-file", default="chem_input", metavar="FILE",
                    help="chem_input file (default: chem_input)")
    io.add_argument("-o", "--out-dir", default=".", metavar="DIR",
                    help="working directory for outputs (default: .)")
    op = sp.add_argument_group("Workflow")
    op.add_argument("--per-group", type=int, default=50, metavar="N",
                    help="max number of CIFs generated per space group in cifgen.inp (default: 50)")
    op.add_argument("--keep-intermediate", action="store_true",
                    help="keep intermediate 'oxidation' file")

    sp = _tool_parser(sub,
        "supercell",
        "mt.tools gen --supercell — GEWUM PTworkflows/supercell.py: generate supercells from "
        "one CIF or a whole directory, with a 3-integer diagonal or 9-integer 3x3 matrix.",
        "  mt.tools gen --supercell -i ./cifs --matrix 2,2,2 -o supercell_structures\n"
        "  mt.tools gen --supercell -i input.cif --matrix 2,2,1 -o big.cif")
    io = sp.add_argument_group("Input and output")
    io.add_argument("-i", "--input-dir", default=".", metavar="FILE|DIR",
                    help="input CIF file or directory of CIFs (default: .)")
    io.add_argument("--out-dir", default="supercell_structures", metavar="DIR",
                    help="output directory for batch mode (default: supercell_structures)")
    io.add_argument("-o", "--out-cif", default=None, metavar="FILE",
                    help="explicit output CIF for single-file mode")
    op = sp.add_argument_group("Supercell")
    op.add_argument("--matrix", "-x", default="2,2,2", metavar="M",
                    help="3 diagonal integers (e.g. 2,2,1) or 9 integers for a 3x3 matrix (default: 2,2,2)")
    op.add_argument("--batch", action="store_true",
                    help="force batch mode even for a single CIF")

    sp = _tool_parser(sub,
        "oxi_annotate",
        "mt.tools analyze --oxi-annotate — annotate oxidation states in CIF files "
        "(BVAnalyzer with add_oxidation_state_by_guess fallback) and write oxidation_states.csv.",
        "  mt.tools analyze --oxi-annotate -i ./cifs -o oxidized\n"
        "  mt.tools analyze --analyze -m oxi_annotate -i ./cifs -o oxidized")
    io = sp.add_argument_group("Input and output")
    io.add_argument("-i", "--input-dir", default=".", metavar="DIR",
                    help="directory containing CIF files (default: .)")
    io.add_argument("-o", "--out-dir", default="oxidized",
                    metavar="DIR", help="output directory (default: oxidized)")

    sp = _tool_parser(sub,
        "archive",
        "mt.tools db --archive — GEWUM CIF Archive: pack per-formula directories into "
        "structures.zip (verifying CRC then removing originals), unpack, or migrate to "
        "structures.db; --tar keeps the legacy tar.gz mode.",
        "  mt.tools db --archive ./cifs pack\n"
        "  mt.tools db --archive ./cifs unpack\n"
        "  mt.tools db --archive ./cifs migrate --remove-zip\n"
        "  mt.tools db --archive ./cifs --tar -o structs.tar.gz")
    io = sp.add_argument_group("Input and output")
    io.add_argument("-i", "--input-dir", default=".", metavar="DIR",
                    help="root directory (default: .)")
    io.add_argument("action", nargs="?", default="pack", choices=["pack", "unpack", "migrate"],
                    help="archive action (default: pack)")
    io.add_argument("-o", "--out-archive", default=None, metavar="FILE",
                    help="output archive for --tar (default: <DIR>.tar.gz)")
    op = sp.add_argument_group("Options")
    op.add_argument("--tar", action="store_true",
                    help="legacy tar.gz packing instead of structures.zip")
    op.add_argument("--remove-zip", action="store_true",
                    help="remove structures.zip after migrate")
    op.add_argument("-R", "--recursive", action="store_true",
                    help="include all subdirectories")

    sp = _tool_parser(sub,
        "am-order",
        "mt.tools analyze --am-order — GEWUM amorphous/crystalline gate: RDF first-minimum automatic "
        "cutoff, Lechner-Dellago neighbor-averaged Q6, template Q6 fraction and SOAP "
        "distance; writes am_order.csv and moves crystalline CIFs.",
        "  mt.tools analyze --am-order -i ./cifs --template crystal.cif --out-dir crystalline\n"
        "  mt.tools analyze --am-order -i ./cifs --q6-threshold 0.5 --soap-threshold 0.05\n"
        "  mt.tools analyze --am-order --self-test")
    io = sp.add_argument_group("Input and output")
    io.add_argument("-i", "--input-dir", default=".", metavar="DIR",
                    help="directory containing CIFs (default: .)")
    io.add_argument("--out-dir", default="crystalline", metavar="DIR",
                    help="directory for crystalline CIFs (default: crystalline)")
    io.add_argument("-o", "--out-csv", default=None, metavar="CSV",
                    help="output CSV (default: am_order.csv in --out-dir)")
    op = sp.add_argument_group("Crystalline gate")
    op.add_argument("--template", default=None, metavar="CIF",
                    help="crystalline template CIF (default: first CIF in DIR)")
    op.add_argument("--threshold", type=float, default=0.3, metavar="Q6",
                    help="absolute Q6 threshold above which a structure is crystalline (default: 0.3)")
    op.add_argument("--q6-threshold", type=float, default=None, metavar="Q6",
                    help="override absolute Q6 threshold")
    op.add_argument("--q6-ref-frac", type=float, default=0.5, metavar="F",
                    help="Q6 threshold as fraction of the template Q6 (default: 0.5)")
    op.add_argument("--q6-cutoff", type=float, default=None, metavar="A",
                    help="neighbor cutoff in Angstrom (default: RDF first minimum)")
    op.add_argument("--q6-frac-threshold", type=float, default=0.5, metavar="F",
                    help="minimum fraction of atoms above Q6 threshold (default: 0.5)")
    op.add_argument("--soap-threshold", type=float, default=0.05, metavar="D",
                    help="SOAP cosine distance to template below which crystalline (default: 0.05)")
    op.add_argument("--soap-r-cut", type=float, default=6.0, metavar="A",
                    help="SOAP radial cutoff (default: 6.0)")
    op.add_argument("--soap-n-max", type=int, default=4, metavar="N",
                    help="SOAP radial basis count (default: 4)")
    op.add_argument("--soap-l-max", type=int, default=4, metavar="L",
                    help="SOAP angular basis count (default: 4)")
    op.add_argument("--mode", default="prefilter", choices=["prefilter", "post"],
                    help="screen mode (default: prefilter)")
    op.add_argument("--self-test", action="store_true",
                    help="print reference Q6 values for fcc Cu and bcc Fe")

    sp = _tool_parser(sub,
        "select",
        "mt.tools analyze --select — GEWUM structure selection: default calls the full selection.py "
        "(dimensionality + descriptor PCA + medoid/HDBSCAN); --rdf runs GEWUM (formula, SG) "
        "deduplication; --priority writes a volume/size priority ranking CSV.",
        "  mt.tools analyze --select ./cifs --dim 3d -k 10 --method medoid\n"
        "  mt.tools analyze --select ./cifs --descriptor soap --soap-r-cut 6.0 --workers 4\n"
        "  mt.tools analyze --select ./cifs --rdf --threshold 0.2\n"
        "  mt.tools analyze --select ./cifs --priority -o priority.csv")
    io = sp.add_argument_group("Input and output")
    io.add_argument("-i", "--input-dir", default=".", metavar="DIR",
                    help="directory containing CIFs (default: .)")
    io.add_argument("--out-dir", default="selected", metavar="DIR",
                    help="output directory for default mode (default: selected)")
    io.add_argument("-o", "--out-csv", default="priority.csv", metavar="CSV",
                    help="output CSV for --priority (default: priority.csv)")
    io.add_argument("--out-dedup-dir", default="deduped", metavar="DIR",
                    help="output directory for --rdf (default: deduped)")
    dim = sp.add_argument_group("GEWUM selection.py (default)")
    dim.add_argument("-d", "--dim", default="3d", choices=["0d", "1d", "2d", "3d"],
                     help="target dimensionality (default: 3d)")
    dim.add_argument("-k", type=int, default=10, metavar="K",
                     help="number of selected representatives (default: 10)")
    dim.add_argument("--method", default="medoid", metavar="METHOD",
                     help="selection method, e.g. medoid / hdbscan / simple (default: medoid)")
    dim.add_argument("--descriptor", default=None, metavar="DESC",
                     help="descriptor: simple / soap / coulomb (default: auto)")
    dim.add_argument("--soap-r-cut", type=float, default=None, metavar="A",
                     help="SOAP radial cutoff")
    dim.add_argument("--soap-n-max", type=int, default=4, metavar="N",
                     help="SOAP radial basis count (default: 4)")
    dim.add_argument("--soap-l-max", type=int, default=4, metavar="L",
                     help="SOAP angular basis count (default: 4)")
    dim.add_argument("--periodic-dir", default="z", metavar="AXIS",
                     help="periodic axis for 2d/1d (default: z)")
    dim.add_argument("--min-cluster", type=int, default=5, metavar="N",
                     help="minimum cluster size (default: 5)")
    dim.add_argument("-W", "--workers", type=int, default=1, metavar="N",
                     help="parallel workers (default: 1)")
    alt = sp.add_argument_group("Alternative modes")
    alt.add_argument("--rdf", action="store_true",
                     help="GEWUM (formula, SG) deduplication instead of selection.py")
    alt.add_argument("--threshold", type=float, default=0.2, metavar="D",
                     help="RDF fingerprint distance threshold for --rdf (default: 0.2)")
    alt.add_argument("--ltol", type=float, default=0.1, metavar="TOL",
                     help="StructureMatcher lattice tolerance (default: 0.1)")
    alt.add_argument("--stol", type=float, default=0.1, metavar="TOL",
                     help="StructureMatcher site tolerance (default: 0.1)")
    alt.add_argument("--angle-tol", type=float, default=1.0, metavar="DEG",
                     help="StructureMatcher angle tolerance in degrees (default: 1.0)")
    alt.add_argument("--no-exact", action="store_true",
                     help="skip exact StructureMatcher pass in --rdf")
    alt.add_argument("--priority", action="store_true",
                     help="write CIF priority ranking CSV")

    sp = _tool_parser(sub,
        "dedup",
        "mt.tools analyze --dedup — GEWUM cif_dedup.py: group by (reduced formula, space group), "
        "exact StructureMatcher dedup then optional RDF-fingerprint similarity merge; "
        "always keeps at least one representative per space group.",
        "  mt.tools analyze --dedup ./cifs --threshold 0.2 -o deduped")
    io = sp.add_argument_group("Input and output")
    io.add_argument("-i", "--input-dir", default=".", metavar="DIR",
                    help="directory containing CIFs (default: .)")
    io.add_argument("-o", "--out-dir", default="deduped", metavar="DIR",
                    help="output directory (default: deduped)")
    op = sp.add_argument_group("Dedup parameters")
    op.add_argument("-t", "--threshold", type=float, default=0.2,
                    metavar="D", help="RDF fingerprint similarity threshold (default: 0.2)")
    op.add_argument("--ltol", type=float, default=0.1, metavar="TOL",
                    help="StructureMatcher lattice tolerance (default: 0.1)")
    op.add_argument("--stol", type=float, default=0.1, metavar="TOL",
                    help="StructureMatcher site tolerance (default: 0.1)")
    op.add_argument("--angle-tol", type=float, default=1.0, metavar="DEG",
                    help="StructureMatcher angle tolerance (default: 1.0)")
    op.add_argument("--no-exact", action="store_true",
                    help="skip exact StructureMatcher pass")

    # =======================================================================
    # calculation
    # =======================================================================
    sp = _tool_parser(sub,
        "calc",
        "mt.tools cal --calc — single-point energy evaluation of CIF/VASP/POSCAR files "
        "with a uMLIP calculator; writes energy.csv.",
        "  mt.tools cal --calc -i ./cifs -c mattersim -o energy.csv")
    io = sp.add_argument_group("Input")
    io.add_argument("-i", "--input-dir", default=".", metavar="DIR",
                    help="directory containing structure files (default: .)")
    _add_calc_args(sp, out="energy.csv")

    sp = _tool_parser(sub,
        "refine",
        "mt.tools cal --refine — tighter structural relaxation (smaller fmax) on an existing "
        "relaxed structure directory.",
        "  mt.tools cal --refine ./cifs --fmax 0.01 --max-steps 500 --out-dir refined")
    io = sp.add_argument_group("Input and output")
    io.add_argument("-i", "--input-dir", default=".", metavar="DIR",
                    help="directory containing structure files (default: .)")
    io.add_argument("--out-dir", default="refined", metavar="DIR",
                    help="output directory (default: refined)")
    op = sp.add_argument_group("Relaxation")
    op.add_argument("--fmax", type=float, default=0.01, metavar="F",
                    help="force convergence threshold in eV/Angstrom (default: 0.01)")
    op.add_argument("--max-steps", type=int, default=500, metavar="N",
                    help="maximum relaxation steps (default: 500)")
    _add_calc_args(sp)

    sp = _tool_parser(sub,
        "md",
        "mt.tools cal --md — GEWUM NVT Langevin molecular dynamics: optional supercell, "
        "6-column *_md.log, *_md.traj and *_final.cif; --post summarizes *_md.log "
        "or an ASE md.traj.",
        "  mt.tools cal --md POSCAR --steps 1000 --temp 300 -x 2,2,2 -o md\n"
        "  mt.tools cal --md --post ./md_runs -o md_summary.csv\n"
        "  mt.tools cal --md --post md/md.traj --rdf --msd")
    io = sp.add_argument_group("Input and output")
    io.add_argument("-i", "--structure", default="POSCAR", metavar="PATH",
                    help="input structure file (default: POSCAR)")
    io.add_argument("-o", "--out-dir", default="md", metavar="DIR",
                    help="output directory (default: md)")
    op = sp.add_argument_group("MD parameters")
    op.add_argument("--steps", type=int, default=1000, metavar="N",
                    help="number of MD steps (default: 1000)")
    op.add_argument("--temp", type=float, default=300, metavar="K",
                    help="temperature in K (default: 300)")
    op.add_argument("--timestep", type=float, default=1.0, metavar="FS",
                    help="time step in fs (default: 1.0)")
    op.add_argument("--friction", type=float, default=0.01, metavar="F",
                    help="Langevin friction (default: 0.01)")
    op.add_argument("--dump-interval", type=int, default=100, metavar="N",
                    help="trajectory dump interval (default: 100)")
    _add_supercell(sp, default="1,1,1")
    alt = sp.add_argument_group("Alternative action: --post")
    alt.add_argument("--post", action="store_true",
                     help="post-process GEWUM *_md.log directory or an ASE trajectory")
    alt.add_argument("--traj", default="md.traj", metavar="FILE",
                     help="ASE trajectory for --post (default: md.traj)")
    alt.add_argument("--home", default=None, metavar="DIR",
                     help="GEWUM MD output directory for --post")
    alt.add_argument("--single", default=None, metavar="LOG",
                     help="single *_md.log file for --post")
    alt.add_argument("--out-plots-dir", default="md_plots", metavar="DIR",
                     help="directory for --post plots (default: md_plots)")
    alt.add_argument("--pattern", default="md_output_*", metavar="GLOB",
                     help="subdirectory pattern for --post (default: md_output_*)")
    alt.add_argument("--rdf", action="store_true", help="compute RDF in trajectory mode")
    alt.add_argument("--msd", action="store_true", help="compute MSD in trajectory mode")
    alt.add_argument("--out-csv", default="md_post.csv", metavar="CSV",
                     help="output CSV for trajectory --post (default: md_post.csv)")
    _add_calc_args(sp)

    sp = _tool_parser(sub,
        "ela",
        "mt.tools cal --ela — full 6x6 elastic constant tensor via uniaxial and biaxial strains "
        "(+/-delta) plus Voigt-Reuss-Hill polycrystalline moduli B/E/G/V/PM/B/G/VH6/VH7 "
        "(1 eV/A^3 = 160.21766208 GPa); --post summarizes GEWUM ela_tot.dat.",
        "  mt.tools cal --ela POSCAR --delta 0.01 --write-ela-dat -o elastic.csv\n"
        "  mt.tools cal --ela --post ela_tot.dat -o ela_summary.csv")
    io = sp.add_argument_group("Input and output")
    io.add_argument("-i", "--structure", default="POSCAR", metavar="PATH",
                    help="input structure file (default: POSCAR)")
    io.add_argument("-o", "--out-csv", default=None, metavar="FILE",
                    help="output CSV (default: elastic.csv; ela_summary.csv with --post)")
    op = sp.add_argument_group("Strain")
    op.add_argument("--delta", type=float, default=0.01, metavar="F",
                    help="strain magnitude (default: 0.01)")
    op.add_argument("--relax-ions", action="store_true",
                    help="relax internal atomic positions at each strain")
    op.add_argument("--fmax", type=float, default=0.01, metavar="F",
                    help="force threshold for --relax-ions (default: 0.01)")
    op.add_argument("--relax-steps", type=int, default=200, metavar="N",
                    help="max relaxation steps for --relax-ions (default: 200)")
    op.add_argument("--write-ela-dat", action="store_true",
                    help="also write GEWUM-compatible ela_tot.dat row")
    alt = sp.add_argument_group("Alternative action")
    alt.add_argument("--post", action="store_true",
                     help="summarize an existing ela_tot.dat instead of computing")
    alt.add_argument("--dat", default="ela_tot.dat", metavar="FILE",
                     help="ela_tot.dat for --post (default: ela_tot.dat)")
    _add_calc_args(sp)

    sp = _tool_parser(sub,
        "qha",
        "mt.tools cal --qha — quasi-harmonic approximation: volume scan (default 0.95-1.05, "
        "11 points), fixed-volume atomic relaxation, phonopy thermal properties written "
        "to CP/v-e.dat and CP/thermal_properties-*.yaml, Birch-Murnaghan EOS and Gibbs "
        "free-energy minimization.",
        "  mt.tools cal --qha POSCAR --temps 200,300,400,500 -o qha.csv\n"
        "  mt.tools cal --qha POSCAR --scales 0.96,1.00,1.04 --pressure 0")
    io = sp.add_argument_group("Input and output")
    io.add_argument("-i", "--structure", default="POSCAR", metavar="PATH",
                    help="input structure file (default: POSCAR)")
    op = sp.add_argument_group("QHA parameters")
    op.add_argument("--temps", default="200,300,400,500", metavar="LIST",
                    help="comma-separated temperatures in K (default: 200,300,400,500)")
    op.add_argument("--scales", default="0.95,0.96,0.97,0.98,0.99,1.00,1.01,1.02,1.03,1.04,1.05",
                    metavar="LIST", help="volume scaling factors (default: 0.95..1.05, 11 points)")
    op.add_argument("--mesh", default="7,7,7", metavar="MESH",
                    help="phonopy q-mesh (default: 7,7,7)")
    op.add_argument("--amplitude", type=float, default=0.02, metavar="A",
                    help="phonon finite-displacement amplitude (default: 0.02)")
    op.add_argument("--tmax", type=float, default=2001.0, metavar="K",
                    help="max temperature for thermal properties (default: 2001)")
    op.add_argument("--pressure", type=float, default=0.0, metavar="GPA",
                    help="pressure for Gibbs free energy (default: 0)")
    op.add_argument("--fmax", type=float, default=0.005, metavar="F",
                    help="relaxation force threshold (default: 0.005)")
    op.add_argument("--no-relax-ions", action="store_true",
                    help="skip fixed-volume atomic relaxation")
    op.add_argument("--with-phonon", action="store_true", default=True,
                    help="compute phonon thermal properties (default: on)")
    op.add_argument("--no-phonon", action="store_true", default=False,
                    help="skip phonon thermal properties")
    _add_supercell(sp)
    _add_calc_args(sp, out="qha.csv")

    sp = _tool_parser(sub,
        "tc",
        "mt.tools cal --tc — GEWUM thermal conductivity: --mode fc3 generates phono3py "
        "3rd-order displacements, computes forces with uMLIP and writes fc3.hdf5; "
        "--mode post solves the BTE for kappa_W_mK (K.dat / tc.csv); all runs both.",
        "  mt.tools cal --tc -i POSCAR --mode fc3 --home tc_fc3\n"
        "  mt.tools cal --tc -i POSCAR --mode post --mesh 5,5,5 -o tc.csv\n"
        "  mt.tools cal --tc -i POSCAR -o tc.csv")
    io = sp.add_argument_group("Input and output")
    io.add_argument("-i", "--structure", default="POSCAR", metavar="PATH",
                    help="input structure file (default: POSCAR)")
    op = sp.add_argument_group("TC workflow")
    op.add_argument("--mode", choices=["fc3", "post", "all"], default=None,
                    help="fc3 = forces/FC3, post = BTE kappa, all = both (default: all)")
    op.add_argument("--run-forces", action="store_true",
                    help="alias for --mode fc3 (legacy)")
    op.add_argument("--home", default="tc_fc3", metavar="DIR",
                    help="FC3 working directory (default: tc_fc3)")
    op.add_argument("--mesh", default="5,5,5", metavar="MESH",
                    help="phono3py q-mesh (default: 5,5,5)")
    op.add_argument("--tmin", type=float, default=100.0, metavar="K",
                    help="minimum temperature (default: 100)")
    op.add_argument("--tmax", type=float, default=2000.0, metavar="K",
                    help="maximum temperature (default: 2000)")
    op.add_argument("--tstep", type=float, default=20.0, metavar="K",
                    help="temperature step (default: 20)")
    _add_supercell(sp)
    _add_calc_args(sp, out="tc.csv")

    sp = _tool_parser(sub,
        "tc-fc3",
        "mt.tools cal --tc-fc3 — generate phono3py 3rd-order displacements, compute forces "
        "with uMLIP and write phono3py_disp.yaml / FORCES_FC3 / fc3.hdf5.",
        "  mt.tools cal --tc-fc3 -i POSCAR --home tc_fc3 -x 2,2,2")
    io = sp.add_argument_group("Input and output")
    io.add_argument("-i", "--structure", default="POSCAR", metavar="PATH",
                    help="input structure file (default: POSCAR)")
    io.add_argument("--home", default="tc_fc3", metavar="DIR",
                    help="FC3 working directory (default: tc_fc3)")
    _add_supercell(sp)
    _add_calc_args(sp)

    sp = _tool_parser(sub,
        "tc-post",
        "mt.tools cal --tc-post — solve the phono3py BTE from FC3 and write K.dat / tc.csv.",
        "  mt.tools cal --tc-post --home tc_fc3 --mesh 5,5,5 -o tc.csv")
    io = sp.add_argument_group("Input and output")
    io.add_argument("--home", default="tc_fc3", metavar="DIR",
                    help="FC3 working directory (default: tc_fc3)")
    io.add_argument("-o", "--out-csv", default="tc.csv", metavar="CSV",
                    help="output CSV (default: tc.csv)")
    op = sp.add_argument_group("BTE")
    op.add_argument("--mesh", default="5,5,5", metavar="MESH",
                    help="phono3py q-mesh (default: 5,5,5)")
    op.add_argument("--tmin", type=float, default=100.0, metavar="K",
                    help="minimum temperature (default: 100)")
    op.add_argument("--tmax", type=float, default=2000.0, metavar="K",
                    help="maximum temperature (default: 2000)")
    op.add_argument("--tstep", type=float, default=20.0, metavar="K",
                    help="temperature step (default: 20)")

    sp = _tool_parser(sub,
        "sq-am",
        "mt.tools cal --sq-am — GEWUM Stochastic Quenching amorphous ensemble: random dense "
        "packing + FIRE/LBFGS relaxation with uMLIP, optional am-order crystalline gate.",
        "  mt.tools cal --sq-am POSCAR -n 20 -x 2,2,2 -o sq_output\n"
        "  mt.tools cal --sq-am POSCAR --gate --template crystal.cif --shards 4 --shard-index 0")
    io = sp.add_argument_group("Input and output")
    io.add_argument("-i", "--structure", default="POSCAR", metavar="PATH",
                    help="input structure file (default: POSCAR)")
    io.add_argument("-n", "--n-configs", type=int, default=20, metavar="N",
                    help="number of random configurations (default: 20)")
    io.add_argument("-o", "--out-dir", default="sq_output", metavar="DIR",
                    help="output directory (default: sq_output)")
    op = sp.add_argument_group("SQ parameters")
    op.add_argument("--fmax", type=float, default=0.05, metavar="F",
                    help="force convergence threshold (default: 0.05)")
    op.add_argument("--d-min-scale", type=float, default=0.7, metavar="F",
                    help="minimum distance scale vs covalent radii (default: 0.7)")
    op.add_argument("--seed", type=int, default=0, metavar="N",
                    help="base random seed (default: 0)")
    op.add_argument("--init-mode", choices=["random", "perturb"], default="random",
                    help="initial configuration generator (default: random)")
    op.add_argument("--gate", action="store_true",
                    help="enable am-order crystalline gate on generated frames")
    op.add_argument("--template", default=None, metavar="CIF",
                    help="crystalline template for --gate")
    op.add_argument("--shards", type=int, default=1, metavar="N",
                    help="number of parallel shards (default: 1)")
    op.add_argument("--shard-index", type=int, default=0, metavar="I",
                    help="shard index 0..shards-1 (default: 0)")
    _add_supercell(sp)
    _add_calc_args(sp)

    sp = _tool_parser(sub,
        "sq-refine",
        "mt.tools cal --sq-refine — refine an existing SQ amorphous ensemble with tighter fmax "
        "and optional am-order crystalline gate.",
        "  mt.tools cal --sq-refine sq_output/am_frames -o am_final --fmax 0.01")
    io = sp.add_argument_group("Input and output")
    io.add_argument("-i", "--input-dir", default="sq_output/am_frames", metavar="DIR",
                    help="input frames directory (default: sq_output/am_frames)")
    io.add_argument("-o", "--out-dir", default="am_final", metavar="DIR",
                    help="output directory (default: am_final)")
    op = sp.add_argument_group("Refinement")
    op.add_argument("--fmax", type=float, default=0.05, metavar="F",
                    help="force convergence threshold (default: 0.05)")
    op.add_argument("--gate", action="store_true",
                    help="enable am-order crystalline gate")
    op.add_argument("--template", default=None, metavar="CIF",
                    help="crystalline template for --gate")
    op.add_argument("--shards", type=int, default=1, metavar="N",
                    help="number of parallel shards (default: 1)")
    op.add_argument("--shard-index", type=int, default=0, metavar="I",
                    help="shard index (default: 0)")
    _add_calc_args(sp)

    sp = _tool_parser(sub,
        "ph",
        "mt.tools cal --ph — standalone phonon dispersion calculation (GEWUM "
        "1ph_uMLIP.py / ph_uMLIP.py): finite displacements + phonopy band structure and "
        "imaginary-frequency report for every CIF in a directory.",
        "  mt.tools cal --ph -i ./cifs --home ./tmp\n"
        "  mt.tools cal --ph -i ./cifs -x 2,2,2 --device cuda")
    io = sp.add_argument_group("Input and output")
    io.add_argument("-i", "--input-dir", default=".", metavar="DIR",
                    help="directory containing CIF files (default: .)")
    io.add_argument("--home", default="./tmp", metavar="DIR",
                    help="working directory for intermediate files (default: ./tmp)")
    op = sp.add_argument_group("Phonon")
    op.add_argument("-M", "--model", default="MatterSim-v1.0.0-5M.pth", metavar="MODEL",
                    help="MatterSim model path (default: MatterSim-v1.0.0-5M.pth)")
    op.add_argument("--device", choices=["cpu", "cuda"], default="cpu",
                    help="device (default: cpu)")
    op.add_argument("-x", "--supercell", default="2,2,2", metavar="DIMS",
                    help="phonon supercell, 3 integers (default: 2,2,2)")
    op.add_argument("--band-path", default=None, metavar="PATH",
                    help='custom band path, e.g. "G:0,0,0|X:0.5,0,0"')
    op.add_argument("--no-auto-path", action="store_true",
                    help="disable automatic band-path detection")
    op.add_argument("--band-color", default="purple", metavar="COLOR",
                    help="band dispersion line color (default: purple)")
    op.add_argument("-c", "--calc", choices=["mattersim", "dpa3"], default=None,
                    help="uMLIP calculator (default: mattersim)")

    sp = _tool_parser(sub,
        "split-dirs",
        "mt.tools cal --split-dirs — GEWUM ELA --mode pre / QHA --mode pre: copy each "
        "CIF in a directory into a same-named subdirectory for per-structure workflows.",
        "  mt.tools cal --split-dirs ./cifs")
    io = sp.add_argument_group("Input")
    io.add_argument("-i", "--input-dir", default=".", metavar="DIR",
                    help="directory containing CIF files (default: .)")

    # =======================================================================
    # post-processing
    # =======================================================================
    sp = _tool_parser(sub,
        "reorder",
        "mt.tools post --reorder — GEWUM reorder_energy.py: read 6-column energy_final.txt, "
        "divide total energy by formula gcd and sort by energy per atom, writing "
        "sorted_energy_final.txt.",
        "  mt.tools post --reorder energy_final.txt -o sorted_energy_final.txt")
    io = sp.add_argument_group("Input and output")
    io.add_argument("-i", "--input-file", default="energy_final.txt", metavar="CSV",
                    help="input energy CSV (default: energy_final.txt)")
    io.add_argument("-o", "--out-txt", default="sorted_energy_final.txt", metavar="CSV",
                    help="output CSV (default: sorted_energy_final.txt)")

    sp = _tool_parser(sub,
        "energy-post",
        "mt.tools post --energy — DB-driven energy post-processing: greedy energy-gap "
        "selection, max-N cap, 0_final_results.txt and 0_cif_final/ CIF export.",
        "  mt.tools post --energy ./ThH10 --gap 0.005 --max-structures 5")
    io = sp.add_argument_group("Input and output")
    io.add_argument("-i", "--input-dir", default=".", metavar="DIR",
                    help="directory containing structures.db (default: .)")
    io.add_argument("-o", "--out-txt", default="0_final_results.txt", metavar="TXT",
                    help="output result table (default: 0_final_results.txt)")
    io.add_argument("--out-cif-dir", default="0_cif_final", metavar="DIR",
                    help="CIF export directory (default: 0_cif_final)")
    op = sp.add_argument_group("Selection")
    op.add_argument("--gap", type=float, default=0.005, metavar="E",
                    help="energy gap in eV/atom for greedy selection (default: 0.005)")
    op.add_argument("--max-structures", type=int, default=5, metavar="N",
                    help="maximum structures kept (default: 5)")

    sp = _tool_parser(sub,
        "energy-post-hp",
        "mt.tools post --energy-hp — high-pressure post-processing: pressure tolerance "
        "filter, enthalpy H = E + PV (or DB corrected_enthalpy_per_atom), greedy gap "
        "selection and CIF export; accepts structures.db directory or CSV.",
        "  mt.tools post --energy-hp ./ThH10 -P 100 --pressure-tol 5 --gap 0.005\n"
        "  mt.tools post --energy-hp hp.csv -P 100 -o 0_final_results.txt")
    io = sp.add_argument_group("Input and output")
    io.add_argument("-i", "--input-file", default=".", metavar="PATH",
                    help="structures.db directory or HP energy CSV (default: .)")
    io.add_argument("-o", "--out-txt", default="0_final_results.txt", metavar="TXT",
                    help="output result table (default: 0_final_results.txt)")
    io.add_argument("--out-cif-dir", default="0_cif_final", metavar="DIR",
                    help="CIF export directory (default: 0_cif_final)")
    io.add_argument("--out-energy", default="energy_final.txt", metavar="TXT",
                    help="energy file for reorder (default: energy_final.txt)")
    op = sp.add_argument_group("Pressure / selection")
    op.add_argument("-P", "--pressure", type=float, default=100.0, metavar="GPA",
                    help="target pressure in GPa (default: 100)")
    op.add_argument("--pressure-tol", type=float, default=5.0, metavar="GPA",
                    help="pressure tolerance in GPa (default: 5)")
    op.add_argument("--gap", type=float, default=0.005, metavar="E",
                    help="enthalpy gap in eV/atom (default: 0.005)")
    op.add_argument("--max-structures", type=int, default=5, metavar="N",
                    help="maximum structures kept (default: 5)")

    sp = _tool_parser(sub,
        "ehull-corr",
        "mt.tools post --ehull-corr — compute MP2020 corrected Ehull from composition/energy CSV "
        "(requires --mp-json or --api-key; no silent zero fallback).",
        "  mt.tools post --ehull-corr ehull.csv --mp-json mp_ref.json -o ehull_corrected.csv")
    io = sp.add_argument_group("Input and output")
    io.add_argument("-i", "--input-file", default="ehull.csv", metavar="CSV",
                    help="input CSV (default: ehull.csv)")
    io.add_argument("-o", "--out-csv", default="ehull_corrected.csv", metavar="CSV",
                    help="output CSV (default: ehull_corrected.csv)")
    op = sp.add_argument_group("Reference")
    op.add_argument("--mp-json", default=None, metavar="JSON",
                    help="offline MP JSON reference")
    op.add_argument("--api-key", default=None, metavar="KEY",
                    help="Materials Project API key")
    op.add_argument("--self-hull", action="store_true",
                    help="build hull from input structures only")
    op.add_argument("--element-dir", default=None, metavar="DIR",
                    help="elemental reference CIF directory for self-hull")
    op.add_argument("--compat", action="store_true",
                    help="apply MP2020 compatibility corrections")

    sp = _tool_parser(sub,
        "ehull-post",
        "mt.tools post --ehull — GEWUM Ehull_post.py: filter Hull_result.csv by "
        "e_above_hull threshold and materialize selected CIFs from plain paths, "
        "structures.db / structures.zip or db://<sg>/<name> URIs.",
        "  mt.tools post --ehull Hull_result.csv -t 0.2 -d 0_cif\n"
        "  mt.tools post --ehull --no-hull --raw-input 0_final_result_tot.txt -d 0_cif")
    io = sp.add_argument_group("Input and output")
    io.add_argument("-i", "--input-file", default="Hull_result.csv", metavar="CSV",
                    help="input hull results CSV (default: Hull_result.csv)")
    io.add_argument("-o", "--out-csv", default="final_result_02.csv", metavar="CSV",
                    help="filtered CSV (default: final_result_02.csv)")
    io.add_argument("-d", "--out-cif-dir", default="0_cif", metavar="DIR",
                    help="directory to copy/materialize CIFs into (default: 0_cif)")
    op = sp.add_argument_group("Filtering")
    op.add_argument("-t", "--threshold", type=float, default=0.2, metavar="EV",
                    help="maximum e_above_hull in eV/atom (default: 0.2)")
    op.add_argument("--no-hull", action="store_true",
                    help="skip hull filtering, extract all CIFs from --raw-input")
    op.add_argument("--raw-input", default="0_final_result_tot.txt", metavar="CSV",
                    help="raw input for --no-hull mode (default: 0_final_result_tot.txt)")

    sp = _tool_parser(sub,
        "perturb-post",
        "mt.tools post --perturb — GEWUM energy_post_pt.py: extract chemical formulas from "
        "CIFs, write 6-column 0_final_result_tot.txt and sorted perturb_post.csv.",
        "  mt.tools post --perturb perturbed/energy_results.csv -o perturb_post.csv")
    io = sp.add_argument_group("Input and output")
    io.add_argument("-i", "--input-file", default="energy_results.csv", metavar="CSV",
                    help="input 4-column energy CSV (default: energy_results.csv)")
    io.add_argument("-o", "--out-csv", default="perturb_post.csv", metavar="CSV",
                    help="output sorted CSV (default: perturb_post.csv)")
    io.add_argument("--result-txt", default="0_final_result_tot.txt", metavar="TXT",
                    help="6-column global result table (default: 0_final_result_tot.txt)")

    sp = _tool_parser(sub,
        "md-post",
        "mt.tools post --md — GEWUM md_post.py: parse *_md.log files in an MD output "
        "directory, plot energy/temperature and write md_summary.csv; or analyze a "
        "single ASE md.traj with optional RDF/MSD.",
        "  mt.tools post --md ./md_runs -o md_summary.csv\n"
        "  mt.tools post --md md/md.traj -o md_post.csv --rdf --msd")
    io = sp.add_argument_group("Input and output")
    io.add_argument("-i", "--input-file", default="md.traj", metavar="FILE|DIR",
                    help="ASE trajectory or GEWUM MD directory (default: md.traj)")
    io.add_argument("-o", "--out-csv", default="md_post.csv", metavar="CSV",
                    help="output CSV (default: md_post.csv; md_summary.csv in dir mode)")
    op = sp.add_argument_group("Options")
    op.add_argument("--home", default=None, metavar="DIR",
                    help="GEWUM MD output directory")
    op.add_argument("--single", default=None, metavar="LOG",
                    help="single *_md.log file")
    op.add_argument("--out-plots-dir", default="md_plots", metavar="DIR",
                    help="directory for energy/temperature plots (default: md_plots)")
    op.add_argument("--pattern", default="md_output_*", metavar="GLOB",
                    help="subdirectory pattern for GEWUM mode (default: md_output_*)")
    op.add_argument("--rdf", action="store_true", help="compute RDF in trajectory mode")
    op.add_argument("--msd", action="store_true", help="compute MSD in trajectory mode")

    sp = _tool_parser(sub,
        "ela-post",
        "mt.tools post --ela — summarize GEWUM ela_tot.dat (9 columns), VPKIT ela.dat "
        "polycrystalline block or legacy two-column format; a directory is scanned "
        "to build ela_tot.dat.",
        "  mt.tools post --ela ela_tot.dat -o ela_summary.csv\n"
        "  mt.tools post --ela ./ela_dir -o ela_summary.csv")
    io = sp.add_argument_group("Input and output")
    io.add_argument("-i", "--input-file", default="ela_tot.dat", metavar="FILE|DIR",
                    help="input ela_tot.dat or directory (default: ela_tot.dat)")
    io.add_argument("-o", "--out-csv", default="ela_summary.csv", metavar="CSV",
                    help="output CSV (default: ela_summary.csv)")

    sp = _tool_parser(sub,
        "analyze",
        "mt.tools analyze --analyze — post-processing analysis on CIFs: chiral / "
        "layergroup / sym_rename / oxidation / oxi_annotate (or all); prints a JSON summary.",
        "  mt.tools analyze --analyze -m chiral ./cifs\n"
        "  mt.tools analyze --analyze -m oxidation --per-group 50 --move\n"
        "  mt.tools analyze --analyze -m oxi_annotate -i ./cifs -o oxidized")
    io = sp.add_argument_group("Input and output")
    io.add_argument("-i", "--input-dir", default=".", metavar="DIR",
                    help="directory containing CIF files (default: .)")
    io.add_argument("-o", "--out-dir", default="oxidized",
                    metavar="DIR", help="output directory for -m oxi_annotate (default: oxidized)")
    op = sp.add_argument_group("Analysis")
    op.add_argument("-m", "--mode",
                    choices=["chiral", "layergroup", "sym_rename", "oxidation", "oxi_annotate", "all"],
                    default="all", help="analysis mode (default: all)")
    op.add_argument("--move", action="store_true",
                    help="move/rename CIFs into category folders (default: report only)")
    op.add_argument("--symprec", type=float, default=0.05, metavar="EPS",
                    help="symmetry precision (default: 0.05)")
    op.add_argument("--per-group", type=int, default=50, metavar="N",
                    help="structures per group for oxidation-derived cifgen.inp (default: 50)")

    sp = _tool_parser(sub,
        "sym2d",
        "mt.tools analyze --sym2d — GEWUM layergroup_sym.py: 2D layer-group number, noncentro/others "
        "classification and suggested ``<layer group>_<formula>`` filenames; --move renames files.",
        "  mt.tools analyze --sym2d ./cifs --symprec 0.1 -o sym2d.csv --move")
    io = sp.add_argument_group("Input and output")
    io.add_argument("-i", "--input-dir", default=".", metavar="DIR",
                    help="directory containing CIF files (default: .)")
    io.add_argument("--symprec", type=float, default=0.1, metavar="EPS",
                    help="symmetry precision (default: 0.1)")
    io.add_argument("-o", "--out-csv", default="sym2d.csv", metavar="CSV",
                    help="output CSV (default: sym2d.csv)")
    io.add_argument("--move", action="store_true",
                    help="move/rename CIFs to suggested filenames")

    sp = _tool_parser(sub,
        "phpost",
        "mt.tools analyze --phpost — GEWUM phonon post-processing: parse "
        "'Processing: <X.cif> ... Has imaginary phonon: True|False', copy stable/unstable "
        "CIFs and phonon PNGs.",
        "  mt.tools analyze --phpost ph.log -o 0_final --out-unstable-dir 0_unstable")
    io = sp.add_argument_group("Input and output")
    io.add_argument("-i", "--input-file", default="ph.log", metavar="FILE",
                    help="input phonon log (default: ph.log)")
    io.add_argument("-o", "--out-dir", default="0_final", metavar="DIR",
                    help="stable CIF output directory (default: 0_final)")
    op = sp.add_argument_group("Options")
    op.add_argument("--out-unstable-dir", default="0_unstable", metavar="DIR",
                    help="unstable CIF output directory (default: 0_unstable)")
    op.add_argument("--tmp-dir", default="tmp", metavar="DIR",
                    help="phonon PNG source directory (default: tmp)")
    op.add_argument("--skip-png", action="store_true",
                    help="skip copying phonon PNGs")
    op.add_argument("--no-unstable", action="store_true",
                    help="do not copy unstable CIFs")

    sp = _tool_parser(sub,
        "cif-pri",
        "mt.tools analyze --cif-pri — GEWUM cif_pri.py: convert CIF(s) into primitive POSCAR "
        "for ELA / QHA workflows.",
        "  mt.tools analyze --cif-pri ./cifs -o primitive_POSCAR\n"
        "  mt.tools analyze --cif-pri input.cif -o POSCAR --symprec 0.01")
    io = sp.add_argument_group("Input and output")
    io.add_argument("-i", "--input-dir", default=".", metavar="PATH",
                    help="CIF file or directory (default: .)")
    io.add_argument("-o", "--out-cif", default="primitive_POSCAR", metavar="POSCAR",
                    help="output POSCAR (default: primitive_POSCAR)")
    io.add_argument("--symprec", type=float, default=0.01, metavar="EPS",
                    help="symmetry precision (default: 0.01)")

    sp = _tool_parser(sub,
        "phase",
        "mt.tools viz --phase — convex hull phase diagram from an ehull / formation-energy CSV.",
        "  mt.tools viz --phase ehull.csv -o phase_diagram.png")
    io = sp.add_argument_group("Input and output")
    io.add_argument("-i", "--input-file", default="ehull.csv", metavar="CSV",
                    help="input ehull CSV (default: ehull.csv)")
    io.add_argument("-o", "--out-fig", default="phase_diagram.png", metavar="PNG",
                    help="output image (default: phase_diagram.png)")
    io.add_argument("--mp-data", default=None, metavar="JSON",
                    help="optional MP reference JSON")

    sp = _tool_parser(sub,
        "viz2",
        "mt.tools viz --viz2 — GEWUM viz2_analysis on a SRSS/GEWUM workflow directory "
        "(structures.db or total/selected/relaxed CIF stages): space-group Sankey, "
        "chord, Ehull Sankey, RDF, funnel and violin plots.",
        "  mt.tools viz --viz2 ./ThH10 -o viz2_output\n"
        "  mt.tools viz --viz2 ./ThH10 --plot sankey --ignore-p1")
    io = sp.add_argument_group("Input and output")
    io.add_argument("-i", "--input-dir", default=".", metavar="DIR",
                    help="workflow directory with structures.db or stage CIFs (default: .)")
    io.add_argument("-o", "--out-dir", default="viz2_output", metavar="DIR",
                    help="output directory (default: viz2_output)")
    op = sp.add_argument_group("Plots")
    op.add_argument("--plot", default="all",
                    choices=["all", "sankey", "chord", "rdf", "funnel", "ehull", "violin"],
                    help="plot to generate (default: all)")
    op.add_argument("-d", "--dim", default="3d", choices=["0d", "1d", "2d", "3d"],
                    help="dimensionality (default: 3d)")
    op.add_argument("--symprec", type=float, default=0.1, metavar="EPS",
                    help="symmetry precision (default: 0.1)")
    op.add_argument("-k", "--top-count", type=int, default=15, metavar="N",
                    help="top-N groups (default: 15)")
    op.add_argument("--dpi", type=int, default=150, metavar="N",
                    help="figure DPI (default: 150)")
    op.add_argument("--ignore-p1", action="store_true",
                    help="exclude P1 (SG 1)")
    op.add_argument("--rdf-rmax", type=float, default=10.0, metavar="A",
                    help="RDF max radius (default: 10.0)")
    op.add_argument("--rdf-bin", type=float, default=0.1, metavar="A",
                    help="RDF bin size (default: 0.1)")
    op.add_argument("--max-structures", type=int, default=200, metavar="N",
                    help="max structures per stage (default: 200)")
    op.add_argument("-W", "--workers", type=int, default=1, metavar="N",
                    help="parallel workers (default: 1)")

    sp = _tool_parser(sub,
        "viz",
        "mt.tools viz --diversity — GEWUM visualization.py (RD --mode viz): feature extraction, "
        "UMAP/t-SNE dimensionality reduction, stage comparison plots and composition word cloud.",
        "  mt.tools viz --diversity ./cifs --dim 3d --reduction umap\n"
        "  mt.tools viz --diversity ./cifs --dim 2d --descriptor soap -o viz_div")
    io = sp.add_argument_group("Input and output")
    io.add_argument("-i", "--input-dir", default=".", metavar="DIR",
                    help="CIF directory (default: .)")
    io.add_argument("-o", "--out-dir", default="visualization", metavar="DIR",
                    help="output directory (default: visualization)")
    op = sp.add_argument_group("Visualization")
    op.add_argument("-d", "--dim", default="3d", choices=["0d", "1d", "2d", "3d"],
                    help="structure dimensionality (default: 3d)")
    op.add_argument("--descriptor", default="simple", choices=["simple", "soap", "coulomb"],
                    help="feature descriptor (default: simple)")
    op.add_argument("--reduction", default="umap", choices=["umap", "tsne"],
                    help="dimensionality reduction (default: umap)")
    op.add_argument("--total-dir", default=None, metavar="DIR",
                    help="manual total/reference CIF directory")
    op.add_argument("--select-dir", default=None, metavar="DIR",
                    help="manual selected CIF directory")
    op.add_argument("--relax-dir", default=None, metavar="DIR",
                    help="manual relaxed CIF directory")
    op.add_argument("--cifgen-inp", default=None, metavar="FILE",
                    help="cifgen.inp for composition word cloud")
    op.add_argument("--no-wc", action="store_true", help="skip word cloud")
    op.add_argument("--no-density", action="store_true", help="skip density heatmap")
    op.add_argument("--dpi", type=int, default=300, metavar="N",
                    help="figure DPI (default: 300)")
    op.add_argument("-W", "--workers", type=int, default=1, metavar="N",
                    help="parallel workers (default: 1)")

    sp = _tool_parser(sub,
        "perturb-viz",
        "mt.tools viz --perturb-viz — GEWUM PTworkflows/viz_pt.py: initial->relaxed space-group "
        "Sankey, energy-per-atom violin grouped by space group, and average RDF comparison.",
        "  mt.tools viz --perturb-viz ./perturbed -o viz_pt_output\n"
        "  mt.tools viz --perturb-viz ./perturbed --plot sankey --ignore-p1")
    io = sp.add_argument_group("Input and output")
    io.add_argument("-i", "--input-dir", default="perturbed", metavar="DIR",
                    help="PT work directory (default: perturbed)")
    io.add_argument("-o", "--out-dir", default="viz_pt_output", metavar="DIR",
                    help="output directory (default: viz_pt_output)")
    op = sp.add_argument_group("Plots")
    op.add_argument("--plot", default="all", choices=["all", "sankey", "violin", "rdf"],
                    help="plot to generate (default: all)")
    op.add_argument("--symprec", type=float, default=0.1, metavar="EPS",
                    help="symmetry precision (default: 0.1)")
    op.add_argument("--rdf-rmax", type=float, default=10.0, metavar="A",
                    help="RDF max radius (default: 10.0)")
    op.add_argument("--rdf-bin", type=float, default=0.1, metavar="A",
                    help="RDF bin size (default: 0.1)")
    op.add_argument("--max-structures", type=int, default=200, metavar="N",
                    help="max structures per RDF stage (default: 200)")
    op.add_argument("--ignore-p1", action="store_true",
                    help="exclude P1 (SG 1) from Sankey and violin")
    op.add_argument("--violin-top-count", type=int, default=20, metavar="N",
                    help="top-N space groups in violin (default: 20)")
    op.add_argument("--dpi", type=int, default=300, metavar="N",
                    help="figure DPI (default: 300)")
    op.add_argument("-W", "--workers", type=int, default=1, metavar="N",
                    help="parallel workers (default: 1)")

    _MODE_REGISTRY.clear()
    _MODE_REGISTRY.update(sub.choices)
    groups = p.add_subparsers(metavar="{" + ",".join(_GROUPS) + "}")
    for gname, gcfg in _GROUPS.items():
        gp = groups.add_parser(
            gname,
            help=_SHORT_HELP[gname],
            prog=f"mt.tools {gname}",
            description=_group_help(gname),
            epilog="\nExample:\n" + gcfg["examples"],
            formatter_class=_ShortHelpFormatter,
            add_help=False,
            allow_abbrev=False,
        )
        gp.add_argument("-h", "-H", "--help", action="help",
                        help="show this help message and exit")
        gp.add_argument("-v", "-V", "--version", action="version", version=_version())
        for short, long, mode in _MODE_FLAGS[gname]:
            if gname == "db" and mode in _DB_ACTIONS:
                continue  # registered by build_db_parser()
            args = (short, long) if short else (long,)
            gp.add_argument(*args, action="store_true", default=None,
                            help=_MODE_HELP.get(mode, ""))
    return p


def _extract_mode(group: str, rest: list[str]) -> tuple[str | None, list[str]]:
    """Pick the leading short/long function flag, or a leading positional name."""
    if not rest:
        return None, rest
    first = rest[0]
    if first in _GROUPS[group]["modes"]:
        return first, rest[1:]
    for short, long, mode in _MODE_FLAGS[group]:
        if first == long or (short and first == short):
            return mode, rest[1:]
    return None, rest


def _mode_group_parser(group: str) -> argparse.ArgumentParser:
    p = _base_parser(f"mt.tools {group}", _group_help(group),
                     epilog="\nExample:\n" + _GROUPS[group]["examples"])
    _add_mode_flags(p, group)
    return p


def main(argv=None) -> int:
    _ensure_utf8_output()
    raw = list(sys.argv[1:] if argv is None else argv)
    ap = build_parser()
    if not raw:
        ap.print_help()
        return 0
    if raw[0] in ("-h", "-H", "--help", "-v", "-V", "--version"):
        ap.parse_args(raw[:1])
        return 0
    if raw[0] in _GROUPS:
        group, rest = raw[0], raw[1:]
    else:
        group, rest = "gen", raw
    if not rest or rest[0] in ("-h", "-H", "--help"):
        _mode_group_parser(group).print_help()
        return 0
    if rest[0] in ("-v", "-V", "--version"):
        ap.parse_args(["-v"])
        return 0
    mode, argv_rest = _extract_mode(group, rest)
    if mode is None:
        if group == "db":
            dbp = _MODE_REGISTRY["db"]
            dbp.prog = "mt.tools db"
            return _dispatch("db", dbp.parse_args(rest))
        _mode_group_parser(group).print_help()
        print(f"ERROR: a function flag is required for mt.tools {group} "
              f"(e.g. {_MODE_FLAGS[group][0][1]})", file=sys.stderr)
        return 2
    if mode not in _GROUPS[group]["modes"]:
        _mode_group_parser(group).print_help()
        print(f"ERROR: invalid function {mode!r} for mt.tools {group}", file=sys.stderr)
        return 2
    if group == "db" and mode in _DB_ACTIONS:
        dbp = _MODE_REGISTRY["db"]
        dbp.prog = f"mt.tools db {_MODE_LONG['db'][mode]}"
        args = dbp.parse_args(argv_rest)
        setattr(args, mode, True)
        return _dispatch("db", args)
    mp = _MODE_REGISTRY[mode]
    mp.prog = f"mt.tools {group} {_MODE_LONG[group][mode]}"
    return _dispatch(mode, mp.parse_args(argv_rest))


def _dispatch(tool, args) -> int:
    # ---- database & preparation ----
    if tool == "db":
        from mcta.seek._db import admin as db_admin
        if not any(getattr(args, a, False) for a in ("info", "query", "list", "stats", "show", "export")):
            _mode_group_parser("db").print_help()
            return 0
        if args.workers < 1:
            print("ERROR: -W/--workers must be >= 1", file=sys.stderr)
            return 2
        try:
            return db_admin.run(args)
        except (ValueError, OSError, RuntimeError) as e:
            print(f"ERROR: {e}", file=sys.stderr)
            return 2
    if tool == "perturb":
        if args.post:
            from ._tools.energy_calc import cmd_perturb_post
            return cmd_perturb_post(args.csv, args.out_csv, result_txt=args.result_txt)
        if args.viz:
            from ._tools.perturb_viz import cmd_perturb_viz
            return cmd_perturb_viz(args.viz_work_dir, out=args.viz_out_dir, workers=args.workers)
        from ._tools.generation_tools import cmd_perturb
        return cmd_perturb(args.structure, displacement=args.displacement, n=args.n,
                           out_dir=args.out_dir, seed=args.seed)
    if tool == "mutate":
        from ._tools.generation_tools import cmd_mutate
        return cmd_mutate(args.structure, mutations=args.mutations, out_dir=args.out_dir,
                          params_file=args.params_file, min_distance=args.min_distance,
                          stdev_min=args.stdev_min, stdev_max=args.stdev_max,
                          max_strain=args.max_strain,
                          similarity_tolerance=args.threshold, seed=args.seed)
    if tool == "doping":
        from ._tools.generation_tools import cmd_doping
        return cmd_doping(args.structure, args.dopant, site=args.site, n=args.n,
                          out_dir=args.out_dir, yaml_file=args.yaml_file,
                          source=args.source, target=args.target, count=args.count,
                          max_configs=args.max_configs, symprec=args.symprec,
                          concentration=args.concentration)
    if tool == "substitute":
        from ._tools.generation_tools import cmd_substitute
        return cmd_substitute(args.input_file, out_dir=args.out_dir)
    if tool == "oxidation":
        from ._tools.oxidation_convert import cmd_oxidation
        return cmd_oxidation(args.input_file, out_dir=args.out_dir,
                             per_group=args.per_group,
                             keep_intermediate=args.keep_intermediate,
                             skip_oxidation=args.skip_oxidation)
    if tool == "all":
        from ._tools.oxidation_convert import cmd_all
        return cmd_all(args.input_file, out_dir=args.out_dir,
                       per_group=args.per_group,
                       keep_intermediate=args.keep_intermediate)
    if tool == "supercell":
        from ._tools.generation_tools import cmd_supercell
        return cmd_supercell(args.input_dir, args.matrix, out_dir=args.out_dir,
                             out=args.out_cif, batch=args.batch)
    if tool == "oxi_annotate":
        from ._tools.oxidation_convert import cmd_convert_oxidation
        return cmd_convert_oxidation(args.input_dir, out_dir=args.out_dir)
    if tool == "archive":
        from ._tools.cif_archive import cmd_archive
        return cmd_archive(args.input_dir, args.action, out=args.out_archive, tar=args.tar,
                           remove_zip=args.remove_zip, recursive=args.recursive)
    if tool == "am-order":
        from ._tools.ordering import cmd_am_order
        return cmd_am_order(args.input_dir, threshold=args.threshold, out_dir=args.out_dir,
                            template=args.template, q6_ref_frac=args.q6_ref_frac,
                            q6_threshold=args.q6_threshold, q6_cutoff=args.q6_cutoff,
                            q6_frac_threshold=args.q6_frac_threshold,
                            soap_threshold=args.soap_threshold,
                            soap_r_cut=args.soap_r_cut, soap_n_max=args.soap_n_max,
                            soap_l_max=args.soap_l_max, mode=args.mode,
                            out_csv=args.out_csv, self_test=args.self_test)
    if tool == "select":
        from ._tools.ordering import cmd_rdf_dedup, cmd_cif_priority, cmd_selector_dim
        if args.rdf:
            return cmd_rdf_dedup(args.input_dir, threshold=args.threshold, out_dir=args.out_dedup_dir,
                                 ltol=args.ltol, stol=args.stol, angle_tol=args.angle_tol,
                                 exact=not args.no_exact)
        if args.priority:
            return cmd_cif_priority(args.input_dir, out=args.out_csv)
        return cmd_selector_dim(args.input_dir, dim=args.dim, k=args.k, out_dir=args.out_dir,
                                method=args.method, descriptor=args.descriptor,
                                soap_r_cut=args.soap_r_cut, soap_n_max=args.soap_n_max,
                                soap_l_max=args.soap_l_max, periodic_dir=args.periodic_dir,
                                workers=args.workers, min_cluster_size=args.min_cluster)
    if tool == "dedup":
        from ._tools.ordering import cmd_rdf_dedup
        return cmd_rdf_dedup(args.input_dir, threshold=args.threshold, out_dir=args.out_dir,
                             ltol=args.ltol, stol=args.stol, angle_tol=args.angle_tol,
                             exact=not args.no_exact)

    # ---- calculation ----
    if tool == "calc":
        from ._tools.energy_calc import cmd_calc
        return cmd_calc(args.input_dir, calc=args.calc, model=args.model,
                        device=args.device, out=args.out_csv)
    if tool == "refine":
        from ._tools.energy_calc import cmd_refine
        return cmd_refine(args.input_dir, fmax=args.fmax, max_steps=args.max_steps,
                          calc=args.calc, model=args.model, device=args.device,
                          out_dir=args.out_dir)
    if tool == "md":
        if args.post:
            from ._tools.md import cmd_md_post
            return cmd_md_post(args.traj, out=args.out_csv, base_dir=args.home,
                               plots_dir=args.out_plots_dir, pattern=args.pattern,
                               single=args.single, rdf=args.rdf, msd=args.msd)
        from ._tools.md import cmd_md
        try:
            sc = _parse_supercell(args.supercell)
        except ValueError as e:
            print(f"ERROR: {e}", file=sys.stderr)
            return 2
        return cmd_md(args.structure, steps=args.steps, temp=args.temp, calc=args.calc,
                      model=args.model, device=args.device, out_dir=args.out_dir,
                      timestep=args.timestep, dump_interval=args.dump_interval,
                      friction=args.friction, supercell=sc)
    if tool == "ela":
        if args.post:
            from ._tools.mechanical import cmd_ela_post
            return cmd_ela_post(args.dat, out=args.out_csv or "ela_summary.csv")
        from ._tools.mechanical import cmd_ela
        return cmd_ela(args.structure, calc=args.calc, model=args.model,
                       device=args.device, out=args.out_csv or "elastic.csv",
                       delta=args.delta, relax_ions=args.relax_ions,
                       fmax=args.fmax, relax_steps=args.relax_steps,
                       write_ela_dat=args.write_ela_dat)
    if tool == "qha":
        from ._tools.mechanical import cmd_qha
        try:
            sc = _parse_supercell(args.supercell)
        except ValueError as e:
            print(f"ERROR: {e}", file=sys.stderr)
            return 2
        return cmd_qha(args.structure, temps=args.temps, calc=args.calc,
                       model=args.model, device=args.device, out=args.out_csv,
                       with_phonon=args.with_phonon and not args.no_phonon, scales=args.scales,
                       mesh=args.mesh, amplitude=args.amplitude, t_max=args.tmax,
                       pressure=args.pressure, fmax=args.fmax,
                       relax_ions=not args.no_relax_ions, supercell=sc)
    if tool == "tc":
        from ._tools.mechanical import cmd_tc
        try:
            sc = _parse_supercell(args.supercell)
        except ValueError as e:
            print(f"ERROR: {e}", file=sys.stderr)
            return 2
        return cmd_tc(args.structure, calc=args.calc, model=args.model,
                      device=args.device, out=args.out_csv, run_forces=args.run_forces,
                      mode=args.mode, supercell=sc, work_dir=args.home,
                      mesh=args.mesh, tmin=args.tmin, tmax=args.tmax, tstep=args.tstep)
    if tool == "tc-fc3":
        from ._tools.mechanical import cmd_tc_fc3
        try:
            sc = _parse_supercell(args.supercell)
        except ValueError as e:
            print(f"ERROR: {e}", file=sys.stderr)
            return 2
        return cmd_tc_fc3(args.structure, calc=args.calc, model=args.model,
                          device=args.device, work_dir=args.home, supercell=sc)
    if tool == "tc-post":
        from ._tools.mechanical import cmd_tc_post
        return cmd_tc_post(args.home, mesh=args.mesh, tmin=args.tmin,
                           tmax=args.tmax, tstep=args.tstep, out=args.out_csv)
    if tool == "sq-am":
        from ._tools.sq import cmd_sq_am
        try:
            sc = _parse_supercell(args.supercell)
        except ValueError as e:
            print(f"ERROR: {e}", file=sys.stderr)
            return 2
        return cmd_sq_am(args.structure, out_dir=args.out_dir, n_configs=args.n_configs,
                         supercell=sc, fmax=args.fmax, d_min_scale=args.d_min_scale,
                         calc=args.calc, model=args.model, device=args.device,
                         seed=args.seed, init_mode=args.init_mode, gate=args.gate,
                         template=args.template, shards=args.shards,
                         shard_index=args.shard_index)
    if tool == "sq-refine":
        from ._tools.sq import cmd_sq_refine
        return cmd_sq_refine(args.input_dir, out_dir=args.out_dir, fmax=args.fmax,
                             calc=args.calc, model=args.model, device=args.device,
                             gate=args.gate, template=args.template,
                             shards=args.shards, shard_index=args.shard_index)
    if tool == "ph":
        from ._tools.mechanical import cmd_phonon
        return cmd_phonon(cif_dir=args.input_dir, work_dir=args.home,
                          model=args.model, device=args.device,
                          supercell=args.supercell, band_path=args.band_path,
                          no_auto_path=args.no_auto_path,
                          band_color=args.band_color, calc=args.calc)
    if tool == "split-dirs":
        from ._tools.mechanical import cmd_split_dirs
        return cmd_split_dirs(args.input_dir)

    # ---- post-processing ----
    if tool == "reorder":
        from ._tools.energy_calc import cmd_reorder
        return cmd_reorder(args.input_file, out=args.out_txt)
    if tool == "energy-post":
        from ._tools.energy_calc import cmd_energy_post
        return cmd_energy_post(args.input_dir, gap=args.gap, max_n=args.max_structures,
                               out=args.out_txt, cif_dir=args.out_cif_dir)
    if tool == "energy-post-hp":
        from ._tools.energy_calc import cmd_energy_post_hp
        return cmd_energy_post_hp(args.input_file, out=args.out_txt, pressure=args.pressure,
                                  tolerance=args.pressure_tol, gap=args.gap,
                                  max_n=args.max_structures, cif_dir=args.out_cif_dir,
                                  energy_out=args.out_energy)
    if tool == "ehull-corr":
        from ._tools.energy_calc import cmd_ehull_corrected
        return cmd_ehull_corrected(args.input_file, mp_json=args.mp_json, out=args.out_csv,
                                   api_key=args.api_key, compat=args.compat,
                                   self_hull=args.self_hull, element_dir=args.element_dir)
    if tool == "ehull-post":
        from ._tools.ehull_post import cmd_ehull_post
        return cmd_ehull_post(args.input_file, output_csv=args.out_csv,
                              threshold=args.threshold, cif_dir=args.out_cif_dir,
                              no_hull=args.no_hull, raw_input=args.raw_input)
    if tool == "perturb-post":
        from ._tools.energy_calc import cmd_perturb_post
        return cmd_perturb_post(args.input_file, args.out_csv, result_txt=args.result_txt)
    if tool == "md-post":
        from ._tools.md import cmd_md_post
        return cmd_md_post(args.input_file, out=args.out_csv, base_dir=args.home,
                           plots_dir=args.out_plots_dir, pattern=args.pattern,
                           single=args.single, rdf=args.rdf, msd=args.msd)
    if tool == "ela-post":
        from ._tools.mechanical import cmd_ela_post
        return cmd_ela_post(args.input_file, out=args.out_csv)
    if tool == "analyze":
        if args.mode == "oxi_annotate":
            from ._tools.oxidation_convert import cmd_convert_oxidation
            return cmd_convert_oxidation(args.input_dir, out_dir=args.out_dir)
        import json as _json
        from ._tools.cif_post import run_analysis
        try:
            res = run_analysis(args.input_dir, mode=args.mode, move_files=args.move,
                               symprec=args.symprec, per_group=args.per_group)
        except (ValueError, OSError) as e:
            print(f"ERROR: {e}", file=sys.stderr)
            return 2
        print("analysis summary:", _json.dumps(res, ensure_ascii=False))
        return 0
    if tool == "sym2d":
        from ._tools.cif_post import cmd_sym2d
        return cmd_sym2d(args.input_dir, symprec=args.symprec, out=args.out_csv, move=args.move)
    if tool == "phpost":
        from ._tools.cif_post import cmd_phpost
        return cmd_phpost(args.input_file, out=args.out_dir, unstable_dir=args.out_unstable_dir,
                          tmp_dir=args.tmp_dir, skip_png=args.skip_png,
                          no_unstable=args.no_unstable)
    if tool == "cif-pri":
        from ._tools.cif_post import cmd_cif_pri
        return cmd_cif_pri(args.input_dir, out=args.out_cif, symprec=args.symprec)
    if tool == "phase":
        from ._tools.phase import cmd_phase
        return cmd_phase(args.input_file, out=args.out_fig, mp_data=args.mp_data)
    if tool == "viz2":
        from ._tools.phase import cmd_viz2
        return cmd_viz2(args.input_dir, out=args.out_dir, plot=args.plot, dim=args.dim,
                        symprec=args.symprec, top_n=args.top_count, dpi=args.dpi,
                        ignore_p1=args.ignore_p1, rdf_rmax=args.rdf_rmax,
                        rdf_bin=args.rdf_bin, max_structures=args.max_structures,
                        workers=args.workers)
    if tool == "viz":
        from ._tools.phase import cmd_viz_diversity
        return cmd_viz_diversity(args.input_dir, dim=args.dim, out=args.out_dir,
                                 descriptor=args.descriptor, reduction=args.reduction,
                                 total_dir=args.total_dir, select_dir=args.select_dir,
                                 relax_dir=args.relax_dir, cifgen_inp=args.cifgen_inp,
                                 no_wc=args.no_wc, no_density=args.no_density,
                                 dpi=args.dpi, workers=args.workers)
    if tool == "perturb-viz":
        from ._tools.perturb_viz import cmd_perturb_viz
        return cmd_perturb_viz(args.input_dir, out=args.out_dir, plot=args.plot,
                               symprec=args.symprec, rdf_rmax=args.rdf_rmax,
                               rdf_bin=args.rdf_bin,
                               max_structures=args.max_structures,
                               ignore_p1=args.ignore_p1,
                               violin_top_n=args.violin_top_count, dpi=args.dpi,
                               workers=args.workers)
    build_parser().print_help()
    return 0

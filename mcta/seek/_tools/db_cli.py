"""`mt.tools db` argument parser (stdlib-only; moved from mt.seek db).

The resulting namespace is consumed by ``mcta.seek._db.admin.run(args)``.
"""
from __future__ import annotations

import argparse


def _version() -> str:
    from mcta import version_string
    return version_string()


class _ShortHelpFormatter(argparse.RawDescriptionHelpFormatter):
    def __init__(self, prog):
        super().__init__(prog, max_help_position=30)


def build_db_parser() -> argparse.ArgumentParser:
    """`mt.tools db`：structures.db 只读管理与批量导出 CLI。"""
    ap = argparse.ArgumentParser(
        prog="mt.tools db",
        add_help=False,
        allow_abbrev=False,
        description="mt.tools db — inspect, query, analyze and export structures.db databases",
        formatter_class=_ShortHelpFormatter,
    )
    ap.add_argument("-h", "-H", "--help", action="help",
                    help="show this help message and exit")
    ap.add_argument("-v", "-V", "--version", action="version", version=_version())

    act = ap.add_argument_group("DB actions")
    for short, long, _action, text in (
        ("-i", "--info", "info", "show structures.db metadata"),
        ("-q", "--query", "query", "query structures.db rows (alias: list)"),
        ("-l", "--list", "list", "alias of -q/--query"),
        ("-t", "--stats", "stats", "grouped statistics over rows"),
        ("-s", "--show", "show", "print or save one CIF"),
        ("-e", "--export", "export", "batch-export CIF / zip"),
    ):
        act.add_argument(short, long, action="store_true", default=argparse.SUPPRESS,
                         help=text)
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
                      help="max rows for -q/--query (default unlimited)")
    filt.add_argument("--offset", type=int, default=argparse.SUPPRESS, metavar='N',
                      help="skip first N rows for -q/--query")
    out = ap.add_argument_group("Output")
    out.add_argument("--db-format", choices=["table", "csv", "tsv", "json"],
                     default=argparse.SUPPRESS, metavar="FMT",
                     help="-q/--query output format (default table)")
    out.add_argument("--columns", metavar='COLS', default=argparse.SUPPRESS,
                     help="comma-separated columns for -q/--query")
    out.add_argument("--by", metavar='DIM', default=argparse.SUPPRESS,
                     help="group dimensions for -t/--stats: formula, stage, sg (max 2)")
    out.add_argument("--no-epa", action="store_true", default=argparse.SUPPRESS,
                     help="suppress epa min/avg/max in 1-D -t/--stats")
    out.add_argument("--to", metavar="FILE", default=argparse.SUPPRESS,
                     help="write -s/--show CIF to this path (default: stdout)")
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

"""Evolution visualization CLI entry point (mcta.seek._viz submodule)."""
from __future__ import annotations

from .common import argparse, os, sys, matplotlib
from mcta import apply_plot_style, font_family, resol
from .chord import plot_chord
from .evolution_data import _auto_collect_cifs, _collect_energy_data
from .funnel import generate_report, plot_funnel, plot_violin_energy
from .rdf import plot_rdf_comparison
from .sankey import plot_sankey, plot_sankey_ehull


def _build_evolution_parser():
    parser = argparse.ArgumentParser(
        description='viz2 - Structure Analysis Visualization',
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""Examples:
  python -c "from mcta.seek._viz.evolution import evolution_main; evolution_main()" --cif-dir ./Na2Cl2 --dim 3d
  python -c "from mcta.seek._viz.evolution import evolution_main; evolution_main()" --cif-dir ./Na2Cl2 ./Na2Cl3 --plot sankey
  python -c "from mcta.seek._viz.evolution import evolution_main; evolution_main()" --cif-dir ./Na2Cl2 --plot rdf --rdf-rmax 8.0
""",
    )
    parser.add_argument('--cif-dir', action='append', nargs='+', required=True,
                        help='One or more CIF root directories. Accepts both '
                             '"--cif-dir A B C" and repeated "--cif-dir A --cif-dir B".')
    parser.add_argument('--dim', choices=['0d', '1d', '2d', '3d'], default='3d',
                        help='Structure dimension (default: 3d)')
    parser.add_argument('--plot', choices=['all', 'sankey', 'chord', 'rdf', 'funnel', 'ehull', 'violin'], default='all',
                        help='Which plot(s) to generate (default: all)')
    parser.add_argument('--symprec', type=float, default=0.1,
                        help='Symmetry precision for spglib (default: 0.1)')
    parser.add_argument('--rdf-rmax', type=float, default=10.0,
                        help='RDF maximum radius in Angstrom (default: 10.0)')
    parser.add_argument('--rdf-bin', type=float, default=0.1,
                        help='RDF bin size in Angstrom (default: 0.1)')
    parser.add_argument('--top-count', type=int, default=15,
                        help='Top-N flows to show in Sankey (default: 15)')
    parser.add_argument('--max-structures', type=int, default=200,
                        help='Max structures per stage for RDF (default: 200)')
    parser.add_argument('-o', '--output', default='./viz2_output',
                        help='Output directory (default: ./viz2_output)')
    parser.add_argument('--dpi', type=int, default=resol(),
                        help='Figure DPI (default: MT_RESOL, 500)')
    parser.add_argument('--ignore-p1', action='store_true', default=False,
                        help='Exclude flows where relaxed space group is P1 from Sankey diagram')
    parser.add_argument('--api-key',
                        help='Materials Project API key (for Ehull calculation)')
    parser.add_argument('--mp-data',
                        help='Path to offline MP JSON file (for Ehull calculation)')
    parser.add_argument('--ehull-compat', action='store_true', default=False,
                        help='Apply MP2020 compatibility corrections for Ehull calculation')
    parser.add_argument('--ehull-cmap', default=None,
                        help='Colormap for sankey_ehull.png columns (e.g. viridis, plasma). '
                             'Left/right columns share the same colormap; '
                             'middle column uses the reversed variant. '
                             'Default: blue-pink gradient (#A8D8EA -> #F3C1D3)')
    parser.add_argument('--font-family', type=str, default=font_family(),
                        help='Font family used for figures (default: MT_FONT_FAMILY, STIXGeneral)')
    parser.add_argument('--font-size', type=int, default=None,
                        help='Global font size for figures (default: matplotlib default)')
    parser.add_argument('--violin-top', type=int, default=20,
                        help='Number of top space groups to display in violin plot (default: 20)')
    parser.add_argument('--workers', type=int, default=min(os.cpu_count() or 4, 4),
                        help='Number of parallel workers (default: min(cpu_count, 4))')
    parser.add_argument('--cmap-left', default=None,
                        help='Colormap for left column in sankey_spacegroup.png (e.g. viridis, Pastel2)')
    parser.add_argument('--cmap-right', default=None,
                        help='Colormap for right column in sankey_spacegroup.png (e.g. viridis_r, Pastel2)')
    return parser

# --------------------------------------------------------------------------
# main
# --------------------------------------------------------------------------

def evolution_main(argv=None):
    parser = _build_evolution_parser()
    args = parser.parse_args(argv)

    apply_plot_style()
    matplotlib.rcParams['font.family'] = args.font_family
    if args.font_size is not None:
        matplotlib.rcParams['font.size'] = args.font_size

    os.makedirs(args.output, exist_ok=True)

    cif_dirs = [d for sub in args.cif_dir for d in sub]
    cif_dict = _auto_collect_cifs(cif_dirs)

    if not cif_dict:
        print("[viz2] Error: no CIF files found in any provided directory.")
        sys.exit(1)

    plot_type = args.plot
    workers = args.workers
    print(f"[viz2] Workers: {workers}")

    # Collect energy data once for ehull + violin (avoid duplicate I/O on large CIF sets)
    energy_data_cache = None
    if plot_type in ('all', 'ehull', 'violin'):
        if 'relaxed' in cif_dict and cif_dict['relaxed']:
            energy_data_cache = _collect_energy_data(cif_dict['relaxed'], workers=workers)

    if plot_type in ('all', 'sankey'):
        if 'relaxed' in cif_dict and cif_dict['relaxed']:
            sankey_path = os.path.join(args.output, 'sankey_spacegroup.png')
            plot_sankey(cif_dict['relaxed'], sankey_path,
                        symprec=args.symprec, top_n=args.top_count,
                        dpi=args.dpi,
                        ignore_p1=args.ignore_p1,
                        workers=workers,
                        cmap_left=args.cmap_left,
                        cmap_right=args.cmap_right)
        else:
            print("[viz2] Skipping Sankey: no relaxed structures found")

    if plot_type in ('all', 'chord'):
        if 'relaxed' in cif_dict and cif_dict['relaxed']:
            chord_path = os.path.join(args.output, 'chord_spacegroup.png')
            plot_chord(cif_dict['relaxed'], chord_path,
                       symprec=args.symprec, top_n=args.top_count,
                       dpi=args.dpi,
                       ignore_p1=args.ignore_p1,
                       workers=workers)
        else:
            print("[viz2] Skipping Chord: no relaxed structures found")

    if plot_type in ('all', 'ehull'):
        if 'relaxed' in cif_dict and cif_dict['relaxed']:
            if not args.api_key and not args.mp_data:
                print("[viz2] Skipping Ehull Sankey: need --api-key or --mp-data")
            else:
                try:
                    ehull_path = os.path.join(args.output, 'sankey_ehull.png')
                    plot_sankey_ehull(cif_dict['relaxed'], ehull_path,
                                      mp_api_key=args.api_key, mp_data_path=args.mp_data,
                                      symprec=args.symprec, top_n=args.top_count,
                                      dpi=args.dpi, ignore_p1=args.ignore_p1,
                                      use_compat=args.ehull_compat,
                                      workers=workers,
                                      cmap=args.ehull_cmap,
                                      energy_data_cache=energy_data_cache)
                except Exception as e:
                    print(f"[viz2] ERROR: sankey_ehull failed: {e}")
        else:
            print("[viz2] Skipping Ehull Sankey: no relaxed structures found")

    if plot_type in ('all', 'rdf'):
        rdf_path = os.path.join(args.output, 'rdf_comparison.png')
        plot_rdf_comparison(cif_dict, rdf_path,
                            r_max=args.rdf_rmax, bin_size=args.rdf_bin,
                            max_structures=args.max_structures,
                            dpi=args.dpi,
                            workers=workers)

    if plot_type in ('all', 'funnel'):
        funnel_path = os.path.join(args.output, 'structure_funnel.png')
        plot_funnel(cif_dict, funnel_path, dpi=args.dpi)

    if plot_type in ('all', 'violin'):
        if 'relaxed' in cif_dict and cif_dict['relaxed']:
            violin_path = os.path.join(args.output, 'violin_energy.png')
            plot_violin_energy(cif_dict['relaxed'], violin_path,
                               symprec=args.symprec, dpi=args.dpi,
                               ignore_p1=args.ignore_p1, workers=workers,
                               top_n=args.violin_top,
                               energy_data_cache=energy_data_cache)
        else:
            print("[viz2] Skipping Violin: no relaxed structures found")

    report_path = os.path.join(args.output, 'viz2_report.txt')
    generate_report(cif_dict, report_path)

    print(f"\n[viz2] All outputs written to {os.path.abspath(args.output)}")

    import gc
    import matplotlib.pyplot as plt
    plt.close('all')
    gc.collect()

def main(argv=None):
    """统一入口：all（默认）/ diversity / evolution。"""
    parser = argparse.ArgumentParser(description='Structure visualization')
    parser.add_argument('mode', nargs='?', default='all',
                        choices=['all', 'diversity', 'evolution'], help='subcommand (default: all)')
    ns, rest = parser.parse_known_args(argv)
    if ns.mode == 'all':
        if not rest:
            parser.error('the all subcommand requires a working directory argument')
        from mcta.seek.config import generate_all
        generate_all(rest[0])
    elif ns.mode == 'diversity':
        sys.argv = [sys.argv[0]] + rest
        from .diversity import diversity_main
        diversity_main()
    else:
        sys.argv = [sys.argv[0]] + rest
        evolution_main()

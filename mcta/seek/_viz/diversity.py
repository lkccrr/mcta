"""多样性可视化：特征选择、降维与 CLI（mcta.seek._viz 子模块）。"""
from __future__ import annotations

from .common import argparse, os, sys, matplotlib, np, find_cifs_db_aware, load_structure, entry_to_path, entry_basename
from mcta import apply_plot_style, font_family, resol
from .visualizer import StructureVisualizer
from .wordcloud import generate_wordcloud, parse_cifgen


def _get_selector_class(dim):
    """Get the appropriate selector class for the given dimension."""
    try:
        from mcta.seek._select.selection import StructureSelector3D
        from mcta.seek._select.selection import StructureSelector2D
        from mcta.seek._select.selection import StructureSelector1D
        from mcta.seek._select.selection import StructureSelector0D
    except ImportError:
        sel_dir = os.path.join(os.path.dirname(__file__), '..', 'selection')
        sel_dir = os.path.abspath(sel_dir)
        if sel_dir not in sys.path:
            sys.path.insert(0, sel_dir)
        from selector_3d import StructureSelector3D
        from selector_2d import StructureSelector2D
        from selector_1d import StructureSelector1D
        from selector_0d import StructureSelector0D

    selector_map = {
        '3d': StructureSelector3D,
        '2d': StructureSelector2D,
        '1d': StructureSelector1D,
        '0d': StructureSelector0D,
    }
    if dim not in selector_map:
        raise ValueError(f"Unknown dimension: {dim}. Choose from {list(selector_map.keys())}")
    return selector_map[dim]

# --------------------------------------------------------------------------
# _find_cif_files
# --------------------------------------------------------------------------

def _find_cif_files_diversity(directory, mode=None):
    """
    Find CIF files in directory with smart filtering based on RD workflow conventions.
    Transparently reads from structures.zip if present (no unpack needed).

    Args:
        directory: Root directory to search
        mode: Collection strategy
            - None or 'all': Find all CIF files recursively (legacy behavior)
            - 'total': Find all CIFs EXCLUDING those in relaxed/ subdirectories
            - 'selected': CIFs of the structures that were chosen by selection
                          and sent to relaxation. On DBs with a pre-relax
                          snapshot column, returns the snapshot (4-tuples
                          tagged ``'cif_content_initial'``). Otherwise falls
                          back to ``stage != 'removed'`` on ``cif_content``.
            - 'relaxed': Find CIFs ONLY inside relaxed/ subdirectories
            - 'initial': DB-only. Pre-relax CIF snapshot of stage='relaxed'
                          rows. Returns 4-tuples; mainly for DB-admin /
                          export workflows (``visualize`` uses 'selected'
                          which already prefers the snapshot when present).
    """
    mode_info = {
        'total': 'excluding relaxed/ subdirectories',
        'selected': 'pre-relax snapshot of selected rows (or stage != removed fallback)',
        'relaxed': 'only from relaxed/ subdirectories',
        'initial': 'pre-relax snapshot of relaxed rows (DB column cif_content_initial)',
    }
    effective_mode = mode or 'all'
    print(f"[Visualize] Searching for CIF files in: {directory} (mode: {effective_mode})")
    if effective_mode in mode_info:
        print(f"[Visualize] Filter: {mode_info[effective_mode]}")

    entries = find_cifs_db_aware(directory, mode=mode)
    print(f"[Visualize] Found {len(entries)} CIF files")
    return entries

# --------------------------------------------------------------------------
# _featurize_worker
# --------------------------------------------------------------------------

def _featurize_worker(args):
    """Worker function for parallel feature extraction."""
    path, dim, descriptor, feature_settings = args
    try:
        structure = load_structure(path)

        SelectorClass = _get_selector_class(dim)
        selector = SelectorClass.__new__(SelectorClass)
        selector.feature_settings = feature_settings
        selector.descriptor_type = descriptor

        if dim == '1d':
            selector.periodic_direction = feature_settings.get('periodic_direction', 'z')

        if descriptor == 'soap':
            default_rcut = StructureVisualizer.DEFAULT_RCUT.get(dim, 6.0)
            r_cut = feature_settings.get('soap_r_cut', default_rcut)
            if dim == '1d':
                feat = selector._extract_1d_soap_features(structure)
            else:
                periodic = dim in ('3d', '2d', '1d')
                feat = selector._extract_soap_features(structure, periodic=periodic, r_cut=r_cut)
        elif descriptor == 'coulomb':
            feat = selector._extract_coulomb_features(structure)
        else:
            feat = selector._extract_simple_features(structure)

        return path, feat, None
    except Exception as e:
        return path, None, str(e)


def _build_diversity_parser():
    parser = argparse.ArgumentParser(
        description="Structure Visualization - feature extraction, "
                    "dimensionality reduction and comparison plotting",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument('--dim', choices=['0d', '1d', '2d', '3d'], required=True,
                        help='Structure dimension')
    parser.add_argument('--descriptor', choices=['simple', 'soap', 'coulomb'],
                        default='simple', help='Feature descriptor type (default: simple)')
    parser.add_argument('--cif-dir', action='append', nargs='+', default=None,
                        help='One or more CIF directories. The tool auto-detects '
                             'RD workflow stages (total/selected/relaxed) by checking '
                             'for remove/ and relaxed/ subdirectories. '
                             'When the structures.db carries pre-relax snapshots '
                             '(cif_content_initial column populated by recent RD '
                             'runs), the "selected" stage returns the pre-relax '
                             'geometry of those very rows, so the comparison '
                             'plot becomes a true per-row before/after view '
                             '(selected = pre-relax, relaxed = post-relax). '
                             'Accepts both "--cif-dir A B C" and repeated '
                             '"--cif-dir A --cif-dir B". '
                             'Mutually exclusive with --total-dir/--select-dir/--relax-dir.')
    parser.add_argument('--total-dir', required=False, default=None,
                        help='Directory with the total / reference CIF files '
                             '(manual mode, for fine-grained control)')
    parser.add_argument('--select-dir', default=None,
                        help='Directory with selected CIF files '
                             '(manual mode, optional)')
    parser.add_argument('--relax-dir', default=None,
                        help='Directory with relaxed CIF files '
                             '(manual mode, optional)')
    parser.add_argument('--reduction', choices=['umap', 'tsne'], default='umap',
                        help='Reduction method (default: umap)')
    parser.add_argument('--load-feat', default=None,
                        help='Load previously saved .npz feature file instead of extracting')
    parser.add_argument('-o', '--output', default='./visualization',
                        help='Output directory (default: ./visualization)')
    parser.add_argument('--soap-r-cut', type=float, default=None,
                        help='SOAP cutoff radius (dimension-dependent default)')
    parser.add_argument('--soap-n-max', type=int, default=4,
                        help='SOAP radial basis n_max (default: 4)')
    parser.add_argument('--soap-l-max', type=int, default=4,
                        help='SOAP angular basis l_max (default: 4)')
    parser.add_argument('--pca-var', type=float, default=0.95,
                        help='PCA variance ratio to preserve (default: 0.95)')
    parser.add_argument('--no-density', action='store_true',
                        help='Skip density heatmap generation')
    parser.add_argument('--dpi', type=int, default=resol(),
                        help='Figure DPI (default: MT_RESOL, 500)')
    parser.add_argument('--title', default=None,
                        help='Custom plot title')
    parser.add_argument('--font-family', type=str, default=font_family(),
                        help='Font family for plots (default: MT_FONT_FAMILY, STIXGeneral)')
    parser.add_argument('--font-size', type=int, default=None,
                        help='Global font size for plots (default: matplotlib default)')
    parser.add_argument('--workers', type=int, default=min(os.cpu_count() or 4, 4),
                        help='Number of parallel workers for feature extraction (default: min(cpu_count, 4))')
    parser.add_argument('--cifgen-inp', default=None,
                        help='Path to cifgen.inp file for composition word cloud generation')
    parser.add_argument('--wc-cmap', default=None,
                        help='Colormap name for word cloud (default: pink-blue gradient)')
    parser.add_argument('--no-wc', action='store_true',
                        help='Skip word cloud generation even if cifgen.inp is provided')
    return parser

# --------------------------------------------------------------------------
# main
# --------------------------------------------------------------------------

def diversity_main(argv=None):
    parser = _build_diversity_parser()
    args = parser.parse_args(argv)

    apply_plot_style()
    matplotlib.rcParams['font.family'] = args.font_family
    if args.font_size is not None:
        matplotlib.rcParams['font.size'] = args.font_size

    feature_settings = {
        'descriptor_type': args.descriptor,
        'soap_n_max': args.soap_n_max,
        'soap_l_max': args.soap_l_max,
        'pca_variance': args.pca_var,
        'include_lattice_params': True,
        'include_position_stats': True,
        'include_basic_features': True,
    }
    if args.soap_r_cut is not None:
        feature_settings['soap_r_cut'] = args.soap_r_cut

    viz = StructureVisualizer(dim=args.dim, descriptor=args.descriptor,
                              feature_settings=feature_settings)

    os.makedirs(args.output, exist_ok=True)

    features_dict = {}
    file_lists_dict = {}

    if args.load_feat:
        features_dict, file_lists_dict, meta = StructureVisualizer.load_features(
            args.load_feat)
    elif args.cif_dir:
        cif_dirs = [d for sub in args.cif_dir for d in sub]
        manual_set = any([args.total_dir, args.select_dir, args.relax_dir])
        if manual_set:
            print("[Visualize] Warning: --cif-dir is set together with "
                  "--total-dir/--select-dir/--relax-dir. "
                  "Using --cif-dir (auto-detect mode); manual dirs are ignored.")
        features_dict, file_lists_dict = viz._auto_collect_features(cif_dirs, workers=args.workers)
    else:
        if args.total_dir is None and args.select_dir is None and args.relax_dir is None:
            parser.error("At least one of --cif-dir, --total-dir, --select-dir, or "
                         "--relax-dir is required (or use --load-feat).")

        dir_mode_map = [
            ('total',    args.total_dir,  'total'),
            ('selected', args.select_dir, 'selected'),
            ('relaxed',  args.relax_dir,  'relaxed'),
        ]
        for label, directory, mode in dir_mode_map:
            if directory is not None:
                print(f"\n[Visualize] Extracting features for '{label}' from {directory}")
                feat, flist = viz.extract_features(directory, mode=mode, workers=args.workers)
                features_dict[label] = feat
                file_lists_dict[label] = flist

    if not features_dict:
        print("[Visualize] Error: no feature data available.")
        sys.exit(1)

    npz_path = os.path.join(args.output, 'features.npz')
    viz.save_features(features_dict, file_lists_dict, npz_path)

    reduction_params = {}
    if args.reduction == 'umap':
        reduction_params = dict(n_neighbors=30, min_dist=0.3, n_components=2,
                                random_state=42, metric='euclidean', low_memory=True)
    else:
        reduction_params = dict(n_components=2, perplexity=30, random_state=42)

    reduced = viz.reduce_dimensions(features_dict, method=args.reduction,
                                    **reduction_params)

    import pandas as pd
    for key, coords in reduced.items():
        csv_path = os.path.join(args.output, f'reduced_{key}_{args.reduction}.csv')
        file_list = file_lists_dict.get(key, [])
        df = pd.DataFrame({
            'filename': [entry_basename(f) for f in file_list],
            'filepath': [entry_to_path(f) for f in file_list],
            f'{args.reduction}_dim1': coords[:, 0],
            f'{args.reduction}_dim2': coords[:, 1],
        })
        df.to_csv(csv_path, index=False)
        print(f"[Visualize] Saved {key} reduced coordinates: {csv_path} ({len(df)} points)")

    reduced_npz_path = os.path.join(args.output, f'reduced_{args.reduction}.npz')
    save_kwargs = {}
    for key, coords in reduced.items():
        save_kwargs[f'{key}_coords'] = coords
        if key in file_lists_dict:
            save_kwargs[f'{key}_files'] = np.array(
                [entry_to_path(f) for f in file_lists_dict[key]], dtype=object
            )
    save_kwargs['method'] = np.array(args.reduction)
    np.savez_compressed(reduced_npz_path, **save_kwargs)
    print(f"[Visualize] Saved all reduced coordinates: {reduced_npz_path}")

    method_upper = args.reduction.upper()
    scatter_path = os.path.join(args.output, f'comparison_{args.reduction}.png')
    title = args.title or f"{args.dim.upper()} {args.descriptor.upper()} - {method_upper}"
    viz.plot_comparison(reduced, scatter_path, title=title, dpi=args.dpi)

    if not args.no_density:
        for key, coords in reduced.items():
            if coords.shape[0] < 3:
                print(f"[Visualize] Skipping density for '{key}' (too few points)")
                continue
            density_path = os.path.join(args.output, f'density_{key}_{args.reduction}.png')
            density_title = (f"{args.dim.upper()} {args.descriptor.upper()} - "
                             f"{method_upper} Density ({key})")
            viz.plot_density(coords, density_path, title=density_title, dpi=args.dpi)

    if args.cifgen_inp and not args.no_wc:
        if os.path.isfile(args.cifgen_inp):
            print(f"\n[Visualize] Generating composition word cloud from {args.cifgen_inp}")
            formula_freq, formula_atoms_wc, total_lines = parse_cifgen(args.cifgen_inp)
            print(f"[Visualize] Parsed {total_lines} lines, {len(formula_freq)} unique compositions")
            wc_path = os.path.join(args.output, 'composition_wordcloud.png')
            generate_wordcloud(formula_freq, formula_atoms_wc, wc_path,
                              cmap_name=args.wc_cmap, dpi=args.dpi)
        else:
            print(f"[Visualize] Warning: cifgen.inp not found: {args.cifgen_inp}")

    viz.generate_report(features_dict, file_lists_dict, args.output,
                        args.reduction, reduction_params)

    print(f"\n[Visualize] All outputs written to {os.path.abspath(args.output)}")

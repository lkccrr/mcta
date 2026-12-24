"""RDF 对比图（mcta.seek._viz 子模块）。"""
from __future__ import annotations

from .common import os, ProcessPoolExecutor, np, load_structure, entry_basename
from .evolution_data import _compute_rdf_worker


def _compute_rdf(structure, r_max=10.0, bin_size=0.1):
    """
    Compute the radial distribution function g(r) for a single structure.

    Args:
        structure: pymatgen Structure object.
        r_max: Maximum radius in Angstrom.
        bin_size: Histogram bin width in Angstrom.

    Returns:
        (r_values, g_r) - 1-D numpy arrays.
    """
    bins = np.arange(0, r_max + bin_size, bin_size)
    r_values = (bins[:-1] + bins[1:]) / 2.0
    counts = np.zeros(len(r_values))

    all_neighbors = structure.get_all_neighbors(r_max)
    n_atoms = len(structure)

    for site_neighbors in all_neighbors:
        for neighbor in site_neighbors:
            d = neighbor.nn_distance
            idx = int(d / bin_size)
            if 0 <= idx < len(counts):
                counts[idx] += 1

    volume = structure.volume
    rho = n_atoms / volume  

    g_r = np.zeros_like(counts)
    for i, r in enumerate(r_values):
        r_inner = bins[i]
        r_outer = bins[i + 1]
        shell_vol = (4.0 / 3.0) * np.pi * (r_outer ** 3 - r_inner ** 3)
        if shell_vol > 0 and rho > 0 and n_atoms > 0:
            g_r[i] = counts[i] / (n_atoms * rho * shell_vol)

    return r_values, g_r

# --------------------------------------------------------------------------
# plot_rdf_comparison
# --------------------------------------------------------------------------

def plot_rdf_comparison(cif_dict, output_path, r_max=10.0, bin_size=0.1,
                        max_structures=200, dpi=300, workers=1):
    """
    Plot average RDF comparison across workflow stages.

    For each stage the per-structure RDF is computed and averaged;
    +/-1 std-dev is drawn as a shaded band.

    Args:
        cif_dict: ``{'total': [paths], 'selected': [paths], ...}``
        output_path: Output PNG path.
        r_max: Maximum r for RDF.
        bin_size: Bin width.
        max_structures: Cap per stage (random sample if exceeded).
        dpi: Figure DPI.
        workers: Number of parallel workers (1 = serial).
    """
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    from tqdm import tqdm

    stage_colors = {
        'total': '#AAAAAA',
        'selected': '#FF6B6B',
        'relaxed': '#4ECDC4',
    }
    stage_order = ['total', 'selected', 'relaxed']

    fig, ax = plt.subplots(figsize=(10, 6))
    has_data = False

    for stage in stage_order:
        paths = cif_dict.get(stage, [])
        if not paths:
            continue

        if len(paths) > max_structures:
            rng = np.random.default_rng(42)
            indices = rng.choice(len(paths), size=max_structures, replace=False)
            paths = [paths[i] for i in indices]

        all_gr = []
        r_vals = None

        if workers > 1 and len(paths) > 1:
            tasks = [(p, r_max, bin_size) for p in paths]
            with ProcessPoolExecutor(max_workers=workers) as pool:
                rdf_results = list(tqdm(
                    pool.map(_compute_rdf_worker, tasks,
                             chunksize=max(1, len(tasks) // workers // 4)),
                    total=len(tasks), desc=f"[viz2] RDF {stage}"))
            for r, gr, err in rdf_results:
                if err is not None:
                    print(f"[viz2] Warning: skipping {err}")
                else:
                    all_gr.append(gr)
                    if r_vals is None:
                        r_vals = r
        else:
            for p in tqdm(paths, desc=f"[viz2] RDF {stage}"):
                try:
                    struct = load_structure(p)
                    r, gr = _compute_rdf(struct, r_max=r_max, bin_size=bin_size)
                    all_gr.append(gr)
                    if r_vals is None:
                        r_vals = r
                except Exception as e:
                    print(f"[viz2] Warning: skipping {entry_basename(p)}: {e}")

        if not all_gr:
            print(f"[viz2] Warning: no valid RDF data for stage '{stage}'")
            continue

        gr_array = np.array(all_gr)
        mean_gr = gr_array.mean(axis=0)
        std_gr = gr_array.std(axis=0)

        color = stage_colors.get(stage, '#999999')
        label = f"{stage.capitalize()} (n={len(all_gr)})"
        ax.plot(r_vals, mean_gr, color=color, linewidth=1.8, label=label)
        ax.fill_between(r_vals, mean_gr - std_gr, mean_gr + std_gr,
                        color=color, alpha=0.2)

        if len(mean_gr) > 2:
            peak_idx = np.argmax(mean_gr[1:]) + 1  # skip r~0
            ax.annotate(f'{r_vals[peak_idx]:.2f} \u00c5',
                        xy=(r_vals[peak_idx], mean_gr[peak_idx]),
                        fontsize=9, ha='center', va='bottom',
                        color=color, fontweight='bold')
        has_data = True

    if not has_data:
        print("[viz2] Warning: no RDF data to plot")
        plt.close(fig)
        return

    ax.set_xlabel(r'$r$ ($\mathrm{\AA}$)', fontsize=13)
    ax.set_ylabel(r'$g(r)$', fontsize=13)
    ax.set_xlim(left=0)
    ax.legend(fontsize=11, framealpha=0.9)

    ax.tick_params(labelsize=11)
    for spine in ax.spines.values():
        spine.set_linewidth(0.5)
    ax.set_facecolor('white')
    fig.set_facecolor('white')

    plt.tight_layout()
    os.makedirs(os.path.dirname(os.path.abspath(output_path)), exist_ok=True)
    plt.savefig(output_path, dpi=dpi, bbox_inches='tight', facecolor='white', edgecolor='none')
    plt.close(fig)
    print(f"[viz2] Saved: {output_path}")

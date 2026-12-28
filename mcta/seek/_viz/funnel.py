"""漏斗 / 小提琴 / 报告图（mcta.seek._viz 子模块）。"""
from __future__ import annotations

from .common import datetime, os, defaultdict, ProcessPoolExecutor, np
from .evolution_data import (
    _analyse_sg_worker, _collect_energy_data, _identify_sg_from_structure,
)


def plot_funnel(cif_dict, output_path, dpi=300):
    """
    Draw a funnel chart showing structure counts across workflow stages.

    Args:
        cif_dict: ``{'total': [paths], 'selected': [paths], ...}``
        output_path: Output PNG path.
        dpi: Figure DPI.
    """
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    import matplotlib.patches as mpatches

    stage_order = ['total', 'selected', 'relaxed']
    stage_colors = {
        'total': '#AAAAAA',
        'selected': '#FF6B6B',
        'relaxed': '#4ECDC4',
    }
    stage_labels = {
        'total': 'Total (generated)',
        'selected': 'Selected',
        'relaxed': 'Relaxed',
    }

    stages = []
    counts = []
    for s in stage_order:
        if s in cif_dict and cif_dict[s]:
            stages.append(s)
            counts.append(len(cif_dict[s]))

    if not stages:
        print("[viz2] Warning: no data for funnel chart")
        return

    max_count = max(counts)
    total_count = counts[0] if counts else 1

    fig, ax = plt.subplots(figsize=(8, 6))

    n_stages = len(stages)
    bar_height = 0.6
    y_gap = 1.0

    for i, (stage, count) in enumerate(zip(stages, counts)):
        y_center = -i * y_gap
        width = count / max_count 

        color = stage_colors.get(stage, '#CCCCCC')
        rect = mpatches.FancyBboxPatch(
            (-width / 2, y_center - bar_height / 2), width, bar_height,
            boxstyle="round,pad=0.02", facecolor=color, edgecolor='white',
            linewidth=2, alpha=0.9,
        )
        ax.add_patch(rect)

        retention = count / total_count * 100
        label = stage_labels.get(stage, stage.capitalize())
        ax.text(0, y_center, f"{label}\n{count} structures ({retention:.1f}%)",
                ha='center', va='center', fontsize=12, fontweight='bold',
                color='white' if count / max_count > 0.3 else 'black')

        if i < n_stages - 1:
            next_width = counts[i + 1] / max_count
            y_bot = y_center - bar_height / 2
            y_next_top = -(i + 1) * y_gap + bar_height / 2

            trap_x = [
                -width / 2, width / 2,
                next_width / 2, -next_width / 2,
            ]
            trap_y = [
                y_bot, y_bot,
                y_next_top, y_next_top,
            ]
            ax.fill(trap_x, trap_y, color=color, alpha=0.15, edgecolor='none')

    if len(counts) >= 2:
        overall = counts[-1] / total_count * 100
        ax.text(0, -(n_stages - 1) * y_gap - bar_height / 2 - 0.35,
                f"Overall retention: {overall:.1f}%",
                ha='center', va='top', fontsize=12, fontstyle='italic', color='#333333')

    margin = 0.15
    ax.set_xlim(-0.5 - margin, 0.5 + margin)
    ax.set_ylim(-(n_stages - 1) * y_gap - bar_height / 2 - 0.6,
                bar_height / 2 + 0.3)
    ax.axis('off')

    fig.set_facecolor('white')
    plt.tight_layout()
    os.makedirs(os.path.dirname(os.path.abspath(output_path)), exist_ok=True)
    plt.savefig(output_path, dpi=dpi, bbox_inches='tight', transparent=True, edgecolor='none')
    plt.close(fig)
    print(f"[viz2] Saved: {output_path}")

# --------------------------------------------------------------------------
# generate_report
# --------------------------------------------------------------------------

def generate_report(cif_dict, output_path, sg_mapping=None):
    """
    Generate a plain-text summary report ``viz2_report.txt``.

    Args:
        cif_dict: ``{'total': [paths], ...}``
        output_path: Path for the report file.
        sg_mapping: Optional dict mapping cif_path -> (init_sg, relaxed_sg).
    """
    lines = [
        "=" * 60,
        "viz2 Report",
        "=" * 60,
        f"Date: {datetime.datetime.now().strftime('%Y-%m-%d %H:%M:%S')}",
        "",
        "--- Stage Statistics ---",
    ]

    stage_order = ['total', 'selected', 'relaxed']
    total_n = len(cif_dict.get('total', []))
    if total_n == 0:
        for s in stage_order:
            paths = cif_dict.get(s, [])
            if paths:
                total_n = len(paths)
                break

    for stage in stage_order:
        paths = cif_dict.get(stage, [])
        if not paths:
            continue
        n = len(paths)
        pct = (n / total_n * 100) if total_n > 0 else 0
        lines.append(f"  {stage:>10s}: {n:6d} structures  ({pct:5.1f}%)")

    if sg_mapping:
        lines.append("")
        lines.append("--- Space Group Changes ---")
        kept = sum(1 for (i, r) in sg_mapping.values() if str(i) == str(r))
        changed = len(sg_mapping) - kept
        lines.append(f"  Kept original SG : {kept}")
        lines.append(f"  Changed SG       : {changed}")
        if sg_mapping:
            pct_kept = kept / len(sg_mapping) * 100
            lines.append(f"  Retention rate   : {pct_kept:.1f}%")

    lines.append("")
    lines.append("=" * 60)

    os.makedirs(os.path.dirname(os.path.abspath(output_path)), exist_ok=True)
    with open(output_path, 'w', encoding='utf-8') as fh:
        fh.write('\n'.join(lines) + '\n')
    print(f"[viz2] Saved report: {output_path}")

# --------------------------------------------------------------------------
# plot_violin_energy
# --------------------------------------------------------------------------

def plot_violin_energy(cif_paths_relaxed, output_path,
                       symprec=0.1, dpi=300, ignore_p1=False,
                       workers=1, top_n=20, energy_data_cache=None):
    """
    Draw a violin plot showing energy_per_atom distribution grouped by space group.

    Args:
        cif_paths_relaxed: list of relaxed CIF file paths.
        output_path: Output PNG path.
        symprec: Symmetry precision for spglib.
        dpi: Figure DPI.
        ignore_p1: If True, exclude P1 (SG 1) from the plot.
        workers: Number of parallel workers (1 = serial).
        top_n: Only show the top-N most populated space groups (default: 20).
        energy_data_cache: Pre-collected energy data dict (from _collect_energy_data).
              If None, energy data will be collected inside this function.
    """
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    from tqdm import tqdm

    energy_data = energy_data_cache if energy_data_cache is not None else _collect_energy_data(cif_paths_relaxed, workers=workers)
    if not energy_data:
        print("[viz2] Warning: no energy data found, skipping violin plot")
        return

    sg_map = {}  
    paths_with_energy = [p for p in cif_paths_relaxed if p in energy_data]
    if not paths_with_energy:
        print("[viz2] Warning: no CIF files with energy data, skipping violin plot")
        return

    if workers > 1 and len(paths_with_energy) > 1:
        tasks = [(p, symprec) for p in paths_with_energy]
        with ProcessPoolExecutor(max_workers=workers) as pool:
            results = list(tqdm(
                pool.map(_analyse_sg_worker, tasks,
                         chunksize=max(1, len(tasks) // workers // 4)),
                total=len(tasks), desc="[viz2] Analysing space groups (violin)"))
        for cif_path, _init_sg, rel_sym, rel_num in results:
            sg_map[cif_path] = (rel_sym, rel_num)
    else:
        for cif_path in tqdm(paths_with_energy, desc="[viz2] Analysing space groups (violin)"):
            rel_sym, rel_num = _identify_sg_from_structure(cif_path, symprec=symprec)
            sg_map[cif_path] = (rel_sym, rel_num)

    sg_energies = defaultdict(list)  
    for cif_path in paths_with_energy:
        if cif_path not in sg_map:
            continue
        _rel_sym, rel_num = sg_map[cif_path]
        epa = energy_data[cif_path].get('energy_per_atom')
        if epa is None:
            continue
        sg_energies[rel_num].append(epa)

    if ignore_p1 and 1 in sg_energies:
        del sg_energies[1]

    if not sg_energies:
        print("[viz2] Warning: no data remaining for violin plot")
        return

    sorted_by_count = sorted(sg_energies.items(), key=lambda x: len(x[1]), reverse=True)
    selected = sorted_by_count[:top_n]
    selected.sort(key=lambda x: x[0])  # sort by SG number

    sg_labels = [f"SG {sg}" for sg, _ in selected]
    sg_values = [vals for _, vals in selected]
    sg_counts = [len(vals) for vals in sg_values]

    print(f"[viz2] Violin plot: {len(selected)} space groups, "
          f"{sum(sg_counts)} structures total")

    n_sg = len(selected)
    fig_w = max(10, n_sg * 0.6)
    fig, ax = plt.subplots(figsize=(fig_w, 6))

    positions = list(range(n_sg))
    cmap = plt.get_cmap('Pastel2', n_sg)

    all_values = [v for vals in sg_values for v in vals]
    overall_median = float(np.median(all_values))
    ax.axhline(y=overall_median, color='#888888', linestyle='--', linewidth=0.8,
               label=f'Overall median ({overall_median:.3f})', zorder=1)

    rng = np.random.default_rng(42)

    for i, ((_sg_num, vals), count) in enumerate(zip(selected, sg_counts)):
        if len(vals) < 2:
            ax.scatter([i], vals, s=20, color=cmap(i), edgecolors='gray',
                       linewidths=0.5, zorder=4)
        else:
            parts = ax.violinplot([vals], positions=[i],
                                  showmeans=True, showmedians=True,
                                  widths=0.7)
            for pc in parts['bodies']:
                pc.set_facecolor(cmap(i))
                pc.set_edgecolor('gray')
                pc.set_alpha(0.7)
            for key in ('cmeans', 'cmedians', 'cbars', 'cmins', 'cmaxes'):
                if key in parts:
                    parts[key].set_edgecolor('gray')
                    parts[key].set_linewidth(0.8)

        jitter = rng.uniform(-0.15, 0.15, len(vals))
        ax.scatter(np.array([i] * len(vals)) + jitter, vals,
                   s=3, alpha=0.3, color='gray', zorder=3)

        y_top = max(vals)
        ax.text(i, y_top, f"n={count}", ha='center', va='bottom',
                fontsize=7, color='#555555')

    ax.set_xticks(positions)
    ax.set_xticklabels(sg_labels, rotation=45, ha='right', fontweight='bold')
    ax.set_ylabel('Energy (eV/atom)', fontweight='bold')
    ax.set_xlabel('Space Group', fontweight='bold')
    ax.legend(loc='upper right', fontsize=8)

    fig.tight_layout()
    os.makedirs(os.path.dirname(os.path.abspath(output_path)), exist_ok=True)
    fig.savefig(output_path, dpi=dpi, bbox_inches='tight', transparent=True)
    plt.close(fig)
    print(f"[viz2] Saved: {output_path}")

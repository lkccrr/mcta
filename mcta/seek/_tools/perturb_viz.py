"""PT (perturbation) visualization: space-group Sankey, energy violin, RDF comparison.

Ported from GEWUM ``src/PTworkflows/viz_pt.py``.

Expected PT directory structure::

    work_dir/
    |-- *.cif                   # initial / perturbed CIF files
    |-- relaxed/                # relaxed structures (*_relaxed.cif)
    |   `-- bond_mis/           # excluded (short bonds)
    |-- energy_results.csv      # 4-col energy data
    `-- 0_final_result_tot.txt  # 6-col final result

CLI entry::

    python -m mcta.seek._tools.perturb_viz --cif-dir . --plot all
"""
from __future__ import annotations

import argparse
import csv
import datetime
import os
import sys
from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.colors import LinearSegmentedColormap
import numpy as np

try:
    from tqdm import tqdm as _tqdm
except ImportError:  # pragma: no cover - tqdm is optional
    def _tqdm(iterable, **kwargs):  # noqa: ARG001
        return iterable


# ---------------------------------------------------------------------------
# CIF collection
# ---------------------------------------------------------------------------

_EXCLUDED_DIRS = {"relaxed", "bond_mis", "supercell_structures",
                  "relaxed_symmetry", "error_str", "0_cif"}


def _find_initial_cifs(directory):
    """Root-level CIFs plus one-level non-excluded subdirectories."""
    cif_files = []
    for f in sorted(os.listdir(directory)):
        if f.endswith(".cif"):
            cif_files.append(os.path.join(directory, f))
    for sub in sorted(os.listdir(directory)):
        sub_path = os.path.join(directory, sub)
        if os.path.isdir(sub_path) and sub not in _EXCLUDED_DIRS:
            for f in sorted(os.listdir(sub_path)):
                if f.endswith(".cif"):
                    cif_files.append(os.path.join(sub_path, f))
    return sorted(cif_files)


def _find_relaxed_cifs(directory):
    """CIFs in ``relaxed/`` (excluding nested ``bond_mis/``)."""
    relaxed_dir = os.path.join(directory, "relaxed")
    if not os.path.isdir(relaxed_dir):
        return []
    return sorted(
        os.path.join(relaxed_dir, f) for f in os.listdir(relaxed_dir)
        if f.endswith(".cif") and os.path.isfile(os.path.join(relaxed_dir, f))
    )


def _collect_cifs(cif_dirs):
    """Collect initial and relaxed CIFs from one or more PT work directories."""
    initial_all, relaxed_all = [], []
    for cif_dir in cif_dirs:
        print(f"[PT-viz] Scanning directory: {cif_dir}")
        initial = _find_initial_cifs(cif_dir)
        relaxed = _find_relaxed_cifs(cif_dir)
        print(f"[PT-viz]   Initial CIFs: {len(initial)}")
        print(f"[PT-viz]   Relaxed CIFs: {len(relaxed)}")
        initial_all.extend(initial)
        relaxed_all.extend(relaxed)
    result = {}
    if initial_all:
        result["initial"] = initial_all
    if relaxed_all:
        result["relaxed"] = relaxed_all
    print("[PT-viz] --- Collection summary ---")
    for stage, paths in result.items():
        print(f"[PT-viz]   {stage}: {len(paths)} CIF files")
    return result


# ---------------------------------------------------------------------------
# Symmetry / energy data
# ---------------------------------------------------------------------------

def _identify_sg_from_structure(cif_path, symprec=0.1):
    """Return ``(symbol, number)`` for a CIF using spglib."""
    from pymatgen.core import Structure
    from pymatgen.symmetry.analyzer import SpacegroupAnalyzer

    try:
        from pymatgen.io.cif import CifParser
        struct = CifParser(cif_path).parse_structures(primitive=False)[0]
    except Exception:
        struct = Structure.from_file(cif_path)
    sga = SpacegroupAnalyzer(struct, symprec=symprec)
    return sga.get_space_group_symbol(), sga.get_space_group_number()


def _get_initial_sg(cif_path, energy_data_map=None):
    """Infer initial SG from energy table ``SG_ori`` or parent directory name."""
    if energy_data_map:
        base = Path(cif_path).stem
        match_key = base.replace("_relaxed", "")
        for key, data in energy_data_map.items():
            if match_key in key or key in match_key:
                sg = data.get("sg_ori", "")
                if sg and sg != "Unknown":
                    return sg
    work_dir = str(Path(cif_path).parent.parent)
    dir_name = os.path.basename(work_dir)
    return dir_name if dir_name.isdigit() else "unknown"


def _analyse_sg_worker(args):
    cif_path, symprec = args
    try:
        _, rel_num = _identify_sg_from_structure(cif_path, symprec=symprec)
        return cif_path, rel_num
    except Exception as e:
        print(f"[PT-viz] Warning: SG analysis failed for {os.path.basename(cif_path)}: {e}")
        return cif_path, 1


def _load_energy_data(cif_dirs):
    """Load ``0_final_result_tot.txt`` (6 col) or ``energy_results.csv`` (4 col)."""
    energy_data = {}
    for cif_dir in cif_dirs:
        result_file = os.path.join(cif_dir, "0_final_result_tot.txt")
        if os.path.isfile(result_file):
            print(f"[PT-viz] Loading energy data from: {result_file}")
            try:
                with open(result_file, "r", encoding="utf-8") as f:
                    reader = csv.reader(f)
                    next(reader, None)
                    for row in reader:
                        if len(row) < 6:
                            continue
                        base_name = row[1].strip()
                        energy_data[base_name] = {
                            "formula": row[0].strip(),
                            "total_energy": float(row[2].strip()),
                            "energy_per_atom": float(row[3].strip()),
                            "cif_path": row[4].strip(),
                            "sg_ori": row[5].strip(),
                        }
            except Exception as e:
                print(f"[PT-viz] Warning: failed to read {result_file}: {e}")
            continue
        csv_file = os.path.join(cif_dir, "energy_results.csv")
        if os.path.isfile(csv_file):
            print(f"[PT-viz] Loading energy data from: {csv_file}")
            try:
                with open(csv_file, "r", encoding="utf-8") as f:
                    reader = csv.reader(f)
                    next(reader, None)
                    for row in reader:
                        if len(row) < 4:
                            continue
                        base_name = row[0].strip()
                        energy_data[base_name] = {
                            "formula": "",
                            "total_energy": float(row[1].strip()),
                            "energy_per_atom": float(row[2].strip()),
                            "cif_path": row[3].strip(),
                            "sg_ori": os.path.basename(cif_dir),
                        }
            except Exception as e:
                print(f"[PT-viz] Warning: failed to read {csv_file}: {e}")
    print(f"[PT-viz] Energy data loaded: {len(energy_data)} entries")
    return energy_data


def _match_energy_for_cif(cif_path, energy_data):
    p = Path(cif_path)
    cif_stem = p.stem
    match_key = cif_stem.replace("_relaxed", "")
    if match_key in energy_data:
        return energy_data[match_key]
    for key, data in energy_data.items():
        if key in cif_stem or cif_stem in key or match_key in key or key in match_key:
            return data
    cif_resolved = str(p.resolve())
    for key, data in energy_data.items():
        try:
            if str(Path(data["cif_path"]).resolve()) == cif_resolved:
                return data
        except Exception:
            continue
    return None


def _sg_numbers(paths, symprec=0.1, workers=1, desc="Analysing space groups"):
    tasks = [(p, symprec) for p in paths]
    if workers > 1 and len(tasks) > 1:
        with ProcessPoolExecutor(max_workers=workers) as pool:
            results = list(_tqdm(pool.map(_analyse_sg_worker, tasks,
                                          chunksize=max(1, len(tasks) // workers // 4)),
                                 total=len(tasks), desc=f"[PT-viz] {desc}"))
        return dict(results)
    return {p: _analyse_sg_worker((p, symprec))[1]
            for p in _tqdm(paths, desc=f"[PT-viz] {desc}")}


# ---------------------------------------------------------------------------
# RDF
# ---------------------------------------------------------------------------

def _compute_rdf(structure, r_max=10.0, bin_size=0.1):
    n_bins = int(r_max / bin_size)
    r_values = np.linspace(bin_size / 2, r_max - bin_size / 2, n_bins)
    counts = np.zeros(n_bins)
    n_atoms = len(structure)
    rho = n_atoms / structure.volume if structure.volume > 0 else 0.0
    for site in structure:
        for neighbor in structure.get_neighbors(site, r=r_max):
            idx = int(neighbor.nn_distance / bin_size)
            if 0 <= idx < n_bins:
                counts[idx] += 1
    g_r = np.zeros(n_bins)
    for i in range(n_bins):
        r_in, r_out = i * bin_size, (i + 1) * bin_size
        shell_vol = (4 / 3) * np.pi * (r_out ** 3 - r_in ** 3)
        if shell_vol > 0 and rho > 0:
            g_r[i] = counts[i] / (n_atoms * rho * shell_vol)
    return r_values, g_r


def _compute_rdf_worker(args):
    path, r_max, bin_size = args
    try:
        from pymatgen.core import Structure
        r, gr = _compute_rdf(Structure.from_file(path), r_max=r_max, bin_size=bin_size)
        return r, gr, None
    except Exception as e:
        return None, None, f"{os.path.basename(path)}: {e}"


# ---------------------------------------------------------------------------
# Sankey helpers
# ---------------------------------------------------------------------------

def _cubic_bezier_y(x, y0, y1):
    t = x
    return y0 * (1 - t) ** 3 + y0 * 3 * t * (1 - t) ** 2 + y1 * 3 * t ** 2 * (1 - t) + y1 * t ** 3


def _merge_others(column_totals, column_nodes, min_fraction=0.01, min_keep=20):
    if len(column_nodes) <= 30:
        return column_nodes, set()
    total = sum(column_totals[n] for n in column_nodes)
    sorted_nodes = sorted(column_nodes, key=lambda n: column_totals[n], reverse=True)
    tiny_set, keep = set(), []
    for i, n in enumerate(sorted_nodes):
        if i < min_keep:
            keep.append(n)
        elif column_totals[n] / max(total, 1) < min_fraction:
            tiny_set.add(n)
        else:
            keep.append(n)
    return keep, tiny_set


def plot_sankey(cif_paths_relaxed, output_path, energy_data=None,
                symprec=0.1, dpi=300, ignore_p1=False, workers=1,
                cmap_left=None, cmap_right=None):
    """Space-group Sankey: initial SG -> relaxed SG."""
    if not cif_paths_relaxed:
        print("[PT-viz] Warning: no relaxed CIF files for Sankey diagram")
        return
    sg_map = _sg_numbers(cif_paths_relaxed, symprec=symprec, workers=workers)
    flows = [(f"SG {_get_initial_sg(p, energy_data)}", f"SG {sg_map[p]}")
             for p in cif_paths_relaxed]
    if ignore_p1:
        flows = [(l, r) for l, r in flows if r != "SG 1"]
        if not flows:
            print("[PT-viz] Warning: all flows lead to P1, nothing to display")
            return
    flow_counts = Counter(flows)
    left_totals, right_totals = defaultdict(int), defaultdict(int)
    for (l, r), cnt in flow_counts.items():
        left_totals[l] += cnt
        right_totals[r] += cnt

    others_label = "Others"
    left_keep, left_tiny = _merge_others(left_totals, sorted(left_totals, key=lambda k: -left_totals[k]))
    right_keep, right_tiny = _merge_others(right_totals, sorted(right_totals, key=lambda k: -right_totals[k]))
    new_flows = defaultdict(int)
    for (lf, rf), cnt in flow_counts.items():
        new_flows[(others_label if lf in left_tiny else lf,
                   others_label if rf in right_tiny else rf)] += cnt
    top_flows = list(new_flows.items())
    left_totals, right_totals = defaultdict(int), defaultdict(int)
    for (lf, rf), cnt in top_flows:
        left_totals[lf] += cnt
        right_totals[rf] += cnt

    def _ordered_nodes(totals):
        nodes = sorted([n for n in totals if n != others_label], key=lambda k: -totals[k])
        if others_label in totals:
            nodes.append(others_label)
        return nodes

    left_nodes, right_nodes = _ordered_nodes(left_totals), _ordered_nodes(right_totals)
    total_max = max(sum(left_totals.values()), sum(right_totals.values()), 1)

    gap, bar_w, x_left, x_right = 0.008, 0.06, 0.0, 0.6

    def _compute_positions(nodes, totals):
        positions, cursor = {}, 0.0
        for node in nodes:
            frac = totals[node] / total_max * (1 - gap * (len(nodes) - 1))
            positions[node] = (cursor, cursor + frac)
            cursor += frac + gap
        return positions

    left_pos, right_pos = _compute_positions(left_nodes, left_totals), _compute_positions(right_nodes, right_totals)
    cmap_l = plt.get_cmap(cmap_left) if cmap_left else LinearSegmentedColormap.from_list("left_pink_blue", ["#F3C1D3", "#A8D8EA"])
    cmap_r = plt.get_cmap(cmap_right) if cmap_right else LinearSegmentedColormap.from_list("right_blue_pink", ["#A8D8EA", "#F3C1D3"])

    def _node_colors(nodes, cmap):
        non_others = [n for n in nodes if n != others_label]
        colors = {n: cmap(i / max(len(non_others) - 1, 1)) for i, n in enumerate(non_others)}
        if others_label in nodes:
            colors[others_label] = (0.85, 0.85, 0.85, 1.0)
        return colors

    left_colors, right_colors = _node_colors(left_nodes, cmap_l), _node_colors(right_nodes, cmap_r)
    n_max_nodes = max(len(left_nodes), len(right_nodes))
    fig, ax = plt.subplots(figsize=(10, max(8, n_max_nodes * 0.35)))
    fontsize = max(6, min(9, 200 // max(n_max_nodes, 1)))

    for node in left_nodes:
        y0, y1 = left_pos[node]
        ax.barh(y=(y0 + y1) / 2, width=bar_w, height=y1 - y0,
                left=x_left, color=left_colors[node], edgecolor="white", linewidth=0.5)
        name = node[3:] if node.startswith("SG ") else node
        ax.text(x_left - 0.01, (y0 + y1) / 2, f"{name}:{left_totals[node]}",
                ha="right", va="center", fontsize=fontsize, fontweight="bold")
    for node in right_nodes:
        y0, y1 = right_pos[node]
        ax.barh(y=(y0 + y1) / 2, width=bar_w, height=y1 - y0,
                left=x_right, color=right_colors[node], edgecolor="white", linewidth=0.5)
        name = node[3:] if node.startswith("SG ") else node
        ax.text(x_right + bar_w + 0.01, (y0 + y1) / 2, f"{name}:{right_totals[node]}",
                ha="left", va="center", fontsize=fontsize, fontweight="bold")

    left_cursor = {n: left_pos[n][0] for n in left_nodes}
    right_cursor = {n: right_pos[n][0] for n in right_nodes}
    t = np.linspace(0, 1, 200)
    s = 3 * t ** 2 - 2 * t ** 3
    x_draw = (x_left + bar_w) + t * (x_right - x_left - bar_w)
    for (l_node, r_node), cnt in sorted(top_flows, key=lambda x: -x[1]):
        if l_node not in left_pos or r_node not in right_pos:
            continue
        frac = cnt / total_max * (1 - gap * (n_max_nodes - 1))
        l_y0, l_y1 = left_cursor[l_node], left_cursor[l_node] + frac
        left_cursor[l_node] = l_y1
        r_y0, r_y1 = right_cursor[r_node], right_cursor[r_node] + frac
        right_cursor[r_node] = r_y1
        ax.fill_between(x_draw, l_y0 + s * (r_y0 - l_y0), l_y1 + s * (r_y1 - l_y1),
                        alpha=0.35, color=left_colors[l_node], edgecolor="none")

    ax.set_xlim(-0.15, x_right + bar_w + 0.15)
    y_max = max([p[1] for p in left_pos.values()] + [p[1] for p in right_pos.values()] + [1])
    ax.set_ylim(-0.05, y_max + 0.05)
    ax.invert_yaxis()
    ax.axis("off")
    ax.text(x_left + bar_w / 2, -0.03, "Initial", ha="center", va="bottom", fontsize=12, fontweight="bold")
    ax.text(x_right + bar_w / 2, -0.03, "Relaxed", ha="center", va="bottom", fontsize=12, fontweight="bold")
    fig.set_facecolor("white")
    plt.tight_layout()
    os.makedirs(os.path.dirname(os.path.abspath(output_path)), exist_ok=True)
    plt.savefig(output_path, dpi=dpi, bbox_inches="tight", facecolor="white", edgecolor="none")
    plt.close(fig)
    print(f"[PT-viz] Saved: {output_path}")


def plot_violin_energy(cif_paths_relaxed, output_path, energy_data=None,
                       symprec=0.1, dpi=300, ignore_p1=False, workers=1, top_n=20):
    """Energy-per-atom violin plot grouped by relaxed space group."""
    if not cif_paths_relaxed or not energy_data:
        print("[PT-viz] Warning: no relaxed CIFs or energy data for violin plot")
        return
    cif_energy_map = {}
    for cif_path in cif_paths_relaxed:
        matched = _match_energy_for_cif(cif_path, energy_data)
        if matched and matched.get("energy_per_atom") is not None:
            cif_energy_map[cif_path] = matched["energy_per_atom"]
    if not cif_energy_map:
        print("[PT-viz] Warning: no energy data matched to relaxed CIFs, skipping violin")
        return
    paths = list(cif_energy_map)
    print(f"[PT-viz] Matched energy for {len(paths)} / {len(cif_paths_relaxed)} relaxed CIFs")
    sg_map = _sg_numbers(paths, symprec=symprec, workers=workers, desc="Analysing space groups (violin)")
    sg_energies = defaultdict(list)
    for cif_path in paths:
        sg_energies[sg_map[cif_path]].append(cif_energy_map[cif_path])
    if ignore_p1:
        sg_energies.pop(1, None)
    if not sg_energies:
        return
    selected = sorted(sorted(sg_energies.items(), key=lambda x: len(x[1]), reverse=True)[:top_n],
                      key=lambda x: x[0])
    sg_labels = [f"SG {sg}" for sg, _ in selected]
    sg_values = [vals for _, vals in selected]
    sg_counts = [len(vals) for vals in sg_values]
    print(f"[PT-viz] Violin plot: {len(selected)} space groups, {sum(sg_counts)} structures total")
    fig, ax = plt.subplots(figsize=(max(10, len(selected) * 0.6), 6))
    cmap = plt.get_cmap("Pastel2", len(selected))
    all_values = [v for vals in sg_values for v in vals]
    overall_median = float(np.median(all_values))
    ax.axhline(y=overall_median, color="#888888", linestyle="--", linewidth=0.8,
               label=f"Overall median ({overall_median:.3f})", zorder=1)
    rng = np.random.default_rng(42)
    for i, ((_, vals), count) in enumerate(zip(selected, sg_counts)):
        if len(vals) < 2:
            ax.scatter([i], vals, s=20, color=cmap(i), edgecolors="gray", linewidths=0.5, zorder=4)
        else:
            parts = ax.violinplot([vals], positions=[i], showmeans=True, showmedians=True, widths=0.7)
            for pc in parts["bodies"]:
                pc.set_facecolor(cmap(i))
                pc.set_edgecolor("gray")
                pc.set_alpha(0.7)
            for key in ("cmeans", "cmedians", "cbars", "cmins", "cmaxes"):
                if key in parts:
                    parts[key].set_edgecolor("gray")
                    parts[key].set_linewidth(0.8)
        ax.scatter(np.array([i] * len(vals)) + rng.uniform(-0.15, 0.15, len(vals)),
                   vals, s=3, alpha=0.3, color="gray", zorder=3)
        ax.text(i, max(vals), f"n={count}", ha="center", va="bottom", fontsize=7, color="#555555")
    ax.set_xticks(list(range(len(selected))))
    ax.set_xticklabels(sg_labels, rotation=45, ha="right", fontweight="bold")
    ax.set_ylabel("Energy (eV/atom)", fontweight="bold")
    ax.set_xlabel("Space Group", fontweight="bold")
    ax.legend(loc="upper right", fontsize=8)
    fig.tight_layout()
    os.makedirs(os.path.dirname(os.path.abspath(output_path)), exist_ok=True)
    fig.savefig(output_path, dpi=dpi, bbox_inches="tight")
    plt.close(fig)
    print(f"[PT-viz] Saved: {output_path}")


def plot_rdf_comparison(cif_dict, output_path, r_max=10.0, bin_size=0.1,
                        max_structures=200, dpi=300, workers=1):
    """Average RDF comparison between initial and relaxed structures."""
    stage_colors = {"initial": "#AAAAAA", "relaxed": "#4ECDC4"}
    fig, ax = plt.subplots(figsize=(10, 6))
    has_data = False
    for stage in ("initial", "relaxed"):
        paths = cif_dict.get(stage, [])
        if not paths:
            continue
        if len(paths) > max_structures:
            paths = list(np.random.default_rng(42).choice(paths, size=max_structures, replace=False))
        all_gr, r_vals = [], None
        if workers > 1 and len(paths) > 1:
            tasks = [(p, r_max, bin_size) for p in paths]
            with ProcessPoolExecutor(max_workers=workers) as pool:
                results = list(_tqdm(pool.map(_compute_rdf_worker, tasks,
                                              chunksize=max(1, len(tasks) // workers // 4)),
                                     total=len(tasks), desc=f"[PT-viz] RDF {stage}"))
            for r, gr, err in results:
                if err is not None:
                    print(f"[PT-viz] Warning: skipping {err}")
                else:
                    all_gr.append(gr)
                    if r_vals is None:
                        r_vals = r
        else:
            from pymatgen.core import Structure
            for p in _tqdm(paths, desc=f"[PT-viz] RDF {stage}"):
                try:
                    r, gr = _compute_rdf(Structure.from_file(p), r_max=r_max, bin_size=bin_size)
                    all_gr.append(gr)
                    if r_vals is None:
                        r_vals = r
                except Exception as e:
                    print(f"[PT-viz] Warning: skipping {os.path.basename(p)}: {e}")
        if not all_gr:
            continue
        gr_array = np.array(all_gr)
        mean_gr, std_gr = gr_array.mean(axis=0), gr_array.std(axis=0)
        color = stage_colors.get(stage, "#999999")
        ax.plot(r_vals, mean_gr, color=color, linewidth=1.8, label=f"{stage.capitalize()} (n={len(all_gr)})")
        ax.fill_between(r_vals, mean_gr - std_gr, mean_gr + std_gr, color=color, alpha=0.2)
        if len(mean_gr) > 2:
            peak_idx = int(np.argmax(mean_gr[1:])) + 1
            ax.annotate(f"{r_vals[peak_idx]:.2f} Å", xy=(r_vals[peak_idx], mean_gr[peak_idx]),
                        fontsize=9, ha="center", va="bottom", color=color, fontweight="bold")
        has_data = True
    if not has_data:
        print("[PT-viz] Warning: no RDF data to plot")
        plt.close(fig)
        return
    ax.set_xlabel(r"$r$ ($\mathrm{\AA}$)", fontsize=13)
    ax.set_ylabel(r"$g(r)$", fontsize=13)
    ax.set_xlim(left=0)
    ax.legend(fontsize=11, framealpha=0.9)
    ax.tick_params(labelsize=11)
    for spine in ax.spines.values():
        spine.set_linewidth(0.5)
    fig.set_facecolor("white")
    plt.tight_layout()
    os.makedirs(os.path.dirname(os.path.abspath(output_path)), exist_ok=True)
    plt.savefig(output_path, dpi=dpi, bbox_inches="tight", facecolor="white", edgecolor="none")
    plt.close(fig)
    print(f"[PT-viz] Saved: {output_path}")


def generate_report(cif_dict, energy_data, output_path):
    """Write a plain-text summary report."""
    lines = ["=" * 60, "GEWUM PT Visualization Report", "=" * 60,
             f"Date: {datetime.datetime.now().strftime('%Y-%m-%d %H:%M:%S')}", "",
             "--- Dataset Statistics ---"]
    for stage, paths in cif_dict.items():
        lines.append(f"  {stage}: {len(paths)} CIF files")
    lines.append(f"  Energy entries: {len(energy_data)}")
    lines.append("")
    lines.append("--- Output Files ---")
    output_dir = os.path.dirname(output_path)
    if os.path.isdir(output_dir):
        for fname in sorted(os.listdir(output_dir)):
            fpath = os.path.join(output_dir, fname)
            if os.path.isfile(fpath):
                lines.append(f"  {fname}  ({os.path.getsize(fpath) / 1024:.1f} KB)")
    lines.append("=" * 60)
    with open(output_path, "w", encoding="utf-8") as fh:
        fh.write("\n".join(lines) + "\n")
    print(f"[PT-viz] Report saved: {output_path}")


# ---------------------------------------------------------------------------
# Unified entry point
# ---------------------------------------------------------------------------

def cmd_perturb_viz(cif_dir: str | list[str], out: str = "viz_pt_output", *,
                    plot: str = "all", symprec: float = 0.1,
                    rdf_rmax: float = 10.0, rdf_bin: float = 0.1,
                    max_structures: int = 200, ignore_p1: bool = False,
                    violin_top_n: int = 20, dpi: int = 300,
                    workers: int = 1, font_family: str = "sans-serif",
                    font_size: int | None = None,
                    cmap_left: str | None = None, cmap_right: str | None = None) -> int:
    """Generate GEWUM PT visualizations (Sankey / violin / RDF) into ``out``."""
    matplotlib.rcParams["font.family"] = "sans-serif"
    matplotlib.rcParams["font.sans-serif"] = [font_family] + matplotlib.rcParams["font.sans-serif"]
    if font_size is not None:
        matplotlib.rcParams["font.size"] = font_size
    cif_dirs = [cif_dir] if isinstance(cif_dir, str) else list(cif_dir)
    os.makedirs(out, exist_ok=True)
    cif_dict = _collect_cifs(cif_dirs)
    if not cif_dict:
        print("[PT-viz] Error: no CIF files found in any provided directory.", file=sys.stderr)
        return 1
    energy_data = _load_energy_data(cif_dirs)
    relaxed = cif_dict.get("relaxed", [])
    if plot in ("all", "sankey"):
        if relaxed:
            plot_sankey(relaxed, os.path.join(out, "sankey_spacegroup.png"),
                        energy_data=energy_data, symprec=symprec, dpi=dpi,
                        ignore_p1=ignore_p1, workers=workers,
                        cmap_left=cmap_left, cmap_right=cmap_right)
        else:
            print("[PT-viz] Skipping Sankey: no relaxed structures found")
    if plot in ("all", "violin"):
        if relaxed:
            plot_violin_energy(relaxed, os.path.join(out, "violin_energy.png"),
                               energy_data=energy_data, symprec=symprec, dpi=dpi,
                               ignore_p1=ignore_p1, workers=workers, top_n=violin_top_n)
        else:
            print("[PT-viz] Skipping Violin: no relaxed structures found")
    if plot in ("all", "rdf"):
        plot_rdf_comparison(cif_dict, os.path.join(out, "rdf_comparison.png"),
                            r_max=rdf_rmax, bin_size=rdf_bin,
                            max_structures=max_structures, dpi=dpi, workers=workers)
    generate_report(cif_dict, energy_data, os.path.join(out, "viz_pt_report.txt"))
    print(f"[PT-viz] All outputs written to {os.path.abspath(out)}")
    plt.close("all")
    return 0


def _build_parser():
    p = argparse.ArgumentParser(
        prog="python -m mcta.seek._tools.perturb_viz",
        description="PT visualization: space-group Sankey, energy violin, RDF comparison",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""Examples:
  python -m mcta.seek._tools.perturb_viz --cif-dir .
  python -m mcta.seek._tools.perturb_viz --cif-dir . --plot sankey --ignore-p1
  python -m mcta.seek._tools.perturb_viz --cif-dir ./dir1 ./dir2 --plot rdf
""",
    )
    p.add_argument("--cif-dir", nargs="+", required=True, help="one or more PT work directories")
    p.add_argument("--plot", choices=["all", "sankey", "violin", "rdf"], default="all",
                   help="which plot(s) to generate (default: all)")
    p.add_argument("--symprec", type=float, default=0.1, help="spglib symmetry precision (default: 0.1)")
    p.add_argument("--rdf-rmax", type=float, default=10.0, help="RDF max radius in Angstrom (default: 10.0)")
    p.add_argument("--rdf-bin", type=float, default=0.1, help="RDF bin size in Angstrom (default: 0.1)")
    p.add_argument("--max-structures", type=int, default=200, help="max structures per RDF stage (default: 200)")
    p.add_argument("--ignore-p1", action="store_true", help="exclude P1 (SG 1) from Sankey and violin")
    p.add_argument("--violin-top-count", type=int, default=20, help="top-N space groups in violin (default: 20)")
    p.add_argument("--sankey-cmap-left", default=None, help="colormap for initial SG column")
    p.add_argument("--sankey-cmap-right", default=None, help="colormap for relaxed SG column")
    p.add_argument("-o", "--out-dir", default="viz_pt_output", help="output directory (default: ./viz_pt_output)")
    p.add_argument("--dpi", type=int, default=300, help="figure DPI (default: 300)")
    p.add_argument("--font-family", default="sans-serif", help="font family (default: sans-serif)")
    p.add_argument("--font-size", type=int, default=None, help="global font size")
    p.add_argument("--workers", type=int, default=min(os.cpu_count() or 4, 4),
                   help="parallel workers (default: min(cpu_count, 4))")
    return p


def main(argv=None) -> int:
    args = _build_parser().parse_args(argv)
    return cmd_perturb_viz(
        args.cif_dir, out=args.out_dir, plot=args.plot, symprec=args.symprec,
        rdf_rmax=args.rdf_rmax, rdf_bin=args.rdf_bin,
        max_structures=args.max_structures, ignore_p1=args.ignore_p1,
        violin_top_n=args.violin_top_count, dpi=args.dpi, workers=args.workers,
        font_family=args.font_family, font_size=args.font_size,
        cmap_left=args.sankey_cmap_left, cmap_right=args.sankey_cmap_right,
    )


if __name__ == "__main__":
    sys.exit(main())

"""空间群转移 Chord 图（mcta.seek._viz 子模块）。"""
from __future__ import annotations

from .common import os, Counter, defaultdict, ProcessPoolExecutor, np
from .evolution_data import (
    _analyse_sg_worker, _extract_sg_from_path, _identify_sg_from_structure,
)
from .sankey import _fmt_label


def _sg_sort_key(label):
    """Extract numeric space group number from 'SG xxx' label for sorting."""
    try:
        return int(label.replace("SG ", ""))
    except (ValueError, AttributeError):
        return 9999  

# --------------------------------------------------------------------------
# plot_chord
# --------------------------------------------------------------------------

def plot_chord(cif_paths_relaxed, output_path, symprec=0.1, top_n=15, dpi=300, ignore_p1=False, workers=1):
    """
    Draw a chord diagram showing space group flow between initial and relaxed states.

    Nodes (space groups) are arranged on a circle. Ribbons connect nodes
    that have flow between them, with width proportional to count.

    Args:
        cif_paths_relaxed: list of relaxed CIF file paths.
        output_path: Output PNG path.
        symprec: Symmetry precision.
        top_n: Show only the top-N flows.
        dpi: Figure DPI.
        ignore_p1: Exclude flows where relaxed SG is P1.
        workers: Number of parallel workers (1 = serial).
    """
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    import matplotlib.patches as mpatches
    import matplotlib.path as mpath
    import matplotlib.cm as cm
    from tqdm import tqdm

    flows = []
    if workers > 1 and len(cif_paths_relaxed) > 1:
        tasks = [(p, symprec) for p in cif_paths_relaxed]
        with ProcessPoolExecutor(max_workers=workers) as pool:
            results = list(tqdm(
                pool.map(_analyse_sg_worker, tasks,
                         chunksize=max(1, len(tasks) // workers // 4)),
                total=len(tasks), desc="[viz2] Analysing space groups (chord)"))
        for cif_path, init_sg, rel_sym, rel_num in results:
            flows.append((f"SG {init_sg}", f"SG {rel_num}"))
    else:
        for cif_path in tqdm(cif_paths_relaxed, desc="[viz2] Analysing space groups (chord)"):
            init_sg = _extract_sg_from_path(cif_path)
            rel_sym, rel_num = _identify_sg_from_structure(cif_path, symprec=symprec)
            init_label = f"SG {init_sg}"
            rel_label = f"SG {rel_num}"
            flows.append((init_label, rel_label))

    if ignore_p1:
        flows = [(l, r) for l, r in flows if r != "SG 1"]
        if not flows:
            print("[viz2] Warning: all flows lead to P1, nothing to display with --ignore-p1")
            return

    if not flows:
        print("[viz2] Warning: no valid flows for chord diagram")
        return

    flow_counts = Counter(flows)
    top_flows = flow_counts.most_common(top_n)

    node_flow = defaultdict(int)  
    for (l, r), cnt in top_flows:
        node_flow[l] += cnt
        node_flow[r] += cnt

    nodes = sorted(node_flow.keys(), key=lambda k: _sg_sort_key(k))
    n_nodes = len(nodes)

    if n_nodes == 0:
        print("[viz2] Warning: no nodes for chord diagram")
        return

    node_colors = {n: cm.tab20(i / max(n_nodes, 1)) for i, n in enumerate(nodes)}

    total_flow = sum(node_flow[n] for n in nodes)
    gap_deg = 1.5  
    total_gap = gap_deg * n_nodes
    available_deg = 360.0 - total_gap
    if available_deg < 10:
        gap_deg = 0.5
        total_gap = gap_deg * n_nodes
        available_deg = 360.0 - total_gap

    node_arc_start = {}
    node_arc_end = {}
    angle = 0.0
    for n in nodes:
        span = (node_flow[n] / total_flow) * available_deg
        node_arc_start[n] = np.radians(angle)
        node_arc_end[n] = np.radians(angle + span)
        angle += span + gap_deg

    node_cursor = {n: node_arc_start[n] for n in nodes}

    radius = 1.0

    def _angle_to_xy(theta, r=radius):
        return r * np.cos(theta), r * np.sin(theta)

    def _arc_points(theta0, theta1, r=radius, n_pts=50):
        angles = np.linspace(theta0, theta1, n_pts)
        return np.column_stack([r * np.cos(angles), r * np.sin(angles)])

    fig, ax = plt.subplots(figsize=(10, 10))
    ax.set_aspect('equal')

    arc_width = 0.08
    for n in nodes:
        theta0 = node_arc_start[n]
        theta1 = node_arc_end[n]
        deg0 = np.degrees(theta0)
        deg1 = np.degrees(theta1)
        wedge = mpatches.Wedge(
            (0, 0), radius, deg0, deg1,
            width=arc_width,
            facecolor=node_colors[n],
            edgecolor='white',
            linewidth=0.5,
        )
        ax.add_patch(wedge)

    inner_r = radius - arc_width  

    for (l_node, r_node), cnt in top_flows:
        if l_node not in node_flow or r_node not in node_flow:
            continue

        l_span = (cnt / total_flow) * available_deg
        r_span = (cnt / total_flow) * available_deg
        l_theta0 = node_cursor[l_node]
        l_theta1 = l_theta0 + np.radians(l_span)
        node_cursor[l_node] = l_theta1

        r_theta0 = node_cursor[r_node]
        r_theta1 = r_theta0 + np.radians(r_span)
        node_cursor[r_node] = r_theta1


        src_arc = _arc_points(l_theta0, l_theta1, r=inner_r, n_pts=30)
        dst_arc = _arc_points(r_theta0, r_theta1, r=inner_r, n_pts=30)

        verts = []
        codes = []

        for i, pt in enumerate(src_arc):
            verts.append(pt)
            codes.append(mpath.Path.MOVETO if i == 0 else mpath.Path.LINETO)

        verts.append((0, 0))
        codes.append(mpath.Path.CURVE3)
        verts.append(dst_arc[0])
        codes.append(mpath.Path.CURVE3)

        for pt in dst_arc:
            verts.append(pt)
            codes.append(mpath.Path.LINETO)

        verts.append((0, 0))
        codes.append(mpath.Path.CURVE3)
        verts.append(src_arc[0])
        codes.append(mpath.Path.CURVE3)

        verts.append(src_arc[0])
        codes.append(mpath.Path.CLOSEPOLY)

        path = mpath.Path(verts, codes)
        patch = mpatches.PathPatch(
            path,
            facecolor=node_colors[l_node],
            edgecolor='none',
            alpha=0.5,
        )
        ax.add_patch(patch)

    label_r = radius + 0.06
    fontsize = 9 if n_nodes <= 15 else 7 if n_nodes <= 25 else 5
    for n in nodes:
        mid_angle = (node_arc_start[n] + node_arc_end[n]) / 2
        x, y = _angle_to_xy(mid_angle, r=label_r)
        deg = np.degrees(mid_angle) % 360

        if 90 < deg < 270:
            rotation = deg + 180
            ha = 'right'
        else:
            rotation = deg
            ha = 'left'

        ax.text(x, y, _fmt_label(n, node_flow[n]),
                ha=ha, va='center',
                fontsize=fontsize, fontweight='bold',
                rotation=rotation, rotation_mode='anchor')

    margin = 0.45
    lim = radius + margin
    ax.set_xlim(-lim, lim)
    ax.set_ylim(-lim, lim)
    ax.axis('off')

    fig.set_facecolor('white')
    plt.tight_layout()
    os.makedirs(os.path.dirname(os.path.abspath(output_path)), exist_ok=True)
    plt.savefig(output_path, dpi=dpi, bbox_inches='tight', facecolor='white', edgecolor='none')
    plt.close(fig)
    print(f"[viz2] Saved: {output_path}")

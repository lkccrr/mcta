"""空间群演化 Sankey / Sankey+Ehull 图（mcta.seek._viz 子模块）。"""
from __future__ import annotations

from .common import os, Counter, defaultdict, ProcessPoolExecutor, np
from .evolution_data import (
    _analyse_sg_worker, _collect_energy_data, _compute_ehull_batch,
    _extract_sg_from_path, _identify_sg_from_structure,
)


def _fmt_label(node, count):
    """Format node label: 'SG 4' + 192 -> '4:192'; non-SG labels kept as-is."""
    name = node[3:] if node.startswith('SG ') else node
    return f"{name}:{count}"

# --------------------------------------------------------------------------
# _cubic_bezier_y
# --------------------------------------------------------------------------

def _cubic_bezier_y(x, y0, y1):
    """Compute cubic Bezier interpolation between y0 and y1 over x in [0,1]."""
    t = x
    return y0 * (1 - t) ** 3 + y0 * 3 * t * (1 - t) ** 2 + y1 * 3 * t ** 2 * (1 - t) + y1 * t ** 3

# --------------------------------------------------------------------------
# _merge_others
# --------------------------------------------------------------------------

def _merge_others(column_totals, column_nodes, min_fraction=0.01, min_keep=20):
    """Merge tiny nodes into 'Others' when node count > 30 and fraction < min_fraction.

    The top *min_keep* nodes (by flow) are always retained regardless of their
    fraction.  Only nodes ranked after *min_keep* **and** below *min_fraction*
    are merged into the Others group.

    Args:
        column_totals: dict mapping node -> count.
        column_nodes: list of node names (order preserved for keep list).
        min_fraction: threshold below which a node is considered tiny.
        min_keep: minimum number of independent nodes to keep (default 20).

    Returns:
        (keep_nodes, tiny_set): list of nodes to keep, set of nodes merged into Others.
    """
    if len(column_nodes) <= 30:
        return column_nodes, set()
    total = sum(column_totals[n] for n in column_nodes)
    sorted_nodes = sorted(column_nodes, key=lambda n: column_totals[n], reverse=True)
    tiny_set = set()
    keep = []
    for i, n in enumerate(sorted_nodes):
        if i < min_keep:
            keep.append(n)
        elif column_totals[n] / max(total, 1) < min_fraction:
            tiny_set.add(n)
        else:
            keep.append(n)
    return keep, tiny_set

# --------------------------------------------------------------------------
# plot_sankey
# --------------------------------------------------------------------------

def plot_sankey(cif_paths_relaxed, output_path, symprec=0.1, top_n=15, dpi=300, ignore_p1=False, workers=1, cmap_left=None, cmap_right=None):
    """
    Draw a space-group alluvial / flow diagram for relaxed structures.

    For each relaxed CIF the initial SG is read from the path and the
    relaxed SG is identified with spglib.  The flow between (initial, relaxed)
    pairs is visualised as a Sankey-like diagram.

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
    from tqdm import tqdm

    flows = []
    if workers > 1 and len(cif_paths_relaxed) > 1:
        tasks = [(p, symprec) for p in cif_paths_relaxed]
        with ProcessPoolExecutor(max_workers=workers) as pool:
            results = list(tqdm(
                pool.map(_analyse_sg_worker, tasks,
                         chunksize=max(1, len(tasks) // workers // 4)),
                total=len(tasks), desc="[viz2] Analysing space groups"))
        for cif_path, init_sg, rel_sym, rel_num in results:
            flows.append((f"SG {init_sg}", f"SG {rel_num}"))
    else:
        for cif_path in tqdm(cif_paths_relaxed, desc="[viz2] Analysing space groups"):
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
        print("[viz2] Warning: no valid flows for Sankey diagram")
        return

    flow_counts = Counter(flows)

    left_totals = defaultdict(int)
    right_totals = defaultdict(int)
    for (l, r), cnt in flow_counts.items():
        left_totals[l] += cnt
        right_totals[r] += cnt

    others_label = "Others"

    left_nodes_sorted = sorted(left_totals.keys(), key=lambda k: -left_totals[k])
    right_nodes_sorted = sorted(right_totals.keys(), key=lambda k: -right_totals[k])

    left_keep, left_tiny = _merge_others(left_totals, left_nodes_sorted)
    right_keep, right_tiny = _merge_others(right_totals, right_nodes_sorted)

    new_flows = defaultdict(int)
    for (lf, rf), cnt in flow_counts.items():
        lf_mapped = others_label if lf in left_tiny else lf
        rf_mapped = others_label if rf in right_tiny else rf
        new_flows[(lf_mapped, rf_mapped)] += cnt
    top_flows = list(new_flows.items())

    left_totals = defaultdict(int)
    right_totals = defaultdict(int)
    for (lf, rf), cnt in top_flows:
        left_totals[lf] += cnt
        right_totals[rf] += cnt

    left_nodes = sorted([n for n in left_totals if n != others_label],
                        key=lambda k: -left_totals[k])
    if others_label in left_totals:
        left_nodes.append(others_label)

    right_nodes = sorted([n for n in right_totals if n != others_label],
                         key=lambda k: -right_totals[k])
    if others_label in right_totals:
        right_nodes.append(others_label)

    total_left = sum(left_totals[n] for n in left_nodes)
    total_right = sum(right_totals[n] for n in right_nodes)
    total_max = max(total_left, total_right, 1)

    gap = 0.01
    bar_w = 0.08

    def _assign_positions(nodes, totals, total_max, gap):
        positions = {}
        y = 0
        for node in nodes:
            h = totals[node] / total_max * (1 - gap * (len(nodes) - 1))
            positions[node] = (y, y + h)
            y += h + gap
        return positions

    left_pos = _assign_positions(left_nodes, left_totals, total_max, gap)
    right_pos = _assign_positions(right_nodes, right_totals, total_max, gap)

    _others_color = (0.831, 0.929, 0.855, 1.0)  # #D4EDDA
    if cmap_left:
        _left_cmap = plt.get_cmap(cmap_left)
        _left_others_color = _left_cmap(1.0)
        left_colors = {}
        for i, n in enumerate(left_nodes):
            if n == others_label:
                left_colors[n] = _left_others_color
            else:
                left_colors[n] = _left_cmap(i / max(len(left_nodes) - 1, 1))
    else:
        _pastel2_l = plt.get_cmap('Pastel2')
        left_colors = {n: (_others_color if n == others_label
                           else _pastel2_l(i % _pastel2_l.N / _pastel2_l.N))
                       for i, n in enumerate(left_nodes)}
    if cmap_right:
        _right_cmap = plt.get_cmap(cmap_right)
        _right_others_color = _right_cmap(1.0)
        right_colors = {}
        for i, n in enumerate(right_nodes):
            if n == others_label:
                right_colors[n] = _right_others_color
            else:
                right_colors[n] = _right_cmap(i / max(len(right_nodes) - 1, 1))
    else:
        _pastel2_r = plt.get_cmap('Pastel2')
        right_colors = {n: (_others_color if n == others_label
                            else _pastel2_r(i % _pastel2_r.N / _pastel2_r.N))
                        for i, n in enumerate(right_nodes)}

    n_left = len(left_nodes)
    n_right = len(right_nodes)
    max_nodes = max(n_left, n_right)

    if max_nodes <= 10:
        fontsize = 10
    elif max_nodes <= 25:
        fontsize = 8
    elif max_nodes <= 50:
        fontsize = 6
    else:
        fontsize = 5

    fig_height = max(8, max_nodes * 0.35)
    fig_width = 14
    fig, ax = plt.subplots(figsize=(fig_width, fig_height))

    for node in left_nodes:
        y0, y1 = left_pos[node]
        ax.barh(y=(y0 + y1) / 2, width=bar_w, height=y1 - y0,
                left=0, color=left_colors[node], edgecolor='white', linewidth=0.5)
        label_text = _fmt_label(node, left_totals[node])
        ax.text(-0.02, (y0 + y1) / 2, label_text,
                ha='right', va='center', fontsize=fontsize, fontweight='bold')

    for node in right_nodes:
        y0, y1 = right_pos[node]
        ax.barh(y=(y0 + y1) / 2, width=bar_w, height=y1 - y0,
                left=1 - bar_w, color=right_colors[node], edgecolor='white',
                linewidth=0.5, alpha=0.9)
        label_text = _fmt_label(node, right_totals[node])
        ax.text(1 + 0.02, (y0 + y1) / 2, label_text,
                ha='left', va='center', fontsize=fontsize, fontweight='bold')

    left_cursor = {n: left_pos[n][0] for n in left_nodes}
    right_cursor = {n: right_pos[n][0] for n in right_nodes}

    x_vals = np.linspace(0, 1, 200)

    for (l_node, r_node), cnt in top_flows:
        frac = cnt / total_max * (1 - gap * (max(len(left_nodes), len(right_nodes)) - 1))

        l_y0 = left_cursor[l_node]
        l_y1 = l_y0 + frac
        left_cursor[l_node] = l_y1

        r_y0 = right_cursor[r_node]
        r_y1 = r_y0 + frac
        right_cursor[r_node] = r_y1

        t = x_vals
        s = 3 * t ** 2 - 2 * t ** 3  

        top_curve = l_y1 + s * (r_y1 - l_y1)
        bot_curve = l_y0 + s * (r_y0 - l_y0)

        x_draw = bar_w + t * (1 - 2 * bar_w)

        ax.fill_between(x_draw, bot_curve, top_curve,
                        alpha=0.35, color=left_colors[l_node], edgecolor='none')

    ax.set_xlim(-0.35, 1.35)
    y_max = max(
        max((p[1] for p in left_pos.values()), default=1),
        max((p[1] for p in right_pos.values()), default=1),
    )
    ax.set_ylim(-0.05, y_max + 0.05)
    ax.invert_yaxis()
    ax.axis('off')

    fig.set_facecolor('white')
    plt.tight_layout()
    os.makedirs(os.path.dirname(os.path.abspath(output_path)), exist_ok=True)
    plt.savefig(output_path, dpi=dpi, bbox_inches='tight', facecolor='white', edgecolor='none')
    plt.close(fig)
    print(f"[viz2] Saved: {output_path}")

# --------------------------------------------------------------------------
# plot_sankey_ehull
# --------------------------------------------------------------------------

def plot_sankey_ehull(cif_paths_relaxed, output_path,
                      mp_api_key=None, mp_data_path=None,
                      symprec=0.1, top_n=15, dpi=300,
                      ignore_p1=False, use_compat=False, workers=1,
                      cmap=None, energy_data_cache=None):
    """
    Draw a three-column Sankey diagram: Initial SG -> Relaxed SG -> Ehull bin.

    Args:
        cif_paths_relaxed: list of relaxed CIF file paths.
        output_path: Output PNG path.
        mp_api_key: Materials Project API key (online mode).
        mp_data_path: Path to offline MP JSON file.
        symprec: Symmetry precision for spglib.
        top_n: Top-N flows to show per segment.
        dpi: Figure DPI.
        ignore_p1: Exclude flows where relaxed SG is P1.
        use_compat: If True, apply MP2020 compatibility corrections.
        workers: Number of parallel workers (1 = serial).
        cmap: Matplotlib colormap name for left/right columns.
              Middle column uses the reversed colormap.
              Default: None (blue->pink 'A8D8EA->F3C1D3' scheme).
        energy_data_cache: Pre-collected energy data dict (from _collect_energy_data).
              If None, energy data will be collected inside this function.
    """
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    from tqdm import tqdm

    # ------------------------------------------------------------------
    # Step 1: Collect energy + Ehull data
    # ------------------------------------------------------------------
    try:
        if energy_data_cache is not None:
            energy_data = energy_data_cache
        else:
            energy_data = _collect_energy_data(cif_paths_relaxed, workers=workers)
        if not energy_data:
            print("[viz2] WARNING: No energy data collected, skipping sankey_ehull")
            return

        ehull_results = _compute_ehull_batch(energy_data, mp_api_key, mp_data_path,
                                             use_compat=use_compat, workers=workers)
        if not ehull_results:
            print("[viz2] WARNING: No Ehull results computed, skipping sankey_ehull")
            return
    except Exception as e:
        print(f"[viz2] ERROR in Ehull calculation: {e}")
        return

    # ------------------------------------------------------------------
    # Step 2: Build per-structure records (init_sg, relaxed_sg, ehull_bin)
    # ------------------------------------------------------------------
    records = []  

    sg_map = {} 
    if workers > 1 and len(cif_paths_relaxed) > 1:
        tasks = [(p, symprec) for p in cif_paths_relaxed]
        with ProcessPoolExecutor(max_workers=workers) as pool:
            results = list(tqdm(
                pool.map(_analyse_sg_worker, tasks,
                         chunksize=max(1, len(tasks) // workers // 4)),
                total=len(tasks), desc="[viz2] Analysing (ehull sankey)"))
        for cif_path, init_sg, rel_sym, rel_num in results:
            sg_map[cif_path] = (init_sg, rel_num)
    else:
        for cif_path in tqdm(cif_paths_relaxed, desc="[viz2] Analysing (ehull sankey)"):
            init_sg = _extract_sg_from_path(cif_path)
            rel_sym, rel_num = _identify_sg_from_structure(cif_path, symprec=symprec)
            sg_map[cif_path] = (init_sg, rel_num)

    for cif_path in cif_paths_relaxed:
        if cif_path not in sg_map or cif_path not in ehull_results:
            continue
        init_sg, rel_num = sg_map[cif_path]
        init_label = f"SG {init_sg}"
        rel_label = f"SG {rel_num}"
        ehull_val = ehull_results[cif_path]

        if ehull_val >= 0.2:
            ehull_label = ">0.2"
        else:
            bin_idx = int(ehull_val / 0.02)
            bin_idx = min(bin_idx, 9)
            low = bin_idx * 0.02
            high = low + 0.02
            low_s = "0" if low == 0 else f"{low:.2f}"
            high_s = f"{high:.2f}"
            ehull_label = f"{low_s}~{high_s}"

        records.append((init_label, rel_label, ehull_label))

    if ignore_p1:
        records = [r for r in records if r[1] != "SG 1"]

    if not records:
        print("[viz2] Warning: no valid records for Ehull Sankey")
        return

    # ------------------------------------------------------------------
    # Step 3: Count flows for each segment (no top_n truncation)
    # ------------------------------------------------------------------
    seg1_flows = Counter((r[0], r[1]) for r in records)
    seg2_flows = Counter((r[1], r[2]) for r in records)

    left_totals = defaultdict(int)
    mid_totals = defaultdict(int)
    right_totals = defaultdict(int)
    for init_sg, rel_sg, ehull_label in records:
        left_totals[init_sg] += 1
        mid_totals[rel_sg] += 1
        right_totals[ehull_label] += 1

    # ------------------------------------------------------------------
    # Step 4: Others merge (left & mid only; right uses fixed bins)
    # ------------------------------------------------------------------
    others_label = "Others"

    def _ehull_sort_key(label):
        if label.startswith(">"):
            return 9999
        try:
            return float(label.split('~')[0])
        except (ValueError, IndexError):
            return 9999

    ALL_EHULL_BINS = []
    for _idx in range(10):
        _low = _idx * 0.02
        _high = _low + 0.02
        _low_s = "0" if _low == 0 else f"{_low:.2f}"
        _high_s = f"{_high:.2f}"
        ALL_EHULL_BINS.append(f"{_low_s}~{_high_s}")
    ALL_EHULL_BINS.append(">0.2")

    left_nodes_sorted = sorted(left_totals.keys(), key=lambda k: -left_totals[k])
    left_keep, left_tiny = _merge_others(left_totals, left_nodes_sorted)

    mid_nodes_sorted = sorted(mid_totals.keys(), key=lambda k: -mid_totals[k])
    mid_keep, mid_tiny = _merge_others(mid_totals, mid_nodes_sorted)

    right_tiny = set()  

    new_seg1 = defaultdict(int)
    new_seg2 = defaultdict(int)
    for (l, m), cnt in seg1_flows.items():
        if l in left_tiny:
            l = others_label
        if m in mid_tiny:
            m = others_label
        new_seg1[(l, m)] += cnt

    for (m, r), cnt in seg2_flows.items():
        if m in mid_tiny:
            m = others_label
        new_seg2[(m, r)] += cnt

    seg1_flows = new_seg1
    seg2_flows = new_seg2

    left_totals = defaultdict(int)
    mid_totals = defaultdict(int)
    right_totals = defaultdict(int)
    for (l, m), cnt in seg1_flows.items():
        left_totals[l] += cnt
    for init_sg, rel_sg, ehull_label in records:
        rel_mapped = others_label if rel_sg in mid_tiny else rel_sg
        mid_totals[rel_mapped] += 1
    for (m, r), cnt in seg2_flows.items():
        right_totals[r] += cnt

    for _bin_label in ALL_EHULL_BINS:
        if _bin_label not in right_totals:
            right_totals[_bin_label] = 0

    from .chord import _sg_sort_key
    left_nodes = sorted([n for n in left_totals if n != others_label],
                        key=lambda k: _sg_sort_key(k))
    if others_label in left_totals:
        left_nodes.append(others_label)

    mid_nodes = sorted([n for n in mid_totals if n != others_label],
                       key=lambda k: _sg_sort_key(k))
    if others_label in mid_totals:
        mid_nodes.append(others_label)

    right_nodes = list(ALL_EHULL_BINS)

    seg1_top = list(seg1_flows.items())
    seg2_top = list(seg2_flows.items())

    # ------------------------------------------------------------------
    # Step 5: Position calculation
    # ------------------------------------------------------------------
    total_max = max(
        sum(left_totals.values()),
        sum(mid_totals.values()),
        sum(right_totals.values()),
        1,
    )
    gap = 0.01
    bar_w = 0.06

    def _assign_pos(nodes, totals, total_max, gap, min_height=0.0):
        positions = {}
        y = 0
        for node in nodes:
            h = totals[node] / total_max * (1 - gap * (len(nodes) - 1))
            if h == 0 and min_height > 0:
                h = min_height
            positions[node] = (y, y + h)
            y += h + gap
        return positions

    _total_height = 1 - gap * (max(len(right_nodes) - 1, 0))
    _min_bin_height = _total_height * 0.005

    left_pos = _assign_pos(left_nodes, left_totals, total_max, gap)
    mid_pos = _assign_pos(mid_nodes, mid_totals, total_max, gap)
    right_pos = _assign_pos(right_nodes, right_totals, total_max, gap,
                            min_height=_min_bin_height)

    # ------------------------------------------------------------------
    # Step 6: Figure setup
    # ------------------------------------------------------------------
    max_nodes = max(len(left_nodes), len(mid_nodes), len(right_nodes))
    if max_nodes <= 10:
        fontsize = 10
    elif max_nodes <= 25:
        fontsize = 8
    elif max_nodes <= 50:
        fontsize = 6
    else:
        fontsize = 5

    fig_height = max(8, max_nodes * 0.35)
    fig_width = 20
    fig, ax = plt.subplots(figsize=(fig_width, fig_height))

    x_left = 0.0
    x_mid = 0.45
    x_right = 0.90

    # ------------------------------------------------------------------
    # Step 7: Node colours
    # ------------------------------------------------------------------
    from matplotlib.colors import LinearSegmentedColormap

    # ---- Resolve colormaps ----
    if cmap:
        # User-provided colormap: left/right = cmap, mid = cmap_r
        _left_cmap = plt.get_cmap(cmap)
        _mid_cmap = plt.get_cmap(cmap + '_r')
        _ehull_cmap = plt.get_cmap(cmap)
        _others_color_left = _left_cmap(1.0)
        _others_color_mid  = _mid_cmap(1.0)
        _others_color_right = _left_cmap(1.0)
    else:
        # Default: blue -> pink gradient
        _others_color_left = (0.97, 0.85, 0.89, 1.0)
        _others_color_mid  = (0.85, 0.93, 0.97, 1.0)
        _others_color_right = (0.9, 0.9, 0.9, 1.0)

        _left_cmap = LinearSegmentedColormap.from_list(
            'lr_blue_pink', ['#A8D8EA', '#F3C1D3'],
        )
        _mid_cmap = LinearSegmentedColormap.from_list(
            'mid_pink_blue', ['#F3C1D3', '#A8D8EA'],
        )
        _ehull_cmap = LinearSegmentedColormap.from_list(
            'ehull_blue_pink', ['#A8D8EA', '#F3C1D3'],
        )

    non_others_left = [n for n in left_nodes if n != others_label]
    n_left = len(non_others_left)
    left_colors = {}
    for i, n in enumerate(non_others_left):
        left_colors[n] = _left_cmap(i / max(n_left - 1, 1))
    if others_label in left_nodes:
        left_colors[others_label] = _others_color_left

    non_others_mid = [n for n in mid_nodes if n != others_label]
    n_mid = len(non_others_mid)
    mid_colors = {}
    for i, n in enumerate(non_others_mid):
        mid_colors[n] = _mid_cmap(i / max(n_mid - 1, 1))
    if others_label in mid_nodes:
        mid_colors[others_label] = _others_color_mid

    _empty_bin_color = (0.9, 0.9, 0.9, 1.0)
    right_colors = {}
    n_all_bins = len(ALL_EHULL_BINS)
    for bin_idx, bin_label in enumerate(ALL_EHULL_BINS):
        if right_totals.get(bin_label, 0) == 0:
            right_colors[bin_label] = _empty_bin_color
        else:
            right_colors[bin_label] = _ehull_cmap(bin_idx / max(n_all_bins - 1, 1))
    if others_label in right_nodes:
        right_colors[others_label] = _others_color_right

    for node in left_nodes:
        y0, y1 = left_pos[node]
        ax.barh(y=(y0 + y1) / 2, width=bar_w, height=y1 - y0,
                left=x_left, color=left_colors[node],
                edgecolor='white', linewidth=0.5)
        ax.text(x_left - 0.01, (y0 + y1) / 2,
                _fmt_label(node, left_totals[node]),
                ha='right', va='center', fontsize=fontsize, fontweight='bold')

    for node in mid_nodes:
        y0, y1 = mid_pos[node]
        ax.barh(y=(y0 + y1) / 2, width=bar_w, height=y1 - y0,
                left=x_mid, color=mid_colors[node],
                edgecolor='white', linewidth=0.5)
        ax.text(x_mid + bar_w + 0.01, (y0 + y1) / 2,
                _fmt_label(node, mid_totals[node]),
                ha='left', va='center', fontsize=fontsize, fontweight='bold')

    for node in right_nodes:
        y0, y1 = right_pos[node]
        ax.barh(y=(y0 + y1) / 2, width=bar_w, height=y1 - y0,
                left=x_right, color=right_colors[node],
                edgecolor='white', linewidth=0.5)
        ax.text(x_right + bar_w + 0.01, (y0 + y1) / 2,
                _fmt_label(node, right_totals[node]),
                ha='left', va='center', fontsize=fontsize, fontweight='bold')

    left_cursor = {n: left_pos[n][0] for n in left_nodes}
    mid_cursor_left = {n: mid_pos[n][0] for n in mid_nodes}

    x_vals = np.linspace(0, 1, 200)

    for (l_node, m_node), cnt in seg1_top:
        if l_node not in left_pos or m_node not in mid_pos:
            continue
        frac = cnt / total_max * (1 - gap * (max(len(left_nodes), len(mid_nodes)) - 1))

        l_y0 = left_cursor[l_node]
        l_y1 = l_y0 + frac
        left_cursor[l_node] = l_y1

        m_y0 = mid_cursor_left[m_node]
        m_y1 = m_y0 + frac
        mid_cursor_left[m_node] = m_y1

        t = x_vals
        s = 3 * t ** 2 - 2 * t ** 3
        top_curve = l_y1 + s * (m_y1 - l_y1)
        bot_curve = l_y0 + s * (m_y0 - l_y0)

        x_draw = (x_left + bar_w) + t * (x_mid - x_left - bar_w)
        ax.fill_between(x_draw, bot_curve, top_curve,
                        alpha=0.35, color=left_colors[l_node], edgecolor='none')

    mid_cursor_right = {n: mid_pos[n][0] for n in mid_nodes}
    right_cursor = {n: right_pos[n][0] for n in right_nodes}

    for (m_node, r_node), cnt in seg2_top:
        if m_node not in mid_pos or r_node not in right_pos:
            continue
        frac = cnt / total_max * (1 - gap * (max(len(mid_nodes), len(right_nodes)) - 1))

        m_y0 = mid_cursor_right[m_node]
        m_y1 = m_y0 + frac
        mid_cursor_right[m_node] = m_y1

        r_y0 = right_cursor[r_node]
        r_y1 = r_y0 + frac
        right_cursor[r_node] = r_y1

        t = x_vals
        s = 3 * t ** 2 - 2 * t ** 3
        top_curve = m_y1 + s * (r_y1 - m_y1)
        bot_curve = m_y0 + s * (r_y0 - m_y0)

        x_draw = (x_mid + bar_w) + t * (x_right - x_mid - bar_w)
        ax.fill_between(x_draw, bot_curve, top_curve,
                        alpha=0.35, color=right_colors[r_node], edgecolor='none')

    ax.set_xlim(-0.25, x_right + bar_w + 0.25)
    y_max = max(
        max((p[1] for p in left_pos.values()), default=1),
        max((p[1] for p in mid_pos.values()), default=1),
        max((p[1] for p in right_pos.values()), default=1),
    )
    ax.set_ylim(-0.05, y_max + 0.05)
    ax.invert_yaxis()
    ax.axis('off')

    ax.text(x_left + bar_w / 2, -0.03, "Initial SG",
            ha='center', va='bottom', fontsize=12, fontweight='bold')
    ax.text(x_mid + bar_w / 2, -0.03, "Relaxed SG",
            ha='center', va='bottom', fontsize=12, fontweight='bold')
    ax.text(x_right + bar_w / 2, -0.03, r"E$_{\mathrm{hull}}$ (eV/atom)",
            ha='center', va='bottom', fontsize=12, fontweight='bold')

    fig.set_facecolor('white')
    plt.tight_layout()
    os.makedirs(os.path.dirname(os.path.abspath(output_path)), exist_ok=True)
    plt.savefig(output_path, dpi=dpi, bbox_inches='tight',
                facecolor='white', edgecolor='none')
    plt.close(fig)
    print(f"[viz2] Saved: {output_path}")

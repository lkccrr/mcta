"""cifgen 解析、词云与标签辅助（mcta.seek._viz 子模块）。"""
from __future__ import annotations

from .common import ast, random, re, Counter, plt, np, LinearSegmentedColormap


def formula_to_mathtext(formula):
    """
    Convert a chemical formula string to matplotlib mathtext with subscripts.

    Example: 'Fe10Cr10Al1' -> '$\\mathrm{Fe_{10}Cr_{10}Al_{1}}$'
    """
    tokens = re.findall(r'([A-Z][a-z]?)(\d+)', formula)
    if not tokens:
        return formula
    inner = "".join(f"{elem}_{{{num}}}" for elem, num in tokens)
    return rf"$\mathrm{{{inner}}}$"

# --------------------------------------------------------------------------
# Assign
# --------------------------------------------------------------------------

_ANGLES = [0, 45, -45, 90, 30, -30]

# --------------------------------------------------------------------------
# Assign
# --------------------------------------------------------------------------

_ANGLE_CUM_WEIGHTS = []

# --------------------------------------------------------------------------
# Assign
# --------------------------------------------------------------------------

_s = 0

# --------------------------------------------------------------------------
# For
# --------------------------------------------------------------------------

for _w in [60, 15, 15, 5, 2.5, 2.5]:
    _s += _w
    _ANGLE_CUM_WEIGHTS.append(_s)

# --------------------------------------------------------------------------
# _pick_angle
# --------------------------------------------------------------------------

def _pick_angle(rng):
    """Return a random rotation angle using weighted selection."""
    r = rng.random() * _ANGLE_CUM_WEIGHTS[-1]
    for i, c in enumerate(_ANGLE_CUM_WEIGHTS):
        if r <= c:
            return _ANGLES[i]
    return _ANGLES[-1]

# --------------------------------------------------------------------------
# parse_cifgen
# --------------------------------------------------------------------------

def parse_cifgen(filepath):
    """
    Parse cifgen.inp file and return a formula frequency dictionary.
    Each line format: ['Fe', 'Cr', 'Al'],(10, 10, 1),200[,36]
    (the 4th field max_atoms is optional; GEWUM 3-field lines are also accepted)
    Also returns a list of (formula, total_atoms) for sizing.
    """
    formula_counter = Counter()
    formula_atoms = {}
    total_lines = 0

    with open(filepath, "r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            total_lines += 1

            try:
                match = re.match(r"(\[.*?\])\s*,\s*\((.*?)\)\s*,\s*(\d+)", line)
                if not match:
                    continue

                elements_str = match.group(1)
                ratios_str = match.group(2)

                elements = ast.literal_eval(elements_str)
                ratios = [int(x.strip()) for x in ratios_str.split(",")]

                formula = "".join(f"{el}{r}" for el, r in zip(elements, ratios))
                formula_counter[formula] += 1
                formula_atoms[formula] = sum(ratios)

            except Exception as e:
                print(f"Warning: skipping unparseable line: {line}  ({e})")
                continue

    return formula_counter, formula_atoms, total_lines

# --------------------------------------------------------------------------
# _generate_srss_mask
# --------------------------------------------------------------------------

def _generate_srss_mask(fig_w=16, fig_h=10, res_w=320, res_h=200):
    """
    Render the text 'SRSS' into a binary mask using matplotlib.

    Returns
    -------
    mask : np.ndarray of bool, shape (res_h, res_w)
        True where the letters are drawn.
    """
    dpi = 600
    fig_tmp = plt.figure(figsize=(fig_w, fig_h), dpi=dpi)
    ax_tmp = fig_tmp.add_axes([0, 0, 1, 1])
    ax_tmp.set_xlim(0, 1)
    ax_tmp.set_ylim(0, 1)
    ax_tmp.axis("off")
    fig_tmp.patch.set_facecolor("white")

    ax_tmp.text(
        0.5, 0.5, "SRSS",
        fontsize=430, fontweight="bold", fontfamily="Liberation Serif",
        ha="center", va="center", color="black",
    )

    fig_tmp.canvas.draw()
    buf = np.frombuffer(fig_tmp.canvas.buffer_rgba(), dtype=np.uint8)
    w_px, h_px = fig_tmp.canvas.get_width_height()
    buf = buf.reshape(h_px, w_px, 4)
    plt.close(fig_tmp)

    gray = buf[:, :, 0].astype(np.float32) * 0.299 \
         + buf[:, :, 1].astype(np.float32) * 0.587 \
         + buf[:, :, 2].astype(np.float32) * 0.114
    mask_full = gray < 128  

    bh = h_px // res_h
    bw = w_px // res_w
    cropped = mask_full[:bh * res_h, :bw * res_w]
    blocks = cropped.reshape(res_h, bh, res_w, bw)
    mask = blocks.any(axis=(1, 3))

    return mask

# --------------------------------------------------------------------------
# _filter_min_distance
# --------------------------------------------------------------------------

def _filter_min_distance(points, min_dist):
    """
    Greedily filter a list of (x, y) points so that no two accepted
    points are closer than *min_dist* (in normalised coordinates).
    """
    accepted = []
    for pt in points:
        too_close = False
        for ap in accepted:
            if (pt[0] - ap[0]) ** 2 + (pt[1] - ap[1]) ** 2 < min_dist ** 2:
                too_close = True
                break
        if not too_close:
            accepted.append(pt)
    return accepted

# --------------------------------------------------------------------------
# generate_wordcloud
# --------------------------------------------------------------------------

def generate_wordcloud(formula_counter, formula_atoms, output_path,
                       n_display=300, seed=42, cmap_name=None, dpi=150):
    """
    Generate a word cloud shaped as 'SRSS' using pure matplotlib.

    Parameters
    ----------
    formula_counter : Counter
        Mapping of formula string to frequency.
    formula_atoms : dict
        Mapping of formula string to total atom count (used for sizing).
    output_path : str
        File path for the saved PNG.
    n_display : int
        Target number of words to show (may be reduced by mask capacity).
    seed : int
        Random seed for reproducibility.
    cmap_name : str or None
        Colormap name (e.g. 'viridis'). If None, uses default pink-blue gradient.
    dpi : int
        Output DPI for the saved figure.
    """
    rng = random.Random(seed)
    np_rng = np.random.RandomState(seed)

    # --- Build the SRSS mask ------------------------------------------------
    fig_w, fig_h = 16, 10
    mask = _generate_srss_mask(fig_w=fig_w, fig_h=fig_h)
    ys, xs = np.where(mask)
    if len(ys) == 0:
        raise RuntimeError("SRSS mask is empty; check font availability.")

    # Normalise pixel coords to [0, 1]
    norm_x = xs / mask.shape[1]
    norm_y = 1.0 - ys / mask.shape[0]  

    order = np_rng.permutation(len(norm_x))
    candidates = [(float(norm_x[i]), float(norm_y[i])) for i in order]

    min_dist = 0.018
    candidates = _filter_min_distance(candidates, min_dist)
    print(f"Mask pixels: {len(ys)}, candidates after spacing filter: {len(candidates)}")

    formulas = list(formula_counter.keys())
    if len(formulas) > n_display:
        formulas = rng.sample(formulas, n_display)
    else:
        n_display = len(formulas)

    if len(candidates) < n_display:
        n_display = len(candidates)
        formulas = formulas[:n_display]
    else:
        candidates = candidates[:n_display]

    while len(formulas) < len(candidates):
        formulas.append(formulas[len(formulas) % len(formula_counter)])
    formulas = formulas[:len(candidates)]

    atom_counts = [formula_atoms.get(f, 10) for f in formulas]
    min_atoms = min(atom_counts) if atom_counts else 1
    max_atoms = max(atom_counts) if atom_counts else 1
    span = max_atoms - min_atoms if max_atoms != min_atoms else 1.0

    fig, ax = plt.subplots(figsize=(fig_w, fig_h))
    ax.set_xlim(0, 1)
    ax.set_ylim(0, 1)
    ax.axis("off")
    fig.patch.set_facecolor("white")

    if cmap_name is not None:
        cmap = plt.get_cmap(cmap_name)
    else:
        cmap = LinearSegmentedColormap.from_list("pink_blue", ["#E8879B", "#5BA8C8"])

    for idx, formula in enumerate(formulas):
        cx, cy = candidates[idx]

        normed = (formula_atoms.get(formula, 10) - min_atoms) / span
        fontsize = 6 + normed * 8 + rng.uniform(-1, 1)
        fontsize = max(6, min(fontsize, 14))

        colour = cmap(rng.random())
        rotation = _pick_angle(rng)

        ax.text(
            cx, cy, formula_to_mathtext(formula),
            fontsize=fontsize,
            color=colour,
            ha="center", va="center",
            rotation=rotation,
            fontweight="bold",
        )

    fig.subplots_adjust(left=0.02, right=0.98, top=0.98, bottom=0.02)
    plt.savefig(output_path, dpi=dpi, bbox_inches="tight", pad_inches=0.1, facecolor="white")
    plt.close(fig)
    print(f"[Visualize] Word cloud saved to: {output_path}")

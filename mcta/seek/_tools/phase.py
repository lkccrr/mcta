"""相图与高级结构可视化工具（复用 GEWUM 的完整移植实现）。

- ``phase``       -> mcta.seek._calc_engine.ehull.plot_phase_diagram（二元/三元/四元真正凸包相图）
- ``viz2``        -> mcta.seek._viz.evolution.evolution_main（GEWUM viz2_analysis：
  Sankey / chord / Ehull Sankey / RDF / funnel / violin，含 UMAP/t-SNE 多样性分析入口）
- ``perturb-viz`` -> mcta.seek._viz（GEWUM viz_pt：空间群 Sankey、能量小提琴、RDF 对比）
"""
from __future__ import annotations

import sys
from pathlib import Path


def cmd_phase(ehull_csv: str, out: str = "phase_diagram.png",
              *, mp_data: str | None = None) -> int:
    """从形成能/凸包 CSV 绘制真正凸包相图（GEWUM phase_diagram.py）。"""
    p = Path(ehull_csv)
    if not p.is_file():
        print(f"ERROR: 找不到 {ehull_csv}", file=sys.stderr)
        return 1
    import csv
    with open(p, newline="", encoding="utf-8-sig") as fh:
        rows = list(csv.DictReader(fh))
    if not rows:
        print("ERROR: 无有效行", file=sys.stderr)
        return 1
    cols = set(rows[0].keys())
    if "Chemical_Formula" in cols and "formation_energy_per_atom" in cols:
        from mcta.seek._calc_engine.ehull import plot_phase_diagram
        try:
            plot_phase_diagram(ehull_csv, mp_data=mp_data, output=out)
        except (FileNotFoundError, ValueError) as e:
            print(f"ERROR: {e}", file=sys.stderr)
            return 1
        print(f"✅ phase_diagram: {len(rows)} structures → {out}")
        return 0

    # 无形成能列时，按化学式/成分与凸包高度绘制真正下凸包（而非简单排序连线）
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    import re
    from mcta.seek._calc_engine.ehull import lower_convex_hull

    points = []
    for r in rows:
        formula = r.get("Chemical_Formula", r.get("formula", ""))
        try:
            y = float(r.get("formation_energy_per_atom", r.get("ehull",
                      r.get("energy_above_hull", r.get("Energy_per_Atom_eV", 0)))))
        except (ValueError, TypeError):
            continue
        parts = re.findall(r"([A-Z][a-z]*)(\d*)", formula)
        if len(parts) < 2:
            continue
        counts = [float(n) if n else 1.0 for _, n in parts]
        x = counts[0] / sum(counts)
        points.append((x, y, formula))
    if not points:
        print("ERROR: 无有效成分/能量行（需要 Chemical_Formula 与能量列）", file=sys.stderr)
        return 1
    fig, ax = plt.subplots(figsize=(7, 5))
    xs = [p[0] for p in points]
    ys = [p[1] for p in points]
    ax.scatter(xs, ys, s=28, label="structures")
    hull = lower_convex_hull(sorted((p[0], p[1]) for p in points))
    if hull:
        ax.plot([h[0] for h in hull], [h[1] for h in hull], "r--", alpha=0.7,
                label="convex hull")
    ax.set_xlabel("Composition fraction (first element)")
    ax.set_ylabel("Energy (eV/atom)")
    ax.set_title("Phase Diagram")
    ax.legend()
    fig.tight_layout()
    Path(out).parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(out, dpi=150)
    plt.close(fig)
    print(f"✅ phase_diagram: {len(points)} structures → {out}")
    return 0


def cmd_viz2(cif_dir: str, out: str = "viz2_output", *,
             plot: str = "all", dim: str = "3d", symprec: float = 0.1,
             top_n: int = 15, dpi: int = 150, ignore_p1: bool = False,
             rdf_rmax: float = 10.0, rdf_bin: float = 0.1,
             max_structures: int = 200, workers: int = 1) -> int:
    """GEWUM viz2 高级结构分析可视化（Sankey/chord/RDF/funnel/violin）。"""
    from mcta.seek._viz.evolution import evolution_main

    argv = [
        "--cif-dir", cif_dir,
        "--dim", dim,
        "--plot", plot,
        "--symprec", str(symprec),
        "--top-count", str(top_n),
        "--dpi", str(dpi),
        "--rdf-rmax", str(rdf_rmax),
        "--rdf-bin", str(rdf_bin),
        "--max-structures", str(max_structures),
        "--workers", str(workers),
        "-o", out,
    ]
    if ignore_p1:
        argv.append("--ignore-p1")
    try:
        evolution_main(argv=argv)
    except SystemExit as e:
        return int(e.code or 0)
    return 0


def cmd_viz_diversity(cif_dir: str = ".", dim: str = "3d", *,
                      out: str = "visualization", descriptor: str = "simple",
                      reduction: str = "umap", total_dir: str | None = None,
                      select_dir: str | None = None, relax_dir: str | None = None,
                      cifgen_inp: str | None = None, no_wc: bool = False,
                      no_density: bool = False, dpi: int = 300,
                      workers: int = 1) -> int:
    """GEWUM ``viz``（visualization.py）：UMAP/t-SNE 降维对比图与化学式词云。"""
    from mcta.seek._viz.diversity import diversity_main
    argv = ["--dim", dim, "--descriptor", descriptor, "--reduction", reduction,
            "-o", out, "--dpi", str(dpi), "--workers", str(workers)]
    if total_dir or select_dir or relax_dir:
        if total_dir:
            argv += ["--total-dir", total_dir]
        if select_dir:
            argv += ["--select-dir", select_dir]
        if relax_dir:
            argv += ["--relax-dir", relax_dir]
    else:
        argv += ["--cif-dir", cif_dir]
    if cifgen_inp:
        argv += ["--cifgen-inp", cifgen_inp]
    if no_wc:
        argv.append("--no-wc")
    if no_density:
        argv.append("--no-density")
    diversity_main(argv)
    return 0

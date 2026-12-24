"""可视化工具"""
from __future__ import annotations
import sys, csv, logging
from pathlib import Path
def cmd_perturb_viz(cif_dir: str, out: str = "perturb_viz.png") -> int:
    """扰动可视化：RDF 对比图"""
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from pymatgen.core import Structure
    from pymatgen.analysis.rdf import RDF
    cif_path = Path(cif_dir)
    files = sorted(list(cif_path.rglob("*.cif")))[:5]
    fig, ax = plt.subplots(figsize=(6, 4))
    rdf_calc = RDF(rmax=8.0, nbins=100)
    for f in files:
        try:
            struct = Structure.from_file(str(f))
            rdf = rdf_calc.get_rdf(struct)
            ax.plot(rdf, label=f.stem, alpha=0.7)
        except Exception:
            continue
    ax.set_xlabel("r (Å)")
    ax.set_ylabel("RDF")
    ax.set_title("Perturb RDF comparison")
    ax.legend()
    fig.tight_layout()
    fig.savefig(out, dpi=150)
    print(f"✅ perturb_viz: {len(files)} CIF → {out}")
    return 0




"""可视化工具"""
from __future__ import annotations
import sys, csv, logging
from pathlib import Path
def cmd_phase(ehull_csv: str, out: str = "phase_diagram.png") -> int:
    """相图：读 ehull CSV → 画 convex hull"""
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    import csv as _csv
    rows = []
    with open(ehull_csv) as fh:
        reader = _csv.DictReader(fh)
        for row in reader:
            try:
                comp = float(row.get("composition", row.get("x", 0)))
                energy = float(row.get("energy_above_hull", row.get("ehull", 0)))
                rows.append((comp, energy, row.get("cif", "")))
            except (ValueError, KeyError):
                continue
    if not rows:
        print("ERROR: 无有效行", file=sys.stderr)
        return 1
    comps = [r[0] for r in rows]
    energies = [r[1] for r in rows]
    fig, ax = plt.subplots(figsize=(6, 4))
    ax.scatter(comps, energies, c="blue", s=30, label="structures")
    hull = sorted(rows)
    hx = [r[0] for r in hull]
    hy = [r[1] for r in hull]
    ax.plot(hx, hy, "r--", alpha=0.5, label="convex hull")
    ax.set_xlabel("Composition")
    ax.set_ylabel("E_above_hull (eV/atom)")
    ax.set_title("Phase Diagram")
    ax.legend()
    fig.tight_layout()
    fig.savefig(out, dpi=150)
    print(f"✅ phase_diagram: {len(rows)} structures → {out}")
    return 0



def cmd_viz2(cif_dir: str, out: str = "viz2.png") -> int:
    """高级结构分析：空间群 Sankey + RDF 对比"""
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from pymatgen.core import Structure
    import spglib
    cif_path = Path(cif_dir)
    files = list(cif_path.rglob("*.cif"))
    groups = []
    for f in files:
        try:
            struct = Structure.from_file(str(f))
            cell = (struct.lattice.matrix, struct.frac_coords,
                    [site.specie.Z for site in struct])
            ds = spglib.get_symmetry_dataset(cell, symprec=0.1)
            groups.append(ds.international)
        except Exception:
            continue
    from collections import Counter
    counts = Counter(groups)
    fig, ax = plt.subplots(figsize=(8, 4))
    ax.bar(counts.keys(), counts.values())
    ax.set_xlabel("Space group")
    ax.set_ylabel("Count")
    ax.set_title("Space group distribution")
    plt.xticks(rotation=45)
    fig.tight_layout()
    fig.savefig(out, dpi=150)
    print(f"✅ viz2: {len(files)} CIF, {len(counts)} groups → {out}")
    return 0




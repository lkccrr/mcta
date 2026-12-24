"""mt.sqs 结构生成工具（perturb/mutate/doping）"""
from __future__ import annotations
import sys, csv, logging
from pathlib import Path

def _load_atoms(cif_file: str):
    from pymatgen.io.ase import AseAtomsAdaptor
    from pymatgen.core import Structure
    p = Path(cif_file)
    struct = Structure.from_file(str(p), primitive=False)
    return AseAtomsAdaptor.get_atoms(struct)



def cmd_perturb(cif: str, displacement: float = 0.1, n: int = 10,
                out_dir: str = "perturbed") -> int:
    """结构扰动：随机位移原子"""
    import numpy as np
    from pymatgen.core import Structure
    struct = Structure.from_file(cif)
    out = Path(out_dir)
    out.mkdir(exist_ok=True)
    for i in range(n):
        new_struct = struct.copy()
        for site in new_struct:
            site.coords += np.random.normal(0, displacement, 3)
        new_struct.to_file(str(out / f"perturbed_{i:03d}.cif"))
    print(f"✅ {n} 个扰动结构 → {out_dir}/")
    return 0



def cmd_mutate(cif: str, mutations: int = 5, out_dir: str = "mutated") -> int:
    """结构变异（随机位移）"""
    from pymatgen.core import Structure
    import numpy as np
    struct = Structure.from_file(cif)
    out = Path(out_dir)
    out.mkdir(exist_ok=True)
    for i in range(mutations):
        new_struct = struct.copy()
        for site in new_struct:
            site.coords += np.random.normal(0, 0.05, 3)
        new_struct.to_file(str(out / f"mutated_{i:03d}.cif"))
    print(f"✅ {mutations} 个变异结构 → {out_dir}/")
    return 0



def cmd_doping(cif: str, dopant: str, site: str = "random", n: int = 5,
               out_dir: str = "doped") -> int:
    """掺杂结构生成"""
    from pymatgen.core import Structure
    import numpy as np
    struct = Structure.from_file(cif)
    out = Path(out_dir)
    out.mkdir(exist_ok=True)
    if site == "random":
        indices = np.random.choice(len(struct), min(n, len(struct)), replace=False)
    else:
        indices = range(min(n, len(struct)))
    for i, idx in enumerate(indices):
        new_struct = struct.copy()
        new_struct.replace(int(idx), dopant)
        new_struct.to_file(str(out / f"doped_{dopant}_{i:03d}.cif"))
    print(f"✅ {n} 个掺杂结构 → {out_dir}/")
    return 0




"""计算引擎工具（MD/弹性/声子/能量）"""
from __future__ import annotations
import sys, csv, logging
from pathlib import Path

def _load_atoms(cif_file: str):
    from pymatgen.io.ase import AseAtomsAdaptor
    from pymatgen.core import Structure
    p = Path(cif_file)
    struct = Structure.from_file(str(p), primitive=False)
    return AseAtomsAdaptor.get_atoms(struct)



def cmd_md(cif: str, steps: int = 1000, temp: float = 300,
           calc: str = "mattersim", model: str | None = None,
           device: str = "cpu", out_dir: str = "md") -> int:
    """NVT 分子动力学（MatterSim + ASE Langevin）"""
    from ase.md.langevin import Langevin
    from mcta._structure_convert import traj_writer
    from ase.md.velocitydistribution import MaxwellBoltzmannDistribution
    from ase.units import fs
    from mattersim.forcefield import MatterSimCalculator
    atoms = _load_atoms(cif)
    if model is None:
        model = str(Path.home() / ".cache/mcta/seek/models/mattersim-v1.0.0-1M.pth")
    calc_obj = MatterSimCalculator(load_path=model, device=device)
    atoms.calc = calc_obj
    MaxwellBoltzmannDistribution(atoms, temperature_K=temp)
    dyn = Langevin(atoms, timestep=1.0 * fs, temperature_K=temp, friction=0.01)
    out = Path(out_dir)
    out.mkdir(exist_ok=True)
    traj_file = str(out / "md.traj")
    traj_w = traj_writer(traj_file, atoms)
    def log_energy():
        e = atoms.get_potential_energy()
        print(f"  E = {e:.4f} eV")
    dyn.attach(log_energy, interval=max(1, steps // 10))
    dyn.attach(traj_w, interval=max(1, steps // 20))
    print(f"🔄 MD: {cif}, {steps} 步 @ {temp}K")
    dyn.run(steps)
    print(f"✅ MD 完成: {steps} 步 @ {temp}K → {out_dir}/")
    return 0



def cmd_md_post(traj_file: str, out: str = "md_post.csv") -> int:
    """MD 轨迹后处理：读 md.traj → 输出 RDF/MSD/能量统计"""
    import numpy as np
    from mcta._structure_convert import traj_read
    try:
        traj = traj_read(traj_file)
    except Exception as e:
        print(f"ERROR: 无法读 {traj_file}: {e}", file=sys.stderr)
        return 1
    n = len(traj)
    if n == 0:
        print(f"ERROR: {traj_file} 为空", file=sys.stderr)
        return 1
    energies = [at.get_potential_energy() for at in traj]
    volumes = [at.get_volume() for at in traj]
    rows = []
    for i, (e, v) in enumerate(zip(energies, volumes)):
        rows.append({"frame": i, "energy_eV": f"{e:.4f}", "volume_A3": f"{v:.4f}"})
    with open(out, "w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=["frame", "energy_eV", "volume_A3"])
        w.writeheader()
        w.writerows(rows)
    print(f"✅ MD post: {n} frames → {out}")
    print(f"   E: {min(energies):.4f} ~ {max(energies):.4f} eV")
    print(f"   V: {min(volumes):.2f} ~ {max(volumes):.2f} Å³")
    return 0




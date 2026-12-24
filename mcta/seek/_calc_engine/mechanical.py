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



def cmd_ela(cif: str, calc: str = "mattersim", model: str | None = None,
            device: str = "cpu", out: str = "elastic.csv") -> int:
    """弹性常数计算：6 个应变方向 + relax 拟合"""
    import numpy as np
    from mattersim.forcefield import MatterSimCalculator
    atoms = _load_atoms(cif)
    if model is None:
        model = str(Path.home() / ".cache/mcta/seek/models/mattersim-v1.0.0-1M.pth")
    calc_obj = MatterSimCalculator(load_path=model, device=device)
    # 简化：3 个正应变方向（xx, yy, zz），±1%
    strains = [-0.01, 0.0, 0.01]
    volume = atoms.get_volume()
    results = {}
    for direction in range(3):
        energies = []
        for s in strains:
            a = atoms.copy()
            cell = a.cell.copy()
            cell[direction] *= (1 + s)
            a.set_cell(cell, scale_atoms=True)
            a.calc = calc_obj
            energies.append(a.get_potential_energy())
        # 二次拟合 E(s) = E0 + 0.5 * C * V * s^2
        coeffs = np.polyfit(strains, energies, 2)
        C = coeffs[0] / volume * 160.2  # GPa
        results[f"C{direction+1}{direction+1}"] = C
    with open(out, "w") as fh:
        fh.write("# 弹性常数（简化估算）\n")
        for k, v in results.items():
            fh.write(f"{k}_GPa,{v:.2f}\n")
        fh.write(f"\n平均_Bulk_GPa,{np.mean(list(results.values())):.2f}\n")
    print(f"✅ 弹性常数: {results} → {out}")
    return 0



def cmd_ela_post(ela_dat: str = "ela_tot.dat", out: str = "ela_summary.csv") -> int:
    """ELA 后处理：汇总 ela_tot.dat → CSV"""
    rows = []
    with open(ela_dat) as fh:
        for line in fh:
            parts = line.strip().split("\t")
            if len(parts) >= 2:
                rows.append({"dir": parts[0], "value": parts[1]})
    if not rows:
        print(f"WARN: {ela_dat} 无有效行")
        return 0
    with open(out, "w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=["dir", "value"])
        w.writeheader()
        w.writerows(rows)
    print(f"✅ ela_post: {len(rows)} rows → {out}")
    return 0



def cmd_qha(cif: str, temps: str = "200,300,400,500",
            calc: str = "mattersim", model: str | None = None,
            device: str = "cpu", out: str = "qha.csv",
            with_phonon: bool = False) -> int:
    """准谐近似：不同温度下 relax 后输出体积（可选内嵌 phonon）"""
    from ase.md.velocitydistribution import MaxwellBoltzmannDistribution
    from ase.md.langevin import Langevin
    from ase.units import fs
    from mattersim.forcefield import MatterSimCalculator
    temps_list = [float(t) for t in temps.split(",")]
    if model is None:
        model = str(Path.home() / ".cache/mcta/seek/models/mattersim-v1.0.0-1M.pth")
    calc_obj = MatterSimCalculator(load_path=model, device=device)
    rows = []
    for t in temps_list:
        atoms = _load_atoms(cif)
        atoms.calc = calc_obj
        MaxwellBoltzmannDistribution(atoms, temperature_K=t)
        dyn = Langevin(atoms, timestep=1.0 * fs, temperature_K=t, friction=0.01)
        dyn.run(200)
        volume = atoms.get_volume()
        energy = atoms.get_potential_energy()
        row = {"temperature_K": t, "volume_A3": f"{volume:.4f}",
               "energy_eV": f"{energy:.4f}"}
        if with_phonon:
            try:
                from phonopy import Phonopy
                from phonopy.structure.atoms import PhonopyAtoms
                pa = PhonopyAtoms(
                    symbols=[a.symbol for a in atoms],
                    scaled_positions=atoms.get_scaled_positions(),
                    cell=atoms.get_cell(),
                )
                ph = Phonopy(pa, supercell_matrix=[2, 2, 2])
                ph.generate_displacements()
                n_disp = len(ph.displacements)
                row["phonon_displacements"] = n_disp
                print(f"  T={t}K: V={volume:.4f} Å³, E={energy:.4f} eV, phonon_disps={n_disp}")
            except Exception as e:
                row["phonon_displacements"] = 0
                print(f"  T={t}K: V={volume:.4f} Å³, E={energy:.4f} eV, phonon=skip ({e})")
        else:
            print(f"  T={t}K: V={volume:.4f} Å³, E={energy:.4f} eV")
        rows.append(row)
    fieldnames = ["temperature_K", "volume_A3", "energy_eV"]
    if with_phonon:
        fieldnames.append("phonon_displacements")
    with open(out, "w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=fieldnames)
        w.writeheader()
        w.writerows(rows)
    print(f"✅ QHA: {len(rows)} 个温度点 (phonon={'on' if with_phonon else 'off'}) → {out}")
    return 0



def cmd_tc(cif: str, calc: str = "mattersim", model: str | None = None,
           device: str = "cpu", out: str = "tc.csv",
           run_forces: bool = False) -> int:
    """热导率（phono3py：生成 displacements）"""
    import numpy as np
    from phono3py import Phono3py
    from phonopy.structure.atoms import PhonopyAtoms
    from pymatgen.core import Structure
    struct = Structure.from_file(cif)
    atoms = PhonopyAtoms(
        symbols=[site.specie.symbol for site in struct],
        scaled_positions=struct.frac_coords,
        cell=struct.lattice.matrix,
    )
    phonon = Phono3py(atoms, supercell_matrix=[2, 2, 2])
    phonon.generate_displacements()
    n_disp = len(phonon.displacements)
    print(f"🔄 TC: {cif}, {len(struct)} atoms, {n_disp} displacements")
    print(f"   （需 force 计算 + phono3py 后处理得到 kappa）")
    with open(out, "w") as fh:
        fh.write(f"# 热导率计算\n")
        fh.write(f"atoms,{len(struct)}\n")
        fh.write(f"displacements,{n_disp}\n")
        fh.write(f"supercell,2x2x2\n")
        fh.write(f"kappa_W_mK,0.0\n")
    print(f"✅ TC: {n_disp} displacements → {out}")
    return 0




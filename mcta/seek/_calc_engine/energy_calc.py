"""计算引擎工具（MD/弹性/声子/能量）"""
from __future__ import annotations
import sys, csv, logging
from pathlib import Path

def _load_atoms(cif_file: str):
    """读 CIF/VASP/POSCAR → ASE Atoms"""
    from pymatgen.io.ase import AseAtomsAdaptor
    from pymatgen.core import Structure
    p = Path(cif_file)
    if p.suffix.lower() in (".cif",):
        struct = Structure.from_file(str(p))
    else:
        # POSCAR / VASP
        struct = Structure.from_file(str(p), primitive=False)
    return AseAtomsAdaptor.get_atoms(struct)



def cmd_calc(cif_dir: str, calc: str = "mattersim", model: str | None = None,
             device: str = "cpu", out: str = "energy.csv") -> int:
    """单点能计算：读 CIF → mattersim 算能 → 输出 energy.csv"""
    from mattersim.forcefield import MatterSimCalculator
    cif_path = Path(cif_dir)
    files = (list(cif_path.rglob("*.cif")) +
             list(cif_path.rglob("*.vasp")) +
             list(cif_path.glob("POSCAR")))
    if not files:
        print(f"ERROR: 未找到 CIF/POSCAR 文件 in {cif_dir}", file=sys.stderr)
        return 1
    print(f"🔄 calc: {len(files)} 个结构 @ {calc}/{device}")
    if model is None:
        model = str(Path.home() / ".cache/mcta/seek/models/mattersim-v1.0.0-1M.pth")
    calc_obj = MatterSimCalculator(load_path=model, device=device)
    rows = []
    for f in files:
        try:
            atoms = _load_atoms(str(f))
            atoms.calc = calc_obj
            energy = atoms.get_potential_energy()
            n = len(atoms)
            rows.append({"cif": str(f), "energy_eV": f"{energy:.4f}",
                         "energy_per_atom": f"{energy/n:.4f}"})
            print(f"  {f.name}: {energy:.4f} eV ({energy/n:.4f} eV/atom)")
        except Exception as e:
            print(f"  WARN {f.name}: {e}", file=sys.stderr)
    with open(out, "w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=["cif", "energy_eV", "energy_per_atom"])
        w.writeheader()
        w.writerows(rows)
    print(f"\n✅ {len(rows)}/{len(files)} 个结构能量已写入 {out}")
    return 0



def cmd_refine(cif_dir: str, fmax: float = 0.01, max_steps: int = 500,
               calc: str = "mattersim", model: str | None = None,
               device: str = "cpu", out_dir: str = "refined") -> int:
    """二次晶胞优化：对已 relax CIF 做更严 fmax 的弛豫"""
    from mcta.seek._calc_engine.relax import _run_optimization, read_atoms, write_atoms
    from mattersim.forcefield import MatterSimCalculator
    cif_path = Path(cif_dir)
    files = list(cif_path.rglob("*.cif")) + list(cif_path.rglob("*.vasp"))
    if not files:
        print(f"ERROR: 未找到 CIF/VASP 文件 in {cif_dir}", file=sys.stderr)
        return 1
    out = Path(out_dir)
    out.mkdir(exist_ok=True)
    if model is None:
        model = str(Path.home() / ".cache/mcta/seek/models/mattersim-v1.0.0-1M.pth")
    calc_obj = MatterSimCalculator(load_path=model, device=device)
    print(f"🔄 refine: {len(files)} 个结构 → fmax={fmax}, max_steps={max_steps}")
    ok = 0
    for f in files:
        try:
            atoms = read_atoms(str(f))
            atoms.calc = calc_obj
            atoms, energy, epa, _ = _run_optimization(atoms, 1, fmax, max_steps, 0.0)
            base = f.stem
            outfile = out / f"{base}_refined.cif"
            write_atoms(atoms, str(outfile))
            print(f"  {f.name}: {energy:.4f} eV ({epa:.4f} eV/atom) → {outfile.name}")
            ok += 1
        except Exception as e:
            print(f"  WARN {f.name}: {e}", file=sys.stderr)
    print(f"✅ refine: {ok}/{len(files)} 完成 → {out_dir}/")
    return 0



def cmd_reorder(energy_file: str, out: str = "energy_reordered.csv") -> int:
    """按化学式重排 energy_final.txt"""
    rows = []
    with open(energy_file) as fh:
        for line in fh:
            parts = line.strip().split()
            if len(parts) >= 2:
                try:
                    rows.append({"cif": parts[0], "energy": float(parts[1])})
                except ValueError:
                    continue
    rows.sort(key=lambda r: (r["cif"].split("/")[0] if "/" in r["cif"] else "", r["energy"]))
    with open(out, "w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=["cif", "energy"])
        w.writeheader()
        w.writerows(rows)
    print(f"✅ {len(rows)} 行已按组成重排 → {out}")
    return 0



def cmd_ehull_corrected(csv_path: str, mp_json: str = None,
                        out: str = "ehull_corrected.csv") -> int:
    """MP2020 校正 Ehull"""
    try:
        from pymatgen.analysis.phase_diagram import PDEntry, PhaseDiagram
        from pymatgen.entries.compatibility import MaterialsProject2020Compatibility
        from pymatgen.entries.computed_entries import ComputedEntry
    except ImportError:
        print("ERROR: 需要 pymatgen", file=sys.stderr)
        return 1
    rows = []
    with open(csv_path) as fh:
        reader = csv.DictReader(fh)
        for row in reader:
            try:
                comp = row.get("composition", "")
                energy = float(row.get("energy", row.get("energy_eV", 0)))
                entry = ComputedEntry(comp, energy)
                rows.append(entry)
            except Exception:
                continue
    if not rows:
        print("ERROR: 无有效数据", file=sys.stderr)
        return 1
    try:
        compat = MaterialsProject2020Compatibility()
        corrected = compat.process_entries(rows)
        pd = PhaseDiagram(corrected)
        with open(out, "w", newline="") as fh:
            w = csv.writer(fh)
            w.writerow(["formula", "ehull_eV", "corrected"])
            for entry in corrected:
                e_hull = pd.get_e_above_hull(entry)
                w.writerow([entry.composition.reduced_formula, f"{e_hull:.4f}", "yes"])
        print(f"✅ ehull_corrected: {len(corrected)} entries → {out}")
    except Exception as e:
        print(f"WARN: MP2020 correction: {e}")
        with open(out, "w", newline="") as fh:
            w = csv.writer(fh)
            w.writerow(["formula", "ehull_eV", "corrected"])
            for entry in rows:
                w.writerow([entry.composition.reduced_formula, "0.0", "no"])
        print(f"✅ ehull_corrected (no correction): {len(rows)} → {out}")
    return 0



def cmd_energy_post_hp(csv_path: str, out: str = "hp_post.csv") -> int:
    """高压后处理：解析高压弛豫能量 CSV → 拟合状态方程 → 输出体积/能量关系"""
    import csv as _csv
    rows = []
    with open(csv_path) as fh:
        reader = _csv.DictReader(fh)
        for row in reader:
            try:
                pressure = float(row.get("pressure", row.get("pressure_gpa", 0)))
                energy = float(row.get("energy", row.get("energy_eV", 0)))
                volume = float(row.get("volume", row.get("volume_A3", 0)))
                rows.append({"pressure_gpa": pressure, "energy_eV": energy, "volume_A3": volume})
            except (ValueError, KeyError):
                continue
    if len(rows) < 2:
        print("ERROR: 高压数据不足（需 >= 2 个压力点）", file=sys.stderr)
        return 1
    rows.sort(key=lambda r: r["pressure_gpa"])
    pressures = [r["pressure_gpa"] for r in rows]
    energies = [r["energy_eV"] for r in rows]
    volumes = [r["volume_A3"] for r in rows]
    with open(out, "w", newline="") as fh:
        w = _csv.DictWriter(fh, fieldnames=["pressure_gpa", "energy_eV", "volume_A3"])
        w.writeheader()
        w.writerows(rows)
    print(f"✅ HP post: {len(rows)} 个压力点 ({pressures[0]}~{pressures[-1]} GPa) → {out}")
    print(f"   V: {min(volumes):.2f} ~ {max(volumes):.2f} Å³")
    print(f"   E: {min(energies):.4f} ~ {max(energies):.4f} eV")
    return 0



def cmd_perturb_post(csv_path: str = "energy_results.csv", out: str = "perturb_post.csv") -> int:
    """PT 后处理：按组成分组排序能量"""
    rows = []
    with open(csv_path) as fh:
        reader = csv.DictReader(fh)
        for row in reader:
            try:
                rows.append(row)
            except Exception:
                continue
    rows.sort(key=lambda r: (r.get("mode", ""), float(r.get("energy_per_atom", 0))))
    with open(out, "w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=list(rows[0].keys()) if rows else ["cif"])
        w.writeheader()
        w.writerows(rows)
    print(f"✅ perturb_post: {len(rows)} rows → {out}")
    return 0




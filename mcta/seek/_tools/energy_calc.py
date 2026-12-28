"""能量计算与后处理工具。

后处理严格对齐 GEWUM 的数据格式与语义：
- ``reorder``        -> RDworkflows/reorder_energy.py（CSV 6 列、按化学式 gcd 除能量、排序）
- ``energy-post``    -> RDworkflows/energy_post.py（DB 驱动、能隙贪心筛选、CIF 导出）
- ``energy-post-hp`` -> RDworkflows/energy_post_hp.py（DB 驱动、压力容差、焓 E+PV、能隙筛选）
- ``ehull-corr``     -> common/ehull/Ehull_compatibility.py（MP2020 校正 / 自洽凸包，无 0.0 兜底）
- ``perturb-post``   -> PTworkflows/energy_post_pt.py（CIF 提取化学式 + 0_final_result_tot.txt）
"""
from __future__ import annotations

import csv
import math
import re
import sys
from pathlib import Path


def _load_atoms(cif_file: str):
    """读 CIF/VASP/POSCAR → ASE Atoms"""
    from pymatgen.core import Structure
    from pymatgen.io.ase import AseAtomsAdaptor

    p = Path(cif_file)
    struct = Structure.from_file(str(p), primitive=False if p.suffix.lower() != ".cif" else True)
    return AseAtomsAdaptor.get_atoms(struct)


def _build_calculator(calc: str, model: str | None, device: str):
    from mcta.seek._tools.mechanical import _build_calculator as _bc
    return _bc(calc, model, device)


def _formula_from_cif_text(cif_text: str) -> str:
    """从 CIF 文本解析完整化学式（GEWUM 风格，无空格）。"""
    try:
        from pymatgen.core import Structure
        s = Structure.from_str(cif_text, fmt="cif")
        return s.composition.formula.replace(" ", "")
    except Exception:
        m = re.search(r"_chemical_formula_sum\s+'?([^'\n]+)'?", cif_text)
        return m.group(1).strip().replace(" ", "") if m else "Unknown"


def _formula_gcd(formula: str) -> int:
    counts = [int(n) if n else 1 for _, n in re.findall(r"([A-Z][a-z]*)(\d*)", formula)]
    if not counts:
        return 1
    return math.gcd(*counts)


def _base_name(cif_name: str) -> str:
    return cif_name[:-4] if cif_name.lower().endswith(".cif") else cif_name


def _read_csv_rows(path: str | Path) -> list[dict[str, str]]:
    with open(path, newline="", encoding="utf-8-sig") as fh:
        return list(csv.DictReader(fh))


def _write_csv(path: str | Path, fieldnames: list[str], rows: list[dict]) -> None:
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    with open(p, "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=fieldnames)
        w.writeheader()
        w.writerows(rows)


# --------------------------------------------------------------------------
# 单点能 / 精修
# --------------------------------------------------------------------------

def cmd_calc(cif_dir: str, calc: str = "mattersim", model: str | None = None,
             device: str = "cpu", out: str = "energy.csv") -> int:
    """单点能计算：读 CIF → uMLIP 算能 → 输出 energy.csv"""
    cif_path = Path(cif_dir)
    files = (list(cif_path.rglob("*.cif")) +
             list(cif_path.rglob("*.vasp")) +
             list(cif_path.glob("POSCAR")))
    if not files:
        print(f"ERROR: 未找到 CIF/POSCAR 文件 in {cif_dir}", file=sys.stderr)
        return 1
    print(f"🔄 calc: {len(files)} 个结构 @ {calc}/{device}")
    try:
        calc_obj = _build_calculator(calc, model, device)
    except Exception as e:  # noqa: BLE001
        print(f"ERROR: 初始化计算器失败：{type(e).__name__}: {e}", file=sys.stderr)
        return 1
    rows = []
    for f in files:
        try:
            atoms = _load_atoms(str(f))
            atoms.calc = calc_obj
            energy = float(atoms.get_potential_energy())
            n = len(atoms)
            rows.append({"cif": str(f), "energy_eV": f"{energy:.4f}",
                         "energy_per_atom": f"{energy / n:.4f}"})
            print(f"  {f.name}: {energy:.4f} eV ({energy / n:.4f} eV/atom)")
        except Exception as e:  # noqa: BLE001
            print(f"  WARN {f.name}: {type(e).__name__}: {e}", file=sys.stderr)
    _write_csv(out, ["cif", "energy_eV", "energy_per_atom"], rows)
    print(f"\n✅ {len(rows)}/{len(files)} 个结构能量已写入 {out}")
    return 0


def cmd_refine(cif_dir: str, fmax: float = 0.01, max_steps: int = 500,
               calc: str = "mattersim", model: str | None = None,
               device: str = "cpu", out_dir: str = "refined") -> int:
    """二次晶胞优化：对已 relax CIF 做更严 fmax 的弛豫"""
    from mcta.seek._calc_engine.relax import _run_optimization, read_atoms, write_atoms

    cif_path = Path(cif_dir)
    files = list(cif_path.rglob("*.cif")) + list(cif_path.rglob("*.vasp"))
    if not files:
        print(f"ERROR: 未找到 CIF/VASP 文件 in {cif_dir}", file=sys.stderr)
        return 1
    out = Path(out_dir)
    out.mkdir(exist_ok=True)
    try:
        calc_obj = _build_calculator(calc, model, device)
    except Exception as e:  # noqa: BLE001
        print(f"ERROR: 初始化计算器失败：{type(e).__name__}: {e}", file=sys.stderr)
        return 1
    print(f"🔄 refine: {len(files)} 个结构 → fmax={fmax}, max_steps={max_steps}")
    ok = 0
    for f in files:
        try:
            atoms = read_atoms(str(f))
            atoms.calc = calc_obj
            atoms, energy, epa, _ = _run_optimization(atoms, 1, fmax, max_steps, 0.0)
            outfile = out / f"{f.stem}_refined.cif"
            write_atoms(atoms, str(outfile))
            print(f"  {f.name}: {energy:.4f} eV ({epa:.4f} eV/atom) → {outfile.name}")
            ok += 1
        except Exception as e:  # noqa: BLE001
            print(f"  WARN {f.name}: {type(e).__name__}: {e}", file=sys.stderr)
    print(f"✅ refine: {ok}/{len(files)} 完成 → {out_dir}/")
    return 0


# --------------------------------------------------------------------------
# reorder（GEWUM RDworkflows/reorder_energy.py）
# --------------------------------------------------------------------------

def cmd_reorder(energy_file: str = "energy_final.txt",
                out: str = "sorted_energy_final.txt") -> int:
    """按化学式 gcd 折算能量并排序（GEWUM reorder_energy.py）。

    支持 GEWUM 6 列 ``energy_final.txt``：
    ``Chemical_Formula,CIF_Base_Name,Total_Energy_eV,Energy_per_Atom_eV,Relaxed_CIF_Path,SG_ori``；
    输出 ``Chemical_Formula,Relaxed_CIF_Path,Energy_eV_per_Atom``（按能量升序）。
    也兼容旧的两列 ``cif energy`` 格式。
    """
    p = Path(energy_file)
    if not p.is_file():
        print(f"ERROR: 找不到能量文件 {energy_file}", file=sys.stderr)
        return 1
    rows = []
    with open(p, newline="", encoding="utf-8-sig") as fh:
        header = fh.readline()
        if "Chemical_Formula" in header or "," in header:
            for line in fh:
                parts = [x.strip() for x in line.split(",")]
                if len(parts) < 6:
                    continue
                formula, base_name, energy_s, _, cif_path = parts[:5]
                try:
                    energy = float(energy_s)
                except ValueError:
                    continue
                adj = energy / _formula_gcd(formula)
                rows.append({"Chemical_Formula": formula,
                             "Relaxed_CIF_Path": cif_path,
                             "Energy_eV_per_Atom": f"{adj:.3g}"})
            rows.sort(key=lambda r: float(r["Energy_eV_per_Atom"]))
            _write_csv(out, ["Chemical_Formula", "Relaxed_CIF_Path", "Energy_eV_per_Atom"], rows)
        else:
            for line in [header] + fh.readlines():
                parts = line.strip().split()
                if len(parts) >= 2:
                    try:
                        rows.append({"cif": parts[0], "energy": float(parts[1])})
                    except ValueError:
                        continue
            rows.sort(key=lambda r: (r["cif"].split("/")[0], r["energy"]))
            _write_csv(out, ["cif", "energy"], rows)
    print(f"✅ reorder: {len(rows)} 行已按组成折算并排序 → {out}")
    return 0


# --------------------------------------------------------------------------
# energy-post（GEWUM RDworkflows/energy_post.py，DB 驱动）
# --------------------------------------------------------------------------

def cmd_energy_post(db_dir: str = ".", gap: float = 0.005, max_n: int = 5,
                    out: str = "0_final_results.txt", cif_dir: str = "0_cif_final") -> int:
    """DB 驱动的能量后处理：能隙贪心筛选 + 导出选中 CIF。"""
    from mcta.seek._db.db import CifDatabase

    base = Path(db_dir)
    if not (base / "structures.db").is_file():
        print(f"ERROR: {base}/structures.db 不存在", file=sys.stderr)
        return 1
    with CifDatabase(str(base)) as db:
        rows = db.query_relaxed_for_post()
    if not rows:
        print("ERROR: 无 relaxed 能量记录", file=sys.stderr)
        return 1
    fields = ["Chemical_Formula", "CIF_Base_Name", "Total_Energy_eV",
              "Energy_per_Atom_eV", "Relaxed_CIF_Path", "SG_ori"]
    all_data = []
    for r in rows:
        cif_text = r.get("cif_content") or ""
        formula = r.get("formula") or _formula_from_cif_text(cif_text)
        sg = str(r["sg_number"])
        name = r["cif_name"]
        all_data.append({
            "Chemical_Formula": formula,
            "CIF_Base_Name": _base_name(name),
            "Total_Energy_eV": r["energy"],
            "Energy_per_Atom_eV": r["energy_per_atom"],
            "Relaxed_CIF_Path": f"db://{sg}/{name}",
            "SG_ori": sg,
            "_cif_content": cif_text,
            "_sg": sg,
            "_base": _base_name(name),
            "_formula": formula,
        })
    _write_csv(base / "energy_final.txt", fields,
               [{k: d[k] for k in fields} for d in all_data])
    all_data.sort(key=lambda d: float(d["Energy_per_Atom_eV"]))
    selected, last = [], None
    for d in all_data:
        if len(selected) >= max_n:
            break
        e = float(d["Energy_per_Atom_eV"])
        if last is None or e - last >= gap:
            selected.append(d)
            last = e
    _write_csv(base / out, fields, [{k: d[k] for k in fields} for d in selected])
    cif_out = base / cif_dir
    cif_out.mkdir(parents=True, exist_ok=True)
    chem = base.name
    for idx, d in enumerate(selected, 1):
        name = (f"{chem}_{d['_formula']}_{d['_sg']}_{d['_base']}_spaced_{idx}.cif")
        (cif_out / name).write_text(d["_cif_content"], encoding="utf-8")
    print(f"✅ energy-post: {len(all_data)} 条记录，选中 {len(selected)} 个 → {out}, {cif_dir}/")
    return 0


# --------------------------------------------------------------------------
# energy-post-hp（GEWUM RDworkflows/energy_post_hp.py，DB 驱动）
# --------------------------------------------------------------------------

def cmd_energy_post_hp(csv_path: str = ".", out: str = "0_final_results.txt",
                       pressure: float = 100.0, tolerance: float = 5.0,
                       gap: float = 0.005, max_n: int = 5,
                       cif_dir: str = "0_cif_final",
                       energy_out: str = "energy_final.txt") -> int:
    """高压后处理：压力容差过滤 + 焓 E+PV + 焓差贪心筛选 + CIF 导出。

    ``csv_path`` 指向含 ``structures.db`` 的目录（DB 模式，推荐），
    或直接给出含 ``final_pressure`` / ``energy_eV`` / ``volume_A3`` 的 CSV（CSV 模式）。
    """
    base = Path(csv_path)
    fields = ["Chemical_Formula", "CIF_Base_Name", "Total_Energy_eV",
              "Energy_per_Atom_eV", "Final_Pressure_GPa",
              "Enthalpy_per_Atom_eV", "Corrected_Enthalpy_per_Atom_eV",
              "Relaxed_CIF_Path", "SG_ori"]

    if base.is_dir() and (base / "structures.db").is_file():
        from mcta.seek._db.db import CifDatabase
        with CifDatabase(str(base)) as db:
            rows = db.query_relaxed_for_post()
        all_data = []
        no_hp = outside = 0
        for r in rows:
            if r.get("final_pressure") is None or r.get("corrected_enthalpy_per_atom") is None:
                no_hp += 1
                continue
            if abs(float(r["final_pressure"]) - pressure) > tolerance:
                outside += 1
                continue
            cif_text = r.get("cif_content") or ""
            formula = r.get("formula") or _formula_from_cif_text(cif_text)
            sg = str(r["sg_number"])
            name = r["cif_name"]
            all_data.append({
                "Chemical_Formula": formula,
                "CIF_Base_Name": _base_name(name),
                "Total_Energy_eV": r["energy"],
                "Energy_per_Atom_eV": r["energy_per_atom"],
                "Final_Pressure_GPa": r["final_pressure"],
                "Enthalpy_per_Atom_eV": r.get("enthalpy_per_atom"),
                "Corrected_Enthalpy_per_Atom_eV": r["corrected_enthalpy_per_atom"],
                "Relaxed_CIF_Path": f"db://{sg}/{name}",
                "SG_ori": sg,
                "_cif_content": cif_text,
                "_sg": sg,
                "_base": _base_name(name),
                "_formula": formula,
            })
        if no_hp:
            print(f"[energy-post-hp] 跳过 {no_hp} 条缺少高压字段的记录")
        if outside:
            print(f"[energy-post-hp] 跳过 {outside} 条超出压力容差 ±{tolerance} GPa 的记录")
    elif base.is_file():
        rows = _read_csv_rows(base)
        all_data = []
        # 1 GPa = 0.0062415091 eV/Å³；每原子焓 H = E/atom + P·V/atom
        gpa_to_ev_a3 = 0.006241509074460763
        for r in rows:
            try:
                p = float(r.get("Final_Pressure_GPa", r.get("pressure_gpa", r.get("pressure", 0))))
                e = float(r.get("Total_Energy_eV", r.get("energy_eV", r.get("energy", 0))))
                v = float(r.get("Volume_A3", r.get("volume_A3", r.get("volume", 0))))
                natoms = int(float(r.get("N_atoms", r.get("n_atoms", 1))))
            except (ValueError, TypeError, KeyError):
                continue
            if abs(p - pressure) > tolerance:
                continue
            h = e / natoms + p * gpa_to_ev_a3 * v / natoms
            formula = r.get("Chemical_Formula", r.get("formula", ""))
            cif_path = r.get("Relaxed_CIF_Path", r.get("cif", ""))
            base_name = r.get("CIF_Base_Name") or _base_name(Path(cif_path).name)
            sg = str(r.get("SG_ori", r.get("sg", "")))
            all_data.append({
                "Chemical_Formula": formula,
                "CIF_Base_Name": base_name,
                "Total_Energy_eV": e,
                "Energy_per_Atom_eV": e / natoms,
                "Final_Pressure_GPa": p,
                "Enthalpy_per_Atom_eV": h,
                "Corrected_Enthalpy_per_Atom_eV": h,
                "Relaxed_CIF_Path": cif_path,
                "SG_ori": sg,
                "_sg": sg,
                "_base": base_name,
                "_formula": formula,
                "_cif_content": None,
            })
        base = base.parent
    else:
        print(f"ERROR: {csv_path} 不是目录或 CSV 文件", file=sys.stderr)
        return 1

    if not all_data:
        print("ERROR: 压力容差内无有效数据", file=sys.stderr)
        return 1
    _write_csv(base / energy_out, fields, [{k: d[k] for k in fields} for d in all_data])
    all_data.sort(key=lambda d: float(d["Corrected_Enthalpy_per_Atom_eV"]))
    selected, last = [], None
    for d in all_data:
        if len(selected) >= max_n:
            break
        h = float(d["Corrected_Enthalpy_per_Atom_eV"])
        if last is None or h - last >= gap:
            selected.append(d)
            last = h
    _write_csv(base / out, fields, [{k: d[k] for k in fields} for d in selected])
    if any(d.get("_cif_content") for d in selected):
        cif_out = base / cif_dir
        cif_out.mkdir(parents=True, exist_ok=True)
        chem = base.name
        for idx, d in enumerate(selected, 1):
            if d["_cif_content"]:
                name = (f"{chem}_{d['_formula']}_{d['_sg']}_{d['_base']}_hp_{idx}.cif")
                (cif_out / name).write_text(d["_cif_content"], encoding="utf-8")
    print(f"✅ energy-post-hp (P={pressure}±{tolerance} GPa): {len(all_data)} 条，"
          f"选中 {len(selected)} 个 → {out}")
    return 0


# --------------------------------------------------------------------------
# ehull-corr（复用 mcta.seek._calc_engine.ehull 的正确凸包逻辑）
# --------------------------------------------------------------------------

def cmd_ehull_corrected(csv_path: str = "ehull.csv", mp_json: str | None = None,
                        out: str = "ehull_corrected.csv", *, api_key: str | None = None,
                        compat: bool = True, self_hull: bool = False,
                        element_dir: str | None = None) -> int:
    """MP2020 校正 Ehull（Chemical_Formula / Total_Energy_eV 或 3 列格式）。"""
    if not Path(csv_path).is_file():
        print(f"ERROR: 找不到输入 CSV {csv_path}", file=sys.stderr)
        return 1
    if not (mp_json or api_key):
        print("ERROR: 计算凸包需要 --mp-json（离线 MP JSON）或 --api-key（MP API key）",
              file=sys.stderr)
        return 1
    from mcta.seek._calc_engine.ehull import (
        get_above_hull_and_formation_energy, get_self_hull,
    )
    try:
        if self_hull:
            df = get_self_hull(csv_path, mp_data_path=mp_json,
                               use_compatibility=compat, element_dir=element_dir)
        else:
            df = get_above_hull_and_formation_energy(
                csv_path, mp_api_key=api_key, mp_data_path=mp_json,
                use_compatibility=compat)
    except Exception as e:  # noqa: BLE001
        print(f"ERROR: Ehull 计算失败：{type(e).__name__}: {e}", file=sys.stderr)
        return 1
    Path(out).parent.mkdir(parents=True, exist_ok=True)
    df.to_csv(out, index=False)
    if "status" in df.columns:
        ok = int((df["status"] == "Success").sum())
        print(f"✅ ehull-corr: {ok}/{len(df)} 成功 → {out}")
        return 0 if ok > 0 else 1
    print(f"✅ ehull-corr: {len(df)} 条 → {out}")
    return 0


# --------------------------------------------------------------------------
# perturb-post（GEWUM PTworkflows/energy_post_pt.py）
# --------------------------------------------------------------------------

def cmd_perturb_post(csv_path: str = "energy_results.csv",
                     out: str = "perturb_post.csv",
                     result_txt: str = "0_final_result_tot.txt") -> int:
    """PT 后处理：从 CIF 提取化学式，生成 6 列全局结果表 + 排序 CSV。"""
    p = Path(csv_path)
    if not p.is_file():
        print(f"ERROR: 找不到 {csv_path}", file=sys.stderr)
        return 1
    chem_dir = p.parent.name
    records = []
    with open(p, newline="", encoding="utf-8-sig") as fh:
        reader = csv.reader(fh)
        try:
            next(reader)
        except StopIteration:
            pass
        for row in reader:
            if len(row) < 4:
                continue
            base_name, e_tot_s, e_pa_s, cif_path = (x.strip() for x in row[:4])
            try:
                e_tot, e_pa = float(e_tot_s), float(e_pa_s)
            except ValueError:
                continue
            formula = "Unknown"
            if cif_path and Path(cif_path).is_file():
                try:
                    from pymatgen.core import Structure
                    formula = Structure.from_file(cif_path).composition.formula.replace(" ", "")
                except Exception:
                    pass
            records.append({
                "Chemical_Formula": formula,
                "CIF_Base_Name": base_name,
                "Total_Energy_eV": e_tot,
                "Energy_per_Atom_eV": e_pa,
                "Relaxed_CIF_Path": cif_path,
                "SG_ori": chem_dir,
            })
    if not records:
        print("ERROR: 无有效数据行", file=sys.stderr)
        return 1
    fields = ["Chemical_Formula", "CIF_Base_Name", "Total_Energy_eV",
              "Energy_per_Atom_eV", "Relaxed_CIF_Path", "SG_ori"]
    _write_csv(p.parent / result_txt, fields, records)
    sorted_rows = sorted(records, key=lambda r: (r["SG_ori"], r["Energy_per_Atom_eV"]))
    _write_csv(out, fields, sorted_rows)
    print(f"✅ perturb-post: {len(records)} 行 → {result_txt}, {out}")
    return 0

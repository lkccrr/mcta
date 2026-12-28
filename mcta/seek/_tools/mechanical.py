"""力学与热学计算工具（ELA / QHA / TC）。

- ``ela``      -> 完整 6×6 弹性常数张量（21 组应变，含耦合剪切项 C12..C56），
  可选固定晶胞离子弛豫，Voigt–Reuss–Hill 多晶平均 B/E/G/Poisson/P-wave/Pugh/Vickers；
  ``ela-post`` 兼容 GEWUM ``post_ela_uMLIP.py`` 的 ``ela_tot.dat`` 表格。
- ``qha``      -> GEWUM QHAworkflows：体积扫描（默认 0.95–1.05 共 11 点）+ 定体积弛豫
  + phonopy 声子热性质 + EOS/Gibbs 求平衡体积、热膨胀、热容、熵。
- ``tc``       -> GEWUM common/thermal：``fc3``（phono3py + uMLIP 三阶力常数）与
  ``post``（phono3py BTE 热导率 kappa）两段流程。
"""
from __future__ import annotations

import csv
import re
import sys
from pathlib import Path

# 1 eV/Å³ = 160.21766208 GPa；1 eV = 96.48533212 kJ/mol
_EV_A3_TO_GPA = 160.21766208
_KJ_MOL_TO_EV = 96.48533212
_GPA_TO_EV_A3 = 1.0 / _EV_A3_TO_GPA
# 1 GPa = 6.241509074460763e-3 eV/Å³；焓 eV/atom = E/atom + P(GPa)*V(Å³)/atom*GPA_TO_EV_A3
_VOIGT_PAIRS = [(0, 0), (1, 1), (2, 2), (1, 2), (0, 2), (0, 1)]


def _load_atoms(cif_file: str):
    from pymatgen.core import Structure
    from pymatgen.io.ase import AseAtomsAdaptor

    p = Path(cif_file)
    struct = Structure.from_file(str(p), primitive=False if p.suffix.lower() != ".cif" else True)
    return AseAtomsAdaptor.get_atoms(struct)


def _build_calculator(calc: str, model: str | None, device: str):
    """按 --calc/--model 构建统一 uMLIP 计算器（mattersim / dpa3）。"""
    from mcta.seek._calc_engine import umlip

    calc_name, resolved = umlip.parse_calc_spec(calc or "mattersim", model)
    if not calc_name:
        calc_name = "mattersim"
    return umlip.build_calculator(calc_name, resolved, device=device)


def _write_csv(path: str | Path, fieldnames: list[str], rows: list[dict]) -> None:
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    with open(p, "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=fieldnames)
        w.writeheader()
        w.writerows(rows)


def _deform_atoms(atoms, direction: int, delta: float):
    """按 Voigt 方向施加小应变（3/4/5 为工程剪应变，对称矩阵非对角元 delta/2）。"""
    import numpy as np

    f = np.eye(3)
    if direction < 3:
        f[direction, direction] += delta
    else:
        a, b = _VOIGT_PAIRS[direction]
        f[a, b] = 0.5 * delta
        f[b, a] = 0.5 * delta
    strained = atoms.copy()
    strained.set_cell(np.asarray(atoms.cell, dtype=float) @ f.T, scale_atoms=True)
    return strained


def _deform_two(atoms, i: int, j: int, di: float, dj: float):
    """同时施加两组 Voigt 应变，用于求解 C_ij 耦合项。"""
    import numpy as np

    f = np.eye(3)
    for d, delta in ((i, di), (j, dj)):
        if d < 3:
            f[d, d] += delta
        else:
            a, b = _VOIGT_PAIRS[d]
            f[a, b] += 0.5 * delta
            f[b, a] += 0.5 * delta
    strained = atoms.copy()
    strained.set_cell(np.asarray(atoms.cell, dtype=float) @ f.T, scale_atoms=True)
    return strained


def _relax_positions(atoms, calc_obj, fmax: float = 0.01, steps: int = 200):
    """固定晶胞，仅弛豫内部原子坐标。"""
    from ase.optimize import BFGS

    a = atoms.copy()
    a.calc = calc_obj
    opt = BFGS(a, logfile=None)
    opt.run(fmax=fmax, steps=steps)
    return a


def _energy(atoms, calc_obj, *, relax_ions: bool = False,
            fmax: float = 0.01, steps: int = 200) -> float:
    a = atoms
    if relax_ions:
        a = _relax_positions(atoms, calc_obj, fmax=fmax, steps=steps)
    else:
        a = atoms.copy()
        a.calc = calc_obj
    return float(a.get_potential_energy())


def _quadratic_curvature(xs, ys) -> float:
    import numpy as np
    return float(np.polyfit(np.asarray(xs, dtype=float),
                            np.asarray(ys, dtype=float), 2)[0])


def _hill_moduli(C: "object") -> dict[str, float]:
    """由 6×6 弹性矩阵（GPa）计算 Voigt–Reuss–Hill 多晶弹性模量及硬度估计。"""
    import numpy as np

    S = np.linalg.inv(C)
    B_voigt = (C[0, 0] + C[1, 1] + C[2, 2]
               + 2 * (C[0, 1] + C[0, 2] + C[1, 2])) / 9.0
    B_reuss = 1.0 / float(S[0, 0] + S[1, 1] + S[2, 2]
                          + 2 * (S[0, 1] + S[0, 2] + S[1, 2]))
    G_voigt = (C[0, 0] + C[1, 1] + C[2, 2] - C[0, 1] - C[0, 2] - C[1, 2]
               + 3 * (C[3, 3] + C[4, 4] + C[5, 5])) / 15.0
    G_reuss = 15.0 / float(
        4 * (S[0, 0] + S[1, 1] + S[2, 2] - S[0, 1] - S[0, 2] - S[1, 2])
        + 3 * (S[3, 3] + S[4, 4] + S[5, 5]))
    B = 0.5 * (B_voigt + B_reuss)
    G = 0.5 * (G_voigt + G_reuss)
    E = 9.0 * B * G / (3.0 * B + G) if (3.0 * B + G) > 0 else 0.0
    nu = (3.0 * B - 2.0 * G) / (2.0 * (3.0 * B + G)) if (3.0 * B + G) > 0 else 0.0
    PM = C[0, 0] + 2.0 * (C[3, 3] + C[4, 4] + C[5, 5]) / 3.0  # P-wave modulus estimate
    bg = B / G if G > 0 else float("nan")
    vh6 = 2.0 * (G ** 3) / (B ** 2) * 0.1 if B > 0 else 0.0  # Chen's model (GPa)
    vh7 = 0.51 * (G ** 3) / (B ** 2) if B > 0 else 0.0        # Tian's model (GPa)
    return {
        "B": B, "E": E, "G": G, "V": nu, "PM": PM,
        "B/G": bg, "VH6": vh6, "VH7": vh7,
    }


def cmd_ela(cif: str, calc: str = "mattersim", model: str | None = None,
            device: str = "cpu", out: str = "elastic.csv", *,
            delta: float = 0.01, relax_ions: bool = False, fmax: float = 0.01,
            relax_steps: int = 200, write_ela_dat: bool = False) -> int:
    """完整 6×6 弹性常数张量 + Voigt–Reuss–Hill 多晶模量（GEWUM ELA 对齐）。"""
    import numpy as np

    try:
        calc_obj = _build_calculator(calc, model, device)
        atoms = _load_atoms(cif)
    except Exception as e:  # noqa: BLE001
        print(f"ERROR: 初始化弹性常数计算失败：{type(e).__name__}: {e}", file=sys.stderr)
        return 1
    atoms.calc = calc_obj
    volume = float(atoms.get_volume())
    e0 = _energy(atoms, calc_obj, relax_ions=relax_ions, fmax=fmax, steps=relax_steps)
    grid = (-delta, 0.0, delta)
    scale = 2.0 / volume * _EV_A3_TO_GPA

    C = np.zeros((6, 6), dtype=float)
    for i in range(6):
        es = [e0 if s == 0.0 else _energy(_deform_atoms(atoms, i, s), calc_obj,
                                          relax_ions=relax_ions, fmax=fmax,
                                          steps=relax_steps) for s in grid]
        C[i, i] = _quadratic_curvature(grid, es) * scale
    # C_ij (i<j) 由四组双轴应变交叉项给出
    for i in range(6):
        for j in range(i + 1, 6):
            def _e(si, sj):
                a = _deform_two(atoms, i, j, si, sj)
                return _energy(a, calc_obj, relax_ions=relax_ions,
                               fmax=fmax, steps=relax_steps)
            cross = _e(delta, delta) + _e(-delta, -delta) - _e(delta, -delta) - _e(-delta, delta)
            cij = cross / (4.0 * volume * delta * delta) * _EV_A3_TO_GPA
            C[i, j] = C[j, i] = cij

    # 体积模量：各向同性体积应变拟合
    e_vol = []
    v_vol = []
    for s in grid:
        if s == 0.0:
            e_vol.append(e0)
            v_vol.append(volume)
            continue
        a = atoms.copy()
        a.set_cell(np.asarray(atoms.cell, dtype=float) * (1.0 + s), scale_atoms=True)
        e_vol.append(_energy(a, calc_obj, relax_ions=relax_ions, fmax=fmax, steps=relax_steps))
        v_vol.append(float(a.get_volume()))
    bulk = 2.0 * _quadratic_curvature(v_vol, e_vol) * volume * _EV_A3_TO_GPA
    hill = _hill_moduli(C)
    hill["B"] = bulk

    rows = []
    for i in range(6):
        for j in range(6):
            rows.append({"key": f"C{i+1}{j+1}", "value_GPa": f"{C[i, j]:.4f}"})
    for k in ("B", "E", "G", "V", "PM", "B/G", "VH6", "VH7"):
        rows.append({"key": k, "value_GPa": f"{hill[k]:.4f}"})
    _write_csv(out, ["key", "value_GPa"], rows)

    if write_ela_dat:
        # GEWUM VPKIT/post_ela_uMLIP.py 兼容表格
        ela_dat = Path(out).with_name("ela_tot.dat")
        keys = ["B", "E", "G", "V", "PM", "B/G", "VH6", "VH7"]
        with open(ela_dat, "w", encoding="utf-8") as fh:
            fh.write("\t".join(["Directory"] + keys) + "\n")
            fh.write("\t".join([Path(cif).stem] + [f"{hill[k]:.4f}" for k in keys]) + "\n")
        print(f"  GEWUM ela_tot.dat → {ela_dat}")

    print("✅ 弹性常数 (GPa): " + ", ".join(f"C{i+1}{i+1}={C[i, i]:.2f}" for i in range(6))
          + f", B={bulk:.2f}, E={hill['E']:.2f}, G={hill['G']:.2f} → {out}")
    return 0


_GEWUM_ELA_PROPS = {
    "Bulk Modulus B (GPa)": "B",
    "Young's Modulus E (GPa)": "E",
    "Shear Modulus G (GPa)": "G",
    "Poisson's Ratio v": "V",
    "P-wave Modulus (GPa)": "PM",
    "Pugh's Ratio (B/G)": "B/G",
    "Vickers Hardness (GPa)[6]": "VH6",
    "Vickers Hardness (GPa)[7]": "VH7",
}
_ELA_TOT_KEYS = ["B", "E", "G", "V", "PM", "B/G", "VH6", "VH7"]


def _parse_ela_dat_text(content: str) -> dict[str, str]:
    """解析 VPKIT ``ela.dat`` 多晶平均段（GEWUM post_ela_uMLIP.py 正则）。"""
    idx = content.find("Average mechanical properties of bulk polycrystal:")
    section = content[idx:] if idx >= 0 else content
    out = {}
    for label, key in _GEWUM_ELA_PROPS.items():
        pat = re.compile(rf"\| *{re.escape(label)} *\|.*?\|.*?\|.*?\|.*?\|.*?\| *([\d.eE+-]+) *\|")
        m = pat.search(section)
        if not m:
            pat2 = re.compile(rf"\| *{re.escape(label)} .*?\|.*?\|.*?\| *([\d.eE+-]+) *\|")
            m = pat2.search(section)
        out[key] = m.group(1) if m else "N/A"
    return out


def cmd_ela_post(ela_dat: str = "ela_tot.dat", out: str = "ela_summary.csv") -> int:
    """GEWUM ela_tot.dat 后处理：解析 9 列目录汇总表或 VPKIT ela.dat。

    支持：
    - GEWUM ``ela_tot.dat``（制表符分隔，列 ``Directory B E G V PM B/G VH6 VH7``）；
    - 旧两列 ``dir\\tvalue``；
    - 传入目录时扫描各子目录 ``ela.dat`` 并生成 ``ela_tot.dat``（GEWUM post_ela_uMLIP.py）。
    """
    p = Path(ela_dat)
    if p.is_dir():
        rows = []
        for sub in sorted(p.iterdir()):
            f = sub / "ela.dat"
            if sub.is_dir() and f.is_file():
                vals = _parse_ela_dat_text(f.read_text(encoding="utf-8", errors="replace"))
                rows.append({"Directory": sub.name, **{k: vals.get(k, "N/A") for k in _ELA_TOT_KEYS}})
        if not rows:
            print(f"WARN: {ela_dat} 下未找到任何 ela.dat", file=sys.stderr)
            return 0
        tot = p / "ela_tot.dat"
        with open(tot, "w", encoding="utf-8") as fh:
            fh.write("\t".join(["Directory"] + _ELA_TOT_KEYS) + "\n")
            for r in rows:
                fh.write("\t".join([r["Directory"]] + [str(r[k]) for k in _ELA_TOT_KEYS]) + "\n")
        _write_csv(out, ["Directory"] + _ELA_TOT_KEYS, rows)
        print(f"✅ ela_post: {len(rows)} 目录 → {tot}, {out}")
        return 0

    if not p.is_file():
        print(f"ERROR: 找不到 {ela_dat}", file=sys.stderr)
        return 1
    text = p.read_text(encoding="utf-8", errors="replace")
    lines = [ln for ln in text.splitlines() if ln.strip()]
    if not lines:
        print(f"WARN: {ela_dat} 为空", file=sys.stderr)
        return 0
    first = lines[0].split("\t")
    if len(first) >= 9 or "Directory" in first[0]:
        keys = ["Directory"] + _ELA_TOT_KEYS
        rows = []
        for ln in lines[1:]:
            parts = [x.strip() for x in ln.split("\t")]
            if len(parts) >= 2:
                d = {"Directory": parts[0]}
                for i, k in enumerate(_ELA_TOT_KEYS):
                    d[k] = parts[i + 1] if i + 1 < len(parts) else "N/A"
                rows.append(d)
        _write_csv(out, keys, rows)
        print(f"✅ ela_post: {len(rows)} 行 → {out}")
        return 0
    if "Average mechanical properties" in text or "|" in text:
        vals = _parse_ela_dat_text(text)
        _write_csv(out, ["Directory"] + _ELA_TOT_KEYS,
                   [{"Directory": p.stem, **vals}])
        print(f"✅ ela_post: VPKIT ela.dat → {out}")
        return 0
    rows = []
    for ln in lines:
        parts = ln.replace(",", "\t").split("\t")
        if len(parts) >= 2:
            rows.append({"dir": parts[0].strip(), "value": parts[1].strip()})
    _write_csv(out, ["dir", "value"], rows)
    print(f"✅ ela_post: {len(rows)} 行 → {out}")
    return 0


# --------------------------------------------------------------------------
# QHA（GEWUM QHAworkflows）
# --------------------------------------------------------------------------

def _phonon_thermal_properties(atoms, calc_obj, temperatures,
                               supercell=(2, 2, 2), mesh=(7, 7, 7),
                               amplitude: float = 0.02):
    """用 phonopy 有限位移计算给定结构在指定温度下的简谐自由能(kJ/mol)、熵、热容。"""
    import numpy as np
    from ase import Atoms
    from phonopy import Phonopy
    from phonopy.structure.atoms import PhonopyAtoms

    unitcell = PhonopyAtoms(
        symbols=[str(s) for s in atoms.get_chemical_symbols()],
        cell=np.asarray(atoms.cell, dtype=float),
        scaled_positions=np.asarray(atoms.get_scaled_positions(), dtype=float),
        masses=np.asarray(atoms.get_masses(), dtype=float),
    )
    ph = Phonopy(unitcell, supercell_matrix=np.diag(supercell), primitive_matrix="P")
    ph.generate_displacements(distance=amplitude)
    forces = []
    for sc in ph.supercells_with_displacements:
        disp = Atoms(symbols=list(sc.symbols),
                     cell=np.asarray(sc.cell, dtype=float),
                     scaled_positions=np.asarray(sc.scaled_positions, dtype=float),
                     pbc=True)
        disp.calc = calc_obj
        forces.append(disp.get_forces())
    ph.forces = np.asarray(forces, dtype=float)
    ph.produce_force_constants()
    ph.symmetrize_force_constants()
    ph.run_mesh(list(mesh))
    ph.run_thermal_properties(temperatures=list(temperatures))
    tp = ph.thermal_properties
    return {
        "free_energy": np.asarray(tp.free_energy, dtype=float),       # kJ/mol
        "entropy": np.asarray(tp.entropy, dtype=float),               # J/K/mol
        "heat_capacity": np.asarray(tp.heat_capacity, dtype=float),   # J/K/mol
    }


def _bm3_eos(V, E0, V0, B0, Bp):
    """第三阶 Birch–Murnaghan 状态方程（能源于 eV，体积 Å³，B0 为 eV/Å³）。"""
    eta = (V0 / V) ** (2.0 / 3.0)
    return E0 + 9.0 * V0 * B0 / 16.0 * (
        (eta - 1.0) ** 3 * Bp + (eta - 1.0) ** 2 * (6.0 - 4.0 * eta))


def cmd_qha(cif: str, temps: str = "200,300,400,500",
            calc: str = "mattersim", model: str | None = None,
            device: str = "cpu", out: str = "qha.csv",
            with_phonon: bool = True,
            scales: str = "0.95,0.96,0.97,0.98,0.99,1.00,1.01,1.02,1.03,1.04,1.05",
            mesh: str = "7,7,7", amplitude: float = 0.02,
            t_max: float = 2001.0, pressure: float = 0.0,
            fmax: float = 0.005, relax_ions: bool = True,
            supercell: tuple[int, int, int] = (2, 2, 2)) -> int:
    """准谐近似：体积扫描 + 定体积弛豫 + phonopy 热性质 + EOS/Gibbs 平衡体积。

    逐体积点写 ``CP/v-e.dat`` 与 ``CP/thermal_properties-<i>.yaml``（GEWUM 兼容），
    输出 ``temperature_K,volume_A3,free_energy_eV,entropy_J_K_mol,
    heat_capacity_J_K_mol,thermal_expansion_1_K,gibbs_eV``。
    """
    import numpy as np
    import yaml

    try:
        t_list = sorted({float(x) for x in str(temps).split(",") if x.strip()})
        s_list = [float(x) for x in str(scales).split(",") if x.strip()]
        m_list = [int(x) for x in str(mesh).split(",") if x.strip()]
        if not t_list or len(s_list) < 3 or len(m_list) != 3:
            raise ValueError("需至少 3 个体积缩放点和有效的温度/网格列表")
        calc_obj = _build_calculator(calc, model, device)
        base_atoms = _load_atoms(cif)
    except Exception as e:  # noqa: BLE001
        print(f"ERROR: 初始化 QHA 失败：{type(e).__name__}: {e}", file=sys.stderr)
        return 1

    cp_dir = Path("CP")
    cp_dir.mkdir(parents=True, exist_ok=True)
    volumes, energies, tp_list = [], [], []
    for idx, s in enumerate(s_list, 1):
        a = base_atoms.copy()
        a.set_cell(np.asarray(base_atoms.cell, dtype=float) * s, scale_atoms=True)
        a = _relax_positions(a, calc_obj, fmax=fmax, steps=200) if relax_ions else a
        a.calc = calc_obj
        v = float(a.get_volume())
        e = float(a.get_potential_energy())
        volumes.append(v)
        energies.append(e)
        tp = None
        if with_phonon:
            try:
                tp = _phonon_thermal_properties(a, calc_obj, t_list,
                                                supercell=supercell, mesh=m_list,
                                                amplitude=amplitude)
            except Exception as e:  # noqa: BLE001
                print(f"  WARN 体积 {s:.3f} 声子计算失败：{type(e).__name__}: {e}",
                      file=sys.stderr)
        tp_list.append(tp)
        print(f"  scale={s:.3f}: V={v:.4f} Å³, E={e:.6f} eV"
              + (f", F_ph({t_list[0]:g}K)={tp['free_energy'][0]:.3f} kJ/mol" if tp else ""))

    (cp_dir / "v-e.dat").write_text(
        "".join(f"{v} {e}\n" for v, e in zip(volumes, energies)), encoding="utf-8")
    for idx, (s, tp) in enumerate(zip(s_list, tp_list), 1):
        if tp is None:
            continue
        data = {
            "scale": s, "volume": volumes[idx - 1], "energy": energies[idx - 1],
            "thermal_properties": [
                {"temperature": float(t),
                 "free_energy": float(tp["free_energy"][i]),
                 "entropy": float(tp["entropy"][i]),
                 "heat_capacity": float(tp["heat_capacity"][i])}
                for i, t in enumerate(t_list)],
        }
        (cp_dir / f"thermal_properties-{idx}.yaml").write_text(
            yaml.safe_dump(data, sort_keys=False), encoding="utf-8")

    # EOS 拟合 E(V) -> 每个温度最小化 G(V,T) = E(V) + F_ph(V,T)/96.485 + P*V*GPA_TO_EV_A3
    try:
        from scipy.optimize import curve_fit, minimize_scalar
        popt, _ = curve_fit(_bm3_eos, np.asarray(volumes), np.asarray(energies),
                            p0=[min(energies), float(np.mean(volumes)),
                                100.0 * _GPA_TO_EV_A3, 4.0], maxfev=20000)
    except Exception as e:  # noqa: BLE001
        print(f"  WARN EOS 拟合失败（{e}），改用离散插值", file=sys.stderr)
        popt = None

    rows = []
    for ti, t in enumerate(t_list):
        def _gibbs(v):
            e = float(_bm3_eos(v, *popt)) if popt is not None else float(
                np.interp(v, volumes, energies))
            f_ph = (float(np.interp(v, volumes,
                    [tp["free_energy"][ti] if tp else np.nan for tp in tp_list]))
                    / _KJ_MOL_TO_EV if with_phonon else 0.0)
            if not np.isfinite(f_ph):
                f_ph = 0.0
            return e + f_ph + pressure * _GPA_TO_EV_A3 * v

        res = minimize_scalar(_gibbs, bounds=(min(volumes), max(volumes)), method="bounded")
        v_eq = float(res.x)
        g_eq = float(res.fun)
        cv = (float(np.interp(v_eq, volumes,
              [tp["heat_capacity"][ti] if tp else np.nan for tp in tp_list]))
              if with_phonon else float("nan"))
        ent = (float(np.interp(v_eq, volumes,
              [tp["entropy"][ti] if tp else np.nan for tp in tp_list]))
              if with_phonon else float("nan"))
        alpha = float("nan")
        if popt is not None and t > 0:
            # dV/dT via central finite difference of equilibrium volume
            def _veq_at(tt):
                def _gtemp(v):
                    e = float(_bm3_eos(v, *popt))
                    f_ph = (float(np.interp(v, volumes,
                            [tp["free_energy"][min(ti, len(tp["free_energy"]) - 1)]
                             if tp else np.nan for tp in tp_list])) / _KJ_MOL_TO_EV
                            if with_phonon else 0.0)
                    if not np.isfinite(f_ph):
                        f_ph = 0.0
                    return e + f_ph + pressure * _GPA_TO_EV_A3 * v
                return float(minimize_scalar(_gtemp, bounds=(min(volumes), max(volumes)),
                                             method="bounded").x)
            dv = _veq_at(t + 1.0) - _veq_at(max(0.0, t - 1.0))
            alpha = dv / (v_eq * (2.0 if t >= 1.0 else 1.0))
        rows.append({
            "temperature_K": f"{t:g}",
            "volume_A3": f"{v_eq:.4f}",
            "gibbs_eV": f"{g_eq:.6f}",
            "entropy_J_K_mol": "" if not np.isfinite(ent) else f"{ent:.4f}",
            "heat_capacity_J_K_mol": "" if not np.isfinite(cv) else f"{cv:.4f}",
            "thermal_expansion_1_K": "" if not np.isfinite(alpha) else f"{alpha:.6e}",
        })
        print(f"  T={t:g}K: V_eq={v_eq:.3f} Å³, G={g_eq:.4f} eV, "
              f"alpha={rows[-1]['thermal_expansion_1_K'] or 'NA'}")
    _write_csv(out, ["temperature_K", "volume_A3", "gibbs_eV", "entropy_J_K_mol",
                     "heat_capacity_J_K_mol", "thermal_expansion_1_K"], rows)
    print(f"✅ QHA: {len(s_list)} 体积点 × {len(t_list)} 温度 → {out} (CP/v-e.dat)")
    return 0


# --------------------------------------------------------------------------
# TC（GEWUM common/thermal：fc3 + post）
# --------------------------------------------------------------------------

def _to_phonopy_atoms(atoms):
    from phonopy.structure.atoms import PhonopyAtoms
    return PhonopyAtoms(
        symbols=atoms.get_chemical_symbols(),
        cell=atoms.get_cell(),
        masses=atoms.get_masses(),
        positions=atoms.get_positions(),
    )


def _to_ase_atoms(patoms):
    from ase import Atoms
    return Atoms(symbols=patoms.symbols, cell=patoms.cell,
                 masses=patoms.masses, positions=patoms.positions, pbc=True)


def cmd_tc_fc3(cif: str, calc: str = "mattersim", model: str | None = None,
               device: str = "cpu", work_dir: str = "tc_fc3",
               supercell: tuple[int, int, int] = (2, 2, 2),
               find_prim: bool = False) -> int:
    """GEWUM tc_fc3：生成三阶位移、用 uMLIP 算力并求 FC3（phono3py_disp.yaml / FORCES_FC3）。"""
    import numpy as np
    from phono3py import Phono3py
    from phono3py.interface.phono3py_yaml import Phono3pyYaml

    try:
        calc_obj = _build_calculator(calc, model, device)
        atoms = _load_atoms(cif)
    except Exception as e:  # noqa: BLE001
        print(f"ERROR: 初始化 TC FC3 失败：{type(e).__name__}: {e}", file=sys.stderr)
        return 1
    atoms.calc = calc_obj
    if find_prim:
        from phonopy import Phonopy
        atoms = _to_ase_atoms(Phonopy(_to_phonopy_atoms(atoms),
                                      primitive_matrix="auto").primitive)
        atoms.calc = calc_obj
    wd = Path(work_dir)
    wd.mkdir(parents=True, exist_ok=True)
    ph3 = Phono3py(_to_phonopy_atoms(atoms),
                   supercell_matrix=np.diag(supercell), primitive_matrix="auto")
    ph3.generate_displacements()
    ph3.save(str(wd / "phono3py_disp.yaml"))
    scs = ph3.supercells_with_displacements
    forces = []
    for i, sc in enumerate(scs, 1):
        a = _to_ase_atoms(sc)
        a.calc = calc_obj
        forces.append(a.get_forces())
        if i % 10 == 0 or i == 1:
            print(f"  FC3 forces {i}/{len(scs)}")
    n_atoms = len(ph3.supercell)
    forces_arr = np.asarray(forces, dtype=float).reshape(-1, n_atoms, 3)
    np.savetxt(wd / "FORCES_FC3", forces_arr.reshape(-1, 3))
    ph3yml = Phono3pyYaml()
    ph3yml.read(str(wd / "phono3py_disp.yaml"))
    p = Phono3py(ph3yml.unitcell, supercell_matrix=ph3yml.supercell_matrix,
                 primitive_matrix=ph3yml.primitive_matrix)
    p.dataset = ph3yml.dataset
    p.forces = forces_arr
    p.produce_fc3()
    p.save(str(wd / "fc3.hdf5"))
    print(f"✅ TC fc3: {len(scs)} 位移 → {wd}/ (phono3py_disp.yaml, FORCES_FC3, fc3.hdf5)")
    return 0


def cmd_tc_post(work_dir: str = "tc_fc3", mesh: str = "5,5,5",
                tmin: float = 100.0, tmax: float = 2000.0,
                tstep: float = 20.0, out: str = "tc.csv") -> int:
    """GEWUM tc_post：用 phono3py BTE 从 FC3 求热导率 kappa（W/mK），写 K.dat。"""
    import numpy as np
    from phono3py import Phono3py
    from phono3py.interface.phono3py_yaml import Phono3pyYaml

    wd = Path(work_dir)
    disp_yaml = wd / "phono3py_disp.yaml"
    if not disp_yaml.is_file():
        print(f"ERROR: 找不到 {disp_yaml}，请先运行 tc --mode fc3", file=sys.stderr)
        return 1
    m = [int(x) for x in mesh.split(",") if x.strip()]
    ph3yml = Phono3pyYaml()
    ph3yml.read(str(disp_yaml))
    ph3 = Phono3py(ph3yml.unitcell, supercell_matrix=ph3yml.supercell_matrix,
                   primitive_matrix=ph3yml.primitive_matrix)
    ph3.dataset = ph3yml.dataset
    f3 = wd / "FORCES_FC3"
    if f3.is_file():
        ph3.forces = np.loadtxt(f3)
    ph3.produce_fc2()
    ph3.produce_fc3()
    ph3.run_thermal_conductivity(mesh=m, temperatures=np.arange(tmin, tmax + 1e-6, tstep),
                                 boundary_mfp=None, write_kappa=True)
    kappa = ph3.thermal_conductivity.get_kappa()
    temps = np.arange(tmin, tmax + 1e-6, tstep)
    # kappa shape: (n_temp, 3) for diagonal components
    arr = np.asarray(kappa, dtype=float)
    if arr.ndim == 1:
        arr = arr.reshape(-1, 1)
    rows = []
    for i, t in enumerate(temps[:len(arr)]):
        k = float(np.mean(arr[i]))
        rows.append({"temperature_K": f"{t:g}", "kappa_W_mK": f"{k:.4f}"})
    _write_csv(wd / "K.dat", ["temperature_K", "kappa_W_mK"], rows)
    _write_csv(out, ["temperature_K", "kappa_W_mK"], rows)
    print(f"✅ TC post: {len(rows)} 个温度点, kappa@300K≈"
          f"{min(rows, key=lambda r: abs(float(r['temperature_K']) - 300))['kappa_W_mK'] if rows else 'NA'}"
          f" W/mK → {out}")
    return 0


def cmd_tc(cif: str, calc: str = "mattersim", model: str | None = None,
           device: str = "cpu", out: str = "tc.csv",
           run_forces: bool = False, *, mode: str | None = None,
           supercell: tuple[int, int, int] = (2, 2, 2),
           work_dir: str = "tc_fc3", mesh: str = "5,5,5",
           tmin: float = 100.0, tmax: float = 2000.0, tstep: float = 20.0) -> int:
    """热导率两段流程：``--mode fc3`` 算力/三阶力常数，``--mode post`` 求 kappa，``all`` 全跑。"""
    if mode is None:
        mode = "fc3" if run_forces else "all"
    if mode not in ("fc3", "post", "all"):
        print(f"ERROR: 无效模式 {mode!r}（可选 fc3 / post / all）", file=sys.stderr)
        return 1
    if mode in ("fc3", "all"):
        rc = cmd_tc_fc3(cif, calc=calc, model=model, device=device,
                        work_dir=work_dir, supercell=supercell)
        if rc:
            return rc
    if mode in ("post", "all"):
        return cmd_tc_post(work_dir=work_dir, mesh=mesh, tmin=tmin, tmax=tmax,
                           tstep=tstep, out=out)
    return 0


def cmd_phonon(cif_dir: str = ".", *, work_dir: str = "./tmp",
               model: str = "MatterSim-v1.0.0-5M.pth", device: str = "cpu",
               supercell: str = "2,2,2", band_path: str | None = None,
               no_auto_path: bool = False, band_color: str = "purple",
               calc: str | None = None) -> int:
    """GEWUM ``1ph_uMLIP.py`` / ``ph_uMLIP.py`` 独立声子色散计算。"""
    if not Path(cif_dir).is_dir():
        print(f"ERROR: {cif_dir} 不是目录", file=sys.stderr)
        return 1
    from mcta.seek._calc_engine.phonon import main as phonon_main
    argv = ["-i", cif_dir, "--home", work_dir,
            "-M", model, "--device", device,
            "-x", *[x.strip() for x in supercell.replace("x", ",").split(",")],
            "--band-color", band_color]
    if band_path:
        argv += ["--band-path", band_path]
    if no_auto_path:
        argv.append("--no-auto-path")
    if calc:
        argv += ["-c", calc]
    phonon_main(argv)
    return 0


def cmd_split_dirs(cif_dir: str = ".") -> int:
    """GEWUM ``ELA --mode pre`` / ``QHA --mode pre``：每个 CIF 复制到同名子目录。"""
    import shutil
    base = Path(cif_dir)
    cifs = sorted(base.glob("*.cif"))
    if not cifs:
        print(f"ERROR: {cif_dir} 下无 CIF 文件", file=sys.stderr)
        return 1
    for cif in cifs:
        folder = base / cif.stem
        folder.mkdir(parents=True, exist_ok=True)
        shutil.copy2(cif, folder / cif.name)
    print(f"Split {len(cifs)} CIFs into per-structure directories under {base}")
    return 0

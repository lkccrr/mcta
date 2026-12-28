"""Stochastic Quenching 非晶系综工具（GEWUM MDworkflows/sq_am.py + sq_refine.py）。

- ``sq-am``     -> 随机密堆（共价半径 + 最小距离拒绝采样）/ 微扰模板，FIRE + LBFGS 变胞弛豫，
  写 ``am_frames/*.cif`` 与 ``am_ml_energy.csv``；可接 ``am-order`` 晶态门禁。
- ``sq-refine`` -> 对已有非晶帧做最终 LBFGS 精修，输出 ``am_final/`` 与能量表。
"""
from __future__ import annotations

import csv
import sys
from pathlib import Path

CSV_FIELDS = ["frame", "potential_energy_eV", "energy_per_atom_eV",
              "temperature_K", "stage", "step", "converged", "max_force"]


def _write_csv(path: str | Path, fields: list[str], rows: list[dict]) -> None:
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    with open(p, "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=fields)
        w.writeheader()
        w.writerows(rows)


def _min_image_distance(cart_delta, cell, inv_cell) -> float:
    import numpy as np
    frac = cart_delta @ inv_cell
    frac -= np.round(frac)
    return float(np.linalg.norm(frac @ cell))


def generate_random_config(template, d_min_scale: float = 0.7,
                           max_tries: int = 20000, rng=None):
    """按目标密度随机放置原子，拒绝违反共价半径最小距离的构型。"""
    import numpy as np
    from ase import Atoms
    from ase.data import covalent_radii

    rng = rng or np.random.default_rng()
    numbers = template.get_atomic_numbers()
    cell = np.array(template.get_cell())
    inv_cell = np.linalg.inv(cell)
    radii = np.array([covalent_radii[z] for z in numbers])
    placed_cart, placed_idx = [], []
    for i in np.argsort(-radii):
        r_i = radii[i]
        ok_atom = False
        for _ in range(max_tries):
            cart = rng.random(3) @ cell
            ok = True
            for j, cart_j in zip(placed_idx, placed_cart):
                if _min_image_distance(cart - cart_j, cell, inv_cell) < d_min_scale * (r_i + radii[j]):
                    ok = False
                    break
            if ok:
                placed_cart.append(cart)
                placed_idx.append(i)
                ok_atom = True
                break
        if not ok_atom:
            print(f"  WARN: 无法放置原子 Z={numbers[i]}（晶胞过密），可增大超胞或减小 --d-min-scale",
                  file=sys.stderr)
            return None
    positions = np.zeros((len(numbers), 3))
    for idx, cart in zip(placed_idx, placed_cart):
        positions[idx] = cart
    return Atoms(numbers=numbers, positions=positions, cell=cell, pbc=True)


def relax_config(atoms, calc, variable_cell: bool = True, fmax: float = 0.05,
                 steps_fire: int = 300, steps_final: int = 200):
    """FIRE + LBFGS 两阶段变胞/定胞弛豫，返回 (atoms, energy, converged, max_force)。"""
    import numpy as np
    from ase.filters import UnitCellFilter
    from ase.optimize import FIRE, LBFGS

    atoms.calc = calc
    try:
        target = UnitCellFilter(atoms) if variable_cell else atoms
        FIRE(target, logfile=None).run(fmax=fmax, steps=steps_fire)
        if steps_final > 0:
            LBFGS(target, logfile=None).run(fmax=fmax, steps=steps_final)
        energy = float(atoms.get_potential_energy())
        if not np.isfinite(energy):
            return None
        max_force = float(np.max(np.linalg.norm(atoms.get_forces(), axis=1)))
        return atoms, energy, max_force <= fmax * 1.5, max_force
    except Exception as e:  # noqa: BLE001
        print(f"  WARN 弛豫失败：{type(e).__name__}: {e}", file=sys.stderr)
        return None
    finally:
        atoms.calc = None


def run_sq(cif: str, output_dir: str = "sq_output", n_configs: int = 20,
           supercell: tuple[int, int, int] = (2, 2, 2),
           variable_cell: bool = True, fmax: float = 0.05,
           d_min_scale: float = 0.7, steps_fire: int = 300, steps_final: int = 200,
           calc: str = "mattersim", model: str | None = None,
           device: str = "cpu", seed_base: int = 0,
           init_mode: str = "random", shards: int = 1, shard_index: int = 0) -> int:
    """GEWUM sq_am：随机淬火生成非晶系综。"""
    import numpy as np
    from ase.io import read as ase_read, write as ase_write
    from ase.build import make_supercell
    from mcta.seek._tools.mechanical import _build_calculator

    try:
        template = ase_read(cif)
        calc_obj = _build_calculator(calc, model, device)
    except Exception as e:  # noqa: BLE001
        print(f"ERROR: 初始化 SQ 失败：{type(e).__name__}: {e}", file=sys.stderr)
        return 1
    if any(s > 1 for s in supercell):
        template = make_supercell(template, np.diag(supercell))
    base = Path(cif).stem
    out = Path(output_dir)
    frames = out / "am_frames"
    frames.mkdir(parents=True, exist_ok=True)
    energy_csv = out / f"am_ml_energy_{shard_index}.csv" if shards > 1 else out / "am_ml_energy.csv"
    records = []
    n_ok = n_fail = 0
    tol = 0.1
    existing_fps = []
    if init_mode == "perturb":
        from mcta.seek._gen.generation import (calculate_structure_fingerprint,
                                               generate_modified_structure)
        existing_fps.append(calculate_structure_fingerprint(template, tol))

    for idx in range(n_configs):
        if idx % shards != shard_index:
            continue
        seed = seed_base + idx
        if init_mode == "perturb":
            np.random.seed(seed % (2**32 - 1))
            params = {
                "num_structures": 1, "min_distance": d_min_scale * 2.0,
                "stdev_min": 0.2, "stdev_max": 0.5,
                "lattice_strain_probability": 0.4, "max_strain": 0.03,
                "atom_rotation_probability": 0.3, "rotation_probability_per_atom": 0.15,
                "max_rotation_angle": 20.0, "similarity_tolerance": tol,
            }
            config = generate_modified_structure(template, params, existing_fps, tol)
            if config is not None:
                existing_fps.append(calculate_structure_fingerprint(config, tol))
        else:
            config = generate_random_config(template, d_min_scale=d_min_scale,
                                            rng=np.random.default_rng(seed))
        if config is None:
            n_fail += 1
            continue
        res = relax_config(config, calc_obj, variable_cell=variable_cell,
                           fmax=fmax, steps_fire=steps_fire, steps_final=steps_final)
        if res is None:
            n_fail += 1
            continue
        relaxed, energy, converged, max_force = res
        frame_name = f"{base}_sq{idx:04d}.cif"
        ase_write(str(frames / frame_name), relaxed)
        records.append({
            "frame": frame_name, "potential_energy_eV": f"{energy:.6f}",
            "energy_per_atom_eV": f"{energy / len(relaxed):.6f}",
            "temperature_K": 0, "stage": "sq_pert" if init_mode == "perturb" else "sq",
            "step": idx, "converged": converged, "max_force": f"{max_force:.6f}",
        })
        n_ok += 1
    _write_csv(energy_csv, CSV_FIELDS, records)
    print(f"✅ sq-am: {n_ok}/{n_configs} 非晶构型 (失败 {n_fail}) → {frames}/, {energy_csv}")
    return 0 if n_ok > 0 else 1


def refine_directory(input_dir: str, output_dir: str = "am_final",
                     variable_cell: bool = True, fmax: float = 0.05,
                     steps_fire: int = 50, steps_final: int = 200,
                     calc: str = "mattersim", model: str | None = None,
                     device: str = "cpu", shard_index: int = 0,
                     shard_count: int = 1) -> int:
    """GEWUM sq_refine：对非晶帧做最终精修，断点续跑安全。"""
    from ase.io import read as ase_read, write as ase_write
    from mcta.seek._tools.mechanical import _build_calculator

    src = Path(input_dir)
    all_cifs = sorted(src.glob("*.cif"))
    if not all_cifs:
        print(f"ERROR: {input_dir} 下无 CIF 帧", file=sys.stderr)
        return 1
    cif_files = [f for i, f in enumerate(all_cifs) if i % shard_count == shard_index]
    out = Path(output_dir)
    frames = out / "am_frames"
    frames.mkdir(parents=True, exist_ok=True)
    energy_csv = out / ("am_ml_energy_refine.csv" if shard_count > 1 else "am_ml_energy.csv")
    calc_obj = _build_calculator(calc, model, device)
    records = []
    n_ok = n_skip = n_fail = 0
    for step, f in enumerate(cif_files):
        target = frames / f.name
        if target.exists():
            n_skip += 1
            continue
        try:
            atoms = ase_read(str(f))
        except Exception as e:  # noqa: BLE001
            print(f"  WARN 读取 {f.name}: {e}", file=sys.stderr)
            n_fail += 1
            continue
        res = relax_config(atoms, calc_obj, variable_cell=variable_cell,
                           fmax=fmax, steps_fire=steps_fire, steps_final=steps_final)
        if res is None:
            n_fail += 1
            continue
        relaxed, energy, converged, max_force = res
        ase_write(str(target), relaxed)
        records.append({
            "frame": f.name, "potential_energy_eV": f"{energy:.6f}",
            "energy_per_atom_eV": f"{energy / len(relaxed):.6f}",
            "temperature_K": 0, "stage": "sq_refine", "step": step,
            "converged": converged, "max_force": f"{max_force:.6f}",
        })
        n_ok += 1
    prev = []
    if energy_csv.is_file():
        with open(energy_csv, newline="", encoding="utf-8") as fh:
            prev = list(csv.DictReader(fh))
    done = {r["frame"] for r in records}
    _write_csv(energy_csv, CSV_FIELDS, [r for r in prev if r["frame"] not in done] + records)
    print(f"✅ sq-refine: {n_ok} 精修, {n_skip} 跳过, {n_fail} 失败 → {frames}/, {energy_csv}")
    return 0 if (n_ok + n_skip) > 0 else 1


def cmd_sq_am(cif: str, out_dir: str = "sq_output", n_configs: int = 20,
              supercell: tuple[int, int, int] = (2, 2, 2),
              fmax: float = 0.05, d_min_scale: float = 0.7,
              calc: str = "mattersim", model: str | None = None,
              device: str = "cpu", seed: int = 0,
              init_mode: str = "random", gate: bool = False,
              template: str | None = None, shards: int = 1,
              shard_index: int = 0) -> int:
    """SQ 非晶生成 + 可选 am-order 晶态门禁 + maxmin 选择。"""
    rc = run_sq(cif, output_dir=out_dir, n_configs=n_configs, supercell=supercell,
                fmax=fmax, d_min_scale=d_min_scale, calc=calc, model=model,
                device=device, seed_base=seed, init_mode=init_mode,
                shards=shards, shard_index=shard_index)
    if rc:
        return rc
    frames = Path(out_dir) / "am_frames"
    if gate:
        from mcta.seek._tools.ordering import screen_directory
        from ase.io import read as ase_read
        tmpl = ase_read(template or cif)
        screen_directory(str(frames), tmpl, supercell=supercell,
                         mode="prefilter", move_subdir="crystalline")
    return 0


def cmd_sq_refine(input_dir: str, out_dir: str = "am_final",
                  fmax: float = 0.05, calc: str = "mattersim",
                  model: str | None = None, device: str = "cpu",
                  gate: bool = False, template: str | None = None,
                  shards: int = 1, shard_index: int = 0) -> int:
    rc = refine_directory(input_dir, output_dir=out_dir, fmax=fmax,
                          calc=calc, model=model, device=device,
                          shard_index=shard_index, shard_count=shards)
    if rc:
        return rc
    if gate:
        from mcta.seek._tools.ordering import screen_directory
        from ase.io import read as ase_read
        frames = Path(out_dir) / "am_frames"
        tmpl = ase_read(template) if template else None
        if tmpl is None:
            cifs = sorted(Path(input_dir).glob("*.cif"))
            if cifs:
                tmpl = ase_read(str(cifs[0]))
        if tmpl is not None:
            screen_directory(str(frames), tmpl, mode="qc", move_subdir="crystalline")
    return 0

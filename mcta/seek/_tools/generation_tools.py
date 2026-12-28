"""结构生成工具：perturb / mutate / doping / substitute。

全部直接调用 GEWUM 的完整移植实现：
- ``mcta.seek._gen.generation.run_mutate``（GEWUM cifgen_input/mutate.py：
  INPUT 参数、晶格应变、rattle、原子旋转、最小距离与指纹去重门禁）；
- ``mcta.seek._gen.substitution.run_doping``（GEWUM cifgen_input/doping.py：
  doping.yaml 多条 source -> target: count、浓度/亚晶位、spglib 对称等价位点组合过滤、max_configs）；
- ``mcta.seek._gen.substitution.run_substitute``（GEWUM cifgen_input/substitute.py：
  replacements.yaml、元素组展开）。
"""
from __future__ import annotations

import sys
from pathlib import Path


def cmd_perturb(cif: str = "input.cif", displacement: float = 0.1, n: int = 10,
                out_dir: str = "perturbed", *, input_file: str | None = None,
                params_file: str | None = None, supercell: tuple[int, int, int] | None = None,
                min_distance: float | None = None, stdev_min: float | None = None,
                stdev_max: float | None = None, lattice_strain_probability: float | None = None,
                max_strain: float | None = None, atom_rotation_probability: float | None = None,
                rotation_probability_per_atom: float | None = None,
                max_rotation_angle: float | None = None,
                similarity_tolerance: float | None = None, seed: int | None = None) -> int:
    """结构扰动：GEWUM mutate/perturb 引擎（可选超胞）。"""
    from mcta.seek._gen.generation import run_mutate
    from mcta.seek.seek import read_atoms, write_atoms

    src = input_file or cif
    if seed is not None:
        import numpy as np
        np.random.seed(seed)
    overrides = {
        "input_file": src,
        "num_structures": n,
        "stdev_min": stdev_min if stdev_min is not None else displacement * 0.5,
        "stdev_max": stdev_max if stdev_max is not None else displacement,
        "min_distance": min_distance,
        "lattice_strain_probability": lattice_strain_probability,
        "max_strain": max_strain,
        "atom_rotation_probability": atom_rotation_probability,
        "rotation_probability_per_atom": rotation_probability_per_atom,
        "max_rotation_angle": max_rotation_angle,
        "similarity_tolerance": similarity_tolerance,
    }
    if supercell and any(s > 1 for s in supercell):
        import numpy as np
        from ase.build import make_supercell
        atoms = read_atoms(src)
        sc = make_supercell(atoms, np.diag(supercell))
        base = Path(out_dir) / "supercell"
        base.mkdir(parents=True, exist_ok=True)
        sc_path = base / f"{Path(src).stem}_supercell.cif"
        write_atoms(sc, str(sc_path))
        overrides["input_file"] = str(sc_path)
    run_mutate(params_file=params_file or "INPUT",
               output_dir=out_dir, overrides=overrides)
    return 0


def cmd_mutate(cif: str = "input.cif", mutations: int | None = None,
               out_dir: str = "mutated_structures", *,
               params_file: str | None = None, num_structures: int | None = None,
               min_distance: float | None = None, stdev_min: float | None = None,
               stdev_max: float | None = None, lattice_strain_probability: float | None = None,
               max_strain: float | None = None, atom_rotation_probability: float | None = None,
               rotation_probability_per_atom: float | None = None,
               max_rotation_angle: float | None = None,
               similarity_tolerance: float | None = None, seed: int | None = None) -> int:
    """GEWUM mutate 完整流程（INPUT 文件驱动，CLI 参数可覆盖）。"""
    from mcta.seek._gen.generation import run_mutate

    if seed is not None:
        import numpy as np
        np.random.seed(seed)
    overrides = {
        "input_file": cif,
        "num_structures": num_structures if num_structures is not None else mutations,
        "min_distance": min_distance,
        "stdev_min": stdev_min,
        "stdev_max": stdev_max,
        "lattice_strain_probability": lattice_strain_probability,
        "max_strain": max_strain,
        "atom_rotation_probability": atom_rotation_probability,
        "rotation_probability_per_atom": rotation_probability_per_atom,
        "max_rotation_angle": max_rotation_angle,
        "similarity_tolerance": similarity_tolerance,
    }
    run_mutate(params_file=params_file or "INPUT",
               output_dir=out_dir, overrides=overrides, cif=cif)
    return 0


def cmd_doping(cif: str | None = None, dopant: str | None = None,
               site: str = "random", n: int | None = None,
               out_dir: str = "doped_structures", *,
               yaml_file: str | None = None, source: str | None = None,
               target: str | None = None, count: int | None = None,
               max_configs: int | None = None, symprec: float = 1e-5,
               concentration: float | None = None) -> int:
    """GEWUM doping 完整流程（YAML 规则 + 对称等价位点过滤）。

    YAML 模式（推荐）：``doping.yaml`` 形如
    ``{"NaCl.cif": {"Na -> Ag": 1}}``；多条 source -> target: count 规则、
    浓度与亚晶位均按 GEWUM 语义处理。
    快速模式：传入 ``cif`` + ``source`` + ``target`` + ``count``（或 ``dopant``）。
    """
    from mcta.seek._gen.substitution import run_doping, process_cif_doping

    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    yml = yaml_file or ("doping.yaml" if cif is None else None)
    if yml and Path(yml).is_file():
        return run_doping(yml, str(out), max_configs=max_configs, symprec=symprec) or 0

    if not cif:
        print(f"ERROR: 找不到掺杂配置文件 {yml!r}；请提供 --yaml 或 CIF 路径", file=sys.stderr)
        return 1
    if not Path(cif).is_file():
        print(f"ERROR: CIF 不存在：{cif}", file=sys.stderr)
        return 1

    from mcta.seek.seek import read_atoms
    tgt_el = target or dopant
    if not tgt_el:
        print("ERROR: 需指定掺杂目标元素（位置参数 SYM 或 --target）", file=sys.stderr)
        return 1
    src_el = source or (None if site in ("random", "auto", None) else site)
    if src_el is None:
        symbols = [a.symbol for a in read_atoms(cif)]
        donors = [s for s in dict.fromkeys(symbols) if s != tgt_el]
        if not donors:
            print(f"ERROR: {cif} 中没有可被 {tgt_el} 替换的元素", file=sys.stderr)
            return 1
        src_el = donors[0]
    if concentration is not None:
        n_src = sum(1 for a in read_atoms(cif) if a.symbol == src_el)
        if n_src <= 0:
            count = 1
        else:
            count = max(1, min(n_src, round(n_src * concentration)))
    if count is None:
        count = 1 if n is None else n
    rules = {f"{src_el} -> {tgt_el}": int(count)}
    process_cif_doping(cif, rules, str(out), max_configs=max_configs, symprec=symprec)
    return 0


def cmd_substitute(yaml_file: str = "replacements.yaml",
                   out_dir: str = "substituted_structures") -> int:
    """GEWUM substitute 完整流程（replacements.yaml + 元素组展开）。"""
    from mcta.seek._gen.substitution import run_substitute
    run_substitute(yaml_file, out_dir)
    return 0


def cmd_supercell(cif: str = ".", matrix: str = "2,2,2", *,
                  out_dir: str = "supercell_structures",
                  out: str | None = None, batch: bool = False) -> int:
    """GEWUM ``PT --mode supercell -r``：单文件或批量 CIF 超胞生成。

    ``matrix`` 为 3 个整数（对角超胞）或 9 个整数（3x3 缩放矩阵，行优先）。
    """
    from pathlib import Path
    from pymatgen.core import Structure
    from pymatgen.io.cif import CifWriter

    vals = [int(x.strip()) for x in str(matrix).replace("x", ",").replace("X", ",").split(",") if x.strip()]
    if len(vals) == 3:
        scaling = [[vals[0], 0, 0], [0, vals[1], 0], [0, 0, vals[2]]]
    elif len(vals) == 9:
        scaling = [vals[0:3], vals[3:6], vals[6:9]]
    else:
        print("ERROR: --matrix 需要 3 个或 9 个整数", file=sys.stderr)
        return 1

    src = Path(cif)
    if src.is_file():
        files = [src]
    elif src.is_dir():
        files = sorted(src.glob("*.cif"))
    else:
        print(f"ERROR: 找不到 {cif}", file=sys.stderr)
        return 1
    if not files:
        print(f"ERROR: {cif} 下无 CIF 文件", file=sys.stderr)
        return 1

    if len(files) == 1 and out and not batch:
        dest = Path(out)
        dest.parent.mkdir(parents=True, exist_ok=True)
        targets = [(files[0], dest)]
    else:
        od = Path(out_dir)
        od.mkdir(parents=True, exist_ok=True)
        targets = [(f, od / f.name) for f in files]

    ok = 0
    for f, dest in targets:
        try:
            struct = Structure.from_file(str(f))
            n0 = len(struct)
            struct.make_supercell(scaling)
            CifWriter(struct).write_file(str(dest))
            print(f"[OK] {dest.name}: {n0} -> {len(struct)} atoms")
            ok += 1
        except Exception as e:  # noqa: BLE001
            print(f"[FAIL] {f.name}: {type(e).__name__}: {e}", file=sys.stderr)
    print(f"Supercell generated: {ok}/{len(targets)}")
    return 0 if ok else 1

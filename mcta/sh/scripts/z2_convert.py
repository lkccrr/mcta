"""z2：ASE 结构格式转换器。

用法：
    mt.sh z2 IN [OUT]
    z2 IN [OUT]

参数：
    IN   输入结构文件（ASE 能读的格式：POSCAR / CONTCAR / *.cif / *.xyz / *.pdb
         / *.traj 等）。格式不识别时报错退出。
    OUT  输出目标，可选。分四种情况：
          · 省略  → 在输入文件同目录、同 stem 下输出 .cif（默认格式）
          · POSCAR / SPOSCAR / CONTCAR → 输出同名文件，VASP 格式
          · 扩展名（.cif / cif / .xyz …）→ 在输入 stem 后拼上这个扩展名
          · 完整路径（含目录）→ 按给出的路径写出，扩展名决定格式
            （文件名是 POSCAR / SPOSCAR / CONTCAR 时按 VASP 格式写）

    VASP 输出统一使用 direct=True、vasp5=True；若输入也是 VASP 且元素已
    分组连续出现则保持原顺序，否则按原子序数从小到大分组。

    固定原子：只要源/目标格式都能保存固定原子（VASP / XSD / XTD / traj /
    extxyz 等），默认随原子顺序传递：VASP 写 Selective dynamics + T/F，
    XSD/XTD 写 CompleteRestriction 与 Atom3d 的 RestrictedBy/
    RestrictedProperties，ASE 原生格式保存为原子约束。
    selective=false 去掉原有固定原子，对所有输出格式都生效。

示例：
    mt.sh z2 POSCAR                  # POSCAR → POSCAR.cif
    mt.sh z2 CONTCAR .xyz            # CONTCAR → CONTCAR.xyz
    mt.sh z2 CONTCAR xyz             # CONTCAR → CONTCAR.xyz（自动补点）
    mt.sh z2 POSCAR out.cif          # → out.cif
    mt.sh z2 POSCAR /tmp/si.extxyz   # → /tmp/si.extxyz
    mt.sh z2 si.cif POSCAR           # → POSCAR（VASP 格式）
    mt.sh z2 si.cif SPOSCAR          # → SPOSCAR（VASP 格式）
    mt.sh z2 CONTCAR POSCAR selective=false  # 转换并取消原有固定原子
"""


import os
import sys
from pathlib import Path

from ase.io import write

from mcta.sh.structure import (
    VASP_OUTPUT_KEYS,
    _fail, _parse_kv_args,
    _resolve_format, _resolve_out, _read_atoms,
    _ms_fixed_flags, _vasp_flags,
    _symbol_count_in_order, _vasp_atoms_by_number,
    _has_continuous_groups, _vasp_coord_info,
    _write_vasp_selective, _restore_vasp_coord_format,
    _write_xsd_restrictions, _finalize_ms_xsd,
    _read_vasp_velocity_block, _strip_velocities_for_write,
    _append_vasp_velocity_block,
    _ase_fixed_flags, _clear_ase_constraints,
    _apply_fixed_flags_to_atoms, _write_xsd_or_finalize,
)


def main(argv=None):
    args = list(sys.argv[1:] if argv is None else argv)
    if args and args[0] in ("-h", "-H", "--help", "help"):
        print(__doc__.strip())
        return 0

    if not args:
        return _fail("缺少输入文件参数")

    # --- 分离位置参数与 key=val kwargs ---
    VASP_VASP_KWARGS = {
        "direct", "cartesian", "vasp5", "selective",
        "precision", "scale_precision", "lattice_precision", "coord_precision",
    }
    positional = []
    kwarg_tokens = []
    for a in args:
        if "=" in a and not a.startswith("-"):
            kwarg_tokens.append(a)
        else:
            positional.append(a)

    if len(positional) > 2:
        return _fail("位置参数最多 2 个：输入 [输出]")

    vasp_kwargs = _parse_kv_args(kwarg_tokens)
    # 过滤：只保留 VASP 输出相关的 kwarg（其他 kwarg 未来可能扩展）
    vasp_kwargs = {k: v for k, v in vasp_kwargs.items() if k in VASP_VASP_KWARGS}

    src = positional[0]
    out_arg = positional[1] if len(positional) >= 2 else None

    if not os.path.isfile(src):
        return _fail(f"找不到输入文件 {src!r}（当前目录 {os.getcwd()}）")

    src_is_vasp = _resolve_format(src) == "vasp"
    has_vasp_kw = bool(vasp_kwargs)

    # 原地修改模式：无 out 文件 + 有 VASP kwarg + src 本身是 VASP
    if out_arg is None and has_vasp_kw and src_is_vasp:
        out = src
    else:
        out = _resolve_out(src, out_arg)

    # --- 读 atoms（统一走 _read_atoms）---
    atoms = _read_atoms(src)
    if atoms is None:
        return _fail(
            f"ASE 无法识别 {src!r} 的格式。\n"
            f"  支持：POSCAR / CONTCAR / .cif / .xyz / .extxyz / .pdb / .traj "
            f"等；部分格式需要 pip install pymatgen。"
        )

    # --- 源速度块（VASP MD velocities）---
    # 只在 VASP→VASP 时保留：ASE 会把速度读进 atoms 并在写回时插入多余的
    # 'Cartesian' 行，这里取出源原文，写出后原样附加。
    vel_block = _read_vasp_velocity_block(src) if src_is_vasp else None

    # --- 固定原子标记 ---
    src_flags = None
    src_ext = os.path.splitext(src)[1].lower()
    if src_ext in (".xsd", ".xtd"):
        src_flags = _ms_fixed_flags(src, len(atoms))
    elif src_is_vasp:
        src_flags = _vasp_flags(src, len(atoms))
    else:
        # traj/extxyz 等 ASE 原生格式：从约束读取，便于在可保存约束的格式间传递。
        src_flags = _ase_fixed_flags(atoms)
    fixed_count = sum(1 for f in (src_flags or []) if f and any(f.values()))
    drop_fixed = vasp_kwargs.get("selective") is False

    # --- 输出判断 ---
    out_upper = os.path.basename(out).upper()
    fmt = _resolve_format(out)
    is_vasp_out = fmt == "vasp" or (
        fmt is None and any(k in out_upper for k in VASP_OUTPUT_KEYS))

    def _write_any(path, atoms_in, **kwargs):
        if fmt is not None:
            kwargs["format"] = fmt
        write(path, atoms_in, **kwargs)

    def _clamp(v, lo, hi):
        if v is None: return None
        try: return max(lo, min(hi, int(v)))
        except (TypeError, ValueError): return None

    try:
        if is_vasp_out:
            symbols = atoms.get_chemical_symbols()
            keep_order = src_is_vasp and _has_continuous_groups(symbols)
            new_indices = None

            _direct = vasp_kwargs.get("direct")
            _cartesian = vasp_kwargs.get("cartesian")
            if _direct is None:
                # direct 未指定时看 cartesian；两者都未指定则默认 Direct。
                _direct = not bool(_cartesian) if _cartesian is not None else True
            _direct = bool(_direct)
            _vasp5 = vasp_kwargs.get("vasp5")
            _vasp5 = True if _vasp5 is None else bool(_vasp5)

            vasp_kw = {"direct": _direct, "vasp5": _vasp5}

            # --- 精度合并（和 convert_structure 逻辑一致）---
            try:
                _src_info = _vasp_coord_info(src) or {}
            except Exception:
                _src_info = {}

            # 优先级：CLI 单独参数 > precision 统一 > 源文件原样 > 16
            precision_val = vasp_kwargs.get("precision")
            _sp_cli = vasp_kwargs.get("scale_precision")
            _lp_cli = vasp_kwargs.get("lattice_precision")
            _cp_cli = vasp_kwargs.get("coord_precision")

            # scale_precision（1~18）
            _sp = _clamp(_sp_cli, 1, 18)
            if _sp is None and precision_val is not None:
                _sp = _clamp(precision_val, 1, 18)
            if _sp is None:
                _sp = _clamp(_src_info.get("scale_precision"), 1, 18) or 16

            # lattice_precision（5~18）
            _lp = None
            if _lp_cli is not None:
                _lp = _clamp(_lp_cli, 5, 18)
            if _lp is None and precision_val is not None:
                _lp = _clamp(precision_val, 5, 18)
            if _lp is None:
                _lp = _clamp(_src_info.get("lattice_precision"), 5, 18) or 16

            # coord_precision（5~18）
            _cp = None
            if _cp_cli is not None:
                _cp = _clamp(_cp_cli, 5, 18)
            if _cp is None and precision_val is not None:
                _cp = _clamp(precision_val, 5, 18)
            if _cp is None:
                _cp = _clamp(_src_info.get("coord_precision"), 5, 18) or 16

            # 源为 VASP 时先移除 momenta，避免 ASE 写出多余的 'Cartesian' 速度块；
            # 有源速度块时最后再把其原文附加回去。
            atoms_write = _strip_velocities_for_write(atoms) if src_is_vasp else atoms
            if keep_order:
                sc = _symbol_count_in_order(symbols)
                write(out, atoms_write, format="vasp", symbol_count=sc, **vasp_kw)
            else:
                atoms_out, sc, new_indices = _vasp_atoms_by_number(atoms_write)
                write(out, atoms_out, format="vasp", symbol_count=sc, **vasp_kw)

            # selective flags：显式 selective=True/False 优先；未指定时沿用源文件是否有固定原子。
            has_any_flags = fixed_count > 0
            want_sel = vasp_kwargs.get("selective")
            use_sel = has_any_flags if want_sel is None else bool(want_sel)
            flags = None
            if use_sel:
                flags = src_flags if new_indices is None else [src_flags[i] for i in new_indices]
                _write_vasp_selective(out, flags if has_any_flags else [None] * len(
                    atoms_out if new_indices is not None else atoms))

            # 还原格式 + 应用精度
            # 非 VASP 源文件用刚写出的 POSCAR 自身信息作底，避免 KeyError 'scale'。
            if _src_info:
                _rest_info = _src_info.copy()
            else:
                try:
                    _rest_info = _vasp_coord_info(out) or {}
                except Exception:
                    _rest_info = {}
            if _rest_info:
                _rest_info["scale_precision"] = _sp
                _rest_info["lattice_precision"] = _lp
                _rest_info["coord_precision"] = _cp
                # 坐标模式与 vasp5 以用户显式请求为准，不沿用源文件。
                _rest_info["direct"] = _direct
                _rest_info["vasp5"] = _vasp5
                _cur_sel = flags if use_sel else None
                _cur_syms = [str(s) for s in symbols] if keep_order else \
                    [str(s) for s in atoms_out.get_chemical_symbols()]
                _cur_text = Path(out).read_text()
                Path(out).write_text(
                    _restore_vasp_coord_format(_cur_text, _rest_info, _cur_syms,
                                               _cur_sel, want_selective=want_sel))
            # 速度块原样附加在坐标块之后，不插入任何模式行。
            if vel_block:
                _append_vasp_velocity_block(out, vel_block)
        else:
            # 非 VASP 输出：direct/precision 等 VASP 专属参数无意义；
            # selective 对所有格式生效（去掉固定原子）。
            ignored = sorted(k for k in vasp_kwargs if k != "selective")
            if ignored:
                print(f"  （输出格式非 VASP，忽略参数：{', '.join(ignored)}）")
            if drop_fixed:
                out_atoms = _clear_ase_constraints(atoms)
            elif fixed_count:
                out_atoms = _apply_fixed_flags_to_atoms(atoms, src_flags)
            else:
                out_atoms = atoms
            _write_any(out, out_atoms)
            if fmt in ("xsd", "xtd"):
                _write_xsd_or_finalize(out, src_flags, drop_fixed)
    except Exception as exc:
        return _fail(
            f"ASE 无法写出 {out!r}（扩展名 {os.path.splitext(out)[1]!r} 不支持或依赖缺失）：{exc}"
        )

    if drop_fixed and fixed_count:
        extra = f"，取消原固定 {fixed_count} 个原子"
    elif fixed_count:
        extra = f"，固定 {fixed_count} 个原子"
    else:
        extra = ""
    mode_note = "（原地修改）" if (out_arg is None and out == src) else ""
    prec_note = ""
    if is_vasp_out and vasp_kwargs:
        prec_note = f"  precision=({_sp}/{_lp}/{_cp})"
    print(f"{src}  →  {out}{mode_note}  ({len(atoms)} atoms{extra}){prec_note}")
    return 0


if __name__ == "__main__":
    sys.exit(main())


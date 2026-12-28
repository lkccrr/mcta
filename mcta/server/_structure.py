"""结构文件与电荷密度解析。

mt.server 从 mcta/server/_cli.py 拆出：常见晶体/分子结构格式的识别、
VASP 电荷密度（CHGCAR/LOCPOT）读取、LAMMPS data 风格判断、原子与轨迹帧解析。
本模块被 _handlers.py（HTTP 文件服务）调用，不依赖其他 server 子模块。
"""

# ---- 从 mcta._structure_convert 统一导入解析函数（无兜底） ----
from mcta._structure_convert import (
    _lammps_data_style, _ase_format_from_suffix, _read_atoms,
    _has_continuous_groups,
    _symbol_count_in_order,
    _vasp_atoms_by_number,
    _vasp_flags,
    _vasp_coord_info,
    _restore_vasp_coord_format,
    _ms_fixed_flags,
    _write_xsd_restrictions,
    _read_vasp_velocity_block, _strip_velocities_for_write,
    _append_vasp_velocity_block,
    _ase_fixed_flags, _apply_fixed_flags_to_atoms,
    convert_structure,
    # server 文件名识别常量（和函数一起从 structure 导入）
    JSON_EXTS, XML_EXTS, XML_DOC_EXTS,
    STRUCT_EXTS, STRUCT_NAMES, STRUCT_PREFIXES,
    DENSITY_NAMES, DENSITY_PREFIXES,
    LAMMPS_DATA_EXTS,
)

__all__ = [
    "_lammps_data_style", "_ase_format_from_suffix", "_read_atoms",
    "_has_continuous_groups", "_symbol_count_in_order",
    "_vasp_atoms_by_number", "_vasp_flags", "_vasp_coord_info",
    "_restore_vasp_coord_format", "_ms_fixed_flags",
    "_write_xsd_restrictions", "_read_vasp_velocity_block",
    "_strip_velocities_for_write", "_append_vasp_velocity_block",
    "_ase_fixed_flags", "_apply_fixed_flags_to_atoms", "convert_structure",
    "JSON_EXTS", "XML_EXTS", "XML_DOC_EXTS", "STRUCT_EXTS",
    "STRUCT_NAMES", "STRUCT_PREFIXES", "DENSITY_NAMES",
    "DENSITY_PREFIXES", "LAMMPS_DATA_EXTS",
]
MAX_STRUCT_BYTES = 256 * 1024 * 1024

MAX_DENSITY_BYTES = 512 * 1024 * 1024

MAX_DENSITY_POINTS = 4000000

MAX_STRUCT_FRAMES = 1000  # 轨迹播放帧数上限

MAX_TRAJ_ATOMS = 5000000  # 轨迹所有帧的原子总数上限

def _is_structure(path):
    # *.json（含 CHGCAR_mcta.json / LOCPOT_mcta.json 这类视图存档与日志）
    # 一律按文本处理；不能因 CHGCAR_/LOCPOT_ 前缀误判成 VASP 密度结构。
    suffix = path.suffix.lower()
    if suffix in JSON_EXTS or suffix in XML_DOC_EXTS:
        return False
    if suffix in STRUCT_EXTS:
        return True
    if suffix in LAMMPS_DATA_EXTS:
        return _lammps_data_style(path) is not None
    name = path.name.upper()
    if name in STRUCT_NAMES or name in DENSITY_NAMES or name.startswith(STRUCT_PREFIXES):
        return True
    # 密度前缀匹配
    for prefix in DENSITY_PREFIXES:
        if name == prefix or name.startswith(prefix + "-") or name.startswith(prefix + "_"):
            return True
    return False

def _is_vasp_density(path):
    if path.suffix.lower() in JSON_EXTS or path.suffix.lower() in XML_DOC_EXTS:
        return False
    name = path.name.upper()
    if name in DENSITY_NAMES:
        return True
    for prefix in DENSITY_PREFIXES:
        if name.startswith(prefix + "-") or name.startswith(prefix + "_"):
            return True
    return False

def _read_vasp_density(path):
    """读取 VASP 标量网格；电荷密度换算为 e/Å³，势函数保持原值。

    返回 (atoms, groups)，其中 groups 为 [(label, ndarray), ...]。
    CHGCAR/CHG 自旋极化时第一组为总电荷密度、第二组为自旋密度（磁化密度）。
    LOCPOT 可能含多组势函数。
    """
    import numpy as np
    from pathlib import Path
    from ase.io.vasp import read_vasp_configuration

    path = Path(path)
    name = path.name.upper()
    is_charge = name == "CHGCAR" or name.startswith("CHGCAR-") or name.startswith("CHGCAR_") or \
                name == "CHG" or name.startswith("CHG-") or name.startswith("CHG_")
    is_locpot = name == "LOCPOT" or name.startswith("LOCPOT-") or name.startswith("LOCPOT_")
    is_charge = is_charge and not is_locpot  # CHGCAR-big > LOCPOT-slab 互不影响
    with open(path, "r") as fh:
        atoms = read_vasp_configuration(fh)
        groups = []
        seen_shape = None
        group_index = 0
        while True:
            # 跳过空行直到遇到网格尺寸行
            line = fh.readline()
            while line and not line.strip():
                line = fh.readline()
            if not line:
                break
            fields = line.split()
            if len(fields) != 3:
                raise ValueError("无效的密度网格尺寸")
            try:
                shape = tuple(int(value) for value in fields)
            except ValueError as exc:
                raise ValueError("无效的密度网格尺寸") from exc
            if any(value <= 0 for value in shape):
                raise ValueError("密度网格尺寸必须为正整数")
            if seen_shape is None:
                seen_shape = shape
            elif shape != seen_shape:
                # 不同 shape 停止读取
                break
            count = shape[0] * shape[1] * shape[2]
            if count > MAX_DENSITY_POINTS:
                raise ValueError("密度网格过大（上限 %d 点）" % MAX_DENSITY_POINTS)
            values = []
            while len(values) < count:
                line = fh.readline()
                if not line:
                    break
                if not line.strip():
                    continue
                try:
                    values.extend(float(value) for value in line.split())
                except ValueError as exc:
                    raise ValueError("密度网格包含无效数值") from exc
            if len(values) < count:
                break
            data = np.asarray(values[:count], dtype=float).reshape(shape, order="F")
            if is_charge:
                volume = abs(float(atoms.cell.volume))
                if not volume:
                    raise ValueError("晶胞体积为零，无法换算电荷密度")
                data = data / volume
            if is_charge:
                label = "总电荷密度" if group_index == 0 else "自旋密度"
            else:
                label = "势函数 %d" % (group_index + 1) if group_index > 0 else "势函数"
            groups.append((label, data))
            group_index += 1
            if group_index >= 4:
                break
    if not groups:
        raise ValueError("文件不包含有效密度网格")
    return atoms, groups

def _density_options(data, label):
    """根据有效数据生成等值面默认值及滑杆量程。

    label 可为 '总电荷密度'（非负、默认 0.02）、'自旋密度'（允许负值、默认中位数）、
    '势函数'（允许负值、默认中位数）。
    """
    import numpy as np

    finite = data[np.isfinite(data)]
    if not finite.size:
        raise ValueError("密度网格没有有限数值")
    minimum = float(finite.min())
    maximum = float(finite.max())
    if minimum == maximum:
        delta = max(abs(minimum) * 0.1, 0.001)
        minimum, maximum = minimum - delta, maximum + delta
    is_total_charge = label == "总电荷密度"
    if is_total_charge:
        lower = max(0.0, minimum)
        upper = float(np.quantile(finite, 0.99))
        value = 0.02
    else:
        lower = float(np.quantile(finite, 0.01))
        upper = float(np.quantile(finite, 0.99))
        value = float(np.median(finite))
    if upper <= lower:
        lower, upper = minimum, maximum
    value = min(max(value, lower), upper)
    step = (upper - lower) / 1000
    value = lower + round((value - lower) / step) * step
    return {"min": lower, "max": upper, "step": step, "value": value}

def _insert_atom(atoms, index, atom):
    """在 ASE Atoms 的指定位置插入一个 Atom，保留所有数组与晶格/PBC。

    ASE 的 ``Atoms`` 只有 ``append``/``extend``，没有 ``insert``；直接调用
    ``atoms.insert(...)`` 会抛 AttributeError，调用方若静默忽略异常，新增
    原子就不会写回结构文件。这里先追加到末尾，再按目标顺序重排所有数组。
    """
    atoms.append(atom)
    last = len(atoms) - 1
    idx = max(0, min(int(index), last))
    if idx == last:
        return
    order = list(range(last))
    order.insert(idx, last)
    for name, arr in list(atoms.arrays.items()):
        atoms.arrays[name] = arr[order].copy()

def _read_frames(path, limit):
    """读取轨迹的前 limit 帧；单帧结构返回只含 1 帧的列表。"""
    from ase.io import read as ase_read

    style = _lammps_data_style(path)
    fmt = _ase_format_from_suffix(path)
    if style is not None:
        kwargs = {"format": "lammps-data", "atom_style": style}
    elif fmt is not None:
        kwargs = {"format": fmt}
    else:
        kwargs = {}

    try:
        seq = ase_read(str(path), index=slice(0, limit), **kwargs)
    except Exception:
        try:
            seq = ase_read(str(path), index=":", **kwargs)[:limit]
        except Exception as ase_exc:
            raise ase_exc
    if not isinstance(seq, list):
        seq = [seq]
    return seq

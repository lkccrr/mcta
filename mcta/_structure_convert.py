"""Shared structure-file utilities: format detection, atom reading/writing,
VASP coordinate restoration, fixed-atom constraints and server filename constants.

Located at the mcta top level and shared by mcta.sh._helpers.z2_convert,
make_supercell, mcta.mc.geometry.from_structure and mcta.server
(_structure.py / _handlers.py) to avoid duplicate implementations.
"""
import logging

logger = logging.getLogger(__name__)


import os
import re
import sys
import json
import xml.etree.ElementTree as ET
from pathlib import Path

from ase.data import atomic_numbers
from ase.io import read, write

SYNOPSIS = "Usage: mt.sh z2 IN [OUT] (mt.sh z2 -h for details)"

# 输出名 stem 包含这些关键字时，ASE 会按 VASP 路由（忽略扩展名），所以输出侧
# 同样按 VASP 处理，确保固定原子约束能保留。跟 _is_vasp_input / _read_format 对齐。
VASP_OUTPUT_KEYS = ("POSCAR", "CONTCAR", "SPOSCAR")

# ASE format 名与扩展名不完全一致的别名映射
FORMAT_ALIAS = {
    # 只有 ASE format 名与扩展名不一致的才需要映射
    ".poscar": "vasp",
    ".vasp": "vasp",
    ".pdb": "proteindatabank",
    ".xyz": "extxyz",   # extxyz writer 自动带 Lattice/pbc/constraints 元数据
    ".xtd": "xsd",      # Materials Studio .xtd 与 .xsd 同格式
    ".xdatcar": "vasp-xdatcar",  # VASP XDATCAR 多帧轨迹
    ".outcar": "vasp-out",       # VASP OUTCAR
}


# ---- Server-side filename recognition constants (from server/_structure.py) ----

# 纯 JSON（*_mcta.json 视图存档、日志等）一律按文本处理
JSON_EXTS = {".json"}

# Materials Studio 的 .xsd 与常规 .xml 都是 XML 文本；.xsd 额外按 3D 结构打开
XML_EXTS = {".xml", ".xsd"}

# 纯 XML 文档不当结构；.xsd 保留结构类型
XML_DOC_EXTS = {".xml"}

# 识别为结构文件的扩展名
STRUCT_EXTS = {
    ".cif", ".vasp", ".poscar", ".contcar", ".xyz", ".extxyz", ".xsf",
    ".pdb", ".mol", ".mol2", ".sdf", ".res", ".gen", ".traj",
    ".xsd", ".xtd",
    ".cell", ".castep", ".geom",
    ".xv",
    ".car", ".arc",
    ".gjf", ".com",
    ".xdatcar", ".outcar",
    ".gro", ".dump", ".dcd", ".wout",
    ".cjson", ".struct", ".rmc6f", ".qbox", ".mustem", ".magres",
}

# 识别为结构文件的裸文件名
STRUCT_NAMES = {"POSCAR", "CONTCAR", "SPOSCAR", "XDATCAR", "OUTCAR", "GEOMETRY.IN"}

# VASP 电荷密度/势函数文件名
DENSITY_NAMES = {"CHGCAR", "CHG", "LOCPOT"}
DENSITY_PREFIXES = ("CHGCAR", "CHG", "LOCPOT")
STRUCT_PREFIXES = ("POSCAR-",)

# LAMMPS data 按内容判断
LAMMPS_DATA_EXTS = {".data", ".lmp", ".lammps"}


def _fail(message):
    print("ERROR: " + message, file=sys.stderr)
    print(SYNOPSIS, file=sys.stderr)
    return 1


# ---- XML tag helpers and MS constraint tokens ----


def _local(tag):
    return str(tag).lower().rsplit("}", 1)[-1]


def _tokens_for(f):
    """MS 限制属性：三轴全固定用 XYZ/FractionalXYZ（与 MS 自身写法一致）。"""
    axes = [axis for axis in ("x", "y", "z") if f and f.get(axis)]
    if not axes:
        return []  # 未固定：不写任何约束 token
    if len(axes) == 3:
        return ["XYZ", "FractionalXYZ"]
    return [token for axis in axes
            for token in (axis.upper(), "Fractional" + axis.upper())]


def _resolve_format(path):
    """统一判断输入/输出路径的 ASE format。"""
    base = os.path.basename(str(path))
    stem_upper, ext = os.path.splitext(base)
    ext = ext.lower()
    if ext:
        if FORMAT_ALIAS.get(ext) == "vasp":
            return "vasp"
        return FORMAT_ALIAS.get(ext, ext.lstrip("."))
    return "vasp" if any(k in stem_upper.upper() for k in VASP_OUTPUT_KEYS) else None


def _resolve_out(in_path, out_arg):
    """根据输入和可选的 out_arg 决定最终输出路径。

    语义（与文件头注释保持一致）：
      · 省略 out_arg → stem + .cif（默认格式）
      · 输出名 stem 含 POSCAR/CONTCAR/SPOSCAR → 就是输出文件名，VASP 格式
        （POSCAR / SPOSCAR / CONTCAR / POSCAR_out / CONTCAR.final 都属于这类）
      · 以 . 开头 → 扩展名（拼 stem），如 .cif → stem.cif
      · 含 . 且 stem 不含 VASP 关键字 → 完整文件名，如 out.cif / roundtrip.dat
      · 不含 . 且 stem 不含 VASP 关键字 → 视为扩展名，拼 stem，
        如 xsd → stem.xsd；cif → stem.cif；xyz → stem.xyz
    """
    stem, _ = os.path.splitext(in_path)
    if out_arg is None:
        return stem + ".cif"

    base = os.path.basename(out_arg)
    has_dir = "/" in out_arg or "\\" in out_arg

    # stem 含 POSCAR / SPOSCAR / CONTCAR：就是输出文件名（VASP 格式，ASE 会忽略扩展名）
    out_stem_upper = os.path.splitext(base)[0].upper()
    if any(k in out_stem_upper for k in VASP_OUTPUT_KEYS):
        return out_arg

    # 完整路径（含目录分隔符）
    if has_dir:
        return out_arg

    # 纯扩展名（以 . 开头，不含路径）
    if out_arg.startswith("."):
        return stem + out_arg

    # 不含 . → 视为扩展名，拼 stem
    if "." not in base:
        return stem + "." + out_arg

    # 含 . → 完整文件名
    return out_arg


def _ase_format_from_suffix(path):
    """Return the ASE format for a path, reusing the shared alias mapping."""
    return _resolve_format(path)


_ASE_LAMMPS_STYLES = frozenset({
    "angle", "atomic", "bond", "body", "charge", "dipole", "ellipsoid",
    "full", "line", "molecular", "sphere", "template", "tri",
})


def _lammps_data_style(path):
    """Detect a LAMMPS data file and guess its atom_style for ASE.

    Returns an atom_style string, or None when the file is not a LAMMPS data file.
    """
    try:
        with open(path, encoding="utf-8", errors="replace") as fh:
            lines = [next(fh, "") for _ in range(400)]
    except (OSError, ValueError):
        return None
    n_atoms = None
    counts = {}
    box_rows = 0
    atoms_at = None
    declared = None
    for i, raw in enumerate(lines):
        text = raw.strip()
        if not text:
            continue
        if text.startswith("#"):
            m = re.search(r"atom_style\s*[:=]\s*([a-z]+)", text.lower())
            if m and m.group(1) in _ASE_LAMMPS_STYLES:
                declared = m.group(1)
            continue
        m = re.match(r"^(\d+)\s+atoms\b", text, re.I)
        if m:
            n_atoms = int(m.group(1))
            continue
        m = re.match(r"^(\d+)\s+(bonds|angles|dihedrals|impropers|atom types)\b", text, re.I)
        if m:
            counts[m.group(2).lower()] = int(m.group(1))
            continue
        if re.search(r"\b(xlo|xhi|ylo|yhi|zlo|zhi)\b", text):
            box_rows += 1
        if re.match(r"^Atoms\s*(#.*)?$", text, re.I):
            atoms_at = i
            break
    if n_atoms is None or n_atoms <= 0 or box_rows < 2 or atoms_at is None:
        return None
    if declared:
        return declared
    ncols = 0
    for raw in lines[atoms_at + 1: atoms_at + 12]:
        text = raw.strip()
        if not text or text.startswith("#"):
            continue
        ncols = len(text.split())
        break
    if any(counts.get(k, 0) > 0 for k in ("bonds", "angles", "dihedrals", "impropers")):
        return "full" if ncols >= 7 else ("molecular" if ncols == 6 else "atomic")
    if ncols in (6, 9):
        return "charge"
    return "atomic"


def _vasp_atoms_by_number(atoms):
    """按原子序数从小到大分组重排 atoms，返回 (atoms_new, symbol_count, new_indices)。

    symbol_count 是 [(sym, count), ...] 列表（ASE write_vasp 需要）。
    new_indices: new_atoms[k] = old_atoms[new_indices[k]]，
    上层用它重排 fixed_flags。
    """
    syms = atoms.get_chemical_symbols()
    indexed = list(enumerate(syms))
    indexed.sort(key=lambda pair: (atomic_numbers.get(pair[1], 999), pair[0]))
    new_indices = [i for i, _ in indexed]
    new_atoms = atoms[new_indices]
    # 保持顺序的 [(sym, count), ...]
    counts = []
    for sym in new_atoms.get_chemical_symbols():
        if counts and counts[-1][0] == sym:
            counts[-1] = (sym, counts[-1][1] + 1)
        else:
            counts.append((sym, 1))
    return new_atoms, counts, new_indices


def _has_continuous_groups(symbols):
    """判断元素是否已分组连续出现（VASP POSCAR 输入格式）。"""
    seen = []
    last = None
    for s in symbols:
        if s != last:
            if s in seen:
                return False
            seen.append(s)
            last = s
    return True


def _symbol_count_in_order(symbols):
    """返回 [(元素, 计数), ...] 列表，保持首次出现顺序。

    ASE 的 write_vasp 需要 symbol_count 是元组列表，
    不能是 dict（dict 迭代只给 key）。
    """
    out = []
    for s in symbols:
        if out and out[-1][0] == s:
            out[-1] = (s, out[-1][1] + 1)
        else:
            out.append((s, 1))
    return out


# ---- VASP coordinate / velocity helpers ----


def _vasp_coord_info(path):
    """识别 VASP POSCAR 类文件的元信息。

    分别读取 scale_precision / lattice_precision / coord_precision。
    返回字典；非 VASP 文件或解析失败返回 None。
    """
    try:
        raw = Path(str(path)).read_bytes()[:200000]
    except (OSError, ValueError):
        return None
    text = raw.decode("utf-8", errors="replace")
    lines = text.splitlines()
    if len(lines) < 8:
        return None

    def _ints(line):
        try:
            out = [int(x) for x in line.split()]
            return out if out and all(v > 0 for v in out) else None
        except ValueError:
            return None

    try:
        scale = float(lines[1].split()[0])
    except (ValueError, IndexError):
        return None
    if scale <= 0:
        return None
    try:
        lattice = [[float(x) for x in lines[k].split()[:3]] for k in (2, 3, 4)]
    except (ValueError, IndexError):
        return None

    counts = _ints(lines[6]) if len(lines) > 6 else None
    vasp5 = counts is not None
    if not vasp5:
        counts = _ints(lines[5]) if len(lines) > 5 else None
    if not counts:
        return None
    mode_idx = 7 if vasp5 else 6
    selective = False
    if mode_idx < len(lines) and lines[mode_idx].strip().lower().startswith("selective"):
        selective = True
        mode_idx += 1
    if mode_idx >= len(lines):
        return None
    mode = lines[mode_idx].strip().lower()
    direct = mode.startswith("d")
    if not (direct or mode.startswith("c") or mode.startswith("k")):
        return None
    elements = []
    if vasp5 and len(lines) > 5:
        candidates = lines[5].split()
        if len(candidates) == len(counts):
            elements = candidates

    def _prec(line):
        parts = line.split()
        return max((len(p.split(".", 1)[1]) for p in parts if "." in p), default=0)

    # 分别读取：scale / 3 行晶格 / 坐标
    # 注意：坐标精度只在前 n_atoms 行坐标里采样，不能把坐标块后面的 MD 速度块
    # （形如 0.00000000E+00）算进坐标精度，否则输出坐标的小数位会被速度数据带偏。
    scale_prec = _prec(lines[1])
    lattice_prec = max((_prec(lines[k]) for k in (2, 3, 4) if k < len(lines)), default=0)
    coord_prec = 0
    n_atoms = sum(counts)
    for cl in lines[mode_idx + 1:mode_idx + 1 + n_atoms]:
        parts = cl.split()
        if len(parts) >= 3 and all("." in p for p in parts[:3]):
            coord_prec = max(coord_prec, _prec(" ".join(parts[:3])))

    return {
        "scale": scale, "lattice": lattice, "counts": counts, "elements": elements,
        "direct": direct, "vasp5": vasp5, "selective": selective,
        "mode_idx": mode_idx, "mode_line": lines[mode_idx],
        "n_atoms": n_atoms,
        "scale_precision": scale_prec,
        "lattice_precision": lattice_prec,
        "coord_precision": coord_prec,
    }


def _is_vasp_velocity_line(line):
    """一行是否为 VASP 速度行：恰好三个浮点数（无 T/F 标记）。"""
    parts = str(line).split()
    if len(parts) != 3:
        return False
    try:
        [float(p) for p in parts]
    except ValueError:
        return False
    return True


def _read_vasp_velocity_block(path):
    """读取 VASP 坐标块之后的速度块原文（原样保留科学计数法格式）。

    VASP 的 CONTCAR 在 MD 计算后会在原子坐标块之后追加一段原子速度：
    每行三个浮点数（常见为 0.00000000E+00），前面通常空一行。ASE 3.29+
    会把这段速度读入 Atoms，并在写回时插入一行 'Cartesian' 再重写数值格式。
    这里从源文件取出这段原文，写回时原样附加，避免出现多余的模式行。

    返回原文字符串（以换行结尾）；源文件不是 VASP / 没有速度块时返回 None。
    """
    try:
        lines = Path(str(path)).read_text(errors="replace").splitlines()
    except (OSError, ValueError):
        return None
    info = _vasp_coord_info(path)
    if not info:
        return None
    mode_idx = info["mode_idx"]
    n_atoms = info["n_atoms"]
    coord_end = mode_idx + 1 + n_atoms
    if coord_end >= len(lines):
        return None
    tail = lines[coord_end:]

    # 找到坐标块之后第一段连续的 n_atoms 行「三个浮点数」，即速度块。
    block_start = None
    for i in range(len(tail) - n_atoms + 1):
        if all(_is_vasp_velocity_line(tail[j]) for j in range(i, i + n_atoms)):
            block_start = i
            break
    if block_start is None:
        return None
    # 坐标与速度之间的空行（含其空白字符）属于源格式，一并原样保留。
    separator = tail[block_start - 1] if block_start > 0 else None
    prefix = separator + "\n" if separator is not None and not separator.strip() else ""
    return prefix + "\n".join(tail[block_start:block_start + n_atoms]) + "\n"


def _strip_velocities_for_write(atoms):
    """返回写出用的 Atoms（移除 momenta），避免 ASE 自行插入 Cartesian 速度块。"""
    if atoms is not None and atoms.has("momenta"):
        atoms = atoms.copy()
        del atoms.arrays["momenta"]
    return atoms


def _append_vasp_velocity_block(path, block):
    """把源文件速度块原文追加到写出的 VASP 文件末尾。"""
    if not block:
        return
    with open(path, "a", encoding="utf-8", newline="\n") as handle:
        handle.write(block if block.endswith("\n") else block + "\n")


# ---- Fixed-atom constraints: ASE <-> {x,y,z} flags ----


def _ase_fixed_flags(atoms):
    """从 ASE 约束读取固定标记 [{x,y,z} 或 None, ...]；无固定原子时返回 None。

    供“非 VASP/XSD 源文件”（如 .traj / .xyz）作为固定信息的来源，
    让支持约束的格式（VASP / XSD / XTD / traj / extxyz 等）之间默认互相保留。
    """
    from ase.constraints import FixAtoms, FixScaled, FixCartesian
    if atoms is None:
        return None
    n = len(atoms)
    flags = [None] * n
    found = False
    for constr in (atoms.constraints or []):
        if isinstance(constr, FixAtoms):
            indices = constr.index
            if not hasattr(indices, "__iter__"):
                indices = [indices]
            for i in indices:
                i = int(i)
                if 0 <= i < n:
                    f = flags[i] or {"x": False, "y": False, "z": False}
                    f["x"] = f["y"] = f["z"] = True
                    flags[i] = f
                    found = True
        elif isinstance(constr, (FixScaled, FixCartesian)):
            # ASE 3.29 的 FixCartesian/FixScaled：index 是数组（可能含多个
            # 原子），掩码属性为 .mask（旧版为 .a）。两种形式都要兼容。
            indices = constr.index
            if not hasattr(indices, "__iter__"):
                indices = [indices]
            mask = getattr(constr, "mask", None)
            if mask is None:
                mask = getattr(constr, "a", (True, True, True))
            axes = [bool(v) for v in mask]
            for i in indices:
                i = int(i)
                if 0 <= i < n:
                    f = flags[i] or {"x": False, "y": False, "z": False}
                    for axis, val in zip(("x", "y", "z"), axes):
                        if val:
                            f[axis] = True
                    flags[i] = f
                    found = True
    return flags if found else None


def _clear_ase_constraints(atoms):
    """返回移除全部 ASE 约束的 Atoms 拷贝（用于 selective=false）。"""
    if atoms is None:
        return atoms
    atoms = atoms.copy()
    atoms.set_constraint([])
    return atoms


def _apply_fixed_flags_to_atoms(atoms, flags):
    """返回按 flags 设置 ASE 约束的 Atoms 拷贝，供 ASE 原生格式写出时保留固定信息。"""
    from ase.constraints import FixAtoms, FixCartesian
    if atoms is None:
        return atoms
    atoms = atoms.copy()
    atoms.set_constraint([])
    full, partial = [], []
    for i, f in enumerate(flags or []):
        if i >= len(atoms) or not f:
            continue
        axes = [bool(f.get(axis)) for axis in ("x", "y", "z")]
        if not any(axes):
            continue
        if all(axes):
            full.append(i)
        else:
            partial.append(FixCartesian(i, mask=axes))
    constraints = []
    if full:
        constraints.append(FixAtoms(full))
    constraints.extend(partial)
    if constraints:
        atoms.set_constraint(constraints)
    return atoms


def _write_xsd_or_finalize(out, flags, drop_fixed):
    """XSD/XTD 输出：写回固定约束（除非 drop_fixed），并保证 MS 头/显示样式。"""
    if not drop_fixed and flags and any(
            f and any(f.values()) for f in flags):
        try:
            if _write_xsd_restrictions(out, flags):
                return
        except Exception:
            logger.debug("忽略异常：_write_xsd_or_finalize", exc_info=True)
    try:
        _finalize_ms_xsd(ET.parse(out), out)
    except Exception:
        logger.debug("忽略异常：_write_xsd_or_finalize", exc_info=True)


def _restore_vasp_coord_format(text, info, symbols=None, selective=None,
                               want_selective=None):
    """把 ASE 写出的 POSCAR 还原成原文件格式 —— 列右对齐版。

    want_selective 为三态：None=沿用 ASE 写出的状态；True=强制保留
    Selective dynamics（无固定原子则全 T）；False=强制去掉该行及 T/F。

    精度来源：info["scale_precision"] / ["lattice_precision"] / ["coord_precision"]，
    分别控制 scale / 晶格 / 坐标 的小数位数。

    列右对齐：每列独立 max_w → 每列数值右对齐 → 小数点自动对齐。
    行首空格：scale/晶格 LAT_INDENT (≥4)，坐标 COORD_INDENT (≥1)。
    列间固定 COL_SEP 空格；T/F 前 TF_SEP 空格。
    """
    lines = text.splitlines()

    def _ints(line):
        try:
            out = [int(x) for x in line.split()]
            return out if out and all(v > 0 for v in out) else None
        except ValueError:
            return None

    out_counts = _ints(lines[6]) if len(lines) > 6 else None
    out_vasp5 = out_counts is not None
    if not out_counts:
        out_counts = _ints(lines[5]) if len(lines) > 5 else None
    if not out_counts:
        return text
    out_mode_idx = 7 if out_vasp5 else 6
    if out_mode_idx < len(lines) and lines[out_mode_idx].strip().lower().startswith("selective"):
        out_mode_idx += 1
    if out_mode_idx >= len(lines):
        return text
    mode_words = lines[out_mode_idx].strip().split()
    if not mode_words:
        return text
    out_mode = mode_words[0].lower()
    out_direct = out_mode.startswith("d")
    if not (out_direct or out_mode.startswith("c") or out_mode.startswith("k")):
        return text
    try:
        out_lattice = [[float(x) for x in lines[k].split()[:3]] for k in (2, 3, 4)]
    except (ValueError, IndexError):
        return text
    n_atoms = len(symbols) if symbols else sum(out_counts)
    orig_scale = info["scale"]
    want_direct = bool(info["direct"])

    # 分别读取三个精度
    sp = info.get("scale_precision") or 16
    lp = info.get("lattice_precision") or 16
    cp = info.get("coord_precision") or lp

    def _sfmt(v):
        return ("%%.%df" % sp) % float(v)
    def _lfmt(v):
        return ("%%.%df" % lp) % float(v)
    def _cfmt(v):
        return ("%%.%df" % cp) % float(v)

    def _cart_to_frac(cart, cell):
        a, b, c = cell[0]; d, e, f = cell[1]; g, h, i = cell[2]
        det = a * (e * i - f * h) - b * (d * i - f * g) + c * (d * h - e * g)
        if abs(det) < 1e-12:
            return None
        inv = [
            [(e * i - f * h) / det, (c * h - b * i) / det, (b * f - c * e) / det],
            [(f * g - d * i) / det, (a * i - c * g) / det, (c * d - a * f) / det],
            [(d * h - e * g) / det, (b * g - a * h) / det, (a * e - b * d) / det],
        ]
        return [sum(cart[j] * inv[j][k] for j in range(3)) for k in range(3)]

    coord_start = out_mode_idx + 1
    has_fixed = bool(selective) and any(
        f and any(f.get(axis) for axis in ("x", "y", "z")) for f in selective)
    TF_SEP = "   "
    COL_SEP = "  "
    LAT_INDENT = "    "
    COORD_INDENT = "  "

    coord_blocks = []
    for offset in range(n_atoms):
        idx = coord_start + offset
        if idx >= len(lines):
            break
        parts = lines[idx].split()
        if len(parts) < 3:
            continue
        try:
            vals = [float(x) for x in parts[:3]]
        except ValueError:
            continue
        converted = None
        if want_direct and not out_direct:
            converted = _cart_to_frac(vals, out_lattice)
        elif not want_direct and out_direct:
            converted = [sum(vals[k] * out_lattice[k][j] for k in range(3)) / orig_scale
                         for j in range(3)]
        elif not want_direct:
            converted = [v / orig_scale for v in vals]
        coords = converted if converted else vals

        if want_selective is False:
            tail = ""
        elif want_selective is True:
            f = selective[offset] if (selective and offset < len(selective)) else None
            if f and any(f.get(axis) for axis in ("x", "y", "z")):
                tail = TF_SEP + TF_SEP.join(
                    "F" if f.get(axis) else "T" for axis in ("x", "y", "z"))
            else:
                tail = TF_SEP + TF_SEP.join(["T", "T", "T"])
        elif selective is None:
            tail = (TF_SEP + TF_SEP.join(parts[3:])) if len(parts) > 3 else ""
        elif has_fixed:
            f = selective[offset] if offset < len(selective) else None
            if f and any(f.get(axis) for axis in ("x", "y", "z")):
                tail = TF_SEP + TF_SEP.join(
                    "F" if f.get(axis) else "T" for axis in ("x", "y", "z"))
            else:
                tail = TF_SEP + TF_SEP.join(["T", "T", "T"])
        else:
            tail = ""
        coord_blocks.append((idx, [_cfmt(v) for v in coords], tail, offset))

    # ======== 晶格每列独立 max_w ========
    lat_vals = []
    for i, k in enumerate((2, 3, 4)):
        row = [_lfmt(out_lattice[i][j] / orig_scale) for j in range(3)]
        lat_vals.append(row)
    scale_str = _sfmt(orig_scale)

    col0_w = max([len(scale_str)] + [len(row[0]) for row in lat_vals])
    col1_w = max(len(row[1]) for row in lat_vals)
    col2_w = max(len(row[2]) for row in lat_vals)

    lines[1] = LAT_INDENT + f"{scale_str:>{col0_w}}"
    for i, k in enumerate((2, 3, 4)):
        c0 = f"{lat_vals[i][0]:>{col0_w}}"
        c1 = f"{lat_vals[i][1]:>{col1_w}}"
        c2 = f"{lat_vals[i][2]:>{col2_w}}"
        lines[k] = LAT_INDENT + COL_SEP.join([c0, c1, c2])

    # ======== 坐标每列独立 max_w ========
    if coord_blocks:
        coord_col0_w = max(len(blk[1][0]) for blk in coord_blocks)
        coord_col1_w = max(len(blk[1][1]) for blk in coord_blocks)
        coord_col2_w = max(len(blk[1][2]) for blk in coord_blocks)
    else:
        coord_col0_w = coord_col1_w = coord_col2_w = 12

    for idx, coord_strs, tail, _ in coord_blocks:
        c0 = f"{coord_strs[0]:>{coord_col0_w}}"
        c1 = f"{coord_strs[1]:>{coord_col1_w}}"
        c2 = f"{coord_strs[2]:>{coord_col2_w}}"
        lines[idx] = COORD_INDENT + COL_SEP.join([c0, c1, c2]) + tail

    if symbols:
        labels = [str(s) for s in (info.get("elements") or [])]
        by_base = {}
        for lab in labels:
            mm = re.match(r"^\s*([A-Z][a-z]?)", lab)
            by_base.setdefault(mm.group(1) if mm else lab.strip(), lab)
        syms = [str(sym) for sym in symbols]
        unique = []
        for sym in syms:
            if sym not in unique:
                unique.append(sym)
        sym_by_offset = {blk[3]: str(sym) for blk, sym in zip(coord_blocks, syms[:len(coord_blocks)])}
        buckets = {sym: [] for sym in unique}
        for blk in coord_blocks:
            sym = sym_by_offset.get(blk[3])
            if sym:
                buckets[sym].append(lines[blk[0]])
        new_order_lines = []
        for sym in unique:
            new_order_lines.extend(buckets[sym])
        for blk, row in zip(coord_blocks, new_order_lines):
            lines[blk[0]] = row
        pairs = [(by_base.get(sym, sym), len(buckets[sym])) for sym in unique]
        species_line = "   " + "   ".join(sym for sym, _ in pairs)
        count_line = "    " + "    ".join(str(n) for _, n in pairs)
        if out_vasp5:
            lines[5] = species_line
            lines[6] = count_line
        elif info.get("vasp5", True):
            if out_vasp5:
                lines.insert(5, species_line)
                out_mode_idx += 1
            else:
                lines[5] = count_line

    # 模式行与 want_direct 保持一致（调用方已按用户请求设置 info["direct"]）；
    # 不能再照抄 info["mode_line"]，否则 direct=False 会被改回源文件的 Direct。
    lines[out_mode_idx] = "Direct" if want_direct else "Cartesian"
    sel_at = next((j for j, line in enumerate(lines[:out_mode_idx + 1])
                   if str(line).strip().lower().startswith("selective")), None)
    if want_selective is False:
        if sel_at is not None:
            del lines[sel_at]
    elif want_selective is True:
        if sel_at is None:
            lines.insert(out_mode_idx, "Selective dynamics")
    elif selective is not None:
        if has_fixed and sel_at is None:
            lines.insert(out_mode_idx, "Selective dynamics")
        elif not has_fixed and sel_at is not None:
            del lines[sel_at]
    if not info.get("vasp5", True) and out_vasp5:
        del lines[5]
    return "\n".join(lines) + "\n"


def _vasp_flags(path, natoms):
    """读取 POSCAR 的 Selective dynamics 标记，按原子顺序返回 {x,y,z} 或 None。"""
    try:
        lines = open(path, encoding="utf-8", errors="replace").read().splitlines()
    except OSError:
        return None
    mode = None
    selective = False
    for i, line in enumerate(lines[:12]):
        words = line.split()
        if not words:
            continue
        if words[0].lower().startswith("selective"):
            selective = True
            continue
        if words[0].lower().startswith(("direct", "cartesian", "k")):
            mode = i
            break
    if mode is None or not selective:
        return None
    flags = []
    for line in lines[mode + 1:mode + 1 + natoms]:
        parts = line.split()
        if len(parts) < 6:
            flags.append(None)
            continue
        f = {"x": parts[3].upper().startswith("F"),
             "y": parts[4].upper().startswith("F"),
             "z": parts[5].upper().startswith("F")}
        flags.append(f if any(f.values()) else None)
    return flags if any(flags) else None


def _ms_fixed_flags(path, natoms):
    """读取 MS XSD/XTD 的 Atom3d 约束，按原子顺序返回 {x,y,z} 或 None。"""
    try:
        root = ET.parse(path).getroot()
    except Exception:  # noqa: BLE001
        return None
    if _local(root.tag) not in ("xsd", "xtd"):
        return None
    restrictions = {}
    for node in root.iter():
        if "restriction" in _local(node.tag):
            rid = (node.get("ID") or "").strip()
            if rid:
                props = set(t.strip().upper() for t in
                            (node.get("RestrictsProperties") or "").split(",") if t.strip())
                restrictions.setdefault(rid, set()).update(props)
    nodes = []
    for tag in ("identitymapping", "frame", "configuration"):
        container = next((n for n in root.iter() if _local(n.tag) == tag), None)
        if container is not None:
            nodes = [n for n in container.iter() if _local(n.tag) in ("atom3d", "atom")]
            if nodes:
                break
    if not nodes:
        nodes = [n for n in root.iter() if _local(n.tag) in ("atom3d", "atom")]
    if len(nodes) != natoms:
        return None
    flags = []
    for node in nodes:
        tokens = set(t.strip().upper() for t in
                     (node.get("RestrictedProperties") or "").split(",") if t.strip())
        if not tokens:
            for rid in (node.get("RestrictedBy") or "").split(","):
                tokens.update(restrictions.get(rid.strip(), set()))
        if "XYZ" in tokens or "FRACTIONALXYZ" in tokens:
            flags.append({"x": True, "y": True, "z": True})
        else:
            f = {"x": bool(tokens & {"X", "FRACTIONALX"}),
                 "y": bool(tokens & {"Y", "FRACTIONALY"}),
                 "z": bool(tokens & {"Z", "FRACTIONALZ"})}
            flags.append(f if any(f.values()) else None)
    return flags if any(flags) else None


def _write_vasp_selective(path, flags):
    """在 ASE 写出的 VASP 文件里加入 Selective dynamics 与逐原子 T/F。"""
    lines = open(path, encoding="utf-8", errors="replace").read().splitlines()
    mode = None
    for i, line in enumerate(lines[:12]):
        words = line.split()
        if words and words[0].lower().startswith(("direct", "cartesian", "k")):
            mode = i
            break
    if mode is None:
        return False
    # ASE 读带约束的 POSCAR 时会自行写 Selective dynamics，先去掉旧行再统一重写。
    lines = [line for line in lines
             if not line.split() or not line.split()[0].lower().startswith("selective")]
    mode = next(i for i, line in enumerate(lines[:12])
                if line.split() and line.split()[0].lower().startswith(("direct", "cartesian", "k")))
    lines.insert(mode, "Selective dynamics")
    mode += 1
    for offset, f in enumerate(flags):
        idx = mode + 1 + offset
        if idx >= len(lines):
            break
        parts = lines[idx].split()
        if len(parts) < 3:
            continue
        marks = ["F" if (f and f.get(a)) else "T" for a in ("x", "y", "z")]
        lines[idx] = "   ".join(parts[:3]) + "   " + "   ".join(marks)
    with open(path, "w", encoding="utf-8", newline="\n") as handle:
        handle.write("\n".join(lines) + "\n")
    return True


def _write_xsd_restrictions(path, flags):
    """把 T/F 标记写回 ASE 生成的 XSD：CompleteRestriction + Atom3d 属性。

    必须满足三个 MS 约束，否则报 "did not get loaded":
      1. CompleteRestriction 位置：在 Atom3d 和 SpaceGroup 之间（不能末尾）
      2. RestrictsObjects 格式：ci(N): 前缀 + 扁平 ID 列表，N 为对象总数
         （与 Materials Studio 原生文件一致）
      3. IdentityMapping 同步：CR ID 必须加进 DefectObjects，NumDefects+1
    """
    if not flags or not any(flags):
        return False
    tree = ET.parse(path)
    root = tree.getroot()
    container = next((n for n in root.iter() if _local(n.tag) == "identitymapping"), None)
    if container is None:
        container = next((n for n in root.iter()
                          if _local(n.tag) == "atomistictreeroot"), None)
    if container is None:
        return False
    nodes = [n for n in container.iter() if _local(n.tag) in ("atom3d", "atom")]
    if len(nodes) != len(flags):
        return False
    ids = [int(n.get("ID")) for n in root.iter()
           if (n.get("ID") or "").isdigit()]
    rid = str(max(ids, default=100) + 1)
    mapping = container.get("ID") or ""
    parent = nodes[0].get("Parent") or "2"
    # 清掉旧约束，避免重复固定时累积多个 CompleteRestriction。
    for p in root.iter():
        for child in list(p):
            if _local(child.tag) == "completerestriction":
                p.remove(child)
    for node in nodes:
        node.attrib.pop("RestrictedBy", None)
        node.attrib.pop("RestrictedProperties", None)
    pairs = []
    for node, f in zip(nodes, flags):
        tokens = _tokens_for(f)
        if not tokens:
            continue
        node.set("RestrictedProperties", ",".join(tokens))
        node.set("RestrictedBy", ",".join([rid] * len(tokens)))
        pairs.append((node, tokens))
    if not pairs:
        tree.write(path, encoding="utf-8", xml_declaration=True)
        return False

    # === 构造 ci(N): 扁平 RestrictsObjects + RestrictsProperties ===
    # 按 property 外层、atom 内层展开，atom ID 升序；ci(N) 的 N = 展开对象数。
    # MS 原生文件（100-CdI.xsd 等）均使用 ci(N): 前缀，缺失会导致打开失败。
    # 例如 2 atoms × 2 tokens = "ci(4):4,5,4,5" / "XYZ,XYZ,FractionalXYZ,FractionalXYZ"
    flat_objects, flat_props = [], []
    # 按 property 索引分组，外层 property、内层 atom（ID 排序）
    max_tokens = max(len(tokens) for _, tokens in pairs)
    for g in range(max_tokens):
        sorted_atoms = sorted(
            ((int(n.get("ID")), tokens[g])
             for n, tokens in pairs if g < len(tokens)),
            key=lambda x: x[0])
        for aid, prop in sorted_atoms:
            flat_objects.append(str(aid))
            flat_props.append(prop)

    # === 找 SpaceGroup 位置，在它之前插入 CompleteRestriction ===
    insert_at = len(container)
    for i, child in enumerate(container):
        if _local(child.tag) in ("spacegroup",):
            insert_at = i
            break

    cr = ET.Element("CompleteRestriction", {
        "ID": rid, "Mapping": mapping, "Parent": parent,
        "RestrictsObjects": "ci(%d):%s" % (len(flat_objects), ",".join(flat_objects)),
        "RestrictsProperties": ",".join(flat_props),
    })
    container.insert(insert_at, cr)

    # === 关键！同步 IdentityMapping 的 DefectObjects + NumDefects ===
    old_do = container.get("DefectObjects", "")
    old_nd = int(container.get("NumDefects", "0"))
    existing_ids = set(old_do.split(",")) if old_do else set()
    if rid not in existing_ids:
        new_do = (old_do + "," + rid) if old_do else rid
        container.set("DefectObjects", new_do)
        container.set("NumDefects", str(old_nd + 1))

    _finalize_ms_xsd(tree, path)
    return True


def _apply_ms_display_style(tree):
    """设置 Materials Studio XSD 的默认显示样式：

    Atom3d:  DisplayStyle="Ball and Stick", StickRadius="10",
             BallSize 按共价半径缩放（≈ cov_radius × 50）
    SpaceGroup: DisplayStyle="Dashed", Color="51,51,255,0",
                LineThickness="1"
    """
    from ase.data import covalent_radii

    # 找 Atom3d 和 SpaceGroup 节点
    atom_nodes = [n for n in tree.iter() if _local(n.tag) == "atom3d"]
    sg_nodes = [n for n in tree.iter() if _local(n.tag) == "spacegroup"]

    # 原子样式
    for node in atom_nodes:
        sym = node.get("Components") or ""
        z = atomic_numbers.get(sym, 0)
        cov = covalent_radii[z] if z else 1.0
        ball_size = max(20, int(cov * 50))  # 下限 20
        node.set("DisplayStyle", "Ball and Stick")
        node.set("StickRadius", "10")
        node.set("BallSize", str(ball_size))
        node.attrib.pop("PeriodicDisplayType", None)  # 清掉 ASE 写的

    # 晶格线样式
    for node in sg_nodes:
        node.set("DisplayStyle", "Dashed")
        node.set("Color", "51,51,255,0")
        node.set("LineThickness", "1")
        node.attrib.pop("PeriodicDisplayType", None)

    # SymmetrySystem 也清掉（ASE 写的 PeriodicDisplayType="Original"）
    for node in tree.iter():
        if _local(node.tag) == "symmetrysystem":
            node.attrib.pop("PeriodicDisplayType", None)
        # 清掉 ASE 写的 Color="0,0,0,0" 和 XYZ（Solid 模式需要，Dashed 不需要）
        if node.get("Color") == "0,0,0,0":
            node.set("Color", "51,51,255,0")


def _finalize_ms_xsd(tree, path):
    """把 XSD/XTD 写回简洁的 XML 头：<?xml version="1.0" ?> + <XSD Version="6.0">。

    不再写 encoding 声明、<!DOCTYPE XSD []> 和 WrittenBy 属性。
    """
    import io
    _apply_ms_display_style(tree)
    root = tree.getroot()
    if _local(root.tag).lower() in ("xsd", "xtd"):
        root.set("Version", "6.0")
        root.attrib.pop("WrittenBy", None)
    buf = io.BytesIO()
    tree.write(buf, encoding="utf-8", xml_declaration=False)
    body = buf.getvalue().decode("utf-8")
    with open(path, "w", encoding="utf-8", newline="\n") as handle:
        handle.write('<?xml version="1.0" ?>\n' + body + "\n")


# ---- Unified reading and conversion entry points ----


def _read_atoms(path):
    """统一入口：读 atoms（两遍尝试链）。

    先按扩展名显式传 format 覆盖 ASE 的 stem 路由；
    失败再让 ASE auto。都失败返回 None（上层决定报错文案）。
    """
    read_fmt = _resolve_format(str(path))
    attempts = []
    style = _lammps_data_style(path)
    if style is not None:
        attempts.append(lambda: read(str(path), format="lammps-data", atom_style=style))
    if read_fmt is not None:
        attempts.append(lambda: read(str(path), format=read_fmt))
    attempts.append(lambda: read(str(path)))
    for loader in attempts:
        try:
            return loader()
        except Exception:
            continue
    return None


def convert_structure(src_path, out_path, fixed_flags=None, *,
                      direct=None, vasp5=None, cartesian=None, selective=None,
                      precision=None, scale_precision=None,
                      lattice_precision=None, coord_precision=None,
                      atoms=None):
    """通用结构转换函数。

    精度参数：
      - precision          统一覆盖 scale/lattice/coord 的小数位数（5~18）
      - scale_precision    单独覆盖 scale 小数位数（1~18）
      - lattice_precision  晶格小数位数（5~18）
      - coord_precision    坐标小数位数（5~18）
      优先级：precision > 各自单独参数 > 源文件原样 > 16

    atoms 可选：已读入并就地编辑过的 ASE Atoms。给出时直接用它写出，不再
    从 src_path 重新读盘；src_path 仍用于推断格式与源精度/Selective 约定。
    """
    src = str(src_path); out = str(out_path)

    if atoms is None:
        atoms = _read_atoms(src)
    if atoms is None:
        return False, f"ASE 无法识别 {src!r} 的格式（_read_atoms 两遍尝试链均失败）", 0, 0

    src_is_vasp = _resolve_format(src) == "vasp"
    if fixed_flags is None:
        src_ext = os.path.splitext(src)[1].lower()
        if src_ext in (".xsd", ".xtd"):
            src_flags = _ms_fixed_flags(src, len(atoms))
        elif src_is_vasp:
            src_flags = _vasp_flags(src, len(atoms))
        else:
            # .traj/.xyz 等支持 ASE 约束的格式：从 Atoms 约束读取固定信息，
            # 使「能存固定原子的格式 → 另一个能存固定原子的格式」默认保留。
            src_flags = _ase_fixed_flags(atoms)
    else:
        src_flags = list(fixed_flags)
    fixed_count = sum(1 for f in (src_flags or []) if f and any(f.values()))
    drop_fixed = selective is False  # selective=false 去掉固定，对所有输出格式生效

    # 源为 VASP 且坐标块后有 MD 速度块时，原样保留这段数据：ASE 会把速度
    # 读进 Atoms 并在写回时插入额外 'Cartesian' 行、重排数值格式，这里
    # 从源文件取出原文，写出后原样附加（仅 VASP→VASP 场景）。
    vel_block = _read_vasp_velocity_block(src) if src_is_vasp else None
    if vel_block is not None and atoms is not None:
        # 另存为时如有原子增删，速度行与原原子一一对应关系已被破坏 → 不写速度块。
        try:
            src_natoms = (_vasp_coord_info(src) or {}).get("n_atoms")
        except Exception:
            src_natoms = None
        if src_natoms is not None and len(atoms) != src_natoms:
            vel_block = None

    fmt = _resolve_format(out)
    out_upper = os.path.basename(out).upper()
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
            keep_order = (_resolve_format(src) == "vasp") and _has_continuous_groups(symbols)
            new_indices = None
            _direct = direct if direct is not None else not bool(cartesian)
            _vasp5 = True if vasp5 is None else bool(vasp5)
            vasp_kw = {"direct": _direct, "vasp5": _vasp5}

            # --- 精度合并 ---
            # 先读源文件原样精度（用于 precision=None 且各自也 None 时 fallback）
            try:
                _src_info = _vasp_coord_info(src) or {}
            except Exception:
                _src_info = {}

            # 优先级：单独参数 > precision 统一 > 源文件原样 > 16
            # scale_precision（范围 1~18）
            _sp = _clamp(scale_precision, 1, 18)
            if _sp is None and precision is not None:
                _sp = _clamp(precision, 1, 18)  # precision 也覆盖 scale（但范围放宽到 1~18）
            if _sp is None:
                _sp = _clamp(_src_info.get("scale_precision"), 1, 18) or 16

            # lattice_precision（范围 5~18）
            _lp = None
            if lattice_precision is not None:
                _lp = _clamp(lattice_precision, 5, 18)
            if _lp is None and precision is not None:
                _lp = _clamp(precision, 5, 18)
            if _lp is None:
                _lp = _clamp(_src_info.get("lattice_precision"), 5, 18) or 16

            # coord_precision（范围 5~18）
            _cp = None
            if coord_precision is not None:
                _cp = _clamp(coord_precision, 5, 18)
            if _cp is None and precision is not None:
                _cp = _clamp(precision, 5, 18)
            if _cp is None:
                _cp = _clamp(_src_info.get("coord_precision"), 5, 18) or 16

            # 源为 VASP 时先移除 momenta：有速度块则由源原文附加回去；
            # 无速度块（如原子增删后）则彻底不写，避免 ASE 自行插入 'Cartesian' 块。
            atoms_write = _strip_velocities_for_write(atoms) if src_is_vasp else atoms
            if keep_order:
                sc = _symbol_count_in_order(symbols)
                write(out, atoms_write, format="vasp", symbol_count=sc, **vasp_kw)
            else:
                atoms_out, sc, new_indices = _vasp_atoms_by_number(atoms_write)
                write(out, atoms_out, format="vasp", symbol_count=sc, **vasp_kw)

            flags_to_write = None if src_flags is None else (
                src_flags if new_indices is None else [src_flags[i] for i in new_indices])
            has_any = bool(flags_to_write) and any(f and any(f.values()) for f in flags_to_write)
            want_sel = selective  # None=沿用源文件；True/False 为用户显式请求
            write_sel = has_any if want_sel is None else bool(want_sel)
            if write_sel:
                _write_vasp_selective(out,
                    flags_to_write if has_any else [None] * len(
                        atoms_out if new_indices is not None else atoms))

            # --- 还原格式 + 应用精度 ---
            # 源不是 VASP（CIF/XSD 等）时 _src_info 为空，_restore 取 info["scale"]
            # 会 KeyError；改用刚写出的 POSCAR 自身信息，精度仍按优先级覆盖。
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
                _cur_sel = flags_to_write if write_sel else None
                _cur_syms = [str(s) for s in symbols] if keep_order else \
                    [str(s) for s in atoms_out.get_chemical_symbols()]
                _cur_text = Path(out).read_text()
                Path(out).write_text(
                    _restore_vasp_coord_format(_cur_text, _rest_info, _cur_syms,
                                               _cur_sel, want_selective=want_sel))
            # 速度块原样附加在文件末尾（坐标块之后），不插入任何模式行。
            if vel_block:
                _append_vasp_velocity_block(out, vel_block)
        else:
            # 固定原子默认随格式传递：ASE 原生格式（traj/extxyz 等）靠约束，
            # XSD/XTD 靠 CompleteRestriction；selective=false 则全部清掉。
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
        return False, f"ASE 无法写出 {out!r}：{exc}", len(atoms), fixed_count

    return True, f"{src} → {out}", len(atoms), fixed_count


# ---- CLI key=value parsing ----


def _parse_kv_args(args):
    """把 ['key=val', ...] 解析成 dict。

    val 先识别 Python 风格布尔/空值（True/False/None，首字母大写也支持），
    再尝试 json.loads（true/false/null/数字/列表/对象），失败保留原始字符串。
    注意 json.loads 不认 'False' 这种大写写法，直接 bool('False') 会得到 True。
    """
    d = {}
    for a in args:
        if "=" in a:
            k, v = a.split("=", 1)
            low = v.strip().lower()
            if low in ("true", "false"):
                vv = (low == "true")
            elif low in ("none", "null"):
                vv = None
            else:
                try:
                    vv = json.loads(v)
                except Exception:
                    vv = v
            d[k.strip()] = vv
    return d


# ===== MD trajectory 读写（共享） =====

def traj_writer(path: str, atoms):
    """创建 Trajectory writer，供 MD 每帧调用。

    用法:
        writer = traj_writer("md.traj", atoms)
        dyn.attach(writer, interval=10)  # 每 10 帧写一次
        dyn.run(1000)
    """
    from ase.io import Trajectory
    return Trajectory(path, "w", atoms)


def traj_read(path: str):
    """读取 Trajectory 文件，返回 frames 列表。"""
    from ase.io import read
    return read(path, index=":")

"""kb: expand a cell by a x b x c and write the structure file.

Usage:
    mt.sh kb [POSCAR] [a [b [c]]] [OUT]
    kb [POSCAR] [a [b [c]]] [OUT]

Arguments (parsed left to right):
    POSCAR  input structure file (any ASE-readable format: POSCAR, CONTCAR, *.cif, *.xyz,
            etc.). Defaults to POSCAR in the current directory; if the first argument is a
            natural number, it is parsed as a repeat count and the default input is used.
            Unrecognized formats exit with an error.
    a b c   supercell repeats, natural numbers only (1, 2, 3...), at most 3; missing
            values default to 1: 2 -> 2x1x1; 2 3 -> 2x3x1; none -> 1x1x1.
    OUT     output filename, only used when extra arguments follow the three repeats.
            Default SPOSCAR. The extension selects the output format:
              *.vasp / *.poscar / POSCAR / CONTCAR / SPOSCAR
                -> VASP 5 format with direct coordinates. Preserves element ordering if
                   the input is VASP with contiguous element groups; otherwise groups by
                   increasing atomic number.
              *.cif -> CIF
              *.xyz / *.extxyz -> XYZ / Extended XYZ
              *.pdb -> PDB
              *.traj -> ASE trajectory
              other ASE-supported extensions -> ASE chooses the writer automatically
            Exits with an error if ASE does not support the extension.

Examples:
    mt.sh kb                         # POSCAR -> SPOSCAR (1x1x1)
    mt.sh kb 2                       # POSCAR -> SPOSCAR (2x1x1)
    mt.sh kb 2 2                     # POSCAR -> SPOSCAR (2x2x1)
    mt.sh kb 2 2 1                   # POSCAR -> SPOSCAR (2x2x1)
    mt.sh kb POSCAR 2 2 1 out.cif    # write CIF format
    mt.sh kb CONTCAR 3               # CONTCAR -> SPOSCAR (3x1x1)
    mt.sh kb CONTCAR 3 new.xyz       # write XYZ format
"""

import os
import re
import sys

from ase.build import make_supercell
from ase.io import write
from ase.io.vasp import write_vasp

# 辅助函数统一从 structure 导入 —— 避免两处维护 VASP 格式判断、排序策略
# 等相同逻辑。make_supercell 只保留扩胞和 CLI 解析。
from mcta._structure_convert import (
    _read_atoms,
    _resolve_format,
    _vasp_atoms_by_number,
    _has_continuous_groups,
    _symbol_count_in_order,
)

_DIGITS = re.compile(r"^\d+$")
_INTEGER = re.compile(r"^[+-]?\d+$")

SYNOPSIS = "Usage: mt.sh kb [POSCAR] [a [b [c]]] [OUT] (mt.sh kb -h for details)"


def _usage(stream=sys.stdout):
    print(__doc__.strip(), file=stream)


def _fail(message):
    print("ERROR: " + message, file=sys.stderr)
    print(SYNOPSIS, file=sys.stderr)
    return 1


def _natural(token):
    if _DIGITS.match(token):
        value = int(token)
        if value >= 1:
            return value
    return None


def main(argv=None):
    args = list(sys.argv[1:] if argv is None else argv)
    if args and args[0] in ("-h", "-H", "--help", "help"):
        _usage()
        return 0

    src, rest = "POSCAR", args
    if args and _natural(args[0]) is None:
        if _INTEGER.match(args[0]):
            return _fail("扩胞倍数必须是自然数（1、2、3…），收到 %r" % args[0])
        src, rest = args[0], args[1:]

    scale = []
    while rest and len(scale) < 3:
        value = _natural(rest[0])
        if value is None:
            break
        scale.append(value)
        rest = rest[1:]

    out = "SPOSCAR"
    if len(scale) == 3 and rest:
        out, rest = rest[0], rest[1:]

    if rest:
        return _fail("无法解析的参数 %r（倍数只认自然数、最多 3 个，"
                     "输出名只能放在 3 个倍数之后）" % rest[0])

    if not os.path.isfile(src):
        return _fail("找不到结构文件 %r（当前目录 %s）" % (src, os.getcwd()))

    scale += [1] * (3 - len(scale))
    a, b, c = scale

    # --- 输入：统一走 structure._read_atoms（内部含完整格式解析链）---
    try:
        atoms = _read_atoms(src)
    except Exception as exc:
        return _fail(f"ASE 无法识别 {src!r} 的格式：{exc}.")

    supercell = make_supercell(atoms, [[a, 0, 0], [0, b, 0], [0, 0, c]])

    # --- 输出 ---
    if _resolve_format(out) == "vasp":
        # VASP 输出排序策略：输入也是 VASP 且元素分组连续时保持原序；
        # 否则按原子序数从小到大分组（调用 structure._vasp_atoms_by_number）。
        symbols = supercell.get_chemical_symbols()
        keep_order = _resolve_format(src) == "vasp" and _has_continuous_groups(symbols)
        try:
            if keep_order:
                sc = _symbol_count_in_order(symbols)
                write_vasp(out, supercell, symbol_count=sc, direct=True, vasp5=True)
            else:
                atoms_out, sc, _ = _vasp_atoms_by_number(supercell)
                write_vasp(out, atoms_out, symbol_count=sc, direct=True, vasp5=True)
        except Exception as exc:
            return _fail(f"写出 VASP 格式 {out!r} 失败：{exc}")
    else:
        try:
            write(out, supercell)
        except Exception as exc:
            return _fail(
                f"ASE 无法写出 {out!r}（扩展名 {os.path.splitext(out)[1]!r} 不支持或依赖缺失）：{exc}"
            )

    print("%s: %s -> %d atoms (%d×%d×%d)" % (out, src, len(supercell), a, b, c))
    return 0


if __name__ == "__main__":
    sys.exit(main())

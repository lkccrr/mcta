"""mt.plot dos：单独绘制态密度（DOS / PDOS），默认 Energy 为横轴。

与 ``mt.plot band -d`` 的分工：
- ``mt.plot dos``        独立成图，横轴 Energy、纵轴 DOS（``-n`` 可换回纵轴 Energy）
- ``mt.plot band -d`` 把 DOS 画在能带图右侧，与能带共用纵轴 Energy

数据来源与 mt.plot band 相同：VASP 的 DOSCAR（LORBIT = 11），
或 vaspkit 的 PDOS*.dat / TDOS*.dat。

用法：
    mt.plot dos                       当前目录的 DOSCAR 或 PDOS*.dat
    mt.plot dos -i calc -p d          只画 d 轨道投影
    mt.plot dos -i calc -o DOS.png    指定输出文件
    mt.plot dos -n                    交换坐标轴（Energy 为纵轴，与 mt.plot band -d 的面板一致）
"""
import argparse

class _ShortHelpFormatter(argparse.RawDescriptionHelpFormatter):
    """Help formatter that keeps option text and description on one line."""
    def __init__(self, prog):
        super().__init__(prog, max_help_position=30)

import ast
import glob
import os
import sys

import matplotlib.pyplot as plt

from mcta import version_string
from mcta import (font_family, mathtext_fontset, resol,
                        xtick_direction, ytick_direction)
from mcta.plot import plots, readdata
from mcta.plot._cli import (cla_fig, _clean_dos_labels,
                               _dat_dos_files, _is_vasp_dir)

plt.rcParams['xtick.direction'] = xtick_direction()
plt.rcParams['ytick.direction'] = ytick_direction()
plt.rcParams['ytick.minor.visible'] = True
plt.rcParams['font.family'] = font_family()
plt.rcParams["mathtext.fontset"] = mathtext_fontset()

DEFAULT_ENERGY = [-5.0, 5.0]


def _resolve(paths):
    """把 -i 的取值解析成 ``(mode, target)``：``("vasp", dir)`` 或 ``("dat", [files])``。

    目录：有 DOSCAR 走 VASP，否则找 PDOS*.dat / TDOS*.dat；文件：按 .dat 处理。
    出错时返回 ``(None, None)`` 并打印提示。
    """
    dirs, files, missing = [], [], []
    for value in paths:
        if os.path.isdir(value):
            dirs.append(value)
            continue
        hits = [h for h in sorted(glob.glob(value)) if os.path.isfile(h)]
        if hits:
            files += hits
        else:
            missing.append(value)
    if missing:
        _error("ERROR: 找不到输入：%s" % ", ".join(missing))
        return None, None
    if dirs and files:
        _error("ERROR: 目录与 .dat 文件不能混在一起，请只给一种。")
        return None, None
    if dirs:
        if len(dirs) > 1:
            _error("ERROR: mt.plot dos 一次只画一个体系；对比请分别画图。")
            return None, None
        directory = dirs[0]
        if os.path.exists(os.path.join(directory, "DOSCAR")):
            return "vasp", directory
        dats = _dat_dos_files(directory)
        if dats:
            return "dat", dats
        if _is_vasp_dir(directory):
            _error("ERROR: %s 里没有 DOSCAR；计算时请设置 LORBIT = 11。" % directory)
        else:
            _error("ERROR: %s 里没有 DOSCAR、PDOS*.dat 或 TDOS*.dat。" % directory)
        return None, None
    if not files:
        _error("ERROR: 没有输入文件。")
        return None, None
    return "dat", sorted(files)


def _formula(workdir):
    """从 POSCAR/CONTCAR 拼化学式（如 Cu$_2$O），拿不到就返回空串。"""
    for name in ("POSCAR", "CONTCAR"):
        poscar = os.path.join(workdir, name)
        if not os.path.exists(poscar):
            continue
        symbol, factor = readdata.symbols(poscar)
        formula = ""
        for sym, num in zip(symbol, factor):
            formula += sym
            if num > 1:
                formula += "$_" + str(num) + "$"
        return formula
    return ""


def _expand(values, literal=False):
    """展开 ``x*3`` 形式的取值；literal=True 时把 ``(r,g,b)`` 之类转成元组。"""
    out = []
    for value in values:
        count = value.split('*')
        if len(count) == 2:
            item = count[0]
            if literal and '(' in item and ')' in item:
                out += [ast.literal_eval(item)] * int(count[1])
            else:
                out += [item] * int(count[1])
        else:
            out += [ast.literal_eval(value)] if literal and '(' in value and ')' in value else [value]
    return out



_ERROR = False


def _error(msg):
    """打印错误并标记本次运行失败，供 main 返回非零退出码。"""
    global _ERROR
    _ERROR = True
    if not str(msg).startswith("ERROR:"):
        msg = "ERROR: %s" % msg
    print(msg, file=sys.stderr)
def main(argv=None):
    global _ERROR
    _ERROR = False
    parser = argparse.ArgumentParser(
        description='Plot the density of states (DOS/PDOS) from VASP output or vaspkit results; '
                    'the energy is on the horizontal axis by default.',
        add_help=False,
        epilog='''
Example:
mt.plot dos                                           # DOSCAR or PDOS*.dat in current dir, Energy on x axis
mt.plot dos -i calc                                   # given directory: auto-detect DOSCAR / PDOS*.dat
mt.plot dos -i calc -p d -x 0 30                      # d orbital only, DOS range 0-30
mt.plot dos -i calc -o PDOS.png -z                    # shaded fill
mt.plot dos -i calc -n                                # swap axes, Energy on y (as in mt.plot band -d)
mt.plot dos -i PDOS*.dat                              # vaspkit .dat files directly
''',
        formatter_class=_ShortHelpFormatter)
    g_in = parser.add_argument_group("Input and output")
    g_fig = parser.add_argument_group("Figure and axes")
    g_style = parser.add_argument_group("Lines and labels")
    g_adv = parser.add_argument_group("Advanced")

    parser.add_argument('-h', '-H', "--help",       action="help",        help='show this help message and exit')
    parser.add_argument('-v', '-V', "--version",    action="version",     version=version_string())
    g_in.add_argument('-i', "--input",      type=str, nargs='*', default=None, metavar="", help="directory with DOSCAR or PDOS*.dat/TDOS*.dat, or .dat files; default: current directory")
    g_in.add_argument('-o', '--output',     type=str, help="plot figure filename, default: DOS.png", default="DOS.png")
    g_fig.add_argument('-S', '--figsize',       type=float, nargs=2, help='figure size: width, height', metavar=('X', 'Y'))
    g_fig.add_argument('-y', '--yrange',     type=float, nargs=2, help="energy (eV) range, default: [-5.0, 5.0]", metavar=('A', 'B'))
    g_fig.add_argument('-x', '--xrange', type=float, nargs=2, help="Density of states, electrons/eV range", metavar=('A', 'B'))
    g_style.add_argument('-p', '--pdos',    type=str, nargs='+', default=[], help='the partial DOS to plot, s p d, or symbol-s,p,d', metavar=("s", ""))
    g_style.add_argument('-e', '--elems',   type=str, nargs='+', default=[], help="PDOS labels", metavar=("M", ""))
    g_style.add_argument('-G', '--legend',     type=str, nargs='+', default=[], help="legend labels", metavar=("G", ""))
    g_style.add_argument('-a', '--legend-x', type=float, default=0.0, metavar="X", help="shift legend horizontally; 1.0 = 10%% of figure width, positive = right")
    g_style.add_argument('-A', '--legend-y', type=float, default=0.0, metavar="Y", help="shift legend vertically; 1.0 = 10%% of figure height, positive = up")
    g_style.add_argument('-C', "--color",      type=str, nargs='+', default=[], help="line color: b, blue; g, green; r, red; c, cyan; m, magenta; y, yellow; k, black; or a tuple like (0.1,0.2,0.3); a*3 repeats it 3 times", metavar=("c", ""))
    g_style.add_argument('-k', "--style",  type=str, nargs='+', default=[], help="linestyle: solid, dashed, dashdot, dotted or tuple; default: solid", metavar=("l", ""))
    g_style.add_argument('-w', "--width",  type=str, nargs='+', default=[], help="linewidth, default: 0.8", metavar=("w", ""))
    g_style.add_argument('-z', "--alpha",       type=float, nargs='?', help='fill a shaded region between PDOS and axis, default: 0.2', default=None, const=0.2, metavar="A")
    g_fig.add_argument('-n', '--swap-axes',   action='store_true', help="exchange the axes: energy vertical (mt.plot band -d style)")
    g_adv.add_argument('--no-mirror',        action='store_true', help='keep the spin-down DOS positive (default: spin-up > 0, spin-down < 0)')
    g_adv.add_argument('--no-shift',         action='store_true', help='keep raw energies (do not shift by E-fermi)')
    args = parser.parse_args(argv)

    mode, target = _resolve(list(args.input) if args.input else ["."])
    if mode is None:
        return 1 if _ERROR else 0

    if mode == "vasp":
        from mcta.plot import vaspread
        vd = vaspread.VaspData(target, shift=not args.no_shift)
        darr, dele, s_elements = vd.dos()
        workdir = target
    else:
        darr, dele, s_elements = readdata.dos(target)
        workdir = os.path.dirname(os.path.abspath(target[0]))

    index_f, labels_elements = readdata.select(s_elements, args.pdos)
    if not index_f:
        _error("ERROR: 没有匹配的 DOS 列，可用 -p s,p,d 或 -p Mo-d。")
        return 1 if _ERROR else 0

    elements = args.elems or _clean_dos_labels(labels_elements)
    legend = args.legend or [_formula(workdir) or os.path.basename(os.path.abspath(workdir)) or "."]

    location = []

    fig_p = cla_fig(output=args.output, size=args.figsize,
                    # vertical 始终表示能量范围；exchange=True 时能量在横轴
                    vertical=args.yrange or list(DEFAULT_ENERGY),
                    horizontal=args.xrange,
                    color=_expand(args.color), linestyle=_expand(args.style),
                    linewidth=[float(i) for i in _expand(args.width)],
                    location=location, dpi=resol(), fill=args.alpha,
                    legend_dx=args.legend_x, legend_dy=args.legend_y,
                    mirror=not args.no_mirror,
                    # mt.plot dos 默认能量为横轴：pdosfiles 里 exchange=True 就是这个朝向
                    exchange=not args.swap_axes)

    plots.pdosfiles(darr, dele, index_f, elements, legend, fig_p)
    print("已保存：" + fig_p.output)
    return 1 if _ERROR else 0

import argparse, os, sys

class _ShortHelpFormatter(argparse.RawDescriptionHelpFormatter):
    """Help formatter that keeps option text and description on one line."""
    def __init__(self, prog):
        super().__init__(prog, max_help_position=30)

import numpy as np
from mcta import version_string

try:
    import numba                       # numba 是可选依赖（pip install mcta[mc]）
except ImportError:
    numba = None

from mcta.mc import parallel


def main():
    parser = argparse.ArgumentParser(description='mt.mc: Monte Carlo simulation of the phase transition in 2D/3D magnetic materials',
                                     add_help=False,
                                     epilog='''
configurations:       init:                                 parameters:
square                fm, afm1, afm2, afm3                  Ja, Jb, Jc
triangular            fm, afm1, afm2, afm3                  Ja, Jb, Jc
bilayer-aa            fm, afm1, afm2, afm3                  J0, J1, Ja
bilayer-ab            fm, afm1, afm2, afm3, afm4, afm5      J0, J1, Ja, Jb, J1_
bilayer-ab-u-3        fm, afm1, afm2, afm3                  J0, J1, Ja
simple-cubic          fm, afm1, afm2                        Ja, Jb, Jc
xy-square             fm, afm1, afm2, afm3, random          J (XY square, with BKT criterion)
xy-triangular         fm, afm1, afm2, afm3, random          J (XY triangular)
xy-honeycomb          fm, afm1, afm2, afm3, random          J (XY honeycomb)
xy-kagome             fm, afm1, afm2, afm3, random          J (XY kagome)
xy-diced              fm, afm1, afm2, afm3, random          J (XY diced)

default values:
x, y, z = 32, 32, 32
iterations for equilibrium, works = 1000, 1000
exchange coupling (meV) = 1.0
single-ion anisotropy (meV) = 0.1
temperatures = 35

Example:
mt.mc -x 100 -y 100 -e 2000 -w 5000 -n 8 -t 35
mt.mc -x 128 -y 128 -t 0 40 2 --chains 6 --seed 42
mt.mc -x 64 -y 64 -t 20 40 2 --swap-sweeps 20 --seed 42
mt.mc -x 64 -y 64 -t 20 40 2 --no-plot                    # run only, no plots
mt.mc -S POSCAR -A Fe -D 2.7 3.2 -x 2 -y 2 -z 2            # build supercell + neighbor graph from POSCAR
mt.mc -S POSCAR -A Fe -D 3.0 3.6 -M "Fe 4.0" -I afm            # moments + z-AFM initial state
mt.mc -S POSCAR -A Fe -D 2.7 -I 1,-1,-1,1                # +/-1 initial state in unit-cell order
mt.mc -S POSCAR -A Fe -D 3.0 -i random                     # -i works in structure mode when no structure-mode spin option is given
mt.mc -c xy-square -x 64 -y 64 -p 1 -t 5 20 0.5 --seed 42      # XY square: sweep T and vortices for BKT
mt.mc -c xy-triangular -x 64 -y 64 -p 1 -t 5 30 0.5 --seed 42  # same for triangular / honeycomb / kagome / diced
mt.mc --replot-log xy-square_XY_32_32.log -T 10           # replot log + 10 K vortex arrow map

''',
    formatter_class=_ShortHelpFormatter)
    g_lat = parser.add_argument_group("Lattice")
    g_str = parser.add_argument_group("Structure mode (-S/--structure)")
    g_sim = parser.add_argument_group("Simulation parameters")
    g_out = parser.add_argument_group("Output and plotting")

    parser.add_argument('-h', '-H', "--help",    action="help",        help='show this help message and exit')
    parser.add_argument('-v', '-V', "--version", action="version",     version=version_string())
    g_lat.add_argument('-x', '--size-x',  type=int, metavar="X", default=32, help="lattice size along x / supercell repeat in structure mode (default 32)")
    g_lat.add_argument('-y', '--size-y',  type=int, metavar="Y", default=32, help="lattice size along y / supercell repeat in structure mode (default 32)")
    g_lat.add_argument('-z', '--size-z',  type=int, metavar="Z", default=32, help="lattice size along z / supercell repeat in structure mode (default 32; ignored for 2D)")
    g_lat.add_argument('-c', '--lattice', metavar='GEOM', default=None, type=str.lower,
                       choices=['square', 'triangular', 'bilayer-aa', 'bilayer-ab', 'bilayer-ab-u-3', 'simple-cubic', 'xy-square', 'xy-triangular', 'xy-honeycomb', 'xy-kagome', 'xy-diced'],
                       help="lattice geometry for built-in mode (default square); ignored in structure mode (-S/--structure)")
    g_str.add_argument('-S', '--structure', metavar='FILE', type=str, default=None,
                       help="structure file (POSCAR/CIF, any ASE-readable format); enables structure mode and builds the neighbor graph")
    g_str.add_argument('-A', '--mag-elem', type=str, nargs='+', default=None,
                       help="structure mode: magnetic elements, space- or comma-separated (e.g. Fe Co or Fe,Co); default: auto-detect d/f-block", metavar=("M", ""))
    g_str.add_argument('-D', '--cutoff', type=float, nargs='+', default=[3.0],
                       help="structure mode: cutoff distance (Angstrom) per channel, e.g. 3.0 3.6 4.2", metavar=("D", ""))
    g_str.add_argument('-M', '--moments', type=str, nargs='+', default=None, metavar=('M', ''),
                       help="structure mode: nominal atomic spin moment, default 2 (S=+/-1); may be set per element; takes priority over -i/--initial")
    g_str.add_argument('-I', '--ini-spins', type=str, nargs='+', default=None, metavar=('S', ''),
                       help="structure mode: initial spins fm / afm (layered along z) / random, or a +/-1 list; takes priority over -i/--initial")
    g_sim.add_argument('-e', '--equil', metavar='N',        type=int,   default=1000,   help="equilibration sweeps (default 1000)")
    g_sim.add_argument('-w', '--sweeps',        type=int,   default=1000,   help="production sweeps (default 1000)")
    g_sim.add_argument('-a', '--aniso',        type=float, default=None,   nargs='*', metavar=("A", ""), help="single-ion anisotropy in meV (default 0.1)")
    g_sim.add_argument('-p', '--exch',        type=float, default=[1.0],  nargs='+', help="exchange coupling per channel; z direction for vector spins with -J/-K", metavar=("J", ""))
    g_sim.add_argument('-J', '--exch-x',        type=float, default=[],     nargs='+', help="x-direction exchange for vector spins; defaults to -p", metavar=("J", ""))
    g_sim.add_argument('-K', '--exch-y',        type=float, default=[],     nargs='+', help="y-direction exchange for vector spins; defaults to -p", metavar=("J", ""))
    g_sim.add_argument('-t', '--temps',        type=float, default=[35],   nargs='+', metavar=("T", ""), help="temperature points in K (single value, start stop step, or explicit list; default 35)")
    g_sim.add_argument('-i', '--initial', metavar='STATE', default=None, type=str.lower,
                       choices=['fm', 'afm1', 'afm2','afm3', 'afm4', 'afm5', 'random'],
                       help="initial spin configuration (default fm); in structure mode used unless -M/--moments or -I/--ini-spins is given")
    g_sim.add_argument('-n', '--threads', metavar='N',        type=int,   default=0   ,   help="number of numba threads; 0 = auto (~3/5 of physical cores, capped at total physical cores)")
    g_sim.add_argument('--chains', metavar='N',        type=int,   default=0   ,   help="number of parallel independent chains (0 = same as threads); equals temperature count in replica exchange")
    g_sim.add_argument('--seed',        type=int,   default=None,   help="random seed for reproducible results")
    g_sim.add_argument('--swap-sweeps', metavar='N',        type=int,   default=0   ,   help="sweeps between replica exchanges (0 = off; chains equal temperature points)")
    g_out.add_argument('--no-plot',        action='store_true',        help="run simulation and write log without plotting (plots are generated by default)")
    g_out.add_argument('--legend-label', metavar='LABEL',        type=str,   default='',     help='legend label')
    g_out.add_argument('--replot-log', metavar='FILE',        type=str,                   help="plot from an existing log file")
    g_out.add_argument('-T', '--vortex-temp', metavar='T',        type=float, default=None,   help="temperature (K) for the XY vortex arrow plot; default: highest temperature")
    g_out.add_argument('--image-format', metavar='FMT',        default="png", type=str.lower, help="output image format (png/pdf/svg/jpg/tif); falls back to png with a warning if unsupported")
    args = parser.parse_args()

    if args.equil < 0:
        parser.error("-e/--equil must be >= 0")
    if args.sweeps <= 0:
        parser.error("-w/--sweeps must be > 0")
    if args.threads < 0:
        parser.error("-n/--threads must be >= 0")
    if args.chains < 0:
        parser.error("--chains must be >= 0")
    if args.swap_sweeps < 0:
        parser.error("--swap-sweeps must be >= 0")
    if args.seed is not None and args.seed < 0:
        parser.error("--seed must be >= 0")
    if args.aniso is not None and len(args.aniso) > 2:
        parser.error("-a/--aniso accepts at most two values")
    for option, values in (("-a/--aniso", args.aniso),
                           ("-p/--exch", args.exch),
                           ("-J/--exch-x", args.exch_x),
                           ("-K/--exch-y", args.exch_y),
                           ("-D/--cutoff", args.cutoff)):
        if values is not None and not np.all(np.isfinite(values)):
            parser.error(f"{option} requires finite numeric values")

    structure_mode = args.structure is not None
    if structure_mode and args.lattice is not None:
        print("WARNING: -c/--lattice is ignored in structure mode (-S/--structure)", file=sys.stderr)
    if not structure_mode and any(v is not None for v in
                                  (args.mag_elem, args.moments, args.ini_spins)):
        print("WARNING: -A/--mag-elem, -M/--moments and -I/--ini-spins require "
              "-S/--structure; ignored", file=sys.stderr)

    # structure mode 下 -c 无用，不能触发 XY 分支
    is_xy = (not structure_mode) and bool(args.lattice) and args.lattice.startswith('xy-')
    if is_xy:
        if args.aniso is not None or args.exch_x or args.exch_y:
            parser.error("XY models ignore -a/-J/-K: spins are planar and exchange is isotropic")
        if (args.initial or 'fm') not in ('fm', 'afm1', 'afm2', 'afm3', 'random'):
            parser.error("XY models only support fm/afm1/afm2/afm3/random initial states")

    if numba is None:
        print('ERROR: mt.mc requires numba (optional dependency); install with:'
              'pip install mcta[mc]')
        return 1

    seed = args.seed
    swap = args.swap_sweeps

    try:
        arrays_temperatures = temperatures(args.temps)
    except ValueError as exc:
        parser.error(str(exc))

    mode = "tempering" if swap > 0 else "chains"
    NP, chains = parallel.thread_plan(mode, args.chains, args.threads,
                                        n_temps=len(arrays_temperatures))
    if swap > 0:
        chains = len(arrays_temperatures)
    numba.set_num_threads(NP)

    # 内置构型和结构模式的 -x/-y/-z 默认值均为 32
    X = check(args.size_x)
    Y = check(args.size_y)
    Z = check(args.size_z)
    config = args.lattice or 'square'
    init = args.initial or 'fm'

    nequilibrium = args.equil
    nworks       = args.sweeps
    J  = args.exch
    JX = args.exch_x
    JY = args.exch_y
    format = args.image_format
    legend = args.legend_label
    is_heisenberg = args.aniso is not None or JX or JY

    if args.replot_log:
        if not os.path.isfile(args.replot_log):
            print(f"ERROR: log file does not exist or is not a regular file: {args.replot_log}")
            return 1
        from mcta.mc import plots
        plots.main(args.replot_log, format, legend, args.vortex_temp)
    else:
        # === 构建 lattice ===
        if structure_mode:
            from mcta.mc.geometry import from_structure as fs
            if not os.path.exists(args.structure):
                print(f"ERROR: structure file does not exist: {args.structure}")
                return 1
            # 结构模式自旋初态：-I/--ini-spins 优先于 -i/--initial；
            # 只要给了 -M/--moments 或 -I/--ini-spins，-i 即被忽略。
            structure_spin_opt = (args.moments is not None or args.ini_spins is not None)
            if structure_spin_opt and args.initial is not None:
                print("WARNING: -i/--initial is ignored when -M/--moments/-I/--ini-spins "
                      "is given in structure mode", file=sys.stderr)
            if args.ini_spins is not None:
                ini_tokens = args.ini_spins
            elif structure_spin_opt:
                ini_tokens = ["fm"]
            elif args.initial is not None:
                # 结构模式只支持 fm / afm（沿 z 逐层交替）/ random；afm1..afm5 映射为 afm
                ini_tokens = [args.initial if args.initial in ("fm", "random") else "afm"]
            else:
                ini_tokens = ["fm"]
            ini_str = ",".join(ini_tokens).strip()
            toks = ini_str.replace(",", " ").split()
            if len(toks) == 1 and toks[0].lower() in ("fm", "afm", "random"):
                init_key = toks[0].lower()
                ini_str = None
            else:
                init_key = "list"
            mag_elements = ({e.strip() for e in ",".join(args.mag_elem).split(",")
                             if e.strip()} if args.mag_elem else None)
            cutoffs = args.cutoff
            # 结构模式：-x/-y/-z 用作超胞扩展倍数；二维结构忽略 z
            supercell = (max(1, args.size_x), max(1, args.size_y),
                         max(1, args.size_z))
            try:
                lattice = fs.build(args.structure,
                                    mag_elements=mag_elements,
                                    cutoffs=cutoffs,
                                    supercell=supercell,
                                    mom=" ".join(args.moments) if args.moments is not None else "2",
                                    ini=ini_str if init_key == "list" else None,
                                    fallback_key=init_key)
            except (ValueError, ImportError) as e:
                print(f"ERROR: {e}")
                return 1
            init = init_key
            stem = os.path.splitext(os.path.basename(args.structure))[0]
            # 日志里显示输入文件名；X/Y 是用户超胞倍数，不是内核的 X_s/Y_s。
            lattice.name = os.path.basename(args.structure)
            lattice.X, lattice.Y = supercell[0], supercell[1]
        else:
            from mcta.mc.geometry.registry import build
            lattice = build(config, X, Y, Z)
            stem = config

        if init == "random" and not is_xy:
            random_rng = np.random.default_rng(seed)
            signs = random_rng.choice(np.array([-1, 1], dtype=np.int8),
                                      size=lattice.ncell)
            lattice.init_states["random"] = signs.astype(np.int8)
            lattice.groups["random"] = [np.arange(lattice.ncell)]

        model = 'XY' if is_xy else ('Heisenberg' if is_heisenberg else 'Ising')
        dims = "_".join(str(d) for d in lattice.dimensions)
        file = '{}_{}_{}.log'.format(stem, model, dims)

        # === 运行模拟 ===
        # -c xy-* 走 XY 平面转子内核；否则给了 -a/-J/-K 用 Heisenberg，其余 Ising
        if is_xy:
            from mcta.mc import xy_engine as xy
            xy.run_xy(lattice, file, init, J, arrays_temperatures,
                      nequilibrium, nworks, chains, seed, swap)
        elif is_heisenberg:
            A = args.aniso if args.aniso else [0.1]
            from mcta.mc import engine
            engine.run_vector(lattice, file, init, J, A, arrays_temperatures,
                              nequilibrium, nworks, chains, seed, swap,
                              JX=JX, JY=JY)
        else:
            from mcta.mc import engine
            engine.run(lattice, file, init, J, arrays_temperatures,
                       nequilibrium, nworks, chains, seed, swap)

        if not args.no_plot and os.path.exists(file):
            from mcta.mc import plots
            plots.main(file, format, legend, args.vortex_temp)


def check(num):
    if num < 10:
        num = 10
    if num % 2 != 0:
        num += 1
    if num % 4 != 0:
        num += 2
    return num


def temperatures(arr_temperatures):
    """把 -t 的参数解析成温度数组。"""
    if not arr_temperatures:
        return np.array([], dtype=float)
    if not np.all(np.isfinite(arr_temperatures)):
        raise ValueError("-t/--temps temperatures and steps must be finite numbers")
    if any(t < 0 for t in arr_temperatures):
        raise ValueError("-t/--temps temperatures and steps must be non-negative")

    i = len(arr_temperatures)
    if i == 1:
        return np.arange(arr_temperatures[0] + 1)
    if i == 2:
        if arr_temperatures[1] < arr_temperatures[0]:
            raise ValueError("-t/--temps two-value range requires end >= start")
        return np.arange(arr_temperatures[0], arr_temperatures[1] + 1)

    def _segment(t0, t1, step):
        if t1 < t0:
            raise ValueError("-t/--temps each range requires end >= start")
        if step <= 0:
            raise ValueError("-t/--temps range step must be > 0")
        if step >= t1 - t0:
            # 步长太大，np.arange 只会给出起点；直接返回两个端点。
            # 注意第三个元素绝不能是 step：step 是步长，不是温度。
            return np.array([t0, t1], dtype=float)
        pts = np.arange(t0, t1 + 1e-9, step)
        if pts.size == 0 or pts[-1] < t1 - 1e-9:
            pts = np.append(pts, t1)
        return pts

    k, l = divmod(i, 3)
    segments = []
    for j in range(k):
        base = j * 3
        segments.append(_segment(arr_temperatures[base],
                                 arr_temperatures[base + 1],
                                 arr_temperatures[base + 2]))
    if l == 2:
        base = k * 3
        if arr_temperatures[base + 1] < arr_temperatures[base]:
            raise ValueError("-t/--temps two-value range requires end >= start")
        segments.append(np.arange(arr_temperatures[base],
                                  arr_temperatures[base + 1] + 1))
    elif l == 1:
        segments.append(np.array([arr_temperatures[k * 3]], dtype=float))
    out = np.concatenate(segments)
    return np.unique(out) if out.size > 1 else out

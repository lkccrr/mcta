"""表面切面与吸附结构构建模块（供 mt.sqs --adsorb 及 mt.seek 引用）。

职责：
  1. 从块体结构按 Miller 指数切出表面 slab（pymatgen SlabGenerator）；
  2. 自动识别高对称吸附位点（top / bridge / fcc / hcp / hollow）；
  3. 内置常见小分子吸附质库，把成键原子放在原点、其余原子朝 +z，
     也可从外部 XYZ/CIF 文件读取自定义吸附质；
  4. 将吸附质按位点、高度放到 slab 上，为底部若干层写 VASP
     selective_dynamics 固定约束，返回 pymatgen Structure。

输入输出统一用 pymatgen Structure / Molecule，同时接受 ASE Atoms 与结构文件路径；
不依赖网络或 uMLIP 后端，只用到 pymatgen / ASE（均为 mcta[seek] 依赖）。
"""
from __future__ import annotations

import itertools
import math
from pathlib import Path

import numpy as np
from ase import Atoms
from ase.build import molecule as ase_molecule
from pymatgen.analysis.adsorption import AdsorbateSiteFinder
from pymatgen.core import Lattice, Molecule, Structure
from pymatgen.core.surface import SlabGenerator
from pymatgen.io.ase import AseAtomsAdaptor
from mcta.seek._cli import read_atoms, read_structure

DEFAULT_MILLER = (1, 1, 1)
DEFAULT_LAYERS = 4
DEFAULT_VACUUM = 14.0
DEFAULT_HEIGHT = 2.0
DEFAULT_FIX_LAYERS = 2
DEFAULT_SITE_DISTANCE = 2.0
DEFAULT_FIND_HEIGHT = 0.9

# 吸附质名称 → (ASE molecule 名, 成键原子索引, 参考方向原子索引)
# 方向向量由「参考原子坐标的均值 - 成键原子坐标」给出，旋转到 +z。
# None 表示平放分子（如 H2/O2/N2，分子中心在原点、沿 x 轴）。
_MOLECULE_SPECS = {
    "H": ("H", 0, None),
    "O": ("O", 0, None),
    "N": ("N", 0, None),
    "C": ("C", 0, None),
    "S": ("S", 0, None),
    "OH": ("OH", 0, (1,)),
    "CO": ("CO", 0, (1,)),         # C-down
    "NO": ("NO", 0, (1,)),         # N-down
    "H2O": ("H2O", 0, (1, 2)),     # O-down
    "NH3": ("NH3", 0, (1, 2, 3)),  # N-down
    "CH3": ("CH3", 0, (1, 2, 3)),  # C-down
    "CO2": ("CO2", 1, (0, 2)),     # C-down, O-up
    "H2": ("H2", None, None),      # 平放
    "O2": ("O2", None, None),
    "N2": ("N2", None, None),
}

ADSORBATES = tuple(_MOLECULE_SPECS)
ALL_SITES = ("top", "bridge", "fcc", "hcp", "hollow")
SITE_ALIASES = {"ontop": "top", "atop": "top", "t": "top",
                "b": "bridge", "fcc_hollow": "fcc", "hcp_hollow": "hcp",
                "h": "hollow", "4fold": "hollow", "4-fold": "hollow"}


# ---------------------------------------------------------------- 基础转换
def load_structure(obj) -> Structure:
    """把文件路径 / pymatgen Structure / ASE Atoms 统一转为 pymatgen Structure。"""
    if isinstance(obj, Structure):
        return obj.copy()
    if isinstance(obj, Atoms):
        return AseAtomsAdaptor.get_structure(obj)
    path = Path(obj).expanduser()
    if not path.is_file():
        raise FileNotFoundError(f"找不到结构文件：{path}")
    return read_structure(path)


def parse_int_tuple(spec, length: int = 3, name: str = "Miller 指数") -> tuple:
    """解析逗号/x 分隔的整数元组，如 '1,1,1'、'1x1x1'、'2'。"""
    if isinstance(spec, (tuple, list)):
        vals = [int(x) for x in spec]
    else:
        text = str(spec).strip().replace("x", ",").replace("X", ",")
        vals = [int(x) for x in text.replace(" ", "").split(",") if x]
    if len(vals) == 1:
        vals = vals * length
    if len(vals) != length:
        raise ValueError(f"{name} 需要 {length} 个整数，收到 {spec!r}")
    return tuple(vals)


def layer_groups(slab: Structure, tol: float = 0.35) -> list[list[int]]:
    """按 z 坐标自底向上分组，返回各原子层的原子索引列表。"""
    order = sorted(range(len(slab)), key=lambda i: float(slab.cart_coords[i][2]))
    groups = [[order[0]]]
    for i in order[1:]:
        if float(slab.cart_coords[i][2] - slab.cart_coords[groups[-1][-1]][2]) <= tol:
            groups[-1].append(i)
        else:
            groups.append([i])
    return groups


def layer_zs(slab: Structure, tol: float = 0.35) -> list[float]:
    """按 z 坐标自底向上分组，返回各原子层的平均 z（Å）。"""
    coords = np.array(slab.cart_coords, dtype=float)
    return [float(np.mean(coords[g, 2])) for g in layer_groups(slab, tol=tol)]


def _min_image_xy(slab: Structure, p, q) -> float:
    """表面二维晶格下的最小镜像距离（Å），支持非正交晶胞。"""
    lat = slab.lattice.matrix[:2, :2]
    fp = np.asarray(p, dtype=float) @ np.linalg.inv(lat)
    fq = np.asarray(q, dtype=float) @ np.linalg.inv(lat)
    dfrac = fp - fq
    dfrac -= np.round(dfrac)
    return float(np.linalg.norm(dfrac @ lat))


# ---------------------------------------------------------------- 切面
def make_slab(structure, miller=DEFAULT_MILLER, layers: int = DEFAULT_LAYERS,
              vacuum: float = DEFAULT_VACUUM, shift: float = 0.0,
              primitive: bool = False, lll_reduce: bool = False,
              in_unit_planes: bool = True) -> Structure:
    """按 Miller 指数切出表面 slab（表面法向沿 +z，带真空层）。

    layers: in_unit_planes=True 时是原子层数；False 时是厚度（Å）。
    primitive=False 保留原超胞对称性，避免 SQS 无序合金被还原成小原胞。
    """
    st = load_structure(structure)
    if not all(st.lattice.pbc):
        raise ValueError("切面需要三维周期性块体结构")
    miller = parse_int_tuple(miller, 3, "miller")
    if layers <= 0:
        raise ValueError("--layers 必须为正整数")
    if vacuum <= 0:
        raise ValueError("--vacuum 必须为正数")
    # 先切出足够厚的 slab，再按实际原子层精确裁剪到 layers 层，
    # 使 --layers 对不同晶系 / 晶面都表示「原子层数」，而非传统晶面层数。
    gen = SlabGenerator(st, miller,
                        min_slab_size=float(max(20.0, layers * 3.0)),
                        min_vacuum_size=float(max(vacuum, 14.0)),
                        in_unit_planes=False,
                        center_slab=True, primitive=primitive,
                        lll_reduce=lll_reduce, reorient_lattice=True)
    slab = gen.get_slab(shift=shift)
    # 正交化 c 轴：让 a/b 落在表面平面内、c 沿表面法向（+z），
    # 否则 SlabGenerator 可能给出 a/b 带 z 分量的斜晶胞，真空方向不与表面垂直。
    slab = slab.get_orthogonal_c_slab()
    if in_unit_planes:
        groups = layer_groups(slab)
        # 切片可能把最上层切出半个残缺层（如 fcc(111) 顶层只剩 1 个原子），
        # 先剥掉残缺层，再取下面完整的 layers 层。
        counts = [len(g) for g in groups]
        full = max(set(counts), key=counts.count)
        while len(groups) > layers and len(groups[-1]) < full:
            groups.pop()
        groups = groups[-layers:]
        keep = sorted(i for g in groups for i in g)
        slab = Structure.from_sites([slab[i] for i in keep])
        cart = np.array(slab.cart_coords, dtype=float)
        z_bot, z_top = float(cart[:, 2].min()), float(cart[:, 2].max())
        cart[:, 2] -= z_bot
        mat = np.array(slab.lattice.matrix, dtype=float)
        mat[2] = [0.0, 0.0, (z_top - z_bot) + float(vacuum)]
        props = {}
        for site in slab:
            for k, v in site.properties.items():
                props.setdefault(k, []).append(v)
        slab = Structure(Lattice(mat), list(slab.species), cart,
                         coords_are_cartesian=True, site_properties=props)
    # 保证表面法向为 +z，真空在吸附物一侧
    mat = np.array(slab.lattice.matrix, dtype=float)
    if abs(mat[2, 0]) > 1e-8 or abs(mat[2, 1]) > 1e-8:
        cart = np.array(slab.cart_coords, dtype=float)
        cart[:, 2] -= float(cart[:, 2].min())
        mat[2] = [0.0, 0.0, mat[2, 2]]
        props = {}
        for site in slab:
            for k, v in site.properties.items():
                props.setdefault(k, []).append(v)
        slab = Structure(Lattice(mat), list(slab.species), cart,
                         coords_are_cartesian=True, site_properties=props)
    return slab


# ---------------------------------------------------------------- 位点识别
def _classify_hollow(slab: Structure, xyz, top_xy, second_xy, nn: float) -> str:
    """把三角形 hollow 区分成 fcc / hcp；四重 hollow 保留 hollow。"""
    xy = np.asarray(xyz, dtype=float)[:2]
    n_top = sum(1 for p in top_xy if _min_image_xy(slab, p, xy) < nn * 1.15)
    if n_top >= 4:
        return "hollow"
    d2 = min((_min_image_xy(slab, p, xy) for p in second_xy), default=999.0)
    tol = max(0.35, 0.12 * nn)  # scale with surface nearest-neighbour spacing
    return "hcp" if d2 < tol else "fcc"


def _square_hollows(slab: Structure, top_xy: list, nn: float) -> list[np.ndarray]:
    """补充识别四方表面的四重 hollow（pymatgen 对 (100) 面常漏掉或误判）。"""
    lat2 = slab.lattice.matrix[:2, :2]
    inv2 = np.linalg.inv(lat2)
    shifts = np.array([i * lat2[0] + j * lat2[1]
                       for i in (-1, 0, 1) for j in (-1, 0, 1)])
    top_arr = np.asarray(top_xy, dtype=float)
    top_ext = np.concatenate([top_arr + s for s in shifts], axis=0)
    found: list[np.ndarray] = []
    for p in top_arr:
        dists = sorted(((_min_image_xy(slab, p, q), q) for q in top_ext
                        if _min_image_xy(slab, p, q) > 0.1),
                       key=lambda t: t[0])
        near = [q for d, q in dists[:6] if abs(d - nn) < 0.25]
        for v1, v2 in itertools.combinations([q - p for q in near], 2):
            if abs(np.linalg.norm(v1) - nn) > 0.25 or abs(np.linalg.norm(v2) - nn) > 0.25:
                continue
            if abs(float(np.dot(v1, v2))) > 0.25 * nn * nn:
                continue  # 近 90° 的方格
            c = p + (v1 + v2) / 2.0
            frac = c @ inv2
            frac -= np.floor(frac)
            c = frac @ lat2
            d4 = sorted(_min_image_xy(slab, c, q) for q in top_ext)
            if abs(d4[3] - nn / math.sqrt(2)) > 0.35 or abs(d4[3] - d4[0]) > 0.25:
                continue
            if not any(_min_image_xy(slab, c, prev) < 0.15 for prev in found):
                found.append(c)
    return [np.array([c[0], c[1], 0.0]) for c in found]


def find_sites(slab: Structure, positions=("top", "bridge", "hollow"),
               distance: float = DEFAULT_SITE_DISTANCE,
               find_height: float = DEFAULT_FIND_HEIGHT,
               symm_reduce: float = 0.01, near_reduce: float = 0.01,
               site_filter=None) -> dict[str, list[np.ndarray]]:
    """识别表面吸附位点，返回 {kind: [cartesian xyz, ...]}。

    pymatgen AdsorbateSiteFinder 的 ontop/bridge/hollow 会按需拆成
    fcc / hcp / hollow（基于第二层原子的相对位置）。
    """
    finder = AdsorbateSiteFinder(slab, selective_dynamics=False,
                                 height=find_height)
    pm_pos = tuple("ontop" if p == "top" else p for p in positions)
    raw = finder.find_adsorption_sites(
        distance=distance, symm_reduce=symm_reduce,
        near_reduce=near_reduce, positions=pm_pos,
        no_obtuse_hollow=False,
    )
    zs = layer_zs(slab)
    z_top = zs[-1]
    z_second = zs[-2] if len(zs) > 1 else z_top - 2.0
    top_xy = [np.asarray(c[:2], dtype=float) for c in slab.cart_coords
              if abs(c[2] - z_top) < 0.4]
    second_xy = [np.asarray(c[:2], dtype=float) for c in slab.cart_coords
                 if abs(c[2] - z_second) < 0.4]
    # 含自身周期镜像：表面原胞只有 1 个顶层原子时也能得到最近邻间距
    nn = min((d for p in top_xy for q in top_xy
              if (d := _min_image_xy(slab, p, q)) > 0.1), default=2.5)

    sites: dict[str, list[np.ndarray]] = {}
    for key, arr in raw.items():
        if key == "all":
            continue
        kind = SITE_ALIASES.get(key.lower(), key.lower())
        hollow_wanted = bool(site_filter and site_filter & {"fcc", "hcp", "hollow"})
        if site_filter and kind not in site_filter and not (
                kind == "hollow" and hollow_wanted):
            continue
        for xyz in arr:
            p = np.asarray(xyz, dtype=float)
            p[2] = z_top
            label = (_classify_hollow(slab, p, top_xy, second_xy, nn)
                     if kind == "hollow" else kind)
            if site_filter and label not in site_filter:
                continue
            # 剔除离顶层原子过近的伪 hollow（(100) 面偶发）
            if label in ("fcc", "hcp", "hollow"):
                d_top = min((_min_image_xy(slab, p[:2], q) for q in top_xy),
                            default=999.0)
                if d_top < 0.55 * nn:
                    continue
            sites.setdefault(label, []).append(p)

    if not site_filter or "hollow" in site_filter:
        for c in _square_hollows(slab, top_xy, nn):
            c[2] = z_top
            if not any(_min_image_xy(slab, c[:2], q[:2]) < 0.15
                       for q in sites.get("hollow", [])):
                sites.setdefault("hollow", []).append(c)
    return sites


def available_sites(slab: Structure, **kwargs) -> list[str]:
    """返回表面上存在的高对称位点类型（按 top/bridge/fcc/hcp/hollow 排序）。"""
    found = find_sites(slab, **kwargs)
    return [k for k in ALL_SITES if k in found]


# ---------------------------------------------------------------- 吸附质
def _rot_align(v_from: np.ndarray, v_to: np.ndarray) -> np.ndarray:
    """Rodrigues 旋转矩阵：把 v_from 转到 v_to。"""
    u = np.asarray(v_from, dtype=float)
    w = np.asarray(v_to, dtype=float)
    u /= np.linalg.norm(u)
    w /= np.linalg.norm(w)
    c = float(np.clip(np.dot(u, w), -1.0, 1.0))
    axis = np.cross(u, w)
    s = float(np.linalg.norm(axis))
    if s < 1e-10:
        if c > 0:
            return np.eye(3)
        axis = np.array([1.0, 0.0, 0.0]) if abs(u[0]) < 0.9 else np.array([0.0, 1.0, 0.0])
        axis -= np.dot(axis, u) * u
        axis /= np.linalg.norm(axis)
        K = np.array([[0, -axis[2], axis[1]], [axis[2], 0, -axis[0]],
                      [-axis[1], axis[0], 0]])
        return np.eye(3) + 2 * (K @ K)
    axis /= s
    K = np.array([[0, -axis[2], axis[1]], [axis[2], 0, -axis[0]],
                  [-axis[1], axis[0], 0]])
    return np.eye(3) + s * K + (1 - c) * (K @ K)


def _orient_ase(mol: Atoms, anchor_idx: int, direction) -> Atoms:
    """把 anchor_idx 移到原点，并把 direction 转到 +z。"""
    pos = mol.get_positions().copy()
    pos -= pos[anchor_idx]
    if direction is not None:
        d = np.asarray(direction, dtype=float)
        if np.linalg.norm(d) > 1e-8:
            pos = pos @ _rot_align(d, np.array([0.0, 0.0, 1.0])).T
    out = mol.copy()
    out.set_positions(pos)
    return out


def make_molecule(name: str) -> Molecule:
    """返回成键原子在原点、其余原子朝 +z 的吸附质 pymatgen Molecule。"""
    key = str(name).strip()
    canon = next((k for k in ADSORBATES if k.lower() == key.lower()), None)
    if canon is None:
        raise ValueError(f"不支持的吸附质 {name!r}；可选 {'/'.join(ADSORBATES)}")
    ase_name, anchor, refs = _MOLECULE_SPECS[canon]
    mol = ase_molecule(ase_name)
    pos = mol.get_positions()
    if anchor is None:
        # 平放分子：中心置于原点、长轴沿 x
        mol.set_positions(pos - pos.mean(axis=0))
    else:
        direction = pos[list(refs)].mean(axis=0) - pos[anchor] if refs else None
        mol = _orient_ase(mol, anchor, direction)
    return AseAtomsAdaptor.get_molecule(mol)


def make_molecule_from_file(path) -> Molecule:
    """从 XYZ/CIF 等文件读自定义吸附质：第一个原子为成键原子、朝向 +z。"""
    atoms = read_atoms(Path(path).expanduser())
    pos = atoms.get_positions()
    if len(atoms) > 1:
        direction = pos[1:].mean(axis=0) - pos[0]
        atoms = _orient_ase(atoms, 0, direction)
    else:
        pos -= pos[0]
        atoms = atoms.copy()
        atoms.set_positions(pos)
    return AseAtomsAdaptor.get_molecule(atoms)


# ---------------------------------------------------------------- 放置
def place_adsorbate(slab: Structure, mol: Molecule, site, height: float = DEFAULT_HEIGHT,
                    fix_layers: int = DEFAULT_FIX_LAYERS) -> Structure:
    """把吸附质放到 slab 的 site 上方 height Å 处，并标记底部固定层。

    mol 的第 0 个原子须为成键原子（make_molecule 已保证）。
    底部 fix_layers 层的 selective_dynamics 设为 [F, F, F]，VASP POSCAR 可直接读取。
    """
    if height < 0:
        raise ValueError("--height 不能为负")
    z_top = max(float(c[2]) for c in slab.cart_coords)
    shift = np.array([float(site[0]), float(site[1]), z_top + float(height)])
    mol_xyz = np.array(mol.cart_coords, dtype=float) + shift
    species = list(slab.species) + list(mol.species)
    coords = np.vstack([np.array(slab.cart_coords, dtype=float), mol_xyz])
    combined = Structure(slab.lattice, species, coords, coords_are_cartesian=True)

    n_slab = len(slab)
    zs = layer_zs(slab)
    n_fix = max(0, min(int(fix_layers), len(zs)))
    z_cut = zs[n_fix - 1] + 0.1 if n_fix > 0 else -1e9
    for i in range(n_slab):
        fixed = float(slab.cart_coords[i][2]) <= z_cut
        combined[i].properties["selective_dynamics"] = [not fixed] * 3
    for i in range(n_slab, len(combined)):
        combined[i].properties["selective_dynamics"] = [True, True, True]
    return combined


def build_adsorption_structures(slab: Structure, adsorbates=("H",),
                                sites=("top", "bridge", "hollow"),
                                height: float = DEFAULT_HEIGHT,
                                fix_layers: int = DEFAULT_FIX_LAYERS,
                                max_per_kind: int = 1,
                                distance: float = DEFAULT_SITE_DISTANCE,
                                molecule: Molecule = None,
                                tag: str = "slab") -> list[dict]:
    """在已切好的 slab 上枚举吸附质 × 位点，返回结构条目列表。"""
    if isinstance(adsorbates, str):
        names = [s.strip() for s in adsorbates.split(",") if s.strip()]
    else:
        names = [s.strip() for s in adsorbates if s and s.strip()]
    names = names or ["H"]
    if isinstance(sites, str):
        site_names = [s.strip().lower() for s in sites.split(",") if s.strip()]
    else:
        site_names = [s.strip().lower() for s in sites if s.strip()]
    want_all = not site_names or "all" in site_names
    filter_set = None if want_all else {SITE_ALIASES.get(s, s) for s in site_names}

    found = find_sites(slab, distance=distance, site_filter=filter_set)
    chosen = []
    for kind in ALL_SITES:
        if kind not in found:
            continue
        pts = sorted(found[kind],
                     key=lambda p: (round(float(p[0]), 3), round(float(p[1]), 3)))
        chosen.extend((kind, p) for p in pts[:max(1, int(max_per_kind))])

    clean = any(n.lower() in ("none", "clean", "bare") for n in names)
    entries = []
    if clean:
        st = slab.copy()
        zs = layer_zs(slab)
        n_fix = max(0, min(int(fix_layers), len(zs)))
        z_cut = zs[n_fix - 1] + 0.1 if n_fix > 0 else -1e9
        for i in range(len(st)):
            fixed = float(slab.cart_coords[i][2]) <= z_cut
            st[i].properties["selective_dynamics"] = [not fixed] * 3
        entries.append({"name": f"{tag}-clean", "adsorbate": "none",
                        "site": "clean", "site_xyz": None, "height": 0.0,
                        "structure": st, "slab_formula": slab.formula})
        names = [n for n in names if n.lower() not in ("none", "clean", "bare")]

    kind_total = {}
    for kind, _ in chosen:
        kind_total[kind] = kind_total.get(kind, 0) + 1
    for raw_name in names:
        mol = molecule if molecule is not None else make_molecule(raw_name)
        mol_name = raw_name if molecule is None else molecule.formula
        seen = {}
        for kind, xyz in chosen:
            seen[kind] = seen.get(kind, 0) + 1
            suffix = f"-{seen[kind]}" if kind_total[kind] > 1 else ""
            st = place_adsorbate(slab, mol, xyz, height=height,
                                 fix_layers=fix_layers)
            entries.append({
                "name": f"{tag}-{mol_name}-{kind}{suffix}",
                "adsorbate": mol_name, "site": kind,
                "site_xyz": [round(float(v), 4) for v in xyz],
                "height": float(height), "structure": st,
                "slab_formula": slab.formula,
            })
    return entries

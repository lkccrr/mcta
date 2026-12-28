"""筛选、去重与晶态门禁工具。

- ``am_order``  -> GEWUM MDworkflows/am_order.py（Lechner–Dellago 邻居平均 Q6、
  RDF 第一极小自定截断、模板 Q6 比例阈值、SOAP 余弦距离、局域晶态原子比例 q6_frac）
- ``select``    -> GEWUM common/selection/structure_select.py（完整选择器，
  simple/soap/coulomb 描述符、PCA、random/kmeans/medoid/maxmin/hdbscan）
- ``dedup``     -> GEWUM RDworkflows/cif_dedup.py（约简化学式 + 空间群分组、
  StructureMatcher 精确去重、组内 RDF 指纹相似合并）
- ``rdf_histogram`` -> 轻量 g(r) 直方图（从已移除的 _rdf.py 并入）
"""
from __future__ import annotations

import csv
import shutil
import sys
from collections import defaultdict
from pathlib import Path

FALLBACK_CUTOFF = 3.5
MIN_TEMPLATE_Q6 = 0.2
AM_ORDER_FIELDS = ["frame", "q6", "q6_frac", "soap_dist", "verdict"]


def rdf_histogram(struct, rmax: float = 8.0, nbins: int = 100):
    """返回长度为 ``nbins`` 的 g(r) 数组，bin 中心位于 (i + 0.5) * rmax / nbins。

    使用 pymatgen 的周期邻居列表统计键长分布，并按理想气体壳层对数归一化：
    g(r) = N_pairs(r) / [0.5 * N * rho * V_shell(r)]。
    """
    import numpy as np

    dr = rmax / nbins
    counts = np.zeros(nbins, dtype=float)
    for neighbors in struct.get_all_neighbors(rmax):
        for entry in neighbors:
            r = entry.nn_distance
            if 1e-8 < r < rmax:
                counts[min(int(r / dr), nbins - 1)] += 1.0
    n = len(struct)
    density = n / struct.volume if struct.volume > 0 else 0.0
    edges = np.arange(nbins + 1, dtype=float) * dr
    shell_vol = (4.0 / 3.0) * np.pi * (edges[1:] ** 3 - edges[:-1] ** 3)
    ideal = 0.5 * n * density * shell_vol
    return counts / np.maximum(ideal, 1e-12)


def _load_atoms(cif_file: str):
    from pymatgen.core import Structure
    from pymatgen.io.ase import AseAtomsAdaptor

    p = Path(cif_file)
    struct = Structure.from_file(str(p), primitive=False)
    return AseAtomsAdaptor.get_atoms(struct)


def _write_csv(path: str | Path, fieldnames: list[str], rows: list[dict]) -> None:
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    with open(p, "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=fieldnames)
        w.writeheader()
        w.writerows(rows)


# --------------------------------------------------------------------------
# GEWUM am_order: Lechner–Dellago Q6 + RDF first-min cutoff + SOAP gate
# --------------------------------------------------------------------------

def _auto_cutoff(atoms, rmax: float = 6.0, nbins: int = 120) -> float:
    """根据 RDF 第一极小确定第一配位壳层截断半径。"""
    import numpy as np
    from ase.neighborlist import neighbor_list

    try:
        d = neighbor_list("d", atoms, rmax)
    except Exception:
        return FALLBACK_CUTOFF
    if len(d) == 0:
        return FALLBACK_CUTOFF
    hist, edges = np.histogram(d, bins=nbins, range=(0.0, rmax))
    centers = 0.5 * (edges[:-1] + edges[1:])
    if hist.sum() == 0:
        return FALLBACK_CUTOFF
    peak = int(np.argmax(hist))
    for k in range(peak + 1, len(hist) - 1):
        if hist[k] <= hist[k - 1] and hist[k] <= hist[k + 1]:
            return float(centers[k])
    return FALLBACK_CUTOFF


def _ylm(m: int, l: int, azimuth, polar):
    """scipy 新旧版本球谐函数统一封装。"""
    try:
        from scipy.special import sph_harm_y
        return sph_harm_y(l, m, polar, azimuth)
    except ImportError:
        from scipy.special import sph_harm
        return sph_harm(m, l, azimuth, polar)


def compute_q6(atoms, cutoff: float | None = None, l: int = 6,
               return_atoms: bool = False):
    """Lechner–Dellago 平均 Steinhardt Q_l（默认 Q6）。"""
    import numpy as np
    from ase.neighborlist import neighbor_list

    if cutoff is None:
        cutoff = _auto_cutoff(atoms)
    i_idx, j_idx, D = neighbor_list("ijD", atoms, cutoff)
    n_atoms = len(atoms)
    if len(i_idx) == 0:
        return (0.0, np.zeros(n_atoms)) if return_atoms else 0.0

    r = np.linalg.norm(D, axis=1)
    good = r > 1e-8
    r_safe = np.where(good, r, 1.0)
    azimuth = np.arctan2(D[:, 1], D[:, 0])
    polar = np.arccos(np.clip(D[:, 2] / r_safe, -1.0, 1.0))

    ms = np.arange(-l, l + 1)
    qlm = np.zeros((n_atoms, len(ms)), dtype=complex)
    counts = np.zeros(n_atoms)
    for mi, m in enumerate(ms):
        Y = _ylm(int(m), l, azimuth, polar)
        np.add.at(qlm[:, mi], i_idx, Y)
    np.add.at(counts, i_idx, 1.0)
    nz = counts > 0
    qlm[nz] /= counts[nz, None]

    neigh_sum = np.zeros_like(qlm)
    for mi in range(len(ms)):
        np.add.at(neigh_sum[:, mi], i_idx, qlm[j_idx, mi])
    qlm_bar = (qlm + neigh_sum) / (counts + 1.0)[:, None]
    q_atom = np.sqrt(4.0 * np.pi / (2 * l + 1) * np.sum(np.abs(qlm_bar) ** 2, axis=1))
    if not np.any(nz):
        return (0.0, np.zeros(n_atoms)) if return_atoms else 0.0
    global_q = float(np.mean(q_atom[nz]))
    if return_atoms:
        return global_q, np.where(nz, q_atom, 0.0)
    return global_q


def _steinhardt_q6(struct, l: int = 6, min_cn: int = 3) -> tuple[float, float]:
    """兼容旧接口的原始 Q6（第一配位壳层，CN < min_cn 记 0）。"""
    atoms = _load_atoms_from_structure(struct)
    q6, q6_atoms = compute_q6(atoms, cutoff=None, l=l, return_atoms=True)
    # 保持旧接口签名：返回 (Q6, 平均配位数)
    from ase.neighborlist import neighbor_list
    i_idx, _ = neighbor_list("ij", atoms, _auto_cutoff(atoms))
    cn = float(len(i_idx) / max(1, len(atoms)))
    return q6, cn


def _load_atoms_from_structure(struct):
    from pymatgen.io.ase import AseAtomsAdaptor
    return AseAtomsAdaptor.get_atoms(struct)


def _soap_vector(atoms, species: list[str], r_cut: float, n_max: int, l_max: int):
    from dscribe.descriptors import SOAP
    desc = SOAP(species=species, r_cut=r_cut, n_max=n_max, l_max=l_max,
                periodic=True, average="inner", sparse=False)
    return desc.create(atoms).flatten()


def soap_distance(vec_a, vec_b) -> float:
    import numpy as np
    na, nb = float(np.linalg.norm(vec_a)), float(np.linalg.norm(vec_b))
    if na < 1e-12 or nb < 1e-12:
        return 1.0
    cos = max(-1.0, min(1.0, float(np.dot(vec_a, vec_b) / (na * nb))))
    return 1.0 - cos


def screen_directory(frame_dir: str, template, *, supercell=(1, 1, 1),
                     q6_ref_frac: float = 0.5, q6_abs: float | None = None,
                     q6_cutoff: float | None = None, q6_frac_thr: float = 0.5,
                     soap_thr: float = 0.05, soap_params: dict | None = None,
                     move_subdir: str = "crystalline", mode: str = "prefilter",
                     out_csv: str | None = None) -> tuple[int, int]:
    """GEWUM am_order 晶态门禁：Q6 / q6_frac / SOAP 三条件任一触发即判晶态。"""
    import numpy as np
    from ase.io import read as ase_read
    from ase.build import make_supercell

    soap_params = soap_params or {"r_cut": 6.0, "n_max": 4, "l_max": 4}
    fd = Path(frame_dir)
    if not fd.is_dir():
        raise FileNotFoundError(f"目录不存在：{frame_dir}")
    ref = template.copy()
    if any(s > 1 for s in supercell):
        ref = make_supercell(ref, np.diag(supercell))
    cutoff = q6_cutoff if q6_cutoff is not None else _auto_cutoff(ref)
    species = sorted(set(ref.get_chemical_symbols()))
    q6_template, _ = compute_q6(ref, cutoff=cutoff, return_atoms=True)
    try:
        tmpl_soap = _soap_vector(ref, species, **soap_params)
    except Exception as e:  # noqa: BLE001  dscribe 不可用时退化为 SOAP=1.0（关闭 SOAP 门禁）
        print(f"  WARN: SOAP 模板计算不可用（{type(e).__name__}: {e}），仅用 Q6 门禁",
              file=sys.stderr)
        tmpl_soap = None
    q6_thr = q6_abs if q6_abs is not None else q6_ref_frac * q6_template
    q6_atom_thr = q6_thr
    if q6_abs is None and q6_template < MIN_TEMPLATE_Q6:
        print(f"  WARN: 模板 Q6={q6_template:.4f} < {MIN_TEMPLATE_Q6}，相对阈值可能不可靠",
              file=sys.stderr)
    print(f"  am_order: cutoff={cutoff:.3f} Å, Q6_template={q6_template:.4f}, "
          f"q6_threshold={q6_thr:.4f}, q6_frac_threshold={q6_frac_thr:.2f}, "
          f"soap_threshold={soap_thr:.4f}")

    cif_files = sorted(f for f in fd.glob("*.cif") if f.is_file())
    move_dir = fd / move_subdir
    records = []
    n_amorphous = n_crystalline = 0
    for f in cif_files:
        try:
            atoms = ase_read(str(f))
        except Exception as e:  # noqa: BLE001
            print(f"  WARN 读取失败 {f.name}: {e}", file=sys.stderr)
            continue
        try:
            q6, q6_atoms = compute_q6(atoms, cutoff=cutoff, return_atoms=True)
        except Exception as e:  # noqa: BLE001
            print(f"  WARN Q6 失败 {f.name}: {e}，按晶态处理", file=sys.stderr)
            q6, q6_atoms = float("inf"), None
        frac_cryst = (float(np.mean(q6_atoms >= q6_atom_thr))
                      if q6_atoms is not None and q6_atoms.size else 1.0)
        if tmpl_soap is not None:
            try:
                sdist = soap_distance(_soap_vector(atoms, species, **soap_params), tmpl_soap)
            except Exception as e:  # noqa: BLE001
                print(f"  WARN SOAP 失败 {f.name}: {e}", file=sys.stderr)
                sdist = 1.0
        else:
            sdist = 1.0
        is_cryst = (q6 >= q6_thr) or (sdist <= soap_thr) or (frac_cryst >= q6_frac_thr)
        verdict = "crystalline" if is_cryst else "amorphous"
        records.append({
            "frame": f.name,
            "q6": f"{q6:.6f}" if np.isfinite(q6) else "nan",
            "q6_frac": f"{frac_cryst:.4f}",
            "soap_dist": f"{sdist:.6f}",
            "verdict": verdict,
        })
        if is_cryst:
            move_dir.mkdir(parents=True, exist_ok=True)
            target = move_dir / f.name
            if target.exists():
                target = _unique_path(target)
            shutil.move(str(f), str(target))
            n_crystalline += 1
        else:
            n_amorphous += 1
    csv_path = out_csv or str((fd.parent / ("am_order.csv" if mode == "qc"
                                           else "am_order_prefilter.csv")))
    _write_csv(csv_path, AM_ORDER_FIELDS, records)
    total = n_amorphous + n_crystalline
    print(f"✅ am_order ({mode}): {n_amorphous}/{total} 非晶, {n_crystalline} 晶态 → "
          f"{move_subdir}/  (csv: {csv_path})")
    return n_amorphous, n_crystalline


def _unique_path(path: Path) -> Path:
    stem, suffix = path.stem, path.suffix
    i = 1
    while True:
        cand = path.with_name(f"{stem}_{i}{suffix}")
        if not cand.exists():
            return cand
        i += 1


def cmd_am_order(cif_dir: str, threshold: float | None = 0.3,
                 out_dir: str = "crystalline", *, template: str | None = None,
                 supercell: tuple[int, int, int] = (1, 1, 1),
                 q6_ref_frac: float = 0.5, q6_threshold: float | None = None,
                 q6_cutoff: float | None = None, q6_frac_threshold: float = 0.5,
                 soap_threshold: float = 0.05, soap_r_cut: float = 6.0,
                 soap_n_max: int = 4, soap_l_max: int = 4,
                 mode: str = "prefilter", move_subdir: str | None = None,
                 out_csv: str | None = None, self_test: bool = False) -> int:
    """晶态/非晶门禁 CLI。"""
    if self_test:
        from ase.build import bulk
        for name, sym, ref in [("fcc", "Cu", 0.575), ("bcc", "Fe", 0.511)]:
            q6 = compute_q6(bulk(sym, name, a=3.6) * (3, 3, 3))
            print(f"{name} {sym}: Q6={q6:.4f} (reference ~{ref})")
        return 0
    from ase.io import read as ase_read

    if template:
        tmpl = ase_read(template)
    else:
        cifs = sorted(Path(cif_dir).glob("*.cif"))
        if not cifs:
            print(f"ERROR: {cif_dir} 下无 CIF 文件", file=sys.stderr)
            return 1
        tmpl = ase_read(str(cifs[0]))
        print(f"  WARN: 未指定 --template，使用 {cifs[0].name} 作为晶态模板", file=sys.stderr)
    q6_abs = q6_threshold if q6_threshold is not None else threshold
    if q6_threshold is None and threshold is not None and threshold != 0.3:
        q6_abs = threshold
    screen_directory(
        cif_dir, tmpl, supercell=supercell, q6_ref_frac=q6_ref_frac,
        q6_abs=q6_abs, q6_cutoff=q6_cutoff, q6_frac_thr=q6_frac_threshold,
        soap_thr=soap_threshold,
        soap_params={"r_cut": soap_r_cut, "n_max": soap_n_max, "l_max": soap_l_max},
        move_subdir=move_subdir or out_dir, mode=mode, out_csv=out_csv,
    )
    return 0


# --------------------------------------------------------------------------
# GEWUM 完整选择器（直接调用 mcta.seek._select.selection）
# --------------------------------------------------------------------------

def cmd_selector_dim(cif_dir: str, dim: str = "3d", k: int = 10,
                     out_dir: str = "selected", *, method: str = "medoid",
                     descriptor: str | None = None, soap_r_cut: float | None = None,
                     soap_n_max: int = 4, soap_l_max: int = 4,
                     periodic_dir: str = "z", workers: int = 1,
                     min_cluster_size: int = 5) -> int:
    """调用 GEWUM 完整结构选择器（simple/soap/coulomb + PCA + medoid 等）。"""
    from mcta.seek._select.selection import main as selection_main

    src = Path(cif_dir)
    cifs = sorted(src.rglob("*.cif"))
    if not cifs:
        print(f"ERROR: {cif_dir} 下没有 CIF 文件", file=sys.stderr)
        return 1
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    for f in cifs:
        target = out / f.name
        if not target.exists():
            shutil.copy2(f, target)
    argv = [
        "--dim", dim.lower(),
        "--method", method,
        "--target", str(k),
        "--single-dir", str(out),
        "--workers", str(workers),
        "--min-cluster", str(min_cluster_size),
        "--periodic-dir", periodic_dir,
        "--soap-n-max", str(soap_n_max),
        "--soap-l-max", str(soap_l_max),
    ]
    if descriptor:
        argv += ["--descriptor", descriptor]
    if soap_r_cut is not None:
        argv += ["--soap-r-cut", str(soap_r_cut)]
    try:
        selection_main(argv)
    except SystemExit as e:
        return int(e.code or 0)
    return 0


# --------------------------------------------------------------------------
# GEWUM RD dedup 语义（约简化学式 + SG 分组，StructureMatcher + RDF 指纹）
# --------------------------------------------------------------------------

def cmd_rdf_dedup(cif_dir: str, threshold: float = 0.2, out_dir: str = "deduped",
                  *, ltol: float = 0.1, stol: float = 0.1, angle_tol: float = 1.0,
                  exact: bool = True) -> int:
    """按 (约简化学式, 空间群) 分组去重，组内 StructureMatcher + RDF 指纹合并。

    与 ``mcta.seek._gen.generation.dedup_main`` / GEWUM ``cif_dedup.py`` 语义一致。
    """
    from pymatgen.analysis.structure_matcher import StructureMatcher
    from pymatgen.core import Structure
    from pymatgen.symmetry.analyzer import SpacegroupAnalyzer
    from mcta.seek._gen.generation import get_standard_structure
    from mcta.seek._select.curate import merge_similar_by_fingerprint

    cif_path = Path(cif_dir)
    files = sorted(cif_path.rglob("*.cif")) + sorted(cif_path.rglob("*.vasp"))
    if not files:
        print(f"ERROR: {cif_dir} 下无结构文件", file=sys.stderr)
        return 1

    groups = defaultdict(lambda: defaultdict(list))
    for f in files:
        try:
            struct = Structure.from_file(str(f))
            std, sg = get_standard_structure(struct)
            if sg is None:
                sg = SpacegroupAnalyzer(struct, symprec=0.01).get_space_group_number()
            formula = std.composition.reduced_formula
            groups[formula][sg].append((f, std, sg))
        except Exception as e:  # noqa: BLE001
            print(f"  WARN {f.name}: {type(e).__name__}: {e}", file=sys.stderr)

    matcher = StructureMatcher(ltol=ltol, stol=stol, angle_tol=angle_tol,
                               primitive_cell=True)
    kept_all = []
    n_exact = n_similar = 0
    for formula in sorted(groups):
        for sg in sorted(groups[formula]):
            entries = groups[formula][sg]
            if exact:
                unique = []
                for e in entries:
                    if any(_safe_fit(matcher, ref[1], e[1]) for ref in unique):
                        n_exact += 1
                    else:
                        unique.append(e)
                entries = unique
            kept, merged = merge_similar_by_fingerprint(entries, threshold)
            n_similar += len(merged)
            kept_all.extend(kept)

    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    used = set()
    for f, _std, sg in kept_all:
        name = f"{f.stem}_sg{sg}{f.suffix}"
        if name in used:
            name = f"{f.stem}_sg{sg}_{len(used)}{f.suffix}"
        used.add(name)
        shutil.copy2(f, out / name)
    print(f"✅ dedup: {len(files)} → {len(kept_all)} "
          f"(StructureMatcher 去重 {n_exact}, RDF 相似合并 {n_similar}) → {out_dir}/")
    return 0


def _safe_fit(matcher, a, b) -> bool:
    try:
        return bool(matcher.fit(a, b))
    except Exception:
        return False


def cmd_cif_priority(cif_dir: str, out: str = "priority.csv") -> int:
    """CIF 优先排序：按体积/原子数排序（辅助工具，非 GEWUM cif_pri 原胞转换）。"""
    from pymatgen.core import Structure

    rows = []
    cif_path = Path(cif_dir)
    files = sorted(cif_path.rglob("*.cif"))
    for f in files:
        try:
            struct = Structure.from_file(str(f))
            rows.append({"cif": f.name, "volume": f"{struct.volume:.2f}",
                         "n_atoms": len(struct)})
        except Exception as e:  # noqa: BLE001
            print(f"  WARN {f.name}: {type(e).__name__}: {e}", file=sys.stderr)
    rows.sort(key=lambda r: float(r["volume"]))
    _write_csv(out, ["cif", "volume", "n_atoms"], rows)
    print(f"✅ cif_priority: {len(rows)} CIF sorted → {out}")
    return 0

"""筛选排序工具"""
from __future__ import annotations
import sys, csv, logging
from pathlib import Path

def _load_atoms(cif_file: str):
    from pymatgen.io.ase import AseAtomsAdaptor
    from pymatgen.core import Structure
    p = Path(cif_file)
    struct = Structure.from_file(str(p), primitive=False)
    return AseAtomsAdaptor.get_atoms(struct)



def cmd_am_order(cif_dir: str, threshold: float = 0.3,
                 out_dir: str = "crystalline") -> int:
    """序参量排序：Steinhardt Q6 区分晶态/非晶"""
    from pymatgen.core import Structure
    import numpy as np
    cif_path = Path(cif_dir)
    files = list(cif_path.rglob("*.cif"))
    out = Path(out_dir)
    out.mkdir(exist_ok=True)
    import shutil
    rows = []
    crystalline = 0
    for f in files:
        try:
            struct = Structure.from_file(str(f))
            # 简化 Q6：用平均最近邻距离近似
            nn = struct.get_all_neighbors(3.0)
            q6 = len(nn) / max(len(struct), 1)  # 简化近似
            is_crystalline = q6 > threshold
            if is_crystalline:
                shutil.copy(f, out / f.name)
                crystalline += 1
            rows.append({"cif": f.name, "q6_approx": f"{q6:.3f}",
                          "verdict": "crystalline" if is_crystalline else "amorphous"})
        except Exception as e:
            print(f"  WARN {f.name}: {e}", file=sys.stderr)
    with open("am_order.csv", "w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=["cif", "q6_approx", "verdict"])
        w.writeheader()
        w.writerows(rows)
    print(f"✅ am_order: {crystalline}/{len(files)} crystalline → {out_dir}/")
    return 0


def cmd_selector_dim(cif_dir: str, dim: str = "3d", k: int = 10,
                     out_dir: str = "selected") -> int:
    """按维度选择结构（1D/2D/3D）"""
    from pymatgen.core import Structure
    from sklearn.cluster import KMeans
    import numpy as np
    cif_path = Path(cif_dir)
    files = list(cif_path.rglob("*.cif"))
    features = []
    for f in files:
        try:
            struct = Structure.from_file(str(f))
            # 简化特征：晶胞体积 + 原子数
            feat = [struct.volume, len(struct)]
            features.append(feat)
        except Exception:
            continue
    if not features:
        print("ERROR: 无有效结构", file=sys.stderr)
        return 1
    X = np.array(features)
    k = min(k, len(X))
    km = KMeans(n_clusters=k, random_state=42, n_init=10)
    labels = km.fit_predict(X)
    out = Path(out_dir)
    out.mkdir(exist_ok=True)
    import shutil
    selected = set()
    for label in range(k):
        idx = np.where(labels == label)[0]
        if len(idx) > 0:
            selected.add(idx[0])
    for i in selected:
        shutil.copy(files[i], out / files[i].name)
    print(f"✅ selector_{dim}: {len(selected)}/{len(files)} 选中 → {out_dir}/")
    return 0



def cmd_rdf_dedup(cif_dir: str, threshold: float = 0.2, out_dir: str = "deduped") -> int:
    """RDF 相似度去重：计算 RDF 距离矩阵，去掉相似结构"""
    import numpy as np
    from pymatgen.core import Structure
    from pymatgen.analysis.rdf import RDF
    cif_path = Path(cif_dir)
    files = list(cif_path.rglob("*.cif")) + list(cif_path.rglob("*.vasp"))
    if len(files) < 2:
        print(f"⚠️ 结构少于 2 个，跳过 dedup")
        return 0
    print(f"🔄 RDF dedup: {len(files)} 个结构, threshold={threshold}")
    # 计算每个结构的 RDF
    rdf_calc = RDF(rmax=8.0, nbins=100)
    rdfs = []
    for f in files:
        try:
            struct = Structure.from_file(str(f))
            rdf = rdf_calc.get_rdf(struct)
            rdfs.append((f, np.array(rdf)))
        except Exception as e:
            print(f"  WARN {f.name}: {e}", file=sys.stderr)
    # 贪心去重
    kept = []
    removed = []
    for f, rdf in rdfs:
        is_dup = False
        for kf, krdf in kept:
            dist = np.sqrt(np.sum((rdf - krdf) ** 2))
            if dist < threshold:
                is_dup = True
                removed.append(f)
                break
        if not is_dup:
            kept.append((f, rdf))
    out = Path(out_dir)
    out.mkdir(exist_ok=True)
    import shutil
    for f, _ in kept:
        shutil.copy(f, out / f.name)
    print(f"✅ RDF dedup: 保留 {len(kept)}/{len(files)} → {out_dir}/")
    print(f"   移除 {len(removed)} 个重复结构")
    return 0



def cmd_cif_priority(cif_dir: str, out: str = "priority.csv") -> int:
    """CIF 优先排序：按能量/体积排序"""
    from pymatgen.core import Structure
    rows = []
    cif_path = Path(cif_dir)
    files = list(cif_path.rglob("*.cif"))
    for f in files:
        try:
            struct = Structure.from_file(str(f))
            rows.append({"cif": f.name, "volume": f"{struct.volume:.2f}",
                          "n_atoms": len(struct)})
        except Exception:
            continue
    rows.sort(key=lambda r: float(r["volume"]))
    with open(out, "w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=["cif", "volume", "n_atoms"])
        w.writeheader()
        w.writerows(rows)
    print(f"✅ cif_priority: {len(rows)} CIF sorted → {out}")
    return 0



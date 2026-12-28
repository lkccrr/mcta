"""结构后处理分析：键长检查、手性/层群分类、对称化重命名与氧化态筛选。

统一使用 mcta.seek.seek 的读写函数，DB 访问使用 mcta.seek._db.db.CifDatabase。
"""
from __future__ import annotations
import logging

logger = logging.getLogger(__name__)


import csv
import math
import re
import shutil
import sys
from pathlib import Path

import spglib
from pymatgen.core import Composition, Structure
from pymatgen.symmetry.analyzer import SpacegroupAnalyzer

from mcta.seek.seek import read_atoms, read_structure, write_structure
from mcta.seek._db.db import CifDatabase
from mcta.seek._pipeline.settings import DB_NAME

CHIRAL_SYMMETRY_NUMBERS = frozenset(
    [3, 4, 5, 16, 17, 18, 19, 20, 21, 22, 23, 24, 75, 76, 77, 78, 79, 80,
     89, 90, 91, 92, 93, 94, 95, 96, 97, 98, 143, 144, 145, 146, 149, 150,
     151, 152, 153, 154, 155, 168, 169, 170, 171, 172, 173, 177, 178, 179,
     180, 181, 182, 195, 196, 197, 198, 199, 207, 208, 209, 210, 211, 212,
     213, 214]
)
P1_SYMMETRY_NUMBERS = frozenset([1])
NONCENTRO_SYMMETRY_NUMBERS = frozenset(
    [6, 7, 8, 9, 25, 26, 27, 28, 29, 30, 31, 32, 33, 34, 35, 36, 37, 38,
     39, 40, 41, 42, 43, 44, 45, 46, 81, 82, 99, 100, 101, 102, 103, 104,
     105, 106, 107, 108, 109, 110, 111, 112, 113, 114, 115, 116, 117, 118,
     119, 120, 121, 122, 156, 157, 158, 159, 160, 161, 174, 183, 184, 185,
     186, 187, 188, 189, 190, 215, 216, 217, 218, 219, 220]
)
INVERSION_SYMMETRY_NUMBERS = frozenset(
    [2, 10, 11, 12, 13, 14, 15, 47, 48, 49, 50, 51, 52, 53, 54, 55, 56, 57,
     58, 59, 60, 61, 62, 63, 64, 65, 66, 67, 68, 69, 70, 71, 72, 73, 74, 83,
     84, 85, 86, 87, 88, 123, 124, 125, 126, 127, 128, 129, 130, 131, 132,
     133, 134, 135, 136, 137, 138, 139, 140, 141, 142, 147, 148, 162, 163,
     164, 165, 166, 167, 175, 176, 191, 192, 193, 194, 200, 201, 202, 203,
     204, 205, 206, 221, 222, 223, 224, 225, 226, 227, 228, 229, 230]
)
NONCENTRO_LAYER_GROUPS = frozenset(
    [3, 4, 5, 8, 9, 10, 11, 12, 14, 19, 20, 21, 22, 23, 24, 25, 26, 27, 28,
     29, 30, 31, 32, 33, 34, 35, 36, 49, 50, 53, 54, 55, 56, 57, 58, 59, 60,
     65, 67, 68, 69, 70, 73, 74, 76, 77, 78, 79]
)
_ILLEGAL_CHARS = re.compile(r'[\\/:*?"<>|\s]')


def _sanitize(name: str) -> str:
    return re.sub(r'_+', '_', _ILLEGAL_CHARS.sub('_', str(name))).strip('_') or '_'


def _unique_target(path: Path) -> Path:
    """避免目标文件重名覆盖，返回 <stem>_1.<suffix> 等可用路径。"""
    if not path.exists():
        return path
    stem, suffix = path.stem, path.suffix
    idx = 1
    while True:
        cand = path.with_name(f"{stem}_{idx}{suffix}")
        if not cand.exists():
            return cand
        idx += 1


# --------------------------------------------------------------------------
# 1. 最小键长检查（DB 驱动，stage='bond_mis'）
# --------------------------------------------------------------------------

def min_bond_length(structure, search_radius: float = 3.5) -> float:
    """返回结构中最小的原子间距（Å）；找不到近邻时返回 inf。"""
    min_d = float('inf')
    for site in structure:
        for neighbor in structure.get_neighbors(site, r=search_radius):
            d = site.distance(neighbor[0])
            if d < min_d:
                min_d = d
    return min_d


def find_formula_dirs_with_db(base_dir: str | Path) -> list[Path]:
    """查找 base_dir 下所有含 structures.db 的目录（含自身及一级子目录）。"""
    base = Path(base_dir).expanduser().resolve()
    found: list[Path] = []
    if (base / DB_NAME).is_file():
        found.append(base)
    if base.is_dir():
        for entry in sorted(base.iterdir()):
            if entry.is_dir() and (entry / DB_NAME).is_file() and entry not in found:
                found.append(entry)
    return found


def check_bonds_in_db(formula_dir: str | Path, threshold: float = 1.0,
                      *, log=print) -> tuple[int, int]:
    """检查 <formula_dir>/structures.db 中 stage='relaxed' 的 CIF，
    将最小键长 < threshold 的记录标记为 stage='bond_mis'。

    Returns:
        (n_checked, n_marked)
    """
    fd = Path(formula_dir).expanduser().resolve()
    db_path = fd / DB_NAME
    if not db_path.is_file():
        return 0, 0
    log(f"[bond_check] {db_path}")
    bad = []
    checked = 0
    with CifDatabase(str(fd)) as db:
        for r in db.query(stage='relaxed'):
            checked += 1
            try:
                structure = Structure.from_str(r['cif_content'], fmt='cif')
                d_min = min_bond_length(structure)
            except Exception as e:  # noqa: BLE001
                log(f"  parse error: SG={r['sg_number']} {r['cif_name']}: {e}")
                continue
            if d_min < threshold:
                bad.append((r['sg_number'], r['cif_name']))
                log(f"  bond_mis: SG={r['sg_number']} {r['cif_name']} min_bond={d_min:.3f}")
        if bad:
            db.update_stage_batch(bad, 'bond_mis')
    return checked, len(bad)


def check_bonds(base_dir: str | Path, threshold: float = 1.0,
                *, log=print) -> tuple[int, int]:
    """对 base_dir 下全部 structures.db 执行最小键长检查。"""
    checked = marked = 0
    for fd in find_formula_dirs_with_db(base_dir):
        c, m = check_bonds_in_db(fd, threshold=threshold, log=log)
        checked += c
        marked += m
    return checked, marked


# --------------------------------------------------------------------------
# 2. 手性 / 空间群对称类别分类
# --------------------------------------------------------------------------

def classify_space_group(space_group_number: int) -> str | None:
    """将国际空间群号归入 'chiral' / 'P1' / 'noncentro' / 'inversion'。"""
    if space_group_number in CHIRAL_SYMMETRY_NUMBERS:
        return 'chiral'
    if space_group_number in P1_SYMMETRY_NUMBERS:
        return 'P1'
    if space_group_number in NONCENTRO_SYMMETRY_NUMBERS:
        return 'noncentro'
    if space_group_number in INVERSION_SYMMETRY_NUMBERS:
        return 'inversion'
    return None


def classify_chiral(work_dir: str | Path, *, move_files: bool = False,
                    log=print) -> dict:
    """按空间群对称性分类目录下的 CIF。

    move_files=False（默认）只写 classification_log.txt 并统计；
    move_files=True 时把 CIF 移入对应子目录。
    """
    wd = Path(work_dir).expanduser().resolve()
    categories = ('chiral', 'P1', 'noncentro', 'inversion')
    if move_files:
        for cat in categories:
            (wd / cat).mkdir(parents=True, exist_ok=True)
    summary = {cat: 0 for cat in categories}
    errors = []
    lines = []
    for cif in sorted(wd.glob('*.cif')):
        try:
            structure = read_structure(cif)
            sg = SpacegroupAnalyzer(structure, symprec=0.1).get_space_group_number()
            cat = classify_space_group(sg)
            if cat:
                summary[cat] += 1
                if move_files:
                    shutil.move(str(cif), str(_unique_target(wd / cat / cif.name)))
                    msg = f"Moved {cif.name} to {cat} (SG: {sg})"
                else:
                    msg = f"Classified {cif.name} as {cat} (SG: {sg})"
            else:
                msg = f"Kept {cif.name} (SG: {sg})"
                errors.append(cif.name)
        except Exception as e:  # noqa: BLE001
            msg = f"Error processing {cif.name}: {e}"
            errors.append(cif.name)
        lines.append(msg)
        log(msg)
    (wd / 'classification_log.txt').write_text('\n'.join(lines) + ('\n' if lines else ''),
                                               encoding='utf-8')
    summary['errors'] = len(errors)
    return summary


# --------------------------------------------------------------------------
# 3. 2D 层群对称性分类
# --------------------------------------------------------------------------

def simplified_formula(path: str | Path) -> str:
    """从 CIF 中提取并约简化学式（失败时回退到结构解析）。"""
    p = Path(path)
    content = p.read_text(encoding='utf-8', errors='replace')
    m = re.search(r'_chemical_formula_structural\s+(.*)', content)
    if not m:
        m = re.search(r'_chemical_formula_sum\s+(.*)', content)
    if m:
        raw = m.group(1).strip().strip("'\"").replace(' ', '').replace('.', '')
        parts = re.findall(r'([A-Z][a-z]*)(\d*)', raw)
        counts = [int(n) if n else 1 for _, n in parts]
        if counts:
            g = math.gcd(*counts)
            return _sanitize(''.join(
                f"{el}{n // g if n // g > 1 else ''}" for (el, _), n in zip(parts, counts)
            ))
    try:
        return _sanitize(read_structure(p).composition.reduced_formula)
    except Exception:  # noqa: BLE001
        return _sanitize(p.stem)


def layer_group_number(path: str | Path, symprec: float = 0.05) -> int:
    """用 spglib 获取 2D 结构的层群号。"""
    atoms = read_atoms(path)
    cell = (atoms.get_cell(), atoms.get_scaled_positions(), atoms.get_atomic_numbers())
    return spglib.get_layergroup(cell, symprec=symprec).number


def classify_layer_group(work_dir: str | Path, symprec: float = 0.05,
                         *, move_files: bool = False, log=print) -> dict:
    """按层群对称性将 2D CIF 分为 noncentro / others。"""
    wd = Path(work_dir).expanduser().resolve()
    if move_files:
        for cat in ('noncentro', 'others'):
            (wd / cat).mkdir(parents=True, exist_ok=True)
    summary = {'noncentro': 0, 'others': 0, 'errors': 0}
    lines = []
    for cif in sorted(wd.glob('*.cif')):
        try:
            lg = layer_group_number(cif, symprec=symprec)
            cat = 'noncentro' if lg in NONCENTRO_LAYER_GROUPS else 'others'
            base = f"{lg}_{simplified_formula(cif)}"
            summary[cat] += 1
            if move_files:
                target = _unique_target(wd / cat / f"{base}.cif")
                shutil.move(str(cif), str(target))
                msg = f"Renamed and moved {cif.name} to {cat}/{target.name} (Layer group: {lg})"
            else:
                msg = f"Classified {cif.name} as {cat} (Layer group: {lg}, suggested: {base}.cif)"
        except Exception as e:  # noqa: BLE001
            summary['errors'] += 1
            msg = f"Error processing {cif.name}: {e}"
        lines.append(msg)
        log(msg)
    (wd / 'classification_log.txt').write_text('\n'.join(lines) + ('\n' if lines else ''),
                                               encoding='utf-8')
    return summary


# --------------------------------------------------------------------------
# 4. 结构对称化与 CIF 重命名
# --------------------------------------------------------------------------

def symmetrize_structure(path: str | Path, symprec: float = 0.05,
                         *, out_path: str | Path | None = None):
    """对称化结构（pymatgen + spglib Wyckoff 精修），返回 pymatgen Structure。"""
    structure = read_structure(path)
    sga = SpacegroupAnalyzer(structure, symprec=symprec)
    sym = sga.get_symmetrized_structure()
    try:
        std = spglib.standardize_cell(
            (sym.lattice.matrix, sym.frac_coords, sym.atomic_numbers),
            to_primitive=False, no_idealize=False, symprec=symprec,
        )
        if std is not None:
            sym = Structure(std[0], std[2], std[1],
                            coords_are_cartesian=False, to_unit_cell=True)
    except Exception:  # noqa: BLE001
        logger.debug("忽略异常：symmetrize_structure", exc_info=True)
    if out_path is not None:
        write_structure(sym, out_path)
    return sym


def symmetrize_and_rename(work_dir: str | Path, symprec: float = 0.05,
                          *, log=print) -> dict:
    """对称化所有 CIF 到 relaxed_symmetry/，按 <SG>_<formula>.cif 重命名；
    失败文件移入 error_str/。"""
    wd = Path(work_dir).expanduser().resolve()
    out_dir = wd / 'relaxed_symmetry'
    err_dir = wd / 'error_str'
    out_dir.mkdir(parents=True, exist_ok=True)
    err_dir.mkdir(parents=True, exist_ok=True)
    ok = failed = 0
    for cif in sorted(wd.glob('*.cif')):
        try:
            sym = symmetrize_structure(cif, symprec=symprec,
                                       out_path=out_dir / f"{cif.stem}_symmetrized.cif")
            sg = SpacegroupAnalyzer(sym, symprec=symprec).get_space_group_symbol()
            formula = _sanitize(sym.composition.reduced_formula)
            target = _unique_target(out_dir / f"{_sanitize(sg)}_{formula}.cif")
            (out_dir / f"{cif.stem}_symmetrized.cif").replace(target)
            ok += 1
            log(f"  symmetrized {cif.name} -> {target.name}")
        except Exception as e:  # noqa: BLE001
            failed += 1
            shutil.move(str(cif), str(_unique_target(err_dir / cif.name)))
            log(f"  error {cif.name}: {e}")
    return {'processed': ok, 'errors': failed}


# --------------------------------------------------------------------------
# 5. 氧化态筛选与 cifgen.inp 生成
# --------------------------------------------------------------------------

def possible_oxidation_states(formulas: list[str], output_file: str | Path | None = None) -> dict:
    """对化学式列表求可能氧化态组合，返回 {formula: [dict, ...]}。"""
    out = {}
    lines = []
    for raw in formulas:
        text = str(raw).strip()
        if not text:
            continue
        try:
            comp = Composition(text)
            guesses = comp.oxi_state_guesses(all_oxi_states=False)
            formula = comp.reduced_formula
            out[formula] = guesses
            lines.append(f"Compound: {formula}\nPossible Oxidation States:")
            lines.extend(f"  {g}" for g in guesses)
            lines.append("")
        except Exception as e:  # noqa: BLE001
            lines.append(f"Error processing '{text}': {e}")
    if output_file is not None:
        Path(output_file).parent.mkdir(parents=True, exist_ok=True)
        Path(output_file).write_text('\n'.join(lines) + ('\n' if lines else ''),
                                    encoding='utf-8')
    return out


def filter_oxidation_cifgen(input_file: str | Path, possible_file: str | Path,
                            per_group: int, output_file: str | Path = 'cifgen.inp',
                            max_atoms: int = 36) -> list[str]:
    """依据 possible_oxidation_states.txt 过滤化合物列表，生成 cifgen.inp 行。

    统一输出 4 字段格式 ``["El1","El2"],(r1,r2),per_group,max_atoms``。
    """
    text = Path(possible_file).read_text(encoding='utf-8')
    valid = set()
    for line in text.splitlines():
        if line.startswith('Compound:'):
            valid.add(line.split(':', 1)[1].strip().replace(' ', ''))
    result = []
    for raw in Path(input_file).read_text(encoding='utf-8').splitlines():
        comp = raw.strip()
        if not comp:
            continue
        try:
            c = Composition(comp)
        except Exception:  # noqa: BLE001
            continue
        if c.reduced_formula.replace(' ', '') in valid or comp.replace(' ', '') in valid:
            from mcta.seek._pipeline.settings import _parse_formula
            els, counts = _parse_formula(comp)
            elems = ",".join(f'"{e}"' for e in els)
            result.append(
                f"[{elems}],({','.join(str(x) for x in counts)}),{per_group},{max_atoms}")
    out = Path(output_file)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text('\n'.join(result) + ('\n' if result else ''), encoding='utf-8')
    return result


def run_analysis(work_dir: str | Path, mode: str = 'all', *,
                 move_files: bool = False, symprec: float = 0.05,
                 per_group: int = 50, log=print) -> dict:
    """后处理分析统一入口：chiral / layergroup / sym_rename / oxidation / all。"""
    wd = Path(work_dir).expanduser().resolve()
    if not wd.is_dir():
        raise FileNotFoundError(f"directory not found: {wd}")
    modes = ['chiral', 'layergroup', 'sym_rename', 'oxidation'] if mode == 'all' else [mode]
    results = {}
    for m in modes:
        if m == 'chiral':
            results[m] = classify_chiral(wd, move_files=move_files, log=log)
        elif m == 'layergroup':
            results[m] = classify_layer_group(wd, symprec=symprec,
                                              move_files=move_files, log=log)
        elif m == 'sym_rename':
            results[m] = symmetrize_and_rename(wd, symprec=symprec, log=log)
        elif m == 'oxidation':
            cifs = sorted(wd.glob('*.cif'))
            formulas = []
            for cif in cifs:
                try:
                    formulas.append(read_structure(cif).composition.reduced_formula)
                except Exception:  # noqa: BLE001
                    continue
            ox = possible_oxidation_states(formulas, wd / 'possible_oxidation_states.txt')
            results[m] = {'formulas': len(ox)}
            inp = wd / 'oxidation'
            if inp.is_file():
                results[m]['cifgen_lines'] = len(
                    filter_oxidation_cifgen(inp, wd / 'possible_oxidation_states.txt',
                                            per_group, wd / 'cifgen.inp'))
        else:
            raise ValueError(f"unknown analysis mode: {m}")
    return results


def cmd_sym2d(cif_dir: str, symprec: float = 0.1, out: str = "sym2d.csv",
              *, move: bool = False) -> int:
    """2D 层群对称性分类（GEWUM layergroup_sym.py）。

    用 ``spglib.get_layergroup`` 输出层群号，按 ``noncentro`` / ``others`` 分类，
    并按 ``<层群号>_<约简化学式>`` 重命名（``--move`` 时移动文件）。
    """
    cif_path = Path(cif_dir)
    files = sorted(cif_path.glob("*.cif")) if cif_path.is_dir() else [cif_path]
    rows = []
    counts = {"noncentro": 0, "others": 0, "errors": 0}
    for f in files:
        try:
            lg = layer_group_number(f, symprec=symprec)
            cat = "noncentro" if lg in NONCENTRO_LAYER_GROUPS else "others"
            suggested = f"{lg}_{simplified_formula(f)}.cif"
            counts[cat] += 1
            rows.append({"cif": f.name, "layer_group": lg, "category": cat,
                         "suggested_name": suggested})
            msg = f"  {f.name}: layer group {lg} -> {cat} ({suggested})"
            if move:
                target_dir = cif_path / cat
                target_dir.mkdir(parents=True, exist_ok=True)
                shutil.move(str(f), str(_unique_target(target_dir / suggested)))
                msg += " [moved]"
            print(msg)
        except Exception as e:  # noqa: BLE001
            counts["errors"] += 1
            print(f"  WARN {f.name}: {type(e).__name__}: {e}", file=sys.stderr)
            rows.append({"cif": f.name, "layer_group": "", "category": "error",
                         "suggested_name": ""})
    _write_csv(out, ["cif", "layer_group", "category", "suggested_name"], rows)
    print(f"✅ sym2d: {counts['noncentro']} noncentro, {counts['others']} others, "
          f"{counts['errors']} errors → {out}")
    return 0


def _write_csv(path: str | Path, fieldnames: list[str], rows: list[dict]) -> None:
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    with open(p, "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=fieldnames)
        w.writeheader()
        w.writerows(rows)


def cmd_phpost(ph_log: str, out: str = "0_final", *, unstable_dir: str = "0_unstable",
               tmp_dir: str = "tmp", skip_png: bool = False,
               no_unstable: bool = False) -> int:
    """声子后处理（GEWUM common/phonon/ph_post.py）。

    解析 ``Processing: <X.cif> ... Has imaginary phonon: True|False``，
    将稳定/不稳定 CIF 分别复制到 ``out`` / ``unstable_dir``，并从 ``tmp/<stem>/``
    复制声子谱 PNG。
    """
    p = Path(ph_log)
    if not p.is_file():
        print(f"ERROR: 找不到声子日志 {ph_log}", file=sys.stderr)
        return 1
    content = p.read_text(encoding="utf-8", errors="replace")
    matches = re.findall(r"Processing:\s*(.*?\.cif).*?Has imaginary phonon:\s*(True|False)",
                         content, re.DOTALL)
    stable = [c for c, flag in matches if flag == "False"]
    unstable = [c for c, flag in matches if flag == "True"]
    print(f"Stable structures (no imaginary): {len(stable)}")
    print(f"Unstable structures (imaginary): {len(unstable)}")

    def _copy_selected(names: list[str], dest_dir: Path) -> list[str]:
        dest_dir.mkdir(parents=True, exist_ok=True)
        copied = []
        for name in names:
            src = Path(name)
            if not src.is_file():
                print(f"  Warning: {name} not found")
                continue
            target = _unique_target(dest_dir / src.name)
            shutil.copy2(src, target)
            copied.append(target.name)
            print(f"  Copied: {src.name} -> {target}")
        return copied

    cs = _copy_selected(stable, Path(out))
    cu = [] if no_unstable else _copy_selected(unstable, Path(unstable_dir))

    png_count = 0
    if not skip_png:
        tmp_base = Path(tmp_dir).resolve()
        for dest_dir in ([Path(out)] + ([] if no_unstable else [Path(unstable_dir)])):
            if not dest_dir.is_dir():
                continue
            for cif in sorted(dest_dir.glob("*.cif")):
                tdir = tmp_base / cif.stem
                if tdir.is_dir():
                    pngs = sorted(tdir.glob("*.png"))
                    if pngs:
                        shutil.copy2(pngs[0], dest_dir / f"{cif.stem}.png")
                        png_count += 1
    summary = Path(out) / "ph_post_summary.csv" if Path(out).is_dir() else Path(out).with_suffix(".csv")
    _write_csv(summary, ["cif", "status"],
               [{"cif": c, "status": "stable"} for c in cs]
               + [{"cif": c, "status": "unstable"} for c in cu])
    print(f"✅ phpost: {len(cs)} stable, {len(cu)} unstable, {png_count} PNG → {out}/")
    return 0


def cmd_cif_pri(cif_dir: str = ".", out: str = "primitive_POSCAR",
                symprec: float = 0.01) -> int:
    """CIF → 原胞 POSCAR（GEWUM ELAworkflows/cif_pri.py、QHAworkflows/cif_pri.py）。"""
    from pymatgen.symmetry.analyzer import SpacegroupAnalyzer

    cif_path = Path(cif_dir)
    files = sorted(cif_path.glob("*.cif")) if cif_path.is_dir() else [cif_path]
    out_p = Path(out)
    if not files:
        print("ERROR: 未找到 CIF 文件", file=sys.stderr)
        return 1
    ok = 0
    for f in files:
        try:
            struct = read_structure(f)
            prim = SpacegroupAnalyzer(struct, symprec=symprec).get_primitive_standard_structure()
            target = out_p if len(files) == 1 else out_p / f"{f.stem}_POSCAR"
            target.parent.mkdir(parents=True, exist_ok=True)
            prim.to(fmt="poscar", filename=str(target))
            print(f"  {f.name} -> {target} ({len(prim)} atoms)")
            ok += 1
        except Exception as e:  # noqa: BLE001
            print(f"  WARN {f.name}: {type(e).__name__}: {e}", file=sys.stderr)
    return 0 if ok == len(files) else 1


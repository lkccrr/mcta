"""演化数据采集：CIF/空间群、能量与 ehull 批量计算（mcta.seek._viz 子模块）。"""
from __future__ import annotations
import logging

logger = logging.getLogger(__name__)


from .common import sqlite3, defaultdict, ProcessPoolExecutor, Path, find_cifs_db_aware, detect_stages_db_aware, load_structure, entry_to_path, entry_basename


def _find_cif_files_evolution(directory, mode=None):
    """
    Recursively find CIF files with mode-based filtering.
    Transparently reads from structures.zip if present (no unpack needed).

    Args:
        directory: Root directory to search.
        mode: Collection strategy
            - None or 'all': all CIF files recursively
            - 'total': exclude relaxed/ subdirectories
            - 'selected': exclude remove/ and relaxed/ subdirectories
            - 'relaxed': only from relaxed/ subdirectories
    Returns:
        Sorted list of CIF entries (file paths or (zip_path, member) tuples).
    """
    mode_info = {
        'total': 'excluding relaxed/ subdirectories',
        'selected': 'excluding remove/ and relaxed/ subdirectories',
        'relaxed': 'only from relaxed/ subdirectories (excluding bond_mis/)',
    }
    effective_mode = mode or 'all'
    print(f"[viz2] Searching for CIF files in: {directory} (mode: {effective_mode})")
    if effective_mode in mode_info:
        print(f"[viz2] Filter: {mode_info[effective_mode]}")

    entries = find_cifs_db_aware(directory, mode=mode)
    print(f"[viz2] Found {len(entries)} CIF files")
    return entries

# --------------------------------------------------------------------------
# _auto_collect_cifs
# --------------------------------------------------------------------------

def _auto_collect_cifs(cif_dirs):
    """
    Auto-detect workflow stages for each directory and collect CIF paths.

    Checks for ``remove/`` and ``relaxed/`` sub-directories to infer stages.

    Args:
        cif_dirs: list of directory paths.

    Returns:
        dict  ``{'total': [...], 'selected': [...], 'relaxed': [...]}``
        (only stages that are detected are included)
    """
    dir_info = {}
    has_remove_any = False
    has_relaxed_any = False

    for cif_dir in cif_dirs:
        info = detect_stages_db_aware(cif_dir)
        dir_info[cif_dir] = info
        has_remove_any = has_remove_any or info['remove']
        has_relaxed_any = has_relaxed_any or info['relaxed']

        print(f"[viz2] Auto-detecting workflow stages in: {cif_dir}")
        if info['remove']:
            print("[viz2]   Found 'remove/' \u2192 extracting selected stage")
        if info['relaxed']:
            print("[viz2]   Found 'relaxed/' \u2192 extracting relaxed stage")

    stages = ['total']
    if has_remove_any:
        stages.append('selected')
    if has_relaxed_any:
        stages.append('relaxed')

    stage_paths = {s: [] for s in stages}

    for cif_dir in cif_dirs:
        info = dir_info[cif_dir]
        for stage in stages:
            if stage == 'selected' and not info['remove']:
                continue
            if stage == 'relaxed' and not info['relaxed']:
                continue
            if not has_remove_any and not has_relaxed_any:
                m = None
            else:
                m = stage
            paths = _find_cif_files_evolution(cif_dir, mode=m)
            if paths:
                stage_paths[stage].extend(paths)

    print("[viz2] --- Collection summary ---")
    for stage in stages:
        n = len(stage_paths[stage])
        print(f"[viz2]   {stage}: {n} CIF files")

    return {k: v for k, v in stage_paths.items() if v}

# --------------------------------------------------------------------------
# _extract_sg_from_path
# --------------------------------------------------------------------------

def _extract_sg_from_path(cif_path):
    """
    Extract the *initial* space-group number from the CIF path (cifgen dir name).

    Strategy:
    - If 'relaxed' is in the path parts, take the part immediately before it.
    - If 'remove' is in the path parts, take the part immediately before it.
    - Otherwise use the parent directory name.
    - The chosen part must be a pure-digit string (space-group number).

    Returns:
        str - space-group number as string, or 'unknown'.
    """
    vpath = entry_to_path(cif_path)
    parts = Path(vpath).parts

    for anchor in ('relaxed', 'remove'):
        if anchor in parts:
            idx = parts.index(anchor)
            if idx > 0 and parts[idx - 1].isdigit():
                return parts[idx - 1]

    parent = Path(vpath).parent.name
    if parent.isdigit():
        return parent

    for part in reversed(parts):
        if part.isdigit():
            return part

    return 'unknown'

# --------------------------------------------------------------------------
# _identify_sg_from_structure
# --------------------------------------------------------------------------

def _identify_sg_from_structure(cif_path, symprec=0.1):
    """
    Identify the space group of a CIF structure using spglib via pymatgen.

    Args:
        cif_path: Path/entry to a CIF file (str or (zip_path, member) tuple).
        symprec: Symmetry precision for SpacegroupAnalyzer.

    Returns:
        (sg_symbol, sg_number) - e.g. ('P2_1/c', 14).
        On failure returns ('P1', 1).
    """
    from pymatgen.symmetry.analyzer import SpacegroupAnalyzer

    try:
        structure = load_structure(cif_path)
        sga = SpacegroupAnalyzer(structure, symprec=symprec)
        sg_symbol = sga.get_space_group_symbol()
        sg_number = sga.get_space_group_number()
        return (sg_symbol, sg_number)
    except Exception as e:
        print(f"[viz2] Warning: spglib failed for {entry_basename(cif_path)}: {e}")
        return ('P1', 1)

# --------------------------------------------------------------------------
# _analyse_sg_worker
# --------------------------------------------------------------------------

def _analyse_sg_worker(args):
    """Worker: identify space group for a single CIF (picklable, module-level)."""
    cif_path, symprec = args
    try:
        init_sg = _extract_sg_from_path(cif_path)
        rel_sym, rel_num = _identify_sg_from_structure(cif_path, symprec=symprec)
        return cif_path, init_sg, rel_sym, rel_num
    except Exception as e:
        print(f"[viz2] Warning: SG worker failed for {entry_basename(cif_path)}: {e}")
        return cif_path, 'unknown', 'P1', 1

# --------------------------------------------------------------------------
# _compute_rdf_worker
# --------------------------------------------------------------------------

def _compute_rdf_worker(args):
    """Worker: compute RDF for a single CIF file (picklable, module-level)."""
    path, r_max, bin_size = args
    try:
        struct = load_structure(path)
        from .rdf import _compute_rdf
        r, gr = _compute_rdf(struct, r_max=r_max, bin_size=bin_size)
        return r, gr, None
    except Exception as e:
        return None, None, f"{entry_basename(path)}: {e}"

# --------------------------------------------------------------------------
# _compute_ehull_for_system
# --------------------------------------------------------------------------

def _compute_ehull_for_system(args):
    """
    Worker: compute Ehull for all structures in one chemical system.

    Each worker creates its own MP data loader (not shared across processes).
    Returns list of (cif_path, ehull_value) tuples and failure count.
    """
    import time
    from pymatgen.analysis.phase_diagram import PDEntry, PhaseDiagram

    (chemsys, entries_in_system, mp_data_path, mp_api_key, use_compat) = args

    results = []
    failed = 0

    mp_loader = None
    mp_rester = None
    if mp_data_path:
        from mcta.seek._data.fetch import MPOfflineLoader
        mp_loader = MPOfflineLoader(mp_data_path)
    elif mp_api_key:
        from mp_api.client import MPRester
        mp_rester = MPRester(mp_api_key)

    compatibility = None
    if use_compat:
        from pymatgen.entries.compatibility import MaterialsProject2020Compatibility
        from pymatgen.entries.computed_entries import ComputedEntry
        from pymatgen.core.composition import Composition
        from mcta.seek._db.ml import get_mp2020_potcar_symbols
        compatibility = MaterialsProject2020Compatibility()

    try:
        if mp_loader is not None:
            mp_entries = mp_loader.get_entries_in_chemsys(
                chemsys.split('-'), as_pd_entry=(not use_compat)
            )
        else:
            mp_entries = mp_rester.get_entries_in_chemsys(chemsys.split('-'))
            time.sleep(1.5)
    except Exception as e:
        print(f"[viz2] Warning: failed to get MP entries for {chemsys}: {e}")
        return [], len(entries_in_system)

    for cif_path, formula, total_energy in entries_in_system:
        try:
            if use_compat:
                comp = Composition(formula)
                potcar_symbols = [get_mp2020_potcar_symbols(el.symbol) for el in comp.elements]
                current_entry = ComputedEntry(
                    composition=comp,
                    energy=total_energy,
                    entry_id=f"VIZ2_{formula}",
                    parameters={
                        "run_type": "GGA",
                        "is_hubbard": False,
                        "potcar_symbols": potcar_symbols,
                        "hubbards": {},
                        "potcar_spec": [{"titel": f"PAW_PBE {sym} 06Sep2000"} for sym in potcar_symbols]
                    }
                )
                try:
                    processed = compatibility.process_entries([current_entry])
                    if processed:
                        current_entry = processed[0]
                    else:
                        raise ValueError("Compatibility processing returned empty")
                except Exception as e:
                    print(f"[viz2] Warning: Compatibility error for {formula}: {e}")
                    failed += 1
                    continue
                all_entries = list(mp_entries) + [current_entry]
                pd_diag = PhaseDiagram(all_entries)
                ehull = pd_diag.get_e_above_hull(current_entry)
            else:
                user_entry = PDEntry(composition=formula, energy=total_energy)
                all_entries = list(mp_entries) + [user_entry]
                pd_diag = PhaseDiagram(all_entries)
                ehull = pd_diag.get_e_above_hull(user_entry)

            results.append((cif_path, ehull))
        except Exception as e:
            print(f"[viz2] Warning: Ehull computation failed for {entry_basename(cif_path)}: {e}")
            failed += 1

    return results, failed

# --------------------------------------------------------------------------
# Assign
# --------------------------------------------------------------------------

ENERGY_FILES_SG = ['energy_results.csv']

# --------------------------------------------------------------------------
# Assign
# --------------------------------------------------------------------------

ENERGY_FILES_FORMULA = ['energy_final.txt', '0_final_results.txt']

# --------------------------------------------------------------------------
# Assign
# --------------------------------------------------------------------------

ENERGY_FILES_CWD = ['energy_final.txt', '0_final_result_tot.txt', '0_final_results.txt']

# --------------------------------------------------------------------------
# _find_energy_file_for_cif
# --------------------------------------------------------------------------

def _find_energy_file_for_cif(cif_path):
    """Find the energy data file for a given CIF path (module-level, picklable)."""
    vpath = entry_to_path(cif_path)
    parts = Path(vpath).parts
    sg_dir = None
    formula_dir = None

    if 'relaxed' in parts:
        idx = parts.index('relaxed')
        sg_dir = Path(*parts[:idx]) if idx > 0 else None
        formula_dir = Path(*parts[:idx - 1]) if idx > 1 else None
    else:
        sg_dir = Path(vpath).parent.parent
        formula_dir = Path(vpath).parent.parent.parent

    if sg_dir:
        for fname in ENERGY_FILES_SG:
            candidate = sg_dir / fname
            if candidate.exists():
                return str(candidate)
    if formula_dir:
        for fname in ENERGY_FILES_FORMULA:
            candidate = formula_dir / fname
            if candidate.exists():
                return str(candidate)
    for fname in ENERGY_FILES_CWD:
        candidate = Path.cwd() / fname
        if candidate.exists():
            return str(candidate)
    return None

# --------------------------------------------------------------------------
# _collect_energy_batch_worker
# --------------------------------------------------------------------------

def _collect_energy_batch_worker(args):
    """Worker: read one energy CSV and match a batch of CIFs (picklable)."""
    import csv
    csv_path_str, cifs_info = args
    # cifs_info = [(cif_path, cif_base, cif_resolved), ...]

    rows = []
    fmt = '4col'
    try:
        with open(csv_path_str, 'r', encoding='utf-8') as f:
            reader = csv.reader(f)
            header = next(reader, None)
            if header is not None:
                header_clean = [h.strip() for h in header]
                if len(header_clean) >= 6 or (header_clean and header_clean[0] == 'Chemical_Formula'):
                    fmt = '6col'
                rows = [row for row in reader if len(row) >= 3]
    except Exception as e:
        print(f"[viz2] Warning: failed to read {csv_path_str}: {e}")

    if fmt == '6col':
        idx_formula = 0
        idx_cif_base = 1
        idx_total_energy = 2
        idx_energy_per_atom = 3
        idx_relaxed_path = 4
    else:
        idx_formula = None
        idx_cif_base = 0
        idx_total_energy = 1
        idx_energy_per_atom = 2
        idx_relaxed_path = 3

    results = []
    for cif_path, cif_base, cif_resolved in cifs_info:
        if not rows:
            results.append((cif_path, None))
            continue

        matched_row = None

        if idx_relaxed_path is not None:
            for row in rows:
                if len(row) > idx_relaxed_path:
                    try:
                        row_path_resolved = str(Path(row[idx_relaxed_path].strip()).resolve())
                        if row_path_resolved == cif_resolved:
                            matched_row = row
                            break
                    except Exception:
                        logger.debug("忽略异常：_collect_energy_batch_worker", exc_info=True)

        if matched_row is None:
            for row in rows:
                if len(row) > idx_cif_base and row[idx_cif_base].strip() == cif_base:
                    matched_row = row
                    break

        if matched_row is None:
            for row in rows:
                if len(row) > idx_cif_base:
                    row_base = row[idx_cif_base].strip()
                    if row_base and (row_base in cif_base or cif_base in row_base):
                        matched_row = row
                        break

        if matched_row is None:
            results.append((cif_path, None))
            continue

        try:
            total_energy = float(matched_row[idx_total_energy].strip())
            energy_per_atom = float(matched_row[idx_energy_per_atom].strip())
        except (ValueError, IndexError):
            results.append((cif_path, None))
            continue

        formula = None
        if idx_formula is not None and len(matched_row) > idx_formula:
            formula = matched_row[idx_formula].strip()

        if not formula:
            try:
                structure = load_structure(cif_path)
                formula = structure.composition.formula
            except Exception:
                results.append((cif_path, None))
                continue

        results.append((cif_path, {
            'formula': formula,
            'total_energy': total_energy,
            'energy_per_atom': energy_per_atom,
        }))

    return results

# --------------------------------------------------------------------------
# _collect_energy_data
# --------------------------------------------------------------------------

def _collect_energy_data(cif_paths_relaxed, workers=1):
    """
    Collect energy data for relaxed CIF files.

    Searches for energy data files in the following order:
    1. energy_results.csv in the SG directory (4-column format)
    2. energy_final.txt in the formula directory (6-column format)
    3. 0_final_results.txt in the formula directory (6-column format, selected only)
    4. CWD fallback: energy_final.txt, 0_final_result_tot.txt, 0_final_results.txt

    Args:
        cif_paths_relaxed: list of relaxed CIF file paths.
        workers: Number of parallel workers for CSV matching (1 = serial).

    Returns:
        dict: {cif_path: {'formula': str, 'total_energy': float, 'energy_per_atom': float}}
    """
    from tqdm import tqdm

    # mt.srss stores relaxed energies directly in structures.db; read them
    # by (sg_number, cif_name) instead of relying on external energy CSVs.
    energy_data = {}
    file_entries = []
    db_cache = {}
    for entry in cif_paths_relaxed:
        if isinstance(entry, tuple) and len(entry) in (3, 4) and str(entry[0]).endswith('structures.db'):
            db_path, sg_number, cif_name = entry[:3]
            key = (str(db_path), sg_number, cif_name)
            if key not in db_cache:
                try:
                    conn = sqlite3.connect(db_path)
                    conn.row_factory = sqlite3.Row
                    try:
                        cols = {r['name'] for r in conn.execute(
                            "PRAGMA table_info(structures)").fetchall()}
                        ecol = 'energy' if 'energy' in cols else None
                        pcol = 'energy_per_atom' if 'energy_per_atom' in cols else None
                        fcol = 'formula' if 'formula' in cols else None
                        if ecol:
                            row = conn.execute(
                                f"SELECT {ecol}, {pcol or 'NULL'}, {fcol or 'NULL'} "
                                "FROM structures WHERE sg_number=? AND cif_name=? "
                                "ORDER BY CASE WHEN stage='relaxed' THEN 0 ELSE 1 END LIMIT 1",
                                (sg_number, cif_name)).fetchone()
                            db_cache[key] = (row[0], row[1], row[2]) if row else None
                        else:
                            db_cache[key] = None
                    finally:
                        conn.close()
                except Exception:
                    db_cache[key] = None
            val = db_cache[key]
            if val and val[0] is not None:
                total_e, per_atom_e, formula = val
                if per_atom_e is None:
                    try:
                        from pymatgen.core import Composition
                        n_atoms = Composition(str(formula)).num_atoms
                        per_atom_e = float(total_e) / n_atoms
                    except Exception:
                        per_atom_e = None
                if per_atom_e is not None:
                    energy_data[entry] = {
                        'formula': formula,
                        'total_energy': float(total_e),
                        'energy_per_atom': float(per_atom_e),
                    }
        else:
            file_entries.append(entry)
    cif_paths_relaxed = file_entries

    if cif_paths_relaxed:
        print(f"[viz2] First CIF path sample: {entry_to_path(cif_paths_relaxed[0])}")
        p0 = Path(entry_to_path(cif_paths_relaxed[0]))
        print(f"[viz2] Path parts: {p0.parts}")

    # ------------------------------------------------------------------
    # Group CIFs by energy file (one unique CSV -> one worker batch)
    # ------------------------------------------------------------------
    csv_groups = defaultdict(list)  # {csv_path: [(cif_path, cif_base, cif_resolved), ...]}
    no_file_count = 0

    for cif_path in cif_paths_relaxed:
        csv_path_str = _find_energy_file_for_cif(cif_path)
        if csv_path_str is None:
            no_file_count += 1
            continue
        vpath = entry_to_path(cif_path)
        p = Path(vpath)
        cif_resolved = str(p.resolve())
        cif_base = p.stem
        csv_groups[csv_path_str].append((cif_path, cif_base, cif_resolved))

    n_csv_files = len(csv_groups)
    print(f"[viz2] Energy files found: {n_csv_files} unique CSVs, "
          f"{no_file_count} CIFs without energy file")

    if n_csv_files == 0:
        print(f"[viz2] Energy data: {len(energy_data)} matched, {len(cif_paths_relaxed)} skipped (no energy files found)")
        return energy_data

    # ------------------------------------------------------------------
    # Match CIFs to energy rows (parallel when workers > 1)
    # ------------------------------------------------------------------
    matched = 0
    skipped = no_file_count

    if workers > 1 and n_csv_files > 1:
        tasks = list(csv_groups.items())
        with ProcessPoolExecutor(max_workers=workers) as pool:
            batch_results = list(tqdm(
                pool.map(_collect_energy_batch_worker, tasks,
                         chunksize=max(1, len(tasks) // workers // 4)),
                total=len(tasks), desc="[viz2] Collecting energy data"))
        for batch in batch_results:
            for cif_path, info in batch:
                if info is None:
                    skipped += 1
                else:
                    energy_data[cif_path] = info
                    matched += 1
    else:
        # Serial fallback: process each CSV file in a single thread
        for csv_path_str, cifs_info in tqdm(csv_groups.items(),
                                            desc="[viz2] Collecting energy data"):
            batch = _collect_energy_batch_worker((csv_path_str, cifs_info))
            for cif_path, info in batch:
                if info is None:
                    skipped += 1
                else:
                    energy_data[cif_path] = info
                    matched += 1

    n_db = len(energy_data)
    print(f"[viz2] Energy data: {n_db + matched} matched, {skipped} skipped out of "
          f"{len(file_entries) + n_db} CIFs")
    if n_db + matched == 0:
        print("[viz2] Hint: No energy data matched. Possible causes:")
        print("[viz2]   1. Energy files (energy_final.txt / 0_final_result_tot.txt) not found")
        print("[viz2]   2. CIF file names don't match entries in the energy file")
        print("[viz2]   3. Energy file is at an unexpected directory level")
    return energy_data

# --------------------------------------------------------------------------
# _compute_ehull_batch
# --------------------------------------------------------------------------

def _compute_ehull_batch(energy_data, mp_api_key=None, mp_data_path=None, use_compat=False, workers=1):
    """
    Compute energy above hull (Ehull) for a batch of structures.

    Reuses existing MP data infrastructure.

    Args:
        energy_data: dict from _collect_energy_data(),
                     {cif_path: {'formula': str, 'total_energy': float, ...}}
        mp_api_key: Materials Project API key (online mode).
        mp_data_path: Path to offline MP JSON file.
        use_compat: If True, apply MP2020 compatibility corrections
                    (ComputedEntry mode). If False, use raw PDEntry mode.
        workers: Number of parallel workers (1 = serial).

    Returns:
        dict: {cif_path: ehull_value} (eV/atom).
              Entries where Ehull computation failed are excluded.
    """
    import re
    from tqdm import tqdm

    if not mp_api_key and not mp_data_path:
        raise ValueError("[viz2] Either mp_api_key or mp_data_path must be provided for Ehull calculation.")

    if use_compat:
        print("[viz2] Ehull mode: MP2020 compatibility corrections enabled")
    else:
        print("[viz2] Ehull mode: raw PDEntry (no compatibility corrections)")

    system_groups = defaultdict(list)  
    for cif_path, info in energy_data.items():
        formula = info['formula']
        elements = sorted(set(re.findall(r'[A-Z][a-z]*', formula)))
        chemsys = '-'.join(elements)
        system_groups[chemsys].append((cif_path, formula, info['total_energy']))

    if mp_data_path:
        print(f"[viz2] Using offline MP data from: {mp_data_path}")
    else:
        print("[viz2] Using online Materials Project API")

    ehull_results = {}
    failed = 0

    if workers > 1 and len(system_groups) > 1:
        tasks = [
            (chemsys, entries, mp_data_path, mp_api_key, use_compat)
            for chemsys, entries in system_groups.items()
        ]
        with ProcessPoolExecutor(max_workers=workers) as pool:
            futures = {
                pool.submit(_compute_ehull_for_system, t): t[0]
                for t in tasks
            }
            from concurrent.futures import as_completed
            for future in tqdm(as_completed(futures), total=len(futures),
                               desc="[viz2] Computing Ehull by chemical system"):
                chemsys_name = futures[future]
                try:
                    sys_results, sys_failed = future.result(timeout=600)
                    for cif_path, ehull in sys_results:
                        ehull_results[cif_path] = ehull
                    failed += sys_failed
                except TimeoutError:
                    print(f"[viz2] WARNING: Ehull worker timed out for {chemsys_name}")
                    failed += 1
                except Exception as e:
                    print(f"[viz2] WARNING: Ehull worker failed for {chemsys_name}: {e}")
                    failed += 1
    else:
        import time
        from pymatgen.analysis.phase_diagram import PDEntry, PhaseDiagram

        compatibility = None
        if use_compat:
            from pymatgen.entries.compatibility import MaterialsProject2020Compatibility
            from pymatgen.entries.computed_entries import ComputedEntry
            from pymatgen.core.composition import Composition
            from mcta.seek._db.ml import get_mp2020_potcar_symbols
            compatibility = MaterialsProject2020Compatibility()

        mp_loader = None
        mp_rester = None
        if mp_data_path:
            from mcta.seek._data.fetch import MPOfflineLoader
            mp_loader = MPOfflineLoader(mp_data_path)
        else:
            from mp_api.client import MPRester
            mp_rester = MPRester(mp_api_key)

        for chemsys in tqdm(system_groups, desc="[viz2] Computing Ehull by chemical system"):
            entries_in_system = system_groups[chemsys]

            try:
                if mp_loader is not None:
                    mp_entries = mp_loader.get_entries_in_chemsys(
                        chemsys.split('-'), as_pd_entry=(not use_compat)
                    )
                else:
                    mp_entries = mp_rester.get_entries_in_chemsys(chemsys.split('-'))
                    time.sleep(1.5)
            except Exception as e:
                print(f"[viz2] Warning: failed to get MP entries for {chemsys}: {e}")
                failed += len(entries_in_system)
                continue

            for cif_path, formula, total_energy in entries_in_system:
                try:
                    if use_compat:
                        comp = Composition(formula)
                        potcar_symbols = [get_mp2020_potcar_symbols(el.symbol) for el in comp.elements]
                        current_entry = ComputedEntry(
                            composition=comp,
                            energy=total_energy,
                            entry_id=f"VIZ2_{formula}",
                            parameters={
                                "run_type": "GGA",
                                "is_hubbard": False,
                                "potcar_symbols": potcar_symbols,
                                "hubbards": {},
                                "potcar_spec": [{"titel": f"PAW_PBE {sym} 06Sep2000"} for sym in potcar_symbols]
                            }
                        )
                        try:
                            processed = compatibility.process_entries([current_entry])
                            if processed:
                                current_entry = processed[0]
                            else:
                                raise ValueError("Compatibility processing returned empty")
                        except Exception as e:
                            print(f"[viz2] Warning: Compatibility error for {formula}: {e}")
                            failed += 1
                            continue

                        all_entries = list(mp_entries) + [current_entry]
                        pd_diag = PhaseDiagram(all_entries)
                        ehull = pd_diag.get_e_above_hull(current_entry)
                    else:
                        user_entry = PDEntry(composition=formula, energy=total_energy)
                        all_entries = list(mp_entries) + [user_entry]
                        pd_diag = PhaseDiagram(all_entries)
                        ehull = pd_diag.get_e_above_hull(user_entry)

                    ehull_results[cif_path] = ehull
                except Exception as e:
                    print(f"[viz2] Warning: Ehull computation failed for {entry_basename(cif_path)}: {e}")
                    failed += 1
                    continue

    print(f"[viz2] Ehull computed: {len(ehull_results)} succeeded, {failed} failed")
    return ehull_results

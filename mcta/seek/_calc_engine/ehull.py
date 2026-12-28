"""形成能 / 凸包计算（ehull）与相图绘制（phase_diagram）。
由原 ehull.py / phase_diagram.py 合并而来。
"""

import logging
import re
from pymatgen.analysis.phase_diagram import PDEntry, PhaseDiagram
from pymatgen.entries.compatibility import MaterialsProject2020Compatibility
from pymatgen.entries.computed_entries import ComputedEntry
from pymatgen.core.composition import Composition
import pandas as pd
import numpy as np
from collections import defaultdict
import warnings
import argparse
import time
import os
import json
import hashlib
import sys
import matplotlib.pyplot as plt
from mcta import apply_plot_style, resol


# --------------------------------------------------------------------------
# Expr
# --------------------------------------------------------------------------

warnings.filterwarnings("ignore", category=UserWarning, module='mp_api.client.core.client')

# --------------------------------------------------------------------------
# Expr
# --------------------------------------------------------------------------

# 日志配置延迟到 ehull_main()：导入本模块（如 -h / 其他命令）不应在 cwd 创建 process.log

# --------------------------------------------------------------------------
# Assign
# --------------------------------------------------------------------------

POTCAR_MAP = {
    "Ac": "Ac", "Ag": "Ag", "Al": "Al", "Am": "Am", "Ar": "Ar", 
    "As": "As", "At": "At", "Au": "Au", "B": "B", "Ba": "Ba_sv", 
    "Be": "Be_sv", "Bi": "Bi", "Br": "Br", "C": "C", "Ca": "Ca_sv", 
    "Cd": "Cd", "Ce": "Ce", "Cf": "Cf", "Cl": "Cl", "Cm": "Cm", 
    "Co": "Co", "Cr": "Cr_pv", "Cs": "Cs_sv", "Cu": "Cu_pv", 
    "Dy": "Dy_3", "Er": "Er_3", "Eu": "Eu", "F": "F", "Fe": "Fe_pv", 
    "Fr": "Fr_sv", "Ga": "Ga_d", "Gd": "Gd", "Ge": "Ge_d", "H": "H", 
    "He": "He", "Hf": "Hf_pv", "Hg": "Hg", "Ho": "Ho_3", "I": "I", 
    "In": "In_d", "Ir": "Ir", "K": "K_sv", "Kr": "Kr", "La": "La", 
    "Li": "Li_sv", "Lu": "Lu_3", "Mg": "Mg_pv", "Mn": "Mn_pv", 
    "Mo": "Mo_pv", "N": "N", "Na": "Na_pv", "Nb": "Nb_pv", 
    "Nd": "Nd_3", "Ne": "Ne", "Ni": "Ni_pv", "Np": "Np", "O": "O", 
    "Os": "Os_pv", "P": "P", "Pa": "Pa", "Pb": "Pb_d", "Pd": "Pd", 
    "Pm": "Pm_3", "Po": "Po", "Pr": "Pr_3", "Pt": "Pt", "Pu": "Pu", 
    "Ra": "Ra_sv", "Rb": "Rb_sv", "Re": "Re_pv", "Rh": "Rh_pv", 
    "Rn": "Rn", "Ru": "Ru_pv", "S": "S", "Sb": "Sb", "Sc": "Sc_sv", 
    "Se": "Se", "Si": "Si", "Sm": "Sm_3", "Sn": "Sn_d", "Sr": "Sr_sv", 
    "Ta": "Ta_pv", "Tb": "Tb_3", "Tc": "Tc_pv", "Te": "Te", "Th": "Th", 
    "Ti": "Ti_pv", "Tl": "Tl_d", "Tm": "Tm_3", "U": "U", "V": "V_pv", 
    "W": "W_pv", "Xe": "Xe", "Y": "Y_sv", "Yb": "Yb_3", "Zn": "Zn", 
    "Zr": "Zr_sv"
}

# --------------------------------------------------------------------------
# get_mp2020_potcar_symbols
# --------------------------------------------------------------------------

def get_mp2020_potcar_symbols(element):
    """Get MP2020-compatible POTCAR symbol for an element"""
    return POTCAR_MAP.get(element, element)

# --------------------------------------------------------------------------
# get_above_hull_and_formation_energy
# --------------------------------------------------------------------------

def get_above_hull_and_formation_energy(file_path, mp_api_key=None, mp_data_path=None, use_compatibility=True):
    """
    Calculate energy above hull and formation energy for compounds.
    
    Args:
        file_path: Path to CSV file with formula and energy columns
        mp_api_key: Materials Project API key (for online mode)
        mp_data_path: Path to offline MP JSON file (for offline mode)
        use_compatibility: If True, use ComputedEntry + MP2020Compatibility corrections.
                          If False, use PDEntry with raw energies (no corrections).
        
    Note:
        Either mp_api_key or mp_data_path must be provided.
        If mp_data_path is provided, offline mode is used.
    
    Returns:
        DataFrame with added formation_energy_per_atom, e_above_hull columns
        (plus energy_correction and status columns when use_compatibility=True)
    """
    if not mp_api_key and not mp_data_path:
        raise ValueError("Either mp_api_key or mp_data_path must be provided")
    
    use_offline = mp_data_path is not None
    
    if use_compatibility:
        try:
            data = pd.read_csv(file_path, header=0)
            formulas = data['Chemical_Formula'].tolist()
            total_energies = data['Total_Energy_eV'].tolist()
            total_rows = len(data)
            logging.info(f"Loaded {total_rows} compounds from {file_path}")
        except Exception as e:
            logging.error(f"Loading error: {e}")
            raise
    else:
        try:
            data = pd.read_csv(file_path, sep=',')
            formulas = data.iloc[:, 0].tolist()
            total_energies = data.iloc[:, 2].tolist()
            total_rows = len(data)
            logging.info(f"Loaded {total_rows} compounds from {file_path} (no-compat mode)")
        except Exception as e:
            logging.error(f"Loading error: {e}")
            raise

    formation_energies = [np.nan] * total_rows
    e_above_hulls = [np.nan] * total_rows

    if use_compatibility:
        correction_values = [np.nan] * total_rows
        status_messages = [""] * total_rows

    unique_formulas = set(formulas)
    element_systems = defaultdict(list)
    for formula in unique_formulas:
        try:
            if use_compatibility:
                comp = Composition(formula)
                elements = sorted([el.symbol for el in comp.elements])
            else:
                elements = sorted(set(re.findall(r'[A-Z][a-z]*', formula)))
            element_system = '-'.join(elements)
            element_systems[element_system].append(formula)
        except Exception as e:
            logging.warning(f"Failed to parse unique formula {formula}: {e}")
            continue

    mp_entries_cache = {}

    if use_compatibility:
        compatibility = MaterialsProject2020Compatibility()
    
    if use_offline:
        logging.info("Using offline mode with local MP data")
        from mcta.seek._data.fetch import MPOfflineLoader
        loader = MPOfflineLoader(mp_data_path)
        
        for element_system in element_systems.keys():
            logging.info(f"Loading entries for: {element_system}")
            try:
                if use_compatibility:
                    # Load with uncorrected energy so all MP entries pass through
                    # the SAME MP2020Compatibility pipeline as user entries
                    entries = loader.get_entries_in_chemsys(
                        element_system.split('-'), as_pd_entry=False, use_uncorrected=True
                    )
                    # Add potcar_symbols derived from composition elements
                    for entry in entries:
                        if isinstance(entry, ComputedEntry) and '_mp_elements' in entry.data:
                            elements = entry.data.pop('_mp_elements')
                            entry.parameters['run_type'] = 'GGA'
                            entry.parameters['is_hubbard'] = False
                            entry.parameters['hubbards'] = {}
                            entry.parameters['potcar_symbols'] = [
                                get_mp2020_potcar_symbols(el) for el in elements
                            ]
                            entry.parameters['potcar_spec'] = [
                                {"titel": f"PAW_PBE {get_mp2020_potcar_symbols(el)} 06Sep2000"}
                                for el in elements
                            ]
                    # Run MP entries through the same compatibility pipeline
                    processed_mp = compatibility.process_entries(entries)
                    if processed_mp:
                        entries = processed_mp
                    else:
                        logging.warning(
                            f"Compatibility processing returned empty for {element_system}, "
                            f"using uncorrected entries"
                        )
                else:
                    entries = loader.get_entries_in_chemsys(element_system.split('-'), as_pd_entry=True)
                mp_entries_cache[element_system] = entries
                logging.info(f"Found {len(entries)} entries for {element_system}")
            except Exception as e:
                logging.error(f"Error loading {element_system}: {e}")
                mp_entries_cache[element_system] = []
    else:
        logging.info("Using online mode with MP API")
        if use_compatibility:
            from mp_api.client import MPRester
            
            with MPRester(mp_api_key) as mpr:
                for element_system in element_systems.keys():
                    logging.info(f"Fetching: {element_system}")
                    try:
                        entries = mpr.get_entries_in_chemsys(element_system.split('-'))
                        processed_entries = []
                        for entry in entries:
                            if hasattr(entry, 'parameters') and 'potcar_symbols' in entry.parameters:
                                processed_entries.append(entry)
                            else:
                                try:
                                    new_entry = ComputedEntry(
                                        composition=entry.composition,
                                        energy=entry.energy,
                                        entry_id=entry.entry_id,
                                        parameters=getattr(entry, 'parameters', {})
                                    )
                                    processed_entries.append(new_entry)
                                except Exception:
                                    processed_entries.append(entry)
                        mp_entries_cache[element_system] = processed_entries
                        logging.info(f"Found {len(processed_entries)} entries for {element_system}")
                        time.sleep(1.5)
                    except Exception as e:
                        logging.error(f"Error fetching {element_system}: {e}")
                        mp_entries_cache[element_system] = []
        else:
            from mp_api.client import MPRester
            
            with MPRester(mp_api_key) as mpr:
                for element_system in element_systems.keys():
                    logging.info(f"Fetching MP entries for system: {element_system}")
                    try:
                        entries = mpr.get_entries_in_chemsys(element_system)
                        mp_entries_cache[element_system] = entries
                        logging.info(f"Found {len(entries)} MP entries for {element_system}")
                        time.sleep(1.5)
                    except Exception as e:
                        logging.error(f"Error fetching {element_system}: {e}")
                        mp_entries_cache[element_system] = []

    for idx, (formula, total_energy) in enumerate(zip(formulas, total_energies)):
        try:
            if use_compatibility:
                comp = Composition(formula)
                elements = sorted([el.symbol for el in comp.elements])
            else:
                elements = sorted(set(re.findall(r'[A-Z][a-z]*', formula)))
            element_system = '-'.join(elements)

            base_entries = mp_entries_cache.get(element_system, [])
            if not base_entries:
                if use_compatibility:
                    status_messages[idx] = f"No MP data for system: {element_system}"
                logging.warning(f"No MP data for system: {element_system}")
                continue

            if use_compatibility:
                potcar_symbols = [get_mp2020_potcar_symbols(el.symbol) for el in comp.elements]
                current_entry = ComputedEntry(
                    composition=comp,
                    energy=total_energy,
                    entry_id=f"CUSTOM_{idx}_{formula}",
                    parameters={
                        "run_type": "GGA",
                        "is_hubbard": False,
                        "potcar_symbols": potcar_symbols,
                        "hubbards": {},
                        "potcar_spec": [{"titel": f"PAW_PBE {sym} 06Sep2000"} for sym in potcar_symbols]
                    }
                )

                try:
                    adjustments = compatibility.get_adjustments(current_entry)
                    total_correction = sum(adj.value for adj in adjustments) if adjustments else 0.0
                    correction_values[idx] = total_correction

                    processed_entries = compatibility.process_entries([current_entry])
                    if processed_entries:
                        current_entry = processed_entries[0]
                    else:
                        raise ValueError("Compatibility processing returned empty list")
                except Exception as e:
                    status_messages[idx] = f"Compatibility error: {e}"
                    logging.warning(f"Compatibility error for {formula} (row {idx}): {e}")
                    continue
            else:
                current_entry = PDEntry(composition=formula, energy=total_energy)

            all_entries = base_entries + [current_entry]
            pd_calc = PhaseDiagram(all_entries)
            formation_energy = pd_calc.get_form_energy_per_atom(current_entry)
            e_above_hull = pd_calc.get_e_above_hull(current_entry)

            formation_energies[idx] = formation_energy
            e_above_hulls[idx] = e_above_hull

            if use_compatibility:
                status_messages[idx] = "Success"
                logging.info(f"Row {idx} {formula}: FE={formation_energy:.6f}, EH={e_above_hull:.6f}, corr={total_correction:.6f}")
            else:
                logging.info(
                    f"{formula}: Formation energy = {formation_energy:.4f} eV/atom, "
                    f"E_above_hull = {e_above_hull:.4f} eV/atom"
                )

        except Exception as e:
            if use_compatibility:
                status_messages[idx] = f"Processing error: {e}"
            logging.exception(f"Error at row {idx} ({formula}): {e}")

    data['formation_energy_per_atom'] = formation_energies
    data['e_above_hull'] = e_above_hulls

    if use_compatibility:
        data['energy_correction'] = correction_values
        data['status'] = status_messages

    return data

# --------------------------------------------------------------------------
# load_element_references_from_dir
# --------------------------------------------------------------------------

def load_element_references_from_dir(element_dir, needed_elements,
                                     calculator=None, model=None, device="cpu"):
    """Relax user-provided elemental CIFs with uMLIP for hull references.

    For each element symbol in *needed_elements*, look for
    ``<element_dir>/<Symbol>.cif``. When present, relax it with the uMLIP
    (atoms + cell) and build a single-atom PDEntry from the resulting
    energy-per-atom. This lets a user override the default MP DFT elemental
    references so formation energies are computed on a fully uMLIP-consistent
    basis.

    Args:
        element_dir: directory holding per-element CIFs (e.g. ./element).
        needed_elements: iterable of element symbols required by the inputs.

    Returns:
        dict mapping element symbol -> PDEntry (only for CIFs found & relaxed).

    Caching:
        Relaxed energies are cached in ``<element_dir>/.element_energy_cache.json``
        keyed by element, guarded by the CIF content SHA-1 and the relax
        parameter signature. On subsequent rounds an unchanged CIF is served
        from cache (no re-relaxation). Editing/replacing the CIF invalidates it.
    """
    refs = {}
    if not element_dir or not os.path.isdir(element_dir):
        return refs

    try:
        from mcta.seek._calc_engine.relax import optimize_from_content
    except Exception as e:
        logging.warning(f"[self-hull] uMLIP relaxation unavailable, "
                        f"cannot load ./element references: {e}")
        return refs

    # Cross-round cache: avoid re-relaxing unchanged element CIFs. The signature
    # ties a cached energy to both the CIF content and the relax parameters, so
    # any change to either transparently forces a recompute.
    _RELAX_PARAMS_SIG = (
        f"calc={calculator or 'default'}|model={model or ''}|"
        f"device={device or 'cpu'}|mode2_fmax0.05_max200"
    )
    cache_path = os.path.join(element_dir, ".element_energy_cache.json")
    cache = {}
    try:
        if os.path.isfile(cache_path):
            with open(cache_path, 'r', encoding='utf-8') as fh:
                loaded = json.load(fh)
            if isinstance(loaded, dict):
                cache = loaded
    except Exception as e:
        logging.warning(f"[self-hull] Ignoring unreadable element cache "
                        f"{cache_path}: {e}")
        cache = {}

    cache_dirty = False
    for element in sorted(set(needed_elements)):
        cif_path = os.path.join(element_dir, f"{element}.cif")
        if not os.path.isfile(cif_path):
            continue
        try:
            with open(cif_path, 'r', encoding='utf-8') as fh:
                cif_text = fh.read()
            cif_sha1 = hashlib.sha1(cif_text.encode('utf-8')).hexdigest()

            cached = cache.get(element)
            if (isinstance(cached, dict)
                    and cached.get('cif_sha1') == cif_sha1
                    and cached.get('params') == _RELAX_PARAMS_SIG
                    and 'energy_per_atom' in cached):
                energy_per_atom = float(cached['energy_per_atom'])
                refs[element] = PDEntry(
                    composition=Composition(element),
                    energy=energy_per_atom,
                    name=f"USER_ELEM_{element}",
                )
                logging.info(f"[self-hull] Element reference {element}: "
                             f"{energy_per_atom:.4f} eV/atom (cache hit)")
                continue

            _, _energy, energy_per_atom, _ = optimize_from_content(
                cif_text, f"element_{element}", mode=2, fmax=0.05, max_steps=200,
                calculator=calculator, model=model, device=device or "cpu"
            )
            energy_per_atom = float(energy_per_atom)
            refs[element] = PDEntry(
                composition=Composition(element),
                energy=energy_per_atom,
                name=f"USER_ELEM_{element}",
            )
            cache[element] = {
                'energy_per_atom': energy_per_atom,
                'cif_sha1': cif_sha1,
                'params': _RELAX_PARAMS_SIG,
            }
            cache_dirty = True
            logging.info(f"[self-hull] Element reference {element}: "
                         f"{energy_per_atom:.4f} eV/atom (user CIF + uMLIP)")
        except Exception as e:
            logging.warning(f"[self-hull] Failed to relax element CIF "
                            f"{cif_path}: {e}")

    if cache_dirty:
        try:
            tmp_path = cache_path + ".tmp"
            with open(tmp_path, 'w', encoding='utf-8') as fh:
                json.dump(cache, fh, indent=2, sort_keys=True)
            os.replace(tmp_path, cache_path)
        except Exception as e:
            logging.warning(f"[self-hull] Failed to write element cache "
                            f"{cache_path}: {e}")

    return refs

# --------------------------------------------------------------------------
# get_self_hull
# --------------------------------------------------------------------------

def get_self_hull(file_path, mp_data_path=None, use_compatibility=False,
                  element_dir=None, calculator=None, model=None, device="cpu"):
    """
    Calculate formation energy and e_above_hull using ONLY self-computed structures.
    
    Unlike the standard function that mixes MP structures into the convex hull,
    this mode builds the hull exclusively from the input structures plus
    elemental reference energies (from MP offline data for proper formation
    energy definition).
    
    This is designed for COMP iterative workflows where mixing uMLIP-level
    structures with DFT-level MP data creates an unfair comparison.
    
    Args:
        file_path: Path to CSV with Chemical_Formula, Energy_per_Atom_eV, Total_Energy_eV columns
                   (or any 3-column format: formula, energy_per_atom, total_energy)
        mp_data_path: Path to offline MP JSON file (for elemental reference energies only).
                      If None, elemental references are derived from the input data itself.
        use_compatibility: If True, apply MP2020 corrections to user entries.
                          Elemental references from MP remain as PDEntry (already in MP framework).
        element_dir: Optional directory with per-element CIFs (<Symbol>.cif).
                     When present, each element's reference energy is computed
                     by relaxing the user CIF with uMLIP (highest priority);
                     elements not found here fall back to MP offline data.
    
    Returns:
        DataFrame with added formation_energy_per_atom and e_above_hull columns
    """
    try:
        data = pd.read_csv(file_path, sep=',')
        if 'Chemical_Formula' in data.columns and 'Total_Energy_eV' in data.columns:
            formulas = data['Chemical_Formula'].tolist()
            total_energies = data['Total_Energy_eV'].tolist()
        else:
            formulas = data.iloc[:, 0].tolist()
            total_energies = data.iloc[:, 2].tolist()
        total_rows = len(data)
        logging.info(f"[self-hull] Loaded {total_rows} compounds from {file_path}")
    except Exception as e:
        logging.error(f"[self-hull] Loading error: {e}")
        raise

    if use_compatibility:
        compatibility = MaterialsProject2020Compatibility()

    all_entries = []
    entry_indices = []  
    for idx, (formula, energy) in enumerate(zip(formulas, total_energies)):
        try:
            if use_compatibility:
                comp = Composition(formula)
                potcar_symbols = [get_mp2020_potcar_symbols(el.symbol) for el in comp.elements]
                entry = ComputedEntry(
                    composition=comp,
                    energy=float(energy),
                    entry_id=f"SELF_{idx}_{formula}",
                    parameters={
                        "run_type": "GGA",
                        "is_hubbard": False,
                        "potcar_symbols": potcar_symbols,
                        "hubbards": {},
                        "potcar_spec": [{"titel": f"PAW_PBE {sym} 06Sep2000"} for sym in potcar_symbols]
                    }
                )
                processed = compatibility.process_entries([entry])
                if processed:
                    entry = processed[0]
                else:
                    logging.warning(f"[self-hull] Compatibility processing failed for row {idx} ({formula}), using raw energy")
                    entry = PDEntry(composition=formula, energy=float(energy),
                                    name=f"SELF_{idx}_{formula}")
            else:
                entry = PDEntry(composition=formula, energy=float(energy),
                                name=f"SELF_{idx}_{formula}")
            all_entries.append(entry)
            entry_indices.append(idx)
        except Exception as e:
            logging.warning(f"[self-hull] Failed to create entry for row {idx} ({formula}): {e}")

    # Collect all elements present in the input compositions.
    all_elements = set()
    for formula in formulas:
        try:
            comp = Composition(formula)
            for el in comp.elements:
                all_elements.add(el.symbol)
        except Exception:
            continue

    # Layered elemental reference resolution:
    #   (1) user-provided ./element/<X>.cif relaxed with uMLIP (highest priority)
    #   (2) fall back to MP offline DFT elemental energy
    user_refs = load_element_references_from_dir(
        element_dir, all_elements, calculator=calculator, model=model,
        device=device or "cpu")

    loader = None
    if mp_data_path is not None:
        from mcta.seek._data.fetch import MPOfflineLoader
        loader = MPOfflineLoader(mp_data_path)

    for element in all_elements:
        if element in user_refs:
            all_entries.append(user_refs[element])
            continue
        if loader is not None:
            try:
                ref_entries = loader.get_entries_in_chemsys([element], as_pd_entry=True)
                for ref_entry in ref_entries:
                    ref_comp = Composition(ref_entry.composition)
                    if len(ref_comp.elements) == 1:
                        all_entries.append(ref_entry)
            except Exception as e:
                logging.warning(f"[self-hull] Failed to load reference for {element}: {e}")

    formation_energies = [np.nan] * total_rows
    e_above_hulls = [np.nan] * total_rows

    try:
        pd_calc = PhaseDiagram(all_entries)
        logging.info(f"[self-hull] Built PhaseDiagram with {len(all_entries)} entries "
                     f"(compatibility={'ON' if use_compatibility else 'OFF'})")

        for i, entry_idx in enumerate(entry_indices):
            entry = all_entries[i]
            try:
                formation_energies[entry_idx] = pd_calc.get_form_energy_per_atom(entry)
                e_above_hulls[entry_idx] = pd_calc.get_e_above_hull(entry)
            except Exception as e:
                logging.warning(
                    f"[self-hull] Error computing hull distance for row {entry_idx} "
                    f"({formulas[entry_idx]}): {e}"
                )
    except Exception as e:
        if "Missing terminal entries" in str(e):
            logging.error(
                "[self-hull] 缺少元素参考（%s）。请提供 --element-dir <目录>"
                "（内含 <Element>.cif，用同一 uMLIP 弛豫），或提供离线 MP 数据"
                "（--mp-data mp2020.json），或在输入中包含纯元素结构。" % e
            )
        else:
            logging.error(f"[self-hull] Failed to build PhaseDiagram: {e}")
        raise

    data['formation_energy_per_atom'] = formation_energies
    data['e_above_hull'] = e_above_hulls

    return data

# --------------------------------------------------------------------------
# main
# --------------------------------------------------------------------------

def ehull_main():
    """Command line interface"""
    logging.basicConfig(filename='process.log', level=logging.INFO,
                        format='%(asctime)s - %(levelname)s - %(message)s')
    parser = argparse.ArgumentParser(description='Calculate energy above hull (unified module)')
    parser.add_argument('--input-file', '-i', default='0_final_result_tot.txt',
                        help='Input CSV file path')
    parser.add_argument('--out-csv', '-o', default='Hull_result.csv',
                        help='Output CSV file path')
    parser.add_argument('--api-key',
                        help='Materials Project API key (for online mode)')
    parser.add_argument('--mp-data',
                        help='Path to offline MP JSON file (for offline mode)')
    parser.add_argument('--compat', action='store_true', default=False,
                        help='Use MP2020 energy compatibility corrections')
    parser.add_argument('--self-hull', action='store_true', default=False,
                        help='Self-hull mode: build convex hull from input structures only '
                             '(no MP competing phases). MP data used only for elemental references.')
    parser.add_argument('--element-dir', default=None,
                        help='Directory with per-element CIFs (<Symbol>.cif) for '
                             'uMLIP-computed elemental references (self-hull mode only). '
                             'Elements not found fall back to MP offline data.')
    args = parser.parse_args()
    
    # self-hull 模式可仅凭输入数据自建凸包（元素参考从输入推导），
    # 不强制要求 MP 参考源；标准模式才需要在线 key 或离线 MP 数据。
    if not args.self_hull and not args.api_key and not args.mp_data:
        parser.error("Either --api-key or --mp-data must be provided, "
                     "or use --self-hull to build the hull from input data alone")
    
    try:
        if args.self_hull:
            result_data = get_self_hull(
                file_path=args.input_file,
                mp_data_path=args.mp_data,
                use_compatibility=args.compat,
                element_dir=args.element_dir
            )
        else:
            result_data = get_above_hull_and_formation_energy(
                file_path=args.input_file, 
                mp_api_key=args.api_key,
                mp_data_path=args.mp_data,
                use_compatibility=args.compat
            )
        result_data.to_csv(args.out_csv, index=False)
        
        if args.compat and 'status' in result_data.columns:
            success_count = sum(result_data['status'] == "Success")
            logging.info(f"Processing completed: {success_count}/{len(result_data)} compounds successful")
            print(f"All Done. Successfully processed {success_count}/{len(result_data)} compounds")
        else:
            logging.info("Processing completed successfully")
            print(f"All Done. Processed {len(result_data)} compounds")
    except Exception as e:
        logging.exception("Error")
        print(f"Error: {e}")

# --------------------------------------------------------------------------
# Assign
# --------------------------------------------------------------------------

plt.rcParams['font.family'] = 'sans-serif'

# --------------------------------------------------------------------------
# Assign
# --------------------------------------------------------------------------

plt.rcParams['font.sans-serif'] = ['Liberation Sans', 'DejaVu Sans', 'Arial', 'sans-serif']

# --------------------------------------------------------------------------
# Assign
# --------------------------------------------------------------------------

plt.rcParams['font.size'] = 14

# --------------------------------------------------------------------------
# _get_reduced_formula
# --------------------------------------------------------------------------

def _get_reduced_formula(comp_str: str) -> str:
    """Get reduced formula using pymatgen (Be8Pt8 -> BePt)."""
    try:
        from pymatgen.core import Composition
        return Composition(comp_str).reduced_formula
    except Exception:
        return comp_str

# --------------------------------------------------------------------------
# _format_composition_label
# --------------------------------------------------------------------------

def _format_composition_label(comp: str) -> str:
    """Convert composition string to matplotlib LaTeX subscript format (upright).

    Uses reduced formula first (Be8Pt8 -> BePt), then applies subscript.
    Example: 'Li6Al2C3' -> '$\\mathrm{Li_{6}Al_{2}C_{3}}$', 'BePt' -> '$\\mathrm{BePt}$'
    """
    reduced = _get_reduced_formula(comp)
    formatted = re.sub(r'(\d+)', r'_{\1}', reduced)
    return f'$\\mathrm{{{formatted}}}$'

# --------------------------------------------------------------------------
# _ternary_to_cartesian
# --------------------------------------------------------------------------

def _ternary_to_cartesian(a, b, c):
    """Convert ternary coordinates (a, b, c) to 2D Cartesian (x, y).

    a = bottom-left vertex, b = bottom-right vertex, c = top vertex.
    """
    total = a + b + c
    x = 0.5 * (2 * b + c) / total
    y = (np.sqrt(3) / 2) * c / total
    return x, y

# --------------------------------------------------------------------------
# _quaternary_to_cartesian3d
# --------------------------------------------------------------------------

def _quaternary_to_cartesian3d(fractions):
    """Convert quaternary mole fractions to 3D Cartesian coordinates on a regular tetrahedron.

    Vertices of the tetrahedron:
        element[0] -> (0, 0, 0)
        element[1] -> (1, 0, 0)
        element[2] -> (0.5, sqrt(3)/2, 0)
        element[3] -> (0.5, sqrt(3)/6, sqrt(6)/3)

    Args:
        fractions: (N, 4) array of mole fractions summing to 1.

    Returns:
        x, y, z: 1D arrays of shape (N,).
    """
    f = np.asarray(fractions)
    x = f[:, 1] + f[:, 2] * 0.5 + f[:, 3] * 0.5
    y = f[:, 2] * np.sqrt(3) / 2 + f[:, 3] * np.sqrt(3) / 6
    z = f[:, 3] * np.sqrt(6) / 3
    return x, y, z

# --------------------------------------------------------------------------
# lower_convex_hull
# --------------------------------------------------------------------------

def lower_convex_hull(points_sorted_by_x):
    """Compute lower convex hull of points sorted by x using Andrew's monotone chain."""
    hull = []
    for p in points_sorted_by_x:
        while len(hull) >= 2:
            o, a = hull[-2], hull[-1]
            cross = (a[0] - o[0]) * (p[1] - o[1]) - (a[1] - o[1]) * (p[0] - o[0])
            if cross <= 0:
                hull.pop()
            else:
                break
        hull.append(p)
    return np.array(hull)

# --------------------------------------------------------------------------
# main
# --------------------------------------------------------------------------

def plot_phase_diagram(csv_path, mp_data=None, output=None):
    """从形成能 CSV 绘制凸包相图（二元/三元/四元），返回输出路径。

    csv_path 需含 ``Chemical_Formula`` 与 ``formation_energy_per_atom`` 两列。
    mp_data 可选，给定时叠加 MP 稳定相参考。可编程调用，供 mt.sqs --hull 复用。
    """
    if not os.path.isfile(csv_path):
        raise FileNotFoundError(f"{csv_path} not found")

    df = pd.read_csv(csv_path)
    if 'Chemical_Formula' not in df.columns or 'formation_energy_per_atom' not in df.columns:
        raise ValueError("Hull_result.csv must contain 'Chemical_Formula' and "
                         "'formation_energy_per_atom' columns")

    df = df[df['formation_energy_per_atom'].notna()].copy()
    if len(df) == 0:
        raise ValueError("No valid formation energy data found")

    from pymatgen.core import Composition

    all_elements = set()
    for comp_str in df['Chemical_Formula']:
        comp = Composition(str(comp_str))
        all_elements.update(comp.get_el_amt_dict().keys())
    elements = sorted(all_elements)

    if len(elements) < 2 or len(elements) > 4:
        raise ValueError(f"Phase diagram requires 2-4 elements, found "
                         f"{len(elements)}: {elements}")

    fractions = []
    for comp_str in df['Chemical_Formula']:
        comp = Composition(str(comp_str))
        el_dict = comp.fractional_composition.get_el_amt_dict()
        frac = [el_dict.get(el, 0.0) for el in elements]
        fractions.append(frac)
    fractions = np.array(fractions)

    mp_stable_data = []
    if mp_data and os.path.isfile(mp_data):
        try:
            from mcta.seek._data.fetch import MPOfflineLoader
            from pymatgen.analysis.phase_diagram import PhaseDiagram

            loader = MPOfflineLoader(mp_data)
            # Load as PDEntry - formation energies are self-consistent.
            # Note: In Ehull calculation, MP entries are always used raw (uncorrected)
            # regardless of --compat flag. The --compat only corrects USER entries.
            # So both --compat and non-compat Hull_result.csv share the same MP reference.
            mp_entries = loader.get_entries_in_chemsys(elements, as_pd_entry=True)

            if mp_entries:
                pd_mp = PhaseDiagram(mp_entries)
                for entry in pd_mp.stable_entries:
                    formula = entry.composition.reduced_formula
                    form_energy = pd_mp.get_form_energy_per_atom(entry)
                    comp_obj = entry.composition
                    el_dict = comp_obj.fractional_composition.get_el_amt_dict()
                    frac = [el_dict.get(el, 0.0) for el in elements]
                    # Skip pure elements
                    if sum(1 for f in frac if f > 1e-6) <= 1:
                        continue
                    mp_stable_data.append({
                        'composition': formula,
                        'formation_energy': form_energy,
                        'fractions': frac,
                    })
        except Exception as e:
            print(f"Warning: Failed to load MP data ({e}). Proceeding without MP reference.")

    output_path = output or 'phase_diagram.png'
    if not os.path.isabs(output_path):
        output_path = os.path.join(os.path.dirname(csv_path) or '.', output_path)

    user_y = df['formation_energy_per_atom'].values

    if len(elements) == 2:
        _plot_binary(elements, fractions, user_y, df, mp_stable_data, output_path)
    elif len(elements) == 3:
        _plot_ternary(elements, fractions, user_y, df, mp_stable_data, output_path)
    else:
        _plot_quaternary(elements, fractions, user_y, df, mp_stable_data, output_path)

    print(f"Phase diagram saved to: {output_path}")
    return output_path


def phase_main():
    parser = argparse.ArgumentParser(
        description='Formation energy phase diagram plotting (binary / ternary / quaternary).'
    )
    parser.add_argument('-i', '--input-file', default='./Hull_result.csv',
                        help='Path to input CSV file (default: ./Hull_result.csv)')
    parser.add_argument('--mp-data', default=None, help='Path to offline MP JSON data file (optional)')
    parser.add_argument('--out-fig', '-o', default='phase_diagram.png', help='Output file name (default: phase_diagram.png)')
    args = parser.parse_args()
    try:
        plot_phase_diagram(args.input_file, mp_data=args.mp_data, output=args.out_fig)
    except (FileNotFoundError, ValueError) as e:
        print(f"Error: {e}")
        sys.exit(1)

# --------------------------------------------------------------------------
# _is_on_hull
# --------------------------------------------------------------------------

def _is_on_hull(px, py, hull_pts, tol=1e-4):
    """Check if point (px, py) lies on the lower convex hull within tolerance."""
    for i in range(len(hull_pts) - 1):
        x0, y0 = hull_pts[i]
        x1, y1 = hull_pts[i + 1]
        if x0 - tol <= px <= x1 + tol:
            if abs(x1 - x0) < 1e-12:
                hull_y_at_px = min(y0, y1)
            else:
                t = (px - x0) / (x1 - x0)
                hull_y_at_px = y0 + t * (y1 - y0)
            if py <= hull_y_at_px + tol:
                return True
    return False

# --------------------------------------------------------------------------
# _dedup_by_composition
# --------------------------------------------------------------------------

def _dedup_by_composition(df, fractions, user_y):
    """Deduplicate: keep only the lowest energy entry per composition."""
    comp_best = {}
    for i, comp_str in enumerate(df['Chemical_Formula']):
        comp_key = str(comp_str)
        if comp_key not in comp_best or user_y[i] < user_y[comp_best[comp_key]]:
            comp_best[comp_key] = i
    best_indices = sorted(comp_best.values())
    return best_indices

# --------------------------------------------------------------------------
# _plot_binary
# --------------------------------------------------------------------------

def _plot_binary(elements, fractions, user_y, df, mp_stable_data, output_path):
    apply_plot_style()
    """Plot binary formation energy convex hull diagram."""
    fig, ax = plt.subplots(figsize=(10, 6))
    ax.set_facecolor('#FAFAFA')

    best_indices = _dedup_by_composition(df, fractions, user_y)
    user_x = fractions[best_indices, 1]
    user_y_dedup = user_y[best_indices]
    df_dedup = df.iloc[best_indices].reset_index(drop=True)

    mp_x = np.array([d['fractions'][1] for d in mp_stable_data]) if mp_stable_data else np.array([])
    mp_y = np.array([d['formation_energy'] for d in mp_stable_data]) if mp_stable_data else np.array([])

    hull_x = np.concatenate([[0.0], mp_x, [1.0]])
    hull_y = np.concatenate([[0.0], mp_y, [0.0]])
    sorted_idx = np.argsort(hull_x)
    sx = hull_x[sorted_idx]
    sy = hull_y[sorted_idx]
    pts_sorted = np.column_stack([sx, sy])
    lower_hull_pts = lower_convex_hull(pts_sorted)

    ax.plot(lower_hull_pts[:, 0], lower_hull_pts[:, 1],
            color='#AAAAAA', linewidth=1.5, linestyle='--', zorder=3)

    combined_hull_x = np.concatenate([[0.0], mp_x, user_x, [1.0]])
    combined_hull_y = np.concatenate([[0.0], mp_y, user_y_dedup, [0.0]])
    combined_sorted_idx = np.argsort(combined_hull_x)
    combined_pts = np.column_stack([combined_hull_x[combined_sorted_idx],
                                    combined_hull_y[combined_sorted_idx]])
    combined_lower_hull = lower_convex_hull(combined_pts)

    ax.plot(combined_lower_hull[:, 0], combined_lower_hull[:, 1],
            color='#222222', linewidth=2.0, linestyle='-', zorder=4)

    user_on_combined_hull = np.array([_is_on_hull(user_x[i], user_y_dedup[i], combined_lower_hull)
                                      for i in range(len(user_x))])
    stable_mask = user_on_combined_hull & (user_y_dedup < -0.01)
    unstable_mask = ~stable_mask
    mp_formula_set = set(_get_reduced_formula(d['composition']) for d in mp_stable_data)

    if len(mp_x) > 0:
        ax.scatter(mp_x, mp_y, c='#89CFF0', s=90, marker='s',
                   edgecolors='#5B9BD5', linewidths=1.0, zorder=5,
                   label='Stable (MP)')
        for d in mp_stable_data:
            if d['formation_energy'] < -0.01:
                label = _format_composition_label(d['composition'])
                ax.annotate(label,
                            xy=(d['fractions'][1], d['formation_energy']),
                            xytext=(5, 6), textcoords='offset points',
                            fontsize=10, color='#3A7CA5',
                            bbox=dict(boxstyle='round,pad=0.2',
                                      facecolor='#E8F4FD',
                                      edgecolor='#89CFF0', alpha=0.85))

    if unstable_mask.any():
        ax.scatter(user_x[unstable_mask], user_y_dedup[unstable_mask],
                   c='#FFB6C1', s=40, marker='o', alpha=0.4,
                   edgecolors='none', zorder=3,
                   label='Calculated')

    if stable_mask.any():
        stable_indices = np.where(stable_mask)[0]
        confirmed_idx = []
        novel_idx = []
        for idx in stable_indices:
            comp_name = str(df_dedup.iloc[idx]['Chemical_Formula'])
            reduced = _get_reduced_formula(comp_name)
            if reduced in mp_formula_set:
                confirmed_idx.append(idx)
            else:
                novel_idx.append(idx)

        if confirmed_idx:
            cidx = np.array(confirmed_idx)
            ax.scatter(user_x[cidx], user_y_dedup[cidx],
                       c='#9B59B6', s=110, marker='*',
                       edgecolors='#6C3483', linewidths=0.8, zorder=7,
                       label='Confirmed (MP + Predicted)')
            for idx in confirmed_idx:
                comp_name = str(df_dedup.iloc[idx]['Chemical_Formula'])
                label = _format_composition_label(comp_name)
                ax.annotate(label, xy=(user_x[idx], user_y_dedup[idx]),
                            xytext=(5, -14), textcoords='offset points',
                            fontsize=10, fontweight='bold', color='#6C3483',
                            bbox=dict(boxstyle='round,pad=0.2',
                                      facecolor='#F4ECF7',
                                      edgecolor='#9B59B6', alpha=0.85))

        if novel_idx:
            nidx = np.array(novel_idx)
            ax.scatter(user_x[nidx], user_y_dedup[nidx],
                       c='#FF69B4', s=80, marker='o',
                       edgecolors='#C71585', linewidths=1.0, zorder=6,
                       label='Predicted (stable)')
            for idx in novel_idx:
                comp_name = str(df_dedup.iloc[idx]['Chemical_Formula'])
                label = _format_composition_label(comp_name)
                ax.annotate(label, xy=(user_x[idx], user_y_dedup[idx]),
                            xytext=(5, -14), textcoords='offset points',
                            fontsize=10, fontweight='bold', color='#C71585',
                            bbox=dict(boxstyle='round,pad=0.2',
                                      facecolor='#FFF0F5',
                                      edgecolor='#FF69B4', alpha=0.85))

    ax.axhline(y=0, color='#AAAAAA', linestyle='--', linewidth=0.8, alpha=0.6)

    ax.scatter([0, 1], [0, 0], c='#333333', s=100, marker='D', zorder=7)
    ax.text(0, 0.01, elements[0], ha='center', va='bottom',
            fontsize=13, fontweight='bold', color='#333333')
    ax.text(1, 0.01, elements[1], ha='center', va='bottom',
            fontsize=13, fontweight='bold', color='#333333')

    ax.set_xlabel(f'Mole fraction of {elements[1]}', fontsize=14)
    ax.set_ylabel('Formation Energy (eV/atom)', fontsize=14)
    ax.set_xlim(-0.05, 1.05)

    # Dynamic y-axis limits: focus on physically meaningful energy range
    # Collect all plotted energies (user + MP)
    all_plotted_y = list(user_y_dedup)
    if len(mp_y) > 0:
        all_plotted_y.extend(mp_y.tolist())
    all_plotted_y = np.array(all_plotted_y)
    # Pure-element hull endpoints are always at y=0, so keep 0 in view even
    # when every calculated formation energy is positive (e.g. unrelaxed SQS).
    y_min_data = min(0.0, float(np.min(all_plotted_y)))
    y_max_data = max(0.0, float(np.max(all_plotted_y)))
    pad = 0.08 * max(y_max_data - y_min_data, 0.1)
    y_lower = y_min_data - pad
    y_upper = max(0.5, y_max_data + pad)
    ax.set_ylim(y_lower, y_upper)

    ax.legend(loc='best', framealpha=0.9, fontsize=11)
    ax.grid(True, alpha=0.15, linestyle='-')

    plt.tight_layout()
    fig.savefig(output_path, dpi=resol(), bbox_inches='tight', transparent=True)
    plt.close(fig)

# --------------------------------------------------------------------------
# _draw_ternary_hull_lines
# --------------------------------------------------------------------------

def _draw_ternary_hull_lines(ax, pd_obj, elements):
    """Draw convex hull tie-lines on ternary diagram from PhaseDiagram facets."""
    if hasattr(pd_obj, 'qhull_entries'):
        qhull_entries = pd_obj.qhull_entries
    elif hasattr(pd_obj, '_qhull_entries'):
        qhull_entries = pd_obj._qhull_entries
    else:
        qhull_entries = sorted(pd_obj.stable_entries,
                               key=lambda e: e.composition.reduced_formula)

    entry_coords = {}
    for idx, entry in enumerate(qhull_entries):
        el_dict = entry.composition.fractional_composition.get_el_amt_dict()
        a = el_dict.get(elements[0], 0.0)
        b = el_dict.get(elements[1], 0.0)
        c = el_dict.get(elements[2], 0.0)
        x, y = _ternary_to_cartesian(np.array([a]), np.array([b]), np.array([c]))
        entry_coords[idx] = (float(x[0]), float(y[0]))

    drawn_edges = set()
    for facet in pd_obj.facets:
        for i in range(len(facet)):
            for j in range(i + 1, len(facet)):
                edge_key = tuple(sorted([facet[i], facet[j]]))
                if edge_key in drawn_edges:
                    continue
                drawn_edges.add(edge_key)
                if facet[i] in entry_coords and facet[j] in entry_coords:
                    x1, y1 = entry_coords[facet[i]]
                    x2, y2 = entry_coords[facet[j]]
                    ax.plot([x1, x2], [y1, y2], color='#555555',
                            linewidth=1.2, linestyle='-', alpha=0.7, zorder=2)

# --------------------------------------------------------------------------
# _plot_ternary
# --------------------------------------------------------------------------

def _plot_ternary(elements, fractions, user_y, df, mp_stable_data, output_path):
    apply_plot_style()
    """Plot ternary formation energy triangle diagram."""
    fig, ax = plt.subplots(figsize=(9, 8))
    fig.set_facecolor('white')
    ax.set_facecolor('white')

    best_indices = _dedup_by_composition(df, fractions, user_y)
    fractions_dedup = fractions[best_indices]
    user_y_dedup = user_y[best_indices]
    df_dedup = df.iloc[best_indices].reset_index(drop=True)

    triangle = plt.Polygon([[0, 0], [1, 0], [0.5, np.sqrt(3) / 2]],
                           fill=False, edgecolor='#555555', linewidth=1.5)
    ax.add_patch(triangle)

    user_cart_x, user_cart_y = _ternary_to_cartesian(
        fractions_dedup[:, 0], fractions_dedup[:, 1], fractions_dedup[:, 2])
    user_fe = user_y_dedup

    user_stable_mask = np.zeros(len(user_fe), dtype=bool)
    pd_full = None
    try:
        from pymatgen.core import Composition
        from pymatgen.analysis.phase_diagram import PhaseDiagram, PDEntry

        user_entries = []
        for i in range(len(df_dedup)):
            comp = Composition(str(df_dedup.iloc[i]['Chemical_Formula']))
            energy = user_fe[i] * comp.num_atoms
            entry = PDEntry(comp, energy, name=f'user_{i}')
            user_entries.append(entry)

        all_entries = user_entries[:]
        if mp_stable_data:
            for d in mp_stable_data:
                comp = Composition(d['composition'])
                energy = d['formation_energy'] * comp.num_atoms
                all_entries.append(PDEntry(comp, energy, name='mp'))
        for el in elements:
            all_entries.append(PDEntry(Composition(el), 0.0, name=f'pure_{el}'))

        pd_full = PhaseDiagram(all_entries)
        for i, entry in enumerate(user_entries):
            e_hull = pd_full.get_e_above_hull(entry)
            if e_hull < 1e-4 and user_fe[i] < -0.01:
                user_stable_mask[i] = True

        stable_entries_for_hull = []
        for i in range(len(df_dedup)):
            if user_stable_mask[i]:
                comp = Composition(str(df_dedup.iloc[i]['Chemical_Formula']))
                energy = user_fe[i] * comp.num_atoms
                stable_entries_for_hull.append(PDEntry(comp, energy, name=f'user_{i}'))
        if mp_stable_data:
            for d in mp_stable_data:
                comp = Composition(d['composition'])
                energy = d['formation_energy'] * comp.num_atoms
                stable_entries_for_hull.append(PDEntry(comp, energy, name='mp'))
        for el in elements:
            stable_entries_for_hull.append(PDEntry(Composition(el), 0.0, name=f'pure_{el}'))

        if len(stable_entries_for_hull) >= 4:  
            pd_hull = PhaseDiagram(stable_entries_for_hull)
            _draw_ternary_hull_lines(ax, pd_hull, elements)

    except Exception:
        import traceback
        traceback.print_exc()
        top_k = min(5, len(user_fe))
        top_indices = np.argsort(user_fe)[:top_k]
        user_stable_mask[top_indices] = True

    unstable_mask = ~user_stable_mask

    mp_formula_set = set(_get_reduced_formula(d['composition']) for d in mp_stable_data)

    if mp_stable_data:
        mp_fracs = np.array([d['fractions'] for d in mp_stable_data])
        mp_cart_x, mp_cart_y = _ternary_to_cartesian(
            mp_fracs[:, 0], mp_fracs[:, 1], mp_fracs[:, 2])

        ax.scatter(mp_cart_x, mp_cart_y, c='#89CFF0', s=90, marker='s',
                   edgecolors='#5B9BD5', linewidths=1.0, zorder=4,
                   label='Stable (MP)')
        for i, d in enumerate(mp_stable_data):
            if d['formation_energy'] < -0.01:
                label = _format_composition_label(d['composition'])
                ax.annotate(label, xy=(mp_cart_x[i], mp_cart_y[i]),
                            xytext=(5, 5), textcoords='offset points',
                            fontsize=10, color='#3A7CA5',
                            bbox=dict(boxstyle='round,pad=0.2',
                                      facecolor='#E8F4FD',
                                      edgecolor='#89CFF0', alpha=0.85))

    if unstable_mask.any():
        ax.scatter(user_cart_x[unstable_mask], user_cart_y[unstable_mask],
                   c='#FFB6C1', s=40, marker='o', alpha=0.4,
                   edgecolors='none', zorder=3,
                   label='Calculated')

    if user_stable_mask.any():
        stable_indices = np.where(user_stable_mask)[0]
        confirmed_idx = []
        novel_idx = []
        for idx in stable_indices:
            comp_name = str(df_dedup.iloc[idx]['Chemical_Formula'])
            reduced = _get_reduced_formula(comp_name)
            if reduced in mp_formula_set:
                confirmed_idx.append(idx)
            else:
                novel_idx.append(idx)

        if confirmed_idx:
            cidx = np.array(confirmed_idx)
            ax.scatter(user_cart_x[cidx], user_cart_y[cidx],
                       c='#9B59B6', s=110, marker='*',
                       edgecolors='#6C3483', linewidths=0.8, zorder=7,
                       label='Confirmed (MP + Predicted)')
            for idx in confirmed_idx:
                comp_name = str(df_dedup.iloc[idx]['Chemical_Formula'])
                label = _format_composition_label(comp_name)
                ax.annotate(label, xy=(user_cart_x[idx], user_cart_y[idx]),
                            xytext=(5, -10), textcoords='offset points',
                            fontsize=10, fontweight='bold', color='#6C3483',
                            bbox=dict(boxstyle='round,pad=0.2',
                                      facecolor='#F4ECF7',
                                      edgecolor='#9B59B6', alpha=0.85))

        if novel_idx:
            nidx = np.array(novel_idx)
            ax.scatter(user_cart_x[nidx], user_cart_y[nidx],
                       c='#FF69B4', s=80, marker='o',
                       edgecolors='#C71585', linewidths=1.0, zorder=6,
                       label='Predicted (stable)')
            for idx in novel_idx:
                comp_name = str(df_dedup.iloc[idx]['Chemical_Formula'])
                label = _format_composition_label(comp_name)
                ax.annotate(label, xy=(user_cart_x[idx], user_cart_y[idx]),
                            xytext=(5, -10), textcoords='offset points',
                            fontsize=10, fontweight='bold', color='#C71585',
                            bbox=dict(boxstyle='round,pad=0.2',
                                      facecolor='#FFF0F5',
                                      edgecolor='#FF69B4', alpha=0.85))

    offset = 0.03
    ax.text(0 - offset, 0 - offset, elements[0], fontsize=14,
            fontweight='bold', ha='center', color='#333333')
    ax.text(1 + offset, 0 - offset, elements[1], fontsize=14,
            fontweight='bold', ha='center', color='#333333')
    ax.text(0.5, np.sqrt(3) / 2 + offset, elements[2], fontsize=14,
            fontweight='bold', ha='center', color='#333333')

    ax.set_xlim(-0.1, 1.1)
    ax.set_ylim(-0.1, np.sqrt(3) / 2 + 0.15)
    ax.set_aspect('equal')
    ax.axis('off')
    ax.patch.set_visible(False)
    ax.legend(loc='upper right', framealpha=0.9, fontsize=11)

    plt.tight_layout()
    fig.savefig(output_path, dpi=resol(), bbox_inches='tight', transparent=True)
    plt.close(fig)

# --------------------------------------------------------------------------
# _plot_quaternary
# --------------------------------------------------------------------------

def _plot_quaternary(elements, fractions, user_y, df, mp_stable_data, output_path):
    apply_plot_style()
    """Plot quaternary formation energy tetrahedron diagram (3D)."""
    from itertools import combinations
    __import__("mpl_toolkits.mplot3d")

    fig = plt.figure(figsize=(10, 9))
    ax = fig.add_subplot(111, projection='3d')

    # --- Deduplicate ---
    best_indices = _dedup_by_composition(df, fractions, user_y)
    fractions_dedup = fractions[best_indices]
    user_y_dedup = user_y[best_indices]
    df_dedup = df.iloc[best_indices].reset_index(drop=True)

    # --- Tetrahedron wireframe ---
    # Vertices: element[0]=(0,0,0), element[1]=(1,0,0),
    #           element[2]=(0.5, sqrt3/2, 0), element[3]=(0.5, sqrt3/6, sqrt6/3)
    tet_vertices = np.array([
        [0.0, 0.0, 0.0],
        [1.0, 0.0, 0.0],
        [0.5, np.sqrt(3) / 2, 0.0],
        [0.5, np.sqrt(3) / 6, np.sqrt(6) / 3],
    ])
    for i, j in combinations(range(4), 2):
        ax.plot([tet_vertices[i, 0], tet_vertices[j, 0]],
                [tet_vertices[i, 1], tet_vertices[j, 1]],
                [tet_vertices[i, 2], tet_vertices[j, 2]],
                color='#888888', linewidth=1.0, alpha=0.6)

    # Vertex labels
    offsets = [(-0.06, -0.04, -0.02), (0.04, -0.04, -0.02),
               (0.0, 0.04, -0.02), (0.0, 0.0, 0.04)]
    for i, el in enumerate(elements):
        ax.text(tet_vertices[i, 0] + offsets[i][0],
                tet_vertices[i, 1] + offsets[i][1],
                tet_vertices[i, 2] + offsets[i][2],
                el, fontsize=13, fontweight='bold', color='#333333')

    # --- Convert user data to 3D coordinates ---
    user_x3, user_y3, user_z3 = _quaternary_to_cartesian3d(fractions_dedup)

    # --- Stability determination via pymatgen PhaseDiagram ---
    user_stable_mask = np.zeros(len(user_y_dedup), dtype=bool)
    try:
        from pymatgen.core import Composition
        from pymatgen.analysis.phase_diagram import PhaseDiagram, PDEntry

        user_entries = []
        for i in range(len(df_dedup)):
            comp = Composition(str(df_dedup.iloc[i]['Chemical_Formula']))
            energy = user_y_dedup[i] * comp.num_atoms
            entry = PDEntry(comp, energy, name=f'user_{i}')
            user_entries.append(entry)

        all_entries = user_entries[:]
        if mp_stable_data:
            for d in mp_stable_data:
                comp = Composition(d['composition'])
                energy = d['formation_energy'] * comp.num_atoms
                all_entries.append(PDEntry(comp, energy, name='mp'))
        for el in elements:
            all_entries.append(PDEntry(Composition(el), 0.0, name=f'pure_{el}'))

        pd_full = PhaseDiagram(all_entries)
        for i, entry in enumerate(user_entries):
            e_hull = pd_full.get_e_above_hull(entry)
            if e_hull < 1e-4 and user_y_dedup[i] < -0.01:
                user_stable_mask[i] = True

    except Exception:
        import traceback
        traceback.print_exc()
        # Fallback: mark top-5 lowest energy as stable
        top_k = min(5, len(user_y_dedup))
        top_indices = np.argsort(user_y_dedup)[:top_k]
        user_stable_mask[top_indices] = True

    mp_formula_set = set(_get_reduced_formula(d['composition']) for d in mp_stable_data)
    unstable_mask = ~user_stable_mask

    # --- Plot MP stable phases ---
    if mp_stable_data:
        mp_fracs = np.array([d['fractions'] for d in mp_stable_data])
        mp_x3, mp_y3, mp_z3 = _quaternary_to_cartesian3d(mp_fracs)
        ax.scatter(mp_x3, mp_y3, mp_z3, c='#89CFF0', s=90, marker='s',
                   edgecolors='#5B9BD5', linewidths=1.0, depthshade=False,
                   label='Stable (MP)', zorder=5)
        for i, d in enumerate(mp_stable_data):
            if d['formation_energy'] < -0.01:
                label = _format_composition_label(d['composition'])
                ax.text(mp_x3[i], mp_y3[i], mp_z3[i], f'  {label}',
                        fontsize=8, color='#3A7CA5', zorder=6)

    # --- Plot unstable user data ---
    if unstable_mask.any():
        ax.scatter(user_x3[unstable_mask], user_y3[unstable_mask], user_z3[unstable_mask],
                   c='#FFB6C1', s=30, marker='o', alpha=0.4,
                   edgecolors='none', depthshade=False,
                   label='Calculated', zorder=3)

    # --- Plot stable user data (confirmed vs novel) ---
    if user_stable_mask.any():
        stable_indices = np.where(user_stable_mask)[0]
        confirmed_idx = []
        novel_idx = []
        for idx in stable_indices:
            comp_name = str(df_dedup.iloc[idx]['Chemical_Formula'])
            reduced = _get_reduced_formula(comp_name)
            if reduced in mp_formula_set:
                confirmed_idx.append(idx)
            else:
                novel_idx.append(idx)

        if confirmed_idx:
            cidx = np.array(confirmed_idx)
            ax.scatter(user_x3[cidx], user_y3[cidx], user_z3[cidx],
                       c='#9B59B6', s=110, marker='*',
                       edgecolors='#6C3483', linewidths=0.8, depthshade=False,
                       label='Confirmed (MP + Predicted)', zorder=7)
            for idx in confirmed_idx:
                comp_name = str(df_dedup.iloc[idx]['Chemical_Formula'])
                label = _format_composition_label(comp_name)
                ax.text(user_x3[idx], user_y3[idx], user_z3[idx],
                        f'  {label}', fontsize=9, fontweight='bold',
                        color='#6C3483', zorder=8)

        if novel_idx:
            nidx = np.array(novel_idx)
            ax.scatter(user_x3[nidx], user_y3[nidx], user_z3[nidx],
                       c='#FF69B4', s=80, marker='o',
                       edgecolors='#C71585', linewidths=1.0, depthshade=False,
                       label='Predicted (stable)', zorder=6)
            for idx in novel_idx:
                comp_name = str(df_dedup.iloc[idx]['Chemical_Formula'])
                label = _format_composition_label(comp_name)
                ax.text(user_x3[idx], user_y3[idx], user_z3[idx],
                        f'  {label}', fontsize=9, fontweight='bold',
                        color='#C71585', zorder=8)

    # --- Axis settings ---
    ax.set_xlabel('')
    ax.set_ylabel('')
    ax.set_zlabel('')
    ax.set_xticks([])
    ax.set_yticks([])
    ax.set_zticks([])
    ax.xaxis.pane.fill = False
    ax.yaxis.pane.fill = False
    ax.zaxis.pane.fill = False
    ax.xaxis.pane.set_edgecolor('none')
    ax.yaxis.pane.set_edgecolor('none')
    ax.zaxis.pane.set_edgecolor('none')
    ax.xaxis.line.set_color('none')
    ax.yaxis.line.set_color('none')
    ax.zaxis.line.set_color('none')
    ax.grid(False)
    ax.legend(loc='upper left', framealpha=0.9, fontsize=10)

    # Set view angle for good visualization
    ax.view_init(elev=20, azim=30)

    plt.tight_layout()
    fig.savefig(output_path, dpi=resol(), bbox_inches='tight', transparent=True)
    plt.close(fig)

def main(argv=None):
    """统一入口：ehull（默认）/ phase。"""
    parser = argparse.ArgumentParser(description='形成能 / 相图工作流')
    parser.add_argument('mode', nargs='?', default='ehull',
                        choices=['ehull', 'phase'], help='子命令（默认 ehull）')
    ns, rest = parser.parse_known_args(argv)
    sys.argv = [sys.argv[0]] + rest
    if ns.mode == 'ehull':
        ehull_main()
    else:
        phase_main()

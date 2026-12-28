"""GEWUM oxidation workflow and CIF oxidation-state annotation.

GEWUM ``cifgen --mode oxidation`` pipeline (ported from ``src/cifgen_input/``)::

    chem_input  --chemi.py---------------->  oxidation
                --oxidation.py------------>  possible_oxidation_states.txt
                --conv_oxidation_cifgen.py->  filtered_oxidation + cifgen.inp

``chem_input`` consists of alternating lines::

    Li,Na,K
    =1
    Ti,V
    2-6
    O
    6

Numeric specs: ``"6"`` -> 1..6, ``"=6"`` -> [6], ``"2-6"`` -> 2..6.
Generated formulas are reduced by the greatest common divisor of all counts.

Only formulas for which ``Composition.oxi_state_guesses(all_oxi_states=False)``
returns at least one solution are kept in ``cifgen.inp``, whose lines have the
GEWUM format ``<elements>,<counts tuple>,<max per SG>``.

``cmd_convert_oxidation`` additionally provides CIF-level oxidation-state
annotation (BVAnalyzer with ``add_oxidation_state_by_guess`` fallback).
"""
from __future__ import annotations

import csv
import math
import os
import sys
from functools import reduce
from pathlib import Path

ELEMENTS = [
    "H", "He", "Li", "Be", "B", "C", "N", "O", "F", "Ne", "Na", "Mg", "Al", "Si", "P", "S", "Cl", "Ar",
    "K", "Ca", "Sc", "Ti", "V", "Cr", "Mn", "Fe", "Co", "Ni", "Cu", "Zn", "Ga", "Ge", "As", "Se", "Br", "Kr",
    "Rb", "Sr", "Y", "Zr", "Nb", "Mo", "Tc", "Ru", "Rh", "Pd", "Ag", "Cd", "In", "Sn", "Sb", "Te", "I", "Xe",
    "Cs", "Ba", "La", "Ce", "Pr", "Nd", "Pm", "Sm", "Eu", "Gd", "Tb", "Dy", "Ho", "Er", "Tm", "Yb", "Lu", "Hf",
    "Ta", "W", "Re", "Os", "Ir", "Pt", "Au", "Hg", "Tl", "Pb", "Bi", "Po", "At", "Rn", "Fr", "Ra", "Ac", "Th",
    "Pa", "U", "Np", "Pu", "Am", "Cm", "Bk", "Cf", "Es", "Fm", "Md", "No", "Lr", "Rf", "Db", "Sg", "Bh", "Hs",
    "Mt", "Ds", "Rg", "Cn", "Nh", "Fl", "Mc", "Lv", "Ts", "Og",
]


# ---------------------------------------------------------------------------
# chem_input parsing and chemical formula enumeration (GEWUM chemi.py)
# ---------------------------------------------------------------------------

def gcd_multiple(*numbers):
    return reduce(math.gcd, numbers)


def simplify_formula(*values):
    gcd_value = gcd_multiple(*values)
    if gcd_value <= 0:
        return list(values)
    return [value // gcd_value for value in values]


def parse_value_spec(value_str: str) -> list[int]:
    """Parse ``"6"`` (1..6), ``"=6"`` (fixed 6), ``"2-6"`` (2..6)."""
    value_str = value_str.strip()
    if value_str.startswith("="):
        return [int(value_str[1:].strip())]
    if "-" in value_str:
        start_val, end_val = (int(x.strip()) for x in value_str.split("-", 1))
        return list(range(start_val, end_val + 1))
    max_value = int(value_str)
    return list(range(1, max_value + 1))


def read_chem_input(filename: str):
    """Read ``chem_input`` (with optional ``.txt/.inp/.in/.dat`` fallback)."""
    path = Path(filename)
    if not path.exists():
        base_name = filename
        extensions = [".txt", ".inp", ".in", "", ".dat"]
        for ext in extensions:
            try_name = base_name + ext if not base_name.endswith(ext) else base_name
            if os.path.exists(try_name):
                path = Path(try_name)
                break
        else:
            raise FileNotFoundError(
                f"Cannot find chem_input file with any supported extension: {extensions}")
    lines = [ln.strip() for ln in path.read_text(encoding="utf-8").splitlines() if ln.strip()]
    elements_list = []
    for i in range(0, len(lines), 2):
        elements = [e.strip() for e in lines[i].split(",") if e.strip()]
        if i + 1 >= len(lines):
            raise ValueError(f"chem_input line {i + 1} is missing its numeric spec")
        values = parse_value_spec(lines[i + 1])
        elements_list.append((elements, values))
    return elements_list


def generate_chemical_formulas(elements_list) -> list[str]:
    """Enumerate all formulas and reduce each by gcd of its atom counts."""
    formulas = set()

    def helper(index, current_elements, current_values):
        if index == len(elements_list):
            simplified = simplify_formula(*current_values)
            formula = "".join(f"{el}{val}" for el, val in zip(current_elements, simplified))
            formulas.add(formula)
            return
        elements, values = elements_list[index]
        for element in elements:
            for value in values:
                current_elements.append(element)
                current_values.append(value)
                helper(index + 1, current_elements, current_values)
                current_elements.pop()
                current_values.pop()

    helper(0, [], [])
    return sorted(formulas)


def save_to_file(formulas, filename: str) -> None:
    with open(filename, "w", encoding="utf-8") as fh:
        for formula in formulas:
            fh.write(formula + "\n")


# ---------------------------------------------------------------------------
# Oxidation state guessing (GEWUM oxidation.py)
# ---------------------------------------------------------------------------

def process_oxidation(input_file: str = "oxidation",
                      output_file: str = "possible_oxidation_states.txt") -> int:
    """Guess oxidation states for every formula in ``input_file``."""
    from pymatgen.core import Composition

    compounds = []
    with open(input_file, "r", encoding="utf-8") as fh:
        for line in fh:
            compound_str = line.strip()
            if not compound_str:
                continue
            try:
                compounds.append(Composition(compound_str))
            except Exception as e:  # noqa: BLE001  bad formula should not abort the batch
                print(f"Error processing line '{compound_str}': {e}", file=sys.stderr)

    with open(output_file, "w", encoding="utf-8") as fh:
        for compound in compounds:
            oxi_states = compound.oxi_state_guesses(all_oxi_states=False)
            fh.write(f"Compound: {compound}\nPossible Oxidation States:\n")
            for oxi_state in oxi_states:
                fh.write(f"  {oxi_state}\n")
            fh.write("\n")
    print(f"Results written to {output_file}")
    return len(compounds)


# ---------------------------------------------------------------------------
# Filtering + cifgen.inp generation (GEWUM conv_oxidation_cifgen.py)
# ---------------------------------------------------------------------------

def read_possible_oxidation_states(file_path: str) -> list[str]:
    """Return formulas that have at least one valid oxidation-state solution."""
    compounds_with_oxidation = []
    with open(file_path, "r", encoding="utf-8") as fh:
        lines = fh.readlines()
    i = 0
    while i < len(lines):
        if lines[i].startswith("Compound:"):
            compound = lines[i].strip().split(": ", 1)[1].replace(" ", "")
            i += 1
            if i < len(lines) and lines[i].strip().startswith("Possible Oxidation States:"):
                i += 1
                if i < len(lines) and lines[i].strip().startswith("{"):
                    compounds_with_oxidation.append(compound)
        else:
            i += 1
    return compounds_with_oxidation


def filter_oxidation_inp(input_file: str, output_file: str,
                         compounds_with_oxidation: list[str]) -> list[str]:
    kept = []
    allowed = set(compounds_with_oxidation)
    with open(input_file, "r", encoding="utf-8") as fin, open(output_file, "w", encoding="utf-8") as fout:
        for line in fin:
            compound = line.strip()
            if compound in allowed:
                fout.write(line)
                kept.append(compound)
    return kept


def read_oxidation_file(file_path: str) -> list[str]:
    with open(file_path, "r", encoding="utf-8") as fh:
        return [line.strip() for line in fh if line.strip()]


def parse_compound(compound: str) -> tuple[list[str], list[int]]:
    """Split a formula such as ``Ti2O4`` into ``(['Ti', 'O'], [2, 4])``."""
    elements, counts = [], []
    i = 0
    while i < len(compound):
        if compound[i].isupper():
            if i + 1 < len(compound) and compound[i + 1].islower():
                element, i = compound[i:i + 2], i + 2
            else:
                element, i = compound[i], i + 1
            elements.append(element)
            count = 0
            while i < len(compound) and compound[i].isdigit():
                count = count * 10 + int(compound[i])
                i += 1
            counts.append(count if count > 0 else 1)
        else:
            raise ValueError(f"Invalid character '{compound[i]}' at position {i} in compound '{compound}'")
    return elements, counts


def convert_to_cifgen_format(compounds, user_input) -> list[str]:
    lines = []
    for compound in compounds:
        elements, counts = parse_compound(compound)
        lines.append(f"{elements},{tuple(counts)},{user_input}")
    return lines


def write_cifgen_file(file_path: str, cifgen_lines) -> None:
    with open(file_path, "w", encoding="utf-8") as fh:
        for line in cifgen_lines:
            fh.write(line + "\n")


def cleanup_files(files_to_delete) -> None:
    for file_path in files_to_delete:
        if os.path.exists(file_path):
            os.remove(file_path)
            print(f"Deleted {file_path}")


def cmd_oxidation(chem_input: str = "chem_input", out_dir: str = ".", *,
                  per_group: int = 50, keep_intermediate: bool = False,
                  skip_oxidation: bool = False) -> int:
    """Run the full GEWUM oxidation pipeline in ``out_dir``.

    Returns 0 on success, 1 on missing/invalid input, 2 on no oxidation states found.
    """
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    oxidation_file = str(out / "oxidation")
    possible_file = str(out / "possible_oxidation_states.txt")
    filtered_file = str(out / "filtered_oxidation")
    cifgen_file = str(out / "cifgen.inp")

    try:
        if not skip_oxidation:
            elements_list = read_chem_input(chem_input)
            formulas = generate_chemical_formulas(elements_list)
            if not formulas:
                print("ERROR: chem_input produced no chemical formulas", file=sys.stderr)
                return 1
            save_to_file(formulas, oxidation_file)
            print(f"Enumerated {len(formulas)} formulas -> {oxidation_file}")
        elif not os.path.isfile(oxidation_file):
            print(f"ERROR: --skip-oxidation requires existing {oxidation_file}", file=sys.stderr)
            return 1

        n = process_oxidation(oxidation_file, possible_file)
        if n == 0:
            print("ERROR: no valid formulas to process", file=sys.stderr)
            return 1

        compounds = read_possible_oxidation_states(possible_file)
        print(f"Compounds with oxidation states: {len(compounds)}")
        if not compounds:
            print("ERROR: no compound has a valid oxidation-state assignment", file=sys.stderr)
            return 2

        kept = filter_oxidation_inp(oxidation_file, filtered_file, compounds)
        cifgen_lines = convert_to_cifgen_format(kept, per_group)
        write_cifgen_file(cifgen_file, cifgen_lines)
        print(f"Kept {len(kept)} compounds -> {cifgen_file}")
        if not keep_intermediate:
            cleanup_files([oxidation_file, filtered_file])
        return 0
    except (OSError, ValueError) as e:
        print(f"ERROR: {e}", file=sys.stderr)
        return 1


def cmd_all(chem_input: str = "chem_input", out_dir: str = ".", *,
            per_group: int = 50, keep_intermediate: bool = False) -> int:
    """GEWUM ``cifgen --mode all``: chem_input -> oxidation -> cifgen.inp.

    Unlike ``cmd_oxidation``, all enumerated formulas are written to
    ``cifgen.inp`` without oxidation-state filtering (``conv_all_cifgen.py``).
    """
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    oxidation_file = str(out / "oxidation")
    cifgen_file = str(out / "cifgen.inp")
    try:
        elements_list = read_chem_input(chem_input)
        formulas = generate_chemical_formulas(elements_list)
        if not formulas:
            print("ERROR: chem_input produced no chemical formulas", file=sys.stderr)
            return 1
        save_to_file(formulas, oxidation_file)
        lines = convert_to_cifgen_format(formulas, per_group)
        write_cifgen_file(cifgen_file, lines)
        print(f"Enumerated {len(formulas)} formulas -> {cifgen_file}")
        if not keep_intermediate:
            cleanup_files([oxidation_file])
        return 0
    except (OSError, ValueError) as e:
        print(f"ERROR: {e}", file=sys.stderr)
        return 1


# ---------------------------------------------------------------------------
# CIF-level oxidation-state annotation (previous mt.tools oxidation-convert)
# ---------------------------------------------------------------------------

def _oxi_state_structure(struct):
    """Return a structure decorated with oxidation states."""
    from pymatgen.analysis.bond_valence import BVAnalyzer

    errors = []
    try:
        return BVAnalyzer().get_oxi_state_decorated_structure(struct)
    except Exception as e:  # noqa: BLE001  BV fails for metals / molecular systems
        errors.append(f"BVAnalyzer: {type(e).__name__}: {e}")

    guessed = struct.copy()
    try:
        guessed.add_oxidation_state_by_guess()
    except Exception as e:  # noqa: BLE001
        errors.append(f"oxi_state_guesses: {type(e).__name__}: {e}")
        raise ValueError("无法确定氧化态（" + "；".join(errors) + "）") from e

    if not all(getattr(getattr(site, "specie", None), "oxi_state", None) is not None
               for site in guessed):
        raise ValueError("氧化态猜测未返回有效标注（" + "；".join(errors) + "）")
    return guessed


def _oxi_summary(struct) -> str:
    per_el: dict[str, set[float]] = {}
    for site in struct:
        sp = getattr(site, "specie", None)
        oxi = getattr(sp, "oxi_state", None)
        if oxi is None:
            continue
        el = getattr(sp, "element", None)
        el_symbol = el.symbol if el is not None else str(sp)
        per_el.setdefault(el_symbol, set()).add(float(oxi))
    parts = []
    for el in sorted(per_el):
        vals = sorted(per_el[el])
        parts.append(f"{el}:{'/'.join(f'{v:+g}' for v in vals)}")
    return ";".join(parts)


def cmd_convert_oxidation(cif_dir: str, out_dir: str = "oxidized") -> int:
    """Batch annotate CIF oxidation states -> labeled CIFs + ``oxidation_states.csv``."""
    from pymatgen.core import Structure
    from pymatgen.io.cif import CifWriter

    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    files = sorted(Path(cif_dir).rglob("*.cif"))
    if not files:
        print(f"WARN: {cif_dir} 下没有 CIF 文件", file=sys.stderr)
        return 1

    rows, ok, failed = [], 0, 0
    for f in files:
        try:
            oxidized = _oxi_state_structure(Structure.from_file(str(f)))
            CifWriter(oxidized, symprec=0.1).write_file(str(out / f.name))
            rows.append({
                "cif": f.name,
                "formula": oxidized.composition.reduced_formula,
                "oxidation_states": _oxi_summary(oxidized),
                "status": "ok",
            })
            ok += 1
        except Exception as e:  # noqa: BLE001  one failed CIF must not abort the batch
            failed += 1
            print(f"  WARN {f.name}: {type(e).__name__}: {e}", file=sys.stderr)
            rows.append({
                "cif": f.name, "formula": "", "oxidation_states": "",
                "status": f"failed: {type(e).__name__}",
            })

    summary_csv = out / "oxidation_states.csv"
    with open(summary_csv, "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=["cif", "formula", "oxidation_states", "status"])
        w.writeheader()
        w.writerows(rows)

    print(f"✅ convert_oxidation: {ok}/{len(files)} ok, {failed} failed → {out_dir}/")
    print(f"   氧化态汇总: {summary_csv}")
    return 0 if failed == 0 else 1

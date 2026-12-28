"""结构生成（generator）、CIF 去重（dedup）与扰动（mutate）工作流。
由原 generator.py / generator_dedup.py / mutate.py 合并而来。
"""

import logging

logger = logging.getLogger(__name__)
import signal
import time
from pyxtal import pyxtal
import numpy as np
from pyxtal.msg import Comp_CompatibilityError
import os
import sys
import tempfile
import multiprocessing as _mp
import argparse
from mcta.seek.srss import CifDatabase
from mcta.seek._pipeline.parallel import _auto_workers
import shutil
from pathlib import Path
from collections import defaultdict
from pymatgen.symmetry.analyzer import SpacegroupAnalyzer
from pymatgen.analysis.structure_matcher import StructureMatcher
from mcta.seek._select.curate import merge_similar_by_fingerprint
from mcta.seek.seek import read_atoms, read_structure, write_atoms
from scipy.spatial.transform import Rotation as R


# --------------------------------------------------------------------------
# Assign
# --------------------------------------------------------------------------

DIM_CONFIG = {
    0: {
        'name': 'point group',
        'groups': list(range(2, 57)),
        'default_max_atoms': 36,
        'from_random_kwargs': {'factor': 1},
        'add_vacuum': True,
    },
    1: {
        'name': 'rod group',
        'groups': list(range(2, 76)),
        'default_max_atoms': 36,
        'from_random_kwargs': {'factor': 1},
        'add_vacuum': False,
    },
    2: {
        'name': 'layer group',
        'groups': list(range(2, 81)),
        'default_max_atoms': 36,
        'from_random_kwargs': {'thickness': 3, 'factor': 1},
        'add_vacuum': False,
    },
    3: {
        'name': 'space group',
        'groups': list(range(2, 231)),
        'default_max_atoms': 36,
        'from_random_kwargs': {},
        'add_vacuum': False,
    },
}

def _available_mem_mb():
    """Available memory in MB on Linux (None when unknown).

    WSL's /proc/meminfo may omit MemAvailable; fall back to
    MemFree + Buffers + Cached in that case.
    """
    try:
        fields = {}
        with open('/proc/meminfo', encoding='utf-8') as f:
            for line in f:
                if ':' in line:
                    key, val = line.split(':', 1)
                    parts = val.split()
                    if parts and parts[0].isdigit():
                        fields[key] = int(parts[0]) / 1024.0
        if 'MemAvailable' in fields:
            return fields['MemAvailable']
        if 'MemFree' in fields:
            return (fields['MemFree'] + fields.get('Buffers', 0.0)
                    + fields.get('Cached', 0.0))
    except (OSError, ValueError):
        logger.debug("忽略异常：_available_mem_mb", exc_info=True)
    return None


def _safe_workers(requested=None, mem_per_worker_mb=800):
    """Resolve worker count, capping it by available memory to avoid fork OOM."""
    if requested is None:
        requested = _auto_workers()
    workers = max(1, int(requested))
    avail = _available_mem_mb()
    if avail is not None:
        cap = max(1, int(avail // mem_per_worker_mb))
        if workers > cap:
            logging.warning(
                "Available memory %.0f MB caps generation workers to %d "
                "(requested %d, ~%d MB/worker); use -W %d or free memory",
                avail, cap, workers, mem_per_worker_mb, cap)
            workers = cap
    return workers


def _install_alarm(seconds, message):
    """Install a SIGALRM hard timeout; returns a cleanup callable."""
    if seconds is None or seconds <= 0 or not hasattr(signal, 'SIGALRM'):
        return lambda: None

    def _handler(signum, frame):
        raise TimeoutError(message)

    try:
        prev = signal.signal(signal.SIGALRM, _handler)
        signal.setitimer(signal.ITIMER_REAL, float(seconds))
    except ValueError:  # non-main thread
        return lambda: None

    def _cleanup():
        signal.setitimer(signal.ITIMER_REAL, 0)
        signal.signal(signal.SIGALRM, prev)

    return _cleanup


def _run_pool(tasks, workers, desc=""):
    """Run pyxtal tasks with a fork pool; halve workers on OOM, spawn as fallback."""
    try:
        from tqdm import tqdm
    except ImportError:
        tqdm = None

    modes = []
    w = max(1, int(workers))
    while w >= 1:
        modes.append(w)
        w //= 2
    if modes[-1] != 1:
        modes.append(1)
    modes.append("spawn")

    last_err = None
    for idx, mode in enumerate(modes):
        try:
            if mode == "spawn":
                ctx = _mp.get_context("spawn")
                n = 1
            else:
                try:
                    ctx = _mp.get_context("fork")
                except ValueError:
                    ctx = _mp.get_context("spawn")
                n = mode
            if idx:
                logging.warning("Retrying generation pool with mode=%s after %s",
                                mode, last_err)
            bar = tqdm(total=len(tasks), desc=desc or "Generating") if tqdm else None
            results = []
            try:
                with ctx.Pool(n) as pool:
                    for res in pool.imap_unordered(generate_crystals_for_group, tasks):
                        results.append(res)
                        if bar is not None:
                            bar.update()
            finally:
                if bar is not None:
                    bar.close()
            return results
        except (OSError, ValueError, MemoryError) as e:
            last_err = e
            logging.warning("Generation pool failed (%s: %s)", type(e).__name__, e)
    raise RuntimeError(f"Could not start generation pool: {last_err}")

# --------------------------------------------------------------------------
# create_folder
# --------------------------------------------------------------------------

def create_folder(elements, base_ratio):
    folder_name = ''.join([f"{elem}{count}" for elem, count in zip(elements, base_ratio)])
    if not os.path.exists(folder_name):
        os.makedirs(folder_name)
    return folder_name

# --------------------------------------------------------------------------
# calculate_possible_ratios
# --------------------------------------------------------------------------

def calculate_possible_ratios(base_ratio, max_atoms):
    possible_ratios = []
    for multiplicity in range(1, max_atoms // sum(base_ratio) + 1):
        atom_counts = tuple(x * multiplicity for x in base_ratio)
        if sum(atom_counts) <= max_atoms:
            possible_ratios.append(atom_counts)
    return possible_ratios

# --------------------------------------------------------------------------
# _pyxtal_to_cif_string
# --------------------------------------------------------------------------

def _pyxtal_to_cif_string(xtal, add_vacuum=False, vacuum=10.0):
    """Convert a pyxtal crystal object to CIF string via temp file (auto-cleaned).

    Uses xtal.to_file() (the only reliable pyxtal output API) with a temp file
    that is read back and immediately deleted.  For 0D, adds vacuum via ASE.

    Returns:
        CIF content string, or None on failure.
    """
    tmp_path = None
    try:
        if add_vacuum:
            with tempfile.NamedTemporaryFile(suffix='.xyz', delete=False) as tmp:
                tmp_path = tmp.name
            xtal.to_file(tmp_path)
            atoms = read_atoms(tmp_path)
            atoms.center(vacuum=vacuum)
            with tempfile.NamedTemporaryFile(suffix='.cif', delete=False) as tmp2:
                cif_path = tmp2.name
            write_atoms(atoms, cif_path)
            with open(cif_path, 'r', encoding='utf-8', errors='replace') as f:
                content = f.read()
            os.remove(cif_path)
            return content
        else:
            with tempfile.NamedTemporaryFile(suffix='.cif', delete=False) as tmp:
                tmp_path = tmp.name
            xtal.to_file(tmp_path)
            with open(tmp_path, 'r', encoding='utf-8', errors='replace') as f:
                return f.read()
    except Exception as e:
        logging.error(f"Failed to convert crystal to CIF string: {e}")
        return None
    finally:
        if tmp_path is not None:
            try:
                os.remove(tmp_path)
            except OSError:
                logger.debug("忽略异常：_pyxtal_to_cif_string", exc_info=True)

# --------------------------------------------------------------------------
# generate_crystals_for_group
# --------------------------------------------------------------------------

def generate_crystals_for_group(args):
    (elements, base_ratio, max_xtals, max_atoms, group, folder_name,
     max_attempts, dim, from_random_kwargs, group_name, add_vacuum) = args[:11]
    group_timeout = float(args[11]) if len(args) > 11 else 0.0
    attempt_timeout = float(args[12]) if len(args) > 12 else 0.0

    possible_ratios = calculate_possible_ratios(base_ratio, max_atoms)

    incompatible_ratios = []
    num_xtals = 0
    skip_group = False
    attempts = 0
    results = []
    deadline = time.monotonic() + group_timeout if group_timeout > 0 else None

    main_rng = np.random.default_rng()

    while num_xtals < max_xtals and not skip_group and attempts < max_attempts:
        if deadline is not None and time.monotonic() >= deadline:
            logging.warning("%s %s hard timeout after %gs (%d/%d generated)",
                            group_name, group, group_timeout, num_xtals, max_xtals)
            break
        seed = main_rng.integers(0, 2**32)
        sub_rng = np.random.default_rng(seed)

        available_ratios = [ratio for ratio in possible_ratios if ratio not in incompatible_ratios]
        if not available_ratios:
            logging.warning(f"No more available ratios for {group_name} {group}. Skipping...")
            break

        atom_counts = available_ratios[sub_rng.integers(0, len(available_ratios))]
        budget = deadline - time.monotonic() if deadline is not None else None
        if attempt_timeout > 0:
            budget = min(budget, attempt_timeout) if budget is not None else attempt_timeout
        cleanup = _install_alarm(
            budget, f"pyxtal attempt timed out for {group_name} {group}")

        try:
            xtal = pyxtal()
            xtal.from_random(dim, group, elements, atom_counts, random_state=sub_rng, **from_random_kwargs)

            cif_name = f'xtal_{num_xtals + 1}.cif'
            cif_content = _pyxtal_to_cif_string(xtal, add_vacuum=add_vacuum)

            if cif_content is not None and cif_content.strip():
                results.append((group, cif_name, cif_content))
                num_xtals += 1
                logging.info(f"Generated crystal {num_xtals}/{max_xtals} for {elements} {group_name} {group}")
            else:
                logging.warning(f"Failed to get valid CIF string for crystal in {group_name} {group}")

        except TimeoutError as e:
            logging.warning("Hard timeout for %s %s: %s", group_name, group, e)
            skip_group = True
            break
        except (Comp_CompatibilityError, RuntimeError) as e:
            if "long time to generate structure" in str(e):
                logging.warning(f"{group_name.capitalize()} {group} skipped due to timeout: {str(e)}")
                skip_group = True
                break
            else:
                if atom_counts not in incompatible_ratios:
                    incompatible_ratios.append(atom_counts)
                logging.warning(f"Composition {atom_counts} incompatible for {elements} {group_name} {group}: {str(e)}")
        finally:
            cleanup()

        attempts += 1

    if attempts >= max_attempts:
        logging.warning(f"Reached maximum attempts ({max_attempts}) for {elements} {group_name} {group}")

    return (elements, group_name, group, num_xtals, max_xtals, results)

# --------------------------------------------------------------------------
# main
# --------------------------------------------------------------------------

def generator_main():
    """Main entry point for crystal generation"""
    parser = argparse.ArgumentParser(description='Generate crystal structures for 0D/1D/2D/3D')
    parser.add_argument('--dim', type=int, required=True, choices=[0, 1, 2, 3],
                       help='Dimension: 0 (point groups), 1 (rod groups), 2 (layer groups), 3 (space groups)')
    parser.add_argument('--max-atoms', type=int, default=None,
                       help='Override maximum atoms for all compositions')
    parser.add_argument('--max-attempts', type=int, default=30,
                       help='Maximum attempts per group (default: 30)')
    parser.add_argument('--groups', type=str, default=None,
                       help='Comma-separated space-group numbers to generate '
                            '(e.g. "225,194,139"); default: all groups for the dimension')
    parser.add_argument('-W', '--workers', type=int, default=None,
                       help='number of parallel worker processes (capped by available memory; '
                            'default auto-detected cores (SLURM allocation aware))')
    parser.add_argument('--timeout', type=float, default=600.0,
                       help='hard timeout in seconds per space group (0 disables, default 600)')
    parser.add_argument('--attempt-timeout', type=float, default=120.0,
                       help='hard timeout in seconds per single pyxtal attempt (0 disables, default 120)')

    parser.add_argument('--elements', type=str, required=True,
                       help='Comma-separated elements, e.g. "Si,C"')
    parser.add_argument('--ratio', type=str, required=True,
                       help='Comma-separated stoichiometric ratio, e.g. "1,1"')
    parser.add_argument('--per-group', type=int, required=True,
                       help='Max crystals per space group (overrides input file)')
    args = parser.parse_args()

    logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')

    config = DIM_CONFIG[args.dim]
    group_name = config['name']
    groups = config['groups']
    if args.groups is not None:
        requested = [int(g) for g in args.groups.split(',') if g.strip()]
        valid = set(config['groups'])
        groups = [g for g in requested if g in valid]
        skipped = [g for g in requested if g not in valid]
        if skipped:
            logging.warning(f"Ignoring out-of-range groups: {skipped}")
        if not groups:
            logging.error(f"No valid groups in --groups '{args.groups}'")
            return
    default_max_atoms = config['default_max_atoms']
    from_random_kwargs = config['from_random_kwargs']
    add_vacuum = config['add_vacuum']

    # 纯 CLI 传参（cifgen.inp 已移除）
    elements = [e.strip() for e in args.elements.split(',') if e.strip()]
    ratio = tuple(int(x) for x in args.ratio.split(',')) if args.ratio else tuple(1 for _ in elements)
    per_group = args.per_group or 50
    max_atoms = args.max_atoms or default_max_atoms
    inputs = [(elements, ratio, per_group, max_atoms)]
    logging.info(f"CLI input: elements={elements}, ratio={ratio}, per_group={per_group}, max_atoms={max_atoms}")

    if args.max_atoms is not None:
        inputs = [(elements, base_ratio, max_xtals, args.max_atoms) 
                 for elements, base_ratio, max_xtals, _ in inputs]

    max_workers_t = _safe_workers(args.workers)

    logging.info(f"Generating {args.dim}D crystals ({group_name}s {groups[0]}-{groups[-1]})")
    logging.info(f"Number of CPU cores to use: {max_workers_t} (timeout/group={args.timeout:g}s, "
                 f"timeout/attempt={args.attempt_timeout:g}s)")

    formula_tasks = {}
    seen_folders = set()
    for elements, base_ratio, max_xtals, max_atoms in inputs:
        folder_name = create_folder(elements, base_ratio)
        if folder_name in seen_folders:
            logging.warning(
                f"Duplicate composition '{folder_name}' detected in input; "
                f"skipping the redundant entry to avoid overwriting structures."
            )
            continue
        seen_folders.add(folder_name)
        formula_tasks[folder_name] = []
        for group in groups:
            formula_tasks[folder_name].append(
                (elements, base_ratio, max_xtals, max_atoms, group, folder_name,
                 args.max_attempts, args.dim, from_random_kwargs, group_name, add_vacuum,
                 args.timeout, args.attempt_timeout)
            )

    total_tasks = sum(len(t) for t in formula_tasks.values())
    logging.info(f"Total tasks to process: {total_tasks} across {len(formula_tasks)} formulas")
    logging.info(f"Starting parallel processing with {max_workers_t} workers")

    total_generated = 0
    for folder_name, tasks in formula_tasks.items():
        logging.info(f"Generating structures for {folder_name} ({len(tasks)} groups)...")

        all_entries = []
        # fork is preferred on Python 3.14 WSL/SSH (forkserver can fail with OSError 22);
        # _run_pool halves the worker count on fork OOM and falls back to spawn.
        for worker_result in _run_pool(
                tasks, max_workers_t,
                desc=f"Generating {folder_name} ({max_workers_t} workers)"):
            elements, grp_name, grp, num_xtals, max_xtals, entries = worker_result
            logging.info(f"Completed {elements} {grp_name} {grp}: {num_xtals}/{max_xtals} crystals")
            all_entries.extend(entries)

        abs_folder = os.path.abspath(folder_name)
        os.makedirs(abs_folder, exist_ok=True)

        seen_keys = set()
        unique_entries = []
        for sg, name, content in all_entries:
            key = (sg, name)
            if key in seen_keys:
                logging.warning(
                    f"Duplicate key sg={sg}, name={name} in {folder_name}; "
                    f"the later record will overwrite the earlier one. Skipping."
                )
                continue
            seen_keys.add(key)
            unique_entries.append((sg, name, content))
        total_generated += len(unique_entries)

        try:
            with CifDatabase(abs_folder) as db:
                db.init_db()
                if unique_entries:
                    records = [(sg, name, content, 'initial', None, None, folder_name)
                               for sg, name, content in unique_entries]
                    db.insert_batch(records)
                    logging.info(
                        f"Inserted {len(unique_entries)} structures into "
                        f"{abs_folder}/structures.db"
                    )
                else:
                    logging.warning(
                        f"No structures generated for {folder_name}; "
                        f"created empty structures.db"
                    )
        except Exception:
            logging.exception(
                f"Failed to write SQLite DB for {folder_name}; "
                f"continuing with remaining formulas."
            )

    logging.info(f"All {args.dim}D crystals generated and stored in SQLite databases.")
    if total_generated == 0:
        logging.error(
            "ERROR: generated 0 structures across %d tasks (max_attempts=%d, "
            "timeout=%gs/group, %gs/attempt, workers=%d). Try lowering --max-atoms, "
            "increasing --max-attempts/--timeout, or choosing a lighter element combination.",
            total_tasks, args.max_attempts, args.timeout, args.attempt_timeout,
            max_workers_t)
        sys.exit(2)
    logging.info("Total generated structures: %d", total_generated)

# --------------------------------------------------------------------------
# _read_sg_from_cif_header
# --------------------------------------------------------------------------

def _read_sg_from_cif_header(cif_path):
    """Read the space group number from the CIF header.

    Looks for ``_symmetry_Int_Tables_number`` / ``_space_group_IT_number``,
    consistent with the sym module renaming convention. Returns None if the
    header is missing or unparseable.
    """
    try:
        with open(cif_path, 'r', encoding='utf-8', errors='ignore') as f:
            for line in f:
                if '_symmetry_Int_Tables_number' in line:
                    parts = line.split()
                    if len(parts) >= 2:
                        val = parts[-1].strip("'\"")
                        if val.isdigit():
                            return int(val)
                    next_line = next(f, '').strip()
                    if next_line.isdigit():
                        return int(next_line)
                if '_space_group_IT_number' in line:
                    parts = line.split()
                    if len(parts) >= 2:
                        val = parts[-1].strip("'\"")
                        if val.isdigit():
                            return int(val)
                    next_line = next(f, '').strip()
                    if next_line.isdigit():
                        return int(next_line)
    except Exception:
        logger.debug("忽略异常：_read_sg_from_cif_header", exc_info=True)
    return None

# --------------------------------------------------------------------------
# identify_spacegroup
# --------------------------------------------------------------------------

def identify_spacegroup(cif_path, std_struct, sg_analyzed=None):
    """Determine the space group number used for grouping.

    Priority order:
    1. CIF header (``_symmetry_Int_Tables_number``), consistent with the sym
       module renaming convention.
    2. If the header is missing or is a placeholder P1 (typical of raw random
       CIFs), fall back to the actual symmetry analysis of the standardized
       structure, so that isomorphous structures with a placeholder header
       are still grouped together and deduplicated.

    Returns:
        int space group number (1 if unknown).
    """
    header_sg = _read_sg_from_cif_header(cif_path)
    if header_sg and header_sg != 1:
        return header_sg
    if sg_analyzed is not None:
        return sg_analyzed
    return header_sg or 1

# --------------------------------------------------------------------------
# get_standard_structure
# --------------------------------------------------------------------------

def get_standard_structure(structure):
    """Get the standardized primitive structure for comparison.

    Returns:
        (std_struct, sg_analyzed): standardized primitive structure and its
        space group number from actual symmetry analysis (None on failure).
    """
    try:
        sga = SpacegroupAnalyzer(structure, symprec=0.01)
        return sga.get_primitive_standard_structure(), sga.get_space_group_number()
    except Exception as e:
        print(f"  Warning: Standardization failed, using primitive cell. Error: {e}")
        return structure.get_primitive_structure(), None

# --------------------------------------------------------------------------
# get_unique_filename
# --------------------------------------------------------------------------

def get_unique_filename(base_name, used_names):
    """Generate a unique filename to avoid collisions."""
    stem = base_name.rsplit(".", 1)[0]
    suffix = ".cif"
    counter = 1
    new_name = base_name
    while new_name in used_names:
        new_name = f"{stem}_{counter}{suffix}"
        counter += 1
    used_names.add(new_name)
    return new_name

# --------------------------------------------------------------------------
# collect_cif_files
# --------------------------------------------------------------------------

def collect_cif_files(root=".", recursive=True):
    """Collect CIF files from directory."""
    cif_files = []
    if recursive:
        for dirpath, _, filenames in os.walk(root):
            for name in sorted(filenames):
                if name.lower().endswith(".cif"):
                    cif_files.append(os.path.join(dirpath, name))
    else:
        root_path = Path(root)
        for f in sorted(root_path.iterdir()):
            if f.is_file() and f.suffix.lower() == '.cif':
                cif_files.append(str(f))
    return cif_files

# --------------------------------------------------------------------------
# build_output_name
# --------------------------------------------------------------------------

def build_output_name(formula, sg_num, original_name):
    """Prefix the output filename with composition and SG for easy grouping.

    The original name is kept as the tail so the source file stays traceable.
    """
    if not original_name.startswith(f"{formula}_sg"):
        return f"{formula}_sg{sg_num}_{original_name}"
    return original_name

# --------------------------------------------------------------------------
# main
# --------------------------------------------------------------------------

def dedup_main():
    parser = argparse.ArgumentParser(
        description='CIF Deduplication - composition & space-group-aware structure matching',
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Strategy:
  1. Read space group number from CIF header (_symmetry_Int_Tables_number);
     if missing or placeholder P1, fall back to actual symmetry analysis
  2. Group structures by (reduced formula, space group)
  3. Keep at least one structure per space group
  4. Within each group, use StructureMatcher to remove duplicates
  5. Output filenames carry the formula/SG prefix (Fe2O3_sg167_xxx.cif)

--rdf: after exact StructureMatcher dedup, merge structurally
similar structures within each (composition, space group) using RDF
fingerprint distance (--threshold, default 0.2). Near-identical conformers
that cannot be superimposed exactly are collapsed to one representative
per fingerprint cluster. The log lists every merged file with its distance
so the effect can be inspected.

Examples:
  python -m mcta.seek._gen.generation dedup
  python -m mcta.seek._gen.generation dedup --input-dir ./relaxed
  python -m mcta.seek._gen.generation dedup --ltol 0.03
  python -m mcta.seek._gen.generation dedup --rdf --threshold 0.2
""",
    )
    parser.add_argument('--input-dir', '-d', default='.',
                        help='Directory containing CIF files (default: current directory)')
    parser.add_argument('--output-dir', '-o', default='0_s_cif',
                        help='Output directory for unique structures (default: 0_s_cif)')
    parser.add_argument('--ltol', type=float, default=0.1,
                        help='StructureMatcher length tolerance (default: 0.1)')
    parser.add_argument('--stol', type=float, default=0.1,
                        help='StructureMatcher site tolerance (default: 0.1)')
    parser.add_argument('--angle-tol', type=float, default=1,
                        help='StructureMatcher angle tolerance (default: 1)')
    parser.add_argument('--rdf', action='store_true',
                        help='After exact dedup, merge structurally similar structures within each '
                             'composition using RDF fingerprint distance (threshold: --threshold)')
    parser.add_argument('--threshold', type=float, default=0.2,
                        help='RDF fingerprint distance threshold for similar-structure merging '
                             '(default: 0.2)')
    parser.add_argument('--no-recursive', action='store_true',
                        help='Do not search subdirectories (flat mode)')
    args = parser.parse_args()

    input_dir = Path(args.input_dir)
    output_dir = Path(args.output_dir)
    output_dir.mkdir(exist_ok=True)

    recursive = not args.no_recursive
    cif_files = collect_cif_files(str(input_dir), recursive=recursive)

    if not cif_files:
        print(f"[dedup] No CIF files found in {input_dir}")
        return

    print(f"[dedup] Found {len(cif_files)} CIF files in {input_dir}")
    print(f"[dedup] StructureMatcher: ltol={args.ltol}, stol={args.stol}, angle_tol={args.angle_tol}")
    print()

    # ------------------------------------------------------------------
    # Step 1: Parse all structures, identify composition + space group
    # ------------------------------------------------------------------
    # comp_groups: {formula: {sg_num: [(cif_path, std_struct, sg_num), ...]}}
    comp_groups = defaultdict(lambda: defaultdict(list))
    parse_errors = 0

    for idx, cif_path in enumerate(cif_files, 1):
        rel_path = os.path.relpath(cif_path)
        print(f"[{idx}/{len(cif_files)}] Parsing: {rel_path}", end="")

        try:
            struct = read_structure(cif_path)
            std_struct, sg_analyzed = get_standard_structure(struct)
            sg_num = identify_spacegroup(cif_path, std_struct, sg_analyzed)
            formula = std_struct.composition.reduced_formula
            comp_groups[formula][sg_num].append((cif_path, std_struct, sg_num))
            print(f" -> {formula} / SG {sg_num}")
        except Exception as e:
            print(f" -> Error: {e}")
            parse_errors += 1
            continue

    total_parsed = sum(len(v) for sg_d in comp_groups.values() for v in sg_d.values())
    print(f"\n[dedup] Parsed successfully: {total_parsed}")
    print(f"[dedup] Parse errors: {parse_errors}")
    print(f"[dedup] Unique compositions found: {len(comp_groups)}")
    unique_sgs = {sg for sg_d in comp_groups.values() for sg in sg_d}
    print(f"[dedup] Unique space groups found: {len(unique_sgs)}")
    print()

    # ------------------------------------------------------------------
    # Step 2: Within each (formula, SG) group, deduplicate with StructureMatcher
    # ------------------------------------------------------------------
    matcher = StructureMatcher(
        ltol=args.ltol,
        stol=args.stol,
        angle_tol=args.angle_tol,
        primitive_cell=True,
    )

    kept_by_formula = defaultdict(list)
    total_kept = 0
    total_duplicates = 0

    for formula in sorted(comp_groups.keys()):
        sg_dict = comp_groups[formula]
        n_comp = sum(len(v) for v in sg_dict.values())
        print(f"=== Composition {formula}: {n_comp} structures ===")

        for sg_key in sorted(sg_dict.keys()):
            entries = sg_dict[sg_key]
            sg_label = str(sg_key)
            print(f"--- {formula} / SG {sg_label}: {len(entries)} structures ---")

            unique_in_sg = []

            for cif_path, std_struct, sg_num in entries:
                is_duplicate = False
                for ref_std in unique_in_sg:
                    try:
                        if matcher.fit(ref_std, std_struct):
                            is_duplicate = True
                            break
                    except Exception:
                        continue

                if is_duplicate:
                    print(f"  Duplicate: {os.path.basename(cif_path)}")
                    total_duplicates += 1
                else:
                    unique_in_sg.append(std_struct)
                    kept_by_formula[formula].append((cif_path, std_struct, sg_num))
                    print(f"  Kept: {os.path.basename(cif_path)}")
                    total_kept += 1

            print(f"  -> Kept {len(unique_in_sg)}/{len(entries)}")
            print()

    # ------------------------------------------------------------------
    # Step 3 (optional): merge structurally similar structures by fingerprint
    # Within each (formula, SG) group: RDF fingerprints carry no symmetry
    # information, so merging across space groups could collapse genuinely
    # different conformers that happen to share similar pair-distance
    # histograms. Keeping the merge inside each SG preserves the
    # at-least-one-per-SG guarantee.
    # ------------------------------------------------------------------
    total_merged = 0
    if args.rdf:
        print(f"[dedup] --rdf: RDF fingerprint threshold = {args.threshold}")
        for formula in sorted(kept_by_formula.keys()):
            sg_groups = defaultdict(list)
            for e in kept_by_formula[formula]:
                sg_groups[e[2]].append(e)
            kept_entries = []
            for sg_num in sorted(sg_groups.keys()):
                entries = sg_groups[sg_num]
                kept, merged = merge_similar_by_fingerprint(entries, args.threshold)
                for m_idx, r_idx, dist in merged:
                    print(f"  Similar-merged: {os.path.basename(entries[m_idx][0])} "
                          f"(RDF distance {dist:.3f} vs {os.path.basename(entries[r_idx][0])})")
                total_merged += len(merged)
                kept_entries.extend(kept)
            kept_by_formula[formula] = kept_entries
        print()

    # ------------------------------------------------------------------
    # Step 4: copy the surviving structures to the output directory
    # ------------------------------------------------------------------
    saved_filenames = set()
    for formula in sorted(kept_by_formula.keys()):
        for cif_path, std_struct, sg_num in kept_by_formula[formula]:
            original_name = os.path.basename(cif_path)
            safe_name = get_unique_filename(
                build_output_name(formula, sg_num, original_name),
                saved_filenames,
            )
            shutil.copy2(cif_path, output_dir / safe_name)

    print("=" * 60)
    print("[dedup] Deduplication complete!")
    print(f"  Compositions: {len(comp_groups)}")
    print(f"  Total structures: {total_parsed}")
    print(f"  Kept (unique): {total_kept - total_merged}")
    print(f"  Removed (duplicates): {total_duplicates}")
    if args.rdf:
        print(f"  Merged (similar): {total_merged}")
    print(f"  Output directory: {output_dir.absolute()}")
    print("=" * 60)

# --------------------------------------------------------------------------
# check_min_distance
# --------------------------------------------------------------------------

def check_min_distance(structure, min_distance):
    if len(structure) < 2:
        return True
    
    distances = structure.get_all_distances()
    np.fill_diagonal(distances, np.inf) 
    
    min_dist = np.min(distances)
    return min_dist >= min_distance

# --------------------------------------------------------------------------
# apply_lattice_strain
# --------------------------------------------------------------------------

def apply_lattice_strain(structure, strain_factor):
    new_structure = structure.copy()
    
    strain_tensor = np.random.uniform(-strain_factor, strain_factor, (3, 3))
    strain_tensor = (strain_tensor + strain_tensor.T) / 2 
    
    cell = new_structure.get_cell()
    
    new_cell = cell @ (np.eye(3) + strain_tensor)
    new_structure.set_cell(new_cell, scale_atoms=True)
    
    return new_structure

# --------------------------------------------------------------------------
# rotate_atoms
# --------------------------------------------------------------------------

def rotate_atoms(structure, rotation_probability, max_rotation_angle):
    new_structure = structure.copy()
    
    for i in range(len(new_structure)):
        if np.random.random() < rotation_probability:
            rotation_angles = np.random.uniform(-max_rotation_angle, max_rotation_angle, 3)
            rotation = R.from_euler('xyz', rotation_angles, degrees=True)
            
            pos = new_structure.positions[i]
            
            cell_center = new_structure.get_cell().sum(axis=0) / 2
            relative_pos = pos - cell_center
            
            rotated_pos = rotation.apply(relative_pos)
            
            new_structure.positions[i] = cell_center + rotated_pos
    
    return new_structure

# --------------------------------------------------------------------------
# calculate_structure_fingerprint
# --------------------------------------------------------------------------

def calculate_structure_fingerprint(structure, tolerance=0.1):
    cell_params = structure.cell.cellpar()
    
    scaled_positions = structure.get_scaled_positions()
    discrete_positions = np.round(scaled_positions / tolerance) * tolerance
    
    features = np.concatenate([
        cell_params,
        discrete_positions.flatten()
    ])
    
    return tuple(np.round(features, 6))

# --------------------------------------------------------------------------
# is_structure_unique
# --------------------------------------------------------------------------

def is_structure_unique(new_structure, existing_fingerprints, tolerance=0.1):
    new_fingerprint = calculate_structure_fingerprint(new_structure, tolerance)
    
    for existing_fp in existing_fingerprints:
        if len(new_fingerprint) != len(existing_fp):
            continue
            
        is_similar = all(abs(a - b) < tolerance for a, b in zip(new_fingerprint, existing_fp))
        if is_similar:
            return False
    
    return True

# --------------------------------------------------------------------------
# generate_modified_structure
# --------------------------------------------------------------------------

def generate_modified_structure(original_structure, params, existing_fingerprints, tolerance=0.1):
    max_attempts = 200  
    
    for attempt in range(max_attempts):
        new_structure = original_structure.copy()
        
        if np.random.random() < params['lattice_strain_probability']:
            new_structure = apply_lattice_strain(new_structure, params['max_strain'])
        
        random_stdev = np.random.uniform(params['stdev_min'], params['stdev_max'])
        random_seed = np.random.randint(1, 100000)
        rng = np.random.RandomState(random_seed)
        new_structure.rattle(stdev=random_stdev, rng=rng)
        
        if np.random.random() < params['atom_rotation_probability']:
            new_structure = rotate_atoms(new_structure, 
                                       params['rotation_probability_per_atom'],
                                       params['max_rotation_angle'])
        
        if (check_min_distance(new_structure, params['min_distance']) and
            is_structure_unique(new_structure, existing_fingerprints, tolerance)):
            return new_structure
    
    print(f"Warning: Could not generate unique structure satisfying minimum distance after {max_attempts} attempts")
    return None

# --------------------------------------------------------------------------
# read_params_from_file
# --------------------------------------------------------------------------

def read_params_from_file(filename='INPUT'):
    params = {
        'input_file': 'input.cif', 
        'num_structures': 100,
        'min_distance': 1.0,
        'stdev_min': 0.2,
        'stdev_max': 0.5,
        'lattice_strain_probability': 0.4,
        'max_strain': 0.03,
        'atom_rotation_probability': 0.3,
        'rotation_probability_per_atom': 0.15,
        'max_rotation_angle': 20.0,
        'similarity_tolerance': 0.1  
    }
    
    try:
        with open(filename, 'r') as f:
            for line in f:
                line = line.strip()
                if not line or line.startswith('#') or line.startswith('!'):
                    continue
                
                line = line.split('#')[0].split('!')[0].strip()
                
                if '=' in line:
                    key, value = line.split('=', 1)
                    key = key.strip()
                    value = value.strip()
                    
                    if key == 'input_file':
                        params[key] = value 
                    else:
                        try:
                            if '.' in value:
                                params[key] = float(value)
                            else:
                                params[key] = int(value)
                        except ValueError:
                            params[key] = value
    
    except FileNotFoundError:
        print(f"Warning: INPUT file '{filename}' not found. Using default parameters.")
    
    return params

# --------------------------------------------------------------------------
# main
# --------------------------------------------------------------------------

def run_mutate(params_file='INPUT', output_dir='mutated_structures',
               overrides=None, cif=None):
    """GEWUM mutate workflow (INPUT parameters, rattle/strain/rotation, uniqueness gate)."""
    params = read_params_from_file(params_file)
    if overrides:
        params.update({k: v for k, v in overrides.items() if v is not None})
    if cif:
        params['input_file'] = cif

    print("Parameters used:")
    for key, value in params.items():
        print(f"  {key}: {value}")

    input_file = params.get('input_file', 'input.cif')

    try:
        original_structure = read_atoms(input_file)

        distances = original_structure.get_all_distances()
        np.fill_diagonal(distances, np.inf)
        original_min_dist = np.min(distances)
        print(f"Input file: {input_file}")
        print(f"Min_dist: {original_min_dist:.3f}")
    except FileNotFoundError:
        print(f"Error: Input file '{input_file}' not found.")
        print("Please make sure the file exists or specify a different file in the INPUT file.")
        return
    except Exception as e:
        print(f"Error reading file '{input_file}': {e}")
        return

    if not os.path.exists(output_dir):
        os.makedirs(output_dir)
        
    successful_structures = 0
    duplicate_count = 0
    existing_fingerprints = []
    
    original_fingerprint = calculate_structure_fingerprint(original_structure, params.get('similarity_tolerance', 0.1))
    existing_fingerprints.append(original_fingerprint)
    
    i = 0
    while successful_structures < params['num_structures'] and i < params['num_structures'] * 3:  
        i += 1
        
        modified_structure = generate_modified_structure(
            original_structure, 
            params, 
            existing_fingerprints,
            params.get('similarity_tolerance', 0.1)
        )
        
        if modified_structure is not None:
            new_fingerprint = calculate_structure_fingerprint(
                modified_structure, 
                params.get('similarity_tolerance', 0.1)
            )
            existing_fingerprints.append(new_fingerprint)
            
            output_filename = f'{output_dir}/mutated_structure_{successful_structures+1}.cif'
            write_atoms(modified_structure, output_filename)
            successful_structures += 1
            
            distances = modified_structure.get_all_distances()
            np.fill_diagonal(distances, np.inf)
            actual_min_dist = np.min(distances)
            print(f"Generated structure {successful_structures}: min_dist = {actual_min_dist:.3f}")
        else:
            duplicate_count += 1
            print(f"Attempt {i}: Duplicate structure or failed to generate")
    
    original_output_filename = f'{output_dir}/original_structure.cif'
    write_atoms(original_structure, original_output_filename)
    print(f"Original structure saved as: {original_output_filename}")
    
    print(f"\nAll Done with {successful_structures}/{params['num_structures']} unique files")
    print(f"Duplicates skipped: {duplicate_count}")
    print(f"Total attempts: {i}")
    print(f"Total files in output directory: {successful_structures + 1} (including original structure)")


def mutate_main():
    return run_mutate()


def main(argv=None):
    """统一入口：generate（默认）/ dedup / mutate。"""
    parser = argparse.ArgumentParser(description='结构生成 / 去重 / 扰动工作流')
    parser.add_argument('mode', nargs='?', default='generate',
                        choices=['generate', 'dedup', 'mutate'], help='子命令（默认 generate）')
    ns, rest = parser.parse_known_args(argv)
    sys.argv = [sys.argv[0]] + rest
    {'generate': generator_main, 'dedup': dedup_main, 'mutate': mutate_main}[ns.mode]()


if __name__ == "__main__":
    main()

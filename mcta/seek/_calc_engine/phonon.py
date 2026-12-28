"""声子计算：helpers + workflow + umlip 驱动。
由原 phonon_helpers.py / phonon_workflow.py / phonon_umlip.py 合并而来。
"""

from ase import Atoms
from mcta import apply_plot_style, resol
from mcta.seek.seek import read_atoms
from phonopy import Phonopy
from phonopy.structure.atoms import PhonopyAtoms
import datetime
import os
from typing import List, Tuple
import numpy as np
from phonopy.phonon.band_structure import get_band_qpoints_and_path_connections
from tqdm import tqdm
import warnings
import glob
import argparse
from pymatgen.symmetry.bandstructure import HighSymmKpath
from pymatgen.io.ase import AseAtomsAdaptor


# --------------------------------------------------------------------------
# get_primitive_cell
# --------------------------------------------------------------------------

def get_primitive_cell(atoms: Atoms):
    """
    Get primitive cell from ASE atoms object
    Args:
        atoms (Atoms): ASE atoms object to provide lattice information
    """
    phonopy_atoms = Phonopy(
        to_phonopy_atoms(atoms), primitive_matrix="auto", log_level=2
    )
    primitive = phonopy_atoms.primitive
    atoms = to_ase_atoms(primitive)
    return atoms

# --------------------------------------------------------------------------
# to_phonopy_atoms
# --------------------------------------------------------------------------

def to_phonopy_atoms(atoms: Atoms):
    """
    Transform ASE atoms object to Phonopy object
    Args:
        atoms (Atoms): ASE atoms object to provide lattice informations.
    """
    phonopy_atoms = PhonopyAtoms(
        symbols=atoms.get_chemical_symbols(),
        cell=atoms.get_cell(),
        masses=atoms.get_masses(),
        positions=atoms.get_positions(),
    )
    return phonopy_atoms

# --------------------------------------------------------------------------
# to_ase_atoms
# --------------------------------------------------------------------------

def to_ase_atoms(phonopy_atoms):
    """
    Transform Phonopy object to ASE atoms object
    Args:
        phonopy_atoms (Phonopy): Phonopy object to provide lattice informations.
    """
    atoms = Atoms(
        symbols=phonopy_atoms.symbols,
        cell=phonopy_atoms.cell,
        masses=phonopy_atoms.masses,
        positions=phonopy_atoms.positions,
        pbc=True,
    )
    return atoms

# --------------------------------------------------------------------------
# PhononWorkflow
# --------------------------------------------------------------------------

class PhononWorkflow:
    """
    Phonon dispersion calculation workflow using phonopy.
    """

    def __init__(
        self,
        atoms: Atoms,
        find_prim: bool = False,
        work_dir: str = None,
        amplitude: float = 0.01,
        supercell_matrix: np.ndarray = None,
        qpoints_mesh: np.ndarray = None,
        band_path: List[Tuple[str, np.ndarray]] = None,
        band_npoints: int = 101,
        band_color: str = 'deepskyblue',
        output_png: str = None
    ):
        """
        Args:
            atoms: ASE atoms object with attached calculator.
            find_prim: Use primitive cell for phonon calculation.
            work_dir: Directory for phonon results.
            amplitude: Displacement magnitude in Angstrom.
            supercell_matrix: Supercell matrix (3,) or (3,3). Required.
            qpoints_mesh: Q-point mesh for IBZ integration.
            band_path: Custom band path [(label, qpoint), ...].
            band_npoints: Points per band segment.
            band_color: Band line color.
        """
        assert atoms.calc is not None, "Atoms must have an attached calculator"
        
        if find_prim:
            self.atoms = get_primitive_cell(atoms)
            self.atoms.calc = atoms.calc
        else:
            self.atoms = atoms
        
        if work_dir:
            self.work_dir = work_dir
        else:
            timestamp = datetime.datetime.now().strftime("%Y-%m-%d-%H-%M")
            self.work_dir = f"{timestamp}-{atoms.get_chemical_formula()}-phonon"
        
        self.amplitude = amplitude
        
        if supercell_matrix is None:
            raise ValueError("supercell_matrix is required")

        supercell_matrix = np.asarray(supercell_matrix)
        if supercell_matrix.shape == (3, 3):
            self.supercell_matrix = supercell_matrix
        elif supercell_matrix.shape == (3,):
            self.supercell_matrix = np.diag(supercell_matrix)
        else:
            raise ValueError("Supercell matrix must be (3,) or (3,3)")

        if qpoints_mesh is not None:
            qpoints_mesh = np.asarray(qpoints_mesh)
            assert qpoints_mesh.shape == (3,), "Qpoints mesh must be (3,)"
            self.qpoints_mesh = qpoints_mesh
        else:
            nrep = np.diag(self.supercell_matrix)
            self.qpoints_mesh = (6 * nrep if np.allclose(nrep, nrep[0]) else 3 * nrep).astype(int)
        
        self.band_path = band_path
        self.band_npoints = band_npoints
        self.band_color = band_color
        self.output_png = os.path.abspath(os.path.expanduser(output_png)) if output_png else None

    def compute_force_constants(self, atoms: Atoms, supercell_matrix: np.ndarray):
        """Calculate 2nd-order force constants."""
        print(f"Supercell matrix: \n{supercell_matrix}")
        
        phonon = Phonopy(
            to_phonopy_atoms(atoms),
            supercell_matrix=supercell_matrix,
            primitive_matrix="auto",
            log_level=2,
        )
        phonon.generate_displacements(distance=self.amplitude)
        
        supercells = phonon.supercells_with_displacements
        forces = []
        print("\nCalculating forces for displaced structures...")
        for sc in tqdm(supercells):
            ase_sc = to_ase_atoms(sc)
            ase_sc.calc = self.atoms.calc
            forces.append(ase_sc.get_forces())
        
        phonon.forces = np.array(forces)
        phonon.produce_force_constants()
        phonon.symmetrize_force_constants()
        
        return phonon

    def compute_phonon_spectrum(self, atoms: Atoms, phonon: Phonopy, k_point_mesh):
        """Calculate phonon band structure."""
        apply_plot_style()
        print(f"Q-points mesh: {k_point_mesh}")
        phonon.run_mesh(k_point_mesh)
        print(f"Computing phonon dispersion for {atoms.symbols}...\n")

        output_name = self.output_png or f"{atoms.symbols}_phonon_band.png"
        
        if self.band_path:
            labels = [p[0] for p in self.band_path]
            qpoints = [p[1] for p in self.band_path]
            path_segments = [[qpoints[i], qpoints[i+1]] for i in range(len(qpoints)-1)]
            
            print("Using custom band path:")
            for i, (start, end) in enumerate(path_segments):
                print(f"  {labels[i]} -> {labels[i+1]}")
            
            band_qpoints, connections = get_band_qpoints_and_path_connections(
                path_segments, npoints=self.band_npoints
            )
            phonon.run_band_structure(
                band_qpoints,
                path_connections=connections,
                labels=labels,
                is_band_connection=True,
                with_eigenvectors=False,
                is_legacy_plot=True
            )
            fig = phonon.plot_band_structure()
            phonon.write_yaml_band_structure()
        else:
            print("Using auto band structure")
            fig = phonon.auto_band_structure(plot=True, write_yaml=True)
        
        ax = fig.gca()
        for line in ax.get_lines():
            if len(set(line.get_xdata())) > 1:
                line.set_color(self.band_color)
        
        fig.savefig(output_name, dpi=resol(), bbox_inches='tight', transparent=True)
        phonon.save(settings={"force_constants": True})

    @staticmethod
    def check_imaginary_freq(phonon: Phonopy):
        """Check for imaginary frequencies (threshold: -0.1 THz)."""
        band_dict = phonon.get_band_structure_dict()
        frequencies = np.concatenate(
            [np.array(f).flatten() for f in band_dict["frequencies"]]
        )
        has_imaginary = np.any(frequencies < -0.1)
        if has_imaginary:
            print("Warning! Imaginary frequencies found!")
        return has_imaginary

    def run(self):
        """Execute the phonon workflow."""
        current_path = os.path.abspath(".")
        
        try:
            os.makedirs(self.work_dir, exist_ok=True)
            os.chdir(self.work_dir)
            
            phonon = self.compute_force_constants(self.atoms, self.supercell_matrix)
            
            self.compute_phonon_spectrum(self.atoms, phonon, self.qpoints_mesh)
            
            has_imaginary = self.check_imaginary_freq(phonon)
            
            return has_imaginary, phonon
            
        finally:
            os.chdir(current_path)

# --------------------------------------------------------------------------
# Expr
# --------------------------------------------------------------------------

warnings.filterwarnings("ignore", category=DeprecationWarning)

# --------------------------------------------------------------------------
# get_auto_band_path
# --------------------------------------------------------------------------

def get_auto_band_path(atoms):
    """
    Automatically generate high-symmetry band path from crystal structure.
    
    Args:
        atoms: ASE Atoms object
    
    Returns:
        List of (label, coordinates) tuples for band path
    """
    try:
        structure = (atoms if hasattr(atoms, "lattice")
                     else AseAtomsAdaptor().get_structure(atoms))
        kpath = HighSymmKpath(structure)
        
        path_labels = kpath.kpath['path']
        kpoints = kpath.kpath['kpoints']
        
        band_path = []
        for segment in path_labels:
            for label in segment:
                coords = kpoints[label]
                display_label = "G" if label == "\\Gamma" or label == "GAMMA" else label
                band_path.append((display_label, list(coords)))
        
        cleaned_path = [band_path[0]]
        for i in range(1, len(band_path)):
            if band_path[i][0] != band_path[i-1][0]:
                cleaned_path.append(band_path[i])
        
        return cleaned_path
        
    except Exception as e:
        print(f"Warning: Auto band path failed ({e}), using default cubic path")
        return [
            ("G", [0, 0, 0]),
            ("X", [0.5, 0, 0]),
            ("M", [0.5, 0.5, 0]),
            ("R", [0.5, 0.5, 0.5]),
            ("G", [0, 0, 0])
        ]

# --------------------------------------------------------------------------
# calculate_phonon
# --------------------------------------------------------------------------

def calculate_phonon(cif_file, work_directory="./tmp", model_path="MatterSim-v1.0.0-5M.pth",
                     device="cpu", supercell_matrix=None, band_path=None, 
                     band_npoints=201, amplitude=0.02, cleanup_yaml=True, auto_path=True,
                     band_color='purple', calculator=None, output_png=None):
    """
    Calculate phonon dispersion for a CIF structure.
    
    Args:
        cif_file: Path to input CIF file
        work_directory: Working directory for intermediate files
        model_path: Path to MatterSim model
        device: Computation device ('cpu' or 'cuda')
        supercell_matrix: Supercell matrix for phonon calculation
        band_path: Custom band path for dispersion (overrides auto_path)
        band_npoints: Number of points along band path
        amplitude: Displacement amplitude for force constants
        cleanup_yaml: Whether to delete intermediate YAML files
        auto_path: Automatically determine band path from structure symmetry
        band_color: Color of the band dispersion line (default: purple)
        output_png: Explicit PNG path; when given, save the band plot directly
            there instead of ``<work_directory>/<basename>/<symbols>_phonon_band.png``

    Returns:
        Tuple of (has_imaginary_modes, phonon_frequencies)
    """
    if supercell_matrix is None:
        supercell_matrix = np.diag([2, 2, 2])
    
    struc = read_atoms(cif_file)
    if calculator:
        from .umlip import build_calculator, parse_calc_spec
        calc_name, model = parse_calc_spec(calculator, model_path)
        struc.calc = build_calculator(calc_name, model, device)
    else:
        from .umlip import ensure_torch_jit_shim
        ensure_torch_jit_shim()
        from mattersim.forcefield.potential import MatterSimCalculator
        struc.calc = MatterSimCalculator(load_path=model_path, device=device)
    
    if band_path is None:
        if auto_path:
            band_path = get_auto_band_path(struc)
            print(f"  Auto band path: {' -> '.join([p[0] for p in band_path])}")
        else:
            band_path = [
                ("G", [0, 0, 0]),
                ("X", [0.5, 0, 0]),
                ("M", [0.5, 0.5, 0]),
                ("R", [0.5, 0.5, 0.5]),
                ("G", [0, 0, 0])
            ]
    
    base_name = os.path.splitext(os.path.basename(cif_file))[0]
    ph_work_dir = os.path.join(work_directory, base_name)
    
    ph = PhononWorkflow(
        atoms=struc,
        find_prim=True,
        work_dir=ph_work_dir,
        amplitude=amplitude,
        supercell_matrix=supercell_matrix,
        band_path=band_path,
        band_npoints=band_npoints,
        band_color=band_color,
        output_png=output_png
    )
    
    has_imag, phonons = ph.run()
    
    if cleanup_yaml:
        yaml_files = glob.glob(os.path.join(ph_work_dir, "*.yaml"))
        for yaml_file in yaml_files:
            try:
                os.remove(yaml_file)
            except OSError as e:
                print(f"Error deleting {yaml_file}: {e}")
    
    return has_imag, phonons

# --------------------------------------------------------------------------
# main
# --------------------------------------------------------------------------

def main(argv=None):
    """Main function for batch phonon calculation"""
    parser = argparse.ArgumentParser(description='Calculate phonon dispersion using MatterSim')
    parser.add_argument('--home', default='./tmp',
                        help='Working directory for intermediate files')
    parser.add_argument('-M', '--model', default='MatterSim-v1.0.0-5M.pth',
                        help='Path to MatterSim model')
    parser.add_argument('--device', '-d', default='cpu', choices=['cpu', 'cuda'],
                        help='Computation device')
    parser.add_argument('-x', '--supercell', type=int, nargs=3, default=[2, 2, 2],
                        help='Supercell dimensions (default: 2 2 2)')
    parser.add_argument('--no-auto-path', action='store_true',
                        help='Disable auto band path detection, use default cubic path')
    parser.add_argument('--band-path', type=str, default=None,
                        help='Custom band path, format: "G:0,0,0|X:0.5,0,0|M:0.5,0.5,0"')
    parser.add_argument('-i', '--input-dir', default='.',
                        help='Directory containing CIF files')
    parser.add_argument('--band-color', default='purple',
                        help='Color of the band dispersion line (default: purple)')
    parser.add_argument('-c', '--calc', '--calculator',
                        choices=['mattersim', 'dpa3'], default=None,
                        help='uMLIP calculator (default: mattersim)')
    args = parser.parse_args(argv)
    
    supercell_matrix = np.diag(args.supercell)
    
    custom_band_path = None
    if args.band_path:
        try:
            custom_band_path = []
            for point in args.band_path.split('|'):
                label, coords = point.split(':')
                coords = [float(x) for x in coords.split(',')]
                custom_band_path.append((label.strip(), coords))
            print(f"Using custom band path: {' -> '.join([p[0] for p in custom_band_path])}")
        except Exception as e:
            print(f"Error parsing band path: {e}")
            print('Format: "G:0,0,0|X:0.5,0,0|M:0.5,0.5,0"')
            return
    
    auto_path = not args.no_auto_path
    
    cif_files = [f for f in os.listdir(args.input_dir) if f.endswith('.cif')]
    
    if not cif_files:
        print(f"No CIF files found in {args.input_dir}")
        return
    
    print(f"Found {len(cif_files)} CIF files to process")
    
    results = []
    for cif_file in cif_files:
        cif_path = os.path.join(args.input_dir, cif_file)
        print(f"Processing: {cif_file}")
        
        try:
            has_imag, phonons = calculate_phonon(
                cif_path,
                work_directory=args.home,
                model_path=args.model,
                device=args.device,
                supercell_matrix=supercell_matrix,
                band_path=custom_band_path,
                auto_path=auto_path,
                band_color=args.band_color,
                calculator=args.calculator
            )
            
            print(f"  Has imaginary phonon: {has_imag}")
            print(f"  Phonon frequencies: {phonons}")
            results.append((cif_file, has_imag, phonons))
            
        except Exception as e:
            print(f"  Error: {e}")
            results.append((cif_file, None, str(e)))
    
    print("\n" + "=" * 60)
    print("PHONON CALCULATION SUMMARY")
    print("=" * 60)
    stable = sum(1 for r in results if r[1] == False)
    unstable = sum(1 for r in results if r[1] == True)
    failed = sum(1 for r in results if r[1] is None)
    print(f"Stable (no imaginary modes): {stable}")
    print(f"Unstable (has imaginary modes): {unstable}")
    print(f"Failed: {failed}")

# srss.py 的 _step_phonon 使用 compute_phonon 名称；保留别名兼容。
compute_phonon = calculate_phonon

"""三阶力常数（FC3）工作流 + 热导率入口。
由原 fc3_workflow.py / tc_fc3.py 合并而来；ph3cal.py 为旧副本，已删除。
"""

import os
import datetime
import numpy as np
from ase import Atoms
from mcta.seek.seek import read_atoms
from .phonon import get_primitive_cell, to_phonopy_atoms, to_ase_atoms
from phono3py import Phono3py
from phono3py.interface.phono3py_yaml import Phono3pyYaml
from typing import Optional
import glob
import argparse
from mattersim.forcefield.potential import MatterSimCalculator


# --------------------------------------------------------------------------
# FC3CalculationWorkflow
# --------------------------------------------------------------------------

class FC3CalculationWorkflow:
    """
    Workflow for generating displacements and computing third-order force constants (FC3)
    using phono3py and MatterSim.
    """

    def __init__(
        self,
        atoms: Atoms,
        find_prim: bool = False,
        work_dir: Optional[str] = None,
        supercell_matrix: Optional[np.ndarray] = None,
        max_atoms: Optional[int] = None,
    ):
        """
        Initialize the FC3CalculationWorkflow.

        Args:
            atoms: ASE Atoms object with structure and calculator attached
            find_prim: Whether to find the primitive cell
            work_dir: Directory to store results (default: auto-generated)
            supercell_matrix: Supercell matrix for phono3py (default: 2x2x2)
            max_atoms: Maximum atoms in supercell (optional)
        """
        assert atoms.calc is not None, "Atoms must have an attached calculator."
        
        if find_prim:
            self.atoms = get_primitive_cell(atoms)
            self.atoms.calc = atoms.calc
        else:
            self.atoms = atoms

        self.work_dir = work_dir or self._create_default_workdir()
        self.supercell_matrix = supercell_matrix if supercell_matrix is not None else np.diag([2, 2, 2])
        self.max_atoms = max_atoms

    def _create_default_workdir(self) -> str:
        """Create default work directory name with timestamp"""
        current_datetime = datetime.datetime.now().strftime("%Y-%m-%d-%H-%M")
        return f"{current_datetime}-{self.atoms.get_chemical_formula()}-fc3"

    def run(self) -> Phono3py:
        """
        Execute the FC3 calculation workflow:
        1. Generate displacements with phono3py
        2. Compute forces for FC3
        3. Compute FC3
        
        Returns:
            Phono3py object with computed FC3
        """
        current_path = os.path.abspath(".")
        try:
            os.makedirs(self.work_dir, exist_ok=True)
            os.chdir(self.work_dir)

            print(f"[FC3] Initializing phono3py with supercell matrix: {self.supercell_matrix.diagonal()}")
            unitcell_ph3 = to_phonopy_atoms(self.atoms)
            ph3 = Phono3py(
                unitcell_ph3,
                supercell_matrix=self.supercell_matrix,
                primitive_matrix='auto',
                log_level=2
            )
            ph3.generate_displacements()
            ph3.save("phono3py_disp.yaml")
            print("[FC3] Generated displacements: phono3py_disp.yaml")

            scs_with_disp = ph3.supercells_with_displacements
            forces_fc3 = []
            print(f"[FC3] Calculating forces for {len(scs_with_disp)} supercells...")
            
            for i, sc in enumerate(scs_with_disp):
                if (i + 1) % 10 == 0 or i == 0:
                    print(f"  Processing supercell {i + 1}/{len(scs_with_disp)}")
                atoms_sc = to_ase_atoms(sc)
                atoms_sc.calc = self.atoms.calc
                forces_fc3.append(atoms_sc.get_forces())

            num_atoms = len(ph3.supercell)
            forces_fc3 = np.array(forces_fc3).reshape(-1, num_atoms, 3)
            np.savetxt("FORCES_FC3", forces_fc3.reshape(-1, 3))
            print("[FC3] Forces saved: FORCES_FC3")

            ph3yml = Phono3pyYaml()
            ph3yml.read("phono3py_disp.yaml")
            ph3 = Phono3py(
                ph3yml.unitcell,
                supercell_matrix=ph3yml.supercell_matrix,
                primitive_matrix=ph3yml.primitive_matrix
            )
            ph3.dataset = ph3yml.dataset
            ph3.forces = forces_fc3

            print("[FC3] Computing third-order force constants...")
            ph3.produce_fc3()
            print("[FC3] FC3 calculation completed!")

            return ph3

        except Exception as e:
            print(f"[FC3] Error in workflow: {str(e)}")
            raise
        finally:
            os.chdir(current_path)

# --------------------------------------------------------------------------
# main
# --------------------------------------------------------------------------

def main(argv=None):
    parser = argparse.ArgumentParser(
        description='Calculate FC3 for thermal conductivity using MatterSim'
    )
    parser.add_argument(
        '-i', '--structure',
        default=None,
        help='Input CIF file (default: first .cif in current directory)'
    )
    parser.add_argument(
        '-x', '--supercell',
        type=int, nargs=3,
        default=[2, 2, 2],
        help='Supercell matrix diagonal (default: 2 2 2)'
    )
    parser.add_argument(
        '--device', '-d',
        default='cpu',
        choices=['cpu', 'cuda'],
        help='Device for MatterSim (default: cpu)'
    )
    parser.add_argument(
        '--home',
        default='./',
        help='Working directory for output (default: ./)'
    )
    parser.add_argument(
        '--find-prim',
        action='store_true',
        help='Find primitive cell before calculation'
    )
    args = parser.parse_args(argv)
    
    if args.structure:
        cif_file = args.structure
    else:
        cif_files = glob.glob("*.cif")
        if not cif_files:
            raise FileNotFoundError("No .cif file found in current directory")
        cif_file = cif_files[0]
    
    print("=" * 60)
    print("Thermal Conductivity - FC3 Calculation")
    print("=" * 60)
    print(f"  CIF file: {cif_file}")
    print(f"  Supercell: {args.supercell}")
    print(f"  Device: {args.device}")
    print("=" * 60)
    
    atoms = read_atoms(cif_file)
    
    model_path = "MatterSim-v1.0.0-1M.pth"
    calculator = MatterSimCalculator(load_path=model_path, device=args.device)
    atoms.calc = calculator
    
    workflow = FC3CalculationWorkflow(
        atoms=atoms,
        work_dir=args.home,
        supercell_matrix=np.diag(args.supercell),
        find_prim=args.find_prim
    )
    
    workflow.run()
    
    print("\n" + "=" * 60)
    print("FC3 calculation completed!")
    print("Output files: phono3py_disp.yaml, FORCES_FC3")
    print("Next step: Run tc_post.sh to compute thermal conductivity")
    print("=" * 60)

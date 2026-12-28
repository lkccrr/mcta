"""结构多样性选择器：基类 + 0D/1D/2D/3D 子类 + CLI 编排。
由原 selector_base.py / selector_0d~3d.py / select_structure.py 合并而来。
"""

import os
import numpy as np
from abc import ABC, abstractmethod
from pymatgen.core import Structure
from sklearn.cluster import KMeans
from sklearn.preprocessing import StandardScaler
from sklearn.decomposition import PCA
from tqdm import tqdm
import shutil
import random
from scipy.spatial.distance import pdist
import sys
import argparse
import multiprocessing as mp
from functools import partial
from mcta.seek._pipeline.parallel import _auto_workers


# --------------------------------------------------------------------------
# Try
# --------------------------------------------------------------------------

try:
    from dscribe.descriptors import SOAP, CoulombMatrix
    DSCRIBE_AVAILABLE = True
except ImportError:
    DSCRIBE_AVAILABLE = False

# --------------------------------------------------------------------------
# Try
# --------------------------------------------------------------------------

try:
    import hdbscan
    HDBSCAN_AVAILABLE = True
except ImportError:
    HDBSCAN_AVAILABLE = False

# --------------------------------------------------------------------------
# BaseStructureSelector
# --------------------------------------------------------------------------

class BaseStructureSelector(ABC):
    """
    Abstract base class for structure selectors.
    
    Provides common functionality:
    - File loading and featurization pipeline
    - Clustering algorithms (random, kmeans, medoid, maxmin)
    - Feature normalization
    - File operations (copy, move)
    
    Subclasses must implement:
    - extract_structure_features(): Dimension-specific feature extraction
    - get_descriptor_choices(): Available descriptor types for this dimension
    """
    
    def __init__(self, cif_directory, feature_settings=None):
        """
        Initialize the selector.
        
        Args:
            cif_directory: Directory containing CIF files (or formula dir with structures.db)
            feature_settings: Dict with feature extraction options
                - descriptor_type: Feature descriptor type
                - use_pca: Whether to apply PCA for high-dim features (default: True for soap/coulomb)
                - pca_variance: Variance ratio to preserve (default: 0.95)
                - pca_n_components: Fixed number of components (overrides pca_variance)
                - Additional dimension-specific options
        """
        self.cif_directory = cif_directory
        self.structures = {}
        self.features = {}
        self.file_list = []
        self.feature_settings = feature_settings or {}
        self.descriptor_type = self.feature_settings.get('descriptor_type', 'simple')
        
        self.use_pca = self.feature_settings.get('use_pca', None)  # Auto-detect
        self.pca_variance = self.feature_settings.get('pca_variance', 0.95)
        self.pca_n_components = self.feature_settings.get('pca_n_components', None)
        
        parent_dir = os.path.dirname(os.path.abspath(cif_directory))
        self._db_path = os.path.join(parent_dir, 'structures.db')
        self._use_db = os.path.isfile(self._db_path)
        if self._use_db:
            try:
                self._sg_number = int(os.path.basename(cif_directory))
            except ValueError:
                self._sg_number = None
                self._use_db = False
        else:
            self._sg_number = None
        
        self._validate_descriptor()
    
    def _validate_descriptor(self):
        """Validate that the requested descriptor is available."""
        if self.descriptor_type in ['soap', 'coulomb'] and not DSCRIBE_AVAILABLE:
            raise ImportError(
                f"{self.descriptor_type.upper()} descriptor requires dscribe package. "
                "Install with: pip install dscribe"
            )
    
    @property
    @abstractmethod
    def dimension_name(self) -> str:
        """Return the dimension name (e.g., '3D', '2D', '1D', '0D')."""
        pass
    
    @abstractmethod
    def get_descriptor_choices(self) -> list:
        """Return list of available descriptor types for this dimension."""
        pass
    
    @abstractmethod
    def extract_structure_features(self, structure) -> np.ndarray:
        """
        Extract numerical features from a structure.
        
        Args:
            structure: pymatgen Structure object
        
        Returns:
            numpy array of features
        """
        pass
    
    def load_and_featurize(self):
        """
        Load all CIF files and extract features.
        Applies PCA for high-dimensional features (SOAP, Coulomb) automatically.
        
        Supports reading from structures.db when present in the parent directory.
        
        Returns:
            Tuple of (file_list, normalized_features)
        """
        if self._use_db and self._sg_number is not None:
            return self._load_and_featurize_from_db()
        return self._load_and_featurize_from_fs()
    
    def _load_and_featurize_from_db(self):
        """Load CIF files from structures.db in the parent directory."""
        import sqlite3
        
        conn = sqlite3.connect(self._db_path)
        conn.row_factory = sqlite3.Row
        try:
            rows = conn.execute(
                "SELECT sg_number, cif_name, cif_content FROM structures WHERE sg_number = ? AND stage = 'initial' ORDER BY cif_name",
                (self._sg_number,)
            ).fetchall()
        finally:
            conn.close()
        
        if not rows:
            raise ValueError(f"No CIF files found in DB for SG={self._sg_number}: {self.cif_directory}")
        
        all_features = []
        valid_files = []
        
        desc_name = self.descriptor_type.upper()
        for row in tqdm(rows, desc=f"Featurizing {self.dimension_name} structures ({desc_name})"):
            try:
                cif_name = row['cif_name']
                structure = Structure.from_str(row['cif_content'], fmt='cif')
                
                features = self.extract_structure_features(structure)
                self.features[cif_name] = features
                all_features.append(features)
                valid_files.append(cif_name)
            except Exception as e:
                print(f"Error processing SG={row['sg_number']}/{row['cif_name']}: {e}")
        
        self.feature_matrix = np.array(all_features)
        self.scaler = StandardScaler()
        self.normalized_features = self.scaler.fit_transform(self.feature_matrix)
        self.file_list = valid_files
        
        original_dim = self.feature_matrix.shape[1]
        print(f"Successfully processed {len(self.file_list)} {self.dimension_name} structures (from DB)")
        print(f"Original feature dimension: {original_dim}")
        
        self._apply_pca_if_needed(original_dim)
        
        return self.file_list, self.normalized_features
    
    def _load_and_featurize_from_fs(self):
        """Load CIF files from filesystem (original behavior)."""
        cif_files = [f for f in os.listdir(self.cif_directory) if f.endswith('.cif')]
        
        if not cif_files:
            raise ValueError(f"No CIF files found in directory: {self.cif_directory}")
        
        all_features = []
        valid_files = []
        
        desc_name = self.descriptor_type.upper()
        for cif_file in tqdm(cif_files, desc=f"Featurizing {self.dimension_name} structures ({desc_name})"):
            try:
                file_path = os.path.join(self.cif_directory, cif_file)
                from mcta.seek.seek import read_structure
                structure = read_structure(file_path)
                
                features = self.extract_structure_features(structure)
                self.features[cif_file] = features
                all_features.append(features)
                valid_files.append(cif_file)
            except Exception as e:
                print(f"Error processing {cif_file}: {e}")
        
        self.feature_matrix = np.array(all_features)
        self.scaler = StandardScaler()
        self.normalized_features = self.scaler.fit_transform(self.feature_matrix)
        self.file_list = valid_files
        
        original_dim = self.feature_matrix.shape[1]
        print(f"Successfully processed {len(self.file_list)} {self.dimension_name} structures")
        print(f"Original feature dimension: {original_dim}")
        
        self._apply_pca_if_needed(original_dim)
        
        return self.file_list, self.normalized_features
    
    def _apply_pca_if_needed(self, original_dim):
        """
        Apply PCA dimensionality reduction for high-dimensional features.
        Auto-enabled for SOAP/Coulomb descriptors (>50 dimensions).
        """
        use_pca = self.use_pca
        if use_pca is None:
            use_pca = (self.descriptor_type in ['soap', 'coulomb'] and original_dim > 50)
        
        if not use_pca:
            return
        
        n_samples = len(self.file_list)
        if self.pca_n_components is not None:
            n_components = min(self.pca_n_components, n_samples, original_dim)
        else:
            n_components = self.pca_variance
        
        self.pca = PCA(n_components=n_components, random_state=42)
        self.normalized_features = self.pca.fit_transform(self.normalized_features)
        
        reduced_dim = self.normalized_features.shape[1]
        variance_explained = sum(self.pca.explained_variance_ratio_) * 100
        
        print(f"PCA: {original_dim}D -> {reduced_dim}D (preserved {variance_explained:.1f}% variance)")
    
    def random_selection(self, target_count=50):
        """Random sampling selection."""
        if len(self.file_list) <= target_count:
            return self.file_list

        random.seed(42 + os.getpid())
        return random.sample(self.file_list, target_count)
    
    def cluster_based_selection(self, target_count=50):
        """K-means clustering with random selection from each cluster."""
        if len(self.file_list) <= target_count:
            return self.file_list
        
        kmeans = KMeans(n_clusters=target_count, random_state=42, n_init=10)
        cluster_labels = kmeans.fit_predict(self.normalized_features)
        
        selected_files = []
        for cluster_id in range(target_count):
            cluster_indices = np.where(cluster_labels == cluster_id)[0]
            if len(cluster_indices) > 0:
                selected_idx = np.random.choice(cluster_indices)
                selected_files.append(self.file_list[selected_idx])
        
        return selected_files
    
    def medoid_based_selection(self, target_count=50):
        """K-means clustering with medoid (closest to centroid) selection."""
        if len(self.file_list) <= target_count:
            return self.file_list
        
        kmeans = KMeans(n_clusters=target_count, random_state=42, n_init=10)
        cluster_labels = kmeans.fit_predict(self.normalized_features)
        
        selected_files = []
        for cluster_id in range(target_count):
            cluster_indices = np.where(cluster_labels == cluster_id)[0]
            if len(cluster_indices) > 0:
                cluster_features = self.normalized_features[cluster_indices]
                centroid = kmeans.cluster_centers_[cluster_id]
                distances = np.linalg.norm(cluster_features - centroid, axis=1)
                medoid_idx = cluster_indices[np.argmin(distances)]
                selected_files.append(self.file_list[medoid_idx])
        
        return selected_files
    
    def maxmin_diversity_selection(self, target_count=50, batch_size=2000):
        """Maximum-minimum distance selection for maximum diversity."""
        if len(self.file_list) <= target_count:
            return self.file_list
        
        selected_indices = []
        remaining_indices = list(range(len(self.file_list)))
        
        first_idx = np.random.choice(remaining_indices)
        selected_indices.append(first_idx)
        remaining_indices.remove(first_idx)
        
        for i in range(min(target_count - 1, len(remaining_indices))):
            if i % 10 == 0:
                print(f"Selection progress: {i}/{target_count-1}")
                
            max_min_distance = -1
            best_candidate = None
            
            for j in range(0, len(remaining_indices), batch_size):
                batch_indices = remaining_indices[j:j+batch_size]
                batch_features = self.normalized_features[batch_indices]
                
                selected_features = self.normalized_features[selected_indices]
                distances = self._batch_distances(batch_features, selected_features)
                min_distances = np.min(distances, axis=1)
                
                batch_best_idx = np.argmax(min_distances)
                batch_best_distance = min_distances[batch_best_idx]
                
                if batch_best_distance > max_min_distance:
                    max_min_distance = batch_best_distance
                    best_candidate = batch_indices[batch_best_idx]
            
            if best_candidate is not None:
                selected_indices.append(best_candidate)
                remaining_indices.remove(best_candidate)
        
        return [self.file_list[i] for i in selected_indices]
    
    def hdbscan_selection(self, min_cluster_size=6, min_samples=3,
                         cluster_selection_epsilon=0.0, alpha=1.0,
                         keep_noise=True):
        """
        HDBSCAN clustering with automatic cluster count determination.
        Selects medoid (closest to cluster center) from each cluster.
        
        Args:
            min_cluster_size: Minimum size of clusters (default: 6)
            min_samples: Min samples for core points (default: 3)
            cluster_selection_epsilon: Distance threshold for merging clusters (default: 0.0)
                                      Larger values -> fewer, larger clusters
            alpha: Density decay parameter (default: 1.0)
                  Larger values -> stricter distance sensitivity
            keep_noise: Whether to retain noise points in the final selection (default: True)
                        True  -> keep all noise points (more structures preserved)
                        False -> discard noise points (only cluster medoids kept)
        
        Returns:
            Tuple of (selected_files, cluster_count, noise_count)
        """
        if not HDBSCAN_AVAILABLE:
            raise ImportError(
                "HDBSCAN method requires hdbscan package. "
                "Install with: pip install hdbscan"
            )
        
        if min_samples is None:
            min_samples = 3
        
        clusterer = hdbscan.HDBSCAN(
            min_cluster_size=min_cluster_size,
            min_samples=min_samples,
            metric='euclidean',
            cluster_selection_method='eom',
            cluster_selection_epsilon=cluster_selection_epsilon,
            alpha=alpha
        )
        cluster_labels = clusterer.fit_predict(self.normalized_features)
        
        unique_labels = set(cluster_labels)
        noise_label = -1
        valid_clusters = [l for l in unique_labels if l != noise_label]
        
        noise_count = int(np.sum(cluster_labels == noise_label))
        cluster_count = len(valid_clusters)
        
        print(f"HDBSCAN found {cluster_count} clusters, {noise_count} noise points")
        
        if cluster_count == 0:
            print("Warning: No clusters found. All points are noise - keeping all.")
            return self.file_list, 0, noise_count
        
        selected_files = []
        for cluster_id in valid_clusters:
            cluster_indices = np.where(cluster_labels == cluster_id)[0]
            cluster_features = self.normalized_features[cluster_indices]
            
            centroid = np.mean(cluster_features, axis=0)
            distances = np.linalg.norm(cluster_features - centroid, axis=1)
            medoid_idx = cluster_indices[np.argmin(distances)]
            selected_files.append(self.file_list[medoid_idx])
        
        noise_indices = np.where(cluster_labels == noise_label)[0]
        noise_files = [self.file_list[i] for i in noise_indices]
        
        if keep_noise:
            selected_files.extend(noise_files)
            print(f"Selected: {len(valid_clusters)} cluster medoids + {noise_count} noise points = {len(selected_files)} total")
        else:
            print(f"Selected: {len(valid_clusters)} cluster medoids (noise discarded: {noise_count} points)")
        
        return selected_files, cluster_count, noise_count
    
    def _batch_distances(self, features1, features2):
        """Calculate pairwise distances between two feature matrices."""
        return np.sqrt(((features1[:, np.newaxis, :] - features2[np.newaxis, :, :]) ** 2).sum(axis=2))
    
    def select(self, method='medoid', target_count=50, **kwargs):
        """
        Select structures using the specified method.
        
        Args:
            method: Selection method ('random', 'kmeans', 'medoid', 'maxmin', 'hdbscan')
            target_count: Number of structures to select (ignored for hdbscan)
            **kwargs: Additional method-specific parameters
                - hdbscan: min_cluster_size (default: 5), min_samples
        
        Returns:
            List of selected file names (for hdbscan, returns tuple with cluster info)
        """
        if method == 'random':
            return self.random_selection(target_count=target_count)
        elif method == 'kmeans':
            return self.cluster_based_selection(target_count=target_count)
        elif method == 'maxmin':
            return self.maxmin_diversity_selection(target_count=target_count)
        elif method == 'hdbscan':
            min_cluster_size = kwargs.get('min_cluster_size', 6)
            min_samples = kwargs.get('min_samples', 3)
            cluster_selection_epsilon = kwargs.get('cluster_selection_epsilon', 0.0)
            alpha = kwargs.get('alpha', 1.0)
            keep_noise = kwargs.get('keep_noise', True)
            return self.hdbscan_selection(
                min_cluster_size=min_cluster_size,
                min_samples=min_samples,
                cluster_selection_epsilon=cluster_selection_epsilon,
                alpha=alpha,
                keep_noise=keep_noise
            )
        else:  
            return self.medoid_based_selection(target_count=target_count)
    
    def copy_selected_structures(self, selected_files, output_dir):
        """Copy selected structures to output directory."""
        os.makedirs(output_dir, exist_ok=True)
        for file in selected_files:
            src_path = os.path.join(self.cif_directory, file)
            dst_path = os.path.join(output_dir, file)
            shutil.copy2(src_path, dst_path)
    
    def _extract_soap_features(self, structure, periodic=True, r_cut=6.0):
        """
        Extract SOAP descriptor features.
        
        Args:
            structure: pymatgen Structure object
            periodic: Whether to use periodic boundary conditions
            r_cut: SOAP cutoff radius
        
        Returns:
            numpy array of SOAP features
        """
        atoms = structure.to_ase_atoms()
        if not periodic:
            atoms.set_pbc([False, False, False])
        
        # sorted() so the SOAP feature-column order is deterministic across
        # processes/frames (set() iteration order is not stable).
        species = sorted(set(atoms.get_chemical_symbols()))
        
        n_max = self.feature_settings.get('soap_n_max', 4)
        l_max = self.feature_settings.get('soap_l_max', 4)
        r_cut = self.feature_settings.get('soap_r_cut', r_cut)
        
        soap = SOAP(
            species=species,
            r_cut=r_cut,
            n_max=n_max,
            l_max=l_max,
            periodic=periodic,
            average="inner",
            sparse=False
        )
        
        descriptor = soap.create(atoms)
        return descriptor.flatten()
    
    def _extract_coulomb_features(self, structure):
        """
        Extract Coulomb Matrix features (for 0D structures).
        
        Args:
            structure: pymatgen Structure object
        
        Returns:
            numpy array of Coulomb Matrix features
        """
        atoms = structure.to_ase_atoms()
        atoms.set_pbc([False, False, False])
        
        n_atoms_max = self.feature_settings.get('coulomb_n_atoms_max', 100)
        if len(atoms) > n_atoms_max:
            n_atoms_max = len(atoms)
        
        cm = CoulombMatrix(
            n_atoms_max=n_atoms_max,
            permutation="sorted_l2"
        )
        
        descriptor = cm.create(atoms)
        return descriptor.flatten()

# --------------------------------------------------------------------------
# StructureSelector0D
# --------------------------------------------------------------------------

class StructureSelector0D(BaseStructureSelector):
    """
    Structure selector for 0D structures (molecules, clusters, nanoparticles).
    
    Features optimized for 0D non-periodic structures:
    - Geometric features: atom count, radius, diameter, shape parameters
    - SOAP descriptor with periodic=False
    - Coulomb Matrix for molecular fingerprinting
    
    Supported descriptors:
    - simple: Handcrafted geometric features (fast, no dependencies)
    - soap: SOAP descriptor (non-periodic mode)
    - coulomb: Coulomb Matrix (fast, designed for molecules)
    """
    
    @property
    def dimension_name(self) -> str:
        return "0D"
    
    def get_descriptor_choices(self) -> list:
        return ['simple', 'soap', 'coulomb']
    
    def extract_structure_features(self, structure) -> np.ndarray:
        """Extract features based on descriptor type."""
        if self.descriptor_type == 'soap':
            r_cut = self.feature_settings.get('soap_r_cut', 5.0)
            return self._extract_soap_features(structure, periodic=False, r_cut=r_cut)
        elif self.descriptor_type == 'coulomb':
            return self._extract_coulomb_features(structure)
        else:
            return self._extract_simple_features(structure)
    
    def _extract_simple_features(self, structure) -> np.ndarray:
        """Extract handcrafted geometric features for 0D structures."""
        features = []
        cart_coords = structure.cart_coords
        num_atoms = len(structure)
        
        features.append(num_atoms)
        
        centroid = np.mean(cart_coords, axis=0)
        distances_to_center = np.linalg.norm(cart_coords - centroid, axis=1)
        
        features.append(np.max(distances_to_center))    
        features.append(np.mean(distances_to_center))   
        features.append(np.std(distances_to_center))    
        
        if num_atoms > 1:
            pairwise_distances = pdist(cart_coords)
            features.append(np.max(pairwise_distances))    
            features.append(np.mean(pairwise_distances))   
            features.append(np.min(pairwise_distances))    
            features.append(np.std(pairwise_distances))   
            
            features.append(np.percentile(pairwise_distances, 25))
            features.append(np.percentile(pairwise_distances, 75))
        else:
            features.extend([0.0] * 6)
        
        if num_atoms > 1:
            centered_coords = cart_coords - centroid
            gyration_radius = np.sqrt(np.mean(np.sum(centered_coords**2, axis=1)))
            features.append(gyration_radius)
            
            inertia_tensor = np.dot(centered_coords.T, centered_coords) / num_atoms
            eigenvalues = np.linalg.eigvalsh(inertia_tensor)
            eigenvalues = np.sort(eigenvalues)[::-1]  
            
            if eigenvalues[0] > 0:
                features.append(eigenvalues[1] / eigenvalues[0])  
                features.append(eigenvalues[2] / eigenvalues[0])  
            else:
                features.extend([1.0, 1.0])
        else:
            features.extend([0.0, 1.0, 1.0])
        
        return np.array(features)

# --------------------------------------------------------------------------
# StructureSelector1D
# --------------------------------------------------------------------------

class StructureSelector1D(BaseStructureSelector):
    """
    Structure selector for 1D structures (chains, nanowires, nanotubes).
    
    Features optimized for 1D structures:
    - SOAP descriptor with small r_cut to avoid vacuum interaction
    - Basic geometric features combined with SOAP
    
    Supported descriptors:
    - soap: SOAP descriptor (required for 1D, simple not supported)
    
    Note: Simple features alone are insufficient for 1D structures
          due to vacuum layers in non-periodic directions.
    """
    
    def __init__(self, cif_directory, feature_settings=None):
        """Initialize with SOAP as default descriptor."""
        feature_settings = feature_settings or {}
        feature_settings['descriptor_type'] = 'soap'
        
        if not DSCRIBE_AVAILABLE:
            raise ImportError(
                "1D structure selection requires SOAP descriptor. "
                "Install dscribe with: pip install dscribe"
            )
        
        super().__init__(cif_directory, feature_settings)
        
        self.periodic_direction = feature_settings.get('periodic_direction', 'z')
    
    @property
    def dimension_name(self) -> str:
        return "1D"
    
    def get_descriptor_choices(self) -> list:
        return ['soap']  # Only SOAP supported for 1D
    
    def _get_periodic_axis(self):
        """Get the index of the periodic direction."""
        direction_map = {'x': 0, 'y': 1, 'z': 2}
        return direction_map.get(self.periodic_direction, 2)
    
    def _get_non_periodic_axes(self):
        """Get indices of non-periodic directions (vacuum directions)."""
        axis = self._get_periodic_axis()
        return [i for i in range(3) if i != axis]
    
    def extract_structure_features(self, structure) -> np.ndarray:
        """Extract SOAP features with optional basic geometric features."""
        features = []
        
        if self.feature_settings.get('include_basic_features', True):
            basic_features = self._extract_basic_1d_features(structure)
            features.extend(basic_features)
        
        soap_features = self._extract_1d_soap_features(structure)
        features.extend(soap_features)
        
        return np.array(features)
    
    def _extract_basic_1d_features(self, structure) -> list:
        """Extract basic geometric features for 1D structures."""
        features = []
        lattice = structure.lattice
        
        p_axis = self._get_periodic_axis()
        np_axes = self._get_non_periodic_axes()
        
        abc = [lattice.a, lattice.b, lattice.c]
        
        chain_length = abc[p_axis]
        features.append(chain_length)
        
        num_atoms = len(structure)
        linear_density = num_atoms / chain_length
        features.append(linear_density)
        features.append(num_atoms)
        
        cross_section = abc[np_axes[0]] * abc[np_axes[1]]
        features.append(cross_section)
        
        all_coords = np.array([site.frac_coords for site in structure])
        chain_coords = all_coords[:, p_axis]
        
        features.append(np.mean(chain_coords))
        features.append(np.std(chain_coords))
        
        cross_coords = all_coords[:, np_axes]
        if len(cross_coords) > 1:
            cart_coords = structure.cart_coords[:, np_axes]
            max_spread = np.max(pdist(cart_coords, metric='euclidean'))
            features.append(max_spread)
        else:
            features.append(0.0)
        
        return features
    
    def _extract_1d_soap_features(self, structure) -> np.ndarray:
        """Extract SOAP features with r_cut constraint for 1D."""
        lattice = structure.lattice
        abc = [lattice.a, lattice.b, lattice.c]
        np_axes = self._get_non_periodic_axes()
        
        r_cut = self.feature_settings.get('soap_r_cut', 4.0)
        min_vacuum = min(abc[np_axes[0]], abc[np_axes[1]])
        if r_cut > min_vacuum / 2:
            r_cut = min_vacuum / 2 - 0.5
            if r_cut < 2.0:
                r_cut = 2.0
        
        return self._extract_soap_features(structure, periodic=True, r_cut=r_cut)

# --------------------------------------------------------------------------
# StructureSelector2D
# --------------------------------------------------------------------------

class StructureSelector2D(BaseStructureSelector):
    """
    Structure selector for 2D layered materials.
    
    Features optimized for 2D structures:
    - Area (a * b) instead of volume
    - 2D density (atoms per area)
    - Z-direction thickness
    - XY plane coordinate statistics
    
    Supported descriptors:
    - simple: Handcrafted 2D features (fast)
    - soap: SOAP descriptor with smaller r_cut (accurate)
    """
    
    @property
    def dimension_name(self) -> str:
        return "2D"
    
    def get_descriptor_choices(self) -> list:
        return ['simple', 'soap']
    
    def extract_structure_features(self, structure) -> np.ndarray:
        """Extract features based on descriptor type."""
        if self.descriptor_type == 'soap':
            r_cut = self.feature_settings.get('soap_r_cut', 5.0)  
            return self._extract_soap_features(structure, periodic=True, r_cut=r_cut)
        else:
            return self._extract_simple_features(structure)
    
    def _extract_simple_features(self, structure) -> np.ndarray:
        """Extract handcrafted features optimized for 2D structures."""
        features = []
        lattice = structure.lattice
        
        area = lattice.a * lattice.b
        features.append(area)
        
        num_atoms = len(structure)
        features.append(num_atoms / area)  
        features.append(num_atoms)
        
        if self.feature_settings.get('include_lattice_params', True):
            features.extend([lattice.a, lattice.b])
            features.append(lattice.a / lattice.b)  
        
        if self.feature_settings.get('include_position_stats', True):
            all_coords = np.array([site.frac_coords for site in structure])
            
            xy_coords = all_coords[:, :2]
            
            features.extend(np.mean(xy_coords, axis=0))  
            features.extend(np.std(xy_coords, axis=0))  
            
            if all_coords.shape[0] > 0:
                z_coords = all_coords[:, 2]
                z_thickness = (np.max(z_coords) - np.min(z_coords)) * lattice.c
                features.append(z_thickness)
            else:
                features.append(0.0)
                
            if len(xy_coords) > 1:
                cart_coords = structure.cart_coords[:, :2]  
                max_dist = np.max(pdist(cart_coords, metric='euclidean'))
                features.append(max_dist)
                
                avg_dist = np.mean(pdist(cart_coords, metric='euclidean'))
                features.append(avg_dist)
            else:
                features.extend([0.0, 0.0])

        return np.array(features)

# --------------------------------------------------------------------------
# StructureSelector3D
# --------------------------------------------------------------------------

class StructureSelector3D(BaseStructureSelector):
    """
    Structure selector for 3D periodic crystals.
    
    Features optimized for 3D structures:
    - Volume, density, atom count
    - Lattice parameters (a, b, c)
    - Fractional coordinate statistics
    
    Supported descriptors:
    - simple: Handcrafted features (fast)
    - soap: SOAP descriptor (accurate)
    """
    
    @property
    def dimension_name(self) -> str:
        return "3D"
    
    def get_descriptor_choices(self) -> list:
        return ['simple', 'soap']
    
    def extract_structure_features(self, structure) -> np.ndarray:
        """Extract features based on descriptor type."""
        if self.descriptor_type == 'soap':
            r_cut = self.feature_settings.get('soap_r_cut', 6.0)
            return self._extract_soap_features(structure, periodic=True, r_cut=r_cut)
        else:
            return self._extract_simple_features(structure)
    
    def _extract_simple_features(self, structure) -> np.ndarray:
        """Extract handcrafted features for 3D crystals."""
        features = []
        
        features.append(structure.volume)
        features.append(structure.density)
        features.append(len(structure))
        
        if self.feature_settings.get('include_lattice_params', True):
            lattice = structure.lattice
            features.extend([lattice.a, lattice.b, lattice.c])

        if self.feature_settings.get('include_position_stats', True):
            all_coords = np.array([site.frac_coords for site in structure])
            
            features.extend(np.mean(all_coords, axis=0))  
            features.extend(np.std(all_coords, axis=0))   
            
            if len(all_coords) > 1:
                max_dist = np.max(pdist(all_coords, metric='euclidean'))
                features.append(max_dist)
            else:
                features.append(0.0)

        return np.array(features)

# --------------------------------------------------------------------------
# get_selector_class
# --------------------------------------------------------------------------

def get_selector_class(dimension):
    """Get the appropriate selector class for the dimension."""
    selector_map = {
        '3d': StructureSelector3D,
        '2d': StructureSelector2D,
        '1d': StructureSelector1D,
        '0d': StructureSelector0D,
    }
    if dimension in selector_map:
        return selector_map[dimension]
    raise ValueError(f"Unknown dimension: {dimension}")

# --------------------------------------------------------------------------
# get_group_range
# --------------------------------------------------------------------------

def get_group_range(dimension):
    """Get the symmetry group range for the dimension."""
    ranges = {
        '3d': (2, 231),   # Space groups 2-230
        '2d': (2, 81),    # Layer groups 2-80
        '1d': (2, 76),    # Rod groups 2-75
        '0d': None        # No symmetry groups for 0D
    }
    return ranges.get(dimension)

# --------------------------------------------------------------------------
# get_descriptor_choices
# --------------------------------------------------------------------------

def get_descriptor_choices(dimension):
    """Get available descriptor choices for the dimension."""
    choices = {
        '3d': ['simple', 'soap'],
        '2d': ['simple', 'soap'],
        '1d': ['soap'],  
        '0d': ['simple', 'soap', 'coulomb']
    }
    return choices.get(dimension, ['simple'])

# --------------------------------------------------------------------------
# _build_log_section
# --------------------------------------------------------------------------

def _build_log_section(dimension, method, feature_settings, selector, target_count,
                       hdbscan_params, cluster_count, noise_count,
                       all_cif_files, selected_files, unselected_files):
    """Build one selection_log.txt section (as a single string).

    Used for both DB and FS modes so the text content stays identical.
    For DB mode, several sections are concatenated into a single per-formula log.
    """
    lines = []
    if selector._use_db and selector._sg_number is not None:
        lines.append(f"===== SG {selector._sg_number} =====\n")
    lines.append(f"Dimension: {dimension.upper()}\n")
    lines.append(f"Selection method: {method}\n")
    lines.append(f"Descriptor: {feature_settings.get('descriptor_type', 'simple')}\n")
    if selector._use_db:
        lines.append(f"Storage: SQLite (SG={selector._sg_number})\n")
    if method == 'hdbscan':
        hdbscan_keep = hdbscan_params.get('keep_noise', True) if hdbscan_params else True
        lines.append(f"HDBSCAN clusters: {cluster_count}\n")
        lines.append(f"HDBSCAN noise points: {noise_count}\n")
        lines.append(f"HDBSCAN keep_noise: {hdbscan_keep}\n")
    else:
        lines.append(f"Target count: {target_count}\n")
    lines.append(f"Total CIF files: {len(all_cif_files)}\n")
    lines.append(f"Selected: {len(selected_files)}\n")
    lines.append(f"Removed: {len(unselected_files)}\n\n")
    lines.append("Selected files:\n")
    for file in selected_files:
        lines.append(f"  {file}\n")
    lines.append("\n")
    return "".join(lines)

# --------------------------------------------------------------------------
# process_single_directory
# --------------------------------------------------------------------------

def process_single_directory(input_dir, dimension, method, target_count, feature_settings, folder_name="", hdbscan_params=None):
    """Process a single directory containing CIF files.

    Returns:
        (success, n_selected, n_removed, log_info)
        log_info is either None (FS mode wrote its own log already) or a dict
        {'target_path': '<formula_dir>/selection_log.txt', 'text': '<section>'} 
        for DB mode, so the caller can aggregate sections per formula and write once.
    """
    print(f"\n{'='*50}")
    print(f"Processing: {folder_name or input_dir}")
    print(f"{'='*50}")

    SelectorClass = get_selector_class(dimension)
    selector = SelectorClass(input_dir, feature_settings)

    try:
        file_list, features = selector.load_and_featurize()

        if method != 'hdbscan' and len(file_list) <= target_count:
            print(f"Skipping: only {len(file_list)} files (target: {target_count})")
            return True, len(file_list), 0, None

        cluster_count = None
        noise_count = None
        if method == 'hdbscan':
            hdbscan_params = hdbscan_params or {}
            result = selector.select(method=method, **hdbscan_params)
            selected_files, cluster_count, noise_count = result
            print(f"HDBSCAN auto-selected {len(selected_files)} structures ({cluster_count} clusters)")
        else:
            selected_files = selector.select(method=method, target_count=target_count)
            print(f"Selected {len(selected_files)} structures using {method} method")

        all_cif_files = [f for f in os.listdir(input_dir) if f.endswith('.cif')] if not selector._use_db else file_list
        unselected_files = [f for f in all_cif_files if f not in selected_files]

        log_info = None

        if selector._use_db and selector._sg_number is not None:
            parent_dir = os.path.dirname(os.path.abspath(input_dir))
            from mcta.seek.srss import CifDatabase
            with CifDatabase(parent_dir) as db:
                db.update_stage_batch(
                    [(selector._sg_number, file) for file in unselected_files],
                    'removed'
                )
            print(f"Marked {len(unselected_files)} structures as 'removed' in DB")

            section = _build_log_section(
                dimension, method, feature_settings, selector, target_count,
                hdbscan_params, cluster_count, noise_count,
                all_cif_files, selected_files, unselected_files,
            )
            log_info = {
                'target_path': os.path.join(parent_dir, 'selection_log.txt'),
                'text': section,
            }
        else:
            remove_dir = os.path.join(input_dir, 'remove')
            os.makedirs(remove_dir, exist_ok=True)
            for file in unselected_files:
                src_path = os.path.join(input_dir, file)
                dst_path = os.path.join(remove_dir, file)
                shutil.move(src_path, dst_path)
            print(f"Moved {len(unselected_files)} files to {remove_dir}")

            log_file = os.path.join(input_dir, 'selection_log.txt')
            with open(log_file, 'w') as f:
                f.write(_build_log_section(
                    dimension, method, feature_settings, selector, target_count,
                    hdbscan_params, cluster_count, noise_count,
                    all_cif_files, selected_files, unselected_files,
                ))

        return True, len(selected_files), len(unselected_files), log_info

    except Exception as e:
        print(f"Error processing {input_dir}: {e}")
        import traceback
        traceback.print_exc()
        return False, 0, 0, None

# --------------------------------------------------------------------------
# process_directory_wrapper
# --------------------------------------------------------------------------

def process_directory_wrapper(args, dimension, method, target_count, feature_settings, hdbscan_params=None):
    """Wrapper for multiprocessing."""
    folder_path, folder_name = args
    return process_single_directory(folder_path, dimension, method, target_count, feature_settings, folder_name, hdbscan_params)

# --------------------------------------------------------------------------
# _flush_db_logs
# --------------------------------------------------------------------------

def _flush_db_logs(results):
    """Aggregate DB-mode log sections per formula directory and write once."""
    grouped = {}
    for r in results:
        if len(r) < 4 or r[3] is None:
            continue
        info = r[3]
        grouped.setdefault(info['target_path'], []).append(info['text'])
    for target_path, sections in grouped.items():
        try:
            with open(target_path, 'w') as f:
                for sec in sections:
                    f.write(sec)
        except OSError as e:
            print(f"Warning: failed to write {target_path}: {e}")

# --------------------------------------------------------------------------
# find_directories_to_process
# --------------------------------------------------------------------------

def find_directories_to_process(base_dir, dimension):
    """Find all directories with CIF files based on dimension.

    Supports two input levels:
      1. base_dir = top working directory containing formula subdirs
         e.g. base_dir/Na2Cl2/1/*.cif
      2. base_dir = a single formula directory directly
         e.g. base_dir/1/*.cif  (auto-detected when group subdirs exist)

    Also supports SQLite-based storage via structures.db.
    """
    directories = []
    group_range = get_group_range(dimension)

    db_path = os.path.join(base_dir, 'structures.db')
    use_db = os.path.isfile(db_path)

    if use_db:
        import sqlite3
        conn = sqlite3.connect(db_path)
        conn.row_factory = sqlite3.Row
        try:
            rows = conn.execute(
                "SELECT DISTINCT sg_number FROM structures WHERE stage = 'initial' ORDER BY sg_number"
            ).fetchall()
        finally:
            conn.close()

        folder_name = os.path.basename(os.path.normpath(base_dir))
        for row in rows:
            sg = row['sg_number']
            subdir_path = os.path.join(base_dir, str(sg))
            directories.append((subdir_path, f"{folder_name}/{sg}"))
        if directories:
            return directories

    if group_range:
        has_group_subdirs = any(
            os.path.isdir(os.path.join(base_dir, str(num)))
            for num in range(group_range[0], group_range[1])
        )
        if has_group_subdirs:
            folder_name = os.path.basename(os.path.normpath(base_dir))
            for num in range(group_range[0], group_range[1]):
                subdir_path = os.path.join(base_dir, str(num))
                if os.path.exists(subdir_path) and os.path.isdir(subdir_path):
                    cif_files = [f for f in os.listdir(subdir_path) if f.endswith('.cif')]
                    if cif_files:
                        directories.append((subdir_path, f"{folder_name}/{num}"))
            if directories:
                return directories

    for folder in os.listdir(base_dir):
        folder_path = os.path.join(base_dir, folder)

        if not os.path.isdir(folder_path):
            continue

        formula_db = os.path.join(folder_path, 'structures.db')
        if os.path.isfile(formula_db) and group_range:
            import sqlite3
            conn = sqlite3.connect(formula_db)
            conn.row_factory = sqlite3.Row
            try:
                rows = conn.execute(
                    "SELECT DISTINCT sg_number FROM structures WHERE stage = 'initial' ORDER BY sg_number"
                ).fetchall()
            finally:
                conn.close()
            prev_count = len(directories)
            for row in rows:
                sg = row['sg_number']
                subdir_path = os.path.join(folder_path, str(sg))
                directories.append((subdir_path, f"{folder}/{sg}"))
            if len(directories) > prev_count:
                continue  

        if group_range:
            for num in range(group_range[0], group_range[1]):
                subdir_path = os.path.join(folder_path, str(num))
                if os.path.exists(subdir_path) and os.path.isdir(subdir_path):
                    cif_files = [f for f in os.listdir(subdir_path) if f.endswith('.cif')]
                    if cif_files:
                        directories.append((subdir_path, f"{folder}/{num}"))
        else:
            cif_files = [f for f in os.listdir(folder_path) if f.endswith('.cif')]
            if cif_files:
                directories.append((folder_path, folder))
            else:
                for subdir in os.listdir(folder_path):
                    subdir_path = os.path.join(folder_path, subdir)
                    if os.path.isdir(subdir_path):
                        cif_files = [f for f in os.listdir(subdir_path) if f.endswith('.cif')]
                        if cif_files:
                            directories.append((subdir_path, f"{folder}/{subdir}"))

    return directories

# --------------------------------------------------------------------------
# main
# --------------------------------------------------------------------------

def main(argv=None):
    parser = argparse.ArgumentParser(
        description="Unified Structure Selection - Select diverse structures for all dimensions",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  # 3D structures (space groups)
  python structure_select.py --dim 3d --method medoid --target 30
  
  # 2D materials (layer groups) with SOAP
  python structure_select.py --dim 2d --method medoid --target 20 --descriptor soap
  
  # 1D chains (SOAP required)
  python structure_select.py --dim 1d --method medoid --target 15
  
  # 0D molecules with Coulomb Matrix
  python structure_select.py --dim 0d --method medoid --target 20 --descriptor coulomb
  
  # HDBSCAN auto-selection (automatic cluster count)
  python structure_select.py --dim 3d --method hdbscan --min-cluster 5
  
  # Single directory mode
  python structure_select.py --dim 3d --method maxmin --target 50 --single-dir ./cifs
        """
    )
    
    parser.add_argument('--dim', '-D',
                        required=True,
                        choices=['3d', '2d', '1d', '0d'],
                        help='Structure dimension (3d/2d/1d/0d)')
    parser.add_argument('--method', '-m', 
                        choices=['random', 'kmeans', 'medoid', 'maxmin', 'hdbscan'],
                        default='medoid',
                        help='Selection method (default: medoid)')
    parser.add_argument('--target', '-t', 
                        type=int, default=30,
                        help='Target number of structures per directory (default: 30, ignored for hdbscan)')
    parser.add_argument('--input-dir', '-i',
                        default='.',
                        help='Base input directory (default: current directory)')
    parser.add_argument('--single-dir', '-s',
                        help='Process a single directory instead of searching for subdirectories')
    parser.add_argument('--workers', '-w',
                        type=int, default=None,
                        help='Number of parallel workers (default: auto-detected CPUs)')
    parser.add_argument('--descriptor', '-d',
                        default=None,
                        help='Feature descriptor type (default depends on dimension)')
    parser.add_argument('--soap-r-cut',
                        type=float, default=None,
                        help='SOAP cutoff radius')
    parser.add_argument('--soap-n-max',
                        type=int, default=4,
                        help='SOAP radial basis (default: 4)')
    parser.add_argument('--soap-l-max',
                        type=int, default=4,
                        help='SOAP angular basis (default: 4)')
    parser.add_argument('--coulomb-max',
                        type=int, default=100,
                        help='Max atoms for Coulomb Matrix (default: 100, 0D only)')
    parser.add_argument('--periodic-dir', '-p',
                        choices=['x', 'y', 'z'],
                        default='z',
                        help='Periodic direction for 1D structure (default: z)')
    parser.add_argument('--min-cluster',
                        type=int, default=5,
                        help='HDBSCAN minimum cluster size (default: 5, moderate filtering)')
    parser.add_argument('--min-samples',
                        type=int, default=3,
                        help='HDBSCAN min samples for core points (default: 3)')
    parser.add_argument('--cluster-eps',
                        type=float, default=0.0,
                        help='HDBSCAN distance threshold for merging clusters (default: 0.0, auto)')
    parser.add_argument('--alpha',
                        type=float, default=1.0,
                        help='HDBSCAN density decay parameter (default: 1.0, moderate)')
    parser.add_argument('--drop-noise',
                        action='store_true',
                        default=False,
                        help='Discard HDBSCAN noise points (default: keep noise points)')
    parser.add_argument('--no-pca',
                        action='store_true',
                        help='Disable auto PCA for high-dim features (SOAP/Coulomb)')
    parser.add_argument('--pca-var',
                        type=float, default=0.95,
                        help='PCA variance ratio to preserve (default: 0.95 = 95%%)')
    parser.add_argument('--pca-comp',
                        type=int, default=None,
                        help='Fixed PCA components (overrides pca-variance)')
    
    args = parser.parse_args(argv)
    
    valid_descriptors = get_descriptor_choices(args.dim)
    if args.descriptor is None:
        args.descriptor = valid_descriptors[0]
    elif args.descriptor not in valid_descriptors:
        print(f"Error: Descriptor '{args.descriptor}' not available for {args.dim.upper()}")
        print(f"Available descriptors: {', '.join(valid_descriptors)}")
        sys.exit(1)
    
    if args.soap_r_cut is None:
        default_r_cuts = {'3d': 6.0, '2d': 5.0, '1d': 4.0, '0d': 5.0}
        args.soap_r_cut = default_r_cuts[args.dim]
    
    feature_settings = {
        'descriptor_type': args.descriptor,
        'soap_r_cut': args.soap_r_cut,
        'soap_n_max': args.soap_n_max,
        'soap_l_max': args.soap_l_max,
        'coulomb_n_atoms_max': args.coulomb_max,
        'periodic_direction': args.periodic_dir,
        'include_lattice_params': True,
        'include_position_stats': True,
        'include_basic_features': True,
        'use_pca': None if not args.no_pca else False,
        'pca_variance': args.pca_var,
        'pca_n_components': args.pca_comp
    }
    
    hdbscan_params = {
        'min_cluster_size': args.min_cluster,
        'min_samples': args.min_samples,
        'cluster_selection_epsilon': args.cluster_eps,
        'alpha': args.alpha,
        'keep_noise': not args.drop_noise
    }
    
    dim_names = {'3d': '3D Crystal', '2d': '2D Material', '1d': '1D Chain', '0d': '0D Cluster'}
    
    print(f"{dim_names[args.dim]} Structure Selection")
    print(f"{'='*50}")
    print(f"Dimension: {args.dim.upper()}")
    print(f"Method: {args.method}")
    print(f"Descriptor: {args.descriptor}")
    if args.method == 'hdbscan':
        print(f"HDBSCAN min_cluster_size: {args.min_cluster}")
        if args.min_samples:
            print(f"HDBSCAN min_samples: {args.min_samples}")
        if args.cluster_eps > 0:
            print(f"HDBSCAN epsilon: {args.cluster_eps}")
        if args.alpha != 1.0:
            print(f"HDBSCAN alpha: {args.alpha}")
        print(f"HDBSCAN keep_noise: {not args.drop_noise}")
    else:
        print(f"Target count: {args.target}")
    print(f"Input directory: {os.path.abspath(args.input_dir)}")
    if args.descriptor == 'soap':
        print(f"SOAP params: r_cut={args.soap_r_cut}, n_max={args.soap_n_max}, l_max={args.soap_l_max}")
    elif args.descriptor == 'coulomb':
        print(f"Coulomb Matrix: n_atoms_max={args.coulomb_max}")
    if args.dim == '1d':
        print(f"Periodic direction: {args.periodic_dir}")
    print(f"{'='*50}")
    
    if args.single_dir:
        success, selected, removed, log_info = process_single_directory(
            args.single_dir, args.dim, args.method, args.target, feature_settings,
            hdbscan_params=hdbscan_params if args.method == 'hdbscan' else None
        )
        if log_info is not None:
            _flush_db_logs([(success, selected, removed, log_info)])
        print(f"\nResult: {'Success' if success else 'Failed'}")
        print(f"Selected: {selected}, Removed: {removed}")
        return
    
    directories = find_directories_to_process(args.input_dir, args.dim)
    
    if not directories:
        print("No directories with CIF files found!")
        group_range = get_group_range(args.dim)
        if group_range:
            print("Expected structure: input_dir/formula/group_number/*.cif")
        else:
            print("Expected structure: input_dir/formula/*.cif")
        return
    
    print(f"Found {len(directories)} directories to process")
    
    if args.workers is None:
        args.workers = _auto_workers()
    if args.workers > 1:
        print(f"Using {args.workers} parallel workers")
        with mp.Pool(processes=args.workers) as pool:
            worker_func = partial(
                process_directory_wrapper,
                dimension=args.dim,
                method=args.method,
                target_count=args.target,
                feature_settings=feature_settings,
                hdbscan_params=hdbscan_params if args.method == 'hdbscan' else None
            )
            results = pool.map(worker_func, directories)
    else:
        results = []
        for dir_path, dir_name in directories:
            result = process_single_directory(
                dir_path, args.dim, args.method, args.target, feature_settings, dir_name,
                hdbscan_params=hdbscan_params if args.method == 'hdbscan' else None
            )
            results.append(result)
    
    _flush_db_logs(results)
    
    success_count = sum(1 for r in results if r[0])
    total_selected = sum(r[1] for r in results)
    total_removed = sum(r[2] for r in results)
    
    print(f"\n{'='*50}")
    print(f"{args.dim.upper()} Selection Summary")
    print(f"{'='*50}")
    print(f"Directories processed: {len(directories)}")
    print(f"Successful: {success_count}")
    print(f"Total structures selected: {total_selected}")
    print(f"Total structures removed: {total_removed}")

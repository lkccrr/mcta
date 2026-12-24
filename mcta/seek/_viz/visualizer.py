"""结构特征可视化类 StructureVisualizer（mcta.seek._viz 子模块）。"""
from __future__ import annotations

from .common import datetime, os, ProcessPoolExecutor, plt, np, StandardScaler, PCA, tqdm, UMAP_AVAILABLE, DSCRIBE_AVAILABLE, detect_stages_db_aware, load_structure, entry_to_path, entry_basename, umap
from .evolution_data import _find_cif_files_evolution


class StructureVisualizer:
    """
    Feature extraction + dimensionality reduction + plotting for CIF datasets.

    Reuses the feature-extraction methods from the existing selector classes
    (base_selector / selector_0d-3d) without performing any selection.
    """

    DEFAULT_RCUT = {'3d': 6.0, '2d': 5.0, '1d': 4.0, '0d': 5.0}

    def __init__(self, dim, descriptor='simple', feature_settings=None):
        """
        Args:
            dim: Dimension string ('3d', '2d', '1d', '0d').
            descriptor: Feature descriptor type ('simple', 'soap', 'coulomb').
            feature_settings: Optional dict passed to the selector (soap_r_cut,
                soap_n_max, soap_l_max, pca_variance, ...).
        """
        self.dim = dim.lower()
        self.descriptor = descriptor.lower()
        self.feature_settings = dict(feature_settings or {})
        self.feature_settings.setdefault('descriptor_type', self.descriptor)

        self._validate()

        from .diversity import _get_selector_class
        SelectorClass = _get_selector_class(self.dim)
        self._selector = SelectorClass.__new__(SelectorClass)
        self._selector.feature_settings = self.feature_settings
        self._selector.descriptor_type = self.descriptor

        if self.dim == '1d':
            self._selector.periodic_direction = self.feature_settings.get(
                'periodic_direction', 'z')

    def _validate(self):
        valid_descriptors = {
            '3d': ['simple', 'soap'],
            '2d': ['simple', 'soap'],
            '1d': ['soap'],
            '0d': ['simple', 'soap', 'coulomb'],
        }
        choices = valid_descriptors.get(self.dim, [])
        if self.descriptor not in choices:
            raise ValueError(
                f"Descriptor '{self.descriptor}' is not available for {self.dim.upper()}. "
                f"Choose from: {choices}"
            )
        if self.descriptor in ('soap', 'coulomb') and not DSCRIBE_AVAILABLE:
            raise ImportError(
                f"{self.descriptor.upper()} descriptor requires dscribe package. "
                "Install with: pip install dscribe"
            )

    def extract_features(self, cif_dir, mode=None, workers=1):
        """
        Extract features from all CIF files found (recursively) in *cif_dir*.

        Args:
            cif_dir: Directory containing CIF files.
            mode: Collection strategy passed to _find_cif_files_evolution.
                  See _find_cif_files_evolution for details.
            workers: Number of parallel workers (1 = serial).

        Returns:
            (features: np.ndarray, file_list: list[str])
        """
        cif_paths = _find_cif_files_evolution(cif_dir, mode=mode)
        if not cif_paths:
            raise FileNotFoundError(
                f"[Visualize] No CIF files found in directory: {cif_dir}"
            )
        return self._extract_features_from_paths(cif_paths, workers=workers)

    def _extract_features_from_paths(self, cif_paths, workers=1):
        """
        Extract features from a pre-collected list of CIF file paths.

        Handles featurization, normalization (StandardScaler), and optional
        PCA in one pass.  Used internally by both :meth:`extract_features`
        and :meth:`_auto_collect_features`.

        Args:
            cif_paths: list of absolute CIF file paths.
            workers: Number of parallel workers (1 = serial).

        Returns:
            (features: np.ndarray, valid_files: list[str])
        """
        all_features = []
        valid_files = []

        from .diversity import _featurize_worker
        desc_label = self.descriptor.upper()
        if workers > 1:
            tasks = [(p, self.dim, self.descriptor, self.feature_settings) for p in cif_paths]
            with ProcessPoolExecutor(max_workers=workers) as pool:
                for path, feat, err in tqdm(pool.map(_featurize_worker, tasks, chunksize=max(1, len(tasks)//workers//4)),
                                             total=len(tasks), desc=f"[Visualize] Featurizing ({desc_label})"):
                    if feat is not None:
                        all_features.append(feat)
                        valid_files.append(path)
                    else:
                        print(f"[Visualize] Error processing {entry_basename(path)}: {err}")
        else:
            for path in tqdm(cif_paths, desc=f"[Visualize] Featurizing ({desc_label})"):
                try:
                    structure = load_structure(path)
                    feat = self._extract_single(structure)
                    all_features.append(feat)
                    valid_files.append(path)
                except Exception as e:
                    print(f"[Visualize] Error processing {entry_basename(path)}: {e}")

        if not all_features:
            raise RuntimeError(
                "[Visualize] No structures could be featurized from the given paths"
            )

        feature_matrix = np.array(all_features)
        print(f"[Visualize] Featurized {len(valid_files)} structures, "
              f"feature dim = {feature_matrix.shape[1]}")

        scaler = StandardScaler()
        normalised = scaler.fit_transform(feature_matrix)

        pca_variance = self.feature_settings.get('pca_variance', 0.95)
        if self.descriptor in ('soap', 'coulomb') and normalised.shape[1] > 50:
            n_components = min(pca_variance, normalised.shape[0], normalised.shape[1])
            pca = PCA(n_components=n_components, random_state=42)
            normalised = pca.fit_transform(normalised)
            var_explained = sum(pca.explained_variance_ratio_) * 100
            print(f"[Visualize] PCA: {feature_matrix.shape[1]}D -> "
                  f"{normalised.shape[1]}D ({var_explained:.1f}% variance)")

        return normalised, valid_files

    def _auto_collect_features(self, cif_dirs, workers=1):
        """
        Automatically collect and extract features for RD workflow stages
        from one or more CIF directories.

        For each directory the method checks for ``remove/`` and ``relaxed/``
        sub-directories (at any nesting level) and infers which workflow
        stages are present:

        * **total** - all CIF files excluding ``relaxed/``
        * **selected** - CIF files chosen by selection and sent to relaxation.
          When the DB carries a pre-relax CIF snapshot
          (``cif_content_initial`` populated by recent RD runs), this stage
          returns the *pre-relax* geometry of the rows currently at
          ``stage='relaxed'`` - i.e. exactly the structures that were
          selected. Together with the ``relaxed`` stage this gives a true
          per-row before/after comparison in the UMAP plot. Falls back to the
          legacy ``stage != 'removed'`` rule (reading ``cif_content``) when
          no snapshot is available.
        * **relaxed** - CIF files only inside ``relaxed/`` (the post-relax
          live CIF). Only when a ``relaxed/`` directory / DB rows exist.

        All CIF paths for a given stage are pooled across directories so
        that normalization (StandardScaler + optional PCA) is applied once
        on the merged set.

        Args:
            cif_dirs: list of directory paths.

        Returns:
            features_dict:    ``{'total': ndarray, ...}``
            file_lists_dict:  ``{'total': [path, ...], ...}``
            (only stages that were detected are included)
        """
        dir_info = {}  
        has_remove_any = False
        has_relaxed_any = False

        for cif_dir in cif_dirs:
            info = detect_stages_db_aware(cif_dir)
            dir_info[cif_dir] = info
            has_remove_any = has_remove_any or info['remove']
            has_relaxed_any = has_relaxed_any or info['relaxed']

            print(f"[Visualize] Auto-detecting workflow stages in: {cif_dir}")
            if info['remove']:
                print("[Visualize]   Found 'remove/' subdirectories "
                      "\u2192 will extract selected structures")
            else:
                print("[Visualize]   No 'remove/' subdirectories found")
            if info['relaxed']:
                print("[Visualize]   Found 'relaxed/' subdirectories "
                      "\u2192 will extract relaxed structures")
            else:
                print("[Visualize]   No 'relaxed/' subdirectories found")
            if info.get('initial', False):
                print("[Visualize]   Pre-relax CIF snapshot column detected "
                      "\u2192 'selected' will use the snapshot (true before/after)")
            stages_here = ['total']
            if info['remove']:
                stages_here.append('selected')
            if info['relaxed']:
                stages_here.append('relaxed')
            print(f"[Visualize]   Stages detected: {', '.join(stages_here)}")

        stages = ['total']
        if has_remove_any:
            stages.append('selected')
        if has_relaxed_any:
            stages.append('relaxed')

        stage_paths = {s: [] for s in stages}
        stage_dir_counts = {s: 0 for s in stages}

        for cif_dir in cif_dirs:
            info = dir_info[cif_dir]
            for stage in stages:
                if stage == 'selected' and not info['remove']:
                    continue
                if stage == 'relaxed' and not info['relaxed']:
                    continue
                if not has_remove_any and not has_relaxed_any:
                    mode = None  
                else:
                    mode = stage
                paths = _find_cif_files_evolution(cif_dir, mode=mode)
                if paths:
                    stage_paths[stage].extend(paths)
                    stage_dir_counts[stage] += 1

        stage_dir_counts['total'] = len(cif_dirs)

        print("[Visualize] --- Summary ---")
        for stage in stages:
            n_files = len(stage_paths[stage])
            n_dirs = stage_dir_counts[stage]
            print(f"[Visualize] {stage.capitalize()} structures: "
                  f"{n_files} files from {n_dirs} director{'y' if n_dirs == 1 else 'ies'}")

        # ------------------------------------------------------------------
        # Shared featurization pipeline.
        #
        # Previously each stage called _extract_features_from_paths
        # independently, which fit a **separate** StandardScaler (+ optional
        # PCA) per stage.  This destroyed the relative scale between stages:
        # features of 'selected' (a proper subset of 'total') ended up in a
        # different normalised space, so UMAP could not align them, and the
        # comparison plot showed selected and total as disjoint clouds even
        # though one is a subset of the other.
        #
        # Fix: collect all **unique** (by entry_to_path) structures across
        # all stages, featurize them **once** with a shared scaler + PCA,
        # then slice the resulting feature vectors back by stage.
        # ------------------------------------------------------------------
        unique_paths = []
        feat_key_by_path = {}  # entry_to_path(key) -> (stage, original_path)
        seen = set()
        for stage in stages:
            for p in stage_paths[stage]:
                key = entry_to_path(p) if not isinstance(p, str) else p
                if key not in seen:
                    seen.add(key)
                    unique_paths.append(p)

        if not unique_paths:
            return {}, {}

        print(f"\n[Visualize] Featurizing {len(unique_paths)} unique structures "
              "in one pass (shared StandardScaler + PCA)\n")
        pooled_features, pooled_valid = self._extract_features_from_paths(
            unique_paths, workers=workers
        )

        feat_by_key = {}
        for i, p in enumerate(pooled_valid):
            key = entry_to_path(p) if not isinstance(p, str) else p
            feat_by_key[key] = pooled_features[i]

        features_dict = {}
        file_lists_dict = {}

        for stage in stages:
            paths = stage_paths[stage]
            if not paths:
                print(f"[Visualize] Skipping '{stage}' \u2013 no CIF files found")
                continue
            flist = []
            feats = []
            for p in paths:
                key = entry_to_path(p) if not isinstance(p, str) else p
                vec = feat_by_key.get(key)
                if vec is None:
                    continue
                feats.append(vec)
                flist.append(p)
            if not feats:
                print(f"[Visualize] Skipping '{stage}' \u2013 no CIF files survived featurization")
                continue
            features_dict[stage] = np.array(feats)
            file_lists_dict[stage] = flist
            print(f"[Visualize] '{stage}' final: {len(flist)} structures "
                  f"({features_dict[stage].shape[1]}-D shared feature space)")

        return features_dict, file_lists_dict

    def _extract_single(self, structure):
        """Dispatch to the correct feature-extraction method."""
        if self.descriptor == 'soap':
            default_rcut = self.DEFAULT_RCUT.get(self.dim, 6.0)
            r_cut = self.feature_settings.get('soap_r_cut', default_rcut)
            if self.dim == '1d':
                return self._selector._extract_1d_soap_features(structure)
            periodic = self.dim in ('3d', '2d', '1d')
            return self._selector._extract_soap_features(
                structure, periodic=periodic, r_cut=r_cut)
        elif self.descriptor == 'coulomb':
            return self._selector._extract_coulomb_features(structure)
        else:
            return self._selector._extract_simple_features(structure)

    def reduce_dimensions(self, features_dict, method='umap', **kwargs):
        """
        Reduce feature matrices to 2D for plotting.

        Args:
            features_dict: dict mapping label -> np.ndarray of features.
                Convention: 'total' is the reference dataset;
                others ('selected', 'relaxed', ...) are projected into the
                same space.
            method: 'umap' or 'tsne'.
            **kwargs: Extra parameters forwarded to the reducer.

        Returns:
            dict[str, np.ndarray]  - same keys, each value is (N, 2).
        """
        method = method.lower()

        if method == 'umap':
            result = self._reduce_umap(features_dict, **kwargs)
        elif method == 'tsne':
            result = self._reduce_tsne(features_dict, **kwargs)
        else:
            raise ValueError(f"Unknown reduction method: {method}. Use 'umap' or 'tsne'.")

        self._last_reduction_method = method
        return result

    def _reduce_umap(self, features_dict, **kwargs):
        if not UMAP_AVAILABLE:
            raise ImportError(
                "umap-learn is required for UMAP visualization. "
                "Install with: pip install umap-learn"
            )
    
        params = dict(
            n_neighbors=30, min_dist=0.3, n_components=2,
            random_state=42, metric='euclidean', low_memory=True,
        )
        params.update(kwargs)
    
        keys = list(features_dict.keys())
        arrays = [features_dict[k] for k in keys]
        sizes = [a.shape[0] for a in arrays]
        combined = np.vstack(arrays)

        # Deduplicate: identical feature vectors (e.g. 'selected' entries
        # that also appear in 'total') MUST receive the exact same UMAP
        # coordinate.  Without deduplication UMAP's SGD treats each row
        # index independently and can drift duplicates apart.
        unique_feats, inverse = np.unique(combined, axis=0, return_inverse=True)
        print(f"[Visualize] Running UMAP on {unique_feats.shape[0]} unique "
              f"feature vectors (from {combined.shape[0]} total incl. duplicates) \u2026")

        reducer = umap.UMAP(**params)
        reduced_unique = reducer.fit_transform(unique_feats)
        all_reduced = reduced_unique[inverse]
    
        reduced = {}
        offset = 0
        for key, sz in zip(keys, sizes):
            reduced[key] = all_reduced[offset:offset + sz]
            offset += sz
            print(f"[Visualize]   '{key}': {sz} points")
    
        return reduced

    def _reduce_tsne(self, features_dict, **kwargs):
        from sklearn.manifold import TSNE

        params = dict(n_components=2, perplexity=30, random_state=42)
        params.update(kwargs)

        keys = list(features_dict.keys())
        if 'total' in keys:
            keys.remove('total')
            keys.insert(0, 'total')

        arrays = [features_dict[k] for k in keys]
        sizes = [a.shape[0] for a in arrays]
        combined = np.vstack(arrays)

        print(f"[Visualize] Running t-SNE on {combined.shape[0]} points ...")
        reducer = TSNE(**params)
        all_reduced = reducer.fit_transform(combined)

        reduced = {}
        offset = 0
        for key, sz in zip(keys, sizes):
            reduced[key] = all_reduced[offset:offset + sz]
            offset += sz

        return reduced

    DATASET_STYLES = {
        'total':    {'color': '#CCCCCC', 'alpha': 0.4, 's': 10, 'zorder': 1,
                     'label_prefix': 'Total'},
        'selected': {'color': '#F7B801', 'alpha': 0.7, 's': 14, 'zorder': 2,
                     'label_prefix': 'Selected'},
        'relaxed':  {'color': '#4ECDC4', 'alpha': 0.7, 's': 15, 'zorder': 3,
                     'label_prefix': 'Relaxed'},
    }

    def plot_comparison(self, reduced_dict, output_path, title=None, dpi=300):
        """
        Multi-dataset scatter plot.

        Args:
            reduced_dict: dict[str, np.ndarray] - 2-col arrays.
            output_path: File path for the saved figure.
            title: Optional plot title.
            dpi: Output resolution.
        """
        fig, ax = plt.subplots(figsize=(10, 8))

        method_label = self._guess_method_label()

        draw_order = sorted(
            reduced_dict.keys(),
            key=lambda k: self.DATASET_STYLES.get(k, {}).get('zorder', 10)
        )

        for key in draw_order:
            coords = reduced_dict[key]
            style = self.DATASET_STYLES.get(key, {
                'color': '#999999', 'alpha': 0.6, 's': 12, 'zorder': 5,
                'label_prefix': key.capitalize()
            })
            label = f"{style['label_prefix']} (n={len(coords)})"
            ax.scatter(
                coords[:, 0], coords[:, 1],
                s=style['s'], alpha=style['alpha'], c=style['color'],
                edgecolors='none', marker='o', rasterized=True,
                label=label, zorder=style['zorder'],
            )

        ax.set_xlabel(f"{method_label} Dimension 1", fontsize=12)
        ax.set_ylabel(f"{method_label} Dimension 2", fontsize=12)
        if title:
            ax.set_title(title, fontsize=14, fontweight='bold', pad=15)
        ax.legend(loc='upper right', fontsize=10, markerscale=2,
                  framealpha=0.9)

        for spine in ax.spines.values():
            spine.set_linewidth(0.5)

        ax.set_facecolor('white')
        fig.set_facecolor('white')
        plt.tight_layout()
        os.makedirs(os.path.dirname(os.path.abspath(output_path)), exist_ok=True)
        plt.savefig(output_path, dpi=dpi, bbox_inches='tight',
                    facecolor='white', edgecolor='none')
        plt.close(fig)
        print(f"[Visualize] Saved comparison plot -> {output_path}")

    def plot_density(self, reduced_data, output_path, title=None, dpi=300):
        """
        2D density heatmap of a single reduced dataset using hexbin.

        Args:
            reduced_data: np.ndarray of shape (N, 2).
            output_path: File path for saved figure.
            title: Optional plot title.
            dpi: Output resolution.
        """
        fig, ax = plt.subplots(figsize=(10, 8))

        method_label = self._guess_method_label()

        hb = ax.hexbin(
            reduced_data[:, 0], reduced_data[:, 1],
            gridsize=60, cmap='YlOrRd', mincnt=1,
        )
        cb = fig.colorbar(hb, ax=ax, label='Count')

        ax.set_xlabel(f"{method_label} Dimension 1", fontsize=12)
        ax.set_ylabel(f"{method_label} Dimension 2", fontsize=12)
        if title:
            ax.set_title(title, fontsize=14, fontweight='bold', pad=15)

        for spine in ax.spines.values():
            spine.set_linewidth(0.5)

        ax.set_facecolor('white')
        fig.set_facecolor('white')
        plt.tight_layout()
        os.makedirs(os.path.dirname(os.path.abspath(output_path)), exist_ok=True)
        plt.savefig(output_path, dpi=dpi, bbox_inches='tight',
                    facecolor='white', edgecolor='none')
        plt.close(fig)
        print(f"[Visualize] Saved density plot  -> {output_path}")

    def _guess_method_label(self):
        """Heuristic label for axis (UMAP / t-SNE)."""
        if getattr(self, '_last_reduction_method', None) == 'tsne':
            return "t-SNE"
        return "UMAP"

    def save_features(self, features_dict, file_lists_dict, output_path):
        """
        Save feature matrices and file lists to a .npz archive.

        Args:
            features_dict:    {'total': ndarray, 'selected': ndarray, ...}
            file_lists_dict:  {'total': [path, ...], 'selected': [path, ...], ...}
            output_path:      Path for the .npz file.
        """
        save_kwargs = {
            'meta_dim': np.array([self.dim]),
            'meta_descriptor': np.array([self.descriptor]),
        }
        for key in features_dict:
            save_kwargs[f'features_{key}'] = features_dict[key]
        for key in file_lists_dict:
            # file_lists_dict entries can be 3-tuples or 4-tuples;
            # convert to path string first to avoid inhomogeneous-shape
            # errors from np.array(tuple, dtype=str).
            paths = [entry_to_path(f) if isinstance(f, tuple) else f
                     for f in file_lists_dict[key]]
            save_kwargs[f'files_{key}'] = np.array(paths, dtype=str)

        os.makedirs(os.path.dirname(os.path.abspath(output_path)), exist_ok=True)
        np.savez_compressed(output_path, **save_kwargs)
        print(f"[Visualize] Saved features -> {output_path}")

    @staticmethod
    def load_features(input_path):
        """
        Load a .npz archive previously saved by :meth:`save_features`.

        Returns:
            (features_dict, file_lists_dict, metadata)
        """
        data = np.load(input_path, allow_pickle=True)

        features_dict = {}
        file_lists_dict = {}
        metadata = {}

        for key in data.files:
            if key.startswith('features_'):
                label = key[len('features_'):]
                features_dict[label] = data[key]
            elif key.startswith('files_'):
                label = key[len('files_'):]
                file_lists_dict[label] = list(data[key])
            elif key.startswith('meta_'):
                label = key[len('meta_'):]
                metadata[label] = str(data[key][0]) if data[key].ndim > 0 else str(data[key])

        print(f"[Visualize] Loaded features from {input_path}")
        for k, v in features_dict.items():
            print(f"  {k}: {v.shape[0]} samples, {v.shape[1]} dims")

        return features_dict, file_lists_dict, metadata

    def generate_report(self, features_dict, file_lists_dict, output_path,
                        method, reduction_params):
        """
        Write a human-readable report summarising the visualisation run.

        Args:
            features_dict / file_lists_dict: Same dicts used elsewhere.
            output_path: Directory where output files were written.
            method: Reduction method ('umap' / 'tsne').
            reduction_params: Dict of reducer parameters.
        """
        report_path = os.path.join(output_path, 'visualization_report.txt')
        os.makedirs(output_path, exist_ok=True)

        lines = [
            "=" * 60,
            "Visualization Report",
            "=" * 60,
            f"Date: {datetime.datetime.now().strftime('%Y-%m-%d %H:%M:%S')}",
            f"Dimension: {self.dim.upper()}",
            f"Descriptor: {self.descriptor}",
            f"Reduction method: {method.upper()}",
            "",
            "--- Dataset Statistics ---",
        ]

        for key in features_dict:
            n_samples = features_dict[key].shape[0]
            n_dims = features_dict[key].shape[1]
            lines.append(f"  {key}: {n_samples} structures, {n_dims} feature dims")

        lines.append("")
        lines.append("--- Reduction Parameters ---")
        for k, v in (reduction_params or {}).items():
            lines.append(f"  {k}: {v}")

        lines.append("")
        lines.append("--- Output Files ---")
        for fname in sorted(os.listdir(output_path)):
            fpath = os.path.join(output_path, fname)
            if os.path.isfile(fpath):
                size_kb = os.path.getsize(fpath) / 1024
                lines.append(f"  {fname}  ({size_kb:.1f} KB)")

        lines.append("=" * 60)

        with open(report_path, 'w', encoding='utf-8') as fh:
            fh.write('\n'.join(lines) + '\n')
        print(f"[Visualize] Report saved -> {report_path}")

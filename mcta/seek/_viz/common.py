"""viz 子模块共享的绘图后端、第三方依赖与 srss 访问接口。"""
from __future__ import annotations

import argparse
import ast
import csv
import datetime
import glob
import os
import random
import re
import sqlite3
import sys
from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
from matplotlib.colors import LinearSegmentedColormap  # noqa: E402
from sklearn.decomposition import PCA  # noqa: E402
from sklearn.preprocessing import StandardScaler  # noqa: E402
from tqdm import tqdm  # noqa: E402

from mcta.seek.srss import (  # noqa: E402
    detect_stages_db_aware,
    entry_basename,
    entry_to_path,
    find_cifs_db_aware,
    load_structure,
)

try:
    import umap  # noqa: F401
    UMAP_AVAILABLE = True
except ImportError:
    UMAP_AVAILABLE = False
    umap = None

try:
    from dscribe.descriptors import SOAP, CoulombMatrix  # noqa: F401
    DSCRIBE_AVAILABLE = True
except ImportError:
    DSCRIBE_AVAILABLE = False

__all__ = [
    "argparse",
    "ast",
    "csv",
    "datetime",
    "glob",
    "os",
    "random",
    "re",
    "sqlite3",
    "sys",
    "Counter",
    "defaultdict",
    "ProcessPoolExecutor",
    "Path",
    "matplotlib",
    "plt",
    "np",
    "LinearSegmentedColormap",
    "StandardScaler",
    "PCA",
    "tqdm",
    "UMAP_AVAILABLE",
    "DSCRIBE_AVAILABLE",
    "find_cifs_db_aware",
    "detect_stages_db_aware",
    "load_structure",
    "entry_to_path",
    "entry_basename",
    "umap",
]

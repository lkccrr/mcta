"""McTa —— Meta Crystal Toolkit & Analysis"""
import logging

logger = logging.getLogger(__name__)


__version__ = "0.1.12"

import os
import platform
from pathlib import Path

__all__ = [
    "__version__", "version_string",
    "TOOLS", "GROUPS", "OVERVIEW_TEXT", "HELP_TEXT",
    "_VASP_MARKS", "_PHONON_MARKS", "_line", "_NAME_COL", "_ARG_COL",
    "_CONFIG_FILE", "_read_conf_file", "_get",
    "font_family", "mathtext_fontset", "resol",
    "xtick_direction", "ytick_direction",
]


def version_string() -> str:
    """Unified -V output string."""
    return ("McTa (Meta Crystal Toolkit & Analysis) " + __version__ + " from "
            + os.path.dirname(os.path.abspath(__file__))
            + " (python" + platform.python_version() + ")")


# ---- Command table and fixed overview content for 'mt' ----
TOOLS = (
    {"key": 'plot', "name": 'mt.plot'},
    {"key": 'seek', "name": 'mt.seek'},
    {"key": 'sqs', "name": 'mt.sqs'},
    {"key": 'srss', "name": 'mt.srss'},
    {"key": 'tools', "name": 'mt.tools'},
    {"key": 'mc', "name": 'mt.mc'},
    {"key": 'sh', "name": 'mt.sh'},
    {"key": 'server', "name": 'mt.server'},
)


# Overview groups: two explanatory lines + examples; TOOLS is the dispatch table.
GROUPS = (   {   'title': 'Band / DOS plotting',
        'names': 'mt.plot',
        'lines': (   'Electronic and phonon band structures and DOS: mt.plot band/dos/phband/phdos; band / '
                     'phband plot bands, dos / phdos plot DOS, with side-by-side, projected and swapped-axis '
                     'options.',
                     'Data sources: vasprun.xml / EIGENVAL / DOSCAR / PROCAR, vaspkit BAND*/PDOS*.dat, and '
                     'phonopy BAND.dat / total_dos.dat.'),
        'examples': (   ('mt.plot band -i calc -d', 'electronic band + DOS side by side'),
                        ('mt.plot dos -i calc -p d', 'd-orbital projected DOS (Energy on x axis)'),
                        ('mt.plot phband -i BAND.dat -d', 'phonon band + phonon DOS'))},
    {   'title': 'Structure search & data tools',
        'names': 'mt.seek  mt.sqs  mt.srss',
        'lines': (   'Search and curate structures from the Materials Project (mt.seek run), analyze structure '
                     'inventories with scikit-learn (mt.seek ml), generate SQS alloys (mt.sqs run/hull/adsorb), '
                     'or run selective random structure search (mt.srss run/resume/plot).',
                     'Data sources: MP API (requires MP_API_KEY), */manifest.csv (offline), local unit-cell '
                     'files; all share the MT_SEEK_HOME working root.'),
        'examples': (   ('mt.seek run -s Ti-C -k 3', 'search near-stable phases by chemical system'),
                        ('mt.seek ml', 'random-forest prediction of ehull and band gap'),
                        ('mt.sqs -i cell.vasp -a Cu,Au', 'CuAu equiatomic alloy SQS'))},
    {   'title': 'Monte Carlo simulation',
        'names': 'mt.mc',
        'lines': (   'Spin (Ising / Heisenberg) Monte Carlo: built-in lattice models or automatic '
                     'construction from atomic neighbor graphs of crystal structures.',
                     'Data sources: built-in square/triangular/bilayer models or any crystal structure '
                     '(POSCAR/CIF); large systems need numba (pip install mcta[mc]).'),
        'examples': (   ('mt.mc -h', 'full option list'),
                        (   'mt.mc -x 100 -y 100 -t 35',
                            '100x100 square lattice, 35 temperatures from 0 to 34 K'),
                        ('mt.mc -S POSCAR -A Fe', 'build Fe atomic neighbor graph from POSCAR'))},
    {   'title': 'Bundled scripts',
        'names': 'mt.sh',
        'lines': (   'List and run bundled bash scripts, forwarding arguments verbatim; local ./NAME.sh '
                     'takes priority over the bundled script of the same name.',
                     'Script source: mcta/sh/scripts/; set MT_SH_SCRIPTS for a custom script directory.'),
        'examples': (   ('mt.sh', 'list available scripts and their origins'),
                        ('mt.sh xy', 'run bundled xy.sh (arguments forwarded verbatim)'),
                        ('mt.sh po', 'run bundled po.sh (pseudopotentials)'))},
    {   'title': 'Local file & terminal server',
        'names': 'mt.server',
        'lines': (   'Browse directories, edit text, view images/PDF/3D structures in a browser, with an '
                     'SSH-grade interactive terminal.',
                     '-R browses remote servers over SSH/SFTP, accepting u@h:22 / u h 22 / h; user defaults '
                     'to the local user and port to 22, with a non-interactive probe before prompting for a '
                     'password.'),
        'examples': (   ('mt.server', 'start in background; URL and token are printed after startup'),
                        ('mt.server -p 8080', 'choose port'),
                        (   'mt.server -R u@remote.example -d /example/project',
                            'browse a remote directory via SSH/SFTP (probe first, password not echoed)'),
                        ('mt.server -S', 'stop the background server'))},
    {   'title': 'Structure pre/post-processing tools',
        'names': 'mt.tools',
        'lines': (   'All pre/post-processing utilities outside SRSS computation: structures.db management, '
                     'perturbation, mutation, doping, GEWUM oxidation workflow, CIF archive, Q6 ordering, '
                     'dimensionality/RDF selection, single-point energy, refinement, MD, elastic constants, '
                     'QHA, TC, SQ, energy reordering, HP/perturb/MD/ELA post-processing, symmetry and phonon '
                     'analysis, phase diagrams and visualizations.',
                     'Six groups (gen / db / cal / post / analyze / viz); gen is first and default, '
                     'and each function is selected with a short + long flag (no --mode / --db-action). '
                     'Without a group it runs as `gen`, so `mt.tools --oxidation chem_input` equals '
                     '`mt.tools gen --oxidation chem_input`.',
                     'Run `mt.tools -h` for gen options and the six groups, '
                     '`mt.tools <GROUP> -h` for its functions and '
                     '`mt.tools <GROUP> <FLAG> -h` for detailed options.'),
        'examples': (   ('mt.tools -h', 'list gen options and the six tool groups'),
                        ('mt.tools --oxidation chem_input', 'default gen: cifgen.inp'),
                        ('mt.tools db -q --db ./ThH10', 'query structures.db'),
                        ('mt.tools analyze --oxi-annotate ./cifs', 'annotate CIF oxidation states'))})


_VASP_MARKS = ('EIGENVAL', 'DOSCAR', 'PROCAR')
_PHONON_MARKS = ('vasprun.xml', 'phonopy_params.yaml', 'SPOSCAR', 'band.yaml', 'band.conf', 'mesh.conf', 'FORCE_SETS', 'FORCE_CONSTANTS', 'projected_dos.dat', 'total_dos.dat')

_NAME_COL, _ARG_COL = 17, 32


def _line(text, width=_NAME_COL):
    """Pad a description to the terminal column width (CJK characters count as two columns)."""
    shown = sum(2 if ord(ch) > 0x2E80 else 1 for ch in text)
    return text + " " * max(width - shown, 1)


def _render_overview():
    parts = []
    for group in GROUPS:
        parts.append("  " + group["title"] + "    " + group["names"])
        for line in group["lines"]:
            parts.append("    " + line)
        for command, note in group["examples"]:
            parts.append("      " + _line(command, _ARG_COL) + note)
        parts.append("")
    parts.append("Usage      " + _line("mt <command> [args...]", _ARG_COL)
                 + "arguments are forwarded verbatim, e.g. mt plot band -h")
    parts.append("           " + _line("mt which", _ARG_COL)
                 + "show installed command paths")
    parts.append("")
    return "\n".join(parts)


OVERVIEW_TEXT = _render_overview()

HELP_TEXT = """mt: unified command entry point — describes each tool and forwards arguments verbatim.

mt < plot | seek | sqs | srss | tools | mc | sh | server > [args]
is equivalent to mt.plot | mt.seek | mt.sqs | mt.srss | mt.tools | mt.sh | mt.server [args]
mt.plot < band | dos | phband | phdos > [args] handles unified plotting.
mt.seek < run | ml > [args] handles search/curation or descriptor analysis (run is the default).
mt.tools < GROUP > < FLAG > [args] handles structures.db management and structure pre/post-processing
  (groups: gen (default) / db / cal / post / analyze / viz; each function has a short + long flag).

Environment variables (may also be stored in ~/.config/mcta/config as KEY=VALUE;
environment variables take precedence):

  Plotting (mt.plot band|dos|phband|phdos / mt.mc):
    MT_FONT_FAMILY          font family, default STIXGeneral
    MT_MATHTEXT_FONTSET     mathtext fontset, default cm
    MT_RESOL                image DPI, default 500
    MT_XTICK_DIRECTION      x-axis tick direction, default in
    MT_YTICK_DIRECTION      y-axis tick direction, default in

  Structure search & descriptor analysis (mt.seek / mt.sqs share workdir and config):
    MP_API_KEY             Materials Project API key (required for online search)
    MT_SEEK_HOME           working root directory, default current directory
    MT_SEEK_CONFIG         config file path, default ~/.config/mcta/config
    MT_SEEK_API_KEY        LLM API key (shared by all providers, natural-language mode)
    MT_SEEK_PROVIDER       LLM provider, default openai
                           choices: deepseek/qwen/glm/kimi/siliconflow/gemini/openrouter/ollama/vllm
    MT_SEEK_BASE_URL       override the API endpoint of the selected provider
    MT_SEEK_MODEL          override the model of the selected provider
    MT_SEEK_MAX_TURNS      maximum LLM turns, default 30
    MT_SEEK_MAX_CAND       maximum LLM candidate structures, default 20

  uMLIP model download (mt.sqs / mt.srss / mt.tools):
    MT_MODEL_REPO          optional MatterSim model repository override (default: official
                           https://github.com/microsoft/mattersim); DPA models use dp pretrained
    MT_MODEL_FETCH_TIMEOUT model download timeout in seconds, default 120

  Local file & terminal server (mt.server):
    MT_REMOTE_RENDER_MIN_MB   minimum file size in MB for remote 3D parsing (-R), default 8
    MT_REMOTE_LIST_TTL        remote directory listing cache TTL in seconds, default 1 (0 = off)
    MT_RENDER_CACHE_MAX_MB    3D render cache capacity in MB, default 512
    MT_CACHE_FRESH_SECONDS    cache eviction protection window in seconds, default 30
    MT_RENDER_RETRY_SECONDS   retry interval after a remote render channel failure, default 30
    MT_RENDER_TOTAL_SECONDS   total time limit for one remote render, default 60
    MT_XFER_CHANNELS          number of transfer channels, default 3 (the 3rd carries small files only)
    MT_XFER_LARGE_MB          large-file threshold in MB, default 4
    MT_XDG_CACHE_HOME         cache directory (seek state DB and 3D render cache), default ~/.cache/mcta

  Other tools:
    MT_PH_DOCS             custom phonopy wordbook JSON path for mt.sh ph
    MT_PH3_DOCS            custom phono3py wordbook JSON path for mt.sh ph3
    MT_SH_SCRIPTS          custom script directory for mt.sh (local ./NAME.sh takes priority)
    PBE_PATH               PBE pseudopotential directory (mt.sh/po.sh, higher priority)
    LDA_PATH               LDA pseudopotential directory (mt.sh/po.sh)
    GGA_PATH               GGA pseudopotential directory (mt.sh/po.sh)"""


# ---- Plot configuration: env > ~/.config/mcta/config > built-in default ----
_CONFIG_FILE = Path.home() / ".config" / "mcta" / "config"


def _read_conf_file(name: str) -> str:
    """Read one KEY=VALUE entry from ~/.config/mcta/config (# starts a comment)."""
    try:
        if not _CONFIG_FILE.is_file():
            return ""
        for line in _CONFIG_FILE.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if not line or line[0] in "#;" or "=" not in line:
                continue
            k, v = line.split("=", 1)
            if k.strip() == name:
                return v.strip().strip("'\"")
    except (OSError, UnicodeError):
        logger.debug("忽略异常：_read_conf_file", exc_info=True)
    return ""


def _get(name: str, default: str) -> str:
    """Environment variable first, then config file, then default."""
    return os.environ.get(name) or _read_conf_file(name) or default


def font_family() -> str:
    return _get("MT_FONT_FAMILY", "STIXGeneral")


def mathtext_fontset() -> str:
    return _get("MT_MATHTEXT_FONTSET", "cm")


def resol() -> int:
    try:
        return int(_get("MT_RESOL", "500"))
    except ValueError:
        return 500


def xtick_direction() -> str:
    return _get("MT_XTICK_DIRECTION", "in")


def ytick_direction() -> str:
    return _get("MT_YTICK_DIRECTION", "in")


def apply_plot_style() -> None:
    """Apply the plotting variables documented in ``mt -h`` to matplotlib.

    Shared by mt.plot / mt.mc / mt.srss phonon band / srss viz charts so that
    MT_FONT_FAMILY, MT_MATHTEXT_FONTSET, MT_XTICK_DIRECTION,
    MT_YTICK_DIRECTION (and MT_RESOL via ``resol()``) take effect everywhere.
    """
    import matplotlib
    matplotlib.rcParams['xtick.direction'] = xtick_direction()
    matplotlib.rcParams['ytick.direction'] = ytick_direction()
    matplotlib.rcParams['ytick.minor.visible'] = True
    matplotlib.rcParams['font.family'] = font_family()
    matplotlib.rcParams['mathtext.fontset'] = mathtext_fontset()

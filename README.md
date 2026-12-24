[![mcta](https://img.shields.io/pypi/v/mcta?style=flat-square)](https://pypi.org/project/mcta/)
[![mcta](https://img.shields.io/pypi/pyversions/mcta?style=flat-square)](https://pypi.org/project/mcta/)
[![mcta](https://img.shields.io/pypi/l/mcta?style=flat-square)](https://pypi.org/project/mcta/)
[![mcta](https://img.shields.io/pypi/dm/mcta?style=flat-square)](https://pypi.org/project/mcta/)
[![mcta](https://img.shields.io/pypi/wheel/mcta?style=flat-square)](https://pypi.org/project/mcta/)
[![mcta](https://img.shields.io/github/last-commit/lkccrr/mcta?style=flat-square)](https://github.com/lkccrr/mcta)
[![mcta](https://img.shields.io/github/release-date/lkccrr/mcta?style=flat-square)](https://github.com/lkccrr/mcta)

### Meta Crystal Toolkit & Analysis (McTa)

* Install (Python &ge; 3.9; core dependencies: `numpy`, `matplotlib`, `ase`, `spglib`, `paramiko`):
```bash
pip install mcta          # plotting tools only
pip install mcta[seek]    # + mt.seek (pymatgen, mp-api, openai, sqsgenerator)
# also enables mt.sqs and mt.seek ml
pip install mcta[mc]      # + mt.mc (numba)
pip install mcta[srss]    # + mt.srss / mt.sqs --calc dpa3 (pyxtal / torch==2.11 / mattersim / deepmd-kit==3.2 / phonopy ...)
pip install mcta[all]     # all: seek + mc + srss (including dpa3)
```
`mcta[srss]` pins `torch==2.11.*` and includes `deepmd-kit[torch]==3.2.*`: `deepmd-kit 3.2.x` builds its PyTorch operators against that exact ABI, so a mismatched torch cannot load DPA3 (a frozen model is still required). For a CPU-only install use the PyTorch CPU index, e.g. `pip install torch==2.11.0+cpu torchvision==0.26.0+cpu --index-url https://download.pytorch.org/whl/cpu`, then `pip install mcta[srss]`.
On Debian/Ubuntu systems that enforce PEP 668, a plain `pip install mcta[all]` fails with `externally-managed-environment`. Use a virtual environment (`python3 -m venv .venv && . .venv/bin/activate`, then run the command above) or, if you accept the risk, add `--user --break-system-packages`; `pipx` also works for the CLI tools.
Every extra is optional; only the tools that need one ask for it (`mt.seek` / `mt.sqs` &rarr; `mcta[seek]`, `mt.mc` &rarr; `mcta[mc]`, `mt.srss` / uMLIP calculations &rarr; `mcta[srss]`).
***
<b><i>mt</i></b> prints an overview, checks the current directory and suggests the next command.
***
<b><i>mt.plot band</i></b> / <b><i>mt.plot phband</i></b>: electronic and phonon band structures, with an optional DOS panel
* `mt.plot band` reads VASP output from a directory (`-i`, default: current), preferring it over `BAND.dat` / `PBAND*.dat` / `PDOS*.dat`; `-d` adds DOS, `-r -p Mo-d` adds projections, `-D -d` makes a spin-polarized mirror plot, `-m` calculates effective masses, and two or three directories compare calculations.
* Energies are shifted to the Fermi level (`--no-shift` disables this); `-l` sets k-path labels (from `KPOINTS` / `KLABELS` or computed automatically) and `--export-dat DIR` exports vaspkit-style data. For combined SCF-mesh/band-path calculations, only zero-weight path points are plotted (`--keep-weights` keeps every k point); vaspkit `.dat` files are used unchanged.
* `mt.plot phband` reads `BAND.dat` written by `phonopy-bandplot --gnuplot`; `-l` labels high-symmetry points, `-y` sets the frequency window, `-d [FILE]` adds a DOS panel sharing the axis (`projected_dos.dat` / `total_dos.dat` auto-detected), and `-B start end` breaks the axis for optical branches; two or three files are compared side by side.
```bash
mt.plot band                         # bands of the current directory
mt.plot band -i calc_PBE -d -z       # bands + DOS (DOSCAR or PDOS*.dat)
mt.plot band -i calc_PBE -r -p Mo-d  # projected bands from PROCAR
mt.plot band -i calc_PBE -D -d       # spin-polarized bands + mirror DOS
mt.plot band -i calc_PBE -m 0.15     # effective masses from EIGENVAL
mt.plot band -i calc_PBE calc_HSE    # compare calculations
mt.plot phband -i BAND.dat -o BAND.png -l g m k g -d projected_dos.dat -z
mt.plot phband -B 23 100 -l g m k g -y -2 110    # broken axis
mt.plot phband -i BAND1.dat BAND2.dat -B 20 100  # several files
```
***
<b><i>mt.plot dos</i></b> / <b><i>mt.plot phdos</i></b>: standalone DOS figures for electrons or phonons, energy / frequency on the horizontal axis
* `mt.plot dos` reads `DOSCAR` (needs `LORBIT = 11`) or vaspkit `PDOS*.dat` / `TDOS*.dat`, from a directory or `.dat` files via `-i`; `-p` picks projections, `-e` renames the legend, `-x` sets the DOS range, `-y` the energy window, and `-z` fills the curves. `-n` exchanges the axes for the `mt.plot band -d` orientation, and `--no-mirror` keeps the spin-down DOS positive.
* `mt.plot phdos` reads `projected_dos.dat` / `total_dos.dat`; `-e`, `-x`, `-y` (frequency), `-z` work as above, and `-n` matches the `mt.plot phband -d` orientation.
```bash
mt.plot dos -i calc                 # DOS from DOSCAR / PDOS*.dat (energy on x)
mt.plot dos -i calc -p d -x 0 30    # d-orbital PDOS with a fixed DOS range
mt.plot dos -i calc -o PDOS.png -z  # filled curves
mt.plot dos -i calc -n              # energy vertical (mt.plot band -d orientation)
mt.plot phdos -i calc -z            # filled curves
mt.plot phdos -i calc -x 0 0.6      # fix the DOS range
mt.plot phdos -i calc -n            # frequency vertical (mt.plot phband -d orientation)
```
***
<b><i>mt.sh ph</i></b> / <b><i>mt.sh ph3</i></b>: phonopy and phono3py workflow helpers
* `mt.sh ph` runs the interactive supercell &rarr; force constants &rarr; band &rarr; DOS workflow; `-b -d` writes `band.conf` + `mesh.conf`, `-Y` skips confirmation, and `-R` only prints commands. The unit cell is auto-detected (`POSCAR-unitcell` &rarr; `CONTCAR` &rarr; `POSCAR`) or set with `-c`; commands adapt to phonopy v3/v4.
* `mt.sh ph fs` collects force data (one `vasprun.xml` uses `--fc`, several files or displacement directories use `--sp -f`; sources come from names, `-n`, or `-x`); other steps include `band`, `dos`, `tprop`, `born`, `symmetry`, `qha`, and `gruneisen` (see `mt.sh ph -h`).
* `mt.sh ph3` guides supercell generation, force collection, and thermal conductivity, adapting to phono3py v3/v4 with the same `-Y` / `-R`; `-s` / `-S` set FC3 / FC2 supercell dimensions, `-c` the unit cell, and `--rd` creates random-direction displacements. `cf3` / `cf2` collect forces, `cfs` and `fs2f2` convert force-set formats, and `--sp` writes `phono3py_params.yaml`.
* `kappa` runs RTA by default (`--lbte` for direct LBTE), `kaccum` writes cumulative conductivity, and `kdeplot` shows lifetime distributions; `w` / `W` query the offline English/Chinese wordbook (`w c` lists setting tags, `--path` shows its location, `MT_PH_DOCS` selects a custom JSON file).
```bash
mt.sh ph                      # interactive workflow (default: supercell)
mt.sh ph -b -d                # write band.conf + mesh.conf
mt.sh ph fs 001-003           # collect forces from displacement directories
mt.sh ph w --dim BAND_LABELS  # English original, then Chinese translation
mt.sh ph3 supercell -s 2 2 2 -S 4 4 4   # separate FC3 and FC2 supercells
mt.sh ph3 kappa -m 11 11 11             # RTA -> kappa-m111111.hdf5
mt.sh ph3 kaccum -k kappa-m111111.hdf5  # cumulative conductivity -> kaccum.dat
mt.sh ph3 w --br --symfc                # English original, then Chinese translation
```
***
<b><i>mt.seek</i></b> / <b><i>mt.sqs</i></b>: structure retrieval, SQS generation, and data-driven analysis
* `mt.seek`: Materials Project retrieval and curation, run directly on the server. Three subcommands: `run` (search and curation; also the default when no subcommand is given), `db` (structures.db management, moved from `mt.srss`), and `ml` (random-forest analysis of exported manifests, moved from `--ml-analysis`). Retrieves structures and writes one export directory `<name>/` in the working root — containing `README.md`, `manifest.csv`, `mt.seek.db` and one `<id>/` directory per structure (POSCAR only by default; CIF / JSON / XYZ only when `-F` explicitly requests them, plus INCAR / KPOINTS / job script when requested; POTCAR is concatenated into the POSCAR directory with `mt.sh po` when a pseudopotential directory is configured). No tarball, no upload; the state database and caches live under `~/.cache/mcta/seek/` (`MT_XDG_CACHE_HOME` is the cache directory itself, default `~/.cache/mcta`). Also filters or deduplicates local datasets; no calculations run locally. Set the API key once (free account at https://next-gen.materialsproject.org).
* `mt.sqs`: special quasirandom structures from a custom unit cell. Reads POSCAR / CONTCAR / CIF / JSON, expands a supercell, and randomises one sublattice toward a target composition using `sqsgenerator`; no network access is required. `mt.sqs hull` computes formation energies / E_above_hull from an energy CSV, or directly from a structure directory with `--calc mattersim|dpa3` (single point by default, `--relax` for uMLIP relaxation); when combined with the SQS input options (`-i` and `-a`), it generates the SQS structures first and computes formation energies / E_above_hull directly on them (default `--calc mattersim`). `--self-hull --element-dir` builds a uMLIP-consistent elemental reference set; DPA3/DPA4 needs `deepmd-kit` and a `dp pretrained` model name (e.g. `--model DPA-3.1-3M`) or a local model path. `mt.sqs adsorb` uses `mcta/seek/_gen/adsorb.py` to cleave a Miller-index slab from a bulk structure (or from SQS alloy bulks when `-i` and `-a` are also given), locate high-symmetry sites (top / bridge / fcc / hcp / hollow), place adsorbates, and fix the bottom layers via VASP `Selective dynamics`.
* `mt.seek ml`: data-driven analysis of exported structures with scikit-learn. Runs two regression tasks (`ehull` stability and `band_gap`) with a random forest and 5-fold cross-validation, writing results to `<home>/ml/`; `--home DIR` sets the working root (default: current directory).
* `mt.seek db`: read-only `structures.db` management and batch CIF / zip export (`--db-action info|query|stats|show|export`), with `--db`, `--sg`, `--energy MIN:MAX`, `--epa MIN:MAX`, `--stage`, `--db-format`, `--out`, `--source` and `--dry-run`; moved here from `mt.srss`.
* `mt.srss`: selective random structure search. Four subcommands: `run` (default full pipeline), `resume DIR`, `plot DIR`, `analyze DIR`. `-f/--formula` specifies the chemical formula (elements and stoichiometry); `--calc mattersim|dpa3` selects the uMLIP used for relaxation and self-hull elemental references; `--model` takes a MatterSim model name or a `dp pretrained` DPA model name / local model path. `--offline [auto|self|key|FILE]` unifies the MP reference source (offline cache or self-hull / input-only hull / online MP API key / offline MP JSON); `--phonon-top 0` skips phonon stability checks. `-W/--workers` controls parallel workers across generate/select/relax (generate caps workers by available memory and automatically retries with fewer forks on OOM); `--timeout` takes 1–3 hard timeouts separated by spaces or commas (per space group / per pyxtal attempt / per pipeline step, default 600 120 7200, 0=off); a run that generates zero structures aborts with an error. `cifgen.inp` uses 4 fields `[elements],(ratios),max_xtals[,max_atoms]` (3-field GEWUM lines remain accepted; the 4th field defaults to 36).

Missing MatterSim weights default to the official Microsoft repository `https://github.com/microsoft/mattersim` (`pretrained_models/`), but mcta also compares download speed against the GitCode mirror `https://gitcode.com/gh_mirrors/ma/mattersim/tree/main/pretrained_models` and automatically switches to the mirror when it is faster (with curl direct connection, retries and resume plus git sparse checkout fallback). Weights are cached in `~/.cache/mcta/seek/models/`. Use `MT_MODEL_SOURCE=auto|official|mirror` to force a source, or `MT_MODEL_REPO` (no default) to override with a local path or another URL; fetch timeout is `MT_MODEL_FETCH_TIMEOUT` (default 120 s) and speed-probe timeout is `MT_MODEL_SPEED_PROBE` (default 8 s). Local files are never overwritten. If both sources fail, mcta prints the exact target path and manual download links instead of failing silently. DPA3/DPA4 models are NOT fetched from GitHub: pass a `dp pretrained` model name (e.g. `DPA-3.3-1M`, `DPA-3.1-3M`, `DPA-3.2-5M`, `DPA4-Neo-OMat24-v20260805`) and mcta runs `dp pretrained download <MODEL>` on demand (cached in `~/.cache/deepmd/pretrained/models/`), or pass a local `.pt`/`.pth`/`.pt2` path. Multitask checkpoints automatically select the `Domains_Alloy` head; override with `MT_DPA_HEAD`.
```bash
mkdir -p ~/.config/mcta
echo 'MP_API_KEY=your-key' >> ~/.config/mcta/config
chmod 600 ~/.config/mcta/config
mt.seek run -c Ti-C -k 3 -n ti-c    # search by chemical system, export top 3
mt.seek run -f MoS2 -k 5 -F cif,POSCAR  # search by formula
mt.seek run -r -D 8 -o my-pick      # deduplicate + pick 8 diverse structures
mt.sqs -i cell.vasp -a "Cu:0.5,Au:0.5" -x 4,4,4 -n cuau-sqs
mt.sqs -i LaAlO3.cif --host La -a "La:0.5,Sr:0.5" -x 2,2,2    # A-site only
mt.sqs -i cell.vasp -a Cu,Au --iterations 1000 -k 5 --dry-run  # dry-run: no disk write
mt.sqs hull -i energy.csv --mp-data mp2020.json -p  # formation energy / hull + phase diagram
mt.sqs hull -i structures/ --calc mattersim --self-hull --element-dir element/
mt.sqs hull -i structures/ --calc dpa3 --model DPA3-3.1-3M.pth --self-hull --element-dir element/
mt.sqs hull -i cell.vasp -a "Cu:0.5,Au:0.5" --self-hull --element-dir element/  # SQS + hull
mt.sqs adsorb -i Cu.cif --miller 1,1,1 --layers 4 --adsorbate H,OH,CO,H2O  # slab + adsorbates
mt.sqs adsorb -i cell.vasp -a "Cu:0.5,Au:0.5" -x 2,2,2 --adsorbate H,OH  # SQS alloy surface
mt.srss -f ThH10 --calc mattersim --offline self --element-dir element/
mt.srss resume ./ThH10
mt.srss plot ./ThH10
mt.srss analyze ./ThH10 --analyze-mode chiral
mt.srss --export ./ThH10 -X 10
mt.seek db --db-action query --db ./ThH10 --sg 225 --epa -2:0.05
mt.seek ml                          # analyse <name>/manifest.csv from each export bundle
```
`mt.seek` exports land in `<name>/` directly under the working root (no `exports/`, no `.tar.gz`, no upload): each bundle holds `README.md`, `manifest.csv`, `mt.seek.db`, and one `<id>/` directory per structure containing only that id's POSCAR (use `-F` to add CIF / JSON / XYZ; INCAR / KPOINTS / job script are written into the same `<id>/` when requested; POTCAR is generated there by `mt.sh po` only when a pseudopotential directory such as `PBE_PATH` is set and exists). `-I` accepts MP IDs, `-t` accepts natural-language tasks, and `-T` downloads more structures. `mt.sqs` bundles additionally contain `sqs.json` and `sqs_summary.csv`; `--adsorb` bundles contain `adsorption.json` and `adsorption_summary.csv` (plus `sqs.json` when SQS alloy bulks are used). `mt.seek -h` shows all `run` options plus the `run` / `db` / `ml` subcommands; `mt.seek db -h` and `mt.seek ml -h` show their own options. `mt.sqs -h` shows all `run` options plus the `run` / `hull` / `adsorb` subcommands (use `mt.sqs hull -h` or `mt.sqs adsorb -h` for mode-specific options). `mt.srss -h` shows all `run` options plus the `run` / `resume` / `plot` / `analyze` subcommands (`resume` / `plot` / `analyze` take a `DIR` argument). `-F/--formats` accepts `POSCAR` in either case (`POSCAR` and `poscar` are equivalent); short options are case-sensitive.
> Structure data comes from the Materials Project: A. Jain et al., *APL Materials* 1, 011002 (2013).
***
<b><i>mt.mc</i></b>: Monte Carlo simulation of phase transitions in 2D/3D magnetic materials
* Runs the Metropolis Ising model on built-in lattices (square, triangular, bilayer, simple-cubic) or any crystal structure (`-s POSCAR -A Fe -D 3.0 3.6 -x 2 -y 2 -z 2`); any of `-a`, `-J`, `-K` switches to the Heisenberg model. Requires `numba` (`pip install mcta[mc]`); ASE is needed for structure mode.
* `-x/-X`, `-y/-Y`, `-z/-Z` set the lattice size or supercell multiplier (default `32`, `-z` ignored for 2D); `-e/-w` set equilibration/sampling sweeps, `-p/-J/-K` couplings, `-a` anisotropy, `-i` initial state, and `-C` / `-W` / `-S` control parallel chains, replica exchange and reproducibility. `-t` accepts a count (`35`), a range (`20 25`), start/stop/step (`20 26 2`), separate temperatures (`20 25 30`), or chained ranges.
* Structure mode (`-s`) reads any ASE-supported file, picks magnetic atoms (`-A Fe,Co` or auto d/f-block), expands the supercell and builds the neighbor table by distance bins (`-D`); `--mom` sets nominal moments (default `2` &rarr; S=±1) and `--ini` the initial state (`fm` / `afm` / `random` or a ±1 list); `-c` is ignored with `-s`. Plots are automatic unless `-R`, and `-o FILE -I pdf` re-plots a finished run.
```bash
mt.mc -x 128 -y 128 -t 0 40 2 -C 6 -S 42   # 6 parallel chains, reproducible
mt.mc -c triangular -t 0 60 2 -S 42        # triangular lattice
mt.mc -c square -a 0.1 -t 20 40 2 -p 5 -J 4 -K 3     # vector spins with anisotropy
mt.mc -s POSCAR -A Fe -D 2.7 3.2 -x 2 -y 2 -z 2 -t 10 30 10 -p 5 2  # from crystal
mt.mc -o square_Ising_32_32.log -I pdf               # re-plot a finished run
```
***
<b><i>mt.sh</i></b>: run bash helper scripts by short name
* `mt.sh NAME [args...]` runs `NAME.sh` with bash; local `./NAME.sh` overrides `$MT_SH_SCRIPTS`, then bundled scripts. Bare `mt.sh` lists available scripts.
* Strain scans `x|y|xy [POSCAR] [NPOINTS] [STEP]` write `<factor>/POSCAR` under `x/`, `y/`, or `xy/`; defaults are 4 points per side and step 0.01.
* `kb [POSCAR] [a [b [c]]] [OUT]` expands the structure with ASE and writes `SPOSCAR` by default; missing multipliers default to 1.
* `sy [POSCAR] [symprec]` reports spglib space-group and Wyckoff-site information; the default tolerance is `1e-3` &Aring;.
* Bundled VASP helpers target Linux/WSL; on Windows use Git Bash with `sed` / `awk` / `bc` available.
```bash
mt.sh x                  # x strain: x/0.960 ... x/1.040 (8 points, step 0.01)
mt.sh y POSCAR 2 0.02    # y strain, 2 points per side, step 0.02
mt.sh xy POSCAR          # x and y strained together
mt.sh kb POSCAR 2 2 1    # POSCAR -> SPOSCAR (2x2x1)
mt.sh sy POSCAR          # space group + Wyckoff sites (symprec 1e-3)
mt.sh sy CONTCAR 0.0001  # tighter tolerance: may lower the symmetry
```
***
<b><i>mt.server</i></b>: local file service, structure viewer and terminal in the browser
* `mt.server` runs a token-protected web service for browsing, editing and downloading files from the `-d` directory, a browser PTY terminal, and a 3Dmol.js viewer for structures, trajectories and VASP charge densities; it listens on port 9068 by default (`-p`), can run in the foreground (`-f`) or over a Unix socket (`-c|--socket`), and is stopped with `-S` (`--status` lists ports, `-S --all` stops them all). On Windows, CPython has no `socket.AF_UNIX`; `-c` prefers native Winsock AF_UNIX and falls back to a local-only loopback endpoint when unavailable, `-u` ignores any directory prefix and uses only the file name in the default socket directory, and `-S -u` / `--status` behave the same.
* With `-R user@host[:port]` it browses and transfers remote files over parallel SSH/SFTP channels using key or prompted-password login (`-i KEY` selects a private key; otherwise ssh-agent and `~/.ssh` defaults are tried), opens a remote `mt.server` for 3D parsing through a Unix-socket tunnel, can forward a remote web service with `-P` (remote port 9071 when omitted) or `--socket`, and keeps a persistent per-host cache; `-D [RPORT [LPORT]]` uses SSH's built-in SOCKS5 to share the local network with the remote host (remote port first, local port second, 9070 and 9069 by default).
* XML and `.json` open as read-only highlighted text, Materials Studio `.xsd` opens as a 3D structure by default (read-only XML via "Open text"), and large files are paged on demand (2 MB text windows, 256 MB structures, 512 MB volumetric files, 1000 trajectory frames / 5 million atoms).
```bash
mt.server               # background on port 9068; the tokenized URL is printed
mt.server -d ./examples # serve a different directory
mt.server -p 8080       # another port
mt.server -L 0.0.0.0    # listen on all interfaces (asks for yes, then prints a warning)
mt.server -f            # foreground; Ctrl+C to stop
mt.server -N            # no token (asks for yes): open http://127.0.0.1:9068/ directly
mt.server -o run.log    # keep the startup output in run.log (overwritten each start)
mt.server -R user@host:22 -d /home/user/project
mt.server -S            # stop port 9068 and all -c services
mt.server --status      # list every port where mt.server is running
mt.server -S --all      # stop all of them
```

***
<b><i>Third-party components</i></b>

`mt.server` bundles two browser assets, each redistributed under its own license. The full license texts ship with the package:
* **3Dmol.js** (BSD-3-Clause, based on GLmol / Three.js / jQuery) — `mcta/server/3Dmol.LICENSE.txt`.
* **xterm.js 5.5.0** (MIT) — `mcta/server/xterm.LICENSE.txt`.

McTa itself is licensed under the MIT License (`LICENSE`).

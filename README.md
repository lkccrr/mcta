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
pip install mcta          # plotting tools + mt.server -R
pip install mcta[seek]    # + mt.seek (pymatgen, mp-api, openai, sqsgenerator)
                          # also enables mt.sqs and mt.seek ml
pip install mcta[mc]      # + mt.mc (numba)
pip install mcta[srss]    # + mt.srss / mt.sqs 
                          # + uMLIP: pyxtal, torch==2.11.*, torchvision==0.26.* ...
                          # + mattersim, deepmd-kit[torch]==3.2.*
pip install mcta[all]     # all: seek + mc + srss
```
`mcta[srss]` installs everything needed by `mt.srss` (MatterSim and DPA3), with `torch==2.11.*` satisfying both `mattersim` (via `vesin-torch`, `torch<2.16`) and `deepmd-kit 3.2.x` ABI; a frozen `dp pretrained` model is still required for DPA3. For a CPU-only install use the PyTorch CPU index first, e.g. `pip install torch==2.11.0+cpu torchvision==0.26.0+cpu --index-url https://download.pytorch.org/whl/cpu`, then `pip install mcta[srss]`. `mt.srss` uses all available CPU cores by default (including the total cores allocated to a Slurm job), no `-W` needed.
On Debian/Ubuntu systems that enforce PEP 668, a plain `pip install mcta[all]` fails with `externally-managed-environment`. Use a virtual environment (`python3 -m venv .venv && . .venv/bin/activate`, then run the command above) or, if you accept the risk, add `--user --break-system-packages`; `pipx` also works for the CLI tools.
Only specialized features need an extra (`mt.seek` / `mt.sqs` &rarr; `mcta[seek]`, `mt.mc` &rarr; `mcta[mc]`, `mt.srss` / uMLIP calculations &rarr; `mcta[srss]`).
***
<b><i>mt</i></b> prints an overview, checks the current directory and suggests the next command.
***
<b><i>mt.plot</i></b>: electronic / phonon band structures and density of states
* `mt.plot band` reads VASP output from a directory (`-i`, default: current), preferring it over `BAND.dat` / `PBAND*.dat` / `PDOS*.dat`; `-d` adds DOS, `-r -p Mo-d` adds projections, `-D -d` makes a spin-polarized mirror plot, `-z` fills the DOS area, `-M` calculates effective masses, and two or three directories compare calculations. Energies are shifted to the Fermi level (`--no-shift` disables this); `-L` sets k-path labels (from `KPOINTS` / `KLABELS` or computed automatically) and `--export-dat DIR` exports vaspkit-style data. For combined SCF-mesh/band-path calculations, only zero-weight path points are plotted (`--keep-weights` keeps every k point); vaspkit `.dat` files are used unchanged.
* `mt.plot phband` reads `BAND.dat` written by `phonopy-bandplot --gnuplot`; `-L` labels high-symmetry points, `-y` sets the frequency window, `-d [FILE]` adds a DOS panel sharing the axis (`projected_dos.dat` / `total_dos.dat` auto-detected), and `-B start end` breaks the axis for optical branches; two or three files are compared side by side.
* `mt.plot dos` reads `DOSCAR` (needs `LORBIT = 11`) or vaspkit `PDOS*.dat` / `TDOS*.dat`, from a directory or `.dat` files via `-i`; `-p` picks projections, `-e` sets PDOS labels, `-G` sets legend labels, `-x` sets the DOS range, `-y` the energy window, and `-z` fills the curves. `-n` exchanges the axes for the `mt.plot band -d` orientation, and `--no-mirror` keeps the spin-down DOS positive.
* `mt.plot phdos` reads `projected_dos.dat` / `total_dos.dat`; `-e`, `-x`, `-y` (frequency), `-z` work as above, and `-n` matches the `mt.plot phband -d` orientation.
```bash
mt.plot band                                     # bands of the current directory
mt.plot band -i calc_PBE -d -z                   # bands + DOS (DOSCAR or PDOS*.dat)
mt.plot band -i calc_PBE -r -p Mo-d              # projected bands from PROCAR
mt.plot band -i calc_PBE -M 0.15                 # effective masses from EIGENVAL
mt.plot phband -i BAND.dat -o BAND.png -L g m k g -d projected_dos.dat -z
mt.plot phband -B 23 100 -L g m k g -y -2 110    # broken axis
mt.plot dos -i calc -p d -x 0 30                 # d-orbital PDOS with a fixed DOS range
mt.plot dos -i calc -n                           # energy vertical (mt.plot band -d orientation)
mt.plot phdos -i calc -z                         # filled curves
mt.plot phdos -i calc -x 0 0.6 -n                # fixed DOS range, frequency vertical
```
***
<b><i>mt.seek</i></b> / <b><i>mt.sqs</i></b> / <b><i>mt.srss</i></b> / <b><i>mt.tools</i></b>: structure retrieval, SQS generation, SRSS, and data-driven analysis
* `mt.seek`: Materials Project retrieval and curation, run directly on the server. Two subcommands: `run` (search and curation; also the default when no subcommand is given) and `ml` (random-forest analysis of exported manifests). `structures.db` management is handled by `mt.tools db`. `-s/--system` selects the chemical system. Retrieves structures and writes one export directory `<name>/` in the working root — containing `README.md`, `manifest.csv`, `mt.seek.db` and one `<id>/` directory per structure (POSCAR only by default; CIF / JSON / XYZ only when `-F` explicitly requests them, plus INCAR / KPOINTS / job script when requested; POTCAR is concatenated into the POSCAR directory with `mt.sh po` when a pseudopotential directory is configured). No tarball, no upload; the state database and caches live under `~/.cache/mcta/seek/` (`MT_XDG_CACHE_HOME` is the cache directory itself, default `~/.cache/mcta`). Also filters or deduplicates local datasets; no calculations run locally. Set the API key once (free account at https://next-gen.materialsproject.org).
* `mt.sqs`: special quasirandom structures from a custom unit cell. Reads POSCAR / CONTCAR / CIF / JSON, expands a supercell, and randomises one sublattice toward a target composition using `sqsgenerator`; no network access is required. `mt.sqs hull` computes formation energies / E_above_hull from an energy CSV, or directly from a structure directory with `-c/--calc mattersim|dpa3` (single point by default, `--relax` for uMLIP relaxation); when combined with the SQS input options (`-i` and `-a`), it generates the SQS structures first and computes formation energies / E_above_hull directly on them (default `-c/--calc mattersim`). `--self-hull --element-dir` builds a uMLIP-consistent elemental reference set; DPA3/DPA4 needs `deepmd-kit` and a `dp pretrained` model name (e.g. `--model DPA-3.1-3M`) or a local model path. `mt.sqs adsorb` uses `mcta/seek/_gen/adsorb.py` to cleave a Miller-index slab from a bulk structure (or from SQS alloy bulks when `-i` and `-a` are also given), locate high-symmetry sites (top / bridge / fcc / hcp / hollow), place adsorbates, and fix the bottom layers via VASP `Selective dynamics`.
* `mt.seek ml`: data-driven analysis of exported structures with scikit-learn. Runs two regression tasks (`ehull` stability and `band_gap`) with a random forest and 5-fold cross-validation, writing results to `<home>/ml/`; `--home DIR` sets the working root (default: current directory).
* `mt.srss`: selective random structure search. Three subcommands: `run` (default full pipeline), `resume` (`--home DIR`), `plot` (`--home DIR`). `-f/--formula` specifies the chemical formula (elements and stoichiometry); `-i/--input-file` accepts either a full YAML config or a GEWUM `cifgen.inp` composition list (`[elements], [stoichiometry], per_group[, max_atoms]` per row), running one SRSS pipeline per composition with CLI options overriding file values; `-c/--calc mattersim|dpa3` selects the uMLIP used for relaxation and self-hull elemental references; `-M/--model` takes a MatterSim model name or a `dp pretrained` DPA model name / local model path; `-P/--pressure` sets pressure in GPa; `--compat` (no short option) applies MP2020 energy compatibility corrections. `--offline [auto|self|key|FILE]` unifies the MP reference source (offline cache or self-hull / input-only hull / online MP API key / offline MP JSON); `--phonon-top 0` skips phonon stability checks. `-W/--workers` controls parallel workers across generate/select/relax (generate caps workers by available memory and automatically retries with fewer forks on OOM); `--timeout` takes 1–3 hard timeouts separated by spaces or commas (per space group / per pyxtal attempt / per pipeline step, default 600 120 7200, 0=off); a run that generates zero structures aborts with an error. `cifgen.inp` uses 4 fields `[elements],(ratios),max_xtals[,max_atoms]` (3-field GEWUM lines remain accepted; the 4th field defaults to 36).
* `mt.tools`: unified entry point for all structure pre/post-processing utilities outside the SRSS computation (`mcta/seek/tools.py`, `mcta/seek/_tools/`). Without a group it runs as `gen` (default), so `mt.tools gen --oxidation -i chem_input` equals `mt.tools --oxidation -i chem_input`; `mt.tools -h` lists `gen` first (marked `(default)`) with its short/long function flags, plus the six group subcommands (same style as `mt.seek -h` / `mt.srss -h`). Six top-level groups (`gen`, `db`, `cal`, `post`, `analyze`, `viz`) select a function with a short + long flag (the bare function name also works as first argument), `gen` (`-p/--perturb`, `-m/--mutate`, `-d/--doping`, `-s/--substitute`, `-O/--oxidation`, `-a/--all`, `-x/--supercell`), `db` (`-i/--info`, `-q/--query`, `-l/--list`, `-t/--stats`, `-s/--show`, `-e/--export`, `-a/--archive`), `cal` (`-c/--calc`, `-r/--refine`, `-m/--md`, `-e/--ela`, `-q/--qha`, `-t/--tc`, `-f/--tc-fc3`, `-b/--tc-post`, `-s/--sq-am`, `-S/--sq-refine`, `-p/--ph`, `-d/--split-dirs`), `post` (`-r/--reorder`, `-e/--energy`, `-p/--energy-hp`, `-c/--ehull-corr`, `-u/--ehull`, `-t/--perturb`, `-m/--md`, `-a/--ela`), `analyze` (`-a/--analyze`, `-O/--oxi-annotate`, `-s/--sym2d`, `-p/--phpost`, `-c/--cif-pri`, `-m/--am-order`, `-l/--select`, `-d/--dedup`), `viz` (`-2/--viz2`, `-d/--diversity`, `-p/--perturb-viz`, `--phase`). `mt.tools gen --oxidation` implements the full GEWUM oxidation workflow (`chem_input` parsing and formula enumeration -> `possible_oxidation_states.txt` -> `cifgen.inp`); `gen --all` is GEWUM `cifgen --mode all` (no oxidation-state filtering); `gen --supercell` is GEWUM `PT --mode supercell`; `post --ehull` is GEWUM `Ehull_post.py`; `cal --ph` is GEWUM `1ph_uMLIP.py`; `viz --diversity` is GEWUM `visualization.py` (UMAP/t-SNE diversity + word cloud). `mt.tools analyze --oxi-annotate` (or `mt.tools analyze --analyze -m oxi_annotate`) annotates oxidation states in CIF files. Run `mt.tools <GROUP> -h` for its functions and `mt.tools <GROUP> <FLAG> -h` for tool-specific options and examples.

Missing MatterSim weights default to the official Microsoft repository `https://github.com/microsoft/mattersim` (`pretrained_models/`), but mcta also compares download speed against the GitCode mirror `https://gitcode.com/gh_mirrors/ma/mattersim/tree/main/pretrained_models` and automatically switches to the mirror when it is faster (with curl direct connection, retries and resume plus git sparse checkout fallback). Weights are cached in `~/.cache/mcta/seek/models/`. Use `MT_MODEL_SOURCE=auto|official|mirror` to force a source, or `MT_MODEL_REPO` (no default) to override with a local path or another URL; fetch timeout is `MT_MODEL_FETCH_TIMEOUT` (default 120 s) and speed-probe timeout is `MT_MODEL_SPEED_PROBE` (default 8 s). Local files are never overwritten. If both sources fail, mcta prints the exact target path and manual download links instead of failing silently. DPA3/DPA4 models are NOT fetched from GitHub: pass a `dp pretrained` model name (e.g. `DPA-3.3-1M`, `DPA-3.1-3M`, `DPA-3.2-5M`, `DPA4-Neo-OMat24-v20260805`) and mcta runs `dp pretrained download <MODEL>` on demand (cached in `~/.cache/deepmd/pretrained/models/`), or pass a local `.pt`/`.pth`/`.pt2` path. Multitask checkpoints automatically select the `Domains_Alloy` head; override with `MT_DPA_HEAD`.
```bash
mt.seek run -s Ti-C -k 3 -n ti-c           # search by chemical system, export top 3
mt.seek run -f MoS2 -k 5 -F cif,POSCAR     # search by formula
mt.seek ml                                 # analyse <name>/manifest.csv from each export bundle
mt.sqs -i cell.vasp -a "Cu:0.5,Au:0.5" -x 4,4,4 -n cuau-sqs
mt.sqs hull -i energy.csv --mp-data mp2020.json --phase     # hull + phase diagram
mt.sqs adsorb -i Cu.cif --miller 1,1,1 --layers 4 --adsorbate H,OH,CO,H2O
mt.srss -f ThH10 -c mattersim --offline self --element-dir element/
mt.srss resume --home ./ThH10                               # resume from checkpoint
mt.tools gen --oxidation -i chem_input -o ./out             # GEWUM oxidation -> cifgen.inp
mt.tools db -q --db ./ThH10 --sg 225 --epa -2:0.05
```
`mt.seek` exports land in `<name>/` directly under the working root (no `exports/`, no `.tar.gz`, no upload): each bundle holds `README.md`, `manifest.csv`, `mt.seek.db`, and one `<id>/` directory per structure containing only that id's POSCAR (use `-F` to add CIF / JSON / XYZ; INCAR / KPOINTS / job script are written into the same `<id>/` when requested; POTCAR is generated there by `mt.sh po` only when a pseudopotential directory such as `PBE_PATH` is set and exists). `-I` accepts MP IDs, `-t` accepts natural-language tasks, and `-T` downloads more structures. `mt.sqs` bundles additionally contain `sqs.json` and `sqs_summary.csv`; `mt.sqs adsorb` bundles contain `adsorption.json` and `adsorption_summary.csv` (plus `sqs.json` when SQS alloy bulks are used). `mt.seek -h` shows all `run` options plus the `run` / `ml` subcommands; `mt.seek ml -h` shows its own options; `structures.db` management is provided by `mt.tools db` (see `mt.tools db -h`). `mt.sqs -h` shows all `run` options plus the `run` / `hull` / `adsorb` subcommands (use `mt.sqs hull -h` or `mt.sqs adsorb -h` for mode-specific options). `mt.srss -h` shows all `run` options plus the `run` / `resume` / `plot` subcommands (`resume` and `plot` take `--home DIR`). `-F/--formats` accepts `POSCAR` in either case (`POSCAR` and `poscar` are equivalent); short options are case-sensitive.
***
<b><i>mt.mc</i></b>: Monte Carlo simulation of phase transitions in 2D/3D magnetic materials
* Runs the Metropolis Ising model on built-in lattices (square, triangular, bilayer, simple-cubic) or any crystal structure (`-S POSCAR -A Fe -D 3.0 3.6 -x 2 -y 2 -z 2`); any of `-a`, `-J`, `-K` switches to the Heisenberg model. Requires `numba` (`pip install mcta[mc]`); ASE is needed for structure mode.
* `-x`/`-y`/`-z` set the lattice size or supercell multiplier (default `32`, `-z` ignored for 2D); `-e`/`-w` set equilibration/sampling sweeps, `-p`/`-J`/`-K` couplings, `-a` anisotropy, `-i` initial state, `-n/--threads` numba threads, and `--chains` / `--swap-sweeps` / `--seed` control parallel chains, replica exchange and reproducibility. `-t` accepts a count (`35`), a range (`20 25`), start/stop/step (`20 26 2`), separate temperatures (`20 25 30`), or chained ranges.
* Structure mode (`-S/--structure`) reads any ASE-supported file, picks magnetic atoms (`-A Fe,Co` or auto d/f-block), expands the supercell and builds the neighbor table by distance bins (`-D`); `-M/--moments` sets nominal moments (default `2` &rarr; S=±1) and `-I/--ini-spins` the initial state (`fm` / `afm` / `random` or a ±1 list); `-c` is ignored with `-S`. Plots are automatic unless `--no-plot`, and `--replot-log FILE --image-format pdf` re-plots a finished run.
```bash
mt.mc -x 128 -y 128 -t 0 40 2 --chains 6 --seed 42         # 6 parallel chains, reproducible
mt.mc -c triangular -t 0 60 2 --seed 42                    # triangular lattice
mt.mc -c square -a 0.1 -t 20 40 2 -p 5 -J 4 -K 3           # vector spins with anisotropy
mt.mc -S POSCAR -A Fe -D 2.7 3.2 -x 2 -y 2 -z 2 -t 10 30 10 -p 5 2  # from crystal
mt.mc --replot-log square_Ising_32_32.log --image-format pdf        # re-plot a finished run
```
***
<b><i>mt.sh</i></b>: run bash helper scripts by short name
* `mt.sh NAME [args...]` runs `NAME.sh` with bash; local `./NAME.sh` overrides `$MT_SH_SCRIPTS`, then bundled scripts. Bare `mt.sh` lists available scripts.
* Strain scans `x|y|xy [POSCAR] [NPOINTS] [STEP]` write `<factor>/POSCAR` under `x/`, `y/`, or `xy/`; defaults are 4 points per side and step 0.01.
* `kb [POSCAR] [a [b [c]]] [OUT]` expands the structure with ASE and writes `SPOSCAR` by default; missing multipliers default to 1.
* `sy [POSCAR] [symprec]` reports spglib space-group and Wyckoff-site information; the default tolerance is `1e-3` &Aring;.
* Bundled VASP helpers target Linux/WSL; on Windows use Git Bash with `sed` / `awk` / `bc` available.
* `mt.sh ph` / `mt.sh ph3` provide phonopy and phono3py workflow helpers (`mt.sh ph -h` / `mt.sh ph3 -h`).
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
* `mt.server` runs a token-protected web service for browsing, editing and downloading files from the `--home` directory, a browser PTY terminal, and a 3Dmol.js viewer for structures, trajectories and VASP charge densities; it listens on port 9068 by default (`-p`), can run in the foreground (`-f`) or over a Unix socket (`-c|--socket`), and is stopped with `-S` (`-l/--list-status` lists ports, `-S --all` stops them all). On Windows, CPython has no `socket.AF_UNIX`; `-c` prefers native Winsock AF_UNIX and falls back to a local-only loopback endpoint when unavailable, `-u` ignores any directory prefix and uses only the file name in the default socket directory, and `-S -u` / `-l/--list-status` behave the same.
* With `-R user@host[:port]` it browses and transfers remote files over parallel SSH/SFTP channels using key or prompted-password login (`-i/--identity KEY` selects a private key; otherwise ssh-agent and `~/.ssh` defaults are tried), opens a remote `mt.server` for 3D parsing through a Unix-socket tunnel, can forward a remote web service with `-P/--remote-port` (remote port 9071 when omitted) or `--socket`, and keeps a persistent per-host cache; `-D [RPORT [LPORT]]` uses SSH's built-in SOCKS5 to share the local network with the remote host (remote port first, local port second, 9070 and 9069 by default).
* XML and `.json` open as read-only highlighted text, Materials Studio `.xsd` opens as a 3D structure by default (read-only XML via "Open text"), and large files are paged on demand (2 MB text windows, 256 MB structures, 512 MB volumetric files, 1000 trajectory frames / 5 million atoms).
```bash
mt.server                   # background on port 9068; the tokenized URL is printed
mt.server --home ./examples # serve a different directory
mt.server -p 8080           # another port
mt.server -L 0.0.0.0        # listen on all interfaces (asks for yes, then prints a warning)
mt.server -f                # foreground; Ctrl+C to stop
mt.server -N                # no token (asks for yes): open http://127.0.0.1:9068/ directly
mt.server -o run.log        # keep the startup output in run.log (overwritten each start)
mt.server -R user@host:22 --home /home/user/project
mt.server -S                # stop port 9068 and all -c services
mt.server -l                # list every port where mt.server is running
mt.server -S --all          # stop all of them
```

***
<b><i>Third-party components</i></b>

`mt.server` bundles two browser assets, each redistributed under its own license. The full license texts ship with the package:
* **3Dmol.js** (BSD-3-Clause, based on GLmol / Three.js / jQuery) — `mcta/server/3Dmol.LICENSE.txt`.
* **xterm.js 5.5.0** (MIT) — `mcta/server/xterm.LICENSE.txt`.

McTa itself is licensed under the MIT License (`LICENSE`).

"""MD 与后处理工具（GEWUM MDworkflows/md_nvt.py + md_post.py）。

- ``md``      -> 超胞、Langevin NVT、GEWUM 6 列 ``*_md.log``、轨迹与 ``*_final.cif``；
- ``md-post`` -> 逐目录读取 ``*_md.log`` 绘制能量/温度图、写 ``md_summary.csv``，
  并对 ASE 轨迹计算 RDF/MSD 统计。
"""
from __future__ import annotations

import csv
import sys
from pathlib import Path


def _load_atoms(cif_file: str):
    from pymatgen.core import Structure
    from pymatgen.io.ase import AseAtomsAdaptor

    p = Path(cif_file)
    struct = Structure.from_file(str(p), primitive=False if p.suffix.lower() != ".cif" else True)
    return AseAtomsAdaptor.get_atoms(struct)


def _build_calculator(calc: str, model: str | None, device: str):
    from mcta.seek._tools.mechanical import _build_calculator as _bc
    return _bc(calc, model, device)


class MDLogger:
    """GEWUM MDLogger：Step,Time_ps,Temperature_K,Potential_Energy_eV,Kinetic_Energy_eV,Total_Energy_eV"""

    HEADER = ("Step,Time_ps,Temperature_K,Potential_Energy_eV,"
              "Kinetic_Energy_eV,Total_Energy_eV\n")

    def __init__(self, atoms, logfile, header: bool = True):
        self.atoms = atoms
        self.dyn = None
        self._file = open(logfile, "w", encoding="utf-8")
        if header:
            self._file.write(self.HEADER)

    def __call__(self):
        from ase import units
        epot = self.atoms.get_potential_energy()
        ekin = self.atoms.get_kinetic_energy()
        temp = ekin / (1.5 * len(self.atoms) * units.kB)
        time_ps = self.dyn.nsteps * (self.dyn.dt / units.fs) / 1000.0
        self._file.write(f"{self.dyn.nsteps},{time_ps:.4f},{temp:.2f},"
                         f"{epot:.6f},{ekin:.6f},{epot + ekin:.6f}\n")
        self._file.flush()

    def close(self):
        if self._file and not self._file.closed:
            self._file.close()


def cmd_md(cif: str, steps: int = 1000, temp: float = 300,
           calc: str = "mattersim", model: str | None = None,
           device: str = "cpu", out_dir: str = "md", *,
           timestep: float = 1.0, dump_interval: int = 100,
           log_interval: int = 1, friction: float = 0.01,
           supercell: tuple[int, int, int] = (1, 1, 1)) -> int:
    """GEWUM NVT MD：超胞、Langevin、能量/温度日志、轨迹与最终 CIF。"""
    import numpy as np
    from ase.build import make_supercell
    from ase.io.trajectory import Trajectory
    from ase.md.langevin import Langevin
    from ase.md.velocitydistribution import MaxwellBoltzmannDistribution
    from ase import units

    try:
        atoms = _load_atoms(cif)
        calc_obj = _build_calculator(calc, model, device)
    except Exception as e:  # noqa: BLE001
        print(f"ERROR: 初始化 MD 失败：{type(e).__name__}: {e}", file=sys.stderr)
        return 1
    base = Path(cif).stem
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    if any(s > 1 for s in supercell):
        atoms = make_supercell(atoms, np.diag(supercell))
        from ase.io import write as ase_write
        ase_write(str(out / f"{base}_supercell.cif"), atoms)
    atoms.calc = calc_obj
    MaxwellBoltzmannDistribution(atoms, temperature_K=temp)
    dyn = Langevin(atoms, timestep * units.fs, temperature_K=temp, friction=friction)
    logger = MDLogger(atoms, str(out / f"{base}_md.log"))
    logger.dyn = dyn
    dyn.attach(logger, interval=max(1, log_interval))
    traj = Trajectory(str(out / f"{base}_md.traj"), "w", atoms)
    dyn.attach(traj.write, interval=max(1, dump_interval))
    print(f"🔄 MD: {cif}, {steps} 步 @ {temp}K, {len(atoms)} atoms, "
          f"dt={timestep} fs ({calc})")
    try:
        dyn.run(steps)
    finally:
        logger.close()
        traj.close()
    from ase.io import write as ase_write
    ase_write(str(out / f"{base}_final.cif"), atoms)
    print(f"✅ MD 完成 → {out_dir}/ ({base}_md.log, {base}_md.traj, {base}_final.cif)")
    return 0


def _rdf_from_traj(traj, rmax: float = 8.0, nbins: int = 100):
    """对轨迹抽样计算平均 RDF（numpy）。"""
    import numpy as np
    from ase.neighborlist import neighbor_list

    step = max(1, len(traj) // 10)
    hist_sum = np.zeros(nbins, dtype=float)
    n_frames = 0
    for atoms in list(traj)[::step]:
        d = neighbor_list("d", atoms, rmax)
        if len(d) == 0:
            continue
        h, _ = np.histogram(d, bins=nbins, range=(0.0, rmax))
        hist_sum += h
        n_frames += 1
    if n_frames == 0:
        return np.arange(nbins) * rmax / nbins, np.zeros(nbins)
    r = (np.arange(nbins) + 0.5) * rmax / nbins
    shell = 4.0 * np.pi * r ** 2 * (rmax / nbins)
    g = hist_sum / n_frames / max(shell, 1e-12)
    return r, g


def _msd_from_traj(traj):
    """计算原子均方位移 MSD（Å²，相对于首帧，未做 PBC 展开）。"""
    import numpy as np
    if len(traj) < 2:
        return []
    ref = traj[0].get_positions()
    return [float(np.mean(np.sum((a.get_positions() - ref) ** 2, axis=1)))
            for a in traj]


def cmd_md_post(traj_file: str = "md.traj", out: str = "md_post.csv", *,
                base_dir: str | None = None, plots_dir: str = "md_plots",
                pattern: str = "md_output_*", single: str | None = None,
                rdf: bool = False, msd: bool = False) -> int:
    """MD 后处理：读取 GEWUM ``*_md.log`` 绘图并汇总，或读取 ASE 轨迹做 RDF/MSD。"""
    import math
    from mcta.seek.seek import read_atoms

    # 模式 A：GEWUM md_post.py（目录 / *_md.log）
    target = single or (base_dir if (base_dir and Path(base_dir).is_dir()
                                      and not Path(base_dir).suffix == ".traj")
                        else None)
    if target is not None:
        base = Path(target)
        if base.is_file():
            folders = [base.parent]
        elif base.is_dir() and list(base.glob("*_md.log")):
            folders = [base]
        else:
            folders = [d for d in sorted(base.glob(pattern)) if d.is_dir()]
            if not folders:
                folders = [d for d in sorted(base.iterdir())
                           if d.is_dir() and list(d.glob("*_md.log"))]
        if not folders:
            print(f"ERROR: {target} 下未找到含 *_md.log 的目录", file=sys.stderr)
            return 1
        rows = []
        plots = Path(plots_dir)
        for folder in folders:
            logs = sorted(folder.glob("*_md.log"))
            if not logs:
                continue
            cifs = sorted(folder.glob("*_final.cif")) or sorted(folder.glob("*_supercell.cif"))
            n_atoms = len(read_atoms(str(cifs[0]))) if cifs else 0
            with open(logs[0], newline="", encoding="utf-8-sig") as fh:
                data = list(csv.DictReader(fh))
            if not data:
                continue
            times = [float(r["Time_ps"]) for r in data]
            temps = [float(r["Temperature_K"]) for r in data]
            epa = [float(r["Potential_Energy_eV"]) / max(1, n_atoms) for r in data]
            mean_t = sum(temps) / len(temps)
            std_t = math.sqrt(sum((t - mean_t) ** 2 for t in temps) / len(temps))
            rows.append({
                "Folder": str(folder), "Atoms": n_atoms,
                "Time_ps": f"{max(times):.2f}", "Avg_Temp_K": f"{mean_t:.2f}",
                "Std_Temp_K": f"{std_t:.2f}",
                "Final_Energy_eV_per_atom": f"{epa[-1]:.6f}",
                "Avg_Energy_eV_per_atom": f"{sum(epa) / len(epa):.6f}",
            })
            try:
                import matplotlib
                matplotlib.use("Agg")
                import matplotlib.pyplot as plt
                fig, axes = plt.subplots(2, 1, figsize=(10, 6), sharex=True)
                axes[0].plot(times, epa, color="#1f77b4")
                axes[0].set_ylabel("Potential Energy (eV/atom)")
                axes[0].set_title(f"MD Simulation: {folder.name}")
                axes[1].plot(times, temps, color="#d62728")
                axes[1].set_xlabel("Time (ps)")
                axes[1].set_ylabel("Temperature (K)")
                for ax in axes:
                    ax.grid(True, alpha=0.3)
                fig.tight_layout()
                plots.mkdir(parents=True, exist_ok=True)
                fig.savefig(plots / f"{folder.name}.png", dpi=150)
                plt.close(fig)
            except Exception as e:  # noqa: BLE001
                print(f"  WARN 绘图失败 {folder.name}: {e}", file=sys.stderr)
        if not rows:
            print("ERROR: 无有效 MD 日志数据", file=sys.stderr)
            return 1
        fields = ["Folder", "Atoms", "Time_ps", "Avg_Temp_K", "Std_Temp_K",
                  "Final_Energy_eV_per_atom", "Avg_Energy_eV_per_atom"]
        _write_csv(out, fields, rows)
        _write_csv(plots / "md_summary.csv", fields, rows)
        print(f"✅ md-post: {len(rows)} 个 MD 目录 → {out}, {plots / 'md_summary.csv'}")
        return 0

    # 模式 B：ASE md.traj
    p = Path(traj_file)
    if not p.is_file():
        print(f"ERROR: 找不到 {traj_file}", file=sys.stderr)
        return 1
    from mcta._structure_convert import traj_read
    traj = traj_read(str(p))
    if not traj:
        print(f"ERROR: {traj_file} 为空", file=sys.stderr)
        return 1
    energies = [a.get_potential_energy() for a in traj]
    volumes = [a.get_volume() for a in traj]
    rows = [{"frame": i, "energy_eV": f"{e:.4f}", "volume_A3": f"{v:.4f}"}
            for i, (e, v) in enumerate(zip(energies, volumes))]
    _write_csv(out, ["frame", "energy_eV", "volume_A3"], rows)
    print(f"✅ md-post: {len(rows)} frames → {out}")
    print(f"   E: {min(energies):.4f} ~ {max(energies):.4f} eV")
    print(f"   V: {min(volumes):.2f} ~ {max(volumes):.2f} Å³")
    if rdf:
        r, g = _rdf_from_traj(traj)
        _write_csv(Path(out).with_name("md_rdf.csv"), ["r_A", "g_r"],
                   [{"r_A": f"{x:.4f}", "g_r": f"{y:.4f}"} for x, y in zip(r, g)])
        print(f"   RDF → {Path(out).with_name('md_rdf.csv')}")
    if msd:
        vals = _msd_from_traj(traj)
        _write_csv(Path(out).with_name("md_msd.csv"), ["frame", "msd_A2"],
                   [{"frame": i, "msd_A2": f"{v:.4f}"} for i, v in enumerate(vals)])
        print(f"   MSD → {Path(out).with_name('md_msd.csv')}")
    return 0


def _write_csv(path: str | Path, fieldnames: list[str], rows: list[dict]) -> None:
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    with open(p, "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=fieldnames)
        w.writeheader()
        w.writerows(rows)

"""结构文件写出、导出包汇总与清单（mcta.seek._data 子模块）。"""
from __future__ import annotations  # Python 3.9 也能解析 dict | None 等注解

import csv
import json
import os
import shutil
from datetime import datetime
from pathlib import Path

from mcta.seek import config
from mcta.seek._select import state

from .mp import (
    _checked_export_dir, _safe_name, _to_structure,
    describe_structure, get_structure,
)


JOB_TEMPLATES = {
    "INCAR": """# mt.seek 模板 — 按体系自行调整
SYSTEM = __SYSTEM__
ENCUT  = 520
PREC   = Accurate
EDIFF  = 1E-5
EDIFFG = -0.02
ISMEAR = 0
SIGMA  = 0.05
IBRION = 2
NSW    = 100
ISIF   = 3
LREAL  = Auto
LWAVE  = .FALSE.
LCHARG = .FALSE.
# 磁性体系：取消下面两行注释并按实际设置
# ISPIN  = 2
# MAGMOM = __MAGMOM__
""",
    "KPOINTS": """K-Points (auto)
0
Gamma
__KX__ __KY__ __KZ__
0 0 0
""",
    "submit.slurm": """#!/bin/bash
#SBATCH -J __NAME__
#SBATCH -p __PARTITION__
#SBATCH -N 1
#SBATCH -n 32
#SBATCH -o slurm-%j.out
#SBATCH -e slurm-%j.err
#SBATCH -t 24:00:00

module load vasp/6.4.2          # 按集群实际模块名修改
cd $SLURM_SUBMIT_DIR
mpirun -np 32 vasp_std > vasp.out
""",
}

# ---------------------------------------------------------------- 文本对齐
def _disp_width(text: str) -> int:
    """终端显示宽度：中日韩全角字符占 2 列。"""
    import unicodedata
    return sum(2 if unicodedata.east_asian_width(ch) in "WF" else 1
               for ch in str(text))


def pad(text, width: int) -> str:
    """按显示宽度左对齐补空格（str.ljust 对中文会错位）。"""
    text = str(text)
    return text + " " * max(0, width - _disp_width(text))


def _make_potcar(out: Path) -> str:
    """在 POSCAR 同目录调用 mt.sh po 拼接 POTCAR。

    先检查赝势目录是否给定且存在（与 po.sh 的查找优先级一致），再在 out
    目录里执行 `mt.sh po`；po.sh 会按 POSCAR 顺序拼好 POTCAR 并写在同目录。
    返回空串表示成功，否则返回给用户看的跳过/失败说明（不阻断导出）。
    """
    if config.get_pseudopotential_path() is None:
        return ("未配置赝势目录或目录不存在，跳过 POTCAR"
                "（设置 PBE_PATH / LDA_PATH / GGA_PATH 后自动生成）")
    if not (out / "POSCAR").is_file():
        return "本次未生成 POSCAR，跳过 POTCAR"
    try:
        from mcta.sh._cli import main as sh_main
        cwd = Path.cwd()
        os.chdir(out)
        try:
            rc = sh_main(["po"])
        finally:
            os.chdir(cwd)
    except Exception as e:  # noqa: BLE001
        return f"调用 mt.sh po 失败：{type(e).__name__}: {e}"
    if rc != 0:
        return f"mt.sh po 退出码 {rc}，POTCAR 可能不完整"
    return ""


def write_structure_files(mp_id: str, structure_dict: dict = None,
                          formats=None, out_dir: str = None,
                          jobtm: bool = False) -> dict:
    """把一个结构写成结构文件，返回文件清单。

    默认只写 POSCAR；CIF / JSON / XYZ 仅在 formats 显式指定时写出。
    文件名统一用小写，便于服务器端脚本按通配符批量读取。
    """
    try:
        if structure_dict is None:
            got = get_structure(mp_id)
            if "error" in got:
                return got
            structure_dict = got["structure_dict"]
        mp_id = _safe_name(mp_id)
        formats = [f.lower() for f in (formats or config.DEFAULT_FORMATS)]
        unknown = [f for f in formats if f not in config.STRUCT_FORMATS]
        if unknown:
            return {"error": f"无效的结构格式：{', '.join(unknown)}"}
        st = _to_structure(structure_dict)
        info = describe_structure(structure_dict)
        if "error" in info:
            return info

        out = Path(out_dir) if out_dir else (config.STAGING_CACHE / mp_id)
        out.mkdir(parents=True, exist_ok=True)

        # 缓存目录会跨命令复用；删除本次未请求的旧产物，避免它们被打进新包。
        output_names = {"cif": "structure.cif", "poscar": "POSCAR",
                        "json": "structure.json", "xyz": "structure.xyz"}
        requested = set(formats)
        if "vasp" in requested:
            requested.add("poscar")
        for fmt, fname in output_names.items():
            stale = out / fname
            if fmt not in requested and stale.exists():
                stale.unlink()
        # 作业文件（INCAR/KPOINTS/submit.slurm/POTCAR）直接写在编号目录根。
        # POTCAR 无论是否重生成都先清掉旧的：赝势不可用时不能把上次的留在包里。
        job_names = list(JOB_TEMPLATES) + ["POTCAR"]
        if jobtm:
            stale = out / "POTCAR"
            if stale.exists():
                stale.unlink()
        else:
            for name in job_names:
                stale = out / name
                if stale.exists():
                    stale.unlink()
            shutil.rmtree(out / "job_template", ignore_errors=True)

        from mcta.seek._cli import write_structure
        written = {}
        if "cif" in formats:
            p = out / "structure.cif"
            write_structure(st, p)
            written["cif"] = str(p)
        if "poscar" in formats or "vasp" in formats:
            p = out / "POSCAR"
            write_structure(st, p)
            written["poscar"] = str(p)
        if "json" in formats:
            p = out / "structure.json"
            p.write_text(json.dumps(st.as_dict(), ensure_ascii=False, indent=1),
                         encoding="utf-8")
            written["json"] = str(p)
        if "xyz" in formats:
            p = out / "structure.xyz"
            write_structure(st, p)
            written["xyz"] = str(p)

        potcar_status = ""
        if jobtm:
            # 作业文件直接落进编号目录（不再单独建 job_template/ 子目录），
            # 便于在服务器上 cd 到编号目录即可提交。
            d = {"SYSTEM": f"{mp_id} {info['formula']}",
                 "NAME": f"{mp_id}", "PARTITION": "normal",
                 "MAGMOM": " ".join(["5.0"] * info["n_sites"]),
                 "KX": 8, "KY": 8, "KZ": 8}
            for fname, text in JOB_TEMPLATES.items():
                for k, v in d.items():
                    text = text.replace(f"__{k}__", str(v))
                (out / fname).write_text(text, encoding="utf-8")
                written[fname] = str(out / fname)
            # POTCAR：赝势目录可用时调 mt.sh po，在 POSCAR 同目录拼接生成。
            potcar_status = _make_potcar(out)
            potcar = out / "POTCAR"
            if potcar.is_file() and potcar.stat().st_size > 0:
                written["POTCAR"] = str(potcar)
                if not potcar_status:
                    potcar_status = "ok"

        state.register_structure(mp_id, info.get("formula", "?"), str(out),
                                 "exported", {"files": list(written), **info})
        result = {"mp_id": mp_id, "export_dir": str(out), "files": written,
                  "meta": info}
        if jobtm:
            result["potcar"] = potcar_status or "未生成"
        return result
    except Exception as e:  # noqa: BLE001
        return {"error": f"{type(e).__name__}: {e}"}


# ---------------------------------------------------------------- 打包
MANIFEST_FIELDS = ["mp_id", "formula", "n_sites", "spacegroup", "dimensionality",
                   "volume_A3", "a_A", "b_A", "c_A", "likely_2d", "magnetic_elements",
                   "e_above_hull_eV", "band_gap_eV", "export_dir"]


def make_bundle(name: str, entries: list, source: str = "Materials Project",
                extra_files: dict = None) -> dict:
    """把若干结构目录汇总成一个导出包目录。

    直接在服务器上运行，不再打包、不再 scp：产物只有 WORKROOT/<name>/，
    结构直接放在包根的 <编号>/ 下，另含 README.md / manifest.csv / mt.seek.db。

    entries: [{"mp_id":..., "export_dir":..., "meta": {...}, "e_above_hull_eV":..., ...}]
    source: 清单 README 里写的结构来源（SQS 模式下换成自定义晶胞的说明）
    extra_files: {文件名: 文本}，写在包根目录（如 sqs.json / sqs_summary.csv）
    """
    try:
        if not entries:
            return {"error": "没有可打包的结构"}
        config.ensure_dirs()
        name = _safe_name(name)
        try:
            root = _checked_export_dir(name)
        except ValueError as e:
            return {"error": str(e)}
        if root.exists():
            shutil.rmtree(root)
        root.mkdir(parents=True)

        rows = []
        for e in entries:
            mp_id = _safe_name(e["mp_id"])
            src = Path(e["export_dir"])
            dst = root / mp_id
            if dst.exists():
                shutil.rmtree(dst)
            state._copy_tree_no_metadata(src, dst)
            meta = e.get("meta", {}) or {}
            lat = meta.get("lattice", ["", "", ""])
            rows.append({
                "mp_id": mp_id,
                "formula": meta.get("formula", "?"),
                "n_sites": meta.get("n_sites", ""),
                "spacegroup": meta.get("spacegroup", ""),
                "dimensionality": meta.get("dimensionality", ""),
                "volume_A3": meta.get("volume_A3", ""),
                "a_A": lat[0] if len(lat) > 0 else "",
                "b_A": lat[1] if len(lat) > 1 else "",
                "c_A": lat[2] if len(lat) > 2 else "",
                "likely_2d": meta.get("likely_2d", ""),
                "magnetic_elements": "".join(meta.get("magnetic_elements", [])),
                "e_above_hull_eV": e.get("e_above_hull_eV", ""),
                "band_gap_eV": e.get("band_gap_eV", ""),
                "export_dir": mp_id,
            })

        with (root / "manifest.csv").open("w", newline="", encoding="utf-8") as f:
            # lineterminator="\n"：Windows 上默认写 \r\n，服务器端 awk/csv
            # 会把 \r 读进最后一个字段（export_dir），导致路径拼错
            w = csv.DictWriter(f, fieldnames=MANIFEST_FIELDS, lineterminator="\n")
            w.writeheader()
            w.writerows(rows)

        (root / "README.md").write_text(_bundle_readme(name, rows, source),
                                        encoding="utf-8")
        for fname, text in (extra_files or {}).items():
            (root / fname).write_text(text, encoding="utf-8")
        # 先记本次汇总事件，再复制库：包内 db 也含 make_bundle 这条，自洽可追溯。
        # 真库在统一缓存 ~/.cache/mcta/seek/，包内只是随包快照。
        state.log_event("make_bundle", {"name": name, "n": len(rows)},
                        {"dir": str(root)})
        state.copy_db_into(root)
        return {"bundle_dir": str(root), "n_structures": len(rows),
                "manifest": str(root / "manifest.csv"),
                "db": str(root / "mt.seek.db")}
    except Exception as e:  # noqa: BLE001
        return {"error": f"{type(e).__name__}: {e}"}


def _bundle_readme(name: str, rows: list, source: str = "Materials Project") -> str:
    ts = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    is_sqs = source != "Materials Project"
    lines = [
        f"# {name}",
        "",
        f"生成时间：{ts}　由 mt.seek 导出（直接在服务器上运行），结构来源 {source}。",
        "",
        f"结构数量：**{len(rows)}**",
    ]
    if is_sqs:
        lines += ["", "> SQS 是准随机超胞：用有限大小超胞复现无限随机固溶体的关联函数。",
                  "> 每个结构的 objective 见 `sqs_summary.csv`（越小越接近理想随机），",
                  "> 完整参数（晶胞、子晶格、扩胞倍数、迭代数）见 `sqs.json`。"]
    lines += [
        "",
        "## 目录结构",
        "",
        "```",
        f"{name}/",
        "├── README.md          # 本说明",
        "├── manifest.csv       # 结构清单与元信息",
        "├── mt.seek.db         # 本次检索/导出的事件与结构状态（SQLite）",
        "├── <编号>/            # 每个结构一个目录（编号即 mp_id 或 SQS 编号）",
        "│   ├── POSCAR                     # 默认只有这一个结构文件",
        "│   ├── *.cif / *.json / *.xyz      # 仅 -F 显式指定这些格式时才有",
        "│   └── INCAR / KPOINTS / 提交脚本 / POTCAR   # 仅 -j/--job-template 时生成；POTCAR 需赝势目录",
        "└── ...",
        "```",
        "",
        "本包已在服务器上就地生成，无需上传、无需解压。按 `manifest.csv` 的",
        "`export_dir`（相对本包目录）进入对应编号目录，即为该结构的全部文件；",
        "其中 POSCAR 可直接作为计算输入，作业模板按实际体系修改后使用。",
        "",
        "## 结构清单",
        "",
        "| 编号 | 化学式 | 原子数 | 空间群 | 磁性元素 | ehull (eV) | 带隙 (eV) |",
        "|---|---|---|---|---|---|---|",
    ]
    for r in rows:
        lines.append(
            f"| {r['mp_id']} | {r['formula']} | {r['n_sites']} | {r['spacegroup']} | "
            f"{r['magnetic_elements'] or '-'} | {r['e_above_hull_eV']} | {r['band_gap_eV']} |")
    tail = ("", "> SQS 结构的无序度会随弛豫退化：建议固定体积（ISIF=2）后弛豫，"
                "再用 SRO 复核。", "")
    if not is_sqs:
        tail = ("", "> 结构版权与引用遵循 Materials Project 使用条款；发表时请引用对应 mp-id。", "")
    lines += list(tail)
    return "\n".join(lines)


def list_exports() -> dict:
    """列出已有的导出包，便于人工确认。"""
    items = []
    for p in sorted(config.EXPORT_ROOT.iterdir()):
        if p.is_dir() and (p / "manifest.csv").exists():
            items.append({"name": p.name, "dir": str(p)})
    return {"exports": items, "n": len(items)}

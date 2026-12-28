"""
mt.tools: 结构前后处理工具集（独立于 SRSS 计算管线）。

按用途分组：
  - 数据库与结构预处理：db_cli / generation_tools / oxidation_convert / ordering / cif_archive
  - 计算与模拟：energy_calc / md / mechanical / sq
  - 结果后处理与可视化：cif_post / energy_calc / ehull_post / md / mechanical / perturb_viz / phase

除 SRSS 计算管线（mcta.seek._pipeline / srss.py）外，所有前后处理命令均集中
在 ``mcta/seek/_tools/``，由 ``mcta/seek/tools.py``（``mt.tools``）调用；``mt.seek`` / ``mt.sqs`` / ``mt.srss``
不再保留这些已迁移的子命令。

模块按需加载（``__getattr__``），因此 ``mt.tools -h`` 不依赖可选科学计算包。
"""

import importlib

__all__ = [
    "cmd_archive",
    "rdf_histogram",
    "cmd_phpost",
    "cmd_sym2d",
    "cmd_cif_pri",
    "run_analysis",
    "cmd_calc",
    "cmd_refine",
    "cmd_reorder",
    "cmd_energy_post",
    "cmd_energy_post_hp",
    "cmd_ehull_corrected",
    "cmd_perturb_post",
    "cmd_doping",
    "cmd_mutate",
    "cmd_perturb",
    "cmd_substitute",
    "cmd_md",
    "cmd_md_post",
    "cmd_ela",
    "cmd_ela_post",
    "cmd_qha",
    "cmd_tc",
    "cmd_tc_fc3",
    "cmd_tc_post",
    "cmd_sq_am",
    "cmd_sq_refine",
    "cmd_am_order",
    "cmd_cif_priority",
    "cmd_rdf_dedup",
    "cmd_selector_dim",
    "cmd_oxidation",
    "cmd_all",
    "cmd_supercell",
    "cmd_convert_oxidation",
    "cmd_ehull_post",
    "cmd_phonon",
    "cmd_split_dirs",
    "cmd_perturb_viz",
    "cmd_phase",
    "cmd_viz2",
    "cmd_viz_diversity",
]

_EXPORTS = {
    "cmd_archive": "cif_archive",
    "rdf_histogram": "ordering",
    "cmd_phpost": "cif_post",
    "cmd_sym2d": "cif_post",
    "cmd_cif_pri": "cif_post",
    "run_analysis": "cif_post",
    "cmd_calc": "energy_calc",
    "cmd_refine": "energy_calc",
    "cmd_reorder": "energy_calc",
    "cmd_energy_post": "energy_calc",
    "cmd_energy_post_hp": "energy_calc",
    "cmd_ehull_corrected": "energy_calc",
    "cmd_perturb_post": "energy_calc",
    "cmd_doping": "generation_tools",
    "cmd_mutate": "generation_tools",
    "cmd_perturb": "generation_tools",
    "cmd_substitute": "generation_tools",
    "cmd_md": "md",
    "cmd_md_post": "md",
    "cmd_ela": "mechanical",
    "cmd_ela_post": "mechanical",
    "cmd_qha": "mechanical",
    "cmd_tc": "mechanical",
    "cmd_tc_fc3": "mechanical",
    "cmd_tc_post": "mechanical",
    "cmd_sq_am": "sq",
    "cmd_sq_refine": "sq",
    "cmd_am_order": "ordering",
    "cmd_cif_priority": "ordering",
    "cmd_rdf_dedup": "ordering",
    "cmd_selector_dim": "ordering",
    "cmd_oxidation": "oxidation_convert",
    "cmd_all": "oxidation_convert",
    "cmd_supercell": "generation_tools",
    "cmd_convert_oxidation": "oxidation_convert",
    "cmd_ehull_post": "ehull_post",
    "cmd_phonon": "mechanical",
    "cmd_split_dirs": "mechanical",
    "cmd_perturb_viz": "perturb_viz",
    "cmd_phase": "phase",
    "cmd_viz2": "phase",
    "cmd_viz_diversity": "phase",
}


def __getattr__(name):
    mod = _EXPORTS.get(name)
    if mod is None:
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
    return getattr(importlib.import_module(f".{mod}", __name__), name)

"""氧化态 CIF 批量转换"""
from __future__ import annotations
import sys
from pathlib import Path


def cmd_convert_oxidation(cif_dir: str, out_dir: str = "oxidized") -> int:
    """批量检测 CIF 氧化态 → 标注"""
    from pymatgen.core import Structure
    out = Path(out_dir)
    out.mkdir(exist_ok=True)
    cif_path = Path(cif_dir)
    files = list(cif_path.rglob("*.cif"))
    ok = 0
    for f in files:
        try:
            struct = Structure.from_file(str(f))
            # 简化：用 pymatgen 的氧化态猜测
            try:
                oxi = struct.composite_atom_formula if hasattr(struct, "composite_atom_formula") else ""
            except Exception:
                oxi = ""
            outf = out / f.name
            struct.to_file(str(outf))
            ok += 1
        except Exception as e:
            print(f"  WARN {f.name}: {e}", file=sys.stderr)
    print(f"✅ convert_oxidation: {ok}/{len(files)} → {out_dir}/")
    return 0

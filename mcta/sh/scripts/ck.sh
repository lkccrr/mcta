#!/bin/bash
# ck: check that the four input files are present; if POTCAR is missing, call po.sh pos first
PO=po.sh; [ -f "$PO" ] || PO="$(dirname "${BASH_SOURCE[0]}")/po.sh"
if [[ -s POTCAR ]]; then :; else bash "$PO" pos; fi
if [[ -s POSCAR && -s INCAR && -s KPOINTS && -s POTCAR ]]; then :; else exit 1; fi

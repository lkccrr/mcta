"""z2: ASE structure format converter.

Usage:
    mt.sh z2 IN [OUT]
    z2 IN [OUT]

Arguments:
    IN    input structure file (any ASE-readable format: POSCAR / CONTCAR / *.cif /
         *.xyz / *.pdb / *.traj, etc.). Exits with an error if the format is unrecognized.
    OUT   optional output target. Four cases:
          · omitted -> write .cif next to the input file with the same stem (default format)
          · POSCAR / SPOSCAR / CONTCAR -> write a file of that name in VASP format
          · extension (.cif / cif / .xyz ...) -> append that extension to the input stem
          · full path (with directory) -> write to the given path; the extension selects
            the format (POSCAR / SPOSCAR / CONTCAR as filename means VASP format)

    VASP output always uses direct=True, vasp5=True; if the input is also VASP with
    contiguous element groups, the original order is preserved, otherwise atoms are
    grouped by increasing atomic number.

    Constraints on fixed atoms: when both source and target formats support constraints
    (VASP / XSD / XTD / traj / extxyz, etc.), they are carried over by default: VASP
    writes Selective dynamics + T/F, XSD/XTD write CompleteRestriction and
    RestrictedBy/RestrictedProperties on Atom3d, and native ASE formats store atom
    constraints. selective=false removes existing constraints for all output formats.

Examples:
    mt.sh z2 POSCAR                  # POSCAR -> POSCAR.cif
    mt.sh z2 CONTCAR .xyz            # CONTCAR -> CONTCAR.xyz
    mt.sh z2 CONTCAR xyz             # CONTCAR -> CONTCAR.xyz (leading dot added)
    mt.sh z2 POSCAR out.cif          # -> out.cif
    mt.sh z2 POSCAR /tmp/si.extxyz   # -> /tmp/si.extxyz
    mt.sh z2 si.cif POSCAR           # -> POSCAR (VASP format)
    mt.sh z2 si.cif SPOSCAR          # -> SPOSCAR (VASP format)
    mt.sh z2 CONTCAR POSCAR selective=false  # convert and drop existing constraints
"""

import os
import sys

from mcta._structure_convert import (
    VASP_OUTPUT_KEYS,
    _fail, _parse_kv_args,
    _resolve_format, _resolve_out, _read_atoms, convert_structure,
)

VASP_VASP_KWARGS = {
    "direct", "cartesian", "vasp5", "selective",
    "precision", "scale_precision", "lattice_precision", "coord_precision",
}


def main(argv=None):
    args = list(sys.argv[1:] if argv is None else argv)
    if args and args[0] in ("-h", "-H", "--help", "help"):
        print(__doc__.strip())
        return 0

    if not args:
        return _fail("missing input file argument")

    positional = []
    kwarg_tokens = []
    for a in args:
        if "=" in a and not a.startswith("-"):
            kwarg_tokens.append(a)
        else:
            positional.append(a)
    if len(positional) > 2:
        return _fail("at most 2 positional arguments: INPUT [OUTPUT]")

    vasp_kwargs = {k: v for k, v in _parse_kv_args(kwarg_tokens).items()
                   if k in VASP_VASP_KWARGS}
    src = positional[0]
    out_arg = positional[1] if len(positional) >= 2 else None

    if not os.path.isfile(src):
        return _fail("input file not found: %r (cwd: %s)" % (src, os.getcwd()))

    src_is_vasp = _resolve_format(src) == "vasp"
    if out_arg is None and vasp_kwargs and src_is_vasp:
        out = src
    else:
        out = _resolve_out(src, out_arg)

    atoms = _read_atoms(src)
    if atoms is None:
        return _fail(
            "ASE cannot recognize the format of %r.\n"
            "  Supported: POSCAR / CONTCAR / .cif / .xyz / .extxyz / .pdb / .traj "
            "etc.; some formats require pip install pymatgen." % src)

    fmt = _resolve_format(out)
    is_vasp_out = fmt == "vasp" or (
        fmt is None and any(k in os.path.basename(out).upper()
                            for k in VASP_OUTPUT_KEYS))
    kwargs = {k: v for k, v in vasp_kwargs.items()
              if is_vasp_out or k == "selective"}
    if not is_vasp_out:
        ignored = sorted(k for k in vasp_kwargs if k != "selective")
        if ignored:
            print("  (non-VASP output, ignoring parameters: %s)" % ", ".join(ignored))

    ok, message, natoms, fixed_count = convert_structure(
        src, out, atoms=atoms, **kwargs)
    if not ok:
        return _fail(message)

    extra = ""
    if kwargs.get("selective") is False and fixed_count:
        extra = ", removed %d fixed atom(s)" % fixed_count
    elif fixed_count:
        extra = ", %d fixed atom(s)" % fixed_count
    mode_note = " (in-place)" if (out_arg is None and out == src) else ""
    print("%s  ->  %s%s  (%d atoms%s)" % (src, out, mode_note, natoms, extra))
    return 0


if __name__ == "__main__":
    sys.exit(main())

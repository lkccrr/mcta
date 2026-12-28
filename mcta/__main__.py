"""mt: unified command entry point — describes each tool and forwards arguments verbatim."""

import glob
import importlib
import os
import shutil
import sys

from mcta import (
    HELP_TEXT, OVERVIEW_TEXT, TOOLS, _PHONON_MARKS,
    _VASP_MARKS, _line, version_string,
)

_ENTRY = {
    "plot": "mcta.plot._cli",
    "seek": "mcta.seek.seek",
    "sqs": "mcta.seek.sqs",
    "srss": "mcta.seek.srss",
    "tools": "mcta.seek.tools",
    "sh": "mcta.sh._cli",
    "mc": "mcta.mc._cli",
    "server": "mcta.server._cli",
}


def _tool(key):
    for tool in TOOLS:
        if tool["key"] == key:
            return tool
    return None


def _detect(directory="."):
    """Guess the next command from files in the current directory; return (found, hints)."""
    found = [n for n in _VASP_MARKS if os.path.exists(os.path.join(directory, n))]
    phonon = [n for n in _PHONON_MARKS if os.path.exists(os.path.join(directory, n))]
    dat = sorted(os.path.basename(p) for pattern in ("BAND.dat", "PBAND*.dat", "PDOS*.dat")
                 for p in glob.glob(os.path.join(directory, pattern)))

    hints = []
    if found:
        if "EIGENVAL" in found:
            hints.append("mt.plot band -i . -d" if "DOSCAR" in found
                         else "mt.plot band -i .")
            if "DOSCAR" in found:
                hints.append("mt.plot dos -i .")
        elif "DOSCAR" in found:
            hints.append("mt.plot dos")
        else:
            hints.append("mt.plot band -r -p s,p,d")
    if phonon:
        if any(n in phonon for n in ("band.conf", "mesh.conf")):
            hints.append("mt.sh ph band" if "band.conf" in phonon else "mt.sh ph dos")
        elif "phonopy_params.yaml" in phonon:
            hints.append("mt.sh ph band")
        elif "vasprun.xml" in phonon:
            # vasprun.xml 既可能是能带计算的输出，也可能是声子的力计算
            hints.append("mt.plot band -i .")
            hints.append("mt.sh ph -x")
        elif "FORCE_SETS" in phonon or "FORCE_CONSTANTS" in phonon:
            hints.append("mt.sh ph band")
        if "projected_dos.dat" in phonon or "total_dos.dat" in phonon:
            hints.append("mt.plot phdos")
    if dat and not found:
        hints.append("mt.plot band -i ." if any("BAND" in n for n in dat)
                     else "mt.plot dos")
    return found + phonon + dat, hints


def overview(directory="."):
    print(OVERVIEW_TEXT)

    found, hints = _detect(directory)
    print("Directory %s" % os.path.abspath(directory))
    if found:
        print("Found     " + ", ".join(found))
    if hints:
        print("Suggest   " + hints[0])
        for hint in hints[1:]:
            print("          " + hint)
    elif not found:
        print("No recognizable VASP / phonopy result files")
    print("\n" + version_string() + "\n")


def which():
    print(version_string())
    names = ("mt",) + tuple(tool["name"] for tool in TOOLS)
    for name in names:
        path = shutil.which(name)
        print("  " + _line(name, 15) + (path or "not found (mt is not installed in this environment)"))
    return 0 if all(shutil.which(name) for name in names) else 1


def _run(key, argv):
    """Call the target entry point in-process with verbatim arguments.

    Import only the selected command's module so plotting dependencies are
    not required for other commands (e.g. ``mt seek -h`` / ``mt server``).
    """
    name = _tool(key)["name"]
    mod = importlib.import_module(_ENTRY[key])
    saved = sys.argv
    sys.argv = [name] + list(argv)
    try:
        return mod.main()
    finally:
        sys.argv = saved


def main(argv=None):
    args = list(sys.argv[1:] if argv is None else argv)
    if not args:
        overview()
        return 0

    head, rest = args[0], args[1:]
    if head in ("-h", "-H", "--help", "help"):
        print(HELP_TEXT)
        print("\nRun 'mt <command> -h' for command options; 'mt -v' for version; 'mt which' for install paths")
        return 0
    if head in ("-v", "-V", "--version", "version"):
        print(version_string())
        return 0
    if head in ("which", "where"):
        return which()

    if _tool(head) is None:
        print("ERROR: unknown command %r." % head)
        print("Available: mt / mt plot / mt seek / mt sqs / mt srss / mt tools / mt sh / mt mc / mt server / mt which / mt -v/-V")
        print("For plotting use mt.plot band|dos|phband|phdos; for phonopy workflows use mt.sh ph / mt.sh ph3")
        return 2
    result = _run(head, rest)
    return result if isinstance(result, int) else 0


if __name__ == "__main__":
    sys.exit(main())

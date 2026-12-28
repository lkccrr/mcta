"""mt.sh entry point: run local, custom, or bundled bash scripts.

Usage:
    mt.sh                   list available scripts and their origins
    mt.sh NAME [args...]    run NAME in the current directory, e.g. mt.sh xy runs xy.sh,
                           forwarding arguments verbatim
    mt.sh N NAME [args...]  run NAME in every subdirectory at depth N below the current directory;
                           e.g. mt.sh 1 mv visits all direct subdirectories (including symlinks
                           to directories) and runs mt.sh mv in each;
                           N is a natural number without leading zeros, and directories are sorted
                           in natural numeric order (1 < 2 < 10, 001 < 002 < 010).
                           For NAME = ph / ph3, one confirmation is asked before the loop:
                           confirm to run silently with -Y in each subdirectory, or decline to
                           print the commands once with -R in the current directory and exit.

Search order: ./NAME.sh in the current directory, $MT_SH_SCRIPTS (multiple directories separated
by the system path separator), then the bundled scripts/ directory. NAME must be a script name,
not a path. (Scripts use Unix tools such as sed/awk/bc; Linux/WSL is recommended.)
"""
import logging

logger = logging.getLogger(__name__)

import os
import re
import shutil
import stat
import subprocess
import sys
from pathlib import Path

BUILTIN_DIR = Path(__file__).resolve().parent / "scripts"
SUFFIXES = (".sh",)

_DIGITS = re.compile(r"^\d+$")


def _variants(name):
    return [name] + [name + s for s in SUFFIXES if not name.endswith(SUFFIXES)]


def _valid_name(name):
    path = Path(name)
    return bool(name) and not path.is_absolute() and path.name == name \
        and name not in (".", "..")


def _script_dirs():
    dirs = [("local", Path.cwd())]
    custom = os.environ.get("MT_SH_SCRIPTS", "")
    for value in custom.split(os.pathsep):
        if value:
            dirs.append(("MT_SH_SCRIPTS", Path(value).expanduser()))
    dirs.append(("builtin", BUILTIN_DIR))
    return dirs


def find(name):
    if not _valid_name(name):
        return None
    for _source, directory in _script_dirs():
        for cand in _variants(name):
            path = directory / cand
            if path.is_file():
                return path
    return None


def _description(path):
    try:
        for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
            s = line.strip()
            if not s or s.startswith("#!"):
                continue
            if s.startswith("#"):
                return s.lstrip("# ").strip()
            break
    except OSError:
        logger.debug("忽略异常：_description", exc_info=True)
    return ""


def available():
    found = {}
    for source, directory in reversed(_script_dirs()):
        if not directory.is_dir():
            continue
        for path in sorted(directory.iterdir()):
            if path.is_file() and path.suffix in SUFFIXES:
                found[path.name] = (path, _description(path), source)
    return dict(sorted(found.items()))


def _script_names():
    names = []
    for filename in available():
        name = filename
        for suffix in SUFFIXES:
            if name.endswith(suffix):
                name = name[: -len(suffix)]
                break
        if name:
            names.append(name)
    return sorted(set(names))


def _list_scripts():
    scripts = available()
    if not scripts:
        print("No available scripts found")
        return 0
    width = max(len(n) for n in scripts) + 2
    for name, (path, desc, source) in scripts.items():
        origin = source if source == "builtin" else "%s: %s" % (source, path.parent)
        print("  " + name.ljust(width) + desc + "  [" + origin + "]")
    print("")
    return 0


def _natural_key(text):
    """Natural sort key: numeric runs compare by value, other runs case-insensitively.

    Gives 1 < 2 < 10, 001 < 002 < 010, dir-2 < dir-10; ties fall back to the
    raw string so ordering does not depend on the filesystem.
    """
    text = str(text)
    parts = tuple(int(part) if part.isdigit() else part.lower()
                  for part in re.split(r"(\d+)", text))
    return (parts, text.lower())


def _collect_dirs(root, depth):
    """BFS returning all directories at depth levels under root (including symlinks to dirs).

    Deduplicated by inode to avoid loops; depth=1 gives direct children, depth=2 grandchildren.
    Unaccessible or empty directories are skipped without aborting; each level is sorted in
    natural numeric order by path relative to root for stable traversal.
    """
    if depth <= 0:
        return [root]
    visited = set()
    base = os.path.abspath(root)
    current = [base]
    for _ in range(depth):
        nxt = []
        for d in current:
            try:
                entries = os.listdir(d)
            except OSError:
                continue
            for child in entries:
                full = os.path.join(d, child)
                try:
                    st = os.stat(full)  # stat 跟随 symlink，能覆盖 symlink-to-dir
                except OSError:
                    continue
                if stat.S_ISDIR(st.st_mode):
                    key = (st.st_dev, st.st_ino)
                    if key not in visited:
                        visited.add(key)
                        nxt.append(full)
        nxt.sort(key=lambda p: _natural_key(os.path.relpath(p, base)))
        current = nxt
        if not current:
            break
    return current


def _run_at(bash, script_path, rest, cwd, verbose=True):
    if verbose:
        rel = os.path.relpath(cwd, os.getcwd())
        tag = "." if rel == "." else rel
        print(f"--- mt.sh {' '.join(sys.argv[1:])}  @ {tag} ---", flush=True)
    # 子进程 bash 脚本（kb.sh 等）需要能拿到当前正确的 python + ase。
    # 塞 MTA_PYTHON 让脚本的 shebang 解析绕过 PATH 顺序。
    env = os.environ.copy()
    env["MTA_PYTHON"] = sys.executable
    try:
        result = subprocess.run([bash, str(script_path), *rest], cwd=cwd, env=env)
    except KeyboardInterrupt:
        return 130
    return result.returncode


def main(argv=None):
    args = list(sys.argv[1:] if argv is None else argv)
    if args and args[0] in ("-v", "-V", "--version", "version"):
        from mcta import version_string
        print(version_string())
        return 0
    if not args or args[0] in ("-h", "-H", "--help", "help"):
        print(__doc__.strip())
        print()
        return _list_scripts()

    # 首个参数是自然数 → 递归模式
    depth = 0
    first = args[0]
    if _DIGITS.match(first) and int(first) > 0:
        depth = int(first)
        args = args[1:]
        if not args:
            print(f"ERROR: mt.sh {first} requires a script name", file=sys.stderr)
            print("Usage: mt.sh N NAME [args...]", file=sys.stderr)
            return 2

    name, rest = args[0], args[1:]
    path = find(name)
    if path is None:
        print(f"ERROR: script not found: {name!r} (tried " +
              "/".join(_variants(name)) + "）", file=sys.stderr)
        names = _script_names()
        if names:
            print("Available scripts: " + " ".join(names), file=sys.stderr)
        else:
            print("Available scripts: (bundled scripts/ directory is empty)", file=sys.stderr)
        print("Run mt.sh to list script descriptions.", file=sys.stderr)
        return 2

    bash = shutil.which("bash")
    if bash is None:
        print("ERROR: bash not found. Available directly on Linux/WSL; on Windows install Git Bash "
              "and add its bin directory to PATH.", file=sys.stderr)
        return 2

    if depth == 0:
        # 直接调用（无目录级别）：在当前目录原地执行，无需解析相对路径，
        # 也不打印 "--- ... @ . ---" 提示行。
        return _run_at(bash, path, rest, str(Path.cwd()), verbose=False)

    # 递归模式：收集 depth 层目录，逐个跑
    dirs = _collect_dirs(str(Path.cwd()), depth)
    if not dirs:
        print(f"mt.sh {depth} {name}: no subdirectories at depth {depth} under the current directory; exiting.")
        return 0

    # ph / ph3 是交互式流程脚本：进循环前只问一次总开关，避免逐目录重复询问。
    # 确认 → 各目录追加 -Y 静默执行；不确认 → 只在当前目录 -R 打印一次命令。
    stem = Path(path.name).stem
    if stem in ("ph", "ph3"):
        try:
            answer = input("mt.sh %d %s: run %s in %d directories at depth %d? [Y/n] "
                           % (depth, stem, depth, len(dirs), stem)).strip().lower()
        except EOFError:
            answer = ""
        if answer not in ("", "y", "yes"):
            print("mt.sh %d %s: skipped execution; printing commands once (-R)." % (depth, stem),
                  flush=True)
            return _run_at(bash, path, ["-R", *rest], str(Path.cwd()), verbose=False)
        rest = ["-Y", *rest]
        print("mt.sh %d %s: confirmed; running silently in each directory (-Y)." % (depth, stem),
              flush=True)

    print(f"mt.sh {depth} {name} @ depth={depth}, {len(dirs)} directories", flush=True)
    max_rc = 0
    for d in dirs:
        rc = _run_at(bash, path, rest, d)
        if rc > max_rc:
            max_rc = rc
    print(f"mt.sh {depth} {name}: finished {len(dirs)} directories, exit code {max_rc}", flush=True)
    return max_rc

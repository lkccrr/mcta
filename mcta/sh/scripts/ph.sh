#!/bin/bash
# ph: phonopy phonon workflow guide (calls ../_helpers/phonopy_help.py)
#   mt.sh ph [参数...]   参数原样转给 phonopy_help.py
#   如 mt.sh ph -b -d    写 band.conf 与 mesh.conf
#   mt.sh ph w           离线查 phonopy 用法
#   解释器：默认用运行 mt 的 python（从 MTA_PYTHON 或 mt 的 shebang 获取）

HERE=$(dirname "${BASH_SOURCE[0]}")
SCRIPT="$HERE/../_helpers/phonopy_help.py"

# 从 mt 的 shebang 取解释器（MTA_PYTHON 由 mt.sh 注入时优先）
_mt_python() {
  if [ -n "${MTA_PYTHON:-}" ] && command -v "$MTA_PYTHON" >/dev/null 2>&1; then
    printf '%s\n' "$MTA_PYTHON"; return 0
  fi
  local mt_bin line name
  mt_bin=$(command -v mt 2>/dev/null) || mt_bin=""
  if [ -n "$mt_bin" ]; then
    line=$(sed -n '1p' "$mt_bin" 2>/dev/null)
    line=${line#\#\!}
    case "$line" in
      *env\ *) name=${line##*env }; name=${name%% *}; command -v "$name" && return 0 ;;
      *) set -- $line; [ -x "$1" ] && { printf '%s\n' "$1"; return 0; } ;;
    esac
  fi
  command -v python3 || command -v python
}

PY=$(_mt_python) || { echo "ERROR: 没有找到 python；请确认 mt 在 PATH 中" >&2; exit 1; }
exec "$PY" "$SCRIPT" "$@"

"""HTTP 路由与文件服务。

mt.server 从 mcta/server/_cli.py 拆出：BaseHTTPRequestHandler 实现、
静态资源/文件浏览/编辑/上传/下载/结构预览等 API。
页面模板与静态资源在 _page.py 及同级 page.html / app.css / app.js 中，
启动与进程管理仍留在 _cli.py。
"""
import logging

logger = logging.getLogger(__name__)


import base64
import errno
import gzip
import http.client
import io
import json
import mimetypes
import os
import platform
import posixpath
import queue
import shlex
import shutil
import socket
import socketserver
import stat
import subprocess
import sys
import threading
import time
import zipfile
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, quote, unquote, urlparse

from mcta import __version__

from ._page import PAGE
from . import _unixsock

from ._structure import (
    MAX_DENSITY_BYTES, MAX_STRUCT_BYTES,
    MAX_STRUCT_FRAMES, MAX_TRAJ_ATOMS,
    _density_options, _is_structure, _is_vasp_density,
    _read_atoms, _read_frames, _read_vasp_density,
    _insert_atom, _restore_vasp_coord_format, _vasp_coord_info,
    _vasp_flags, _ms_fixed_flags, _write_xsd_restrictions,
    _read_vasp_velocity_block, _strip_velocities_for_write,
    _append_vasp_velocity_block,
    _ase_fixed_flags, _apply_fixed_flags_to_atoms,
    _ase_format_from_suffix, convert_structure,
)
from ._remote import RemoteError, RemoteNotFound, remote_log


# 只读文件保存失败时回给前端的机器可读标记；只有带这个 code 的错误才弹“另存为”。
_READONLY_SAVE_CODE = "READONLY_SAVE_AS"


def _grant_write(path):
    """尝试给已有文件补上属主写权限。已可写返回 True；补权限失败返回 False。

    只加 S_IWUSR，不改 group/other 位；Windows 上 Python 的 chmod 只切换只读属性，
    按位或 S_IWUSR 同样能去掉只读。目录/不存在的文件交给调用方按原逻辑报错。
    """
    try:
        mode = os.stat(path).st_mode
        # 属主已有写位，或系统实际判定可写（例如通过组权限）都不用改动。
        if (mode & stat.S_IWUSR) or os.access(path, os.W_OK):
            return True
        os.chmod(path, mode | stat.S_IWUSR)
        return True
    except OSError:
        return False


def _grant_remote_write(remote, remote_path):
    """通过 SFTP 给远端已有文件补属主写权限；失败返回 False。"""
    try:
        info = remote.stat_remote(remote_path)
        if info.st_mode & stat.S_IWUSR:
            return True
        remote.chmod(remote_path, info.st_mode | stat.S_IWUSR)
        return True
    except Exception:
        return False


def _is_permission_error(exc):
    """本地 OSError / SFTP 异常是否属于权限不足。"""
    if isinstance(exc, PermissionError):
        return True
    if getattr(exc, "errno", None) in (errno.EACCES, errno.EPERM):
        return True
    message = str(exc).lower()
    return "permission denied" in message or "operation not permitted" in message


def _apply_structure_edits(atoms, moves, deletions, additions, elements, cell,
                           scaled=False):
    """把前端记录的结构编辑施加到单个 ASE Atoms（原地修改）。

    elements/moves/deletions 的 index 来自源文件原子序号；新增原子按元素块末尾插入。
    返回降序去重的删除序号，调用方据此同步裁剪固定原子标记（见 _align_fixed_flags）。
    """
    from ase import Atom

    dels = sorted({int(i) for i in deletions
                   if isinstance(i, (int, float)) and int(i) >= 0}, reverse=True)
    # ASE 的 FixAtoms/FixCartesian 会拦截删除；固定信息由调用方按 final_fixed
    # 重新贴回（VASP 走文本 Selective，traj/extxyz 走 ASE 约束），因此编辑前
    # 先清空约束，避免 del atoms[i] 报 "Remove constraint using set_constraint()..."。
    atoms.set_constraint([])
    if cell is not None:
        try:
            matrix = [[float(v) for v in row[:3]] for row in cell[:3]]
            if len(matrix) != 3 or any(len(row) != 3 for row in matrix):
                raise ValueError("晶格矩阵必须是 3×3")
            atoms.set_cell(matrix, scale_atoms=False)
        except (TypeError, ValueError) as exc:
            raise ValueError("cell 参数无效：%s" % exc)

    # 元素替换先按原始序号执行，后续删除/插入导致的位移不影响目标原子。
    for item in elements:
        if not isinstance(item, dict):
            continue
        try:
            i = int(item.get("index", -1))
        except (TypeError, ValueError):
            continue
        symbol = str(item.get("elem") or item.get("symbol") or "").strip()
        if not (0 <= i < len(atoms)) or not symbol:
            continue
        try:
            symbols = atoms.get_chemical_symbols()
            symbols[i] = symbol
            atoms.set_chemical_symbols(symbols)
        except Exception as exc:
            print("[structure] 修改元素 %s 失败：%s" % (symbol, exc),
                  file=sys.stderr, flush=True)

    for mv in moves:
        if not isinstance(mv, dict):
            continue
        try:
            i = int(mv.get("index", -1))
        except (TypeError, ValueError):
            continue
        if not (0 <= i < len(atoms)):
            continue
        try:
            pos = [float(mv.get("x", 0)), float(mv.get("y", 0)), float(mv.get("z", 0))]
        except (TypeError, ValueError):
            continue
        # 前端 MC.atomEdits 保存的是笛卡尔坐标(Å)；显式 coord=frac（或旧版
        # scaled=true）才按晶格换算。分数→笛卡尔须用 cartesian_positions()。
        frac_move = (str(mv.get("coord", "cart")).lower() == "frac") or scaled
        if frac_move and atoms.cell.any():
            atoms.positions[i] = atoms.cell.cartesian_positions(pos)
        else:
            atoms.positions[i] = pos

    for i in dels:
        if i < len(atoms):
            del atoms[i]

    for item in additions:
        if not isinstance(item, dict):
            continue
        symbol = str(item.get("elem") or "").strip()
        if not symbol:
            continue
        try:
            values = [float(item.get("fx", 0)), float(item.get("fy", 0)),
                      float(item.get("fz", 0))]
        except (TypeError, ValueError):
            continue
        coord = str(item.get("coord", "frac")).lower()
        try:
            if coord == "cart":
                pos = values
            elif atoms.cell.any():
                pos = atoms.cell.cartesian_positions(values)
            else:
                pos = values
            last = -1
            for i, atom in enumerate(atoms):
                if str(getattr(atom, "symbol", "")).strip() == symbol:
                    last = i
            _insert_atom(atoms, last + 1 if last >= 0 else len(atoms),
                         Atom(symbol, position=pos))
        except Exception as exc:
            print("[structure] 新增原子 %s 失败：%s" % (symbol, exc),
                  file=sys.stderr, flush=True)
            continue
    return dels


def _align_fixed_flags(fixed, deletions):
    """把前端按“显示顺序”（含被删除原子的空位）给出的固定标记裁剪为最终原子顺序。

    前端 MC.atomFixed 以 sourceFrames 的下标为键；删除原子只做隐藏、不从
    sourceFrames 移除，因此 fixed 数组在被删位置留下 null 空位。后端写回时
    若直接按 offset 贴 T/F，空位之后的所有标记都会错位。这里按同一批删除
    序号裁掉对应项，使 fixed[k] 与写出的第 k 个原子一一对应。
    """
    if not isinstance(fixed, list):
        return fixed
    out = list(fixed)
    for i in sorted({int(x) for x in (deletions or [])
                     if isinstance(x, (int, float)) and int(x) >= 0}, reverse=True):
        if 0 <= i < len(out):
            del out[i]
    return out


# 网页窗口会话：前端每 2 秒带 sid 轮询一次目录，据此统计当前网页连接数。
_WEB_SESSIONS = {}
_WEB_SESSIONS_LOCK = threading.Lock()
_WEB_SESSION_TTL = 8.0

# 列表阶段“能否以文本打开”探测缓存：目录轮询频繁，同一文件不该反复读盘/SFTP。
# key 用路径+大小+修改时间，文件一改即失效；限长避免长期运行无限增长。
_TEXT_LIKE_CACHE = {}
_TEXT_LIKE_LOCK = threading.Lock()
_TEXT_LIKE_MAX = 4096


# 远程目录列表最多为多少个“无已知扩展名”的文件做文本采样。
# 远端共享盘单次 open/read/close 可能耗时 0.1s 以上，逐文件采样会让大目录
# 卡住数秒甚至十几秒；前端对常见文本扩展名已有图标/提示，无需逐个探测。
REMOTE_TEXT_PROBE_LIMIT = 8
KNOWN_TEXT_EXTS = {
    ".txt", ".log", ".out", ".dat", ".csv", ".tsv", ".json", ".xml", ".xsd",
    ".html", ".htm", ".yaml", ".yml", ".toml", ".ini", ".cfg", ".md",
    ".markdown", ".rst", ".py", ".sh", ".bash", ".c", ".h", ".cpp", ".f",
    ".f90", ".js",
}


def _cached_text_like(key, probe):
    with _TEXT_LIKE_LOCK:
        if key in _TEXT_LIKE_CACHE:
            return _TEXT_LIKE_CACHE[key]
    value = probe()
    with _TEXT_LIKE_LOCK:
        if len(_TEXT_LIKE_CACHE) >= _TEXT_LIKE_MAX:
            _TEXT_LIKE_CACHE.clear()
        _TEXT_LIKE_CACHE[key] = value
    return value


def _touch_web_session(sid):
    with _WEB_SESSIONS_LOCK:
        _WEB_SESSIONS[sid] = time.monotonic()


def _web_connection_count():
    now = time.monotonic()
    with _WEB_SESSIONS_LOCK:
        for key in [k for k, ts in _WEB_SESSIONS.items()
                    if now - ts > _WEB_SESSION_TTL]:
            _WEB_SESSIONS.pop(key, None)
        return len(_WEB_SESSIONS)
from ._terminal import (
    _CONF, _HAS_PTY, _TERMINALS, _TERMINALS_LOCK, _clean_sid,
    _terminal_for, _token_cookie, _token_matches,
)

from ._util import (
    LARGE_TEXT_BYTES,
    HEX_PREVIEW_BYTES,
    TEXT_INDEX_STEP,
    MAX_INPUT,
    IMAGE_EXTS,
    PDF_EXTS,
    AUDIO_EXTS,
    MEDIA_EXTS,
    MEDIA_MIMES,
    ASSET_DIR,
    _kind,
    _decode,
    _mtime,
    _remote_missing,
    _parse_range,
    _sample_bytes,
    _hexdump,
    _text_index,
    _text_lines,
    REMOTE_RENDER_MIN_BYTES,
    REMOTE_RENDER_TIMEOUT,
    REMOTE_RENDER_TOTAL_SECONDS,
    RENDER_CACHE_COMPRESS_MIN,
    RENDER_CACHE_COMPRESS_LEVEL,
    _render_semaphore,
    _is_render_structure,
    _render_cache_entry,
    _render_cache_load,
    _render_cache_prune,
    _invalidate_render_cache,
)

class _RenderFileError(Exception):
    """远端返回非 200：单个文件的问题，不关闭共享渲染隧道。"""

    def __init__(self, status):
        self.status = int(status)
        super().__init__("远端返回 HTTP %d" % self.status)

class _RenderTimeoutError(Exception):
    """整体渲染预算耗尽：请求级问题，不关闭共享渲染隧道。"""


# 运行目录下的软链接索引：真实路径 -> 逻辑相对路径。
# 终端 cd 进软链接后 /proc/PID/cwd 是链接目标（真实路径），页面若直接显示
# 就成了绝对路径；反查运行目录里的软链接可还原成 link_out 这样的相对路径。
# 终端 cwd 每 400ms 轮询一次，索引必须带 TTL 缓存，避免反复全量扫描运行目录。
_ALIAS_TTL = 10.0
_ALIAS_SCAN_LIMIT = 20000
_ALIAS_DEPTH = 12
_ALIAS_CACHE = {"key": None, "at": 0.0, "map": {}}


def _alias_index(root, max_depth=_ALIAS_DEPTH, scan_limit=_ALIAS_SCAN_LIMIT):
    """扫描 root 下的软链接，返回 {真实路径: 逻辑相对路径} 映射（带 TTL 缓存）。

    只深入真实目录，不展开软链接目录，避免循环与外部大目录拖慢扫描；
    条目数超限即放弃本轮扫描（宁可不映射，也不拖住请求）。
    max_depth/scan_limit 供只需顶层链接的补充扫描（如用户主目录）收紧范围。
    """
    key = (str(root), max_depth, scan_limit)
    now = time.monotonic()
    if _ALIAS_CACHE["key"] == key and now - _ALIAS_CACHE["at"] < _ALIAS_TTL:
        return _ALIAS_CACHE["map"]
    mapping = {}
    stack = [(root, 0)]
    seen = 0
    while stack:
        cur, depth = stack.pop()
        if depth > max_depth:
            continue
        try:
            entries = list(os.scandir(str(cur)))
        except OSError:
            continue
        for entry in entries:
            seen += 1
            if seen > scan_limit:
                stack = []
                break
            try:
                if entry.is_symlink():
                    link = Path(entry.path)
                    try:
                        real = link.resolve()
                        rel = link.relative_to(root).as_posix()
                    except (OSError, ValueError):
                        continue
                    mapping.setdefault(str(real), rel)
                elif entry.is_dir(follow_symlinks=False):
                    stack.append((Path(entry.path), depth + 1))
            except OSError:
                continue
    _ALIAS_CACHE.update({"key": key, "at": now, "map": mapping})
    return mapping

_HPC_CACHE = {}
_HPC_LOCK = threading.Lock()


def _hpc_scheduler(remote=None):
    """检测本机或 -R 远端主机是否接入 Slurm；结果按主机+用户缓存。

    -R 模式下本地主机可能不是超算，需在远端通过浏览通道的 SSH 执行 squeue 探测；
    -R -c / -R -P 模式由远端 mt.server 自身走本机分支检测。
    """
    user = (remote.spec["user"] if remote is not None
            else (_CONF.get("user") or ""))
    key = ("remote:" + remote.display if remote is not None else "local") + ":" + user
    with _HPC_LOCK:
        if key in _HPC_CACHE:
            return _HPC_CACHE[key]
    sched = ""
    if remote is not None:
        try:
            probe = ("command -v squeue >/dev/null 2>&1 && "
                     "squeue -h -u %s >/dev/null 2>&1 && echo slurm"
                     % shlex.quote(user))
            out = remote.exec_remote(probe, timeout=5)
            sched = "slurm" if "slurm" in out else ""
        except Exception:
            logger.debug("远端 Slurm 探测失败", exc_info=True)
    else:
        exe = shutil.which("squeue")
        if exe:
            try:
                r = subprocess.run([exe, "-h", "-u", user], stdout=subprocess.DEVNULL,
                                   stderr=subprocess.DEVNULL, timeout=3, check=False)
                sched = "slurm" if r.returncode == 0 else ""
            except (OSError, subprocess.SubprocessError):
                sched = ""
    if sched:
        # 只在探测成功时缓存；失败时留空，避免一次偶发超时导致浮窗永久不显示。
        with _HPC_LOCK:
            _HPC_CACHE[key] = sched
    return sched


def _make_handler():

    # 启动时先按容量上限整理一次旧缓存，不必等下一次写入才淘汰。
    _render_cache_prune()

    class Handler(BaseHTTPRequestHandler):
        server_version = "McTaServer/" + __version__
        protocol_version = "HTTP/1.1"

        # ---------------------------------------------------------- 基础 ---
        def _send(self, body, content_type, status=200, headers=None):
            extra = list(headers or [])
            names = {name.lower() for name, _ in extra}
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Referrer-Policy", "no-referrer")
            if "x-frame-options" not in names:
                self.send_header("X-Frame-Options", "DENY")
            for name, value in extra:
                self.send_header(name, value)
            self.end_headers()
            if self.command != "HEAD":
                try:
                    self.wfile.write(body)
                except OSError:
                    logger.debug("忽略异常：_make_handler.Handler._send", exc_info=True)

        def _send_cached_render(self, body_path, content_type, encoding, raw_size=None):
            """流式发送缓存的渲染结果；gzip 在服务端解压，客户端无需感知。

            Content-Length 用解压后的字节数 raw_size；gzip 缓存文件是压缩后的大小，
            不能冒充。raw_size 无效时按损坏处理（返回 False 让调用方重新请求远端）。
            """
            try:
                size = int(raw_size) if raw_size is not None else -1
            except (TypeError, ValueError):
                size = -1
            if size < 0:
                # 非 gzip 可安全回退到磁盘大小；gzip 不能用压缩大小冒充解压大小。
                if encoding == "gzip":
                    return False
                try:
                    size = Path(body_path).stat().st_size
                except OSError:
                    return False
            self.send_response(200)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(size))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Referrer-Policy", "no-referrer")
            self.send_header("X-Frame-Options", "DENY")
            self.send_header("X-Mcta-Render-Cache", "hit")
            self.send_header("Connection", "close")
            self.end_headers()
            self.close_connection = True
            if self.command == "HEAD":
                return True
            try:
                opener = gzip.open if encoding == "gzip" else open
                with opener(str(body_path), "rb") as fh:
                    while True:
                        chunk = fh.read(64 * 1024)
                        if not chunk:
                            break
                        self.wfile.write(chunk)
            except (OSError, EOFError):
                logger.debug("忽略异常：_make_handler.Handler._send_cached_render", exc_info=True)
            return True

        def _json(self, data, status=200, headers=None):
            body = json.dumps(data, ensure_ascii=False).encode("utf-8")
            self._send(body, "application/json; charset=utf-8", status, headers)

        def _send_file(self, target, content_type, inline=False, extra=None):
            """发送本地文件，支持 Range（音视频拖动进度、PDF 分页加载）。"""
            size = target.stat().st_size
            headers = list(extra or [])
            disp = "inline" if inline else "attachment"
            headers.append(("Content-Disposition",
                            "%s; filename*=UTF-8''%s" % (disp, quote(target.name))))
            parsed = _parse_range(size, self.headers.get("Range"))
            if parsed is None:
                self._send(b"", "application/octet-stream", 416, [
                    ("Content-Range", "bytes */%d" % size),
                ])
                return
            start, end, status, content_range = parsed
            if content_range:
                headers.append(("Content-Range", content_range))
            names = {name.lower() for name, _ in headers}
            length = 0 if size == 0 else end - start + 1
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(length))
            self.send_header("Accept-Ranges", "bytes")
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Referrer-Policy", "no-referrer")
            if "x-frame-options" not in names:
                self.send_header("X-Frame-Options", "DENY")
            for name, value in headers:
                self.send_header(name, value)
            self.end_headers()
            if self.command == "HEAD":
                return
            try:
                with target.open("rb") as fh:
                    fh.seek(start)
                    remaining = length
                    while remaining > 0:
                        chunk = fh.read(min(64 * 1024, remaining))
                        if not chunk:
                            break
                        self.wfile.write(chunk)
                        remaining -= len(chunk)
            except OSError:
                logger.debug("忽略异常：_make_handler.Handler._send_file", exc_info=True)

        def _send_remote_media(self, remote, rel, suffix):
            """流式发送远程音视频，只按浏览器请求读取当前播放区间，不落本地缓存。"""
            remote_path = remote.remote_for(rel)
            try:
                info = remote.stat_remote(remote_path)
                if not stat.S_ISREG(info.st_mode):
                    self._error("文件不存在", 404)
                    return
                size = int(info.st_size)
            except RemoteError as exc:
                self._handle_error(exc, 403)
                return
            except PermissionError:
                self._error("没有权限：无法读取远程文件", 403)
                return
            except OSError as exc:
                self._error("无法读取远程文件：%s" % exc, 500)
                return

            content_type = (MEDIA_MIMES.get(suffix)
                            or mimetypes.guess_type(remote_path)[0]
                            or "application/octet-stream")
            parsed = _parse_range(size, self.headers.get("Range"))
            if parsed is None:
                self._send(b"", "application/octet-stream", 416, [
                    ("Content-Range", "bytes */%d" % size),
                ])
                return
            start, end, status, content_range = parsed
            length = 0 if size == 0 else end - start + 1

            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(length))
            self.send_header("Accept-Ranges", "bytes")
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Referrer-Policy", "no-referrer")
            self.send_header("X-Frame-Options", "DENY")
            self.send_header("Content-Disposition",
                             "inline; filename*=UTF-8''%s"
                             % quote(posixpath.basename(remote_path)))
            if content_range:
                self.send_header("Content-Range", content_range)
            self.end_headers()
            if self.command == "HEAD":
                return

            pos, remaining = start, length
            fh = None
            recovered = False
            try:
                fh = remote.open_remote(remote_path, size=size)
                fh.seek(pos)
                while remaining > 0:
                    try:
                        chunk = fh.read(min(64 * 1024, remaining))
                    except Exception as exc:
                        if recovered or not remote.is_conn_error(exc):
                            raise
                        # 传输中断：重连后从当前偏移继续，浏览器无需重新下载。
                        recovered = True
                        try:
                            fh.close()
                        except Exception:
                            logger.debug("忽略异常：_make_handler.Handler._send_remote_media", exc_info=True)
                        remote.reconnect()
                        fh = remote.open_remote(remote_path, size=size)
                        fh.seek(pos)
                        continue
                    if not chunk:
                        break
                    self.wfile.write(chunk)
                    pos += len(chunk)
                    remaining -= len(chunk)
            except (OSError, RemoteError):
                # 客户端取消拖动/关闭播放器时直接结束，不污染响应。
                logger.debug("忽略异常：_make_handler.Handler._send_remote_media", exc_info=True)
            finally:
                if fh is not None:
                    try:
                        fh.close()
                    except Exception:
                        logger.debug("忽略异常：_make_handler.Handler._send_remote_media", exc_info=True)

        def _error(self, message, status=400, code=None):
            payload = {"error": message}
            if code:
                payload["code"] = code
            self._json(payload, status)

        def _readonly_error(self, detail=None):
            """只读且补写权限失败：返回带 code 的 403，由前端决定是否弹另存为。"""
            message = "文件只读且无法添加写权限"
            if detail:
                message += "：" + str(detail)
            self._error(message, 403, code=_READONLY_SAVE_CODE)

        def _handle_error(self, exc, status=400):
            """统一错误出口：路径不存在的异常一律回 404，其余保留原状态码。"""
            if isinstance(exc, PermissionError):
                self._error("没有权限访问该路径", 403)
                return
            if getattr(exc, "not_found", False):
                status = 404
            self._error(str(exc), status)

        def _readonly_remote(self):
            if _CONF.get("remote_fs") is None:
                return False
            self._error("远程模式暂不支持此操作；新建目录/文本、上传、删除、文本编辑与 3D 状态存档可用，其余写入请通过 SSH 终端", 405)
            return True

        def _body(self):
            try:
                length = int(self.headers.get("Content-Length") or 0)
                if length < 0 or length > 8 * 1024 * 1024:
                    raise ValueError("请求体过大")
                return json.loads(self.rfile.read(length) or b"{}")
            except (ValueError, json.JSONDecodeError):
                raise ValueError("请求体不是合法 JSON")

        def _cookie_token(self):
            # 同名 cookie 按主机隔离、不区分端口；每个服务只认自己带 token
            # 短哈希的专属 cookie，避免 127.0.0.1 上多服务互相覆盖。
            raw = self.headers.get("Cookie", "")
            own = _token_cookie(_CONF.get("token") or "")
            for part in raw.split(";"):
                name, _, value = part.strip().partition("=")
                if name == own and value:
                    return value
            return ""

        def _authorized(self, query=None):
            given = ((query or {}).get("t") or [""])[0] or self._cookie_token()
            return _token_matches(given)

        def _forbidden(self):
            self._send(
                "未授权：请使用 mt.server 启动时打印的带 token 的链接访问。".encode("utf-8"),
                "text/plain; charset=utf-8", 403)

        def _root_dir(self):
            """页面起始目录：本地模式为运行目录，远程模式为服务器上的起始目录。

            远程文件本体仍缓存在本地临时目录，但页面路径、面包屑和终端 cd
            都必须使用远程绝对路径；不能把本地缓存路径暴露给前端。
            """
            remote = _CONF.get("remote_fs")
            if remote is not None:
                return Path(remote.root)
            # 保留启动目录的软链接形态（如 ~/cal/HaoXiaodong），不 resolve 成
            # /mnt/d/...；页面顶端、横幅、终端 $PWD 显示同一套逻辑路径。
            return Path(_CONF["start"])

        def _resolve(self, rel):
            """把前端路径解析为绝对路径；跟随软链接。

            不再限制在运行目录/终端目录之内：软链接与 .. 一律按真实路径处理，
            能否访问完全取决于运行 mt.server 的用户的系统权限 —— 读目录、读文件、
            写文件都由操作系统判定，权限不足时接口返回 403。

            路径只按字符串规范化 . 与 ..，保留软链接的逻辑形态：目录列表给出的
            条目就是逻辑路径，前端再次传回时可原样使用，软链接目录（如 cal ->
            /mnt/d/Calculations）因此能逐级进入。
            """
            remote = _CONF.get("remote_fs")
            if remote is not None:
                try:
                    return remote.ensure(rel)
                except RemoteNotFound as exc:
                    err = ValueError(str(exc))
                    err.not_found = True
                    raise err
                except RemoteError as exc:
                    raise ValueError(str(exc))
            raw = (rel or "").replace("\\", "/")
            root = self._root_dir()
            # 只用字符串规范化 . 与 ..，不展开软链接：保留逻辑路径后，目录列表
            # 给出的软链接条目能被原样使用并逐级进入，而 OS 在
            # is_dir()/scandir()/open() 时才跟随软链接读取真实内容。
            if raw.startswith("/"):
                stripped = raw.lstrip("/")
                # 兼容旧前端：运行目录下的文件被传成 /文件名，按相对路径解释；
                # 其余绝对路径按系统绝对路径处理（软链接目标、终端 cwd 等）。
                if "/" not in stripped and (root / stripped).exists():
                    return Path(os.path.normpath(str(root / stripped)))
                logical = Path(os.path.normpath(raw))
                # 落在运行目录之外的绝对路径（如终端 cd 进软链接目标）：反查运行
                # 目录下的软链接，还原成 link_out 这样的相对路径，页面顶端显示
                # 相对路径而不是软链接目标；查不到才按真实路径显示。
                alias = self._logical_alias(logical)
                # 空字符串别名表示 target 就是（经软链接进入的）运行目录本身。
                return Path(os.path.normpath(str(root / alias))) if alias is not None else logical
            return Path(os.path.normpath(str(root / raw))) if raw else root

        def _rel(self, path):
            remote = _CONF.get("remote_fs")
            if remote is not None:
                return remote.rel(remote.remote_for_local(path))
            try:
                rel = path.relative_to(self._root_dir()).as_posix()
            except ValueError:
                return path.as_posix()
            return "" if rel == "." else rel

        def _logical_alias(self, target):
            """把真实路径映射回运行目录下的软链接逻辑相对路径。

            两种情况：① 运行目录本身经软链接进入（root 为逻辑路径），终端
            /proc/PID/cwd 给出链接目标真实路径，需按真实 root 反推回逻辑 root；
            ② 运行目录下的软链接指向外部，反查 _alias_index 还原成 link_out 这样的
            相对路径。找不到映射时返回 None，调用方按原样处理（显示真实路径）。
            """
            root = self._root_dir()
            # ① 启动目录自身带软链接：target 是它的真实路径形态。
            try:
                real_root = root.resolve()
            except OSError:
                real_root = root
            if real_root != root:
                try:
                    rel = target.relative_to(real_root)
                except ValueError:
                    rel = None
                if rel is not None:
                    return "" if str(rel) == "." else rel.as_posix()
            # target 已在逻辑 root 之下，无需别名。
            try:
                target.relative_to(root)
                return None
            except ValueError:
                logger.debug("忽略异常：_make_handler.Handler._logical_alias", exc_info=True)
            mapping = _alias_index(root)
            # 运行目录之外的软链接（典型如 WSL 的 ~/desktop -> Windows 桌面）
            # 也要能映射回用户输入时看到的逻辑路径。只扫主目录顶层，避免
            # 为路径显示把 ~/.cache 等大目录全部遍历一遍。
            try:
                home = Path.home()
            except (OSError, RuntimeError):
                home = None
            if home is not None and home.is_dir() and str(home) != str(root):
                for real_path, rel in _alias_index(home, max_depth=1, scan_limit=2000).items():
                    mapping.setdefault(real_path, str(home / rel))
            real = str(target).rstrip("/") or "/"
            rel = mapping.get(real)
            if rel:
                return rel
            best = None
            for r, l in mapping.items():
                if r == "/":
                    continue
                if real == r or real.startswith(r + "/"):
                    if best is None or len(r) > len(best[0]):
                        best = (r, l)
            if best is None:
                return None
            r, l = best
            rest = real[len(r):].lstrip("/")
            return l + "/" + rest if rest else l

        def log_message(self, fmt, *args):
            # 正常执行日志（HTTP 访问等）一律不输出；-o 文件只保留启动/错误信息。
            return

        # ------------------------------------------------------------ GET ---
        def do_GET(self):
            # 顶层兜底：本地文件系统的权限异常必须在接口层返回状态码，
            # 不能让它冒到 socket 层 —— 那样客户端只会看到连接被断开。
            try:
                self._do_GET()
            except PermissionError:
                self._error("没有权限访问该路径", 403)
            except OSError as exc:
                self._error("文件系统错误：%s" % exc, 500)

        def _do_GET(self):
            parsed = urlparse(self.path)
            route = parsed.path.rstrip("/") or "/"
            query = parse_qs(parsed.query)
            self._sid = _clean_sid(query.get("sid"))
            if not self._authorized(query):
                self._forbidden()
                return
            if "sid" in query:
                _touch_web_session(self._sid)

            if route in ("/", "/index.html"):
                headers = []
                if _CONF.get("token"):
                    headers.append(("Set-Cookie",
                                    "%s=%s; Path=/; HttpOnly; SameSite=Strict"
                                    % (_token_cookie(_CONF["token"]), _CONF["token"])))
                self._send(PAGE.encode("utf-8"), "text/html; charset=utf-8",
                           headers=headers)
                return
            if route == "/favicon.ico":
                self._send(b"", "image/x-icon", 204)
                return
            if route.startswith("/assets/"):
                self._asset(route[len("/assets/"):])
                return
            if route == "/api/info":
                self._info()
                return
            if route == "/api/jobs":
                self._jobs()
                return
            if route == "/api/list":
                self._list((query.get("path") or [""])[0])
                return
            if route == "/api/file":
                self._file((query.get("path") or [""])[0])
                return
            if route == "/api/structure":
                frames = (query.get("frames") or [""])[0] in ("1", "true", "yes")
                rel = (query.get("path") or [""])[0]
                # limit=N：轨迹只返回前 N 帧（首屏优先），partial 标记告知前端后台补全。
                try:
                    limit = max(0, min(MAX_STRUCT_FRAMES,
                                       int((query.get("limit") or ["0"])[0])))
                except (TypeError, ValueError):
                    limit = 0
                if not self._structure_remote(rel, frames, limit):
                    self._structure(rel, frames, limit)
                return
            if route == "/raw":
                self._raw((query.get("path") or [""])[0])
                return
            if route == "/api/text":
                try:
                    start = int((query.get("start") or ["0"])[0])
                    count = int((query.get("count") or [str(TEXT_INDEX_STEP)])[0])
                except (TypeError, ValueError):
                    start, count = 0, TEXT_INDEX_STEP
                self._text((query.get("path") or [""])[0], start, count)
                return
            if route == "/api/term/stream":
                self._term_stream(query)
                return
            if route == "/api/term/cwd":
                self._term_cwd(query)
                return
            self._error("未知路径", 404)

        def _asset(self, name):
            if name not in ("xterm.js", "xterm.css", "3dmol-min.js", "app.js", "app.css", "viewer.js"):
                self._error("资源不存在", 404)
                return
            path = ASSET_DIR / name
            if not path.is_file():
                self._error("资源缺失", 404)
                return
            content_type = "text/javascript; charset=utf-8" if name.endswith(".js") else "text/css; charset=utf-8"
            self._send(path.read_bytes(), content_type)

        def _info(self):
            remote = _CONF.get("remote_fs")
            sched = _hpc_scheduler(remote)
            info = {
                "root": str(self._root_dir()),
                "user": remote.spec["user"] if remote else _CONF["user"],
                "version": __version__,
                "python": platform.python_version(),
                "platform": platform.platform(),
                "terminal": bool(remote) or _HAS_PTY,
                "remote": bool(remote),
                "hpc": bool(sched),
                "scheduler": sched,
                "connections": _web_connection_count(),
            }
            if remote:
                channel = _CONF.get("remote_render")
                info.update({
                    "remoteHost": remote.display,
                    "remoteRoot": remote.root,
                    "cacheRoot": str(remote.cache_root),
                    "auth": remote.auth,
                    "remoteSocket": str(channel.remote_socket) if channel else "",
                })
            self._json(info)

        def _jobs(self):
            """返回当前用户仍在队列中的作业（含工作目录，供浮窗点击跳转）。"""
            remote = _CONF.get("remote_fs")
            sched = _hpc_scheduler(remote)
            if not sched:
                self._json({"ok": False, "scheduler": "", "jobs": []})
                return
            user = remote.spec["user"] if remote is not None else _CONF["user"]
            try:
                if remote is not None:
                    out = remote.exec_remote(
                        "squeue -h -u %s -o '%%i|%%j|%%T|%%M|%%N|%%Z'"
                        % shlex.quote(user), timeout=6)
                else:
                    exe = shutil.which("squeue")
                    out = subprocess.check_output(
                        [exe, "-h", "-u", user, "-o", "%i|%j|%T|%M|%N|%Z"],
                        text=True, stderr=subprocess.DEVNULL, timeout=5)
            except Exception as exc:  # noqa: BLE001 - 远端 SSH 异常类型由 paramiko 决定
                logger.debug("获取 Slurm 作业失败", exc_info=True)
                self._json({"ok": False, "scheduler": sched,
                            "error": str(exc), "jobs": []})
                return
            jobs = []
            for line in out.splitlines():
                parts = line.split("|", 5)
                if len(parts) < 6:
                    continue
                jid, name, state, runtime, node, wdir = (x.strip() for x in parts)
                if not jid:
                    continue
                jobs.append({"id": jid, "name": name, "state": state,
                             "time": runtime, "node": node, "workdir": wdir})
            self._json({"ok": True, "scheduler": sched, "user": user, "jobs": jobs})

        def _list(self, rel):
            remote = _CONF.get("remote_fs")
            if remote is not None:
                try:
                    listed = remote.list_entries(rel)
                except RemoteError as exc:
                    self._handle_error(exc, 403)
                    return
                except PermissionError:
                    self._error("没有权限：无法读取远程目录", 403)
                    return
                except OSError as exc:
                    self._error("无法读取远程目录：%s" % exc, 500)
                    return
                rows = []
                probe_left = REMOTE_TEXT_PROBE_LIMIT
                for item in listed:
                    child = Path(item["name"])
                    kind = "dir" if item["dir"] else _kind(child)
                    # 普通文件在浏览阶段判断能否文本打开，供列表 hover 显示“文本”。
                    text_like = False
                    if (kind == "file"
                            and child.suffix.lower() not in KNOWN_TEXT_EXTS
                            and probe_left > 0):
                        probe_left -= 1
                        ckey = ("remote", item["path"], item["size"], item.get("ts"))
                        def _probe_r():
                            try:
                                return _decode(remote.sample_bytes(item["path"], item["size"] or 0)) is not None
                            except Exception:  # noqa: BLE001 - 探测失败按非文本处理
                                return False
                        text_like = _cached_text_like(ckey, _probe_r)
                    rows.append((not item["dir"], item["name"].lower(), {
                        "name": item["name"],
                        "path": item["path"],
                        "dir": item["dir"],
                        "kind": kind,
                        "textLike": text_like,
                        "symlink": bool(item.get("symlink")),
                        "mediaType": ("audio" if child.suffix.lower() in AUDIO_EXTS else "video")
                            if kind == "media" else None,
                        "size": item["size"],
                        "mtime": item["mtime"],
                        "ts": item["ts"],
                    }))
                rows.sort(key=lambda row: (row[0], row[1]))
                self._json({
                    "root": str(self._root_dir()),
                    "path": remote.current_remote(rel),
                    "parent": remote.parent_remote(rel),
                    "entries": [row[2] for row in rows],
                })
                return
            try:
                target = self._resolve(rel)
            except ValueError as exc:
                self._handle_error(exc, 403)
                return
            if not target.is_dir():
                self._error("不是目录", 404)
                return

            rows = []
            try:
                with os.scandir(str(target)) as scan:
                    for item in scan:
                        try:
                            stat = item.stat()
                            is_dir = item.is_dir()
                        except OSError:
                            continue
                        child = Path(item.path)
                        kind = "dir" if is_dir else _kind(child)
                        # 普通文件在浏览阶段判断能否文本打开，供列表 hover 显示“文本”。
                        # 与 /api/file 用同一套 _decode 判定，避免列表与打开结果不一致。
                        text_like = False
                        if kind == "file":
                            ckey = ("local", item.path, stat.st_size, stat.st_mtime)
                            def _probe_l():
                                try:
                                    with open(item.path, "rb") as fh:
                                        sample = fh.read(min(stat.st_size, 64 * 1024))
                                    return _decode(sample) is not None
                                except OSError:
                                    return False
                            text_like = _cached_text_like(ckey, _probe_l)
                        rows.append((not is_dir, item.name.lower(), {
                            "name": item.name,
                            "path": self._rel(child),
                            "dir": is_dir,
                            "kind": kind,
                            "textLike": text_like,
                            "symlink": item.is_symlink(),
                            "mediaType": ("audio" if child.suffix.lower() in AUDIO_EXTS else "video")
                                if kind == "media" else None,
                            "size": None if is_dir else stat.st_size,
                            "mtime": time.strftime("%Y-%m-%d %H:%M", time.localtime(stat.st_mtime)),
                            "ts": stat.st_mtime,
                        }))
            except PermissionError:
                self._error("没有权限：无法读取目录", 403)
                return
            except OSError as exc:
                self._error("无法读取目录：%s" % exc, 500)
                return
            rows.sort(key=lambda row: (row[0], row[1]))
            entries = [row[2] for row in rows]

            parent = "" if target == self._root_dir() else self._rel(target.parent)
            self._json({
                "root": str(self._root_dir()),
                "path": self._rel(target),
                "parent": parent,
                "entries": entries,
            })

        def _file(self, rel):
            remote = _CONF.get("remote_fs")
            suffix = Path(str(rel).replace("\\", "/")).suffix.lower()
            info = None
            # 远程音视频：只读取远端 stat，绝不触发整文件下载。
            if remote is not None and suffix in MEDIA_EXTS:
                remote_path = remote.remote_for(rel)
                try:
                    info = remote.stat_remote(remote_path)
                    if not stat.S_ISREG(info.st_mode):
                        self._error("文件不存在", 404)
                        return
                except RemoteError as exc:
                    self._handle_error(exc, 403)
                    return
                except PermissionError:
                    self._error("没有权限：无法读取远程文件", 403)
                    return
                except OSError as exc:
                    self._error("无法读取远程文件：%s" % exc, 500)
                    return
                self._json({
                    "path": remote.rel(remote_path),
                    "name": posixpath.basename(remote_path),
                    "size": int(info.st_size),
                    "mtime": time.strftime("%Y-%m-%d %H:%M",
                                           time.localtime(getattr(info, "st_mtime", 0) or 0)),
                    "kind": "media",
                    "mediaType": "audio" if suffix in AUDIO_EXTS else "video",
                    "url": "/raw?path=" + quote(remote_path),
                })
                return
            # 远程大文件不先整篇下载：文本按行分段加载（含 OUTCAR 等结构的“打开文本”），
            # 二进制等用户点下载再取；3D 解析仍走 /api/structure 的渲染通道。
            if (remote is not None
                    and suffix not in (IMAGE_EXTS | PDF_EXTS | MEDIA_EXTS)):
                remote_path = remote.remote_for(rel)
                try:
                    info = remote.stat_remote(remote_path)
                    if not stat.S_ISREG(info.st_mode):
                        self._error("文件不存在", 404)
                        return
                    rsize = int(info.st_size)
                    if rsize > LARGE_TEXT_BYTES:
                        ts = int(getattr(info, "st_mtime", 0) or 0)
                        opener = lambda: remote.open_remote(remote_path, size=rsize)
                        sample = b""
                        try:
                            sample = _sample_bytes(opener, rsize)
                        except Exception:  # noqa: BLE001 - 采样失败按二进制处理
                            sample = b""
                        base = {
                            "path": remote.rel(remote_path),
                            "name": posixpath.basename(remote_path),
                            "size": rsize,
                            "mtime": time.strftime("%Y-%m-%d %H:%M", time.localtime(ts)),
                        }
                        if sample and _decode(sample) is not None:
                            index = _text_index(remote_path, opener, rsize, ts)
                            base.update({
                                "kind": "largeText",
                                "totalLines": index.total_lines,
                                "encoding": index.encoding,
                                "url": "/raw?path=" + quote(remote_path),
                            })
                        else:
                            base.update({
                                "kind": "hex",
                                "hex": _hexdump(sample[:HEX_PREVIEW_BYTES]),
                                "hexLimit": HEX_PREVIEW_BYTES,
                                "hexTruncated": rsize > HEX_PREVIEW_BYTES,
                                "url": "/raw?path=" + quote(remote_path),
                            })
                        self._json(base)
                        return
                except RemoteError as exc:
                    self._handle_error(exc, 403)
                    return
                except PermissionError:
                    self._error("没有权限：无法读取远程文件", 403)
                    return
                except OSError as exc:
                    self._error("无法读取远程文件：%s" % exc, 500)
                    return
            if remote is not None and info is not None:
                try:
                    # 上面已经 stat 过一次；复用同一份 info，避免 ensure()
                    # 为了拿本地缓存路径再发一次 SFTP STAT。
                    target = remote.ensure_stat(remote_path, info)
                except RemoteNotFound as exc:
                    err = ValueError(str(exc))
                    err.not_found = True
                    self._handle_error(err, 403)
                    return
                except (RemoteError, OSError) as exc:
                    self._error("无法读取远程文件：%s" % exc, 500)
                    return
            else:
                try:
                    target = self._resolve(rel)
                except ValueError as exc:
                    self._handle_error(exc, 403)
                    return
            if not target.is_file():
                self._error("文件不存在", 404)
                return

            size = target.stat().st_size
            info = {"path": self._rel(target), "name": target.name, "size": size, "mtime": _mtime(target)}
            kind = _kind(target)
            if kind in ("pdf", "media"):
                info.update({
                    "kind": kind,
                    "mediaType": "audio" if target.suffix.lower() in AUDIO_EXTS else "video",
                    "url": "/raw?path=" + quote(self._rel(target)),
                })
                self._json(info)
                return
            if kind == "image":
                info.update({"kind": "image", "url": "/raw?path=" + quote(self._rel(target))})
                self._json(info)
                return
            if size > LARGE_TEXT_BYTES:
                opener = lambda: target.open("rb")
                sample = b""
                try:
                    sample = _sample_bytes(opener, size)
                except OSError:
                    sample = b""
                if sample and _decode(sample) is not None:
                    index = _text_index(str(target), opener, size, int(target.stat().st_mtime))
                    info.update({
                        "kind": "largeText",
                        "totalLines": index.total_lines,
                        "encoding": index.encoding,
                        "url": "/raw?path=" + quote(self._rel(target)),
                    })
                else:
                    info.update({"kind": "hex",
                                 "hex": _hexdump(sample[:HEX_PREVIEW_BYTES]),
                                 "hexLimit": HEX_PREVIEW_BYTES,
                                 "hexTruncated": size > HEX_PREVIEW_BYTES,
                                 "url": "/raw?path=" + quote(self._rel(target))})
                self._json(info)
                return

            data = target.read_bytes()
            text = _decode(data)
            if text is None:
                info.update({"kind": "hex",
                             "hex": _hexdump(data[:HEX_PREVIEW_BYTES]),
                             "hexLimit": HEX_PREVIEW_BYTES,
                             "hexTruncated": size > HEX_PREVIEW_BYTES,
                             "url": "/raw?path=" + quote(self._rel(target))})
            else:
                info.update({"kind": "text", "text": text})
            self._json(info)

        def _text(self, rel, start, count):
            """按行返回大文本窗口；远程文件走 SFTP 流式读取，不下载整篇。"""
            remote = _CONF.get("remote_fs")
            try:
                if remote is not None:
                    remote_path = remote.remote_for(rel)
                    info = remote.stat_remote(remote_path)
                    if not stat.S_ISREG(info.st_mode):
                        self._error("文件不存在", 404)
                        return
                    size = int(info.st_size)
                    ts = int(getattr(info, "st_mtime", 0) or 0)
                    opener = lambda: remote.open_remote(remote_path, size=size)
                    key = remote_path
                    path_value = remote.rel(remote_path)
                    name_value = posixpath.basename(remote_path)
                    mtime_value = time.strftime("%Y-%m-%d %H:%M", time.localtime(ts))
                else:
                    target = self._resolve(rel)
                    if not target.is_file():
                        self._error("文件不存在", 404)
                        return
                    st = target.stat()
                    size, ts = st.st_size, int(st.st_mtime)
                    opener = lambda: target.open("rb")
                    key = str(target)
                    path_value = self._rel(target)
                    name_value = target.name
                    mtime_value = _mtime(target)
                index = _text_index(key, opener, size, ts)
                start, lines = _text_lines(index, opener, start, count)
                self._json({
                    "path": path_value,
                    "name": name_value,
                    "size": size,
                    "mtime": mtime_value,
                    "encoding": index.encoding,
                    "totalLines": index.total_lines,
                    "start": start,
                    "lines": lines,
                })
            except (RemoteNotFound, ValueError) as exc:
                err = ValueError(str(exc))
                err.not_found = isinstance(exc, RemoteNotFound) or getattr(exc, "not_found", False)
                self._handle_error(err, 404 if err.not_found else 403)
            except RemoteError as exc:
                self._handle_error(exc, 403)
            except PermissionError:
                self._error("没有权限：无法读取文件", 403)
            except OSError as exc:
                self._error("无法读取文件：%s" % exc, 500)

        def _structure_remote(self, rel, frames=False, limit=0):
            """尝试走远端渲染通道；返回 True 表示响应已发出，False 表示回退本地。"""
            remote = _CONF.get("remote_fs")
            if remote is None:
                return False
            remote_path = remote.remote_for(rel)
            try:
                info = remote.stat_remote(remote_path)
                size = int(getattr(info, "st_size", 0) or 0)
                mtime = int(getattr(info, "st_mtime", 0) or 0)
            except Exception as exc:  # noqa: BLE001 - stat 失败直接回退
                remote_log("remote_render", host=remote.display, file=remote_path,
                           result="fallback", reason="stat-failed", detail=str(exc)[:120])
                return False
            if size == 0:
                self._error("结构文件为空（0 字节），请等待计算完成或检查文件内容", 400)
                return True
            if not stat.S_ISREG(getattr(info, "st_mode", 0)) or size < REMOTE_RENDER_MIN_BYTES:
                return False
            if not _is_render_structure(remote_path):
                return False
            density = _is_vasp_density(Path(remote_path))
            size_limit = MAX_DENSITY_BYTES if density else MAX_STRUCT_BYTES
            if size > size_limit:
                label = "密度" if density else "结构"
                self._error("%s文件过大（上限 %d MB）" % (
                    label, size_limit // 1024 // 1024), 413)
                return True
            # 仅当文件确实需要远端渲染时才建立/复用独立 SSH 隧道：
            # 小文件走本地 SFTP 缓存 + ASE 解析更快，避免每次打开都多等一次隧道启动。
            channel = _CONF.get("remote_render")
            if not remote.render_channel_ready(channel) and not remote.render_probe_disabled():
                # 仅首次检查成功的会话允许在隧道断开后重建；
                # 首次检查失败则本次会话不再尝试建立渲染连接。
                channel = remote.start_render_channel()
                _CONF["remote_render"] = channel
            if channel is None or not getattr(channel, "ready", False):
                reason = getattr(remote, "_render_error", "") or "channel-unavailable"
                remote_log("remote_render", host=remote.display,
                           result="fallback", reason="channel-unavailable", detail=reason)
                if "负缓存" not in reason:
                    print("[remote] 远端渲染通道不可用（%s），回退到本地解析" % reason,
                          file=sys.stderr, flush=True)
                return False

            host = remote.spec["display"]
            cached = _render_cache_load(
                remote_path, mtime, size, frames, limit, host)
            if cached is not None:
                body_path, content_type, encoding, raw_size = cached
                if self._send_cached_render(
                        body_path, content_type, encoding, raw_size):
                    remote_log("remote_render", host=remote.display, file=remote_path,
                               size=size, result="cache-hit", bytes=raw_size,
                               encoding=encoding or "identity")
                    return True
                # Content-Length 无法可靠确定（如 meta 损坏）：删除坏条目，
                # 继续走远端重新生成，避免把压缩大小误当解压大小发给浏览器。
                _invalidate_render_cache(remote_path, host)
                remote_log("remote_render", host=remote.display, file=remote_path,
                           result="cache-corrupt", reason="bad-raw-size")

            sem = _render_semaphore(remote.spec["display"])
            if not sem.acquire(timeout=2):
                retry = max(1, min(10, int(REMOTE_RENDER_TOTAL_SECONDS) // 10))
                remote_log("remote_render", host=remote.display, file=remote_path,
                           result="busy-429", retry_after=retry)
                self._json({"error": "远端渲染队列已满，请稍后重试",
                            "retry_after": retry}, 429,
                           headers=[("Retry-After", str(retry))])
                return True
            started = time.monotonic()
            conn = None
            headers_sent = False
            tmp = None
            stage = "connect"
            try:
                # 渲染通道已改为带 token 鉴权；请求必须带上远端生成的 token。
                target = ("/api/structure?t=" + quote(getattr(channel, "token", ""), safe="")
                          + "&path=" + quote(remote_path, safe="/"))
                if frames:
                    target += "&frames=1"
                    if limit:
                        target += "&limit=%d" % limit
                conn = http.client.HTTPConnection("127.0.0.1", channel.port,
                                                  timeout=REMOTE_RENDER_TIMEOUT)
                conn.request("GET", target, headers={"Connection": "close"})
                resp = conn.getresponse()
                if resp.status != 200:
                    raise _RenderFileError(resp.status)
                stage = "stream"
                content_type = (resp.getheader("Content-Type")
                                or "application/json; charset=utf-8")
                length = resp.getheader("Content-Length")
                self.send_response(200)
                self.send_header("Content-Type", content_type)
                if length:
                    self.send_header("Content-Length", length)
                self.send_header("Cache-Control", "no-store")
                self.send_header("X-Content-Type-Options", "nosniff")
                self.send_header("Referrer-Policy", "no-referrer")
                self.send_header("X-Frame-Options", "DENY")
                self.send_header("Connection", "close")
                self.end_headers()
                headers_sent = True
                self.close_connection = True

                _base, body_path, meta_path = _render_cache_entry(
                    remote_path, mtime, size, frames, limit, host)
                body_path.parent.mkdir(parents=True, exist_ok=True)
                tmp = body_path.with_name(body_path.name + ".part")
                try:
                    expected = int(length) if length else 0
                except (TypeError, ValueError):
                    expected = 0
                use_gzip = expected >= RENDER_CACHE_COMPRESS_MIN if expected else True
                fh = (gzip.open(str(tmp), "wb", compresslevel=RENDER_CACHE_COMPRESS_LEVEL)
                      if use_gzip else tmp.open("wb"))
                written = 0
                with fh:
                    while True:
                        if time.monotonic() - started > REMOTE_RENDER_TOTAL_SECONDS:
                            raise _RenderTimeoutError(
                                "渲染总时长超过 %d 秒" % REMOTE_RENDER_TOTAL_SECONDS)
                        chunk = resp.read(64 * 1024)  # 流式转发，不整包读入内存
                        if not chunk:
                            break
                        fh.write(chunk)
                        written += len(chunk)
                        try:
                            self.wfile.write(chunk)
                        except OSError:
                            logger.debug("忽略异常：_make_handler.Handler._structure_remote", exc_info=True)  # 浏览器断开：缓存仍保留，避免重复请求远端
                os.replace(str(tmp), str(body_path))
                tmp = None
                meta_path.write_text(
                    json.dumps({
                        "content_type": content_type,
                        "encoding": "gzip" if use_gzip else "",
                        "raw_size": written or expected,
                    }), encoding="utf-8")
                _render_cache_prune()
                remote_log("remote_render", host=remote.display, file=remote_path,
                           size=size, result="ok", bytes=written,
                           elapsed_ms=int((time.monotonic() - started) * 1000))
                return True
            except Exception as exc:  # noqa: BLE001 - 按错误来源分级处理
                detail = "%s: %s" % (type(exc).__name__, str(exc)[:120])
                if not headers_sent:
                    if isinstance(exc, (_RenderFileError, _RenderTimeoutError)):
                        # 单文件解析失败/整体超时只影响本次请求，不关闭共享隧道。
                        remote.mark_render_request_failure(detail)
                    else:
                        # 连接/隧道级错误才关闭隧道并进入短负缓存。
                        remote.mark_render_failure(detail)
                if headers_sent:
                    if isinstance(exc, (_RenderFileError, _RenderTimeoutError)):
                        remote.mark_render_request_failure(detail)
                    else:
                        # 隧道级断连即使响应头已发出也要关掉，下次请求重建。
                        remote.mark_render_failure(detail)
                    remote_log("remote_render", host=remote.display, file=remote_path,
                               result="stream-error", stage=stage, detail=str(exc)[:120])
                    return True  # 响应头已发出，只能结束本次响应
                remote_log("remote_render", host=remote.display, file=remote_path,
                           size=size, result="fallback", stage=stage,
                           reason=type(exc).__name__, detail=str(exc)[:120],
                           elapsed_ms=int((time.monotonic() - started) * 1000))
                print("[remote] 远端渲染失败，回退到本地解析", file=sys.stderr, flush=True)
                return False
            finally:
                if tmp is not None:
                    try:
                        tmp.unlink()
                    except OSError:
                        logger.debug("忽略异常：_make_handler.Handler._structure_remote", exc_info=True)
                if conn is not None:
                    try:
                        conn.close()
                    except Exception:
                        logger.debug("忽略异常：_make_handler.Handler._structure_remote", exc_info=True)
                sem.release()

        def _structure(self, rel, frames=False, limit=0):
            # -R 模式的本地回退会经 ensure() 把整个远端文件下载到缓存；
            # 先用远端 stat 的大小挡掉超限文件，避免大文件下载完才报 413。
            remote = _CONF.get("remote_fs")
            if remote is not None:
                remote_path = remote.remote_for(rel)
                try:
                    rinfo = remote.stat_remote(remote_path)
                except Exception:  # noqa: BLE001 - stat 失败继续走原有路径
                    rinfo = None
                if rinfo is not None and stat.S_ISREG(getattr(rinfo, "st_mode", 0)):
                    rsize = int(getattr(rinfo, "st_size", 0) or 0)
                    if rsize == 0:
                        self._error("结构文件为空（0 字节），请等待计算完成或检查文件内容", 400)
                        return
                    density = _is_vasp_density(Path(remote_path))
                    limit = MAX_DENSITY_BYTES if density else MAX_STRUCT_BYTES
                    if rsize > limit:
                        label = "密度" if density else "结构"
                        self._error("%s文件过大（上限 %d MB）" % (
                            label, limit // 1024 // 1024), 413)
                        return
            try:
                target = self._resolve(rel)
            except ValueError as exc:
                self._handle_error(exc, 403)
                return
            if not target.is_file():
                self._error("文件不存在", 404)
                return
            if not _is_structure(target):
                self._error("不是可识别的结构文件", 400)
                return
            try:
                size = target.stat().st_size
            except PermissionError:
                self._error("没有权限：无法读取文件", 403)
                return
            except OSError as exc:
                self._error("无法读取文件：%s" % exc, 500)
                return
            if size == 0:
                self._error("结构文件为空（0 字节），请等待计算完成或检查文件内容", 400)
                return
            density = _is_vasp_density(target)
            size_limit = MAX_DENSITY_BYTES if density else MAX_STRUCT_BYTES
            if size > size_limit:
                label = "密度" if density else "结构"
                self._error("%s文件过大（上限 %d MB）" % (label, size_limit // 1024 // 1024), 413)
                return
            try:
                from ase.io import write as ase_write
                import io
                if density:
                    from ase.io.cube import write_cube
                    from tempfile import TemporaryFile
                    density_atoms, density_groups = _read_vasp_density(target)
                    seq, truncated = [density_atoms], False
                elif frames:
                    seq = _read_frames(target, MAX_STRUCT_FRAMES + 1)
                    if not seq:
                        raise ValueError("轨迹中没有可用帧")
                    truncated = len(seq) > MAX_STRUCT_FRAMES
                    seq = seq[:MAX_STRUCT_FRAMES]
                    # 按总原子数再收一次，避免超大体系占用过多内存
                    total, keep = 0, 0
                    for item in seq:
                        if total + len(item) > MAX_TRAJ_ATOMS:
                            truncated = True
                            break
                        total += len(item)
                        keep += 1
                    seq = seq[:keep] or seq[:1]
                else:
                    seq, truncated = [_read_atoms(target)], False
                first = seq[0]
                buf = io.BytesIO()
                ase_write(buf, first, format="cif")
                cif = buf.getvalue().decode("utf-8", "replace")
                payload = {
                    "path": self._rel(target),
                    "name": target.name,
                    "formula": first.get_chemical_formula(),
                    "natoms": len(first),
                    "size": size,
                    "mtime": _mtime(target),
                    "cif": cif,
                    "nframes": len(seq),
                    "truncated": bool(truncated),
                }
                if bool(first.pbc.any()):
                    payload["cell"] = first.cell[:].tolist()
                # 前端首屏也用 frames=1&limit=1 请求，因此不能在 frames 时跳过 fixed；
                # 否则初次打开的 POSCAR/XSD 永远拿不到锁标记所需的数据。
                if not density:
                    # 固定原子随结构一起送到 3D 端显示为锁图标：
                    # - POSCAR 的 Selective dynamics / XSD-XTD 的约束；
                    # - traj/extxyz 等 ASE 格式从 Atoms.constraints 读取。
                    # 这样固定信息以结构文件为唯一来源，*_mcta.json 不再重复保存，
                    # 避免增删原子后两份数据下标错位。
                    suffix = target.suffix.lower()
                    if suffix in (".xsd", ".xtd"):
                        fixed = _ms_fixed_flags(str(target), len(first))
                    elif suffix in (".traj", ".xyz", ".extxyz"):
                        fixed = _ase_fixed_flags(first)
                    else:
                        fixed = _vasp_flags(str(target), len(first))
                    if fixed and any(f and any(f.values()) for f in fixed):
                        payload["fixed"] = fixed
                if density:
                    group_list = []
                    for idx, (glabel, gdata) in enumerate(density_groups):
                        with TemporaryFile(mode="w+", encoding="utf-8") as cube_buf:
                            write_cube(cube_buf, first, data=gdata, comment="%s-%s" % (target.name, glabel))
                            cube_buf.seek(0)
                            cube_text = cube_buf.read()
                        group_list.append({
                            "label": glabel,
                            "cube": cube_text,
                            "options": _density_options(gdata, glabel),
                        })
                    payload["densities"] = group_list
                if frames and len(seq) > 1:
                    xyz_buf = io.StringIO()  # xyz 写入器按文本写，不能用 BytesIO
                    write_seq = seq[:limit] if limit and limit < len(seq) else seq
                    ase_write(xyz_buf, write_seq, format="xyz")
                    payload["xyz"] = xyz_buf.getvalue()
                    if len(write_seq) < len(seq):
                        payload["partial"] = True
            except ImportError:
                self._error("缺少 ase，无法解析结构", 500)
                return
            except Exception as exc:
                detail = str(exc)
                if not detail or type(exc).__name__ in ("AssertionError", "StopIteration"):
                    detail = "文件内容可能不是有效的结构"
                self._error("无法解析结构：%s" % detail, 400)
                return
            self._json(payload)

        def _edit_structure(self):
            """把 3D 浏览中的原子移动/删除/改元素/新增写回结构文件（单帧可编辑，多帧只调整样式）。

            前端记录的移动坐标恒为笛卡尔(Å)，新增坐标为晶格分数坐标；
            写回时先用 ASE 按原坐标模式保存，再把 POSCAR 还原为原文件的
            分数/笛卡尔表示与缩放因子，避免原始坐标格式被改写。
            """
            remote = _CONF.get("remote_fs")
            try:
                payload = self._body()
                rel = str(payload.get("path") or "")
                moves = payload.get("moves") or []
                deletions = payload.get("deletions") or []
                additions = payload.get("additions") or []
                elements = payload.get("elements") or []
                fixed = payload.get("fixed")
                cell = payload.get("cell")
                scaled = bool(payload.get("scaled"))
                if not rel or not isinstance(moves, list) or not isinstance(deletions, list):
                    raise ValueError("缺少 path 或 moves/deletions 参数无效")
                if not isinstance(additions, list):
                    raise ValueError("additions 参数无效")
                if not isinstance(elements, list):
                    raise ValueError("elements 参数无效")
                if fixed is not None and not isinstance(fixed, list):
                    raise ValueError("fixed 参数无效")
                target = self._resolve(rel)
                if not target.is_file():
                    raise ValueError("文件不存在")
                if not _is_structure(target):
                    raise ValueError("不是可识别的结构文件")
                # 只读结构先补写权限：远端文件走 SFTP，本地缓存文件走 chmod。
                # 任一环节补不上就直接返回标记，让前端弹“另存为”，不再继续写。
                if remote is not None:
                    remote_path = remote.remote_for(rel)
                    if not _grant_remote_write(remote, remote_path) or not _grant_write(target):
                        self._readonly_error()
                        return
                elif not _grant_write(target):
                    self._readonly_error()
                    return
                dels = sorted({int(i) for i in deletions
                               if isinstance(i, (int, float)) and int(i) >= 0}, reverse=True)
                # 前端 fixed 仍含被删原子的空位，按最终写出的原子顺序对齐。
                # traj/extxyz 等 ASE 格式靠约束保存固定信息，必须在写盘前应用；
                # 计算提到分支之前，供单帧与多帧共用。
                final_fixed = _align_fixed_flags(fixed, dels)
                from ase.io import write as ase_write
                frames = _read_frames(target, MAX_STRUCT_FRAMES + 1)
                if not frames:
                    raise ValueError("无法解析结构")
                many = len(frames) > 1
                # 保存原 POSCAR 的坐标表示，写回后据此还原（轨迹多帧不支持编辑）。
                vasp_info = _vasp_coord_info(str(target)) if not many else None
                # VASP→VASP 写回时原样保留源文件的 MD 速度块：ASE 会把速度读进
                # Atoms 并在写回时插入额外 'Cartesian' 行、重排数值格式。这里
                # 先读原文、写盘前移除 momenta，最后仅在原子数未变时附加回去
                # （有原子增删时不写速度块，与 z2 / 另存为一致）。
                vel_block = _read_vasp_velocity_block(str(target)) if vasp_info else None
                if many:
                    # 多帧轨迹：原子序号按帧对应，删除对所有帧生效；移动不支持。
                    for fi, atoms in enumerate(frames):
                        # 先清空约束，否则 FixAtoms/FixCartesian 会让 del 失败；
                        # 固定信息随后由 final_fixed 统一写回。
                        atoms = atoms.copy()
                        atoms.set_constraint([])
                        for i in dels:
                            if i < len(atoms):
                                del atoms[i]
                        # ASE 原生格式（traj/extxyz 等）靠约束保存固定信息。
                        if isinstance(final_fixed, list):
                            frames[fi] = _apply_fixed_flags_to_atoms(atoms, final_fixed)
                    # 多帧轨迹：显式指定 format 覆盖 ASE glob 路由
                    _out_fmt = _ase_format_from_suffix(str(target))
                    ase_write(str(target), frames, format=_out_fmt) if _out_fmt else ase_write(str(target), frames)
                else:
                    atoms = frames[0]
                    src_natoms = len(atoms)
                    _apply_structure_edits(
                        atoms, moves, deletions, additions, elements, cell, scaled)
                    if vasp_info is not None:
                        # VASP 源文件：按原坐标模式写出，后续 _restore_vasp_coord_format 还原
                        # 先移除 momenta，避免 ASE 自行写出 'Cartesian' 速度块。
                        atoms = _strip_velocities_for_write(atoms)
                        ase_write(str(target), atoms, format="vasp",
                                  direct=vasp_info["direct"], sort=False)
                    else:
                        # 其他格式（含 stem 含 POSCAR/CONTCAR 但扩展名是 .cif/.xyz 的文件）：
                        # 按扩展名显式指定 format，覆盖 ASE 自动路由。
                        _fmt = _ase_format_from_suffix(str(target))
                        # traj/extxyz 等 ASE 原生格式靠约束保存固定信息，写盘前应用。
                        # XSD/XTD 由后面 _write_xsd_restrictions 统一写回，这里不重复。
                        if isinstance(final_fixed, list) and _fmt in ("traj", "extxyz"):
                            atoms = _apply_fixed_flags_to_atoms(atoms, final_fixed)
                        if _fmt is not None:
                            ase_write(str(target), atoms, format=_fmt)
                        else:
                            ase_write(str(target), atoms)
                # ASE 写 POSCAR 固定用 scale=1；还原原文件的坐标表示。
                if vasp_info is not None:
                    _target_path = Path(str(target))
                    _text = _target_path.read_text(encoding="utf-8", errors="replace")
                    _target_path.write_text(
                        _restore_vasp_coord_format(
                            _text, vasp_info,
                            [str(a.symbol) for a in atoms],
                            (final_fixed if isinstance(final_fixed, list) else None)), encoding="utf-8")
                    if vel_block and len(atoms) == src_natoms:
                        _append_vasp_velocity_block(str(target), vel_block)
                elif (str(target).lower().endswith((".xsd", ".xtd"))
                      and isinstance(final_fixed, list) and any(final_fixed)):
                    # XSD/XTD：ASE 写出的文件没有固定原子约束，需把固定标记写回
                    # CompleteRestriction，否则 Materials Studio 打开看不到固定。
                    try:
                        _write_xsd_restrictions(str(target), final_fixed)
                    except Exception as exc:
                        print("[structure] XSD 固定标记写回失败：%s" % exc,
                              file=sys.stderr, flush=True)
                if remote is not None:
                    data = target.read_bytes()
                    remote_path = remote.remote_for(rel)
                    remote.upload(remote_path, data)
                    _invalidate_render_cache(
                        remote_path, remote.spec["display"])
                    local = remote.local_for_remote(remote_path)
                    local.parent.mkdir(parents=True, exist_ok=True)
                    local.write_bytes(data)
                    path_value = remote.rel(remote_path)
                else:
                    path_value = self._rel(target)
            except ImportError:
                self._error("缺少 ase，无法修改结构", 500)
                return
            except (ValueError, RemoteError) as exc:
                self._handle_error(exc, 400)
                return
            except OSError as exc:
                if _is_permission_error(exc):
                    self._readonly_error(exc)
                else:
                    self._error("修改结构失败：%s" % exc, 500)
                return
            except Exception as exc:
                self._error("修改结构失败：%s" % exc, 500)
                return
            self._json({"ok": True, "path": path_value, "frames": len(frames),
                        "moves": len(moves) if not many else 0, "deletions": len(dels),
                        "additions": len(additions) if not many else 0})

        def _save_as_structure(self):
            """把结构另存为任何格式（.cif/.xyz/.xsd/.xtd/VASP 等）。
            固定原子约束通过 structure 统一处理：
              XSD/XTD 的 CompleteRestriction ↔ VASP 的 Selective dynamics。

            请求：{path, out, fixed?: [...], moves?, deletions?, additions?, elements?, cell?}
            - fixed 是可选的 [{x,y,z}, null, ...] 数组；不传时从源文件自动读取。
            - 可选编辑字段与 /api/structure/edit 一致：另存为会把当前显示/编辑
              状态（删/增原子、移动、改元素、晶胞）先施加到内存 Atoms，再写出，
              而不是重新读未修改的源文件。
            """
            from pathlib import Path

            remote = _CONF.get("remote_fs")
            body = self._body()
            src_rel = str(body.get("path") or "").strip()
            out_rel = str(body.get("out") or "").strip()
            if not src_rel or not out_rel:
                self._error("缺少 path 或 out 参数", 400)
                return
            try:
                src = self._resolve(src_rel)
            except ValueError as exc:
                self._handle_error(exc, 403)
                return
            if not src.is_file():
                self._error("源文件不存在", 404)
                return

            fixed = body.get("fixed")
            if fixed is not None and not isinstance(fixed, list):
                self._error("fixed 参数无效", 400)
                return
            # 可选编辑字段：把当前显示状态写进另存文件。缺省为空，保持旧行为。
            moves = body.get("moves") or []
            deletions = body.get("deletions") or []
            additions = body.get("additions") or []
            elements = body.get("elements") or []
            cell = body.get("cell")
            scaled = bool(body.get("scaled"))
            for name, value in (("moves", moves), ("deletions", deletions),
                                ("additions", additions), ("elements", elements)):
                if not isinstance(value, list):
                    self._error("%s 参数无效" % name, 400)
                    return
            has_edits = bool(moves or deletions or additions or elements) or cell is not None

            # fixed 以显示顺序给出，含被删原子的空位；施加删除后按最终顺序裁剪。
            dels = sorted({int(i) for i in deletions
                           if isinstance(i, (int, float)) and int(i) >= 0}, reverse=True)
            final_fixed = _align_fixed_flags(fixed, dels)

            # 输出路径：相对路径默认保存到**源文件所在目录**，而不是 mt.server 启动目录。
            # 前端可以在文件名里带子目录（如 subdir/POSCAR），handler 会自动创建。
            if Path(out_rel).is_absolute():
                target = Path(out_rel)
            else:
                target = src.parent / out_rel
            target.parent.mkdir(parents=True, exist_ok=True)
            # 另存目标若已存在且只读，同样先补写权限；补不上就按普通错误返回，
            # 避免“另存为失败”再次触发“另存为”弹窗。
            if remote is not None:
                remote_target = remote.remote_for(out_rel)
                if not _grant_remote_write(remote, remote_target) or not _grant_write(target):
                    self._readonly_error()
                    return
            elif target.exists() and not _grant_write(target):
                self._readonly_error()
                return

            # 调 structure 统一处理读取 + 写出 + 约束。
            # 有编辑时先把编辑施加到读入的 Atoms，再交给 convert_structure 以内存
            # Atoms 写出；无编辑时沿用原逻辑（从源文件读盘）。
            try:
                edited_atoms = None
                if has_edits:
                    frames = _read_frames(src, MAX_STRUCT_FRAMES + 1)
                    if not frames:
                        raise ValueError("无法解析源文件")
                    # 另存为兼容旧行为：只写首帧（convert_structure 原本也只读首帧）。
                    edited_atoms = frames[0]
                    _apply_structure_edits(
                        edited_atoms, moves, deletions, additions, elements, cell, scaled)
                ok, msg, natoms, nfixed = convert_structure(
                    str(src), str(target),
                    fixed_flags=(final_fixed if isinstance(final_fixed, list) else None),
                    atoms=edited_atoms,
                )
            except ImportError:
                self._error("缺少 ase，无法写出结构", 500)
                return
            except (ValueError, RemoteError) as exc:
                self._handle_error(exc, 400)
                return
            except Exception as exc:
                self._error("写出结构失败：%s" % exc, 500)
                return

            if not ok:
                self._error(msg, 400)
                return

            # 远程同步
            if remote is not None:
                data = target.read_bytes()
                remote.upload(remote_target, data)

            self._json({"ok": True, "path": str(target),
                        "atoms": natoms, "fixed": nfixed})

        def _raw(self, rel):
            remote = _CONF.get("remote_fs")
            suffix = Path(str(rel).replace("\\", "/")).suffix.lower()
            if remote is not None and suffix in MEDIA_EXTS:
                self._send_remote_media(remote, rel, suffix)
                return
            try:
                target = self._resolve(rel)
            except ValueError as exc:
                self._handle_error(exc, 403)
                return
            if not target.is_file():
                self._error("文件不存在", 404)
                return
            # 预检可读性：_send_file 发出响应头之后才读内容，那时的权限错误
            # 已经来不及改成 403 状态码，客户端只会看到响应中断。
            if not os.access(str(target), os.R_OK):
                self._error("没有权限读取该文件", 403)
                return

            suffix = target.suffix.lower()
            content_type = MEDIA_MIMES.get(suffix) or mimetypes.guess_type(str(target))[0] or "application/octet-stream"
            inline = (content_type.startswith(("image/", "audio/", "video/"))
                      or content_type == "application/pdf")
            extra = None
            if content_type == "application/pdf":
                # 内置 PDF 查看器需要被同源页面嵌入；其它响应仍保持 DENY。
                extra = [("X-Frame-Options", "SAMEORIGIN")]
            self._send_file(target, content_type, inline=inline, extra=extra)

        def _term_cwd(self, query):
            term = _TERMINALS.get(_clean_sid(query.get("sid")))
            remote = _CONF.get("remote_fs")
            cwd = term.cwd() if term else None
            if remote is not None:
                # SSH shell 返回远程绝对路径；页面按远程目录展示。
                self._json({"cwd": cwd, "base": remote.root})
                return
            # 本地终端 cd 进软链接后 /proc/PID/cwd 是链接目标（真实路径）；
            # 映射回运行目录下的软链接逻辑路径，前端拿到的就是相对路径，
            # 页面顶端与目录列表保持同一套相对路径。
            if cwd:
                alias = self._logical_alias(Path(cwd))
                if alias is not None:
                    # 空别名表示终端正好处在运行目录本身：回传逻辑 root，
                    # 让页面顶端显示软链接路径，而不是 /proc 给出的真实路径。
                    cwd = str(self._root_dir()) if alias == "" else alias
            self._json({"cwd": cwd, "base": str(self._root_dir())})

        def _term_stream(self, query):
            try:
                rows = max(4, min(200, int((query.get("rows") or ["30"])[0])))
                cols = max(20, min(500, int((query.get("cols") or ["100"])[0])))
            except ValueError:
                rows, cols = 30, 100
            term = _terminal_for(rows, cols, _clean_sid(query.get("sid")))
            if term is None:
                self._error("当前平台不支持交互式终端", 501)
                return

            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Connection", "close")
            self.end_headers()
            self.close_connection = True

            sub = term.subscribe()
            try:
                while True:
                    try:
                        chunk = sub.get(timeout=15)
                    except queue.Empty:
                        try:
                            self.wfile.write(b": ping\n\n")
                            self.wfile.flush()
                        except OSError:
                            return
                        continue
                    if not chunk:
                        try:
                            self.wfile.write(b"data: \n\n")
                            self.wfile.flush()
                        except OSError:
                            logger.debug("忽略异常：_make_handler.Handler._term_stream", exc_info=True)
                        return
                    payload = base64.b64encode(chunk).decode("ascii")
                    try:
                        self.wfile.write(("data: %s\n\n" % payload).encode("ascii"))
                        self.wfile.flush()
                    except OSError:
                        return
            finally:
                term.unsubscribe(sub)

        # ----------------------------------------------------------- POST ---
        def do_POST(self):
            # 与 do_GET 同理：写入类操作的权限异常统一转成 403。
            try:
                self._do_POST()
            except PermissionError:
                self._error("没有权限写入该路径", 403)
            except OSError as exc:
                self._error("文件系统错误：%s" % exc, 500)

        def _do_POST(self):
            parsed = urlparse(self.path)
            route = parsed.path.rstrip("/") or "/"
            query = parse_qs(parsed.query)
            self._sid = _clean_sid(query.get("sid"))
            if not self._authorized(query):
                self._forbidden()
                return
            if "sid" in query:
                _touch_web_session(self._sid)

            if route == "/api/file":
                self._save()
            elif route == "/api/rename":
                self._rename()
            elif route == "/api/delete":
                self._delete()
            elif route == "/api/new":
                self._new_file()
            elif route == "/api/newdir":
                self._new_dir()
            elif route == "/api/upload":
                self._upload()
            elif route == "/api/download":
                self._download()
            elif route == "/api/structure/edit":
                self._edit_structure()
            elif route == "/api/structure/saveas":
                self._save_as_structure()
            elif route == "/api/term/input":
                self._term_input()
            elif route == "/api/term/resize":
                self._term_resize()
            else:
                self._error("未知路径", 404)

        def _save(self):
            """保存文本/3D 状态；远程模式通过独立 SFTP 直接覆盖远端文件。"""
            remote = _CONF.get("remote_fs")
            try:
                payload = self._body()
                rel = str(payload.get("path") or "")
                text = payload.get("text")
                if not rel or not isinstance(text, str):
                    raise ValueError("缺少 path 或 text")
                if remote is not None:
                    target_remote = remote.remote_for(rel)
                    try:
                        info = remote.stat_remote(target_remote)
                    except (OSError, RemoteNotFound) as exc:
                        if not _remote_missing(exc):
                            raise
                        parent = posixpath.dirname(target_remote) or "/"
                        if not stat.S_ISDIR(remote.stat_remote(parent).st_mode):
                            raise ValueError("上级目录不存在")
                    else:
                        if not stat.S_ISREG(info.st_mode):
                            raise ValueError("目标是目录")
                else:
                    target = self._resolve(rel)
                    if target.is_dir():
                        raise ValueError("目标是目录")
                    if not target.parent.is_dir():
                        raise ValueError("上级目录不存在")
            except (ValueError, RemoteError) as exc:
                self._handle_error(exc, 400)
                return
            except PermissionError:
                self._error("没有权限：无法读取远程文件", 403)
                return
            except OSError as exc:
                self._error("无法读取远程文件：%s" % exc, 500)
                return

            # 只读文件先尝试补写权限；补不上才让前端弹“另存为”。
            if remote is not None:
                if not _grant_remote_write(remote, target_remote):
                    self._readonly_error()
                    return
            elif target.exists() and not _grant_write(target):
                self._readonly_error()
                return

            data = text.encode("utf-8")
            try:
                if remote is not None:
                    remote.upload(target_remote, data)
                    local = remote.local_for_remote(target_remote)
                    local.parent.mkdir(parents=True, exist_ok=True)
                    local.write_bytes(data)
                    info = remote.stat_remote(target_remote)
                    size = int(getattr(info, "st_size", len(data)))
                    ts = int(getattr(info, "st_mtime", 0) or time.time())
                    path_value = remote.rel(target_remote)
                else:
                    target.write_text(text, encoding="utf-8")
                    path_value = self._rel(target)
                    size = target.stat().st_size
                    ts = int(target.stat().st_mtime)
                mtime = time.strftime("%Y-%m-%d %H:%M", time.localtime(ts))
            except (OSError, RemoteError) as exc:
                if _is_permission_error(exc):
                    self._readonly_error(exc)
                else:
                    self._error("保存失败：%s" % exc, 500)
                return
            self._json({"ok": True, "path": path_value,
                        "size": size, "mtime": mtime})

        def _rename(self):
            if self._readonly_remote():
                return
            try:
                payload = self._body()
                rel = str(payload.get("path") or "")
                name = str(payload.get("name") or "").strip()
                if not rel or not name:
                    raise ValueError("缺少 path 或 name")
                if name in (".", "..") or "/" in name or "\\" in name or "\x00" in name:
                    raise ValueError("名称不能包含路径分隔符")
                if any(c in name for c in "<>'\""):
                    raise ValueError("名称不能包含 < > ' \" 等 HTML 特殊字符")
                source = self._resolve(rel)
                if not source.exists():
                    raise ValueError("文件不存在")
                target = source.parent / name
                if target == source:
                    self._json({"ok": True, "path": self._rel(source), "name": source.name})
                    return
                if target.exists():
                    raise ValueError("同名文件已存在")
                source.rename(target)
            except ValueError as exc:
                self._handle_error(exc, 400)
                return
            except PermissionError:
                self._error("没有权限：重命名失败", 403)
                return
            except OSError as exc:
                self._error("重命名失败：%s" % exc, 500)
                return
            self._json({"ok": True, "path": self._rel(target), "name": target.name})

        def _delete(self):
            import shutil
            try:
                payload = self._body()
                rel = str(payload.get("path") or "")
                if not rel:
                    raise ValueError("缺少 path")
                remote = _CONF.get("remote_fs")
                if remote is not None:
                    try:
                        remote.remove(remote.remote_for(rel))
                    except (RemoteNotFound, ValueError) as exc:
                        err = ValueError(str(exc))
                        err.not_found = isinstance(exc, RemoteNotFound) or getattr(exc, "not_found", False)
                        raise err
                    except RemoteError as exc:
                        raise ValueError(str(exc))
                    self._json({"ok": True})
                    return
                target = self._resolve(rel)
                if not target.exists():
                    raise ValueError("路径不存在")
                if target.is_dir():
                    shutil.rmtree(target)
                else:
                    target.unlink()
            except ValueError as exc:
                self._handle_error(exc, 400)
                return
            except PermissionError:
                self._error("没有权限：删除失败", 403)
                return
            except OSError as exc:
                self._error("删除失败：%s" % exc, 500)
                return
            self._json({"ok": True})

        def _new_file(self):
            try:
                payload = self._body()
                rel = str(payload.get("path") or "")
                name = str(payload.get("name") or "").strip()
                text = payload.get("text")
                if not isinstance(text, str):
                    text = ""
                if not name:
                    raise ValueError("缺少文件名")
                if name in (".", "..") or "/" in name or "\\" in name or "\x00" in name:
                    raise ValueError("名称不能包含路径分隔符")
                if any(c in name for c in "<>'\""):
                    raise ValueError("名称不能包含 < > ' \" 等 HTML 特殊字符")
                remote = _CONF.get("remote_fs")
                if remote is not None:
                    folder_remote = remote.remote_for(rel)
                    if not stat.S_ISDIR(remote.stat_remote(folder_remote).st_mode):
                        raise ValueError("目录不存在")
                    target_remote = posixpath.normpath(posixpath.join(folder_remote, name))
                    try:
                        remote.stat_remote(target_remote)
                    except (OSError, RemoteNotFound) as exc:
                        if not _remote_missing(exc):
                            raise
                    else:
                        raise ValueError("同名文件已存在")
                else:
                    folder = self._resolve(rel)
                    if not folder.is_dir():
                        raise ValueError("目录不存在")
                    target = folder / name
                    if target.exists():
                        raise ValueError("同名文件已存在")
            except ValueError as exc:
                self._handle_error(exc, 400)
                return
            try:
                if remote is not None:
                    data = text.encode("utf-8")
                    remote.upload(target_remote, data)
                    local = remote.local_for_remote(target_remote)
                    local.parent.mkdir(parents=True, exist_ok=True)
                    local.write_bytes(data)
                    info = remote.stat_remote(target_remote)
                    size = int(getattr(info, "st_size", len(data)))
                    ts = int(getattr(info, "st_mtime", 0) or time.time())
                    path_value = remote.rel(target_remote)
                    name_value = posixpath.basename(target_remote)
                else:
                    target.write_text(text, encoding="utf-8")
                    path_value = self._rel(target)
                    name_value = target.name
                    size = target.stat().st_size
                    ts = int(target.stat().st_mtime)
                mtime = time.strftime("%Y-%m-%d %H:%M", time.localtime(ts))
            except (OSError, RemoteError) as exc:
                self._error("创建失败：%s" % exc, 500)
                return
            self._json({"ok": True, "path": path_value, "name": name_value,
                        "size": size, "mtime": mtime})

        def _new_dir(self):
            try:
                payload = self._body()
                rel = str(payload.get("path") or "")
                name = str(payload.get("name") or "").strip()
                if not name:
                    raise ValueError("缺少目录名")
                if name in (".", "..") or "/" in name or "\\" in name or "\x00" in name:
                    raise ValueError("名称不能包含路径分隔符")
                if any(c in name for c in "<>'\""):
                    raise ValueError("名称不能包含 < > ' \" 等 HTML 特殊字符")
                remote = _CONF.get("remote_fs")
                if remote is not None:
                    folder_remote = remote.remote_for(rel)
                    if not stat.S_ISDIR(remote.stat_remote(folder_remote).st_mode):
                        raise ValueError("目录不存在")
                    target_remote = posixpath.normpath(posixpath.join(folder_remote, name))
                    try:
                        remote.stat_remote(target_remote)
                    except (OSError, RemoteNotFound) as exc:
                        if not _remote_missing(exc):
                            raise
                    else:
                        raise ValueError("同名项已存在")
                else:
                    folder = self._resolve(rel)
                    if not folder.is_dir():
                        raise ValueError("目录不存在")
                    target = folder / name
                    if target.exists():
                        raise ValueError("同名项已存在")
            except ValueError as exc:
                self._handle_error(exc, 400)
                return
            try:
                if remote is not None:
                    remote.makedirs(target_remote)
                    remote.local_for_remote(target_remote).mkdir(parents=True, exist_ok=True)
                    path_value = remote.rel(target_remote)
                    name_value = posixpath.basename(target_remote)
                else:
                    target.mkdir()
                    path_value = self._rel(target)
                    name_value = target.name
            except (OSError, RemoteError) as exc:
                self._error("创建失败：%s" % exc, 500)
                return
            self._json({"ok": True, "path": path_value, "name": name_value})

        def _upload(self):
            """接收拖入的本地文件/目录：远程走独立 SFTP，本地直接写盘。"""
            try:
                length = int(self.headers.get("Content-Length") or 0)
                if length < 0 or length > 256 * 1024 * 1024:
                    raise ValueError("文件过大（单个文件上限 256 MB）")
                folder_rel = unquote(self.headers.get("X-Upload-Dir") or "")
                if not folder_rel and _CONF.get("remote_fs") is None:
                    # 本地模式沿用旧回退；远程模式下 start 是本地缓存路径，
                    # 不能当作远端路径解析，空值直接表示远端运行根目录。
                    folder_rel = _CONF.get("start") or ""
                rel = unquote(self.headers.get("X-File-Path") or "")
                kind = self.headers.get("X-File-Kind") or "file"
                parts = [p for p in rel.replace("\\", "/").split("/") if p]
                if not parts or any(p in (".", "..") or "\x00" in p or "/" in p or "\\" in p for p in parts):
                    raise ValueError("上传路径不合法")
                folder = self._resolve(folder_rel)
                if not folder.is_dir():
                    raise ValueError("目标目录不存在")
                body = self.rfile.read(length) if length else b""
            except ValueError as exc:
                self._handle_error(exc, 400)
                return
            except PermissionError:
                self._error("没有权限：读取上传内容失败", 403)
                return
            except OSError as exc:
                self._error("读取上传内容失败：%s" % exc, 500)
                return

            remote = _CONF.get("remote_fs")
            try:
                if remote is not None:
                    base_remote = remote.remote_for_local(folder)
                    target_remote = posixpath.normpath(posixpath.join(base_remote, *parts))
                    if kind == "dir":
                        remote.makedirs(target_remote)
                    else:
                        remote.upload(target_remote, body)
                        local = remote.local_for_remote(target_remote)
                        local.parent.mkdir(parents=True, exist_ok=True)
                        local.write_bytes(body)
                    rel_path = remote.rel(target_remote)
                    size = len(body)
                    mtime = time.strftime("%Y-%m-%d %H:%M")
                else:
                    target = folder.joinpath(*parts).resolve()
                    # 不再做目录白名单校验：目标是否可写由操作系统判定，
                    # 权限不足时下面的写入会抛 PermissionError，转成 403 返回。
                    if kind == "dir":
                        target.mkdir(parents=True, exist_ok=True)
                    else:
                        target.parent.mkdir(parents=True, exist_ok=True)
                        target.write_bytes(body)
                    rel_path = self._rel(target)
                    size = len(body)
                    mtime = _mtime(target)
            except (ValueError, RemoteError) as exc:
                self._handle_error(exc, 400)
                return
            except PermissionError:
                self._error("没有权限：上传失败", 403)
                return
            except OSError as exc:
                self._error("上传失败：%s" % exc, 500)
                return
            self._json({"ok": True, "path": rel_path, "size": size, "mtime": mtime})

        def _download(self):
            """批量下载：把选中的文件或目录递归打成 ZIP 返回。"""
            try:
                payload = self._body()
                paths = payload.get("paths")
                if not isinstance(paths, list) or not paths:
                    raise ValueError("缺少要下载的文件")
                if len(paths) > 500:
                    raise ValueError("一次最多下载 500 个文件")
            except ValueError as exc:
                self._handle_error(exc, 400)
                return

            buf = io.BytesIO()
            used = {}
            state = {"count": 0}

            def arc_name(name):
                name = (name or "file").replace("\\", "/").lstrip("/") or "file"
                used[name] = used.get(name, 0) + 1
                if used[name] == 1:
                    return name
                stem, dot, suffix = name.rpartition(".")
                base = stem if dot and stem else name
                return "%s-%d%s" % (base, used[name], ("." + suffix) if dot else "")

            def add_remote_tree(zf, remote, remote_path, prefix, depth):
                if state["count"] >= 500 or depth > 32:
                    return
                info = remote.stat_remote(remote_path)
                if stat.S_ISDIR(info.st_mode):
                    base = posixpath.basename(posixpath.normpath(remote_path)) or "dir"
                    folder = posixpath.join(prefix, base) if prefix else base
                    for row in remote.list_entries(remote_path):
                        child = row["path"]
                        if row.get("dir"):
                            add_remote_tree(zf, remote, child, folder, depth + 1)
                        elif state["count"] < 500:
                            name = posixpath.join(folder, row["name"])
                            # 已预览/编辑过的文件直接复用本地缓存，避免重复 SFTP 下载。
                            local = remote.ensure(child)
                            zf.write(str(local), arc_name(name))
                            state["count"] += 1
                elif stat.S_ISREG(info.st_mode):
                    name = posixpath.basename(posixpath.normpath(remote_path)) or "file"
                    local = remote.ensure_stat(remote_path, info)
                    zf.write(str(local), arc_name(posixpath.join(prefix, name) if prefix else name))
                    state["count"] += 1

            remote = _CONF.get("remote_fs")
            try:
                with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
                    for item in paths:
                        if remote is not None:
                            add_remote_tree(zf, remote, remote.remote_for(str(item)), "", 0)
                            continue
                        target = self._resolve(str(item))
                        if target.is_dir():
                            base = target.name or "dir"
                            for child in sorted(target.rglob("*")):
                                if state["count"] >= 500:
                                    break
                                if not child.is_file():
                                    continue
                                try:
                                    child.resolve().relative_to(target.resolve())
                                except ValueError:
                                    continue
                                rel = child.relative_to(target).as_posix()
                                zf.write(str(child), arc_name(posixpath.join(base, rel)))
                                state["count"] += 1
                        elif target.is_file():
                            zf.write(str(target), arc_name(target.name or "file"))
                            state["count"] += 1
            except (ValueError, OSError, RemoteError) as exc:
                self._error("打包失败：%s" % exc, 500)
                return
            if not state["count"]:
                self._error("没有可下载的文件", 400)
                return
            self._send(buf.getvalue(), "application/zip", headers=[
                ("Content-Disposition", 'attachment; filename="mcta-download.zip"')])

        def _term_input(self):
            try:
                payload = self._body()
                raw = base64.b64decode(str(payload.get("data") or ""), validate=True)
                if len(raw) > MAX_INPUT:
                    raise ValueError("输入过大")
            except (ValueError, TypeError):
                self._error("无效输入", 400)
                return

            with _TERMINALS_LOCK:
                term = _TERMINALS.get(_clean_sid(payload.get("sid")))
            if not term or not term.alive:
                self._error("终端未启动", 409)
                return
            try:
                term.write(raw)
            except PermissionError:
                self._error("没有权限：终端不可写", 403)
                return
            except OSError as exc:
                self._error("终端不可写：%s" % exc, 500)
                return
            self._json({"ok": True})

        def _term_resize(self):
            try:
                payload = self._body()
                rows = max(4, min(200, int(payload.get("rows") or 30)))
                cols = max(20, min(500, int(payload.get("cols") or 100)))
            except (ValueError, TypeError):
                self._error("无效尺寸", 400)
                return
            with _TERMINALS_LOCK:
                term = _TERMINALS.get(_clean_sid(payload.get("sid")))
            if term:
                term.resize(rows, cols)
            self._json({"ok": True})

    return Handler

# ------------------------------------------------------------------ 页面 ---

# ------------------------------------------------------------------ 启动 ---
class _UnixServer(socketserver.ThreadingMixIn, socketserver.BaseServer):
    """只监听 Unix socket 路径的 HTTP 服务。

    POSIX 用 AF_UNIX（0700 目录 + 0600 socket 文件）；Windows 由 _unixsock
    选择 Winsock 原生 AF_UNIX 或本机回环回退，CLI 侧用法完全一致。
    """

    daemon_threads = True
    allow_reuse_address = False
    request_queue_size = 32

    def __init__(self, path, handler):
        self._socket_path = _unixsock.normalize_path(path)
        parent = os.path.dirname(self._socket_path)
        os.makedirs(parent, mode=0o700, exist_ok=True)
        # 默认目录是专用目录，直接收紧权限；自定义路径只保证新建目录为 0700。
        default_dir = str((Path.home() / ".config" / "mcta" / "sock").resolve())
        if parent == default_dir:
            try:
                os.chmod(parent, 0o700)
            except OSError:
                logger.debug("忽略异常：_UnixServer.__init__", exc_info=True)
        self._listener = _unixsock.listener(self._socket_path,
                                           self.request_queue_size)
        socketserver.BaseServer.__init__(self, self._socket_path, handler)
        self.socket = self._listener.socket
        # BaseHTTPRequestHandler 会读取这两个属性；Unix socket 没有 TCP 地址。
        self.server_name = "localhost"
        self.server_port = 0

    def server_bind(self):
        pass  # _unixsock.listener 已完成 bind

    def server_activate(self):
        pass  # _unixsock.listener 已完成 listen

    def fileno(self):
        return self.socket.fileno()

    def get_request(self):
        return self._listener.accept(), ("unix", 0)

    def unlink_socket(self):
        _unixsock.unlink(self._socket_path)

    def server_close(self):
        socketserver.ThreadingMixIn.server_close(self)
        self.unlink_socket()

class _Server(ThreadingHTTPServer):
    """按监听地址自动选择 IPv4 / IPv6。"""

    def __init__(self, host, port, handler):
        try:
            family = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)[0][0]
        except socket.gaierror:
            family = socket.AF_INET
        self.address_family = family
        super().__init__((host, port), handler)

    def handle_error(self, request, client_address):
        """未捕获异常只留一行摘要；完整堆栈写入 -o 日志，终端不刷 traceback。"""
        try:
            import traceback
            from . import _cli as _srv
            etype, exc, tb = sys.exc_info()
            summary = "%s: %s" % (etype.__name__ if etype else "Exception", exc)
            print("[mt.server] 请求处理异常 %s: %s" % (client_address[0], summary),
                  file=sys.stderr, flush=True)
            path = getattr(_srv, "_LOG_PATH", None)
            if path:
                with open(path, "a", encoding="utf-8") as fh:
                    fh.write("[%s] 请求处理异常 %s\n" % (
                        time.strftime("%Y-%m-%d %H:%M:%S"), client_address))
                    traceback.print_exception(etype, exc, tb, file=fh)
        except Exception:
            logger.debug("忽略异常：_Server.handle_error", exc_info=True)

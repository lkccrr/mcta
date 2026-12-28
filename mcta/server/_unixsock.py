"""Unix socket 路径的跨平台兼容层（mt.server -c/--socket、-u/--unix-path 使用）。

POSIX 直接使用 socket.AF_UNIX；Windows 的 CPython 至今没有暴露 AF_UNIX，
因此先尝试通过 Winsock 原生 AF_UNIX（Windows 10 1803+）创建监听端，
不可用时退回「本机回环 TCP + 路径标记文件」：仍然只在本机可访问、不占用
固定端口，CLI 侧继续用同一条 Unix socket 路径探测/停止服务。

对外只暴露四个函数：listener()、connect()、in_use()、unlink()。
"""
import logging

logger = logging.getLogger(__name__)


import json
import os
import socket
import stat
import subprocess
import sys
import threading
import uuid
from pathlib import Path

IS_WINDOWS = os.name == "nt"

# Windows Winsock 的 sockaddr_un：path 最长 107 个 UTF-8 字节（含结尾 NUL 108）。
UNIX_PATH_MAX = 108


def normalize_path(path):
    """把 -u 的取值转成可比较的绝对 socket 路径。"""
    path = str(Path(str(path)).expanduser())
    if IS_WINDOWS:
        return os.path.normpath(os.path.abspath(path))
    return os.path.abspath(path)


def _marker_path(path):
    """Windows 回环回退的标记文件路径；与 -S -u 的 PID 记录各自独立。"""
    return Path(normalize_path(path))


# ------------------------------------------------------------------ Windows 原生 AF_UNIX ---
if IS_WINDOWS:
    import ctypes

    class _SockaddrUn(ctypes.Structure):
        _pack_ = 1
        _fields_ = [
            ("sun_family", ctypes.c_ushort),
            ("sun_path", ctypes.c_char * UNIX_PATH_MAX),
        ]

    _ws2 = ctypes.WinDLL("ws2_32", use_last_error=True)
    _ws2.socket.restype = ctypes.c_void_p
    _ws2.socket.argtypes = [ctypes.c_int, ctypes.c_int, ctypes.c_int]
    _ws2.bind.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_int]
    _ws2.bind.restype = ctypes.c_int
    _ws2.connect.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_int]
    _ws2.connect.restype = ctypes.c_int
    _ws2.listen.argtypes = [ctypes.c_void_p, ctypes.c_int]
    _ws2.listen.restype = ctypes.c_int
    _ws2.accept.argtypes = [ctypes.c_void_p, ctypes.c_void_p,
                            ctypes.POINTER(ctypes.c_int)]
    _ws2.accept.restype = ctypes.c_void_p
    _ws2.getsockname.argtypes = [ctypes.c_void_p, ctypes.c_void_p,
                                 ctypes.POINTER(ctypes.c_int)]
    _ws2.getsockname.restype = ctypes.c_int
    _ws2.closesocket.argtypes = [ctypes.c_void_p]
    _ws2.closesocket.restype = ctypes.c_int

    _AF_UNIX = 1
    _SOCK_STREAM = 1
    _INVALID = (1 << ctypes.sizeof(ctypes.c_void_p) * 8) - 1

    def _address(path):
        raw = normalize_path(path).encode("utf-8")
        if not raw or len(raw) >= UNIX_PATH_MAX:
            raise OSError("Windows AF_UNIX 路径需为 1–%d 个 UTF-8 字节：%s"
                          % (UNIX_PATH_MAX - 1, path))
        addr = _SockaddrUn()
        addr.sun_family = _AF_UNIX
        # c_char 数组字段读取出来是 bytes 副本，memmove 写不回结构体；
        # 必须整体赋值，sun_path 才会真正进入 sockaddr_un。
        addr.sun_path = raw
        return addr

    def _namelens(path):
        """不同 Windows 版本对 namelen 是否计入 NUL 不一致，逐个尝试。"""
        n = len(normalize_path(path).encode("utf-8"))
        return [n + 2, n + 1, n + 3, UNIX_PATH_MAX + 2]

    def _new_raw():
        handle = _ws2.socket(_AF_UNIX, _SOCK_STREAM, 0)
        if not handle or handle == _INVALID:
            raise OSError(ctypes.get_last_error(), "socket(AF_UNIX) 失败")
        return handle

    def _close_raw(handle):
        if handle and handle != _INVALID:
            _ws2.closesocket(ctypes.c_void_p(handle))

    def _raw_connect(handle, path):
        addr = _address(path)
        for length in _namelens(path):
            if _ws2.connect(handle, ctypes.byref(addr), int(length)) == 0:
                return True
        return False

    class _WinUnixSocket(socket.socket):
        """把 Winsock 原生 AF_UNIX 句柄包成 BaseHTTPRequestHandler 可用的 socket。"""

        def __init__(self, handle):
            super().__init__(socket.AF_INET, socket.SOCK_STREAM, fileno=int(handle))

        def listen(self, backlog=5):
            if _ws2.listen(self.fileno(), int(backlog)):
                raise OSError(ctypes.get_last_error(), "listen 失败")
            return self

        def connect(self, path):
            if not _raw_connect(self.fileno(), path):
                raise OSError("connect %s 失败" % path)
            return self

        def accept(self):
            handle = _ws2.accept(self.fileno(), None, None)
            if not handle or handle == _INVALID:
                raise OSError(ctypes.get_last_error(), "accept 失败")
            return _WinUnixSocket(handle), ("unix", 0)

    def _native_listener(path, backlog=32):
        """创建原生 AF_UNIX 监听端；环境不支持时返回 None，交给回环回退。

        探测阶段全部使用 ctypes 原始句柄，不构造 Python socket 对象，
        避免 CPython 对 AF_UNIX 句柄的清理差异影响解释器退出。
        """
        normalized = normalize_path(path)
        for length in _namelens(normalized):
            handle = _new_raw()
            addr = _address(normalized)
            if _ws2.bind(handle, ctypes.byref(addr), int(length)):
                _close_raw(handle)
                continue
            # 真正的 Winsock AF_UNIX 会像 POSIX 一样创建 socket 文件；
            # 某些环境只接受同名端点但不落盘，跨进程无法连接，视为不可用。
            if not os.path.exists(normalized):
                _close_raw(handle)
                continue
            if _ws2.listen(handle, int(backlog)):
                _close_raw(handle)
                continue
            client = _new_raw()
            ok = _raw_connect(client, normalized)
            if ok:
                conn = _ws2.accept(handle, None, None)
                _close_raw(conn)
            _close_raw(client)
            if ok:
                return _WinUnixSocket(handle)
            _close_raw(handle)
        return None

    _native_state = {"checked": False, "ok": False, "lock": threading.Lock()}

    def _native_probe():
        """在子进程里做一次 bind→connect→accept，判断原生 AF_UNIX 是否可用。"""
        path = os.path.join(
            os.environ.get("TEMP") or str(Path.home()),
            "mcta-afunix-%s.sock" % uuid.uuid4().hex[:8])
        listener = _native_listener(path, 1)
        if listener is None:
            return False
        listener.close()
        try:
            os.unlink(path)
        except OSError:
            logger.debug("忽略异常：_native_probe", exc_info=True)
        return True

    def _native_available():
        # 探测放在子进程：某些 Winsock 实现会在进程退出时因 AF_UNIX 句柄清理
        # 崩溃，不能让服务启动/停止命令受它影响。
        with _native_state["lock"]:
            if not _native_state["checked"]:
                _native_state["checked"] = True
                code = (
                    "import os,sys\n"
                    "from mcta.server._unixsock import _native_probe\n"
                    "os._exit(0 if _native_probe() else 1)\n"
                )
                try:
                    result = subprocess.run(
                        [sys.executable, "-c", code],
                        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                        timeout=4)
                    _native_state["ok"] = result.returncode == 0
                except (OSError, subprocess.SubprocessError):
                    _native_state["ok"] = False
            return _native_state["ok"]


# ------------------------------------------------------------------ Windows 回环回退 ---
def _write_marker(path, port):
    target = _marker_path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    payload = json.dumps({"kind": "loopback", "port": int(port),
                          "pid": os.getpid()})
    fd = os.open(str(target), os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        fh.write(payload)


def _marker_port(path):
    try:
        data = json.loads(_marker_path(path).read_text(encoding="utf-8"))
        port = int(data["port"])
        return port if 0 < port < 65536 else 0
    except (OSError, ValueError, TypeError, KeyError):
        return 0


def _loopback_listener(path, backlog=32):
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        sock.bind(("127.0.0.1", 0))
        sock.listen(backlog)
        _write_marker(path, sock.getsockname()[1])
        return sock
    except BaseException:
        sock.close()
        raise


# ------------------------------------------------------------------ 公共接口 ---
class _UnixListener:
    """listener() 的返回值：socket 对象 + 后端名。"""

    def __init__(self, sock, backend, path):
        self.socket = sock
        self.backend = backend
        self.path = normalize_path(path)

    def accept(self):
        conn, _addr = self.socket.accept()
        return conn

    def close(self):
        try:
            self.socket.close()
        except OSError:
            logger.debug("忽略异常：_UnixListener.close", exc_info=True)


def listener(path, backlog=32):
    """创建监听端；调用方负责 serve_forever 与 close。"""
    normalized = normalize_path(path)
    if IS_WINDOWS:
        # CLI 启动前已用 in_use() 排除正在监听的服务；这里只清理残留文件，
        # 否则 TEMP 里的旧 socket 文件会让 bind 失败。
        try:
            os.unlink(normalized)
        except OSError:
            logger.debug("忽略异常：listener", exc_info=True)
        if _native_available():
            sock = _native_listener(normalized, backlog)
            if sock is not None:
                return _UnixListener(sock, "native", normalized)
        return _UnixListener(_loopback_listener(normalized, backlog),
                             "loopback", normalized)
    # POSIX：残留文件直接清掉，语义与既有实现一致。
    try:
        os.unlink(normalized)
    except FileNotFoundError:
        logger.debug("忽略异常：listener", exc_info=True)
    sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    try:
        sock.bind(normalized)
        sock.listen(backlog)
        try:
            os.chmod(normalized, 0o600)
        except OSError:
            logger.debug("忽略异常：listener", exc_info=True)
        return _UnixListener(sock, "native", normalized)
    except BaseException:
        sock.close()
        raise


def connect(path, timeout=None):
    """按 socket 路径连接服务，返回可直接读写的 socket。"""
    normalized = normalize_path(path)
    if IS_WINDOWS:
        if _native_available():
            for length in _namelens(normalized):
                handle = _new_raw()
                addr = _address(normalized)
                if _ws2.connect(handle, ctypes.byref(addr), int(length)) == 0:
                    sock = _WinUnixSocket(handle)
                    if timeout is not None:
                        sock.settimeout(timeout)
                    return sock
                _close_raw(handle)
        port = _marker_port(normalized)
        if not port:
            raise OSError("Unix socket %s 没有正在监听的服务" % normalized)
        sock = socket.create_connection(("127.0.0.1", port), timeout=timeout)
        return sock
    sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    try:
        if timeout is not None:
            sock.settimeout(timeout)
        sock.connect(normalized)
        return sock
    except BaseException:
        sock.close()
        raise


def in_use(path):
    """路径是否正被监听；残留文件/标记不算。"""
    normalized = normalize_path(path)
    if not IS_WINDOWS:
        try:
            if not stat.S_ISSOCK(os.stat(normalized).st_mode):
                return False
        except OSError:
            return False
    try:
        sock = connect(normalized, timeout=0.3)
        sock.close()
        return True
    except (OSError, ValueError):
        return False


def unlink(path):
    """清理 socket 文件（Windows 回环模式下是标记文件）。"""
    target = _marker_path(path)
    try:
        target.unlink()
    except FileNotFoundError:
        logger.debug("忽略异常：unlink", exc_info=True)
    except OSError:
        logger.debug("忽略异常：unlink", exc_info=True)

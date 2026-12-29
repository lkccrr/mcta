"""mt.server —— 本地文件与终端服务（浏览器界面）。

    mt.server                  在后台启动服务，默认 http://127.0.0.1:9068/?t=TOKEN
    mt.server -p 8080          指定端口
    mt.server -c|--socket      启用 Unix socket 提供 HTTP（不监听 TCP），-S -c 可停止全部 -c 服务
    mt.server -u|--unix-path [PATH] Unix socket 路径或文件名，本机/转发/远端渲染默认 ~/.config/mcta/sock/mcta.sock
    Windows 上 CPython 不提供 socket.AF_UNIX：本机 -c 优先使用 Winsock 原生 AF_UNIX，
    不可用时回退到仅本机可见的回环通道；-u 只取文件名并放入默认目录，-S -u、-l/--list-status 用法不变。
    mt.server -f               在当前终端直接运行，Ctrl+C 停止
    mt.server -L 0.0.0.0       监听所有网卡（需输入 yes 确认，会打印安全警告）
    mt.server -N               不启用 token（需输入 yes 确认）
    mt.server -o [PATH]        输出日志文件（默认不写，同名文件覆盖）
    mt.server -R user@host:22  通过 SSH/SFTP 浏览远程服务器（用户/端口可省，默认本机用户名/22）
    mt.server -R host -P 9071  远端 mt.server 监听 TCP 9071（不带端口时用默认值），经 ssh -L 转回本地 -p（默认 token，可加 -N 关闭）
    mt.server -R host -c       远端 mt.server 只开 Unix socket，经 ssh -L 转回本地 -p（token 可选）
                               路径用 -u/--unix-path 指定，默认 ~/.config/mcta/sock/mcta.sock
    mt.server -S               停止后台服务：默认停 9068 端口与全部 -c Unix socket 服务
    mt.server -S -p 8080       只停止该端口上的服务
    mt.server -S -c            只停止全部 -c Unix socket 服务
    mt.server -S --all         停止本用户所有端口与 Unix socket 上的服务

同一端口已有 mt.server 在运行时，会先停止旧服务再启动新的；启动它的终端
关闭或退出后，后台服务会自动停止。

服务以当前用户身份运行；文件浏览/编辑跟随运行目录与终端当前目录，终端仍是完整 shell，
提供与 SSH 一致的交互式终端（xterm.js + PTY）。
软链接与 .. 不再限制在运行目录之内：只要运行用户的系统权限允许，就能打开读取
相应目录或文件；权限不足时接口返回 403。
每次启动都会生成新的
随机 token 并写进 URL，所有请求都要校验；默认只监听回环地址，不要将
带 token 的链接分享给他人，也不要对外网开放。

-R/--ssh 开启远程模式：启动前先按 OpenSSH 的 BatchMode/ConnectTimeout 方式非交互探测，
优先使用 ssh-agent 和 ~/.ssh 下的本地私钥；没有可用密钥或密钥认证失败时不再询问，
直接进入密码输入并自动转为前台运行（getpass 不回显，90 秒未输入超时或按 Ctrl+Z
自动结束进程；密码不写命令行/环境变量/日志）。-R 支持
user@host:22、user@host 22、user host 22、host 22、host 等写法，用户名默认本机用户，端口默认 22。
此时 -d/--home 表示服务器上的目录，路径无效则使用 SSH 默认目录；目录列表、上传和下载来自
独立的 SSH/SFTP 连接，终端使用另一条 SSH 连接，大文件传输不会阻塞 shell。
文件正文下载到本机 ~/.cache/mcta 缓存目录后交给文本查看/ase/3Dmol，按服务器固定目录名、退出不删除、下次复用；拖入本地文件或目录即可上传到当前路径。
运行时自动补回 paramiko 5 移除的旧版算法
（group14-sha1 / group1-sha1 / ssh-rsa），无需降级 paramiko；SSH 端口写在 -R 中，-p 仍是网页端口。
连接断开会自动重建 SSH/SFTP 与终端 shell。

-R 模式下若远端装有兼容的 mt.server，3D 渲染会走第五条独立通道：本地系统 ssh
把回环端口转发到远端 mt.server 的 Unix socket（默认 ~/.config/mcta/sock/mcta.sock），
远端解析/降采样后只回传精简数据；远端不监听 TCP 端口，隧道断开后渲染自动回退到
SFTP + 本地解析。socket 路径统一用 -u/--unix-path 设置（本机、转发与远端渲染共用），
MT_REMOTE_RENDER_MIN_MB 改阈值（默认 8 MB）。
终端、目录浏览、上传、下载仍走原来的四条通道，不受影响。

-R 还可直接把远端 mt.server 的网页服务转回本地 -p 端口（本地不再起文件服务）：
`-R ... -P [PORT]` 让远端只监听 127.0.0.1:PORT（PORT 默认 9071），必须带 token；`-R ... -c [-u|--unix-path PATH]`
让远端只监听 Unix socket，token 可选。两者都会先检测远端 mt.server，远端不写日志，
stdout/stderr 全部回传本地显示；本地端口被占用或远端启动失败会报错退出，Ctrl+C 终止时
远端进程随 SSH 会话一起结束。token 由远端生成并在本地显示，可用于打开转发后的地址。

实现分布在四个子模块：_remote.py（SSH/SFTP/渲染隧道）、_terminal.py（PTY/token）、
_handlers.py（HTTP/页面/渲染代理）、_structure.py（结构/电荷密度）；本模块只保留启动入口与进程管理。
"""
import logging

logger = logging.getLogger(__name__)


import argparse

class _ShortHelpFormatter(argparse.RawDescriptionHelpFormatter):
    """Help formatter that keeps option text and description on one line."""
    def __init__(self, prog):
        super().__init__(prog, max_help_position=30)

import atexit
import hashlib
import getpass
import json
import os
import secrets
import shlex
import signal
import socket
import subprocess
import sys
import tempfile
import threading
import unicodedata
import time
import urllib.request
from pathlib import Path

from mcta import version_string

from . import _unixsock
from ._handlers import _Server, _UnixServer, _make_handler
from ._remote import (
    DEFAULT_UNIX_SOCKET,
    SOCKS_PORTS_ENV, SSH_SPEC_ENV, RemoteError,
    RemoteFS, RemoteForwardChannel, RemoteSSH, SocksShare, cache_size_warning,
    check as check_ssh, parse_ssh_spec, remote_log,
)
from ._terminal import (
    GUARD_ENV, NOHUP_ENV, NO_TOKEN_ENV, ROOT_ENV, SKIP_CONFIRM_ENV,
    TOKEN_ENV, _CONF, _TERMINALS,
    _logical_abspath, _logical_cwd,
)

DEFAULT_PORT = 9068
# -P/--remote-port 不带端口时的远端转发端口；-D 不带端口时的远端/本地 SOCKS5 端口。
DEFAULT_REMOTE_PORT = 9071
DEFAULT_SOCKS_REMOTE_PORT = 9070
DEFAULT_SOCKS_LOCAL_PORT = 9069
FORWARD_ENV = "MCTA_SERVER_FORWARD_CONF"

# --list-status 服务列显示的运行模式
_MODE_LOCAL = "本地文件服务"
_MODE_RENDER = "远程本地渲染"
_MODE_TCP = "远程转发 TCP"
_MODE_SOCKET = "远程转发 Socket"


DEFAULT_HOST = "127.0.0.1"

# -u/--unix-path 的默认值（见 _remote.DEFAULT_UNIX_SOCKET）；本机、转发与远端渲染统一使用。
DEFAULT_SOCKET_DIR = "~/.config/mcta/sock"


def _socket_spec(value, dir_ok=None):
    """把 -u 的取值规范成 Unix socket 路径（保留 ~ 写法供远端展开）。

    没有值或文件名不合法时用默认路径；只写文件名放进 ~/.config/mcta/sock；
    Windows 上忽略文件名前的路径（含盘符/UNC），一律放进该默认目录；
    POSIX 上写了目录但目录不可用时也回退到该默认目录；只有文件名与目录都
    合法时才使用指定路径。dir_ok(目录) 返回该目录是否可用。
    """
    raw = str(value or "").strip().replace("\\", "/")
    if not raw or raw.endswith("/"):
        return DEFAULT_UNIX_SOCKET
    name = raw.rsplit("/", 1)[-1]
    if os.name == "nt" and ":" in name:
        name = name.rsplit(":", 1)[-1]
    if not name or name in (".", "..") or "\x00" in name:
        return DEFAULT_UNIX_SOCKET
    if os.name == "nt":
        return DEFAULT_SOCKET_DIR + "/" + name
    parent = raw.rsplit("/", 1)[0] if "/" in raw else ""
    if not parent or parent == ".":
        return DEFAULT_SOCKET_DIR + "/" + name
    if dir_ok is not None and not dir_ok(parent):
        return DEFAULT_SOCKET_DIR + "/" + name
    return raw


def _local_dir_ok(directory):
    try:
        path = Path(directory).expanduser().resolve()
        path.mkdir(parents=True, exist_ok=True)
        return path.is_dir() and os.access(str(path), os.W_OK)
    except OSError:
        return False


def _expand_remote_path(path, home):
    """与 RemoteForwardChannel.remote_socket 一致地展开远端路径。"""
    path = str(path or "")
    if path.startswith("~/"):
        return str(Path(home) / path[2:])
    if path.startswith("~"):
        return str(Path(home) / path[1:].lstrip("/"))
    if path.startswith("/"):
        return str(Path(path))
    return str(Path(home) / path)


def _remote_dir_ok(remote, directory):
    """远端目录是否可创建且可写。"""
    try:
        expanded = _expand_remote_path(directory, remote.remote_home())
        out = remote._exec_remote(
            "mkdir -p %s 2>/dev/null && test -w %s && echo OK"
            % (shlex.quote(expanded), shlex.quote(expanded)), timeout=8)
        return "OK" in out
    except Exception:
        return False


def _remote_socket_in_use(remote, socket_path):
    """远端 Unix socket 是否正在被监听；不存在或只是残留文件返回 False。"""
    try:
        path = _expand_remote_path(socket_path, remote.remote_home())
        probe = (
            "import socket,os,stat,sys\n"
            "p=sys.argv[1]\n"
            "ok=False\n"
            "try:\n"
            "    if os.path.exists(p) and stat.S_ISSOCK(os.stat(p).st_mode):\n"
            "        s=socket.socket(socket.AF_UNIX,socket.SOCK_STREAM)\n"
            "        s.settimeout(0.3)\n"
            "        s.connect(p)\n"
            "        s.close()\n"
            "        ok=True\n"
            "except OSError:\n"
            "    pass\n"
            "sys.exit(0 if ok else 3)\n"
        )
        out = remote._exec_remote(
            "python3 -c %s %s 2>/dev/null && echo USED || echo FREE"
            % (shlex.quote(probe), shlex.quote(path)), timeout=8)
        return "USED" in out
    except Exception:
        return False


# -f -o 时 stdout/stderr 转到日志文件；启动横幅和交互提示仍写回这里保存的终端流。
_TERMINAL_STREAMS = None
_LOG_PATH = None


# ------------------------------------------------------------------ 通用 ---
def _state_dir():
    # MT_XDG_CACHE_HOME 本身就是缓存目录，默认 ~/.cache/mcta，不再追加 mcta。
    base = os.environ.get("MT_XDG_CACHE_HOME") or os.path.join(str(Path.home()), ".cache", "mcta")
    path = Path(base)
    path.mkdir(parents=True, exist_ok=True)
    return path


def _write_private_text(path, text):
    """写入含 token 的状态文件：创建即 0600，并收紧旧文件遗留的宽权限。

    path.write_text 会沿用 umask（常见 0644），同机其他用户可读到 token；
    这里用 os.open 显式指定 0600，并对已存在文件补一次 chmod。
    """
    path = Path(path)
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        fh.write(text)
    try:
        os.chmod(path, 0o600)
    except OSError:
        logger.debug("忽略异常：_write_private_text", exc_info=True)


def _pid_path(port):
    return _state_dir() / ("server-%d.pid" % port)


def _socket_pid_path(socket_path):
    """每个 Unix socket 路径单独记录 PID，允许多个 socket 服务并存。"""
    path = Path(socket_path).expanduser()
    try:
        path = path.resolve()
    except OSError:
        logger.debug("忽略异常：_socket_pid_path", exc_info=True)
    key = hashlib.sha1(str(path).encode("utf-8")).hexdigest()[:12]
    return _state_dir() / ("sock-%s.pid" % key)


def _write_pid(path, pid, socket_path=None, meta=None):
    """PID 记录；第二行是 socket 路径，第三行是运行模式/token 等元信息。"""
    lines = [str(pid), str(Path(socket_path).expanduser()) if socket_path else ""]
    if meta:
        lines.append(json.dumps(meta, ensure_ascii=False, sort_keys=True))
    _write_private_text(path, "\n".join(lines) + "\n")


def _read_pid(path):
    """返回 (pid, socket_path, meta)；兼容只有 PID 一行的旧记录。"""
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
        pid = int(lines[0].strip())
    except (OSError, ValueError, IndexError):
        return 0, None, {}
    sock = lines[1].strip() if len(lines) > 1 and lines[1].strip() else None
    meta = {}
    if len(lines) > 2 and lines[2].strip():
        try:
            loaded = json.loads(lines[2])
            if isinstance(loaded, dict):
                meta = loaded
        except (TypeError, ValueError):
            logger.debug("忽略异常：_read_pid", exc_info=True)
    return pid, sock, meta


def _socket_in_use(socket_path):
    """Unix socket 是否正在被监听；不存在或只是残留文件返回 False。"""
    return _unixsock.in_use(socket_path)


def _log_path(port):
    return Path.cwd() / ("mcta-server-%d.log" % port)


def _resolve_log(value, port):
    """把 -o 的取值转成日志文件路径；None 表示不输出日志。

    -o 不带参数：当前目录 mcta-server-<端口>.log
    -o 给目录：该目录下 mcta-server-<端口>.log
    -o 给文件：就用该文件
    """
    if value is None:
        return None
    if value == "":
        return _log_path(port)
    path = Path(value).expanduser()
    if path.is_dir():
        path = path / ("mcta-server-%d.log" % port)
    path = path.resolve()
    path.parent.mkdir(parents=True, exist_ok=True)
    return path


def _term_streams():
    """返回终端提示应写入的流（日志重定向前就是当前 stdout/stderr）。"""
    if _TERMINAL_STREAMS is not None:
        return _TERMINAL_STREAMS
    return sys.stdout, sys.stderr


def _redirect_output_to_log(value, port):
    """-f -o：错误和访问日志写日志；启动横幅、交互提示留在终端。"""
    global _TERMINAL_STREAMS, _LOG_PATH
    path = _resolve_log(value, port)
    try:
        stream = open(path, "w", encoding="utf-8")
    except OSError as exc:
        print("ERROR: 无法写入日志文件 %s：%s" % (path, exc), file=sys.stderr)
        return None
    _TERMINAL_STREAMS = (sys.stdout, sys.stderr)
    _LOG_PATH = path
    sys.stdout = stream
    sys.stderr = stream
    atexit.register(stream.close)
    return stream


def _shown_host(host):
    if host in ("0.0.0.0", "", "localhost"):
        return "127.0.0.1"
    if host == "::":
        return "::1"
    return host


def _authority(host, port):
    shown = _shown_host(host)
    return ("[%s]:%d" if ":" in shown else "%s:%d") % (shown, port)


def _url(host, port, token):
    if not token:
        return "http://%s/" % _authority(host, port)
    return "http://%s/?t=%s" % (_authority(host, port), token)


def _is_loopback(host):
    return host in ("127.0.0.1", "localhost", "::1")


def _listen_note(host):
    """监听非回环地址时补一行说明。

    地址行给出的是本机可直接打开的地址（0.0.0.0 会显示成 127.0.0.1），
    这里额外说明真实监听范围，避免误以为只对本机开放。
    """
    if _is_loopback(host):
        return None
    return "  监听    %s（对外可访问；本机用 %s 同样可访问）" % (
        host or "0.0.0.0", _shown_host(host))


def _banner_mode(label, token):
    """启动横幅的模式行：把 token 状态并入模式，不再单独占一行。"""
    return "  模式    %s（token %s）" % (label, "关闭" if not token else "启用")


def _remote_suffix(mode, remote_port, remote_socket):
    """转发横幅里跟在“远端”行后的括号说明。"""
    if mode == "tcp":
        return "（远端端口 %d）" % remote_port
    return "（socket %s）" % remote_socket


def _probe(host, port, token, timeout=0.6):
    url = "http://%s/api/info" % _authority(host, port)
    if token:
        url += "?t=" + token
    try:
        with urllib.request.urlopen(url, timeout=timeout) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except Exception:
        return None


def _probe_socket(socket_path, token, timeout=0.6):
    """通过 Unix socket 探测 /api/info，返回与 _probe 一致的信息。"""
    try:
        with _unixsock.connect(socket_path, timeout=timeout) as sock:
            query = "/api/info" + ("?t=" + token if token else "")
            sock.sendall(("GET %s HTTP/1.1\r\nHost: localhost\r\nConnection: close\r\n\r\n"
                          % query).encode())
            chunks = []
            while True:
                part = sock.recv(65536)
                if not part:
                    break
                chunks.append(part)
    except OSError:
        return None
    head, sep, body = b"".join(chunks).partition(b"\r\n\r\n")
    if not sep or b" 200 " not in head.split(b"\r\n", 1)[0]:
        return None
    try:
        return json.loads(body.decode("utf-8"))
    except Exception:
        return None


def _terminal_guard_pid():
    """找出当前终端所属的进程：终端关闭或 shell 退出后它就不在了。

    从父进程往上找第一个挂在 tty 上的祖先（通常是交互式 shell）；
    找不到（例如被管道/非交互方式调用）时返回 None，此时不做自动停止。
    """
    if os.name == "nt":
        return None
    pid = os.getppid()
    for _ in range(16):
        if pid <= 1:
            return None
        try:
            stat = Path("/proc/%d/stat" % pid).read_text()
        except OSError:
            return None
        try:
            # comm 字段可能含空格，从最后一个 ')' 之后切分：
            # rest = [state, ppid, pgrp, session, tty_nr, ...]
            rest = stat.rsplit(")", 1)[1].split()
            tty_nr = int(rest[4])
            ppid = int(rest[1])
        except (IndexError, ValueError):
            return None
        if tty_nr != 0:
            return pid
        pid = ppid
    return None


def _start_terminal_watch(httpd=None, stop=None, guard_pid=None):
    """启动它的终端关闭/退出后停止服务：httpd 用于本地 HTTP，stop 用于远程转发。"""
    if stop is None and httpd is None:
        return
    raw = str(guard_pid).strip() if guard_pid is not None else os.environ.get(GUARD_ENV, "").strip()
    if not raw.isdigit():
        return
    guard = int(raw)

    def watch():
        while True:
            time.sleep(1.0)
            if not _pid_alive(guard):
                print("终端已退出，mt.server 自动停止")
                try:
                    sys.stdout.flush()
                except (AttributeError, ValueError):
                    logger.debug("忽略异常：_start_terminal_watch.watch", exc_info=True)
                if stop is not None:
                    stop()
                elif httpd is not None:
                    httpd.shutdown()
                return

    threading.Thread(target=watch, daemon=True).start()


_STARTUP_GUARDED = False


def _guard_startup(port, allow_orphan=False):
    """启动期（SSH 探测、远端服务发现等阻塞步骤）的孤儿进程防护。

    PID 记录、SIGTERM 清理与终端看门狗原本只在 _serve()/前台转发里安装；
    若启动卡在更早的 SSH 连接阶段，或进程被 nohup/setsid 脱离终端，
    就会留下 -S/-l 看不到、也无法自动退出的遗留进程。
    本函数在 main() 进入远程连接之前尽早补上这层保护。
    """
    global _STARTUP_GUARDED
    if _STARTUP_GUARDED or os.name == "nt":
        return
    # 后台子进程由父进程登记 PID 与看门狗，不重复处理。
    if os.environ.get(NOHUP_ENV) == "1" or os.environ.get(GUARD_ENV, "").strip().isdigit():
        return
    _STARTUP_GUARDED = True
    pid_file = _pid_path(port)
    _write_pid(pid_file, os.getpid(), None, {"mode": "启动中", "host": DEFAULT_HOST})
    _install_signal_cleanup(port)

    def cleanup_own():
        try:
            pid, _sock, _meta = _read_pid(pid_file)
            if pid == os.getpid():
                pid_file.unlink(missing_ok=True)
        except OSError:
            logger.debug("忽略异常：_guard_startup.cleanup", exc_info=True)

    # 参数错误或启动失败正常返回时，清掉“启动中”记录；
    # 若 PID 已被后台子进程覆写则不会误删。
    atexit.register(cleanup_own)

    guard = _terminal_guard_pid() or os.getppid()
    if guard <= 1:
        if not allow_orphan:
            # 启动者已退出且未显式要求常驻：拒绝变成无法跟随终端结束的孤儿。
            cleanup_own()
            print("ERROR: 未检测到可监视的启动终端；如需常驻请显式使用 --no-hup"
                  "（仍可通过 mt.server -S -p %d 停止）。" % port, file=sys.stderr)
            raise SystemExit(2)
        return  # 显式常驻：PID 记录与 SIGTERM 清理可供 -S 使用

    def stop():
        cleanup_own()
        _close_remote_resources()
        os._exit(0)

    _start_terminal_watch(stop=stop, guard_pid=guard)


def _purge_stale_forward_states():
    """清理已无对应存活服务的 forward-<port>.json 残留。"""
    for path in sorted(_state_dir().glob("forward-*.json")):
        try:
            port = int(path.stem.split("-", 1)[1])
        except (IndexError, ValueError):
            continue
        pid, _sock, _meta = _read_pid(_pid_path(port))
        if pid and _pid_alive(pid) and _pid_is_server(pid):
            continue
        if not _port_open(DEFAULT_HOST, port):
            path.unlink(missing_ok=True)


def _close_remote_resources():
    """退出前关闭远程连接；SIGTERM 处理器不能只 os._exit。

    否则第五条渲染通道的 ssh 子进程及远端 mt.server 会残留，
    占用默认 socket，下一次启动就会走“远端渲染通道不可用”回退。
    """
    socks = _CONF.get("socks_share")
    if socks is not None:
        try:
            socks.close()
        except Exception:
            logger.debug("忽略异常：_close_remote_resources", exc_info=True)
    channel = _CONF.get("remote_render")
    if channel is not None:
        try:
            channel.close()
        except Exception:
            logger.debug("忽略异常：_close_remote_resources", exc_info=True)
    forward = _CONF.get("remote_forward")
    if forward is not None:
        try:
            forward.close()
        except Exception:
            logger.debug("忽略异常：_close_remote_resources", exc_info=True)
    for term in list(_TERMINALS.values()):
        try:
            term.close()
        except Exception:
            logger.debug("忽略异常：_close_remote_resources", exc_info=True)
    remote = _CONF.get("remote_fs")
    if remote is not None:
        try:
            remote.close()
        except Exception:
            logger.debug("忽略异常：_close_remote_resources", exc_info=True)
    remote_ssh = _CONF.get("remote_ssh")
    if remote_ssh is not None:
        try:
            remote_ssh.close()
        except Exception:
            logger.debug("忽略异常：_close_remote_resources", exc_info=True)


def _install_signal_cleanup(port):
    """收到 SIGHUP/SIGTERM（终端关闭、kill）时清掉 PID 文件再退出。

    如果父进程启动时传了 --no-hup（通过 NOHUP_ENV 标记），子进程忽略 SIGHUP，
    只保留 SIGTERM（供 mt.server -S 终止）。
    """
    if os.name == "nt":
        return

    no_hup = os.environ.get(NOHUP_ENV, "") == "1"

    def handler(_signum, _frame):
        try:
            path = _pid_path(port)
            own_pid, _sock, _meta = _read_pid(path)
            if own_pid == os.getpid():
                path.unlink(missing_ok=True)
        except OSError:
            logger.debug("忽略异常：_install_signal_cleanup.handler", exc_info=True)
        _close_remote_resources()
        os._exit(0)

    sigs = (signal.SIGTERM,) if no_hup else (signal.SIGHUP, signal.SIGTERM)
    for sig in sigs:
        try:
            signal.signal(sig, handler)
        except (ValueError, OSError):
            logger.debug("忽略异常：_install_signal_cleanup", exc_info=True)


def _install_socket_cleanup(httpd, pid_file):
    """Unix socket 模式：进程退出（含 SIGTERM/SIGHUP）时清理 socket 与 PID 文件。"""
    no_hup = os.environ.get(NOHUP_ENV, "") == "1"

    def cleanup():
        try:
            httpd.unlink_socket()
        except OSError:
            logger.debug("忽略异常：_install_socket_cleanup.cleanup", exc_info=True)
        try:
            pid, _sock, _meta = _read_pid(pid_file)
            if pid == os.getpid():
                pid_file.unlink(missing_ok=True)
        except OSError:
            logger.debug("忽略异常：_install_socket_cleanup.cleanup", exc_info=True)

    # Windows 没有 SIGHUP；用 atexit 覆盖正常退出，SIGTERM 可用时再补一层。
    if os.name == "nt":
        atexit.register(cleanup)
        sigs = (signal.SIGTERM,)
    else:
        sigs = (signal.SIGTERM,) if no_hup else (signal.SIGHUP, signal.SIGTERM)

    def handler(_signum, _frame):
        cleanup()
        _close_remote_resources()
        os._exit(0)

    for sig in sigs:
        try:
            signal.signal(sig, handler)
        except (ValueError, OSError):
            logger.debug("忽略异常：_install_socket_cleanup", exc_info=True)


def _start_forward_background(conf, port, log=None, no_hup=False):
    """密钥认证下把远端转发通道放到后台子进程持有。"""
    cmd = [sys.executable, "-m", "mcta", "server", "--serve-forward",
           "-p", str(port)]
    env = dict(os.environ, **{FORWARD_ENV: json.dumps(conf, ensure_ascii=False),
                              SKIP_CONFIRM_ENV: "1"})
    if no_hup:
        env[NOHUP_ENV] = "1"
        env.pop(GUARD_ENV, None)
    else:
        guard = _terminal_guard_pid()
        if guard:
            env[GUARD_ENV] = str(guard)
        else:
            env.pop(GUARD_ENV, None)
    # 上次异常退出留下的 forward-<port>.json 含旧 token；先清掉，
    # 否则下面的就绪轮询会直接读到旧状态，打印的 URL/token 与新通道不匹配。
    state = _forward_state_path(port)
    try:
        state.unlink(missing_ok=True)
    except OSError:
        logger.debug("忽略异常：_start_forward_background", exc_info=True)
    log_fd = os.open(log, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600) if log else None
    kwargs = {
        "stdin": subprocess.DEVNULL,
        "stdout": os.fdopen(log_fd, "wb", closefd=True) if log_fd is not None else subprocess.DEVNULL,
        "stderr": subprocess.STDOUT,
        "cwd": tempfile.gettempdir(),
        "env": env,
    }
    if os.name != "nt":
        kwargs["preexec_fn"] = lambda: signal.signal(signal.SIGHUP, signal.SIG_IGN)
    proc = subprocess.Popen(cmd, **kwargs)
    if kwargs["stdout"] is not subprocess.DEVNULL:
        kwargs["stdout"].close()
    pid_file = _pid_path(port)
    _write_pid(pid_file, proc.pid, None, {
        "mode": _MODE_TCP if conf["mode"] == "tcp" else _MODE_SOCKET,
    })
    info = None
    for _ in range(150):
        if proc.poll() is not None:
            break
        if state.exists():
            try:
                info = json.loads(state.read_text(encoding="utf-8"))
                break
            except (OSError, ValueError):
                logger.debug("忽略异常：_start_forward_background", exc_info=True)
        time.sleep(0.2)
    if info is None:
        try:
            proc.terminate()
        except OSError:
            logger.debug("忽略异常：_start_forward_background", exc_info=True)
        pid_file.unlink(missing_ok=True)
        print("ERROR: 后台转发通道未能就绪，请用 -f 前台运行查看原因。", file=sys.stderr)
        return 2
    _write_pid(pid_file, proc.pid, None, {
        "mode": _MODE_TCP if conf["mode"] == "tcp" else _MODE_SOCKET,
        "token": info.get("token", ""),
        "host": "127.0.0.1",
        "remote": info.get("display", ""),
    })
    print("McTa 远程转发服务已在后台启动")
    print("  地址    " + info["url"])
    print("  远端    " + info["display"] + _remote_suffix(
        conf["mode"], conf.get("remote_port"), info.get("remote_socket")))
    print("  模式    %s" % ("TCP 端口转发（token %s）" % ("关闭" if conf.get("no_token") else "启用")
                            if conf["mode"] == "tcp"
                            else "Unix socket 转发（token %s）"
                            % ("关闭" if conf.get("no_token") else "远端生成")))
    print("  目录    " + str(conf.get("directory", "/")))
    if conf.get("socks_ports"):
        sp = conf["socks_ports"]
        print("  SOCKS5  远端 %d → 本地 %d（出口本地网络）" % (sp[0], sp[1]))
    print("  进程    %d" % proc.pid)
    # 精确停止本实例：-S 带 -p 只停该端口，不会误停同用户的其它服务。
    print("  停止    " + ("mt.server -S -p %d" % port) + (
        "（--no-hup：关闭启动终端不影响服务，只能手动终止）" if no_hup else ""))
    print("  日志    " + (str(log) if log else "未输出（加 -o 可开启）"))
    return 0
def _serve(host, port, token, socket_path=None):
    _CONF["token"] = token
    _CONF["no_token"] = not token
    try:
        sys.stdout.reconfigure(line_buffering=True)
    except AttributeError:  # pragma: no cover - 老版本 Python
        logger.debug("忽略异常：_serve", exc_info=True)
    remote = _CONF.get("remote_fs")
    if remote is None:
        try:
            remote = RemoteFS.from_env()
        except RemoteError as exc:
            print("ERROR: 远程 SFTP 连接失败：%s" % exc, file=sys.stderr)
            return 2
        if remote is not None:
            _CONF["remote_fs"] = remote
    remote_ssh = _CONF.get("remote_ssh")
    if remote is not None and remote_ssh is None:
        try:
            remote_ssh = RemoteSSH.from_env(root=remote.root)
        except RemoteError as exc:
            print("ERROR: 终端 SSH 连接失败：%s" % exc, file=sys.stderr)
            if remote is not None:
                remote.close()
            return 2
        if remote_ssh is not None:
            _CONF["remote_ssh"] = remote_ssh
    if remote is not None:
        _CONF["user"] = remote.spec["user"]
        _CONF["start"] = str(remote.root_local)
        remote_log("connect", host=remote.display, root=remote.root, auth=remote.auth)
        # 第五条通道只服务 3D 渲染；失败不抛异常，渲染请求自动回退本地。
        # socket 路径统一用 -u/--unix-path（默认 DEFAULT_UNIX_SOCKET），不再读环境变量。
        channel = remote.start_render_channel(DEFAULT_UNIX_SOCKET)
        _CONF["remote_render"] = channel
        if channel is None:
            reason = getattr(remote, "_render_error", "") or ""
            msg = ("[remote] 首次连接未能建立 3D 渲染远端通道（%s），本次会话不再重试，使用本地解析" % reason
                   if reason else "[remote] 首次连接未能建立 3D 渲染远端通道，本次会话不再重试，使用本地解析")
            print(msg, file=sys.stderr, flush=True)
    if remote is not None:
        socks = _CONF.get("socks_share")
        if socks is None:
            pair = _CONF.get("socks_ports") or os.environ.get(SOCKS_PORTS_ENV, "")
            if pair:
                try:
                    if isinstance(pair, (tuple, list)):
                        rport, lport = pair
                    else:
                        rport, lport = [int(x) for x in str(pair).split(":")]
                except (TypeError, ValueError):
                    rport = lport = 0
                if 0 < rport < 65536 and 0 < lport < 65536:
                    socks = SocksShare(remote.spec, rport, lport,
                                       password=_CONF.get("ssh_password"),
                                       client=remote.client, verbose=False)
                    if not socks.start():
                        print("ERROR: SOCKS5 共享失败：%s" % socks.error,
                              file=sys.stderr)
                        _close_remote_resources()
                        return 2
                    _CONF["socks_share"] = socks
    handler = _make_handler()
    pid_file = _socket_pid_path(socket_path) if socket_path else _pid_path(port)
    # 前台服务也写 PID 记录：-l/--list-status 需要能看到它（含远程本地渲染模式）。
    meta = {"mode": _MODE_RENDER if remote else _MODE_LOCAL,
            "token": token, "host": host}
    if remote is not None:
        meta["remote"] = remote.display
    _write_pid(pid_file, os.getpid(), socket_path, meta)
    httpd = _UnixServer(socket_path, handler) if socket_path else _Server(host, port, handler)
    if socket_path:
        _install_socket_cleanup(httpd, pid_file)
    else:
        _install_signal_cleanup(port)
    _start_terminal_watch(httpd)
    out, _err = _term_streams()
    print("McTa 文件服务", file=out, flush=True)
    mode_label = "远程本地渲染" if remote is not None else "本地文件服务"
    if socket_path:
        print("  Unix    " + str(Path(socket_path).expanduser()), file=out, flush=True)
        if remote is not None:
            print("  缓存    " + str(remote.cache_root), file=out, flush=True)
        print(_banner_mode(mode_label, token), file=out, flush=True)
        if os.name == "nt" and getattr(httpd._listener, "backend", "") == "loopback":
            print("  网络    Windows 回环回退（仅本机；不占用固定端口）", file=out, flush=True)
        else:
            print("  网络    不监听 TCP 端口（SSH 22 除外）", file=out, flush=True)
    else:
        print("  地址    " + _url(host, port, token), file=out, flush=True)
        if remote is not None:
            print("  缓存    " + str(remote.cache_root), file=out, flush=True)
        print(_banner_mode(mode_label, token), file=out, flush=True)
        note = _listen_note(host)
        if note:
            print(note, file=out, flush=True)
    if remote is not None:
        render_ch = _CONF.get("remote_render")
        suffix = ("（socket %s）" % render_ch.remote_socket if render_ch is not None
                  else "（socket 未启动，切换为SFTP）")
        print("  远端    " + remote.display + suffix, file=out, flush=True)
        print("  目录    " + remote.root, file=out, flush=True)
    else:
        # 显示逻辑路径（保留软链接形态），与页面顶端、终端 $PWD 保持一致。
        print("  目录    " + str(_CONF["start"]), file=out, flush=True)
    if _CONF.get("socks_share"):
        share = _CONF["socks_share"]
        print("  SOCKS5  远端 %d → 本地 %d（出口本地网络）"
              % (share.remote_port, share.local_port), file=out, flush=True)
    if token and socket_path:
        # Unix socket 模式没有带 token 的 URL；直接打印 token 供本地转发等工具读取。
        print("  token值  " + token, file=out, flush=True)
    print("  停止    Ctrl+C", file=out, flush=True)
    if _LOG_PATH is not None:
        print("  日志    " + str(_LOG_PATH), file=out, flush=True)
    print("", file=out, flush=True)
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("\n已停止")
    finally:
        httpd.server_close()
        _close_remote_resources()
        # 后台服务自行退出时，清掉自己的 PID 记录
        try:
            pid, _sock, _meta = _read_pid(pid_file)
            if pid == os.getpid():
                pid_file.unlink(missing_ok=True)
        except OSError:
            logger.debug("忽略异常：_serve", exc_info=True)
    return 0


def _forward_state_path(port):
    return _state_dir() / ("forward-%d.json" % port)


def _serve_forward(port):
    """后台子进程：重建远端转发通道并阻塞持有（父进程退出后仍存活）。"""
    try:
        _forward_state_path(port).unlink(missing_ok=True)
    except OSError:
        logger.debug("忽略异常：_serve_forward", exc_info=True)
    raw = os.environ.get(FORWARD_ENV, "")
    try:
        conf = json.loads(raw)
    except (TypeError, ValueError):
        print("ERROR: 转发配置无效，无法启动后台转发。", file=sys.stderr)
        return 2
    try:
        spec = parse_ssh_spec([conf["ssh"]])
        if conf.get("identity"):
            spec["identity"] = conf["identity"]
    except (KeyError, RemoteError) as exc:
        print("ERROR: 转发 SSH 配置无效：%s" % exc, file=sys.stderr)
        return 2
    channel = RemoteForwardChannel(
        spec, conf["server_cmd"], conf["mode"], port,
        remote_port=conf.get("remote_port"),
        socket_path=conf.get("socket_path"),
        directory=conf.get("directory", "/"), password=None,
        no_token=bool(conf.get("no_token")), home=conf.get("home", "/"),
        verbose=False)
    if not channel.start():
        print("ERROR: %s" % channel.error, file=sys.stderr)
        return 2
    share = None
    socks = conf.get("socks_ports") or []
    if len(socks) == 2:
        share = SocksShare(spec, socks[0], socks[1], client=None, verbose=False)
        if not share.start():
            print("ERROR: SOCKS5 共享失败：%s" % share.error, file=sys.stderr)
            channel.close()
            return 2
        _CONF["socks_share"] = share
    _CONF["remote_forward"] = channel
    # 后台转发同样跟随启动终端：终端关闭时关闭 SSH 通道，
    # 远端薄壳的 trap 随即结束 mt.server，不留孤儿进程。
    _start_terminal_watch(stop=channel.close)
    _install_signal_cleanup(port)
    try:
        sys.stdout.reconfigure(line_buffering=True)
    except AttributeError:
        logger.debug("忽略异常：_serve_forward", exc_info=True)
    state = {
        "url": channel.url,
        "display": spec["display"],
        "mode": conf["mode"],
        "remote_port": conf.get("remote_port"),
        "remote_socket": channel.remote_socket,
        "socks_ports": socks,
        "token": channel.token,
    }
    try:
        _write_private_text(_forward_state_path(port),
                            json.dumps(state, ensure_ascii=False))
    except OSError:
        logger.debug("忽略异常：_serve_forward", exc_info=True)
    out, _err = _term_streams()
    print("McTa 远程转发服务", file=out, flush=True)
    print("  地址    " + channel.url, file=out, flush=True)
    print("  远端    %s%s" % (spec["display"], _remote_suffix(
        conf["mode"], conf.get("remote_port"), channel.remote_socket)),
        file=out, flush=True)
    print("  模式    %s" % ("TCP 端口转发（token %s）" % ("关闭" if conf.get("no_token") else "启用")
                            if conf["mode"] == "tcp"
                            else "Unix socket 转发（token %s）"
                            % ("关闭" if conf.get("no_token") else "远端生成")),
          file=out, flush=True)
    print("  目录    " + channel.directory, file=out, flush=True)
    if socks:
        print("  SOCKS5  远端 %d → 本地 %d（出口本地网络）" % (socks[0], socks[1]),
              file=out, flush=True)
    print("  停止    mt.server -S；远端进程随 SSH 会话一起结束", file=out, flush=True)
    print("", file=out, flush=True)
    try:
        while channel.ready and channel.proc is not None and channel.proc.poll() is None:
            time.sleep(0.5)
    except KeyboardInterrupt:
        logger.debug("忽略异常：_serve_forward", exc_info=True)
    finally:
        channel.close()
        if share is not None:
            share.close()
        _forward_state_path(port).unlink(missing_ok=True)
    return 0
def _start_background(host, port, token, log=None, no_hup=False,
                      socket_path=None, socks_ports=None):
    if not socket_path and _port_open(host, port):
        print("ERROR: 端口 %d 已被其他程序占用，可用 -p 换一个端口。" % port, file=sys.stderr)
        return 2

    if socket_path:
        cmd = [sys.executable, "-m", "mcta", "server", "--serve",
               "--socket", "--unix-path", socket_path]
    else:
        cmd = [sys.executable, "-m", "mcta", "server", "--serve",
               "--host", host, "-p", str(port)]
    env = dict(os.environ, **{TOKEN_ENV: token,
                              ROOT_ENV: _logical_cwd(),
                              SKIP_CONFIRM_ENV: "1"})
    remote = _CONF.get("remote_fs")
    if remote is not None:
        env.update(remote.env())
    if not token:
        env[NO_TOKEN_ENV] = "1"
    if socks_ports:
        env[SOCKS_PORTS_ENV] = "%d:%d" % socks_ports
    if no_hup:
        env[NOHUP_ENV] = "1"
        env.pop(GUARD_ENV, None)
    else:
        # 记录启动它的终端进程：终端关闭/退出后由子进程自行停止
        guard = _terminal_guard_pid()
        if guard:
            env[GUARD_ENV] = str(guard)
        else:
            env.pop(GUARD_ENV, None)

    log_fd = os.open(log, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600) if log else None
    kwargs = {
        "stdin": subprocess.DEVNULL,
        # 默认不输出日志；给了 -o 才写日志文件，同名文件直接覆盖。
        # 启动横幅包含带 token 的 URL，日志文件必须仅属主可读。
        "stdout": os.fdopen(log_fd, "wb", closefd=True) if log_fd is not None else subprocess.DEVNULL,
        "stderr": subprocess.STDOUT,
        "cwd": tempfile.gettempdir(),
        "env": env,
    }
    # Unix：让子进程忽略 SIGHUP（关闭终端时不会自动收到挂断信号）。
    # no-hup 模式下我们还要显式设置，双保险。
    if os.name != "nt":
        kwargs["preexec_fn"] = lambda: signal.signal(signal.SIGHUP, signal.SIG_IGN)

    proc = subprocess.Popen(cmd, **kwargs)
    # 父进程不再持有日志 fd；只保留子进程那一份。
    if kwargs["stdout"] is not subprocess.DEVNULL:
        kwargs["stdout"].close()

    # 远程模式子进程需要先连 SSH、探测远端 mt.server 并等待渲染隧道（最多 10 秒）
    # 才起本地 HTTP；沿用本地模式的 10 秒轮询会误判“服务未能启动”。
    remote_mode = _CONF.get("remote_fs") is not None
    pid_file = _socket_pid_path(socket_path) if socket_path else _pid_path(port)
    remote = _CONF.get("remote_fs")
    meta = {"mode": _MODE_RENDER if remote else _MODE_LOCAL,
            "token": token, "host": host}
    if remote is not None:
        meta["remote"] = remote.display
    _write_pid(pid_file, proc.pid, socket_path, meta)

    for _ in range(200 if remote_mode else 50):
        time.sleep(0.2)
        info = (_probe_socket(socket_path, token, timeout=0.5) if socket_path
                else _probe(host, port, token, timeout=0.5))
        if info:
            print("McTa 文件服务已在后台启动")
            mode_label = "远程本地渲染" if info.get("remote") else "本地文件服务"
            if socket_path:
                print("  Unix    " + str(Path(socket_path).expanduser()))
                if info.get("remote"):
                    print("  缓存    " + str(info.get("cacheRoot") or ""))
            else:
                print("  地址    " + _url(host, port, token))
                if info.get("remote"):
                    print("  缓存    " + str(info.get("cacheRoot") or ""))
                note = _listen_note(host)
                if note:
                    print(note)
            print(_banner_mode(mode_label, token))
            if info.get("remote"):
                suffix = ("（socket %s）" % info["remoteSocket"] if info.get("remoteSocket")
                          else "（socket 未启动，切换为SFTP）")
                print("  远端    " + str(info.get("remoteHost") or "") + suffix)
                print("  目录    " + str(info.get("remoteRoot") or ""))
            else:
                print("  目录    " + info["root"])
            if socks_ports:
                print("  SOCKS5  远端 %d → 本地 %d（出口本地网络）" % socks_ports)
            if socket_path and token:
                print("  token值  " + token)
            print("  进程    %d" % proc.pid)
            # 端口模式用 -S -p 精确停止本实例；Unix socket 用 -S -c 停止全部 -c 服务。
            stop_hint = ("mt.server -S -p %d" % port) if not socket_path else (
                "mt.server -S -c（会一并停止本用户全部 -c 服务）")
            print("  停止    " + stop_hint + (
                "（--no-hup：关闭启动终端不影响服务，只能手动终止）" if no_hup else ""))
            print("  日志    " + (str(log) if log else "未输出（加 -o 可开启）"))
            return 0

    if log:
        print("ERROR: 服务未能启动，请查看日志：" + str(log), file=sys.stderr)
    else:
        print("ERROR: 服务未能启动（未输出日志，可用 -o 查看详细输出）。", file=sys.stderr)
    return 2


def _port_open(host, port):
    target = _shown_host(host)
    try:
        family, _, _, _, sockaddr = socket.getaddrinfo(target, port, type=socket.SOCK_STREAM)[0]
    except OSError:
        return False
    with socket.socket(family, socket.SOCK_STREAM) as sock:
        sock.settimeout(0.2)
        return sock.connect_ex(sockaddr) == 0


def _pid_alive(pid):
    if pid <= 0:
        return False
    if os.name == "nt":
        out = subprocess.run(["tasklist", "/FI", "PID eq %d" % pid],
                             stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
        return str(pid).encode() in out.stdout
    try:
        os.kill(pid, 0)
    except OSError:
        return False
    return True


def _pid_is_server(pid):
    """尽量确认该 PID 仍是 mt.server，避免误杀被复用的 PID。"""
    try:
        raw = Path("/proc/%d/cmdline" % pid).read_bytes()
    except OSError:
        return True         # 无法确认时按原样处理
    if b"mcta.server" in raw or b"mt.server" in raw:
        return True
    args = raw.split(b"\0")
    try:
        idx = args.index(b"-m")
    except ValueError:
        return False
    return len(args) > idx + 2 and args[idx + 1] == b"mcta" and args[idx + 2] == b"server"


def _terminate_pid(pid):
    try:
        if os.name == "nt":
            subprocess.run(["taskkill", "/PID", str(pid), "/T", "/F"],
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        else:
            os.kill(pid, signal.SIGTERM)
        return True
    except OSError:
        return False


def _stop_existing(port):
    """启动前停掉同一端口上已在运行的 mt.server。"""
    # 残留的转发状态文件含旧 token，必须清掉，否则新服务的 token 无法匹配。
    try:
        _forward_state_path(port).unlink(missing_ok=True)
    except OSError:
        logger.debug("忽略异常：_stop_existing", exc_info=True)
    path = _pid_path(port)
    if not path.exists():
        return False
    try:
        pid, _sock, _meta = _read_pid(path)
    except (OSError, ValueError):
        path.unlink(missing_ok=True)
        return False
    if pid == os.getpid():      # 后台启动的子进程不要停掉自己
        return False
    if not _pid_alive(pid) or not _pid_is_server(pid):
        print("清理过期的 PID 记录（端口 %d，进程 %d 已不存在）。" % (port, pid))
        path.unlink(missing_ok=True)
        return False

    print("检测到端口 %d 上已有 mt.server（进程 %d），先停止它..." % (port, pid))
    if _terminate_pid(pid):
        for _ in range(40):
            time.sleep(0.1)
            if not _port_open("127.0.0.1", port):
                break
    path.unlink(missing_ok=True)
    return True


def _cleanup_stopped_socket(sock_path):
    """服务停止后清掉 socket 文件/标记；仍在监听时不动，避免误删新服务。"""
    if not sock_path:
        return
    try:
        if not _unixsock.in_use(sock_path):
            _unixsock.unlink(sock_path)
    except OSError:
        logger.debug("忽略异常：_cleanup_stopped_socket", exc_info=True)


def _stop_pidfile(path, port):
    """终止一条 PID 记录对应的后台服务；返回 (找到记录, 返回码)。"""
    if not path.exists():
        return False, 0
    pid, _sock, _meta = _read_pid(path)
    if not pid:
        path.unlink(missing_ok=True)
        print("PID 文件损坏，已删除。")
        return True, 2
    if not _pid_alive(pid) or not _pid_is_server(pid):
        path.unlink(missing_ok=True)
        _cleanup_stopped_socket(_sock)
        if port is None:
            print("Unix socket 上的服务已不在运行（进程 %d），已清理记录。" % pid)
        else:
            print("端口 %d 上的服务已不在运行（进程 %d），已清理记录。" % (port, pid))
        return True, 0
    if not _terminate_pid(pid):
        print("停止失败：进程 %d 无法终止。" % pid, file=sys.stderr)
        return True, 1
    path.unlink(missing_ok=True)
    _cleanup_stopped_socket(_sock)
    if port is None:
        print("已停止 Unix socket 上的服务（进程 %d）。" % pid)
    else:
        print("已停止端口 %d 上的服务（进程 %d）。" % (port, pid))
    return True, 0


def _socket_pidfiles():
    return sorted(_state_dir().glob("sock-*.pid"))


def _stop_targets(port=None, all_ports=False, all_sockets=False, socket_path=None):
    """按停止范围处理后台服务记录，返回 (是否有记录, 返回码)。

    all_ports   ：本用户所有端口上的服务（-S --all）
    port        ：只停止该端口上的服务（-S -p N）
    all_sockets ：全部 -c Unix socket 服务（-S、-S -c）
    socket_path ：只停止该 socket 路径上的服务（-S -u PATH）
    """
    found, code = False, 0
    if all_ports:
        for path in sorted(_state_dir().glob("server-*.pid")):
            try:
                p = int(path.stem.split("-", 1)[1])
            except (IndexError, ValueError):
                continue
            f, c = _stop_pidfile(path, p)
            found = found or f
            code = max(code, c)
    elif port is not None:
        f, c = _stop_pidfile(_pid_path(port), port)
        found = found or f
        code = max(code, c)
    if socket_path is not None:
        f, c = _stop_pidfile(_socket_pid_path(socket_path), None)
        found = found or f
        code = max(code, c)
    elif all_sockets:
        for path in _socket_pidfiles():
            f, c = _stop_pidfile(path, None)
            found = found or f
            code = max(code, c)
    return found, code


def _stop(port=None, all_ports=False, all_sockets=False, socket_path=None):
    """-S：停止后台服务。

    -S          停止 9068 端口与全部 -c Unix socket 服务；
    -S -p N     只停止 N 端口上的服务；
    -S -c       只停止全部 -c Unix socket 服务；
    -S -u PATH  只停止该 socket 路径上的服务。
    """
    found, code = _stop_targets(port, all_ports, all_sockets, socket_path)
    if not found:
        print("没有找到 mt.server 的后台服务记录。")
        return 2
    return code


def _disp_width(text):
    """终端显示宽度（中文占两列）。"""
    return sum(2 if unicodedata.east_asian_width(ch) in ("W", "F") else 1
               for ch in str(text))


def _pad(text, width):
    """按终端显示宽度左对齐补空格，用于 -l/--list-status 表格对齐。"""
    text = str(text)
    return text + " " * max(0, width - _disp_width(text))


def _server_records():
    """遍历本用户 PID 记录，返回 [(标识, 进程号, 是否存活, 是否 socket, 元信息)]。"""
    records = []
    for path in _state_dir().glob("server-*.pid"):
        try:
            port = int(path.stem.split("-", 1)[1])
        except (IndexError, ValueError):
            continue
        pid, _sock, meta = _read_pid(path)
        records.append((port, pid,
                        bool(pid) and _pid_alive(pid) and _pid_is_server(pid),
                        False, meta))
    for path in _socket_pidfiles():
        pid, sock, meta = _read_pid(path)
        records.append((sock or path.stem, pid,
                        bool(pid) and _pid_alive(pid) and _pid_is_server(pid),
                        True, meta))
    records.sort(key=lambda r: (r[3], str(r[0])))
    return records


def _web_connections(target, alive, is_socket, meta):
    """询问运行中的服务当前网页连接数；探测失败返回「—」。"""
    if not alive:
        return "—"
    token = str(meta.get("token") or "")
    if is_socket:
        info = _probe_socket(str(target), token, timeout=0.4)
    else:
        try:
            port = int(target)
        except (TypeError, ValueError):
            return "—"
        info = _probe(_shown_host(str(meta.get("host") or DEFAULT_HOST)),
                      port, token, timeout=0.4)
    if not info:
        return "—"
    count = info.get("connections")
    if isinstance(count, bool):
        return "—"
    if isinstance(count, int) and count >= 0:
        return str(count)
    if isinstance(count, str) and count.isdigit():
        return count
    return "—"


def _status():
    """列出本用户所有 mt.server 服务（端口与 Unix socket）及运行模式、网页连接数。"""
    records = _server_records()
    if not records:
        print("当前用户没有 mt.server 的后台服务记录。")
        return 0
    headers = ("服务", "进程", "状态", "网页连接数")
    rows = []
    running = 0
    for target, pid, alive, is_socket, meta in records:
        if alive:
            running += 1
            state = "运行中"
        else:
            state = "已退出（记录过期）"
        if is_socket:
            shown = "socket " + Path(str(target)).name
        else:
            shown = "端口 %d" % target
        mode = str(meta.get("mode") or (_MODE_SOCKET if is_socket else _MODE_LOCAL))
        if mode == _MODE_RENDER and meta.get("remote"):
            mode += " " + str(meta["remote"])
        shown += " · " + mode
        conn = _web_connections(target, alive, is_socket, meta)
        rows.append((shown, pid if pid else "-", state, conn))

    widths = [max([_disp_width(h)] + [_disp_width(row[i]) for row in rows])
              for i, h in enumerate(headers)]

    def _line(cells):
        return "  ".join(_pad(cell, w) for cell, w in zip(cells, widths)).rstrip()

    print(_line(headers))
    for row in rows:
        print(_line(row))
    print("共 %d 个服务记录，其中 %d 个运行中。" % (len(records), running))
    return 0


def _stop_all():
    """-S --all：停止本用户所有端口与 Unix socket 上的 mt.server。"""
    found, code = _stop_targets(all_ports=True, all_sockets=True)
    if not found:
        print("当前用户没有 mt.server 的后台服务记录。")
    return code

def _confirm_risk(message):
    """危险启动选项的确认：必须在终端输入 yes 或 YES。"""
    out, _err = _term_streams()
    print("WARNING: " + message, file=out, flush=True)
    try:
        print("确认继续请输入 yes 或 YES：", file=out, end="", flush=True)
        ans = input().strip()
    except (EOFError, KeyboardInterrupt):
        print("\n已取消启动。", file=out, flush=True)
        return False
    if ans.lower() == "yes":
        return True
    print("输入不是 yes/YES，已取消启动。", file=out, flush=True)
    return False


class _PasswordTimeout(Exception):
    """SSH 密码输入超时。"""


class _PasswordAbort(Exception):
    """SSH 密码输入时按下 Ctrl+Z。"""


def _read_ssh_password(prompt, timeout=90):
    """读取 SSH 密码：90 秒未输入超时，Ctrl+Z 结束进程。

    getpass 不回显；信号处理器只在密码提示期间生效，读完即恢复，
    不影响服务启动后的正常作业控制。Windows 无 SIGALRM/SIGTSTP，
    退化为普通 getpass。
    """
    if not hasattr(signal, "SIGALRM") or not hasattr(signal, "SIGTSTP"):
        return getpass.getpass(prompt, stream=_term_streams()[1])

    def on_alarm(_signum, _frame):
        raise _PasswordTimeout()

    def on_tstp(_signum, _frame):
        raise _PasswordAbort()

    old_alarm = signal.signal(signal.SIGALRM, on_alarm)
    old_tstp = signal.signal(signal.SIGTSTP, on_tstp)
    try:
        signal.alarm(int(timeout))
        return getpass.getpass(prompt, stream=_term_streams()[1])
    finally:
        signal.alarm(0)
        signal.signal(signal.SIGALRM, old_alarm)
        signal.signal(signal.SIGTSTP, old_tstp)


def main(argv=None):
    parser = argparse.ArgumentParser(
        prog="mt.server",
        description="Local file server: browse directories, edit text, view images, and provide an SSH-grade terminal.",
        formatter_class=_ShortHelpFormatter,
        add_help=False,
        allow_abbrev=False,
    )
    g_local = parser.add_argument_group("Local service")
    g_remote = parser.add_argument_group("Remote access and forwarding")
    g_sec = parser.add_argument_group("Access control")
    g_ctl = parser.add_argument_group("Service control and advanced")

    parser.add_argument("-h", "-H", "--help", action="help",
                        help="show this help message and exit")
    parser.add_argument("-v", "-V", "--version", action="version",
                        version=version_string())
    g_local.add_argument("-p", "--port", type=int, default=None,
                          help="listening port, default %d; in remote forwarding mode, the local forwarding port" % DEFAULT_PORT)
    g_local.add_argument("-c", "--socket", action="store_true",
                          help="enable Unix socket: mutually exclusive with -p; with -R enable forwarding; with -S stop all -c servers")
    g_local.add_argument('-u', '--unix-path', nargs="?", const="", default=None,
                          metavar="FILE",
                          help="Unix socket filename; on Windows the directory prefix is ignored; with -S stop that server")
    g_local.add_argument('-f', '--foreground', action="store_true",
                        help="run in foreground (serve in the current terminal instead of detaching)")
    g_local.add_argument('-o', '--log-file', nargs="?", const="", default=None, metavar="FILE",
                        help="log file (disabled by default); with -f interactive prompts stay on the terminal while startup/errors go to the log")
    g_local.add_argument("-d", "--home", default=None, metavar="PATH",
                        help="working directory in local mode (default current directory); server directory in remote mode")
    g_remote.add_argument("-R", "--ssh", nargs="+", default=None,
                        metavar=("u@h", ""),
                        help=("remote mode; with -P/--remote-port or -c, forward the remote web service back to a local port"))
    g_remote.add_argument('-i', '--identity', default=None, metavar="KEY",
                        help="with -R: specify an SSH private key file; default: ssh-agent and keys under ~/.ssh")
    g_remote.add_argument('-P', '--remote-port', nargs="?", type=int,
                        const=DEFAULT_REMOTE_PORT, default=None, metavar="N",
                        help="with -R: forward a remote port back to local; default %d; "
                             "the remote side listens on loopback only and enables token auth by default" % DEFAULT_REMOTE_PORT)
    g_remote.add_argument('-D', '--socks', nargs="*", default=None,
                        metavar=("", ""),
                        help="with -R: share local network with the remote host; optional remote and local ports (default remote %d, local %d)"
                             % (DEFAULT_SOCKS_REMOTE_PORT, DEFAULT_SOCKS_LOCAL_PORT))
    g_sec.add_argument("-N", "--no-token", action="store_true",
                        help="disable token authentication (requires typing yes to confirm); access by address and port directly")
    g_sec.add_argument("-L", "--host", default=DEFAULT_HOST, metavar="HOST",
                        help="listening address, default 127.0.0.1; external binding (e.g. 0.0.0.0) requires typing yes to confirm")
    g_sec.add_argument("-Y", "--yes", action="store_true",
                        help="skip confirmation for unsafe startup options (with -L non-loopback address or -N/--no-token)")
    g_ctl.add_argument("-l", "--list-status", action="store_true",
                        help="list all mt.server services of the current user, with mode and web connection count")
    g_ctl.add_argument("-S", "--stop", action="store_true",
                        help=("stop background servers: with -p stop only that port; without -p stop port %d and all -c servers"
                              % DEFAULT_PORT))
    g_ctl.add_argument("--all", action="store_true",
                        help="with -S: stop all mt.server instances of this user on any port or Unix socket")
    g_ctl.add_argument("--no-hup", action="store_true",
                        help="ignore SIGHUP and stay alive after terminal exit; terminate with -S (-S -p / -S -c) or -S --all")
    g_ctl.add_argument("--serve", action="store_true",
                        help=argparse.SUPPRESS)
    g_ctl.add_argument("--serve-forward", action="store_true",
                        help=argparse.SUPPRESS)
    args = parser.parse_args(argv)
    _purge_stale_forward_states()

    if args.serve:
        # 后台子进程入口：由 _start_background 传入 token/root 等环境变量，
        # 直接启动 HTTP 服务（不再走交互确认与转发通道）。
        token = ("" if os.environ.get(NO_TOKEN_ENV) == "1"
                 else (os.environ.get(TOKEN_ENV) or ""))
        socket_path = None
        if args.socket or args.unix_path is not None:
            socket_path = str(Path(args.unix_path or _socket_spec("", _local_dir_ok)).expanduser().resolve())
        return _serve(args.host or DEFAULT_HOST, args.port or DEFAULT_PORT,
                      token, socket_path=socket_path)
    if args.serve_forward:
        return _serve_forward(args.port or DEFAULT_PORT)

    if args.list_status:
        return _status()
    if args.all and not args.stop:
        print("ERROR: --all 只能与 -S/--stop 一起使用。", file=sys.stderr)
        return 2
    port_explicit = args.port is not None
    if args.port is None:
        args.port = DEFAULT_PORT
    if not 0 < args.port < 65536:
        print("ERROR: 端口需在 1–65535 之间。", file=sys.stderr)
        return 2
    use_socket = bool(args.socket or args.unix_path is not None)
    forward_mode = ""
    if args.remote_port is not None:
        if not args.ssh:
            print("ERROR: -P/--remote-port 必须配合 -R 使用。", file=sys.stderr)
            return 2
        if use_socket:
            print("ERROR: -P/--remote-port 与 --socket/--unix-path 不能同时使用（均需 -R）。",
                  file=sys.stderr)
            return 2
        if not 0 < args.remote_port < 65536:
            print("ERROR: -P/--remote-port 的远端端口需在 1–65535 之间。", file=sys.stderr)
            return 2
        forward_mode = "tcp"
    elif args.ssh and use_socket:
        forward_mode = "unix"
    # 本机 socket 路径：-c 或 -u 都会启用；-u 为空表示用默认路径。
    local_socket = None
    if use_socket and not forward_mode:
        local_socket = str(Path(_socket_spec(args.unix_path, _local_dir_ok)).expanduser().resolve())
    socks_ports = None
    if args.socks is not None:
        if not args.ssh:
            print("ERROR: -D requires -R.", file=sys.stderr)
            return 2
        if len(args.socks) > 2:
            print("ERROR: -D accepts at most two ports (remote, local).", file=sys.stderr)
            return 2
        values = []
        for item in args.socks:
            value = int(item) if str(item).isdigit() else 0
            if not 0 < value < 65536:
                print("ERROR: -D port must be in 1-65535: %s" % item, file=sys.stderr)
                return 2
            values.append(value)
        if not values:
            rport = DEFAULT_SOCKS_REMOTE_PORT
            lport = DEFAULT_SOCKS_LOCAL_PORT
        elif len(values) == 1:
            rport = lport = values[0]
        else:
            rport, lport = values
        if forward_mode == "tcp" and rport == args.remote_port:
            print("ERROR: -D 的远端端口 %d 与 -P/--remote-port 冲突。" % rport, file=sys.stderr)
            return 2
        if lport == args.port:
            print("ERROR: -D 的本地端口 %d 与网页端口 -p 冲突。" % lport,
                  file=sys.stderr)
            return 2
        socks_ports = (rport, lport)
    if args.identity and not args.ssh and not os.environ.get(SSH_SPEC_ENV):
        print("ERROR: -i/--identity 必须配合 -R 使用。", file=sys.stderr)
        return 2
    identity = ""
    if args.identity:
        key_path = Path(args.identity).expanduser()
        if not key_path.is_file():
            print("ERROR: SSH 私钥不存在：%s" % key_path, file=sys.stderr)
            return 2
        identity = str(key_path.resolve())
        try:
            if os.name != "nt" and key_path.stat().st_mode & 0o077:
                print("WARNING: 私钥 %s 权限过宽，建议 chmod 600。" % key_path,
                      file=sys.stderr)
        except OSError:
            logger.debug("忽略异常：main", exc_info=True)
    no_token = args.no_token or os.environ.get(NO_TOKEN_ENV) == "1"
    if not args.ssh and use_socket and port_explicit:
        if args.stop:
            print("ERROR: -S 不能同时指定 -p 与 -u/--unix-path；"
                  "请分别使用 -S -p <端口> 或 -S -c。", file=sys.stderr)
            return 2
        print("ERROR: 本地模式下 --socket/--unix-path 与 -p 互斥。", file=sys.stderr)
        return 2
    if args.stop:
        if args.all:
            return _stop_all()
        if port_explicit:
            return _stop(port=args.port)
        if args.unix_path is not None:
            return _stop(socket_path=_socket_spec(args.unix_path, None))
        if args.socket:
            return _stop(all_sockets=True)
        return _stop(port=DEFAULT_PORT, all_sockets=True)

    _guard_startup(args.port, allow_orphan=args.foreground or args.no_hup)

    # -f -o：错误写日志；启动横幅和需要交互的提示仍显示在终端。
    if args.foreground and args.log_file is not None:
        if _redirect_output_to_log(args.log_file, args.port) is None:
            return 2

    # 远程模式：先非交互探测，再连接 SSH/SFTP；-d 是服务器路径，无效则回退 SSH 默认目录。
    remote_fs = None
    ssh_password = None
    if args.ssh and not os.environ.get(SSH_SPEC_ENV):
        try:
            spec = parse_ssh_spec(args.ssh)
            if identity:
                spec["identity"] = identity
        except RemoteError as exc:
            print("ERROR: %s" % exc, file=sys.stderr)
            return 2
        if args.port != DEFAULT_PORT:
            print("WARNING: -p 设置的是 mt.server 网页端口；SSH 端口请写在 -R 中，"
                  "例如 -R user@host:2222。", file=sys.stderr)
        try:
            status = check_ssh(spec, verbose=True)
        except RemoteError as exc:
            print("ERROR: SSH 服务器不可用：%s" % exc, file=sys.stderr)
            if not port_explicit and len(args.ssh) >= 3:
                print("提示：-R 后的数字是 SSH 端口；本地网页端口请用 -p N 指定。",
                      file=sys.stderr)
            return 2

        if status["password_required"]:
            if not sys.stdin.isatty():
                print("ERROR: %s 需要密码认证；请在交互终端运行，"
                      "密码不会写入命令行或日志。" % spec["display"], file=sys.stderr)
                return 2
            # 无可用密钥或密钥认证失败时直接进入密码输入，不再询问 y/N；
            # -Y/--yes 只用于其它危险选项确认，不跳过密码输入。
            print("密码认证需在当前终端输入，自动改用前台运行（-f）。",
                  file=_term_streams()[0], flush=True)
            args.foreground = True
            try:
                password = _read_ssh_password("%s 的 SSH 密码：" % spec["display"],
                                              timeout=90)
            except _PasswordTimeout:
                print("\n密码输入超时（90 秒），已结束。", file=sys.stderr)
                return 3
            except _PasswordAbort:
                print("\n检测到 Ctrl+Z，已结束。", file=sys.stderr)
                return 3
            except (EOFError, KeyboardInterrupt):
                print("\n已取消启动。", file=sys.stderr)
                return 3
            try:
                ssh_password = password
                remote_fs = RemoteFS(spec, password=password, prompt=False, verbose=True)
                remote_ssh = RemoteSSH(spec, password=password, prompt=False, verbose=True)
            except RemoteError as exc:
                print("ERROR: %s" % exc, file=sys.stderr)
                return 2
        else:
            try:
                # 复用预检连接做文件 SFTP；终端另开一条 SSH，避免传输阻塞 shell。
                remote_fs = RemoteFS(spec, prompt=False, verbose=False,
                                     client=status["client"], auth=status["auth"])
                remote_ssh = RemoteSSH(spec, prompt=False, verbose=False)
            except RemoteError as exc:
                try:
                    status["client"].close()
                except Exception:
                    logger.debug("忽略异常：main", exc_info=True)
                print("ERROR: %s" % exc, file=sys.stderr)
                return 2

        if args.home and not remote_fs.set_root(args.home):
            print("WARNING: 远程路径 %s 无效或不是目录，使用 SSH 默认目录 %s。"
                  % (args.home, remote_fs.default_root), file=sys.stderr)
        remote_ssh.root = remote_fs.root
        _CONF["remote_fs"] = remote_fs
        _CONF["remote_ssh"] = remote_ssh
        _CONF["start"] = str(remote_fs.root_local)
        _CONF["ssh_password"] = ssh_password
        _CONF["socks_ports"] = socks_ports

    if forward_mode:
        # -R -c / -R -P 都直接在函数内返回，不会走到后面的危险选项确认。
        # -N 关闭鉴权的风险与本地模式相同，这里统一确认一次（-Y 可跳过）。
        if (no_token and os.environ.get(SKIP_CONFIRM_ENV) != "1"
                and not args.yes):
            if not _confirm_risk("已启用 -N/--no-token（不校验 token）：任何能访问该端口的人都能读写文件并执行命令。"):
                return 3
        remote_socket = None
        if forward_mode == "unix":
            remote_socket = _socket_spec(args.unix_path,
                                         lambda d: _remote_dir_ok(remote_fs, d))
            # 只有无该路径或该 socket 未被监听时才允许启动。
            if _remote_socket_in_use(remote_fs, remote_socket):
                print("ERROR: 远端 Unix socket %s 正在被使用，请换一个路径或先停止该服务。"
                      % remote_socket, file=sys.stderr)
                try:
                    remote_fs.close(); remote_ssh.close()
                except Exception:
                    logger.debug("忽略异常：main", exc_info=True)
                return 2
        if not args.foreground and not ssh_password:
            _conf = {
                "ssh": spec["spec"],
                "identity": spec.get("identity", ""),
                "server_cmd": [],
                "mode": forward_mode,
                "remote_port": args.remote_port,
                "socket_path": remote_socket,
                "directory": remote_fs.root,
                "home": remote_fs.remote_home(),
                "no_token": bool(no_token),
                "socks_ports": list(socks_ports) if socks_ports else [],
            }
            info = remote_fs.detect_remote_server()
            if not info:
                reason = getattr(remote_fs, "_render_error", "") or "未找到 mt.server"
                print("ERROR: 远端未安装可用的 mt.server：%s" % reason, file=sys.stderr)
                return 2
            _conf["server_cmd"] = info[0]
            try:
                remote_fs.close(); remote_ssh.close()
            except Exception:
                logger.debug("忽略异常：main", exc_info=True)
            return _start_forward_background(_conf, args.port,
                                             log=_resolve_log(args.log_file, args.port),
                                             no_hup=args.no_hup)

        info = remote_fs.detect_remote_server()
        if not info:
            reason = getattr(remote_fs, "_render_error", "") or "未找到 mt.server"
            print("ERROR: 远端未安装可用的 mt.server：%s" % reason, file=sys.stderr)
            return 2
        server_cmd, _version = info
        channel = RemoteForwardChannel(
            spec, server_cmd, forward_mode, args.port,
            remote_port=args.remote_port,
            socket_path=remote_socket,
            directory=remote_fs.root, password=ssh_password,
            no_token=bool(no_token),
            home=remote_fs.remote_home())
        if not channel.start():
            print("ERROR: %s" % channel.error, file=sys.stderr)
            return 2
        if socks_ports:
            share = SocksShare(spec, socks_ports[0], socks_ports[1],
                               password=ssh_password, client=remote_fs.client,
                               verbose=False)
            if not share.start():
                print("ERROR: SOCKS5 共享失败：%s" % share.error, file=sys.stderr)
                channel.close()
                return 2
            _CONF["socks_share"] = share
        if not args.no_hup:
            # 前台转发的 ssh 使用独立 session，终端关闭收不到 SIGHUP；
            # 显式监视启动终端，退出后关闭通道，远端进程随 SSH 会话一起结束。
            _start_terminal_watch(stop=channel.close,
                                  guard_pid=_terminal_guard_pid())
        # 转发模式不再需要 SFTP/终端连接，关闭以免空转。
        try:
            remote_fs.close()
            remote_ssh.close()
        except Exception:
            logger.debug("忽略异常：main", exc_info=True)
        out, _err = _term_streams()
        print("McTa 远程转发服务", file=out, flush=True)
        print("  地址    " + channel.url, file=out, flush=True)
        print("  远端    %s%s" % (spec["display"], _remote_suffix(
            forward_mode, args.remote_port, channel.remote_socket)),
            file=out, flush=True)
        print("  模式    %s" % ("TCP 端口转发（token %s）" % ("关闭" if no_token else "启用")
                                if forward_mode == "tcp"
                                else "Unix socket 转发（token %s）" % ("关闭" if no_token else "远端生成")),
              file=out, flush=True)
        print("  目录    " + channel.directory, file=out, flush=True)
        if socks_ports:
            print("  SOCKS5  远端 %d → 本地 %d（出口本地网络）" % socks_ports,
                  file=out, flush=True)
        print("  停止    Ctrl+C；远端进程随 SSH 会话一起结束", file=out, flush=True)
        print("", file=out, flush=True)
        try:
            while channel.ready and channel.proc is not None and channel.proc.poll() is None:
                time.sleep(0.5)
        except KeyboardInterrupt:
            print("\n已停止", file=out, flush=True)
        finally:
            channel.close()
            _close_remote_resources()
        return 0

    # 本地运行目录：-d 指定或默认当前目录，必须是存在的目录
    if remote_fs is None and args.home is not None:
        # 保留 -d 路径中的软链接形态（如 ~/cal/HaoXiaodong），不 resolve 成
        # /mnt/d/...；否则终端与页面顶端显示的路径不一致。
        target = _logical_abspath(args.home)
        if not target.exists():
            print("ERROR: 目录不存在：%s" % target, file=sys.stderr)
            return 2
        if not target.is_dir():
            print("ERROR: 路径不是目录：%s" % target, file=sys.stderr)
            return 2
        try:
            os.chdir(str(target))
            os.environ["PWD"] = str(target)
            _CONF["start"] = str(target)
        except OSError as exc:
            print("ERROR: 无法进入目录 %s：%s" % (target, exc), file=sys.stderr)
            return 2

    # 危险选项确认：-L 非回环地址、-N 无鉴权各确认一次，同时使用则需输入两次。
    # -Y/--yes 可跳过所有输入确认，适合脚本化或 CI 场景。
    # 后台子进程（--serve）由父进程拉起，这里跳过，避免重复询问。
    if os.environ.get(SKIP_CONFIRM_ENV) != "1" and not args.yes:
        if not forward_mode and not use_socket and not _is_loopback(args.host):
            if not _confirm_risk("已绑定 %s（非回环地址）：能访问该端口的人都可以读写文件并执行命令。"
                                 % args.host):
                return 3
        if no_token:
            if not _confirm_risk("已启用 -N/--no-token（不校验 token）：任何能访问该端口的人都能读写文件并执行命令。"):
                return 3

    if remote_fs is not None and not forward_mode:
        warning = cache_size_warning()
        if warning:
            print("WARNING: " + warning, file=_term_streams()[1], flush=True)

    token = "" if no_token else (os.environ.get(TOKEN_ENV) or secrets.token_urlsafe(24))

    if local_socket:
        if _socket_in_use(local_socket):
            print("ERROR: Unix socket %s 正在被使用，请换一个路径或先停止该服务。"
                  % local_socket, file=sys.stderr)
            return 2
    else:
        _stop_existing(args.port)

    try:
        return _serve(args.host, args.port, token, socket_path=local_socket) if args.foreground \
            else _start_background(args.host, args.port, token,
                                   log=_resolve_log(args.log_file, args.port),
                                   no_hup=args.no_hup, socket_path=local_socket,
                                   socks_ports=socks_ports)
    except OSError as exc:
        if local_socket:
            print("ERROR: 无法监听 Unix socket %s（%s）" % (local_socket, exc),
                  file=sys.stderr)
        else:
            print("ERROR: 无法监听 %s:%d（%s）" % (args.host, args.port, exc),
                  file=sys.stderr)
        return 2

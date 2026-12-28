"""按需获取 uMLIP 模型权重：MatterSim 走微软官方源 / GitCode 镜像，DPA 走 dp pretrained。

* MatterSim：默认官方源为微软仓库 ``https://github.com/microsoft/mattersim``
  的 ``pretrained_models/`` 目录；同时与 GitCode 镜像
  ``https://gitcode.com/gh_mirrors/ma/mattersim/tree/main/pretrained_models``
  做一次短时速度比较，镜像更快时自动改从镜像下载，失败则回退官方。
  缓存到 ``~/.cache/mcta/seek/models/``（与 ``config.CACHE_ROOT`` 一致），
  并同步到 MatterSim 原生缓存目录。
  ``MT_MODEL_REPO`` 无默认值，仅在显式设置时覆盖 MatterSim 来源（本地路径或镜像 URL）。
  可用 ``MT_MODEL_SOURCE=official|mirror|auto`` 强制指定，默认 ``auto``。
* DPA3 / DPA4：通过 ``dp pretrained download <MODEL>`` 获取（HuggingFace /
  hf-mirror / ModelScope 三源 + SHA256 校验），缓存由 deepmd-kit 管理在
  ``~/.cache/deepmd/pretrained/models/``。

设计要点：
* 只在本地文件缺失时下载；已有文件绝不覆盖。
* 官方源优先 curl 直连 raw.githubusercontent.com（绕过 302 跳转），
  带重试与 ``-C -`` 断点续传；失败时回退 git sparse checkout 与 urllib 直链。
* GitCode 镜像的大文件 raw 直链不支持预览，使用 git sparse checkout 拉取。
* 测速结果与失败状态在单进程内存及短时效磁盘标记中共享，避免多进程 worker
  反复测速/重试；DPA 下载额外用 ``fcntl.flock`` 跨进程串行化。
* 下载超时 / 无网络时打印明确提示（含手动下载指引），不静默失败。
"""
from __future__ import annotations
import logging

logger = logging.getLogger(__name__)


import contextlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import urllib.parse
import urllib.request
from pathlib import Path

try:
    import fcntl
except ImportError:  # noqa: BLE001  Windows
    fcntl = None

OFFICIAL_REPO = "https://github.com/microsoft/mattersim"
OFFICIAL_SUBDIR = "pretrained_models"
MIRROR_REPO = "https://gitcode.com/gh_mirrors/ma/mattersim"
MIRROR_SUBDIR = "pretrained_models"
REPO_ENV = "MT_MODEL_REPO"                 # 无默认值，仅显式设置时覆盖 MatterSim 源
SOURCE_ENV = "MT_MODEL_SOURCE"             # auto | official | mirror
PROBE_ENV = "MT_MODEL_SPEED_PROBE"         # 秒（单源测速上限）
TIMEOUT_ENV = "MT_MODEL_FETCH_TIMEOUT"     # 秒（单次 curl 下载总超时）
BRANCH_ENV = "MT_MODEL_REPO_BRANCH"        # 镜像仓库的 raw 分支
CURL_ATTEMPTS = 6                          # curl 重试次数（配合 -C - 续传）
FAIL_CACHE_TTL = 180.0                     # 秒：失败缓存有效期
SPEED_CACHE_TTL = 600.0                    # 秒：测速结果有效期
PROBE_BYTES = 2 * 1024 * 1024              # 官方源探测下载前缀大小

# MatterSim 逻辑名 -> (仓库内文件名, 期望大小下限字节)
# 大小下限用于识别“下载到的是 HTML 错误页 / LFS 指针”而非真实权重。
KNOWN_FILES = {
    "mattersim-v1.0.0-1M": ("mattersim-v1.0.0-1M.pth", 1_000_000),
    "mattersim-v1.0.0-5M": ("mattersim-v1.0.0-5M.pth", 10_000_000),
}

# DPA 预训练模型（dp pretrained download）相关常量
DP_TIMEOUT_ENV = "MT_DPA_DOWNLOAD_TIMEOUT"
DP_HEAD_ENV = "MT_DPA_HEAD"
DP_DEFAULT_HEAD = "Domains_Alloy"
DP_MIN_SIZE = 1_000_000
FALLBACK_MODELS = (
    "DPA-2.4-7M",
    "DPA-3.1-3M",
    "DPA-3.2-5M",
    "DPA-3.3-1M",
    "DPA3-Omol-Large",
    "DPA4-Air-OMat24-v20260805",
    "DPA4-Mini-OMat24-v20260805",
    "DPA4-Nano-OMat24-v20260805",
    "DPA4-Neo-OMat24-v20260805",
    "DPA4-Plus-OMat24-v20260805",
)

_LOCK = threading.Lock()
_DP_LOCK = threading.Lock()
_FAILED: dict[str, float] = {}   # logical_name -> 失败时间戳（单进程内存缓存）
_DP_FAILED: dict[str, float] = {}
_WARNED: set[str] = set()
_DP_WARNED: set[str] = set()


def _branch() -> str:
    return os.environ.get(BRANCH_ENV, "main").strip() or "main"


def _repo_url() -> str:
    """返回 ``MT_MODEL_REPO`` 显式覆盖值；未设置时返回空串。"""
    return os.environ.get(REPO_ENV, "").strip()


def _remote_parts(source: str | None = None) -> tuple[str, str]:
    """返回 (仓库地址, 仓库内模型子目录)。

    ``source`` 为 ``official`` / ``mirror`` 时返回对应内置源；未指定且设置了
    ``MT_MODEL_REPO`` 时返回覆盖值；其余情况默认微软官方源。
    """
    override = _repo_url()
    if source in ("official", "mirror") and not override:
        return (OFFICIAL_REPO, OFFICIAL_SUBDIR) if source == "official" else (MIRROR_REPO, MIRROR_SUBDIR)
    if override:
        if "microsoft/mattersim" in override.lower():
            return override, OFFICIAL_SUBDIR
        return override, ""
    return OFFICIAL_REPO, OFFICIAL_SUBDIR


def _timeout() -> int:
    """单次下载总超时（默认 120 秒）。"""
    try:
        return max(30, int(os.environ.get(TIMEOUT_ENV, "120")))
    except ValueError:
        return 120


def _raw_url(filename: str, source: str | None = None) -> str | None:
    """返回适合 curl 直连的原始文件 URL（绕过 github.com 的 302 跳转）。"""
    repo, subdir = _remote_parts(source)
    parsed = urllib.parse.urlparse(repo)
    if not parsed.scheme or parsed.scheme == "file":
        return None
    name = f"{subdir}/{filename}" if subdir else filename
    base = repo.replace(".git", "").rstrip("/")
    if parsed.netloc.lower() in ("github.com", "www.github.com"):
        parts = parsed.path.strip("/").replace(".git", "").split("/")
        if len(parts) >= 2:
            return f"https://raw.githubusercontent.com/{parts[0]}/{parts[1]}/{_branch()}/{name}"
    return f"{base}/raw/{_branch()}/{name}"


def _cache_dir() -> Path:
    try:
        from mcta.seek.config import CACHE_ROOT
        root = Path(CACHE_ROOT)
    except Exception:  # noqa: BLE001  配置模块缺失时退回默认
        root = Path.home() / ".cache" / "mcta"
    path = root / "seek" / "models"
    path.mkdir(parents=True, exist_ok=True)
    return path


def _mattersim_native_dir() -> Path:
    """MatterSim 自带的预训练权重缓存目录。"""
    return Path.home() / ".local" / "mattersim" / "pretrained_models"


def _find_existing(logical_name: str, filename: str, min_size: int) -> Path | None:
    """在统一缓存与 mattersim 原生缓存中查找已存在的权重。"""
    for d in (_cache_dir(), _mattersim_native_dir()):
        p = d / filename
        if p.is_file() and p.stat().st_size >= min_size:
            return p
    return None


def _msg(text: str) -> None:
    """提示统一走 stderr，避免污染 stdout 的 CSV/JSON 输出。"""
    print(text, file=sys.stderr, flush=True)


def _hint(filename: str, dest: Path) -> None:
    repo, subdir = _remote_parts()
    repo = repo.replace(".git", "").rstrip("/")
    official = f"{OFFICIAL_REPO}/blob/{_branch()}/{OFFICIAL_SUBDIR}/{filename}"
    mirror = f"{MIRROR_REPO}/tree/{_branch()}/{MIRROR_SUBDIR}"
    _msg(
        f"[mcta-model] 无法自动下载 {filename}。请手动下载并放到：\n"
        f"  {dest}\n"
        f"  官方：{official}\n"
        f"  镜像：{mirror}\n"
        f"  或设置 {REPO_ENV} 指向其它镜像/本地仓库后重试。"
    )


def _failure_marker(filename: str) -> Path:
    return _cache_dir() / f".failed-{filename}"


def _is_cached_failure(logical_name: str, filename: str) -> bool:
    """单进程内存缓存；磁盘标记让 fork/spawn 的 worker 也共享失败状态。"""
    now = time.time()
    ts = _FAILED.get(logical_name)
    if ts is not None and now - ts < FAIL_CACHE_TTL:
        return True
    marker = _failure_marker(filename)
    if marker.is_file():
        try:
            mtime = marker.stat().st_mtime
            if now - mtime < FAIL_CACHE_TTL:
                _FAILED[logical_name] = mtime
                return True
            marker.unlink()
        except OSError:
            logger.debug("忽略异常：_is_cached_failure", exc_info=True)
    return False


def _mark_failure(logical_name: str, filename: str) -> None:
    _FAILED[logical_name] = time.time()
    try:
        _failure_marker(filename).write_text(str(_FAILED[logical_name]), encoding="utf-8")
    except OSError:
        logger.debug("忽略异常：_mark_failure", exc_info=True)


def _clear_failure(logical_name: str, filename: str) -> None:
    _FAILED.pop(logical_name, None)
    try:
        _failure_marker(filename).unlink(missing_ok=True)
    except OSError:
        logger.debug("忽略异常：_clear_failure", exc_info=True)


def _curl_download(filename: str, part: Path, timeout: int,
                   source: str | None = None) -> bool:
    """curl 直连 + 重试 + 断点续传（-C -）到 part。成功返回 True。"""
    url = _raw_url(filename, source)
    curl = shutil.which("curl") if url else None
    if not curl:
        return False
    for attempt in range(1, CURL_ATTEMPTS + 1):
        have = part.stat().st_size if part.is_file() else 0
        cmd = [
            curl, "-fL", "-4", "--http1.1",
            "-C", "-", "--connect-timeout", "15",
            "--speed-limit", "1024", "--speed-time", "30",
            "--max-time", str(timeout),
            "-A", "mcta-model-fetch/0.1.12",
            "-o", str(part), url,
        ]
        _msg(f"[mcta-model] curl 直连下载 {filename}（第 {attempt}/{CURL_ATTEMPTS} 次"
             + (f"，续传 {have} 字节" if have else "") + "）...")
        try:
            proc = subprocess.run(
                cmd, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE,
                text=True, timeout=timeout + 15,
            )
        except (subprocess.TimeoutExpired, OSError) as e:
            _msg(f"[mcta-model] curl 异常：{type(e).__name__}: {e}")
            continue
        if proc.returncode == 0:
            return True
        # 22 = HTTP 错误（如 404/403），33 = 不支持 Range / 续传文件异常：清掉重下
        if proc.returncode in (22, 33) and part.is_file():
            part.unlink()
        detail = (proc.stderr or "").strip().splitlines()
        _msg(f"[mcta-model] curl 失败（exit={proc.returncode}）："
             + (detail[-1] if detail else "unknown"))
    return False


def _urllib_download(filename: str, part: Path, timeout: int,
                     source: str | None = None) -> bool:
    """curl 不可用时的回退：urllib 直连，同样支持 Range 续传。"""
    url = _raw_url(filename, source)
    if not url:
        return False
    for attempt in range(1, CURL_ATTEMPTS + 1):
        have = part.stat().st_size if part.is_file() else 0
        headers = {"User-Agent": "mcta-model-fetch/0.1.12"}
        if have:
            headers["Range"] = f"bytes={have}-"
        req = urllib.request.Request(url, headers=headers)
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp, \
                    open(part, "ab" if have else "wb") as fh:
                shutil.copyfileobj(resp, fh)
            return True
        except urllib.error.HTTPError as e:
            if e.code == 416 and part.is_file():  # Range not satisfiable -> 重下
                part.unlink()
                continue
            _msg(f"[mcta-model] 直链下载失败：HTTP {e.code}")
        except Exception as e:  # noqa: BLE001
            _msg(f"[mcta-model] 直链下载失败：{type(e).__name__}: {e}")
    return False


def _git_download(filename: str, tmp: Path, source: str | None = None,
                  min_size: int = 0, timeout: int | None = None,
                  quiet: bool = False) -> Path | None:
    """用 sparse checkout 从仓库只取单个文件，返回下载路径；失败返回 None。"""
    git = shutil.which("git")
    if not git:
        return None
    repo, subdir = _remote_parts(source)
    rel = f"{subdir}/{filename}" if subdir else filename
    parsed = urllib.parse.urlparse(repo)
    if not parsed.scheme or parsed.scheme == "file":
        return None
    timeout = timeout or min(_timeout(), 120)
    if not quiet:
        label = "GitCode 镜像" if source == "mirror" else "官方仓库"
        _msg(f"[mcta-model] 尝试 git sparse 从{label}获取 {filename}...")
    clone = tmp / ("repo-" + (source or "override"))
    try:
        subprocess.run(
            [git, "clone", "--depth", "1", "--filter=blob:none", "--sparse",
             "--no-checkout", repo, str(clone)],
            check=True, timeout=timeout,
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        )
        subprocess.run(
            [git, "-C", str(clone), "sparse-checkout", "set", "--no-cone", rel],
            check=True, timeout=timeout,
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        )
        subprocess.run(
            [git, "-C", str(clone), "checkout", "HEAD", "--", rel],
            check=True, timeout=timeout,
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        )
        src = clone / rel
        if src.is_file() and src.stat().st_size >= min_size:
            out = tmp / filename
            shutil.copy2(src, out)
            return out
    except (subprocess.CalledProcessError, subprocess.TimeoutExpired, OSError):
        return None
    return None


# ---------------------------------------------------------------------------
# 官方源 vs GitCode 镜像：速度比较与择优
# ---------------------------------------------------------------------------

def _speed_file() -> Path:
    return _cache_dir() / ".speed-probe.json"


def _load_speeds() -> dict:
    try:
        data = json.loads(_speed_file().read_text(encoding="utf-8"))
        if isinstance(data, dict) and time.time() - float(data.get("ts", 0)) < SPEED_CACHE_TTL:
            return data
    except (OSError, ValueError, TypeError):
        logger.debug("忽略异常：_load_speeds", exc_info=True)
    return {}


def _save_speeds(data: dict) -> None:
    try:
        _speed_file().write_text(json.dumps({"ts": time.time(), **data}), encoding="utf-8")
    except OSError:
        logger.debug("忽略异常：_save_speeds", exc_info=True)


def _probe_timeout() -> int:
    try:
        return max(3, int(os.environ.get(PROBE_ENV, "8")))
    except ValueError:
        return 8


def _probe_official(filename: str) -> float:
    """curl 下载前 PROBE_BYTES 字节并计算速度（字节/秒）；失败返回 0。"""
    url = _raw_url(filename, "official")
    curl = shutil.which("curl") if url else None
    if not curl:
        return 0.0
    timeout = _probe_timeout()
    cmd = [
        curl, "-fL", "-4", "--http1.1", "-sS",
        "-r", f"0-{PROBE_BYTES - 1}", "--connect-timeout", "5",
        "--max-time", str(timeout), "-A", "mcta-model-fetch/0.1.12",
        "-o", os.devnull, "-w", "%{speed_download}", url,
    ]
    try:
        proc = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                              text=True, timeout=timeout + 3)
    except (subprocess.TimeoutExpired, OSError):
        return 0.0
    if proc.returncode != 0:
        return 0.0
    try:
        return max(0.0, float(proc.stdout.strip()))
    except ValueError:
        return 0.0


def _probe_mirror(filename: str, tmp: Path, min_size: int) -> tuple[float, Path | None]:
    """git sparse 下载镜像文件并计算速度；返回 (字节/秒, 已下载路径或 None)。"""
    timeout = _probe_timeout()
    t0 = time.monotonic()
    got = _git_download(filename, tmp, source="mirror", min_size=min_size,
                        timeout=timeout, quiet=True)
    elapsed = max(0.001, time.monotonic() - t0)
    if got is None:
        return 0.0, None
    return got.stat().st_size / elapsed, got


def _choose_source(filename: str, min_size: int, tmp: Path) -> tuple[str, Path | None]:
    """比较官方与镜像速度，返回 (选用源, 可直接复用的已下载文件)。"""
    override = _repo_url()
    if override:
        return "override", None
    forced = os.environ.get(SOURCE_ENV, "auto").strip().lower()
    if forced in ("official", "mirror"):
        return forced, None

    cached = _load_speeds()
    if "official" in cached and "mirror" in cached:
        off, mir = float(cached["official"]), float(cached["mirror"])
    else:
        with _download_lock("speed-probe"):
            cached = _load_speeds()
            if "official" in cached and "mirror" in cached:
                off, mir = float(cached["official"]), float(cached["mirror"])
            else:
                off = _probe_official(filename)
                mir, got = _probe_mirror(filename, tmp, min_size)
                _save_speeds({"official": off, "mirror": mir})
                fmt = lambda v: f"{v / 1024 / 1024:.2f} MB/s" if v > 0 else "不可用"
                _msg(f"[mcta-model] 速度比较：微软官方 {fmt(off)}，GitCode 镜像 {fmt(mir)}")
                if mir > off and mir > 0:
                    _msg("[mcta-model] 镜像更快，改从 GitCode 镜像下载")
                    return "mirror", got
                if off > mir and off > 0:
                    _msg("[mcta-model] 官方源更快，使用微软官方仓库下载")
                    return "official", None
                # 两者均不可用：交给后续完整下载流程依次尝试官方与镜像
                return "official", None

    if mir > off and mir > 0:
        return "mirror", None
    return "official", None


def _try_source(filename: str, source: str, tmp: Path, timeout: int,
                min_size: int) -> Path | None:
    """按指定源尝试完整下载，返回可用文件路径或 None。"""
    if source == "mirror":
        return _git_download(filename, tmp, source="mirror", min_size=min_size)
    part = tmp / (filename + ".part")
    ok = _curl_download(filename, part, timeout, source or None)
    if ok and part.is_file() and part.stat().st_size >= min_size:
        return part
    if source != "override":
        got = _git_download(filename, tmp, source=source, min_size=min_size)
        if got is not None:
            return got
    if not ok:
        _urllib_download(filename, part, timeout, source or None)
    if part.is_file() and part.stat().st_size >= min_size:
        return part
    return None


def _install(logical_name: str, filename: str, src: Path, dest: Path) -> Path:
    """原子替换缓存，并同步一份到 mattersim 原生目录。"""
    os.replace(src, dest)
    if logical_name.startswith("mattersim"):
        native = _mattersim_native_dir()
        native.mkdir(parents=True, exist_ok=True)
        native_target = native / filename
        if not native_target.exists():
            try:
                shutil.copy2(dest, native_target)
            except OSError:
                logger.debug("忽略异常：_install", exc_info=True)
    _clear_failure(logical_name, filename)
    _msg(f"[mcta-model] 已下载 {filename} -> {dest}")
    return dest


def ensure_model_file(logical_name: str, min_size: int = 0) -> Path | None:
    """确保 MatterSim 逻辑名对应的模型文件存在于缓存目录，返回路径；失败返回 None。

    * 已存在且大小合理 -> 直接返回，不联网。
    * 本次运行已失败过 -> 立即返回 None，不重复联网。
    * 否则比较微软官方源与 GitCode 镜像速度，从较快者下载（并支持失败回退）。
    """
    try:
        filename, default_min = KNOWN_FILES[logical_name]
    except KeyError:
        return None
    min_size = min_size or default_min
    cache = _cache_dir()
    dest = cache / filename

    existing = _find_existing(logical_name, filename, min_size)
    if existing is not None:
        _clear_failure(logical_name, filename)
        return existing

    with _LOCK:
        existing = _find_existing(logical_name, filename, min_size)
        if existing is not None:
            _clear_failure(logical_name, filename)
            return existing
        if _is_cached_failure(logical_name, filename):
            if logical_name not in _WARNED:
                _WARNED.add(logical_name)
                _msg(f"[mcta-model] 已缓存 {filename} 下载失败，跳过重复尝试"
                     f"（{FAIL_CACHE_TTL:.0f}s 内，或设置 {REPO_ENV} 指向镜像）")
            return None

        with _download_lock(filename):
            existing = _find_existing(logical_name, filename, min_size)
            if existing is not None:
                _clear_failure(logical_name, filename)
                return existing
            repo = _repo_url()
            parsed = urllib.parse.urlparse(repo) if repo else None
            if repo and (not parsed.scheme or parsed.scheme == "file"):
                local_file = Path(repo) / filename
                if not (local_file.is_file() and local_file.stat().st_size >= min_size):
                    local_file = Path(repo) / OFFICIAL_SUBDIR / filename
                if local_file.is_file() and local_file.stat().st_size >= min_size:
                    shutil.copy2(local_file, dest)
                    return _install(logical_name, filename, dest, dest)
                _mark_failure(logical_name, filename)
                _msg(f"[mcta-model] 本地仓库 {repo} 缺少 {filename}。")
                _hint(filename, dest)
                return None

            tmp = Path(tempfile.mkdtemp(prefix=".mcta-model-", dir=str(cache)))
            try:
                timeout = _timeout()
                source, got = _choose_source(filename, min_size, tmp)
                if got is None:
                    got = _try_source(filename, source, tmp, timeout, min_size)
                if got is not None:
                    return _install(logical_name, filename, got, dest)
                # 主源失败时尝试另一内置源
                if not _repo_url():
                    fallback = "mirror" if source == "official" else "official"
                    _msg(f"[mcta-model] {source} 源失败，尝试回退到 {fallback} 源...")
                    got = _try_source(filename, fallback, tmp, timeout, min_size)
                    if got is not None:
                        return _install(logical_name, filename, got, dest)
                _mark_failure(logical_name, filename)
                _msg("[mcta-model] 官方源与 GitCode 镜像均下载失败或超时。")
                _hint(filename, dest)
                return None
            finally:
                shutil.rmtree(tmp, ignore_errors=True)


# ---------------------------------------------------------------------------
# DPA3 / DPA4：通过 ``dp pretrained download`` 获取（不经过 GitHub 仓库）
# ---------------------------------------------------------------------------

def _dp_registry() -> dict:
    """返回 ``deepmd.pretrained.registry.MODEL_REGISTRY``（不可用时返回空字典）。"""
    try:
        from deepmd.pretrained.registry import MODEL_REGISTRY
        return MODEL_REGISTRY
    except Exception:  # noqa: BLE001
        return {}


def available_names() -> list[str]:
    """返回 ``dp pretrained download`` 支持的所有模型名。"""
    reg = _dp_registry()
    return sorted(reg) if reg else list(FALLBACK_MODELS)


def canonical_name(model: str | None) -> str | None:
    """把 DPA 模型名（含 .pt/.pth 后缀、大小写差异）归一为注册表名称。"""
    if not model:
        return None
    stem = Path(str(model).strip()).name
    for suffix in (".pt2", ".pth", ".pt", ".ckpt"):
        if stem.lower().endswith(suffix):
            stem = stem[:-len(suffix)]
            break
    low = stem.lower()
    for name in available_names():
        if name.lower() == low:
            return name
    return None


def _dp_cache_dir() -> Path:
    """与 ``dp pretrained download`` 默认缓存目录保持一致。"""
    try:
        from deepmd.pretrained.download import DEFAULT_CACHE_DIR
        return Path(DEFAULT_CACHE_DIR)
    except Exception:  # noqa: BLE001
        return Path.home() / ".cache" / "deepmd" / "pretrained" / "models"


def _dp_expected_path(name: str) -> Path:
    info = _dp_registry().get(name)
    filename = info.get("filename") if isinstance(info, dict) else None
    return _dp_cache_dir() / (filename or f"{name}.pt")


def _dp_failure_marker(name: str) -> Path:
    return _dp_cache_dir() / f".mcta-failed-{name}"


def _is_cached_dp_failure(name: str) -> bool:
    now = time.time()
    ts = _DP_FAILED.get(name)
    if ts is not None and now - ts < FAIL_CACHE_TTL:
        return True
    marker = _dp_failure_marker(name)
    if marker.is_file():
        try:
            mtime = marker.stat().st_mtime
            if now - mtime < FAIL_CACHE_TTL:
                _DP_FAILED[name] = mtime
                return True
            marker.unlink()
        except OSError:
            logger.debug("忽略异常：_is_cached_dp_failure", exc_info=True)
    return False


def _mark_dp_failure(name: str) -> None:
    _DP_FAILED[name] = time.time()
    try:
        _dp_cache_dir().mkdir(parents=True, exist_ok=True)
        _dp_failure_marker(name).write_text(str(_DP_FAILED[name]), encoding="utf-8")
    except OSError:
        logger.debug("忽略异常：_mark_dp_failure", exc_info=True)


def _clear_dp_failure(name: str) -> None:
    _DP_FAILED.pop(name, None)
    try:
        _dp_failure_marker(name).unlink(missing_ok=True)
    except OSError:
        logger.debug("忽略异常：_clear_dp_failure", exc_info=True)


@contextlib.contextmanager
def _download_lock(name: str):
    """跨进程串行化同一模型的 dp 下载（fork/spawn 的 worker 共享）。"""
    if fcntl is None:
        yield
        return
    cache = _dp_cache_dir()
    cache.mkdir(parents=True, exist_ok=True)
    lock_path = cache / f".mcta-lock-{name}"
    with open(lock_path, "a+", encoding="utf-8") as fh:
        fcntl.flock(fh.fileno(), fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(fh.fileno(), fcntl.LOCK_UN)


def _dp_timeout() -> int:
    try:
        return max(60, int(os.environ.get(DP_TIMEOUT_ENV, "600")))
    except ValueError:
        return 600


def _dp_command(name: str) -> list[str] | None:
    dp = shutil.which("dp")
    if dp:
        return [dp, "pretrained", "download", name]
    local = Path(sys.executable).parent / "dp"
    if local.is_file():
        return [str(local), "pretrained", "download", name]
    return None


def ensure_dpa_pretrained(model: str | None) -> str | None:
    """确保 ``dp pretrained`` 名称对应的本地模型存在，返回路径。

    * ``model`` 已是存在的本地文件 -> 原样返回，不联网。
    * ``model`` 是 ``dp pretrained`` 注册表名称（可带 .pt/.pth）-> 优先复用
      deepmd 缓存；缺失时执行 ``dp pretrained download <MODEL>``。
    * 其它字符串（如自定义本地路径）-> 原样返回，交给计算器处理。
    * 下载失败返回 None，并在单进程/短时间内缓存失败，避免重复尝试。
    """
    if model is None:
        return None
    text = str(model).strip()
    if not text:
        return None
    candidate = Path(text).expanduser()
    if candidate.is_file():
        return text

    name = canonical_name(text)
    if name is None:
        return text

    target = _dp_expected_path(name)
    if target.is_file() and target.stat().st_size >= DP_MIN_SIZE:
        _clear_dp_failure(name)
        return str(target)

    # 允许当前目录下的同名权重直接复用
    local = Path.cwd() / f"{name}.pt"
    if local.is_file() and local.stat().st_size >= DP_MIN_SIZE:
        _clear_dp_failure(name)
        return str(local)

    with _DP_LOCK:
        if target.is_file() and target.stat().st_size >= DP_MIN_SIZE:
            _clear_dp_failure(name)
            return str(target)
        if _is_cached_dp_failure(name):
            if name not in _DP_WARNED:
                _DP_WARNED.add(name)
                _msg(f"[mcta-model] 已缓存 {name} 的 dp 下载失败，跳过重复尝试"
                     f"（{FAIL_CACHE_TTL:.0f}s 内）")
            return None

        with _download_lock(name):
            # 拿到锁后再次确认，避免其它 worker 刚下载完成
            if target.is_file() and target.stat().st_size >= DP_MIN_SIZE:
                _clear_dp_failure(name)
                return str(target)
            cmd = _dp_command(name)
            if cmd is None:
                _mark_dp_failure(name)
                _msg("[mcta-model] 找不到 dp 命令，无法运行 `dp pretrained download`。")
                return None

            _msg(f"[mcta-model] 使用 dp pretrained download 获取 {name} ...")
            try:
                proc = subprocess.run(
                    cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                    text=True, timeout=_dp_timeout(),
                )
            except (subprocess.TimeoutExpired, OSError) as e:
                _mark_dp_failure(name)
                _msg(f"[mcta-model] dp 下载 {name} 异常：{type(e).__name__}: {e}")
                return None

            if proc.returncode == 0 and target.is_file() and target.stat().st_size >= DP_MIN_SIZE:
                _clear_dp_failure(name)
                _msg(f"[mcta-model] 已获取 {name} -> {target}")
                return str(target)

            _mark_dp_failure(name)
            detail = (proc.stderr or proc.stdout or "").strip().splitlines()
            _msg(f"[mcta-model] dp 下载 {name} 失败（exit={proc.returncode}）："
                 + (detail[-1] if detail else "unknown"))
            return None


def default_head() -> str | None:
    """可选的多任务 head（``MT_DPA_HEAD`` 覆盖；未设置时返回默认 head）。"""
    return os.environ.get(DP_HEAD_ENV, "").strip() or DP_DEFAULT_HEAD


def pick_multitask_head(error: str) -> str | None:
    """从 deepmd 的报错中解析可用 head，优先 ``Domains_Alloy``。"""
    override = os.environ.get(DP_HEAD_ENV, "").strip()
    if override:
        return override
    heads = re.findall(r"'([^']+)'", error)
    if DP_DEFAULT_HEAD in heads:
        return DP_DEFAULT_HEAD
    return heads[0] if heads else None


def ensure_dpa3_checkpoint(model=None, min_size: int = 0) -> str | None:
    """兼容旧调用：DPA 预训练模型由 ``dp pretrained download`` 获取。"""
    if model is None:
        return None
    return ensure_dpa_pretrained(model)


def resolve_model_arg(logical_name: str, model=None) -> str | None:
    """把 --model 参数解析为计算器可用的路径。

    * ``model`` 是已存在的本地路径 -> 原样返回。
    * ``model`` 是已知逻辑名 / 文件名 -> 确保缓存后返回缓存路径。
    * ``model`` 为空 -> 确保默认 1M 权重后返回缓存路径（mattersim）。
    * 其它字符串 -> 原样返回，交给计算器自行处理。
    """
    if model is not None and str(model).strip():
        text = str(model).strip()
        p = Path(text).expanduser()
        if p.exists():
            return text
        # 去掉 .pth / 大小写后匹配已知逻辑名
        key = text.lower().removesuffix(".pth")
        for name in KNOWN_FILES:
            fname = KNOWN_FILES[name][0].lower()
            if key == name or key == fname.removesuffix(".pth"):
                cached = ensure_model_file(name)
                return str(cached) if cached else text
        return text

    # model 为空：mattersim 默认 1M
    cached = ensure_model_file("mattersim-v1.0.0-1M")
    return str(cached) if cached else None

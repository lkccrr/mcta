"""全局配置：路径、密钥、默认输出格式。全部可用环境变量覆盖。"""
from __future__ import annotations  # Python 3.9 也能解析 Path | None 等注解
import logging

logger = logging.getLogger(__name__)


import os
import sys
from pathlib import Path
from mcta.seek._pipeline.parallel import _auto_workers
from mcta import apply_plot_style, font_family, resol


def _resolve_workroot() -> Path:
    """工作根目录：MT_SEEK_HOME 优先，否则用当前目录。

    导出包直接落在这个根目录下（<包名>/），不再套 exports/ 中间层；
    状态库与缓存统一放缓存根下的 seek/（默认 ~/.cache/mcta/seek），
    不污染工作目录。
    """
    env = os.environ.get("MT_SEEK_HOME")
    if env:
        return Path(env).expanduser().resolve()
    return Path.cwd()


def _cache_root() -> Path:
    """统一缓存根：默认 ~/.cache/mcta；MT_XDG_CACHE_HOME 本身就是缓存目录。

    设置 MT_XDG_CACHE_HOME 时不再自动追加 mcta，避免路径变成 .../mcta/mcta。
    """
    root = os.environ.get("MT_XDG_CACHE_HOME")
    base = Path(root).expanduser() if root else Path.home() / ".cache" / "mcta"
    return base.resolve()


WORKROOT = _resolve_workroot()
# 导出包根 = 工作根：每个任务直接生成 <包名>/，内部仍用 EXPORT_ROOT 这个名字
# 复用扫描逻辑（curate/ml 扫 */manifest.csv）。
EXPORT_ROOT = WORKROOT
CACHE_ROOT = _cache_root()                  # ~/.cache/mcta（MT_XDG_CACHE_HOME 覆盖时直接用它）
STRUCT_CACHE = CACHE_ROOT / "seek"          # mt.seek 缓存根：状态库、检索缓存
STRUCT_JSON_CACHE = STRUCT_CACHE / "structure"  # 下载的 MP 结构 JSON（mp-<id>.json）
STAGING_CACHE = STRUCT_CACHE / "staging"   # 导出前的结构目录中转：~/.cache/mcta/seek/staging
STATE_DIR = STRUCT_CACHE                    # 状态库与缓存同处，不再写工作目录
DB_PATH = STATE_DIR / "mt.seek.db"          # 事件与任务状态（SQLite）；打包时复制进包


def set_home(path) -> Path:
    """运行时切换工作根目录（供 --home 使用）。"""
    global WORKROOT, EXPORT_ROOT, MP_API_KEY
    WORKROOT = Path(path).expanduser().resolve()
    EXPORT_ROOT = WORKROOT
    # 状态库与缓存都是用户级、跨 --home 复用，切换根目录不应改变它们。
    # MP_API_KEY 在模块导入时解析；切换根目录后必须重读该目录的 mt.seek.conf，
    # 否则 --home 指定的配置永远不会生效。
    MP_API_KEY = os.environ.get("MP_API_KEY", "") or _read_conf_file("MP_API_KEY")
    return WORKROOT

# --- Materials Project ---
CONFIG_FILE = Path.home() / ".config" / "mcta" / "config"


def _read_conf_file(name: str) -> str:
    """从配置文件读一项（KEY=VALUE 行，# 开头为注释）。

    环境变量在 cron、systemd、`ssh 主机 "命令"` 这类非交互场景下不会生效
    （.bashrc 对非交互 shell 直接 return），所以必须有文件兜底。
    """
    paths = []
    override = os.environ.get("MT_SEEK_CONFIG")
    if override:
        paths.append(Path(override).expanduser())
    paths.append(CONFIG_FILE)
    paths.append(WORKROOT / "mt.seek.conf")
    for p in paths:
        try:
            if not p.is_file():
                continue
            for line in p.read_text(encoding="utf-8").splitlines():
                line = line.strip()
                if not line or line[0] in "#;" or "=" not in line:
                    continue
                k, v = line.split("=", 1)
                if k.strip() == name:
                    return v.strip().strip("'\"")
        except OSError:
            continue
    return ""


MP_API_KEY = os.environ.get("MP_API_KEY", "") or _read_conf_file("MP_API_KEY")

# --- LLM（可选，仅自然语言模式需要）---
# 所有引擎统一走 OpenAI 兼容协议（/chat/completions），要求模型支持 function calling。
LLM_PROVIDERS = {
    "openai":      {"base_url": "https://api.openai.com/v1",
                    "model": "gpt-4o-mini"},
    "deepseek":    {"base_url": "https://api.deepseek.com/v1",
                    "model": "deepseek-chat"},
    "qwen":        {"base_url": "https://dashscope.aliyuncs.com/compatible-mode/v1",
                    "model": "qwen-plus"},
    "glm":         {"base_url": "https://open.bigmodel.cn/api/paas/v4",
                    "model": "glm-4-plus"},
    "kimi":        {"base_url": "https://api.moonshot.cn/v1",
                    "model": "moonshot-v1-32k"},
    "siliconflow": {"base_url": "https://api.siliconflow.cn/v1",
                    "model": "Qwen/Qwen2.5-72B-Instruct"},
    "gemini":      {"base_url": "https://generativelanguage.googleapis.com/v1beta/openai/",
                    "model": "gemini-2.5-flash"},
    "openrouter":  {"base_url": "https://openrouter.ai/api/v1",
                    "model": "openai/gpt-4o-mini"},
    "ollama":      {"base_url": "http://localhost:11434/v1",
                    "model": "qwen3:8b"},
    "vllm":        {"base_url": "http://localhost:8000/v1",
                    "model": "local-model"},
}
LLM_LOCAL_PROVIDERS = {"ollama", "vllm"}   # 本地服务，密钥可随便填
DEFAULT_LLM_PROVIDER = "openai"


def _resolve_llm(provider: str = None) -> dict:
    """按 provider 预设补全 base_url / model / api_key，显式环境变量优先。"""
    name = (provider or os.environ.get("MT_SEEK_PROVIDER") or
            DEFAULT_LLM_PROVIDER).strip().lower()
    if name not in LLM_PROVIDERS:
        name = DEFAULT_LLM_PROVIDER
    preset = LLM_PROVIDERS[name]
    # 所有引擎统一读 MT_SEEK_API_KEY，不设各引擎单独的密钥变量
    key = os.environ.get("MT_SEEK_API_KEY", "")
    if not key and name in LLM_LOCAL_PROVIDERS:
        key = "local"
    return {
        "provider": name,
        "base_url": os.environ.get("MT_SEEK_BASE_URL") or preset["base_url"],
        "model": os.environ.get("MT_SEEK_MODEL") or preset["model"],
        "api_key": key,
    }


_LLM = _resolve_llm()
LLM_PROVIDER = _LLM["provider"]
LLM_API_KEY = _LLM["api_key"]
LLM_BASE_URL = _LLM["base_url"]
LLM_MODEL = _LLM["model"]


def set_llm_provider(provider: str) -> dict:
    """运行时切换 LLM 引擎（供 --provider 使用），返回生效的配置。"""
    global LLM_PROVIDER, LLM_API_KEY, LLM_BASE_URL, LLM_MODEL
    cfg = _resolve_llm(provider)
    LLM_PROVIDER = cfg["provider"]
    LLM_API_KEY = cfg["api_key"]
    LLM_BASE_URL = cfg["base_url"]
    LLM_MODEL = cfg["model"]
    return cfg


# --- LLM 客户端薄封装（llm.py → config.py）---
# 任意 OpenAI 兼容端点；未配置密钥时返回 None，回落到规则流水线。
# 最近一次 get_client 失败的真实原因（'no_key' / 'no_package' / 异常文本），
# 供 CLI 给出准确提示 —— "没装 openai" 与 "没配密钥" 是两回事。
LAST_ERROR = ""


def get_client(provider: str = None):
    """provider 给定时先切换引擎，再按生效配置建客户端；无密钥返回 None。"""
    global LAST_ERROR
    LAST_ERROR = ""
    if provider:
        set_llm_provider(provider)
    if not LLM_API_KEY:
        LAST_ERROR = "no_key"
        return None
    try:
        from openai import OpenAI
    except ImportError:
        LAST_ERROR = "no_package"
        return None
    try:
        return OpenAI(api_key=LLM_API_KEY, base_url=LLM_BASE_URL)
    except Exception as e:  # noqa: BLE001
        LAST_ERROR = f"{type(e).__name__}: {e}"
        return None


def describe() -> dict:
    """当前生效的引擎配置（不含密钥），用于报错提示与自检输出。"""
    return {"provider": LLM_PROVIDER,
            "base_url": LLM_BASE_URL,
            "model": LLM_MODEL,
            "has_key": bool(LLM_API_KEY),
            "last_error": LAST_ERROR}


# --- 输出 ---
DEFAULT_FORMATS = ("poscar",)     # 默认只在结构目录放 POSCAR；其他格式需 -F 显式指定
STRUCT_FORMATS = ("cif", "poscar", "vasp", "json", "xyz")   # 允许的格式（vasp 同 poscar，大小写不敏感）
# -F 帮助文本中 POSCAR 大写显示；解析时统一 lower，故 POSCAR/poscar 等价
STRUCT_FORMATS_HELP = ("cif", "POSCAR", "vasp", "json", "xyz")
DEFAULT_FORMATS_HELP = ("POSCAR",)
MAX_LLM_TURNS = int(os.environ.get("MT_SEEK_MAX_TURNS", "30"))
MAX_CANDIDATES = int(os.environ.get("MT_SEEK_MAX_CAND", "20"))

# 判断是否需要标注磁性的元素（3d/4d 后过渡金属 + 稀土）
MAGNETIC_ELEMENTS = {
    "Ti", "V", "Cr", "Mn", "Fe", "Co", "Ni", "Cu", "Mo", "W", "Re",
    "Ru", "Rh", "Ir", "Pd", "Pt", "Ce", "Pr", "Nd", "Sm", "Eu", "Gd",
    "Tb", "Dy", "Ho", "Er", "Tm", "Yb",
}


def ensure_dirs() -> None:
    """确保缓存目录存在，并从旧位置迁移状态库与结构缓存。"""
    CACHE_ROOT.mkdir(parents=True, exist_ok=True)
    STATE_DIR.mkdir(parents=True, exist_ok=True)
    STRUCT_JSON_CACHE.mkdir(parents=True, exist_ok=True)
    STAGING_CACHE.mkdir(parents=True, exist_ok=True)
    _migrate_legacy_db()
    _migrate_legacy_structures()


def _migrate_legacy_structures() -> None:
    """把旧版直接放在 seek/ 根的 mp-<id>.json 移入 seek/structure/。"""
    if not STRUCT_CACHE.is_dir():
        return
    for src in sorted(STRUCT_CACHE.glob("mp-*.json")):
        dst = STRUCT_JSON_CACHE / src.name
        if dst.exists():
            continue
        try:
            src.rename(dst)
        except OSError:
            logger.debug("忽略异常：_migrate_legacy_structures", exc_info=True)


def _migrate_legacy_db() -> None:
    """把旧版 WORKROOT/.mt.seek/mt.seek.db 复制到统一缓存（保留原件）。"""
    import shutil

    if DB_PATH.exists():
        return
    legacy = WORKROOT / ".mt.seek" / "mt.seek.db"
    if not legacy.is_file():
        return
    try:
        DB_PATH.parent.mkdir(parents=True, exist_ok=True)
        for suffix in ("", "-wal", "-shm"):
            src = legacy.with_name(legacy.name + suffix)
            if src.exists():
                shutil.copy2(src, DB_PATH.with_name(DB_PATH.name + suffix))
    except OSError:
        logger.debug("忽略异常：_migrate_legacy_db", exc_info=True)


def export_dir_for(name: str) -> Path:
    ensure_dirs()
    return EXPORT_ROOT / name


# --- 赝势路径（mt.sh/po.sh 用）---
# 优先级：PBE_PATH > LDA_PATH > GGA_PATH
# 每个路径都先查环境变量，再从 CONFIG_FILE (~/.config/mcta/config) 里兜底
_PSP_KEYS = ("PBE_PATH", "LDA_PATH", "GGA_PATH")


def get_pseudopotential_path() -> Path | None:
    """按 PBE_PATH > LDA_PATH > GGA_PATH 优先级返回赝势目录。

    环境变量优先，其次从 CONFIG_FILE (~/.config/mcta/config) 读，
    都没有或路径不存在时返回 None。
    """
    for key in _PSP_KEYS:
        val = os.environ.get(key) or _read_conf_file(key)
        if val:
            p = Path(val).expanduser()
            if p.is_dir():
                return p
    return None


# ============================================================
# 可视化统一入口（原 viz.py 并入）
# ============================================================

_STRUCTURE_GLOBS = ("*.cif", "*.poscar", "*.vasp", "*.xyz", "POSCAR")


def _collect_viz_inputs(workdir: Path) -> tuple[list[str], int, str]:
    """收集可视化结构来源，兼容 structures.db / 3_ranked/Top*/ / 散落结构文件。

    优先级：只要存在含结构的 structures.db，就全部从 DB 读取（避免与
    3_ranked/Top*/ 中导出的同一批结构重复计数）；否则退回 Top*/ 与散落文件。

    Returns:
        (cif_roots, n_entries, source_desc)
    """
    from mcta.seek._db.entries import find_cifs_db_aware
    from mcta.seek._pipeline.settings import DB_NAME

    workdir = Path(workdir).resolve()
    db_dirs = []
    for db_path in sorted(workdir.rglob(DB_NAME)):
        d = db_path.parent
        try:
            n = len(find_cifs_db_aware(str(d), mode=None))
        except Exception:
            n = 0
        if n:
            db_dirs.append((d, n))
    if db_dirs:
        roots = [str(d) for d, _ in db_dirs]
        desc = ", ".join(
            f"{d.relative_to(workdir) if d != workdir else '.'}/structures.db ({n})"
            for d, n in db_dirs
        )
        return roots, sum(n for _, n in db_dirs), desc

    loose_dirs = set()
    for pat in _STRUCTURE_GLOBS:
        for f in workdir.rglob(pat):
            if f.is_file():
                loose_dirs.add(f.parent)
    dir_counts = []
    for d in sorted(loose_dirs):
        n = sum(1 for pat in _STRUCTURE_GLOBS for _ in d.glob(pat) if _.is_file())
        if n:
            dir_counts.append((d, n))
    if not dir_counts:
        raise FileNotFoundError(
            f"在 {workdir} 下找不到 structures.db 或 3_ranked/Top*/ 等结构文件"
        )
    # 3_ranked/Top*/ 排在前面，其余目录按相对路径排序
    dir_counts.sort(key=lambda item: (
        0 if "3_ranked" in item[0].relative_to(workdir).parts else 1,
        str(item[0].relative_to(workdir)),
    ))
    roots = [str(d) for d, _ in dir_counts]
    desc = ", ".join(
        f"{d.relative_to(workdir) if d != workdir else '.'} ({n})"
        for d, n in dir_counts
    )
    return roots, sum(n for _, n in dir_counts), desc


def _find_relaxed_dir(workdir: Path) -> Path:
    """兼容旧接口：返回首个可用结构来源目录。"""
    roots, _, _ = _collect_viz_inputs(workdir)
    return Path(roots[0])

# --------------------------------------------------------------------------
# generate_all
# --------------------------------------------------------------------------

def generate_all(workdir: str | Path):
    """一站式生成所有可视化图（evolution + 可选 diversity）。

    数据来源：structures.db（含各化学式子目录）或 3_ranked/Top*/ 下的结构文件。
    """
    # 延迟导入：_viz 依赖 srss，而 srss 又导入本模块，顶层导入会循环。
    from mcta.seek._viz.common import UMAP_AVAILABLE
    from mcta.seek._viz.evolution import evolution_main
    from mcta.seek._viz.diversity import diversity_main

    workdir = Path(workdir).resolve()
    viz_dir = workdir / "viz"
    viz_dir.mkdir(parents=True, exist_ok=True)

    try:
        cif_roots, n_entries, source_desc = _collect_viz_inputs(workdir)
    except FileNotFoundError as e:
        print(f"[viz] {e}，跳过")
        return

    print(f"[viz] 输入: {source_desc} ({n_entries} 个结构)")
    print(f"[viz] 输出: {viz_dir} (dpi={resol()}, font={font_family()})")
    apply_plot_style()

    # 1. evolution（Sankey / Chord / RDF / Funnel / Violin / 报告）
    saved_argv = sys.argv
    try:
        sys.argv = [saved_argv[0], "--cif-dir", *cif_roots,
                    "-o", str(viz_dir), "--plot", "all",
                    "--workers", str(_auto_workers())]
        evolution_main()
    except SystemExit as e:
        if e.code not in (0, None):
            print(f"[viz] evolution 退出：{e.code}")
    except Exception as e:
        print(f"[viz] evolution 失败：{type(e).__name__}: {e}")
    finally:
        sys.argv = saved_argv

    # 2. diversity（UMAP 嵌入）：样本量 >=10 且安装了 umap-learn 时才跑
    if not UMAP_AVAILABLE:
        print("[viz] 跳过 diversity：未安装 umap-learn")
    elif n_entries < 10:
        print(f"[viz] 跳过 diversity：样本数 {n_entries} < 10（仅生成 evolution 图）")
    else:
        try:
            apply_plot_style()
            sys.argv = [saved_argv[0], "--dim", "3d", "--cif-dir", *cif_roots,
                        "-o", str(viz_dir), "--reduction", "umap",
                        "--no-wc", "--workers", str(_auto_workers())]
            diversity_main()
        except SystemExit as e:
            if e.code not in (0, None):
                print(f"[viz] diversity 退出：{e.code}")
        except Exception as e:
            print(f"[viz] diversity 失败：{type(e).__name__}: {e}")
        finally:
            sys.argv = saved_argv

    print("[viz] 全部完成")

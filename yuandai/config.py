"""配置加载。"""
from __future__ import annotations

import os
import stat
import tempfile
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Mapping, TextIO

import yaml

from . import paths as _paths
from .local_brain import BrainConf
from .net import resolve as net_resolve
from .meaning import resolve as meaning_resolve
from .providers import clean_customs
from .routing import resolve as routing_resolve
from .usage import resolve as cost_resolve

MIN_STEPS = 5                  # 步数上限（只在 config.yaml 里明确写了才有）最少几步
STALL_MIN, STALL_MAX = 180, 3600   # “连续多久没动静算卡住”（秒）的范围：设置 → 权限 里按分钟改，3–60 分钟
STALL_DEFAULT = 600
PROJECT_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_CONFIG_PATH = PROJECT_ROOT / "config.yaml"
# 她自己的东西放在哪（paths.py）：Windows 上在 %LOCALAPPDATA%\YuanDai\data，开发用的仓库还在程序文件夹的 data/。
# 第一次用新位置时把程序文件夹里的老 data/、.env 搬过去
_WHERE = _paths.locate()
DATA_DIR: Path = Path(_WHERE["data_dir"])
DEFAULT_ENV_PATH = Path(_WHERE["env_path"])
# 网页界面里保存的设置写在这里，覆盖 config.yaml 中的同名项
DEFAULT_LOCAL_PATH = DATA_DIR / "settings.local.yaml"


@dataclass
class Settings:
    base_url: str = "https://api.deepseek.com/v1"
    model: str = "deepseek-flash"
    api_key: str = ""
    api_key_env: str = "YUANDAI_API_KEY"
    provider: str = ""                    # 网页界面选的服务商预设 id（仅用于显示）
    timeout: int = 120
    temperature: float = 0.7
    working_dir: Path = field(default_factory=Path.cwd)
    max_steps: int = 0                    # 一次任务最多几步；0 = 不限（默认）。只看有没有卡住（stall_timeout）
    tool_output_limit: int = 20000
    context_chars: int = 0                # 发给模型的上下文最多多少字符（超了剪短较早的工具结果）；0 = 按模型自动（本机 4.8 万，云端 16 万）
    tool_timeout: int = 120
    stall_timeout: int = STALL_DEFAULT    # 她连续多久没有任何动静（没在想、没在写）就算卡住、停下来（秒）；任务本身不限时、不限步数
    allow_shell: bool = False             # 执行系统命令：默认关闭，需要在 config.yaml 明确开启
    allow_skill_scripts: bool = False     # 带脚本的技能（会执行代码）：默认关；开了跑在 data/sandbox 沙箱（⑥，12-09）
    allow_read_outside_root: bool = False # 读取/列出/搜索工作目录以外的文件：默认关闭
    allow_write_outside_root: bool = False
    # 工作文件夹里每件事一个文件夹（workspace.py）：往最外层直接写新文件会被拦下来。装好的程序默认开（load_settings），
    # 这里默认关：做项目、修程序、评估用的她有自己的文件夹，不用守
    tidy: bool = False
    search_provider: str = "duckduckgo"
    tavily_api_key: str = ""
    data_dir: Path = field(default_factory=lambda: DATA_DIR)
    # 完成检查：auto = 用过工具的任务做完后，由“检查员”再核对一遍（多一次模型调用）；
    # off = 只做不花钱的客观核对（文件是否真的写好等）。
    verify: str = "auto"
    repair_rounds: int = 1                # 检查发现问题后，让远黛自己修正的次数
    # 任务计划与自我提醒（planning.py）。没有放进设置页：只在评估时关掉，和 P2 之前的做法对比
    planning: bool = True
    # 按意思找记忆的向量服务（meaning.resolve 的结果：provider/base_url/model/api_key/enabled/problem）；空 = 不用
    meaning: dict = field(default_factory=dict)
    # 按任务选模型（routing.resolve 的结果）：复杂任务、后台的事各用哪个模型，检查员用哪个；空 = 全用日常模型
    routes: dict = field(default_factory=dict)
    # 本机模型想不想（思考模式）：auto = 她按情况定（聊天不想、要动脑和做事时想）；on / off = 一直想 / 一直不想；
    # server = 不管，跟着模型程序自己的设置。只对本机模型（llama.cpp 一类）起作用
    thinking: str = "auto"
    # 通用请求的思考强度。它独立于本机模型的 thinking 布尔开关。
    reasoning_intensity: str = "standard"
    # 远黛自己运行的本机大脑（local_brain.py）：模型文件、引擎、参数；enabled 才会启动
    brain: BrainConf = field(default_factory=BrainConf)
    # 上网（net.py）：auto = 自己找代理（Clash 等），国内直连、国外走代理；off = 都直连；manual = 用 proxy 这个代理
    network: dict = field(default_factory=lambda: {"mode": "auto", "proxy": ""})
    # 复杂 / 要紧的事自动换更强的模型（router/grade.py）。12-06 他：“要不要换应该可以自己选择”：顶栏小面板里的开关
    auto_stronger: bool = True
    # 她自己进化的频率（12-08 他定：前期要快、后期自己调低——无上限和死限制都不合理，频率他控制）：
    # fast 快（出题 10/练 8/试用 4 每天）、normal 正常（5/3/2）、slow 慢（2/1/1）、off 停（只等他手动）
    evolve_rate: str = "fast"
    memory_auto: bool = True              # 对话停下来以后，自动从聊天里整理出要记住的事（多一次模型调用）
    # 花费与省钱（usage.resolve 的结果）：每月预算、UE 开着时本机模型让出显卡、复杂任务什么时候换强模型、用户填的价
    cost: dict = field(default_factory=lambda: cost_resolve({}))

    @property
    def memory_file(self) -> Path:
        return self.data_dir / "memory" / "facts.jsonl"

    @property
    def chat_log(self) -> Path:
        return self.data_dir / "memory" / "chat_history.jsonl"


def read_env_file(path: Path) -> dict[str, str]:
    """读取简单的 .env 文件（KEY=VALUE，# 开头为注释，值两端的引号会去掉）。

    只用于本机放 API Key 等设置；.env 已被 .gitignore 忽略，不会提交。
    """
    values: dict[str, str] = {}
    if not path.exists():
        return values
    for line in path.read_text(encoding="utf-8-sig").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        if line.startswith("export "):
            line = line[len("export "):]
        key, _, value = line.partition("=")
        key, value = key.strip(), value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
            value = value[1:-1]
        if key:
            values[key] = value
    return values


# 同一进程内所有 .env 的读改写共用锁（云端同步及其他进程不受此锁约束）。
_env_write_lock = threading.Lock()


def remove_env_value(path: Path, key: str) -> bool:
    """从 .env 里删掉一项（别的行原样保留）。删了返回 True。"""
    with _env_write_lock:
        if not path.exists():
            return False
        lines = path.read_text(encoding="utf-8-sig").splitlines()
        keep = [ln for ln in lines if ln.strip().startswith("#")
                or ln.strip().removeprefix("export ").partition("=")[0].strip() != key]
        if len(keep) == len(lines):
            return False
        text = "\n".join(keep) + ("\n" if keep else "")
        _atomic_write(path, lambda f: f.write(text))
        return True


def write_env_value(path: Path, key: str, value: str) -> None:
    """在 .env 里设置一项：已有就替换那一行，没有就追加；其他行原样保留。"""
    with _env_write_lock:
        lines = path.read_text(encoding="utf-8-sig").splitlines() if path.exists() else []
        new_line = f"{key}={value}"
        for i, line in enumerate(lines):
            stripped = line.strip()
            if stripped.startswith("export "):
                stripped = stripped[len("export "):]
            if not stripped.startswith("#") and stripped.partition("=")[0].strip() == key:
                lines[i] = new_line
                break
        else:
            lines.append(new_line)
        text = "\n".join(lines) + "\n"
        _atomic_write(path, lambda f: f.write(text))


def _read_yaml(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    with open(path, "r", encoding="utf-8") as f:
        data = yaml.safe_load(f) or {}
    return data if isinstance(data, dict) else {}


def _deep_merge(base: dict[str, Any], over: dict[str, Any]) -> dict[str, Any]:
    out = dict(base)
    for k, v in over.items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = _deep_merge(out[k], v)
        else:
            out[k] = v
    return out


def default_workspace() -> Path:
    """装好的程序：她干活的默认文件夹（程序文件夹每次更新都会被覆盖，不能在里面干活）。"""
    p = DATA_DIR.parent / "workspace"
    try:
        p.mkdir(parents=True, exist_ok=True)
    except OSError:
        pass
    return p


def work_base() -> Path:
    """工作目录写的是相对路径时，相对于哪里：git 拿下来的是程序文件夹，装好的是她自己的工作文件夹。"""
    return default_workspace() if _paths.installed() else PROJECT_ROOT


def _pin_working_dir() -> None:
    """刚从程序文件夹把设置搬出来：设置里的工作目录要是相对的（默认 "."，指程序文件夹），改成写死的路径，
    以后换成安装包（程序在别处）她也还在原来那个文件夹里干活。"""
    path = DEFAULT_LOCAL_PATH
    try:
        local = _read_yaml(path) if path.exists() else {}
        raw = local.get("working_dir", ".")
        if raw and Path(str(raw)).expanduser().is_absolute():
            return
        local["working_dir"] = str((PROJECT_ROOT / str(raw or ".")).resolve())
        write_local_settings(local, path)
    except Exception:  # noqa: BLE001 — 改不了就算了，git 版本照样用程序文件夹
        pass


def read_local_settings(path: Path | None = None) -> dict[str, Any]:
    target = path or DEFAULT_LOCAL_PATH
    for attempt in range(10):
        try:
            return _read_yaml(target)
        except PermissionError:
            # Windows 原子替换期间读者也可能短暂被拒绝。持续失败时不可把已有设置当作空文件。
            if os.name != "nt" or attempt == 9:
                raise
            time.sleep(0.05)


def replace_settings(tmp_path: Path, path: Path) -> None:
    """Windows 上读者或另一写者可能短暂占用目标。只重试提交，不重复序列化或截断旧文件。"""
    for attempt in range(10):
        try:
            os.replace(tmp_path, path)
            return
        except PermissionError as exc:
            if getattr(exc, "winerror", None) not in (5, 32) or attempt == 9:
                raise
            time.sleep(0.05)


def _atomic_write(path: Path, write: Callable[[TextIO], Any]) -> None:
    path = Path(path)
    # 保留符号链接；临时文件与目标同目录才能原子替换。
    if path.is_symlink():
        path = path.resolve()
    path.parent.mkdir(parents=True, exist_ok=True)
    mode = stat.S_IMODE(path.stat().st_mode) if path.exists() else None
    tmp_path = None
    try:
        with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent,
                                         prefix=f".{path.name}.", suffix=".tmp", delete=False) as f:
            tmp_path = Path(f.name)
            write(f)
        if mode is not None:
            os.chmod(tmp_path, mode)
        replace_settings(tmp_path, path)
    finally:
        if tmp_path is not None:
            tmp_path.unlink(missing_ok=True)


def write_local_settings(data: dict[str, Any], path: Path | None = None) -> None:
    def write(f: TextIO) -> None:
        f.write("# 由远黛网页界面保存，覆盖 config.yaml 中的同名设置。可以删除此文件恢复默认。\n")
        yaml.safe_dump(data, f, allow_unicode=True, sort_keys=False)
    _atomic_write(path or DEFAULT_LOCAL_PATH, write)


def _steps(v: Any) -> int:
    """config.yaml 里写的步数上限：不写 / 0 = 不限。"""
    try:
        n = int(v or 0)
    except (TypeError, ValueError):
        return 0
    return 0 if n <= 0 else max(MIN_STEPS, n)


def clamp_stall(v: Any) -> int:
    try:
        n = int(v) if v not in (None, "") else STALL_DEFAULT
    except (TypeError, ValueError):
        n = STALL_DEFAULT
    return max(STALL_MIN, min(STALL_MAX, n))


# 界面上已经没有、他看不到也改不了的设置（12-04 拿掉了“按任务分工”“花费”两页；12-02 他：“选项都没了，怎么可能还要保存我的设置，
# 难道要偷偷扣我的钱”）：一律不再生效，AppState.reload 还会把它们从 settings.local.yaml 里删掉（删前另存一份 hidden_settings_removed.yaml）


def drop_hidden(local: dict) -> dict:
    """从网页保存的设置里拿掉没有界面的那些：按任务选模型（复杂任务 / 后台 / 备用 / 看图 / 检查员）、花费页的一整节
（预算 / 价格 / 换模型时机 / 退一步间隔 / UE 让显卡）。拿掉以后都按代码默认值。
    改的是传进来的 local，返回拿掉了什么（没有就是空的）。"""
    return {k: local.pop(k) for k in ("routing", "cost") if k in local}


def load_settings(
    path: Path | None = None,
    env_path: Path | None = None,
    environ: Mapping[str, str] | None = None,
    local_path: Path | None = None,
) -> Settings:
    """读取设置。优先级：网页里保存的设置 > config.yaml > 代码默认值。

    API Key：真实环境变量 > .env 文件。
    """
    local = read_local_settings(local_path)
    drop_hidden(local)
    if isinstance(local.get("budget"), dict):
        # 以前网页里能设“一次任务最多几步”，现在取消了（只看有没有卡住）：网页存过的旧值不再生效
        local["budget"] = {k: v for k, v in local["budget"].items() if k not in ("max_steps", "task_time_limit")}
    raw = _deep_merge(_read_yaml(path or DEFAULT_CONFIG_PATH), local)

    # 真实环境变量优先，其次才是 .env 文件
    env: dict[str, str] = read_env_file(env_path or DEFAULT_ENV_PATH)
    env.update(os.environ if environ is None else environ)

    m = raw.get("model", {}) or {}
    b = raw.get("budget", {}) or {}
    p = raw.get("permissions", {}) or {}
    s = raw.get("search", {}) or {}

    key_env = m.get("api_key_env", "YUANDAI_API_KEY")
    working_dir = raw.get("working_dir", ".")
    wd = Path(working_dir).expanduser()
    if not wd.is_absolute():
        wd = work_base() / wd
    if _paths.installed() and not wd.is_dir():
        wd = default_workspace()                 # 以前的文件夹删掉了：用她自己的工作文件夹

    if raw.get("data_dir"):
        data_dir = Path(str(raw["data_dir"])).expanduser()
        if not data_dir.is_absolute():
            data_dir = PROJECT_ROOT / data_dir
    else:
        data_dir = DATA_DIR

    return Settings(
        data_dir=data_dir,
        base_url=m.get("base_url", "https://api.deepseek.com/v1").rstrip("/"),
        model=m.get("model", "deepseek-flash"),
        api_key=env.get(key_env, ""),
        api_key_env=key_env,
        provider=str(raw.get("provider", "") or ""),
        timeout=int(m.get("timeout", 120)),
        temperature=float(m.get("temperature", 0.7)),
        working_dir=wd,
        max_steps=_steps(b.get("max_steps")),
        tool_output_limit=int(b.get("tool_output_limit", 20000)),
        context_chars=max(0, int(b.get("context_chars", 0) or 0)),
        tool_timeout=int(b.get("tool_timeout", 120)),
        stall_timeout=clamp_stall(b.get("stall_timeout")),
        allow_shell=bool(p.get("allow_shell", False)),
        allow_skill_scripts=bool(p.get("allow_skill_scripts", False)),
        allow_read_outside_root=bool(p.get("allow_read_outside_root", False)),
        allow_write_outside_root=bool(p.get("allow_write_outside_root", False)),
        # 每件事一个文件夹：装好的程序默认开（他的工作文件夹）；git 拿下来的（开发用、测试）没设就不管
        tidy=str(raw.get("tidy_workspace", bool(_paths.installed()))).lower() not in ("off", "false", "0", "no"),
        search_provider=s.get("provider", "duckduckgo"),
        tavily_api_key=env.get(s.get("tavily_api_key_env", "TAVILY_API_KEY"), ""),
        verify="off" if str(raw.get("verify", "auto")).lower() in ("off", "false", "0", "no") else "auto",
        repair_rounds=max(0, min(3, int(b.get("repair_rounds", 1)))),
        memory_auto=str((raw.get("memory") or {}).get("auto", True)).lower() not in ("off", "false", "0", "no"),
        auto_stronger=str(raw.get("auto_stronger", True)).lower() not in ("off", "false", "0", "no"),
        evolve_rate=(lambda v: v if v in ("fast", "normal", "slow", "off") else "fast")(
            str(b.get("evolve_rate") or "fast")),
        brain=BrainConf.load(raw.get("brain")),
        network=net_resolve(raw.get("network")),
        thinking=(str(raw.get("thinking") or "auto").lower() if str(raw.get("thinking") or "auto").lower()
                  in ("auto", "on", "off", "server") else "auto"),
        reasoning_intensity=(str(raw.get("reasoning_intensity") or "standard").lower()
                             if str(raw.get("reasoning_intensity") or "standard").lower()
                             in ("quick", "standard", "deep") else "standard"),
        meaning=meaning_resolve(raw.get("meaning"), env),
        routes=routing_resolve(raw, env, clean_customs(raw.get("custom_providers"))),
        cost=cost_resolve(raw.get("cost")),
    )


if _WHERE.get("moved") and not _paths.installed():
    _pin_working_dir()

"""工具集：远黛的能力来源。

每个工具 = 一个函数 + OpenAI function-calling schema。
工具结果回传给模型，由模型决定下一步（观察-再规划）。
"""
from __future__ import annotations

import contextlib
import fnmatch
import json
import os
import re
import signal
import subprocess
import sys
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from .verify import UNKNOWN_OUTCOME


def _web_mark(outcome: str, why: str = "", **data) -> None:
    """运行账本第二批：自己上网（搜索 / 读网页）什么时候成了、什么时候没成——
    任务里的记进任务（暂时没有 run 对象，统一记程序记录，失败原因跟着记上）。"""
    try:
        from .checkup import mark
        mark(None, "web", outcome, why, **data)
    except Exception:  # noqa: BLE001 — 账本不影响正事
        pass


class OutsideRootError(Exception):
    """路径超出工作目录，且配置不允许。消息会原样回传给模型。"""


# ---------- 她自己的程序、配置、记忆：平常的工具不许直接改（2026-12-03） ----------
# 12-01 她用 edit_file 直接改了 data/mcp.json（给浏览器加 --user-data-dir，先写的还是他真正的 Edge 资料夹），
# 设置页的“给她加本事”从此认不出这一段，两张卡片都加不上。她的工作目录就是程序所在的文件夹，以前什么都能改：
# 程序代码、配置、记忆文件、Token。改程序本来有正路（fix_myself：在副本里改、程序跑全部测试、他同意才生效、能撤回），
# 换设置、接服务有设置页和 connect_platform（他同意才写进去）。直接改正在运行的这一份，改坏了没人发现、也撤不回。
# 所以：写文件的工具（write_file / edit_file / make_document）碰这些就拒绝，说清楚走哪条路；
# 命令（run_command / start_command）尽量拦明显在改这些的（重定向、复制移动删除、PowerShell 写文件、git 改代码），
# 但命令能做的事太多，拦不全——真正的边界还是“允许执行系统命令”这个开关。
# 她自己的项目文件夹、修程序用的代码副本（工作目录不在程序根目录时，工作目录里面）照常能写。
PROGRAM_PARTS = {"yuandai", "tests", "skills", "memory", "world", "money", ".git", ".github", ".venv", "config.yaml",
                 "AGENTS.md", "launch.py", "pytest.ini", "远黛.pyw"}
PROGRAM_GLOBS = (".env*", "requirements*.txt", "*.bat", "*.pyw", "*.command", "settings*.yaml")
DATA_OPEN = {"ventures", "mcp-files", "files", "media", "tmp", "outputs", "workbench"}   # data/ 里她可以写的（项目、浏览器存的、他发来的）
OWN_FILES_HINT = ("这是远黛程序自己的{what}，平常的工具不许直接改（改坏了正在运行的你，没人发现也撤不回）。"
                  "程序有毛病：用 fix_myself 记下来，在副本里改、跑过全部测试、他同意才生效。"
                  "要换设置、接外部服务、加本事：告诉他去设置里改，或者用 connect_platform 提申请（他同意才写进去）。"
                  "你自己的东西（笔记、写给他的文件）放到别的文件夹。")
_REDIRECT = re.compile(r">>?\s*\"?([^\s\"&|<>]+)")
_WRITE_VERBS = re.compile(r"(?i)(\b(copy|xcopy|robocopy|move|del|erase|ren|rename|rm|mv|cp|rmdir|rd|mklink|attrib|icacls)\b"
                          r"|set-content|add-content|out-file|remove-item|move-item|copy-item|new-item|rename-item"
                          r"|sed\s+-i|\.write_text\(|\.write\(|open\([^)]*['\"][wa]['\"+])")
_GIT_WRITE = re.compile(r"(?i)\bgit\b[^&|;]*\b(checkout|switch|reset|pull|merge|commit|stash|revert|apply|am|rebase|clean|restore|push|rm|mv)\b")
# 命令里像路径的东西（引号里的、带 / 或 \ 的）；程序自己的几个文件名单独认（“copy nul .env”）
_PATHLIKE = re.compile(r"""r?"([^"]+)"|r?'([^']+)'|([^\s"'|&;<>(),=]+)""")
_OWN_NAMES = re.compile(r"(?i)^(mcp\.json|settings[\w.-]*\.yaml|config\.yaml|\.env[\w.-]*|agents\.md)$")
# git 实际在哪个文件夹干活：前面 cd / Set-Location / pushd 去了哪，git -C 指了哪
_CD = re.compile(r"""(?i)(?:^|[;&|]\s*)(?:cd|chdir|set-location|pushd)\s+(?:/d\s+)?("[^"]+"|'[^']+'|[^\s;&|]+)""")
_GIT_DIR = re.compile(r"""(?i)\s-C\s+("[^"]+"|'[^']+'|[^\s;&|]+)""")



def _paths_in(text: str, depth: int = 0):
    """命令里每个像路径的片段；引号里的整段算一个，也再往里拆（python -c "open('yuandai/a.py','w')"）。"""
    for m in _PATHLIKE.finditer(text):
        quoted = m.group(1) if m.group(1) is not None else m.group(2)
        raw = quoted if quoted is not None else m.group(3)
        yield raw
        if quoted is not None and depth < 3:
            yield from _paths_in(quoted, depth + 1)


# ── 带脚本的技能（⑥ 沙箱，12-09）────────────────────────────────────────
# 技能能带脚本（skills.py: has_scripts），但“会执行代码”一直没有沙箱，EVOLVE.md 记着“还没做”。三层：
# ① 权限开关 allow_skill_scripts 默认关（设置 → 权限；打开算“放宽权限”，走 Windows Hello 确认那条现成的路）；
# ② 开了以后这条命令在 data/sandbox 里跑（相对的技能路径先换成绝对——cwd 换去了沙箱，不然找不到脚本）；
# ③ 命令里有写法（del/copy/重定向/…）指向沙箱外面的，报出路径、不执行（读不拦）。
# 拦不全（python -c 里能绕开路径分析）——真正的边界还是①这个开关，和 allow_shell 同一个哲学。
SKILL_SCRIPT_OFF = ("错误：带脚本的技能（会执行代码）默认关，没有执行。要开：设置 → 权限 →「带脚本的技能」"
                    "（他开着重要操作确认的话会先弹 Windows Hello）。"
                    "如果你要跑的不是技能脚本，把脚本放在技能文件夹外面再跑。")


def _skill_script_token(raw: str) -> bool:
    """命令里这个路径片段像不像“技能文件夹下的脚本”（skills/<技能>/… + 脚本后缀，或 skills/…/scripts/ 下的任何文件）。"""
    from .skills import SCRIPT_SUFFIXES
    t = str(raw or "").strip().strip("\"'").replace("\\", "/")
    parts = [x for x in t.split("/") if x]
    if len(parts) < 2 or "skills" not in parts:
        return False
    rest = parts[parts.index("skills") + 1:]
    if not rest:
        return False                                   # 就一个 “skills” 文件夹名，不算
    return "scripts" in rest or Path(parts[-1]).suffix.lower() in SCRIPT_SUFFIXES


def _is_skill_script(command: str) -> bool:
    return any(_skill_script_token(m.group(1) or m.group(2) or m.group(3) or "")
               for m in _PATHLIKE.finditer(str(command or "")))


def _sandbox_dir(data_dir) -> Path:
    d = Path(data_dir) / "sandbox"
    try:
        d.mkdir(parents=True, exist_ok=True)
    except OSError:
        pass
    return d


def _absolutize_skill_paths(command: str, base: Path) -> str:
    """cwd 要换成沙箱：命令里相对的技能路径先换成绝对的（从 data/sandbox 里按相对路径找不到脚本）。"""
    hits = [m for m in _PATHLIKE.finditer(command)
            if _skill_script_token(m.group(1) or m.group(2) or m.group(3) or "")]
    for m in reversed(hits):                            # 从后往前替换，前面的偏移不变
        raw = (m.group(1) or m.group(2) or m.group(3) or "").strip().strip("\"'")
        p = Path(raw)
        # 有根的不改写：Windows 上 "/x" 有根但 is_absolute() 是 False（没盘符）——只认 anchor 才两边平台一致
        if not raw or p.anchor:
            continue
        abs_t = str(base / p)
        rep = f'"{abs_t}"' if m.group(1) is not None else (f"'{abs_t}'" if m.group(2) is not None else abs_t)
        command = command[:m.start()] + rep + command[m.end():]
    return command


def _skill_script_writes_outside(command: str, sandbox: Path) -> str:
    """技能脚本的命令里，写法（del/copy/重定向/…）指向沙箱外面：报出那个路径（读不拦）。没有就返回空。"""
    text = str(command or "")
    if not (_WRITE_VERBS.search(text) or _REDIRECT.search(text)):
        return ""
    try:
        sb = sandbox.resolve()
    except OSError:
        return ""
    for raw in _paths_in(text):
        t = raw.strip().strip("\"'")
        if not t or t in (".", "..") or t.startswith("-") or t.startswith("%") or t.startswith("!"):
            continue
        if _skill_script_token(t):
            continue                                   # 脚本本身住在技能文件夹里：代码在沙箱外面是应该的
        try:
            p = Path(t.replace("\\", "/"))
            q = (p if p.is_absolute() else sb / p).resolve()
        except (OSError, ValueError):
            continue
        if q != sb and sb not in q.parents:
            return t
    return ""


@dataclass
class Tool:
    name: str
    description: str
    parameters: dict  # JSON Schema
    fn: Callable[..., str]
    requires_root: bool = False  # 需要限定在工作目录内
    # 只读（没有副作用）：任务中断后恢复时，结果没记下来的只读调用可以直接重做；
    # 其他调用可能已经生效，不能盲目重做。不确定的一律按“有副作用”处理。
    read_only: bool = False
    # 记账类工具（记住/纠正记忆）：不改变用户的文件或外部世界，不需要“检查员”复核完成情况
    bookkeeping: bool = False
    # 最多等多少秒（不含 TOOL_GRACE）；None = 设置里的 tool_timeout
    timeout: int | None = None
    # 属于哪一组（MCP 服务名）。工具多的组平时不发给模型，要用时她先 open_tools（见 ToolRegistry.schemas）
    group: str = ""
    # 影响多大：high = 做了收不回来（precheck.py：这个任务里第一次用之前先对一下他立过的规矩）。
    # 空 = 按 precheck.impact_of 推断（内置名单 + MCP 工具名里的动作）
    impact: str = ""
    # 点了“停止这一步”以后自己会停下、把已经做到的交回来（派出去查 research.py）：Agent 等它收尾，不直接丢掉
    winds_down: bool = False
    # 什么时候用一句话（B 线，12-09）：open_tools 打开组时列给她看；MCP 工具不填
    when_to_use: str = ""


# 一组工具（一个 MCP 服务）有这么多个以上：平时只在系统提示里列一行，她要用时先调 open_tools 打开。
# 每次问模型都要把全部工具说明发一遍，Unreal MCP 这种几十个工具的说明很长，聊天时带着它们白花钱。
LAZY_GROUP_MIN = 8
OPEN_TOOLS = "open_tools"
BLOCKED_STATUS = (401, 403, 412, 418, 429, 451)   # 网站拒绝程序直接读（web_fetch）


# 遍历目录时不进去的文件夹（依赖、缓存、构建产物：又大又不是用户写的）
SKIP_DIRS = {"node_modules", "__pycache__", ".git", ".venv", "venv", "Intermediate", "DerivedDataCache", "Binaries",
             "Saved", ".mypy_cache", ".pytest_cache", "dist", "build", "target"}
SEARCH_MAX_BYTES = 2_000_000          # 比这大的文件不搜内容（多半是数据或二进制）
SEARCH_MAX_DOCS = 60                  # 一次搜索最多把几个文档（PDF、Word……）转成文字来搜
RUN_HEAD, RUN_TAIL = 2000, 6000       # 命令输出太长时留开头和结尾（报错一般在最后）


def read_text(p: Path) -> tuple[str, str]:
    """读文本文件，返回 (内容, 编码)。先按 UTF-8（带不带 BOM 都行），不是再按 GB18030（中文 Windows 上记事本、Excel 存的文件）。"""
    data = p.read_bytes()
    if data.startswith(b"\xef\xbb\xbf"):
        return data[3:].decode("utf-8", errors="replace"), "utf-8-sig"
    try:
        return data.decode("utf-8"), "utf-8"
    except UnicodeDecodeError:
        pass
    try:
        return data.decode("gb18030"), "gb18030"
    except UnicodeDecodeError:
        return data.decode("utf-8", errors="replace"), "utf-8"


def looks_binary(p: Path) -> bool:
    try:
        with p.open("rb") as f:
            return b"\0" in f.read(4096)
    except OSError:
        return True


def decode_output(data: bytes) -> str:
    """命令输出：UTF-8 优先，不是就按系统编码（中文 Windows 是 GBK）。"""
    if not data:
        return ""
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError:
        pass
    for enc in ("gb18030",) if sys.platform == "win32" else ():
        try:
            return data.decode(enc)
        except UnicodeDecodeError:
            pass
    return data.decode("utf-8", errors="replace")


def clip_middle(text: str, head: int = RUN_HEAD, tail: int = RUN_TAIL) -> str:
    if len(text) <= head + tail + 200:
        return text
    return (text[:head] + f"\n…（中间省略了 {len(text) - head - tail} 字符；要看全部就把输出写进文件再分段读）…\n"
            + text[-tail:])


def command_env(**extra: str) -> dict[str, str]:
    """她跑命令用的环境：中文按 UTF-8 输出；`python` / `pip` 先找远黛自己用的这个 Python（.venv）。
    他电脑上系统自带的 Python 3.14 没装 pandas、akshare，技能脚本写 `python xxx.py` 时用的却是它，一跑就缺模块（2026-11-30）。"""
    env = {**os.environ, "PYTHONIOENCODING": "utf-8", "PYTHONUTF8": "1", **extra}
    from .net import NET
    for k in NET.dead_env:                  # 环境变量里的代理端口没开（Clash 关着）：别让她的命令都连不上
        if k not in extra:
            env.pop(k, None)
    own = str(Path(sys.executable).resolve().parent) if sys.executable else ""
    if own:
        key = next((k for k in env if k.upper() == "PATH"), "PATH")
        parts = [x for x in str(env.get(key) or "").split(os.pathsep) if x]
        if not parts or os.path.normcase(parts[0]) != os.path.normcase(own):
            env[key] = os.pathsep.join([own] + [x for x in parts if os.path.normcase(x) != os.path.normcase(own)])
        if os.environ.get("VIRTUAL_ENV") is None and (Path(own).parent / "pyvenv.cfg").is_file():
            env["VIRTUAL_ENV"] = str(Path(own).parent)
    return env


def kill_tree(proc: subprocess.Popen) -> None:
    """连同它启动的子进程一起结束（只结束 shell 的话，它跑起来的程序还会在后台占着）。"""
    try:
        if sys.platform == "win32":
            subprocess.run(["taskkill", "/T", "/F", "/PID", str(proc.pid)], capture_output=True, timeout=15, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        else:
            os.killpg(proc.pid, signal.SIGKILL)
    except (OSError, subprocess.SubprocessError):
        pass
    try:
        proc.kill()
    except OSError:
        pass


def _skip_dir(name: str) -> bool:
    return name.startswith(".") or name in SKIP_DIRS


# 工具自己的超时之外再多等几秒，让工具有机会自己报告“超时”；超过就不再等它（见 Agent._exec_tool）
TOOL_GRACE = 15


SHELL_TOOLS = ("run_command", "start_command", "check_command", "stop_command")
_SKIP_DIRS = {"node_modules", ".git", ".venv", "__pycache__", "edge-profile"}


def find_named(roots, name: str, max_dirs: int = 3000) -> list[Path]:
    """在几个文件夹里按文件名找（路径写错、文件名对的时候用）。跳过 node_modules 这类大文件夹，最多看 max_dirs 个文件夹。
    新的在前。"""
    name = Path(str(name or "").replace("\\", "/")).name
    if not name:
        return []
    found: list[Path] = []
    for root in roots:
        if root is None or not Path(root).is_dir():
            continue
        n = 0
        for here, dirs, files in os.walk(root):
            dirs[:] = [d for d in dirs if d not in _SKIP_DIRS]
            if name in files:
                found.append(Path(here) / name)
            n += 1
            if n >= max_dirs:
                break
    uniq = {q.resolve(): q for q in found}
    return sorted(uniq.values(), key=lambda q: q.stat().st_mtime, reverse=True)


# 模型常把别的工具集里的参数名带过来（云端记录 12-03～12-06：read_file 带 offset / limit / cwd，
# run_command 带 name，search_files 带 max_results / output_mode），以前整次调用报“参数不对”，
# 她只好绕路（12-06 她改自己代码时 edit_file 读不到行号，写了 6 个临时补丁脚本）。
# 意思一样的换成本工具的名字；没有对应的丢掉，结果后面说一声。
ARG_ALIASES = {
    "start_line": ("offset", "start", "line", "from_line", "line_start", "begin"),
    "max_lines": ("limit", "lines", "num_lines", "line_count", "count", "n"),
    "path": ("file", "file_path", "filepath", "filename", "dir", "directory"),
    "pattern": ("query", "regex_pattern", "search"),
    "content": ("text", "contents", "data"),
    "command": ("cmd",),
}


def fit_arguments(fn, arguments: dict) -> tuple[dict, list[str]]:
    """→ (能直接传给 fn 的参数, 丢掉的参数名)。fn 收 **kwargs 的原样传。"""
    import inspect
    try:
        params = inspect.signature(fn).parameters
    except (TypeError, ValueError):
        return arguments, []
    if any(p.kind is inspect.Parameter.VAR_KEYWORD for p in params.values()):
        return arguments, []
    out, dropped = {}, []
    for k, v in arguments.items():
        if k in params:
            out[k] = v
    for k, v in arguments.items():
        if k in params:
            continue
        target = next((t for t, names in ARG_ALIASES.items() if k in names and t in params and t not in out), "")
        if target:
            out[target] = v
        elif k == "cwd" and "path" in params and v:
            continue                       # 下面和 path 拼起来
        else:
            dropped.append(k)
    cwd = arguments.get("cwd") if "cwd" not in params else None
    if cwd and "path" in params:
        from pathlib import PureWindowsPath, PurePosixPath
        p = str(out.get("path") or ".")
        if not (PureWindowsPath(p).is_absolute() or PurePosixPath(p).is_absolute()):
            out["path"] = str(Path(str(cwd)) / p) if p != "." else str(cwd)
    elif cwd:
        dropped.append("cwd")
    return out, dropped


class ToolRegistry:
    def __init__(self, settings):
        self.settings = settings
        self._tools: dict[str, Tool] = {}
        # 动态工具来源（如 MCP 服务）：每次取工具列表时调用，连接变化后自动更新
        self._providers: list[Callable[[], list[Tool]]] = []
        # 已经打开的工具组。同一段对话里一直开着（Agent 换了对话才清空）：工具列表在提示最前面，
        # 以前每句话都清空，下一句列表变短、再打开又变长，本机模型每次都得从头重读整段提示（12-06 云端：195 个任务开过组）
        self.opened: set[str] = set()
        self.opened_for = ""
        # 现在用不了、系统提示里也不提的（没填 Key 的 draw_image）：收起来的工具目录里也不列（Agent 设）
        self.quiet: Callable[[], set[str]] | None = None
        self.keep: set[str] = set()        # 这个她一直要在手边的（做调研项目的她：start_venture 是主要工具，不收）
        self.read_also: list[Path] = []    # 工作目录外也能读的（做项目时：共用浏览器存文件的 data/mcp-files）
        # 她自己用工具时摸索出的经验（detours.py）：{工具名: [经验]}，写进那个工具的说明里
        self.notes: Callable[[], dict[str, list[str]]] | None = None
        # 工作台（workbench.py）：改他的 git 项目先拿副本、改别的文件先留底。Agent 每个任务开始时设 task_id
        self.workbench = None
        self.task_id = ""
        self.source_watch = None    # 源变化监控（source_diff.py）：web_fetch 成功后登记快照，agent 挂上
        self._bench_notes: list[str] = []
        self._register_defaults()
        self._add(Tool(
            name=OPEN_TOOLS,
            when_to_use="要用的工具没在列表里、系统提示“收起来的工具”提到某组时，先打开它",
            description="打开一组收起来的工具（系统提示“收起来的工具”里列的组，每组写了什么时候用）。打开后下一步就能看到参数、"
                        "调用这组工具；同一段对话里打开一次就够了。",
            parameters={"type": "object", "properties": {"name": {"type": "string", "description": "组名"}},
                        "required": ["name"]},
            fn=self._open_group, read_only=True, bookkeeping=True))

    # ---------- 注册 ----------

    def _add(self, tool: Tool):
        self._tools[tool.name] = tool

    def register(self, tool: Tool) -> None:
        """注册额外的工具（技能等）。"""
        self._add(tool)

    def drop(self, *names: str) -> None:
        """拿掉几个内置工具（考试 / 练习时不让她上网：evals.run_task）。"""
        for n in names:
            self._tools.pop(n, None)

    def add_provider(self, provider: Callable[[], list[Tool]]) -> None:
        self._providers.append(provider)

    def all_tools(self) -> dict[str, Tool]:
        tools = dict(self._tools)
        for provider in self._providers:
            try:
                extra = provider()
            except Exception:  # noqa: BLE001 — 外部来源出错不能影响内置工具
                continue
            for t in extra:
                tools.setdefault(t.name, t)
        return tools

    def _register_defaults(self):
        self._add(Tool(
            name="read_file",
            when_to_use="要看文件内容时；PDF/Word/Excel/PPT 直接读（要改用 edit_file）",
            description="读取文件内容。返回带行号的内容（行号和“│”不是文件内容）。用于查看已有文件、文档、代码。"
                        "PDF、Word（.docx）、Excel（.xlsx）、PPT（.pptx）会自动转成文字再读（只能读，改要另外写文件）。"
                        "长文件分段读：看结尾的提示接着用 start_line。",
            parameters={
                "type": "object",
                "properties": {
                    "path": {"type": "string", "description": "文件路径，相对工作目录"},
                    "start_line": {"type": "integer", "description": "起始行，默认 1"},
                    "max_lines": {"type": "integer", "description": "最多读取行数，默认 400"},
                },
                "required": ["path"],
            },
            fn=self._read_file,
            read_only=True,
            requires_root=True,
        ))

        self._add(Tool(
            name="write_file",
            when_to_use="新建文件或整个重写时；只改一段一律用 edit_file",
            description="创建新文件或完整覆盖已有文件。适合写新文件；改已有文件的一部分用 edit_file（更准，不会误删别的内容）。",
            parameters={
                "type": "object",
                "properties": {
                    "path": {"type": "string", "description": "文件路径，相对工作目录"},
                    "content": {"type": "string", "description": "文件完整内容"},
                },
                "required": ["path", "content"],
            },
            fn=self._write_file,
            requires_root=True,
        ))

        self._add(Tool(
            name="make_document",
            when_to_use="他要真正的 Word/Excel 产物时（报告/清单/表格/账单），不要用 write_file 写文本糊弄",
            description="生成 Word（.docx）或 Excel（.xlsx）文件。用户要 Word / Excel（报告、方案、清单、表格、账单……）就用它，不要用 write_file。"
                        "Word：content 写 Markdown（# 标题、段落、- 列表、1. 编号、| 表格 |、**加粗**、> 引用、``` 代码块、--- 分隔线）。"
                        "Excel：content 写 Markdown 表格，第一行是表头；表格前一行写“## 工作表名”可以分几个工作表；"
                        "数字直接写数字（能求和），12% 是百分比，2026-11-28 是日期，= 开头是公式（如 =SUM(C2:C9)）。"
                        "写完会读回来给你核对。已有同名文件不覆盖，确定要覆盖（先问过用户）才设 overwrite=true。",
            parameters={
                "type": "object",
                "properties": {
                    "path": {"type": "string", "description": "文件路径，相对工作目录，以 .docx 或 .xlsx 结尾"},
                    "content": {"type": "string", "description": "Word 用 Markdown 正文；Excel 用 Markdown 表格（或 CSV）"},
                    "overwrite": {"type": "boolean", "description": "已有同名文件时是否覆盖，默认 false"},
                },
                "required": ["path", "content"],
            },
            fn=self._make_document,
            requires_root=True,
        ))

        self._add(Tool(
            name="edit_file",
            when_to_use="已有文件改一段时；old_text 必须一字不差且唯一",
            description="修改已有文件里的一段：把 old_text 原样替换成 new_text。old_text 必须和文件里一字不差"
                        "（包括空格、缩进、换行；不要带 read_file 显示的行号），并且在文件里只出现一次——"
                        "不唯一时多带几行上下文；确实要全部替换时 replace_all=true。改完会显示改动附近的内容，看一眼确认对了。"
                        "new_text 为空就是删掉这段。",
            parameters={
                "type": "object",
                "properties": {
                    "path": {"type": "string", "description": "文件路径，相对工作目录"},
                    "old_text": {"type": "string", "description": "要替换的原文（一字不差）"},
                    "new_text": {"type": "string", "description": "替换成的内容"},
                    "replace_all": {"type": "boolean", "description": "替换所有出现的地方，默认 false"},
                },
                "required": ["path", "old_text", "new_text"],
            },
            fn=self._edit_file,
            requires_root=True,
        ))

        self._add(Tool(
            name="find_files",
            when_to_use="不知道文件在哪、按名字/通配符找时",
            description="按文件名找文件（通配符，如 *.py、report*.docx、**/config.yaml），返回路径、大小、修改时间，新的在前。"
                        "不知道文件在哪时先用它。",
            parameters={
                "type": "object",
                "properties": {
                    "pattern": {"type": "string", "description": "文件名通配符"},
                    "path": {"type": "string", "description": "从哪个目录找，相对工作目录，默认 ."},
                },
                "required": ["pattern"],
            },
            fn=self._find_files,
            read_only=True,
            requires_root=True,
        ))

        self._add(Tool(
            name="list_files",
            when_to_use="想先看看某个文件夹里有什么时",
            description="列出文件夹内的文件和子文件夹（递归，最多指定层数）。",
            parameters={
                "type": "object",
                "properties": {
                    "path": {"type": "string", "description": "目录，相对工作目录，默认 ."},
                    "depth": {"type": "integer", "description": "递归层数，默认 2，最大 4"},
                },
            },
            fn=self._list_files,
            read_only=True,
            requires_root=True,
        ))

        self._add(Tool(
            name="search_files",
            when_to_use="在文件内容里找文字/正则时（也含 PDF/Word 里的字）",
            description="在文件内容里搜索文字（不区分大小写），返回 文件:行号: 内容。适合在资料堆、代码里找信息。"
                        "PDF、Word、Excel、PPT 里的文字也会搜（行号对应 read_file 读这个文档时的行号）。"
                        "regex=true 时 pattern 按正则表达式。跳过其他二进制文件和依赖、缓存文件夹。",
            parameters={
                "type": "object",
                "properties": {
                    "pattern": {"type": "string", "description": "要搜索的文字"},
                    "path": {"type": "string", "description": "目录或单个文件，相对工作目录，默认 ."},
                    "file_types": {"type": "string", "description": "只搜这些扩展名，逗号分隔，如 md,py,txt"},
                    "regex": {"type": "boolean", "description": "pattern 是正则表达式，默认 false"},
                },
                "required": ["pattern"],
            },
            fn=self._search_files,
            read_only=True,
            requires_root=True,
        ))

        self._add(Tool(
            name="run_command",
            when_to_use="短命令（脚本/测试/git），几十秒能跑完时",
            description="在工作目录执行系统命令（Windows 上默认由 cmd 执行，shell=powershell 时由 PowerShell；Linux/macOS 上由 sh）。"
                        "适合跑脚本、测试、git、数据处理。返回退出码和输出（太长时保留开头和结尾）。"
                        "命令不能等键盘输入（没有输入，会直接读到结束）。要跑很久的（装依赖、编译、长测试、大批数据）"
                        "或一直不退出的（本机服务、监视器）用 start_command 放到后台。"
                        "注意：命令会真正执行；默认关闭，需用户在配置中开启。",
            parameters={
                "type": "object",
                "properties": {
                    "command": {"type": "string", "description": "要执行的命令"},
                    "timeout": {"type": "integer", "description": "超时秒数，默认见配置，最长 600"},
                    "cwd": {"type": "string", "description": "在哪个目录里执行，相对工作目录，默认工作目录"},
                    "shell": {"type": "string", "enum": ["cmd", "powershell"],
                              "description": "只在 Windows 上有用：cmd（默认）或 powershell"},
                },
                "required": ["command"],
            },
            fn=self._run_command,
        ))

        bg = {"type": "object", "properties": {"job_id": {"type": "string", "description": "start_command 返回的编号"}},
              "required": ["job_id"]}
        self._add(Tool(
            name="start_command",
            when_to_use="要跑很久或一直不退出的命令放后台时",
            description="把要跑很久或一直不退出的命令放到后台跑，马上返回编号和开头几秒的输出，你可以接着做别的事、"
                        "也可以先回答用户。之后用 check_command 看进度和结果（可以让它最多等一会儿），不要了用 stop_command 结束。"
                        "这次回答完命令也还在跑；之后每句话的背景里会列出它。一般的短命令用 run_command。"
                        "和 run_command 一样会真正执行，需用户开启“允许运行命令”。",
            parameters={
                "type": "object",
                "properties": {
                    "command": {"type": "string", "description": "要执行的命令"},
                    "name": {"type": "string", "description": "给它起个短名字，比如“装依赖”“跑全部测试”"},
                    "cwd": {"type": "string", "description": "在哪个目录里执行，相对工作目录，默认工作目录"},
                    "shell": {"type": "string", "enum": ["cmd", "powershell"],
                              "description": "只在 Windows 上有用：cmd（默认）或 powershell"},
                },
                "required": ["command"],
            },
            fn=self._start_command,
        ))
        self._add(Tool(
            name="check_command",
            when_to_use="看后台命令进度和结果时；wait 秒可等它跑完",
            description="看一个后台命令现在怎么样：还在跑还是结束了、退出码、最新的输出。wait 秒数内跑完就马上返回，"
                        "没跑完到时间也返回（最多 600 秒）；只想瞄一眼就不填。不填 job_id 列出所有后台命令。",
            parameters={"type": "object", "properties": {
                "job_id": {"type": "string", "description": "start_command 返回的编号；不填就列出全部"},
                "wait": {"type": "integer", "description": "最多等几秒等它跑完，默认 0，最多 600"}}},
            fn=self._check_command, read_only=True,
        ))
        self._add(Tool(
            name="stop_command",
            when_to_use="结束一个后台命令（含子程序）时",
            description="结束一个后台命令（连同它启动的子程序）。",
            parameters=bg, fn=self._stop_command,
        ))

        self._add(Tool(
            name="web_search",
            when_to_use="要查最新资料、核验事实时，先搜再读网页",
            description="联网搜索，返回标题、网址和摘要列表。用于查最新资料、事实核验。",
            parameters={
                "type": "object",
                "properties": {"query": {"type": "string", "description": "搜索词"}},
                "required": ["query"],
            },
            fn=self._web_search,
            read_only=True,
        ))

        self._add(Tool(
            name="web_fetch",
            when_to_use="已知具体网址、要读那页原文时",
            description="打开一个网址，读取正文文本（前若干字）。用于细读搜索结果里的具体页面。",
            parameters={
                "type": "object",
                "properties": {"url": {"type": "string", "description": "网址"}},
                "required": ["url"],
            },
            fn=self._web_fetch,
            read_only=True,
        ))

    # ---------- 分发 ----------

    def lazy_groups(self, tools: dict[str, Tool] | None = None) -> dict[str, list[str]]:
        """平时不发给模型的组：{组名: [工具名]}。内置的按 toolbox.GROUPS 收（几个都收）；外部服务的工具多才收。"""
        from .toolbox import group_of
        tools = tools or self.all_tools()
        shell = getattr(self.settings, "allow_shell", False)
        groups: dict[str, list[str]] = {}
        builtin: dict[str, list[str]] = {}
        for t in tools.values():
            if not shell and t.name in SHELL_TOOLS:
                continue                    # 没开“允许运行命令”：根本用不了，也不列
            mine = "" if t.group or t.name in self.keep else group_of(t.name)
            if mine:
                builtin.setdefault(mine, []).append(t.name)
            elif t.group:
                groups.setdefault(t.group, []).append(t.name)
        from .toolbox import GROUPS
        builtin = {g: builtin[g] for g in GROUPS if g in builtin}          # 按 toolbox 里写的顺序：系统提示这段字每次一样
        return {**builtin, **{g: names for g, names in sorted(groups.items()) if len(names) >= LAZY_GROUP_MIN}}

    def open_mentioned(self, text: str) -> list[str]:
        """程序说给她的话里点了名的收起来的工具（“用 check_command 看结果”“用 workbench_finish 合并”）：打开它们那组。
        这时候她马上就要用，得在工具列表里（模型一般只调列表里有的）。返回新打开的组。"""
        if not text:
            return []
        new = []
        for g, names in self.lazy_groups().items():
            if g not in self.opened and any(re.search(rf"(?<![A-Za-z_]){re.escape(n)}(?![A-Za-z_])", text) for n in names):
                self.opened.add(g)
                new.append(g)
        return new

    def group_for(self, name: str) -> str:
        """这个工具收在哪个组（一直在列表里的是 ""）。"""
        return next((g for g, names in self.lazy_groups().items() if name in names), "")

    def schemas(self, lazy: bool = False) -> list[dict]:
        """OpenAI tools 格式。lazy=True：工具多的组只发已经打开（open_tools）的。"""
        tools = self.all_tools()
        hidden = set()
        if lazy:
            for g, names in self.lazy_groups(tools).items():
                if g not in self.opened:
                    hidden.update(names)
        elif OPEN_TOOLS in tools:
            hidden.add(OPEN_TOOLS)
        if lazy and not self.lazy_groups(tools):
            hidden.add(OPEN_TOOLS)
        if not getattr(self.settings, "allow_shell", False):
            hidden.update(SHELL_TOOLS)      # 没开“允许运行命令”：不发给模型（用不了，还白占两千字，本机模型每次都要多读）
        notes: dict[str, list[str]] = {}
        if self.notes is not None:
            try:
                notes = self.notes() or {}
            except Exception:  # noqa: BLE001 — 记忆读不了也不能影响用工具
                notes = {}
        from .detours import describe
        from .memory import as_him       # 工具说明里也不叫他“用户”（她看着说明说话，会跟着叫）

        def him(v):
            if isinstance(v, dict):
                return {k: (as_him(x) if k == "description" and isinstance(x, str) else him(x)) for k, x in v.items()}
            return [him(x) for x in v] if isinstance(v, list) else v
        return [
            {
                "type": "function",
                "function": {
                    "name": t.name,
                    "description": as_him(describe(t.description, notes.get(t.name) or [])),
                    "parameters": him(t.parameters),
                },
            }
            for t in tools.values() if t.name not in hidden
        ]

    def lazy_prompt(self) -> str:
        """系统提示里的一段：收起来的工具组（每组什么时候用）+ 容易拿错的几种怎么选（toolbox.py）。
        只跟装了哪些工具有关、跟打开了哪组无关：同一段对话里这段字不变，不打断本机模型接着读。"""
        from .toolbox import BROWSER_HINT, CHOOSE, GROUPS, MCP_WHEN
        tools = self.all_tools()
        try:
            quiet = self.quiet() if self.quiet is not None else set()
        except Exception:  # noqa: BLE001 — 查不了就都列
            quiet = set()
        groups = {g: [n for n in names if n not in quiet] for g, names in self.lazy_groups(tools).items()}
        groups = {g: names for g, names in groups.items() if names}
        lines: list[str] = []
        if groups:
            lines += ["## 收起来的工具",
                      "下面这些平时不在你的工具列表里。哪组用得上你自己判断：先 open_tools(name=组名) 打开，下一步就能看到参数、调用"
                      "（同一段对话里打开一次就够）；用不上就别打开。知道名字直接调用也行，会顺手替你打开。"]
            for g, names in groups.items():
                when = GROUPS[g][0] if g in GROUPS else MCP_WHEN.get(g, "")
                if g in GROUPS:
                    lines.append(f"- {g}（{'、'.join(names)}）：{when}")
                    continue
                short = [n.split("__", 1)[-1] for n in names[:12]]
                more = f" 等 {len(names)} 个" if len(names) > 12 else f"，共 {len(names)} 个"
                lines.append(f"- {g}（外部服务：{'、'.join(short)}{more}）" + (f"：{when}" if when else ""))
        shell = getattr(self.settings, "allow_shell", False)
        browser = BROWSER_HINT if any(n.startswith("browser__") for n in tools) else ""
        choose = [text.replace("{browser}", browser) for names, text in CHOOSE
                  if all(n in tools and (shell or n not in SHELL_TOOLS) for n in names)]
        if choose:
            lines += ["## 拿哪个工具", *[f"- {t}" for t in choose]]
        return "\n".join(lines)

    def _open_group(self, name: str = "") -> str:
        groups = self.lazy_groups()
        name = str(name or "").strip()
        if name not in groups and self.group_for(name):
            name = self.group_for(name)          # 给的是组里的一个工具名：打开它那组
        if name not in groups:
            tools = self.all_tools()
            small = [n for n, t in tools.items() if t.group == name]
            if small:      # 外部服务工具少，本来就一直在列表里（12-06 云端：她 9 次去开 cloudflare 都报错）
                return f"{name} 的工具一直在你的列表里，不用打开，直接调用：{'、'.join(small)}"
            if name in tools:
                return f"{name} 一直在你的列表里，不用打开，直接调用。"
            return f"错误：没有叫 {name} 的工具组。可以打开的：{'、'.join(groups) or '（没有）'}"
        self.opened.add(name)
        msg = f"已打开 {name} 的 {len(groups[name])} 个工具，现在可以直接调用：{'、'.join(groups[name])}"
        tools = self.all_tools()             # 每个工具什么时候用一句话（有才列，MCP 工具没有）
        hints = [(n, tools[n].when_to_use) for n in groups[name] if n in tools and tools[n].when_to_use]
        if hints:
            msg += "\n每个工具什么时候用：\n" + "\n".join(f"- {n}：{w}" for n, w in hints)
        return msg

    def reopen_from(self, messages: list[dict]) -> None:
        """接着做一个任务时：上次打开过的组（调过 open_tools，或用过组里的工具）重新打开。"""
        groups = self.lazy_groups()
        owner = {n: g for g, names in groups.items() for n in names}
        for m in messages:                  # 只加不减：这段对话里已经开着的照样开着（列表不变短）
            for tc in (m.get("tool_calls") or []) if m.get("role") == "assistant" else []:
                fn = tc.get("function") or {}
                name = fn.get("name") or tc.get("name", "")
                if name in owner:
                    self.opened.add(owner[name])
                elif name == OPEN_TOOLS:
                    args = fn.get("arguments") if fn else tc.get("arguments")
                    try:
                        args = json.loads(args) if isinstance(args, str) else (args or {})
                    except ValueError:
                        args = {}
                    if isinstance(args, dict) and args.get("name") in groups:
                        self.opened.add(args["name"])

    def is_bookkeeping(self, name: str) -> bool:
        tool = self.all_tools().get(name)
        return bool(tool and tool.bookkeeping)

    def winds_down(self, name: str) -> bool:
        tool = self.all_tools().get(name)
        return bool(tool and tool.winds_down)

    def is_read_only(self, name: str) -> bool:
        tool = self.all_tools().get(name)
        return bool(tool and tool.read_only)

    def impact(self, name: str) -> str:
        """high = 做了收不回来（precheck.py）。"""
        from .precheck import impact_of
        tool = self.all_tools().get(name)
        if tool is None:
            return ""
        return impact_of(name, tool.read_only, getattr(tool, "impact", ""))

    def description(self, name: str) -> str:
        tool = self.all_tools().get(name)
        return tool.description if tool else ""

    def deadline(self, name: str, arguments: dict) -> float:
        """这次调用最多等多少秒。run_command 按它自己的 timeout 参数（最长 600 秒）。"""
        tool = self.all_tools().get(name)
        base = tool.timeout if tool is not None and tool.timeout else self.settings.tool_timeout
        if name == "run_command":
            try:
                base = min(int((arguments or {}).get("timeout") or self.settings.tool_timeout), 600)
            except (TypeError, ValueError):
                base = self.settings.tool_timeout
        elif name == "check_command":           # 让它等多久就多给多久
            try:
                base = max(float(base), min(int((arguments or {}).get("wait") or 0), 600) + 10)
            except (TypeError, ValueError):
                pass
        elif tool is not None and tool.group and "__" in name:   # MCP 工具自己写了要等多久（云电脑 exec 最多 600 秒）：照它的
            from .mcp_client import call_timeout
            base = max(float(base), call_timeout(arguments))
        return float(base) + TOOL_GRACE

    def _closest(self, name: str, tools: dict[str, Tool]) -> str:
        """猜错工具名时（12-01 云端：她叫了 browser__browser_screenshot，其实是 browser__browser_take_screenshot）：
        先说最像的那个，不用她在一长串名字里找。"""
        import difflib
        names = list(tools)
        tail = name.split("__")[-1]
        near = difflib.get_close_matches(name, names, n=2, cutoff=0.6)
        if not near:   # 前缀一样、后半截像（“screenshot” 在 “take_screenshot” 里）
            same = [n for n in names if n.split("__")[0] == name.split("__")[0] and "__" in n]
            near = [n for n in same if tail and (tail in n.split("__")[-1] or n.split("__")[-1] in tail)][:2]
        if not near:
            return ""
        lazy = self.lazy_groups(tools)
        g = tools[near[0]].group
        first = f"（先 {OPEN_TOOLS}(name={g})）" if g and g in lazy and g not in self.opened else ""
        return f"你要的多半是 {' 或 '.join(near)}{first}。"

    @staticmethod
    def _params_of(tool: Tool) -> str:
        """收起来的工具她没看过参数就调用、参数又不对：把真正的参数告诉她。"""
        need = tool.parameters.get("required") or []
        params = "、".join(f"{k}（{'必填' if k in need else '可选'}）" for k in (tool.parameters.get("properties") or {}))
        return f"。它的参数：{params}" if params else ""

    def call(self, name: str, arguments: dict) -> str:
        tools = self.all_tools()
        tool = tools.get(name)
        if tool is None:
            return f"错误：未知工具 {name}。{self._closest(name, tools)}可用工具：{', '.join(tools)}"
        self._bench_notes = []
        hidden = self.group_for(name)
        hidden = hidden if hidden and hidden not in self.opened else ""
        if hidden:
            self.opened.add(hidden)         # 她知道名字直接调用了收起来的工具：照做，顺手打开那组（下一步看得到参数）
        arguments, dropped = fit_arguments(tool.fn, arguments or {})
        try:
            result = tool.fn(**arguments)
        except OutsideRootError as e:
            return f"错误：{e}"
        except TypeError as e:
            return f"错误：工具 {name} 参数不对：{e}" + (self._params_of(tool) if hidden else "")
        except Exception as e:  # 工具失败要回传给模型让它恢复，不能崩
            return f"错误：工具 {name} 执行失败：{type(e).__name__}: {e}"
        result = result or ""
        if dropped:
            self._bench_notes.append(f"（没有 {'、'.join(dropped)} 这个参数，这次没用上{self._params_of(tool) if hidden else ''}）")
        if self._bench_notes:
            result = result + "\n" + "\n".join(dict.fromkeys(self._bench_notes))   # 放后面：“错误：”开头的照样认得出
            self._bench_notes = []
        limit = self.settings.tool_output_limit
        if len(result) > limit:
            result = result[:limit] + f"\n…（输出过长已截断，共 {len(result)} 字符）"
        return result

    # ---------- 内部实现 ----------

    def _root(self) -> Path:
        return self.settings.working_dir.resolve()

    def _inside_root(self, p: Path) -> bool:
        """p 是否在工作目录内。先解析符号链接，指向外面的链接算在外面。"""
        root = self._root()
        p = p.resolve()
        return p == root or root in p.parents

    def _received(self, p: Path) -> bool:
        """他在对话里发来的文件（存在 data/files，见 documents.py）、外部工具（浏览器等）存下的文件（data/mcp-files，
        见 mcp_client.work_dir）：在工作目录外，也可以读。"""
        boxes = [Path(self.settings.data_dir) / name for name in ("files", "mcp-files")] + list(self.read_also)
        for box in boxes:
            box = Path(box).resolve()
            if p == box or box in p.parents:
                return True
        return False

    def _own_part(self, p: Path) -> str:
        """p 是不是远黛程序自己的东西（代码 / 配置 / 记忆和状态）：是的话返回是什么，不是返回 ""。"""
        from .config import PROJECT_ROOT
        p = p.resolve()
        wd, root = self._root(), PROJECT_ROOT.resolve()
        data = Path(self.settings.data_dir).resolve()
        # 她自己的项目文件夹、修程序用的代码副本（在程序文件夹 / 数据文件夹里面）。
        # 工作目录要是比它们大（比如设成了整个用户文件夹），数据和代码照样护着——数据现在不在程序文件夹里了
        if wd != root and (p == wd or wd in p.parents) and (root in wd.parents or data in wd.parents):
            return ""
        if p == data or data in p.parents:
            rel = p.relative_to(data).parts
            return "" if rel and rel[0] in DATA_OPEN else "数据（记忆、设置、任务记录、外部服务配置）"
        if p == root or root in p.parents:
            rel = p.relative_to(root).parts
            if not rel:
                return ""
            first = rel[0]
            if first in PROGRAM_PARTS or (len(rel) == 1 and any(fnmatch.fnmatch(first, g) for g in PROGRAM_GLOBS)):
                return "代码和配置"
        return ""

    def _command_touches_own(self, command: str, where: Path) -> str:
        """命令是不是明显在改程序自己的东西（拦得住常见写法，拦不全）。

        12-01～12-02 云端 9 次拦错（她 fix002 自己记下的）：
        - `cd /d C:\\…\\alaxee-Personal-Site && git push`、`git -C 别的项目 commit`——git 改的是别的项目，
          以前只看命令在哪个文件夹里启动，不看 cd / -C 去了哪；
        - 从 data\\ventures 里拷文件去别处——以前见到路径里有 “YuanDai\\” 就当成程序代码（程序文件夹、数据文件夹的名字里都有）。
        现在按命令里真写到的路径判断：git 看它实际在哪个文件夹干活；拷贝、删除、写入看命令里出现的每个路径是不是程序自己的东西
        （项目文件夹、浏览器存的、他发来的照常能动）。"""
        from .config import PROJECT_ROOT
        text = str(command or "")
        here = Path(where).resolve()
        root = PROJECT_ROOT.resolve()

        def place(raw: str, base: Path) -> Path:
            t = Path(raw.strip().strip("\"'").replace("\\", "/"))
            try:
                return (t if t.is_absolute() else base / t).resolve()
            except (OSError, ValueError):
                return base / "?"

        if self._root() == root:
            for m in _GIT_WRITE.finditer(text):
                at = here
                for c in _CD.finditer(text[:m.start()]):
                    at = place(c.group(1), at)
                dash_c = _GIT_DIR.search(m.group(0))
                if dash_c:
                    at = place(dash_c.group(1), at)
                if at == root or root in at.parents:
                    return "代码（git 会改正在运行的这一份）"
        for target in _REDIRECT.findall(text):
            if self._own_part(place(target, here)):
                return "代码和配置"
        if _WRITE_VERBS.search(text):
            for raw in _paths_in(text):
                if not (("/" in raw or "\\" in raw) or _OWN_NAMES.search(raw)) or "$" in raw or "%" in raw:
                    continue
                try:
                    what = self._own_part(place(raw, here))
                except (OSError, ValueError):
                    what = ""
                if what:
                    return "代码和配置" if what == "代码和配置" else "数据（记忆、设置、任务记录、外部服务配置）"
        return ""

    def _resolve(self, path: str, write: bool = False) -> Path:
        """把模型给的路径解析成绝对路径，并检查是否允许访问工作目录以外；写的时候程序自己的东西不许碰。"""
        p = Path(path)
        if not p.is_absolute():
            p = self.settings.working_dir / p
        p = p.resolve()
        if write:
            what = self._own_part(p)
            if what:
                raise OutsideRootError(f"不能改 {path}：" + OWN_FILES_HINT.format(what=what))
            from .workspace import loose_write      # 工作文件夹里每件事一个文件夹：最外层不直接放新文件（12-06 他）
            loose = loose_write(self.settings, p)
            if loose:
                raise OutsideRootError(loose)
        if not self._inside_root(p) and not (not write and self._received(p)):
            allowed = self.settings.allow_write_outside_root if write else self.settings.allow_read_outside_root
            if not allowed:
                kind = "写" if write else "读取"
                return_hint = "permissions.allow_write_outside_root" if write else "permissions.allow_read_outside_root"
                raise OutsideRootError(f"不允许{kind}工作目录以外的路径：{path}（如确需开放，由用户在配置中设置 {return_hint}）")
        return self._bench(p, write)

    def _bench(self, p: Path, write: bool) -> Path:
        """工作台（workbench.py）：git 项目里的路径换成这个任务的副本（要写、还没有副本就拿一份）；
        不是 git 项目的文件，改之前留底。权限已经按原来的路径查过了。"""
        wb, task = self.workbench, self.task_id
        if wb is None or not task:
            return p
        try:
            mapped, copy = wb.map_path(task, p)
            if copy:
                if write:
                    self._bench_notes.append(f"（在副本里改：{copy}。做完用 workbench_finish 合并回他的项目）")
                return mapped
            if not write:
                return p
            repo = wb.repo_of(p)
            if repo is None:
                wb.before_write(task, p)
                return p
            rec, _new = wb.copy_for(task, repo)
        except (RuntimeError, OSError, subprocess.SubprocessError) as e:
            if write:
                self._bench_notes.append(f"（没能给这个项目拿副本：{str(e)[:200]}；这次直接改在原处，改之前想清楚）")
            return p
        mapped, copy = wb.map_path(task, p)
        self._bench_notes.append(
            f"（{repo.name} 是 git 项目：程序给这次任务拿了一份副本 {copy}，你改的都在副本里，他的项目先不动。"
            "之后读写这个项目、在里面跑命令（build、测试）都自动换到副本里。做完、验过用 workbench_finish 合并回去"
            "（程序会先跑项目的检查）。副本里不用 push：合并以后再在他的项目里 push）")
        return mapped

    def _same_name_hint(self, path: str) -> str:
        """文件不存在时：同名的文件在别处（浏览器存的页面在 data/mcp-files/…/.playwright-mcp/ 下）就告诉她。
        云端 11-30：她按 .playwright-mcp/page-….yml 去工作目录里找，连着几次“文件不存在”。"""
        try:
            roots = [self._root()] + [Path(self.settings.data_dir) / n for n in ("files", "mcp-files")] + list(self.read_also)
            hits = [q for q in find_named(roots, path) if self._inside_root(q) or self._received(q.resolve())][:3]
        except OSError:
            return ""
        return f"。同名的文件在：{'、'.join(str(q) for q in hits)}" if hits else ""

    def _may_follow(self, p: Path) -> bool:
        """遍历目录时，是否可以进入/读取这一项（防止通过符号链接跑到工作目录外）。"""
        return self.settings.allow_read_outside_root or self._inside_root(p) or self._received(p.resolve())

    def _read_file(self, path: str, start_line: int = 1, max_lines: int = 400) -> str:
        p = self._resolve(path)
        if not p.exists():
            return f"错误：文件不存在 {path}" + self._same_name_hint(path)
        if p.is_dir():
            return f"错误：{path} 是文件夹，用 list_files 看里面有什么"
        head = ""
        from .documents import DocError, extract, is_document
        if is_document(p):
            try:
                d = extract(p)
            except DocError as e:
                return f"错误：{path} 读不了：{e}"
            lines = d.text.splitlines()
            head = f"（{d.summary()}，转成了文字{'；' + d.note if d.note else ''}）\n"
        elif looks_binary(p):
            return f"错误：{path} 是二进制文件（{p.stat().st_size} 字节），不能当文本读"
        else:
            lines = read_text(p)[0].splitlines()
        start_line = max(1, int(start_line))
        max_lines = min(max(1, int(max_lines)), 2000)
        chunk = lines[start_line - 1 : start_line - 1 + max_lines]
        body = "\n".join(f"{start_line + i:5d}│ {line}" for i, line in enumerate(chunk))
        total = len(lines)
        tail = f"\n（共 {total} 行，已显示 {start_line}-{start_line + len(chunk) - 1}）" if total > start_line + len(chunk) - 1 else f"\n（共 {total} 行）"
        return head + body + tail

    def _write_file(self, path: str, content: str) -> str:
        p = self._resolve(path, write=True)
        from .documents import is_document
        if is_document(p):          # 写进去的是纯文字，Word / Excel 打开会说文件损坏
            return (f"错误：{p.suffix} 不是纯文本格式，write_file 写出来的文件打不开。"
                    "Word / Excel 用 make_document；PPT / PDF：有相应的技能就用技能，能跑命令就用 Python 生成；"
                    "都不行就写成 .md / .docx 并告诉用户")
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(content, encoding="utf-8")
        return f"已写入 {p}（{len(content)} 字符）"

    def _make_document(self, path: str, content: str, overwrite: bool = False) -> str:
        from .doc_writer import FORMATS, MAX_CONTENT, make
        p = self._resolve(path, write=True)
        if p.suffix.lower() not in FORMATS:
            return f"错误：make_document 只做 .docx（Word）和 .xlsx（Excel），{p.suffix or '没有扩展名'} 不行"
        if not str(content or "").strip():
            return "错误：content 是空的"
        if len(content) > MAX_CONTENT:
            return f"错误：内容太长（{len(content)} 字符），分成几个文件"
        conflict = f"错误：已经有 {p.name} 了。换个文件名；确定要覆盖（先问过用户）就设 overwrite=true"
        if p.exists() and overwrite is not True:
            return conflict
        p.parent.mkdir(parents=True, exist_ok=True)
        try:
            return make(p, content, overwrite=overwrite is True)
        except FileExistsError:
            return conflict
        except ValueError as e:
            return f"错误：{e}"
        except PermissionError:
            return f"错误：{p.name} 写不进去——多半正在 Word / Excel 里开着，请用户先关掉"

    def _edit_file(self, path: str, old_text: str, new_text: str, replace_all: bool = False) -> str:
        p = self._resolve(path, write=True)
        if not p.is_file():
            return f"错误：文件不存在 {path}（新文件用 write_file）"
        if looks_binary(p):
            return f"错误：{path} 是二进制文件，不能改"
        if not old_text:
            return "错误：old_text 不能是空的（要写整个文件用 write_file）"
        text, enc = read_text(p)
        crlf = "\r\n" in text
        body = text.replace("\r\n", "\n")
        old, new = old_text.replace("\r\n", "\n"), new_text.replace("\r\n", "\n")
        n = body.count(old)
        if n == 0:
            return "错误：" + _not_found_hint(body, old, path)
        if n > 1 and not replace_all:
            at = _line_numbers(body, old)
            return (f"错误：old_text 在 {path} 里出现了 {n} 次（第 {'、'.join(map(str, at[:10]))} 行）。"
                    "多带几行上下文让它唯一；确实要全部替换就设 replace_all=true。")
        first = body.index(old)
        out = body.replace(old, new) if replace_all else body.replace(old, new, 1)
        if out == body:
            return f"没有改动：old_text 和 new_text 一样（{path}）"
        p.write_bytes((out.replace("\n", "\r\n") if crlf else out).encode(enc))
        start = body.count("\n", 0, first) + 1
        lines = out.split("\n")
        a, b = max(1, start - 3), min(len(lines), start + new.count("\n") + 3)
        shown = "\n".join(f"{i:5d}│ {lines[i - 1]}" for i in range(a, b + 1))
        what = f"替换了 {n} 处" if replace_all and n > 1 else "改好了"
        return f"已修改 {p}：{what}（第 {start} 行起）。改动附近现在是：\n{shown}"

    def _find_files(self, pattern: str, path: str = ".") -> str:
        root = self._resolve(path)
        if not root.is_dir():
            return f"错误：不是目录 {path}"
        pat = str(pattern or "*").replace("\\", "/")
        name_only = "/" not in pat
        if pat.startswith("**/"):
            pat, name_only = pat[3:], "/" not in pat[3:]
        found: list[Path] = []
        for dirpath, dirs, files in os.walk(root):
            dirs[:] = [d for d in dirs if not _skip_dir(d) and self._may_follow(Path(dirpath) / d)]
            for f in files:
                fp = Path(dirpath) / f
                target = f if name_only else fp.relative_to(root).as_posix()
                if fnmatch.fnmatch(target.lower(), pat.lower()) and self._may_follow(fp):
                    found.append(fp)
            if len(found) > 2000:
                break
        if not found:
            return f"没有找到符合 {pattern} 的文件"

        def mtime(f: Path) -> float:
            try:
                return f.stat().st_mtime
            except OSError:
                return 0.0
        found.sort(key=mtime, reverse=True)
        import time as _t
        rows = []
        for f in found[:200]:
            try:
                st = f.stat()
                rows.append(f"{_display_path(f, self._root())}  {_size(st.st_size)}  "
                            f"{_t.strftime('%Y-%m-%d %H:%M', _t.localtime(st.st_mtime))}")
            except OSError:
                continue
        more = f"\n…（共 {len(found)} 个，只列最新的 200 个）" if len(found) > 200 else ""
        return "\n".join(rows) + more

    def _list_files(self, path: str = ".", depth: int = 2) -> str:
        root = self._resolve(path)
        if not root.is_dir():
            return f"错误：不是目录 {path}"
        depth = min(max(depth, 1), 4)
        lines: list[str] = []

        def walk(d: Path, level: int):
            if level > depth or len(lines) > 300:
                return
            try:
                entries = sorted(d.iterdir(), key=lambda e: (e.is_file(), e.name.lower()))
            except PermissionError:
                return
            for e in entries:
                if e.name.startswith(".") or e.name in {"node_modules", "__pycache__", ".git"}:
                    continue
                if not self._may_follow(e):
                    continue  # 指向工作目录外的链接不显示也不进入
                prefix = "  " * level
                lines.append(f"{prefix}{e.name}/" if e.is_dir() else f"{prefix}{e.name}")
                if e.is_dir():
                    walk(e, level + 1)

        walk(root, 0)
        return "\n".join(lines[:300]) or "（空目录）"

    def _search_files(self, pattern: str, path: str = ".", file_types: str = "", regex: bool = False) -> str:
        root = self._resolve(path)
        exts = ({("." + e.strip().lstrip(".")).lower() for e in (file_types or "").split(",") if e.strip()}
                if file_types else None)
        if regex:
            try:
                rx = re.compile(pattern, re.IGNORECASE)
            except re.error as e:
                return f"错误：正则表达式写错了：{e}"
            match = rx.search
        else:
            low = pattern.lower()
            match = lambda line: low in line.lower()  # noqa: E731
        hits: list[str] = []
        from .documents import DOCS, DocError, extract, is_document
        docs_left = SEARCH_MAX_DOCS

        def files():
            if root.is_file():
                yield root
                return
            for dirpath, dirs, names in os.walk(root):
                dirs[:] = sorted(d for d in dirs if not _skip_dir(d) and self._may_follow(Path(dirpath) / d))
                for n in sorted(names):
                    yield Path(dirpath) / n

        for f in files():
            if len(hits) >= 80:
                hits.append("…（结果太多，已截断，请用更具体的词或限定目录/文件类型）")
                break
            if not self._may_follow(f):
                continue
            if exts and f.suffix.lower() not in exts:
                continue
            try:
                if is_document(f):                       # 文档里的文字也搜（documents.py；转过的记着，不重复转）
                    if f.suffix.lower() not in DOCS or docs_left <= 0:
                        continue
                    docs_left -= 1
                    text = extract(f).text
                elif f.stat().st_size > SEARCH_MAX_BYTES or looks_binary(f):
                    continue
                else:
                    text = read_text(f)[0]
            except (OSError, DocError):
                continue
            for i, line in enumerate(text.splitlines(), 1):
                if match(line):
                    hits.append(f"{_display_path(f, self._root())}:{i}: {line.strip()[:200]}")
                    if len(hits) >= 80:
                        break
        return "\n".join(hits) or "没有找到匹配内容"

    def _run_command(self, command: str, timeout: int | None = None, cwd: str = "", shell: str = "cmd") -> str:
        if not self.settings.allow_shell:
            return "错误：配置中已关闭 shell 命令执行（permissions.allow_shell=false）"
        skill = _is_skill_script(command)
        if skill and not getattr(self.settings, "allow_skill_scripts", False):
            return SKILL_SCRIPT_OFF
        timeout = min(int(timeout or self.settings.tool_timeout), 600)
        here = self._resolve(cwd) if cwd else self.settings.working_dir
        if skill:
            command = _absolutize_skill_paths(command, Path(here))
            where = _sandbox_dir(self.settings.data_dir)     # 跑在单独受限目录（⑥ 沙箱）
        else:
            where = here
        if not Path(where).is_dir():
            return f"错误：目录不存在 {cwd}" + _missing_dir_note(Path(where), Path(self.settings.working_dir))
        what = self._command_touches_own(command, Path(where))
        if what:
            return "错误：这条命令会改远黛程序自己的东西，没有执行。" + OWN_FILES_HINT.format(what=what)
        if skill:
            outside = _skill_script_writes_outside(command, Path(where))
            if outside:
                return (f"错误：这条技能脚本的命令要动沙箱外面的东西（{outside}），没有执行。"
                        f"沙箱里跑的只该动 {where} 里自己的文件；要动外面，用普通 run_command 说明用途"
                        f"（受 allow_shell 和程序守卫管）。")
        command, where = self._bench_command(command, Path(where))
        # 这里有意交给系统 shell 执行（shell=True）：这个工具的用途就是让模型跑命令，
        # 管道、重定向、&& 都是正常需求。改成 shlex 切分并不会更安全——模型照样能
        # 运行 python -c 之类的任意代码。真正的安全边界是 allow_shell 默认关闭、
        # 由用户自己决定开不开；开启后命令在 working_dir 下运行并受超时限制。
        env = command_env(**self._bench_env(command))   # 她跑的 Python 脚本按 UTF-8 输出中文；python = 远黛自己的（装包进工作台）
        kw: dict = {}
        if sys.platform == "win32":
            kw["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0)    # 桌面版没有黑窗口，命令也别弹
        else:
            kw["start_new_session"] = True                                   # 超时能连子进程一起结束
        if sys.platform == "win32" and str(shell).lower() == "powershell":
            args: str | list = ["powershell", "-NoProfile", "-NonInteractive", "-Command",
                                "[Console]::OutputEncoding=[Text.Encoding]::UTF8; " + command]
            use_shell = False
        else:
            args, use_shell = command, True
        try:
            proc = subprocess.Popen(args, shell=use_shell, cwd=str(where), env=env, stdin=subprocess.DEVNULL,
                                    stdout=subprocess.PIPE, stderr=subprocess.PIPE, **kw)
        except OSError as e:
            return f"错误：启动不了命令：{e}"
        # 12-04：以前一直 communicate() 闷头等到结束，界面上只看到转圈，分不清是在跑还是卡住了。
        # 现在边跑边读：输出喂给这一步的脉搏（pulse.py，界面每两秒看到最新一行、几秒前出的、CPU 动没动）；
        # 跑了很久又一直没新输出的，不再闷头等——转到后台接着跑，先回到她手上，由她判断再等还是换办法。
        from . import pulse as pulse_mod
        pulse = pulse_mod.current()
        if pulse is not None:
            pulse.watch_process(proc)
        bufs = {"out": bytearray(), "err": bytearray()}
        sink: dict = {"log": None}
        lock = threading.Lock()

        def read(stream, key: str) -> None:
            try:
                while True:
                    chunk = stream.read1(65536) if hasattr(stream, "read1") else stream.read(4096)
                    if not chunk:
                        break
                    with lock:
                        bufs[key] += chunk
                        if sink["log"] is not None:
                            with contextlib.suppress(OSError):
                                sink["log"].write(chunk)
                                sink["log"].flush()
                    if pulse is not None:
                        pulse.feed(chunk)
            except (OSError, ValueError):
                pass
            finally:
                with contextlib.suppress(OSError):
                    stream.close()
                with lock:
                    sink["open"] = sink.get("open", 2) - 1
                    if sink["open"] <= 0 and sink["log"] is not None:
                        with contextlib.suppress(OSError):
                            sink["log"].close()     # 转到后台的：两路输出都读完了，日志关上

        readers = [threading.Thread(target=read, args=(proc.stdout, "out"), daemon=True),
                   threading.Thread(target=read, args=(proc.stderr, "err"), daemon=True)]
        for t in readers:
            t.start()

        def drain() -> tuple[bytes, bytes]:
            for t in readers:
                t.join(5)
            with lock:
                return bytes(bufs["out"]), bytes(bufs["err"])

        t0 = time.monotonic()
        while True:
            try:
                proc.wait(timeout=0.25)
            except subprocess.TimeoutExpired:
                pass
            if pulse is not None and pulse.cancelled.is_set():
                kill_tree(proc)
                out_b, err_b = drain()
                got = clip_middle((decode_output(out_b) + "\n" + decode_output(err_b)).strip(), 1000, 3000)
                return (f"错误：他把这一步停掉了，命令已经连同它启动的程序一起结束：{command}"
                        + (f"\n停下前的输出：\n{got}" if got else ""))
            if proc.returncode is not None:
                break
            ran = time.monotonic() - t0
            if ran >= timeout:
                kill_tree(proc)
                out_b, err_b = drain()
                got = clip_middle((decode_output(out_b) + "\n" + decode_output(err_b)).strip(), 1000, 3000)
                return (f"错误：命令超时（{timeout}s），已经连同它启动的程序一起结束：{command}"
                        + (f"\n超时前的输出：\n{got}" if got else ""))
            if (pulse is not None and ran >= pulse_mod.HANDOFF_AT and pulse.quiet() >= pulse_mod.QUIET_AT
                    and pulse.looks_idle() and timeout - ran > 30):
                # 没输出但 CPU 一直在转（在算、在编译）：界面上看得到“在算”，接着等；CPU 也不动才交回她手上
                handed = self._hand_off(command, Path(where), proc, bufs, sink, lock, pulse, ran)
                if handed:
                    return handed
        out_b, err_b = drain()
        out, err = decode_output(out_b), decode_output(err_b)
        text = out + (("\n[stderr]\n" + err) if err.strip() else "")
        return f"[exit={proc.returncode}]\n{clip_middle(text.strip()) or '（无输出）'}"

    def _hand_off(self, command: str, where: Path, proc, bufs: dict, sink: dict, lock, pulse, ran: float) -> str:
        """run_command 跑了很久、又好一会儿没新输出：转成后台命令（jobs.py）接着跑，结果先交回她手上。
        转不了（后台已经满了）就返回空字符串，接着等。"""
        from .jobs import JOBS
        log_dir = self.settings.data_dir / "jobs"
        try:
            log_dir.mkdir(parents=True, exist_ok=True)
            with lock:
                job = JOBS.adopt(command, where, log_dir, proc)
                f = open(job.log, "ab")
                f.write(bytes(bufs["out"]) + (b"\n[stderr]\n" + bytes(bufs["err"]) if bufs["err"] else b""))
                f.flush()
                sink["log"] = f
        except (RuntimeError, OSError):
            return ""
        pulse.release()
        text, _new = JOBS.output(job, 1500)
        return (f"命令跑了 {int(ran)} 秒还没结束，{pulse.describe()}。没有再闷头等它：它转到后台接着跑，"
                f"编号 {job.id}，输出接着写进 {job.log}。\n"
                f"接下来你看情况判断：像是还在正常干活（比如在下载、编译），就用 check_command(job_id=\"{job.id}\", wait=…) 再等等；"
                f"像是卡住了（比如在等你按键确认、等登录、网络不通），就用 stop_command(job_id=\"{job.id}\") 结束它，"
                f"换个办法（加上不用确认的参数、换个源、先查清原因）。告诉他你看到了什么、打算怎么办。\n"
                f"到现在的输出：\n{text or '（一直没有输出）'}")

    def _bench_command(self, command: str, where: Path) -> tuple[str, Path]:
        """有副本的项目：命令在里面跑就换到副本里跑，命令里写的项目路径也换成副本的（工作台，workbench.py）。"""
        wb, task = self.workbench, self.task_id
        if wb is None or not task:
            return command, where
        try:
            new_where, copy = wb.map_path(task, where)
            new_cmd, hit = wb.rewrite_command(task, command)
        except (RuntimeError, OSError) as e:
            self._bench_notes.append(f"（工作台出错，命令照原样跑：{e}）")
            return command, where
        if copy or hit:
            self._bench_notes.append(
                f"（这个项目这次任务有副本，命令在副本里跑：{copy or '、'.join(hit)}。"
                "提交留在副本的分支里，用 workbench_finish 合并回他的项目后再 push）")
        return new_cmd, new_where

    def _bench_env(self, command: str = "") -> dict:
        """她用远黛的 Python 装的包进 data/workbench/pylib，不再装进远黛自己的 Python（工作台，workbench.py）。"""
        wb = self.workbench
        if wb is None:
            return {}
        if command and self.task_id:
            wb.saw_pip(self.task_id, command)
        return wb.py_env()

    # ---------- 后台命令（jobs.py） ----------
    def _start_command(self, command: str, name: str = "", cwd: str = "", shell: str = "cmd") -> str:
        from .jobs import JOBS, START_PEEK
        if not self.settings.allow_shell:
            return "错误：配置中已关闭 shell 命令执行（permissions.allow_shell=false）"
        if not str(command or "").strip():
            return "错误：命令是空的"
        skill = _is_skill_script(command)
        if skill and not getattr(self.settings, "allow_skill_scripts", False):
            return SKILL_SCRIPT_OFF
        here = self._resolve(cwd) if cwd else self.settings.working_dir
        if skill:
            command = _absolutize_skill_paths(command, Path(here))
            where = _sandbox_dir(self.settings.data_dir)
        else:
            where = here
        if not Path(where).is_dir():
            return f"错误：目录不存在 {cwd}" + _missing_dir_note(Path(where), Path(self.settings.working_dir))
        what = self._command_touches_own(command, Path(where))
        if what:
            return "错误：这条命令会改远黛程序自己的东西，没有执行。" + OWN_FILES_HINT.format(what=what)
        if skill:
            outside = _skill_script_writes_outside(command, Path(where))
            if outside:
                return (f"错误：这条技能脚本的命令要动沙箱外面的东西（{outside}），没有执行。"
                        f"沙箱里跑的只该动 {where} 里自己的文件；要动外面，用普通 run_command 说明用途"
                        f"（受 allow_shell 和程序守卫管）。")
        command, where = self._bench_command(command, Path(where))
        try:
            job = JOBS.start(command, Path(where), self.settings.data_dir / "jobs", name=name, shell=shell,
                             env=self._bench_env(command))
        except RuntimeError as e:
            return f"错误：{e}"
        except OSError as e:
            return f"错误：启动不了命令：{e}"
        JOBS.wait(job, START_PEEK)
        if job.running:
            text, _new = JOBS.output(job, 1500)
            return (f"已在后台开始：{job.id}（{job.label()}）。现在还在跑；用 check_command(job_id=\"{job.id}\") 看进度，"
                    f"可以带 wait 等它跑完。它跑完不会自动叫你：这一轮回答完你就停了，要跑完接着做（并告诉他）"
                    f"就用 promise_later(after_job=\"{job.id}\")，别只说“装好了我接着弄”。\n开头的输出：\n{text or '（还没有输出）'}")
        return "它很快就结束了：\n" + JOBS.report(job)

    def _check_command(self, job_id: str = "", wait: int = 0) -> str:
        from .jobs import JOBS
        if not str(job_id or "").strip():
            jobs = JOBS.jobs()
            if not jobs:
                return "现在没有后台命令。"
            pending = [j.id for j in jobs[-20:] if j.running and j._stop_requested]
            note = f"{UNKNOWN_OUTCOME}{'、'.join(pending)} 停止尚未确认，仍按运行中处理。\n" if pending else ""
            return note + "\n".join(f"- {j.id}：{j.label()}（" + ("在跑" if j.running else "被结束了" if j.stopped
                                     else f"跑完了，退出码 {j.code}") + "）" for j in jobs[-20:])
        job = JOBS.get(job_id)
        if job is None:
            return f"错误：没有编号是 {job_id} 的后台命令。" + _jobs_list(JOBS.jobs())
        try:
            secs = int(wait or 0)
        except (TypeError, ValueError):
            secs = 0
        from . import pulse as pulse_mod
        pulse = pulse_mod.current()
        if pulse is None or secs <= 0:
            JOBS.wait(job, secs)
            return JOBS.report(job)
        # 等它的时候界面上看得到它的最新输出、CPU 动没动（pulse.py）；一直没新输出、CPU 也不动：别等满，先回来告诉她
        pulse.watch_file(job.log, job.proc)
        t0 = time.monotonic()

        def enough() -> bool:
            if pulse.cancelled.is_set():
                return True
            return (time.monotonic() - t0 >= pulse_mod.QUIET_AT and pulse.quiet() >= pulse_mod.QUIET_AT
                    and pulse.looks_idle())
        JOBS.wait(job, secs, enough)
        report = JOBS.report(job)
        if job.running and not pulse.cancelled.is_set() and time.monotonic() - t0 < secs - 1:
            note = f"没等满 {secs} 秒就回来了：{pulse.describe()}。它还在跑，要不要接着等、还是结束它换个办法，你来判断。"
            # 工具记录和验收都看首行，提前返回的提示不能盖住停止未确认的标记。
            return report + "\n" + note if report.startswith(UNKNOWN_OUTCOME) else note + "\n" + report
        return report

    def _stop_command(self, job_id: str = "") -> str:
        from .jobs import JOBS
        job = JOBS.get(job_id)
        if job is None:
            return f"错误：没有编号是 {job_id} 的后台命令。" + _jobs_list(JOBS.jobs())
        if not job.running:
            return "它已经结束了：\n" + JOBS.report(job)
        JOBS.stop(job)
        return JOBS.report(job)

    def _web_search(self, query: str) -> str:
        s = self.settings
        if s.search_provider == "tavily" and s.tavily_api_key:
            from .net import NET
            try:
                r = NET.post(
                    "https://api.tavily.com/search",
                    json={"api_key": s.tavily_api_key, "query": query, "max_results": 6},
                    timeout=30,
                )
            except Exception as e:  # noqa: BLE001
                _web_mark("failed", f"tavily: {e}", which="search", provider="tavily")
                return f"错误：Tavily 搜索失败：{e}"
            if r.status_code == 200:
                items = r.json().get("results", [])
                _web_mark("used", which="search", provider="tavily", hits=len(items))
                lines = [
                    f"{i+1}. {it.get('title')}\n   {it.get('url')}\n   {(it.get('content') or '')[:300]}"
                    for i, it in enumerate(items)
                ]
                return "\n".join(lines) or "无结果"
            _web_mark("failed", f"tavily http {r.status_code}", which="search", provider="tavily")
            return f"错误：Tavily 返回 {r.status_code}"
        # DuckDuckGo 免费接口（HTML 版）。国内没代理时连不上：改用必应国内版（net.py 记着通不通，不每次干等）
        from .net import NET
        ddg_error = ""
        if NET.proxy() or NET.reachable("https://duckduckgo.com"):
            try:
                r = NET.get(
                    "https://duckduckgo.com/html/",
                    params={"q": query},
                    headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"},
                    timeout=30,
                )
                r.raise_for_status()
                out = _ddg_results(r.text)
                if out:
                    _web_mark("used", which="search", provider="duckduckgo")
                    return out
            except Exception as e:  # noqa: BLE001
                ddg_error = f"DuckDuckGo 搜索失败：{e}"
        try:
            r = NET.get("https://cn.bing.com/search", params={"q": query, "ensearch": "0"},
                        headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                                               "(KHTML, like Gecko) Chrome/130.0 Safari/537.36",
                                 "Accept-Language": "zh-CN,zh;q=0.9"}, timeout=20)
            r.raise_for_status()
            out = _bing_results(r.text)
            if out:
                _web_mark("used", which="search", provider="bing")
                return out
        except Exception as e:  # noqa: BLE001
            _web_mark("failed", f"{ddg_error + '；' if ddg_error else ''}必应: {e}"[:200],
                      which="search", provider="bing")
            return f"错误：{ddg_error + '；' if ddg_error else ''}必应搜索也失败：{e}"
        _web_mark("used", which="search", provider="bing", empty=True)
        return "没有找到搜索结果（可换关键词再试）"

    def _blocked_hint(self) -> str:
        """网站拒绝程序直接读（12-01 云端：知乎 5 次、有道众包 2 次 403，她 7 次里 6 次放弃了这一页回去搜）：
        说清是网站不让程序读、不是网址错了；她有浏览器的话告诉她用浏览器打开（没打开那组就先 open_tools）。"""
        why = "这个网站不让程序直接读取（防爬），不是网址错了"
        nav = next((t for n, t in self.all_tools().items() if n.endswith("browser_navigate")), None)
        if nav is None:
            return why + "；换个来源，或者请他打开这一页把内容发给你。"
        g = getattr(nav, "group", "") or ""
        first = f"先 {OPEN_TOOLS}(name={g})，再" if g and g in self.lazy_groups() and g not in self.opened else ""
        return why + f"。要看这一页就用浏览器打开：{first}用 {nav.name} 打开这个网址（浏览器里能正常看，要登录的会显示登录页）。"

    def _web_fetch(self, url: str) -> str:
        import re
        from .net import NET
        from urllib.parse import urlsplit
        host = (urlsplit(url).netloc or "")[:80]
        try:
            r = NET.get(
                url,
                headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"},
                timeout=30,
                follow_redirects=True,
            )
            r.raise_for_status()
            html = r.text
        except Exception as e:
            code = getattr(getattr(e, "response", None), "status_code", 0)
            _web_mark("failed", f"http {code}" if code else str(e)[:160], which="fetch", host=host)
            if code in BLOCKED_STATUS:
                return f"错误：无法访问 {url}：{code}，{self._blocked_hint()}"
            return f"错误：无法访问 {url}：{e}"
        html = re.sub(r"(?is)<(script|style|noscript)[^>]*>.*?</\1>", " ", html)
        text = re.sub(r"(?s)<[^>]+>", "\n", html)
        text = re.sub(r"[ \t]+", " ", text)
        text = re.sub(r"\n\s*\n+", "\n", text).strip()
        out = text[:8000] or "（页面没有可读文本，可能是纯图片/JS 渲染页面）"
        _web_mark("used", which="fetch", host=host, chars=len(out))
        # 源变化监控（source_diff.py）：这次任务读到的页面 = 这件事依赖的源，跑着的时候后台盯着变没变
        sw = getattr(self, "source_watch", None)
        if sw is not None and self.task_id and not out.startswith("（页面没有"):
            sw.watch(self.task_id, url, out)
        return out


def _size(n: int) -> str:
    for unit in ("B", "KB", "MB"):
        if n < 1024:
            return f"{n:.0f}{unit}" if unit == "B" else f"{n:.1f}{unit}"
        n /= 1024
    return f"{n:.1f}GB"


def _line_numbers(body: str, needle: str) -> list[int]:
    out, i = [], body.find(needle)
    while i >= 0 and len(out) < 50:
        out.append(body.count("\n", 0, i) + 1)
        i = body.find(needle, i + 1)
    return out


def _not_found_hint(body: str, old: str, path: str) -> str:
    """old_text 没找到：看看是不是只差空白 / 带了行号，告诉她哪里最像。"""
    msg = f"在 {path} 里没找到 old_text（必须一字不差，包括空格和缩进）。"
    if re.search(r"^\s*\d+│ ", old, re.M):
        return msg + "old_text 里带了 read_file 显示的行号（“  12│ ”），去掉行号再试。"
    squash = lambda t: re.sub(r"[ \t]+", " ", t).strip()  # noqa: E731
    first = next((ln for ln in old.split("\n") if ln.strip()), "")
    if first:
        lines = body.split("\n")
        near = [i + 1 for i, ln in enumerate(lines) if squash(ln) == squash(first)]
        if near:
            return msg + (f"第一行的内容在第 {'、'.join(map(str, near[:5]))} 行有（空格或缩进不一样，或者后面几行对不上）。"
                          "先用 read_file 读那几行，照原样复制。")
    return msg + "先用 read_file 或 search_files 看看现在文件里实际是什么。"


def _display_path(f: Path, root: Path) -> str:
    """搜索结果里显示的路径：工作目录内显示相对路径，否则显示绝对路径。

    统一用 /：她在 Windows 上看到的路径和 Linux 上一样，复制去 read_file 也不会因为反斜杠被当成转义。"""
    try:
        return f.resolve().relative_to(root).as_posix()
    except ValueError:
        return f.as_posix()


def _clean(fragment: str) -> str:
    import html as h
    import re
    return re.sub(r"\s+", " ", h.unescape(re.sub(r"<[^>]+>", "", fragment or ""))).strip()


def _ddg_results(html: str) -> str:
    import re
    from urllib.parse import unquote
    results = re.findall(r'result__a[^>]*href="([^"]+)"[^>]*>(.*?)</a>.*?result__snippet[^>]*>(.*?)</a>', html, re.S)
    out = []
    for i, (url, title, snippet) in enumerate(results[:6], 1):
        if url.startswith("//"):
            url = "https:" + url
        m = re.search(r"uddg=([^&]+)", url)
        if m:
            url = unquote(m.group(1))
        out.append(f"{i}. {_clean(title)}\n   {url}\n   {_clean(snippet)[:300]}")
    return "\n".join(out)


def _bing_results(html: str) -> str:
    """必应（cn.bing.com）的搜索结果页：每条是 <li class="b_algo">，标题在 h2 里，摘要在 p 里。"""
    import re
    out = []
    for block in re.findall(r'<li class="b_algo"(.*?)</li>', html, re.S)[:6]:
        m = re.search(r'<h2[^>]*>\s*<a[^>]*href="([^"]+)"[^>]*>(.*?)</a>', block, re.S)
        if not m:
            continue
        p = re.search(r'<p[^>]*>(.*?)</p>', block, re.S)
        out.append(f"{len(out) + 1}. {_clean(m.group(2))}\n   {m.group(1)}\n   {_clean(p.group(1) if p else '')[:300]}")
    return "\n".join(out)


def _jobs_list(jobs: list) -> str:
    """编号写错时：直接列出有哪些（12-06 她猜了一个不存在的 job1-17987）。"""
    if not jobs:
        return "现在一个后台命令都没有。"
    return "现在有这些：\n" + "\n".join(
        f"- {j.id}：{j.label()}（" + ("在跑" if j.running else "被结束了" if j.stopped else f"跑完了，退出码 {j.code}") + "）"
        for j in jobs[-10:])


def _missing_dir_note(where: Path, root: Path) -> str:
    """目录不存在时：说清楚按哪里算的、实际有哪些（12-06 她在 workspace\\neon-assault 里开服务，那个目录根本没有）。"""
    try:
        base = where.parent
        while not base.is_dir() and base != base.parent:
            base = base.parent
        kids = sorted(p.name for p in base.iterdir() if p.is_dir() and not p.name.startswith("."))[:12]
    except OSError:
        return f"（按 {where} 找的；工作目录是 {root}）"
    listed = ("、".join(kids) if kids else "（没有子目录）")
    return f"（按 {where} 找的；工作目录是 {root}）。{base} 里实际有的目录：{listed}"

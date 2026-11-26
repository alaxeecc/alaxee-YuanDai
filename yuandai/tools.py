"""工具集：远黛的能力来源。

每个工具 = 一个函数 + OpenAI function-calling schema。
工具结果回传给模型，由模型决定下一步（观察-再规划）。
"""
from __future__ import annotations

import json
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable


class OutsideRootError(Exception):
    """路径超出工作目录，且配置不允许。消息会原样回传给模型。"""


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


# 一组工具（一个 MCP 服务）有这么多个以上：平时只在系统提示里列一行，她要用时先调 open_tools 打开。
# 每次问模型都要把全部工具说明发一遍，Unreal MCP 这种几十个工具的说明很长，聊天时带着它们白花钱。
LAZY_GROUP_MIN = 8
OPEN_TOOLS = "open_tools"


# 工具自己的超时之外再多等几秒，让工具有机会自己报告“超时”；超过就不再等它（见 Agent._exec_tool）
TOOL_GRACE = 15


class ToolRegistry:
    def __init__(self, settings):
        self.settings = settings
        self._tools: dict[str, Tool] = {}
        # 动态工具来源（如 MCP 服务）：每次取工具列表时调用，连接变化后自动更新
        self._providers: list[Callable[[], list[Tool]]] = []
        self.opened: set[str] = set()      # 这个任务里已经打开的工具组（Agent 每个任务开始时清空）
        self._register_defaults()
        self._add(Tool(
            name=OPEN_TOOLS,
            description="打开一组外部服务的工具（系统提示“外部服务的工具”里列的组）。打开后下一步就能调用这组工具；"
                        "同一个任务里打开一次就够了。",
            parameters={"type": "object", "properties": {"name": {"type": "string", "description": "组名"}},
                        "required": ["name"]},
            fn=self._open_group, read_only=True, bookkeeping=True))

    # ---------- 注册 ----------

    def _add(self, tool: Tool):
        self._tools[tool.name] = tool

    def register(self, tool: Tool) -> None:
        """注册额外的工具（技能等）。"""
        self._add(tool)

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
        s = self.settings

        self._add(Tool(
            name="read_file",
            description="读取文本文件内容。返回带行号的内容。用于查看已有文件、文档、代码。",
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
            description="创建新文件或完整覆盖已有文件。适合写报告、代码、笔记。",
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
            name="list_files",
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
            description="在文件内容里搜索文字（不区分大小写），返回 文件:行号: 内容。适合在资料堆里找信息。",
            parameters={
                "type": "object",
                "properties": {
                    "pattern": {"type": "string", "description": "要搜索的文字"},
                    "path": {"type": "string", "description": "目录，相对工作目录，默认 ."},
                    "file_types": {"type": "string", "description": "只搜这些扩展名，逗号分隔，如 md,py,txt"},
                },
                "required": ["pattern"],
            },
            fn=self._search_files,
            read_only=True,
            requires_root=True,
        ))

        self._add(Tool(
            name="run_command",
            description="在工作目录执行系统命令（Windows 上由 cmd 执行，Linux/macOS 上由 sh 执行）。适合数据处理、跑脚本。注意：命令会真正执行；默认关闭，需用户在配置中开启。",
            parameters={
                "type": "object",
                "properties": {
                    "command": {"type": "string", "description": "要执行的命令"},
                    "timeout": {"type": "integer", "description": "超时秒数，默认见配置，最长 600"},
                },
                "required": ["command"],
            },
            fn=self._run_command,
        ))

        self._add(Tool(
            name="web_search",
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
        """工具多、平时不发给模型的组：{组名: [工具名]}。"""
        groups: dict[str, list[str]] = {}
        for t in (tools or self.all_tools()).values():
            if t.group:
                groups.setdefault(t.group, []).append(t.name)
        return {g: names for g, names in groups.items() if len(names) >= LAZY_GROUP_MIN}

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
        return [
            {
                "type": "function",
                "function": {
                    "name": t.name,
                    "description": t.description,
                    "parameters": t.parameters,
                },
            }
            for t in tools.values() if t.name not in hidden
        ]

    def lazy_prompt(self) -> str:
        """系统提示里的一段：有哪些没打开的工具组。没有就是空字符串。"""
        groups = self.lazy_groups()
        if not groups:
            return ""
        lines = ["## 外部服务的工具",
                 "下面这些外部服务的工具很多，平时没有放在你的工具列表里。要用时先调用 open_tools(name=组名) 打开，"
                 "打开后就能直接调用（同一个任务里打开一次就够）。用不上就不要打开。"]
        for g, names in sorted(groups.items()):
            short = [n.split("__", 1)[-1] for n in names[:12]]
            more = f" 等 {len(names)} 个" if len(names) > 12 else f"，共 {len(names)} 个"
            lines.append(f"- {g}：{'、'.join(short)}{more}")
        return "\n".join(lines)

    def _open_group(self, name: str = "") -> str:
        groups = self.lazy_groups()
        name = str(name or "").strip()
        if name not in groups:
            return f"错误：没有叫 {name} 的工具组。可以打开的：{'、'.join(sorted(groups)) or '（没有）'}"
        self.opened.add(name)
        return f"已打开 {name} 的 {len(groups[name])} 个工具，现在可以直接调用：{'、'.join(groups[name])}"

    def reopen_from(self, messages: list[dict]) -> None:
        """接着做一个任务时：上次打开过的组（调过 open_tools，或用过组里的工具）重新打开。"""
        groups = self.lazy_groups()
        owner = {n: g for g, names in groups.items() for n in names}
        self.opened = set()
        for m in messages:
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

    def is_read_only(self, name: str) -> bool:
        tool = self.all_tools().get(name)
        return bool(tool and tool.read_only)

    def deadline(self, name: str, arguments: dict) -> float:
        """这次调用最多等多少秒。run_command 按它自己的 timeout 参数（最长 600 秒）。"""
        tool = self.all_tools().get(name)
        base = tool.timeout if tool is not None and tool.timeout else self.settings.tool_timeout
        if name == "run_command":
            try:
                base = min(int((arguments or {}).get("timeout") or self.settings.tool_timeout), 600)
            except (TypeError, ValueError):
                base = self.settings.tool_timeout
        return float(base) + TOOL_GRACE

    def call(self, name: str, arguments: dict) -> str:
        tools = self.all_tools()
        tool = tools.get(name)
        if tool is None:
            return f"错误：未知工具 {name}。可用工具：{', '.join(tools)}"
        try:
            result = tool.fn(**arguments)
        except OutsideRootError as e:
            return f"错误：{e}"
        except TypeError as e:
            return f"错误：工具 {name} 参数不对：{e}"
        except Exception as e:  # 工具失败要回传给模型让它恢复，不能崩
            return f"错误：工具 {name} 执行失败：{type(e).__name__}: {e}"
        result = result or ""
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

    def _resolve(self, path: str, write: bool = False) -> Path:
        """把模型给的路径解析成绝对路径，并检查是否允许访问工作目录以外。"""
        p = Path(path)
        if not p.is_absolute():
            p = self.settings.working_dir / p
        p = p.resolve()
        if not self._inside_root(p):
            allowed = self.settings.allow_write_outside_root if write else self.settings.allow_read_outside_root
            if not allowed:
                kind = "写" if write else "读取"
                return_hint = "permissions.allow_write_outside_root" if write else "permissions.allow_read_outside_root"
                raise OutsideRootError(f"不允许{kind}工作目录以外的路径：{path}（如确需开放，由用户在配置中设置 {return_hint}）")
        return p

    def _may_follow(self, p: Path) -> bool:
        """遍历目录时，是否可以进入/读取这一项（防止通过符号链接跑到工作目录外）。"""
        return self.settings.allow_read_outside_root or self._inside_root(p)

    def _read_file(self, path: str, start_line: int = 1, max_lines: int = 400) -> str:
        p = self._resolve(path)
        if not p.exists():
            return f"错误：文件不存在 {path}"
        lines = p.read_text(encoding="utf-8", errors="replace").splitlines()
        start_line = max(1, int(start_line))
        max_lines = min(max(1, int(max_lines)), 2000)
        chunk = lines[start_line - 1 : start_line - 1 + max_lines]
        body = "\n".join(f"{start_line + i:5d}│ {line}" for i, line in enumerate(chunk))
        total = len(lines)
        tail = f"\n（共 {total} 行，已显示 {start_line}-{start_line + len(chunk) - 1}）" if total > start_line + len(chunk) - 1 else f"\n（共 {total} 行）"
        return body + tail

    def _write_file(self, path: str, content: str) -> str:
        p = self._resolve(path, write=True)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(content, encoding="utf-8")
        return f"已写入 {p}（{len(content)} 字符）"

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

    def _search_files(self, pattern: str, path: str = ".", file_types: str = "") -> str:
        root = self._resolve(path)
        exts = {("." + e.strip()) for e in (file_types or "").split(",") if e.strip()} if file_types else None
        low = pattern.lower()
        hits: list[str] = []
        base = root if root.is_dir() else root.parent
        for f in base.rglob("*"):
            if len(hits) >= 80:
                hits.append("…（结果太多，已截断，请用更具体的词或限定目录/文件类型）")
                break
            if any(part.startswith(".") for part in f.relative_to(base).parts) or not f.is_file():
                continue
            if not self._may_follow(f):
                continue
            if exts and f.suffix.lower() not in exts:
                continue
            try:
                text = f.read_text(encoding="utf-8", errors="replace")
            except OSError:
                continue
            for i, line in enumerate(text.splitlines(), 1):
                if low in line.lower():
                    hits.append(f"{_display_path(f, self._root())}:{i}: {line.strip()[:200]}")
                    if len(hits) >= 80:
                        break
        return "\n".join(hits) or "没有找到匹配内容"

    def _run_command(self, command: str, timeout: int | None = None) -> str:
        if not self.settings.allow_shell:
            return "错误：配置中已关闭 shell 命令执行（permissions.allow_shell=false）"
        timeout = min(timeout or self.settings.tool_timeout, 600)
        # 这里有意交给系统 shell 执行（shell=True）：这个工具的用途就是让模型跑命令，
        # 管道、重定向、&& 都是正常需求。改成 shlex 切分并不会更安全——模型照样能
        # 运行 python -c 之类的任意代码。真正的安全边界是 allow_shell 默认关闭、
        # 由用户自己决定开不开；开启后命令在 working_dir 下运行并受超时限制。
        try:
            r = subprocess.run(
                command,
                shell=True,
                capture_output=True,
                text=True,
                cwd=str(self.settings.working_dir),
                timeout=timeout,
            )
        except subprocess.TimeoutExpired:
            return f"错误：命令超时（{timeout}s）：{command}"
        out = (r.stdout or "") + (("\n[stderr]\n" + r.stderr) if r.stderr else "")
        return f"[exit={r.returncode}]\n{out.strip()[:5000] or '（无输出）'}"

    def _web_search(self, query: str) -> str:
        s = self.settings
        if s.search_provider == "tavily" and s.tavily_api_key:
            import httpx
            r = httpx.post(
                "https://api.tavily.com/search",
                json={"api_key": s.tavily_api_key, "query": query, "max_results": 6},
                timeout=30,
            )
            if r.status_code == 200:
                items = r.json().get("results", [])
                lines = [
                    f"{i+1}. {it.get('title')}\n   {it.get('url')}\n   {(it.get('content') or '')[:300]}"
                    for i, it in enumerate(items)
                ]
                return "\n".join(lines) or "无结果"
            return f"错误：Tavily 返回 {r.status_code}"
        # DuckDuckGo 免费接口（HTML 版）
        import httpx
        try:
            r = httpx.get(
                "https://duckduckgo.com/html/",
                params={"q": query},
                headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"},
                timeout=30,
            )
            r.raise_for_status()
            html = r.text
        except Exception as e:
            return f"错误：DuckDuckGo 搜索失败：{e}"
        import re
        results = re.findall(
            r'result__a[^>]*href="([^"]+)"[^>]*>(.*?)</a>.*?result__snippet[^>]*>(.*?)</a>',
            html,
            re.S,
        )
        if not results:
            return "没有找到搜索结果（可换关键词再试）"
        out = []
        for i, (url, title, snippet) in enumerate(results[:6], 1):
            t = re.sub(r"<[^>]+>", "", title).strip()
            sn = re.sub(r"<[^>]+>", "", snippet).strip()
            if url.startswith("//"):
                url = "https:" + url
            m = re.search(r"uddg=([^&]+)", url)
            if m:
                from urllib.parse import unquote
                url = unquote(m.group(1))
            out.append(f"{i}. {t}\n   {url}\n   {sn[:300]}")
        return "\n".join(out)

    def _web_fetch(self, url: str) -> str:
        import httpx
        import re
        try:
            r = httpx.get(
                url,
                headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"},
                timeout=30,
                follow_redirects=True,
            )
            r.raise_for_status()
            html = r.text
        except Exception as e:
            return f"错误：无法访问 {url}：{e}"
        html = re.sub(r"(?is)<(script|style|noscript)[^>]*>.*?</\1>", " ", html)
        text = re.sub(r"(?s)<[^>]+>", "\n", html)
        text = re.sub(r"[ \t]+", " ", text)
        text = re.sub(r"\n\s*\n+", "\n", text).strip()
        return text[:8000] or "（页面没有可读文本，可能是纯图片/JS 渲染页面）"


def _display_path(f: Path, root: Path) -> str:
    """搜索结果里显示的路径：工作目录内显示相对路径，否则显示绝对路径。"""
    try:
        return str(f.resolve().relative_to(root))
    except ValueError:
        return str(f)

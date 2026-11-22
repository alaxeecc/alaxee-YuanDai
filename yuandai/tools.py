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


@dataclass
class Tool:
    name: str
    description: str
    parameters: dict  # JSON Schema
    fn: Callable[..., str]
    requires_root: bool = False  # 需要限定在工作目录内


class ToolRegistry:
    def __init__(self, settings):
        self.settings = settings
        self._tools: dict[str, Tool] = {}
        self._register_defaults()

    # ---------- 注册 ----------

    def _add(self, tool: Tool):
        self._tools[tool.name] = tool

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
            requires_root=True,
        ))

        self._add(Tool(
            name="run_command",
            description="在工作目录执行系统命令（PowerShell 或 Python 脚本等）。适合数据处理、安装依赖、跑脚本。注意：命令会真正执行。",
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
        ))

    # ---------- 分发 ----------

    def schemas(self) -> list[dict]:
        """OpenAI tools 格式。"""
        return [
            {
                "type": "function",
                "function": {
                    "name": t.name,
                    "description": t.description,
                    "parameters": t.parameters,
                },
            }
            for t in self._tools.values()
        ]

    def call(self, name: str, arguments: dict) -> str:
        tool = self._tools.get(name)
        if tool is None:
            return f"错误：未知工具 {name}。可用工具：{', '.join(self._tools)}"
        try:
            result = tool.fn(**arguments)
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

    def _resolve(self, path: str) -> Path:
        p = Path(path)
        if not p.is_absolute():
            p = self.settings.working_dir / p
        p = p.resolve()
        root = self.settings.working_dir.resolve()
        if not (p == root or root in p.parents):
            if not self.settings.allow_write_outside_root and p.exists():
                pass  # 读允许，写再拦
        return p

    def _read_file(self, path: str, start_line: int = 1, max_lines: int = 400) -> str:
        p = self._resolve(path)
        if not p.exists():
            return f"错误：文件不存在 {path}"
        lines = p.read_text(encoding="utf-8", errors="replace").splitlines()
        chunk = lines[start_line - 1 : start_line - 1 + max_lines]
        body = "\n".join(f"{start_line + i:5d}│ {line}" for i, line in enumerate(chunk))
        total = len(lines)
        tail = f"\n（共 {total} 行，已显示 {start_line}-{start_line + len(chunk) - 1}）" if total > start_line + len(chunk) - 1 else f"\n（共 {total} 行）"
        return body + tail

    def _write_file(self, path: str, content: str) -> str:
        p = self._resolve(path)
        root = self.settings.working_dir.resolve()
        if not (p == root or root in p.parents) and not self.settings.allow_write_outside_root:
            return f"错误：不允许写工作目录以外的文件：{path}"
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
            if any(part.startswith(".") for part in f.parts) or not f.is_file():
                continue
            if exts and f.suffix.lower() not in exts:
                continue
            try:
                text = f.read_text(encoding="utf-8", errors="replace")
            except OSError:
                continue
            for i, line in enumerate(text.splitlines(), 1):
                if low in line.lower():
                    hits.append(f"{f.relative_to(self.settings.working_dir)}:{i}: {line.strip()[:200]}")
                    if len(hits) >= 80:
                        break
        return "\n".join(hits) or "没有找到匹配内容"

    def _run_command(self, command: str, timeout: int | None = None) -> str:
        if not self.settings.allow_shell:
            return "错误：配置中已关闭 shell 命令执行（permissions.allow_shell=false）"
        timeout = min(timeout or self.settings.tool_timeout, 600)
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

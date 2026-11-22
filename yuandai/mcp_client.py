"""MCP（Model Context Protocol）连接：让远黛使用外部服务和工具。

配置写在 data/mcp.json，格式和 Claude Desktop、Cursor 等通用，MCP 服务 README 里给的配置
大多可以直接粘贴：

    {
      "mcpServers": {
        "filesystem": {"command": "npx", "args": ["-y", "@modelcontextprotocol/server-filesystem", "D:/文档"]},
        "remote":     {"url": "https://example.com/mcp", "headers": {"Authorization": "Bearer ${MY_TOKEN}"}},
        "old-style":  {"url": "https://example.com/sse", "type": "sse"},
        "paused":     {"command": "uvx", "args": ["some-server"], "disabled": true}
      }
    }

- command/args/env：在本机启动的服务（stdio）；url：远程服务（Streamable HTTP，type 为 sse 时用旧版 SSE）。
- 值里的 ${变量名} 会替换成环境变量或 .env 里的值，Key 可以不写在 mcp.json 里。
- 每个服务在后台保持连接；它们的工具以“服务名__工具名”的名字提供给模型。
- 各服务自己的输出写到 data/logs/mcp-<服务名>.log，连接失败时界面上会显示原因。
"""
from __future__ import annotations

import asyncio
import concurrent.futures
import json
import os
import re
import threading
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Mapping

CONNECT_TIMEOUT = 60      # 首次连接（含 npx/uvx 下载）最长等多久
CALL_TIMEOUT = 120
_NAME_OK = re.compile(r"[^a-zA-Z0-9_-]")


@dataclass
class ServerState:
    name: str
    spec: dict
    status: str = "connecting"        # connecting / connected / error / disabled
    error: str = ""
    tools: list[Any] = field(default_factory=list)   # mcp_types.Tool
    client: Any = None
    stop: asyncio.Event | None = None
    task: asyncio.Future | None = None

    def to_dict(self) -> dict:
        kind = "远程" if self.spec.get("url") else "本机"
        return {"name": self.name, "status": self.status, "error": self.error, "kind": kind,
                "tools": [{"name": t.name, "description": (t.description or "")[:200],
                           "destructive": bool(getattr(t.annotations, "destructive_hint", False)),
                           "read_only": bool(getattr(t.annotations, "read_only_hint", False))} for t in self.tools]}


def read_config(path: Path) -> dict[str, dict]:
    """读取 mcp.json，返回 {服务名: 配置}。格式不对时抛 ValueError，消息给用户看。"""
    if not path.exists():
        return {}
    return parse_config(path.read_text(encoding="utf-8-sig"))


def parse_config(text: str) -> dict[str, dict]:
    text = text.strip()
    if not text:
        return {}
    try:
        data = json.loads(text)
    except json.JSONDecodeError as e:
        raise ValueError(f"不是合法的 JSON：第 {e.lineno} 行第 {e.colno} 列，{e.msg}"
                         "（常见原因：少了逗号或引号，或者多了最后一个逗号）") from None
    if isinstance(data, dict) and "mcpServers" not in data and "servers" not in data and data:
        # 只粘贴了 {"服务名": {...}} 这一层也认
        if all(isinstance(v, dict) and ("command" in v or "url" in v) for v in data.values()):
            data = {"mcpServers": data}
    servers = data.get("mcpServers", data.get("servers", {} if not data else None)) if isinstance(data, dict) else None
    if not isinstance(servers, dict):
        raise ValueError('需要是这样的格式：{"mcpServers": {"服务名": {"command": ...}}}')
    out = {}
    for name, spec in servers.items():
        if not isinstance(spec, dict):
            raise ValueError(f"服务 {name} 的配置应该是一个对象 {{ }}")
        if not spec.get("command") and not spec.get("url"):
            raise ValueError(f"服务 {name} 需要 command（在本机启动）或 url（远程服务）")
        if spec.get("args") is not None and not isinstance(spec.get("args"), list):
            raise ValueError(f"服务 {name} 的 args 应该是列表 [ ]")
        for key in ("env", "headers"):
            if spec.get(key) is not None and not isinstance(spec.get(key), dict):
                raise ValueError(f"服务 {name} 的 {key} 应该是对象 {{ }}")
        out[str(name)] = spec
    return out


def validate_config_text(text: str) -> None:
    """保存前检查格式，不合法时抛 ValueError。"""
    parse_config(text)


def _expand(value: Any, env: Mapping[str, str]) -> Any:
    if isinstance(value, str):
        return re.sub(r"\$\{([A-Za-z_][A-Za-z0-9_]*)\}", lambda m: env.get(m.group(1), ""), value)
    if isinstance(value, list):
        return [_expand(v, env) for v in value]
    if isinstance(value, dict):
        return {k: _expand(v, env) for k, v in value.items()}
    return value


def tool_text(result: Any) -> str:
    """把 MCP 工具结果转成给模型看的文字。"""
    parts = []
    for c in getattr(result, "content", None) or []:
        kind = getattr(c, "type", "")
        if kind == "text":
            parts.append(c.text)
        elif kind == "image":
            parts.append(f"[图片 {getattr(c, 'mime_type', '')}]")
        elif kind == "audio":
            parts.append(f"[音频 {getattr(c, 'mime_type', '')}]")
        elif kind == "resource":
            res = getattr(c, "resource", None)
            parts.append(getattr(res, "text", None) or f"[资源 {getattr(res, 'uri', '')}]")
        elif kind == "resource_link":
            parts.append(f"[链接 {getattr(c, 'uri', '')}] {getattr(c, 'name', '')}")
    text = "\n".join(p for p in parts if p)
    structured = getattr(result, "structured_content", None)
    if not text and structured is not None:
        text = json.dumps(structured, ensure_ascii=False)
    if getattr(result, "is_error", False):
        return "错误：" + (text or "工具执行失败")
    return text or "（工具没有返回内容）"


def clean_schema(schema: Any) -> dict:
    """MCP 的输入格式基本就是 JSON Schema；去掉部分模型服务不接受的字段。"""
    if not isinstance(schema, dict):
        return {"type": "object", "properties": {}}
    s = {k: v for k, v in schema.items() if k not in ("$schema", "$id", "title")}
    s.setdefault("type", "object")
    if s.get("type") == "object":
        s.setdefault("properties", {})
    return s


class McpManager:
    """在一个后台线程的事件循环里维护所有 MCP 连接；对外提供同步接口给 Agent 用。"""

    def __init__(self, config_path: Path, log_dir: Path, env_path: Path | None = None,
                 environ: Mapping[str, str] | None = None):
        self.config_path = config_path
        self.log_dir = log_dir
        self.env_path = env_path
        self.environ = environ
        self.servers: dict[str, ServerState] = {}
        self.config_error = ""
        self._loop: asyncio.AbstractEventLoop | None = None
        self._thread: threading.Thread | None = None
        self._lock = threading.Lock()
        self._names: dict[str, tuple[str, str]] = {}    # 给模型的工具名 → (服务名, MCP 工具名)

    # ---------- 生命周期 ----------
    def start(self) -> None:
        if self._loop:
            return
        ready = threading.Event()

        def run() -> None:
            self._loop = asyncio.new_event_loop()
            asyncio.set_event_loop(self._loop)
            ready.set()
            self._loop.run_forever()

        self._thread = threading.Thread(target=run, name="yuandai-mcp", daemon=True)
        self._thread.start()
        ready.wait()

    def reload(self, wait: bool = True) -> None:
        """按 mcp.json 重新连接全部服务。wait=True 时等到都连上或失败（每个最多 CONNECT_TIMEOUT 秒）。"""
        self.start()
        fut = asyncio.run_coroutine_threadsafe(self._reload(), self._loop)
        if wait:
            fut.result(timeout=CONNECT_TIMEOUT + 15)

    def close(self) -> None:
        if not self._loop:
            return
        try:
            asyncio.run_coroutine_threadsafe(self._stop_all(), self._loop).result(timeout=15)
        except Exception:  # noqa: BLE001
            pass
        self._loop.call_soon_threadsafe(self._loop.stop)
        self._loop = None

    # ---------- 对外 ----------
    def status(self) -> dict:
        return {"config_error": self.config_error, "config_path": str(self.config_path),
                "servers": [s.to_dict() for s in self.servers.values()]}

    def tools(self) -> list:
        """转换成远黛的 Tool（名字形如 服务名__工具名）。"""
        from .tools import Tool
        out, names = [], {}
        for server in self.servers.values():
            if server.status != "connected":
                continue
            for t in server.tools:
                base = _NAME_OK.sub("_", f"{server.name}__{t.name}")[:64]
                name, n = base, 2
                while name in names:
                    suffix = f"_{n}"
                    name, n = base[: 64 - len(suffix)] + suffix, n + 1
                names[name] = (server.name, t.name)
                desc = (t.description or t.title or t.name).strip()
                out.append(Tool(
                    name=name,
                    description=f"[MCP 服务 {server.name}] {desc}"[:1024],
                    parameters=clean_schema(t.input_schema),
                    fn=self._make_caller(server.name, t.name),
                    # 服务自己声明只读才算只读；没声明的按有副作用处理
                    read_only=bool(getattr(t.annotations, "read_only_hint", False)),
                ))
        self._names = names
        return out

    def call(self, server: str, tool: str, arguments: dict) -> str:
        state = self.servers.get(server)
        if not state or state.status != "connected" or not self._loop:
            return f"错误：MCP 服务 {server} 没有连接"
        fut = asyncio.run_coroutine_threadsafe(state.client.call_tool(tool, arguments), self._loop)
        try:
            return tool_text(fut.result(timeout=CALL_TIMEOUT))
        except concurrent.futures.TimeoutError:
            fut.cancel()
            return f"错误：MCP 工具 {server}/{tool} 超过 {CALL_TIMEOUT} 秒没有返回"
        except Exception as e:  # noqa: BLE001
            return f"错误：MCP 工具 {server}/{tool} 调用失败：{type(e).__name__}: {e}"

    def _make_caller(self, server: str, tool: str):
        return lambda **kwargs: self.call(server, tool, kwargs)

    # ---------- 后台循环里运行 ----------
    async def _stop_all(self) -> None:
        for s in self.servers.values():
            if s.stop:
                s.stop.set()
        tasks = [s.task for s in self.servers.values() if s.task]
        if tasks:
            await asyncio.wait(tasks, timeout=10)
        self.servers = {}

    async def _reload(self) -> None:
        await self._stop_all()
        self.config_error = ""
        try:
            specs = read_config(self.config_path)
        except ValueError as e:
            self.config_error = str(e)
            return
        env = dict(_dotenv(self.env_path)) if self.env_path else {}
        env.update(os.environ if self.environ is None else self.environ)
        waits = []
        for name, spec in specs.items():
            state = ServerState(name=name, spec=spec)
            self.servers[name] = state
            if spec.get("disabled"):
                state.status = "disabled"
                continue
            ready = asyncio.get_running_loop().create_future()
            state.stop = asyncio.Event()
            state.task = asyncio.ensure_future(self._run_server(state, _expand(spec, env), ready))
            waits.append(ready)
        if waits:
            await asyncio.wait(waits, timeout=CONNECT_TIMEOUT)
        for s in self.servers.values():
            if s.status == "connecting":
                s.status, s.error = "error", f"{CONNECT_TIMEOUT} 秒内没有连上（可能还在下载，稍后点“重新连接”）"

    async def _run_server(self, state: ServerState, spec: dict, ready: asyncio.Future) -> None:
        from mcp import Client
        log = None
        try:
            if spec.get("url"):
                transport = self._http_transport(spec)
            else:
                from mcp.client.stdio import StdioServerParameters, stdio_client
                self.log_dir.mkdir(parents=True, exist_ok=True)
                log = open(self.log_dir / f"mcp-{_NAME_OK.sub('_', state.name)}.log", "a", encoding="utf-8")
                params = StdioServerParameters(
                    command=str(spec["command"]), args=[str(a) for a in spec.get("args") or []],
                    env={str(k): str(v) for k, v in (spec.get("env") or {}).items()} or None,
                    cwd=spec.get("cwd") or None)
                transport = stdio_client(params, errlog=log)
            async with Client(transport, read_timeout_seconds=CALL_TIMEOUT,
                              client_info=_client_info()) as client:
                tools, cursor = [], None
                for _ in range(50):
                    page = await client.list_tools(cursor=cursor)
                    tools.extend(page.tools)
                    cursor = page.next_cursor
                    if not cursor:
                        break
                state.client, state.tools, state.status, state.error = client, tools, "connected", ""
                if not ready.done():
                    ready.set_result(True)
                await state.stop.wait()
        except Exception as e:  # noqa: BLE001 — 包括 anyio 的 ExceptionGroup
            if not state.stop.is_set():
                state.status, state.error = "error", _describe(e)
        finally:
            state.client = None
            if state.status == "connected" and not state.stop.is_set():
                state.status, state.error = "error", "连接意外断开，可以点“重新连接”"
            if not ready.done():
                ready.set_result(False)
            if log:
                log.close()

    @staticmethod
    def _http_transport(spec: dict):
        headers = {str(k): str(v) for k, v in (spec.get("headers") or {}).items()}
        if str(spec.get("type", "")).lower() == "sse":
            from mcp.client.sse import sse_client
            return sse_client(spec["url"], headers=headers or None)
        import httpx2
        from mcp.client.streamable_http import streamable_http_client
        client = httpx2.AsyncClient(headers=headers, timeout=httpx2.Timeout(30, read=300), follow_redirects=False)
        return streamable_http_client(spec["url"], http_client=client)


def _client_info():
    from mcp_types import Implementation
    return Implementation(name="yuandai", version="0.1")


def _describe(e: BaseException) -> str:
    """把异常（可能是层层包裹的 ExceptionGroup）变成一句话。"""
    while getattr(e, "exceptions", None):      # ExceptionGroup（Python 3.10 没有这个内置类型）
        e = e.exceptions[0]
    if isinstance(e, FileNotFoundError):
        return f"找不到要启动的程序：{e.filename or e}。如果是 npx，需要先装 Node.js；如果是 uvx，需要先装 uv。"
    text = str(e) or type(e).__name__
    return f"{type(e).__name__}: {text}"[:500]


def _dotenv(path: Path) -> dict[str, str]:
    from .config import read_env_file
    return read_env_file(path)

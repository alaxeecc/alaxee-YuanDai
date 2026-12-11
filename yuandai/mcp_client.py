"""MCP（Model Context Protocol）连接：让远黛使用外部服务和工具。

配置写在 data/mcp.json，格式和 Claude Desktop、Cursor 等通用，MCP 服务 README 里给的配置
大多可以直接粘贴：

    {
      "mcpServers": {
        "filesystem": {"command": "npx", "args": ["-y", "@modelcontextprotocol/server-filesystem", "D:/文档"]},
        "remote":     {"url": "https://example.com/mcp", "headers": {"Authorization": "Bearer ${MY_TOKEN}"}},
        "old-style":  {"url": "https://example.com/sse", "type": "sse"},
        "notion":     {"url": "https://mcp.notion.com/mcp", "auth": "oauth"},
        "paused":     {"command": "uvx", "args": ["some-server"], "disabled": true}
      }
    }

- command/args/env：在本机启动的服务（stdio）；url：远程服务（Streamable HTTP，type 为 sse 时用旧版 SSE）。
- 值里的 ${变量名} 会替换成环境变量或 .env 里的值，Key 可以不写在 mcp.json 里。
- "auth": "oauth"：远程服务用网页登录（OAuth 2.1 + PKCE，自动注册远黛这个应用）。第一次连接时状态变成“要登录”，
  界面上给出登录链接；他在浏览器里授权后，平台跳回 http://127.0.0.1:<端口>/api/mcp/oauth/callback，远黛接着连上。
  登录凭证存在 data/mcp_oauth/<服务名>.json（会自动续期），以后不用再登录。
- 每个服务在后台保持连接；它们的工具以“服务名__工具名”的名字提供给模型。
- 各服务自己的输出写到 data/logs/mcp-<服务名>.log，连接失败时界面上会显示原因。
"""
from __future__ import annotations

import asyncio
import collections
import concurrent.futures
import json
import os
import re
import shutil
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Mapping

CONNECT_TIMEOUT = 60      # 首次连接（含 npx/uvx 下载）最长等多久
LOGIN_WAIT = 900          # 网页登录：等他在浏览器里授权最多等多久（秒）
OAUTH_PORT = 8765         # 远黛网页服务的端口（server.serve 启动时改成实际端口）；网页登录跳回这里
CALL_TIMEOUT = 120
LONGEST_CALL = 900        # 工具自己带了要等多久（timeout_seconds / wait_seconds，比如云电脑跑一条命令最多 600 秒）：照它的等，再多给一点


def call_timeout(arguments: dict | None) -> float:
    """这一次调用最多等多久：默认 CALL_TIMEOUT；参数里写了要等更久的（云电脑 exec 的 timeout_seconds、开机的 wait_seconds），
    照它的再加 30 秒，不然命令还在跑就被这边判超时（12-07 InstaBox）。"""
    asked = 0.0
    for key in ("timeout_seconds", "wait_seconds", "timeout"):
        try:
            asked = max(asked, float((arguments or {}).get(key) or 0))
        except (TypeError, ValueError):
            pass
    return float(min(max(CALL_TIMEOUT, asked + 30), LONGEST_CALL))
WATCH_EVERY = 5           # 每隔几秒看一眼有没有断开的服务要重连


def retry_after(fails: int, remote: bool) -> float:
    """断开或连不上的服务过多久再自动试一次：远程的（比如 Unreal，开着 UE 才连得上）勤一点，
    本机程序（每次要启动进程）慢一点。越连不上隔得越久，但一直会试。"""
    if remote:
        return min(10 * 2 ** fails, 60)
    return min(30 * 2 ** fails, 600)
_NAME_OK = re.compile(r"[^a-zA-Z0-9_-]")


@dataclass
class ServerState:
    name: str
    spec: dict
    status: str = "connecting"        # connecting / connected / error / disabled / login（等他在网页上登录）
    error: str = ""
    tools: list[Any] = field(default_factory=list)   # mcp_types.Tool
    client: Any = None
    stop: asyncio.Event | None = None
    task: asyncio.Future | None = None
    fails: int = 0                   # 连续几次自动重连没成功
    next_try: float = 0.0            # 下一次自动重连的时间（time.monotonic）；0 = 还没排
    login_url: str = ""              # 网页登录：要他打开的授权地址
    login_state: str = ""            # 授权地址里的 state（平台跳回来时用它认出是哪个服务）
    login_wait: asyncio.Future | None = None
    cwd: Path | None = None          # 本机服务的启动文件夹：它结果里的相对路径是相对这里的（local_paths）
    source: dict | None = None       # 按 mcp.json + .env 展开后的配置（reload 时比对：没变的服务不重开）

    def to_dict(self) -> dict:
        kind = "远程" if self.spec.get("url") else "本机"
        error = self.error
        if self.status == "error" and self.next_try:
            wait = max(0, round(self.next_try - time.monotonic()))
            error += f"（{wait} 秒后自动再试）" if wait else "（正在自动重连…）"
        return {"name": self.name, "status": self.status, "error": error, "kind": kind,
                "login_url": self.login_url if self.status == "login" else "",
                "oauth": is_oauth(self.spec),
                "tools": [{"name": t.name, "description": (t.description or "")[:200],
                           "destructive": bool(getattr(t.annotations, "destructive_hint", False)),
                           "read_only": bool(getattr(t.annotations, "read_only_hint", False))} for t in self.tools]}


def is_oauth(spec: dict) -> bool:
    return bool(spec.get("url")) and str(spec.get("auth") or "").lower() == "oauth"


def oauth_redirect_uri() -> str:
    return f"http://127.0.0.1:{OAUTH_PORT}/api/mcp/oauth/callback"


class OAuthFile:
    """网页登录的凭证存在一个文件里（MCP 库的 TokenStorage）。远黛换了端口时，以前注册的应用作废、重新注册。"""

    def __init__(self, path: Path, redirect: str):
        self.path, self.redirect = path, redirect

    def _read(self) -> dict:
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
            return data if isinstance(data, dict) else {}
        except (OSError, ValueError):
            return {}

    def _write(self, data: dict) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        tmp.replace(self.path)

    async def get_tokens(self):
        from mcp.shared.auth import OAuthToken
        data = self._read()
        if not data.get("tokens") or data.get("redirect") != self.redirect:
            return None
        try:
            return OAuthToken.model_validate(data["tokens"])
        except Exception:  # noqa: BLE001 — 坏了就重新登录
            return None

    async def set_tokens(self, tokens) -> None:
        data = self._read()
        data["tokens"] = tokens.model_dump(mode="json", exclude_none=True)
        data["redirect"], data["saved"] = self.redirect, time.time()
        self._write(data)

    def expires_at(self) -> float | None:
        """存着的凭证什么时候过期（存的时间 + 有效期）；不知道返回 None。"""
        data = self._read()
        tokens = data.get("tokens") or {}
        try:
            return float(data["saved"]) + float(tokens["expires_in"])
        except (KeyError, TypeError, ValueError):
            return None

    def can_refresh(self) -> bool:
        return bool((self._read().get("tokens") or {}).get("refresh_token"))

    async def get_client_info(self):
        from mcp.shared.auth import OAuthClientInformationFull
        data = self._read()
        if not data.get("client") or data.get("redirect") != self.redirect:
            return None
        try:
            return OAuthClientInformationFull.model_validate(data["client"])
        except Exception:  # noqa: BLE001
            return None

    async def set_client_info(self, client_info) -> None:
        data = self._read()
        if data.get("redirect") != self.redirect:
            data = {}
        data["client"] = client_info.model_dump(mode="json", exclude_none=True)
        data["redirect"] = self.redirect
        self._write(data)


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
        if spec.get("auth") is not None and (str(spec["auth"]).lower() != "oauth" or not spec.get("url")):
            raise ValueError(f"服务 {name} 的 auth 只能是 \"oauth\"（网页登录），而且只用于 url 远程服务")
        out[str(name)] = spec
    return out


def validate_config_text(text: str) -> None:
    """保存前检查格式，不合法时抛 ValueError。"""
    parse_config(text)


def work_dir(spec: Mapping[str, Any], name: str, files_dir: Path) -> Path | None:
    """本机运行的 MCP 服务从哪个文件夹启动（2026-12-01：她用“自己用浏览器”逛闲鱼，Playwright 把 .playwright-mcp/ 日志、
    页面快照和截图全写进了启动远黛的文件夹——就是代码仓库——差点被一起提交）。
    服务自己写了 cwd 就用它；参数里用了当前文件夹下的相对路径（他自己加的 `python server.py` 这种）照旧；
    其余都在 数据目录/mcp-files/<服务名>/ 里启动，它们随手写的文件都落在那里。"""
    if spec.get("cwd"):
        return Path(str(spec["cwd"]))
    for a in [spec.get("command")] + list(spec.get("args") or []):
        a = str(a or "")
        if a and not a.startswith("-") and not Path(a).is_absolute() and ("/" in a or "\\" in a or "." in a) \
                and (Path.cwd() / a).exists():
            return None
    d = files_dir / (_NAME_OK.sub("_", name) or "server")
    d.mkdir(parents=True, exist_ok=True)
    return d


def files_note(files_dir: Path, root: Path) -> str:
    """给她的一句话：外部工具（浏览器等）存下的文件在哪个文件夹，回看时去哪读。没有就空。"""
    try:
        dirs = sorted(d for d in files_dir.iterdir() if d.is_dir() and any(d.rglob("*")))
    except OSError:
        return ""
    if not dirs:
        return ""

    def show(d: Path) -> str:
        try:
            return d.resolve().relative_to(root.resolve()).as_posix() + "/"
        except ValueError:
            return str(d) + "/"
    return ("你用外部工具时它们存下的文件（浏览器的截图、页面快照、日志等）在："
            + "、".join(show(d) for d in dirs[:6])
            + "。以后要回看之前做过的（比如上次在网页上看到了什么），用 list_files / read_file 读这里；别去别的地方找。")


def move_leftovers(src_root: Path, files_dir: Path, server: str = "browser") -> int:
    """老版本把浏览器（Playwright）的 .playwright-mcp/ 写在了启动远黛的文件夹（代码仓库）里：搬到 mcp-files/<浏览器>/ 下，
    她以后在同一个地方找得到，也不会被提交。返回搬了几个文件。"""
    old = src_root / ".playwright-mcp"
    if not old.is_dir():
        return 0
    try:                                         # 只搬到同一个文件夹下的 data/ 里（测试用临时 data 时不碰他真的文件）
        files_dir.resolve().relative_to(src_root.resolve())
    except ValueError:
        return 0
    dest = files_dir / (_NAME_OK.sub("_", server) or "browser") / ".playwright-mcp"
    n = 0
    for f in sorted(old.rglob("*")):
        if not f.is_file():
            continue
        to = dest / f.relative_to(old)
        try:
            to.parent.mkdir(parents=True, exist_ok=True)
            if not to.exists():
                f.replace(to)
                n += 1
        except OSError:
            pass
    try:
        for d in sorted((x for x in old.rglob("*") if x.is_dir()), reverse=True):
            d.rmdir()
        old.rmdir()
    except OSError:
        pass
    return n


def _expand(value: Any, env: Mapping[str, str]) -> Any:
    if isinstance(value, str):
        return re.sub(r"\$\{([A-Za-z_][A-Za-z0-9_]*)\}", lambda m: env.get(m.group(1), ""), value)
    if isinstance(value, list):
        return [_expand(v, env) for v in value]
    if isinstance(value, dict):
        return {k: _expand(v, env) for k, v in value.items()}
    return value


MEDIA_KEEP = 200                 # data/media 里最多留几张工具返回的图片（旧的删掉）
MEDIA_MAX_BYTES = 25 * 1024 * 1024
MEDIA_NAME = re.compile(r"^mcp-[0-9]{8}-[0-9]{6}-[0-9a-f]{6}\.(png|jpg|webp|gif)$")
_EXT = {"image/png": "png", "image/jpeg": "jpg", "image/jpg": "jpg", "image/webp": "webp", "image/gif": "gif"}
_MAGIC = {"png": b"\x89PNG", "jpg": b"\xff\xd8\xff", "gif": b"GIF8", "webp": b"RIFF"}
# 文字里夹着的图片：data URI，或者一长串以 PNG / JPEG / WebP / GIF 文件头开头的 base64（UE 的视口截图就是这样返回的）
_B64_IMAGE = re.compile(r"(?:data:image/[a-z+]+;base64,)?((?:iVBORw0KGgo|/9j/|UklGR|R0lGOD)[A-Za-z0-9+/=\\\s]{400,})")


def _sniff(data: bytes) -> str:
    for ext, magic in _MAGIC.items():
        if data.startswith(magic) and (ext != "webp" or data[8:12] == b"WEBP"):
            return ext
    return ""


def save_media(data: bytes, media_dir: Path, mime: str = "") -> str | None:
    """把工具返回的图片存到 data/media，返回文件名（不是图片、太大时返回 None）。"""
    import secrets
    ext = _sniff(data) or _EXT.get(mime.lower(), "")
    if not ext or not data or len(data) > MEDIA_MAX_BYTES or not _sniff(data):
        return None
    media_dir.mkdir(parents=True, exist_ok=True)
    name = f"mcp-{time.strftime('%Y%m%d-%H%M%S')}-{secrets.token_hex(3)}.{ext}"
    (media_dir / name).write_bytes(data)
    old = sorted((f for f in media_dir.iterdir() if MEDIA_NAME.match(f.name)), key=lambda f: f.name)
    for f in old[:-MEDIA_KEEP]:
        try:
            f.unlink()
        except OSError:
            pass
    return name


def _image_note(name: str | None, media_dir: Path | None, what: str) -> str:
    if not name or media_dir is None:
        return f"[{what}（没有保存）]"
    return (f"[图片 {name}] 已保存到 {media_dir / name}。用户在聊天的工具记录里能看到这张图。"
            f"要知道图里有什么，用 look_at_image 看（image 填 {name}，带上你想知道的）；"
            "没有这个工具时你看不到图片内容，不要描述你没看到的东西。")


def _decode(b64: str) -> bytes | None:
    import base64
    import binascii
    clean = re.sub(r"[\s\\]", "", b64)
    try:
        return base64.b64decode(clean + "=" * (-len(clean) % 4), validate=False)
    except (binascii.Error, ValueError):
        return None


def _strip_inline_images(text: str, media_dir: Path | None) -> str:
    """文字里夹着的 base64 图片：存成文件，换成一句说明（几 MB 的 base64 给模型看没有意义，只会被截断、撑爆上下文）。"""
    if len(text) < 500 or not _B64_IMAGE.search(text):
        return text

    def repl(m: re.Match) -> str:
        data = _decode(m.group(1))
        if not data or not _sniff(data):
            return m.group(0)
        name = save_media(data, media_dir) if media_dir is not None else None
        return _image_note(name, media_dir, "图片")

    return _B64_IMAGE.sub(repl, text)


def tool_text(result: Any, media_dir: Path | None = None) -> str:
    """把 MCP 工具结果转成给模型看的文字。图片（不管是图片块、资源，还是夹在文字里的 base64）存到 media_dir，
    文字里只留一句说明和文件名，网页的工具记录里会把图显示出来。"""
    parts = []
    for c in getattr(result, "content", None) or []:
        kind = getattr(c, "type", "")
        if kind == "text":
            parts.append(_strip_inline_images(c.text or "", media_dir))
        elif kind == "image":
            mime = getattr(c, "mime_type", None) or getattr(c, "mimeType", "") or ""
            data = _decode(getattr(c, "data", "") or "")
            name = save_media(data, media_dir, mime) if data and media_dir is not None else None
            parts.append(_image_note(name, media_dir, f"图片 {mime}"))
        elif kind == "audio":
            parts.append(f"[音频 {getattr(c, 'mime_type', '')}]")
        elif kind == "resource":
            res = getattr(c, "resource", None)
            blob = getattr(res, "blob", None)
            mime = str(getattr(res, "mime_type", None) or getattr(res, "mimeType", "") or "")
            if getattr(res, "text", None):
                parts.append(_strip_inline_images(res.text, media_dir))
            elif blob and (mime.startswith("image/") or not mime):
                data = _decode(blob)
                name = save_media(data, media_dir, mime) if data and media_dir is not None else None
                parts.append(_image_note(name, media_dir, f"图片 {getattr(res, 'uri', '')}") if name or mime
                             else f"[资源 {getattr(res, 'uri', '')}]")
            else:
                parts.append(f"[资源 {getattr(res, 'uri', '')}]")
        elif kind == "resource_link":
            parts.append(f"[链接 {getattr(c, 'uri', '')}] {getattr(c, 'name', '')}")
    text = "\n".join(p for p in parts if p)
    structured = getattr(result, "structured_content", None)
    if not text and structured is not None:
        text = _strip_inline_images(json.dumps(structured, ensure_ascii=False), media_dir)
    if getattr(result, "is_error", False):
        return "错误：" + (text or "工具执行失败")
    return text or "（工具没有返回内容）"


_REL_FILE = re.compile(r"(?<![\w/\\:.~-])((?:\.{1,2}[\\/])?[\w.\-]+(?:[\\/][\w.\-]+)*\.(?:png|jpe?g|webp|gif|ya?ml|log|"
                       r"pdf|txt|json|md|html?|csv|xlsx?|docx?|zip|mp3|wav|mp4))(?![\w\\/])", re.I)


def local_paths(text: str, cwd: Path | None) -> str:
    """本机服务结果里提到的、它自己存下的文件（相对它的启动文件夹）换成完整路径。
    12-01 云端：浏览器截图说“保存为 ./xianyu-im-….png”、快照写“.playwright-mcp\\page-….yml”，
    她拿这个相对路径去 look_at_image / read_file，相对的是工作目录，找不到；找快照时 find_files 也搜不到（点开头的文件夹）。
    只换真有这个文件的（网址、没存下来的名字不动）。"""
    if not text or cwd is None:
        return text

    def full(m: re.Match) -> str:
        rel = m.group(1)
        try:
            f = (cwd / rel.replace("\\", "/")).resolve()
            return str(f) if f.is_file() else rel
        except (OSError, ValueError):
            return rel
    return _REL_FILE.sub(full, text)


def upload_note(roots: list[Path]) -> str:
    """Playwright 上传文件的用法（12-01：她在微店传商品图，直接调 browser_file_upload 两次都报
    “can only be used when there is related modal state present”）：工具说明里只写了参数，没写前提。"""
    where = "、".join(str(d) for d in roots)
    return (f"\n用法：先用 browser_click 点网页上的上传按钮/区域，等出现选择文件框（快照里会有 File chooser），"
            f"再调用这个工具；paths 写完整路径。能传的文件在这些文件夹里：{where}（程序会替你交给浏览器；不在里面的先复制进去）。")


# 浏览器几个工具的说明后面加的用法（page_digest.py：先读页面结构，截图最后才用）
BROWSER_NOTES = {
    "browser_navigate": "\n结果后面附“页面要点”（弹窗、标题、输入框、按钮、链接，都带 ref）：直接拿 ref 去点、去填，不用再快照或截图。"
                        "去过的网站会附“站点经验”。",
    "browser_snapshot": "\n一般不用调：每次动作后的结果里已经附了页面要点。要看某一块的全部内容时用 target 写那块的 ref；"
                        "整页太长时程序只给要点、全文存文件。",
    "browser_take_screenshot": "\n截图 + look_at_image 又慢（10 秒以上）又另花看图的钱。看页面上有什么字、有没有登录、按钮在哪，"
                               "先看结果里的页面要点或用 browser_find；只在要看图片本身、验证码、版面排得对不对时才截图。",
    "browser_find": "\n找页面上的字（比如“退出登录”“余额”）最省：比截图看图快得多。",
}

def headless(spec: dict | None) -> bool:
    """她自己的浏览器平时不开窗口（--headless）。"""
    return "--headless" in [str(a) for a in ((spec or {}).get("args") or [])]


def with_window(spec: dict) -> dict:
    """同一个浏览器、同一个资料夹，只是开着窗口（要他亲自登录、输验证码时）。"""
    out = json.loads(json.dumps(spec))
    out["args"] = [a for a in out.get("args") or [] if str(a) != "--headless"]
    return out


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
                 environ: Mapping[str, str] | None = None, work_root: Path | None = None):
        self.config_path = config_path
        self.log_dir = log_dir
        self.files_dir = log_dir.parent / "mcp-files"     # 本机服务的启动文件夹（work_dir）
        self.install_dir = log_dir.parent / "self-installed"   # 她自己装的工具下载到这里（self_install.py）
        self.work_root = Path(work_root) if work_root is not None else None   # 她的工作目录（roots 里给本机服务）
        self.env_path = env_path
        self.environ = environ
        self.servers: dict[str, ServerState] = {}
        self.config_error = ""
        self._loop: asyncio.AbstractEventLoop | None = None
        self._thread: threading.Thread | None = None
        self._lock = threading.Lock()
        self._names: dict[str, tuple[str, str]] = {}    # 给模型的工具名 → (服务名, MCP 工具名)
        # 每个服务最近的调用：(时间, 用途 usage.current_purpose)。她做项目时他在聊天里用了浏览器，项目就让出来（server.ventures_once）
        self.recent: dict[str, collections.deque] = {}
        self._env: dict[str, str] = {}
        self._watch: asyncio.Future | None = None
        # 她操作网页的本事（page_digest.py）：浏览器结果附页面要点、收短大快照；站点经验记在 数据目录/sites.json
        from .site_notes import SiteNotes
        self.sites = SiteNotes(log_dir.parent / "sites.json")
        self._pages: dict[str, Any] = {}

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

    def reload(self, wait: bool = True, force: bool = False, restart: tuple = ()) -> None:
        """按 mcp.json 连接服务：新加的连上、拿掉的断开、配置（或它用的 .env 变量）改了的重开、没连上的再试一次；
        没变、连着的服务原样不动——她正在用的工具不会被打断，所以她回答时也能改（2026-12-04 他：“她回答的时候
        又点不了保存，这个应该自动保存应用吧”）。force=True 全部重开；restart 里的服务也重开（比如刚退出了它的网页登录）。
        wait=True 时等到都连上或失败（每个最多 CONNECT_TIMEOUT 秒）。"""
        self.start()
        fut = asyncio.run_coroutine_threadsafe(self._reload(force, tuple(restart)), self._loop)
        if wait:
            fut.result(timeout=CONNECT_TIMEOUT + 15)

    def close(self) -> None:
        if not self._loop:
            return
        try:
            asyncio.run_coroutine_threadsafe(self._stop_all(), self._loop).result(timeout=15)
        except Exception:  # noqa: BLE001
            pass
        try:
            asyncio.run_coroutine_threadsafe(self._stop_watch(), self._loop).result(timeout=5)
        except Exception:  # noqa: BLE001
            pass
        self._loop.call_soon_threadsafe(self._loop.stop)
        self._loop = None

    # ---------- 本机服务能碰哪些文件夹（MCP roots） ----------
    def roots_for(self, cwd: Path | None) -> list[Path]:
        """告诉本机服务哪些文件夹是“工作区”（12-01：她在微店上架商品，图是 draw_image 画好存在 data/media 的，
        浏览器（Playwright MCP）默认只许碰它的启动文件夹，传不上去）。Playwright 收到 roots 后就只认这些，
        所以启动文件夹排第一（它随手写的快照、截图照旧落在那里）。其余：她的工作目录、她画的图和他发来的文件、
        她自己项目的文件夹。"""
        data = self.config_path.parent
        out: list[Path] = []
        for d in (cwd, self.work_root, data / "media", data / "files", data / "ventures"):
            if d is None:
                continue
            d = Path(d)
            if d.parent == data and d.name in ("media", "files", "ventures"):
                d.mkdir(parents=True, exist_ok=True)
            d = d.resolve()
            if d.is_dir() and d not in out:
                out.append(d)
        return out

    def _roots_callback(self, cwd: Path | None):
        async def list_roots(_context):
            from mcp import types as mt
            return mt.ListRootsResult(roots=[mt.Root(uri=d.as_uri(), name=d.name) for d in self.roots_for(cwd)])
        return list_roots

    # ---------- 对外 ----------
    def status(self) -> dict:
        return {"config_error": self.config_error, "config_path": str(self.config_path),
                "servers": [s.to_dict() for s in self.servers.values()]}

    def tools(self) -> list:
        """转换成远黛的 Tool（名字形如 服务名__工具名）。"""
        from .tools import Tool
        out, names = [], {}
        for server in list(self.servers.values()):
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
                if t.name == "browser_file_upload" and not server.spec.get("url"):
                    desc += upload_note(self.roots_for(None))
                if self._is_browser(server):
                    desc += BROWSER_NOTES.get(t.name, "")
                out.append(Tool(
                    name=name,
                    description=f"[MCP 服务 {server.name}] {desc}"[:1024],
                    parameters=clean_schema(t.input_schema),
                    fn=self._make_caller(server.name, t.name),
                    # 服务自己声明只读才算只读；没声明的按有副作用处理
                    read_only=bool(getattr(t.annotations, "read_only_hint", False)),
                    group=server.name,
                ))
        for server in list(self.servers.values()):       # 浏览器服务多一个“记站点经验”（她自己的记录，不碰网页）
            if server.status == "connected" and self._is_browser(server):
                name = _NAME_OK.sub("_", f"{server.name}__site_note")[:64]
                if name not in names:
                    out.append(Tool(
                        name=name,
                        description=("记一句这个网站的经验：怎么登录、按钮/入口在哪、哪个网址直接到后台、要什么条件、哪一步会卡。"
                                     "下次打开这个网站，浏览器结果里会先给你看，少绕路。一句话 150 字以内；"
                                     "账号密码验证码不要记。记错了用 replace 写旧经验里的几个字换掉（note 留空 = 删掉）。"),
                        parameters={"type": "object", "properties": {
                            "site": {"type": "string", "description": "网站网址或域名，比如 58pic.com"},
                            "note": {"type": "string", "description": "经验，一句话"},
                            "replace": {"type": "string", "description": "要换掉/删掉的旧经验里的几个字（可不填）"}},
                            "required": ["site"]},
                        fn=lambda site="", note="", replace="": self.sites.note(site, note, replace),
                        read_only=True, bookkeeping=True, group=server.name))
        self._names = names
        return out

    @staticmethod
    def _is_browser(state: "ServerState") -> bool:
        """Playwright 浏览器服务（有 browser_snapshot 这个工具的本机服务）。"""
        return any(getattr(t, "name", "") == "browser_snapshot" for t in state.tools or [])

    def _page(self, server: str):
        from .page_digest import PageHelper
        if server not in self._pages:
            self._pages[server] = PageHelper(self.sites)
        return self._pages[server]

    def call(self, server: str, tool: str, arguments: dict) -> str:
        state = self.servers.get(server)
        if not state or state.status != "connected" or not self._loop:
            return f"错误：MCP 服务 {server} 没有连接"
        if tool == "browser_file_upload" and state.cwd is not None and not state.spec.get("url"):
            arguments = self._uploadable(arguments, state.cwd)
        from .usage import current_purpose
        self.recent.setdefault(server, collections.deque(maxlen=50)).append((time.time(), current_purpose()))
        wait = call_timeout(arguments)
        fut = asyncio.run_coroutine_threadsafe(
            state.client.call_tool(tool, arguments, **({"read_timeout_seconds": wait} if wait > CALL_TIMEOUT else {})), self._loop)
        try:
            text = local_paths(tool_text(fut.result(timeout=wait), self.config_path.parent / "media"), state.cwd)
            if self._is_browser(state):
                text = self._page(server).after(tool, text, state.cwd, arguments)
            return text
        except concurrent.futures.TimeoutError:
            fut.cancel()
            return f"错误：MCP 工具 {server}/{tool} 超过 {wait:.0f} 秒没有返回"
        except Exception as e:  # noqa: BLE001
            return f"错误：MCP 工具 {server}/{tool} 调用失败：{type(e).__name__}: {e}"

    # ---------- 重开一个服务（她的浏览器：显示 / 收起窗口） ----------
    def relaunch(self, name: str, spec: dict) -> bool:
        """按给的配置重开这一个服务（不写 mcp.json，别的服务不动；下次 reload 还是按 mcp.json）。连上了返回 True。"""
        if not self._loop or name not in self.servers:
            return False
        try:
            return bool(asyncio.run_coroutine_threadsafe(self._relaunch(name, spec), self._loop)
                        .result(timeout=CONNECT_TIMEOUT + 20))
        except Exception:  # noqa: BLE001
            return False

    async def _relaunch(self, name: str, spec: dict) -> bool:
        state = self.servers[name]
        if state.stop:
            state.stop.set()
        if state.task:
            await asyncio.wait([state.task], timeout=10)
        state.spec, state.status, state.error, state.tools = spec, "connecting", "", []
        state.fails, state.next_try = 0, 0.0
        ready = asyncio.get_running_loop().create_future()
        state.stop = asyncio.Event()
        state.task = asyncio.ensure_future(self._run_server(state, _expand(spec, self._env), ready))
        await asyncio.wait([ready], timeout=CONNECT_TIMEOUT)
        return state.status == "connected"

    def _uploadable(self, arguments: dict, cwd: Path) -> dict:
        """浏览器上传：她给的文件在我们许它碰的文件夹（roots_for：工作目录、她画的图、他发来的、项目文件夹）里、
        却不在浏览器的启动文件夹里 → 先复制到 启动文件夹/uploads/ 再交给浏览器。
        12-01 云端：Playwright 没认 roots，只许启动文件夹，她传 data/media 的图被拒（“outside allowed roots”），
        试了三次才想到自己复制。别的地方的文件照旧交过去（浏览器会拒，不替它放宽）。"""
        paths = arguments.get("paths")
        if not isinstance(paths, list):
            return arguments
        home = cwd.resolve()
        allowed = [d for d in self.roots_for(cwd) if d != home]
        out = []
        for raw in paths:
            try:
                f = Path(str(raw)).resolve()
                secret = f.name.lower().startswith(".env") or ".git" in f.parts or f.suffix.lower() in (".key", ".pem")
                if secret:
                    out.append(raw)          # 密钥一类：不替它复制（浏览器自己也会拒）
                    continue
                if f.is_file() and home not in f.parents and any(d in f.parents for d in allowed):
                    dest = home / "uploads" / f.name
                    dest.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(f, dest)
                    out.append(str(dest))
                    continue
            except OSError:
                pass
            out.append(raw)
        return {**arguments, "paths": out}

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

    async def _reload(self, force: bool = False, restart: tuple = ()) -> None:
        self.config_error = ""
        try:
            from .ext_catalog import upgrade_config
            upgrade_config(self.config_path)       # 以前“给她加本事”加的、现在已经不能用的写法，先换成新的
        except Exception:  # noqa: BLE001 — 升级不了就按原样连，不能因此连不上别的
            pass
        try:
            specs = read_config(self.config_path)
        except ValueError as e:
            self.config_error = str(e)             # 配置写坏了：连着的先照旧用，改好再说
            return
        # 他在界面上保存的（.env）优先于系统环境变量：Windows 里留着一个旧的同名变量时，
        # 贴了新 Token 也一直拿旧的去连 → 401 → 一直重连（12-03 GitHub）
        env = dict(os.environ if self.environ is None else self.environ)
        env.update(_dotenv(self.env_path) if self.env_path else {})
        self._env = env
        if self._watch is None or self._watch.done():
            self._watch = asyncio.ensure_future(self._watchdog())
        servers = dict(self.servers)               # 换整个字典（别的线程正在遍历旧的也不出错）
        stopping = [s for n, s in servers.items() if n not in specs]
        for name in [n for n in servers if n not in specs]:
            del servers[name]
        waits, starts = [], []
        for name, spec in specs.items():
            source = _expand(spec, env)
            old = servers.get(name)
            if old is not None and not force and name not in restart and old.source == source and old.status != "error":
                continue                           # 没变、连着（或正在连 / 等登录 / 停用）：不动
            if old is not None:
                stopping.append(old)
            state = ServerState(name=name, spec=spec, source=source)
            servers[name] = state
            if spec.get("disabled"):
                state.status = "disabled"
                continue
            starts.append((state, source))
        await self._stop(stopping)
        self.servers = servers
        for state, source in starts:
            ready = asyncio.get_running_loop().create_future()
            state.stop = asyncio.Event()
            state.task = asyncio.ensure_future(self._run_server(state, source, ready))
            waits.append(ready)
        if waits:
            await asyncio.wait(waits, timeout=CONNECT_TIMEOUT)
        for state, _ in starts:
            if state.status == "connecting":
                state.status, state.error = "error", f"{CONNECT_TIMEOUT} 秒内没有连上（可能还在下载，稍后点“重新连接”）"

    @staticmethod
    async def _stop(states: list) -> None:
        for s in states:
            if s.stop:
                s.stop.set()
        tasks = [s.task for s in states if s.task]
        if tasks:
            await asyncio.wait(tasks, timeout=10)

    async def _stop_watch(self) -> None:
        watch, self._watch = self._watch, None
        if watch is not None:
            watch.cancel()
            await asyncio.gather(watch, return_exceptions=True)

    async def _watchdog(self) -> None:
        """断开的、没连上的服务自动重连（比如 UE 关了又打开、换关卡时 Unreal MCP 断一下）。
        不用用户去点“重新连接”；重连成功后她马上又能用这个服务的工具。"""
        while True:
            await asyncio.sleep(WATCH_EVERY)
            try:
                self._retry_due(time.monotonic())
            except Exception:  # noqa: BLE001 — 看门的不能自己倒下
                pass

    def _retry_due(self, now: float) -> list[str]:
        started = []
        for state in list(self.servers.values()):
            if state.status != "error" or state.spec.get("disabled") or (state.task and not state.task.done()):
                continue
            remote = bool(state.spec.get("url"))
            if not state.next_try:
                state.next_try = now + retry_after(state.fails, remote)
                continue
            if now < state.next_try:
                continue
            state.fails += 1
            state.next_try = now + retry_after(state.fails, remote)
            ready = asyncio.get_running_loop().create_future()
            state.stop = asyncio.Event()
            state.task = asyncio.ensure_future(self._run_server(state, _expand(state.spec, self._env), ready))
            started.append(state.name)
        return started

    async def _run_server(self, state: ServerState, spec: dict, ready: asyncio.Future) -> None:
        from mcp import Client
        log = None
        log_path, log_start = None, 0
        http_seen: dict = {}       # 远程服务最后一次报错的 HTTP 状态码（MCP 库只说“服务返回了错误”，401 要自己记）
        roots = None               # 本机服务才给 roots（远程服务碰不到这台电脑上的文件夹）
        try:
            if spec.get("url"):
                from .net import NET   # 外网的远程服务（GitHub……）走远黛检测到的代理；本机的直连
                proxy = await asyncio.to_thread(NET.route, str(spec["url"]))
                auth = self._oauth(state, spec, ready) if is_oauth(spec) else None
                transport = self._http_transport(spec, proxy, http_seen, auth)
            else:
                from mcp.client.stdio import StdioServerParameters, stdio_client
                self.log_dir.mkdir(parents=True, exist_ok=True)
                log_path = self.log_dir / f"mcp-{_NAME_OK.sub('_', state.name)}.log"
                log = open(log_path, "a", encoding="utf-8")
                log_start = log.tell()
                # 代理 / 国内源告诉子程序（npx、uvx 第一次要下载东西；MCP 默认不把这些环境变量传下去）
                from .net import NET
                net_env = await asyncio.to_thread(NET.subprocess_env)
                own_env = {str(k): str(v) for k, v in (spec.get("env") or {}).items()}
                if spec.get("installed_by") == "yuandai":   # 她自己装的：不跑安装脚本、只装进她自己的文件夹，配置里改不掉
                    from .self_install import sandbox_env
                    own_env.update(await asyncio.to_thread(sandbox_env, self.install_dir))
                cwd = work_dir(spec, state.name, self.files_dir)
                state.cwd = cwd if cwd is not None else Path.cwd()
                params = StdioServerParameters(
                    command=str(spec["command"]), args=[str(a) for a in spec.get("args") or []],
                    env={**net_env, **own_env} or None, cwd=cwd)
                transport = stdio_client(params, errlog=log)
                roots = self._roots_callback(cwd if cwd is not None else Path.cwd())
            async with Client(transport, read_timeout_seconds=CALL_TIMEOUT,
                              client_info=_client_info(),
                              list_roots_callback=roots) as client:
                tools, cursor = [], None
                for _ in range(50):
                    page = await client.list_tools(cursor=cursor)
                    tools.extend(page.tools)
                    cursor = page.next_cursor
                    if not cursor:
                        break
                state.client, state.tools, state.status, state.error = client, tools, "connected", ""
                state.fails, state.next_try = 0, 0.0
                if not ready.done():
                    ready.set_result(True)
                await state.stop.wait()
        except Exception as e:  # noqa: BLE001 — 包括 anyio 的 ExceptionGroup
            if not state.stop.is_set():
                state.status, state.error = "error", _describe(e, spec.get("url"), state.name,
                                                             None if is_oauth(spec) else http_seen.get("status"))
                if log_path:
                    if log:
                        log.flush()
                    said = _log_tail(log_path, log_start)
                    if said:   # 程序自己退出时，它最后说的话往往就是原因（缺参数、缺依赖、版本不对……）
                        state.error = f"{state.error}。它最后输出：{said}"[:700]
        finally:
            state.client = None
            if state.status == "connected" and not state.stop.is_set():
                state.status, state.error, state.tools = "error", "连接断开了", []
            if not ready.done():
                ready.set_result(False)
            if log:
                log.close()

    # ---------- 网页登录（OAuth） ----------
    @property
    def oauth_dir(self) -> Path:
        return self.config_path.parent / "mcp_oauth"

    def oauth_file(self, name: str) -> Path:
        return self.oauth_dir / f"{_NAME_OK.sub('_', name)}.json"

    def _oauth(self, state: ServerState, spec: dict, ready: asyncio.Future):
        """MCP 库的 OAuth：要登录时把授权地址放到状态里（界面显示“去登录”），等平台跳回 /api/mcp/oauth/callback。"""
        from urllib.parse import parse_qs, urlsplit

        from mcp.client.auth import OAuthClientProvider
        from mcp.shared.auth import OAuthClientMetadata
        redirect = oauth_redirect_uri()

        async def on_redirect(url: str) -> None:
            state.login_url = url
            state.login_state = (parse_qs(urlsplit(url).query).get("state") or [""])[0]
            state.login_wait = asyncio.get_running_loop().create_future()
            state.status, state.error = "login", ""
            if not ready.done():
                ready.set_result(False)          # 不用等他登录完：reload 先返回，界面显示“去登录”

        async def on_callback():
            try:
                return await asyncio.wait_for(state.login_wait, LOGIN_WAIT)
            except asyncio.TimeoutError:
                raise LoginError(f"等了 {LOGIN_WAIT // 60} 分钟还没在网页上登录") from None
            finally:
                state.login_url, state.login_state, state.login_wait = "", "", None

        meta = OAuthClientMetadata(
            client_name="远黛 YuanDai", redirect_uris=[redirect], grant_types=["authorization_code", "refresh_token"],
            response_types=["code"], token_endpoint_auth_method="none", scope=spec.get("scope") or None)
        storage = OAuthFile(self.oauth_file(state.name), redirect)

        class Provider(OAuthClientProvider):
            """MCP 库读回存着的凭证时不知道它什么时候过期，当它一直有效：重启后拿过期的去连 → 401 → 直接要他重新登录
            （12-02 Cloudflare：凭证一小时就过期，续期其实一下就成功）。这里告诉它过期时间，过期了先用续期凭证换新的。"""

            async def _initialize(self) -> None:
                await super()._initialize()
                if self.context.current_tokens is not None:
                    exp = storage.expires_at()
                    if exp is not None:
                        self.context.token_expiry_time = exp - 60          # 留一分钟：快过期的也先续
                    elif storage.can_refresh():
                        self.context.token_expiry_time = 1.0               # 不知道什么时候存的：先续一次
        return Provider(server_url=str(spec["url"]), client_metadata=meta, storage=storage,
                        redirect_handler=on_redirect, callback_handler=on_callback)

    def oauth_callback(self, login_state: str, code: str = "", iss: str | None = None, error: str = "") -> str:
        """平台跳回来了（网页服务的 /api/mcp/oauth/callback 调这里）。返回是哪个服务；对不上返回空。"""
        import secrets as _secrets

        from mcp.shared.auth import AuthorizationCodeResult
        if not login_state or not self._loop:
            return ""
        for s in list(self.servers.values()):
            fut = s.login_wait
            if not (s.login_state and fut is not None and _secrets.compare_digest(s.login_state, login_state)):
                continue
            if error:
                err = LoginError(f"没有登录成功：{error}")
                self._loop.call_soon_threadsafe(lambda f=fut, e=err: f.done() or f.set_exception(e))
            elif code:
                res = AuthorizationCodeResult(code=code, state=login_state, iss=iss or None)
                def resume(f=fut, r=res, state=s):
                    if not f.done():
                        # 状态和 Future 在同一事件循环更新；不能在唤醒后再从回调线程覆盖连接结果。
                        state.status = "connecting"
                        f.set_result(r)
                self._loop.call_soon_threadsafe(resume)
            else:
                return ""
            return s.name
        return ""

    def oauth_forget(self, name: str) -> bool:
        """退出登录：删掉存着的凭证（拿掉这个服务时也删）。"""
        try:
            self.oauth_file(name).unlink()
            return True
        except OSError:
            return False

    @staticmethod
    def _http_transport(spec: dict, proxy: str | None = None, seen: dict | None = None, auth=None):
        headers = {str(k): str(v) for k, v in (spec.get("headers") or {}).items()}
        if str(spec.get("type", "")).lower() == "sse":
            from mcp.client.sse import sse_client
            return sse_client(spec["url"], headers=headers or None)
        import httpx2
        from mcp.client.streamable_http import streamable_http_client
        async def remember(r):
            if seen is not None and r.status_code >= 400:
                seen["status"] = r.status_code
        client = httpx2.AsyncClient(headers=headers, timeout=httpx2.Timeout(30, read=LONGEST_CALL), follow_redirects=False,
                                    event_hooks={"response": [remember]}, **({"proxy": proxy} if proxy else {}),
                                    **({"auth": auth} if auth is not None else {}))
        return streamable_http_client(spec["url"], http_client=client)


class LoginError(Exception):
    """网页登录没成功（超时、他取消了）。"""


def _client_info():
    from mcp_types import Implementation
    return Implementation(name="yuandai", version="0.1")


def _describe(e: BaseException, url: str | None = None, name: str = "", status: int | None = None) -> str:
    """把异常（可能是层层包裹的 ExceptionGroup）变成一句话。"""
    while getattr(e, "exceptions", None):      # ExceptionGroup（Python 3.10 没有这个内置类型）
        e = e.exceptions[0]
    kind = type(e).__name__
    if isinstance(e, LoginError):
        return f"{e}。过一会儿会再给一个登录链接"
    if kind == "OAuthRegistrationError":
        return f"{_host(url)} 不让远黛自动注册登录（没有开放动态注册）：这个平台的网页登录暂时接不了，换它的 Token 方式。{e}"[:500]
    if kind in ("OAuthFlowError", "OAuthTokenError"):
        return f"网页登录没走通：{e}"[:500]
    remote = bool(url) and not re.match(r"^https?://(localhost|127\.|\[::1\]|0\.0\.0\.0)", str(url), re.I)
    if url and (status == 401 or re.search(r"\b401\b|Unauthorized", str(e))):
        return f"{_host(url)} 不认这个 Token（401）：可能复制错了或者过期了。在“给她加本事”里重新粘贴一个"
    if url and (status == 403 or re.search(r"\b403\b|Forbidden", str(e))):
        return f"{_host(url)} 拒绝了（403）：Token 的权限不够，重新生成时多勾几项权限"
    if remote and (type(e).__name__ in ("ConnectError", "ConnectTimeout", "ReadTimeout", "ProxyError")
                   or "All connection attempts failed" in str(e)):
        return f"连不上 {_host(url)}：网络不通（国外的网站在国内常常要开代理）。网络好了远黛会自己重连"
    if url and (type(e).__name__ in ("ConnectError", "ConnectTimeout") or "All connection attempts failed" in str(e)):
        hint = ("先打开 UE 工程，并确认 编辑 → 插件 里勾上了 Unreal MCP" if re.search(r":8000\b|unreal", f"{url} {name}", re.I)
                else "确认那个程序已经打开")
        return f"连不上 {url}：那边没有在运行。{hint}。打开后不用管，远黛会自己连上"
    if isinstance(e, FileNotFoundError):
        return f"找不到要启动的程序：{e.filename or e}。如果是 npx，需要先装 Node.js；如果是 uvx，需要先装 uv。"
    text = str(e) or type(e).__name__
    return f"{type(e).__name__}: {text}"[:500]


def _host(url) -> str:
    m = re.match(r"^\w+://([^/:?#]+)", str(url or ""))
    return m.group(1) if m else str(url)


def _log_tail(path: Path, start: int, lines: int = 3) -> str:
    """这次启动以来服务写到 stderr 的最后几行（跳过空行），给错误信息用。"""
    try:
        with open(path, "rb") as f:
            f.seek(start)
            text = f.read()[-8000:].decode("utf-8", "replace")
    except OSError:
        return ""
    rows = [r.strip() for r in text.splitlines() if r.strip()]
    return " / ".join(rows[-lines:])[:400]


def _dotenv(path: Path) -> dict[str, str]:
    from .config import read_env_file
    return read_env_file(path)

"""她的账号密码本（2026-12-03）：他在聊天里告诉她的网站账号和密码，存在他自己的云端数据库（pi.logins），
以后登录时她自己取，不用再问他。

为什么放云端：他说“我不喜欢本地的方式，就放在数据库里吧，反正是我自己的无所谓”。所以本机不落盘，
只在内存里留一份刚读到的（REFRESH 秒内不重复读）。云端没连上就如实说存不了 / 取不到，不偷偷存在本机。
长期记忆照旧不记密码（memory_tools.looks_secret）：密码只进这里。
"""
from __future__ import annotations

import time
import uuid
from typing import Callable

from .tools import Tool

REFRESH = 60.0


class LoginBook:
    def __init__(self, client_getter: Callable[[], object | None], clock: Callable[[], float] = time.time):
        self.client_getter = client_getter
        self.clock = clock
        self._cache: list[dict] | None = None
        self._read_at = 0.0

    def _client(self):
        c = self.client_getter()
        if c is None or not getattr(c, "signed_in", False):
            raise RuntimeError("云端数据库没登录（设置 → 云端记忆），账号密码本用不了")
        return c

    def save(self, site: str, username: str = "", password: str = "", note: str = "", removed: bool = False) -> dict:
        site = " ".join(str(site or "").split())
        if not site:
            raise ValueError("site 不能为空（写网站或后台地址，比如 node.alaxee.cc/admin）")
        r = self._client().rpc("pi_login_save", op_id="login-" + uuid.uuid4().hex[:20], site=site,
                               username=str(username or "").strip(), secret=str(password or ""),
                               note=str(note or "")[:1000], removed=bool(removed))
        self._cache = None
        return r if isinstance(r, dict) else {}

    def all(self) -> list[dict]:
        now = self.clock()
        if self._cache is None or now - self._read_at > REFRESH:
            r = self._client().rpc("pi_login_list")
            self._cache = list((r or {}).get("logins") or [])
            self._read_at = now
        return list(self._cache)

    def find(self, query: str) -> list[dict]:
        q = _host(query)
        items = self.all()
        if not q:
            return items
        return [x for x in items if q in _host(x.get("site", "")) or _host(x.get("site", "")) in q
                or q in str(x.get("note", "")).lower() or q in str(x.get("username", "")).lower()]


def _host(s: str) -> str:
    s = str(s or "").strip().lower()
    for p in ("https://", "http://"):
        if s.startswith(p):
            s = s[len(p):]
    if s.startswith("www."):
        s = s[4:]
    return s.rstrip("/")


def _line(x: dict) -> str:
    who = f"账号 {x['username']}，" if x.get("username") else ""
    note = f"（{x['note']}）" if x.get("note") else ""
    return f"- {x.get('site')}：{who}密码 {x.get('secret') or '（没存密码）'}{note}"


def tools(book: LoginBook) -> list[Tool]:
    def save(site: str = "", username: str = "", password: str = "", note: str = "", removed: bool = False) -> str:
        try:
            r = book.save(site, username, password, note, removed)
        except (RuntimeError, ValueError) as e:
            return f"错误：{e}"
        except Exception as e:  # noqa: BLE001 — 云端出错如实说，不在本机偷偷存
            return f"错误：没存上（{type(e).__name__}: {str(e)[:200]}）"
        if r.get("status") == "rejected":
            return f"错误：云端没收（{r.get('error')}）"
        return "已经不用这个账号了，记下了。" if removed else f"存好了：{site}。以后登录它时用 find_login 取。"

    def find(site: str = "") -> str:
        try:
            hits = book.find(site)
        except RuntimeError as e:
            return f"错误：{e}"
        except Exception as e:  # noqa: BLE001
            return f"错误：没读到（{type(e).__name__}: {str(e)[:200]}）"
        if not hits:
            return f"密码本里没有{('「' + site + '」') if site else '任何账号'}。要密码就问他，他告诉你以后用 save_login 存起来。"
        return "\n".join(_line(x) for x in hits[:20])

    return [
        Tool(
            name="save_login",
            description=("把他告诉你的网站账号和密码存进他的云端数据库（他说放那里没关系），以后登录时自己取，不用再问他。"
                         "他在聊天里说了某个网站/后台的账号或密码，就马上存；密码改了再存一次（新的为准）；"
                         "他说某个账号不用了，removed=true。长期记忆（remember）不记密码，密码只存这里。"),
            parameters={"type": "object", "properties": {
                "site": {"type": "string", "description": "网站或后台地址，比如 node.alaxee.cc/admin、apify.com"},
                "username": {"type": "string", "description": "账号/邮箱/手机号；只有密码没有账号就留空"},
                "password": {"type": "string", "description": "他说的密码，一字不差（标点也算）"},
                "note": {"type": "string", "description": "这是什么账号，一句话（比如“代理后台管理员”）"},
                "removed": {"type": "boolean", "description": "他说这个账号不用了"}},
                "required": ["site"]},
            fn=save, bookkeeping=True),
        Tool(
            name="find_login",
            description=("从他的云端密码本里找某个网站的账号和密码。要登录、页面要密码时先查这个，查不到再问他。"
                         "site 写网站或关键词（apify、node.alaxee.cc）；空着列出全部。"),
            parameters={"type": "object", "properties": {
                "site": {"type": "string", "description": "网站、后台地址或关键词"}}},
            fn=find, read_only=True, bookkeeping=True),
    ]

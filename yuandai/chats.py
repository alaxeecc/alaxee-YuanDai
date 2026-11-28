"""以前的对话：每段对话存一个文件，左边栏能翻出来接着聊。

data/chats/<id>.json   {"id", "title", "created", "updated", "messages": [...]}
data/chats/current     现在开着的是哪一段（重启后接着这段）

只存你和她说的话（user / assistant 的文字），不存工具过程；长期记忆在 memory 里，跟对话无关。
"""
from __future__ import annotations

import json
import re
import secrets
import time
from pathlib import Path

KEEP = 200          # 每段对话最多存多少条（模型只看最后十几条，多存是为了你翻看）
TITLE_LEN = 28
_ID = re.compile(r"^c[0-9a-z]{6,40}$")


def clean(messages) -> list[dict]:
    """只留能显示、能接着聊的消息（防止文件被改坏）。"""
    if not isinstance(messages, list):
        return []
    out = []
    for m in messages:
        if isinstance(m, dict) and m.get("role") in ("user", "assistant") and isinstance(m.get("content"), str):
            out.append(m)
    return out[-KEEP:]


def title_of(messages: list[dict]) -> str:
    for m in messages:
        if m.get("role") == "user" and m.get("content", "").strip():
            t = re.sub(r"\s+", " ", m["content"]).strip()
            return t if len(t) <= TITLE_LEN else t[:TITLE_LEN - 1] + "…"
    return "她主动说的话" if messages else "新对话"


class ChatStore:
    def __init__(self, root: Path):
        self.root = root

    @staticmethod
    def new_id() -> str:
        return "c" + time.strftime("%Y%m%d%H%M%S") + secrets.token_hex(3)

    @staticmethod
    def valid(chat_id: str) -> bool:
        return bool(_ID.match(chat_id or ""))

    def _file(self, chat_id: str) -> Path:
        if not self.valid(chat_id):
            raise ValueError("对话编号不对")
        return self.root / f"{chat_id}.json"

    def current(self) -> str:
        try:
            cid = (self.root / "current").read_text(encoding="utf-8").strip()
            if self.valid(cid):
                return cid
        except OSError:
            pass
        return ""

    def set_current(self, chat_id: str) -> None:
        try:
            self.root.mkdir(parents=True, exist_ok=True)
            (self.root / "current").write_text(chat_id, encoding="utf-8")
        except OSError:
            pass

    def read(self, chat_id: str) -> dict | None:
        try:
            data = json.loads(self._file(chat_id).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None
        if not isinstance(data, dict):
            return None
        data["messages"] = clean(data.get("messages"))
        return data

    def save(self, chat_id: str, messages: list[dict], earlier: dict | None = None) -> None:
        """存这段对话；还没说过话的不存（不在列表里留一堆空对话）。
        earlier：这次聊天更早那段话的笔记（conversation.py），跟着对话一起存；None 表示保留原来的。"""
        messages = clean(messages)
        if not messages or not self.valid(chat_id):
            return
        old = self.read(chat_id) or {}
        now = time.time()
        data = {"id": chat_id, "title": title_of(messages),
                "created": old.get("created") or now, "updated": now, "messages": messages}
        note = earlier if earlier is not None else old.get("earlier")
        if isinstance(note, dict) and note.get("notes"):
            data["earlier"] = note
        try:
            self.root.mkdir(parents=True, exist_ok=True)
            path = self._file(chat_id)
            tmp = path.with_suffix(".tmp")
            tmp.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8", errors="replace")
            tmp.replace(path)
        except OSError:
            pass

    def delete(self, chat_id: str) -> bool:
        try:
            self._file(chat_id).unlink()
            return True
        except (OSError, ValueError):
            return False

    def list(self, limit: int = 60) -> list[dict]:
        if not self.root.exists():
            return []
        out = []
        for p in self.root.glob("c*.json"):
            try:
                data = json.loads(p.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                continue
            if not isinstance(data, dict) or not self.valid(str(data.get("id", ""))):
                continue
            msgs = clean(data.get("messages"))
            if not msgs:
                continue
            out.append({"id": data["id"], "title": str(data.get("title") or title_of(msgs))[:60],
                        "updated": float(data.get("updated") or 0), "count": len(msgs)})
        out.sort(key=lambda c: c["updated"], reverse=True)
        return out[:limit] if limit else out

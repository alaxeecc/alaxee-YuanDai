"""本机大脑的聊天存档（12-06 他问：为什么她老在读、读一次要五分钟）。

查下来：每句话第一次问模型都要把整段（3.6 万个词）从头读一遍，在他的电脑上约 5 分钟；同一句里后面几步只读新的，
几秒到几十秒。原因是引擎只开一路、只记得住一段：她答完以后，检查回答、整理记忆、过日子这些事发去的内容和聊天不一样，
把聊天记着的那段挤掉了，他下一句来时只好从头读。

办法：聊天那段要被挤掉之前，让引擎把它存到硬盘上（llama.cpp 的 /slots/0?action=save，要开 --slot-save-path）；
下一句聊天来时，如果存的那段比引擎里现在的能多接上一大截，先读回来（action=restore，几秒）再问。
存档带着模型和上下文长度：远黛重开、引擎重开后同一个模型照样能读回来；换了模型 / 上下文就删掉。

只在一路时用（两路时聊天和后台各占一路，不会互相挤）。存不了（引擎太老、硬盘满……）就不存，照旧从头读，不出错。
"""
from __future__ import annotations

import json
import threading
import time
from pathlib import Path
from typing import Any, Callable

SAVE_MIN = 20000        # 聊天这段至少这么多字才存（短的重读也快，不值得写硬盘）
KEEP_FRAC = 0.5         # 新来的和引擎里那段开头相同不到一半：那段要被挤掉了
GAIN_MIN = 8000         # 读回存档能比引擎里现在的多接上这么多字才读（读回要几秒）
FILE, META = "yd-chat.bin", "yd-chat.json"


def prompt_keys(payload: dict) -> list[str]:
    """发给引擎的内容按顺序拆成几块（工具说明在模板里排在最前面，也算进开头）。"""
    out = []
    tools = payload.get("tools")
    if tools:
        out.append("tools:" + json.dumps(tools, ensure_ascii=False, sort_keys=True))
    for m in payload.get("messages") or []:
        try:
            out.append(json.dumps(m, ensure_ascii=False, sort_keys=True))
        except (TypeError, ValueError):
            out.append(repr(m))
    return out


def common(a: list[str] | None, b: list[str]) -> int:
    """两段开头有多少字一样。"""
    if not a:
        return 0
    same = 0
    for x, y in zip(a, b):
        if x == y:
            same += len(x)
            continue
        n = min(len(x), len(y))
        i = 0
        while i < n and x[i] == y[i]:
            i += 1
        return same + i
    return same


def size(keys: list[str] | None) -> int:
    return sum(len(k) for k in keys or [])


class SlotKeeper:
    """一个引擎（一次启动）一个。before() 在每次发给本机大脑之前调用。"""

    def __init__(self, base: str, folder: Path, http: Callable[[float], Any], tag: dict):
        self.base = base.rstrip("/")
        self.folder = Path(folder)
        self.http = http                # http(超时秒数) → httpx.Client 的上下文管理器
        self.tag = dict(tag)
        self.held: list[str] | None = None      # 引擎里现在记着的那段（None = 不知道）
        self.held_chat = False
        self.snap: list[str] | None = None      # 硬盘上存着的聊天那段
        self.off = ""                   # 存不了的原因（这次启动不再试）
        self.saves = self.restores = 0
        self.last: dict = {}
        self._lock = threading.Lock()
        self._load()

    # ---------- 存档的说明（和哪个模型、多长的上下文配套）
    def _load(self) -> None:
        try:
            meta = json.loads((self.folder / META).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            meta = None
        if isinstance(meta, dict) and meta.get("tag") == self.tag and (self.folder / FILE).exists() \
                and isinstance(meta.get("keys"), list):
            self.snap = [str(k) for k in meta["keys"]]
        else:
            self._drop()

    def _drop(self) -> None:
        self.snap = None
        for name in (FILE, META):
            try:
                (self.folder / name).unlink()
            except OSError:
                pass

    def forget(self) -> None:
        """引擎做了这里看不到的事（测速、自检直接发的）：不知道它现在记着什么了。"""
        with self._lock:
            self.held, self.held_chat = None, False

    # ---------- 每次发之前
    def before(self, payload: dict, chat: bool) -> str:
        """返回这次做了什么：""、"saved"、"restored"（可能先存后读："saved+restored"）。"""
        if self.off:
            return ""
        new = prompt_keys(payload)
        done = []
        with self._lock:
            held_same = common(self.held, new)
            if (self.held and self.held_chat and size(self.held) >= SAVE_MIN
                    and held_same < size(self.held) * KEEP_FRAC and self.held != self.snap):
                if self._save():
                    done.append("saved")
            if not self.off and self.snap is not None and common(self.snap, new) - held_same >= GAIN_MIN:
                if self._restore():
                    done.append("restored")
            self.held, self.held_chat = new, bool(chat)
        return "+".join(done)

    def _call(self, action: str) -> dict:
        t0 = time.monotonic()
        with self.http(180) as http:
            r = http.post(f"{self.base}/slots/0?action={action}", json={"filename": FILE})
        if r.status_code != 200:
            raise RuntimeError(f"{r.status_code} {r.text[:200]}")
        out = r.json() if r.content else {}
        return {"secs": round(time.monotonic() - t0, 1), "at": round(time.time(), 1),
                "bytes": int(out.get("n_written") or out.get("n_read") or 0)}

    def _save(self) -> bool:
        try:
            self.folder.mkdir(parents=True, exist_ok=True)
            self.last = {"what": "save", **self._call("save")}
        except Exception as e:  # noqa: BLE001 — 存不了：这次启动不再试，照旧从头读
            self.off = f"存不了：{e}"[:200]
            self.last = {"what": "save", "error": self.off, "at": round(time.time(), 1)}
            return False
        self.snap = list(self.held or [])
        self.saves += 1
        try:
            (self.folder / META).write_text(json.dumps({"tag": self.tag, "keys": self.snap}, ensure_ascii=False),
                                            encoding="utf-8")
        except OSError:
            pass
        return True

    def _restore(self) -> bool:
        try:
            self.last = {"what": "restore", **self._call("restore")}
        except Exception as e:  # noqa: BLE001 — 读不回来（文件坏了、引擎不认）：删掉，这句照旧从头读
            self.last = {"what": "restore", "error": f"{e}"[:200], "at": round(time.time(), 1)}
            self._drop()
            return False
        self.held, self.restores = list(self.snap or []), self.restores + 1
        return True

    def status(self) -> dict:
        return {"on": not self.off, "off": self.off, "saves": self.saves, "restores": self.restores,
                "has_snap": self.snap is not None, "last": dict(self.last)}


__all__ = ["SlotKeeper", "prompt_keys", "common", "SAVE_MIN", "GAIN_MIN", "KEEP_FRAC", "FILE", "META"]

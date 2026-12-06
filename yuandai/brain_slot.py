"""本机大脑的聊天存档（12-06 他问：为什么她老在读、读一次要五分钟）。

查下来：每句话第一次问模型都要把整段（3.6 万个词）从头读一遍，在他的电脑上约 5 分钟；同一句里后面几步只读新的，
几秒到几十秒。原因是引擎只开一路、只记得住一段：她答完以后，检查回答、整理记忆、过日子这些事发去的内容和聊天不一样，
把聊天记着的那段挤掉了，他下一句来时只好从头读。

办法：聊天那段要被挤掉之前，让引擎把它存到硬盘上（llama.cpp 的 /slots/0?action=save，要开 --slot-save-path）；
下一句聊天来时，如果存的那段比引擎里现在的能多接上一大截，先读回来（action=restore，几秒）再问。
存档带着模型和上下文长度：远黛重开、引擎重开后同一个模型照样能读回来。

12-06 又查：存了档每句第一次还是常常要从头读 3.6 万个词（约 5 分钟）——都是引擎刚重开后的第一句：
远黛更新 / 重开、他走开时试设置、上下文不够开大、给朗读让显存……引擎一重开，读过的全没了，
存档只在“被后台的事挤掉”时才写，重开前没写；换个设置开一下，旧存档又因为对不上被删掉。
现在：引擎要关之前，聊天那段还没存就先存；存档按模型 + 缓存设置分开放，最多留 KEEP_SNAPS 份，
试完设置回到原来那个、换回原来的模型、上下文开大了，都还能读回来。模型看到的内容一个字没变，只是不用从头读。

只在一路时用（两路时聊天和后台各占一路，不会互相挤）。存不了（引擎太老、硬盘满……）就不存，照旧从头读，不出错。
"""
from __future__ import annotations

import hashlib
import json
import threading
import time
from pathlib import Path
from typing import Any, Callable

SAVE_MIN = 20000        # 聊天这段至少这么多字才存（短的重读也快，不值得写硬盘）
KEEP_FRAC = 0.5         # 新来的和引擎里那段开头相同不到一半：那段要被挤掉了
GAIN_MIN = 8000         # 读回存档能比引擎里现在的多接上这么多字才读（读回要几秒）
KEEP_SNAPS = 2          # 硬盘上最多留几份（每份几百 MB 到两三 GB）：现在用的 + 刚才用的（试设置、换模型再换回来）
STOP_TIMEOUT = 60       # 关引擎前存档最多等多久（正常几秒）
FILE, META = "yd-chat.bin", "yd-chat.json"      # 旧版本只存一份的文件名：读到就删


def snap_name(tag: dict) -> str:
    """一份存档的文件名（不带后缀）：同一个模型、同样的缓存设置共用一份；上下文长度不算在里面（开大了也读得回来）。"""
    key = json.dumps({k: v for k, v in (tag or {}).items() if k != "ctx"}, ensure_ascii=False, sort_keys=True)
    return "yd-chat-" + hashlib.sha1(key.encode("utf-8")).hexdigest()[:12]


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

    # ---------- 存档的说明（和哪个模型、什么缓存设置、多长的上下文配套）
    @property
    def file(self) -> str:
        return snap_name(self.tag) + ".bin"

    @property
    def meta(self) -> str:
        return snap_name(self.tag) + ".json"

    def _load(self) -> None:
        for name in (FILE, META):              # 旧版本的单份存档：不知道配哪个设置，删掉
            try:
                (self.folder / name).unlink()
            except OSError:
                pass
        try:
            meta = json.loads((self.folder / self.meta).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return
        if not isinstance(meta, dict) or not isinstance(meta.get("keys"), list) or not (self.folder / self.file).exists():
            return
        try:
            ctx, now = int(meta.get("ctx") or 0), int(self.tag.get("ctx") or 0)
        except (TypeError, ValueError):
            return
        if now and not 0 < ctx <= now:          # 上下文比存的时候小：读回会放不下（引擎报错），不读
            return
        self.snap = [str(k) for k in meta["keys"]]

    def _drop(self) -> None:
        self.snap = None
        for name in (self.file, self.meta):
            try:
                (self.folder / name).unlink()
            except OSError:
                pass

    def _prune(self) -> None:
        """只留最近用过的 KEEP_SNAPS 份。"""
        try:
            metas = sorted(self.folder.glob("yd-chat-*.json"), key=lambda p: p.stat().st_mtime, reverse=True)
        except OSError:
            return
        for p in metas[KEEP_SNAPS:]:
            for q in (p, p.with_suffix(".bin")):
                try:
                    q.unlink()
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

    def before_stop(self) -> bool:
        """引擎要关了（重开、换设置、远黛退出）：引擎里记着的是聊天那段、还没存过，就先存下来，开回来第一句读回来。"""
        with self._lock:
            if self.off or not self.held or not self.held_chat or size(self.held) < SAVE_MIN or self.held == self.snap:
                return False
            return self._save(STOP_TIMEOUT)

    def _call(self, action: str, timeout: float = 180) -> dict:
        t0 = time.monotonic()
        with self.http(timeout) as http:
            r = http.post(f"{self.base}/slots/0?action={action}", json={"filename": self.file})
        if r.status_code != 200:
            raise RuntimeError(f"{r.status_code} {r.text[:200]}")
        out = r.json() if r.content else {}
        return {"secs": round(time.monotonic() - t0, 1), "at": round(time.time(), 1),
                "bytes": int(out.get("n_written") or out.get("n_read") or 0)}

    def _save(self, timeout: float = 180) -> bool:
        try:
            self.folder.mkdir(parents=True, exist_ok=True)
            self.last = {"what": "save", **self._call("save", timeout)}
        except Exception as e:  # noqa: BLE001 — 存不了：这次启动不再试，照旧从头读
            self.off = f"存不了：{e}"[:200]
            self.last = {"what": "save", "error": self.off, "at": round(time.time(), 1)}
            return False
        self.snap = list(self.held or [])
        self.saves += 1
        try:
            (self.folder / self.meta).write_text(json.dumps({"tag": self.tag, "ctx": int(self.tag.get("ctx") or 0),
                                                             "keys": self.snap}, ensure_ascii=False), encoding="utf-8")
        except OSError:
            pass
        self._prune()
        return True

    def _restore(self) -> bool:
        try:
            self.last = {"what": "restore", **self._call("restore")}
        except Exception as e:  # noqa: BLE001 — 读不回来（文件坏了、引擎不认）：删掉，这句照旧从头读
            self.last = {"what": "restore", "error": f"{e}"[:200], "at": round(time.time(), 1)}
            self._drop()
            return False
        self.held, self.restores = list(self.snap or []), self.restores + 1
        try:
            (self.folder / self.meta).touch()  # 刚用过：清旧存档时留着它
        except OSError:
            pass
        return True

    def status(self) -> dict:
        return {"on": not self.off, "off": self.off, "saves": self.saves, "restores": self.restores,
                "has_snap": self.snap is not None, "last": dict(self.last)}


__all__ = ["SlotKeeper", "prompt_keys", "common", "snap_name", "SAVE_MIN", "GAIN_MIN", "KEEP_FRAC", "KEEP_SNAPS",
           "FILE", "META"]

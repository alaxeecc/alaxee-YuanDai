"""什么时候该想起它：给每条记忆补一句“什么情况下用得上”（12-05 他定的，`docs/TOP_AGENT.md` 三、第 4 条）。

问题：他说的话和记忆的措辞对不上，就想不起来。他说“帮我填这张表”，记忆里写的是“他的身份证号和手机号”——
一个字都不重合，按关键词找不到；以前是一处处单独打补丁（is_profile 认邮箱、手机号）。

做法（`docs/TOP_AGENT_PLAN.md` 4.2 第 3 条“写入时增强”）：
- 后台那个免费模型在空闲时给记忆补一句（“填表、注册、实名认证的时候用得上”），一次一批，补完为止；新记下的下次空闲补上。
- 存在本机旁边的索引里（data/memory/cues.json，按记忆编号），**不改记忆原文、不改云端表**。和向量一样是缓存：
  删了、换电脑了会自己再补一遍（他 12-05：每台电脑自己补一遍，不设预算）。
- 找记忆的时候（放进提示挑哪几条、search_memory、动手前对规矩）关键词同时在原文和这一句里找。
  补的这句只帮“想得起来”，放进提示、给她看的还是原文——这一句是模型写的，不能当成他说过的话。
- 记忆原文改了（同一个编号内容变了）就重补；模型没按格式回答的那批下次再补。
"""
from __future__ import annotations

import hashlib
import json
import os
import tempfile
import threading
import time
from pathlib import Path
from typing import Any, Callable

FILL_BATCH = 30            # 一次让模型补几条
FILL_MAX = 150             # 一次空闲最多补几条（记忆很多时分几次补完）
CUE_MAX = 80               # 一句最多多少字：只要“什么时候用得上”，不要复述记忆
SKIP_KINDS = ("episode",)  # 聊过的事按日期和话题找（select_episodes），不用补

PROMPT = """你在帮远黛整理她的记忆。远黛是用户很熟的人，陪他聊天、帮他做事。下面每条记忆前面方括号里是编号。
请给每条写一句“什么时候该想起它”：他说什么话、在做什么事、遇到什么情况时，这条记忆用得上。
- 写场景和他可能会说的词，不要复述记忆本身。比如“他的身份证号和手机号” → “填表、注册账号、实名认证、要留联系方式的时候”；
  “对花生过敏” → “推荐吃的、点外卖、做菜、买零食、去餐厅的时候”；“希望回答先说结论” → “回答任何问题、写报告、解释事情的时候”。
- 每句不超过 40 个字，用逗号或顿号分开几个场景。
- 实在想不出什么时候用得上的，写空字符串。

只输出一个 JSON 对象，不要输出其他文字：{{"编号": "什么时候用得上", ...}}

{items}"""


def _digest(text: str) -> str:
    return hashlib.sha1(str(text or "").encode("utf-8")).hexdigest()[:12]


class CueIndex:
    def __init__(self, path: Path):
        self.path = Path(path)
        self._lock = threading.Lock()
        self._data: dict | None = None
        self._stamp: tuple[float, int] | None = None

    # ---------- 存取 ----------
    def _file_stamp(self) -> tuple[float, int] | None:
        try:
            st = self.path.stat()
            return (st.st_mtime, st.st_size)
        except OSError:
            return None

    def _load(self) -> dict:
        if self._data is not None and self._file_stamp() != self._stamp:
            self._data = None
        if self._data is None:
            self._stamp = self._file_stamp()
            try:
                self._data = json.loads(self.path.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                self._data = {}
            if not isinstance(self._data.get("items"), dict):
                self._data["items"] = {}
        return self._data

    def _save(self) -> None:
        data = self._load()
        self.path.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=self.path.parent, prefix=".cues-", suffix=".json")
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False)
        os.replace(tmp, self.path)
        self._stamp = self._file_stamp()

    # ---------- 找记忆时用 ----------
    def cue(self, memory_id: str, content: str | None = None) -> str:
        """这条记忆“什么时候用得上”；没补过、或者原文已经改了（给了 content 时核对）返回空。"""
        with self._lock:
            it = self._load()["items"].get(memory_id) or {}
        if content is not None and it.get("h") != _digest(content):
            return ""
        return str(it.get("cue") or "")

    # ---------- 后台的模型补 ----------
    def pending(self, memories: list) -> list:
        with self._lock:
            items = self._load()["items"]
            return [m for m in memories if getattr(m, "kind", "") not in SKIP_KINDS
                    and (items.get(m.id) or {}).get("h") != _digest(m.content)]

    def fill(self, memories: list, llm_getter: Callable[[], Any], limit: int = FILL_MAX,
             should_stop: Callable[[], bool] | None = None) -> int:
        """还没补过（或原文改了）的记忆，让模型补一句。返回这次补了几条。模型出错、没按格式回答的那批留着下次。"""
        from .memory_keeper import _parse_json
        from .usage import as_purpose
        todo = self.pending(memories)[:limit]
        done = 0
        for i in range(0, len(todo), FILL_BATCH):
            if should_stop and should_stop():
                break
            batch = todo[i:i + FILL_BATCH]
            text = "\n".join(f"[{m.id}] {m.content}" for m in batch)
            llm = llm_getter()
            resp = as_purpose("整理记忆", lambda: llm.chat([{"role": "user", "content": PROMPT.format(items=text)}], None))
            try:
                data = _parse_json((resp or {}).get("content") or "")
            except ValueError:
                data = None
            if not isinstance(data, dict):
                continue
            got = {str(k).strip("[] "): v for k, v in data.items()}
            now = time.time()
            with self._lock:
                items = self._load()["items"]
                for m in batch:
                    if m.id not in got or not isinstance(got[m.id], str):
                        continue                     # 这一条模型漏了：下次再补
                    cue = " ".join(got[m.id].split())[:CUE_MAX]
                    items[m.id] = {"cue": cue, "h": _digest(m.content), "at": round(now)}
                    done += 1
                self._save()
        return done

    def fill_live(self, memory_service, llm_getter: Callable[[], Any], should_stop: Callable[[], bool]) -> int:
        """空闲时补（server.core_once）：先重读一遍有效记忆——前面整理时可能刚清掉几条垃圾，清掉的不补。"""
        live = [m for m in memory_service.list_all() if getattr(m, "status", "") == "active"]
        return self.fill(live, llm_getter, should_stop=should_stop)

    def stats(self) -> dict:
        with self._lock:
            items = self._load()["items"]
            return {"cued": sum(1 for x in items.values() if x.get("cue")), "judged": len(items)}


# 索引跟着记忆服务走（不是全程序一份）：练习、考试的 Agent 用的是自己临时的记忆，有自己的索引，不会把他真记忆的盖掉。
# 找记忆前（放进提示、search_memory、记忆服务的 search）先 annotate：把“什么时候用得上”挂在记忆对象上（_cue，
# 只在内存里，不是 Memory 的字段，不会写进记忆文件、不会传云端），memory._search_text 从这里取。

def attach(memory_service, index: CueIndex | None) -> None:
    """把索引挂到记忆服务上（云端记忆那套另外挂到它的本机镜像上：search 是镜像在做）。"""
    for target in (memory_service, getattr(memory_service, "cache", None)):
        if target is not None:
            try:
                target.cues = index
            except Exception:  # noqa: BLE001 — 挂不上（测试里的假记忆）就只按原文找
                pass


def annotate(memories: list, index: CueIndex | None) -> list:
    for m in memories:
        try:
            m._cue = index.cue(m.id, m.content) if index is not None and getattr(m, "id", "") else ""
        except Exception:  # noqa: BLE001 — 索引坏了也不能挡住找记忆
            pass
    return memories


__all__ = ["CueIndex", "attach", "annotate", "FILL_MAX"]

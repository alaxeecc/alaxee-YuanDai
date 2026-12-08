"""源变化监控（Diff Engine，12-08 CAPABILITY 缺口“监控连接源的变化并中途喂给任务”）。

任务里 `web_fetch` 读过的网页 = 这件事依赖的源。任务跑着的时候后台盯着：源的内容变了（hash 不同）
就拟一句“哪里变了”，在下一步之前喂进任务（agent._take_source_notes 消费，`run.event("source.changed")` 记账）——
交差时不会拿着“她读完之后才过期”的数据。零散版（网页摘要 / 站点笔记 / 云同步）只记“当时看到什么”，
不管“后来变没变”；这里把“变没变、哪里变了”补上，且只喂给依赖它的那个任务。

- `watch(task_id, url, text)`：读到时登记快照（内容 hash）；不是当前任务的不登记。
- 后台线程每隔 INTERVAL 秒重抓一遍（复用 web_fetch 同一套抓取和清洗，结果才可比）：
  变了 → 出 note（行级差异摘要，对照的是她当时读到的版本）；站点挡了 / 抓失败 → 这轮跳过（不当成变化）；
  报过的一版不重复报（noted hash），又出新变化才再说。
- 一个任务最多报 MAX_NOTES 次（不刷屏）；任务结束收摊（v1 只管任务范围，不做跨任务常驻监控）。
"""
from __future__ import annotations

import difflib
import hashlib
import threading
import time
from typing import Callable

INTERVAL = 30.0        # 秒：任务跑着的时候多久看一眼源
MAX_NOTES = 5          # 一个任务里最多报几次变化（不刷屏）
DIFF_LINES = 4         # 差异摘要最多几行
DIFF_CHARS = 120       # 每行最多多少字

NOTE = """【源变了】你做这件事时读过的 {url}，在你读完之后变了（程序重新抓的，{added} 行新增 / {removed} 行删除）：
{diff}
按新的内容下结论；这变化影响不了结论的话就接着做。"""
NOTE_NO_LINES = """【源变了】你做这件事时读过的 {url}，在你读完之后变了（程序重新抓的，细节对不出来）。
重新读一遍再下结论；影响不了结论的话就接着做。"""


def _hash(text: str) -> str:
    return hashlib.sha1(text.encode("utf-8", "ignore")).hexdigest()[:16]


def diff_lines(old: str, new: str) -> tuple[list[str], list[str]]:
    """新增 / 删除的行（各最多 DIFF_LINES 行、每行截到 DIFF_CHARS 字）。"""
    added: list[str] = []
    removed: list[str] = []
    for tag, i1, i2, j1, j2 in difflib.SequenceMatcher(None, old.splitlines(), new.splitlines()).get_opcodes():
        if tag in ("replace", "insert"):
            added.extend(new.splitlines()[j1:j2])
        if tag in ("replace", "delete"):
            removed.extend(old.splitlines()[i1:i2])
    clip = lambda xs: [x.strip()[:DIFF_CHARS] for x in xs if x.strip()][:DIFF_LINES]  # noqa: E731
    return clip(added), clip(removed)


class SourceWatcher:
    """盯住一个任务读过的源：后台定时重抓，变了拟一句话，交给 agent 在下一步之前喂进任务。"""

    def __init__(self, fetch: Callable[[str], str], interval: float = INTERVAL):
        self._fetch = fetch              # callable(url) -> 页面文字（复用 web_fetch 的抓取和清洗）
        self._interval = interval
        self._lock = threading.Lock()
        self._entries: dict[str, dict] = {}   # url -> {"hash": 她读到的, "noted": 报过的版本}
        self._task = ""
        self._notes = 0
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self.on_note: Callable[[str, str], None] | None = None   # (url, note) → agent 接上

    # ----- 任务范围
    def set_task(self, task_id: str) -> None:
        """任务开始（登记、起线程）；结束（收摊：清空快照，线程歇着等下一个任务）。"""
        with self._lock:
            self._task = str(task_id or "")
            self._entries.clear()
            self._notes = 0
        if self._task:
            with self._lock:
                alive = self._thread is not None and self._thread.is_alive()
            if not alive:
                self._stop.clear()
                t = threading.Thread(target=self._loop, daemon=True, name="source-watch")
                with self._lock:
                    self._thread = t
                t.start()

    def watch(self, task_id: str, url: str, text: str) -> None:
        """她读了一个源：记下当时的内容（hash）。不是当前任务的不登记。"""
        if not task_id or not url or not text:
            return
        with self._lock:
            if str(task_id) != self._task:
                return
            self._entries[str(url)] = {"hash": _hash(str(text)), "text": str(text), "noted": ""}

    # ----- 盯
    def _loop(self) -> None:
        while not self._stop.wait(self._interval):
            try:
                self.recheck()
            except Exception:  # noqa: BLE001 — 盯源的线程坏了不能影响任务
                pass

    def recheck(self) -> list[str]:
        """重抓一遍登记的源；变了的拟 note 交给 on_note。返回这次报出的 note（测试里直接调它）。"""
        with self._lock:
            task = self._task
            left = MAX_NOTES - self._notes
            entries = {u: dict(e) for u, e in self._entries.items()}
        if not task or not entries or left <= 0 or self.on_note is None:
            return []
        out: list[str] = []
        for url, ent in entries.items():
            if len(out) >= left:
                break
            try:
                new = self._fetch(url)
            except Exception:  # noqa: BLE001 — 抓失败不是变化
                continue
            if not new or str(new).startswith("错误"):
                continue        # 站点挡了 / 页面读不出来：这轮跳过，不当成变化
            h = _hash(str(new))
            if h == ent["hash"] or h == ent["noted"]:
                continue        # 没变；或者报过的那一版，不重复说
            added, removed = diff_lines(ent.get("text") or "", str(new))
            note = (NOTE.format(url=url, added=len(added), removed=len(removed),
                                diff="\n".join(f"- {x}" for x in (added + removed)) or "（行对不出来）")
                    if (added or removed) else NOTE_NO_LINES.format(url=url))
            with self._lock:
                if self._task != task:
                    return out  # 任务已经换了 / 结束了：这轮作废
                cur = self._entries.get(url)
                if cur is None or cur.get("hash") != ent["hash"]:
                    return out  # 任务里又读了一遍这个源：以新的为准，这轮作废
                self._notes += 1
                cur["noted"] = h
            self.on_note(url, note)
            out.append(note)
        return out

    def stop(self) -> None:
        """收摊（测试 / 关服时用）。"""
        self._stop.set()
        t = self._thread
        if t is not None and t.is_alive() and t is not threading.current_thread():
            t.join(timeout=2.0)

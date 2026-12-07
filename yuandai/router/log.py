"""路由记录“最近 50 次”（12-07 路由第 4 次）：每次问模型，试了谁、谁跳过了、为什么（白话）、谁答的、用了几秒。

存在本机 data/routing_log.json，属于缓存：不同步，丢了也没关系。后台的事（她自己过日子、整理记忆）问得很多，
只在换了模型或出错时才记，免得把聊天的挤掉。
"""
from __future__ import annotations

import json
import threading
import time
from pathlib import Path

KEEP = 50


class Trace:
    """一次问模型的经过（routing.RoutedLLM.chat 里边做边记）。"""

    def __init__(self, kind: str, group: str = "", mode: str = ""):
        self.t0 = time.time()
        self.row: dict = {"t": round(self.t0, 1), "kind": kind, "tried": []}
        if group:
            self.row["group"] = group
        if mode:
            self.row["mode"] = mode

    def why(self, text: str) -> None:
        if text:
            self.row["why"] = text

    def add(self, label: str, result: str, ok: bool = False) -> None:
        self.row["tried"].append({"m": label[:80], "r": result[:120], **({"ok": True} if ok else {})})

    def done(self, used: str = "", route: dict | None = None, error: str = "") -> dict:
        r = route or {}
        self.row["s"] = round(time.time() - self.t0, 1)
        if used:
            self.row["used"] = used[:80]
        if r.get("served") and r.get("served") != used:
            self.row["served"] = str(r["served"])[:80]
        if r.get("ttft_ms"):
            self.row["ttft"] = round(float(r["ttft_ms"]) / 1000, 1)
        if r.get("continued"):
            self.row["continued"] = True
        if error:
            self.row["error"] = error[:160]
        return self.row



def eventful(row: dict) -> bool:
    """换过模型、出了错、接着写过的：后台的事也记。"""
    return len(row.get("tried") or []) > 1 or bool(row.get("error")) or bool(row.get("continued"))


class RouteLog:
    def __init__(self, path: Path):
        self.path = Path(path)
        self._lock = threading.Lock()
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
            self.rows: list[dict] = [r for r in raw if isinstance(r, dict)][-KEEP:] if isinstance(raw, list) else []
        except (OSError, ValueError):
            self.rows = []

    def add(self, row: dict) -> None:
        """row：Trace.done() 的结果。"""
        if row.get("kind") == "background" and not eventful(row):
            return
        with self._lock:
            self.rows = (self.rows + [row])[-KEEP:]
            try:
                self.path.parent.mkdir(parents=True, exist_ok=True)
                tmp = self.path.with_suffix(".tmp")
                tmp.write_text(json.dumps(self.rows, ensure_ascii=False), encoding="utf-8")
                tmp.replace(self.path)
            except OSError:
                pass

    def recent(self) -> list[dict]:
        with self._lock:
            return list(reversed(self.rows))


_log: RouteLog | None = None


def set_log(log: RouteLog | None) -> None:
    global _log
    _log = log


def get_log() -> RouteLog | None:
    return _log

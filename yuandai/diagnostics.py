"""程序自己出的错：自动记下来，跟任务记录一起发到云端（2026-12-04）。

他说：“有很多 bug 不能光靠我反馈，工作量太大了，我还得一项一项去验证。”
以前程序出错只打在远黛的黑窗口里（traceback.print_exc），网页上最多显示一句“远黛这边出错了”，
开发者看不到，只能等他发现、截图、描述。现在这些都记进 数据目录/diagnostics/，按天一条“任务”：

- 网页请求出了没想到的错（500）；
- 后台线程（定时做项目、提醒、检查更新、同步……）出错；
- 网页本身的脚本出错（app.js 报错、请求发不出去）；
- 没被接住、让线程直接退出的错。

同一个错一天只记一条详细的（带出错经过和程序版本），后面再出现只加次数，不刷屏。
发到云端走现有的任务同步（pi_cloud.TaskShipper，来源 meta.source = "program"），不用改云端的表。
开发者每次动手前先查这些（docs/cloud_checks.sql），自己找毛病、自己修，不用他一条一条报。
"""
from __future__ import annotations

import hashlib
import re
import sys
import threading
import time
import traceback
from pathlib import Path

from .tasks import TaskRun, TaskStore, redact

SOURCE = "program"
EVENT = "program.error"
MAX_PER_DAY = 200           # 一天最多记多少种不同的错（再多就只数次数）
SAVE_EVERY = 30.0           # 次数多久写一次（同一个错在循环里一直出，不每次都写盘）
SNAP_EVENT = "machine"      # “现在的情况”（本机大脑放在哪、多快、谁占着显存内存……）：machine.<名字>
SNAP_EVERY = 1800.0         # 情况变了也至少隔这么久才再记一份
SNAP_REFRESH = 6 * 3600.0   # 没变的隔这么久再记一份（一天至少一份）
_DIGITS = re.compile(r"\d+")
_HEX = re.compile(r"0x[0-9a-fA-F]+")


def _version() -> str:
    try:
        from .updates import running
        return running()
    except Exception:  # noqa: BLE001
        return ""


def signature(where: str, message: str) -> str:
    """同一个错的标记：出错的地方 + 第一行（数字、地址换掉，免得每次都算成新的）。"""
    first = (str(message or "").strip().splitlines() or [""])[0]
    norm = _DIGITS.sub("#", _HEX.sub("0x#", first))[:300]
    return hashlib.sha1(f"{where}|{norm}".encode("utf-8", "replace")).hexdigest()[:16]


class Problems:
    """程序出错记录。root = 数据目录/diagnostics；store 是给云端同步用的任务库。"""

    def __init__(self, root: Path, clock=time.time):
        self.store = TaskStore(Path(root))
        self.clock = clock
        self._lock = threading.Lock()
        self._run: TaskRun | None = None
        self._day = ""
        self._saved_at = 0.0
        self._dirty = False
        self._snaps: dict[str, tuple[str, float, str]] = {}   # snapshot 名字 → (摘要, 记的时间, 哪天)

    def _today(self) -> str:
        return time.strftime("%Y%m%d", time.localtime(self.clock()))

    def _open(self) -> TaskRun:
        day = self._today()
        if self._run is not None and self._day == day:
            return self._run
        if self._run is not None and self._dirty:
            self._run.update()
        tid = f"problems-{day}"
        meta = self.store.meta(tid)
        if meta is None:
            now = self.clock()
            meta = {"task_id": tid, "goal": f"程序出错记录 {day}", "session_id": "", "status": "log",
                    "created": now, "updated": now, "counts": {}, "kinds": 0}
            run = TaskRun(self.store, tid, meta)
            run.update()
        else:
            meta.setdefault("counts", {})
            run = TaskRun(self.store, tid, meta, seq=self.store._last_seq(tid))
        self._run, self._day, self._dirty = run, day, False
        return run

    def report(self, where: str, message: str, detail: str = "", kind: str = "error") -> bool:
        """记一个错。返回 True 表示这是今天第一次出现（记了详细的）。记录本身出错不往外抛。"""
        try:
            # 先对完整文本脱敏，再截断；否则截断可能让密钥只剩一部分，事件记录时无法识别。
            return self._report(redact(str(where or "?"))[:200], redact(str(message or ""))[:1000],
                                redact(str(detail or ""))[-4000:], kind)
        except Exception:  # noqa: BLE001 — 记错的地方再出错，不能连累正在做的事
            return False

    def _report(self, where: str, message: str, detail: str, kind: str) -> bool:
        sig = signature(where, message)
        with self._lock:
            run = self._open()
            counts = run.meta["counts"]
            first = sig not in counts
            counts[sig] = int(counts.get(sig, 0)) + 1
            if first and len(counts) <= MAX_PER_DAY:
                run.event(EVENT, actor="program", where=where, kind=kind, message=message,
                          detail=detail, version=_version(), sig=sig)
                run.meta["kinds"] = len(counts)
                run.update(version=_version())
                self._saved_at, self._dirty = self.clock(), False
            elif self.clock() - self._saved_at >= SAVE_EVERY:
                run.update()
                self._saved_at, self._dirty = self.clock(), False
            else:
                self._dirty = True
            return first

    def snapshot(self, name: str, data: dict, key: str = "", every: float = SNAP_EVERY,
                 refresh: float = SNAP_REFRESH) -> bool:
        """记一份“现在的情况”（不是错）：事件 machine.<name>，和出错记录在同一天的任务里，开发者在云端看。
        key 是判断“有没有变”的摘要（空 = 用整份数据）：变了、且离上次至少 every 秒才记；没变的 refresh 秒后再记一次。
        返回这次记没记。记录本身出错不往外抛。"""
        try:
            import json
            digest = hashlib.sha1((key or json.dumps(data, sort_keys=True, ensure_ascii=False, default=str))
                                  .encode("utf-8", "replace")).hexdigest()[:16]
            with self._lock:
                last = self._snaps.get(name)
                now = self.clock()
                day = self._today()
                if last is not None and last[2] == day:
                    if last[0] == digest and now - last[1] < refresh:
                        return False
                    if last[0] != digest and now - last[1] < every:
                        return False
                run = self._open()
                run.event(f"{SNAP_EVENT}.{name}", actor="program", version=_version(), **data)
                run.update()
                self._snaps[name] = (digest, now, day)
                return True
        except Exception:  # noqa: BLE001
            return False

    def event(self, type_: str, **data) -> bool:
        """记一件事（不是错、也不是“现在的情况”）：她自己进化做了什么（evolve.studied / evolve.reviewed）、语音条录了没有……
        和出错记录在同一天的任务里，开发者在云端看得到。以前这些只在本机（data/evolve/changes.jsonl），
        他问“她还是不能自己进化吗”时云端一条都查不到（2026-12-03）。记录本身出错不往外抛。"""
        try:
            with self._lock:
                run = self._open()
                run.event(str(type_)[:80], actor="program", version=_version(), **data)
                run.update()
                return True
        except Exception:  # noqa: BLE001
            return False

    def flush(self) -> None:
        with self._lock:
            if self._run is not None and self._dirty:
                self._run.update()
                self._dirty = False

    def recent(self, limit: int = 20) -> list[dict]:
        """最近记下的错（新的在前），给设置页/测试看。"""
        out: list[dict] = []
        for meta in self.store.list(limit=3):
            for ev in reversed(self.store.events(meta["task_id"])):
                if ev.get("type") == EVENT:
                    d = ev.get("data") or {}
                    out.append({**d, "ts": ev.get("ts"), "count": (meta.get("counts") or {}).get(d.get("sig"), 1)})
                    if len(out) >= limit:
                        return out
        return out


PROBLEMS: Problems | None = None


def report(where: str, message: str, detail: str = "", kind: str = "error") -> bool:
    p = PROBLEMS
    return p.report(where, message, detail, kind) if p is not None else False


def snapshot(name: str, data: dict, key: str = "") -> bool:
    p = PROBLEMS
    return p.snapshot(name, data, key) if p is not None else False


def event(type_: str, **data) -> bool:
    p = PROBLEMS
    return p.event(type_, **data) if p is not None else False


def report_exc(where: str, exc: BaseException | None = None, echo: bool = True) -> None:
    """在 except 里调用：照旧打到窗口里，再记一条。"""
    if exc is None:
        exc = sys.exc_info()[1]
    if exc is None:
        return
    tb = "".join(traceback.format_exception(type(exc), exc, exc.__traceback__))
    if echo:
        print(tb, file=sys.stderr, end="")
    report(where, f"{type(exc).__name__}: {exc}", tb)


_installed = False


def install(problems: Problems) -> None:
    """开远黛时调用一次：记下出错记录在哪；没接住的错（线程直接退出的）也记。"""
    global PROBLEMS, _installed
    PROBLEMS = problems
    if _installed:
        return
    _installed = True
    old_thread_hook = threading.excepthook

    def thread_hook(args):
        if args.exc_value is not None and not isinstance(args.exc_value, SystemExit):
            name = getattr(args.thread, "name", "") or "thread"
            report_exc(f"线程 {_DIGITS.sub('#', name)}", args.exc_value, echo=False)
        old_thread_hook(args)

    threading.excepthook = thread_hook


__all__ = ["Problems", "PROBLEMS", "install", "report", "report_exc", "signature", "snapshot", "SOURCE", "EVENT", "SNAP_EVENT"]

"""任务记录：每个任务有编号、按顺序的事件记录和检查点。

- 每条用户请求（以及每次“继续”）属于一个任务，任务编号稳定不变。
- 事件只追加、带序号，写入 data/tasks/<任务编号>/events.jsonl，每条写完立即落盘。
  事件格式按《远黛 × PI 集成契约》§3.1 的最低要求设计（任务、会话、时间、类型、
  产生者、序号、Schema 版本），以后接入 PI 时由 Outbox 原样发送。
- 检查点 checkpoint.json 保存继续执行所需的完整消息列表，每步之后原子替换。
- meta.json 是任务概况（状态、计数、检查结果），列表页只读它。

这里是远黛自己的运行状态和本地记录；长期任务经历的权威保存方是 PI（尚未接入）。
"""
from __future__ import annotations

import datetime as dt
import contextlib
import errno
import json
import os
import re
import secrets
import threading
import time
from pathlib import Path
from typing import Any

SCHEMA = "yuandai.task_event/0.1"


_TASK_LOCKS: dict[str, threading.Lock] = {}
_TASK_LOCKS_GUARD = threading.Lock()


def _thread_lock(path: Path) -> threading.Lock:
    key = str(path)
    with _TASK_LOCKS_GUARD:
        return _TASK_LOCKS.setdefault(key, threading.Lock())


@contextlib.contextmanager
def _file_lock(path: Path):
    """同一任务的读改写锁，跨线程和跨进程都有效。"""
    path.parent.mkdir(parents=True, exist_ok=True)
    with _thread_lock(path):
        with path.open("a+b") as handle:
            handle.seek(0, os.SEEK_END)
            if handle.tell() == 0:
                handle.write(b"\0")
                handle.flush()
            handle.seek(0)
            if os.name == "nt":
                import msvcrt
                while True:
                    try:
                        msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
                        break
                    except OSError as exc:
                        if exc.errno not in (errno.EACCES, errno.EAGAIN, errno.EDEADLK):
                            raise
                        time.sleep(0.05)
                try:
                    yield
                finally:
                    handle.seek(0)
                    msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                import fcntl
                fcntl.flock(handle.fileno(), fcntl.LOCK_EX)
                try:
                    yield
                finally:
                    fcntl.flock(handle.fileno(), fcntl.LOCK_UN)

RUNNING = "running"
COMPLETED = "completed"
FAILED = "failed"          # 模型调用出错等
STOPPED = "stopped"        # 用户点了停止
PAUSED = "paused"          # 先停下：原地打转（同样的调用、同样的结果反复出现），或到了 config.yaml 里设的步数上限
INTERRUPTED = "interrupted"  # 远黛被关闭/崩溃时任务还在进行
TIMED_OUT = "timed_out"      # 整个任务超过时间上限，或模型太久没有回应
PARTIAL = "partial"          # 给出了回答，但检查员修正之后仍认为有没做好的地方
DISMISSED = "dismissed"      # 没做完，你说“不做了”（记录都留着，只是不再等你决定）

# 这些状态可以“继续”（PARTIAL 继续 = 只补检查员指出没做好的部分）
RESUMABLE = {FAILED, STOPPED, PAUSED, INTERRUPTED, TIMED_OUT, PARTIAL}
# 这些状态算“给出了回答”
ANSWERED = {COMPLETED, PARTIAL}

STATUS_TEXT = {
    RUNNING: "进行中", COMPLETED: "已完成", FAILED: "出错", STOPPED: "已停止",
    PAUSED: "暂停", INTERRUPTED: "被中断", TIMED_OUT: "超时", PARTIAL: "部分完成", DISMISSED: "不做了",
}

EVENT_STATUS = {
    "task.started": RUNNING,
    "task.resumed": RUNNING,
    "task.interrupted": INTERRUPTED,
    "task.completed": COMPLETED,
    "task.failed": FAILED,
    "task.stopped": STOPPED,
    "task.paused": PAUSED,
    "task.timed_out": TIMED_OUT,
    "task.partial": PARTIAL,
    "task.dismissed": DISMISSED,
}

_SECRET_KEY = re.compile(r"(api[_-]?key|token|secret|password|passwd|authorization|cookie)", re.I)
# 各家密钥的样子（12-07：他把 InstaBox 的 API Key（ibk_…）和 SSH 登录用的 ibssh_…（用户名本身就是凭证）贴给她，
# 原样进了任务记录和云端——以前只认 sk- 和 Bearer）
SECRET_TOKEN = (r"sk-[A-Za-z0-9_\-]{12,}|sk_(?:live|test)_[A-Za-z0-9]{12,}|rk_(?:live|test)_[A-Za-z0-9]{12,}"
                r"|ibk_[A-Za-z0-9]{16,}|ibssh_[A-Za-z0-9]{12,}|gh[pousr]_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,}"
                r"|glpat-[A-Za-z0-9_\-]{16,}|hf_[A-Za-z0-9]{20,}|AKIA[0-9A-Z]{12,}|AIza[0-9A-Za-z_\-]{20,}"
                r"|xox[abprs]-[A-Za-z0-9\-]{10,}|eyJ[A-Za-z0-9_\-]{20,}\.[A-Za-z0-9_\-]{10,}\.[A-Za-z0-9_\-]{10,}")
_SECRET_VALUE = re.compile(rf"\b({SECRET_TOKEN}|Bearer\s+[A-Za-z0-9._\-]{{12,}})")
# “token 是 xxxx”“API Key: xxxx”这种他直接说的：值要够长、字母数字混着（免得“token 是 4096”这种被打码）
_SAID_KEY = re.compile(r"(token|api[ _-]?key|access[ _-]?key|secret|密钥|令牌|秘钥)\s*(?:是|为|:|：|=)\s*[\"'“‘`]?"
                       r"((?=[A-Za-z0-9_\-.]*[A-Za-z])(?=[A-Za-z0-9_\-.]*\d)[A-Za-z0-9_\-.]{16,200})", re.I)


# 他在聊天里直接说的密码（12-03：“https://…/admin,密码是xxxx.” 原样进了任务记录和云端）。只认英文数字符号的值，
# 免得“密码是不是对的”这类话被打码
_SAID_SECRET = re.compile(r"(密码|口令|password|passwd|pwd)\s*(?:是|为|:|：|=|\s+is\s+)\s*[\"'“‘]?([!-~]{4,64})", re.I)
_SECRET_TRAIL = ".,;:!?)]}>\"'"


def find_secrets(text: str) -> list[str]:
    """一段话里他说出来的密码、密钥（值本身）：之后她拿去用（命令行、填表）时也打码。"""
    out = []
    for m in _SAID_SECRET.finditer(text or ""):
        v = m.group(2).rstrip(_SECRET_TRAIL)
        if len(v) >= 4:
            out.append(v)
    for m in _SAID_KEY.finditer(text or ""):
        out.append(m.group(2).rstrip(_SECRET_TRAIL))
    out += [m.group(0) for m in _SECRET_VALUE.finditer(text or "") if not m.group(0).lower().startswith("bearer")]
    return out


def _strings(value: Any):
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict):
        for v in value.values():
            yield from _strings(v)
    elif isinstance(value, list):
        for v in value:
            yield from _strings(v)


def redact(value: Any, secrets: Any = ()) -> Any:
    """事件里不保存密钥：名字像密钥的字段整个替换，正文里像密钥的片段打码，他说出来的密码打码。
    secrets：这个任务里他说过的密码——她拿去填表时（browser_type 的 text）也要打码。"""
    if isinstance(value, dict):
        return {k: ("***" if _SECRET_KEY.search(str(k)) else redact(v, secrets)) for k, v in value.items()}
    if isinstance(value, list):
        return [redact(v, secrets) for v in value]
    if isinstance(value, str):
        for s in secrets:
            if len(s) >= 6:
                value = value.replace(s, "***")
        value = _SAID_SECRET.sub(lambda m: m.group(0)[:m.start(2) - m.start(0)] + "***", value)
        value = _SAID_KEY.sub(lambda m: m.group(0)[:m.start(2) - m.start(0)] + "***", value)
        return _SECRET_VALUE.sub("***", value)
    return value


def _clip(text: Any, n: int) -> str:
    s = text if isinstance(text, str) else json.dumps(text, ensure_ascii=False)
    return s if len(s) <= n else s[:n] + f"…（共 {len(s)} 字符）"


def new_task_id() -> str:
    return time.strftime("t%Y%m%d-%H%M%S-") + secrets.token_hex(3)


def _write_atomic(path: Path, data: Any) -> None:
    tmp = path.with_name(path.name + ".tmp")
    with open(tmp, "w", encoding="utf-8", errors="replace") as f:
        json.dump(data, f, ensure_ascii=False)
        f.flush()
        os.fsync(f.fileno())
    # Windows 上目标文件正被读取时替换会短暂失败（PermissionError），稍等重试
    for attempt in range(5):
        try:
            tmp.replace(path)
            return
        except PermissionError:
            if attempt == 4:
                raise
            time.sleep(0.05 * (attempt + 1))


class TaskRun:
    """一个任务的记录器。Agent 在关键节点调用 event() / checkpoint()。"""

    def __init__(self, store: "TaskStore", task_id: str, meta: dict, seq: int = 0):
        self.store = store
        self.task_id = task_id
        self.meta = meta
        self.seq = seq
        self.dir = store.root / task_id
        self.dir.mkdir(parents=True, exist_ok=True)
        self.secrets = set(find_secrets(str(meta.get("goal") or "")))
        self.document_proofs: dict[str, dict] = {}
        self._checkpoint_lock = threading.Lock()

    def event(self, type_: str, actor: str = "yuandai", **data) -> dict:
        self.seq += 1
        ev = {
            "schema": SCHEMA,
            "event_id": f"{self.task_id}:{self.seq}",
            "task_id": self.task_id,
            "session_id": self.meta.get("session_id", ""),
            "seq": self.seq,
            "ts": time.time(),
            "type": type_,
            "actor": actor,
            "data": self._redact(data),
        }
        try:
            # errors="replace"：内容里有落单的代理字符（读坏的文件名等）时换成 ?，不能让任务因为记录失败而出错
            with open(self.dir / "events.jsonl", "a", encoding="utf-8", errors="replace") as f:
                f.write(json.dumps(ev, ensure_ascii=False) + "\n")
                f.flush()
                os.fsync(f.fileno())
        except OSError:
            pass  # 记录失败不能让任务本身失败
        return ev

    def _redact(self, data: dict) -> Any:
        for text in _strings(data):           # 插话里说的密码，之后她填表用到也打码
            self.secrets.update(find_secrets(text))
        return redact(data, sorted(self.secrets, key=len, reverse=True))

    def checkpoint(self, messages: list[dict], **extra) -> bool:
        try:
            # 文档线程在发布前也要落检查点，与停止时的最后一次保存共用同一把锁。
            with self._checkpoint_lock:
                if self.document_proofs:
                    extra['document_proofs'] = self.document_proofs
                _write_atomic(self.dir / "checkpoint.json",
                              {"task_id": self.task_id, "seq": self.seq, "ts": time.time(),
                               "messages": messages, **extra})
            return True
        except OSError:
            return False

    def update(self, **fields) -> bool:
        self.meta.update(fields)
        self.meta["updated"] = time.time()
        self.meta["last_seq"] = self.seq
        try:
            with _file_lock(self.dir / ".delegate-round.lock"):
                current = self.store.meta(self.task_id)
                if current is not None:
                    self.meta["delegate_rounds"] = max(
                        int(self.meta.get("delegate_rounds", 0)),
                        int(current.get("delegate_rounds", 0)),
                    )
                self.meta.pop("meta_write_pending", None)
                _write_atomic(self.dir / "meta.json", self.meta)
            return True
        except OSError as exc:
            self.meta["meta_write_pending"] = True
            self.event("task.meta_write_failed", status=self.meta.get("status"),
                       error=type(exc).__name__, last_seq=self.seq)
            return False

    def call_totals(self, model_calls: int = 0, tool_calls: int = 0,
                    verify_calls: int = 0) -> tuple[int, int]:
        return (
            int(self.meta.get("model_calls", 0) or 0) + int(model_calls or 0) + int(verify_calls or 0),
            int(self.meta.get("tool_calls", 0) or 0) + int(tool_calls or 0),
        )


class _DelegateRound:
    def __init__(self, allowed: bool, error: str = "", used: int = 0):
        self.allowed = allowed
        self.error = error
        self.used = used
        self.commit = False


class TaskStore:
    def __init__(self, root: Path):
        self.root = root

    # ---------- 写 ----------

    def start(self, goal: str, session_id: str = "", model: str = "") -> TaskRun:
        self.root.mkdir(parents=True, exist_ok=True)
        task_id = new_task_id()
        while (self.root / task_id).exists():
            task_id = new_task_id()
        now = time.time()
        meta = {"task_id": task_id, "goal": goal, "session_id": session_id, "status": RUNNING,
                "created": now, "updated": now, "model": model, "pid": os.getpid(),
                "model_calls": 0, "tool_calls": 0, "runs": 1, "delegate_rounds": 0,
                "verification": None, "answer": ""}
        run = TaskRun(self, task_id, meta)
        run.update()
        return run

    def start_child(self, parent: str, goal: str, kind: str = "r") -> TaskRun:
        """一个任务里派出去做的一件事（派出去查 research.py）：编号 <任务号>-r1、-r2……，记着 parent。
        不出现在任务列表里（list 默认不列），原文照样存着（task_recall 找得到），事件照样同步到云端。"""
        self.root.mkdir(parents=True, exist_ok=True)
        n = 1
        while True:                      # 好几个同时派出去（angles）：建文件夹占号，抢不到就往后挪
            try:
                (self.root / f"{parent}-{kind}{n}").mkdir()
                break
            except FileExistsError:
                n += 1
        task_id = f"{parent}-{kind}{n}"
        now = time.time()
        meta = {"task_id": task_id, "goal": goal, "parent": parent, "status": RUNNING, "created": now, "updated": now,
                "pid": os.getpid(), "model_calls": 0, "tool_calls": 0, "runs": 1, "delegate_rounds": 0,
                "verification": None, "answer": ""}
        run = TaskRun(self, task_id, meta)
        run.update()
        return run

    @contextlib.contextmanager
    def delegate_round(self, task_id: str):
        """为一个任务串行执行一轮 delegate，成功后才持久化消耗。"""
        if not re.fullmatch(r"[A-Za-z0-9\-]+", task_id or ""):
            yield _DelegateRound(False, "错误：没有有效的 task_id，不能派发助手")
            return
        if self.meta(task_id) is None:
            yield _DelegateRound(False, f"错误：找不到任务 {task_id}，不能派发助手")
            return

        lock_path = self.root / task_id / ".delegate-round.lock"
        with _file_lock(lock_path):
            meta = self.meta(task_id)
            if meta is None:
                yield _DelegateRound(False, f"错误：找不到任务 {task_id}，不能派发助手")
                return
            if meta.get("status") != RUNNING:
                status = STATUS_TEXT.get(meta.get("status"), meta.get("status") or "未知状态")
                yield _DelegateRound(False, f"错误：这个任务{status}，不能继续派发助手")
                return
            used = int(meta.get("delegate_rounds", 0))
            if used >= 2:
                yield _DelegateRound(False, "错误：这件事已经派过 2 轮了——先把拿到的用起来，还需要就自己接着做（每轮最多 3 个助手，钱要花在刀刃上）。")
                return

            round_ = _DelegateRound(True, used=used)
            try:
                yield round_
            finally:
                if round_.commit:
                    latest = self.meta(task_id) or meta
                    latest["delegate_rounds"] = used + 1
                    latest["updated"] = time.time()
                    _write_atomic(self.root / task_id / "meta.json", latest)

    def children(self, parent: str) -> list[dict]:
        """这个任务派出去做的那几件（按先后）。"""
        if not parent or not self.root.exists():
            return []
        out = [m for d in self.root.glob(f"{parent}-*") if d.is_dir() and (m := self.meta(d.name)) and m.get("parent") == parent]
        return sorted(out, key=lambda m: m.get("created", 0))

    def reopen(self, task_id: str) -> TaskRun:
        meta = self.meta(task_id)
        if meta is None:
            raise KeyError(task_id)
        run = TaskRun(self, task_id, meta, seq=self._last_seq(task_id))
        run.update(status=RUNNING, pid=os.getpid(), runs=int(meta.get("runs", 1)) + 1)
        return run

    def recover(self) -> list[str]:
        """启动时调用：上次没结束的任务（远黛被关闭或崩溃）标记为“被中断”，之后可以继续。"""
        found = []
        for task_id, raw in self._raw_metas():
            meta = self._reconcile_meta(task_id, raw)
            if meta.get("parent"):
                continue
            if meta.get("status") == RUNNING and meta.get("pid") != os.getpid():
                run = TaskRun(self, meta["task_id"], meta, seq=self._last_seq(meta["task_id"]))
                run.event("task.interrupted", reason="远黛在任务进行中被关闭或意外退出")
                run.update(status=INTERRUPTED)
                found.append(meta["task_id"])
        return found

    def recover_stuck(self, older_than: float = 120.0) -> list[str]:
        """远黛开着、但已经没有任务在跑时：还显示“进行中”的任务（线程意外退出等）标成“被中断”，
        不然它会一直挂在“正在做”里，停不掉也继续不了。只在确认没有任务在跑时调用。"""
        found, now = [], time.time()
        for task_id, raw in self._raw_metas():
            meta = self._reconcile_meta(task_id, raw)
            if meta.get("parent"):
                continue
            if meta.get("status") == RUNNING and now - float(meta.get("updated") or 0) > older_than:
                run = TaskRun(self, meta["task_id"], meta, seq=self._last_seq(meta["task_id"]))
                run.event("task.interrupted", reason="任务已经没有在运行了（可能中途出错退出）")
                run.update(status=INTERRUPTED)
                found.append(meta["task_id"])
        return found

    def dismiss(self, task_id: str) -> dict:
        """没做完的任务：你说“不做了”。记录都留着，归到做完 / 放下的那边。"""
        meta = self.meta(task_id)
        if meta is None:
            raise KeyError(task_id)
        if meta.get("status") not in RESUMABLE:
            raise ValueError(f"这个任务{STATUS_TEXT.get(meta.get('status'), '')}，不用放下")
        run = TaskRun(self, task_id, meta, seq=self._last_seq(task_id))
        run.event("task.dismissed", actor="user", was=meta.get("status"))
        run.update(status=DISMISSED, dismissed_from=meta.get("status"))
        return run.meta

    # ---------- 读 ----------

    def _last_seq(self, task_id: str) -> int:
        last = 0
        for ev in self.events(task_id):
            last = max(last, int(ev.get("seq", 0)))
        return last

    def _read_meta(self, task_id: str) -> dict | None:
        try:
            data = json.loads((self.root / task_id / "meta.json").read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return None
        return data if isinstance(data, dict) else None

    def _raw_metas(self):
        if not self.root.exists():
            return
        for directory in self.root.iterdir():
            if not directory.is_dir():
                continue
            data = self._read_meta(directory.name)
            if data is not None:
                yield directory.name, data

    def _event_snapshot(self, task_id: str) -> tuple[str | None, dict | None, int, int, int]:
        status, status_event = None, None
        status_seq = latest_seq = failure_seq = 0
        for event in self.events(task_id):
            try:
                seq = int(event.get("seq", 0))
            except (TypeError, ValueError):
                continue
            latest_seq = max(latest_seq, seq)
            if event.get("type") == "task.meta_write_failed":
                failure_seq = max(failure_seq, seq)
            next_status = EVENT_STATUS.get(event.get("type"))
            if next_status is not None and seq >= status_seq:
                status, status_event, status_seq = next_status, event, seq
        return status, status_event, status_seq, latest_seq, failure_seq

    def _effective_meta(self, task_id: str, raw: dict) -> dict:
        status, status_event, status_seq, latest_seq, failure_seq = self._event_snapshot(task_id)
        try:
            last_seq = int(raw.get("last_seq", 0) or 0)
        except (TypeError, ValueError):
            last_seq = 0
        pending = latest_seq > last_seq and (status != raw.get("status") or failure_seq > last_seq)
        if not pending:
            return raw

        effective = dict(raw)
        if status is not None:
            effective["status"] = status
        if status_event and status in {COMPLETED, FAILED, STOPPED, PAUSED, INTERRUPTED, TIMED_OUT, PARTIAL,
                                       DISMISSED} and status_seq > last_seq:
            data = status_event.get("data")
            if isinstance(data, dict):
                for field in ("answer", "error", "progress", "verification"):
                    if field in data:
                        effective[field] = data[field]
                if "total_model_calls" in data:
                    effective["model_calls"] = data["total_model_calls"]
                if "total_tool_calls" in data:
                    effective["tool_calls"] = data["total_tool_calls"]
        effective["last_seq"] = latest_seq
        effective["updated"] = time.time()
        effective["meta_write_pending"] = True
        return effective

    def _reconcile_meta(self, task_id: str, raw: dict) -> dict:
        effective = self._effective_meta(task_id, raw)
        if not effective.get("meta_write_pending"):
            return effective
        try:
            with _file_lock(self.root / task_id / ".delegate-round.lock"):
                current = self._read_meta(task_id) or raw
                effective = self._effective_meta(task_id, current)
                if not effective.get("meta_write_pending"):
                    return effective
                effective.pop("meta_write_pending", None)
                _write_atomic(self.root / task_id / "meta.json", effective)
                return effective
        except OSError:
            return self._effective_meta(task_id, raw)

    def meta(self, task_id: str) -> dict | None:
        if not re.fullmatch(r"[A-Za-z0-9\-]+", task_id or ""):
            return None
        data = self._read_meta(task_id)
        return self._effective_meta(task_id, data) if data is not None else None

    def events(self, task_id: str) -> list[dict]:
        if not re.fullmatch(r"[A-Za-z0-9\-]+", task_id or "") or not (self.root / task_id).is_dir():
            return []
        out = []
        try:
            with open(self.root / task_id / "events.jsonl", encoding="utf-8") as f:
                for line in f:
                    try:
                        out.append(json.loads(line))
                    except json.JSONDecodeError:
                        continue  # 最后一行可能写到一半（断电），跳过
        except OSError:
            pass
        return out

    def checkpoint(self, task_id: str) -> dict | None:
        if self.meta(task_id) is None:
            return None
        try:
            return json.loads((self.root / task_id / "checkpoint.json").read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return None

    def list(self, limit: int = 50, children: bool = False) -> list[dict]:
        """children=False（默认）：不列派出去做的那几件（start_child），它们只在父任务里看（同步到云端时才列）。"""
        if not self.root.exists():
            return []
        metas = []
        for d in self.root.iterdir():
            if d.is_dir():
                m = self.meta(d.name)
                if m and (children or not m.get("parent")):
                    metas.append(m)
        metas.sort(key=lambda m: m.get("created", 0), reverse=True)
        return metas[:limit] if limit else metas


STALE_DAYS = 14   # 没做完的放了这么多天没继续，就不再算“等你决定”，归到做完的那边（随时还能继续）


def is_work(meta: dict) -> bool:
    """是不是一件“事”：动手做过（用过工具），或者他点过“继续”接着做。
    一个工具都没用、也没人接着做的，是聊天里的一轮回答，对话里本来就看得到。"""
    return int(meta.get("tool_calls") or 0) > 0 or int(meta.get("runs") or 1) > 1


def weekly_completed(metas: list[dict], now: float | None = None) -> int:
    """本地周一零点起完成的工作。归档、停止、检查没通过的都不能冒充完成。"""
    now = time.time() if now is None else now
    today = dt.date.fromtimestamp(now)
    monday = dt.datetime.combine(today - dt.timedelta(days=today.weekday()), dt.time()).timestamp()
    return sum(1 for m in metas if m.get("status") == COMPLETED and is_work(m)
               and monday <= (m.get("updated") or m.get("created") or 0) <= now
               and (m.get("verification") or {}).get("verdict") not in ("fail", "partial"))


def group_tasks(metas: list[dict], now: float | None = None) -> dict[str, list[dict]]:
    """把任务分成：running（正在做）/ unfinished（没做完、可以继续，最近的）/ done（做完的和放了很久的）。
    每组都是新的在前。
    没做完、但一个工具都没用过的（他打断了她的一句回答、模型一时连不上）不算“没做完的事”：
    那只是聊天里的一轮，对话最后一条上本来就有“继续”（12-05：任务页 17 件没做完，大半是这种，一排排“继续 / 不做了”）。"""
    now = now or time.time()
    out: dict[str, list[dict]] = {"running": [], "unfinished": [], "done": []}
    for m in sorted(metas, key=lambda m: m.get("created", 0), reverse=True):
        status = m.get("status")
        if status == RUNNING:
            out["running"].append(m)
        elif (status in RESUMABLE and is_work(m)
              and now - float(m.get("updated") or m.get("created") or 0) < STALE_DAYS * 86400):
            out["unfinished"].append(m)
        else:
            out["done"].append(m)
    return out


def check_sequence(events: list[dict]) -> list[str]:
    """检查事件序号：缺号、重复、乱序。返回发现的问题（空列表表示完整）。"""
    problems, expected = [], 1
    for ev in events:
        seq = ev.get("seq")
        if seq != expected:
            problems.append(f"序号应为 {expected}，实际为 {seq}")
            expected = (seq or expected) + 1
        else:
            expected += 1
    return problems


def summarize(meta: dict) -> dict:
    """给界面用的任务概况。"""
    v = meta.get("verification") or None
    return {
        "task_id": meta.get("task_id"),
        "goal": _clip(meta.get("goal", ""), 200),
        "status": meta.get("status"),
        "status_text": STATUS_TEXT.get(meta.get("status"), meta.get("status")),
        "resumable": meta.get("status") in RESUMABLE,
        "meta_write_pending": bool(meta.get("meta_write_pending")),
        "created": meta.get("created"),
        "updated": meta.get("updated"),
        "model": meta.get("model", ""),
        "model_calls": meta.get("model_calls", 0),
        "tool_calls": meta.get("tool_calls", 0),
        "runs": meta.get("runs", 1),
        "verification": v,
        "answer": _clip(meta.get("answer", ""), 300),
        "progress": meta.get("progress") or None,      # 没做完时做到了哪一步（progress.collect）
        "error": meta.get("error", ""),
        "steps": plan_steps(meta.get("plan")),
    }


def plan_steps(plan: dict | None) -> dict | None:
    """任务卡上的进度条（界面 F）：计划里第几步 / 共几步、眼下在做哪一步。放弃的步不算；没列计划的没有进度条。"""
    steps = [x for x in ((plan or {}).get("steps") or []) if isinstance(x, dict) and x.get("status") != "dropped"]
    if not steps:
        return None
    done = sum(1 for x in steps if x.get("status") == "done")
    now = next((x for x in steps if x.get("status") == "in_progress"), None) \
        or next((x for x in steps if x.get("status") == "pending"), None)
    return {"done": done, "total": len(steps), "now": _clip(str((now or {}).get("text") or ""), 60)}

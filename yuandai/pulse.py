"""她在等一个工具的时候，这个工具还活着没有（12-04 他说：总在一个命令上停很久，看不出是卡住了还是还在跑）。

Pulse 是一次工具调用的“脉搏”：
- 命令（run_command / check_command）把输出喂进来：一共出了多少字、最后一行是什么、最近一次输出在几秒前；
- 记着命令的进程：顺带看它（连同它启动的程序）这几秒有没有在用 CPU——没输出但 CPU 在转，是在算；
  没输出、CPU 也不动，多半是在等什么（等输入、等网络、死锁）；
- 他在界面上点“停掉这一步”：cancel() 把命令连同子进程一起结束，只停这一步，事情接着做。

Agent._exec_tool 每两秒把 state() 发给界面（pulse 事件）。工具线程里用 current() 拿到这次的 Pulse
（bind 在工具线程里设好；不在 Agent 里调用的工具拿到的是 None，照常跑）。
"""

from __future__ import annotations

import os
import sys
import threading
import time
from pathlib import Path
from typing import Callable

QUIET_AT = 60          # 多久没有新输出算“安静”（界面上开始提醒；CPU 也不动就说“可能卡住了”）
HANDOFF_AT = 90        # run_command 跑了这么久、又安静了 QUIET_AT 秒：不再闷头等，交给后台、先回到她手上
TAIL_BYTES = 4096

_local = threading.local()


def current() -> "Pulse | None":
    return getattr(_local, "pulse", None)


def bind(pulse: "Pulse", fn):
    """在工具线程里做 fn，期间 current() 是这个 pulse。"""
    def run():
        prev = getattr(_local, "pulse", None)
        _local.pulse = pulse
        try:
            return fn()
        finally:
            _local.pulse = prev
    return run


class Pulse:
    def __init__(self):
        self._lock = threading.Lock()
        self.started = time.monotonic()
        self.total = 0
        self.at: float | None = None          # 最近一次有输出（monotonic）
        self._tail = bytearray()
        self.cancelled = threading.Event()
        self.publish_document: Callable[[Path, Path, dict], None] | None = None
        self.proc = None                      # 这一步自己开的进程（停掉这一步时连它一起结束）
        self._cpu_of = None                   # 看哪个进程的 CPU（后台命令只看、不结束）
        self.file: Path | None = None         # 后台命令的日志（check_command 等它的时候）
        self._file_size = -1
        self._cpu: tuple[float, float] | None = None    # (上次看的时间, 那时用掉的 CPU 秒数)
        self.cpu_busy: bool | None = None      # 最近几秒有没有在用 CPU；None = 还没看出来 / 看不出来
        self.cpu_unknowable = False            # 这台机器上看不了（读不到进程的 CPU 时间）
        self.steps: list[str] | None = None    # 一步里面还分好几步的工具（派出去查 research.py）：每一步一行，界面上列出来
        self._steps_total = 0

    # ---------- 命令喂进来 ----------
    def feed(self, chunk: bytes) -> None:
        if not chunk:
            return
        with self._lock:
            self.total += len(chunk)
            self.at = time.monotonic()
            self._tail += chunk
            if len(self._tail) > TAIL_BYTES:
                del self._tail[:-TAIL_BYTES]

    # ---------- 一步里面还分好几步的工具（research.py）----------
    def say(self, line: str, keep: int = 60) -> None:
        """记下一行进度（搜什么、读哪页）：界面上列在这一步下面，最后一行显示在标题上。"""
        line = " ".join(str(line or "").split())[:300]
        with self._lock:
            if self.steps is None:
                self.steps = []
            self.steps.append(line)
            self._steps_total += 1
            if len(self.steps) > keep:
                del self.steps[:-keep]
            self.at = time.monotonic()

    def touch(self) -> None:
        """还在干活（模型在写 / 在想），只是没有新的一行：别显示成“可能卡住了”。"""
        with self._lock:
            self.at = time.monotonic()

    def watch_process(self, proc, own: bool = True) -> None:
        """own=False：别人的进程（后台命令），只看它忙不忙；停掉这一步不结束它。"""
        if own:
            self.proc = proc
        self._cpu_of = proc
        self._cpu = None
        self.cpu_busy = None
        if own and self.cancelled.is_set():
            self._kill()

    def release(self) -> None:
        """这条命令不归这一步管了（交给后台了）：停掉这一步不再结束它。"""
        self.proc = None

    def watch_file(self, path: Path, proc=None) -> None:
        """后台命令：输出写在日志里。看它涨没涨（不是这次喂进来的，所以从现在的大小算起）。"""
        self.file = Path(path)
        try:
            self._file_size = self.file.stat().st_size
        except OSError:
            self._file_size = 0
        if proc is not None:
            self.watch_process(proc, own=False)

    def cancel(self) -> None:
        self.cancelled.set()
        self._kill()

    def _kill(self) -> None:
        proc = self.proc
        if proc is None or proc.poll() is not None:
            return
        from .tools import kill_tree
        kill_tree(proc)

    # ---------- 给界面看的 ----------
    def _poll_file(self) -> None:
        if self.file is None:
            return
        try:
            size = self.file.stat().st_size
        except OSError:
            return
        if size > self._file_size:
            try:
                with open(self.file, "rb") as f:
                    f.seek(max(self._file_size, size - TAIL_BYTES))
                    chunk = f.read(size - max(self._file_size, size - TAIL_BYTES))
            except OSError:
                chunk = b""
            self._file_size = size
            self.feed(chunk or b" ")

    def _poll_cpu(self) -> None:
        proc = self._cpu_of
        if proc is None or proc.poll() is not None:
            self.cpu_busy = None
            return
        used = tree_cpu_seconds(proc.pid)
        now = time.monotonic()
        if used is None:
            self.cpu_busy = None
            self.cpu_unknowable = True
            return
        if self._cpu is None:
            self._cpu = (now, used)
        elif now - self._cpu[0] >= 0.5:
            # 这段时间里用掉的 CPU 占一个核的几成：超过 3% 算在干活（编译、下载解压、跑模型都远高于这个）
            self.cpu_busy = (used - self._cpu[1]) / (now - self._cpu[0]) > 0.03
            self._cpu = (now, used)

    def last_line(self) -> str:
        with self._lock:
            data = bytes(self._tail)
        if not data:
            return ""
        from .tools import decode_output
        text = decode_output(data).replace("\r", "\n")
        for line in reversed(text.split("\n")):
            line = line.strip()
            if line:
                return line[:160]
        return ""

    def looks_idle(self) -> bool:
        """CPU 也不动（看不了 CPU 的机器上只能当它不动）。还没看出来的不算。"""
        return self.cpu_busy is False or (self.cpu_busy is None and self.cpu_unknowable)

    def quiet(self) -> float:
        """几秒没有新输出了（一直没输出就从开始算）。"""
        return time.monotonic() - (self.at if self.at is not None else self.started)

    def state(self, secs: float, limit: float) -> dict:
        self._poll_file()
        self._poll_cpu()
        quiet = self.quiet()
        watched = self._cpu_of is not None or self.file is not None
        out = {"secs": round(secs), "limit": round(limit), "watched": watched}
        if self.steps is not None:
            with self._lock:
                steps, total = list(self.steps), self._steps_total
            # 模型在想 / 在写也会 touch：安静很久才提醒，不判“卡住”（没有进程可看，判不准）
            out.update({"watched": True, "line": steps[-1] if steps else "", "quiet": round(quiet), "steps": steps,
                        "steps_from": total - len(steps), "stuck": False, "cpu": None, "bytes": total})
            return out
        if watched:
            out.update({"bytes": self.total, "line": self.last_line(), "quiet": round(quiet),
                        "cpu": self.cpu_busy})
            # 安静了很久、CPU 也不动（或看不出来）：在界面上说“可能卡住了”，不替她做决定
            ended = self._cpu_of is not None and self._cpu_of.poll() is not None     # 已经跑完了，只是还在收尾
            out["stuck"] = quiet >= QUIET_AT and self.cpu_busy is not True and not ended
        return out

    def describe(self) -> str:
        """给她看的一句：这条命令现在什么样（交给后台 / 等得太久时附在结果里）。"""
        quiet = int(self.quiet())
        bits = [f"已经 {quiet} 秒没有新输出" if self.total else f"跑到现在一直没有输出（{quiet} 秒）"]
        if self.cpu_busy is True:
            bits.append("但它还在用 CPU，像是在算")
        elif self.cpu_busy is False:
            bits.append("CPU 也几乎没在用，像是在等什么（等输入、等网络）或者卡住了")
        return "，".join(bits)


# ---------- 一个进程连同它的子进程一共用了多少 CPU 秒（不用 psutil） ----------

def tree_cpu_seconds(pid: int) -> float | None:
    try:
        if sys.platform == "win32":
            return _win_tree_cpu(pid)
        if Path("/proc").is_dir():
            return _proc_tree_cpu(pid)
    except Exception:  # noqa: BLE001 — 看不出来就说看不出来
        return None
    return None


def _proc_tree_cpu(root: int) -> float | None:
    tick = os.sysconf("SC_CLK_TCK") if hasattr(os, "sysconf") else 100
    kids: dict[int, list[int]] = {}
    cpu: dict[int, float] = {}
    for d in os.listdir("/proc"):
        if not d.isdigit():
            continue
        try:
            raw = Path(f"/proc/{d}/stat").read_text()
        except OSError:
            continue
        rest = raw[raw.rfind(")") + 2:].split()
        ppid = int(rest[1])
        kids.setdefault(ppid, []).append(int(d))
        cpu[int(d)] = (int(rest[11]) + int(rest[12]) + int(rest[13]) + int(rest[14])) / tick
    if root not in cpu:
        return None
    total, todo = 0.0, [root]
    while todo:
        p = todo.pop()
        total += cpu.get(p, 0.0)
        todo.extend(kids.get(p, []))
    return total


def _win_tree_cpu(root: int) -> float | None:
    import ctypes
    from ctypes import wintypes

    k32 = ctypes.WinDLL("kernel32", use_last_error=True)

    class PE(ctypes.Structure):
        _fields_ = [("dwSize", wintypes.DWORD), ("cntUsage", wintypes.DWORD), ("th32ProcessID", wintypes.DWORD),
                    ("th32DefaultHeapID", ctypes.c_size_t), ("th32ModuleID", wintypes.DWORD),
                    ("cntThreads", wintypes.DWORD), ("th32ParentProcessID", wintypes.DWORD),
                    ("pcPriClassBase", ctypes.c_long), ("dwFlags", wintypes.DWORD), ("szExeFile", ctypes.c_char * 260)]

    k32.CreateToolhelp32Snapshot.restype = wintypes.HANDLE
    snap = k32.CreateToolhelp32Snapshot(0x2, 0)       # TH32CS_SNAPPROCESS
    if not snap or snap == wintypes.HANDLE(-1).value:
        return None
    kids: dict[int, list[int]] = {}
    try:
        pe = PE()
        pe.dwSize = ctypes.sizeof(PE)
        ok = k32.Process32First(snap, ctypes.byref(pe))
        while ok:
            kids.setdefault(int(pe.th32ParentProcessID), []).append(int(pe.th32ProcessID))
            ok = k32.Process32Next(snap, ctypes.byref(pe))
    finally:
        k32.CloseHandle(snap)
    k32.OpenProcess.restype = wintypes.HANDLE
    total, todo, seen, found = 0.0, [root], set(), False
    while todo:
        p = todo.pop()
        if p in seen or p == 0:
            continue
        seen.add(p)
        todo.extend(kids.get(p, []))
        h = k32.OpenProcess(0x1000, False, p)        # PROCESS_QUERY_LIMITED_INFORMATION
        if not h:
            continue
        try:
            c, e, kt, ut = (wintypes.FILETIME() for _ in range(4))
            if k32.GetProcessTimes(h, ctypes.byref(c), ctypes.byref(e), ctypes.byref(kt), ctypes.byref(ut)):
                found = True
                for ft in (kt, ut):
                    total += ((ft.dwHighDateTime << 32) | ft.dwLowDateTime) / 1e7
        finally:
            k32.CloseHandle(h)
    return total if found else None

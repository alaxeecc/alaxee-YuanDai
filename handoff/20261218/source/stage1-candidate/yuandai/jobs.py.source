"""后台命令：要跑很久的命令（装依赖、编译、跑长测试、处理大批数据、开一个本机服务）放到后台跑，她不用干等。

为什么要：run_command 最多等 10 分钟，等的时候她什么也做不了；超过就整个被结束，前面全白跑。
真人做这种事是“先开起来，去干别的，过一会儿回来看看”。所以：
- start_command：开起来就返回编号和开头的输出；
- check_command：看现在怎么样了（还在跑 / 结束了、退出码、最新的输出），可以说“最多等 N 秒，跑完就告诉我”；
- stop_command：尝试结束命令和它启动的子程序；只能确认主进程是否退出。
输出写进 data/jobs/<编号>.log，不占内存，多长都行；看的时候只给最后一段（报错一般在最后）。

跟任务的关系：命令不属于哪一次任务，这次回答完了它还在跑。之后每句话的“此刻的背景”里会写着
她在后台跑着的命令和刚结束的（结束了还没看过结果的），所以下一次聊天她自然记得去看、去告诉用户。
远黛退出时，也会尝试停止她开的后台命令。

和 run_command 一样受“允许运行命令”（permissions.allow_shell）管：没开就不能用。
"""
from __future__ import annotations

import atexit
import itertools
import subprocess
import sys
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path

from . import checkup
from .tools import clip_middle, command_env, decode_output, kill_tree
from .verify import UNKNOWN_OUTCOME

MAX_RUNNING = 4            # 同时最多跑几个（防止她一口气开一堆）
MAX_WAIT = 600             # check_command 一次最多等几秒
START_PEEK = 3.0           # 开起来以后先看几秒：马上就出错的命令（拼错、缺文件）当场告诉她
TAIL_CHARS = 4000          # 每次给她看最后多少字的输出
KEEP_FINISHED = 6 * 3600   # 结束了的在“此刻的背景”里留多久


@dataclass
class Job:
    id: str
    command: str
    cwd: str
    log: Path
    proc: subprocess.Popen
    started: float = field(default_factory=time.time)
    name: str = ""
    ended: float | None = None
    code: int | None = None
    stopped: bool = False          # 请求停止后，已确认主进程退出
    seen_end: bool = False         # 结束以后她看过结果没有（看过就不再在背景里提醒）
    read_to: int = 0               # 她上次看到第几个字节（下次标出“新的输出”）
    announced: bool = False        # 结束的事已经变成她想跟用户说的一件事了（屏幕小世界开着时）
    _stop_requested: bool = field(default=False, init=False, repr=False)
    _stop_inflight: bool = field(default=False, init=False, repr=False)  # 工具停止等待时，原线程可能还在执行

    @property
    def running(self) -> bool:
        return self.ended is None

    def label(self) -> str:
        return self.name or (self.command if len(self.command) <= 40 else self.command[:40] + "…")


class JobManager:
    def __init__(self):
        self._jobs: dict[str, Job] = {}
        self._lock = threading.Lock()
        self._ids = itertools.count(1)

    # ---------- 开、看、停 ----------
    def start(self, command: str, cwd: Path, log_dir: Path, name: str = "", shell: str = "cmd",
              env: dict | None = None) -> Job:
        with self._lock:
            running = [j for j in self._jobs.values() if j.running]
            if len(running) >= MAX_RUNNING:
                raise RuntimeError(f"已经有 {len(running)} 个后台命令在跑了（最多 {MAX_RUNNING} 个）："
                                   + "、".join(f"{j.id}（{j.label()}）" for j in running) + "。先看看或结束一个")
            jid = f"job{next(self._ids)}-{int(time.time()) % 100000}"
        log_dir.mkdir(parents=True, exist_ok=True)
        log = log_dir / f"{jid}.log"
        env = command_env(PYTHONUNBUFFERED="1", **(env or {}))
        kw: dict = {}
        if sys.platform == "win32":
            kw["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0) | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
        else:
            kw["start_new_session"] = True
        if sys.platform == "win32" and str(shell).lower() == "powershell":
            args: str | list = ["powershell", "-NoProfile", "-NonInteractive", "-Command",
                                "[Console]::OutputEncoding=[Text.Encoding]::UTF8; " + command]
            use_shell = False
        else:
            args, use_shell = command, True
        out = open(log, "wb")
        try:
            proc = subprocess.Popen(args, shell=use_shell, cwd=str(cwd), env=env, stdin=subprocess.DEVNULL,
                                    stdout=out, stderr=subprocess.STDOUT, **kw)
        finally:
            out.close()               # 子进程有自己的一份；这里关掉不影响它写
        job = Job(jid, command, str(cwd), log, proc, name=(name or "").strip()[:40])
        with self._lock:
            self._jobs[jid] = job
        threading.Thread(target=self._watch, args=(job,), daemon=True, name=f"job-{jid}").start()
        return job

    def adopt(self, command: str, cwd: Path, log_dir: Path, proc: subprocess.Popen, name: str = "") -> Job:
        """已经在跑的命令（run_command 等太久转过来的）：记成后台命令。输出由原来读它的线程接着写进日志。"""
        with self._lock:
            running = [j for j in self._jobs.values() if j.running]
            if len(running) >= MAX_RUNNING:
                raise RuntimeError(f"已经有 {len(running)} 个后台命令在跑了（最多 {MAX_RUNNING} 个）")
            jid = f"job{next(self._ids)}-{int(time.time()) % 100000}"
            job = Job(jid, command, str(cwd), Path(log_dir) / f"{jid}.log", proc, name=(name or "").strip()[:40])
            job.log.touch()
            self._jobs[jid] = job
        threading.Thread(target=self._watch, args=(job,), daemon=True, name=f"job-{jid}").start()
        return job

    def _watch(self, job: Job) -> None:
        self._finish(job, job.proc.wait())

    def _finish(self, job: Job, code: int) -> None:
        # 观察线程和 stop 都会等退出。先确认的写一次，最后写 ended 才放行依赖它的任务。
        with self._lock:
            if job.running:
                job.code = code
                job.stopped = job._stop_requested
                job.ended = time.time()

    def get(self, jid: str) -> Job | None:
        with self._lock:
            return self._jobs.get(str(jid or "").strip())

    def wait(self, job: Job, seconds: float, should_stop=None) -> None:
        end = time.time() + max(0.0, min(float(seconds or 0), MAX_WAIT))
        while job.running and time.time() < end:
            if should_stop and should_stop():
                return
            time.sleep(0.2)

    def stop(self, job: Job) -> None:
        with self._lock:
            if not job.running:
                return
            code = job.proc.returncode     # 观察线程可能已等到退出，还没写回 Job
            if code is None:
                if job._stop_inflight:
                    return  # report 仍会说明停止尚未确认
                job._stop_requested = job._stop_inflight = True
        if code is not None:
            self._finish(job, code)
            return
        try:
            # 不持锁等进程，观察线程随时可能先确认退出。
            if job.running and job.proc.returncode is None:
                kill_tree(job.proc)
            try:
                code = job.proc.wait(timeout=10)
            except subprocess.TimeoutExpired:
                code = job.proc.returncode
            if code is not None:
                self._finish(job, code)
            elif job.running:
                checkup.fell_back("job_stop", "等待主进程退出超时，停止尚未确认")
        finally:
            with self._lock:
                job._stop_inflight = False  # 超时或异常后可重试；仍保留请求，迟到的退出不是自然成功

    def stop_all(self) -> None:
        with self._lock:
            jobs = list(self._jobs.values())
        for j in jobs:
            self.stop(j)

    def jobs(self) -> list[Job]:
        with self._lock:
            return sorted(self._jobs.values(), key=lambda j: j.started)

    # ---------- 给她看的文字 ----------
    def output(self, job: Job, tail: int = TAIL_CHARS) -> tuple[str, bool]:
        """(输出的最后一段, 上次看过以后有没有新的)。"""
        try:
            data = job.log.read_bytes()
        except OSError:
            return "", False
        new = len(data) > job.read_to
        job.read_to = len(data)
        text = decode_output(data[-tail * 4:]) if len(data) > tail * 4 else decode_output(data)
        if len(text) > tail:
            text = "…（前面省略了，全部输出在 " + str(job.log) + "）…\n" + text[-tail:]
        return text.strip(), new

    def report(self, job: Job, tail: int = TAIL_CHARS) -> str:
        took = _dur((job.ended or time.time()) - job.started)
        if job.running:
            if job._stop_requested:
                head = (f"{UNKNOWN_OUTCOME}{job.id}（{job.label()}）停止尚未确认，仍按运行中处理。"
                        "可以用 check_command 查看或用 stop_command 重试。")
            else:
                head = f"{job.id}（{job.label()}）还在跑，已经 {took}。"
        elif job.stopped:
            head = f"{job.id}（{job.label()}）的主进程已经被结束（跑了 {took}），未确认子进程是否都已退出。"
            job.seen_end = True
        else:
            head = f"{job.id}（{job.label()}）跑完了，退出码 {job.code}{'（成功）' if job.code == 0 else '（出错了）'}，用了 {took}。"
            job.seen_end = True
        text, new = self.output(job, tail)
        body = clip_middle(text, 800, tail) if text else "（还没有输出）"
        return f"{head}\n{'输出（最后一段）' if new or not job.running else '输出（没有新的）'}：\n{body}"

    def newly_finished(self) -> list[Job]:
        """结束了、她还没看过、也还没变成想说的事的（每个只返回一次）：她空闲时可以主动告诉用户。"""
        out = []
        for j in self.jobs():
            if not j.running and not j.seen_end and not j.announced and not j.stopped:
                j.announced = True
                out.append(j)
        return out

    def background_note(self, now: float | None = None) -> str:
        """每句话的“此刻的背景”里的一段：在跑的、刚结束还没看过结果的。没有就是空字符串。"""
        now = now or time.time()
        lines = []
        for j in self.jobs():
            if j.running:
                how = "停止尚未确认，仍按运行中处理" if j._stop_requested else "在跑"
                lines.append(f"- {j.id}：{j.label()}（{how}，已经 {_dur(now - j.started)}）")
            elif not j.seen_end and now - (j.ended or now) <= KEEP_FINISHED:
                how = "主进程已退出，子进程状态未确认" if j.stopped else ("跑完了，成功" if j.code == 0 else f"跑完了，退出码 {j.code}")
                lines.append(f"- {j.id}：{j.label()}（{how}，你还没看结果：用 check_command 看）")
        if not lines:
            return ""
        return ("你在后台跑着的命令（之前开的，不是用户这句话说的；和这句话有关、或者结束了，就顺手看一眼告诉他）：\n"
                + "\n".join(lines))


def _dur(seconds: float) -> str:
    s = int(max(0, seconds))
    if s < 60:
        return f"{s} 秒"
    if s < 3600:
        return f"{s // 60} 分 {s % 60} 秒"
    return f"{s // 3600} 小时 {s % 3600 // 60} 分"


# 整个远黛进程共用一份：换模型、改设置会重建工具集，后台命令不能因此丢了
JOBS = JobManager()
atexit.register(JOBS.stop_all)

__all__ = ["JOBS", "JobManager", "Job", "MAX_RUNNING", "MAX_WAIT"]

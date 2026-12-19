"""后台命令停止：只接管假进程，用事件控制谁先确认退出，不依赖 shell 或真实超时。"""
from __future__ import annotations

import subprocess
import threading
from types import SimpleNamespace

import pytest

from yuandai import checkup, diagnostics, jobs
from yuandai.later import Later
from yuandai.tools import ToolRegistry
from yuandai.verify import UNKNOWN_OUTCOME


class FakeProcess:
    def __init__(self):
        self.returncode = None
        self.kill_code = None    # 默认叫停后仍未退出
        self.kills = 0
        self.watching = threading.Event()
        self.release = threading.Event()

    def kill_tree(self):
        self.kills += 1
        if self.returncode is None:
            self.returncode = self.kill_code

    def wait(self, timeout=None):
        if timeout is None:      # 真实的 JobManager._watch 线程
            self.watcher = threading.current_thread()
            self.watching.set()
            assert self.release.wait(10)
        if self.returncode is None:
            raise subprocess.TimeoutExpired("private-command", timeout)
        return self.returncode

    def finish_watch(self, code):
        self.returncode = code
        self.release.set()
        self.watcher.join(5)
        assert not self.watcher.is_alive()


@pytest.fixture(autouse=True)
def events(monkeypatch):
    records = []
    monkeypatch.setattr(checkup, "_TOLD", {})
    monkeypatch.setattr(diagnostics, "event", lambda kind, **data: records.append((kind, data)))
    return records


@pytest.fixture
def job(tmp_path, monkeypatch):
    monkeypatch.setattr(jobs, "JOBS", jobs.JobManager())
    monkeypatch.setattr(jobs, "kill_tree", FakeProcess.kill_tree)
    proc = FakeProcess()
    j = jobs.JOBS.adopt("private-command", tmp_path, tmp_path, proc)
    assert proc.watching.wait(5)
    try:
        yield j
    finally:
        if proc.watcher.is_alive():
            proc.finish_watch(proc.returncode if proc.returncode is not None else 0)


@pytest.fixture
def tools():
    return ToolRegistry(SimpleNamespace(allow_shell=True, tool_output_limit=8000))


def test_natural_exit_is_not_reclassified_by_stop(job, tools):
    job.proc.finish_watch(0)
    assert jobs.JOBS.newly_finished() == [job]
    assert not jobs.JOBS.newly_finished()
    assert jobs.JOBS.stop(job) is None
    assert not job.running and not job.stopped and job.proc.kills == 0
    assert "跑完了，退出码 0（成功）" in tools.call("stop_command", {"job_id": job.id})


def test_timeout_is_unknown_and_retry_can_confirm_exit(job, tools):
    args = {"job_id": job.id}
    result = tools.call("stop_command", args)
    assert result.startswith(UNKNOWN_OUTCOME) and "停止尚未确认" in result
    assert job.running and job.ended is None and job.code is None
    assert not job.stopped and not job.seen_end and not jobs.JOBS.newly_finished()
    assert "停止尚未确认" in tools.call("check_command", args)
    assert "在跑" in tools.call("check_command", {})
    assert "停止尚未确认" in jobs.JOBS.background_note()

    job.proc.kill_code = -9
    result = tools.call("stop_command", args)
    assert job.proc.kills == 2 and not job.running and job.stopped and job.code == -9
    assert "主进程已经被结束" in result and "未确认子进程" in result
    assert not result.startswith(UNKNOWN_OUTCOME)


def test_timeout_keeps_running_slot_until_exit(job, tmp_path, monkeypatch):
    monkeypatch.setattr(jobs, "MAX_RUNNING", 1)
    monkeypatch.setattr(jobs, "command_env", lambda **kw: {})
    proc = FakeProcess()
    monkeypatch.setattr(subprocess, "Popen", lambda *args, **kw: proc)
    jobs.JOBS.stop_all()
    with pytest.raises(RuntimeError, match="最多"):
        jobs.JOBS.adopt("next", tmp_path, tmp_path, SimpleNamespace(wait=lambda: 0))
    with pytest.raises(RuntimeError, match="最多"):
        jobs.JOBS.start("next", tmp_path, tmp_path)
    job.proc.finish_watch(1)
    next_job = jobs.JOBS.start("next", tmp_path, tmp_path)
    assert proc.watching.wait(5)
    proc.finish_watch(0)
    assert not next_job.running and not next_job.stopped


def test_shell_permission_still_required(tools):
    tools.settings.allow_shell = False
    names = {s["function"]["name"] for s in tools.schemas()}
    assert names.isdisjoint({"start_command", "check_command", "stop_command"})
    assert "关闭" in tools.call("start_command", {"command": "fake"})


def test_after_job_waits_for_delayed_exit(job, tmp_path):
    later = Later(tmp_path / "later.json")
    later.add("检查结果", after_job=job.id)

    def job_done(jid):   # 同 AppState.later_once 的放行条件
        j = jobs.JOBS.get(jid)
        return j is None or not j.running

    jobs.JOBS.stop(job)
    assert later.due(job_done) is None
    job.proc.finish_watch(7)
    assert not job.running and job.stopped and job.code == 7
    assert later.due(job_done)["after_job"] == job.id
    assert not jobs.JOBS.newly_finished()


def test_watcher_does_not_overwrite_confirmed_stop(job, monkeypatch):
    clock = SimpleNamespace(time=lambda: job.started + 1)
    monkeypatch.setattr(jobs, "time", clock)
    job.proc.kill_code = 0
    assert jobs.JOBS.stop(job) is None
    assert not job.running and job.stopped and job.code == 0
    clock.time = lambda: job.started + 2
    job.proc.finish_watch(0)
    assert job.ended == job.started + 1


@pytest.mark.parametrize("retry", [False, True])
def test_no_kill_if_process_exit_is_known_before_watch_publishes_it(job, retry):
    if retry:
        jobs.JOBS.stop(job)
    job.proc.returncode = 0    # Popen.wait 已返回，观察线程还没写回 Job
    jobs.JOBS.stop(job)
    assert job.proc.kills == int(retry)
    assert not job.running and job.code == 0 and job.stopped == retry


def test_exit_confirmed_by_watcher_wins_over_late_timeout(job, monkeypatch, events):
    def timed_wait(timeout):
        job.proc.finish_watch(17)
        raise subprocess.TimeoutExpired("private-command", timeout)

    monkeypatch.setattr(job.proc, "wait", timed_wait)
    jobs.JOBS.stop(job)
    assert not job.running and job.stopped and job.code == 17
    assert "停止尚未确认" not in jobs.JOBS.report(job)
    assert not events


def test_timeout_leaves_checkup_trace_without_command(job, events):
    jobs.JOBS.stop_all()
    assert len(events) == 1
    kind, data = events[0]
    assert kind == "cap.job_stop" and data["outcome"] == "failed"
    assert "超时" in data["why"] and job.command not in str(events)
    day = checkup.Window([], 0, 1)
    day.tasks.append({"events": [{"type": kind, "data": data}]})
    assert checkup.check_caps(day)["status"] == checkup.WARN

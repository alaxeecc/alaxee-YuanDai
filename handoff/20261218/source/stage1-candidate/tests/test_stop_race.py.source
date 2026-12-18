"""同一后台命令只允许一个在途停止请求；停止等待不等于工具线程退出。"""
import threading

import pytest

from test_jobs_stop import events, job, tools  # noqa: F401 — 复用隔离的假进程及事件记录
from yuandai import agent, jobs
from yuandai.verify import UNKNOWN_OUTCOME


def test_confirmed_exit_does_not_stop_again(job, tools):
    job.proc.kill_code = 0
    jobs.JOBS.stop(job)
    assert job.stopped and not job.running and job.proc.kills == 1
    jobs.JOBS.stop(job)
    assert "已经结束" in tools.call("stop_command", {"job_id": job.id})
    assert job.proc.kills == 1


def test_unconfirmed_stop_can_retry(job, tools):
    args = {"job_id": job.id}
    assert tools.call("stop_command", args).startswith(UNKNOWN_OUTCOME)
    assert job.running and not job.stopped and job.proc.kills == 1
    job.proc.kill_code = -9
    tools.call("stop_command", args)
    assert job.stopped and not job.running and job.proc.kills == 2


def _race(job, monkeypatch, *, tools=None, during_wait=False):
    proc = job.proc
    entered, release, retrying = threading.Event(), threading.Event(), threading.Event()
    attempts, workers, results = [], [], []

    def hold_first():
        entered.set()
        assert release.wait(5), "未放行第一个停止请求"

    def fake_kill(p):
        assert p is proc
        attempts.append("放行后" if release.is_set() else "放行前")
        if not during_wait and len(attempts) == 1:
            hold_first()
        p.kill_tree()  # FakeProcess，没有系统调用

    monkeypatch.setattr(jobs, "kill_tree", fake_kill)
    if during_wait:
        fake_wait = proc.wait

        def wait(timeout):
            if not entered.is_set():
                hold_first()
                proc.returncode = -9
            return fake_wait(timeout)

        monkeypatch.setattr(proc, "wait", wait)
    else:
        proc.kill_code = -9

    def stop():
        if tools is None:
            return jobs.JOBS.stop(job)
        return tools.call("stop_command", {"job_id": job.id})

    def old_tool():
        workers.append(threading.current_thread())
        results.append(stop())

    def retry():
        retrying.set()
        results.append(stop())

    try:
        if tools is None:
            workers.append(threading.Thread(target=lambda: results.append(stop()), daemon=True))
            workers[0].start()
        else:
            assert agent.wait_for(old_tool, 3, entered.is_set) == ("stopped", None)
        assert entered.wait(2) and workers[0].is_alive() and job.running
        second = threading.Thread(target=retry, daemon=True)
        workers.append(second)
        second.start()
        assert retrying.wait(2)
        second.join(0.5)  # 允许并发请求直接返回，也允许串行等第一次确认退出。
    finally:
        release.set()
        for worker in workers:
            worker.join(2)
        assert not any(worker.is_alive() for worker in workers)

    assert len(results) == 2 and not any(str(r).startswith("错误") for r in results)
    assert job.stopped and not job.running
    assert proc.kills == 1, f"同一假进程的停止请求：{attempts}"


@pytest.mark.parametrize("phase", ["kill", "wait"])
def test_concurrent_stop_only_one_request(job, monkeypatch, phase):
    _race(job, monkeypatch, during_wait=phase == "wait")


def test_retry_after_wait_for_stopped_only_one_request(job, tools, monkeypatch):
    _race(job, monkeypatch, tools=tools)

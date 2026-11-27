"""后台命令（jobs.py + start_command / check_command / stop_command）。不联网、不需要 API Key。"""
from __future__ import annotations

import sys
import time
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from yuandai import jobs
from yuandai.agent import Agent
from yuandai.config import Settings
from yuandai.models import MockLLM
from yuandai.tools import ToolRegistry

pytestmark = pytest.mark.skipif(sys.platform == "win32", reason="命令用的是 sh 写法")


def _reg(tmp_path, shell=True):
    s = Settings(working_dir=tmp_path, data_dir=tmp_path / "data", model="fake", allow_shell=shell)
    return s, ToolRegistry(s)


@pytest.fixture(autouse=True)
def _clean():
    jobs.JOBS.stop_all()
    jobs.JOBS._jobs.clear()
    yield
    jobs.JOBS.stop_all()


def test_start_check_and_finish(tmp_path, monkeypatch):
    monkeypatch.setattr(jobs, "START_PEEK", 0.3)
    s, reg = _reg(tmp_path)
    out = reg.call("start_command", {"command": "echo 开始; sleep 1.5; echo 做完了", "name": "慢慢做"})
    assert "已在后台开始" in out and "开始" in out
    jid = out.split("已在后台开始：")[1].split("（")[0]
    peek = reg.call("check_command", {"job_id": jid})
    assert "还在跑" in peek
    # 背景里写着它在跑：下一句话她记得
    agent = Agent(s, MockLLM([]), tools=reg)
    assert jid in agent.dynamic_context("") and "在跑" in agent.dynamic_context("")
    done = reg.call("check_command", {"job_id": jid, "wait": 10})
    assert "跑完了，退出码 0（成功）" in done and "做完了" in done
    assert jid not in agent.dynamic_context("")              # 看过结果了，不再提醒
    assert (s.data_dir / "jobs" / f"{jid}.log").read_text(encoding="utf-8").strip().endswith("做完了")
    assert reg.deadline("check_command", {"wait": 300}) >= 300


def test_finished_unseen_job_is_mentioned_and_quick_failures_reported_at_once(tmp_path, monkeypatch):
    monkeypatch.setattr(jobs, "START_PEEK", 0.2)
    s, reg = _reg(tmp_path)
    out = reg.call("start_command", {"command": "sleep 0.5; exit 3", "name": "会出错"})
    jid = out.split("已在后台开始：")[1].split("（")[0]
    time.sleep(1.0)
    note = Agent(s, MockLLM([]), tools=reg).dynamic_context("")
    assert jid in note and "退出码 3" in note and "还没看结果" in note
    quick = reg.call("start_command", {"command": "nosuchcommand-xyz"})
    assert "很快就结束了" in quick and "出错了" in quick


def test_stop_limits_and_permission(tmp_path, monkeypatch):
    monkeypatch.setattr(jobs, "START_PEEK", 0.1)
    s, reg = _reg(tmp_path)
    ids = []
    for i in range(jobs.MAX_RUNNING):
        out = reg.call("start_command", {"command": "sleep 30", "name": f"睡{i}"})
        ids.append(out.split("已在后台开始：")[1].split("（")[0])
    assert "最多" in reg.call("start_command", {"command": "sleep 30"})
    assert "已经被结束" in reg.call("stop_command", {"job_id": ids[0]})
    assert all(f"睡{i}" in reg.call("check_command", {}) for i in range(jobs.MAX_RUNNING))
    jobs.JOBS.stop_all()
    assert not any(j.running for j in jobs.JOBS.jobs())
    assert "没有编号" in reg.call("check_command", {"job_id": "job-nope"})
    _s2, off = _reg(tmp_path, shell=False)
    assert "关闭" in off.call("start_command", {"command": "echo hi"})
    assert "在后台跑着" not in Agent(_s2, MockLLM([]), tools=off).dynamic_context("")


def test_finished_job_becomes_something_she_wants_to_tell_once(tmp_path, monkeypatch):
    monkeypatch.setattr(jobs, "START_PEEK", 0.1)
    _s, reg = _reg(tmp_path)
    reg.call("start_command", {"command": "sleep 0.3", "name": "很快"})   # 开的时候还没结束
    reg.call("start_command", {"command": "sleep 30", "name": "很慢"})
    time.sleep(1.0)
    done = jobs.JOBS.newly_finished()
    assert [j.name for j in done] == ["很快"] and jobs.JOBS.newly_finished() == []

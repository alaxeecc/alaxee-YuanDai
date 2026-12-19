"""后台命令 → 续办：走真实调度、续办会话和 worker，只给假进程和合成数据。"""
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from test_jobs_stop import events, job  # noqa: F401 — 复用诊断隔离及替换了 jobs.kill_tree 的假进程夹具
from yuandai import jobs, later as lt
from yuandai.config import Settings
from yuandai.models import MockLLM
from yuandai.reminders import SKIP_MARK
from yuandai.server import AppState

WHAT = "核对合成样本的结果"
OUTPUT = "unread-fixture-output"


@pytest.fixture
def session(tmp_path):
    # 不走全应用初始化，不加载配置、服务或设备；保留 AppState 的三个真实续办方法。
    st = AppState.__new__(AppState)
    st.settings = Settings(working_dir=tmp_path, data_dir=tmp_path / "data", memory_auto=False)
    st.memory = SimpleNamespace(list_all=lambda: [])
    st.extensions = st.workbench = st.evolver = None
    st.busy = st.latering = st.venturing = st.reviewing = st.reminding = st.sharing = st.flipwatching = False
    st.eval_status, st.improve_status, st.later_last = {}, {}, {}
    st.handing_off = lambda: False
    st.idle_for = lambda: 0.0
    main = MockLLM([])
    st.agent = SimpleNamespace(llm=main, history=[], later=lt.Later(st.settings.data_dir / "later.json"))
    worker = MockLLM([{"role": "assistant", "content": SKIP_MARK, "tool_calls": []}])
    st.later_llm_factory = Mock(return_value=worker)
    yield st, worker
    assert main.calls == []


def _resume(session, jid):
    st, worker = session
    assert st.later_once(force=True, wait=True) == {"outcome": "skipped", "id": "l1"}
    assert st.agent.later.get("l1")["status"] == lt.DONE
    assert st.later_once(force=True, wait=True)["outcome"] == "idle"
    st.later_llm_factory.assert_called_once_with(st.settings)
    assert len(worker.calls) == 1
    message = worker.calls[0][-1]
    assert message["role"] == "user"
    brief = message["content"]
    assert WHAT in brief and OUTPUT not in brief
    # 只核对续办正文里的命令提示，不能靠附带的背景文字通过。
    note, = (line for line in brief.splitlines() if line.startswith(f"后台命令 {jid}"))
    return note


@pytest.mark.parametrize("path, code", [
    ("natural", 0), ("natural", 7),
    ("stop", 0), ("stop", 7),
    ("timeout", None), ("timeout-watch", 0), ("timeout-retry", -9),
])
def test_after_job_exit(session, job, path, code):
    st, worker = session
    job.log.write_text(OUTPUT, encoding="utf-8")
    store = st.agent.later
    store.add(WHAT, after_job=job.id)
    if path.startswith("timeout"):
        jobs.JOBS.stop(job)
        assert job.proc.kills == 1 and job.running and job.code is None and not job.stopped
        assert st.later_once(force=True, wait=True)["outcome"] == "idle"
        item = store.get("l1")
        assert item["status"] == lt.PENDING and item["tries"] == 0
        st.later_llm_factory.assert_not_called()
        assert worker.calls == [] and job.read_to == 0 and not job.seen_end
        if path == "timeout":
            return

    if path in ("natural", "timeout-watch"):
        job.proc.finish_watch(code)
    else:
        job.proc.kill_code = code
        jobs.JOBS.stop(job)
        assert job.proc.kills == (2 if path == "timeout-retry" else 1)
    assert not job.running and job.code == code and job.stopped == (path != "natural")
    note = _resume(session, job.id)
    assert f"{job.id}（{job.label()}）" in note and "check_command" in note
    assert job.read_to == 0 and not job.seen_end
    if path == "natural":
        assert ("跑完了，成功" if code == 0 else "跑完了，退出码 7") in note
        assert "停止" not in note and "主进程" not in note
    else:
        assert "停止请求" in note and "主进程已退出" in note and "子进程状态未确认" in note
        assert "跑完了" not in note and "成功" not in note


@pytest.mark.parametrize("legacy", [False, True], ids=["missing", "legacy-0"])
def test_after_job_compatibility(session, monkeypatch, legacy):
    st, _ = session
    jid = "job9-1"
    monkeypatch.setattr(jobs, "JOBS", jobs.JobManager())
    if legacy:
        old = SimpleNamespace(id=jid, label=lambda: "旧式样本", running=False, code=0, read_to=0, seen_end=False)
        monkeypatch.setattr(jobs.JOBS, "get", lambda key: old if key == jid else None)
    st.agent.later.add(WHAT, after_job=jid)
    note = _resume(session, jid)
    if legacy:
        assert "（旧式样本）跑完了，成功" in note and "check_command" in note
        assert old.read_to == 0 and not old.seen_end
    else:
        assert "已经不在了" in note and "先看看它该做的事做成没有" in note
        assert "成功" not in note
    assert "停止" not in note and "主进程" not in note

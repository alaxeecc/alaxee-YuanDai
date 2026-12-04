"""在跑还是卡住了（12-04 他说：做事时总停在一个命令上很久，看不出是卡住了还是还在跑，不能就这么干等）。

- 等工具时每两秒报一次 pulse：等了多久、最多等多久；命令还有最新一行输出、几秒前出的、CPU 动没动、像不像卡住了；
- run_command 跑了很久又一直没新输出、CPU 也不动：转到后台接着跑，结果先交回她手上，由她判断；
- check_command 等着的命令一直没动静：不等满就回来告诉她；
- 他点“停止这一步”：只停这一步（命令连同子进程结束），她拿到结果接着做，整件事不停。
不联网、不需要 API Key。
"""
from __future__ import annotations

import sys
import threading
import time
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from yuandai import agent as agent_mod, jobs, pulse as pm
from yuandai.agent import Agent
from yuandai.config import Settings
from yuandai.models import MockLLM
from yuandai.tools import ToolRegistry

pytestmark = pytest.mark.skipif(sys.platform == "win32", reason="命令用的是 sh 写法")


def _reg(tmp_path):
    s = Settings(working_dir=tmp_path, data_dir=tmp_path / "data", model="fake", allow_shell=True)
    return s, ToolRegistry(s)


@pytest.fixture(autouse=True)
def _clean():
    jobs.JOBS.stop_all()
    jobs.JOBS._jobs.clear()
    yield
    jobs.JOBS.stop_all()


def _in_thread(pulse, fn):
    box = {}
    t = threading.Thread(target=pm.bind(pulse, lambda: box.setdefault("r", fn())), daemon=True)
    t.start()
    return t, box


def test_plain_run_command_output_is_unchanged(tmp_path):
    _s, reg = _reg(tmp_path)
    out = reg.call("run_command", {"command": "echo 好; echo 坏 1>&2; exit 2"})
    assert out.startswith("[exit=2]") and "好" in out and "[stderr]\n坏" in out
    assert "超时" in reg._run_command("sleep 5", timeout=1)


def test_pulse_shows_latest_line_and_flags_a_silent_idle_command(tmp_path, monkeypatch):
    monkeypatch.setattr(pm, "QUIET_AT", 1)
    monkeypatch.setattr(pm, "HANDOFF_AT", 999)          # 这里只看脉搏，不转后台
    _s, reg = _reg(tmp_path)
    p = pm.Pulse()
    t, box = _in_thread(p, lambda: reg._run_command("echo 第一行; echo 正在下载 50%; sleep 3", timeout=30))
    states = []
    for i in range(4):
        time.sleep(0.6)
        states.append(p.state(i, 45))
    t.join(10)
    assert box["r"].startswith("[exit=0]")
    assert states[0]["watched"] and states[0]["line"] == "正在下载 50%" and states[0]["bytes"] > 0
    last = states[-1]
    assert last["quiet"] >= 1 and last["cpu"] is False and last["stuck"] is True   # 没输出、CPU 也不动：可能卡住了


def test_busy_cpu_is_not_called_stuck(tmp_path, monkeypatch):
    monkeypatch.setattr(pm, "QUIET_AT", 1)
    monkeypatch.setattr(pm, "HANDOFF_AT", 1)
    _s, reg = _reg(tmp_path)
    p = pm.Pulse()
    cmd = f"{sys.executable} -c \"import time\nt=time.time()\nwhile time.time()-t<3: pass\""
    t, box = _in_thread(p, lambda: reg._run_command(cmd, timeout=60))
    seen = []
    while t.is_alive():
        time.sleep(0.5)
        seen.append(p.state(0, 60))
    assert any(x["cpu"] is True for x in seen)
    assert not any(x["stuck"] for x in seen if x["cpu"] is not False)   # 在算、或已经算完的，都不说卡住
    assert box["r"].startswith("[exit=0]")                # 在算的不转后台，等它算完


def test_silent_idle_command_is_handed_back_to_her_as_a_job(tmp_path, monkeypatch):
    monkeypatch.setattr(pm, "QUIET_AT", 1)
    monkeypatch.setattr(pm, "HANDOFF_AT", 1.5)
    _s, reg = _reg(tmp_path)
    p = pm.Pulse()
    t, box = _in_thread(p, lambda: reg._run_command("echo 等你确认 [y/N]; sleep 4; echo 后来的", timeout=120))
    while t.is_alive():
        time.sleep(0.4)
        p.state(0, 120)
    out = box["r"]
    assert "转到后台接着跑" in out and "等你确认" in out and "CPU 也几乎没在用" in out
    jid = out.split("编号 ")[1].split("，")[0]
    assert "stop_command" in out and "check_command" in out
    job = jobs.JOBS.get(jid)
    assert job is not None and job.running
    done = reg.call("check_command", {"job_id": jid, "wait": 10})
    assert "跑完了，退出码 0" in done and "后来的" in done   # 交给后台以后的输出照样接着记


def test_stop_this_step_kills_only_the_command(tmp_path):
    _s, reg = _reg(tmp_path)
    p = pm.Pulse()
    t, box = _in_thread(p, lambda: reg._run_command("echo 开始; sleep 20", timeout=60))
    time.sleep(0.8)
    p.cancel()
    t.join(5)
    assert not t.is_alive()
    assert box["r"].startswith("错误：他把这一步停掉了") and "开始" in box["r"]


def test_check_command_comes_back_early_when_the_job_is_silent_and_idle(tmp_path, monkeypatch):
    monkeypatch.setattr(jobs, "START_PEEK", 0.1)
    monkeypatch.setattr(pm, "QUIET_AT", 1)
    _s, reg = _reg(tmp_path)
    out = reg.call("start_command", {"command": "echo 起来了; sleep 30", "name": "睡着了"})
    jid = out.split("已在后台开始：")[1].split("（")[0]
    p = pm.Pulse()
    t0 = time.time()
    t, box = _in_thread(p, lambda: reg._check_command(jid, wait=60))
    while t.is_alive() and time.time() - t0 < 20:
        time.sleep(0.4)
        p.state(time.time() - t0, 70)
    assert time.time() - t0 < 10
    assert "没等满 60 秒就回来了" in box["r"] and "还在跑" in box["r"]
    assert jobs.JOBS.get(jid).running                     # 只是不等了，后台命令还在


def test_agent_emits_pulses_and_he_can_stop_just_this_step(tmp_path, monkeypatch):
    monkeypatch.setattr(agent_mod, "TICK", 0.3)
    s, reg = _reg(tmp_path)
    llm = MockLLM([
        {"role": "assistant", "content": None,
         "tool_calls": [{"id": "c1", "name": "run_command", "arguments": {"command": "echo 在装; sleep 30", "timeout": 120}}]},
        {"role": "assistant", "content": "那一步被你停了，我换个办法。", "tool_calls": []},
    ])
    a = Agent(s, llm, tools=reg)
    steps = []

    def on_step(st):
        steps.append(st)
        pulses = [x for x in steps if x.kind == "pulse"]
        if len(pulses) == 3:
            a.skip_step()                                # 他点了“停止这一步”

    t0 = time.time()
    r = a.chat("装个东西", on_step=on_step)
    assert time.time() - t0 < 15
    pulses = [x.data for x in steps if x.kind == "pulse" and x.data.get("id") == "c1"]
    assert pulses and pulses[-1]["name"] == "run_command" and pulses[-1]["limit"] >= 120
    assert any(p.get("line") == "在装" for p in pulses)
    res = next(x.data for x in steps if x.kind == "tool_result")
    assert "他把这一步停掉了" in res["result_preview"] and "只停这一步" in res["result_preview"]
    assert r.answer.startswith("那一步被你停了")          # 整件事没停，她拿到结果接着做
    tool_msg = next(m for m in llm.calls[1] if m.get("role") == "tool")
    assert "他把这一步停掉了" in tool_msg["content"]


def test_model_wait_also_pulses(tmp_path, monkeypatch):
    monkeypatch.setattr(agent_mod, "TICK", 0.2)
    s, reg = _reg(tmp_path)

    class Slow(MockLLM):
        def chat(self, *a, **k):
            time.sleep(0.9)
            return super().chat(*a, **k)

    a = Agent(s, Slow([{"role": "assistant", "content": "好了", "tool_calls": []}]), tools=reg)
    steps = []
    a.chat("想一想", on_step=steps.append)
    model = [x.data for x in steps if x.kind == "pulse" and x.data.get("model")]
    assert model and model[-1]["secs"] >= 0 and model[-1]["limit"] > 0 and "quiet" in model[-1]

"""P4 自测：超时、马上能停、部分成功、说清楚做到了哪一步、继续时只补没做好的。不需要 API Key、不联网。"""
from __future__ import annotations

import sys
import threading
import time
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import yuandai.tools as tools_mod
from yuandai.agent import Agent
from yuandai.config import Settings
from yuandai.memory import FileMemoryService
from yuandai.models import MockLLM
from yuandai.progress import collect, report
from yuandai.tasks import (COMPLETED, FAILED, PARTIAL, PAUSED, RESUMABLE, STATUS_TEXT, STOPPED, TIMED_OUT,
                           check_sequence, summarize)
from yuandai.tools import Tool, ToolRegistry
from yuandai.verify import UNKNOWN_OUTCOME

PASS = {"role": "assistant", "content": '{"verdict": "pass", "reason": "有证据", "problems": []}'}
FAIL = {"role": "assistant", "content": '{"verdict": "fail", "reason": "没做完", "problems": ["少了第二段"]}'}


@pytest.fixture
def settings(tmp_path):
    work = tmp_path / "work"
    work.mkdir()
    return Settings(working_dir=work, data_dir=tmp_path / "data", max_steps=8)


def make_agent(settings, llm):
    agent = Agent(settings, llm, ToolRegistry(settings), FileMemoryService(settings.memory_file))
    agent.progress = lambda _l: None
    return agent


def call(name, args, cid="c1"):
    return {"role": "assistant", "content": "", "tool_calls": [{"id": cid, "name": name, "arguments": args}]}


def answer(text):
    return {"role": "assistant", "content": text, "tool_calls": []}


class SlowLLM(MockLLM):
    """第 slow_at 次调用（从 0 数）卡住 seconds 秒。"""

    def __init__(self, script, slow_at=0, seconds=5.0):
        super().__init__(script)
        self.slow_at, self.seconds, self.n = slow_at, seconds, 0

    def chat(self, messages, tools=None):
        n, self.n = self.n, self.n + 1
        if n == self.slow_at:
            time.sleep(self.seconds)
        return super().chat(messages, tools)


class BrokenLLM(MockLLM):
    """脚本用完以后，模型服务出错。"""

    def chat(self, messages, tools=None):
        if not self.script:
            raise RuntimeError("模型接口返回 503: busy")
        return super().chat(messages, tools)


def stop_after(seconds):
    flag = threading.Event()
    threading.Timer(seconds, flag.set).start()
    return flag.is_set


def slow_tool(agent, name, seconds, read_only=False, timeout=None):
    agent.tools.register(Tool(name=name, description="测试用：很慢", parameters={"type": "object", "properties": {}},
                              fn=lambda: (time.sleep(seconds), "做好了")[1], read_only=read_only, timeout=timeout))


# ---------------------------------------------------------------- 马上能停

def test_stop_while_model_is_thinking_returns_right_away(settings):
    agent = make_agent(settings, SlowLLM([answer("很久以后的回答")], seconds=5))
    t0 = time.time()
    r = agent.chat("你好", should_stop=stop_after(0.3))
    assert time.time() - t0 < 2
    assert r.status == STOPPED and not r.ok and "继续" in r.error
    assert "还没有动手" in r.error            # 说清楚：什么都还没改
    types = [e["type"] for e in agent.tasks.events(r.task_id)]
    assert "model.abandoned" in types and types[-1] == "task.stopped"
    assert check_sequence(agent.tasks.events(r.task_id)) == []


def test_stop_during_a_tool_then_resume_checks_first(settings):
    llm = MockLLM([call("slow_job", {})])
    agent = make_agent(settings, llm)
    slow_tool(agent, "slow_job", 5)
    t0 = time.time()
    r = agent.chat("做一件慢事", should_stop=stop_after(0.4))
    assert time.time() - t0 < 2.5
    assert r.status == STOPPED
    assert r.progress["unknown"] == ["slow_job"]
    assert "不确定有没有生效：slow_job" in r.error
    msgs = agent.tasks.checkpoint(r.task_id)["messages"]
    assert msgs[-1]["role"] == "tool" and msgs[-1]["content"].startswith(UNKNOWN_OUTCOME)
    ev = [e for e in agent.tasks.events(r.task_id) if e["type"] == "tool.finished"][-1]
    assert ev["data"]["ok"] is False and ev["data"]["unknown"] is True

    # 继续：模型先收到进度说明（不确定的先检查），而不是从头再做
    llm.script = [answer("检查过了，已经做好。"), PASS]
    noted = []
    agent.note_earlier = lambda: noted.append(1)       # 接着做完也要更新这次聊天的笔记（和 chat() 一样）
    r2 = agent.resume(r.task_id)
    assert r2.ok and r2.status == COMPLETED and noted == [1]
    note = llm.calls[-2][-1]
    assert note["role"] == "user" and note["content"].startswith("【继续】") and "slow_job" in note["content"]
    assert "先用只读的方式检查" in note["content"]
    assert agent.tasks.meta(r.task_id)["progress"] is None


# ---------------------------------------------------------------- 超时

def test_model_that_never_answers_times_out(settings):
    agent = make_agent(settings, SlowLLM([answer("太晚了")], seconds=5))
    agent.model_deadline = lambda: 0.5
    t0 = time.time()
    r = agent.chat("你好")
    assert time.time() - t0 < 2
    assert r.status == TIMED_OUT and TIMED_OUT in RESUMABLE and STATUS_TEXT[TIMED_OUT] == "超时"
    assert "没有任何动静" in r.error and "卡住" in r.error and "继续" in r.error and "设置 → 权限" in r.error
    assert summarize(agent.tasks.meta(r.task_id))["resumable"] is True


def test_stuck_tool_is_given_up_and_the_task_goes_on(settings, monkeypatch):
    monkeypatch.setattr(tools_mod, "TOOL_GRACE", 0)
    llm = MockLLM([call("stuck_write", {}, "c1"), call("stuck_read", {}, "c2"), answer("那一步卡住了，我检查后再说。"), PASS])
    agent = make_agent(settings, llm)
    slow_tool(agent, "stuck_write", 5, timeout=1)
    slow_tool(agent, "stuck_read", 5, read_only=True, timeout=1)
    t0 = time.time()
    r = agent.chat("做两件事")
    assert time.time() - t0 < 4.5
    assert r.ok and r.status == COMPLETED
    tool_msgs = [m["content"] for m in llm.calls[2] if m["role"] == "tool"]
    assert tool_msgs[0].startswith(UNKNOWN_OUTCOME) and "超过 1 秒" in tool_msgs[0]   # 可能已生效：不要直接重做
    assert tool_msgs[1].startswith("错误") and "只读" in tool_msgs[1]                   # 只读：可以放心重试
    abandoned = [e["data"]["name"] for e in agent.tasks.events(r.task_id) if e["type"] == "tool.abandoned"]
    assert abandoned == ["stuck_write", "stuck_read"]


def test_no_step_or_time_limit_by_default(tmp_path):
    """用户（2026-11-25）：任务不限时、不限步数，只要她还在做事就一直做。"""
    s = Settings()
    assert s.max_steps == 0 and not hasattr(s, "task_time_limit") and s.stall_timeout == 600
    work = tmp_path / "w"
    work.mkdir()
    s = Settings(working_dir=work, data_dir=tmp_path / "data", verify="off")
    script = [call("look", {"n": i}, cid=f"c{i}") for i in range(70)] + [answer("看完了")]
    agent = make_agent(s, MockLLM(script))
    agent.tools.register(Tool("look", "看一眼", {"type": "object", "properties": {"n": {"type": "integer"}}},
                              lambda n=0: f"第 {n} 页", read_only=True))
    r = agent.chat("一页一页看完")
    assert r.ok and r.answer == "看完了" and r.model_calls == 71         # 以前 60 步就停了


def test_spinning_in_place_is_stopped(settings):
    """一直用完全一样的参数做同一件事、结果也一样：算原地打转（卡住），停下；参数或结果在变就不算。"""
    settings.max_steps = 0
    settings.verify = "off"
    script = [call("check", {}, cid=f"c{i}") for i in range(20)] + [answer("好了")]
    agent = make_agent(settings, MockLLM(script))
    agent.tools.register(Tool("check", "看看好了没", {"type": "object", "properties": {}}, lambda: "还没好",
                              read_only=True))
    r = agent.chat("等它好")
    assert r.status == PAUSED and "原地打转" in r.error and r.model_calls == 6
    assert "task.spinning" in [e["type"] for e in agent.tasks.events(r.task_id)]
    # 结果在变（比如进度在涨）：她在等一件真的在进行的事，不算打转
    n = {"i": 0}

    def progress():
        n["i"] += 1
        return f"进度 {n['i'] * 10}%"
    agent = make_agent(settings, MockLLM(list(script)))
    agent.tools.register(Tool("check", "看看好了没", {"type": "object", "properties": {}}, progress, read_only=True))
    r = agent.chat("等它好")
    assert r.ok and r.answer == "好了"


def test_run_command_deadline_follows_its_own_timeout(settings):
    reg = ToolRegistry(settings)
    g = tools_mod.TOOL_GRACE
    assert reg.deadline("read_file", {}) == settings.tool_timeout + g
    assert reg.deadline("run_command", {"timeout": 300}) == 300 + g
    assert reg.deadline("run_command", {"timeout": 99999}) == 600 + g
    assert reg.deadline("run_command", {"timeout": "abc"}) == settings.tool_timeout + g


# ---------------------------------------------------------------- 出错时说清楚做到了哪一步

def test_model_error_midway_reports_what_was_done(settings):
    llm = BrokenLLM([
        call("update_plan", {"requirements": ["写报告", "跑测试"],
                             "steps": [{"text": "写 a.txt", "status": "done"}, {"text": "跑测试", "status": "pending"}]},
             "p1"),
        call("write_file", {"path": "a.txt", "content": "报告"}, "c1"),
        call("run_command", {"command": "pytest -q"}, "c2"),     # shell 默认关闭：没做成
    ])
    agent = make_agent(settings, llm)
    r = agent.chat("写报告并跑测试")
    assert r.status == FAILED and r.error.startswith("模型调用失败：")
    assert "计划里做完的：写 a.txt" in r.error and "计划里还没做的：跑测试" in r.error
    assert "已经做成的改动：写入文件 a.txt" in r.error
    assert "没做成的：运行命令 `pytest -q`" in r.error
    meta = agent.tasks.meta(r.task_id)
    assert meta["progress"]["done"] == ["写入文件 a.txt"]
    assert summarize(meta)["progress"]["failed"] == ["运行命令 `pytest -q`"]
    last = agent.tasks.events(r.task_id)[-1]
    assert last["type"] == "task.failed" and last["data"]["progress"]["steps_open"] == ["跑测试"]


def test_progress_keeps_the_latest_result_of_the_same_change():
    def tc(cid, name, args):
        import json
        return {"id": cid, "type": "function", "function": {"name": name, "arguments": json.dumps(args)}}
    msgs = [
        {"role": "assistant", "content": None, "tool_calls": [tc("1", "write_file", {"path": "a"})]},
        {"role": "tool", "tool_call_id": "1", "content": "错误：磁盘满了"},
        {"role": "assistant", "content": None, "tool_calls": [tc("2", "write_file", {"path": "a"}),
                                                                tc("3", "run_command", {"command": "make"}),
                                                                tc("4", "read_file", {"path": "a"})]},
        {"role": "tool", "tool_call_id": "2", "content": "已写入 a"},
        {"role": "tool", "tool_call_id": "3", "content": "[exit=2]\nmake: *** 错误"},
    ]
    p = collect(msgs, None, lambda n: n == "read_file", lambda n: False)
    assert p["done"] == ["写入文件 a"] and p["failed"] == ["运行命令 `make`"] and p["looked"] == 1
    assert "另外查看了 1 次" in report(p)


# ---------------------------------------------------------------- 部分成功

def test_partial_success_is_labelled_and_resume_only_fixes_the_rest(settings):
    llm = MockLLM([call("write_file", {"path": "a.txt", "content": "第一段"}),
                   answer("写好了"), FAIL,             # 检查发现问题 → 修正一次
                   answer("还是只写了第一段"), FAIL])   # 修正后仍有问题 → 部分完成
    agent = make_agent(settings, llm)
    r = agent.chat("写两段")
    assert r.status == PARTIAL and r.ok and r.answer == "还是只写了第一段"     # 回答照样给出
    assert r.verification["problems"] == ["少了第二段"] and r.progress is None
    meta = summarize(agent.tasks.meta(r.task_id))
    assert meta["status_text"] == "部分完成" and meta["resumable"] is True
    assert agent.tasks.events(r.task_id)[-1]["type"] == "task.partial"

    llm.script = [call("write_file", {"path": "a.txt", "content": "第一段\n第二段"}, "c9"), answer("两段都写好了"), PASS]
    r2 = agent.resume(r.task_id)
    assert r2.ok and r2.status == COMPLETED
    note = llm.calls[-3][-1]
    assert note["role"] == "user" and "少了第二段" in note["content"] and "已经做好的部分不要重做" in note["content"]
    # 和同一轮的修正提示一样：检查员的话先核实；做不到就如实说，改了上次的结论要说为什么（12-01 微店那次悄悄反过来）
    assert "先核实这些问题" in note["content"] and "如实说明原因" in note["content"] and "为什么" in note["content"]
    assert (settings.working_dir / "a.txt").read_text(encoding="utf-8") == "第一段\n第二段"
    assert agent.history[-2]["content"] == "（接着把上次没做好的部分补上）"
    assert check_sequence(agent.tasks.events(r.task_id)) == []


def test_stop_during_verification_still_gives_the_answer(settings):
    llm = SlowLLM([call("write_file", {"path": "a.txt", "content": "x"}), answer("写好了"), PASS], slow_at=2, seconds=5)
    agent = make_agent(settings, llm)
    flag = threading.Event()
    agent.progress = lambda _l: None
    steps = []

    def on_step(s):
        steps.append(s)
        if s.kind == "verifying":
            threading.Timer(0.3, flag.set).start()

    t0 = time.time()
    r = agent.chat("写 a.txt", on_step=on_step, should_stop=flag.is_set)
    assert time.time() - t0 < 2.5
    assert r.ok and r.answer == "写好了" and r.status == COMPLETED
    assert r.verification["verdict"] == "unsure" and "检查没做完" in r.verification["reason"]


# ---------------------------------------------------------------- 思考很久的模型（本机推理模型）

class LongThinker(MockLLM):
    """想很久（一直在吐思考过程），总时长远超“没动静”的时限，最后才回答。"""

    def __init__(self, script, seconds=1.5):
        super().__init__(script)
        self.seconds = seconds

    def chat(self, messages, tools=None, on_text=None, on_reasoning=None, on_alive=None):
        end = time.monotonic() + self.seconds
        while time.monotonic() < end:
            time.sleep(0.1)
            if on_reasoning is not None:
                on_reasoning("嗯，")
        return super().chat(messages, tools, on_text=on_text, on_alive=on_alive)


def test_model_still_thinking_is_not_cut_off_and_thinking_is_shown(settings):
    agent = make_agent(settings, LongThinker([answer("想好了")], seconds=1.5))
    agent.model_deadline = lambda: 0.5          # 连续 0.5 秒没动静才算卡住；它一直在想
    steps = []
    r = agent.chat("你好", on_step=steps.append)
    assert r.ok and r.answer == "想好了"
    kinds = [s.kind for s in steps]
    assert "reasoning" in kinds and kinds.index("reasoning_end") > max(i for i, k in enumerate(kinds) if k == "reasoning")
    shown = "".join(s.data["text"] for s in steps if s.kind == "reasoning")
    assert shown.startswith("嗯，嗯，") and "想好了" not in shown
    end = next(s for s in steps if s.kind == "reasoning_end")
    assert end.data["chars"] == len(shown)


def test_thinking_from_think_tags_and_reasoning_field_is_shown_not_answered(settings):
    llm = MockLLM([{"role": "assistant", "content": "<think>先算一下：1 公里 = 1000 米</think>\n\n1 公里是 1000 米。",
                    "reasoning": "用户问单位换算。"}])
    agent = make_agent(settings, llm)
    steps = []
    r = agent.chat("1 公里多少米", on_step=steps.append)
    assert r.answer == "1 公里是 1000 米。"
    shown = "".join(s.data["text"] for s in steps if s.kind == "reasoning")
    assert shown == "用户问单位换算。先算一下：1 公里 = 1000 米"


def test_stall_setting_is_how_long_silence_counts_as_stuck(settings):
    agent = make_agent(settings, MockLLM([answer("好")]))
    settings.stall_timeout = 1500
    assert agent.model_deadline() == 1500
    settings.stall_timeout = 10                                          # 太短：至少 3 分钟
    assert agent.model_deadline() == 180


def test_repair_prompt_is_not_from_him_and_lists_what_she_already_scheduled(settings):
    """12-01 云端：检查员判没做好，她改完的回答开头“你说得对，我跳过了…”（他没说过）；刚才那版里给他的二维码没了；
    那版用 promise_later 定的“14:50 回来看登录”还挂着，新回答却换了方向。修正提示要说清这些。"""
    llm = MockLLM([call("write_file", {"path": "qr.txt", "content": "二维码"}),
                   call("promise_later", {"what": "回来看他扫码登录了没有", "in_minutes": 30}, "c2"),
                   call("set_reminder", {"what": "提醒他扫码", "in_minutes": 60}, "c3"),
                   call("cancel_reminder", {"id": "r1"}, "c4"),
                   answer("二维码给你，扫一下，两点五十我回来看登录成没成。"), FAIL,
                   answer("这条路缺的是流量，你手上有能发内容的号吗？"), PASS])
    agent = make_agent(settings, llm)
    r = agent.chat("方案能不能走通？")
    assert r.ok and r.answer.startswith("这条路缺的是流量")
    note = next(m["content"] for m in reversed(llm.calls[-2]) if m["role"] == "user")
    assert note.startswith("（这条不是他发的") and "他没说过" in note and "替换掉它" in note
    assert "二维码" in note                                                   # 刚才那版里他还需要的要照样写上
    assert "[l1] " in note and "cancel_later" in note                          # 挂着的那件：还打算就说到，不打算就取消
    assert "[r1]" not in note                                                  # 已经取消了的不列


def test_repair_prompt_without_anything_scheduled_has_no_list(settings):
    llm = MockLLM([call("write_file", {"path": "a.txt", "content": "第一段"}),
                   answer("写好了"), FAIL, answer("两段都写了"), PASS])
    agent = make_agent(settings, llm)
    agent.chat("写两段")
    note = next(m["content"] for m in reversed(llm.calls[-2]) if m["role"] == "user")
    assert "少了第二段" in note and "这个任务里你已经定了" not in note

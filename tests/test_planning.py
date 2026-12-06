"""任务计划与自我提醒（P2）自测：计划工具、按证据改计划、没做完的步骤提醒一次、
反复调用/连续失败/步数快用完的提醒、检查员拿到要求清单、继续任务时接着用计划、关掉计划时和以前一样。
不需要 API Key、不联网。"""
from __future__ import annotations

import dataclasses
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from yuandai.agent import WORKFLOW_BASIC, WORKFLOW_PLANNING, Agent
from yuandai.config import Settings
from yuandai.evals import runtime_fingerprint
from yuandai.memory import FileMemoryService
from yuandai.models import MockLLM
from yuandai.planning import DONE, DROPPED, IN_PROGRESS, PENDING, LoopWatch, Plan
from yuandai.tasks import COMPLETED, STOPPED
from yuandai.tools import ToolRegistry

PASS = {"role": "assistant", "content": '{"verdict": "pass", "reason": "有证据", "problems": []}'}


@pytest.fixture
def settings(tmp_path):
    work = tmp_path / "work"
    work.mkdir()
    return Settings(working_dir=work, data_dir=tmp_path / "data", max_steps=12)


def make_agent(settings, script):
    llm = MockLLM(script)
    agent = Agent(settings, llm, ToolRegistry(settings), FileMemoryService(settings.memory_file))
    agent.progress = lambda _l: None
    return agent, llm


def call(name, args, cid="c1", content=""):
    return {"role": "assistant", "content": content, "tool_calls": [{"id": cid, "name": name, "arguments": args}]}


def answer(text):
    return {"role": "assistant", "content": text, "tool_calls": []}


def plan_call(steps, cid="p1", **extra):
    return call("update_plan", {"steps": [{"text": t, "status": s} for t, s in steps], **extra}, cid)


def tool_names(llm_tools):
    return [t["function"]["name"] for t in llm_tools]


# ---------------------------------------------------------------- 计划本身

def test_plan_update_validates_and_keeps_what_was_not_given():
    p = Plan()
    assert p.update(steps=[]).startswith("错误")                     # 空计划
    assert p.update(steps="读文件").startswith("错误")                # 不是列表
    assert "第 1 个步骤没有 text" in p.update(steps=[{"status": "pending"}])
    assert "不认识" in p.update(steps=[{"text": "读", "status": "maybe"}])
    assert p.version == 0 and p.empty()

    out = p.update(requirements=["只改 port", "  其他不动 "], steps=["读 config.json", {"text": "改 port", "status": "完成"}],
                   reason="开始")
    assert out.startswith("计划已更新（第 1 版）") and "1. 只改 port" in out and "[完成] 改 port" in out
    assert p.requirements == ["只改 port", "其他不动"]
    assert [s["status"] for s in p.steps] == [PENDING, DONE]
    # 没给 requirements：保持原样；状态别名都认
    p.update(steps=[{"text": "a", "status": "completed"}, {"text": "b", "status": "doing"},
                    {"text": "c", "status": "skipped"}, {"text": "d", "status": "todo"}])
    assert p.requirements == ["只改 port", "其他不动"] and p.version == 2
    assert [s["status"] for s in p.steps] == [DONE, IN_PROGRESS, DROPPED, PENDING]
    assert [s["text"] for s in p.open_steps()] == ["b", "d"]
    # 存取
    again = Plan.from_dict(p.to_dict())
    assert again.to_dict() == p.to_dict()
    assert Plan.from_dict(None).empty() and Plan.from_dict({"steps": [{"text": "x", "status": "??"}]}).steps[0]["status"] == PENDING
    # 太长的截短，太多的只留 20 条
    p.update(steps=["x" * 500] * 30)
    assert len(p.steps) == 20 and len(p.steps[0]["text"]) == 200


def test_loop_watch_hints():
    w = LoopWatch()
    assert w.after_tool("read_file", {"path": "a"}, "1") == ""
    assert w.after_tool("read_file", {"path": "a"}, "1") == ""
    assert "第 3 次" in w.after_tool("read_file", {"path": "a"}, "1")
    assert w.after_tool("read_file", {"path": "b"}, "1") == ""       # 参数不同不算重复
    for page in ("首页", "订单页", "商品页"):                             # 参数一样、结果不一样（点一下再看页面）：不算重复
        assert w.after_tool("browser__browser_snapshot", {}, page) == ""
    assert w.after_tool("update_plan", {"steps": []}, "x") == ""     # 计划工具本身不提醒
    assert w.after_tool("read_file", {"path": "x"}, "错误：没有") == ""
    assert "第 2 次报同样的错" in w.after_tool("read_file", {"path": "y"}, "错误：没有")   # 同样的错第二次：先找原因
    assert "连续 3 次" in w.after_tool("read_file", {"path": "z"}, "错误：没有")
    assert "连续" not in w.after_tool("read_file", {"path": "w"}, "错误：没有")  # 只提醒一次（到 3 次那一下）
    assert w.after_tool("read_file", {"path": "ok"}, "好") == "" and w.fail_streak == 0
    assert w.budget_hint(6, 10) == "" and "还能再走 3 轮" in w.budget_hint(7, 10) and w.budget_hint(7, 10) == ""
    assert LoopWatch().budget_hint(3, 6) == ""                       # 最大步数太小不提醒


# ---------------------------------------------------------------- 接进 Agent

def test_plan_tool_prompt_and_events(settings):
    (settings.working_dir / "a.txt").write_text("内容", encoding="utf-8")
    agent, llm = make_agent(settings, [
        plan_call([("读 a.txt", "in_progress"), ("回答", "pending")], requirements=["说出 a.txt 的内容"]),
        call("read_file", {"path": "a.txt"}, "c2"),
        plan_call([("读 a.txt", "done"), ("回答", "done")], "p2", reason="读到了"),
        answer("a.txt 的内容是：内容"),
        PASS,
    ])
    seen_tools = []
    orig = llm.chat
    llm.chat = lambda messages, tools=None: (seen_tools.append(tools), orig(messages, tools))[1]
    steps = []
    r = agent.chat("a.txt 里写了什么？", on_step=steps.append)
    assert r.ok and r.status == COMPLETED and r.answer == "a.txt 的内容是：内容"
    assert "update_plan" in tool_names(seen_tools[0])
    system = llm.calls[0][0]["content"]
    # 没开“允许运行命令”：怎么跑命令那段不带（其余一字不差）
    import re as _re
    planning = _re.sub(r"\n- 要跑好几分钟以上的命令.*?再看结果。", "", WORKFLOW_PLANNING, count=1, flags=_re.S)
    assert planning != WORKFLOW_PLANNING and "start_command" not in system
    assert planning in system and WORKFLOW_BASIC not in system and "{workflow}" not in system
    plans = [s.data for s in steps if s.kind == "plan"]
    assert len(plans) == 2 and plans[0]["version"] == 1 and plans[1]["reason"] == "读到了"
    assert plans[1]["requirements"] == ["说出 a.txt 的内容"]               # 第二次没写 requirements，沿用
    meta = agent.tasks.meta(r.task_id)
    assert meta["plan"]["version"] == 2 and all(s["status"] == DONE for s in meta["plan"]["steps"])
    types = [e["type"] for e in agent.tasks.events(r.task_id)]
    assert types.count("plan.updated") == 2 and "plan.unfinished" not in types
    # 计划工具不需要检查员复核，但用过 read_file 要——检查员看到了她列的要求清单
    review = llm.calls[-1][1]["content"]
    assert "要求清单" in review and "1. 说出 a.txt 的内容" in review
    assert r.verify_calls == 1


def test_only_planning_does_not_trigger_verifier(settings):
    agent, llm = make_agent(settings, [plan_call([("想一想", "done")]), answer("好的")])
    r = agent.chat("帮我想想")
    assert r.ok and r.verification is None and r.verify_calls == 0


def test_unfinished_steps_get_one_reminder(settings):
    agent, llm = make_agent(settings, [
        plan_call([("读 todo", "done"), ("写 plan.md", "pending")]),
        answer("做完了"),                                         # 计划里还有没做的 → 提醒一次
        plan_call([("读 todo", "done"), ("写 plan.md", "dropped")], "p2", reason="用户没给 todo"),
        answer("没找到 todo，所以没写 plan.md"),
    ])
    steps = []
    r = agent.chat("整理 todo 到 plan.md", on_step=steps.append)
    assert r.ok and r.answer == "没找到 todo，所以没写 plan.md"
    reminder = llm.calls[2][-1]
    assert reminder["role"] == "user" and "【计划里还有没做完的步骤】" in reminder["content"]
    assert "[待做] 写 plan.md" in reminder["content"] and "读 todo" not in reminder["content"]
    assert reminder["content"].startswith("（这条不是他发的") and "替换掉它" in reminder["content"]
    assert llm.calls[2][-2] == {"role": "assistant", "content": "做完了"}
    assert [s.data["content"] for s in steps if s.kind == "thought"] == ["做完了"]
    assert "plan.unfinished" in [e["type"] for e in agent.tasks.events(r.task_id)]

    # 只提醒一次：再交还是没做完，就按她的回答结束（不无限循环）
    agent2, llm2 = make_agent(settings, [plan_call([("a", "pending")]), answer("先这样"), answer("还是先这样")])
    r2 = agent2.chat("做 a")
    assert r2.ok and r2.answer == "还是先这样" and len(llm2.calls) == 3


def test_repeat_and_failure_hints_are_appended_to_tool_results(settings):
    (settings.working_dir / "a.txt").write_text("1", encoding="utf-8")
    agent, llm = make_agent(settings, [
        call("read_file", {"path": "a.txt"}, "c1"),
        call("read_file", {"path": "a.txt"}, "c2"),
        call("read_file", {"path": "a.txt"}, "c3"),
        call("read_file", {"path": "x1"}, "c4"),
        call("read_file", {"path": "x2"}, "c5"),
        call("read_file", {"path": "x3"}, "c6"),
        answer("a.txt 是 1，其他文件不存在"),
        PASS,
    ])
    r = agent.chat("读一下")
    assert r.ok
    tools = [m for m in llm.calls[6] if m["role"] == "tool"]
    assert "【提醒】" not in tools[1]["content"]
    assert "第 3 次用完全一样的参数调用 read_file" in tools[2]["content"]
    assert tools[2]["content"].startswith("    1│ 1")               # 原来的结果还在，提醒附在后面
    assert "连续 3 次工具调用失败" in tools[5]["content"] and "连续" not in tools[4]["content"]
    assert "第 2 次报同样的错" in tools[4]["content"]               # 同样的错第二次：先找原因（12-06）
    hints = [e for e in agent.tasks.events(r.task_id) if e["type"] == "loop.hint"]
    assert len(hints) == 3


def test_budget_hint_near_max_steps(settings):
    settings.max_steps = 10
    (settings.working_dir / "a.txt").write_text("1", encoding="utf-8")
    script = [call("read_file", {"path": "a.txt", "start_line": i + 1}, f"c{i}") for i in range(7)]
    agent, llm = make_agent(settings, script + [answer("好了"), PASS])
    r = agent.chat("慢慢读")
    assert r.ok
    tools = [m for m in llm.calls[7] if m["role"] == "tool"]
    assert "还能再走 3 轮" in tools[6]["content"] and all("还能再走" not in t["content"] for t in tools[:6])


def test_resume_keeps_the_plan(settings):
    agent, llm = make_agent(settings, [plan_call([("读 a", "done"), ("写 b", "pending")])])
    flags = {"n": 0}

    def stop_after_first():
        flags["n"] += 1
        return flags["n"] > 1

    r = agent.chat("读 a 写 b", should_stop=stop_after_first)
    assert r.status == STOPPED
    llm.script = [plan_call([("读 a", "done"), ("写 b", "done")], "p2"), answer("都做完了")]
    steps = []
    r2 = agent.resume(r.task_id, on_step=steps.append)
    assert r2.ok and r2.answer == "都做完了"
    assert steps[1].kind == "plan" and steps[1].data["steps"][1]["status"] == PENDING   # 继续时先把计划显示出来
    assert agent.tasks.meta(r.task_id)["plan"]["version"] == 2


def test_planning_off_is_the_old_behaviour(settings):
    s = dataclasses.replace(settings, planning=False)
    (s.working_dir / "a.txt").write_text("1", encoding="utf-8")
    agent, llm = make_agent(s, [call("read_file", {"path": "a.txt"}, f"c{i}") for i in range(3)]
                            + [call("update_plan", {"steps": [{"text": "a", "status": "pending"}]}, "p"),
                               answer("好"), PASS])
    seen = []
    orig = llm.chat
    llm.chat = lambda messages, tools=None: (seen.append(tools), orig(messages, tools))[1]
    r = agent.chat("读三遍")
    assert r.ok and r.answer == "好"
    assert "update_plan" not in tool_names(seen[0])
    system = llm.calls[0][0]["content"]
    assert WORKFLOW_BASIC in system and WORKFLOW_PLANNING not in system
    tools = [m for m in llm.calls[4] if m["role"] == "tool"]
    assert all("【提醒】" not in t["content"] for t in tools)
    assert tools[3]["content"].startswith("错误：未知工具 update_plan")
    assert runtime_fingerprint([], planning=False).endswith("-noplan")
    assert runtime_fingerprint([]) != runtime_fingerprint([], planning=False).removesuffix("-noplan")


# ---------------------------------------------------------------- 验收（2026-12-03：他要“像 Antigravity 那样自动测试、反复验证”）

def test_checks_must_be_seen_before_they_pass_and_go_stale_after_changes(tmp_path):
    from yuandai.planning import CHECK_CANT, CHECK_FAIL, CHECK_PASS
    p = Plan()
    assert p.record(1, "pass", "看到了 OK").startswith("错误：还没有验收条件")
    assert "验收条件：" in p.update(steps=[{"text": "写", "status": PENDING}],
                                checks=[{"what": "out.txt 里有 OK", "how": "read_file"}, "页面出现 3 个商品"])
    assert [c["status"] for c in p.checks] == ["pending", "pending"] and p.check_summary()["unverified"] == 2
    assert p.record(1, "pass", "看到了 OK").startswith("错误：写下这条验收条件以后还没用工具看过")   # 写下就记过了：不行
    p.saw("write_file", read_only=False)
    assert p.record(1, "pass", "看到了 OK").startswith("错误：上一次改动以后还没用工具看过")     # 改完没看：不行
    p.saw("read_file", read_only=False, ok=False)                                       # 出错的不算看过
    assert p.record(1, "pass", "看到了 OK").startswith("错误")
    p.saw("read_file", read_only=True)
    assert p.record(1, "pass", "OK").startswith("错误：evidence")                      # 证据太短
    assert p.record(3, "pass", "看到了 OK 两个字").startswith("错误：只有 2 条")
    assert p.record(1, "maybe", "看到了 OK 两个字").startswith("错误：result")
    assert p.record(1, "过了", "文件第一行是 OK").startswith("记下了：第 1 条过了") and p.checks[0]["status"] == CHECK_PASS
    assert p.record(2, "fail", "页面上只有 2 个商品").endswith("还有 1 条要验。")
    assert [c["text"] for c in p.open_checks()] == ["页面出现 3 个商品"]
    p.saw("run_command", read_only=False)                  # 跑命令算“看”，不让过了的变成要重验
    assert not p.checks[0].get("stale")
    p.saw("browser_click", read_only=False)                # 又改了：过了的要重新验
    assert p.checks[0]["stale"] and len(p.open_checks()) == 2 and p.check_summary() == {
        "total": 2, "passed": 0, "failed": 1, "cant": 0, "unverified": 1}
    assert "过了，但之后又改过，要重新验" in p.render()
    p.saw("browser_take_screenshot", read_only=True)
    # 浏览器的动作：结果里附着点完以后的页面要点，这一下也算看过（不用再另截图）；服务没声明只读的看页面工具也算看
    q = Plan()
    q.update(checks=["页面上出现“已保存”"])
    q.saw("pw__browser_click", read_only=False, shows_after=True)
    assert q.record(1, "pass", "页面要点里有“已保存”").startswith("记下了")
    q.saw("pw__browser_type", read_only=False)
    assert q.checks[0]["stale"]
    q.saw("pw__browser_snapshot", read_only=False)
    assert q.record(1, "pass", "快照里还是“已保存”").startswith("记下了") and q.changes == 2
    media = tmp_path / "media"
    media.mkdir()
    (media / "mcp-20261203-220000-abcdef.png").write_bytes(b"png")
    out = p.record(2, "pass", "页面上 3 个商品：A、B、C", image="mcp-20261203-220000-abcdef.png", media_dir=media)
    assert out.startswith("记下了") and p.checks[1]["image"] == "mcp-20261203-220000-abcdef.png"
    assert "找不到，没附上" in p.record(1, "pass", "文件第一行还是 OK", image="nope.png", media_dir=media)
    assert p.checks[0]["image"] == "" and p.open_checks() == []
    # 改写验收条件：原样留着的结果也留着，新写的从“还没验”开始，写下以后要再看过才能记过了
    p.update(checks=[{"what": "out.txt 里有 OK"}, {"what": "价格和表格一致"}])
    assert [c["status"] for c in p.checks] == [CHECK_PASS, "pending"]
    assert p.record(2, "pass", "价格都对得上").startswith("错误：写下这条验收条件以后")
    assert p.record(2, "cant", "表格在他电脑上，我打不开").startswith("记下了") and p.checks[1]["status"] == CHECK_CANT
    assert p.open_checks() == []                          # 验不了的不再追着问（她说了为什么）
    back = Plan.from_dict(p.to_dict())
    assert [(c["text"], c["status"]) for c in back.checks] == [(c["text"], c["status"]) for c in p.checks]
    assert CHECK_FAIL == "fail"


def test_she_verifies_before_handing_in_and_he_gets_an_acceptance_list(settings):
    """动手前写验收条件 → 改 → 交差前程序让她真去验（没看就记“过了”被拦下）→ 记下 → 交差附验收单。"""
    agent, llm = make_agent(settings, [
        plan_call([("写 out.txt", "in_progress")], checks=[{"what": "out.txt 里是 OK", "how": "read_file"}]),
        call("write_file", {"path": "out.txt", "content": "OK"}, "c2"),
        plan_call([("写 out.txt", "done")], "p2"),
        answer("写好了"),                                                     # → 交差前先验收
        call("record_check", {"index": 1, "result": "pass", "evidence": "写进去的是 OK"}, "k1"),   # 没看：拦下
        call("read_file", {"path": "out.txt"}, "c3"),
        call("record_check", {"index": 1, "result": "pass", "evidence": "out.txt 内容是 OK"}, "k2"),
        answer("out.txt 写好了，内容是 OK"),
        PASS,
    ])
    steps = []
    r = agent.chat("在 out.txt 里写 OK", on_step=steps.append)
    assert r.ok and r.status == COMPLETED and r.answer == "out.txt 写好了，内容是 OK"
    ask = llm.calls[4][-1]["content"]
    assert "【交差前先验收】你定的验收条件：" in ask and "1. [还没验] out.txt 里是 OK（怎么看：read_file）" in ask
    assert llm.calls[5][-1]["content"].startswith("错误：上一次改动以后还没用工具看过")
    assert r.checks == [{"text": "out.txt 里是 OK", "status": "pass", "evidence": "out.txt 内容是 OK"}]
    assert agent.history[-1]["checks"] == r.checks                          # 重新打开聊天也看得到
    assert [s.data for s in steps if s.kind == "checks"] == [{"checks": r.checks}]
    assert [s.data["n"] for s in steps if s.kind == "checking"] == [1]
    events = agent.tasks.events(r.task_id)
    types = [e["type"] for e in events]
    assert types.count("checks.asked") == 1 and types.count("check.recorded") == 1
    done = [e for e in events if e["type"] == "task.completed"][-1]["data"]
    assert done["checks"] == {"total": 1, "passed": 1, "failed": 0, "cant": 0, "unverified": 0}
    review = llm.calls[-1][1]["content"]
    assert "record_check" in review and "out.txt 内容是 OK" in review          # 检查员拿她记的对照工具记录
    assert agent.tasks.meta(r.task_id)["plan"]["checks"][0]["status"] == "pass"


def test_failed_check_means_fix_and_verify_again_but_not_forever(settings):
    agent, llm = make_agent(settings, [
        plan_call([("写", "done")], checks=["out.txt 里是 OK"]),
        call("write_file", {"path": "out.txt", "content": "0K"}, "c2"),
        answer("好了"),                                                       # 第 1 次让她验
        call("read_file", {"path": "out.txt"}, "c3"),
        call("record_check", {"index": 1, "result": "fail", "evidence": "写成了 0K（数字零）"}, "k1"),
        call("edit_file", {"path": "out.txt", "old_text": "0K", "new_text": "OK"}, "c4"),
        answer("改好了"),                                                     # 第 2 次：没过的要再验
        answer("应该好了"),                                                   # 第 3 次（最后一次）
        answer("我没再看，先这样"),                                            # 问满 3 次：按现在的样子交差
        PASS,
    ])
    steps = []
    r = agent.chat("在 out.txt 里写 OK", on_step=steps.append)
    assert r.ok and r.answer == "我没再看，先这样"
    asks = [m[-1]["content"] for m in llm.calls if m[-1]["role"] == "user" and "【交差前先验收】" in m[-1]["content"]]
    assert len(asks) == 3 and "第 2 次提醒，最多 3 次" in asks[1] and "1. [没过] out.txt 里是 OK" in asks[1]
    assert r.checks == [{"text": "out.txt 里是 OK", "status": "fail", "evidence": "写成了 0K（数字零）"}]
    assert [s.data["n"] for s in steps if s.kind == "checking"] == [1, 2, 3]
    assert (settings.working_dir / "out.txt").read_text(encoding="utf-8") == "OK"


def test_changing_things_without_checks_gets_asked_once_and_quick_answers_do_not(settings):
    agent, llm = make_agent(settings, [
        call("write_file", {"path": "a.txt", "content": "1"}, "c1"),
        call("write_file", {"path": "b.txt", "content": "2"}, "c2"),
        answer("两个都写好了"),                                               # 改了 2 次、没写验收条件 → 让她补上
        answer("两个都写好了"),                                               # 没补：不再追着问
        PASS,
    ])
    r = agent.chat("写 a.txt 和 b.txt")
    assert r.ok and r.checks == []
    asks = [m[-1]["content"] for m in llm.calls if m[-1]["role"] == "user" and "【交差前先验收】" in m[-1]["content"]]
    assert len(asks) == 1 and "还没写验收条件" in asks[0] and "update_plan 的 checks" in asks[0]
    # 只读了一下就回答：不用验收
    (settings.working_dir / "c.txt").write_text("x", encoding="utf-8")
    agent2, llm2 = make_agent(settings, [call("read_file", {"path": "c.txt"}), answer("是 x"), PASS])
    assert agent2.chat("c.txt 里是什么").answer == "是 x" and len(llm2.calls) == 3
    # 修程序的她（acceptance 关掉）：有自己的验收（跑全部测试），不另外问
    agent3, llm3 = make_agent(settings, [
        plan_call([("写", "done")], checks=["a.txt 里是 1"]),
        call("write_file", {"path": "a.txt", "content": "1"}, "c1"), answer("好了"), PASS])
    agent3.acceptance = False
    assert agent3.chat("写 a.txt").answer == "好了" and len(llm3.calls) == 4


# ---------------------------------------------------------------- 真跑一遍（tryout.py，他选的第 4 项）

def test_tryout_finds_how_each_project_is_tried(tmp_path):
    from yuandai import tryout
    top = tmp_path
    # Python 项目，有 pytest
    (top / "calc").mkdir()
    (top / "calc" / "pytest.ini").write_text("[pytest]\n", encoding="utf-8")
    (top / "calc" / "calc.py").write_text("def add(a, b):\n    return a + b\n", encoding="utf-8")
    w = tryout.ways([top / "calc" / "calc.py"], top)
    assert w == [{"text": "项目自带的测试 / 检查跑一遍，全过（在 calc 里）", "how": "`python -m pytest -q`（在 calc 里）",
                  "need": "run", "keys": ["pytest"]}]
    # 项目里的临时脚本（tmp 文件夹里、tmp_ 开头）不为它跑整个项目的测试：只跑它自己；做完删掉了的不用跑
    (top / "calc" / "tmp").mkdir()
    (top / "calc" / "tmp" / "push.py").write_text("print(1)\n", encoding="utf-8")
    (top / "calc" / "tmp_fix.py").write_text("print(1)\n", encoding="utf-8")
    w = tryout.ways([top / "calc" / "tmp" / "push.py", top / "calc" / "tmp_fix.py", top / "calc" / "gone.py"], top)
    assert [x["text"] for x in w] == ["改的代码真跑过一次，输出对（在 calc/tmp 里）", "改的代码真跑过一次，输出对（在 calc 里）"]
    assert w[0]["keys"] == ["push.py"] and "pytest" not in w[1]["how"]
    # 被项目 .gitignore 掉的（远黛代码仓库里的 data\\ventures\\…）也不算项目代码
    import shutil
    import subprocess
    if shutil.which("git"):
        subprocess.run(["git", "init", "-q"], cwd=top / "calc", check=True)
        (top / "calc" / ".gitignore").write_text("data/\n", encoding="utf-8")
        (top / "calc" / "data" / "v4").mkdir(parents=True)
        (top / "calc" / "data" / "v4" / "cache.py").write_text("print(1)\n", encoding="utf-8")
        assert tryout.ways([top / "calc" / "data" / "v4" / "cache.py"], top)[0]["keys"] == ["cache.py"]
        assert tryout.ways([top / "calc" / "calc.py"], top)[0]["keys"] == ["pytest"]
    # 前端项目：npm test 是默认的“没有测试”不算；有 build、有 dev → 跑构建 + 起来在浏览器里点一遍
    (top / "web" / "src").mkdir(parents=True)
    (top / "web" / "package.json").write_text(json.dumps({"scripts": {
        "test": "echo \"Error: no test specified\" && exit 1", "build": "vite build", "dev": "vite"}}), encoding="utf-8")
    for name in ("App.jsx", "app.css"):
        (top / "web" / "src" / name).write_text("x", encoding="utf-8")
    w = tryout.ways([top / "web" / "src" / "App.jsx", top / "web" / "src" / "app.css"], top)
    assert [x["need"] for x in w] == ["run", "browser"]
    assert w[0]["how"].startswith("`npm run build`") and "start_command `npm run dev`（在 web 里）" in w[1]["how"]
    # 单个网页、单个脚本，没有项目、没有测试
    (top / "page.html").write_text("<button>点我</button>", encoding="utf-8")
    (top / "tool.py").write_text("if __name__ == '__main__':\n    print(1)\n", encoding="utf-8")
    w = tryout.ways([top / "page.html", top / "tool.py"], top, can_run=False, has_browser=False)
    assert w[0]["text"] == "改的代码真跑过一次，输出对" and "python tool.py" in w[0]["how"] and "没开“允许运行命令”" in w[0]["how"]
    assert w[1]["need"] == "" and (top / "page.html").resolve().as_uri() in w[1]["how"] and "没有浏览器工具" in w[1]["how"]
    # 文档不用跑；改的哪个文件、命令跑没跑成
    assert tryout.ways([top / "notes.md", top / "a.docx"], top) == []
    assert tryout.changed_file("write_file", {"path": "x.md"}, top) is None
    assert tryout.changed_file("edit_file", {"path": "calc/calc.py"}, top) == (top / "calc" / "calc.py").resolve()
    assert tryout.ran("run_command", {"command": "npm test"}, "[exit=1]\nFAIL") == {"command": "npm test", "exit": 1}
    assert tryout.ran("run_command", {"command": "npm test"}, "错误：配置中已关闭 shell 命令执行") is None
    assert tryout.ran("check_command", {"job_id": "j1"}, "还在跑\n最新输出…") is None
    assert tryout.is_browser("pw__browser_navigate") and not tryout.is_browser("read_file")


def test_tryout_checks_need_a_real_run_or_a_real_browser_after_the_last_code_change(tmp_path):
    p = Plan()
    p.saw("write_file", read_only=False)
    p.track("write_file", {"path": "a.py"}, "已写入", True, tmp_path)
    p.saw("run_command", read_only=False)                                  # 改完以后跑过一次（程序加条件之前）
    p.track("run_command", {"command": "python -m pytest -q"}, "[exit=0]\n3 passed", True, tmp_path)
    assert p.add_ways([{"text": "测试全过", "how": "`python -m pytest -q`", "need": "run"},
                       {"text": "浏览器点一遍", "how": "打开 index.html", "need": "browser"}]) == 2
    assert p.add_ways([{"text": "测试全过", "how": "`python -m pytest -q`", "need": "run"}]) == 0     # 不重复加
    assert "1. [还没验] 【真跑一遍】测试全过" in p.render()
    # 改完以后已经跑过的：不用为了程序刚加的条件再跑；验收单上附着跑了什么、退出码几
    assert p.record(1, "pass", "3 passed").startswith("记下了")
    assert p.checks[0]["ran"] == {"command": "python -m pytest -q", "exit": 0}
    assert p.record(2, "pass", "页面上按钮都在").startswith("错误：这条要在浏览器里真打开")
    # 又改了代码：只读一下文件不算跑过
    p.saw("edit_file", read_only=False)
    p.track("edit_file", {"path": "a.py"}, "已修改", True, tmp_path)
    p.saw("read_file", read_only=True)
    p.track("read_file", {"path": "a.py"}, "…", True, tmp_path)
    assert p.record(1, "pass", "代码看着没问题").startswith("错误：这条要真跑一遍")
    p.saw("pw__browser_navigate", read_only=False, shows_after=True)
    p.track("pw__browser_navigate", {"url": "file:///index.html"}, "### 页面要点", True, tmp_path)
    assert p.record(2, "pass", "按钮“提交”在，控制台没报错").startswith("记下了")
    # 她自己写了同一个命令的验收条件：程序不再重复加
    q = Plan()
    q.update(checks=[{"what": "pytest 全过", "how": "跑 pytest"}])
    assert q.add_ways([{"text": "项目自带的测试跑一遍", "how": "`python -m pytest -q`", "need": "run"}]) == 0
    # 改完以后她自己已经跑过了（命令里有 keys）：程序直接记过了；跑了但报错的，留着让她改
    s = Plan()
    for name, args, res in [("write_file", {"path": "a.py"}, "已写入"), ("write_file", {"path": "b.py"}, "已写入"),
                            ("run_command", {"command": "python a.py"}, "[exit=0]\nok"),
                            ("run_command", {"command": "python b.py"}, "[exit=1]\nTraceback")]:
        s.saw(name, read_only=False)
        s.track(name, args, res, True, tmp_path)
    s.add_ways([{"text": "a 跑过", "how": "python a.py", "need": "run", "keys": ["a.py"]},
                {"text": "b 跑过", "how": "python b.py", "need": "run", "keys": ["b.py"]}])
    assert s.checks[0]["status"] == "pass" and s.checks[0]["ran"] == {"command": "python a.py", "exit": 0}
    assert s.checks[0]["evidence"] == "程序看到：改完以后跑了 python a.py，退出码 0"
    assert s.checks[1]["status"] == "pending" and [c["text"] for c in s.open_checks()] == ["b 跑过"]
    # 存下来、读回来还在
    r = Plan.from_dict(p.to_dict())
    assert r.checks[0]["auto"] and r.checks[1]["need"] == "browser" and r.checks[0].get("ran") == p.checks[0].get("ran")


def test_changing_code_gets_a_real_run_before_handing_in(settings):
    """改了项目里的代码 → 交差前程序加上“项目自带的测试跑一遍” → 读代码记“过了”被拦下 → 真跑 → 验收单附命令和退出码。"""
    settings = dataclasses.replace(settings, allow_shell=True)
    work = settings.working_dir
    (work / "pytest.ini").write_text("[pytest]\n", encoding="utf-8")
    cmd = f'"{sys.executable}" -c "print(\'2 passed\')"'
    agent, llm = make_agent(settings, [
        call("write_file", {"path": "calc.py", "content": "def add(a, b):\n    return a + b\n"}, "c1"),
        answer("写好了"),                                                     # → 程序加上“真跑一遍”，让她验
        call("read_file", {"path": "calc.py"}, "c2"),
        call("record_check", {"index": 1, "result": "pass", "evidence": "代码里 return a + b"}, "k1"),   # 没跑：拦下
        call("run_command", {"command": cmd}, "c3"),
        call("record_check", {"index": 1, "result": "pass", "evidence": "输出 2 passed"}, "k2"),
        answer("calc.py 写好了，测试跑过了"),
        PASS,
    ])
    r = agent.chat("写个 add 函数")
    assert r.ok and r.answer == "calc.py 写好了，测试跑过了"
    ask = llm.calls[2][-1]["content"]
    assert "【交差前先验收】" in ask and "【真跑一遍】项目自带的测试 / 检查跑一遍，全过" in ask and "`python -m pytest -q`" in ask
    assert llm.calls[4][-1]["content"].startswith("错误：这条要真跑一遍")
    assert r.checks == [{"text": "项目自带的测试 / 检查跑一遍，全过", "status": "pass", "evidence": "输出 2 passed",
                         "auto": True, "ran": {"command": " ".join(cmd.split()), "exit": 0}}]
    # 写了个脚本、改完自己就跑了（她多半这样干活）：程序直接记过了，不多问一轮，验收单上照样有
    (work / "pytest.ini").unlink()
    agent3, llm3 = make_agent(settings, [
        call("write_file", {"path": "hello.py", "content": "print('hi')\n"}, "c1"),
        call("run_command", {"command": f'"{sys.executable}" hello.py'}, "c2"),
        answer("跑出来是 hi"), PASS])
    r3 = agent3.chat("写个打招呼的脚本跑一下")
    assert r3.answer == "跑出来是 hi" and len(llm3.calls) == 4
    assert r3.checks[0]["status"] == "pass" and r3.checks[0]["ran"]["exit"] == 0 and r3.checks[0]["auto"]
    done = [e for e in agent3.tasks.events(r3.task_id) if e["type"] == "task.completed"][-1]["data"]
    assert done["checks"]["tried"] == 1 and done["checks"]["tried_passed"] == 1 and done["checks"]["tried_by_herself"] == 1
    # 只改了文档：不加“真跑一遍”
    agent2, llm2 = make_agent(settings, [call("write_file", {"path": "notes.md", "content": "x"}), answer("好了"), PASS])
    assert agent2.chat("记一下").answer == "好了" and len(llm2.calls) == 3

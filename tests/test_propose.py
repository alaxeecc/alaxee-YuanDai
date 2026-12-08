"""主动提议的历史和去重（propose.py，P1 Proposal 规矩 12-08）：
拒绝过的不再提（除非写清这次变了什么）、提了没答复的不重复提、回执附最近拒绝的几件帮她对换个说法。"""
from __future__ import annotations

import time

from yuandai import propose as pp
from yuandai.config import Settings
from yuandai.tools import ToolRegistry


def make(tmp_path):
    store = pp.ProposalStore(tmp_path)
    return store, pp.Propose(store)


def test_records_and_receipt_lists_recent_rejections(tmp_path):
    store, tool = make(tmp_path)
    out = tool(what="每周把收入汇总给你")
    assert "记下了" in out and store.all()[-1]["status"] == "open"
    # 他答复不用（那条 open 就地改成 rejected）
    tool(what="每周把收入汇总给你", outcome="rejected", reason="不用，我自己会看")
    assert store.all()[-1]["status"] == "rejected" and store.all()[-1]["reason"] == "不用，我自己会看"
    # 再提别的：回执带上最近拒绝的几件——换个说法提之前先对一眼
    out2 = tool(what="要不要每天早上给你发天气")
    assert "最近他说过不用的" in out2 and "收入汇总" in out2 and "我自己会看" in out2


def test_rejected_same_thing_blocked_unless_changed(tmp_path):
    store, tool = make(tmp_path)
    tool(what="把书房收拾出来给你当录音间")
    tool(what="把书房收拾出来给你当录音间", outcome="rejected", reason="书房要用")
    # 归一化后一字不差（标点不同也算同一件）：没写 changed → 挡住，带他拒绝的原因
    out = tool(what="把书房收拾出来给你当录音间！")
    assert out.startswith("拒绝过") and "书房要用" in out and "changed" in out
    # 说清这次变了什么 → 放行，记录里带上
    out2 = tool(what="把书房收拾出来给你当录音间！", changed="你说设备可以先放客厅角落")
    assert "记下了" in out2 and "变了" in out2
    last = store.all()[-1]
    assert last["status"] == "open" and "客厅角落" in last["changed"]


def test_open_duplicate_waits_for_his_answer(tmp_path):
    _, tool = make(tmp_path)
    tool(what="给你换个机械键盘")
    out = tool(what="给你换个机械键盘")
    assert "已经提过" in out and "等他答复" in out


def test_rejection_recorded_even_without_prior_proposal(tmp_path):
    store, tool = make(tmp_path)
    out = tool(what="帮你把旧照片整理一遍", outcome="rejected", reason="先不用")
    assert "记下了" in out and "不用" in out
    out2 = tool(what="帮你把旧照片整理一遍")      # 以后同一件：挡得住
    assert out2.startswith("拒绝过") and "先不用" in out2


def test_bad_args_say_so(tmp_path):
    _, tool = make(tmp_path)
    assert tool().startswith("错误")
    assert tool(what="   ").startswith("错误")
    assert tool(what="x", outcome="maybe").startswith("错误")


def test_new_tool_is_lazy_and_not_handed_to_subagents(tmp_path):
    st = Settings(working_dir=tmp_path, data_dir=tmp_path / "data")
    reg = ToolRegistry(st)
    pp.register(reg, pp.Propose(pp.ProposalStore(st.data_dir)))
    sent = [s["function"]["name"] for s in reg.schemas(lazy=True)]
    assert "propose" not in sent                        # 新工具按工具箱规矩先收起来（常发 ≤20）
    from yuandai.toolbox import group_of
    assert group_of("propose") == "提议和建议"
    reg.opened.add("提议和建议")
    assert "propose" in [s["function"]["name"] for s in reg.schemas(lazy=True)]
    from yuandai.subagents import Delegate
    assert "propose" not in Delegate(reg, lambda: None)._allow()   # 助手不替她提议


def test_agent_registers_it(tmp_path):
    from yuandai.agent import Agent
    from yuandai.memory import FileMemoryService
    from yuandai.models import MockLLM
    work = tmp_path / "work"
    work.mkdir()
    st = Settings(working_dir=work, data_dir=tmp_path / "data")
    agent = Agent(st, MockLLM([]), ToolRegistry(st), FileMemoryService(st.memory_file))
    assert "propose" in agent.tools.all_tools()
    assert agent.tools.all_tools()["propose"].bookkeeping is True

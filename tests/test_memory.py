"""长期记忆：对话里记住/纠正、自动整理、放进系统提示、与 PI 一致的规则。不联网。"""
from __future__ import annotations

import json
import sys
import time
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from yuandai.agent import Agent
from yuandai.config import load_settings
from yuandai.memory import (ACTIVE, NEGATED, DeniedGuess, FileMemoryService, Memory, select_for_prompt,
                            _warehouse_scope_evidence, warehouse_candidates)
from yuandai.memory_keeper import MemoryKeeper
from yuandai.memory_tools import correct, looks_secret, memory_action_receipt, remember
from yuandai.models import MockLLM
from yuandai.tools import ToolRegistry

def _prompt(messages) -> str:
    """发给模型的全部文字（系统提示 + 每句话前面附的“此刻的背景”）。"""
    return "\n".join(str(m.get("content") or "") for m in messages)



@pytest.fixture
def settings(tmp_path):
    cfg = tmp_path / "config.yaml"
    cfg.write_text(f"working_dir: {tmp_path}\ndata_dir: {tmp_path / 'data'}\n", encoding="utf-8")
    return load_settings(cfg, env_path=tmp_path / ".env", environ={}, local_path=tmp_path / "local.yaml")


@pytest.fixture
def mem(settings):
    return FileMemoryService(settings.memory_file)


def call(name, **args):
    return {"role": "assistant", "content": None, "tool_calls": [{"id": f"c-{name}", "name": name, "arguments": args}]}


def say(text):
    return {"role": "assistant", "content": text, "tool_calls": []}


# ---------------------------------------------------------------- 规则


def test_duplicates_and_denied_guesses(mem):
    first = mem.add_checked(Memory(content="用户喜欢喝乌龙茶", source="user_stated"))
    assert first is not None
    assert mem.add_checked(Memory(content="用户喜欢喝乌龙茶。", source="user_stated")) is None   # 一字不差不重复记

    guess = mem.add_checked(Memory(content="用户好像不爱早起", source="agent_inferred"))
    mem.negate(guess.id, "不是，我只是昨天没睡好")
    # 12-05 他定：只否定、没说正确的，她可以再猜，之后按新猜的
    again = mem.add_checked(Memory(content="用户好像不爱早起！", source="agent_inferred"))
    assert again is not None and again.status == ACTIVE
    mem.negate(again.id, "还是不对")
    # 他说明了正确的：她猜不回旧的，也不能猜一条去替代他说的
    said = mem.add_checked(Memory(content="用户每天六点起床跑步", source="user_stated", replaces=again.id))
    with pytest.raises(DeniedGuess):
        mem.add_checked(Memory(content="用户好像不爱早起", source="agent_inferred"))
    with pytest.raises(DeniedGuess):
        mem.add_checked(Memory(content="用户其实七点起", source="agent_inferred", replaces=said.id))
    # 用户自己说出来就可以记
    assert mem.add_checked(Memory(content="用户好像不爱早起", source="user_stated")) is not None
    assert [m.status for m in mem.list_all()] == [ACTIVE, NEGATED, NEGATED, ACTIVE, ACTIVE]   # 什么都不删


def test_secrets_never_stored(mem):
    assert looks_secret("我的 OpenAI key 是 sk-abcdefghijklmnop1234")
    assert looks_secret("WiFi 密码是 tiger7788")
    assert not looks_secret("用户在研究大模型的 token 计费")
    msg, m = remember(mem, "用户的服务器密码是 hunter2hunter2", "fact", True, "密码是 hunter2hunter2")
    assert m is None and "密码" in msg and mem.list_all() == []


def test_correction_keeps_old_and_links_new(mem):
    _, old = remember(mem, "用户喜欢吃辣", "preference", True, "我爱吃辣")
    msg, new = correct(mem, f"[{old.id}]", "最近胃不好，不吃辣了", "用户最近不吃辣（胃不好）")
    assert "已否定" in msg and "已记住" in msg
    old2 = mem.get(old.id)
    assert old2.status == NEGATED and old2.events[-1]["reason"] == "最近胃不好，不吃辣了"
    assert new.replaces == old.id and new.source == "user_stated" and new.kind == "preference"
    assert "错误" in correct(mem, "m-nope", "x")[0]


def test_prompt_has_everything_when_small_and_picks_relevant_when_large(mem):
    for i in range(200):
        mem.add(Memory(content=f"用户的第{i}个无关小习惯是每天做一件小事情", created_at=1000 + i))
    cat = Memory(content="用户的猫叫团子，是一只橘猫", kind="fact", created_at=1)
    mem.add(cat)
    chosen, _ = select_for_prompt(mem.list_all(), "我的猫叫什么", budget=1500)
    assert cat.id in [m.id for m in chosen]                     # 放不下时，相关的优先
    assert sum(len(m.content) + 30 for m in chosen) <= 1500
    chosen, _ = select_for_prompt(mem.list_all()[:5], "今天天气")
    assert len(chosen) == 5                                     # 放得下就全放，不靠关键词


@pytest.mark.parametrize("query,expected", [
    ("东仓丙区、东仓丁区 汇总", {"east", "rule"}),
    ("西仓丙区、西仓丁区 汇总", {"west", "rule"}),
    ("请汇总东仓库存 丁区", {"east", "rule"}),
    ("查一下新东仓丁区 汇总", {"new", "rule"}),
    ("南仓丁区 汇总", {"rule"}),
    ("丙区、丁区 汇总", {"east", "west", "new", "mixed", "rule"}),
    ("各仓丁区 汇总", {"east", "west", "new", "mixed", "rule"}),
    ("东仓、西仓丁区 汇总", {"east", "west", "mixed", "rule"}),
])
def test_warehouse_retrieval(settings, mem, query, expected):
    records = {"east": "东仓丙区8件，东仓丁区9件", "west": "西仓丙区61件，丁区29件",
               "new": "新东仓丁区4件", "mixed": "东仓丙区8件，西仓丁区29件", "rule": "按区域汇总"}
    for mid, text in records.items():
        mem.add(Memory(id=mid, content=text))
    agent = Agent(settings, MockLLM([]), ToolRegistry(settings), mem)
    prompt, picked = agent.memory_prompt(query)
    result = agent.tools.call("search_memory", {"query": query})
    assert {m.id for m in picked} == expected
    assert {r["id"] for r in agent.last_memory_cap["references"]} == expected
    assert {m.id for m in mem.search(query)} == expected
    for mid in records:
        assert (f"[{mid}]" in prompt) == (mid in expected)
        assert (f"[{mid}]" in result) == (mid in expected)


def test_warehouse_miss_does_not_report_an_empty_store(settings, mem):
    mem.add(Memory(content="西仓库存按月汇总"))
    agent = Agent(settings, MockLLM([]), ToolRegistry(settings), mem)
    assert agent.memory_prompt("东仓库存") == ("", [])
    assert agent.last_memory_cap["why"] == "没有和这句话有关的"
    assert "共 1 条有效记忆" in agent.tools.call("search_memory", {"query": "东仓库存"})


def test_generic_warehouse_and_financial_terms_do_not_scope_search(mem):
    mem.add(Memory(content="西仓库存按月汇总"))
    mem.add(Memory(content="股票持仓按月汇总"))
    for query in ("仓库 汇总", "查看持仓 汇总", "所有仓 汇总"):
        assert len(mem.search(query)) == 2
    assert all("西仓" not in m.content for m in mem.search("东仓库存 汇总"))


def test_warehouse_evidence_only_scope_is_used_for_candidates():
    memories = [
        Memory(id="east", content="库存按月汇总", evidence="东仓的库存"),
        Memory(id="west", content="库存按月汇总", evidence="西仓的库存"),
    ]
    assert {m.id for m in warehouse_candidates(memories, "东仓库存")} == {"east"}


def test_warehouse_content_evidence_conflict_is_rejected():
    conflict = Memory(id="conflict", content="东仓库存按月汇总", evidence="西仓的库存")
    assert warehouse_candidates([conflict], "东仓库存") == []


@pytest.mark.parametrize("persisted", [[], "", "unknown", ["unknown"]])
def test_warehouse_scope_evidence_rejects_missing_or_invalid_persisted_scope(persisted):
    assert _warehouse_scope_evidence("东仓库存按月汇总", persisted=persisted) is None


def test_unspecified_warehouse_wording_does_not_scope_candidates():
    memories = [
        Memory(id="east", content="东仓库存按月汇总"),
        Memory(id="west", content="西仓库存按月汇总"),
    ]
    assert {m.id for m in warehouse_candidates(memories, "仓库库存")} == {"east", "west"}


def test_warehouse_change_drops_previous_background(settings, mem):
    mem.add(Memory(content="西仓丙组61件，丁组29件"))
    mem.add(Memory(content="东仓丙组8件，丁组9件"))
    agent = Agent(settings, MockLLM([say("收到。"), say("收到。")]), ToolRegistry(settings), mem)
    agent.chat("查阅「西仓」的组别库存")
    agent.chat("查阅「东仓」的组别库存")
    first, second = map(_prompt, agent.llm.calls)
    assert "丙组61件" in first and "丙组8件" not in first
    assert "丙组8件" in second and "丙组61件" not in second


# ---------------------------------------------------------------- 对话里记住 / 纠正


def test_agent_remembers_without_triggering_the_checker(settings):
    llm = MockLLM([
        call("remember", content="用户对花生过敏", kind="fact", said_by_user=True, evidence="我对花生过敏"),
        say("记住了，以后推荐吃的会避开花生。"),
    ])
    agent = Agent(settings, llm, ToolRegistry(settings), FileMemoryService(settings.memory_file))
    r = agent.chat("记住：我对花生过敏")
    assert r.ok and r.verification is None
    assert len(llm.calls) == 2                       # 只是记东西，不多花一次“检查员”调用
    m = agent.memory.list_all()[0]
    assert (m.content, m.kind, m.source, m.via, m.evidence) == ("用户对花生过敏", "fact", "user_stated", "agent", "我对花生过敏")
    finished = [e for e in agent.tasks.events(r.task_id) if e["type"] == "tool.finished"][-1]
    refs = finished["data"]["source_refs"]
    assert finished["data"]["status"] == "succeeded"
    assert refs["task_id"] == r.task_id and refs["call_id"] == "c-remember"
    assert refs["checkpoint_step"] == 1 and refs["memory_ids"] == [m.id]

    # 新对话（甚至重启）以后也带着
    agent2 = Agent(settings, MockLLM([say("好")]), ToolRegistry(settings), FileMemoryService(settings.memory_file))
    agent2.chat("推荐个零食")
    assert "他对花生过敏" in _prompt(agent2.llm.calls[0])   # 给她看时“用户”写成“他”


def test_weekly_preference_survives_fresh_agents_and_corrections(settings):
    def fresh(*script):
        return Agent(settings, MockLLM(list(script)), ToolRegistry(settings), FileMemoryService(settings.memory_file))

    first = fresh(call("remember", content="周报先写结论", kind="preference", said_by_user=True,
                       evidence="周报先写结论"), say("好。"))
    first.chat("请记住：周报先写结论")
    original, = first.memory.list_all()
    second = fresh(call("correct_memory", memory_id=original.id, reason="周报改为先列风险", new_content="周报先列风险"),
                   say("好。"))
    second.chat("周报改为先列风险")
    assert original.content in _prompt(second.llm.calls[0])
    third = fresh(say("收到。"))
    third.chat("帮我写周报")
    tail = _prompt(third.llm.calls[0]).split("## 他的喜好和对你的要求")[-1]
    assert "周报先列风险" in tail and original.content not in tail
    current, = [m for m in third.memory.list_all() if m.status == ACTIVE]
    assert current.replaces == original.id and current.evidence == "周报改为先列风险"
    assert third.forget(current.id, "不用了")
    assert not fresh().memory_prompt("写周报")[1]
    assert third.restore(current.id)
    assert [m.id for m in fresh().memory_prompt("写周报")[1]] == [current.id]


def test_agent_corrects_memory_from_chat(settings):
    mem = FileMemoryService(settings.memory_file)
    _, old = remember(mem, "用户住在北京", "fact", True, "我在北京")
    llm = MockLLM([
        call("correct_memory", memory_id=old.id, reason="我搬到杭州了", new_content="用户住在杭州"),
        say("好的，记下了：你现在住在杭州。"),
    ])
    agent = Agent(settings, llm, ToolRegistry(settings), mem)
    agent.chat("我搬到杭州了")
    assert f"[{old.id}]" in _prompt(llm.calls[0])         # 编号在系统提示里，模型才能指认
    assert mem.get(old.id).status == NEGATED
    assert [m.content for m in mem.list_all() if m.status == ACTIVE] == ["用户住在杭州"]
    finished = [e for e in agent.tasks.events(agent.history[-1]["task_id"]) if e["type"] == "tool.finished"][-1]
    refs = finished["data"]["source_refs"]
    assert finished["data"]["status"] == "succeeded"
    assert refs["call_id"] == "c-correct_memory"
    assert refs["memory_ids"] == [old.id, next(m.id for m in mem.list_all() if m.status == ACTIVE)]


def test_correct_memory_success_content_can_contain_failure_words(settings):
    mem = FileMemoryService(settings.memory_file)
    _, old = remember(mem, "用户喜欢吃辣", "preference", True, "我爱吃辣")
    new_content = "用户希望保留‘错误’和‘没有记’这两个词"
    reason = "我说错误和没有记只是要保留这些词"
    llm = MockLLM([
        call("correct_memory", memory_id=old.id, reason=reason, new_content=new_content),
        say("好，已经记下了。"),
    ])
    agent = Agent(settings, llm, ToolRegistry(settings), mem)
    result = agent.chat(reason)
    assert result.ok
    active = [m for m in mem.list_all() if m.status == ACTIVE]
    assert [m.content for m in active] == [new_content]
    finished = [e for e in agent.tasks.events(result.task_id) if e["type"] == "tool.finished"][-1]
    assert finished["data"]["status"] == "succeeded"
    assert finished["data"]["ok"] is True


@pytest.mark.parametrize("failure", ["；没有记：未写入新记忆", "；错误：写入失败", "；先没记：需要再核对"])
def test_correct_receipt_recognizes_structured_failure_after_withdrawal(settings, failure):
    mem = FileMemoryService(settings.memory_file)
    _, old = remember(mem, "用户喜欢吃辣", "preference", True, "我爱吃辣")
    _, replacement = correct(mem, old.id, "撤回旧说法")
    assert replacement is None and mem.get(old.id).status == NEGATED

    receipt = memory_action_receipt(
        mem,
        "correct_memory",
        {"memory_id": old.id, "reason": "撤回旧说法", "new_content": "用户喜欢清淡"},
        f"已否定 [{old.id}]：{old.content}（原文保留，用户可以在记忆页撤回）{failure}",
    )

    assert receipt["status"] == "failed"
    assert receipt["memory_ids"] == [old.id]


def test_correct_receipt_does_not_match_unlinked_active_replacement_before_withdrawal(settings):
    mem = FileMemoryService(settings.memory_file)
    _, old = remember(mem, "用户住在北京", "fact", True, "我在北京")
    _, unrelated = remember(mem, "用户住在杭州", "fact", True, "我在杭州")

    receipt = memory_action_receipt(
        mem,
        "correct_memory",
        {"memory_id": old.id, "reason": "拒绝这次更正", "new_content": "用户住在杭州"},
        "错误：拒绝调用",
    )

    assert receipt["status"] == "failed"
    assert receipt["memory_ids"] == [old.id]
    assert unrelated.id not in receipt["memory_ids"]


def test_correct_receipt_matches_truncated_withdrawal_reason(settings):
    mem = FileMemoryService(settings.memory_file)
    _, old = remember(mem, "用户喜欢吃辣", "preference", True, "我爱吃辣")
    reason = "撤回这条记忆的理由" * 30
    msg, replacement = correct(mem, old.id, reason)
    assert replacement is None and "已否定" in msg
    assert mem.get(old.id).events[-1]["reason"] == reason[:200]

    receipt = memory_action_receipt(
        mem,
        "correct_memory",
        {"memory_id": old.id, "reason": reason},
    )

    assert receipt["status"] == "succeeded"
    assert receipt["effect"] == "negated"


def test_agent_correct_receipt_failure_beats_existing_replacement(settings):
    mem = FileMemoryService(settings.memory_file)
    _, old = remember(mem, "用户住在北京", "fact", True, "我在北京")
    assert mem.negate(old.id, "先撤回")
    long_content = "用户住在杭州" * 51
    replacement = Memory(content=long_content, kind="fact", source="user_stated")
    mem.add(replacement)
    llm = MockLLM([
        call("correct_memory", memory_id=old.id, reason="替换旧说法", new_content=long_content),
        say("这次没有完成。"),
    ])
    agent = Agent(settings, llm, ToolRegistry(settings), mem)

    result = agent.chat("替换旧说法")

    finished = [e for e in agent.tasks.events(result.task_id) if e["type"] == "tool.finished"][-1]
    assert finished["data"]["status"] == "failed"
    assert finished["data"]["ok"] is False
    assert finished["data"]["unknown"] is False
    assert [m.id for m in mem.list_all() if m.status == ACTIVE] == [replacement.id]


def test_agent_correct_receipt_missing_evidence_beats_existing_replacement(settings):
    mem = FileMemoryService(settings.memory_file)
    _, old = remember(mem, "用户住在北京", "fact", True, "我在北京")
    assert mem.negate(old.id, "先撤回")
    _, replacement = remember(mem, "用户住在杭州", "fact", True, "我在杭州")
    llm = MockLLM([
        call("correct_memory", memory_id=old.id, reason="原话里没有这一句", new_content="用户住在杭州"),
        say("这次没有完成。"),
    ])
    agent = Agent(settings, llm, ToolRegistry(settings), mem)

    result = agent.chat("请处理一下")

    finished = [e for e in agent.tasks.events(result.task_id) if e["type"] == "tool.finished"][-1]
    assert finished["data"]["status"] == "failed"
    assert finished["data"]["ok"] is False
    assert finished["data"]["unknown"] is False
    assert [m.id for m in mem.list_all() if m.status == ACTIVE] == [replacement.id]


def test_agent_correct_receipt_is_unknown_for_unrecorded_withdrawal_reason(settings):
    mem = FileMemoryService(settings.memory_file)
    _, old = remember(mem, "用户住在北京", "fact", True, "我在北京")
    assert mem.negate(old.id, "已有的撤回理由")
    llm = MockLLM([
        call("correct_memory", memory_id=old.id, reason="这次未记录", new_content=""),
        say("先不确定。"),
    ])
    agent = Agent(settings, llm, ToolRegistry(settings), mem)

    def unobserved_call(name, args):
        assert name == "correct_memory"
        return f"已否定 [{old.id}]：{old.content}（原文保留，用户可以在记忆页撤回）"

    agent.tools.call = unobserved_call
    result = agent.chat("这次未记录")

    finished = [e for e in agent.tasks.events(result.task_id) if e["type"] == "tool.finished"][-1]
    assert finished["data"]["status"] == "unknown"
    assert finished["data"]["ok"] is False


# ---------------------------------------------------------------- 自动整理


def write_turns(path: Path, *turns):
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "a", encoding="utf-8") as f:
        for u, a in turns:
            f.write(json.dumps({"t": time.time(), "user": u, "assistant": a}, ensure_ascii=False) + "\n")


class KeeperLLM:
    def __init__(self, *replies):
        self.replies = list(replies)
        self.prompts = []

    def chat(self, messages, tools=None):
        assert tools is None
        self.prompts.append(messages[0]["content"])
        r = self.replies.pop(0)
        if isinstance(r, Exception):
            raise r
        return {"role": "assistant", "content": r, "tool_calls": []}


def make_keeper(settings, llm, mem=None):
    return MemoryKeeper(mem or FileMemoryService(settings.memory_file), settings.chat_log,
                        settings.data_dir / "memory" / "keeper.json", llm_getter=lambda: llm, delay=0.05)


def test_keeper_starts_from_now_and_extracts(settings):
    write_turns(settings.chat_log, ("以前说的：我养了一只狗", "好的"))       # 启用之前的聊天不自动整理
    mem = FileMemoryService(settings.memory_file)
    _, old = remember(mem, "用户每天早上跑步", "preference", True, "我每天早上跑步")
    reply = json.dumps({
        "memories": [
            {"content": "用户是一名小学老师", "kind": "fact", "said_by_user": True, "evidence": "我是小学老师"},
            {"content": "用户压力很大", "kind": "other", "said_by_user": True, "evidence": "我压力好大啊"},  # 原话里没有
            {"content": "用户的邮箱密码是 abcd1234", "kind": "fact", "said_by_user": True, "evidence": "密码是 abcd1234"},
            {"content": "用户每天早上跑步", "kind": "preference", "said_by_user": True, "evidence": "x"},   # 已有
        ],
        "corrections": [{"memory_id": old.id, "reason": "现在改成晚上跑了", "new_content": "用户每天晚上跑步"}],
    }, ensure_ascii=False)
    llm = KeeperLLM("好的，结果如下：\n```json\n" + reply + "\n```")
    keeper = make_keeper(settings, llm, mem)
    assert keeper.status()["pending"] == 0
    write_turns(settings.chat_log, ("我是小学老师，最近备课很累", "辛苦了"), ("我现在改成晚上跑了", "好的"))
    assert keeper.status()["pending"] == 2

    out = keeper.process_pending()
    assert out["ok"] and out["turns"] == 2
    assert "以前说的" not in llm.prompts[0] and "我是小学老师" in llm.prompts[0]
    assert f"[{old.id}]" in llm.prompts[0]
    by = {m.content: m for m in mem.list_all()}
    assert by["用户是一名小学老师"].source == "user_stated" and by["用户是一名小学老师"].via == "auto"
    assert by["用户压力很大"].source == "agent_inferred"        # 找不到原话 → 只算远黛猜的
    assert not any("密码" in c for c in by)
    assert by["用户每天早上跑步"].status == NEGATED and by["用户每天晚上跑步"].replaces == old.id
    assert keeper.status()["pending"] == 0
    assert keeper.process_pending()["turns"] == 0               # 不重复整理


def test_keeper_failure_keeps_turns_for_later(settings):
    llm = KeeperLLM(RuntimeError("HTTP 429 Too Many Requests"), "不是 JSON", json.dumps({"memories": [
        {"content": "用户喜欢猫", "kind": "preference", "said_by_user": True, "evidence": "我喜欢猫"}]}))
    keeper = make_keeper(settings, llm)
    write_turns(settings.chat_log, ("我喜欢猫", "猫很可爱"))
    out = keeper.process_pending()
    assert not out["ok"] and keeper.status()["pending"] == 1 and keeper.status()["last_error"]
    assert not keeper.process_pending()["ok"] and "看不懂" in keeper.status()["last_error"]
    out = keeper.process_pending()
    assert out["ok"] and [a["content"] for a in out["added"]] == ["用户喜欢猫"]
    assert keeper.status()["pending"] == 0 and keeper.status()["last_error"] == ""


def test_keeper_rewind_reads_old_chats_without_duplicates(settings):
    write_turns(settings.chat_log, ("我的猫叫团子", "好名字"))
    reply = json.dumps({"memories": [{"content": "用户的猫叫团子", "kind": "fact", "said_by_user": True,
                                      "evidence": "我的猫叫团子"}]}, ensure_ascii=False)
    llm = KeeperLLM(reply, reply)
    keeper = make_keeper(settings, llm)
    assert keeper.status()["pending"] == 0
    keeper.rewind()
    assert keeper.process_pending()["added"]
    keeper.rewind()
    assert keeper.process_pending()["added"] == []              # 再整理一遍也不会重复记
    assert len(keeper.memory.list_all()) == 1


def test_keeper_include_old_does_not_rewind_when_busy(settings):
    write_turns(settings.chat_log, ("我的猫叫团子", "好的"))
    reply = json.dumps({"memories": [{"content": "用户的猫叫团子", "kind": "fact", "said_by_user": True,
                                      "evidence": "我的猫叫团子"}]}, ensure_ascii=False)
    keeper = make_keeper(settings, KeeperLLM(reply))
    original_offset = keeper._state()["offset"]
    assert original_offset > 0
    assert keeper._lock.acquire(blocking=False)
    try:
        result = keeper.process_pending(include_old=True)
        assert not result["ok"]
        assert keeper._state()["offset"] == original_offset
    finally:
        keeper._lock.release()
    result = keeper.process_pending(include_old=True)
    assert result["ok"] and result["added"]


def test_keeper_waits_until_idle_and_respects_switch(settings):
    reply = json.dumps({"memories": [{"content": "用户喜欢爬山", "kind": "preference", "said_by_user": True,
                                      "evidence": "我喜欢爬山"}]}, ensure_ascii=False)
    llm = KeeperLLM(reply)
    flags = {"busy": True, "on": False}
    keeper = MemoryKeeper(FileMemoryService(settings.memory_file), settings.chat_log,
                          settings.data_dir / "memory" / "keeper.json", llm_getter=lambda: llm,
                          enabled=lambda: flags["on"], busy=lambda: flags["busy"], delay=0.05)
    write_turns(settings.chat_log, ("我喜欢爬山", "好"))
    keeper.poke()                                   # 关着：不整理
    time.sleep(0.3)
    assert llm.prompts == []
    flags["on"] = True
    keeper.poke()                                   # 开着但远黛在忙：等
    time.sleep(0.3)
    assert llm.prompts == []
    flags["busy"] = False
    for _ in range(50):
        if keeper.memory.list_all():
            break
        time.sleep(0.05)
    assert [m.content for m in keeper.memory.list_all()] == ["用户喜欢爬山"]
    keeper.cancel()


# ---------------------------------------------------------------- 网页接口


def test_memory_http_api(tmp_path):
    from fastapi.testclient import TestClient

    from yuandai.server import AppState, create_app

    cfg = tmp_path / "config.yaml"
    cfg.write_text(f"working_dir: {tmp_path}\ndata_dir: {tmp_path / 'data'}\n", encoding="utf-8")
    st = AppState(config_path=cfg, env_path=tmp_path / ".env", local_path=tmp_path / "data" / "local.yaml",
                  environ={})
    c = TestClient(create_app(st), base_url="http://127.0.0.1:8765")
    info = c.get("/api/memories").json()
    assert info["keeper"]["enabled"] is True and info["keeper"]["pending"] == 0

    reply = json.dumps({"memories": [{"content": "用户在学日语", "kind": "plan", "said_by_user": True,
                                      "evidence": "我在学日语"}]}, ensure_ascii=False)
    st.agent.llm = MockLLM([say("加油！"), say(reply)])
    st.keeper.cancel()
    r = c.post("/api/chat", json={"message": "我在学日语"})
    assert "加油" in r.text
    st.keeper.cancel()                               # 不等 20 秒，直接点“现在整理”
    assert c.get("/api/memories").json()["keeper"]["pending"] == 1
    out = c.post("/api/memories/organize", json={}).json()
    assert out["ok"] and out["added"][0]["content"] == "用户在学日语"
    m = c.get("/api/memories").json()["memories"][0]
    assert (m["kind"], m["via"], m["evidence"]) == ("plan", "auto", "我在学日语")

    assert c.post("/api/memory/auto", json={"enabled": False}).json()["keeper"]["enabled"] is False
    assert "auto: false" in (tmp_path / "data" / "local.yaml").read_text(encoding="utf-8")
    st.agent.llm = MockLLM([say("嗯")])
    c.post("/api/chat", json={"message": "我养了一只仓鼠"})
    c.post("/api/memory/auto", json={"enabled": True})
    assert c.get("/api/memories").json()["keeper"]["pending"] == 0     # 关闭期间的聊天不补整理


# ---------------------------------------------------------------- 从用户的纠正里学（kind=lesson）


def test_keeper_learns_from_explicit_corrections_only(settings):
    mem = FileMemoryService(settings.memory_file)
    reply = json.dumps({"memories": [], "corrections": [], "lessons": [
        {"lesson": "用户说“晚点”一般指晚上 9 点以后，约时间时按这个理解（这次当成了下午）",
         "evidence": "不是，我说的晚点是晚上九点以后"},
        {"lesson": "用户不喜欢长回答", "evidence": "你太啰嗦了吧"},                  # 用户没说过这句：不学
        {"lesson": "用户问价格时要含税总价，先给总价", "evidence": "我要的是含税的总价"},
        {"lesson": "第三条（超过上限）", "evidence": "我说的晚点是晚上九点以后"},
        {"lesson": "", "evidence": "我要的是含税的总价"},
    ]}, ensure_ascii=False)
    llm = KeeperLLM(reply)
    keeper = make_keeper(settings, llm, mem)
    write_turns(settings.chat_log,
                ("我们晚点开会吧", "好的，那就下午三点？"),
                ("不是，我说的晚点是晚上九点以后", "明白了，晚上九点以后"),
                ("这个多少钱", "单价 100 元"),
                ("我要的是含税的总价", "含税总价 113 元"))
    out = keeper.process_pending()
    assert out["ok"]
    assert "lessons" in llm.prompts[0] and "明确" in llm.prompts[0]
    lessons = [m for m in mem.list_all() if m.kind == "lesson"]
    assert [m.content[:9] for m in lessons] == ["用户说“晚点”一般", "用户问价格时要含税"]
    assert all(m.source == "agent_inferred" and m.via == "auto" and m.evidence for m in lessons)
    assert sum(1 for a in out["added"] if a["kind"] == "lesson") == 2


def test_lessons_go_into_prompt_in_their_own_section(settings):
    mem = FileMemoryService(settings.memory_file)
    remember(mem, "用户住在杭州", "fact", True, "我在杭州")
    _, lesson = remember(mem, "用户说“晚点”一般指晚上 9 点以后，约时间时按这个理解", "lesson", True,
                         "我说的晚点是晚上九点以后")
    assert lesson.source == "agent_inferred"                     # 学到的总是她自己总结的
    _, wrong = remember(mem, "用户问天气时只要温度", "lesson", False, "我只要温度")
    mem.negate(wrong.id, "不对，我也要知道下不下雨")
    agent = Agent(settings, MockLLM([say("好")]), ToolRegistry(settings), mem)
    agent.chat("我们晚点打电话吧")
    system = _prompt(agent.llm.calls[0])
    learned = system.split("## 你从他的纠正里学到的")[1].split("## 你记得的")[0]
    assert "晚上 9 点以后" in learned and "远黛猜的" not in learned
    facts = system.split("## 你记得的关于他的事")[1]
    assert "他住在杭州" in facts and "晚上 9 点以后" not in facts
    assert "不对，我也要知道下不下雨" in facts                    # 学歪了被否定的：列在否定过的里面
    # 被否定的同一条不会再学回来
    assert remember(mem, "用户问天气时只要温度", "lesson", False, "我只要温度")[1] is None


def test_lesson_needs_the_users_words(mem):
    msg, m = remember(mem, "以后先问清楚用途", "lesson", False, "")
    assert m is None and msg.startswith("错误")


def test_organize_api_does_not_rewind_while_keeper_is_busy(tmp_path):
    from fastapi.testclient import TestClient
    from yuandai.server import AppState, create_app

    conf = tmp_path / "config.yaml"
    conf.write_text(f"working_dir: {tmp_path}\ndata_dir: {tmp_path / 'data'}\n", encoding="utf-8")
    st = AppState(config_path=conf, env_path=tmp_path / ".env", local_path=tmp_path / "data" / "local.yaml", environ={})
    client = TestClient(create_app(st), base_url="http://127.0.0.1:8765")
    st.keeper._save_state({"offset": 123})
    assert st.keeper._lock.acquire(blocking=False)
    try:
        response = client.post("/api/memories/organize", json={"include_old": True})
        assert response.status_code == 200 and not response.json()["ok"]
        assert st.keeper._state()["offset"] == 123
    finally:
        st.keeper._lock.release()


def test_context_blocks_false_preferences_in_both_paths(settings):
    quote = "周报先写结论"
    mem = FileMemoryService(settings.memory_file)
    _, old = remember(mem, "周报先写风险", "preference", True, "周报先写风险")
    for line in [f"同事说：{quote}", f"{quote}，哈哈，逗你的"]:
        llm = MockLLM([call("remember", content=quote, kind="preference", said_by_user=True, evidence=quote),
                       call("correct_memory", memory_id=old.id, reason=quote, new_content=quote), say("好。")])
        agent = Agent(settings, llm, ToolRegistry(settings), mem)
        result = agent.chat(line)
        assert agent.history[-1]["task_id"] == result.task_id
        assert any(e["type"] == "cap.memory_evidence" for e in agent.tasks.events(result.task_id))
        finished = [e for e in agent.tasks.events(result.task_id) if e["type"] == "tool.finished"][-1]
        assert finished["data"]["status"] == "failed" and finished["data"]["ok"] is False
        assert [m.content for m in mem.list_all() if m.status == ACTIVE] == [old.content]
        reply = {"memories": [{"content": quote, "evidence": quote, "kind": "preference"}],
                 "corrections": [{"memory_id": old.id, "reason": quote, "new_content": quote}],
                 "lessons": [{"content": quote, "evidence": quote}]}
        keeper = make_keeper(settings, KeeperLLM(json.dumps(reply)), mem)
        write_turns(settings.chat_log, (line, "好。"))
        assert keeper.process_pending()["ok"]
        assert [m.content for m in mem.list_all() if m.status == ACTIVE] == [old.content]


def test_memory_history_traces_multiple_changes(mem):
    from yuandai.memory import describe
    _, first = remember(mem, "周报先写结论", "preference")
    _, second = correct(mem, first.id, "先写风险", "周报先写风险")
    _, third = correct(mem, second.id, "先写计划", "周报先写计划")
    info = describe(mem.list_all())
    assert info[first.id]["into"] == second.id and info[second.id]["into"] == third.id
    assert correct(mem, third.id, "改一下", "长" * 301)[1] is None
    assert mem.get(third.id).status == ACTIVE

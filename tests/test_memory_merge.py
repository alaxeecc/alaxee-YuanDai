"""整理合并：同一件事的几条合成一条；旧的保留、可以拆开；宁可不合并也不合错。"""
import json

from yuandai import memory_merge
from yuandai.memory import ACTIVE, FileMemoryService, Memory, describe, is_denied, merged_into, select_for_prompt


class FakeLLM:
    def __init__(self, reply):
        self.reply = reply
        self.prompts = []

    def chat(self, messages, tools):
        self.prompts.append(messages[0]["content"])
        r = self.reply(messages[0]["content"]) if callable(self.reply) else self.reply
        return {"content": json.dumps(r, ensure_ascii=False)}


def _store(tmp_path, items):
    mem = FileMemoryService(tmp_path / "facts.jsonl")
    out = []
    for i, (content, kind, source) in enumerate(items):
        m = Memory(content=content, kind=kind, source=source, created_at=1000 + i, evidence=f"原话{i}")
        mem.add(m)
        out.append(m)
    return mem, out


CAT = [("用户养了一只猫", "fact", "user_stated"), ("用户的猫叫团子", "fact", "user_stated"),
       ("团子是 2024 年领养的英短", "fact", "user_stated"), ("用户在仁川工作", "fact", "user_stated")]


def test_merge_combines_and_keeps_originals(tmp_path):
    mem, ms = _store(tmp_path, CAT)
    llm = FakeLLM({"groups": [{"ids": [ms[0].id, ms[1].id, ms[2].id],
                               "content": "用户养了一只叫团子的英短猫，2024 年领养"}]})
    r = memory_merge.merge(mem, lambda: llm)
    assert len(r["merged"]) == 1 and r["calls"] == 1
    new = mem.get(r["merged"][0]["id"])
    assert new.status == ACTIVE and new.source == "user_stated" and new.kind == "fact"
    assert "原话0" in new.evidence and "原话2" in new.evidence
    olds = [mem.get(m.id) for m in ms[:3]]
    assert all(merged_into(o) == new.id for o in olds)          # 旧的保留，指向新的
    assert not any(is_denied(o) for o in olds)                   # 不算“你否定的”
    assert mem.get(ms[3].id).status == ACTIVE
    info = describe(mem.list_all())
    assert info[ms[0].id]["state"] == "merged" and sorted(info[new.id]["parts"]) == sorted(m.id for m in ms[:3])
    chosen, denied = select_for_prompt(mem.list_all(), "猫")
    assert new in chosen and denied == []                        # 提示里只有合并后的一条，不会说“用户否定过”


def test_merge_refuses_bad_groups(tmp_path):
    mem, ms = _store(tmp_path, CAT + [("用户喜欢简短的回答", "preference", "user_stated")])
    llm = FakeLLM({"groups": [
        {"ids": [ms[0].id, ms[2].id], "content": "用户养了一只英短猫"},              # 丢了 2024
        {"ids": [ms[1].id, ms[4].id], "content": "用户的猫叫团子，喜欢简短的回答"},     # 不同类
        {"ids": [ms[3].id], "content": "用户在仁川工作"},                             # 只有一条
        {"ids": [ms[0].id, "m-nope"], "content": "用户养了一只猫"},                    # 编号不存在
    ]})
    r = memory_merge.merge(mem, lambda: llm, kinds=["fact"])
    assert r["merged"] == [] and len(r["skipped"]) == 4
    assert all(m.status == ACTIVE for m in mem.list_all())


def test_guess_taints_merged_and_one_group_per_memory(tmp_path):
    mem, ms = _store(tmp_path, [("用户养了一只猫", "fact", "user_stated"), ("用户的猫可能很胖", "fact", "agent_inferred"),
                                ("用户的猫叫团子", "fact", "user_stated")])
    llm = FakeLLM({"groups": [{"ids": [ms[0].id, ms[1].id], "content": "用户养了一只猫，可能很胖"},
                              {"ids": [ms[0].id, ms[2].id], "content": "用户养了一只叫团子的猫"}]})
    r = memory_merge.merge(mem, lambda: llm)
    assert len(r["merged"]) == 1 and r["skipped"][0]["why"].endswith("出现在两组里")
    assert mem.get(r["merged"][0]["id"]).source == "agent_inferred"   # 有一条是猜的，合并后也算猜的


def test_split_restores_and_is_not_merged_again(tmp_path):
    mem, ms = _store(tmp_path, CAT)
    group = {"groups": [{"ids": [ms[0].id, ms[1].id], "content": "用户养了一只叫团子的猫"}]}
    r = memory_merge.merge(mem, lambda: FakeLLM(group))
    new_id = r["merged"][0]["id"]
    assert sorted(memory_merge.split(mem, new_id)) == sorted([ms[0].id, ms[1].id])
    assert mem.get(ms[0].id).status == ACTIVE and mem.get(ms[1].id).status == ACTIVE
    assert mem.get(new_id).status != ACTIVE
    r2 = memory_merge.merge(mem, lambda: FakeLLM(group))         # 你拆开过的不再合到一起
    assert r2["merged"] == [] and r2["skipped"][0]["why"] == "你拆开过这几条"


def test_merged_content_is_not_relearned(tmp_path):
    mem, ms = _store(tmp_path, CAT)
    memory_merge.merge(mem, lambda: FakeLLM({"groups": [{"ids": [ms[0].id, ms[1].id], "content": "用户养了一只叫团子的猫"}]}))
    again = Memory(content="用户养了一只猫", kind="fact", source="agent_inferred")
    assert mem.add_checked(again) is None                        # 已经在合并后的那条里，不重复记，也不报“否定过”


def test_small_kinds_skipped_and_due():
    assert memory_merge.due(5, None) is False and memory_merge.due(12, None) is True
    assert memory_merge.due(30, 20) is False and memory_merge.due(32, 20) is True
    assert memory_merge.keeps_details(["他 3 点到", "叫 Bob"], "Bob 3 点到") is True
    assert memory_merge.keeps_details(["他 3 点到"], "他下午到") is False


def test_no_call_when_nothing_to_merge(tmp_path):
    mem, _ = _store(tmp_path, CAT[:2])
    llm = FakeLLM({"groups": []})
    assert memory_merge.merge(mem, lambda: llm)["calls"] == 0

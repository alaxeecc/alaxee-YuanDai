"""他不得不提醒她已经知道的事（“我说过我对花生过敏啊”）：那一条马上改成常记着，以后不管聊什么都在她心里。"""
from __future__ import annotations

import json
import time

import pytest

from yuandai.config import load_settings
from yuandai.memory import FileMemoryService, Memory, select_for_prompt
from yuandai.memory_core import CORE_BUDGET, CoreIndex
from yuandai.memory_keeper import MemoryKeeper


@pytest.fixture
def settings(tmp_path):
    cfg = tmp_path / "config.yaml"
    cfg.write_text(f"working_dir: {tmp_path}\ndata_dir: {tmp_path / 'data'}\n", encoding="utf-8")
    return load_settings(cfg, env_path=tmp_path / ".env", environ={}, local_path=tmp_path / "local.yaml")


class KeeperLLM:
    def __init__(self, reply):
        self.reply, self.prompts = reply, []

    def chat(self, messages, tools=None):
        self.prompts.append(messages[0]["content"])
        return {"role": "assistant", "content": self.reply, "tool_calls": []}


def log(settings, user, assistant):
    settings.chat_log.parent.mkdir(parents=True, exist_ok=True)
    with open(settings.chat_log, "a", encoding="utf-8") as f:
        f.write(json.dumps({"t": time.time(), "user": user, "assistant": assistant}, ensure_ascii=False) + "\n")


def test_keeper_passes_on_what_he_had_to_remind_her_of(settings):
    mem = FileMemoryService(settings.memory_file)
    mem.add(Memory(id="m1", content="用户对花生过敏", kind="fact"))
    mem.add(Memory(id="m2", content="用户的女朋友叫苏晴", kind="fact"))
    reply = json.dumps({"reminded": [
        {"memory_id": "m1", "evidence": "我说过我对花生过敏啊"},
        {"memory_id": "m2", "evidence": "他没说过的话"},             # 原话对不上：不算
        {"memory_id": "m9", "evidence": "我说过我对花生过敏啊"},      # 没有这条记忆：不算
        {"memory_id": "m1", "evidence": "我说过我对花生过敏啊"}]}, ensure_ascii=False)
    llm = KeeperLLM(reply)
    got = []
    keeper = MemoryKeeper(mem, settings.chat_log, settings.data_dir / "memory" / "keeper.json",
                          llm_getter=lambda: llm, delay=0.05, on_reminded=got.append)
    log(settings, "晚上吃什么", "试试花生酱拌面？")
    log(settings, "我说过我对花生过敏啊", "对不起，我记错了")
    assert keeper.process_pending()["ok"]
    assert got == [["m1"]]
    assert "reminded" in llm.prompts[0] and "不得不提醒远黛已经知道的事" in llm.prompts[0]
    assert keeper.last_reminded[-1]["content"] == "用户对花生过敏"


def test_keeper_without_callback_or_with_a_broken_one_still_works(settings):
    mem = FileMemoryService(settings.memory_file)
    mem.add(Memory(id="m1", content="用户对花生过敏", kind="fact"))
    reply = json.dumps({"memories": [{"content": "用户不吃香菜", "kind": "preference", "said_by_user": True,
                                      "evidence": "我不吃香菜"}],
                        "reminded": [{"memory_id": "m1", "evidence": "我对花生过敏"}]}, ensure_ascii=False)

    def boom(ids):
        raise RuntimeError("坏了")
    keeper = MemoryKeeper(mem, settings.chat_log, settings.data_dir / "memory" / "keeper.json",
                          llm_getter=lambda: KeeperLLM(reply), delay=0.05, on_reminded=boom)
    log(settings, "我对花生过敏，我不吃香菜", "好")
    assert keeper.process_pending()["ok"]
    assert any(m.content == "用户不吃香菜" for m in mem.list_all())


def test_reminded_becomes_core_at_once_and_comes_first(tmp_path):
    idx = CoreIndex(tmp_path / "core.json")
    assert idx.note_reminded(["a"]) == ["a"]
    assert idx.info("a")["core"] and idx.info("a")["by"] == "reminded" and idx.info("a")["reminded"] == 1
    assert idx.note_reminded(["a"]) == [] and idx.info("a")["reminded"] == 2
    assert idx.stats()["by_reminded"] == 1
    # 常记着的多到放不下：要求最前，然后是他提醒过的，再按被找过几次
    filler = "x" * (CORE_BUDGET // 3)
    mems = [Memory(id="ask", content="用户希望回答简短", kind="preference", created_at=1),
            Memory(id="a", content="用户对花生过敏" + filler, kind="fact", created_at=2),
            Memory(id="b", content="用户住在仁川" + filler, kind="fact", created_at=3),
            Memory(id="c", content="用户养了猫" + filler, kind="fact", created_at=4)]
    items = idx._load()["items"]
    items.update(ask={"core": True, "ask": True, "by": "model"}, b={"core": True, "by": "model", "needed": 1},
                 c={"core": True, "by": "model"})
    picked = [m.id for m in idx.pick(mems)]
    assert picked[:2] == ["ask", "a"] and "c" not in picked


def test_model_reclassify_does_not_undo_what_he_reminded(tmp_path):
    idx = CoreIndex(tmp_path / "core.json")
    idx.note_reminded(["a"])
    mems = [Memory(id="a", content="用户对花生过敏", kind="fact")]

    class Judge:
        def chat(self, messages, tools=None):
            return {"role": "assistant", "content": json.dumps({"core": [], "asks": []}), "tool_calls": []}
    idx.classify(mems, lambda: Judge())
    assert idx.is_core("a") and idx.info("a")["by"] == "reminded"


def test_reminded_memory_is_in_the_prompt_even_when_there_are_many(tmp_path):
    idx = CoreIndex(tmp_path / "core.json")
    mems = [Memory(id=f"n{i}", content=f"用户第{i}件琐事：周末去了某个地方逛了逛" * 3, kind="fact", created_at=i + 1)
            for i in range(200)]
    mems.append(Memory(id="a", content="用户对花生过敏", kind="fact", created_at=0))
    chosen, _ = select_for_prompt(mems, "晚上做什么菜好", core=idx.pick(mems))
    assert "a" not in {m.id for m in chosen}                 # 以前：和这句话不像，挑不中
    idx.note_reminded(["a"])
    chosen, _ = select_for_prompt(mems, "晚上做什么菜好", core=idx.pick(mems))
    assert "a" in {m.id for m in chosen}                     # 他提醒过一次：以后一直记着

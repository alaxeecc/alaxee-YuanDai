"""什么时候该想起它（memory_cues.py，12-05 他定的回填：后台免费模型给每条记忆补一句，存本机旁边，不改原文）。"""
from __future__ import annotations

import json

import pytest

from yuandai import memory_cues
from yuandai.agent import Agent
from yuandai.config import Settings
from yuandai.memory import ACTIVE, FileMemoryService, Memory, select_for_prompt
from yuandai.memory_cues import CueIndex
from yuandai.models import MockLLM
from yuandai.tools import ToolRegistry

from tests.test_memory_core import crowd

# 他说的话和记忆一个字都不重合：按原文的关键词找不到
PAPERS = Memory(id="biz", content="他的营业执照和对公账户资料放在 D 盘“公司”文件夹", kind="fact", status=ACTIVE, created_at=5)
ASK = "帮我把这张开票申请表填了"
PAPERS_CUE = "填申请表、开票、对公转账、报税的时候"


class Writer:
    """后台模型：按编号补一句。漏掉 skip 里的编号（模型偶尔漏），坏了就答一段不是 JSON 的话。"""
    def __init__(self, cues, skip=(), broken=False):
        self.cues, self.skip, self.broken, self.calls = cues, set(skip), broken, 0

    def chat(self, messages, tools=None):
        self.calls += 1
        if self.broken:
            return {"role": "assistant", "content": "好的，我来想想"}
        text = messages[0]["content"]
        out = {k: v for k, v in self.cues.items() if f"[{k}]" in text and k not in self.skip}
        return {"role": "assistant", "content": json.dumps(out, ensure_ascii=False)}


@pytest.fixture
def settings(tmp_path):
    work = tmp_path / "work"
    work.mkdir()
    return Settings(working_dir=work, data_dir=tmp_path / "data")


def test_fill_once_skip_episodes_retry_misses_and_redo_when_the_text_changes(tmp_path):
    idx = CueIndex(tmp_path / "cues.json")
    mems = [PAPERS, Memory(id="nut", content="用户对花生过敏", kind="fact"),
            Memory(id="ep", content="周二聊了装修", kind="episode")]
    assert [m.id for m in idx.pending(mems)] == ["biz", "nut"]           # 聊过的事不用补
    w = Writer({"biz": PAPERS_CUE, "nut": "推荐吃的、点外卖的时候"}, skip={"nut"})
    assert idx.fill(mems, lambda: w) == 1
    assert idx.cue("biz", PAPERS.content) == PAPERS_CUE
    assert [m.id for m in idx.pending(mems)] == ["nut"]                   # 模型漏了的下次再补
    assert idx.fill(mems, lambda: Writer({}, broken=True)) == 0           # 没按格式回答：不记，下次再补
    assert idx.fill(mems, lambda: Writer({"nut": "推荐吃的、点外卖的时候"})) == 1
    assert idx.pending(mems) == []
    # 原文改了：旧的那句不再算，重补
    changed = Memory(id="nut", content="用户对花生和芒果过敏", kind="fact")
    assert idx.cue("nut", changed.content) == "" and [m.id for m in idx.pending([changed])] == ["nut"]
    # 存在文件里：重开还在；文件坏了当没补过
    assert CueIndex(tmp_path / "cues.json").cue("biz", PAPERS.content) == PAPERS_CUE
    (tmp_path / "cues.json").write_text("{坏的", encoding="utf-8")
    assert CueIndex(tmp_path / "cues.json").cue("biz") == ""


def test_long_cues_are_cut_and_blank_ones_still_count_as_done(tmp_path):
    idx = CueIndex(tmp_path / "cues.json")
    mems = [PAPERS, Memory(id="x", content="用户说过一次“嗯”", kind="other")]
    idx.fill(mems, lambda: Writer({"biz": "很长" * 100, "x": ""}))
    assert len(idx.cue("biz")) == memory_cues.CUE_MAX
    assert idx.pending(mems) == [] and idx.stats() == {"cued": 1, "judged": 2}


def test_her_prompt_finds_the_memory_through_the_cue_when_words_do_not_match(settings):
    """记忆多到放不进提示时：他说“帮我把这张开票申请表填了”，原文一个字不重合挑不中；补了那句就挑中了。
    放进提示的还是原文，补的那句不写进去（那是模型写的，不能当成他说过的话）。"""
    mem = FileMemoryService(settings.memory_file)
    mems, _ = crowd(400)
    for m in mems + [PAPERS]:
        mem.add(m)
    agent = Agent(settings, MockLLM([]), ToolRegistry(settings), mem)
    text, chosen = agent.memory_prompt(ASK)
    assert "biz" not in {m.id for m in chosen}
    agent.cues.fill([PAPERS], lambda: Writer({"biz": PAPERS_CUE}))
    text, chosen = agent.memory_prompt(ASK)
    assert "biz" in {m.id for m in chosen}
    assert PAPERS.content in text and PAPERS_CUE not in text


def test_search_memory_and_the_precheck_search_use_the_cue_too(settings):
    mem = FileMemoryService(settings.memory_file)
    for m in [PAPERS, Memory(id="nut", content="用户对花生过敏", kind="fact", status=ACTIVE)]:
        mem.add(m)
    agent = Agent(settings, MockLLM([]), ToolRegistry(settings), mem)
    assert mem.search(ASK) == []                                          # 动手前对规矩用的就是这个
    out = agent.tools.call("search_memory", {"query": ASK})
    assert "营业执照" not in out
    agent.cues.fill(mem.list_all(), lambda: Writer({"biz": PAPERS_CUE, "nut": "推荐吃的的时候"}))
    assert [m.id for m in mem.search(ASK)] == ["biz"]
    assert "营业执照" in agent.tools.call("search_memory", {"query": ASK})


def test_practice_agents_with_their_own_memory_do_not_replace_his_index(settings, tmp_path):
    """练习、考试的 Agent 用临时的记忆：有自己的索引，他真记忆上的那份不受影响；同一份记忆的 Agent 共用一个。"""
    mem = FileMemoryService(settings.memory_file)
    mem.add(PAPERS)
    main = Agent(settings, MockLLM([]), ToolRegistry(settings), mem)
    main.cues.fill([PAPERS], lambda: Writer({"biz": PAPERS_CUE}))
    other = Settings(working_dir=settings.working_dir, data_dir=tmp_path / "practice")
    practice = Agent(other, MockLLM([]), ToolRegistry(other), FileMemoryService(other.memory_file))
    assert practice.cues is not main.cues
    assert [m.id for m in mem.search(ASK)] == ["biz"]
    assert Agent(settings, MockLLM([]), ToolRegistry(settings), mem).cues is main.cues


def test_without_an_index_search_works_as_before():
    chosen, _ = select_for_prompt([Memory(id="biz", content=PAPERS.content, kind="fact", status=ACTIVE)], ASK, budget=10)
    assert chosen == []

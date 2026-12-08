"""记忆预取 + BM25 关键词排名（12-08 CAPABILITY 缺口“后台并行预取记忆 BM25 prefetch”）。
- 排名：稀有信息词压过烂大街的高频词（IDF），长记忆不靠堆字数取胜（长度归一）——旧的裸词频两头都反着来。
- 预取：chat() 入口在后台热查询向量 + 记忆向量，RECALL 那段来了是现成的（和前置并行、同问句只算一次）；
  没开向量服务就不预取（关键词排名是本地的，本来就快）。
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from yuandai.memory import Memory, keyword_scores, rank_memories


def _mem(cid: str, content: str, created: float = 1.0) -> Memory:
    return Memory(id=cid, content=content, kind="fact", created_at=created)


# ---------------------------------------------------------------- BM25 关键词排名

def test_rare_informational_word_beats_common_high_frequency():
    """“什么”在好几条记忆里都有、自己还出现 3 次，不该压过只出现 1 次的“猫叫”：IDF 让到处都有的词不值钱。
    （旧裸词频：common=3、rare=1，common 第一——正好是错的。）"""
    rare = _mem("rare", "用户的猫叫团子，英短")
    common = _mem("common", "什么才是什么标准的一个什么")
    fillers = [_mem(f"f{i}", f"为什么没什么什么道理") for i in range(3)]   # “什么”烂大街：df 拉开
    mems = fillers + [common, rare]
    ranked, method = rank_memories(mems, "猫叫什么", meaning=None)
    assert method == "keyword"
    assert ranked[0][0].id == "rare"                            # 稀有信息词排第一（旧裸词频 common 第一）
    scores = keyword_scores(mems, "猫叫什么")
    assert scores["rare"] > scores["common"] > 0


def test_long_memory_does_not_win_by_piling_up_length():
    """同样命中，5000 字的长记忆不靠字数取胜：长度归一后 50 字的排前面。"""
    word = "例会"
    long = _mem("long", (word * 3) + ("用户每周都要开会讨论很多事" * 200))
    short = _mem("short", word + "定在每周三下午")
    ranked, _ = rank_memories([long, short], "例会哪天", meaning=None)
    assert [m.id for m, _ in ranked][:2] == ["short", "long"]


def test_scores_stay_non_negative_and_contract_unchanged():
    ranked, method = rank_memories([_mem("a", "养猫")], "完全不相干的话", meaning=None)
    assert method == "keyword" and ranked[0][1] == 0.0            # 没命中：0 分照样排（顺序靠后面的偏好兜底）
    assert keyword_scores([], "猫") == {} and keyword_scores([_mem("a", "养猫")], "") == {}


# ---------------------------------------------------------------- 后台预取

class _FakeMeaning:
    def __init__(self, enabled: bool = True):
        self.enabled = enabled
        self.queries: list[str] = []
        self.vector_calls: list[list] = []

    def query(self, q: str):
        self.queries.append(q)
        return [0.5, 0.5]

    def vectors(self, items):
        self.vector_calls.append(list(items))
        return {k: [0.5, 0.5] for k, _ in items}


def _agent(tmp_path, meaning=None):
    from yuandai.agent import Agent
    from yuandai.config import Settings
    from yuandai.memory import FileMemoryService
    from yuandai.models import MockLLM
    from yuandai.tools import ToolRegistry
    s = Settings(working_dir=tmp_path / "work", data_dir=tmp_path / "data", max_steps=8)
    agent = Agent(s, MockLLM([]), ToolRegistry(s), FileMemoryService(s.memory_file))
    if meaning is not None:
        agent.meaning = meaning
    return agent


def test_prefetch_warms_query_and_memory_vectors_in_background(tmp_path):
    agent = _agent(tmp_path, _FakeMeaning())
    agent.memory.add(_mem("cat", "用户的猫叫团子"))
    t = agent.prefetch_memory("  猫 叫 什么 ")
    assert t is not None
    t.join(timeout=5)
    assert agent.meaning.queries == ["猫 叫 什么"]                # 空白压平后预热的是同一句
    assert [[k for k, _ in items] for items in agent.meaning.vector_calls] == [["cat"]]


def test_prefetch_skips_when_vector_service_off(tmp_path):
    agent = _agent(tmp_path)                                      # 默认没开向量服务
    assert agent.prefetch_memory("猫叫什么") is None
    agent.meaning = _FakeMeaning(enabled=False)
    assert agent.prefetch_memory("猫叫什么") is None
    assert agent.prefetch_memory("   ") is None


def test_prefetch_and_recall_share_one_embed_call(tmp_path):
    """预取跑完再取记忆：同一句问句只 embed 一次（meaning 的锁 = 单飞，RECALL 撞上在飞的就等它）。"""
    import yuandai.meaning as mn

    class CountingEmbed:
        def __init__(self):
            self.calls: list[list] = []

        def __call__(self, texts):
            self.calls.append(list(texts))
            return [[0.5, 0.5] for _ in texts]

    embed = CountingEmbed()
    agent = _agent(tmp_path)
    agent.meaning = mn.MeaningIndex(tmp_path / "v.json",
                                    {"enabled": True, "base_url": "x", "model": "m", "api_key": ""}, embed=embed)
    agent.memory.add(_mem("cat", "用户的猫叫团子"))
    t = agent.prefetch_memory("猫叫什么")
    assert t is not None
    t.join(timeout=5)
    assert len(embed.calls) == 2                                   # 1 批问句 + 1 批记忆
    ranked, method = rank_memories(agent.memory.list_all(), "猫叫什么", agent.meaning)
    assert method == "meaning+keyword" and ranked[0][0].id == "cat"
    assert len(embed.calls) == 2                                   # RECALL 再来：问句和记忆向量都是现成的


def test_chat_entry_kicks_prefetch(tmp_path):
    """chat() 入口就预取（在开任务、看图、读文件这些前置的前面抢跑）。"""
    agent = _agent(tmp_path)
    seen: list[str] = []
    agent.prefetch_memory = lambda q: seen.append(q) or None
    agent.chat("晚上吃点什么")
    assert seen == ["晚上吃点什么"]

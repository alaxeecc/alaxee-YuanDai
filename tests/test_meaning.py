"""按意思找记忆（yuandai/meaning.py）：不联网，用假的向量服务。"""
from __future__ import annotations

import json
import sys
import time
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from yuandai import meaning as mn
from yuandai.config import read_env_file
from yuandai.memory import NEGATED, FileMemoryService, Memory, rank_memories, select_for_prompt
from yuandai.memory_tools import search
from yuandai.server import AppState, create_app

# 假向量：同一组里的词指向同一个方向（模拟“意思相近”），和关键词完全无关
GROUPS = [("猫", "小家伙", "团子", "宠物"), ("例会", "开会", "会议"), ("咖啡", "拿铁"), ("跑步", "锻炼")]


def fake_vec(text: str) -> list[float]:
    v = [0.05] * (len(GROUPS) + 1)
    for i, words in enumerate(GROUPS):
        v[i] += sum(text.count(w) for w in words)
    return mn.normalize(v)


class FakeEmbed:
    def __init__(self, fail: bool = False):
        self.calls: list[list[str]] = []
        self.fail = fail

    def __call__(self, texts):
        self.calls.append(list(texts))
        if self.fail:
            raise mn.EmbeddingError("连不上向量服务（ConnectError）")
        return [fake_vec(t) for t in texts]


ON = {"enabled": True, "base_url": "https://x/v1", "model": "m1"}


def filler(n: int) -> list[Memory]:
    return [Memory(content=f"第{i}条无关的记录：用户上周买了一本书，书名是第{i}卷的长篇小说，放在书架第{i % 5}层",
                   created_at=1000 + i, kind="fact", id=f"f{i}") for i in range(n)]


# ----- 设置

def test_resolve_defaults_and_keys():
    r = mn.resolve(None, {})
    assert r["provider"] == "siliconflow" and r["model"] == "BAAI/bge-m3" and not r["enabled"]
    assert "Key" in r["problem"] and "config.yaml" not in r["problem"]
    r = mn.resolve(None, {"SILICONFLOW_API_KEY": "sk-1"})
    assert r["enabled"] and r["api_key"] == "sk-1" and r["base_url"] == "https://api.siliconflow.cn/v1"
    assert not mn.resolve({"provider": "off"}, {"SILICONFLOW_API_KEY": "sk-1"})["enabled"]
    assert mn.resolve({"provider": "ollama"}, {})["enabled"]          # 本机服务不需要 Key
    r = mn.resolve({"provider": "custom", "base_url": "http://h:1/v1/", "model": "e"}, {})
    assert r["enabled"] and r["base_url"] == "http://h:1/v1"
    assert not mn.resolve({"provider": "custom"}, {})["enabled"]
    assert mn.resolve({"provider": "nope"}, {})["provider"] == "siliconflow"


def test_embed_remote_request_batches_and_normalizes(monkeypatch):
    seen = []

    def handler(req: httpx.Request) -> httpx.Response:
        body = json.loads(req.content)
        seen.append((req.url.path, req.headers.get("authorization"), body))
        data = [{"index": i, "embedding": [3.0, 4.0]} for i in reversed(range(len(body["input"])))]
        return httpx.Response(200, json={"data": data})

    monkeypatch.setattr(mn, "BATCH", 2)
    cfg = {**ON, "api_key": "sk-x"}
    out = mn.embed_remote(cfg, ["a", "b", "c"], transport=httpx.MockTransport(handler))
    assert len(out) == 3 and out[0] == pytest.approx([0.6, 0.8])
    assert [s[2]["input"] for s in seen] == [["a", "b"], ["c"]]
    assert seen[0][0] == "/v1/embeddings" and seen[0][1] == "Bearer sk-x"
    assert seen[0][2]["model"] == "m1" and seen[0][2]["encoding_format"] == "float"


def test_embed_remote_errors_are_readable():
    def bad_key(req):
        return httpx.Response(401, json={"error": {"message": "invalid api key"}})
    with pytest.raises(mn.EmbeddingError, match="Key 不对"):
        mn.embed_remote(ON, ["a"], transport=httpx.MockTransport(bad_key))

    def chat_model(req):
        return httpx.Response(200, json={"data": [{"index": 0}]})
    with pytest.raises(mn.EmbeddingError, match="没有向量"):
        mn.embed_remote(ON, ["a"], transport=httpx.MockTransport(chat_model))

    def down(req):
        raise httpx.ConnectError("refused")
    with pytest.raises(mn.EmbeddingError, match="连不上"):
        mn.embed_remote(ON, ["a"], transport=httpx.MockTransport(down))


# ----- 挑选记忆

def test_finds_by_meaning_when_words_differ(tmp_path):
    cat = Memory(content="用户养了一只英短，名叫团子", created_at=1, kind="fact", id="cat")
    mems = filler(60) + [cat]
    query = "我家那只小家伙叫什么来着"
    # 只按关键词：一个词都对不上，放不下时挑不到
    chosen, _ = select_for_prompt(mems, query, budget=600)
    assert cat not in chosen
    # 按意思：挑到了
    idx = mn.MeaningIndex(tmp_path / "v.json", ON, embed=FakeEmbed())
    chosen, _ = select_for_prompt(mems, query, budget=600, meaning=idx)
    assert cat in chosen
    ranked, method = rank_memories(mems, query, idx)
    assert method == "meaning+keyword" and ranked[0][0] is cat


def test_keyword_still_counts_alongside_meaning(tmp_path):
    exact = Memory(content="用户的车牌号是 京A12345", created_at=1, id="car")
    mems = filler(30) + [exact]
    idx = mn.MeaningIndex(tmp_path / "v.json", ON, embed=FakeEmbed())
    ranked, _ = rank_memories(mems, "车牌号是多少", idx)
    assert ranked[0][0] is exact      # 向量对它没偏好，关键词把它排到最前


def test_small_memory_skips_the_service(tmp_path):
    fake = FakeEmbed()
    idx = mn.MeaningIndex(tmp_path / "v.json", ON, embed=fake)
    mems = filler(3)
    chosen, _ = select_for_prompt(mems, "随便问问", meaning=idx)
    assert len(chosen) == 3 and fake.calls == []


def test_vectors_are_cached_and_refreshed(tmp_path):
    fake = FakeEmbed()
    path = tmp_path / "v.json"
    mems = filler(5)
    idx = mn.MeaningIndex(path, ON, embed=fake)
    idx.similarities("猫", [(m.id, m.content) for m in mems])
    assert len(fake.calls) == 2 and len(fake.calls[1]) == 5          # 一次问句 + 一次补算 5 条
    # 新开一个（例如重启后）：记忆的向量从文件读，不再算
    fake2 = FakeEmbed()
    idx2 = mn.MeaningIndex(path, ON, embed=fake2)
    mems[0].content = "改过的内容：用户养猫"
    idx2.similarities("猫", [(m.id, m.content) for m in mems])
    assert [len(c) for c in fake2.calls] == [1, 1]                   # 问句 + 改过的那 1 条
    # 换了向量模型：旧向量全部作废，重新算（不同模型的向量不能混用）
    fake3 = FakeEmbed()
    idx3 = mn.MeaningIndex(path, {**ON, "model": "m2"}, embed=fake3)
    idx3.similarities("猫", [(m.id, m.content) for m in mems])
    assert [len(c) for c in fake3.calls] == [1, 5]
    # 同一句问话不重复算
    idx3.similarities("猫", [(m.id, m.content) for m in mems])
    assert len(fake3.calls) == 2


def test_failure_falls_back_to_keywords_and_waits(tmp_path):
    fake = FakeEmbed(fail=True)
    idx = mn.MeaningIndex(tmp_path / "v.json", ON, embed=fake)
    mems = filler(60) + [Memory(content="用户每周三开部门例会", created_at=1, id="meet")]
    chosen, _ = select_for_prompt(mems, "例会是哪天", budget=600, meaning=idx)
    assert any("例会" in m.content for m in chosen)                  # 关键词照样能用
    assert "连不上" in idx.error and idx.status()["cooling"]
    select_for_prompt(mems, "别的问题", budget=600, meaning=idx)
    assert len(fake.calls) == 1                                       # 2 分钟内不再试
    idx.failed_at = time.time() - mn.RETRY_AFTER - 1
    fake.fail = False
    assert idx.similarities("猫", [(m.id, m.content) for m in mems[:2]]) is not None
    assert idx.error == ""


def test_disabled_never_calls(tmp_path):
    fake = FakeEmbed()
    idx = mn.MeaningIndex(tmp_path / "v.json", {"enabled": False, "problem": "没开"}, embed=fake)
    _, method = rank_memories(filler(5), "猫", idx)
    assert method == "keyword" and fake.calls == []
    assert idx.test() == {"ok": False, "error": "没开"}


def test_test_shows_closer_meaning_scores_higher(tmp_path):
    r = mn.MeaningIndex(tmp_path / "v.json", ON, embed=FakeEmbed()).test()
    assert r["ok"] and r["pairs"][0]["score"] > r["pairs"][1]["score"]


# ----- search_memory 工具

def test_search_memory_tool(tmp_path):
    mem = FileMemoryService(tmp_path / "facts.jsonl")
    for m in filler(10):
        m.id = ""
        mem.add(m)
    cat = Memory(content="用户养了一只英短，名叫团子", kind="fact", source="user_stated")
    mem.add(cat)
    old = Memory(content="用户每天早上喝拿铁", kind="preference")
    mem.add(old)
    mem.negate(old.id, "我早就不喝咖啡了")
    idx = mn.MeaningIndex(tmp_path / "v.json", ON, embed=FakeEmbed())
    out = search(mem, "我的宠物", idx)
    assert "团子" in out.splitlines()[1] and "按意思" in out
    out = search(mem, "咖啡", idx)
    assert "否定过" in out and "我早就不喝咖啡了" in out
    # 没开按意思找：只按关键词，并说明
    out = search(mem, "我的宠物", None)
    assert "没有找到" in out and "只按关键词" in out
    assert search(mem, "  ", idx).startswith("错误")
    assert mem.get(old.id).status == NEGATED


# ----- 网页接口

@pytest.fixture
def client(tmp_path):
    cfg = tmp_path / "config.yaml"
    cfg.write_text(f"working_dir: {tmp_path}\ndata_dir: {tmp_path / 'data'}\n", encoding="utf-8")
    state = AppState(config_path=cfg, env_path=tmp_path / ".env",
                     local_path=tmp_path / "data" / "settings.local.yaml", environ={})
    return TestClient(create_app(state), base_url="http://127.0.0.1:8765"), state, tmp_path


def test_meaning_settings_api(client):
    c, state, tmp = client
    info = c.get("/api/memory/meaning").json()
    assert info["provider"] == "siliconflow" and not info["enabled"] and "Key" in info["problem"]
    assert {p["id"] for p in info["providers"]} >= {"siliconflow", "custom", "off"}
    assert not c.post("/api/memory/meaning/test", json={}).json()["ok"]

    r = c.post("/api/memory/meaning", json={"provider": "siliconflow", "api_key": "sk-silicon-123456"}).json()
    assert r["meaning"]["enabled"]
    assert read_env_file(tmp / ".env")["SILICONFLOW_API_KEY"] == "sk-silicon-123456"
    sf = next(p for p in r["meaning"]["providers"] if p["id"] == "siliconflow")
    assert sf["key_saved"] and "123456" not in json.dumps(r)                 # Key 不原样回传
    assert state.agent.meaning.enabled and state.agent.meaning.cfg["model"] == "BAAI/bge-m3"
    # 换模型等重新加载以后仍然有效
    state.reload()
    assert state.agent.meaning.enabled

    assert c.post("/api/memory/meaning", json={"provider": "custom", "base_url": "ftp://x"}).status_code == 400
    assert c.post("/api/memory/meaning", json={"provider": "custom", "base_url": "http://h/v1"}).status_code == 400
    r = c.post("/api/memory/meaning", json={"provider": "custom", "base_url": "http://h/v1", "model": "e5"}).json()
    assert r["meaning"]["enabled"] and r["meaning"]["model"] == "e5"
    assert c.post("/api/memory/meaning", json={"provider": "bad"}).status_code == 400
    r = c.post("/api/memory/meaning", json={"provider": "off"}).json()
    assert not r["meaning"]["enabled"] and not state.agent.meaning.enabled
    # 搜索工具跟着换（不用重启）
    assert "只按关键词" in state.agent.tools.call("search_memory", {"query": "猫"})

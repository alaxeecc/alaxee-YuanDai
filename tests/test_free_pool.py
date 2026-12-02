"""免费模型池（12-02 他：网上很多免费额度，能自动检测免费模型就好了，或许只用免费的就够）。

成功标准：不用他手动选，各家标成免费的模型自动收进来、自动试；自己选的几个用不了（今天次数用完、限流）时，
自动换池子里下一个能用的，项目不再因为“没额度了”停下。池子只放免费的。
"""
from __future__ import annotations

import json
import sys
import time
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from yuandai import api_health, free_pool
from yuandai.routing import RoutedLLM
from yuandai.server import AppState, create_app

CHATS: list[str] = []


def fake(request: httpx.Request) -> httpx.Response:
    host = request.url.host
    if request.url.path.endswith("/models"):
        if host == "api.kilo.ai":                               # 不用 Key：只列免费的，标着 isFree
            assert "authorization" not in request.headers
            assert request.headers["x-title"] == "Kilo Code"
            return httpx.Response(200, json={"data": [
                {"id": "deepseek/deepseek-v4.1-flash:free", "isFree": True, "supported_parameters": ["tools"]},
                {"id": "vendor/tiny-3b:free", "isFree": True, "supported_parameters": ["tools"]},
                {"id": "vendor/chat-only:free", "isFree": True, "supported_parameters": ["temperature"]},
            ]})
        if host == "or.test":
            return httpx.Response(200, json={"data": [
                {"id": "vendor/big", "pricing": {"prompt": "0.000002", "completion": "0.000004"}},
                {"id": "qwen/qwen3.8-235b-a22b:free", "pricing": {"prompt": "0", "completion": "0"}},
                {"id": "vendor/embed-free", "pricing": {"prompt": "0", "completion": "0"}},
            ]})
        return httpx.Response(200, json={"data": [{"id": "deepseek-chat"}]})
    body = json.loads(request.content)
    if host == "api.kilo.ai":
        assert "authorization" not in request.headers and request.headers["x-title"] == "Kilo Code"
    CHATS.append(body["model"])
    return httpx.Response(200, json={"choices": [{"message": {"role": "assistant", "content": "好"}}]})


@pytest.fixture
def env(tmp_path):
    CHATS.clear()
    work = tmp_path / "work"
    work.mkdir()
    cfg = tmp_path / "config.yaml"
    cfg.write_text(f"working_dir: {work}\ndata_dir: {tmp_path / 'data'}\n", encoding="utf-8")
    state = AppState(config_path=cfg, env_path=tmp_path / ".env",
                     local_path=tmp_path / "data" / "settings.local.yaml", environ={})
    state.mind_every = None
    client = TestClient(create_app(state, transport=httpx.MockTransport(fake)), base_url="http://127.0.0.1:8765")
    body = {"provider": "deepseek", "base_url": "https://api.deepseek.test/v1", "model": "deepseek-chat",
            "api_key": "sk-ds-key-0001", "working_dir": str(work), "temperature": 0.3, "permissions": {"allow_shell": False}}
    assert client.post("/api/settings", json=body).status_code == 200
    r = client.post("/api/settings", json={**body, "provider": "custom", "name": "OR", "base_url": "https://or.test/api/v1",
                                           "model": "", "api_key": "sk-or-key-0002", "use": False})
    assert r.status_code == 200, r.text
    return {"client": client, "state": state, "tmp": tmp_path}


def test_pool_collects_free_models_and_tries_new_ones(env):
    c, st = env["client"], env["state"]
    out = st.pool_refresh()
    names = {m["model"] for m in st.pool.models}
    # Kilo 不用 Key 的免费模型、自己加的接口里价格是 0 的；收费的、向量模型、说了不会用工具的都不要
    assert names == {"deepseek/deepseek-v4.1-flash:free", "vendor/tiny-3b:free", "qwen/qwen3.8-235b-a22b:free"}
    assert out["probed"] == 3 and sorted(CHATS) == sorted(names)            # 新的每个试一次
    CHATS.clear()
    st.pool_refresh()
    assert CHATS == []                                                       # 试过的一周内不再试
    info = c.get("/api/free_pool").json()
    assert info["enabled"] and info["total"] == 3
    # 大的、名字看得出来靠谱的在前，小模型在后
    assert [m["model"] for m in info["models"]][-1] == "vendor/tiny-3b:free"
    lib = c.get("/api/models/all").json()
    assert any(p["id"] == "kilo" for p in lib["providers"])                  # 模型列表里也直接有 Kilo 的免费模型
    kilo = {m["id"]: m for m in lib["models"] if m["provider"] == "kilo"}
    assert kilo["deepseek/deepseek-v4.1-flash:free"]["free"] == "tier"


def test_pool_can_be_turned_off(env):
    c, st = env["client"], env["state"]
    st.pool_refresh()
    assert c.post("/api/free_pool", json={"enabled": False}).json()["enabled"] is False
    assert getattr(st.agent.llm, "extra", None) is None
    assert c.post("/api/free_pool", json={"enabled": True}).json()["enabled"] is True
    assert st.agent.llm.extra is not None and st.background_llm().extra is not None   # 项目用的后台模型也接上


def test_ranked_skips_broken_and_spreads_over_services(tmp_path):
    pool = free_pool.FreePool(tmp_path / "p.json")
    pool.models = [{"provider": "a", "base_url": "https://a", "model": f"qwen3-{n}b:free"} for n in (8, 14, 32, 72)] + [
        {"provider": "b", "base_url": "https://b", "model": "glm-5.3-flash"},
        {"provider": "b", "base_url": "https://b", "model": "gone-free"},
        {"provider": "b", "base_url": "https://b", "model": "notools-free"}]
    h = api_health.Health(tmp_path / "h.json")
    now = time.time()
    h.record("https://b", "glm-5.3-flash", True, ms=900, tools=True, now=now)
    h.record("https://b", "gone-free", False, "模型接口返回 404: model not found: gone-free does not exist", now=now)
    h.record("https://b", "notools-free", False, "模型接口返回 400: This model does not support tools (tool use is not supported)", now=now)
    h.record("https://a", "qwen3-72b:free", False, "模型接口返回 429: free-models-per-day exceeded", now=now)
    ranked = [m["model"] for m in pool.ranked(h, now=now)]
    assert ranked[0] == "glm-5.3-flash"                                      # 试过能用的先用
    assert "gone-free" not in ranked and "notools-free" not in ranked        # 下架的、不会用工具的不要
    assert sum(1 for m in ranked if m.startswith("qwen3-")) == free_pool.PER_HOST   # 一家最多几个
    # 没试过的按大小；今天用完的排在它们后面（这里一家只放 3 个，就轮不到它了）
    assert ranked == ["glm-5.3-flash", "qwen3-32b:free", "qwen3-14b:free", "qwen3-8b:free"]


def test_when_her_own_models_run_out_the_pool_takes_over():
    class Fails:
        def __init__(self, model):
            self.settings = type("S", (), {"base_url": "https://mine", "model": model, "api_key": ""})()

        def chat(self, messages, tools=None, on_text=None, **kw):
            raise RuntimeError("模型接口返回 429: 今天的免费次数用完了 requests per day")

    class Works:
        def __init__(self, model):
            self.settings = type("S", (), {"base_url": "https://pool", "model": model, "api_key": ""})()

        def chat(self, messages, tools=None, on_text=None, **kw):
            return {"role": "assistant", "content": f"{self.settings.model} 答的"}
    llm = RoutedLLM([("mine", Fails("mine")), ("spare", Fails("spare"))], extra=lambda: [("glm", Works("glm"))])
    r = llm.chat([{"role": "user", "content": "在吗"}])
    assert r["content"] == "glm 答的" and "换成 glm" in llm.take_notice()

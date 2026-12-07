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


MAGPIE_UP = {"on": True}


def fake(request: httpx.Request) -> httpx.Response:
    host, port = request.url.host, request.url.port
    if port == 3425:                                            # magpie：本机网关，模型名是“服务/模型”，给本机的请求带价格
        if not MAGPIE_UP["on"]:
            raise httpx.ConnectError("[WinError 10061] 由于目标计算机积极拒绝，无法连接。")
        assert "authorization" not in request.headers
        if request.url.path.endswith("/models"):
            zero = {"prompt": "0", "completion": "0"}
            return httpx.Response(200, json={"data": [
                {"id": "opencode-zen-free/deepseek-v4.1-flash-free", "pricing": zero, "magpie_label": "DeepSeek V4.1 Flash Free"},
                {"id": "opencode-zen-free/glm-5.3-flash-free", "pricing": zero},
                {"id": "opencode-zen-free/big-pickle", "pricing": zero},
                {"id": "opencode-zen-free/qwen3-8b-free", "pricing": zero},
                {"id": "modelscope/Qwen/Qwen3.8-235B-A22B", "pricing": zero},
                {"id": "deepseek/deepseek-v4-pro", "pricing": {"prompt": "0.000002", "completion": "0.000004"}},
                {"id": "group/daily"},
            ]})
    elif request.url.path.endswith("/models"):
        if host == "or.test":
            return httpx.Response(200, json={"data": [
                {"id": "vendor/big", "pricing": {"prompt": "0.000002", "completion": "0.000004"}},
                {"id": "qwen/qwen3.8-235b-a22b:free", "pricing": {"prompt": "0", "completion": "0"}},
                {"id": "vendor/embed-free", "pricing": {"prompt": "0", "completion": "0"}},
            ]})
        return httpx.Response(200, json={"data": [{"id": "deepseek-chat"}]})
    body = json.loads(request.content)
    assert "chat_template_kwargs" not in body or port != 3425     # magpie 不是本机模型：不发 llama.cpp 的开关
    CHATS.append(body["model"])
    return httpx.Response(200, json={"choices": [{"message": {"role": "assistant", "content": "好"}}]})


@pytest.fixture
def env(tmp_path):
    CHATS.clear()
    MAGPIE_UP["on"] = True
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
    names = [m["model"] for m in st.pool.models]
    # magpie 里价格是 0 的、自己加的接口里价格是 0 的；收费的、向量模型、路由组（不知道价钱）都不要
    assert set(names) == {"opencode-zen-free/deepseek-v4.1-flash-free", "opencode-zen-free/glm-5.3-flash-free",
                          "opencode-zen-free/big-pickle", "opencode-zen-free/qwen3-8b-free",
                          "modelscope/Qwen/Qwen3.8-235B-A22B", "qwen/qwen3.8-235b-a22b:free"}
    assert out["probed"] == 6 and sorted(CHATS) == sorted(names)            # 新的每个试一次
    CHATS.clear()
    st.pool_refresh()
    assert CHATS == []                                                       # 试过的一周内不再试
    info = c.get("/api/free_pool").json()
    assert info["enabled"] and info["total"] == 6
    ranked = [m["model"] for m in info["models"]]
    # magpie 背后是很多家：按“服务/”分开算一家最多 3 个（opencode-zen-free 的 4 个只放 3 个，认不出来的 big-pickle 不放）
    assert sum(1 for m in ranked if m.startswith("opencode-zen-free/")) == 3
    assert "opencode-zen-free/big-pickle" not in ranked and "modelscope/Qwen/Qwen3.8-235B-A22B" in ranked


def test_magpie_is_a_gateway_not_a_local_model(env):
    from yuandai.models import explain_error, gateway_name, is_local_url
    from yuandai.usage import price_of
    assert gateway_name("http://127.0.0.1:3425/v1") == "magpie" and not is_local_url("http://127.0.0.1:3425/v1")
    assert is_local_url("http://127.0.0.1:8091/v1") and gateway_name("https://api.x.com:3425/v1") == ""
    assert price_of("opencode-zen-free/deepseek-v4.1-flash-free", False).free            # 名字带 free：不按收费的算钱
    assert not price_of("deepseek/deepseek-v4-pro", False).free
    c, st = env["client"], env["state"]
    lib = c.get("/api/models/all").json()
    mg = {m["id"]: m for m in lib["models"] if m["provider"] == "magpie"}       # 开着 magpie：列表里直接有它的模型
    assert mg["opencode-zen-free/deepseek-v4.1-flash-free"]["free"] == "free"
    assert c.post("/api/local/scan", json={}).json()["found"][0]["id"] == "magpie"   # 查找本机程序也找得到
    # 用 magpie 的模型：按云端的规矩（记成没成）
    r = c.post("/api/switch", json={"model": "opencode-zen-free/glm-5.3-flash-free", "provider": "magpie",
                                    "base_url": "http://127.0.0.1:3425/v1"})
    assert r.status_code == 200, r.text
    assert st.agent.llm is not None
    MAGPIE_UP["on"] = False
    c.get("/api/models/all?refresh=1")
    lib = c.get("/api/models/all?refresh=1").json()
    assert any(p["id"] == "magpie" and p["error"] for p in lib["providers"])  # 正在用它、它没开：说出来
    from yuandai.config import Settings
    from yuandai.models import OpenAICompatibleClient
    cl = OpenAICompatibleClient(Settings(base_url="http://127.0.0.1:3425/v1", model="x"), transport=httpx.MockTransport(fake),
                                retry_waits=(0,))
    with pytest.raises(RuntimeError) as e:
        cl.chat([{"role": "user", "content": "在吗"}])
    assert "magpie" in explain_error(str(e.value)) and "打开" in explain_error(str(e.value))


def test_magpie_not_running_is_not_shown_as_broken(env):
    MAGPIE_UP["on"] = False
    lib = env["client"].get("/api/models/all?refresh=1").json()
    assert all(p["id"] != "magpie" for p in lib["providers"])               # 没开 / 没装：不摆“列表拿不到”
    out = env["state"].pool_refresh()
    assert out.get("errors", []) == [] and env["state"].pool.errors == []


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
    assert r["content"] == "glm 答的" and "这次用 glm 答的" in llm.take_switched() and llm.take_notice() == ""

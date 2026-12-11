"""模型库（12-06 他：几十上百个模型，哪些免费、哪些能用找不到）：只保存不切换、所有服务的模型放一起、收藏、体检。"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from yuandai import api_health
from yuandai.config import read_env_file
from yuandai.server import AppState, create_app

CHATS: list[str] = []


def fake(request: httpx.Request) -> httpx.Response:
    host = request.url.host
    if request.url.path.endswith("/models"):
        if host == "or.test":
            return httpx.Response(200, json={"data": [
                {"id": "vendor/big", "pricing": {"prompt": "0.000002", "completion": "0.000004"}},
                {"id": "vendor/small:free", "pricing": {"prompt": "0", "completion": "0"}},
                {"id": "vendor/zero", "pricing": {"prompt": "0", "completion": "0"}},
                {"id": "vendor/broken"},
                {"id": "vendor/notools"},
            ]})
        return httpx.Response(200, json={"data": [{"id": "deepseek-chat"}, {"id": "deepseek-reasoner"}]})
    body = json.loads(request.content)
    CHATS.append(body["model"])
    if body["model"] == "vendor/broken":
        return httpx.Response(404, json={"error": {"message": "model not found: vendor/broken does not exist"}})
    if body["model"] == "vendor/notools":
        return httpx.Response(400, json={"error": {"message": "This model does not support tools (tool use is not supported)"}})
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
    client = TestClient(create_app(state, transport=httpx.MockTransport(fake)), base_url="http://127.0.0.1:8765")
    body = {"provider": "deepseek", "base_url": "https://api.deepseek.test/v1", "model": "deepseek-chat",
            "api_key": "sk-ds-key-0001", "working_dir": str(work), "temperature": 0.3,
            "permissions": {"allow_shell": False}}
    assert client.post("/api/settings", json=body).status_code == 200
    return {"client": client, "state": state, "tmp": tmp_path, "work": work, "body": body}


def add_or(env, **over):
    body = {**env["body"], "provider": "custom", "name": "OR", "base_url": "https://or.test/api/v1",
            "model": "", "api_key": "sk-or-key-0002", "use": False, **over}
    return env["client"].post("/api/settings", json=body)


def test_save_only_keeps_current_model(env):
    r = add_or(env)
    assert r.status_code == 200, r.text
    j = r.json()
    assert j["saved_only"] is True and j["provider"].startswith("c-")
    s = j["state"]["settings"]
    assert s["provider"] == "deepseek" and s["model"] == "deepseek-chat"          # 现在用的没变
    assert env["state"].settings.model == "deepseek-chat"
    custom = next(p for p in j["state"]["providers"] if p["id"] == j["provider"])
    assert custom["key_saved"] and custom["name"] == "OR"
    assert "sk-or-key-0002" in read_env_file(env["tmp"] / ".env").values()
    # 选了模型再“只保存”：记成这家上次选的，放在最近列表后面，不顶掉正在用的
    j = add_or(env, provider=j["provider"], model="vendor/big", api_key="").json()
    recent = j["state"]["recent"]
    assert recent[0]["model"] == "deepseek-chat" and recent[-1]["model"] == "vendor/big"
    assert j["state"]["settings"]["model"] == "deepseek-chat"
    # 正常保存仍然要模型名
    assert env["client"].post("/api/settings", json={**env["body"], "model": ""}).status_code == 400


def test_library_lists_all_services_with_free_marks(env):
    pid = add_or(env).json()["provider"]
    lib = env["client"].get("/api/models/all").json()
    assert {p["id"] for p in lib["providers"]} >= {"deepseek", pid}
    by = {(m["provider"], m["id"]): m for m in lib["models"]}
    assert by[(pid, "vendor/big")]["free"] == "paid"
    assert by[(pid, "vendor/zero")]["free"] == "free"                 # 列表给的价格是 0
    assert by[(pid, "vendor/small:free")]["free"] in ("free", "tier")  # 名字里带 free
    assert by[(pid, "vendor/broken")]["free"] == ""                   # 不知道就不标
    assert by[("deepseek", "deepseek-chat")]["status"] == ""          # 没试过
    assert lib["current"] == {"provider": "deepseek", "model": "deepseek-chat"}
    assert lib["check"]["running"] is False


def test_favorites_and_check(env):
    c = env["client"]
    pid = add_or(env).json()["provider"]
    assert c.post("/api/models/favorite", json={"provider": pid, "model": "vendor/zero", "on": True}).json()["ok"]
    assert c.post("/api/models/favorite", json={"provider": pid, "model": "gone/model", "on": True}).json()["ok"]
    items = [{"provider": pid, "model": m} for m in ("vendor/zero", "vendor/broken", "vendor/notools")]
    items += [{"provider": "nope", "model": "x"}]                      # 不认识的服务：跳过
    r = c.post("/api/models/check", json={"items": items, "wait": True})
    assert r.status_code == 200, r.text
    assert r.json()["total"] == 3
    assert sorted(CHATS) == ["vendor/broken", "vendor/notools", "vendor/zero"]
    lib = c.get("/api/models/all").json()
    by = {(m["provider"], m["id"]): m for m in lib["models"]}
    assert by[(pid, "vendor/zero")]["status"] == "ok" and by[(pid, "vendor/zero")]["fav"] is True
    assert by[(pid, "vendor/broken")]["status"] == "bad"
    assert by[(pid, "vendor/notools")]["status"] == "warn"
    assert by[(pid, "vendor/big")]["status"] == "" and by[(pid, "vendor/big")]["fav"] is False
    gone = by[(pid, "gone/model")]                                     # 收藏了但列表里没有了：也摆着
    assert gone["fav"] and gone["status"] == "bad"
    # 取消收藏
    c.post("/api/models/favorite", json={"provider": pid, "model": "vendor/zero", "on": False})
    lib = c.get("/api/models/all").json()
    assert not next(m for m in lib["models"] if m["id"] == "vendor/zero")["fav"]
    # 设置页的列表也带上这些标记
    r = c.post("/api/models", json={"provider": pid, "base_url": "https://or.test/api/v1", "api_key": ""}).json()
    by = {m["id"]: m for m in r["models"]}
    assert by["vendor/zero"]["status"] == "ok" and by["vendor/zero"]["free"] == "free"
    # 什么都试不了
    assert c.post("/api/models/check", json={"items": [{"provider": "nope", "model": "x"}]}).status_code == 400


def test_switch_to_another_service_from_library(env):
    c = env["client"]
    pid = add_or(env).json()["provider"]
    r = c.post("/api/switch", json={"model": "vendor/zero", "provider": pid})
    assert r.status_code == 200, r.text
    s = env["state"].settings
    assert s.provider == pid and s.base_url == "https://or.test/api/v1" and s.model == "vendor/zero"
    assert s.api_key == "sk-or-key-0002"
    assert c.post("/api/switch", json={"model": "x", "provider": "no-such"}).status_code == 409


@pytest.mark.parametrize("name,free", [
    ("deepseek/deepseek-v4.1-flash-1017-free", True), ("free/qwen-3.8-max", True), ("vendor/x:free", True),
    ("freedom-7b", False), ("carefree", False), ("qwen4-max", False),
])
def test_free_in_name(name, free):
    note = api_health.free_note("https://some.router.test/v1", name)
    assert (note["free"] in ("free", "tier")) is free


def test_model_check_serializes_concurrent_start_and_tracks_progress(tmp_path):
    import threading
    from concurrent.futures import ThreadPoolExecutor
    work = tmp_path / "work"
    work.mkdir()
    cfg = tmp_path / "config.yaml"
    cfg.write_text(f"working_dir: {work}\ndata_dir: {tmp_path / 'data'}\n", encoding="utf-8")
    state = AppState(config_path=cfg, env_path=tmp_path / ".env", local_path=tmp_path / "data" / "settings.local.yaml", environ={})
    entered, release = threading.Event(), threading.Event()
    calls = []
    def transport(request):
        if request.url.path.endswith("/chat/completions"):
            calls.append(1)
            entered.set()
            assert release.wait(5)
        return fake(request)
    client = TestClient(create_app(state, transport=httpx.MockTransport(transport)), base_url="http://127.0.0.1:8765")
    body = {"provider": "deepseek", "base_url": "https://api.deepseek.test/v1", "model": "deepseek-chat", "api_key": "key"}
    assert client.post("/api/settings", json=body).status_code == 200
    payload = {"items": [{"provider": "deepseek", "model": "deepseek-chat"}], "wait": True}
    with ThreadPoolExecutor(max_workers=1) as pool:
        first = pool.submit(client.post, "/api/models/check", json=payload)
        try:
            assert entered.wait(5)
            status = client.get("/api/models/check/status").json()
            assert status["running"] and status["run_id"] and status["done"] == 0
            assert client.post("/api/models/check", json=payload).status_code == 409
        finally:
            release.set()
        response = first.result(timeout=5)
    assert response.status_code == 200 and response.json()["check"]["run_id"] == status["run_id"]
    assert client.get("/api/models/check/status").json()["done"] == 1
    assert len(calls) == 1


def test_model_list_cache_is_separate_for_each_key(tmp_path):
    work = tmp_path / "work"
    work.mkdir()
    cfg = tmp_path / "config.yaml"
    cfg.write_text(f"working_dir: {work}\ndata_dir: {tmp_path / 'data'}\n", encoding="utf-8")
    state = AppState(config_path=cfg, env_path=tmp_path / ".env", local_path=tmp_path / "data" / "settings.local.yaml", environ={})
    seen = []
    def transport(request):
        if request.url.path.endswith("/models"):
            auth = request.headers.get("authorization", "")
            seen.append(auth)
            return httpx.Response(200, json={"data": [{"id": "model-first" if auth == "Bearer key-one" else "model-second"}]})
        return fake(request)
    client = TestClient(create_app(state, transport=httpx.MockTransport(transport)), base_url="http://127.0.0.1:8765")
    body = {"provider": "deepseek", "base_url": "https://api.deepseek.test/v1", "model": "example", "api_key": "key-one"}
    assert client.post("/api/settings", json=body).status_code == 200
    assert client.get("/api/models/current").json()["models"][0]["id"] == "model-first"
    assert client.get("/api/models/current").json()["models"][0]["id"] == "model-first"
    assert len(seen) == 1
    assert client.post("/api/settings", json={**body, "api_key": "key-two"}).status_code == 200
    assert client.get("/api/models/current").json()["models"][0]["id"] == "model-second"
    assert seen == ["Bearer key-one", "Bearer key-two"]

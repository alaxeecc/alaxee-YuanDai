"""通用思考强度的注册表、请求传递和设置恢复回归。"""
from __future__ import annotations

import json
from pathlib import Path

import httpx
from fastapi.testclient import TestClient

from yuandai import config as cfg
from yuandai.agent import Agent
from yuandai.memory import FileMemoryService
from yuandai.models import (OpenAICompatibleClient, MockLLM, current_reasoning_intensity,
                            reasoning_intensity, thinking)
from yuandai.server import AppState, create_app
from yuandai.subagents import Worker
from yuandai.research import Researcher
from yuandai.thinking_intensity import resolve


def _request_body(settings, level: str, thinking_flag: bool | None = None) -> dict:
    seen: list[dict] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(json.loads(request.content))
        return httpx.Response(200, json={"choices": [{"message": {"role": "assistant", "content": "好"}}]})

    client = OpenAICompatibleClient(settings, transport=httpx.MockTransport(handler), retry_waits=())
    def request():
        return client.chat([{"role": "user", "content": "你好"}])

    with_reasoning = request if thinking_flag is None else lambda: thinking(thinking_flag, request)
    reasoning_intensity(level, with_reasoning)
    return seen[0]


def test_registered_openai_model_maps_three_levels_to_real_parameter():
    settings = cfg.Settings(base_url="https://api.openai.com/v1", model="o3-mini")
    assert _request_body(settings, "quick")["reasoning_effort"] == "low"
    assert _request_body(settings, "standard")["reasoning_effort"] == "medium"
    assert _request_body(settings, "deep")["reasoning_effort"] == "high"


def test_unregistered_endpoint_keeps_default_request_and_reports_fallback():
    settings = cfg.Settings(base_url="https://api.deepseek.com/v1", model="deepseek-chat")
    body = _request_body(settings, "deep")
    assert "reasoning_effort" not in body
    status = resolve(settings.base_url, settings.model, "deep")
    assert status.effective is None and status.supported == () and status.fallback is True


def test_registered_local_model_maps_budget_without_replacing_existing_thinking_mode():
    settings = cfg.Settings(base_url="http://127.0.0.1:8080/v1", model="yuandai-brain")
    body = _request_body(settings, "deep")
    assert body["thinking_budget_tokens"] == 4096
    assert "chat_template_kwargs" not in body

    off = _request_body(settings, "deep", thinking_flag=False)
    assert off["chat_template_kwargs"] == {"enable_thinking": False}
    assert off["thinking_budget_tokens"] == 4096

    on = _request_body(settings, "deep", thinking_flag=True)
    assert on["chat_template_kwargs"] == {"enable_thinking": True}
    assert on["thinking_budget_tokens"] == 4096


def test_research_and_subagent_calls_forward_configured_reasoning_intensity():
    settings = cfg.Settings(base_url="https://api.openai.com/v1", model="o3-mini")
    seen: list[dict] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(json.loads(request.content))
        return httpx.Response(200, json={"choices": [{"message": {"role": "assistant", "content": "好"}}]})

    def client():
        return OpenAICompatibleClient(settings, transport=httpx.MockTransport(handler), retry_waits=())

    researcher = Researcher(client(), None, "brief", reasoning_level_getter=lambda: "deep")
    researcher.messages = [{"role": "user", "content": "查一下"}]
    researcher._ask(None)
    worker = Worker(client(), None, "brief", set(), reasoning_level_getter=lambda: "quick")
    worker.messages = [{"role": "user", "content": "做一下"}]
    worker._ask(None)
    assert [body["reasoning_effort"] for body in seen] == ["high", "low"]


def test_stepback_uses_deep_reasoning_intensity(monkeypatch, tmp_path: Path):
    from yuandai import stepback as stepback_module

    settings = cfg.Settings(working_dir=tmp_path, data_dir=tmp_path / "data", verify="off")
    settings.cost = {**settings.cost, "stepback_every": 1}
    main = MockLLM([
        {"role": "assistant", "content": "", "tool_calls": [{"id": "c1", "name": "web_fetch",
                                                                  "arguments": {"url": "https://example.com"}}]},
        {"role": "assistant", "content": "好了", "tool_calls": []},
    ])
    strong = MockLLM([])
    agent = Agent(settings, main, memory=FileMemoryService(settings.memory_file))
    agent.tools._tools["web_fetch"].fn = lambda url: "页面内容"
    agent.strong_llm = strong
    agent.progress = lambda _line: None
    seen: list[str | None] = []
    monkeypatch.setattr(stepback_module, "ask",
                        lambda _llm, _prompt: seen.append(current_reasoning_intensity()) or
                        "进展：有进展\n判断：继续\n理由：可以继续。\n下一步：继续。")

    result = agent.chat("查一下网页")
    assert result.ok and seen == ["deep"]


def test_unsaved_provider_or_model_clears_stale_intensity_status():
    webui = (Path(__file__).resolve().parents[1] / "yuandai" / "webui" / "app.js").read_text(encoding="utf-8")
    assert "function refreshReasoningIntensityStatus()" in webui
    assert '$("#reasoning-intensity-status").textContent = ""' in webui
    assert 'if (current !== savedBase || model !== String(saved.model || "").trim())' in webui
    assert webui.count("refreshReasoningIntensityStatus();") >= 3


def test_settings_save_and_reload_preserve_separate_legacy_options(tmp_path: Path):
    data = tmp_path / "data"
    local_path = data / "settings.local.yaml"
    cfg.write_local_settings({
        "thinking": "off",
        "auto_stronger": False,
        "model_groups": [{"id": "keep", "name": "旧组", "members": []}],
        "main_group": "keep",
    }, local_path)
    config_path = tmp_path / "config.yaml"
    config_path.write_text(f"working_dir: {tmp_path}\ndata_dir: {data}\n", encoding="utf-8")
    state = AppState(config_path=config_path, env_path=tmp_path / ".env", local_path=local_path, environ={})
    with TestClient(create_app(state), base_url="http://127.0.0.1:8765") as client:
        response = client.post("/api/settings", json={
            "provider": "deepseek", "base_url": "https://api.deepseek.com/v1", "model": "deepseek-flash",
            "use": True, "reasoning_intensity": "deep", "permissions": {},
        })
    assert response.status_code == 200, response.text
    returned = response.json()["state"]["settings"]
    assert returned["reasoning_intensity"] == "deep"
    assert returned["reasoning_intensity_status"]["effective"] is None
    saved = cfg.read_local_settings(local_path)
    assert saved["reasoning_intensity"] == "deep"
    assert saved["thinking"] == "off"
    assert saved["auto_stronger"] is False
    assert saved["main_group"] == "keep"
    assert saved["model_groups"][0]["id"] == "keep"

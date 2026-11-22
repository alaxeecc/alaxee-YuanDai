"""模型适配层：统一 OpenAI 兼容接口，模型可替换。"""
from __future__ import annotations

import json
from typing import Any, Protocol

import httpx

from .config import Settings


class LLM(Protocol):
    def chat(self, messages: list[dict], tools: list[dict] | None = None) -> dict:
        """返回 {'role': 'assistant', 'content': str|None, 'tool_calls': [..]}"""
        ...


class OpenAICompatibleClient:
    """任何 OpenAI Chat Completions 兼容端点（DeepSeek / OpenAI / DashScope / Moonshot / Ollama / vLLM）。"""

    def __init__(self, settings: Settings):
        self.settings = settings
        self._http = httpx.Client(
            base_url=settings.base_url,
            timeout=settings.timeout,
            headers={
                "Authorization": f"Bearer {settings.api_key}",
                "Content-Type": "application/json",
            },
        )

    def chat(self, messages: list[dict], tools: list[dict] | None = None) -> dict:
        payload: dict[str, Any] = {
            "model": self.settings.model,
            "messages": messages,
            "temperature": 0.7,
        }
        if tools:
            payload["tools"] = tools
            payload["tool_choice"] = "auto"

        r = self._http.post("/chat/completions", json=payload)
        if r.status_code != 200:
            raise RuntimeError(
                f"模型接口返回 {r.status_code}: {r.text[:500]}\n"
                "请检查 config.yaml 的 base_url / model，以及 API Key 环境变量是否设置。"
            )
        data = r.json()
        choice = data["choices"][0]
        msg = choice.get("message", {})
        tool_calls = []
        for tc in msg.get("tool_calls") or []:
            fn = tc.get("function", {})
            try:
                args = json.loads(fn.get("arguments") or "{}")
            except json.JSONDecodeError:
                args = {}
            tool_calls.append(
                {
                    "id": tc.get("id", ""),
                    "name": fn.get("name", ""),
                    "arguments": args,
                }
            )
        return {
            "role": "assistant",
            "content": msg.get("content"),
            "tool_calls": tool_calls,
        }


class MockLLM:
    """测试用：按脚本返回预设回复，验证 Agent 循环而不需要 API Key。"""

    def __init__(self, script: list[dict]):
        self.script = list(script)

    def chat(self, messages: list[dict], tools: list[dict] | None = None) -> dict:
        if not self.script:
            return {"role": "assistant", "content": "（mock 脚本已耗尽）", "tool_calls": []}
        return self.script.pop(0)

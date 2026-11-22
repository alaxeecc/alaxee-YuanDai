"""模型适配层：统一 OpenAI 兼容接口，模型可替换。

任何提供 OpenAI Chat Completions 兼容接口的服务都能接入：云端 API
（DeepSeek、OpenAI、通义千问 DashScope、Moonshot 等），或本机运行的
Ollama、LM Studio、llama.cpp server、vLLM。换模型只改 config.yaml。

统一返回格式（Agent 只依赖这一种）：
    {
      "role": "assistant",
      "content": str | None,
      "tool_calls": [
        {"id": str, "name": str, "arguments": dict,
         "arguments_raw": str, "arguments_error": str | None}
      ],
    }
发回模型时，用 to_wire_message() 还原成接口要求的标准格式。
"""
from __future__ import annotations

import json
from typing import Any, Protocol

import httpx

from .config import Settings


class LLM(Protocol):
    def chat(self, messages: list[dict], tools: list[dict] | None = None) -> dict:
        """返回上面的统一格式。"""
        ...


def parse_tool_call(tc: dict, index: int) -> dict:
    """把接口返回的一个 tool_call 解析成统一格式。

    - 参数不是合法 JSON 或不是对象时，不偷偷换成空参数，而是记下错误，
      由 Agent 把错误回传给模型，让它重新给出参数。
    - 有些本地模型服务不返回 id；这里补一个，保证工具结果能对应上。
    """
    fn = tc.get("function") or {}
    raw = fn.get("arguments")
    if raw is None:
        raw = "{}"
    elif not isinstance(raw, str):  # 少数服务直接给对象
        raw = json.dumps(raw, ensure_ascii=False)
    args: dict = {}
    error = None
    try:
        parsed = json.loads(raw or "{}")
        if isinstance(parsed, dict):
            args = parsed
        else:
            error = "参数必须是 JSON 对象"
    except json.JSONDecodeError as e:
        error = f"参数不是合法 JSON：{e.msg}（位置 {e.pos}）"
    return {
        "id": tc.get("id") or f"call_{index}",
        "name": fn.get("name") or "",
        "arguments": args,
        "arguments_raw": raw,
        "arguments_error": error,
    }


def to_wire_message(resp: dict) -> dict:
    """把统一格式的 assistant 回复还原成 Chat Completions 标准消息。

    标准要求每个 tool_call 带 type="function"，名字和参数包在 function 里，
    参数是 JSON 字符串。原样回传模型给出的参数字符串，避免改动它的内容。
    """
    msg: dict[str, Any] = {"role": "assistant", "content": resp.get("content")}
    calls = resp.get("tool_calls") or []
    if calls:
        msg["tool_calls"] = [
            {
                "id": c["id"],
                "type": "function",
                "function": {
                    "name": c["name"],
                    "arguments": c.get("arguments_raw")
                    if c.get("arguments_raw") is not None
                    else json.dumps(c.get("arguments") or {}, ensure_ascii=False),
                },
            }
            for c in calls
        ]
    return msg


class OpenAICompatibleClient:
    """任何 OpenAI Chat Completions 兼容端点。"""

    def __init__(self, settings: Settings, transport: httpx.BaseTransport | None = None):
        self.settings = settings
        headers = {"Content-Type": "application/json"}
        if settings.api_key:  # 本地模型通常不需要 key，没有就不发认证头
            headers["Authorization"] = f"Bearer {settings.api_key}"
        self._http = httpx.Client(
            base_url=settings.base_url,
            timeout=settings.timeout,
            headers=headers,
            transport=transport,
        )

    def chat(self, messages: list[dict], tools: list[dict] | None = None) -> dict:
        payload: dict[str, Any] = {
            "model": self.settings.model,
            "messages": messages,
            "temperature": self.settings.temperature,
        }
        if tools:
            payload["tools"] = tools
            payload["tool_choice"] = "auto"

        r = self._http.post("/chat/completions", json=payload)
        if r.status_code != 200:
            raise RuntimeError(
                f"模型接口返回 {r.status_code}: {r.text[:500]}\n"
                "请检查 config.yaml 的 base_url / model，以及 API Key 是否设置。"
            )
        data = r.json()
        choices = data.get("choices") or []
        if not choices:
            raise RuntimeError(f"模型接口没有返回 choices：{str(data)[:500]}")
        msg = choices[0].get("message") or {}
        return {
            "role": "assistant",
            "content": msg.get("content"),
            "tool_calls": [parse_tool_call(tc, i) for i, tc in enumerate(msg.get("tool_calls") or [])],
        }


class MockLLM:
    """测试用：按脚本返回预设回复，并记录每次收到的消息，验证 Agent 循环而不需要 API Key。

    脚本里的 tool_calls 可以只写 id/name/arguments，缺的字段会按统一格式补齐。
    """

    def __init__(self, script: list[dict]):
        self.script = list(script)
        self.calls: list[list[dict]] = []

    def chat(self, messages: list[dict], tools: list[dict] | None = None) -> dict:
        self.calls.append(json.loads(json.dumps(messages, ensure_ascii=False)))
        if not self.script:
            return {"role": "assistant", "content": "（mock 脚本已耗尽）", "tool_calls": []}
        resp = dict(self.script.pop(0))
        calls = []
        for c in resp.get("tool_calls") or []:
            c = dict(c)
            c.setdefault("arguments", {})
            c.setdefault("arguments_raw", json.dumps(c["arguments"], ensure_ascii=False))
            c.setdefault("arguments_error", None)
            calls.append(c)
        resp["tool_calls"] = calls
        return resp

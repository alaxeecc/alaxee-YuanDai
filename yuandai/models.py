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
import time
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


# 临时性错误：请求太频繁、服务暂时不可用、网关超时。等一会儿重试通常就好了。
RETRY_STATUS = {408, 409, 425, 429, 500, 502, 503, 504, 529}
RETRY_WAITS = (2, 5, 12)      # 每次重试前等待的秒数（服务给了 Retry-After 时按它来，最长 30 秒）


def _retry_after(r: httpx.Response) -> float | None:
    v = r.headers.get("retry-after")
    try:
        return max(0.0, float(v)) if v is not None else None
    except ValueError:
        return None


def explain_error(text: str) -> str:
    """把模型接口的常见错误翻译成用户能看懂、知道怎么处理的话（原始信息附在后面）。"""
    t = text or ""
    raw = t[:300]
    if "ConnectError" in t or ("连不上模型服务" in t and "Timeout" not in t):
        return "连不上模型服务。如果是本机模型，请确认 Ollama / LM Studio 已经启动；如果是云端服务，请检查网络（例如代理是否开着）和地址。原始信息：" + raw
    if "Timeout" in t:
        return "连接模型服务超时，请检查网络或稍后再试。原始信息：" + raw
    if "返回 401" in t or "返回 403" in t:
        return "Key 不对、已失效，或没有这个模型的权限（401/403）。请在设置里重新粘贴 Key，或换一个模型。原始信息：" + raw
    if ("返回 400" in t or "返回 404" in t) and ("tool" in t.lower() or "function" in t.lower()):
        return "这个模型不支持工具调用。远黛需要支持工具调用的模型，请在“设置”页换一个。原始信息：" + raw
    if "返回 404" in t:
        return "地址或模型名不对（404）。请在设置里检查模型名，或换一个地址。原始信息：" + raw
    if "返回 429" in t:
        return ("请求太频繁或额度用完了（429）：这个服务限制了调用次数，已自动等待重试仍然不行。"
                "可以过几分钟再试，或换一个额度更多的模型。原始信息：" + raw)
    if any(f"返回 {c}" in t for c in (500, 502, 503, 504, 529)):
        return "模型服务暂时出错（5xx），已自动重试仍然不行，请稍后再试或换一个模型。原始信息：" + raw
    if "返回 " in t:
        return "模型服务返回了错误。请在“设置”页检查地址、模型名和 API Key。原始信息：" + raw
    return raw


class OpenAICompatibleClient:
    """任何 OpenAI Chat Completions 兼容端点。"""

    def __init__(self, settings: Settings, transport: httpx.BaseTransport | None = None,
                 retry_waits: tuple[float, ...] = RETRY_WAITS):
        self.settings = settings
        self.retry_waits = retry_waits
        self._sleep = time.sleep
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

        r = None
        for attempt in range(len(self.retry_waits) + 1):
            last = attempt == len(self.retry_waits)
            try:
                r = self._http.post("/chat/completions", json=payload)
            except (httpx.TimeoutException, httpx.NetworkError) as e:
                if last:
                    raise RuntimeError(f"连不上模型服务（重试 {attempt} 次后仍失败）：{type(e).__name__}: {e}") from e
                self._sleep(self.retry_waits[attempt])
                continue
            if r.status_code in RETRY_STATUS and not last:
                wait = _retry_after(r)
                self._sleep(min(30.0, wait if wait is not None else self.retry_waits[attempt]))
                continue
            break
        if r.status_code != 200:
            # 原因说明由 explain_error 按错误类型给出（429 和 401 的处理办法完全不同）
            raise RuntimeError(f"模型接口返回 {r.status_code}: {r.text[:500]}")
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

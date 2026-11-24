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

import inspect
import json
import re
import threading
import time
from collections.abc import Callable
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
RETRY_WAITS = (2, 5, 12)      # 对话：每次重试前等待的秒数（服务给了 Retry-After 时按它来，最长 30 秒）
# 评估在后台跑，可以多等：免费服务常按“每分钟几次”限流，要等过一分钟的窗口才有用
PATIENT_RETRY_WAITS = (5, 15, 30, 60, 60)


class Pacer:
    """同一个模型（地址 + 模型名 + Key）共用的调用节奏。

    被限流（429）后自动拉开两次调用的间隔（2 → 4 → 8 … 最长 20 秒），之后每次成功慢慢缩短。
    这样一套评估连续调用几十次时，不会一直撞在限流上。"""

    MAX_GAP = 20.0

    def __init__(self) -> None:
        self.gap = 0.0
        self.next_at = 0.0
        self.lock = threading.Lock()

    def reserve(self) -> float:
        """占一个调用时间点，返回需要先等的秒数。"""
        with self.lock:
            now = time.monotonic()
            at = max(now, self.next_at)
            self.next_at = at + self.gap
            return at - now

    def limited(self) -> None:
        with self.lock:
            self.gap = min(self.MAX_GAP, max(2.0, self.gap * 2))
            self.next_at = max(self.next_at, time.monotonic() + self.gap)

    def ok(self) -> None:
        with self.lock:
            self.gap = 0.0 if self.gap < 0.5 else self.gap * 0.85


_PACERS: dict[tuple, Pacer] = {}
_PACERS_LOCK = threading.Lock()


def pacer_for(settings: Settings) -> Pacer:
    key = (settings.base_url.rstrip("/"), settings.model, hash(settings.api_key))
    with _PACERS_LOCK:
        return _PACERS.setdefault(key, Pacer())


_THINK = re.compile(r"<think>.*?</think>\s*", re.S | re.I)


def strip_thinking(text: str | None) -> str | None:
    """有些推理模型把思考过程用 <think>…</think> 放在回答前面：只保留真正的回答。"""
    if not text or "<think>" not in text.lower():
        return text
    out = _THINK.sub("", text)
    if "<think>" in out.lower():          # 思考没写完就结束了：后面没有回答
        out = out[:out.lower().index("<think>")]
    return out.strip()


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


class _NoStream(Exception):
    """接口不接受 stream 参数。"""


def _unify(msg: dict) -> dict:
    return {
        "role": "assistant",
        "content": strip_thinking(msg.get("content")),
        "tool_calls": [parse_tool_call(tc, i) for i, tc in enumerate(msg.get("tool_calls") or [])],
    }


def accepts_on_text(client: Any) -> bool:
    """这个模型客户端能不能边写边传（测试里的假模型、旧的接入可能不能）。"""
    try:
        return "on_text" in inspect.signature(client.chat).parameters
    except (TypeError, ValueError, AttributeError):
        return False


def chat_with(client: Any, messages: list[dict], tools: list[dict] | None,
              on_text: Callable[[str], None] | None) -> dict:
    """能边写边传就边写边传；不能就一次性返回，再把整段交给 on_text。"""
    if on_text is None:
        return client.chat(messages, tools)
    if accepts_on_text(client):
        return client.chat(messages, tools, on_text=on_text)
    resp = client.chat(messages, tools)
    if resp.get("content"):
        on_text(resp["content"])
    return resp


class OpenAICompatibleClient:
    """任何 OpenAI Chat Completions 兼容端点。"""

    def __init__(self, settings: Settings, transport: httpx.BaseTransport | None = None,
                 retry_waits: tuple[float, ...] = RETRY_WAITS, max_wait: float = 30.0,
                 pacer: Pacer | None = None):
        self.settings = settings
        self.retry_waits = retry_waits
        self.max_wait = max_wait
        self.pacer = pacer if pacer is not None else pacer_for(settings)
        self._sleep = time.sleep
        # 等待时通知界面（秒数, 第几次重试, 原因），让用户知道是在等限流而不是卡住了
        self.on_wait: Any = None
        # 累计用掉的 token（接口在回复里报告了才有；边写边传的回复大多不报告）。评估 Skills 时用来比较花费
        self.usage = {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0, "reported": 0}
        headers = {"Content-Type": "application/json"}
        if settings.api_key:  # 本地模型通常不需要 key，没有就不发认证头
            headers["Authorization"] = f"Bearer {settings.api_key}"
        self._http = httpx.Client(
            base_url=settings.base_url,
            timeout=settings.timeout,
            headers=headers,
            transport=transport,
        )

    def chat(self, messages: list[dict], tools: list[dict] | None = None,
             on_text: Callable[[str], None] | None = None) -> dict:
        """问一次模型。on_text：边写边把回答的文字片段交给它（语音对话用：写出第一句就能开始说）。

        on_text 抛出异常（例如任务已经被停下）会中止这次读取。接口不支持边写边传时自动改回一次性返回。
        """
        payload: dict[str, Any] = {
            "model": self.settings.model,
            "messages": messages,
            "temperature": self.settings.temperature,
        }
        if tools:
            payload["tools"] = tools
            payload["tool_choice"] = "auto"
        if on_text is not None:
            try:
                return self._request(dict(payload, stream=True), on_text)
            except _NoStream:
                pass        # 这个接口不接受 stream：下面一次性返回，整段交给 on_text
            resp = self._request(payload, None)
            if resp.get("content"):
                on_text(resp["content"])
            return resp
        return self._request(payload, None)

    def _request(self, payload: dict, on_text: Callable[[str], None] | None) -> dict:
        r = None
        for attempt in range(len(self.retry_waits) + 1):
            last = attempt == len(self.retry_waits)
            pause = self.pacer.reserve()
            if pause > 0:
                self._sleep(pause)
            sent = {"any": False}
            try:
                if on_text is None:
                    r = self._http.post("/chat/completions", json=payload)
                else:
                    with self._http.stream("POST", "/chat/completions", json=payload) as r:
                        if r.status_code == 200:
                            self.pacer.ok()
                            return self._read_stream(r, on_text, sent)
                        r.read()
                        if r.status_code in (400, 422):
                            raise _NoStream()      # 可能是不支持边写边传：改回一次性返回再试（真有错时那次会报出来）
            except (httpx.TimeoutException, httpx.NetworkError, httpx.RemoteProtocolError) as e:
                if last or sent["any"]:     # 已经说出去一部分：不能从头再来（会重复），报错
                    raise RuntimeError(f"连不上模型服务（重试 {attempt} 次后仍失败）：{type(e).__name__}: {e}") from e
                self._wait(self.retry_waits[attempt], attempt + 1, "连接失败")
                continue
            if r.status_code == 429:
                self.pacer.limited()
            if r.status_code in RETRY_STATUS and not last:
                wait = _retry_after(r)
                self._wait(min(self.max_wait, wait if wait is not None else self.retry_waits[attempt]), attempt + 1,
                           "被限流" if r.status_code == 429 else f"服务暂时出错（{r.status_code}）")
                continue
            break
        if r.status_code == 200:
            self.pacer.ok()
        if r.status_code != 200:
            # 原因说明由 explain_error 按错误类型给出（429 和 401 的处理办法完全不同）
            raise RuntimeError(f"模型接口返回 {r.status_code}: {r.text[:500]}")
        data = r.json()
        self._count_usage(data.get("usage"))
        choices = data.get("choices") or []
        if not choices:
            raise RuntimeError(f"模型接口没有返回 choices：{str(data)[:500]}")
        return _unify(choices[0].get("message") or {})

    def _count_usage(self, usage: Any) -> None:
        if not isinstance(usage, dict):
            return
        for k in ("prompt_tokens", "completion_tokens", "total_tokens"):
            v = usage.get(k)
            if isinstance(v, (int, float)):
                self.usage[k] += int(v)
        self.usage["reported"] += 1

    @staticmethod
    def _read_stream(r: httpx.Response, on_text: Callable[[str], None], sent: dict) -> dict:
        """读边写边传的回答（SSE）：文字片段马上交给 on_text，工具调用按编号拼起来。"""
        if "text/event-stream" not in (r.headers.get("content-type") or ""):
            r.read()                         # 有的服务忽略 stream，直接一次性返回
            choices = r.json().get("choices") or []
            if not choices:
                raise RuntimeError(f"模型接口没有返回 choices：{r.text[:500]}")
            msg = _unify(choices[0].get("message") or {})
            if msg.get("content"):
                sent["any"] = True
                on_text(msg["content"])
            return msg
        content: list[str] = []
        calls: dict[int, dict] = {}
        for line in r.iter_lines():
            line = line.strip()
            if not line.startswith("data:"):
                continue
            data = line[5:].strip()
            if data == "[DONE]":
                break
            try:
                chunk = json.loads(data)
            except ValueError:
                continue
            if chunk.get("error"):
                raise RuntimeError(f"模型接口返回错误：{str(chunk['error'])[:500]}")
            for ch in chunk.get("choices") or []:
                delta = ch.get("delta") or {}
                text = delta.get("content")
                if isinstance(text, str) and text:
                    content.append(text)
                    sent["any"] = True
                    on_text(text)
                for tc in delta.get("tool_calls") or []:
                    i = tc.get("index", len(calls))
                    c = calls.setdefault(i, {"id": "", "type": "function", "function": {"name": "", "arguments": ""}})
                    if tc.get("id"):
                        c["id"] = tc["id"]
                    fn = tc.get("function") or {}
                    if fn.get("name"):
                        c["function"]["name"] += fn["name"]
                    if fn.get("arguments"):
                        a = fn["arguments"]
                        c["function"]["arguments"] += a if isinstance(a, str) else json.dumps(a, ensure_ascii=False)
        return _unify({"content": "".join(content) or None, "tool_calls": [calls[k] for k in sorted(calls)]})

    def _wait(self, seconds: float, attempt: int, reason: str) -> None:
        if self.on_wait:
            try:
                self.on_wait(seconds, attempt, reason)
            except Exception:  # noqa: BLE001 — 通知失败不影响重试
                pass
        self._sleep(seconds)


class MockLLM:
    """测试用：按脚本返回预设回复，并记录每次收到的消息，验证 Agent 循环而不需要 API Key。

    脚本里的 tool_calls 可以只写 id/name/arguments，缺的字段会按统一格式补齐。
    """

    def __init__(self, script: list[dict]):
        self.script = list(script)
        self.calls: list[list[dict]] = []

    stream_delay = 0.0     # 边写边传时每个片段之间等多久（测试“写出第一句就开始说”）

    def chat(self, messages: list[dict], tools: list[dict] | None = None,
             on_text: Callable[[str], None] | None = None) -> dict:
        self.calls.append(json.loads(json.dumps(messages, ensure_ascii=False)))
        if not self.script:
            return {"role": "assistant", "content": "（mock 脚本已耗尽）", "tool_calls": []}
        resp = dict(self.script.pop(0))
        if on_text is not None and resp.get("content"):
            text = resp["content"]
            for i in range(0, len(text), 4):
                if self.stream_delay:
                    time.sleep(self.stream_delay)
                on_text(text[i:i + 4])
            resp["content"] = strip_thinking(text)
        calls = []
        for c in resp.get("tool_calls") or []:
            c = dict(c)
            c.setdefault("arguments", {})
            c.setdefault("arguments_raw", json.dumps(c["arguments"], ensure_ascii=False))
            c.setdefault("arguments_error", None)
            calls.append(c)
        resp["tool_calls"] = calls
        return resp

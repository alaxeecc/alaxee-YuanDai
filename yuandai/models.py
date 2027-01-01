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

import contextvars
import inspect
import json
import os
import re
import threading
import time
from collections.abc import Callable
from typing import Any, Protocol
from urllib.parse import urlparse

import httpx

from . import api_health, net
from . import usage as usage_mod
from .config import Settings
from .thinking_intensity import resolve as resolve_thinking_intensity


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
    if isinstance(resp.get("reasoning_content"), str) and resp["reasoning_content"]:
        # 思考模式的 DeepSeek V4：用过工具的那几步，它想的内容要原样传回去，不然下一次直接报 400（LLM._wire 决定发不发）
        msg["reasoning_content"] = resp["reasoning_content"]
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
MEMORY_ERROR = re.compile(r"outofdevicememory|out of memory|failed to allocate|unable to allocate|cudamalloc failed", re.I)
# 本机大脑出了它自己能修的毛病（显存不够）时调用：local_trouble(地址, 错误内容) → True = 修好了（重开好了），可以马上再问一次
local_trouble: "Callable[[str, str], bool] | None" = None
# 远黛自己的本机大脑每答完一次，把 llama.cpp 报的 timings（这次新读了多少词、写了多少词、各用了多久）交给它（local_brain.note_timings）
timings_sink: "Callable[[dict], None] | None" = None
# 本机模型的完整文件名（不含路径）、上下文容量
local_label: "Callable[[], str] | None" = None
local_ctx: "Callable[[], int] | None" = None
# 每次发给远黛自己的本机大脑之前：slot_keeper(payload, 是不是聊天那段)。聊天那段要被挤掉前存到硬盘、下一句读回来（brain_slot.py）
slot_keeper: "Callable[[dict, bool], str] | None" = None


# 她回答他时最近发给本机大脑的几次请求（每条消息 JSON 化）：下一次和哪次开头最像、从哪里开始不一样——
# 看引擎为什么要重读一大段（系统说明变了？前面的对话变了？），设置页“实际聊天”里说给他听
_sent: list[list[str]] = []
_sent_lock = threading.Lock()
SENT_KEEP = 4
# changed 的取值：""（只在后面加了新的，前面都接着用）、"last"（上次最后一条变了）、"window"（前面的对话变了：窗口往后跳、
# 早前的话换成笔记、背景太多拿掉一些）、"system"（系统说明变了）、"other"（另一件事：检查、看图……和聊天不是同一段）
# "first"（开远黛以后第一次，没得比）
CHANGED = ("", "last", "window", "system", "other", "first")


def _msg_keys(messages: list) -> list[str]:
    out = []
    for m in messages or []:
        try:
            out.append(json.dumps(m, ensure_ascii=False, sort_keys=True))
        except (TypeError, ValueError):
            out.append(repr(m))
    return out


def _common(a: str, b: str) -> int:
    n = min(len(a), len(b))
    i = 0
    while i < n and a[i] == b[i]:
        i += 1
    return i


def prompt_change(prev: list[str], new: list[str]) -> tuple[str, int]:
    """new 和 prev 比，从哪里开始不一样：（原因，开头相同的字数）。"""
    same = 0
    for i, old in enumerate(prev):
        if i >= len(new):
            return "last", same
        if new[i] != old:
            if i == 0:
                c = _common(old, new[0])
                return ("system" if c >= len(old) * 0.3 else "other"), c
            return ("last" if i == len(prev) - 1 else "window"), same + _common(old, new[i])
        same += len(old)
    return "", same


def note_sent(messages: list) -> str:
    """发给本机大脑一次（在回答他的时候）：和最近发过的哪次最像、为什么前面有变化（CHANGED）。"""
    new = _msg_keys(messages)
    with _sent_lock:
        if not _sent:
            _sent.append(new)
            return "first"
        best = ("other", -1)
        for prev in _sent:
            why, same = prompt_change(prev, new)
            if same >= best[1]:                  # 一样像：和最近那次比
                best = (why, same)
        _sent.append(new)
        del _sent[:-SENT_KEEP]
    return best[0] if best[1] >= 0 else "other"


def prompt_shape(payload: dict) -> dict:
    """这次发给本机大脑的由什么组成（字数）：人设和背景（system）、对话和工具来回、工具说明。
    开发者照着看每句开头那两三万个词是哪部分占的、该减哪里（12-02：开了浏览器一次 3.4 万个词）。"""
    msgs = payload.get("messages") or []
    size = lambda x: len(json.dumps(x, ensure_ascii=False))   # noqa: E731
    try:
        system = sum(len(str(m.get("content") or "")) for m in msgs if m.get("role") == "system")
        tools = payload.get("tools") or []
        top = sorted(((size(t), (t.get("function") or {}).get("name", "")) for t in tools), reverse=True)[:5]
        return {"system": system, "talk": sum(size(m) for m in msgs if m.get("role") != "system"), "n": len(msgs),
                "tools": len(tools), "tools_chars": size(tools) if tools else 0, "top_tools": [[n, c] for c, n in top]}
    except (TypeError, ValueError):
        return {}


def _report_timings(t: Any, changed: str | None = None, payload: dict | None = None) -> None:
    if timings_sink is not None and isinstance(t, dict):
        if changed is not None:
            t = {**t, "changed": changed}
        if payload is not None:
            t = {**t, "shape": prompt_shape(payload)}
        try:
            timings_sink(t)
        except Exception:  # noqa: BLE001
            pass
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

    def available_for_optional(self) -> bool:
        """限流期间不让可选请求排队或占用主请求的时间点。"""
        with self.lock:
            return not self.gap and self.next_at <= time.monotonic()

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


# ---------------------------------------------------------------- 写成文字的工具调用（2026-12-04）
# 有的模型 / 服务没把工具调用放进 tool_calls，而是当成正文写出来（DeepSeek 的 <｜DSML｜function_calls>、
# <｜tool▁calls▁begin｜>，Qwen 的 <tool_call>）——尤其是这次没给工具时（到点说的话、主动说话），它照样想开浏览器。
# 这些字绝不能发给他：从正文里剪掉；看得懂的转成真正的 tool_calls（聊天里她照样能去做）。
_BAR = r"\s*[｜|]\s*"
TOOL_MARKUP = re.compile(
    rf"<{_BAR}DSML{_BAR}|<{_BAR}tool▁calls?▁begin{_BAR}>|<tool_call>|<function_calls>\s*<invoke\b", re.I)
_MARK_HEADS = ("<｜", "<|", "<tool_call>", "<function_calls>")
_DSML_INVOKE = re.compile(rf"<{_BAR}DSML{_BAR}\s*invoke\s+name\s*=\s*\"([^\"]+)\"\s*>(.*?)(?:</{_BAR}DSML{_BAR}\s*invoke\s*>|$)",
                          re.S | re.I)
_DSML_PARAM = re.compile(rf"<{_BAR}DSML{_BAR}\s*parameter\s+name\s*=\s*\"([^\"]+)\"(?:\s+string\s*=\s*\"(\w+)\")?\s*>"
                         rf"(.*?)</{_BAR}DSML{_BAR}\s*parameter\s*>", re.S | re.I)
_DS_CALL = re.compile(rf"<{_BAR}tool▁call▁begin{_BAR}>(.*?)(?:<{_BAR}tool▁call▁end{_BAR}>|$)", re.S)
_DS_SEP = re.compile(rf"<{_BAR}tool▁sep{_BAR}>")
_QWEN_CALL = re.compile(r"<tool_call>(.*?)(?:</tool_call>|$)", re.S)
_XML_INVOKE = re.compile(r"<invoke\s+name\s*=\s*\"([^\"]+)\"\s*>(.*?)(?:</invoke>|$)", re.S)
_XML_PARAM = re.compile(r"<parameter\s+name\s*=\s*\"([^\"]+)\"\s*>(.*?)</parameter>", re.S)


def _value(raw: str, as_string: bool | None) -> Any:
    raw = raw.strip()
    if as_string:
        return raw
    try:
        return json.loads(raw)
    except ValueError:
        return raw


def _json_obj(text: str) -> dict | None:
    t = re.sub(r"^```\w*\s*|\s*```$", "", text.strip())
    a, b = t.find("{"), t.rfind("}")
    if a < 0 or b < a:
        return None
    try:
        v = json.loads(t[a:b + 1])
    except ValueError:
        return None
    return v if isinstance(v, dict) else None


def _parse_text_calls(markup: str) -> list[tuple[str, dict]]:
    calls: list[tuple[str, dict]] = []
    for name, body in _DSML_INVOKE.findall(markup):
        calls.append((name.strip(), {k.strip(): _value(v, None if s == "" else s.lower() == "true")
                                     for k, s, v in _DSML_PARAM.findall(body)}))
    for body in _DS_CALL.findall(markup):
        parts = _DS_SEP.split(body, maxsplit=2)
        if parts and parts[0].strip() == "function" and len(parts) > 1:
            parts = parts[1:]
        head, rest = parts[0], (parts[1] if len(parts) > 1 else "")
        name, _, tail = head.strip().partition("\n")
        args = _json_obj(rest or tail)
        if name.strip():
            calls.append((name.strip(), args or {}))
    for body in _QWEN_CALL.findall(markup):
        obj = _json_obj(body)
        if obj and isinstance(obj.get("name"), str):
            args = obj.get("arguments", obj.get("parameters")) or {}
            if isinstance(args, str):
                args = _json_obj(args) or {}
            calls.append((obj["name"], args if isinstance(args, dict) else {}))
    if "<function_calls>" in markup:
        for name, body in _XML_INVOKE.findall(markup):
            calls.append((name.strip(), {k.strip(): _value(v, None) for k, v in _XML_PARAM.findall(body)}))
    return calls


def split_text_tool_calls(text: str | None) -> tuple[str | None, list[dict]]:
    """正文里写成文字的工具调用 → (剪掉以后的正文, 接口格式的 tool_calls)。没有就原样返回。
    标记后面的字一律不要（多半是工具调用剩下的部分），只留标记前面那段话。"""
    if not text:
        return text, []
    m = TOOL_MARKUP.search(text)
    if m is None:
        return text, []
    calls = [{"id": f"call_text_{i}", "type": "function",
              "function": {"name": name, "arguments": json.dumps(args, ensure_ascii=False)}}
             for i, (name, args) in enumerate(_parse_text_calls(text[m.start():]))]
    return text[:m.start()].rstrip() or None, calls


class MarkupGuard:
    """边写边传的正文：一出现写成文字的工具调用，后面的字就不再往外传（聊天里、通知里都看不到那串标记）。
    末尾可能是还没传完的标记开头（"<｜"）时先压着，等下一段来了再判断。"""

    HOLD = 24

    def __init__(self, emit: Callable[[str], None] | None):
        self._emit, self.buf, self.stopped = emit, "", False

    def feed(self, s: str) -> None:
        if self.stopped or not s:
            return
        self.buf += s
        m = TOOL_MARKUP.search(self.buf)
        if m is not None:
            self.stopped = True
            out, self.buf = self.buf[:m.start()].rstrip(), ""
            self._out(out)
            return
        cut = len(self.buf)
        j = self.buf.rfind("<", max(0, len(self.buf) - self.HOLD))
        if j >= 0 and ">" not in self.buf[j:]:
            tail = self.buf[j:]
            if any(h.startswith(tail[:len(h)]) for h in _MARK_HEADS) or tail.startswith(("<｜", "<|")):
                cut = j                                   # 可能是标记的开头：先不传
        out, self.buf = self.buf[:cut], self.buf[cut:]
        self._out(out)

    def end(self) -> None:
        if not self.stopped and self.buf:
            out, self.buf = self.buf, ""
            self._out(out)

    def _out(self, s: str) -> None:
        if s and self._emit:
            self._emit(s)


class StreamAbandoned(Exception):
    """这一步已经被停下 / 超时了：不再要模型后面写的字（由边写边传的回调抛出，中止读取）。"""


# ---------------------------------------------------------------- 想不想（本机模型的思考模式）
_think = threading.local()


def thinking(flag: bool | None, fn: Callable[[], Any]) -> Any:
    """在“想 / 不想”下做 fn（fn 里发给本机模型的请求带上 enable_thinking）。None = 不管，跟着模型程序的设置。
    想多久不设上限（12-07 他：能等多久不是固定的，也要看事情大小；卡着时间想不完就答会答错）。"""
    prev = getattr(_think, "flag", None)
    _think.flag = flag
    try:
        return fn()
    finally:
        _think.flag = prev


def fresh(fn: Callable[[], Any]) -> Any:
    """fn 里发给本机大脑的请求不用缓存（cache_prompt=false）：整段重新读。刚才的回答不对劲（把上一句又说一遍）时重问用。"""
    prev = getattr(_think, "fresh", False)
    _think.fresh = True
    try:
        return fn()
    finally:
        _think.fresh = prev


def current_fresh() -> bool:
    return bool(getattr(_think, "fresh", False))


class _ThinkLoop(Exception):
    """想的时候原地打转（同一段话一遍遍重复）：本机小模型偶尔会这样，再想下去也不会有结果。"""


class LoopWatch:
    """盯着思考过程：最后一段话在最近的几千字里重复了很多遍 = 原地打转。只看重复，不看长短——
    想得久不是问题（12-07 他：先保证正确再求快），一直在重复才是。"""

    TAIL, WINDOW, TIMES, EVERY = 120, 6000, 6, 800

    def __init__(self):
        self.text = ""
        self._next = self.TAIL * self.TIMES

    def feed(self, delta: str) -> bool:
        self.text = (self.text + (delta or ""))[-self.WINDOW:]
        n = len(self.text)
        self._next -= len(delta or "")
        if self._next > 0 or n < self.TAIL * self.TIMES:
            return False
        self._next = self.EVERY
        tail = self.text[-self.TAIL:]
        return len(set(tail)) > 3 and self.text.count(tail) >= self.TIMES


# 她正在回答他（agent 的一轮）：远黛自己的本机大脑上，后台的事（整理记忆、过日子、主动说话……）等这一轮做完再发。
# 慢的电脑上两件事一起算，聊天要慢一倍；而且后台的请求会挤掉聊天记着的提示，她下一步又得从头读一遍。
_fg = {"n": 0}
_fg_lock = threading.Lock()
BACKGROUND_WAIT = 300.0     # 后台的事最多等这么久（秒），再久就照常发
# 不急的后台的事（12-06）：他停下来 QUIET 秒以后才发，不在两句话之间占着引擎（他一开口就得排队）。
# 最多等 DEFER_WAIT 秒（他一直在聊也总得做）。到点提醒、听懂他说的话、看图这些是他等着要的，不在里面；
# 复盘、练习、上网、修程序是一整个任务（里面有“多久没动静算卡住”），中途干等会被当成卡住，也不在里面。
QUIET = float(os.environ.get("YUANDAI_LOCAL_QUIET") or 180)
DEFER_WAIT = 900.0
DEFERRABLE = {"记这次聊天", "整理记忆", "过日子", "从弯路里学", "自己出题"}


def foreground_turn(call: Callable[[], Any]) -> Any:
    """call 是她在回答他（同一个线程里发的请求都不用等）。"""
    with _fg_lock:
        _fg["n"] += 1
    prev = getattr(_think, "fg", False)
    _think.fg = True
    try:
        return call()
    finally:
        _think.fg = prev
        with _fg_lock:
            _fg["n"] -= 1
            _fg["last"] = time.monotonic()


def inherit_foreground(fn: Callable[[], Any]) -> Callable[[], Any]:
    """要交给别的线程做的 fn（agent.wait_for）：在回答他的线程里交出去的，到那个线程也算在回答他（不然它等自己，卡住）。"""
    if not _is_foreground():
        return fn

    def run() -> Any:
        prev = getattr(_think, "fg", False)
        _think.fg = True
        try:
            return fn()
        finally:
            _think.fg = prev
    return run


def _is_foreground() -> bool:
    return bool(getattr(_think, "fg", False) or getattr(_think, "progress", None) is not None)


def wait_for_foreground(limit: float = BACKGROUND_WAIT) -> float:
    """后台的请求：她正在回答他就等她答完。返回等了几秒。"""
    if _is_foreground():
        return 0.0
    t0 = time.monotonic()
    if usage_mod.current_purpose() in DEFERRABLE:        # 不急的：等他停下来一阵子
        def waiting() -> bool:
            return _fg["n"] > 0 or time.monotonic() - float(_fg.get("last") or -1e9) < QUIET
        limit = max(limit, DEFER_WAIT)
    else:
        def waiting() -> bool:
            return _fg["n"] > 0
    while waiting() and time.monotonic() - t0 < limit:
        time.sleep(0.2)
    return time.monotonic() - t0


def with_progress(fn: Callable[..., None] | None, call: Callable[[], Any]) -> Any:
    """call 里发给本机大脑的请求：它读提示读到哪了（这次要读的读完了几个词、一共几个、用了几秒；
    fn 收四个参数的话，第四个是前面上次读过、直接接着用的词数）交给 fn。
    本机模型读一长段提示可能要一两分钟，这期间什么都不输出——有了这个界面能显示“正在读 45%”。"""
    prev = getattr(_think, "progress", None)
    _think.progress = fn
    try:
        return call()
    finally:
        _think.progress = prev


def current_progress() -> Callable[..., None] | None:
    return getattr(_think, "progress", None)


def with_first(fn: Callable[[], None] | None, call: Callable[[], Any]) -> Any:
    """call 里问模型时，模型第一次有输出（第一个字 / 第一段思考 / 第一段工具参数）就调一次 fn。
    routing 的首字守护靠它：还没出字就超过平时好几倍，悄悄换下一个。fn 抛出的异常会中止这次读取。"""
    prev = getattr(_think, "first", None)
    _think.first = fn
    try:
        return call()
    finally:
        _think.first = prev


def _first_out() -> None:
    fn = getattr(_think, "first", None)
    if fn is not None:
        fn()


def carry(fn: Callable[[], Any]) -> Callable[[], Any]:
    """把 fn 交给另一个线程做时，带上这个线程的设置：想不想、前台、读提示进度、这一句的运行数据、记账用途、contextvars。"""
    mine = dict(_think.__dict__)
    purpose = dict(usage_mod._tls.__dict__)
    ctx = contextvars.copy_context()

    def run() -> Any:
        _think.__dict__.update(mine)
        usage_mod._tls.__dict__.update(purpose)
        return ctx.run(fn)
    return run


def partial_of(e: BaseException) -> dict | None:
    """写到一半断了的那次：已经写出来的字（{"text", "calls"}；calls = 已经开始写工具调用了）。没有就是 None。"""
    got = getattr(e, "partial", None)
    return got if isinstance(got, dict) else None


def _partial(content: list[str], calls: dict) -> dict:
    text = "".join(content)
    has_calls = bool(calls) or bool(split_text_tool_calls(text)[1]) or "<tool_call" in text or "<function" in text
    return {"text": strip_thinking(text) or "", "calls": has_calls}


# ---------- 这一句的运行数据（12-06 他：每秒写多少 token 这类数据要直接看得到）
# 回复下方固定显示总 token、用时和生成速度。
# 一句里可能问好几次模型（用工具）：写的 token 和写的时间都加起来算速度，等多久按第一次算。
def new_stats() -> dict:
    return {"calls": 0, "write_n": 0, "write_s": 0.0, "read_n": 0, "read_s": 0.0, "cache_n": 0, "think_n": 0,
            "ttft": None, "model": "", "local": False, "finish": "", "used": 0, "ctx": 0, "approx": False,
            "live_tps": None}


def with_stats(acc: dict | None, call: Callable[[], Any]) -> Any:
    """call 里问模型的每一次，读写各多少、多快记进 acc（new_stats）。"""
    prev = getattr(_think, "stats", None)
    _think.stats = acc
    try:
        return call()
    finally:
        _think.stats = prev


def current_stats() -> dict | None:
    return getattr(_think, "stats", None)


def _live_tick(timings: Any = None) -> None:
    """流式片段不等于 token；只使用引擎报告的实时速度。"""
    acc = current_stats()
    if acc is not None and isinstance(timings, dict):
        speed = _num(timings, "predicted_per_second")
        if speed > 0:
            acc["live_tps"] = round(speed, 1)


def _num(d: Any, k: str) -> float:
    try:
        return float((d or {}).get(k) or 0)
    except (TypeError, ValueError, AttributeError):
        return 0.0


def note_call_stats(asked: str, local: bool, route: dict | None, t0: float, first: float, end: float,
                    usage: Any, timings: Any, finish: str = "") -> None:
    """优先使用引擎计时；兼容接口按首字到结束估算，整包返回则用请求总耗时。"""
    acc = current_stats()
    if acc is None:
        return
    route = route or {}
    acc["calls"] += 1
    label = str(route.get("served") or asked or "")
    if asked == "yuandai-brain" and local_label is not None:
        try:
            label = local_label() or label
        except Exception:  # noqa: BLE001
            pass
    acc["model"], acc["local"] = label, bool(local)
    if acc["ttft"] is None and first and t0 and first >= t0:
        acc["ttft"] = round(first - t0, 2)
    if isinstance(timings, dict) and (timings.get("predicted_n") is not None or timings.get("prompt_n") is not None):
        wn, rn, cn = int(_num(timings, "predicted_n")), int(_num(timings, "prompt_n")), int(_num(timings, "cache_n"))
        acc["write_n"] += wn
        write_s = _num(timings, "predicted_ms") / 1000
        if wn > 0 and write_s <= 0:
            acc["missing_write_time"] = True
        elif wn > 0:
            acc["write_s"] += write_s
        acc["read_n"] += rn
        acc["read_s"] += _num(timings, "prompt_ms") / 1000
        # 引擎的 prompt_n 不含缓存；兼容接口的 prompt_tokens 已包含。多次调用逐次汇总。
        acc["cache_n"] += cn
        acc["extra_input"] = acc.get("extra_input", 0) + cn
        acc["used"] = max(acc["used"], rn + cn + wn)
    elif isinstance(usage, dict):
        wn, rn = int(_num(usage, "completion_tokens")), int(_num(usage, "prompt_tokens"))
        # 有的接口只报总量。保留未拆分的部分，不把它当作输出计算速度。
        if usage.get("prompt_tokens") is None or usage.get("completion_tokens") is None:
            extra = max(0, int(_num(usage, "total_tokens")) - rn - wn)
            acc["unsplit"] = acc.get("unsplit", 0) + extra
        acc["write_n"] += wn
        if wn > 0:
            acc["write_s"] += max(end - first, 0.05) if first and end > first else max(end - t0, 0.05)
        acc["read_n"] += rn
        acc["used"] = max(acc["used"], rn + wn)
        acc["approx"] = True
        details = usage.get("completion_tokens_details") or {}
        acc["think_n"] += int(_num(details, "reasoning_tokens"))
        cached = usage.get("prompt_tokens_details") or {}
        acc["cache_n"] += int(_num(cached, "cached_tokens"))
    if finish:
        acc["finish"] = str(finish)
    if local and asked == "yuandai-brain" and local_ctx is not None:
        try:
            acc["ctx"] = int(local_ctx() or 0)
        except Exception:  # noqa: BLE001
            pass


def stats_brief(acc: dict | None, total: float | None = None, tools: int = 0) -> dict:
    """汇总本轮调用，供回复统计和对话记录使用。没有调用时返回空字典。"""
    if not acc or not acc.get("calls"):
        return {}
    out: dict[str, Any] = {"model": acc.get("model") or "", "local": bool(acc.get("local"))}
    wn, ws = int(acc.get("write_n") or 0), float(acc.get("write_s") or 0)
    if wn > 0:
        out["out"] = wn
    if wn > 0 and ws > 0 and not acc.get("missing_write_time"):
        out["tps"] = round(wn / ws, 1)
        out["out_s"] = round(ws, 1)
    rn, rs = int(acc.get("read_n") or 0), float(acc.get("read_s") or 0)
    if acc.get("cache_n"):
        out["input_total"] = rn + acc.get("extra_input", 0)
    if acc.get("unsplit"):
        out["total_tokens"] = rn + acc.get("extra_input", 0) + wn + acc["unsplit"]
    if rn > 0:
        out["in"] = rn
        if rs > 0:
            out["in_s"], out["in_tps"] = round(rs, 1), round(rn / rs)
    for k, name in (("cache_n", "reused"), ("think_n", "think"), ("used", "used"), ("ctx", "ctx")):
        if acc.get(k):
            out[name] = int(acc[k])
    if acc.get("ttft") is not None:
        out["ttft"] = round(float(acc["ttft"]), 1)
    if total is not None:
        out["total"] = round(float(total), 1)
    if acc.get("finish"):
        out["finish"] = acc["finish"]
    if acc.get("approx"):
        out["approx"] = True
    if acc.get("calls", 0) > 1:
        out["calls"] = int(acc["calls"])
    if tools:
        out["tools"] = int(tools)
    return out


def stats_live(acc: dict | None) -> dict | None:
    """生成中的速度，由 pulse 带给界面。还没开始写时返回 None。"""
    if not acc or not acc.get("live_tps"):
        return None
    return {"tps": acc["live_tps"], "model": acc.get("model") or ""}


def current_thinking() -> bool | None:
    return getattr(_think, "flag", None)


def reasoning_intensity(level: str | None, fn: Callable[[], Any]) -> Any:
    """在一次请求里附带通用思考强度意图。None 表示不改变调用方上下文。"""
    prev = getattr(_think, "intensity", None)
    _think.intensity = level
    try:
        return fn()
    finally:
        _think.intensity = prev


def current_reasoning_intensity() -> str | None:
    return getattr(_think, "intensity", None)


def vendor_headers(base_url: str) -> dict:
    """个别服务要的额外请求头。Kilo 不填 Key 也给免费模型，但要像它自己的编辑器插件那样报上名字（同 magpie 的 kilo.go）。"""
    host = (urlparse(base_url or "").hostname or "").lower()
    if host == "kilo.ai" or host.endswith(".kilo.ai"):
        return {"HTTP-Referer": "https://kilocode.ai", "X-Title": "Kilo Code", "User-Agent": "Kilo-Code/7.8.3",
                "X-KILOCODE-EDITORNAME": "Kilo CLI 7.8.3"}
    return {}


def served_by(headers: Any, answered: Any, asked: str, t0: float = 0.0, first: float = 0.0) -> dict:
    """这次实际是谁答的（路由的第 0 条：认清真实模型）。

    magpie 每次回答都在 X-Magpie-Model 里写着真正派去答话的模型（provider/model）、X-Magpie-Provider 里写着哪个账号；
    别的服务看回答里的 model 字段（有的会把别名换成真名）。ttft_ms：发出去到第一个字（或第一段思考 / 工具参数）多久。"""
    out: dict[str, Any] = {}
    try:
        name = str(headers.get("x-magpie-model") or "").strip()
        prov = str(headers.get("x-magpie-provider") or "").strip()
    except AttributeError:
        name, prov = "", ""
    if name:
        out["served"] = name[:120]
        if prov:
            out["provider"] = prov[:80]
    elif isinstance(answered, str) and answered.strip() and answered.strip().lower() != (asked or "").lower():
        out["served"] = answered.strip()[:120]
    if t0 and first and first >= t0:
        out["ttft_ms"] = int((first - t0) * 1000)
    return out


# 本机的“网关”：开在自己电脑上，但背后是各家云端模型（magpie 把很多家的 API、订阅汇在一起，额度用完自己换下一个）。
# 它不是本机模型：不占显卡、能同时问好几句、出错要按云端的规矩处理（记成没成、限流、额度用完），不按本机模型算。
GATEWAY_PORTS = {3425: "magpie", 4000: "LiteLLM", 8317: "CLIProxyAPI"}


def gateway_name(url: str) -> str:
    """本机网关的名字（不是网关返回空）。"""
    u = urlparse(url or "")
    host = (u.hostname or "").lower()
    if not net.is_local_host(host):
        return ""
    try:
        return GATEWAY_PORTS.get(u.port or 0, "")
    except ValueError:
        return ""


def is_local_url(url: str) -> bool:
    """模型接口是不是本机 / 局域网里的模型程序（本机模型：重发请求只会让它再从头算一遍）。本机网关（magpie）不算。"""
    if gateway_name(url):
        return False
    host = (urlparse(url or "").hostname or "").lower()
    if host in ("localhost", "::1", "0.0.0.0", "host.docker.internal") or host.endswith(".local"):
        return True
    parts = host.split(".")
    if len(parts) == 4 and all(p.isdigit() for p in parts):
        a, b = int(parts[0]), int(parts[1])
        return a in (127, 10) or (a == 192 and b == 168) or (a == 172 and 16 <= b <= 31)
    return False


def read_timeout(settings: Settings) -> float:
    """连续多久收不到模型的任何字节就算连接超时（秒）。
    本机 / 局域网模型加载、处理长上下文时可能很久不出字：比“卡住判定”（stall_timeout）多等半分钟——
    由远黛自己的卡住判定先停下、说清楚做到了哪一步，这个只是兜底。"""
    t = float(settings.timeout)
    if not is_local_url(settings.base_url):
        return t
    return max(t, float(settings.stall_timeout) + 30)


class ThinkSplit:
    """边写边传的正文 → 思考过程（开头的 <think>…</think>）和真正的回答，分别交给两个回调。"""

    def __init__(self, think: Callable[[str], None] | None, text: Callable[[str], None] | None):
        self._think, self._text = think, text
        self.buf = ""
        self.state = "start"       # start → think → answer（或 start → answer）

    def feed(self, s: str) -> None:
        self.buf += s
        self._drain(final=False)

    def end(self) -> None:
        self._drain(final=True)

    def _drain(self, final: bool) -> None:
        if self.state == "start":
            low = self.buf.lstrip().lower()
            if not low:
                return
            if low.startswith("<think>"):
                self.buf, self.state = self.buf.lstrip()[7:], "think"
            elif "<think>".startswith(low) and not final:
                return                                  # 可能是还没传完的 <think>
            else:
                self.state = "answer"
        if self.state == "think":
            j = self.buf.lower().find("</think>")
            if j < 0:
                keep = 0 if final else 7                # 末尾可能是还没传完的 </think>
                out = self.buf[:len(self.buf) - keep] if len(self.buf) > keep else ""
                self.buf = self.buf[len(out):]
                if out and self._think:
                    self._think(out)
                return
            if j and self._think:
                self._think(self.buf[:j])
            self.buf, self.state = self.buf[j + 8:].lstrip(), "answer"
        if self.state == "answer" and self.buf:
            out, self.buf = self.buf, ""
            if self._text:
                self._text(out)


def extract_thinking(text: str | None) -> str:
    """回答开头 <think>…</think> 里的思考过程（没有就是空字符串）。"""
    out: list[str] = []
    if text and "<think>" in text.lower():
        sp = ThinkSplit(out.append, None)
        sp.feed(text)
        sp.end()
    return "".join(out)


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
    m = re.search(r"连不上 (\S+)（本机网关 ([^）]+)）", t)
    if m:
        return (f"连不上 {m.group(1)}（{m.group(2)}）：请先把 {m.group(1)} 打开（它管着你加的那些 API），开着的话看看端口是不是改过。"
                "原始信息：" + raw)
    if "ConnectError" in t or ("连不上模型服务" in t and "Timeout" not in t):
        return "连不上模型服务。如果是本机模型，请确认 Ollama / LM Studio 已经启动；如果是云端服务，请检查网络（例如代理是否开着）和地址。原始信息：" + raw
    if "写到一半连接断了" in t:
        return ("模型写到一半，连接断了（可能是模型服务崩了、被关掉，或网络断了）。为了不让它从头再算一遍，没有自动重发；"
                "可以点“继续”接着做。原始信息：" + raw)
    if "本机模型" in t and "Timeout" in t:
        return ("本机模型很久都没有任何输出：可能还在加载模型，或者上下文太长、显存不够跑得很慢。"
                "可以先在 Ollama / LM Studio 里确认模型能正常回答，或换一个小一点的模型；"
                "要等更久可以把 config.yaml 里 model 下的 timeout 调大（秒）。原始信息：" + raw)
    if "Timeout" in t:
        return "连接模型服务超时，请检查网络或稍后再试。原始信息：" + raw
    over = _OVERFLOW[0].search(t)
    if over:
        # llama.cpp 的引擎（多半是远黛自己开的本机大脑）：是开的时候上下文开短了，不是模型不行，也不是他的问题
        return (f"这次要带的内容（人设、记忆、工具说明、最近的对话）有 {int(over.group(1)):,} 个词，"
                f"本机模型这次只开了 {int(over.group(2)):,} 个词的上下文，装不下。"
                "是开模型时上下文开短了，不是模型不行。她记下了这次要带多少，会按这个量开上下文，点“继续”接着做。"
                "原始信息：" + raw)
    kind = api_health.classify(t) if "返回 " in t else ""
    if kind in ("region", "balance", "daily", "too_big", "filter"):
        _, why, fix = api_health.KINDS[kind]
        return why + fix + "原始信息：" + raw
    if "返回 401" in t or "返回 403" in t:
        return "Key 不对、已失效，或没有这个模型的权限（401/403）。请在设置里重新粘贴 Key，或换一个模型。原始信息：" + raw
    if ("返回 400" in t or "返回 404" in t) and ("tool" in t.lower() or "function" in t.lower()):
        return "这个模型不支持工具调用。远黛需要支持工具调用的模型，请在“设置”页换一个。原始信息：" + raw
    if "返回 404" in t:
        return "地址或模型名不对（404）。请在设置里检查模型名，或换一个地址。原始信息：" + raw
    if "返回 429" in t:
        return ("请求太频繁或额度用完了（429）：这个服务限制了调用次数，已自动等待重试仍然不行。"
                "可以过几分钟再试，或换一个额度更多的模型。原始信息：" + raw)
    if MEMORY_ERROR.search(t):
        return ("本机模型显存不够了（多半是别的程序后来占了显卡，比如 UE、画图软件、浏览器）。她会留出更多显存重新开模型，"
                "稍等一下再问。原始信息：" + raw)
    if any(f"返回 {c}" in t for c in (500, 502, 503, 504, 529)):
        return "模型服务暂时出错（5xx），已自动重试仍然不行，请稍后再试或换一个模型。原始信息：" + raw
    if "返回 " in t:
        return "模型服务返回了错误。请在“设置”页检查地址、模型名和 API Key。原始信息：" + raw
    return raw


class _NoStream(Exception):
    """接口不接受 stream 参数。"""


class Hooks:
    """边写边传的回调：text = 回答的文字片段，reasoning = 思考过程，alive = 收到任何输出。"""

    def __init__(self, text=None, reasoning=None, alive=None):
        self.text, self.reasoning, self.alive = text, reasoning, alive

    @property
    def any(self) -> bool:
        return bool(self.text or self.reasoning or self.alive)


def _deliver(msg: dict, hooks: Hooks, sent: dict) -> dict:
    """一次性返回的回答：思考过程、正文一次交给回调。"""
    out = _unify(msg)
    if hooks.alive:
        hooks.alive()
    if hooks.reasoning:
        thought = msg.get("reasoning_content") or msg.get("reasoning")
        thought = thought if isinstance(thought, str) else ""
        thought = (thought + "\n" + extract_thinking(msg.get("content"))).strip()
        if thought:
            sent["any"] = True
            hooks.reasoning(thought)
    if hooks.text and out.get("content"):
        sent["any"] = True
        hooks.text(out["content"])
    return out


def _unify(msg: dict) -> dict:
    content, written = split_text_tool_calls(strip_thinking(msg.get("content")))
    calls = msg.get("tool_calls") or written            # 接口给了真正的调用就用它的；正文里那串只剪掉
    if content != strip_thinking(msg.get("content")):
        try:                                            # 记一条（云端看得到多常见、哪个模型），不用他截图报
            from . import diagnostics
            diagnostics.report("模型把工具调用写成了文字", "已剪掉，没发给他：" + ", ".join(
                (c.get("function") or {}).get("name") or "?" for c in written), detail=str(msg.get("content"))[:600],
                kind="warning")
        except Exception:  # noqa: BLE001
            pass
    out = {
        "role": "assistant",
        "content": content,
        "tool_calls": [parse_tool_call(tc, i) for i, tc in enumerate(calls)],
    }
    thought = msg.get("reasoning_content") or msg.get("reasoning")
    if isinstance(thought, str) and thought:
        out["reasoning_content"] = thought
    return out


# 本机 / 别的服务报“这次发的超出了上下文”：(这次发了多少 token, 上下文一共多长)
_OVERFLOW = (
    re.compile(r"request \((\d+) tokens\) exceeds the available context size \((\d+) tokens\)"),   # llama.cpp
    re.compile(r"maximum context length is (\d+) tokens.*?(?:requested|resulted in) (\d+) tokens", re.S),  # vLLM / OpenAI
)


def context_overflow(text: str) -> tuple[int, int] | None:
    """错误信息 → (这次的 token 数, 上下文长度)；不是超出上下文的错返回 None。"""
    t = text or ""
    m = _OVERFLOW[0].search(t)
    if m:
        return int(m.group(1)), int(m.group(2))
    m = _OVERFLOW[1].search(t)
    if m:
        return int(m.group(2)), int(m.group(1))
    return None


def _chars(messages: list[dict], tools: list[dict] | None) -> int:
    try:
        return len(json.dumps(messages, ensure_ascii=False)) + (len(json.dumps(tools, ensure_ascii=False)) if tools else 0)
    except (TypeError, ValueError):
        return 0


# 学到的：(地址, 模型) → (上下文多长, 每个字大约几个 token)。报过一次“超出上下文”以后，发之前就先剪到放得下
_CTX_SEEN: dict[tuple[str, str], tuple[int, float]] = {}


def ctx_reserve(ctx: int) -> int:
    """上下文里给想和写留的 token（发的内容不能占满，不然它没地方写回答）。"""
    return min(8192, max(3072, ctx // 4))


def _hooks_of(client: Any) -> set[str] | None:
    """这个模型客户端的 chat 接受哪些边写边传的回调（None = 都接受）。测试里的假模型、旧的接入可能都不接受。"""
    try:
        params = inspect.signature(client.chat).parameters
    except (TypeError, ValueError, AttributeError):
        return set()
    if any(p.kind is inspect.Parameter.VAR_KEYWORD for p in params.values()):
        return None
    return {n for n in ("on_text", "on_reasoning", "on_alive") if n in params}


def accepts_on_text(client: Any) -> bool:
    """这个模型客户端能不能边写边传。"""
    hooks = _hooks_of(client)
    return hooks is None or "on_text" in hooks


def chat_with(client: Any, messages: list[dict], tools: list[dict] | None,
              on_text: Callable[[str], None] | None,
              on_reasoning: Callable[[str], None] | None = None,
              on_alive: Callable[[], None] | None = None) -> dict:
    """能边写边传就边写边传；不能就一次性返回，再把整段交给 on_text。

    on_reasoning：模型的思考过程（reasoning_content / <think>），边想边交给它；
    on_alive：每收到模型的一段输出（包括思考、工具参数）就调一次，用来判断它还在不在干活。
    """
    accepted = _hooks_of(client)
    kw = {k: v for k, v in (("on_text", on_text), ("on_reasoning", on_reasoning), ("on_alive", on_alive))
          if v is not None and (accepted is None or k in accepted)}
    resp = client.chat(messages, tools, **kw) if kw else client.chat(messages, tools)
    if on_text is not None and "on_text" not in kw and resp.get("content"):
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
        self.local = is_local_url(settings.base_url)
        # 等待时通知界面（秒数, 第几次重试, 原因），让用户知道是在等限流而不是卡住了
        self.on_wait: Any = None
        # 累计用掉的 token（接口在回复里报告了才有；边写边传的回复大多不报告）。评估 Skills 时用来比较花费
        self.usage = {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0, "reported": 0}
        self._no_stream_usage = False        # 这个接口不认 stream_options（边写边传时不报告用量）
        self._no_think_switch = False        # 这个接口不认 chat_template_kwargs（想不想的开关）
        self._echo: bool | None = None       # 发回去带不带 reasoning_content（None = 按模型名猜，_echo_reasoning）
        headers = {"Content-Type": "application/json"}
        if settings.api_key:  # 本地模型通常不需要 key，没有就不发认证头
            headers["Authorization"] = f"Bearer {settings.api_key}"
        headers.update(vendor_headers(settings.base_url))
        self._headers = headers
        self._transport = transport
        self._via: str | None = None
        self._http = self._make_http(self._route())

    def _route(self) -> str | None:
        """走不走代理（net.py 定：本机直连，国内服务直连，国外的有代理就走代理）。"""
        if self._transport is not None or self.local:
            return None
        return net.NET.route(self.settings.base_url)

    def _make_http(self, via: str | None) -> httpx.Client:
        self._via = via
        return httpx.Client(
            base_url=self.settings.base_url,
            timeout=httpx.Timeout(read_timeout(self.settings), connect=min(30.0, float(self.settings.timeout))),
            headers=self._headers,
            transport=self._transport,
            proxy=via,
            trust_env=False,
        )

    def _reroute(self, via: str | None) -> None:
        if via != self._via:
            old, self._http = self._http, self._make_http(via)
            try:
                old.close()
            except Exception:  # noqa: BLE001
                pass

    def chat(self, messages: list[dict], tools: list[dict] | None = None,
             on_text: Callable[[str], None] | None = None,
             on_reasoning: Callable[[str], None] | None = None,
             on_alive: Callable[[], None] | None = None) -> dict:
        """问一次模型，并记一笔成没成（api_health.py：为什么老失败、刚失败过的先跳过）。本机模型不记。"""
        health = api_health.get_health() if not self.local else None
        if health is None:
            return self._ask(messages, tools, on_text, on_reasoning, on_alive)
        t0 = time.time()
        try:
            chars = len(json.dumps(messages, ensure_ascii=False))
        except (TypeError, ValueError):
            chars = 0
        s = self.settings
        try:
            resp = self._ask(messages, tools, on_text, on_reasoning, on_alive)
        except Exception as e:
            text = str(e)
            if api_health.is_api_error(text):
                health.record(s.base_url, s.model, False, text, (time.time() - t0) * 1000, chars, bool(tools),
                              getattr(e, "retry_after", None), s.api_key)
            raise
        route = resp.get("_route") or {} if isinstance(resp, dict) else {}
        health.record(s.base_url, s.model, True, "", (time.time() - t0) * 1000, chars, bool(tools), api_key=s.api_key,
                      served=str(route.get("served") or ""), ttft=float(route.get("ttft_ms") or 0),
                      tps=float(route.get("tps") or 0))
        return resp

    def _echo_reasoning(self) -> bool:
        """发回去的消息要不要带上它想的内容（reasoning_content）。DeepSeek V4 的思考模式必须带（用过工具的那几步
        没带就报 400）；别的服务不带（有的不认这个字段，本机模型带了还要多读）。报错时会自己改过来。"""
        if self._echo is not None:
            return self._echo
        m, url = (self.settings.model or "").lower(), (self.settings.base_url or "").lower()
        return ("deepseek" in m or "deepseek.com" in url) and "reasoner" not in m

    def _wire(self, messages: list[dict]) -> list[dict]:
        echo, out, changed = self._echo_reasoning(), [], False
        for m in messages:
            if m.get("role") == "assistant":
                if isinstance(m.get("content"), str) and TOOL_MARKUP.search(m["content"]):
                    m, changed = {**m, "content": split_text_tool_calls(m["content"])[0] or ""}, True   # 以前说漏的那串：别让她照着学
                if echo and not isinstance(m.get("reasoning_content"), str):
                    m, changed = {**m, "reasoning_content": ""}, True     # 别的模型写的那几步：没有就给空的（接口认）
                elif not echo and "reasoning_content" in m:
                    m, changed = {k: v for k, v in m.items() if k != "reasoning_content"}, True
            out.append(m)
        return out if changed else messages

    def _fit(self, messages: list[dict], tools: list[dict] | None) -> list[dict]:
        """报过“超出上下文”的模型：按学到的上下文长度把这次要发的剪到放得下（context.fit）。"""
        seen = _CTX_SEEN.get((self.settings.base_url, self.settings.model))
        if not seen:
            return messages
        ctx, per_char = seen
        room = int((ctx - ctx_reserve(ctx)) / max(per_char, 0.05)) - _chars([], tools)
        if _chars(messages, None) <= room:
            return messages
        from .context import fit
        return fit(messages, max(room, 2000))

    def _ask(self, messages: list[dict], tools: list[dict] | None = None,
             on_text: Callable[[str], None] | None = None,
             on_reasoning: Callable[[str], None] | None = None,
             on_alive: Callable[[], None] | None = None) -> dict:
        """问一次模型；两种报错自己处理了再问一次（都是在模型开始回答之前报的，不会重复说）：
        - 超出上下文（本机模型常见：人设 + 记忆 + 技能 + 工具说明一多就超）：记下它的上下文多长，剪短较早的内容再发；
        - DeepSeek 要求 / 不认 reasoning_content：改过来再发。"""
        wired = self._fit(self._wire(messages), tools)
        grown = False
        said: list[bool] = []
        reset = getattr(on_text, "reset", None)
        if on_text is not None and not getattr(on_text, "draft", False):
            user_text = on_text

            def on_text(piece: str) -> None:             # noqa: F811 — 记下有没有说出去过（说过了就不能整句重来）
                said.append(True)
                user_text(piece)
        for n in range(3):
            if n and reset is not None:
                reset()                                  # 界面上的草稿（只是给他看的）：重问之前清掉
            try:
                return self._ask_once(wired, tools, on_text, on_reasoning, on_alive)
            except RuntimeError as e:
                text = str(e)
                if (self.local and local_trouble is not None and not grown and not said
                        and "context size has been exceeded" in text.lower()):
                    # 本机大脑写着写着上下文满了（想得长）：开长一点重开，再问一次（还没说出去任何字，不会重复）
                    grown = True
                    if local_trouble(self.settings.base_url, text):
                        continue
                    raise
                if "返回 400" not in text:
                    raise
                over = context_overflow(text)
                if over is not None and self.local and local_trouble is not None and not grown:
                    # 远黛自己的本机大脑：先把上下文开长（人设 + 工具说明这些剪不动，剪对话也常常不够），再原样问一次
                    grown = True
                    if local_trouble(self.settings.base_url, text):
                        _CTX_SEEN.pop((self.settings.base_url, self.settings.model), None)
                        wired = self._wire(messages)
                        continue
                if over is not None:
                    used, ctx = over
                    chars = _chars(wired, tools)
                    if not chars or used <= 0 or ctx <= 0:
                        raise
                    _CTX_SEEN[(self.settings.base_url, self.settings.model)] = (ctx, used / chars)
                    fitted = self._fit(wired, tools)
                    if _chars(fitted, tools) >= chars:
                        raise                          # 剪不动了（光人设和这句话就放不下）：照常报
                    wired = fitted
                    continue
                low = text.lower()
                if "reasoning_content" not in low:
                    raise
                need = "passed back" in low or "must be" in low
                if need and not self._echo_reasoning():
                    self._echo = True
                elif not need and self._echo_reasoning():
                    self._echo = False                 # 这家不认这个字段：以后不带
                else:
                    raise
                wired = self._fit(self._wire(messages), tools)
        if reset is not None:
            reset()
        return self._ask_once(wired, tools, on_text, on_reasoning, on_alive)

    def _ask_once(self, messages: list[dict], tools: list[dict] | None = None,
                  on_text: Callable[[str], None] | None = None,
                  on_reasoning: Callable[[str], None] | None = None,
                  on_alive: Callable[[], None] | None = None) -> dict:
        """问一次模型。on_text：边写边把回答的文字片段交给它（语音对话用：写出第一句就能开始说）。
        on_reasoning：边想边把思考过程交给它（不进回答）；on_alive：每收到一段输出调一次。

        回调抛出异常（例如任务已经被停下）会中止这次读取。接口不支持边写边传时自动改回一次性返回。
        """
        payload: dict[str, Any] = {
            "model": self.settings.model,
            "messages": messages,
            "temperature": self.settings.temperature,
        }
        if tools:
            payload["tools"] = tools
            payload["tool_choice"] = "auto"
        if current_fresh() and self.local:
            payload["cache_prompt"] = False
        flag = current_thinking()
        if self.settings.model == "yuandai-brain":
            wait_for_foreground()
        intensity = current_reasoning_intensity()
        if intensity is not None:
            payload.update(resolve_thinking_intensity(self.settings.base_url, self.settings.model, intensity).params)
        if flag is not None and self.local and not self._no_think_switch:
            # llama.cpp（LocModel、LM Studio、远黛自己运行的本机大脑都是它）认这个：这一句想不想，不用去软件里点开关。
            # 想多久不限（以前按“他能等多久”算上限，写得慢的模型上限是 0，一句都不想；想超了把想的扔掉直接答——
            # 越难的题越容易没想完就答。12-07 起只管“原地打转”）
            payload["chat_template_kwargs"] = {"enable_thinking": bool(flag)}
            try:
                if not flag:
                    return self._chat(payload, on_text, on_reasoning, on_alive)
                watch = LoopWatch()

                def watched(delta: str) -> None:
                    if on_reasoning is not None:
                        on_reasoning(delta)
                    if watch.feed(delta):
                        raise _ThinkLoop()
                try:
                    return self._chat(payload, on_text, watched, on_alive)
                except _ThinkLoop:
                    try:                             # 记一条：云端看得到哪个模型常这样（不用他截图报）
                        from . import diagnostics
                        diagnostics.report("本机模型想的时候原地打转", "同一段话重复了很多遍，这次改成不想直接答",
                                           detail=watch.text[-600:], kind="warning")
                    except Exception:  # noqa: BLE001
                        pass
                    payload["chat_template_kwargs"] = {"enable_thinking": False}
                    return self._chat(payload, on_text, on_reasoning, on_alive)
            except RuntimeError as e:
                text = str(e)
                if not (("返回 400" in text or "返回 422" in text)
                        and any(w in text for w in ("chat_template_kwargs", "enable_thinking", "extra", "Extra"))):
                    raise                                # 别的原因的错：照常报
                self._no_think_switch = True          # 这个程序不认：以后不带了，跟着它自己的设置
                payload.pop("chat_template_kwargs", None)
        return self._chat(payload, on_text, on_reasoning, on_alive)

    def _chat(self, payload: dict, on_text, on_reasoning, on_alive) -> dict:
        hooks = Hooks(on_text, on_reasoning, on_alive)
        if hooks.any:
            streamed = dict(payload, stream=True)
            if self.settings.model == "yuandai-brain" and current_progress() is not None:
                streamed["return_progress"] = True   # llama.cpp：读提示时也报进度
            if self.settings.model == "yuandai-brain" and current_stats() is not None:
                streamed["timings_per_token"] = True  # llama.cpp：每段都带上现在每秒写多少（界面上实时跳）
            if not self.local and not self._no_stream_usage:
                # 云端服务边写边传时，请它在最后报告用了多少 token（记账用，usage.py）
                streamed["stream_options"] = {"include_usage": True}
            try:
                return self._request(streamed, hooks)
            except _NoStream:
                if "stream_options" in streamed:
                    # 可能是不认 stream_options：去掉它再试一次边写边传（以后都不带）
                    self._no_stream_usage = True
                    streamed.pop("stream_options")
                    try:
                        return self._request(streamed, hooks)
                    except _NoStream:
                        pass
            # 这个接口不接受 stream：下面一次性返回，整段交给回调
            return self._request(payload, hooks)
        return self._request(payload, None)

    def _request(self, payload: dict, hooks: "Hooks | None") -> dict:
        r = None
        fixed = rerouted = False
        changed = (note_sent(payload.get("messages") or [])
                   if self.settings.model == "yuandai-brain" and _is_foreground() else None)
        if self.settings.model == "yuandai-brain" and slot_keeper is not None and payload.get("cache_prompt") is not False:
            try:                                   # 聊天那段（agent 主循环问的，带读提示进度）要被挤掉就先存、该读回来就读回来
                slot_keeper(payload, current_progress() is not None)
            except Exception:  # noqa: BLE001
                pass
        acc = current_stats()
        if acc is not None:
            acc["live_tps"] = None
        for attempt in range(len(self.retry_waits) + 1):
            last = attempt == len(self.retry_waits)
            pause = self.pacer.reserve()
            if pause > 0:
                self._sleep(pause)
            sent = {"any": False, "t0": time.time()}
            self._reroute(self._route())          # Clash 后开 / 关了：跟着换
            try:
                if not payload.get("stream"):
                    r = self._http.post("/chat/completions", json=payload)
                else:
                    assert hooks is not None
                    with self._http.stream("POST", "/chat/completions", json=payload) as r:
                        if r.status_code == 200:
                            self.pacer.ok()
                            resp = self._read_stream(r, hooks, sent)
                            first = resp.pop("_first", 0.0)
                            route = served_by(r.headers, resp.pop("_model", None), self.settings.model,
                                              sent.get("t0", 0.0), first)
                            usage = resp.pop("_usage", None)
                            end = time.time()
                            out_n = _num(usage, "completion_tokens") if isinstance(usage, dict) else 0
                            if out_n >= 20 and first and end - first > 0.2:
                                route["tps"] = round(out_n / (end - first), 1)   # 每秒写多少（routing 测速用）
                            if route:
                                resp["_route"] = route
                            self._count_usage(usage)
                            t = resp.pop("_timings", None)
                            note_call_stats(self.settings.model, self.local, route, sent.get("t0", 0.0), first,
                                            time.time(), usage, t, resp.pop("_finish", ""))
                            if self.settings.model == "yuandai-brain":
                                _report_timings(t, changed, payload)
                            return resp
                        r.read()
                        if r.status_code in (400, 422):
                            raise _NoStream()      # 可能是不支持边写边传：改回一次性返回再试（真有错时那次会报出来）
            except (httpx.TimeoutException, httpx.NetworkError, httpx.RemoteProtocolError) as e:
                if sent["any"]:
                    # 模型已经开始写了（哪怕只是在思考）：不能从头再来（会重复，本机模型还会从头再算一遍），报错。
                    # 带上已经写出来的字：routing 可以交给下一个模型接着写（router/resume.py）
                    err = RuntimeError(f"模型写到一半连接断了：{type(e).__name__}: {e}")
                    err.partial = _partial(sent.get("parts") or [], sent.get("calls") or {})  # type: ignore[attr-defined]
                    raise err from e
                if self.local and isinstance(e, httpx.ReadTimeout):
                    # 本机模型收到了请求但很久没出字：多半还在加载 / 算。再发一遍只会让它多排一份活
                    raise RuntimeError(f"本机模型 {read_timeout(self.settings):.0f} 秒没有任何输出："
                                       f"{type(e).__name__}: {e}") from e
                gw = gateway_name(self.settings.base_url)
                if gw and isinstance(e, (httpx.ConnectError, httpx.ConnectTimeout)):
                    raise RuntimeError(f"连不上 {gw}（本机网关 {urlparse(self.settings.base_url).netloc}）：多半是它没开。"
                                       f"{type(e).__name__}: {e}") from e
                if last:
                    raise RuntimeError(f"连不上模型服务（重试 {attempt} 次后仍失败）：{type(e).__name__}: {e}") from e
                if (not self.local and self._transport is None and not gateway_name(self.settings.base_url)
                        and isinstance(e, (httpx.ConnectError, httpx.ConnectTimeout, httpx.ProxyError))):
                    other = net.NET.failed(self.settings.base_url, self._via)
                    if other != self._via:          # 直连不通就走代理、代理不通就直连，马上再试
                        self._reroute(other)
                        continue
                self._wait(self.retry_waits[attempt], attempt + 1, "连接失败")
                continue
            if r.status_code == 429:
                self.pacer.limited()
            if (r.status_code >= 500 and self.local and local_trouble is not None and not fixed
                    and MEMORY_ERROR.search(r.text or "")):
                # 本机模型显存不够（别的程序后来占了显存）：同样的请求再发几次也一样。让本机大脑留出更多显存重开，再问一次
                fixed = True
                if local_trouble(self.settings.base_url, r.text or ""):
                    continue
            if (r.status_code in (400, 403) and not self.local and self._transport is None and not rerouted
                    and api_health.blocked_by_place(r.text or "")):
                # 对方按来的 IP / 地区拒绝：直连被拒就走代理、代理被拒就直连，马上再试一次（记 30 分钟）
                other = net.NET.failed(self.settings.base_url, self._via)
                if other != self._via:
                    rerouted = True
                    self._reroute(other)
                    continue
            if r.status_code in RETRY_STATUS and not last:
                wait = _retry_after(r)
                if r.status_code == 429 and api_health.spare_ready() and not (wait is not None and wait <= 3):
                    break                          # 被限流、后面还有别的模型可换：不在这里干等重试，直接换（routing.RoutedLLM）
                self._wait(min(self.max_wait, wait if wait is not None else self.retry_waits[attempt]), attempt + 1,
                           "被限流" if r.status_code == 429 else f"服务暂时出错（{r.status_code}）")
                continue
            break
        if r.status_code == 200:
            self.pacer.ok()
        if r.status_code != 200:
            # 原因说明由 explain_error 按错误类型给出（429 和 401 的处理办法完全不同）
            where = ""
            if not self.local and api_health.blocked_by_place(r.text or ""):
                where = net.route_note(self._via, tried_both=rerouted)
            err = RuntimeError(f"模型接口返回 {r.status_code}: {r.text[:500]}{where}")
            err.status, err.retry_after = r.status_code, _retry_after(r)   # type: ignore[attr-defined]
            raise err
        data = r.json()
        self._count_usage(data.get("usage"))
        if self.settings.model == "yuandai-brain":
            _report_timings(data.get("timings"), changed, payload)
        choices = data.get("choices") or []
        if not choices:
            raise RuntimeError(f"模型接口没有返回 choices：{str(data)[:500]}")
        msg = choices[0].get("message") or {}
        out = _deliver(msg, hooks, sent) if hooks is not None else _unify(msg)
        route = served_by(r.headers, data.get("model"), self.settings.model)
        note_call_stats(self.settings.model, self.local, route, sent.get("t0", 0.0), 0.0, time.time(),
                        data.get("usage"), data.get("timings"), str(choices[0].get("finish_reason") or ""))
        if route:
            out = dict(out, _route=route)
        return out

    def classify_once(self, messages: list[dict], timeout: float) -> str:
        """短分类：同一客户端、无工具、不切换模型、不重试，不回显服务端错误或原文。"""
        settings = self.settings
        health = api_health.get_health() if not self.local else None
        if health and health.skip_reason(settings.base_url, settings.model, len(json.dumps(messages, ensure_ascii=False)),
                                         False, settings.api_key):
            raise usage_mod.Blocked('unavailable')
        if not self.pacer.available_for_optional():
            raise usage_mod.Blocked('pacing')
        payload = {'model': settings.model, 'messages': messages, 'temperature': 0, 'max_tokens': 384}
        deadline = time.monotonic() + timeout
        try:
            with self._http.stream('POST', '/chat/completions', json=payload, timeout=timeout,
                                   follow_redirects=False) as response:
                if response.status_code == 429:
                    self.pacer.limited()
                if response.status_code != 200:
                    raise RuntimeError('classifier unavailable')
                body = bytearray()
                for chunk in response.iter_bytes():
                    if time.monotonic() >= deadline:
                        raise TimeoutError
                    if len(body) + len(chunk) > 16384:
                        raise ValueError('oversized classifier response')
                    body.extend(chunk)
        except httpx.TimeoutException as exc:
            raise TimeoutError from exc
        data = json.loads(body)
        self._count_usage(data.get('usage'))
        choice, = data['choices']
        msg = choice['message']
        if (choice.get('finish_reason') != 'stop' or msg.get('role') != 'assistant' or msg.get('tool_calls')
                or msg.get('function_call') or msg.get('refusal')):
            raise ValueError('incomplete classifier response')
        self.pacer.ok()
        return msg['content']

    def _count_usage(self, usage: Any) -> None:
        usage_mod.record(self.settings.model, self.settings.base_url, self.local, usage)
        if not isinstance(usage, dict):
            return
        for k in ("prompt_tokens", "completion_tokens", "total_tokens"):
            v = usage.get(k)
            if isinstance(v, (int, float)):
                self.usage[k] += int(v)
        self.usage["reported"] += 1

    @staticmethod
    def _read_stream(r: httpx.Response, hooks: "Hooks", sent: dict) -> dict:
        """读边写边传的回答（SSE）：思考过程、文字片段马上交给回调，工具调用按编号拼起来。"""
        if "text/event-stream" not in (r.headers.get("content-type") or ""):
            r.read()                         # 有的服务忽略 stream，直接一次性返回
            whole = r.json()
            choices = whole.get("choices") or []
            if not choices:
                raise RuntimeError(f"模型接口没有返回 choices：{r.text[:500]}")
            _first_out()
            # 整包返回没有首字时间，和非流式请求一样按完整耗时估算。
            return dict(_deliver(choices[0].get("message") or {}, hooks, sent), _usage=whole.get("usage"),
                        _timings=whole.get("timings"), _model=whole.get("model"),
                        _finish=str(choices[0].get("finish_reason") or ""))
        content: list[str] = []
        thoughts: list[str] = []
        calls: dict[int, dict] = {}
        sent["parts"], sent["calls"] = content, calls          # 断在半路时知道已经写了什么
        usage = None
        timings = None
        model, first, finish = None, 0.0, ""
        guard = MarkupGuard(hooks.text) if hooks.text else None      # 写成文字的工具调用：不往外传
        emit = guard.feed if guard is not None else None
        split = ThinkSplit(hooks.reasoning, emit) if hooks.reasoning else None
        for line in r.iter_lines():
            if hooks.alive:
                hooks.alive()                # 任何一行（包括服务发的保活注释）都说明它还在干活
            line = line.strip()
            if not line.startswith("data:"):
                continue
            sent["any"] = True               # 模型已经开始回应：之后出错也不能再从头发一遍
            data = line[5:].strip()
            if data == "[DONE]":
                break
            try:
                chunk = json.loads(data)
            except ValueError:
                continue
            if chunk.get("error"):
                err = RuntimeError(f"模型接口返回错误：{str(chunk['error'])[:500]}")
                if content or calls or thoughts:
                    err.partial = _partial(content, calls)  # type: ignore[attr-defined]
                raise err
            if isinstance(chunk.get("model"), str) and chunk["model"]:
                model = chunk["model"]
            if not first and any((c.get("delta") or {}).get(k) for c in chunk.get("choices") or []
                                 for k in ("content", "reasoning_content", "reasoning", "tool_calls")):
                first = time.time()          # 第一个字 / 第一段思考 / 第一段工具参数
                _first_out()
            if isinstance(chunk.get("usage"), dict):
                usage = chunk["usage"]       # 要了 include_usage 的话，最后一段会带上这次的用量
            if isinstance(chunk.get("timings"), dict):
                timings = chunk["timings"]   # llama.cpp：最后一段带这次读了 / 写了多少、各用了多久
            wrote = False
            prog = chunk.get("prompt_progress")
            if isinstance(prog, dict) and current_progress() is not None:
                try:
                    total, cache = int(prog.get("total") or 0), int(prog.get("cache") or 0)
                    args = (int(prog.get("processed") or 0) - cache, max(total - cache, 0),
                            float(prog.get("time_ms") or 0) / 1000)
                except (TypeError, ValueError):
                    args = None
                if args is not None:
                    fn = current_progress()
                    try:
                        fn(*args, cache)             # 第四个：前面多少个词上次读过、这次直接接着用（缓存）
                    except TypeError:
                        fn(*args)
            for ch in chunk.get("choices") or []:
                if ch.get("finish_reason"):
                    finish = str(ch["finish_reason"])
                delta = ch.get("delta") or {}
                if not wrote and any(delta.get(k) for k in ("content", "reasoning_content", "reasoning", "tool_calls")):
                    wrote = True
                    _live_tick(chunk.get("timings"))
                thought = delta.get("reasoning_content") or delta.get("reasoning")
                if isinstance(thought, str) and thought:
                    thoughts.append(thought)
                    if hooks.reasoning:
                        hooks.reasoning(thought)
                text = delta.get("content")
                if isinstance(text, str) and text:
                    content.append(text)
                    if split is not None:
                        split.feed(text)
                    elif emit:
                        emit(text)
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
        if split is not None:
            split.end()
        if guard is not None:
            guard.end()
        return dict(_unify({"content": "".join(content) or None, "tool_calls": [calls[k] for k in sorted(calls)],
                            "reasoning_content": "".join(thoughts)}),
                    _usage=usage, _timings=timings, _model=model, _first=first, _finish=finish)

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
             on_text: Callable[[str], None] | None = None,
             on_reasoning: Callable[[str], None] | None = None,
             on_alive: Callable[[], None] | None = None) -> dict:
        """脚本里可以写 reasoning（像 reasoning_content 那样单独给出的思考过程），会先于正文交给 on_reasoning。"""
        self.calls.append(json.loads(json.dumps(messages, ensure_ascii=False)))
        if not self.script:
            return {"role": "assistant", "content": "（mock 脚本已耗尽）", "tool_calls": []}
        resp = dict(self.script.pop(0))
        thought = resp.pop("reasoning", None) or ""
        usage, timings, finish = resp.pop("usage", None), resp.pop("timings", None), resp.pop("finish", "")
        if usage or timings:                 # 脚本里写了用量 / 引擎 timings：像真的一样记进这一句的运行数据
            t0 = time.time()
            note_call_stats("yuandai-brain" if timings else "mock", bool(timings), None, t0, t0 + 0.5, t0 + 2.5,
                            usage, timings, finish)

        def pieces(text: str):
            for i in range(0, len(text), 4):
                if self.stream_delay:
                    time.sleep(self.stream_delay)
                if on_alive is not None:
                    on_alive()
                yield text[i:i + 4]

        if on_reasoning is not None:
            for p in pieces(thought):
                on_reasoning(p)
        if (on_text is not None or on_reasoning is not None) and resp.get("content"):
            text = resp["content"]
            split = ThinkSplit(on_reasoning, on_text) if on_reasoning is not None else None
            for p in pieces(text):
                if split is not None:
                    split.feed(p)
                else:
                    on_text(p)
            if split is not None:
                split.end()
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

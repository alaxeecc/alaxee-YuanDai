"""电话里他说的话，先“听懂”一遍再交给她（12-03，他要的“真正提高智能，不要治标不治本的硬规则”）。

为什么：本机语音识别（SenseVoice）不知道前面在聊什么、也不认识他常说的词，只按声音出字：
“奖励给你一个亲亲” → “一个千亲”，“千图网” → “前途网”，“云宝” → “윤宝”。她拿到这样的字，
就照字面当真（12-03 那次她认成“一千个亲亲”，记账记了一下午）。识别模型本身没法提前告诉它词表
（没有热词、没有提示），换大模型识别又慢又要联网。

怎么做：识别出一句，交给她之前，用聊天模型带着这几样再听一遍——
  · 前面几句对话（在聊什么）；
  · 他常说的名字和词：她的名字、他叫醒她的名字、正在做的项目、他的称呼和资料；
  · 她自己记下的“他说的 X 常被识别成 Y”（她听错后学到的，见 VOICE_HINT）。
模型判断这句他本来想说什么：只改明显是识别错的字词，口头词、说得不顺的地方保持原样，拿不准就不改。
不是替换表、不是规则：每次都是按当时的上下文判断。

改了的话，她看到的是“听懂的这句 + （识别原文：……）”：程序听歪了，她看原文还能自己判断
（VOICE_HINT 里告诉她）。网页上他那句气泡换成听懂的，下面小字留着原文。
超时（TIMEOUT）、出错、用的是本机大脑（本机大脑同一时间只能做一件事，插一次这个会让她那边从头重读）时
原样交给她，和以前一样。
"""
from __future__ import annotations

import json
import re
import time
from typing import Any, Callable

TIMEOUT = 2.5          # 秒：他在电话那头等着，等不到就原样交给她（她自己也会按上下文理解）
CONTEXT_TURNS = 6      # 带前面几句对话
CLIP = 160             # 每句最多带多少字
WORDS_BUDGET = 700     # “他常说的词”最多多少字
MAX_GROWTH = 12        # 听懂的这句最多比原文多几个字：多太多就是在补话 / 回答，不是在纠正识别

PROMPT = """你是远黛的耳朵。他在跟远黛打电话，下面这句是语音识别转出来的字。识别模型听不懂上下文、不认识他常说的词，
只按声音出字，常把同音、近音的词认错（人名、网站名、项目名、数字最容易错），也会把一个词拆错或连错。

请按前面的对话和他常说的词，判断这句他本来想说的是什么：
- 只改你有把握是识别错了的字词；读起来通顺、说得通的，一个字都别动；
- “嗯”“呃”“啊”这类口头词、说得不顺、重复的地方，是他真这么说的，保持原样；
- 不要润色、不要补充、不要回答他；
- 拿不准的就保持原样（远黛自己还会再判断，她听不明白会问他）。

【他常说的名字和词】
{words}

【前面的对话】
{context}

【这句识别出来的】
{heard}

只输出一行 JSON：{{"text": "他本来想说的这句", "changed": true 或 false}}"""


def _clip(text: str, n: int = CLIP) -> str:
    text = re.sub(r"\s+", " ", str(text or "")).strip()
    return text if len(text) <= n else text[: n - 1] + "…"


def context_lines(history: list[dict], n: int = CONTEXT_TURNS) -> str:
    """前面几句对话（他 / 远黛），每句只带开头。"""
    lines = []
    for m in [m for m in history if m.get("role") in ("user", "assistant") and not m.get("failed")][-n:]:
        content = m.get("content")
        if not isinstance(content, str) or not content.strip():
            continue
        lines.append(("他：" if m["role"] == "user" else "远黛：") + _clip(content))
    return "\n".join(lines) or "（这是这次聊天的第一句）"


def _heard_lessons(memories: list) -> list[str]:
    """她记下的、和他说话被识别错有关的事（“他语音里说的‘前途网’其实是千图网”）：最新的在前。"""
    out = []
    for m in sorted(memories, key=lambda m: getattr(m, "created_at", 0), reverse=True):
        text = str(getattr(m, "content", "") or "")
        if getattr(m, "status", "active") != "active":
            continue
        if re.search(r"语音|识别|听错|听成|转写|转成", text) and re.search(r"其实|应该是|本来|是指|就是|当成|认成|写成|听成", text):
            out.append(text)
    return out


def vocabulary(agent: Any) -> str:
    """他常说的名字和词：她的名字、叫醒她的名字、正在做的项目、关于他的资料、她记下的听错过的词。"""
    parts: list[str] = []
    try:
        from .wake import NAMES
        parts.append("她的名字：远黛（他也叫她 " + "、".join(n for n in NAMES if n != "远黛") + "）")
    except Exception:  # noqa: BLE001
        parts.append("她的名字：远黛")
    try:
        from .ventures import ACTIVE, PAUSED
        titles = [str(v.get("title") or "") for v in agent.ventures.all() if v.get("status") in (*ACTIVE, PAUSED)]
        titles = [t for t in titles if t][:8]
        if titles:
            parts.append("在做的项目：" + "；".join(_clip(t, 40) for t in titles))
    except Exception:  # noqa: BLE001
        pass
    try:
        memories = agent.memory.list_all()
    except Exception:  # noqa: BLE001
        memories = []
    try:
        from .memory_core import is_profile
        profile = [str(m.content) for m in memories if getattr(m, "status", "") == "active" and is_profile(m)]
        if profile:
            parts.append("关于他：" + "；".join(_clip(p, 120) for p in profile[:3]))
    except Exception:  # noqa: BLE001
        pass
    lessons = _heard_lessons(memories)
    if lessons:
        parts.append("以前听错过的（远黛记下的）：\n" + "\n".join("- " + _clip(t, 120) for t in lessons[:6]))
    text = "\n".join(parts)
    return text[:WORDS_BUDGET]


def parse(raw: str, heard: str) -> tuple[str, bool]:
    """模型回的 JSON → (听懂的这句, 改了没有)。看不懂、改得离谱（补话、回答）就当没改。"""
    text = re.sub(r"(?s)<think>.*?</think>", "", str(raw or "")).strip()
    m = re.search(r"\{.*\}", text, re.S)
    if not m:
        return heard, False
    try:
        data = json.loads(m.group(0))
    except ValueError:
        return heard, False
    fixed = str(data.get("text") or "").strip()
    if not fixed or not data.get("changed") or fixed == heard.strip():
        return heard, False
    if len(fixed) > len(heard) + MAX_GROWTH or len(fixed) < len(heard) // 2:
        return heard, False
    return fixed, True


def understand(llm: Any, heard: str, context: str, words: str, timeout: float = TIMEOUT,
               stopped: Callable[[], bool] = lambda: False) -> tuple[str, bool, float]:
    """(听懂的这句, 改了没有, 用了几秒)。出错 / 超时 / 没模型：原样返回。"""
    t0 = time.monotonic()
    heard = (heard or "").strip()
    if llm is None or not heard:
        return heard, False, 0.0
    from .agent import wait_for
    from .usage import as_purpose
    prompt = PROMPT.format(words=words or "（没有）", context=context or "（没有）", heard=heard)
    try:
        how, resp = wait_for(lambda: as_purpose("听懂他说的话", lambda: llm.chat([{"role": "user", "content": prompt}], None)),
                             timeout, stopped)
    except Exception:  # noqa: BLE001 — 听不了就原样交给她
        return heard, False, time.monotonic() - t0
    if how != "ok":
        return heard, False, time.monotonic() - t0
    fixed, changed = parse((resp or {}).get("content") or "", heard)
    return fixed, changed, time.monotonic() - t0


def usable(llm: Any) -> bool:
    """本机大脑不用（同一时间只能做一件事：插一次会让她回答这句前从头重读）。"""
    if llm is None:
        return False
    from .models import is_local_url
    url = getattr(getattr(llm, "settings", None), "base_url", "") or ""
    return not is_local_url(url)


def note(raw: str) -> str:
    """跟在听懂的那句后面：识别原样转出来的字（她觉得程序听歪了，按原文自己判断）。"""
    return f"（识别原文：{raw}）"


def listen(agent: Any, heard: str, stopped: Callable[[], bool] = lambda: False) -> dict:
    """电话里一句话交给她之前：听懂一遍。返回 {"text", "raw", "changed", "secs"}。"""
    heard = (heard or "").strip()
    out = {"text": heard, "raw": heard, "changed": False, "secs": 0.0}
    llm = getattr(agent, "llm", None)
    if not heard or not usable(llm):
        return out
    fixed, changed, secs = understand(llm, heard, context_lines(getattr(agent, "history", None) or []),
                                      vocabulary(agent), stopped=stopped)
    out.update(text=fixed, changed=changed, secs=round(secs, 2))
    return out


__all__ = ["listen", "understand", "parse", "vocabulary", "context_lines", "note", "usable", "TIMEOUT"]

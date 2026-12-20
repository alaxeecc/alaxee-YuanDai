"""语音对话的实时管道（Pipecat）。只有真正开始语音对话时才导入，没装语音组件时不会被加载。

一次通话 = 一条管道：
    WebRTC 收音 → 语音识别（说完一段就送去识别）→ 说话检测 + 说完判断 → 远黛
    → 语音合成（按句子合成，先合成好的先播）→ WebRTC 播放

- 说话检测：Silero VAD；说完判断：Smart Turn v3（Pipecat 自带的 ONNX 小模型，本机 CPU，不需要显卡）。
- 远黛在后台线程里运行（和打字聊天用同一个对话、同一套工具和记忆），管道不会因为它在想而卡住。
- 打断（YuanDaiBrain）：
  - 她在说话时你开口：声音立刻停下（Pipecat 的打断）。她记下你实际听到了哪几句（播放完的句子），
    对话记录里标明“说到这里被打断了，后面这些没说出来”，下一轮她知道你没听到后面。
  - 只是咳嗽、杂音（识别不出字）或只说了“嗯”“啊”：她从被打断的地方接着说。
  - 她在想、在做事时你说了话：马上停下手上的事（任务可以继续），把你的话交给同一个任务，
    由她判断是改了要求、让她别做了，还是问了别的（简短回答后把原来的事做完）。
- 网页上的对话记录通过 WebRTC 数据通道实时推送（type="yuandai" 的消息），和打字聊天的格式一样。
"""
from __future__ import annotations

import asyncio
import io
import re
import sys
import threading
import time
from collections.abc import AsyncGenerator, Awaitable, Callable
from dataclasses import dataclass
from pathlib import Path

import httpx

from . import local_stt
from .net import NET
from loguru import logger

# Pipecat 默认把调试日志全打到黑色窗口里；只留警告和错误
# 另外几条是正常情况下也会出现的提示（只传声音没有视频、挂断时音轨结束），不打出来免得用户以为出错了
_HARMLESS = ("video transceiver is available", "Media stream error while reading the audio",
             "ttfs_p99_latency not set")
logger.remove()
logger.add(sys.stderr, level="WARNING", filter=lambda r: not any(h in r["message"] for h in _HARMLESS))


def _to_problems(message) -> None:
    """Pipecat 里面的错（模型加载不了、识别 / 朗读出错）只打日志、不往外抛：也记进程序出错记录，开发者在云端看得到。"""
    try:
        from . import diagnostics as diag
        from . import voice as vc
        r = message.record
        text = str(r["message"] or "").strip()
        first = re.sub(r"#\d+|0x[0-9a-f]+", "#", text.splitlines()[0] if text else "?")
        # 每句不同的部分（第几句的编号、没念的那句话）换掉：同一种错一天只记一条，次数另算
        first = re.sub(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}", "…", first)
        first = re.sub(r"not speaking \[.*", "not speaking […]", first)[:300]
        diag.report("语音通话（pipecat）", first,
                    f"{r['name']}:{r['line']}\n{text}\n{r['exception'] or ''}\n{vc.runtime_versions()}")
    except Exception:  # noqa: BLE001 — 记录出错不能影响通话
        pass


logger.add(_to_problems, level="ERROR", filter=lambda r: not any(h in r["message"] for h in _HARMLESS))
# 朗读被判“不能用了”、之后的话不念：Pipecat 只打警告。也记下来（12-03 电话里只剩文字，云端看不出后来为什么一直没声音）
_MUTED = ("is no longer usable", "completed with no audio")
logger.add(_to_problems, level="WARNING",
           filter=lambda r: r["level"].no < 40 and any(h in r["message"] for h in _MUTED))

from pipecat.audio.vad.silero import SileroVADAnalyzer  # noqa: E402
from pipecat.audio.vad.vad_analyzer import VADParams  # noqa: E402
from pipecat.frames.frames import (  # noqa: E402
    BotStartedSpeakingFrame,
    BotStoppedSpeakingFrame,
    CancelFrame,
    EndFrame,
    ErrorFrame,
    Frame,
    InterimTranscriptionFrame,
    LLMContextFrame,
    LLMFullResponseEndFrame,
    LLMFullResponseStartFrame,
    LLMTextFrame,
    OutputAudioRawFrame,
    StartFrame,
    TranscriptionFrame,
    TTSAudioRawFrame,
    TTSSpeakFrame,
    UserStartedSpeakingFrame,
    UserStoppedSpeakingFrame,
    VADUserStartedSpeakingFrame,
    VADUserStoppedSpeakingFrame,
)
from pipecat.pipeline.pipeline import Pipeline  # noqa: E402
from pipecat.pipeline.worker import PipelineParams, PipelineWorker  # noqa: E402
from pipecat.processors.aggregators.llm_context import LLMContext  # noqa: E402
from pipecat.processors.aggregators.llm_response_universal import (  # noqa: E402
    LLMContextAggregatorPair,
    LLMUserAggregatorParams,
)
from pipecat.processors.frame_processor import FrameDirection, FrameProcessor  # noqa: E402
from pipecat.services.settings import STTSettings, TTSSettings  # noqa: E402
from pipecat.services.stt_service import SegmentedSTTService  # noqa: E402
from pipecat.services.tts_service import TextAggregationMode, TTSService  # noqa: E402
from pipecat.turns.user_start.base_user_turn_start_strategy import BaseUserTurnStartStrategy  # noqa: E402
from pipecat.turns.user_stop.turn_analyzer_user_turn_stop_strategy import (  # noqa: E402
    TurnAnalyzerUserTurnStopStrategy,
)
from pipecat.utils.time import time_now_iso8601  # noqa: E402
from pipecat.workers.runner import WorkerRunner  # noqa: E402

OUT_RATE = 24000      # 播放用的采样率（Edge 朗读和 OpenAI 兼容的 pcm 都是 24 kHz）
IN_RATE = 16000       # 收音采样率（说话检测、说完判断、识别都用 16 kHz）
GREETING = "我在，你说。"
WAIT_LINE = "好，稍等，我看一下。"
RESUME_LINE = "嗯，我接着说。"
# 说话检测：连续听到 0.15 秒人声就算开口（Pipecat 默认 0.2 秒），音量门槛 0.45（默认 0.6）。
# 默认音量门槛按 0.4 秒的窗口算响度，开口时要等窗口里人声够多才过线，比实际开口晚 0.15 秒左右。
# 再低：外放时她自己没消干净的回声可能让她打断自己。实测（真实录音，到判定开口）：默认 0.42–0.43 秒 → 0.32–0.35 秒。
VAD_START_SECS = 0.15
VAD_MIN_VOLUME = 0.45
# 她说话时（和刚说完 1 秒内）你开口：识别只带开口前 0.5 秒的声音（默认 1 秒）。
# 那一秒里多半是她自己的声音从扬声器漏回麦克风，混进去会让你说的话识别不准。
PRE_SPEECH_WHILE_SHE_TALKS = 0.5
ECHO_TAIL_SECS = 1.0
# 回答边写边说：写完一句就交给朗读（句末标点、换行；英文句号后面要有空格）
_SENTENCE_END = re.compile(r"[。！？!?；;…\n]+[”’」』）)]*|\.(?=\s)")
# 说完判断（Smart Turn）觉得你话没说完时，最多再等多久的安静（Pipecat 默认 3 秒）。
# 判错了（中文说完了它以为没完）就是干等 3 秒，像对方走神了；真人一般停 1～2 秒就接话了。
TURN_SILENCE_SECS = 2.0
# 他停下来多久才算说完（#105：以前停 0.2 秒说完判断就下结论，“稍微一停她就开始回答”，一段话被拆成几段）。
# 设置里可选快 / 适中 / 耐心（voice.TURN_WAITS）；这里是没传设置时的默认（= 适中）。
TURN_PAUSE_SECS = 1.0
# 说到一半的样子（最后是逗号、“然后”“就是”“因为”这种）：哪怕说完判断觉得说完了，也再等这么久安静
TRAIL_HOLD_SECS = 1.5
_TRAIL_PUNCT = ("，", ",", "、", "：", ":", "…", "—", "-")
TRAIL_WORDS = ("然后", "还有", "就是", "那个", "这个", "因为", "所以", "但是", "可是", "不过", "而且", "或者", "还是",
               "比如", "比如说", "如果", "要是", "并且", "另外", "以及", "接着", "我想", "我觉得", "就是说", "也就是",
               "嗯", "呃", "额", "啊那", "和", "跟", "或", "把", "让", "给", "在", "的话", "的时候")
# 你说完了、她还没开口回答，你又接着说：这么多秒之内算同一段话（网页上接在同一个气泡里，她当成一段话来听）
MERGE_WINDOW = 8.0


def trails_off(text: str) -> bool:
    """听起来话没说完：最后是逗号 / 顿号，或者“然后”“因为”这种接下去的词。"""
    t = (text or "").strip()
    if not t:
        return False
    if is_filler(t):
        return False                  # 只是“嗯”“啊”：是应一声，不是话说到一半
    if t.endswith(_TRAIL_PUNCT):
        return True
    t = _PUNCT.sub("", t)
    return any(t.endswith(w) for w in TRAIL_WORDS)
# 他说完以后她多久还没开口，就先“嗯”一声（像真人那样，边想边应一声）。本机模型读提示要几秒时最明显
FILLER_AFTER = 1.0
# 轮着用；多数只是“嗯”（每句都说“我想想”反而假）
FILLERS_SAY = ("嗯……", "嗯，", "嗯……我想想。", "嗯……")
# 边写边说的第一句：写到逗号就先说（至少这么多字），不等整句写完，早一点开口
FIRST_CLAUSE_MIN = 6
_CLAUSE_END = re.compile(r"[，,、：:]+")
CUT_RESUME_WINDOW = 20.0   # 被打断后多久之内，杂音/“嗯”会让她接着说；再晚就算话题已经过去了
# 只是语气词（不算插话）：被打断后说这些，她接着说；她在做事时说这些，不打扰她
FILLERS = {"嗯", "嗯嗯", "啊", "呃", "额", "哦", "噢", "喔", "唔", "哈", "嘿", "诶", "欸", "嗯哼", "呣", "mm", "uh", "um"}
_PUNCT = re.compile(r"[\s，。！？、,.!?~…—\-]+")
# 边说边认（本机识别）：你说话时每隔多久把听到的认一遍。第一次在开口后 0.25 秒（缓冲里已经有开口前的半秒到一秒）。
# 认一次花的时间越长隔得越久（最多占一半 CPU），说很长一段话也不会把电脑占满。
INTERIM_FIRST = 0.25
INTERIM_EVERY = 0.4
INTERIM_MIN_SECS = 0.3
# 她说话时你说这些是在附和（“对”“好”），不是要打断她：她接着说
BACKCHANNELS = {"对", "对对", "对对对", "是", "是的", "是是", "嗯对", "对的", "好", "好的", "好好", "嗯好", "行", "哦哦",
                "没错", "可以", "明白", "知道了", "懂了", "哈哈", "哈哈哈", "真的", "这样啊", "原来如此", "ok", "okay"}
# 一个字也要停下来的
STOP_WORDS = {"停", "等", "别", "不"}
HER_WORDS_SECS = 15.0     # 认出来的字和她这么多秒内说过的话对得上：是她自己的声音漏回麦克风（回声），不算你说的


def split_sentences(text: str) -> list[str]:
    """按句末标点、换行切成句子（标点留在句子里）；太短的并到下一句，免得一个字一个字地念。"""
    out, start = [], 0
    for m in _SENTENCE_END.finditer(text):
        out.append(text[start:m.end()])
        start = m.end()
    if text[start:].strip():
        out.append(text[start:])
    merged: list[str] = []
    for piece in out:
        if merged and len(merged[-1].strip()) < 4:
            merged[-1] += piece
        else:
            merged.append(piece)
    return [p for p in merged if p.strip()]


def is_filler(text: str) -> bool:
    t = _PUNCT.sub("", text or "").lower()
    return not t or t in FILLERS or (len(set(t)) == 1 and t[0] in "嗯啊哦噢呃额唔")


def _bigrams(t: str) -> set[str]:
    return {t[i:i + 2] for i in range(len(t) - 1)} or ({t} if t else set())


def is_echo(text: str, hers: str) -> bool:
    """认出来的字是不是她自己刚说的话（外放时从扬声器漏回麦克风、回声没消干净）。"""
    t, h = _PUNCT.sub("", text or "").lower(), _PUNCT.sub("", hers or "").lower()
    if not t or not h:
        return False
    if t in h:
        return True
    grams = _bigrams(t)
    return len(grams) >= 2 and len(grams & _bigrams(h)) / len(grams) >= 0.6


def worth_hearing(text: str, hers: str = "", talking: bool = True) -> bool:
    """她在说话（talking）或刚说完时认出了这些字：算不算你开口了（要停下来听你说）。
    她在说话：咳嗽杂音（没字）、“嗯”、“对”“好”这类附和、只有一个字（“停”“等”除外）、她自己的回声都不算。
    她刚说完（回声还没散）：只有回声不算——“嗯”“好”可能就是在回答她。"""
    t = _PUNCT.sub("", text or "").lower()
    if not t or is_echo(t, hers):
        return False
    if not talking:
        return True
    if is_filler(t) or t in BACKCHANNELS:
        return False
    return len(t) >= 2 or t in STOP_WORDS


class HerWords:
    """她最近要说的话（交给朗读的句子），用来认出回声。"""

    def __init__(self) -> None:
        self._said: list[tuple[float, str]] = []

    def add(self, text: str) -> None:
        now = time.monotonic()
        self._said = [(t, s) for t, s in self._said if now - t < HER_WORDS_SECS] + [(now, text)]

    def recent(self) -> str:
        now = time.monotonic()
        return "".join(s for t, s in self._said if now - t < HER_WORDS_SECS)


def heard_prefix(spoken: str, content: str) -> str:
    """spoken 是她要说的整段话，content 是实际播放完的几句（Pipecat 用空格把句子连起来，可能带着“稍等”之类的话）。
    返回 spoken 里已经说出来的开头部分。对不上时按 content 本身算。"""
    c = _PUNCT.sub("", content or "")
    for filler in (GREETING, WAIT_LINE, RESUME_LINE):
        c = c.replace(_PUNCT.sub("", filler), "")
    for filler in sorted((_PUNCT.sub("", f) for f in FILLERS_SAY), key=len, reverse=True):   # 想的时候应的那一声：只在开头
        if c.startswith(filler) and not _PUNCT.sub("", spoken).startswith(filler):
            c = c[len(filler):]
            break
    if not c:
        return ""
    j = 0
    for i, ch in enumerate(spoken):
        if _PUNCT.fullmatch(ch):
            continue
        if ch != c[j]:
            return content.strip()
        j += 1
        if j == len(c):
            end = i + 1
            while end < len(spoken) and _PUNCT.fullmatch(spoken[end]):   # 句末标点也算说出来了
                end += 1
            return spoken[:end].strip()
    return content.strip()


ECHO_MIN = 4   # 和开场白重复的开头至少这么多字才跳过（太短的“好的”“嗯”重复一下也自然）


def unsaid_rest(said: str, text: str) -> str | None:
    """她做事前已经说过 said（开场白），现在要说 text：text 开头和 said 一样的部分不再说一遍。
    返回还要说的部分；text 整个都说过了返回 None（还没写完时：可能还在重复，先别说）。"""
    a, b = _PUNCT.sub("", said or ""), _PUNCT.sub("", text or "")
    if not a or not b:
        return text
    k = 0
    while k < len(a) and k < len(b) and a[k] == b[k]:
        k += 1
    if k == len(b):
        return None
    if k < ECHO_MIN:
        return text
    j = 0
    for i, ch in enumerate(text):                      # text 里第 k 个非标点字的位置
        if _PUNCT.fullmatch(ch):
            continue
        if j == k:
            return text[i:]
        j += 1
    return None


def _plain(text: str) -> str:
    return "".join(ch for ch in (text or "") if ch.isalnum())


HANGUP_TAIL = "吧啊呀哦嘛呢啦哈"          # “了”不去：“挂了”里的了是有意思的
HANGUP_NAMES = ("远黛", "远代", "远戴")


def hangup_said(text: str, words: list[str] | tuple[str, ...]) -> bool:
    """这一句是不是挂电话的口令（他自己设的，设置里）：整句就是口令，前面可以带她的名字、“好”“那”“嗯”，
    后面可以带语气词。一长句话里提到口令不算（“你说先挂了是什么意思”不挂）。"""
    s = _plain(text)
    if not s or not words:
        return False
    for name in HANGUP_NAMES:
        if s.startswith(name):
            s = s[len(name):]
            break
    s = s.rstrip(HANGUP_TAIL)
    for w in words:
        w = _plain(w).rstrip(HANGUP_TAIL) or _plain(w)
        if len(w) < 2:
            continue
        if s == w or (s.endswith(w) and len(s) - len(w) <= 2 and all(ch in "好那嗯行啊哦" for ch in s[:-len(w)])):
            return True
    return False


class BrainBusy(Exception):
    """远黛正在回答打字聊天里的问题（同一时间只能做一件事）。"""


# ---------------------------------------------------------------- 给用户看的错误


def friendly_http_error(what: str, e: Exception) -> str:
    if isinstance(e, httpx.HTTPStatusError):
        code = e.response.status_code
        body = e.response.text[:200]
        if code in (401, 403):
            return f"{what}的 Key 不对或已失效（{code}）。请在“设置 → 语音对话”里重新粘贴 Key。原始信息：{body}"
        if code == 404:
            return f"{what}的地址或模型名不对（404）。请在“设置 → 语音对话”里检查。原始信息：{body}"
        if code == 429:
            return f"{what}请求太频繁或额度用完了（429），稍等一会儿再说。原始信息：{body}"
        return f"{what}出错了（{code}）：{body}"
    if isinstance(e, httpx.TimeoutException):
        return f"{what}超时了，请检查网络后再试。"
    if isinstance(e, httpx.TransportError):
        return f"连不上{what}服务，请检查网络（例如代理是否开着）。原始信息：{type(e).__name__}: {e}"
    return f"{what}出错了：{type(e).__name__}: {e}"


# ---------------------------------------------------------------- 朗读前整理文字

_DID = re.compile(r"〔(这一轮你|程序记录)[^〕]*(〕|$)")
_EMOJI = re.compile("[\U0001F000-\U0001FAFF\u2600-\u27BF\uFE0F\u200d]")


def speakable(text: str) -> str:
    """把回答整理成适合朗读的文字：去掉 Markdown 符号、代码块、网址和表情。"""
    t = text or ""
    t = _DID.sub("", t)                                          # 程序记的“〔程序记录：…〕”，她学着写了也不念
    t = re.sub(r"```.*?```", "（代码已经显示在屏幕上）", t, flags=re.S)
    t = re.sub(r"!\[[^\]]*\]\([^)]*\)", "", t)                 # 图片
    t = re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", t)             # [文字](链接) → 文字
    t = re.sub(r"https?://\S+", "（链接见屏幕）", t)
    t = re.sub(r"`([^`]*)`", r"\1", t)
    t = re.sub(r"^[ \t]{0,3}(#{1,6}|>|[-*+]|\d+[.)])[ \t]+", "", t, flags=re.M)  # 标题、引用、列表符号
    t = re.sub(r"^[ \t]*\|?[-:| ]{3,}\|?[ \t]*$", "", t, flags=re.M)  # 表格分隔线
    t = re.sub(r"^[ \t]*\|(.*?)\|?[ \t]*$", lambda m: "，".join(c.strip() for c in m[1].split("|") if c.strip()),
               t, flags=re.M)                                   # 表格的一行 → 用逗号隔开
    t = t.replace("|", "，")
    t = re.sub(r"(\*\*|__|\*|~~)", "", t)
    t = _EMOJI.sub("", t)
    t = re.sub(r"[ \t]+", " ", t)
    # 每行末尾没有标点的补一个句号，朗读时才会停顿（不然“第一\n第二”会连着念）
    lines = [ln.strip() for ln in t.splitlines()]
    t = "\n".join(ln if re.search(r"[。！？!?.,，、；;：:…）)」』]$", ln) else ln + "。" for ln in lines if ln)
    return t.strip()


_TAGS = re.compile(r"<\|[^|>]*\|>")   # SenseVoice 偶尔带的 <|zh|><|NEUTRAL|> 之类的标记


# 识别把杂音认成的“话”：只有标点（“.”“。”），或者只是英文的哼声（“Mm.”“Hm.”“Uh”）。
# 云端记录（11-23～12-02）：这样的“话”有 10 次被当成他说了一句（“.” 8 次、“Hm.”“Mm.” 各一次），她每次回一句“嗯，我在”。
# 中文的“嗯”“好”“对”不算杂音：她问“要我接着做吗”，他回一个“嗯”就是同意。
_NOISE = re.compile(r"(?:m+|h+m+|u+h+|u+m+|e+r+|a+h+)", re.I)
_NOT_WORDS = re.compile(r"[\s\W_]+", re.U)


def clean_transcript(text: str) -> str:
    """识别结果去掉标记；只是杂音（见 _NOISE）的返回空——跟没听到话一样处理，不算他说了一句。"""
    t = _TAGS.sub("", text or "").strip()
    words = _NOT_WORDS.sub("", t)
    if not words or _NOISE.fullmatch(words):
        return ""
    return t


# ---------------------------------------------------------------- 语音识别


class OpenAICompatSTT(SegmentedSTTService):
    """把每段话（WAV）发给 OpenAI 兼容的 /audio/transcriptions 接口。"""

    def __init__(self, *, base_url: str, model: str, api_key: str = "", extra: dict | None = None,
                 report: Callable[[dict], None] | None = None, transport: httpx.AsyncBaseTransport | None = None,
                 engine: str = "", **kwargs):
        # ttfs_p99_latency：从说完到拿到识别结果大约要多久（云端一般 1 秒内），说完判断会参考它
        kwargs.setdefault("ttfs_p99_latency", 1.5)
        super().__init__(settings=STTSettings(model=model, language=None), **kwargs)
        self._engine = engine or "cloud"
        self._url = base_url.rstrip("/") + "/audio/transcriptions"
        self._model = model
        self._key = api_key
        self._extra = extra or {}
        self._report = report or (lambda _ev: None)
        self._client = httpx.AsyncClient(timeout=httpx.Timeout(30, connect=10), transport=transport,
                                         trust_env=False, proxy=None if transport else NET.route(self._url))
        # 这一段没识别出字（咳嗽、杂音）：马上告诉 YuanDaiBrain（不然要等 Pipecat 的 5 秒超时才知道这一轮没说话）
        self.on_no_words: Callable[[], Awaitable[None]] | None = None
        self._she_talks = False
        self._she_stopped_at = 0.0
        self.said_at = 0.0          # 最近一段话你说完的时刻（time.monotonic）
        self.last_ms = 0            # 最近一次识别用了多久（毫秒）

    async def process_frame(self, frame: Frame, direction: FrameDirection):
        # 播放端会把“她开始 / 停止说话”往回传一份，经过这里
        if isinstance(frame, BotStartedSpeakingFrame):
            self._she_talks = True
        elif isinstance(frame, BotStoppedSpeakingFrame):
            self._she_talks, self._she_stopped_at = False, time.monotonic()
        await super().process_frame(frame, direction)

    def she_talked_recently(self) -> bool:
        return self._she_talks or time.monotonic() - self._she_stopped_at < ECHO_TAIL_SECS

    async def _handle_user_started_speaking(self, frame):
        if self.she_talked_recently():
            buf = getattr(self._speech_buffer, "_buffer", None)
            keep = int(self.sample_rate * PRE_SPEECH_WHILE_SHE_TALKS) * 2
            if isinstance(buf, bytearray) and keep and len(buf) > keep:
                del buf[: len(buf) - keep]
        await super()._handle_user_started_speaking(frame)

    async def _handle_user_stopped_speaking(self, frame):
        # 说话检测要安静 stop_secs 秒才报“停了”：真正说完是那么久之前
        self.said_at = time.monotonic() - float(getattr(frame, "stop_secs", 0) or 0)
        await super()._handle_user_stopped_speaking(frame)

    def can_generate_metrics(self) -> bool:
        return True

    async def cleanup(self):
        await super().cleanup()
        await self._client.aclose()

    async def transcribe(self, wav: bytes) -> str:
        headers = {"Authorization": f"Bearer {self._key}"} if self._key else {}
        data = {"model": self._model, "response_format": "json", **{k: str(v) for k, v in self._extra.items()}}
        r = await self._client.post(self._url, headers=headers, data=data,
                                    files={"file": ("speech.wav", wav, "audio/wav")})
        r.raise_for_status()
        try:
            return clean_transcript(str(r.json().get("text") or ""))
        except ValueError:
            return clean_transcript(r.text)

    async def run_stt(self, audio: bytes) -> AsyncGenerator[Frame, None]:
        t0 = time.monotonic()
        try:
            text = await self.transcribe(audio)
            self.last_ms = int((time.monotonic() - t0) * 1000)
        except Exception as e:  # noqa: BLE001
            msg = friendly_http_error("语音识别", e)
            self._report({"type": "voice_error", "text": msg})
            from .checkup import mark
            mark(None, "voice_listen", "failed", msg[:200], engine=self._engine)   # 运行账本第二批：识别出错了
            yield ErrorFrame(error=msg)
            return
        if text:
            self._report({"type": "voice_heard", "text": text, "final": True})
            # 整段识别：拿到的就是这一段的最终结果（finalized）。不标的话，说完判断要等满 ttfs_p99_latency（1.5 秒）
            # 才敢认定你说完了——识别 0.4 秒就回来了，也白等 1 秒多。
            yield TranscriptionFrame(text, self._user_id, time_now_iso8601(), None, finalized=True)
        elif self.on_no_words is not None:
            await self.on_no_words()


class LocalSTT(OpenAICompatSTT):
    """在这台电脑上识别（SenseVoice-Small，sherpa-onnx，CPU）：不联网、不要 Key，几十到一两百毫秒出结果。

    边说边认：你说话时每隔 INTERIM_EVERY 秒把这段话从头认一遍，认出的字马上发出去（InterimTranscriptionFrame，
    网页上实时显示“你：……”；她在说话时，认出真的字才打断她，见 HearWordsStart）。你停下来时整段再认一次作为最终结果，
    和以前一样准（SenseVoice 不是流式模型，但一次算完整段很快，反复认几次也不费事）。"""

    streaming = True

    def __init__(self, *, model_dir: str, report: Callable[[dict], None] | None = None, factory=None, **kwargs):
        kwargs.setdefault("ttfs_p99_latency", 0.5)
        super().__init__(base_url="http://127.0.0.1", model="SenseVoice-Small", report=report, engine="local", **kwargs)
        self._data_dir = Path(model_dir).parent.parent      # model_dir = data/voice/sensevoice
        self._factory = factory
        self._interim: asyncio.Task | None = None
        self.interims = 0            # 这次通话边说边认了几次（测试、排查用）
        # 通话一开始就在后台把模型加载好（一两秒），第一句话就不用等
        threading.Thread(target=self._warm, daemon=True, name="local-stt-warm").start()

    def _warm(self) -> None:
        try:
            local_stt.recognizer(self._data_dir, self._factory)
        except Exception as e:  # noqa: BLE001  真识别时再报错；先记下来（开发者在云端看得到是哪一步加载不了）
            import traceback

            from . import diagnostics as diag
            from . import voice as vc
            diag.report("本机语音识别", f"模型加载不了：{type(e).__name__}: {e}",
                        "".join(traceback.format_exception(type(e), e, e.__traceback__)) + "\n" + vc.runtime_versions())

    async def transcribe(self, wav: bytes) -> str:
        return clean_transcript(await asyncio.to_thread(local_stt.transcribe, self._data_dir, wav, self._factory))

    # ----- 边说边认

    async def _handle_user_started_speaking(self, frame):
        await super()._handle_user_started_speaking(frame)
        self._stop_interim()
        self._interim = asyncio.get_running_loop().create_task(self._interim_loop(self._segment_count))

    async def _handle_user_stopped_speaking(self, frame):
        self._stop_interim()           # 停下来了：整段认一次（最终结果），不再认半截的
        await super()._handle_user_stopped_speaking(frame)

    def _stop_interim(self) -> None:
        if self._interim is not None:
            self._interim.cancel()
            self._interim = None

    async def cancel(self, frame):
        self._stop_interim()
        await super().cancel(frame)

    async def cleanup(self):
        self._stop_interim()
        await super().cleanup()

    def _listening_to(self, seg: int) -> bool:
        return seg == self._segment_count and bool(getattr(self._speech_buffer, "_speaking", False))

    async def _interim_loop(self, seg: int) -> None:
        wait, last_len, last_text = INTERIM_FIRST, 0, ""
        rate = self.sample_rate or IN_RATE
        while True:
            await asyncio.sleep(wait)
            wait = INTERIM_EVERY
            buf = getattr(self._speech_buffer, "_buffer", None)
            if not isinstance(buf, (bytes, bytearray)) or not self._listening_to(seg):
                return
            pcm = bytes(buf)
            if len(pcm) < int(rate * INTERIM_MIN_SECS) * 2 or len(pcm) == last_len:
                continue
            last_len = len(pcm)
            t0 = time.monotonic()
            try:
                text = clean_transcript(await asyncio.to_thread(
                    local_stt.transcribe_pcm, self._data_dir, pcm, rate, self._factory))
            except Exception:  # noqa: BLE001 — 半截的认不出来不要紧，说完整段认的时候再报错
                return
            took = time.monotonic() - t0
            wait = max(INTERIM_EVERY - took, took)
            if not self._listening_to(seg):
                return
            self.interims += 1
            if text and text != last_text:
                last_text = text
                await self.push_frame(InterimTranscriptionFrame(text, self._user_id, time_now_iso8601()))
                self._report({"type": "voice_heard", "text": text, "final": False})


def make_stt(cfg: dict, notify: Callable[[dict], None], transport: httpx.AsyncBaseTransport | None = None,
             factory=None):
    if cfg.get("id") == "local":
        return LocalSTT(model_dir=cfg["dir"], report=notify, factory=factory)
    return OpenAICompatSTT(base_url=cfg["base_url"], model=cfg["model"], api_key=cfg["api_key"],
                           extra=cfg["extra"], report=notify, transport=transport,
                           engine=str(cfg.get("id") or "cloud"))


# ---------------------------------------------------------------- 语音合成


def decode_to_pcm(data: bytes, rate: int, fmt: str | None = None) -> bytes:
    """把 mp3 等压缩音频解码成单声道 16 位 PCM（用 PyAV，WebRTC 本来就要用它，不需要另装 ffmpeg）。"""
    import av

    out = bytearray()
    with av.open(io.BytesIO(data), format=fmt) as container:
        resampler = av.AudioResampler(format="s16", layout="mono", rate=rate)
        for frame in container.decode(audio=0):
            for f in resampler.resample(frame):
                out += f.to_ndarray().tobytes()
        for f in resampler.resample(None):
            out += f.to_ndarray().tobytes()
    return bytes(out)


class _ChunkingTTS(TTSService):
    def __init__(self, *, report: Callable[[dict], None] | None = None, voice: str = "", model: str = "",
                 engine: str = "", **kwargs):
        # 交过来的文字已经是整句（YuanDaiBrain 按句切好）：拿到就合成。
        # Pipecat 默认自己按句子切，要等到下一句的第一个字才确认上一句写完了，边写边说时每句都晚一拍。
        kwargs.setdefault("text_aggregation_mode", TextAggregationMode.TOKEN)
        # Pipecat 默认：连着 3 句没出声就认定朗读坏了，这通电话剩下的话一句都不念（只剩文字）。
        # 12-03 他在电话里发现她“发的都变成文字了”，云端只有一条“TTS context … completed with no audio”：
        # 几句短的（“嗯……”这种想的时候应的一声）没念出声，整通电话就哑了。没出声的那句照样记下来（下面 LocalLlamaTTS），但不判死刑。
        kwargs.setdefault("max_consecutive_zero_audio_contexts", 0)
        super().__init__(push_start_frame=True, push_stop_frames=True, sample_rate=OUT_RATE,
                         settings=TTSSettings(model=model or None, voice=voice or None, language="zh"),
                         **kwargs)
        self._voice = voice
        self._report = report or (lambda _ev: None)
        self._engine = engine or "tts"
        # 固定的几句（问候、“稍等”、“我接着说”、想的时候应的那一声）：通话一开始就合成好存着，要说时马上说，
        # 不用每次再等朗读服务（Edge 从国内连一次要零点几秒到一秒）
        self._cache: dict[str, bytes] = {}
        self._warm_task: asyncio.Task | None = None

    def can_generate_metrics(self) -> bool:
        return True

    async def synthesize(self, text: str) -> AsyncGenerator[bytes, None]:  # pragma: no cover - 子类实现
        raise NotImplementedError
        yield b""

    async def warm(self, lines) -> None:
        for line in lines:
            if line in self._cache:
                continue
            try:
                pcm = bytearray()
                async for p in self.synthesize(line):
                    pcm += p
                if pcm:
                    self._cache[line] = bytes(pcm)
            except Exception:  # noqa: BLE001 — 存不了就到时候现合成
                pass

    async def process_frame(self, frame: Frame, direction: FrameDirection):
        await super().process_frame(frame, direction)
        if isinstance(frame, StartFrame) and self._warm_task is None:
            self._warm_task = self.create_task(self.warm((WAIT_LINE, RESUME_LINE, *FILLERS_SAY)), "tts-warm")

    async def run_tts(self, text: str, context_id: str) -> AsyncGenerator[Frame, None]:
        try:
            await self.start_tts_usage_metrics(text)
            step = max(self.sample_rate // 10, 1) * 2      # 每块 100 毫秒
            cached = self._cache.get(text.strip())
            source = self._replay(cached) if cached else self.synthesize(text)
            async for pcm in source:
                await self.stop_ttfb_metrics()
                for i in range(0, len(pcm), step):
                    yield TTSAudioRawFrame(audio=pcm[i:i + step], sample_rate=self.sample_rate, num_channels=1,
                                           context_id=context_id)
        except Exception as e:  # noqa: BLE001
            msg = self.explain(e)
            self._report({"type": "voice_error", "text": msg})
            from .checkup import mark
            mark(None, "voice_read", "failed", msg[:200], engine=self._engine)   # 运行账本第二批：朗读出错了
            yield ErrorFrame(error=msg)
        finally:
            await self.stop_ttfb_metrics()

    def explain(self, e: Exception) -> str:
        return friendly_http_error("语音合成", e)

    @staticmethod
    async def _replay(pcm: bytes) -> AsyncGenerator[bytes, None]:
        yield pcm


class Mp3Stream:
    """边收 mp3 边解码成 PCM：收到第一小段就能开始播，不等整句的声音都下载完。"""

    def __init__(self, rate: int):
        import av
        self._av = av
        self._codec = av.CodecContext.create("mp3", "r")
        self._resampler = av.AudioResampler(format="s16", layout="mono", rate=rate)
        self._rate = rate
        self._skip: int | None = None       # 开头要丢掉的字节：mp3 编解码器自带的一小段静音

    # mp3 编码器 + 解码器在开头垫的静音（576 + 529 个采样）。整段解码时文件头会告诉解码器去掉，边收边解码得自己去掉
    MP3_DELAY = 1105

    def _frames(self, frames) -> bytes:
        out = bytearray()
        for fr in frames:
            if self._skip is None:
                self._skip = round(self.MP3_DELAY * (self._rate or fr.sample_rate) / (fr.sample_rate or self._rate or 1)) * 2
            for f in self._resampler.resample(fr):
                out += f.to_ndarray().tobytes()
        if self._skip:
            drop = min(self._skip, len(out))
            self._skip -= drop
            del out[:drop]
        return bytes(out)

    def feed(self, data: bytes) -> bytes:
        out = bytearray()
        for packet in self._codec.parse(data):
            try:
                out += self._frames(self._codec.decode(packet))
            except self._av.error.InvalidDataError:      # 文件头之类不是声音的部分
                continue
        return bytes(out)

    def end(self) -> bytes:
        out = bytearray(self.feed(b""))
        try:
            out += self._frames(self._codec.decode(None))
        except Exception:  # noqa: BLE001
            pass
        for f in self._resampler.resample(None):
            out += f.to_ndarray().tobytes()
        return bytes(out)


class EdgeTTS(_ChunkingTTS):
    """微软 Edge 的“大声朗读”（edge-tts）：免费、不需要 Key、中文声音自然。"""

    async def synthesize(self, text: str) -> AsyncGenerator[bytes, None]:
        import edge_tts

        # 边收边解码：Edge 一边合成一边传 mp3，收到一小段就先放出去（以前要等整句都传完、整段解码完才开始播）
        dec = Mp3Stream(self.sample_rate)
        carry = b""
        async for chunk in edge_tts.Communicate(text, self._voice or "zh-CN-XiaoxiaoNeural").stream():
            if chunk.get("type") == "audio" and chunk.get("data"):
                pcm = carry + dec.feed(chunk["data"])
                cut = len(pcm) - len(pcm) % 2
                carry = pcm[cut:]
                if cut:
                    yield pcm[:cut]
        tail = carry + dec.end()
        if len(tail) >= 2:
            yield tail[: len(tail) - len(tail) % 2]

    def explain(self, e: Exception) -> str:
        t = f"{type(e).__name__}: {e}"
        if "403" in t:
            return ("微软 Edge 朗读拒绝了请求（403）：通常是微软改了接口，需要更新语音组件。"
                    "可以先在“设置 → 语音对话”里把语音合成换成别的服务。原始信息：" + t[:200])
        if "NoAudioReceived" in t:
            return "微软 Edge 朗读没有返回声音，可能是选的声音不支持这段文字。原始信息：" + t[:200]
        return "微软 Edge 朗读出错了（请检查网络，例如代理是否开着）。原始信息：" + t[:200]


class OpenAICompatTTS(_ChunkingTTS):
    """OpenAI 兼容的 /audio/speech（硅基流动 CosyVoice2、OpenAI 等），要 24 kHz 的 pcm，边下载边播放。"""

    def __init__(self, *, base_url: str, api_key: str = "", extra: dict | None = None,
                 transport: httpx.AsyncBaseTransport | None = None, **kwargs):
        super().__init__(**kwargs)
        self._url = base_url.rstrip("/") + "/audio/speech"
        self._key = api_key
        self._model = kwargs.get("model", "")
        self._extra = extra or {}
        self._client = httpx.AsyncClient(timeout=httpx.Timeout(60, connect=10), transport=transport,
                                         trust_env=False, proxy=None if transport else NET.route(self._url))

    async def cleanup(self):
        await super().cleanup()
        await self._client.aclose()

    async def synthesize(self, text: str) -> AsyncGenerator[bytes, None]:
        headers = {"Authorization": f"Bearer {self._key}"} if self._key else {}
        body = {"model": self._model, "input": text, "voice": self._voice, "response_format": "pcm",
                **self._extra}
        async with self._client.stream("POST", self._url, headers=headers, json=body) as r:
            if r.status_code >= 400:
                await r.aread()
                r.raise_for_status()
            carry = b""
            async for chunk in r.aiter_bytes():
                chunk = carry + chunk
                cut = len(chunk) - len(chunk) % 2          # 16 位采样不能从中间切开
                carry = chunk[cut:]
                if cut:
                    yield chunk[:cut]


class LocalLlamaTTS(_ChunkingTTS):
    """本机朗读（local_tts.py）：远黛自己开的朗读用 llama-server 的 POST /tts，边合成边传 16 位 PCM。
    每句都用同一段参考录音（她的声音）和同一个随机种子，听起来是同一个人。模型的采样率（VoxCPM2 是 48 kHz）
    在响应头里，这里换成 24 kHz 再播。"""

    def __init__(self, *, base_url: str, ref: str = "", ref_text: str = "", extra: dict | None = None,
                 style: str = "", transport: httpx.AsyncBaseTransport | None = None, cert: str = "",
                 headers: dict | None = None, **kwargs):
        super().__init__(**kwargs)
        self._url = base_url.rstrip("/") + "/tts"
        self._remote = bool(cert)
        # 他做的声音（VoxCPM2）：每句话开头带上语气描述“(慢一点，懒洋洋地撒娇)”，照着参考录音的声音、用这种语气说（不念出来）
        self._style = re.sub(r"[()（）]", " ", style or "").strip()
        self._extra = dict(extra or {})
        self._model = kwargs.get("model", "")
        if ref:
            try:
                import base64
                self._extra["speaker_ref_b64"] = base64.b64encode(Path(ref).read_bytes()).decode("ascii")
                if ref_text:
                    self._extra["speaker_ref_text"] = ref_text
            except OSError:
                pass                                   # 参考录音没了：用模型自己的声音
        kw: dict = {}
        if cert and transport is None:
            from .tts_remote import ssl_context
            kw["verify"] = ssl_context(cert)            # 朗读服务器（tts_remote.py）：只认它那张证书
        self._client = httpx.AsyncClient(timeout=httpx.Timeout(120, connect=8 if cert else 5), transport=transport,
                                         trust_env=False, headers=headers or {}, **kw)

    async def cleanup(self):
        await super().cleanup()
        await self._client.aclose()

    async def synthesize(self, text: str) -> AsyncGenerator[bytes, None]:
        from . import local_tts as lt
        # 开头括号里的字 VoxCPM2 会当成“声音描述”（不念出来、还会改掉声音）：去掉
        text = re.sub(r"^\s*[（(][^）)]*[）)]\s*", "", text).strip()
        if not re.search(r"[\w\u4e00-\u9fff]", text):
            # 整句只有“（轻笑）”、标点、表情：没什么可念的。以前直接返回，pipecat 记一条“TTS context completed with no audio”
            # 的错误（云端 12-03 01:58、09:38 各一次）——给一小段静音，算这句说完了
            yield b"\0\0" * int((self.sample_rate or OUT_RATE) * 0.04)
            return
        body = {"input": f"({self._style}){text}" if self._style else text,
                "response_format": "pcm16", "stream": True, **self._extra}
        if self._model in lt.MODELS:
            body["n_predict"] = lt.max_frames(self._model, text)
        got = sent = 0
        async with self._client.stream("POST", self._url, json=body) as r:
            if r.status_code >= 400:
                await r.aread()
                r.raise_for_status()
            ctype = r.headers.get("content-type", "")
            conv = lt.RateStream(lt.rate_of(ctype, OUT_RATE), self.sample_rate or OUT_RATE, lt.channels_of(ctype))
            async for chunk in r.aiter_bytes():
                got += len(chunk)
                out = conv.feed(chunk)
                if out:
                    sent += len(out)
                    yield out
            status = r.status_code
        if not sent:
            # 朗读引擎回了 200 却没有声音：记下是哪句、引擎回了什么，开发者从云端看得到（以前只知道“没出声”，不知道为什么）
            from . import diagnostics
            diagnostics.report("本机朗读没出声", f"HTTP {status}，{ctype or '没有类型'}，收到 {got} 字节",
                               f"这句：{text[:80]}（{len(text)} 字）；模型 {self._model or '?'}", kind="voice")

    def explain(self, e: Exception) -> str:
        if isinstance(e, (httpx.ConnectError, httpx.ConnectTimeout)):
            if self._remote:
                return "连不上朗读服务器（看“设置 → 语音对话 → 朗读放在服务器上”）"
            return "本机朗读还没开好（朗读模型正在加载，或者没开起来，看“设置 → 语音对话”）"
        return friendly_http_error("朗读服务器" if self._remote else "本机朗读", e)


def make_tts(tts: dict, report: Callable[[dict], None], transport: httpx.AsyncBaseTransport | None = None,
             call: bool = False):
    """call：打电话用（要快开口）——本机朗读念得再细也最多 local_tts.CALL_STEPS 步；语音条、试听按他选的。"""
    if tts["id"] == "edge":
        return EdgeTTS(voice=tts["voice"], report=report, engine="edge")
    if tts["id"] == "local":
        from . import local_tts as lt
        extra = dict(tts["extra"])
        if call and "flow_steps" in extra:
            from . import tts_remote
            most = tts_remote.CALL_STEPS if tts.get("remote") else lt.CALL_STEPS   # 服务器只有 CPU：打电话少走几步
            extra["flow_steps"] = min(int(extra["flow_steps"]), most)
        return LocalLlamaTTS(base_url=tts["base_url"], ref=tts.get("ref", ""), ref_text=tts.get("ref_text", ""),
                             style=tts.get("style", ""), model=tts["model"], voice=tts["voice"], extra=extra, report=report,
                             transport=transport, cert=tts.get("cert", ""), headers=tts.get("headers"), engine="local")
    return OpenAICompatTTS(base_url=tts["base_url"], api_key=tts["api_key"], model=tts["model"],
                           voice=tts["voice"], extra=tts["extra"], report=report, transport=transport,
                           engine=str(tts.get("id") or "cloud"))


def ran_long(tts: dict, text: str, nbytes: int) -> bool:
    """本机朗读这一句念到了帧数上限（local_tts.max_frames）——多半是停不下来、在重复。"""
    from . import local_tts as lt
    if tts.get("id") != "local" or tts.get("model") not in lt.MODELS:
        return False
    spoken = re.sub(r"^\s*[（(][^）)]*[）)]\s*", "", text).strip()
    limit = lt.max_frames(tts["model"], spoken) * lt.MODELS[tts["model"]]["frame_ms"] / 1000
    return nbytes / 2 / OUT_RATE >= limit * 0.9


async def preview_tts(tts: dict, text: str, transport: httpx.AsyncBaseTransport | None = None) -> bytes:
    """“试听”：合成一句话，返回 WAV（不经过 WebRTC，用来单独检查语音合成能不能用）。"""
    import wave

    errors: list[str] = []
    pcm = bytearray()
    for attempt in range(2):
        service = make_tts(tts, lambda ev: errors.append(ev.get("text", "")), transport=transport)
        pcm = bytearray()
        try:
            async for p in service.synthesize(text):
                pcm += p
        except Exception as e:  # noqa: BLE001
            raise RuntimeError(service.explain(e)) from e
        finally:
            client = getattr(service, "_client", None)
            if client is not None:
                await client.aclose()
        if attempt or not ran_long(tts, text, len(pcm)):
            break
        # VoxCPM2 偶尔停不下来、把几个字念好几遍（llama.cpp 还没有官方的“坏了换个种子重来”）：念到了上限就换个种子再念一次
        tts = {**tts, "extra": {**tts.get("extra", {}), "seed": int(tts.get("extra", {}).get("seed", 42)) + 7}}
    if not pcm:
        raise RuntimeError("语音合成没有返回声音。")
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(OUT_RATE)
        w.writeframes(bytes(pcm))
    return buf.getvalue()


# ---------------------------------------------------------------- 远黛


@dataclass
class Brain:
    """管道和远黛之间的接口：run 在后台线程里调用，返回要朗读的回答；stop 让远黛尽快停下（挂断时）。

    interject：她在做事时用户说了话——马上停下，下一次 run 把这句话交给同一个任务（None = 等她做完再回答）。
    heard：她说的话被打断了——(整段要说的话, 用户实际听到的开头部分)，用来更正对话记录。
    """

    run: Callable[[str, Callable[[dict], None]], str]
    stop: Callable[[], None]
    interject: Callable[[], None] | None = None
    heard: Callable[[str, str], None] | None = None


def _message_text(m) -> str:
    content = m.get("content") if isinstance(m, dict) else getattr(m, "content", None)
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return "".join(p.get("text", "") for p in content if isinstance(p, dict) and p.get("type") == "text")
    return ""


def _message_role(m) -> str:
    return m.get("role", "") if isinstance(m, dict) else getattr(m, "role", "")


class YuanDaiBrain(FrameProcessor):
    """用户说完一轮 → 交给远黛（后台线程）→ 把回答交给语音合成。"""

    def __init__(self, brain: Brain, notify: Callable[[dict], None], hangup: list[str] | None = None, **kwargs):
        super().__init__(**kwargs)
        self._brain = brain
        self._notify = notify
        self._hangup = list(hangup or [])    # 挂电话的口令（他设的）：听到就挂，不交给她、不打断她手上的事
        self._seen = 0
        self._pending: list[str] = []
        self._wake: asyncio.Event | None = None
        self._worker_task: asyncio.Task | None = None
        self._loop: asyncio.AbstractEventLoop | None = None
        self._busy = False                   # 远黛正在想 / 做事
        self._speaking: dict | None = None   # 正在说的回答 {"text", "before"}（before：之前已经说出来的部分）
        self._cut: dict | None = None        # 被打断的回答 {"text", "heard", "at", "run"}
        self._run: dict | None = None        # 正在进行的这一轮（边写边说的状态）
        self._timing: dict | None = None     # 这一轮的耗时：你说完 → 听懂 → 想好第一句 → 开口
        self._filler_n = -1                  # 上次用的是 FILLERS_SAY 的第几个
        self._more = False                   # 等着的这句是接着上一句说的（她还没回答就被你接上了）
        self.stt: OpenAICompatSTT | None = None

    # ----- 打断

    async def assistant_stopped(self, content: str, interrupted: bool) -> None:
        """一段话说完或被打断（Pipecat 的 on_assistant_turn_stopped；content = 播放完的句子）。"""
        sp = self._speaking
        if sp is None:
            return                                         # 问候、“稍等”这类不记
        if not interrupted:
            self._speaking = None
            return
        heard = sp["before"] + heard_prefix(sp["text"][len(sp["before"]):], content)
        self._speaking = None
        seg, rs = sp.get("seg"), self._run
        self._cut = {"text": sp["text"], "heard": heard, "at": asyncio.get_running_loop().time(),
                     "run": rs if seg is not None else None}
        if seg is not None and rs is not None:
            seg["cut"] = rs["cut"] = True      # 边写边说时被打断：后面写出来的不再说
        self._notify({"type": "voice_cut", "heard": heard, "unsaid": sp["text"][len(heard):].strip()})

    async def user_turn_without_words(self) -> None:
        """用户这一轮没说出字（咳嗽、杂音，或识别不出来）。"""
        await self._maybe_go_on()

    def _settle_cut(self) -> None:
        """被打断的那段话不再接着说了：把“用户实际听到了哪些”告诉远黛。"""
        cut, self._cut = self._cut, None
        if cut and self._brain.heard is not None:
            try:
                self._brain.heard(cut["text"], cut["heard"])
            except Exception:  # noqa: BLE001 — 记录更正失败不影响对话
                pass

    async def _maybe_go_on(self) -> bool:
        """刚被打断、用户其实没说什么：从打断的地方接着说。"""
        cut = self._cut
        if cut is None:
            return False
        if self._busy:
            rs = self._run
            if rs is not None and cut.get("run") is rs:
                rs["go_on"] = True                 # 她还在写这段回答：写完再接着说
                return True
            return False
        if asyncio.get_running_loop().time() - cut["at"] > CUT_RESUME_WINDOW:
            self._settle_cut()
            return False
        rest = cut["text"][len(cut["heard"]):].strip()
        self._cut = None
        if not rest:
            return False
        self._notify({"type": "voice_resume", "text": rest})
        await self._say(cut["text"], RESUME_LINE + rest, before=cut["heard"])
        return True

    async def _say(self, full: str, words: str, before: str = "") -> None:
        self._speaking = {"text": full, "before": before}
        self._words_started()
        await self.push_frame(LLMFullResponseStartFrame())
        for sentence in split_sentences(words):        # 一句一句交给朗读：第一句合成好就开口
            await self.push_frame(LLMTextFrame(sentence))
        await self.push_frame(LLMFullResponseEndFrame())

    async def process_frame(self, frame: Frame, direction: FrameDirection):
        await super().process_frame(frame, direction)
        if isinstance(frame, StartFrame):
            self._loop = asyncio.get_running_loop()
            self._wake = asyncio.Event()
            if self._pending:
                self._wake.set()                  # 开始前就交来的话（hear）
            self._worker_task = self.create_task(self._worker(), "yuandai-brain")
            await self.push_frame(frame, direction)
        elif isinstance(frame, (EndFrame, CancelFrame)):
            await self._shutdown()
            await self.push_frame(frame, direction)
        elif isinstance(frame, LLMContextFrame) and direction == FrameDirection.DOWNSTREAM:
            messages = frame.context.get_messages()
            new = messages[self._seen:]
            self._seen = len(messages)
            text = "".join(_message_text(m) for m in new if _message_role(m) == "user").strip()
            if not text or self._wake is None:
                return
            if hangup_said(text, self._hangup):
                # 他说了挂电话的口令：网页挂断（只是不用嘴说了）；不算插话，她在做的事不停，也不出声应
                self._notify({"type": "voice_hangup_word", "text": text})
                return
            if is_filler(text):
                # 只是“嗯”“啊”：刚被打断就接着说；她在做事就不打扰她；都不是才当成一句话
                if await self._maybe_go_on() or self._busy:
                    return
            rs = self._run
            if not (self._cut is not None and rs is not None and self._cut.get("run") is rs):
                self._settle_cut()            # 打断的是还在写的回答：等写完再记（那时对话记录里才有它）
            if self._busy and self._brain.interject is not None and not (rs and rs["segs"]):
                # 她在想、在做事：马上停下，听你说。已经开口回答的不停：让她把这段写完（不再说出来）
                # 刚说完没几秒、她一个字的回答都还没说：是你接着刚才那段话说下去（网页上接在同一个气泡里）
                more = bool(rs and not rs["said"] and self._timing is not None
                            and time.monotonic() - self._timing["text"] < MERGE_WINDOW)
                self._more = self._more or more
                self._brain.interject()
                self._notify({"type": "voice_interject", "text": text, "more": more})
            self._pending.append(text)
            self._wake.set()
        else:
            await self.push_frame(frame, direction)

    def hear(self, text: str) -> None:
        """不是从麦克风听到、但算你说的一句话（喊名字叫醒她时名字后面那句）：和听到的一样交给她。"""
        text = (text or "").strip()
        if text:
            self._pending.append(text)
            if self._wake is not None:
                self._wake.set()

    async def _shutdown(self):
        if self._worker_task is not None:
            self._brain.stop()
            await self.cancel_task(self._worker_task)
            self._worker_task = None

    # ----- 一轮对话：远黛在后台线程里想 / 做事，每一步按顺序交给这里

    def _emit_from_thread(self, ev: dict, rs: dict) -> None:
        loop = self._loop
        if loop is not None:
            loop.call_soon_threadsafe(rs["q"].put_nowait, ev)

    async def _consume(self, rs: dict) -> None:
        while True:
            ev = await rs["q"].get()
            if ev is None:
                return
            kind = ev.get("type")
            if kind == "answer_delta":
                await self._stream_text(rs, ev.get("text") or "")
                continue
            if kind == "answer_stream_end":
                await self._stream_end(rs, ev)
                continue
            self._notify(ev)
            if kind == "tool_call":
                if self._pending and self._brain.interject is not None and not rs.get("interjected"):
                    # 她说开场白时你说了话，现在她要去做事了：先停下听你说
                    rs["interjected"] = True
                    self._brain.interject()
                    self._notify({"type": "voice_interject", "text": "，".join(self._pending)})
                elif not rs["said"] and not rs["cut"]:
                    # 第一次用工具时先说一句“稍等”，免得用户以为没听见
                    rs["said"] = True
                    self._words_started()
                    await self.push_frame(TTSSpeakFrame(WAIT_LINE))

    async def _stream_text(self, rs: dict, text: str) -> None:
        seg = rs["seg"]
        if seg is None:
            seg = rs["seg"] = {"raw": "", "pushed": "", "cut": False, "final": False}
            rs["segs"].append(seg)
            if not rs["cut"]:
                self._speaking = {"text": "", "before": "", "seg": seg}
                await self.push_frame(LLMFullResponseStartFrame())
        seg["raw"] += text
        await self._push_sentences(rs, seg, final=False)

    async def _push_sentences(self, rs: dict, seg: dict, final: bool) -> None:
        """写完的句子整理成朗读用的文字，交给语音合成。"""
        if rs["cut"] or seg["cut"]:
            return
        raw = seg["raw"]
        upto = len(raw)
        if not final:
            ends = [m.end() for m in _SENTENCE_END.finditer(raw)]
            if not ends and not seg["pushed"] and not rs.get("spoke"):
                # 这一轮还一个字都没说：写到逗号（够长）就先说这半句，不等整句写完。本机模型每秒写二十来个字，能早开口半秒到一秒
                ends = [m.end() for m in _CLAUSE_END.finditer(raw) if len(raw[:m.start()].strip()) >= FIRST_CLAUSE_MIN][:1]
            if not ends:
                return
            upto = ends[-1]
            if raw[:upto].count("```") % 2:
                return                                   # 代码块还没写完
        spoken = speakable(raw[:upto])
        if len(spoken) <= len(seg["pushed"]):
            return
        piece = spoken[len(seg["pushed"]):]
        if seg.get("echo", True) and rs.get("said_text"):
            # 做完事写的回答，开头把做事前说过的那段又写了一遍：说过的不再说（12-01：一句话念了两遍）
            rest = unsaid_rest(rs["said_text"], spoken)
            if rest is None:
                seg["pushed"] = spoken
                return
            seg["echo"] = False
            piece = rest                                  # 前面重复的都没说：从不一样的地方说起
        seg["pushed"] = spoken
        if self._speaking is not None and self._speaking.get("seg") is seg:
            self._speaking["text"] = spoken
        if piece.strip():
            self._words_started()
            rs["spoke"] = True
            await self.push_frame(LLMTextFrame(piece))

    async def _stream_end(self, rs: dict, ev: dict) -> None:
        seg, rs["seg"] = rs["seg"], None
        if seg is None:
            return
        seg["final"] = bool(ev.get("final"))
        await self._push_sentences(rs, seg, final=True)
        if not seg["final"]:
            rs["said_text"] = rs.get("said_text", "") + seg["pushed"]     # 开场白：后面的回答再写一遍时不重复说
        if not (rs["cut"] or seg["cut"]):
            await self.push_frame(LLMFullResponseEndFrame())
            rs["said"] = True              # 开场白已经说了，做事时不用再说“稍等”

    def _words_started(self) -> None:
        t = self._timing
        if t is not None and t.get("words") is None:
            t["words"] = time.monotonic()
            if t.get("filler"):
                # 已经“嗯”过一声、她一直在出声：播放端不会再报一次“开口了”，这里直接报（朗读那一步不知道，不写）
                self._timing = None
                self._notify(self._timing_event(t, None))

    def _timing_event(self, t: dict, now: float | None) -> dict:
        ev = {"type": "voice_timing", "think": round(t["words"] - t["text"], 2)}
        if now is not None:
            ev["voice"] = round(now - t["words"], 2)
        if t.get("filler"):
            ev["filler"] = round(t["filler"] - t["text"], 2)
        if t.get("said"):
            ev["hear"] = round(max(0.0, t["text"] - t["said"]), 2)
            ev["stt"] = round(t.get("stt_ms", 0) / 1000, 2)
        return ev

    def bot_started(self) -> None:
        """她开口了（播放端）：把这一轮的耗时告诉网页，方便看慢在哪一步。"""
        t = self._timing
        if not t or t.get("words") is None:
            return                                  # 还没开始说回答（这次出声的是“嗯”那一声）：等回答
        self._timing = None
        self._notify(self._timing_event(t, time.monotonic()))

    async def _filler_later(self, rs: dict) -> None:
        """他说完 FILLER_AFTER 秒她还没开口（本机模型还在读、在想）：先应一声，像真人边想边“嗯”。一轮最多一次。"""
        try:
            await asyncio.sleep(FILLER_AFTER)
        except asyncio.CancelledError:
            return
        t = self._timing
        if (self._run is not rs or rs["cut"] or rs["said"] or rs.get("spoke") or rs["segs"] or self._pending
                or t is None or t.get("words") is not None):
            return
        self._filler_n = (self._filler_n + 1) % len(FILLERS_SAY)
        t["filler"] = time.monotonic()
        rs["filler"] = True
        await self.push_frame(TTSSpeakFrame(FILLERS_SAY[self._filler_n]))

    async def _worker(self):
        assert self._wake is not None
        loop = asyncio.get_running_loop()
        while True:
            await self._wake.wait()
            self._wake.clear()
            text = "，".join(self._pending)
            self._pending.clear()
            more, self._more = self._more, False
            if not text:
                continue
            self._notify({"type": "user", "text": text, **({"more": True} if more else {})})
            self._notify({"type": "voice_state", "state": "thinking"})
            stt = self.stt
            self._timing = {"text": time.monotonic(), "words": None,
                            "said": stt.said_at if stt is not None and stt.said_at else None,
                            "stt_ms": stt.last_ms if stt is not None else 0}
            rs = {"q": asyncio.Queue(), "segs": [], "seg": None, "said": False, "cut": False}
            self._run = rs
            consumer = self.create_task(self._consume(rs), "yuandai-speak")
            filler = self.create_task(self._filler_later(rs), "yuandai-filler")
            try:
                self._busy = True
                try:
                    answer = await asyncio.to_thread(self._brain.run, text, lambda ev: self._emit_from_thread(ev, rs))
                except BrainBusy as e:
                    answer = str(e)
                    self._notify({"type": "done", "ok": False, "answer": "", "error": answer})
                except Exception as e:  # noqa: BLE001
                    answer = "抱歉，我这边出错了。"
                    self._notify({"type": "done", "ok": False, "answer": "", "error": f"{type(e).__name__}: {e}"})
                finally:
                    self._busy = False
                    rs["q"].put_nowait(None)          # 线程里的事件都已经排进队列了：说完它们再往下
                await consumer
            finally:
                for task in (filler, consumer):
                    if not task.done():
                        await self.cancel_task(task)
            if rs["seg"] is not None:             # 写到一半出错 / 被停下：说过的就说过了
                await self._stream_end(rs, {"final": False})
            self._run = None
            spoken = speakable(answer)
            final = rs["segs"][-1] if rs["segs"] and rs["segs"][-1]["final"] else None
            if final is not None:
                spoken = speakable(final["raw"])  # 这段回答已经边写边说了
            if rs["cut"]:
                # 边写边说时被你打断：没说出来的部分记成“没说出来”；只是咳嗽 / “嗯”就接着说
                cut = self._cut
                if final is not None and cut is not None and cut.get("run") is rs:
                    cut["text"], cut["run"] = spoken, None
                elif spoken:
                    self._cut = {"text": spoken, "heard": "", "at": loop.time(), "run": None}
                if self._pending:
                    self._settle_cut()
                elif rs.get("go_on"):
                    await self._maybe_go_on()
                continue
            if final is not None:
                continue
            if spoken and rs.get("said_text"):
                spoken = unsaid_rest(rs["said_text"], spoken) or ""      # 开场白里说过的不再说一遍
            if spoken and self._pending:
                # 她刚做完你就又说话了（没来得及停下）：这段先不说，记成“还没说出来”，接着听你的。
                # 但要是她说话时已经被打断过（_cut 里记着用户实际听到哪句），别用 heard="" 盖掉：
                # 播放是按时长走的，_say 返回时插话早就发生了，这里再盖一次就把真实听到的抹了（2026-12-03 实测）。
                if self._cut is None:
                    self._cut = {"text": spoken, "heard": "", "at": loop.time(), "run": None}
                self._settle_cut()
                continue
            if spoken:
                await self._say(spoken, spoken)


class StatusReporter(FrameProcessor):
    """把“正在听 / 正在说”告诉网页（放在播放之后，能看到所有说话状态的帧）。"""

    def __init__(self, notify: Callable[[dict], None], on_bot_started: Callable[[], None] | None = None,
                 busy: Callable[[], bool] | None = None, **kwargs):
        super().__init__(**kwargs)
        self._notify = notify
        self._on_bot_started = on_bot_started
        self._busy = busy                    # 她还在想 / 做事吗（YuanDaiBrain._busy）

    def _after_talk(self) -> str:
        # 12-04 他说：线上那个光点只在开始想的时候走一下就不动了。原因：她先说一句“嗯我想想”/开场白，说完这里就报“正在听”，
        # 可她其实还在后台做事——之后几分钟线一直是平的。还在做事时说完话回到“在想”，光点一直来回走，做完开口才换成波浪
        try:
            return "thinking" if self._busy is not None and self._busy() else "listening"
        except Exception:  # noqa: BLE001
            return "listening"

    async def process_frame(self, frame: Frame, direction: FrameDirection):
        await super().process_frame(frame, direction)
        if direction == FrameDirection.DOWNSTREAM:
            if isinstance(frame, UserStartedSpeakingFrame):
                self._notify({"type": "voice_state", "state": "hearing"})
            elif isinstance(frame, UserStoppedSpeakingFrame):
                # 是不是要“想”由 YuanDaiBrain 决定（这一轮可能没说出字，或者只是“嗯”）；她本来就在做事，就还是在想
                self._notify({"type": "voice_state", "state": self._after_talk()})
            elif isinstance(frame, BotStartedSpeakingFrame):
                self._notify({"type": "voice_state", "state": "speaking"})
                if self._on_bot_started is not None:
                    self._on_bot_started()
            elif isinstance(frame, BotStoppedSpeakingFrame):
                self._notify({"type": "voice_state", "state": self._after_talk()})
        await self.push_frame(frame, direction)


class HerWordsTap(FrameProcessor):
    """记下交给朗读的每句话（放在朗读前面）：麦克风再听到这些字就是她自己的回声。
    不用播放端报的“播完了哪句”——那要整句播完才报，回声在播的时候就来了。"""

    def __init__(self, her: HerWords, **kwargs):
        super().__init__(**kwargs)
        self._her = her

    async def process_frame(self, frame: Frame, direction: FrameDirection):
        await super().process_frame(frame, direction)
        if direction == FrameDirection.DOWNSTREAM and isinstance(frame, (LLMTextFrame, TTSSpeakFrame)) and frame.text:
            self._her.add(frame.text)
        await self.push_frame(frame, direction)


class AudioTap(FrameProcessor):
    """把刚播放出去的声音交给 UE5 的脸（face.py）对口型。放在播放之后：Pipecat 的播放端把一段声音
    真正发出去以后才往下传，所以收到时就是“刚说出这一段”，被打断后没播的也不会来。"""

    def __init__(self, on_audio: Callable[[bytes, int], None], **kwargs):
        super().__init__(**kwargs)
        self._on_audio = on_audio

    async def process_frame(self, frame: Frame, direction: FrameDirection):
        await super().process_frame(frame, direction)
        if direction == FrameDirection.DOWNSTREAM and isinstance(frame, OutputAudioRawFrame) and frame.audio:
            try:
                self._on_audio(frame.audio, frame.sample_rate)
            except Exception:  # noqa: BLE001 — 脸出错不影响通话
                pass
        await self.push_frame(frame, direction)


class TurnRecorder:
    """电话里她这一轮真正说出去的声音（2026-12-03）。他用“云宝”叫她，叫醒的是电话：她在电话里念了回答，聊天里却只留下
    一段文字——他说“之前会发语音条，现在都是文字”（以前他打字，回的是语音条）。现在每一轮说完，把播出去的声音存成语音条，
    聊天里这句回答和打字时一样显示成一条能再点开听的语音（下面“转文字”）。

    纯逻辑（不碰 Pipecat，测试直接喂）：event(网页事件) / audio(刚播出去的一段) / speaking(在不在说)；
    take(now) 这一轮说完了（回答交了、声音播完、安静了 QUIET 秒）就返回 (pcm, 采样率, done 事件)。"""

    QUIET = 1.5          # 播完后安静这么久才算这一轮说完（句子之间朗读慢一点也会停一下）
    MAX_WAIT = 180.0     # 回答交了以后最多等多久（一直有声音：多半是下一轮了，先存）
    MIN_SECS = 0.6       # 太短（只“嗯”了一声）不存

    def __init__(self) -> None:
        self.pcm = bytearray()
        self.rate = OUT_RATE
        self.active = False          # 这一轮开始了（他说了话）：问候“我在，你说”不算
        self.done: dict | None = None
        self.done_at = 0.0
        self.last_audio = 0.0
        self.talking = False

    def event(self, ev: dict, now: float) -> tuple[bytes, int, dict] | None:
        """返回因为新的一轮开始而提前结束的上一轮（有的话）。"""
        kind = ev.get("type")
        if kind == "user":
            if ev.get("more") and self.done is None:
                return None              # 他接着刚才那段话说：还是这一轮
            prev = self._finish() if self.done is not None else None
            self.pcm, self.active, self.done = bytearray(), True, None
            return prev
        if kind == "done" and self.active and not ev.get("interjected"):
            if ev.get("ok") and (ev.get("answer") or "").strip():
                self.done, self.done_at = ev, now
            else:
                self.pcm, self.active = bytearray(), False      # 没做成：不存（显示的是出错卡片）
        return None

    def audio(self, pcm: bytes, rate: int, now: float) -> None:
        if not self.active or not pcm:
            return
        if rate and rate != self.rate:
            if self.pcm:
                return                   # 一轮里采样率变了（不会发生）：后面的不要，免得存出怪声
            self.rate = rate
        self.pcm += pcm
        self.last_audio = now

    def speaking(self, on: bool) -> None:
        self.talking = on

    def take(self, now: float) -> tuple[bytes, int, dict] | None:
        if self.done is None:
            return None
        quiet = not self.talking and now - max(self.last_audio, self.done_at) >= self.QUIET
        if quiet or now - self.done_at >= self.MAX_WAIT:
            return self._finish()
        return None

    def end(self) -> tuple[bytes, int, dict] | None:
        """挂断了：回答交了的那一轮，说了多少存多少。"""
        return self._finish() if self.done is not None else None

    def _finish(self) -> tuple[bytes, int, dict] | None:
        pcm, rate, done = bytes(self.pcm), self.rate, self.done
        self.pcm, self.active, self.done = bytearray(), False, None
        if done is None or len(pcm) < int(rate * self.MIN_SECS) * 2:
            return None
        return pcm, rate, done


class CallRecorder(FrameProcessor):
    """放在播放之后（和 AudioTap 一样：收到的就是真正播出去的，被打断没播的不算）：每一轮说完存成语音条。
    on_note(pcm, 采样率, done 事件) → {"file", "seconds"}（存好、记进聊天记录；在线程里跑）；存好后告诉网页 voice_note。"""

    def __init__(self, on_note: Callable[[bytes, int, dict], dict | None], notify: Callable[[dict], None], **kwargs):
        super().__init__(**kwargs)
        self.rec = TurnRecorder()
        self._on_note = on_note
        self._notify = notify
        self._task: asyncio.Task | None = None

    def event(self, ev: dict) -> None:
        """网页事件（run_call 的 notify 每个都交过来）：在 Pipecat 的事件循环里调用。"""
        if ev.get("type") == "voice_note":
            return
        self._save(self.rec.event(ev, time.monotonic()))

    async def process_frame(self, frame: Frame, direction: FrameDirection):
        await super().process_frame(frame, direction)
        if isinstance(frame, StartFrame) and self._task is None:
            self._task = self.create_task(self._watch(), "call-recorder")
        elif isinstance(frame, (EndFrame, CancelFrame)):
            self._save(self.rec.end())
            if self._task is not None:
                await self.cancel_task(self._task)
                self._task = None
        elif direction == FrameDirection.DOWNSTREAM:
            if isinstance(frame, OutputAudioRawFrame) and frame.audio:
                self.rec.audio(frame.audio, frame.sample_rate, time.monotonic())
            elif isinstance(frame, BotStartedSpeakingFrame):
                self.rec.speaking(True)
            elif isinstance(frame, BotStoppedSpeakingFrame):
                self.rec.speaking(False)
        await self.push_frame(frame, direction)

    async def _watch(self) -> None:
        while True:
            await asyncio.sleep(0.5)
            self._save(self.rec.take(time.monotonic()))

    def _save(self, got: tuple[bytes, int, dict] | None) -> None:
        if got is None:
            return
        pcm, rate, done = got
        try:
            loop = asyncio.get_running_loop()
        except RuntimeError:
            loop = None

        def run() -> None:
            try:
                note = self._on_note(pcm, rate, done)
            except Exception:  # noqa: BLE001 — 存不了：聊天里照样是文字
                note = None
            if not note:
                return
            ev = {"type": "voice_note", "task_id": done.get("task_id", ""), "voice": note}
            # 告诉网页要回到通话的事件循环里（WebRTC 的数据通道不能从别的线程发）；电话已经挂了就不用告诉了：
            # 聊天记录里已经是语音条，网页挂断后会重新读聊天
            if loop is not None and not loop.is_closed():
                try:
                    loop.call_soon_threadsafe(self._notify, ev)
                except RuntimeError:
                    pass

        threading.Thread(target=run, daemon=True, name="call-voice-note").start()


def pcm_to_wav(pcm: bytes, rate: int) -> bytes:
    import wave
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(pcm)
    return buf.getvalue()


# ---------------------------------------------------------------- 一次通话


class HearWordsStart(BaseUserTurnStartStrategy):
    """什么时候算你开口了（开口会打断她正在说的话）。用边说边认的本机识别时代替 Pipecat 默认的“听到人声就算”：

    - 她没在说话：和以前一样，听到人声马上算（不耽误）。
    - 她在说话：要认出真的字才算——咳嗽、键盘声、“嗯”、“对”“好”这类附和、她自己从扬声器漏回来的声音都不打断她，
      她接着说；你说“等一下”“不是这个”才停下来听你。
    - 她刚说完 ECHO_TAIL_SECS 秒内：回声还没散，也等认出字（不是她自己的话）才算。
    不算数的那段字从这一轮里扔掉，不会和你后面说的话拼在一起。"""

    def __init__(self, her_words: HerWords | None = None, **kwargs):
        super().__init__(**kwargs)
        self._her = her_words
        self._talking = False
        self._stopped_at = 0.0
        self._in_turn = False

    async def handle_user_turn_started(self):
        self._in_turn = True

    async def handle_user_turn_stopped(self):
        self._in_turn = False

    def _her_mouth_busy(self) -> bool:
        return self._talking or time.monotonic() - self._stopped_at < ECHO_TAIL_SECS

    async def process_frame(self, frame: Frame):
        if isinstance(frame, BotStartedSpeakingFrame):
            self._talking = True
        elif isinstance(frame, BotStoppedSpeakingFrame):
            self._talking, self._stopped_at = False, time.monotonic()
        elif isinstance(frame, VADUserStartedSpeakingFrame):
            if not self._her_mouth_busy():
                await self.report_user_turn_started()
        elif isinstance(frame, (InterimTranscriptionFrame, TranscriptionFrame)):
            if self._in_turn:
                return
            if not self._her_mouth_busy() or worth_hearing(frame.text, self._her.recent() if self._her else "",
                                                            talking=self._talking):
                await self.report_user_turn_started()
            elif isinstance(frame, TranscriptionFrame):
                await self.trigger_reset_aggregation()


class PatientTurnStop(TurnAnalyzerUserTurnStopStrategy):
    """说完判断（Smart Turn）说“说完了”，但认出来的字听着没说完（trails_off：最后是逗号、“然后”“因为”…）：
    先不结束，等到说话检测报“停了”之后 hold 秒；这期间他又开口就接着听（同一段话）。Smart Turn 是按语调判断的，中文常把
    “我想问你一件事，就是……”中间那一下停顿当成说完了。"""

    def __init__(self, *, hold: float = TRAIL_HOLD_SECS, **kwargs):
        super().__init__(**kwargs)
        self._hold = hold
        self._heard = ""                          # 边说边认的最新一句（最后的字还没认完时也有）
        self._hold_task: asyncio.Task | None = None
        self._held = False                        # 已经多等过了：到点就结束
        self._stopped_at = 0.0                    # 说话检测报“停了”的时刻
        self._stop_secs_warned = True

    async def process_frame(self, frame: Frame):
        if isinstance(frame, InterimTranscriptionFrame):
            self._heard = frame.text or ""
        elif isinstance(frame, VADUserStoppedSpeakingFrame):
            self._stopped_at = time.monotonic()
        await super().process_frame(frame)
        # 停多久算说完是故意调长的（他要的），Pipecat“stop_secs 和推荐的 0.2 秒不一样”的提醒不用每次打
        self._stop_secs_warned = True

    async def _discard_pending_end_of_turn(self):
        await super()._discard_pending_end_of_turn()
        self._held = False
        if self._hold_task is not None:
            await self.task_manager.cancel_task(self._hold_task)
            self._hold_task = None

    async def _reset(self):
        await super()._reset()
        self._heard = ""

    async def report_user_turn_stopped(self, **kwargs):
        left = self._hold - (time.monotonic() - self._stopped_at) if self._stopped_at else self._hold
        if not self._held and left > 0.05 and trails_off(self._text or self._heard):
            self._held = True
            if self._hold_task is None:
                self._hold_task = self.task_manager.create_task(self._hold_then_stop(left), f"{self}::hold")
            return
        if self._hold_task is not None:
            return                                # 正在多等：到点由 _hold_then_stop 结束
        await super().report_user_turn_stopped(**kwargs)

    async def _hold_then_stop(self, secs: float):
        try:
            await asyncio.sleep(secs)
        except asyncio.CancelledError:
            return
        self._hold_task = None                    # 先清掉：结束这一轮时会 _reset，不能取消自己
        await super().report_user_turn_stopped()

    async def cleanup(self):
        if self._hold_task is not None:
            await self.task_manager.cancel_task(self._hold_task)
            self._hold_task = None
        await super().cleanup()


def turn_strategies(words: bool = False, her_words: HerWords | None = None, turn: dict | None = None):
    """开口：默认（说话检测 / 识别出字）；words=True（边说边认的本机识别）时她说话期间要认出字才算（HearWordsStart）。
    说完：说话检测安静 turn["pause"] 秒才去判断（见 vad_params）；Smart Turn 觉得没说完时再等 turn["more"] 秒安静；
    觉得说完了但字听着没说完（PatientTurnStop）也再等一会儿。"""
    from pipecat.audio.turn.smart_turn.base_smart_turn import SmartTurnParams
    from pipecat.audio.turn.smart_turn.local_smart_turn_v3 import LocalSmartTurnAnalyzerV3
    from pipecat.turns.user_turn_strategies import UserTurnStrategies

    more = float((turn or {}).get("more") or TURN_SILENCE_SECS)
    return UserTurnStrategies(
        start=[HearWordsStart(her_words)] if words else None,
        stop=[PatientTurnStop(turn_analyzer=LocalSmartTurnAnalyzerV3(params=SmartTurnParams(stop_secs=more)))])


def vad_params(turn: dict | None = None) -> VADParams:
    """说话检测：开口要快（VAD_START_SECS），停下要等 turn["pause"] 秒安静才算停（Pipecat 默认 0.2 秒，太急）。"""
    pause = float((turn or {}).get("pause") or TURN_PAUSE_SECS)
    return VADParams(start_secs=VAD_START_SECS, stop_secs=pause, min_volume=VAD_MIN_VOLUME)


def build_pipeline(transport, resolved: dict, brain: Brain, notify: Callable[[dict], None],
                   http_transport: httpx.AsyncBaseTransport | None = None,
                   audio_observer: Callable[[bytes, int], None] | None = None,
                   recorder: CallRecorder | None = None):
    stt_cfg = resolved["stt"]
    stt = make_stt(stt_cfg, notify, transport=http_transport)
    words = bool(getattr(stt, "streaming", False))     # 边说边认：她说话时认出字才打断她
    try:
        from .checkup import mark
        mark(None, "voice_listen", "used", engine=str(stt_cfg.get("id") or ""))   # 运行账本第二批：这通电话用的识别引擎
    except Exception:  # noqa: BLE001 — 账本不影响通话
        pass
    her = HerWords()
    context = LLMContext()
    # empty_user_turn=None：没说出字的一轮（咳嗽、杂音）不让 Pipecat 自己补一句，由 YuanDaiBrain 决定接着说
    aggregators = LLMContextAggregatorPair(
        context, user_params=LLMUserAggregatorParams(
            vad_analyzer=SileroVADAnalyzer(params=vad_params(resolved.get("turn"))),
            user_turn_strategies=turn_strategies(words, her, resolved.get("turn")),
            empty_user_turn=None))
    tts = make_tts(resolved["tts"], notify, transport=http_transport, call=True)
    try:
        from .checkup import mark
        mark(None, "voice_read", "used", engine=str(resolved["tts"].get("id") or ""))   # 运行账本第二批：这通电话用的朗读引擎
    except Exception:  # noqa: BLE001 — 账本不影响通话
        pass
    yd = YuanDaiBrain(brain, notify, hangup=resolved.get("hangup"))
    stt.on_no_words = yd.user_turn_without_words
    yd.stt = stt
    user, assistant = aggregators.user(), aggregators.assistant()

    @assistant.event_handler("on_assistant_turn_stopped")
    async def _assistant_stopped(_agg, message):
        await yd.assistant_stopped(message.content or "", bool(message.interrupted))

    @user.event_handler("on_user_turn_stopped")
    async def _user_stopped(_agg, _strategy, message):
        if not (getattr(message, "content", None) or "").strip():
            await yd.user_turn_without_words()

    return Pipeline([
        transport.input(),
        stt,
        user,
        yd,
        *([HerWordsTap(her)] if words else []),
        tts,
        transport.output(),
        *([AudioTap(audio_observer)] if audio_observer is not None else []),
        *([recorder] if recorder is not None else []),
        StatusReporter(notify, on_bot_started=yd.bot_started, busy=lambda: yd._busy),
        assistant,
    ])


try:                                   # 找本机地址更稳、绑不上的有记录（见 voice.patch_ice）
    from . import voice as _vc
    _vc.patch_ice()
except Exception:  # noqa: BLE001 — aioice 版本变了：照原样用
    pass


def ice_pairs(pc) -> list[str]:
    """aiortc 这边试连了哪些地址对、各是什么结果（“声音通道没连上”时记下来，判断是不是被防火墙挡了）。
    用的是 aiortc / aioice 里面的字段：版本变了拿不到就返回空，不影响通话。"""
    out: list[str] = []
    try:
        for t in pc.getTransceivers():
            ice = t.receiver.transport.transport
            conn = getattr(ice, "_connection", None)
            for pair in getattr(conn, "_check_list", None) or []:
                lc, rc = pair.local_candidate, pair.remote_candidate
                state = getattr(pair.state, "name", str(pair.state))
                out.append(f"{lc.host}:{lc.port} → {rc.host}:{rc.port} {state}")
            if out:
                break
    except Exception:  # noqa: BLE001
        pass
    return out[:20]


CONNECT_WAIT = 20.0      # 这么久还没连上也记一次：没有可试的地址时 aiortc 不会报“失败”，只会一直等


def watch_connection(connection, report: Callable[[str, str], None], wait: float = CONNECT_WAIT) -> None:
    """连接失败、或 wait 秒还没连上时（浏览器和远黛之间的声音通道没连上）把两边的地址、找地址的经过和试连结果
    交给 report(消息, 详细)。"""
    from . import voice as vc

    pc = connection.pc
    told = {"done": False}

    def tell(msg: str) -> None:
        if told["done"]:
            return
        told["done"] = True
        local = getattr(pc.localDescription, "sdp", "") or ""
        remote = getattr(pc.remoteDescription, "sdp", "") or ""
        report(msg, vc.ice_summary(local, remote, ice_pairs(pc)) + "\n" + vc.runtime_versions())

    @pc.on("connectionstatechange")
    async def _state():
        if pc.connectionState == "failed":
            tell("声音通道没连上（远黛这边看到的）")

    def _late() -> None:
        if pc.connectionState not in ("connected", "closed", "failed"):
            tell(f"声音通道 {int(wait)} 秒还没连上（远黛这边看到的，状态 {pc.connectionState}）")

    try:
        asyncio.get_running_loop().call_later(wait, _late)
    except RuntimeError:
        pass


async def run_call(connection, resolved: dict, brain: Brain,
                   http_transport: httpx.AsyncBaseTransport | None = None,
                   observer: Callable[[dict], None] | None = None,
                   audio_observer: Callable[[bytes, int], None] | None = None, first: str = "",
                   on_note: Callable[[bytes, int, dict], dict | None] | None = None) -> None:
    """一次语音通话：从浏览器连上到挂断。observer：每个事件也告诉它（屏幕小世界据此让她走近、动嘴）；
    audio_observer：播放出去的每一段声音（UE5 的脸据此对口型）；
    first：喊名字叫醒她时名字后面接着说的话（wake.py）——当成你说的第一句，她直接回答；
    on_note：每一轮说完，把播出去的声音存成语音条（CallRecorder），不给就不存。"""
    from pipecat.transports.base_transport import TransportParams
    from pipecat.transports.smallwebrtc.transport import SmallWebRTCTransport

    recorder: CallRecorder | None = None

    def notify(ev: dict) -> None:
        if recorder is not None:
            try:
                recorder.event(ev)
            except Exception:  # noqa: BLE001  存语音条出错不影响通话
                pass
        if observer is not None:
            try:
                observer(ev)
            except Exception:  # noqa: BLE001  世界出错不影响通话
                pass
        try:
            connection.send_app_message({"type": "yuandai", "event": ev})
        except Exception:  # noqa: BLE001  浏览器已经断开
            pass

    transport = SmallWebRTCTransport(
        webrtc_connection=connection,
        params=TransportParams(audio_in_enabled=True, audio_out_enabled=True,
                               audio_in_sample_rate=IN_RATE, audio_out_sample_rate=OUT_RATE))
    if on_note is not None:
        recorder = CallRecorder(on_note, notify)
    pipeline = build_pipeline(transport, resolved, brain, notify, http_transport=http_transport,
                              audio_observer=audio_observer, recorder=recorder)
    yd = next(p for p in pipeline.processors if isinstance(p, YuanDaiBrain)) if first else None
    worker = PipelineWorker(
        pipeline,
        params=PipelineParams(audio_in_sample_rate=IN_RATE, audio_out_sample_rate=OUT_RATE),
        idle_timeout_secs=None,   # 远黛做长任务时可能很久不说话，不能因为“没动静”就挂断
        enable_rtvi=False,
    )

    @transport.event_handler("on_client_connected")
    async def _connected(_transport, _client):
        notify({"type": "voice_state", "state": "listening"})
        if yd is not None:
            yd.hear(first)                    # 叫她时已经说了要干什么：不先说“我在，你说”，直接回答
        else:
            await worker.queue_frames([TTSSpeakFrame(GREETING)])

    @transport.event_handler("on_client_disconnected")
    async def _disconnected(_transport, _client):
        await worker.cancel()

    runner = WorkerRunner(handle_sigint=False)
    await runner.add_workers(worker)
    try:
        await runner.run()
    finally:
        brain.stop()
        if observer is not None:
            try:
                observer({"type": "call_ended"})
            except Exception:  # noqa: BLE001
                pass

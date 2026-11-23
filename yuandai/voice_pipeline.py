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
from collections.abc import AsyncGenerator, Awaitable, Callable
from dataclasses import dataclass

import httpx
from loguru import logger

# Pipecat 默认把调试日志全打到黑色窗口里；只留警告和错误
# 另外几条是正常情况下也会出现的提示（只传声音没有视频、挂断时音轨结束），不打出来免得用户以为出错了
_HARMLESS = ("video transceiver is available", "Media stream error while reading the audio",
             "ttfs_p99_latency not set")
logger.remove()
logger.add(sys.stderr, level="WARNING", filter=lambda r: not any(h in r["message"] for h in _HARMLESS))

from pipecat.audio.vad.silero import SileroVADAnalyzer  # noqa: E402
from pipecat.frames.frames import (  # noqa: E402
    BotStartedSpeakingFrame,
    BotStoppedSpeakingFrame,
    CancelFrame,
    EndFrame,
    ErrorFrame,
    Frame,
    LLMContextFrame,
    LLMFullResponseEndFrame,
    LLMFullResponseStartFrame,
    LLMTextFrame,
    StartFrame,
    TranscriptionFrame,
    TTSAudioRawFrame,
    TTSSpeakFrame,
    UserStartedSpeakingFrame,
    UserStoppedSpeakingFrame,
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
from pipecat.services.tts_service import TTSService  # noqa: E402
from pipecat.utils.time import time_now_iso8601  # noqa: E402
from pipecat.workers.runner import WorkerRunner  # noqa: E402

OUT_RATE = 24000      # 播放用的采样率（Edge 朗读和 OpenAI 兼容的 pcm 都是 24 kHz）
IN_RATE = 16000       # 收音采样率（说话检测、说完判断、识别都用 16 kHz）
GREETING = "我在，你说。"
WAIT_LINE = "好，稍等，我看一下。"
RESUME_LINE = "嗯，我接着说。"
CUT_RESUME_WINDOW = 20.0   # 被打断后多久之内，杂音/“嗯”会让她接着说；再晚就算话题已经过去了
# 只是语气词（不算插话）：被打断后说这些，她接着说；她在做事时说这些，不打扰她
FILLERS = {"嗯", "嗯嗯", "啊", "呃", "额", "哦", "噢", "喔", "唔", "哈", "嘿", "诶", "欸", "嗯哼", "呣", "mm", "uh", "um"}
_PUNCT = re.compile(r"[\s，。！？、,.!?~…—\-]+")


def is_filler(text: str) -> bool:
    t = _PUNCT.sub("", text or "").lower()
    return not t or t in FILLERS or (len(set(t)) == 1 and t[0] in "嗯啊哦噢呃额唔")


def heard_prefix(spoken: str, content: str) -> str:
    """spoken 是她要说的整段话，content 是实际播放完的几句（Pipecat 用空格把句子连起来，可能带着“稍等”之类的话）。
    返回 spoken 里已经说出来的开头部分。对不上时按 content 本身算。"""
    c = _PUNCT.sub("", content or "")
    for filler in (GREETING, WAIT_LINE, RESUME_LINE):
        c = c.replace(_PUNCT.sub("", filler), "")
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

_EMOJI = re.compile("[\U0001F000-\U0001FAFF\u2600-\u27BF\uFE0F\u200d]")


def speakable(text: str) -> str:
    """把回答整理成适合朗读的文字：去掉 Markdown 符号、代码块、网址和表情。"""
    t = text or ""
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


def clean_transcript(text: str) -> str:
    return _TAGS.sub("", text or "").strip()


# ---------------------------------------------------------------- 语音识别


class OpenAICompatSTT(SegmentedSTTService):
    """把每段话（WAV）发给 OpenAI 兼容的 /audio/transcriptions 接口。"""

    def __init__(self, *, base_url: str, model: str, api_key: str = "", extra: dict | None = None,
                 report: Callable[[dict], None] | None = None, transport: httpx.AsyncBaseTransport | None = None,
                 **kwargs):
        # ttfs_p99_latency：从说完到拿到识别结果大约要多久（云端一般 1 秒内），说完判断会参考它
        kwargs.setdefault("ttfs_p99_latency", 1.5)
        super().__init__(settings=STTSettings(model=model, language=None), **kwargs)
        self._url = base_url.rstrip("/") + "/audio/transcriptions"
        self._model = model
        self._key = api_key
        self._extra = extra or {}
        self._report = report or (lambda _ev: None)
        self._client = httpx.AsyncClient(timeout=httpx.Timeout(30, connect=10), transport=transport,
                                         trust_env=True)
        # 这一段没识别出字（咳嗽、杂音）：马上告诉 YuanDaiBrain（不然要等 Pipecat 的 5 秒超时才知道这一轮没说话）
        self.on_no_words: Callable[[], Awaitable[None]] | None = None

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
        try:
            text = await self.transcribe(audio)
        except Exception as e:  # noqa: BLE001
            msg = friendly_http_error("语音识别", e)
            self._report({"type": "voice_error", "text": msg})
            yield ErrorFrame(error=msg)
            return
        if text:
            yield TranscriptionFrame(text, self._user_id, time_now_iso8601(), None)
        elif self.on_no_words is not None:
            await self.on_no_words()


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
                 **kwargs):
        super().__init__(push_start_frame=True, push_stop_frames=True, sample_rate=OUT_RATE,
                         settings=TTSSettings(model=model or None, voice=voice or None, language="zh"),
                         **kwargs)
        self._voice = voice
        self._report = report or (lambda _ev: None)

    def can_generate_metrics(self) -> bool:
        return True

    async def synthesize(self, text: str) -> AsyncGenerator[bytes, None]:  # pragma: no cover - 子类实现
        raise NotImplementedError
        yield b""

    async def run_tts(self, text: str, context_id: str) -> AsyncGenerator[Frame, None]:
        try:
            await self.start_tts_usage_metrics(text)
            step = max(self.sample_rate // 10, 1) * 2      # 每块 100 毫秒
            async for pcm in self.synthesize(text):
                await self.stop_ttfb_metrics()
                for i in range(0, len(pcm), step):
                    yield TTSAudioRawFrame(audio=pcm[i:i + step], sample_rate=self.sample_rate, num_channels=1,
                                           context_id=context_id)
        except Exception as e:  # noqa: BLE001
            msg = self.explain(e)
            self._report({"type": "voice_error", "text": msg})
            yield ErrorFrame(error=msg)
        finally:
            await self.stop_ttfb_metrics()

    def explain(self, e: Exception) -> str:
        return friendly_http_error("语音合成", e)


class EdgeTTS(_ChunkingTTS):
    """微软 Edge 的“大声朗读”（edge-tts）：免费、不需要 Key、中文声音自然。"""

    async def synthesize(self, text: str) -> AsyncGenerator[bytes, None]:
        import edge_tts

        mp3 = bytearray()
        async for chunk in edge_tts.Communicate(text, self._voice or "zh-CN-XiaoxiaoNeural").stream():
            if chunk.get("type") == "audio" and chunk.get("data"):
                mp3 += chunk["data"]
        if mp3:
            yield await asyncio.to_thread(decode_to_pcm, bytes(mp3), self.sample_rate, "mp3")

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
                                         trust_env=True)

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


def make_tts(tts: dict, report: Callable[[dict], None], transport: httpx.AsyncBaseTransport | None = None):
    if tts["id"] == "edge":
        return EdgeTTS(voice=tts["voice"], report=report)
    return OpenAICompatTTS(base_url=tts["base_url"], api_key=tts["api_key"], model=tts["model"],
                           voice=tts["voice"], extra=tts["extra"], report=report, transport=transport)


async def preview_tts(tts: dict, text: str, transport: httpx.AsyncBaseTransport | None = None) -> bytes:
    """“试听”：合成一句话，返回 WAV（不经过 WebRTC，用来单独检查语音合成能不能用）。"""
    import wave

    errors: list[str] = []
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

    def __init__(self, brain: Brain, notify: Callable[[dict], None], **kwargs):
        super().__init__(**kwargs)
        self._brain = brain
        self._notify = notify
        self._seen = 0
        self._pending: list[str] = []
        self._wake: asyncio.Event | None = None
        self._worker_task: asyncio.Task | None = None
        self._loop: asyncio.AbstractEventLoop | None = None
        self._busy = False                   # 远黛正在想 / 做事
        self._speaking: dict | None = None   # 正在说的回答 {"text", "before"}（before：之前已经说出来的部分）
        self._cut: dict | None = None        # 被打断的回答 {"text", "heard", "at"}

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
        self._cut = {"text": sp["text"], "heard": heard, "at": asyncio.get_running_loop().time()}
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
        if cut is None or self._busy:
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
        await self.push_frame(LLMFullResponseStartFrame())
        await self.push_frame(LLMTextFrame(words))
        await self.push_frame(LLMFullResponseEndFrame())

    async def process_frame(self, frame: Frame, direction: FrameDirection):
        await super().process_frame(frame, direction)
        if isinstance(frame, StartFrame):
            self._loop = asyncio.get_running_loop()
            self._wake = asyncio.Event()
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
            if is_filler(text):
                # 只是“嗯”“啊”：刚被打断就接着说；她在做事就不打扰她；都不是才当成一句话
                if await self._maybe_go_on() or self._busy:
                    return
            self._settle_cut()
            if self._busy and self._brain.interject is not None:
                self._brain.interject()                     # 她在做事：马上停下，听你说
                self._notify({"type": "voice_interject", "text": text})
            self._pending.append(text)
            self._wake.set()
        else:
            await self.push_frame(frame, direction)

    async def _shutdown(self):
        if self._worker_task is not None:
            self._brain.stop()
            await self.cancel_task(self._worker_task)
            self._worker_task = None

    def _emit_from_thread(self, ev: dict, state: dict) -> None:
        """远黛线程里的每一步：推给网页；第一次用工具时先说一句“稍等”，免得用户以为没听见。"""
        loop = self._loop
        if loop is None:
            return
        loop.call_soon_threadsafe(self._notify, ev)
        if ev.get("type") == "tool_call" and not state.get("said_wait"):
            state["said_wait"] = True
            asyncio.run_coroutine_threadsafe(self.push_frame(TTSSpeakFrame(WAIT_LINE)), loop)

    async def _worker(self):
        assert self._wake is not None
        while True:
            await self._wake.wait()
            self._wake.clear()
            text = "，".join(self._pending)
            self._pending.clear()
            if not text:
                continue
            self._notify({"type": "user", "text": text})
            self._notify({"type": "voice_state", "state": "thinking"})
            state: dict = {}
            self._busy = True
            try:
                answer = await asyncio.to_thread(self._brain.run, text, lambda ev: self._emit_from_thread(ev, state))
            except BrainBusy as e:
                answer = str(e)
                self._notify({"type": "done", "ok": False, "answer": "", "error": answer})
            except Exception as e:  # noqa: BLE001
                answer = "抱歉，我这边出错了。"
                self._notify({"type": "done", "ok": False, "answer": "", "error": f"{type(e).__name__}: {e}"})
            finally:
                self._busy = False
            spoken = speakable(answer)
            if spoken and self._pending:
                # 她刚做完你就又说话了（没来得及停下）：这段先不说，记成“还没说出来”，接着听你的
                self._cut = {"text": spoken, "heard": "", "at": asyncio.get_running_loop().time()}
                self._settle_cut()
                continue
            if spoken:
                await self._say(spoken, spoken)


class StatusReporter(FrameProcessor):
    """把“正在听 / 正在说”告诉网页（放在播放之后，能看到所有说话状态的帧）。"""

    def __init__(self, notify: Callable[[dict], None], **kwargs):
        super().__init__(**kwargs)
        self._notify = notify

    async def process_frame(self, frame: Frame, direction: FrameDirection):
        await super().process_frame(frame, direction)
        if direction == FrameDirection.DOWNSTREAM:
            if isinstance(frame, UserStartedSpeakingFrame):
                self._notify({"type": "voice_state", "state": "hearing"})
            elif isinstance(frame, UserStoppedSpeakingFrame):
                # 是不是要“想”由 YuanDaiBrain 决定（这一轮可能没说出字，或者只是“嗯”）
                self._notify({"type": "voice_state", "state": "listening"})
            elif isinstance(frame, BotStartedSpeakingFrame):
                self._notify({"type": "voice_state", "state": "speaking"})
            elif isinstance(frame, BotStoppedSpeakingFrame):
                self._notify({"type": "voice_state", "state": "listening"})
        await self.push_frame(frame, direction)


# ---------------------------------------------------------------- 一次通话


def build_pipeline(transport, resolved: dict, brain: Brain, notify: Callable[[dict], None],
                   http_transport: httpx.AsyncBaseTransport | None = None):
    stt_cfg = resolved["stt"]
    stt = OpenAICompatSTT(base_url=stt_cfg["base_url"], model=stt_cfg["model"], api_key=stt_cfg["api_key"],
                          extra=stt_cfg["extra"], report=notify, transport=http_transport)
    context = LLMContext()
    # empty_user_turn=None：没说出字的一轮（咳嗽、杂音）不让 Pipecat 自己补一句，由 YuanDaiBrain 决定接着说
    aggregators = LLMContextAggregatorPair(
        context, user_params=LLMUserAggregatorParams(vad_analyzer=SileroVADAnalyzer(), empty_user_turn=None))
    tts = make_tts(resolved["tts"], notify, transport=http_transport)
    yd = YuanDaiBrain(brain, notify)
    stt.on_no_words = yd.user_turn_without_words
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
        tts,
        transport.output(),
        StatusReporter(notify),
        assistant,
    ])


async def run_call(connection, resolved: dict, brain: Brain,
                   http_transport: httpx.AsyncBaseTransport | None = None,
                   observer: Callable[[dict], None] | None = None) -> None:
    """一次语音通话：从浏览器连上到挂断。observer：每个事件也告诉它（屏幕小世界据此让她走近、动嘴）。"""
    from pipecat.transports.base_transport import TransportParams
    from pipecat.transports.smallwebrtc.transport import SmallWebRTCTransport

    def notify(ev: dict) -> None:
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
    pipeline = build_pipeline(transport, resolved, brain, notify, http_transport=http_transport)
    worker = PipelineWorker(
        pipeline,
        params=PipelineParams(audio_in_sample_rate=IN_RATE, audio_out_sample_rate=OUT_RATE),
        idle_timeout_secs=None,   # 远黛做长任务时可能很久不说话，不能因为“没动静”就挂断
        enable_rtvi=False,
    )

    @transport.event_handler("on_client_connected")
    async def _connected(_transport, _client):
        notify({"type": "voice_state", "state": "listening"})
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

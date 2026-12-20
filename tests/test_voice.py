"""语音对话：设置、朗读前的文字整理、识别/合成接口、完整管道（真实的说话检测和说完判断）、启动器安装。"""
from __future__ import annotations

import asyncio
import importlib.util
import io
import json
import sys
import time
import types
import wave
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from tests._sparse import write_sparse_bytes  # noqa: E402

from yuandai import voice as vc  # noqa: E402
from yuandai.agent import Agent  # noqa: E402
from yuandai.config import read_env_file  # noqa: E402
from yuandai.models import MockLLM  # noqa: E402
from yuandai.server import AppState, create_app  # noqa: E402

HAS_VOICE = vc.installed()["installed"]
needs_voice = pytest.mark.skipif(not HAS_VOICE, reason="没装语音组件（requirements-voice.txt）")


def _fake_speech_api(request: httpx.Request) -> httpx.Response:
    if request.url.path.endswith("/audio/transcriptions"):
        if request.headers.get("authorization") != "Bearer sk-voice-1234":
            return httpx.Response(401, text="bad key")
        assert b"RIFF" in request.content and b"FunAudioLLM/SenseVoiceSmall" in request.content
        return httpx.Response(200, json={"text": "<|zh|><|NEUTRAL|>现在几点了"})
    if request.url.path.endswith("/audio/speech"):
        return httpx.Response(200, content=b"\x01\x00" * 2400 + b"\x02")   # 故意多一个字节
    return httpx.Response(404)


# ---------------------------------------------------------------- 设置


def test_voice_settings_defaults_and_shared_keys():
    s = vc.VoiceSettings.from_local({"voice": {"stt": "nope", "tts": "edge", "tts_voice": " zh-CN-YunxiNeural ",
                                               "tts_v": 2}})
    assert s.stt == "local" and s.tts_voice == "zh-CN-YunxiNeural"      # 不认识的 → 默认的本机识别
    s = vc.VoiceSettings.from_local({"voice": {"stt": "siliconflow", "stt_v": 2, "tts": "edge", "tts_v": 2,
                                               "tts_voice": " zh-CN-YunxiNeural "}})
    r = vc.resolve(s, {"SILICONFLOW_API_KEY": "sk-sf"})
    # 和模型服务里的硅基流动共用同一个 Key
    assert r["stt"]["api_key"] == "sk-sf" and r["stt"]["model"] == "FunAudioLLM/SenseVoiceSmall"
    assert r["tts"]["id"] == "edge" and r["tts"]["voice"] == "zh-CN-YunxiNeural"
    assert vc.problems(r) == []
    r = vc.resolve(vc.VoiceSettings(stt="groq"), {})
    assert r["tts"]["voice"] == "zh-CN-XiaoxiaoNeural" and r["tts"]["instead_of"] == "local"   # 本机朗读没好：先用 Edge
    assert any("API Key" in p and "设置 → 声音 → 语音识别" in p for p in vc.problems(r))
    r = vc.resolve(vc.VoiceSettings(stt="custom", tts="siliconflow"), {})
    probs = vc.problems(r)
    assert any("接口地址" in p and "语音识别" in p for p in probs)
    assert any("语音合成" in p and "声音与朗读" in p for p in probs)
    assert all("config.yaml" not in p for p in probs)


def test_agent_voice_prompt(tmp_path):
    from yuandai.config import Settings

    agent = Agent(Settings(data_dir=tmp_path / "yd-voice-test"), MockLLM([]))
    assert "## 语音对话" not in agent.system_prompt()
    assert "## 语音对话" in agent.system_prompt(voice=True)
    # 聊天用的系统提示：打字和打电话一模一样（不然一打电话，本机模型要把说明和前面的对话从头重读一遍）
    assert agent.system_prompt(voice=True, dynamic=False) == agent.system_prompt(dynamic=False)
    assert "## 语音对话" in agent.system_prompt(dynamic=False)


def test_voice_turn_is_tagged_and_the_next_turn_sends_the_same_prefix(tmp_path):
    from yuandai.agent import VOICE_TAG
    from yuandai.config import Settings

    llm = MockLLM([{"content": "三点啦。"}, {"content": "好呀。"}, {"content": "【语音】嗯嗯"}])
    agent = Agent(Settings(data_dir=tmp_path / "data", working_dir=tmp_path), llm)
    agent.chat("现在几点了", voice=True)
    first = [dict(m) for m in llm.calls[-1]]
    assert first[-1]["content"].startswith("现在几点了" + VOICE_TAG)
    agent.chat("那我去吃饭了")                                      # 挂了电话打字
    second = llm.calls[-1]
    assert second[0] == first[0]                                   # 系统提示没变
    assert second[1]["content"] == first[-1]["content"]            # 电话里那句原样带着（标记也在），缓存接得上
    assert VOICE_TAG not in second[-1]["content"]
    r = agent.chat("再见", voice=True)
    assert r.media == {}                                           # 电话里不另发语音条


# ---------------------------------------------------------------- 服务器接口


@pytest.fixture
def env(tmp_path):
    work = tmp_path / "work"
    work.mkdir()
    cfg = tmp_path / "config.yaml"
    cfg.write_text(f"working_dir: {work}\ndata_dir: {tmp_path / 'data'}\n", encoding="utf-8")
    state = AppState(config_path=cfg, env_path=tmp_path / ".env",
                     local_path=tmp_path / "data" / "settings.local.yaml", environ={})
    app = create_app(state, voice_transport=httpx.MockTransport(_fake_speech_api))
    client = TestClient(app, base_url="http://127.0.0.1:8765")
    prepared: list = []
    state.local_stt_prepare = lambda data_dir: prepared.append(str(data_dir)) or {}
    # 电话里的话先“听懂”一遍（hearing.py）要多问一次模型：这里的测试只管别的，原样交给她
    state.voice_listen = lambda agent, text, stopped=None: {"text": text, "raw": text, "changed": False, "secs": 0.0}
    return {"client": client, "state": state, "tmp": tmp_path, "app": app, "prepared": prepared}


def test_voice_api_settings_and_problems(env):
    c = env["client"]
    info = c.get("/api/voice").json()
    assert info["settings"]["stt"] == "local" and info["settings"]["tts"] == "local"
    assert info["tts_now"].startswith("微软 Edge") and "下载朗读模型" in info["tts_instead"]   # 本机朗读没好：先用 Edge
    assert info["voice_now"] == "voxcpm2:su" and info["local_tts"]["models"]["voxcpm2"]["downloaded"] is False
    assert info["installed"] == HAS_VOICE and info["active"] is False
    assert info["problems"] and "本机语音识别未就绪" in info["problems"][0]
    assert {v["id"] for v in info["voices"]["edge"]} >= {"zh-CN-XiaoxiaoNeural", "zh-CN-YunxiNeural"}
    if HAS_VOICE:
        r = c.post("/api/voice/offer", json={"sdp": "v=0", "type": "offer"})
        assert r.status_code == 400 and "本机语音识别" in r.json()["detail"]
        assert env["prepared"]           # 顺手在后台开始准备本机识别

    r = c.post("/api/voice/settings", json={"stt": "siliconflow", "stt_key": "sk-voice-1234",
                                             "tts": "edge", "tts_voice": "zh-CN-YunxiNeural"})
    assert r.status_code == 200, r.text
    v = r.json()["voice"]
    assert v["problems"] == [] and v["keys"]["SILICONFLOW_API_KEY"] == "••••1234"
    assert read_env_file(env["tmp"] / ".env")["SILICONFLOW_API_KEY"] == "sk-voice-1234"
    assert "sk-voice" not in c.get("/api/voice").text           # Key 不会原样发回网页
    assert c.get("/api/voice").json()["settings"]["tts_voice"] == "zh-CN-YunxiNeural"

    assert c.post("/api/voice/settings", json={"stt": "whatever"}).status_code == 400
    r = c.post("/api/voice/settings", json={"stt": "custom", "stt_base_url": "not a url"})
    assert r.status_code == 400
    assert c.post("/api/voice/hangup").json() == {"ok": True, "working": False}
    assert c.post("/api/voice/hangup", json={"by": "word"}).json()["ok"]


@needs_voice
def test_voice_preview_returns_wav(env):
    c = env["client"]
    c.post("/api/voice/settings", json={"tts": "custom", "tts_base_url": "https://tts.test/v1",
                                         "tts_model": "m", "tts_voice": "v"})
    r = c.post("/api/voice/preview", json={})
    assert r.status_code == 200 and r.headers["content-type"] == "audio/wav"
    with wave.open(io.BytesIO(r.content)) as w:
        assert w.getframerate() == 24000 and w.getnframes() == 2400


def test_voice_brain_shares_conversation_and_busy_flag(env):
    st = env["state"]
    st.agent.llm = MockLLM([{"role": "assistant", "content": "现在是**下午三点**。", "tool_calls": []}])
    brain = env["app"].state.make_voice_brain()
    events = []
    answer = brain.run("现在几点了", events.append)
    assert answer == "现在是**下午三点**。"
    assert "## 语音对话" in st.agent.llm.calls[0][0]["content"]
    assert events[-1]["type"] == "done" and events[-1]["ok"]
    assert st.busy is False
    assert [m["content"] for m in st.agent.history] == ["现在几点了", "现在是**下午三点**。"]
    # 打字聊天正在进行时，语音这边不会同时让远黛做两件事
    st.busy = True
    if HAS_VOICE:
        from yuandai.voice_pipeline import BrainBusy
        with pytest.raises(BrainBusy):
            brain.run("再说一遍", events.append)
    st.busy = False


# ---------------------------------------------------------------- 管道里的零件


@needs_voice
def test_speakable_cleans_markdown_for_reading():
    from yuandai.voice_pipeline import clean_transcript, speakable

    t = speakable("现在是**下午三点**。\n- 第一\n- 第二 https://x.com\n\n## 标题\n```py\nprint(1)\n```\n"
                  "| a | b |\n|---|---|\n| 1 | 2 |\n好的😀 用 `ls` 看 [文档](http://a.b)")
    assert t == ("现在是下午三点。\n第一。\n第二 （链接见屏幕）\n标题。\n（代码已经显示在屏幕上）\n"
                 "a，b。\n1，2。\n好的 用 ls 看 文档。")
    assert speakable("") == ""
    assert clean_transcript("<|zh|><|NEUTRAL|><|Speech|>你好") == "你好"


@needs_voice
def test_noise_heard_as_a_dot_is_not_a_sentence():
    """云端记录里 “.” “Mm.” “Hm.” 被当成他说了一句（她回“嗯，我在”）：只是杂音的识别结果当没听到；
    中文的“嗯”“好”是真回答（她问“要接着做吗”，他“嗯”一声），照样算。"""
    import asyncio

    from yuandai.voice_pipeline import OpenAICompatSTT, clean_transcript
    for t in (".", "。", "…", "Mm.", "Hm.", "hmm", "Uh,", "Um", "<|zh|><|EMO_UNKNOWN|>."):
        assert clean_transcript(t) == "", t
    for t in ("嗯.", "嗯", "好", "2.", "Right.", "ok", "你好"):
        assert clean_transcript(t) == t, t

    stt = OpenAICompatSTT(base_url="https://x/v1", model="m")
    no_words = []

    async def nothing():
        no_words.append(1)

    async def heard_dot(_audio):
        return clean_transcript("Mm.")

    stt.on_no_words = nothing
    stt.transcribe = heard_dot

    async def run():
        return [f async for f in stt.run_stt(b"")]
    assert asyncio.run(run()) == [] and no_words == [1]             # 走“没听到话”那条路，不交给她


@needs_voice
def test_stt_and_tts_clients():
    from yuandai.voice_pipeline import OpenAICompatSTT, OpenAICompatTTS, friendly_http_error

    async def go():
        mt = httpx.MockTransport(_fake_speech_api)
        stt = OpenAICompatSTT(base_url="https://stt.test/v1/", model="FunAudioLLM/SenseVoiceSmall",
                              api_key="sk-voice-1234", transport=mt)
        assert await stt.transcribe(b"RIFF....WAVE" + bytes(100)) == "现在几点了"
        bad = OpenAICompatSTT(base_url="https://stt.test/v1", model="FunAudioLLM/SenseVoiceSmall",
                              api_key="wrong", transport=mt)
        with pytest.raises(httpx.HTTPStatusError) as ei:
            await bad.transcribe(b"RIFF....WAVE")
        assert "Key 不对" in friendly_http_error("语音识别", ei.value)
        tts = OpenAICompatTTS(base_url="https://tts.test/v1", model="m", voice="v", transport=mt)
        chunks = [c async for c in tts.synthesize("你好")]
        assert all(len(c) % 2 == 0 for c in chunks) and sum(map(len, chunks)) == 4800
        for svc in (stt, bad, tts):
            await svc._client.aclose()

    asyncio.run(go())
    assert "连不上" in friendly_http_error("语音识别", httpx.ConnectError("boom"))


def _mp3_bytes(seconds=0.5, rate=24000) -> bytes:
    import av
    import numpy as np

    buf = io.BytesIO()
    with av.open(buf, "w", format="mp3") as c:
        s = c.add_stream("mp3", rate=rate)
        s.layout = "mono"
        x = (np.sin(2 * np.pi * 440 * np.arange(int(rate * seconds)) / rate) * 8000).astype(np.int16)
        f = av.AudioFrame.from_ndarray(x.reshape(1, -1), format="s16", layout="mono")
        f.sample_rate = rate
        for p in s.encode(f):
            c.mux(p)
        for p in s.encode(None):
            c.mux(p)
    return buf.getvalue()


@needs_voice
def test_edge_tts_decodes_mp3(monkeypatch):
    import edge_tts

    from yuandai.voice_pipeline import EdgeTTS

    mp3 = _mp3_bytes()
    seen = {}

    class FakeCommunicate:
        def __init__(self, text, voice):
            seen["args"] = (text, voice)

        async def stream(self):
            for i in range(0, len(mp3), 1000):
                yield {"type": "audio", "data": mp3[i:i + 1000]}
            yield {"type": "WordBoundary"}

    monkeypatch.setattr(edge_tts, "Communicate", FakeCommunicate)

    async def go():
        tts = EdgeTTS(voice="zh-CN-YunxiNeural")
        return [c async for c in tts.synthesize("你好")], tts

    chunks, tts = asyncio.run(go())
    pcm = b"".join(chunks)
    assert seen["args"] == ("你好", "zh-CN-YunxiNeural")
    assert abs(len(pcm) // 2 - 12000) < 600           # 0.5 秒 × 24 kHz（开头编解码器垫的静音已去掉）
    assert len(chunks) > 2 and all(len(c) % 2 == 0 for c in chunks)   # 边收边放：不是整句收完才给
    assert "403" in tts.explain(Exception("WSServerHandshakeError: 403, message='Invalid response status'"))


def _ready_wav() -> Path | None:
    spec = importlib.util.find_spec("pipecat")
    if spec is None or not spec.submodule_search_locations:
        return None
    p = Path(list(spec.submodule_search_locations)[0]) / "services" / "aws" / "nova_sonic" / "ready.wav"
    return p if p.exists() else None


@needs_voice
def test_full_pipeline_with_real_speech():
    """真实录音 → 真实的说话检测（Silero）+ 说完判断（Smart Turn v3）→ 识别 → 远黛 → 合成。"""
    wav_path = _ready_wav()
    if wav_path is None:
        pytest.skip("找不到测试录音")
    from pipecat.frames.frames import InputAudioRawFrame, StartFrame, TTSAudioRawFrame, TTSTextFrame
    from pipecat.pipeline.worker import PipelineParams, PipelineWorker
    from pipecat.processors.frame_processor import FrameProcessor
    from pipecat.workers.runner import WorkerRunner

    from yuandai import voice_pipeline as vp

    with wave.open(str(wav_path)) as w:
        speech = w.readframes(w.getnframes())
    audio = bytes(16000 * 2) + speech + bytes(16000 * 2 * 2)
    got = {"tts_bytes": 0, "texts": []}
    events: list[dict] = []
    asked: list[str] = []
    stopped = []
    face_audio: list[tuple[int, int]] = []      # UE5 的脸收到的声音（播放之后）

    def run(text, emit):
        asked.append(text)
        emit({"type": "tool_call", "name": "read_file", "arguments": {}})
        time.sleep(0.1)
        return "现在是**下午三点**。"

    brain = vp.Brain(run=run, stop=lambda: stopped.append(True))

    class Source(FrameProcessor):
        async def process_frame(self, frame, direction):
            await super().process_frame(frame, direction)
            await self.push_frame(frame, direction)
            if isinstance(frame, StartFrame):
                self.create_task(self.feed())

        async def feed(self):
            for i in range(0, len(audio), 640):
                await self.push_frame(InputAudioRawFrame(audio=audio[i:i + 640], sample_rate=16000, num_channels=1))
                await asyncio.sleep(0.005)

    class Sink(FrameProcessor):
        async def process_frame(self, frame, direction):
            await super().process_frame(frame, direction)
            if isinstance(frame, TTSAudioRawFrame):
                got["tts_bytes"] += len(frame.audio)
            if isinstance(frame, TTSTextFrame):
                got["texts"].append(frame.text)
            await self.push_frame(frame, direction)

    class FakeTransport:
        def input(self):
            return Source()

        def output(self):
            return Sink()

    resolved = {"stt": {"base_url": "https://stt.test/v1", "model": "FunAudioLLM/SenseVoiceSmall",
                        "api_key": "sk-voice-1234", "extra": {}},
                "tts": {"id": "custom", "base_url": "https://tts.test/v1", "model": "m", "voice": "v",
                        "api_key": "", "extra": {}}}

    async def go():
        pipeline = vp.build_pipeline(FakeTransport(), resolved, brain, events.append,
                                     http_transport=httpx.MockTransport(_fake_speech_api),
                                     audio_observer=lambda pcm, rate: face_audio.append((len(pcm), rate)))
        worker = PipelineWorker(pipeline, params=PipelineParams(audio_in_sample_rate=16000, audio_out_sample_rate=24000),
                                idle_timeout_secs=None, enable_rtvi=False)
        runner = WorkerRunner(handle_sigint=False)
        await runner.add_workers(worker)

        async def stop_when_answered():
            end = time.time() + 30
            while time.time() < end and not (asked and got["tts_bytes"] >= 4800 * 2):
                await asyncio.sleep(0.1)
            await asyncio.sleep(0.3)
            await worker.cancel()

        asyncio.get_running_loop().create_task(stop_when_answered())
        await runner.run()

    asyncio.run(go())
    assert asked == ["现在几点了"]
    assert events[0] == {"type": "voice_state", "state": "hearing"}
    assert {"type": "user", "text": "现在几点了"} in events
    assert any(e.get("type") == "tool_call" for e in events)
    joined = "".join(got["texts"])
    assert "稍等" in joined and "下午三点" in joined and "**" not in joined
    assert got["tts_bytes"] >= 4800 * 2       # “稍等”和回答都合成了声音
    assert sum(n for n, _ in face_audio) == got["tts_bytes"] and {r for _, r in face_audio} == {24000}
    assert stopped                             # 挂断时会让远黛停下


# ---------------------------------------------------------------- 打断（真实的说话检测；播放按真实时间走）

LONG = "第一句话在这里说完。第二句话也很长很长。第三句话是最后一句。"


# 以前的测试按“停 0.2 秒就去判断说完没有”排的时间（#105 起默认要停 1 秒）：它们测的是打断，不是等你说完
QUICK_TURN = {"pause": 0.2, "more": 2.0}


def _talk(stt_texts, brain, second_at=None, total=8, local=None, second_times=1, turn=QUICK_TURN, gap=None,
          after_played=None, sentence_secs=1.0):
    """两段真实录音：第一段在开头，第二段在 second_at 秒（从开始算）。合成的每句话播放 sentence_secs 秒。

    after_played：不看钟，等她真的播完第 N 句、再往下一句里推 0.35 秒才说第二段（打断测试用这个：
    Windows 上机器慢一点、快一点都不会让“插话”落到她已经说完之后）。
    sentence_secs：每句话播多久。打断要落在“她正说某一句”中间，可说话检测从听到声音到判定“他在说”
    要 1 秒多：句子只有 1 秒的话，插话必然晚一整句（2026-12-03 实测），所以打断测试用 3 秒的句子。
    返回 (网页收到的事件, 实际播放完的句子)。播放端模仿真实的 WebRTC 输出：按时长播放，被打断时丢掉没播的。
    local：用本机识别（边说边认），local(从开始算的秒数) 返回假识别器认出的字；second_times：第二段录音连说几遍（说得长一点）。
    turn：等你说完的设置（voice.turn_params；None = 默认）；gap：第一段说完停多少秒接着说第二段（给了就不看 second_at）。
    """
    from pipecat.frames.frames import (BotStartedSpeakingFrame, BotStoppedSpeakingFrame, InputAudioRawFrame,
                                       InterruptionFrame, StartFrame, TTSAudioRawFrame, TTSStoppedFrame,
                                       TTSTextFrame)
    from pipecat.pipeline.worker import PipelineParams, PipelineWorker
    from pipecat.processors.frame_processor import FrameDirection, FrameProcessor
    from pipecat.workers.runner import WorkerRunner

    from yuandai import voice_pipeline as vp

    with wave.open(str(_ready_wav())) as w:
        speech = w.readframes(w.getnframes())
    stt = list(stt_texts)
    events: list[dict] = []
    played: list[str] = []
    log: list[tuple[float, str]] = []        # (播放完的时刻, 句子)
    _talk.log = log
    _talk.second = False        # 上一轮测试留下的 True 会让本机识别的判断一开始就走“第二段”
    t0 = time.time()
    _talk.t0 = t0

    def api(request):
        if request.url.path.endswith("/audio/transcriptions"):
            return httpx.Response(200, json={"text": stt.pop(0) if stt else "后来的话"})
        if request.url.path.endswith("/audio/speech"):
            return httpx.Response(200, content=b"\x01\x00" * int(24000 * sentence_secs))   # 每句 sentence_secs 秒
        return httpx.Response(404)

    class Source(FrameProcessor):
        async def process_frame(self, frame, direction):
            await super().process_frame(frame, direction)
            await self.push_frame(frame, direction)
            if isinstance(frame, StartFrame):
                self.create_task(self.feed())

        async def chunks(self, audio):
            for i in range(0, len(audio), 640):
                await self.push_frame(InputAudioRawFrame(audio=audio[i:i + 640], sample_rate=16000, num_channels=1))
                await asyncio.sleep(0.02)

        async def feed(self):
            nonlocal t0
            # 从现在算：前面加载说话检测模型、启动管道花的时间不算进 second_at。
            # 按进程开始算的话，Windows 上启动慢一点，第二段录音就会在她还没开口时到，测出来的“听到”是空的。
            t0 = time.time()
            _talk.t0 = t0
            await self.chunks(bytes(16000 * 2) + speech)
            if after_played is not None:
                deadline = t0 + total        # 她要是没开口，别把测试卡死：到点就当第二段来了
                while len(log) < after_played and time.time() < deadline:
                    await self.chunks(bytes(640))
                for _ in range(18):                 # 往下一句里推 0.35 秒（640 字节 = 20 毫秒）
                    await self.chunks(bytes(640))
            else:
                until = t0 + (second_at if second_at is not None else 99) if gap is None else time.time() + gap
                while time.time() < until:
                    await self.chunks(bytes(640))
            _talk.second = True
            await self.chunks(speech * second_times)
            while True:
                await self.chunks(bytes(6400))

    class Speaker(FrameProcessor):
        speaking = False

        async def process_frame(self, frame, direction):
            await super().process_frame(frame, direction)
            if isinstance(frame, TTSAudioRawFrame):
                if not self.speaking:
                    self.speaking = True
                    await self.push_frame(BotStartedSpeakingFrame())     # 和真的播放端一样：上下游各发一份
                    await self.push_frame(BotStartedSpeakingFrame(), FrameDirection.UPSTREAM)
                await asyncio.sleep(len(frame.audio) / 2 / 24000)
            elif isinstance(frame, TTSTextFrame):
                played.append(frame.text)
                log.append((round(time.time() - t0, 2), frame.text))
            await self.push_frame(frame, direction)
            if isinstance(frame, (InterruptionFrame, TTSStoppedFrame)) and self.speaking:
                self.speaking = False
                await self.push_frame(BotStoppedSpeakingFrame())
                await self.push_frame(BotStoppedSpeakingFrame(), FrameDirection.UPSTREAM)

    class FakeTransport:
        def input(self):
            return Source()

        def output(self):
            return Speaker()

    resolved = {"stt": {"base_url": "https://stt.test/v1", "model": "m", "api_key": "", "extra": {}},
                "tts": {"id": "custom", "base_url": "https://tts.test/v1", "model": "m", "voice": "v",
                        "api_key": "", "extra": {}}}
    if turn is not None:
        resolved["turn"] = turn
    if local is not None:
        import tempfile

        from yuandai import local_stt
        d = Path(tempfile.mkdtemp()) / "voice" / "sensevoice"
        local_stt._rec[str(d)] = _ScriptRec(lambda: local(time.time() - t0))
        resolved["stt"] = {"id": "local", "dir": str(d)}

    async def go():
        pipeline = vp.build_pipeline(FakeTransport(), resolved, brain, events.append,
                                     http_transport=httpx.MockTransport(api))
        worker = PipelineWorker(pipeline, params=PipelineParams(audio_in_sample_rate=16000, audio_out_sample_rate=24000),
                                idle_timeout_secs=None, enable_rtvi=False)
        runner = WorkerRunner(handle_sigint=False)
        await runner.add_workers(worker)

        async def stop_later():
            await asyncio.sleep(total)
            await worker.cancel()

        asyncio.get_running_loop().create_task(stop_later())
        await runner.run()

    asyncio.run(go())
    return events, played


class _ScriptRec:
    """假的本机识别器：认出什么由 say() 决定（按时间），记下每次认的声音有多长。"""

    def __init__(self, say):
        self.say, self.calls = say, []

    def create_stream(self):
        rec = self

        class S:
            result = type("R", (), {"text": ""})()

            def accept_waveform(self, rate, samples):
                rec.calls.append(len(samples) / rate)
                self.result.text = rec.say()
        return S()

    def decode_stream(self, s):
        time.sleep(0.03)


def _brain(answers, **kw):
    from yuandai import voice_pipeline as vp
    asked, heard = [], []

    def run(text, emit):
        asked.append(text)
        a = answers.pop(0)
        return a(emit) if callable(a) else a

    b = vp.Brain(run=run, stop=lambda: None, heard=lambda full, part: heard.append((full, part)), **kw)
    return b, asked, heard


def test_trails_off_and_turn_params():
    from yuandai import voice_pipeline as vp
    for t in ("我想问你一件事，", "就是那个", "我觉得然后", "因为", "我想想，呃", "帮我看看、"):
        assert vp.trails_off(t), t
    for t in ("现在几点了", "帮我查一下天气。", "好的", "你觉得呢？", "", "嗯。", "嗯嗯", "啊"):
        assert not vp.trails_off(t), t
    assert vc.turn_params("nope") == vc.turn_params("") == {"wait": "normal", "pause": 1.0, "more": 1.5}
    assert vc.turn_params("patient")["pause"] > vc.turn_params("normal")["pause"] > vc.turn_params("quick")["pause"]
    assert vc.turn_params("quick")["pause"] >= 0.5      # 他说“稍微一停她就回答”：最快也不能回到 0.2 秒
    assert vp.vad_params({"pause": 1.6}).stop_secs == 1.6 and vp.vad_params(None).stop_secs == vp.TURN_PAUSE_SECS
    # 设置里存“耐心”，展开后交给通话
    s = vc.VoiceSettings.from_local({"voice": {"turn_wait": "patient"}})
    assert s.turn_wait == "patient" and s.to_local()["turn_wait"] == "patient"
    assert vc.resolve(s, {})["turn"] == vc.turn_params("patient")
    assert vc.VoiceSettings.from_local({"voice": {"turn_wait": "bogus"}}).turn_wait == "normal"


@needs_voice
def test_short_pause_mid_sentence_stays_one_turn():
    """#105：他说话中间停了大半秒（想一下；录音本身结尾有 0.3 秒安静 + 再停 0.3 秒），默认设置下不算说完：
    整段话一次交给她，只问一次。以前停 0.2 秒就去判断，这里会被拆成两句。"""
    if _ready_wav() is None:
        pytest.skip("没有测试录音")
    brain, asked, _ = _brain(["好，我听着呢。", "又一句"])
    events, played = _talk(["我想问你一件事 就是明天要不要带伞"], brain, second_at=0, gap=0.3, total=8, turn=None)
    assert asked == ["我想问你一件事 就是明天要不要带伞"]
    assert [e["text"] for e in events if e.get("type") == "user"] == asked


@needs_voice
def test_trailing_words_wait_for_the_rest():
    """停得比说话检测长（1.3 秒 > 0.2 + …），但认出来的字停在“就是”：再等一会儿，他接着说的算同一段话。"""
    if _ready_wav() is None:
        pytest.skip("没有测试录音")
    brain, asked, _ = _brain(["好，我听着呢。", "又一句"])
    events, played = _talk(["我想问你一件事，就是", "明天要不要带伞"], brain, second_at=0, gap=1.0, total=9,
                           turn={"pause": 0.4, "more": 1.5})
    assert len(asked) == 1, asked
    assert "就是" in asked[0] and "带伞" in asked[0]


@needs_voice
def test_continuing_before_she_answers_merges_into_one_bubble():
    """他说完了、她还在想（还没开口），他又接着说：她停下来听，网页上接在同一个气泡后面（user 事件带 more）。"""
    if _ready_wav() is None:
        pytest.skip("没有测试录音")
    import threading
    stop = threading.Event()
    from yuandai import voice_pipeline as vp

    def slow(emit):
        stop.wait(6)          # 想得很慢：被插话停下
        return ""

    asked = []

    def run(text, emit):
        asked.append(text)
        return slow(emit) if len(asked) == 1 else "好的。"

    brain = vp.Brain(run=run, stop=stop.set, interject=stop.set)
    events, played = _talk(["我明天要出门", "帮我看看天气"], brain, second_at=0, gap=1.4, total=9)
    users = [e for e in events if e.get("type") == "user"]
    assert [u["text"] for u in users] == ["我明天要出门", "帮我看看天气"]
    assert users[1].get("more") is True and not users[0].get("more")
    assert any(e.get("type") == "voice_interject" and e.get("more") for e in events)


@needs_voice
def test_barge_in_stops_her_and_records_what_you_heard():
    if _ready_wav() is None:
        pytest.skip("找不到测试录音")
    brain, asked, heard = _brain([LONG, "好，你说。"])
    # 不等固定秒数：等她真的播完第一句、再往第二句里推 0.35 秒才说第二段（机器快慢都不影响）
    events, played = _talk(["现在几点了", "等一下"], brain, after_played=1, total=13, sentence_secs=3)
    assert asked == ["现在几点了", "等一下"]
    # 第二句播到一半你开口：她停下，只有第一句算你听到了
    assert heard == [(LONG, "第一句话在这里说完。")]
    assert "第二句话也很长很长。" not in played[:2] and played[0] == "第一句话在这里说完。"
    cut = [e for e in events if e.get("type") == "voice_cut"]
    assert cut and cut[0]["heard"] == "第一句话在这里说完。" and cut[0]["unsaid"].startswith("第二句话")
    assert "好，你说。" in played


@needs_voice
@pytest.mark.parametrize("noise", ["", "嗯。"])
def test_cough_or_um_after_barge_in_she_goes_on(noise):
    if _ready_wav() is None:
        pytest.skip("找不到测试录音")
    brain, asked, heard = _brain([LONG])
    events, played = _talk(["现在几点了", noise], brain, after_played=1, total=18, sentence_secs=3)
    assert asked == ["现在几点了"]                       # 杂音、“嗯”都不当成一句话交给她
    assert played[:4] == ["第一句话在这里说完。", "嗯，我接着说。", "第二句话也很长很长。", "第三句话是最后一句。"]
    assert heard == []                                    # 最后整段都说完了：记录不用改
    assert any(e.get("type") == "voice_resume" for e in events)


@needs_voice
def test_speaking_while_she_works_stops_the_work_and_hands_over_your_words():
    if _ready_wav() is None:
        pytest.skip("找不到测试录音")
    import threading
    gate = threading.Event()

    def long_job(emit):
        emit({"type": "tool_call", "name": "web_search", "arguments": {}})   # 她先说“稍等”
        gate.wait(15)                                                       # 一直做，直到被你的插话停下
        return ""

    brain, asked, heard = _brain([long_job, "好的，那就不查了。"], interject=gate.set)
    events, played = _talk(["帮我查一下天气", "算了不用了"], brain, after_played=1, total=6.5)
    assert gate.is_set()                                  # 插话让她马上停下
    assert asked == ["帮我查一下天气", "算了不用了"]
    assert any(e.get("type") == "voice_interject" and e["text"] == "算了不用了" for e in events)
    assert "好，稍等，我看一下。" in played and "好的，那就不查了。" in played
    assert heard == []


@needs_voice
def test_filler_and_heard_prefix_helpers():
    from yuandai.voice_pipeline import heard_prefix, is_filler
    assert is_filler("嗯。") and is_filler("嗯嗯嗯") and is_filler("  啊！") and is_filler("")
    assert not is_filler("等一下") and not is_filler("对") and not is_filler("嗯，等一下")
    assert heard_prefix(LONG, "第一句话在这里说完。") == "第一句话在这里说完。"
    assert heard_prefix(LONG, "嗯，我接着说。 第一句话在这里说完。 第二句话也很长很长。") == "第一句话在这里说完。第二句话也很长很长。"
    assert heard_prefix(LONG, "") == ""
    assert heard_prefix(LONG, "完全不同的话") == "完全不同的话"


def _writes(sentences, gap, done_at=None):
    """模仿边写边说的远黛：每隔 gap 秒写出一句（answer_delta），写完返回整段。done_at 记下写完的时刻。"""
    def run(emit):
        for i, sent in enumerate(sentences):
            if i:
                time.sleep(gap)
            for k in range(0, len(sent), 3):
                emit({"type": "answer_delta", "text": sent[k:k + 3]})
        emit({"type": "answer_stream_end", "final": True, "ok": True})
        if done_at is not None:
            done_at.append(time.time())
        return "".join(sentences)
    return run


SENTS = ["第一句话在这里说完。", "第二句话也很长很长。", "第三句话是最后一句。"]


@needs_voice
def test_she_starts_speaking_before_the_whole_answer_is_written():
    if _ready_wav() is None:
        pytest.skip("找不到测试录音")
    done_at: list[float] = []
    brain, asked, heard = _brain([_writes(SENTS, 1.0, done_at)])
    events, played = _talk(["现在几点了"], brain, second_at=99, total=7)
    assert played[:3] == SENTS                               # 句子按顺序、一句不少
    first_played = _talk.log[0][0] + _talk.t0
    assert first_played < done_at[0] - 0.5                   # 第一句已经说完了，后面的还在写
    timing = [e for e in events if e.get("type") == "voice_timing"]
    assert timing and timing[0]["think"] < 0.5 and "hear" in timing[0]
    assert heard == []


@needs_voice
def test_hangup_drops_speech_helpers_without_stopping_brain(monkeypatch):
    """The old call must release both speech tasks while its model thread keeps working."""
    import threading
    from yuandai import voice_pipeline as vp

    started, resume, finished = threading.Event(), threading.Event(), threading.Event()
    observed = {}

    def run(text, emit):
        started.set()
        if resume.wait(5):
            finished.set()
        return '完成。'

    async def exercise():
        def create(coro, name):
            task = observed[name] = asyncio.create_task(coro, name=name)
            return task

        async def cancel(task):
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)

        processor = vp.YuanDaiBrain(vp.Brain(run=run, stop=lambda: None), lambda ev: None)
        monkeypatch.setattr(processor, 'create_task', create)
        monkeypatch.setattr(processor, 'cancel_task', cancel)
        monkeypatch.setattr(vp, 'FILLER_AFTER', 30)
        processor._loop = asyncio.get_running_loop()
        processor._wake = asyncio.Event()
        processor._worker_task = asyncio.create_task(processor._worker())
        try:
            processor.hear('继续。')
            assert await asyncio.to_thread(started.wait, 2)
            assert set(observed) == {'yuandai-speak', 'yuandai-filler'}
            await asyncio.wait_for(processor._shutdown(), 2)
            assert not finished.is_set()
            assert not [t.get_name() for t in observed.values() if not t.done()]
        finally:
            resume.set()
            assert await asyncio.to_thread(finished.wait, 2)

    asyncio.run(exercise())


@needs_voice
def test_slow_brain_she_says_um_first_then_answers():
    """本机模型读提示、想要好几秒：他说完 1 秒她还没开口，先“嗯”一声，再说回答；网页的 ⏱ 里记下“嗯”的时刻。"""
    if _ready_wav() is None:
        pytest.skip("找不到测试录音")
    from yuandai.voice_pipeline import FILLERS_SAY

    def slow(emit):
        time.sleep(2.2)
        return "好的，现在是下午三点。"

    brain, asked, heard = _brain([slow])
    events, played = _talk(["现在几点了"], brain, second_at=99, total=7.5)
    assert asked == ["现在几点了"]
    assert played[0] in FILLERS_SAY and "".join(played[1:]).startswith("好的，现在是下午三点。")
    assert sum(p in FILLERS_SAY for p in played) == 1               # 一轮只应一声
    timing = [e for e in events if e.get("type") == "voice_timing"]
    assert timing and 0.8 < timing[0]["filler"] < 1.6 and timing[0]["think"] > 2.0
    assert heard == []                                              # “嗯”不算回答里没听到的部分


@needs_voice
def test_fast_brain_no_um_and_first_clause_spoken_at_the_comma():
    if _ready_wav() is None:
        pytest.skip("找不到测试录音")
    from yuandai.voice_pipeline import FILLERS_SAY
    done_at: list[float] = []

    def run(emit):
        emit({"type": "answer_delta", "text": "我刚刚想了一下，"})
        time.sleep(1.5)
        emit({"type": "answer_delta", "text": "这件事其实很简单。好，"})
        time.sleep(0.5)
        emit({"type": "answer_delta", "text": "就这样吧。"})
        emit({"type": "answer_stream_end", "final": True, "ok": True})
        done_at.append(time.time())
        return "我刚刚想了一下，这件事其实很简单。好，就这样吧。"

    brain, asked, heard = _brain([run])
    events, played = _talk(["现在几点了"], brain, second_at=99, total=7)
    assert not any(p in FILLERS_SAY for p in played)                # 马上就开口了，不用“嗯”
    # 只有第一句在逗号处先念（字幕上 Pipecat 会把它和后半句合成一整句显示）；“好，”不是第一句，不单独念
    assert played[:2] == ["我刚刚想了一下，这件事其实很简单。", "好，就这样吧。"]
    timing = [e for e in events if e.get("type") == "voice_timing"]
    assert timing and timing[0]["think"] < 0.5 and "filler" not in timing[0]   # 没等后半句（1.5 秒后才写出来）就开口了
    assert heard == []


def test_fillers_cached_and_turn_end_waits_less(monkeypatch):
    pytest.importorskip("pipecat")
    from yuandai import voice_pipeline as vp

    assert vp.heard_prefix(LONG, "嗯……我想想。 第一句话在这里说完。") == "第一句话在这里说完。"
    assert vp.heard_prefix("嗯，我觉得可以。", "嗯，我觉得可以。") == "嗯，我觉得可以。"   # 回答本身以“嗯，”开头：不去掉
    strat = vp.turn_strategies()
    assert strat.stop[0]._turn_analyzer.params.stop_secs == vp.TURN_SILENCE_SECS == 2.0

    calls = []

    class T(vp._ChunkingTTS):
        async def synthesize(self, text):
            calls.append(text)
            yield b"\x01\x00" * 2400

    async def go():
        tts = T()
        await tts.warm(["嗯……", "嗯……", "稍等"])
        assert calls == ["嗯……", "稍等"] and set(tts._cache) == {"嗯……", "稍等"}
        got = [f async for f in tts.run_tts("嗯……", "c1")]
        assert calls == ["嗯……", "稍等"]                            # 存好的直接放，不再合成
        assert sum(len(f.audio) for f in got if hasattr(f, "audio")) == 4800
        [f async for f in tts.run_tts("别的话", "c2")]
        assert calls[-1] == "别的话"

    asyncio.run(go())


def test_mp3_stream_decodes_while_receiving():
    pytest.importorskip("av")
    from yuandai.voice_pipeline import Mp3Stream

    mp3 = _mp3_bytes(seconds=2.0)
    dec = Mp3Stream(24000)
    first = dec.feed(mp3[: len(mp3) // 3])
    assert len(first) // 2 > 24000 * 0.3                  # 收到三分之一就已经有声音可以放了
    total = len(first) + len(dec.feed(mp3[len(mp3) // 3:])) + len(dec.end())
    assert abs(total // 2 - 48000) < 800


@needs_voice
def test_barge_in_while_she_is_still_writing():
    if _ready_wav() is None:
        pytest.skip("找不到测试录音")
    interjected = []
    brain, asked, heard = _brain([_writes(SENTS, 1.2), "好，你说。"], interject=lambda: interjected.append(1))
    events, played = _talk(["现在几点了", "等一下"], brain, after_played=1, total=8)
    assert asked == ["现在几点了", "等一下"]
    assert "第三句话是最后一句。" not in played                # 打断后才写出来的不再说
    assert heard == [("".join(SENTS), "第一句话在这里说完。")]  # 整段都记下，标明只听到第一句
    assert "好，你说。" in played
    assert interjected == []          # 已经开口回答了：不打断她写，写完的部分记成“没说出来”


@needs_voice
def test_cough_while_she_is_still_writing_she_goes_on_after():
    if _ready_wav() is None:
        pytest.skip("找不到测试录音")
    brain, asked, heard = _brain([_writes(SENTS, 1.2)])
    events, played = _talk(["现在几点了", ""], brain, after_played=1, total=9.5)
    assert asked == ["现在几点了"]
    i = played.index("嗯，我接着说。")
    assert played[0] == SENTS[0] and played[i + 1:i + 3] == SENTS[1:]
    assert heard == []


@needs_voice
def test_while_she_talks_recognition_gets_less_audio_from_before_you_spoke():
    from yuandai import voice_pipeline as vp
    stt = vp.OpenAICompatSTT(base_url="https://stt.test/v1", model="m")
    stt._sample_rate = 16000
    stt._speech_buffer.set_sample_rate(16000)

    async def go(she_talks):
        stt._she_talks = she_talks
        stt._speech_buffer.stop()
        stt._speech_buffer.append(b"\x00\x01" * 16000 * 3)     # 安静时最多留 1 秒
        await stt._handle_user_started_speaking(None)
        return len(stt._speech_buffer.stop()) / 2 / 16000

    assert asyncio.run(go(False)) == 1.0                       # 平时：开口前 1 秒（Pipecat 默认）
    assert asyncio.run(go(True)) == vp.PRE_SPEECH_WHILE_SHE_TALKS   # 她在说话：0.5 秒，少混进她的回声


def test_voice_answers_are_written_and_spoken_at_the_same_time(env):
    st = env["state"]
    st.agent.llm = MockLLM([{"role": "assistant", "content": "【动作：笑】\n哈哈，第一句。第二句。", "tool_calls": []}])
    brain = env["app"].state.make_voice_brain()
    events: list[dict] = []
    answer = brain.run("讲个笑话", events.append)
    deltas = [e["text"] for e in events if e["type"] == "answer_delta"]
    assert len(deltas) > 1 and "".join(deltas) == answer == "哈哈，第一句。第二句。"   # 动作标记不念
    ends = [e for e in events if e["type"] == "answer_stream_end"]
    assert ends == [{"type": "answer_stream_end", "final": True, "ok": True}]
    # 打字聊天不边写边传
    st.agent.llm = MockLLM([{"role": "assistant", "content": "好的。", "tool_calls": []}])
    typed: list = []
    st.agent.chat("你好", on_step=typed.append)
    assert not [s for s in typed if s.kind == "answer_delta"]


def test_answers_after_tools_are_not_spoken_while_written(env):
    """用过工具的回答要先给检查员看：不边写边说（开场白可以）。"""
    st = env["state"]
    st.agent.llm = MockLLM([
        {"role": "assistant", "content": "我查一下。", "tool_calls": [{"id": "c1", "name": "list_dir", "arguments": {"path": "."}}]},
        {"role": "assistant", "content": "查好了，有三个文件。", "tool_calls": []},
        {"role": "assistant", "content": '{"verdict": "pass", "reason": "ok", "problems": []}', "tool_calls": []},
    ])
    brain = env["app"].state.make_voice_brain()
    events: list[dict] = []
    answer = brain.run("看看目录", events.append)
    deltas = "".join(e["text"] for e in events if e["type"] == "answer_delta")
    assert deltas == "我查一下。" and "查好了" in answer
    assert [e["final"] for e in events if e["type"] == "answer_stream_end"] == [False]


def test_pressing_stop_mid_answer_drops_the_rest(env):
    """真按了“停止”（/api/stop）：她停下，后面不再写。"""
    import threading
    st = env["state"]
    llm = MockLLM([{"role": "assistant", "content": "一二三四五六七八九十" * 6, "tool_calls": []}])
    llm.stream_delay = 0.05
    st.agent.llm = llm
    brain = env["app"].state.make_voice_brain()
    events: list[dict] = []
    th = threading.Thread(target=brain.run, args=("数数", events.append))
    th.start()
    time.sleep(0.4)
    env["client"].post("/api/stop")
    th.join(5)
    n = len([e for e in events if e["type"] == "answer_delta"])
    time.sleep(0.5)
    assert 0 < n < 15 and len([e for e in events if e["type"] == "answer_delta"]) == n   # 停下后不再有字


def test_hanging_up_does_not_stop_her_work(env):
    """12-04 他说：挂电话只是不想再用嘴说了，不是让她停下。以前挂了任务就变成“已停止”，要点“继续”。
    现在挂了她接着做完，回答写进聊天（网页从聊天记录里接上），任务是“完成”不是“停止”。"""
    import threading
    st = env["state"]
    started = threading.Event()

    class Slow(MockLLM):
        def chat(self, messages, tools=None):
            if not self.calls:
                started.set()
                time.sleep(1.0)
            return super().chat(messages, tools)

    st.agent.llm = Slow([{"role": "assistant", "content": "", "tool_calls": [
                             {"id": "c1", "name": "list_dir", "arguments": {"path": "."}}]},
                         {"role": "assistant", "content": "看好了，三个文件。", "tool_calls": []},
                         {"role": "assistant", "content": '{"verdict": "pass", "reason": "ok", "problems": []}', "tool_calls": []}])
    brain = env["app"].state.make_voice_brain()
    out = {}
    th = threading.Thread(target=lambda: out.setdefault("a", brain.run("看看目录里有什么", lambda _e: None)))
    th.start()
    assert started.wait(5)
    r = env["client"].post("/api/voice/hangup", json={"by": "button"}).json()
    assert r["working"] is True
    brain.stop()                                      # 电话那头断开时管道会调它
    th.join(10)
    assert "三个文件" in out["a"]
    assert st.agent.history[-1]["content"].startswith("看好了")
    tid = st.agent.history[-1].get("task_id") or ""
    metas = st.tasks.list(limit=5)
    assert metas[0]["status"] == "completed"
    assert not any(e["type"] == "task.stopped" for e in st.tasks.events(metas[0]["task_id"]))
    assert st.busy is False and tid is not None


def test_calling_back_while_she_works_continues_the_same_task(env):
    """挂了电话她还在做，他又打过来说话：和电话里插话一样——她先停下听，接着同一个任务（不说“我还在忙”）。"""
    import threading
    st = env["state"]
    started = threading.Event()

    class Slow(MockLLM):
        def chat(self, messages, tools=None):
            # 请求发出时就领走自己的脚本，挂断后的迟到回复不能抢走第二通电话的回答。
            reply = super().chat(messages, tools)
            if not started.is_set():          # 只有第一次慢（被放下的那次还在后台睡着，不能让第二次也睡）
                started.set()
                time.sleep(3)
            return reply

    st.agent.llm = Slow([{"role": "assistant", "content": "", "tool_calls": [
                             {"id": "c1", "name": "web_search", "arguments": {"query": "天气"}}]},
                         {"role": "assistant", "content": "好，改查明天的。", "tool_calls": []}])
    first = env["app"].state.make_voice_brain()
    th = threading.Thread(target=lambda: first.run("查一下天气", lambda _e: None))
    th.start()
    assert started.wait(5)
    first.stop()                                      # 挂了
    second = env["app"].state.make_voice_brain()      # 又打过来
    t = time.time()
    answer = second.run("查明天的", lambda _e: None)
    th.join(5)
    assert answer == "好，改查明天的。" and time.time() - t < 3
    note = str(st.agent.llm.calls[-1][-1]["content"])
    assert "查明天的" in note
    task = st.tasks.list(limit=5)[0]
    assert task["runs"] == 2
    assert not any(e["type"] == "tool.called" for e in st.tasks.events(task["task_id"]))


def test_voice_brain_interjection_continues_the_same_task(env):
    """她在做事时你插话：停下这个任务，你的话交给同一个任务（不是另起一个）。"""
    import threading
    st = env["state"]
    started = threading.Event()

    class SlowLLM(MockLLM):
        def chat(self, messages, tools=None):
            if not self.calls:
                started.set()
                time.sleep(3)
            return super().chat(messages, tools)

    st.agent.llm = SlowLLM([{"role": "assistant", "content": "", "tool_calls": [
                                {"id": "c1", "name": "web_search", "arguments": {"query": "天气"}}]},
                            {"role": "assistant", "content": "好的，不查了。", "tool_calls": []}])
    brain = env["app"].state.make_voice_brain()
    events: list[dict] = []
    out = {}
    th = threading.Thread(target=lambda: out.setdefault("a", brain.run("帮我查一下天气", events.append)))
    th.start()
    assert started.wait(5)
    t = time.time()
    brain.interject()
    th.join(5)
    assert time.time() - t < 1.5 and out["a"] == ""                     # 马上停下，不朗读
    first_done = [e for e in events if e["type"] == "done"][-1]
    assert first_done["interjected"] and first_done["ok"]               # 不算出错
    task_id = first_done["task_id"]

    answer = brain.run("算了不用了", events.append)
    assert answer == "好的，不查了。"
    last_call = st.agent.llm.calls[-1]
    note = last_call[-1]["content"]
    # 她还没回第一句就被接着说的话打断：两段都是他说的，前面那段也要照做（12-02 他的纠正被这样吞掉过）
    assert "【他接着说】" in note and "算了不用了" in note and "前面那段" in note
    assert "帮我查一下天气" in last_call[1]["content"]
    meta = st.tasks.meta(task_id)
    assert meta["status"] == "completed" and meta["runs"] == 2
    types = [e["type"] for e in st.tasks.events(task_id)]
    assert "task.stopped" in types and "task.interjected" in types
    hist = [m["content"] for m in st.agent.history]
    assert hist[-2] == "帮我查一下天气\n（中途插话：算了不用了）" and hist[-1] == "好的，不查了。"


def test_interjection_after_she_started_working_is_framed_as_an_aside(env):
    """她已经动手（查过一次）后他插话：还是“做这个任务时他插话”，按新意思接着做。"""
    import threading
    st = env["state"]
    second = threading.Event()

    class SlowSecond(MockLLM):
        def chat(self, messages, tools=None):
            if len(self.calls) == 1:
                second.set()
                time.sleep(3)
            return super().chat(messages, tools)

    st.agent.llm = SlowSecond([{"role": "assistant", "content": "", "tool_calls": [
                                   {"id": "c1", "name": "list_files", "arguments": {"path": "."}}]},
                               {"role": "assistant", "content": "看完了。", "tool_calls": []},
                               {"role": "assistant", "content": "好，换成看桌面。", "tool_calls": []}])
    brain = env["app"].state.make_voice_brain()
    th = threading.Thread(target=lambda: brain.run("看看这个文件夹里有什么", lambda _e: None))
    th.start()
    assert second.wait(5)
    brain.interject()
    th.join(5)
    assert brain.run("改成看桌面吧", lambda _e: None) == "好，换成看桌面。"
    note = next(str(c[-1].get("content")) for c in st.agent.llm.calls if "【他" in str(c[-1].get("content")))
    assert "【他插话】" in note and "改成看桌面吧" in note and "【他接着说】" not in note


def test_voice_brain_marks_what_was_not_heard(env):
    st = env["state"]
    st.agent.llm = MockLLM([{"role": "assistant", "content": LONG, "tool_calls": []}])
    brain = env["app"].state.make_voice_brain()
    brain.run("说三句话", lambda _e: None)
    brain.heard(LONG, "第一句话在这里说完。")
    last = st.agent.history[-1]["content"]
    assert last.startswith("第一句话在这里说完。") and "被他打断了" in last
    assert "第二句话也很长很长。第三句话是最后一句。" in last.split("没听到：")[1]
    brain.heard(LONG, "第一句话在这里说完。")                           # 同一段只改一次
    assert st.agent.history[-1]["content"] == last
    saved = (st.settings.data_dir / "session.json")
    assert not saved.exists() or "被他打断了" in saved.read_text(encoding="utf-8")


# ---------------------------------------------------------------- 启动器


def test_launcher_voice_install_is_optional(tmp_path, monkeypatch):
    sys.path.insert(0, str(ROOT))
    import launch

    req = tmp_path / "requirements-voice.txt"
    req.write_text("pipecat-ai==1.16.0\n", encoding="utf-8")
    stamp = tmp_path / "stamp"
    monkeypatch.setattr(launch, "VOICE_REQUIREMENTS", req)
    monkeypatch.setattr(launch, "VOICE_STAMP", stamp)
    calls = []
    monkeypatch.setattr(launch, "install_requirements", lambda py, r, what: calls.append(r) or False)
    launch.install_voice(Path("py"))
    assert calls == [req] and stamp.read_text(encoding="utf-8").startswith("failed:")
    launch.install_voice(Path("py"))          # 同一天失败过就不再反复尝试（不拖慢启动）
    assert len(calls) == 1
    stamp.unlink()
    monkeypatch.setattr(launch, "install_requirements", lambda py, r, what: calls.append(r) or True)
    launch.install_voice(Path("py"))
    assert len(calls) == 2 and not stamp.read_text(encoding="utf-8").startswith("failed:")
    launch.install_voice(Path("py"))
    assert len(calls) == 2


def test_launcher_notices_it_was_updated(tmp_path, monkeypatch):
    import launch

    assert launch.launcher_changed() is False
    monkeypatch.setattr(launch, "_SELF_DIGEST", "old-version")
    assert launch.launcher_changed() is True


# ---------------------------------------------------------------- 网页上安装语音组件


class _Proc:
    def __init__(self, cmd, lines, code):
        self.cmd, self.stdout, self._code = cmd, iter(lines), code

    def wait(self):
        return self._code


def _fake_pip(reports: list, install_codes: list, calls: list):
    """reports：每次演练返回的（退出码, 要装的包）；install_codes：每次真正安装的退出码。"""
    import json as _json
    import subprocess as sp

    def runner(cmd, **kw):
        calls.append(("dry", cmd))
        code, items = reports.pop(0)
        if code == 0:
            rp = Path(cmd[cmd.index("--report") + 1])
            rp.write_text(_json.dumps({"install": [{"metadata": {"name": n, "version": v}} for n, v in items]}),
                          encoding="utf-8")
        return sp.CompletedProcess(cmd, code, "", "" if code == 0 else "ERROR: Could not connect\n")

    def popen(cmd, **kw):
        calls.append(("install", cmd))
        return _Proc(cmd, ["Collecting pipecat-ai==1.16.0\n", "Successfully installed pipecat-ai\n"],
                     install_codes.pop(0))

    return runner, popen


def test_web_install_falls_back_to_mirror(monkeypatch, tmp_path):
    from yuandai import voice_install as vi

    req = tmp_path / "requirements-voice.txt"
    req.write_text("pipecat-ai==1.16.0\n", encoding="utf-8")
    monkeypatch.setattr(vi, "installed", lambda: {"installed": True, "missing": []})
    monkeypatch.setattr(vi, "mark_launcher_done", lambda r, marker=None: None)
    calls, logs = [], []
    runner, popen = _fake_pip([(1, []), (0, [("yd-not-installed-pkg", "1.0")])], [0], calls)
    ok, msg = vi.install(logs.append, req, runner=runner, popen=popen)
    assert ok and "装好了" in msg
    assert [k for k, _ in calls] == ["dry", "dry", "install"]
    assert "--index-url" not in calls[0][1] and "tuna" in " ".join(calls[2][1])   # 官方源不通 → 清华镜像
    assert any("自动换下一个来源" in x for x in logs) and "Successfully installed pipecat-ai" in logs


def test_web_install_refuses_to_upgrade_packages_in_use(monkeypatch, tmp_path):
    from yuandai import voice_install as vi

    req = tmp_path / "r.txt"
    req.write_text("x\n", encoding="utf-8")
    calls = []
    # pydantic 正被远黛使用（fastapi 已加载），演练结果要求升级它 → 不装，请用户重新双击启动
    runner, popen = _fake_pip([(0, [("pipecat-ai", "1.16.0"), ("pydantic", "99.0")])], [], calls)
    ok, msg = vi.install(lambda _l: None, req, runner=runner, popen=popen)
    assert not ok and "pydantic" in msg and "双击“启动远黛”" in msg
    assert [k for k, _ in calls] == ["dry"]


def test_web_install_reports_total_failure(monkeypatch, tmp_path):
    from yuandai import voice_install as vi

    req = tmp_path / "r.txt"
    req.write_text("x\n", encoding="utf-8")
    calls = []
    runner, popen = _fake_pip([(0, [("a", "1")]), (0, [("a", "1")]), (0, [("a", "1")])], [1, 1, 1], calls)
    ok, msg = vi.install(lambda _l: None, req, runner=runner, popen=popen)
    assert not ok and "都没装成" in msg and len(calls) == 6


def test_web_install_endpoint_streams_progress(env, monkeypatch):
    from yuandai import voice_install as vi

    def fake_install(log):
        log("正在检查需要下载哪些组件（来源：官方源 PyPI）……")
        return True, "语音组件装好了"

    monkeypatch.setattr(vi, "install", fake_install)
    r = env["client"].post("/api/voice/install")
    events = [json.loads(line[6:]) for line in r.text.splitlines() if line.startswith("data: ")]
    assert events[0] == {"type": "log", "line": "正在检查需要下载哪些组件（来源：官方源 PyPI）……"}
    assert events[-1] == {"type": "done", "ok": True, "message": "语音组件装好了"}


# ---------------------------------------------------------------- #98：挑声音、用自己找的声音、语音也照样先想

def _clone_api(seen: dict):
    def api(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if request.headers.get("authorization") != "Bearer sk-voice-1234":
            return httpx.Response(401, text="bad key")
        if path.endswith("/audio/transcriptions"):
            assert b"RIFF" in request.content and b"SenseVoiceSmall" in request.content
            seen["stt"] = seen.get("stt", 0) + 1
            return httpx.Response(200, json={"text": "<|zh|><|HAPPY|>今天天气真好，我们出去走走吧。"})
        if path.endswith("/uploads/audio/voice"):
            body = json.loads(request.content)
            seen["upload"] = body
            if seen.get("deny"):
                return httpx.Response(403, json={"message": "请先完成实名认证"})
            assert body["model"] == "FunAudioLLM/CosyVoice2-0.5B" and body["audio"].startswith("data:audio/wav;base64,")
            return httpx.Response(200, json={"uri": "speech:yuandai-1:abc:def"})
        if path.endswith("/audio/voice/deletions"):
            seen["deleted"] = json.loads(request.content)["uri"]
            return httpx.Response(200, json={})
        if path.endswith("/audio/speech"):
            seen.setdefault("spoke", []).append(json.loads(request.content))
            return httpx.Response(200, content=b"\x01\x00" * 2400)
        return httpx.Response(404)
    return api


def _clone_env(tmp_path, seen):
    work = tmp_path / "work"
    work.mkdir()
    cfg = tmp_path / "config.yaml"
    cfg.write_text(f"working_dir: {work}\ndata_dir: {tmp_path / 'data'}\n", encoding="utf-8")
    (tmp_path / ".env").write_text("SILICONFLOW_API_KEY=sk-voice-1234\n", encoding="utf-8")
    state = AppState(config_path=cfg, env_path=tmp_path / ".env",
                     local_path=tmp_path / "data" / "settings.local.yaml", environ={})
    app = create_app(state, voice_transport=httpx.MockTransport(_clone_api(seen)))
    return TestClient(app, base_url="http://127.0.0.1:8765")


def _audio_data_url(seconds: float) -> str:
    import base64
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(16000)
        w.writeframes(b"\x10\x00\xf0\xff" * int(8000 * seconds))
    return "data:audio/wav;base64," + base64.b64encode(buf.getvalue()).decode()


def test_voice_gallery_lists_notes_and_custom_voices():
    s = vc.VoiceSettings.from_local({"voice": {"custom_voices": [{"id": "speech:a:b", "name": "温柔的"}, {"x": 1}]}})
    v = vc.voices_for(s)
    assert v["siliconflow"][-1] == {"id": "speech:a:b", "name": "温柔的", "custom": True}
    assert len(v["edge"]) >= 10 and "以服务商为准" in vc.TTS_NOTES["siliconflow"] and vc.SAMPLE_LINE
    assert "远程" in vc.TTS_NOTES["local"] and "发送" in vc.TTS_NOTES["local"]
    assert "联网" in vc.TTS_NOTES["edge"]
    assert s.to_local()["custom_voices"] == [{"id": "speech:a:b", "name": "温柔的"}]


@needs_voice
def test_pick_a_voice_preview_use_clone_and_delete(tmp_path):
    seen: dict = {}
    c = _clone_env(tmp_path, seen)
    # 试听列表里别的声音：用那个声音说一句像她平时说的话，设置不变
    r = c.post("/api/voice/preview", json={"tts": "siliconflow", "voice": "FunAudioLLM/CosyVoice2-0.5B:claire"})
    assert r.status_code == 200 and r.content[:4] == b"RIFF"
    assert seen["spoke"][-1]["voice"] == "FunAudioLLM/CosyVoice2-0.5B:claire" and seen["spoke"][-1]["input"] == vc.SAMPLE_LINE
    assert c.get("/api/voice").json()["settings"]["tts"] == "local"
    assert c.post("/api/voice/preview", json={"tts": "siliconflow", "voice": "nope"}).status_code == 400
    # 用这个
    r = c.post("/api/voice/use", json={"tts": "siliconflow", "voice": "FunAudioLLM/CosyVoice2-0.5B:claire"}).json()
    assert r["voice"]["settings"]["tts"] == "siliconflow" and r["voice"]["voice_now"] == "FunAudioLLM/CosyVoice2-0.5B:claire"
    # 用自己找的声音：太短的不要
    r = c.post("/api/voice/clone", json={"audio": _audio_data_url(1.0)})
    assert r.status_code == 400 and "太短" in r.json()["detail"]
    # 没写说的是什么：听写；太长：只留前 25 秒（重新听写，写的字对得上）
    r = c.post("/api/voice/clone", json={"audio": _audio_data_url(40.0), "name": "温柔的", "text": "随便写的"})
    assert r.status_code == 200, r.text
    d = r.json()
    assert d["id"] == "speech:yuandai-1:abc:def" and d["cut"] and d["secs"] == 25.0 and seen["stt"] == 1
    assert seen["upload"]["text"] == "今天天气真好，我们出去走走吧。"
    mine = [v for v in d["voice"]["voices"]["siliconflow"] if v.get("custom")]
    assert mine == [{"id": "speech:yuandai-1:abc:def", "name": "温柔的", "custom": True}]
    # 保存别的语音设置时，做好的声音不会丢
    c.post("/api/voice/settings", json={"stt": "siliconflow", "tts": "siliconflow",
                                        "tts_voice": "speech:yuandai-1:abc:def"})
    info = c.get("/api/voice").json()
    assert info["voice_now"] == "speech:yuandai-1:abc:def" and any(v.get("custom") for v in info["voices"]["siliconflow"])
    assert c.post("/api/voice/preview", json={"tts": "siliconflow", "voice": "speech:yuandai-1:abc:def"}).status_code == 200
    # 删掉正在用的：换回默认声音，硅基流动那边也删
    r = c.post("/api/voice/clone/delete", json={"tts": "siliconflow", "voice": "speech:yuandai-1:abc:def"}).json()
    assert seen["deleted"] == "speech:yuandai-1:abc:def"
    assert r["voice"]["voice_now"] == "FunAudioLLM/CosyVoice2-0.5B:anna" and r["voice"]["settings"]["custom_voices"] == []
    # 没实名认证：说清楚去哪里认证
    seen["deny"] = True
    r = c.post("/api/voice/clone", json={"audio": _audio_data_url(10.0), "text": "今天天气真好"})
    assert r.status_code == 400 and "实名认证" in r.json()["detail"]
    assert seen["upload"]["text"] == "今天天气真好"                     # 他写了、没截短：不用听写


def test_voice_turns_think_like_typed_ones(tmp_path):
    """语音只是说话的方式：要动脑的问题，打电话时也先想（以前语音一律不想）。"""
    from yuandai.agent import Plan
    from yuandai.config import Settings

    agent = Agent(Settings(data_dir=tmp_path / "data", working_dir=tmp_path), MockLLM([]))
    agent._plan, agent._escalated, agent.speak_while_writing = Plan(), False, True
    hard = [{"role": "user", "content": "这两个方案哪个好，帮我分析一下优缺点（电话里说的）"}]
    easy = [{"role": "user", "content": "你在干嘛呀（电话里说的）"}]
    assert agent._wants_thinking(hard) == "chat" and agent._wants_thinking(easy) is False


# ---------------------------------------------------------------- 本机语音识别（#99）


def test_local_stt_is_the_default_and_old_cloud_default_moves_over():
    assert vc.VoiceSettings().stt == "local" and vc.STT_PROVIDERS[0]["id"] == "local"
    # 以前默认的硅基流动（没换过）→ 换成本机识别；存过一次（stt_v 2）以后他再选云端就不动
    assert vc.VoiceSettings.from_local({"voice": {"stt": "siliconflow"}}).stt == "local"
    assert vc.VoiceSettings.from_local({"voice": {"stt": "groq"}}).stt == "groq"
    s = vc.VoiceSettings(stt="siliconflow")
    assert vc.VoiceSettings.from_local({"voice": s.to_local()}).stt == "siliconflow"


def test_local_stt_resolve_ready_fallback_and_problems():
    s = vc.VoiceSettings()
    ok = vc.resolve(s, {}, {"ready": True, "dir": "/x/voice/sensevoice"})
    assert ok["stt"]["id"] == "local" and ok["stt"]["dir"] == "/x/voice/sensevoice" and vc.problems(ok) == []
    # 还没准备好、也没有云端的 Key：说清楚怎么办
    r = vc.resolve(s, {}, {"ready": False, "running": True, "progress": "下载 40%"})
    assert r["stt"]["id"] == "local" and "下载 40%" in vc.problems(r)[0] and "准备本机识别" in vc.problems(r)[0]
    assert "240 MB" in vc.problems(vc.resolve(s, {}))[0]
    # 有硅基流动的 Key：准备好之前先用云端顶着
    r = vc.resolve(s, {"SILICONFLOW_API_KEY": "sk"}, {"ready": False})
    assert r["stt"]["id"] == "siliconflow" and r["stt"]["instead_of"] == "local" and vc.problems(r) == []
    assert r["stt"]["model"] == "FunAudioLLM/SenseVoiceSmall"
    info = vc.public_info(s, {"SILICONFLOW_API_KEY": "sk"}, lambda value: "***" if value else "", {"ready": False})
    assert "云端" in info["stt_now"] and "本机" not in info["stt_now"]


def _wav(seconds=0.5, rate=16000, channels=1):
    import io
    import wave
    b = io.BytesIO()
    with wave.open(b, "wb") as w:
        w.setnchannels(channels)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(b"\x00\x10" * int(seconds * rate) * channels)
    return b.getvalue()


class _FakeRec:
    """假的 sherpa-onnx 识别器：记下收到的采样，回一句带 SenseVoice 标记的话。"""
    made: list = []

    def __init__(self, **kw):
        self.kw, self.got = kw, []
        _FakeRec.made.append(self)

    def create_stream(self):
        rec = self

        class S:
            result = type("R", (), {"text": ""})()

            def accept_waveform(self, rate, samples):
                rec.got.append((rate, len(samples), float(samples.max())))
                self.result.text = "<|zh|><|NEUTRAL|>今天天气怎么样？"
        return S()

    def decode_stream(self, s):
        pass


def test_local_stt_transcribe_loads_once_and_reads_wav(tmp_path):
    from yuandai import local_stt
    _FakeRec.made = []
    local_stt._rec.clear()
    assert local_stt.transcribe(tmp_path, _wav(), factory=_FakeRec) == "<|zh|><|NEUTRAL|>今天天气怎么样？"
    local_stt.transcribe(tmp_path, _wav(rate=48000, channels=2), factory=_FakeRec)
    assert len(_FakeRec.made) == 1                                  # 只加载一次
    rec = _FakeRec.made[0]
    assert Path(rec.kw["model"]).as_posix().endswith("sensevoice/model.int8.onnx") and rec.kw["use_itn"] is True
    assert rec.got[0][:2] == (16000, 8000) and 0.12 < rec.got[0][2] < 0.13
    assert rec.got[1][:2] == (48000, 24000)                          # 双声道取平均，采样率交给 sherpa-onnx
    assert local_stt.transcribe(tmp_path, _wav(seconds=0), factory=_FakeRec) == ""
    local_stt._rec.clear()


def test_local_stt_prepare_installs_downloads_and_reports(tmp_path, monkeypatch):
    from yuandai import local_stt
    from yuandai import net as netmod
    got, installs = [], []
    monkeypatch.setattr(local_stt, "available", lambda: bool(installs))

    def fake_install(say, requirements, label, check, done, marker):
        installs.append(requirements.read_text(encoding="utf-8"))
        return True, done

    def fake_download(sources, target, size, sha256, transport, name, progress):
        got.append((target.name, [s.label for s in sources], size, sha256))
        progress(f"{name} 50%")
        target.write_bytes(b"x" * size)
        return sources[0].label

    monkeypatch.setattr(netmod, "download", fake_download)
    st = local_stt.status(tmp_path)
    assert not st["ready"] and not st["installed"] and st["size_mb"] == 240
    local_stt._prepare(tmp_path, installer=fake_install)
    assert installs == [local_stt.PACKAGE + "\n"]
    assert [g[0] for g in got] == ["model.int8.onnx", "tokens.txt"] and got[0][3] and got[0][1][0] == "HF 国内镜像"
    assert local_stt.status(tmp_path)["ready"] and local_stt.model_dir(tmp_path) == tmp_path / "voice" / "sensevoice"


def test_local_stt_prepare_error_is_told(tmp_path, monkeypatch):
    from yuandai import local_stt
    from yuandai import net as netmod

    def boom(*a, **k):
        raise netmod.DownloadError("哪个地址都下不下来")
    monkeypatch.setattr(local_stt, "available", lambda: True)
    monkeypatch.setattr(netmod, "download", boom)
    from yuandai import checkup
    seen = []
    monkeypatch.setattr(checkup, "mark", lambda run, cap, outcome, why="", **d: seen.append((cap, outcome, d.get("which"))))
    local_stt.real_prepare(tmp_path, wait=True)           # conftest 把 prepare 换成了假的：这里用真的
    st = local_stt.status(tmp_path)
    assert not st["running"] and "哪个地址都下不下来" in st["error"] and "本机语音识别没准备好" in st["error"]
    assert seen == [("voice_prepare", "failed", "stt")]            # 运行账本第二批
    local_stt._job.update(error="")


@needs_voice
def test_voice_call_uses_local_stt(tmp_path):
    import asyncio

    from yuandai import local_stt
    from yuandai.voice_pipeline import LocalSTT, OpenAICompatSTT, make_stt
    local_stt._rec.clear()
    _FakeRec.made = []
    d = tmp_path / "voice" / "sensevoice"
    stt = make_stt({"id": "local", "dir": str(d)}, lambda ev: None, factory=_FakeRec)
    assert isinstance(stt, LocalSTT)
    text = asyncio.run(stt.transcribe(_wav()))
    assert text == "今天天气怎么样？"                                  # 标记去掉了
    assert len(_FakeRec.made) == 1                                  # 预热和识别用的是同一个
    cloud = make_stt({"id": "siliconflow", "base_url": "https://x/v1", "model": "m", "api_key": "", "extra": {}},
                     lambda ev: None)
    assert type(cloud) is OpenAICompatSTT
    local_stt._rec.clear()


def test_voice_api_local_stt_status_and_prepare(env):
    c = env["client"]
    info = c.get("/api/voice").json()
    assert info["local_stt"]["size_mb"] == 240 and info["local_stt"]["ready"] is False
    assert "dir" not in info["local_stt"]
    r = c.post("/api/voice/local-stt").json()
    assert r["ok"] and env["prepared"] == [str(env["tmp"] / "data")]
    # 有云端 Key 时：本机还没好也能打电话（先用云端），没有问题要解决
    r = c.post("/api/voice/settings", json={"stt": "local", "stt_key": "", "tts": "edge"}).json()
    assert len(env["prepared"]) == 2 or not vc.installed()["installed"]
    c.post("/api/voice/settings", json={"stt": "siliconflow", "stt_key": "sk-1234", "tts": "edge"})
    v = c.post("/api/voice/settings", json={"stt": "local", "tts": "edge"}).json()["voice"]
    assert v["problems"] == [] and v["stt_now"].startswith("硅基流动")


# ---------------------------------------------------------------- 本机朗读（#100）


def test_local_tts_endpoints_prepare_and_reserve(env):
    from conftest import TTS_PREPARED
    c, st = env["client"], env["state"]
    assert st.tts is not None and st.brain.voice_reserve == st.tts_reserve
    assert st.tts_want() == "voxcpm2" and st.tts_reserve() == 0          # 默认就是本机朗读；还没下：不让显存
    before = len(TTS_PREPARED)
    r = c.post("/api/voice/local-tts")
    if not HAS_VOICE:
        assert r.status_code == 409 and "语音组件" in r.json()["detail"]      # 要先装语音组件
        return
    assert len(TTS_PREPARED) == before + 1 and "local_tts" in r.json()["voice"]
    r = c.post("/api/voice/preview", json={"tts": "local", "voice": "voxcpm2:su"})
    assert r.status_code == 409 and "准备本机朗读" in r.json()["detail"]
    # 预设不再列出来（12-03）：羞羞、悄悄选不了，只有默认的那个（他还没做过自己的声音时）
    assert c.post("/api/voice/use", json={"tts": "local", "voice": "voxcpm2:whisper"}).status_code == 400
    r = c.post("/api/voice/use", json={"tts": "local", "voice": "voxcpm2:su"}).json()
    assert r["voice"]["settings"]["tts_voice"] == "voxcpm2:su" and r["voice"]["voice_now"] == "voxcpm2:su"
    assert len(TTS_PREPARED) == before + 2                                 # 选了本机朗读、还没下：开始准备
    assert st.tts_want() == "voxcpm2"
    c.post("/api/voice/use", json={"tts": "edge", "voice": "zh-CN-XiaoyiNeural"})
    assert st.tts_want() == "" and st.tts_reserve() == 0
    assert c.post("/api/voice/use", json={"tts": "local", "voice": "nope:x"}).status_code == 400


@needs_voice
def test_local_tts_preview_starts_the_model_and_speaks(env):
    import numpy as np

    from yuandai import local_tts as lt
    c, st = env["client"], env["state"]
    t = st.tts
    for part in ("model", "mmproj"):
        p = t.path("voxcpm2", part)
        write_sparse_bytes(p, b"", lt.MODELS["voxcpm2"][part][1])
    (t.root / "voices").mkdir(parents=True, exist_ok=True)
    for v, *_ in lt.VOICES:
        t.ref_path(v).write_bytes(lt.make_wav(b"\x00\x01" * 24000, 24000))
    eng = env["tmp"] / "data" / "brain" / "engine" / "b12844"
    eng.mkdir(parents=True, exist_ok=True)
    from yuandai import local_brain as lb
    (eng / lb.exe_name()).write_text("x", encoding="utf-8")
    t.engine = lambda: eng / lb.exe_name()
    started, seen = [], []

    class Proc:
        pid, code = 99, None

        def poll(self):
            return self.code

        def terminate(self):
            self.code = 0

        def wait(self, timeout=None):
            return 0

    t.popen = lambda cmd, **kw: started.append(cmd) or Proc()

    def handler(req):
        if req.url.path == "/health":
            return httpx.Response(200, json={"status": "ok"})
        seen.append(json.loads(req.content))
        return httpx.Response(200, content=(np.ones(24000, dtype=np.int16) * 500).tobytes(),
                              headers={"content-type": "audio/pcm;rate=24000;encoding=signed-int;bits=16"})
    t.transport = httpx.MockTransport(handler)
    app_transport = httpx.MockTransport(handler)
    import yuandai.voice_pipeline as vp
    real = vp.make_tts
    vp.make_tts = lambda tts, report, transport=None, call=False: real(tts, report, transport=app_transport, call=call)
    try:
        r = c.post("/api/voice/preview", json={"tts": "local", "voice": "voxcpm2:su"})
    finally:
        vp.make_tts = real
    assert r.status_code == 200, r.text
    assert r.content[:4] == b"RIFF" and started and t.ready("voxcpm2")
    assert seen[-1]["input"] == f"({lt.PRESET_STYLES['su']})" + vc.SAMPLE_LINE and seen[-1]["flow_steps"] == lt.steps_for(lt.DEFAULT_QUALITY)
    assert t.target() == "voxcpm2"                                         # 试听完先开着一会儿（再听别的不用重新加载）
    assert c.get("/api/voice").json()["settings"]["tts"] == "local"


# ---------------------------------------------------------------- 边说边认（本机识别）：认出字才打断她


def test_worth_hearing_echo_and_backchannels():
    pytest.importorskip("pipecat")
    from yuandai import voice_pipeline as vp
    hers = "第一句话在这里说完。第二句话也很长很长。"
    assert vp.worth_hearing("等一下", hers) and vp.worth_hearing("不是这个", hers) and vp.worth_hearing("停", hers)
    for t in ("", "嗯", "嗯嗯。", "对", "对对对", "好的", "哈哈", "我"):
        assert not vp.worth_hearing(t, hers), t                      # 杂音、附和、一个字：她接着说
    assert not vp.worth_hearing("第二句话也很长", hers)               # 她自己的回声
    assert not vp.worth_hearing("二句话也很常很长", hers)             # 认得不太准的回声也算
    assert vp.worth_hearing("好", hers, talking=False) and vp.worth_hearing("嗯", "", talking=False)  # 她刚说完：“好”就是回答
    assert not vp.worth_hearing("第二句话也很长", hers, talking=False)
    her = vp.HerWords()
    her.add("你好。")
    her.add("今天怎么样？")
    assert her.recent() == "你好。今天怎么样？"


def test_hear_words_start_strategy():
    pytest.importorskip("pipecat")
    from pipecat.frames.frames import (BotStartedSpeakingFrame, BotStoppedSpeakingFrame, InterimTranscriptionFrame,
                                       TranscriptionFrame, VADUserStartedSpeakingFrame)

    from yuandai import voice_pipeline as vp
    her = vp.HerWords()
    her.add("我们今天去公园吧。")
    st = vp.HearWordsStart(her)
    got = []

    async def started(**_kw):
        got.append("start")

    async def reset():
        got.append("reset")

    st.report_user_turn_started, st.trigger_reset_aggregation = started, reset

    def interim(t):
        return InterimTranscriptionFrame(t, "", "now")

    async def go():
        await st.process_frame(VADUserStartedSpeakingFrame())
        assert got == ["start"]                                    # 她没在说话：听到人声就算
        got.clear()
        await st.process_frame(BotStartedSpeakingFrame())
        await st.process_frame(VADUserStartedSpeakingFrame())
        await st.process_frame(interim("嗯"))
        await st.process_frame(interim("今天去公园"))               # 回声
        await st.process_frame(TranscriptionFrame("对对", "", "now"))
        assert got == ["reset"]                                    # 都不打断她；附和那段字扔掉
        await st.process_frame(interim("等一下"))
        assert got == ["reset", "start"]
        got.clear()
        await st.handle_user_turn_started()
        await st.process_frame(TranscriptionFrame("好", "", "now"))
        assert got == []                                           # 已经在听你说了：不扔你的话
        await st.handle_user_turn_stopped()
        await st.process_frame(BotStoppedSpeakingFrame())
        await st.process_frame(VADUserStartedSpeakingFrame())
        assert got == []                                           # 刚说完，回声还没散：先不算
        await st.process_frame(TranscriptionFrame("嗯", "", "now"))
        assert got == ["start"]                                    # “嗯”可能是在回答她

    asyncio.run(go())
    strat = vp.turn_strategies(words=True, her_words=her)
    assert isinstance(strat.start[0], vp.HearWordsStart)
    assert vp.turn_strategies().start is None or not any(isinstance(x, vp.HearWordsStart)
                                                         for x in vp.turn_strategies().start)


def test_local_stt_shows_words_while_you_speak(tmp_path):
    pytest.importorskip("pipecat")
    from pipecat.frames.frames import InterimTranscriptionFrame

    from yuandai import local_stt
    from yuandai import voice_pipeline as vp
    d = tmp_path / "voice" / "sensevoice"
    said = iter(["", "今天", "今天天气", "今天天气", "今天天气怎么样"])
    rec = _ScriptRec(lambda: next(said, "今天天气怎么样"))
    local_stt._rec[str(d)] = rec
    events, pushed = [], []
    stt = vp.make_stt({"id": "local", "dir": str(d)}, events.append)
    stt._sample_rate = 16000
    stt._speech_buffer.set_sample_rate(16000)

    async def push(frame, direction=None):
        pushed.append(frame)

    stt.push_frame = push

    async def go():
        await stt._handle_user_started_speaking(None)
        for _ in range(12):                                         # 说 1.2 秒，每 0.1 秒来一块声音
            stt._speech_buffer.append(b"\x10\x00" * 1600)
            await asyncio.sleep(0.1)
        stt._stop_interim()
        n = stt.interims
        await asyncio.sleep(0.6)
        assert stt.interims == n                                     # 停下来就不再认半截的

    asyncio.run(go())
    local_stt._rec.pop(str(d), None)
    texts = [f.text for f in pushed if isinstance(f, InterimTranscriptionFrame)]
    assert texts and texts == sorted(set(texts), key=texts.index)    # 没认出字、和上次一样的不发
    assert texts[0] == "今天" and stt.interims >= 2
    assert [e for e in events if e["type"] == "voice_heard"][0] == {"type": "voice_heard", "text": "今天", "final": False}
    assert rec.calls == sorted(rec.calls) and rec.calls[0] >= vp.INTERIM_MIN_SECS   # 每次从头认，越认越长


@needs_voice
def test_local_streaming_barge_in_stops_her_on_words():
    if _ready_wav() is None:
        pytest.skip("找不到测试录音")
    brain, asked, heard = _brain([LONG, "好，你说。"])
    # 这里要的是“她正说第二句时你插话”：等她播完第一句再往第二句里推 0.35 秒。
    # 说话检测要 1 秒多才判定“他在说”，句子放长到 3 秒，插话才落在第二句中间（1 秒的句子必然晚一整句）。
    events, played = _talk([], brain, after_played=1, total=16, sentence_secs=3,
                           local=lambda t: "等一下" if _talk.second else "现在几点了")
    assert asked == ["现在几点了", "等一下"]
    cut = [i for i, e in enumerate(events) if e.get("type") == "voice_cut"]
    heard_words = [i for i, e in enumerate(events) if e.get("type") == "voice_heard" and e["text"] == "等一下"]
    assert cut and heard_words
    assert not events[heard_words[0]]["final"] and heard_words[0] < cut[0]   # 边说边认出“等一下”就停下了，不等你说完
    assert heard and heard[0][1] == "第一句话在这里说完。"
    assert "好，你说。" in played


@needs_voice
@pytest.mark.parametrize("words", ["对对", "第二句话也很长很长", ""])
def test_local_streaming_backchannel_echo_or_cough_does_not_stop_her(words):
    """她说话时你说“对对”（附和）、麦克风听到她自己的声音（回声）、咳嗽（认不出字）：她不停，一口气说完。"""
    if _ready_wav() is None:
        pytest.skip("找不到测试录音")
    brain, asked, heard = _brain([LONG])
    events, played = _talk([], brain, second_at=4.0, total=20, second_times=2, sentence_secs=3,
                           local=lambda t: words if _talk.second else "现在几点了")
    assert asked == ["现在几点了"]
    assert played[:3] == ["第一句话在这里说完。", "第二句话也很长很长。", "第三句话是最后一句。"]   # 没有“嗯，我接着说”
    assert not any(e.get("type") == "voice_cut" for e in events)
    assert heard == []


# ---------------------------------------------------------------- 用一句话描述做她的声音（#105）


@needs_voice
def test_design_voice_from_words_then_pick_and_delete(env, monkeypatch):
    from yuandai import local_tts as lt
    c, st = env["client"], env["state"]
    t = st.tts
    r = c.post("/api/voice/design", json={"desc": "清甜的年轻女生"})
    assert r.status_code == 409 and "准备本机朗读" in r.json()["detail"]        # 还没下 VoxCPM2
    assert c.post("/api/voice/design", json={"desc": " （） "}).status_code == 400
    made, calls = [], []

    def fake_design_many(desc, todo, line="", style="", progress=None):
        calls.append((desc, line, style, len(todo)))
        (t.root / "voices").mkdir(parents=True, exist_ok=True)
        for i, (seed, vid) in enumerate(todo):
            progress(i + 1, len(todo))
            made.append((desc, seed, vid))
            t.ref_path(vid).write_bytes(lt.make_wav(b"\x00\x01" * 24000, 24000))
        return [v for _s, v in todo]
    monkeypatch.setattr(t, "downloaded", lambda m: True)
    monkeypatch.setattr(t, "design_many", fake_design_many)
    r = c.post("/api/voice/design", json={"desc": "二十出头、声音清甜（有点慵懒）", "name": "慵懒", "count": 1,
                                          "line": "嗯～人家等你好久了嘛，过来抱抱我", "style": ""})
    assert r.status_code == 200, r.text
    for _ in range(50):
        info = c.get("/api/voice").json()
        if not info["design"]["running"]:
            break
        time.sleep(0.05)
    assert info["design"]["error"] == "" and made and made[0][0] == "二十出头、声音清甜 有点慵懒"
    # 念的话照他写的；语气没填就用描述（每句话都带）
    assert calls[0][1:] == ("嗯～人家等你好久了嘛，过来抱抱我", "二十出头、声音清甜 有点慵懒", 1)
    vid = made[0][2]
    assert lt.is_designed(vid) and info["design"]["done"] == f"voxcpm2:{vid}"
    local = info["voices"]["local"]
    # 做好的排最前面（只出现一次，2026-12-01 起只有 VoxCPM2），标着是他做的
    assert [v["id"] for v in local] == [f"voxcpm2:{vid}"]          # 预设不再列出来（12-03），只有他做的
    assert local[0]["designed"] and local[0]["name"] == "慵懒" and "清甜" in local[0]["desc"]
    assert local[0]["style"] == "二十出头、声音清甜 有点慵懒"
    assert info["settings"]["local_voices"][0]["name"] == "慵懒"
    # 他写的念的话：列表里看得见；▶ 试听念的就是这句（以前一律念 SAMPLE_LINE，听不出用没用上）；参考录音能原样放
    assert local[0]["line"] == "嗯～人家等你好久了嘛，过来抱抱我"
    from yuandai import voice_pipeline
    said = []

    async def fake_preview(tts, text, transport=None):
        said.append(text)
        return lt.make_wav(b"\x00\x01" * 100, 24000)
    monkeypatch.setattr(voice_pipeline, "preview_tts", fake_preview)
    monkeypatch.setattr(t, "start", lambda m: True)
    monkeypatch.setattr(t, "borrow", lambda m, sec=0: None)
    monkeypatch.setattr(t, "voice_ready", lambda v: (True, ""))
    monkeypatch.setattr(t, "ready", lambda m: True)
    r = c.post("/api/voice/preview", json={"tts": "local", "voice": f"voxcpm2:{vid}"})
    assert r.status_code == 200, r.text
    assert said == ["嗯～人家等你好久了嘛，过来抱抱我"]
    r = c.post("/api/voice/preview", json={"tts": "local", "voice": f"voxcpm2:{vid}", "text": "随便一句"})
    assert said[-1] == "随便一句"                                       # 指定了要念的话就念指定的
    r = c.get(f"/api/voice/design/ref/{vid}")
    assert r.status_code == 200 and r.content[:4] == b"RIFF"
    assert c.get("/api/voice/design/ref/my-000000").status_code == 404
    assert c.get("/api/voice/design/ref/..%2Fsecret").status_code == 404
    r = c.post("/api/voice/use", json={"tts": "local", "voice": f"voxcpm2:{vid}"}).json()
    assert r["voice"]["settings"]["tts_voice"] == f"voxcpm2:{vid}" and r["voice"]["voice_now"] == f"voxcpm2:{vid}"
    assert t.has_ref(vid) and t.voice_ready(f"voxcpm2:{vid}")[1] != "这个声音的参考录音找不到了，删掉重新做一个吧"
    # 保存别的设置不会把他做的声音弄丢；念得多细存得住，乱写的不认
    v = c.post("/api/voice/settings", json={"stt": "local", "tts": "local", "tts_voice": f"voxcpm2:{vid}",
                                            "tts_quality": "best"}).json()["voice"]
    assert v["settings"]["local_voices"] and v["voice_now"] == f"voxcpm2:{vid}" and v["settings"]["tts_quality"] == "best"
    v = c.post("/api/voice/settings", json={"stt": "local", "tts": "local", "tts_voice": f"voxcpm2:{vid}",
                                            "tts_quality": "乱写"}).json()["voice"]
    assert v["settings"]["tts_quality"] == "best"
    # 改名（他要的）：列表、设置里都改；空名字、别人的声音不行
    r = c.post("/api/voice/rename", json={"tts": "local", "voice": f"voxcpm2:{vid}", "name": "  耳边  小声 "})
    assert r.status_code == 200 and r.json()["voice"]["voices"]["local"][0]["name"] == "耳边 小声"
    assert r.json()["voice"]["settings"]["local_voices"][0]["name"] == "耳边 小声"
    assert c.post("/api/voice/rename", json={"tts": "local", "voice": f"voxcpm2:{vid}", "name": "  "}).status_code == 400
    assert c.post("/api/voice/rename", json={"tts": "local", "voice": "voxcpm2:whisper", "name": "x"}).status_code == 404
    assert c.post("/api/voice/rename", json={"tts": "edge", "voice": "zh-CN-XiaoyiNeural", "name": "x"}).status_code == 404
    # 删掉：整个声音删掉，正在用的换回默认（悄悄）
    r = c.post("/api/voice/design/delete", json={"tts": "local", "voice": f"voxcpm2:{vid}"}).json()["voice"]
    assert not r["settings"]["local_voices"] and not any(x.get("designed") for x in r["voices"]["local"])
    assert r["settings"]["tts_voice"] == "" and r["voice_now"] == lt.DEFAULT_VOICE == "voxcpm2:su"
    assert not t.has_ref(vid)
    assert c.post("/api/voice/design/delete", json={"tts": "local", "voice": f"voxcpm2:{vid}"}).status_code == 404
    # 默认一次做三个：名字带编号，都排在最前面；不要语气就不带
    calls.clear()
    r = c.post("/api/voice/design", json={"desc": "刚睡醒的女生，懒洋洋的", "name": "懒", "use_style": False})
    assert r.status_code == 200
    for _ in range(50):
        info = c.get("/api/voice").json()
        if not info["design"]["running"]:
            break
        time.sleep(0.05)
    assert calls[-1][1:] == (lt.REF_TEXT, "", lt.DESIGN_COUNT) and info["design"]["made"] == 3
    assert info["design"]["note"] == "" and info["voices"]["local"][0]["line"] == ""      # 没写：默认那句，不显示
    assert [v["name"] for v in info["settings"]["local_voices"]] == ["懒 1", "懒 2", "懒 3"]
    assert [v["name"] for v in info["voices"]["local"][:3]] == ["懒 3", "懒 2", "懒 1"]
    # 写了但太短：用默认那句，并且告诉他
    r = c.post("/api/voice/design", json={"desc": "刚睡醒的女生", "line": "嗯～（撒娇）", "count": 1})
    assert r.status_code == 200
    for _ in range(50):
        info = c.get("/api/voice").json()
        if not info["design"]["running"]:
            break
        time.sleep(0.05)
    assert calls[-1][1] == lt.REF_TEXT and "太短" in info["design"]["note"]


def test_turn_wait_saved_from_settings(env):
    c = env["client"]
    v = c.get("/api/voice").json()
    assert v["settings"]["turn_wait"] == "normal" and [w["id"] for w in v["turn_waits"]] == ["quick", "normal", "patient"]
    v = c.post("/api/voice/settings", json={"stt": "local", "tts": "edge", "turn_wait": "patient"}).json()["voice"]
    assert v["settings"]["turn_wait"] == "patient"
    v = c.post("/api/voice/settings", json={"stt": "local", "tts": "edge"}).json()["voice"]   # 不传 = 不改
    assert v["settings"]["turn_wait"] == "patient"


@needs_voice
def test_reply_repeated_after_tools_is_not_spoken_twice():
    """12-01：她做事前说了一遍回答（开场白），做完又把同一段写一遍：说过的不再说，只说新的部分。"""
    if _ready_wav() is None:
        pytest.skip("找不到测试录音")

    def run(emit):
        emit({"type": "answer_delta", "text": "好呀，我记住了。"})
        emit({"type": "answer_stream_end", "final": False, "ok": True})
        emit({"type": "tool_call", "name": "remember", "arguments": {}})
        emit({"type": "tool_result", "name": "remember", "content": "ok"})
        return "好呀，我记住了。下次提醒你。"         # 用过工具的回答不边写边说：做完一次说

    brain, asked, heard = _brain([run])
    events, played = _talk(["记一下明天开会"], brain, second_at=99, total=6)
    assert "".join(played).count("我记住了") == 1
    assert "下次提醒你。" in played


def test_unsaid_rest_and_speakable_drop_program_notes():
    pytest.importorskip("pipecat")
    from yuandai.voice_pipeline import speakable, unsaid_rest
    assert unsaid_rest("好呀，我记住了。", "好呀，我记住了。") is None
    assert unsaid_rest("好呀，我记住了。", "好呀，我记住了，下次提醒你。") == "下次提醒你。"
    assert unsaid_rest("好呀，我记住了。", "好呀") is None                 # 还在重复：先别说
    assert unsaid_rest("好的，我去查。", "好的，查到了。") == "好的，查到了。"   # 只重复了“好的”：照常说
    assert unsaid_rest("", "你好。") == "你好。"
    assert speakable("记住啦〔这一轮你实际做的：remember「x」〕") == "记住啦。"
    assert speakable("好〔程序记录：你上一句回答前没用工具") == "好。"


def test_program_note_she_imitates_is_not_spoken_or_kept(env):
    """她学着写的“〔这一轮你实际做的…〕”：边写边说时不念，也不留在发回模型的对话里。"""
    st = env["state"]
    llm = MockLLM([
        {"role": "assistant", "content": "好呀，记住了。〔这一轮你实际做的：remember「开会」〕",
         "tool_calls": [{"id": "c1", "name": "list_dir", "arguments": {"path": "."}}]},
        {"role": "assistant", "content": "记好啦。", "tool_calls": []},
        {"role": "assistant", "content": '{"verdict": "pass", "reason": "ok", "problems": []}', "tool_calls": []},
    ])
    st.agent.llm = llm
    brain = env["app"].state.make_voice_brain()
    events: list[dict] = []
    answer = brain.run("记一下明天开会", events.append)
    deltas = "".join(e["text"] for e in events if e["type"] == "answer_delta")
    assert deltas == "好呀，记住了。" and answer == "记好啦。"
    assert not any("〔" in str(e.get("content") or "") for e in events if e["type"] == "thought")
    assert not any("这一轮你" in str(m.get("content") or "") for m in llm.calls[1])


class _FakeKWS:
    """假的关键词模型：认出 said = (名字, 第一个音的秒数, 最后一个音的秒数)；None = 没认出。"""
    said = None
    made: list = []

    def __init__(self, **kw):
        _FakeKWS.made.append(kw)

    def create_stream(self):
        return types.SimpleNamespace(accept_waveform=lambda rate, a: None, input_finished=lambda: None, left=[1])

    def is_ready(self, s):
        return bool(s.left)

    def decode_stream(self, s):
        s.left.pop()

    def get_result(self, s):
        return types.SimpleNamespace(keyword=self.said[0], timestamps=[self.said[1], self.said[2]]) if self.said \
            else types.SimpleNamespace(keyword="", timestamps=[])


def _pcm(seconds):
    return b"\x01\x00" * int(16000 * seconds)


def test_wake_counts_only_when_calling_her(tmp_path):
    """名字从声音里直接认（wake.py）；只有名字在开头、或者整段话很短，才算在叫她。"""
    from yuandai import wake
    wake._kws.clear()
    _FakeKWS.made = []
    spot = lambda secs: wake.spot(tmp_path, _pcm(secs), factory=_FakeKWS)  # noqa: E731
    _FakeKWS.said = ("阿黛", 0.2, 0.5)
    assert spot(3) == {"name": "阿黛", "start": 0.2, "end": 0.75}       # 开头叫的，后面接着说
    _FakeKWS.said = ("远黛", 1.6, 1.9)
    assert spot(1.9)["name"] == "远黛"                                   # “在吗远黛”：整段很短，名字在后面也算
    assert spot(4) is None                                               # 长话中间说到她：不是叫她
    _FakeKWS.said = None
    assert spot(2) is None
    assert len(_FakeKWS.made) == 1                                       # 模型只加载一次
    kw = (wake.model_dir(tmp_path) / "keywords.txt").read_text(encoding="utf-8")
    assert all(f"@{n}" in kw for n in wake.NAMES) and "t íng y ún" in kw   # 按拼音认，不是同音字表
    assert wake.rest_pcm(_pcm(3), 0.75) and wake.rest_pcm(_pcm(1), 0.75) == b""   # 名字后面没多少声音：不认后面的话
    wake._kws.clear()


def test_wake_model_download_checks_and_splits(tmp_path, monkeypatch):
    """听名字的模型：几个地址比速度下一个包，核对后切成 4 个文件；这几个地址都不通时下整个 npm 包。"""
    import hashlib
    import io
    import tarfile

    from yuandai import net as netmod
    from yuandai import wake
    parts = {"decoder.onnx": b"D" * 7, "encoder.int8.onnx": b"E" * 11, "joiner.int8.onnx": b"J" * 3, "tokens.txt": b"a 0\n"}
    blob, table, at = b"", {}, 0
    for n, b in parts.items():
        table[n] = (at, at + len(b), hashlib.sha256(b).hexdigest())
        blob += b
        at += len(b)
    monkeypatch.setattr(wake, "PARTS", table)
    tgz = io.BytesIO()
    with tarfile.open(fileobj=tgz, mode="w:gz") as tf:
        info = tarfile.TarInfo(f"package/{wake.DATA}")
        info.size = len(blob)
        tf.addfile(info, io.BytesIO(blob))
    got = []

    def fake_download(sources, target, size, sha256, transport, name, progress):
        got.append((target.name, sources[0].label))
        if target.name == wake.DATA:
            raise netmod.DownloadError("都不通")
        target.write_bytes(tgz.getvalue())
        return sources[0].label

    monkeypatch.setattr(netmod, "download", fake_download)
    wake.real_prepare(tmp_path, wait=True)
    assert got == [(wake.DATA, "npm 国内镜像"), ("ptmaker-kws-zh-en.tgz", "npm 国内镜像（整包）")]
    assert wake.ready(tmp_path) and wake.job()["error"] == ""
    d = wake.model_dir(tmp_path)
    assert (d / "encoder.int8.onnx").read_bytes() == parts["encoder.int8.onnx"]
    assert sorted(p.name for p in d.iterdir()) == sorted(parts)          # 下载的包切完就删
    # 内容核对不上：报错，不留半截文件当成好的
    for p in d.iterdir():
        p.unlink()
    monkeypatch.setattr(wake, "PARTS", {**table, "tokens.txt": (table["tokens.txt"][0], table["tokens.txt"][1], "0" * 64)})
    wake.real_prepare(tmp_path, wait=True)
    assert not wake.ready(tmp_path) and "核对不上" in wake.job()["error"]
    wake._job.update(error="", done=False)


def test_wake_endpoint_hears_her_name_locally(env, monkeypatch):
    from yuandai import local_stt, wake
    c, st = env["client"], env["state"]
    info = c.get("/api/voice").json()
    assert info["settings"]["wake"] is False and info["wake_why"]          # 默认不开
    assert c.post("/api/voice/wake", content=_pcm(1)).json() == {"wake": False, "off": True}
    if not HAS_VOICE:
        return
    from tests.conftest import WAKE_PREPARED
    WAKE_PREPARED.clear()
    monkeypatch.setattr(wake, "available", lambda: True)
    r = c.post("/api/voice/settings", json={**info["settings"], "wake": True}).json()
    assert r["voice"]["settings"]["wake"] is True and WAKE_PREPARED        # 打开就开始下听名字的小模型
    assert "小模型" in r["voice"]["wake_why"]
    assert c.post("/api/voice/wake", content=_pcm(1)).json()["off"] is True   # 模型没好：不听
    monkeypatch.setattr(wake, "ready", lambda d: True)
    wake._kws.clear()
    st.wake_factory = _FakeKWS
    assert c.get("/api/voice").json()["wake_why"] == ""                    # 不再要求先准备好本机语音识别
    _FakeKWS.said = ("阿黛", 0.2, 0.5)
    heard = []
    monkeypatch.setattr(local_stt, "ready", lambda d: True)
    monkeypatch.setattr(local_stt, "transcribe_pcm", lambda d, pcm, *a, **k: heard.append(len(pcm)) or "明天会下雨吗？")
    assert c.post("/api/voice/wake", content=_pcm(2)).json() == {"wake": True, "name": "阿黛", "rest": "明天会下雨吗？"}
    assert heard == [len(_pcm(2)) - int(0.75 * 16000) * 2]                 # 只认名字后面那段
    assert any(p.get("message") == "叫醒了：阿黛" for p in st.problems.recent())   # 叫醒次数进程序记录（发云端）
    monkeypatch.setattr(local_stt, "ready", lambda d: False)
    assert c.post("/api/voice/wake", content=_pcm(2)).json() == {"wake": True, "name": "阿黛", "rest": ""}   # 本机识别没好：只叫醒
    assert c.post("/api/voice/wake", content=_pcm(0.1)).json() == {"wake": False}      # 太短
    assert c.post("/api/voice/wake", content=_pcm(8)).json() == {"wake": False}        # 太长：在和别人说话
    _FakeKWS.said = None
    assert c.post("/api/voice/wake", content=_pcm(1)).json() == {"wake": False}
    assert c.get("/api/voice/wake/heard").status_code in (404, 405)        # “听成了什么 / 这是在叫她”拿掉了
    c.post("/api/voice/settings", json={**r["voice"]["settings"], "wake": False})
    assert c.post("/api/voice/wake", content=_pcm(1)).json()["off"] is True
    wake._kws.clear()
    st.wake_factory = None


@needs_voice
def test_words_after_her_name_are_the_first_thing_she_answers():
    from yuandai import voice_pipeline as vp
    brain, asked, heard = _brain(["要下雨，记得带伞。"])
    yd = vp.YuanDaiBrain(brain, lambda ev: None)
    yd.hear("明天会下雨吗")                       # 通话还没开始就交来：开始后马上交给她
    assert yd._pending == ["明天会下雨吗"]


def test_ice_summary_lists_both_sides_without_public_addresses():
    """声音通道没连上时记下来的：两边给了哪些地址（局域网照写、公网只写“公网”），开发者据此看是不是防火墙 / 虚拟网卡。"""
    offer = ("v=0\r\na=candidate:1 1 udp 2122260223 192.168.1.5 50000 typ host generation 0\r\n"
             "a=candidate:2 1 udp 2122194687 3f2a.local 50001 typ host\r\n"
             "a=candidate:3 1 udp 1686052607 8.8.4.4 50002 typ srflx raddr 0.0.0.0 rport 0\r\n")
    answer = "a=candidate:9 1 udp 2130706431 198.18.0.1 41000 typ host\r\n"
    text = vc.ice_summary(answer, offer, ["198.18.0.1:41000 → 192.168.1.5:50000 FAILED"])
    assert "192.168.1.5" in text and "（局域网）" in text and "（mdns）" in text
    assert "8.8.4.4" not in text and "公网地址 srflx（公网）" in text
    assert "远黛这边的地址（1 个）" in text and "浏览器那边的地址（3 个）" in text and "FAILED" in text
    assert "一个也没有" in vc.ice_summary("", offer)
    v = vc.runtime_versions()
    assert v.startswith("Python ") and "aiortc" in v and "sherpa-onnx" in v


def test_her_side_finds_an_address_even_when_listing_network_cards_fails(monkeypatch):
    """2026-12-02 装好的版本：浏览器“一对也没试”、远黛这边没报错——远黛一个地址也没拿到，通话干等。
    列网卡出错 / 一个没找到时换办法找；绑不上的记下原因；被拦（10013）时告诉他是安全软件拦的。"""
    import logging
    import types

    calls = {"n": 0}

    def broken(use_ipv4, use_ipv6):
        calls["n"] += 1
        raise OSError("GetAdaptersAddresses failed")

    fake = types.ModuleType("fake_aioice_ice")
    fake.get_host_addresses = broken
    monkeypatch.setattr(vc, "route_addresses", lambda use_ipv4=True, use_ipv6=True: ["192.168.71.98"])
    vc.patch_ice(fake)
    vc.patch_ice(fake)                                                    # 装两次也只包一层
    assert fake.get_host_addresses(use_ipv4=True, use_ipv6=True) == ["192.168.71.98"] and calls["n"] == 1
    assert vc.ICE_NOTES["error"].startswith("OSError") and vc.ICE_NOTES["fallback"] == ["192.168.71.98"]
    logging.getLogger("fake_aioice_ice").info("%s Could not bind to %s - %s", "Connection(0)", "192.168.71.98",
                                              "[WinError 10013] 以一种访问权限不允许的方式做了一个访问套接字的尝试。")
    text = vc.ice_notes_text()
    assert "列网卡出错" in text and "换办法找到的地址：192.168.71.98（局域网）" in text and "10013" in text
    assert "安全软件" in vc.no_address_reason()
    vc.ICE_NOTES.update(found=[], fallback=[], bind=[], error="")
    assert "一个网络地址也没找到" in vc.no_address_reason()


def test_route_addresses_skips_loopback_and_respects_families():
    got = vc.route_addresses()
    assert all(vc._addr_kind(a) != "本机回环" for a in got)
    assert not any(":" in a and vc._addr_kind(a) == "链路本地" for a in got)
    assert all(":" not in a for a in vc.route_addresses(use_ipv6=False))


def test_a_real_answer_still_has_addresses_when_network_cards_cannot_be_listed(monkeypatch):
    """真的 aiortc：ifaddr 什么都列不出来时，靠换办法找到的地址，回答里照样有地址（浏览器有得试）。"""
    import asyncio

    import aioice.ice as ice
    import ifaddr
    from aiortc import RTCPeerConnection

    from yuandai import voice_pipeline  # noqa: F401 — 导入时装上 patch_ice

    if not vc.route_addresses(use_ipv6=False):
        pytest.skip("这台机器换办法也找不到地址")
    assert getattr(ice.get_host_addresses, "_yuandai", False)
    monkeypatch.setattr(ifaddr, "get_adapters", lambda *a, **k: [])

    async def run() -> str:
        a, b = RTCPeerConnection(), RTCPeerConnection()
        a.createDataChannel("chat")
        await a.setLocalDescription(await a.createOffer())
        await b.setRemoteDescription(a.localDescription)
        await b.setLocalDescription(await b.createAnswer())
        sdp = b.localDescription.sdp
        await a.close()
        await b.close()
        return sdp

    sdp = asyncio.run(run())
    assert vc.sdp_candidates(sdp) and vc.ICE_NOTES["found"] == [] and vc.ICE_NOTES["fallback"]


@pytest.mark.skipif(not HAS_VOICE, reason="没装语音组件")
def test_offer_says_right_away_when_her_side_has_no_address(env, monkeypatch):
    """回答里一个地址都没有：马上告诉他原因（不再干等半分钟“语音连接断了”），并发云端记录。"""
    from pipecat.transports.smallwebrtc.request_handler import SmallWebRTCRequestHandler

    from yuandai import diagnostics as diag

    c = env["client"]
    assert c.post("/api/voice/settings", json={"stt": "siliconflow", "stt_key": "sk-voice-1234", "tts": "edge"}).status_code == 200
    reported: list = []
    monkeypatch.setattr(diag, "report", lambda where, msg, detail="", kind="error": reported.append((where, msg, detail)))
    closed: list = []

    async def answer(self, request, cb):
        return {"sdp": "v=0\r\nm=audio 9 UDP/TLS/RTP/SAVPF 111\r\na=ice-ufrag:x\r\n", "type": "answer", "pc_id": "p"}

    async def close(self):
        closed.append(1)

    monkeypatch.setattr(SmallWebRTCRequestHandler, "handle_web_request", answer)
    monkeypatch.setattr(SmallWebRTCRequestHandler, "close", close)
    vc.ICE_NOTES.update(found=[], fallback=[], bind=["192.168.71.98 - [WinError 10013] 访问权限不允许"], error="")
    r = c.post("/api/voice/offer", json={"sdp": "v=0", "type": "offer"})
    assert r.status_code == 503 and "安全软件" in r.json()["detail"]
    assert reported and reported[0][0] == "语音通话" and "绑不上的" in reported[0][2] and closed
    vc.ICE_NOTES.update(found=[], fallback=[], bind=[], error="")


def test_voice_brain_hears_with_context_before_she_answers(env):
    """12-03 云端：他说“那奖励给你一个亲亲吧”，识别成“一个千亲”，她当成一千个亲亲记了一下午账。
    现在交给她之前先按上下文听一遍：她看到听懂的那句 + 识别原文；网页上气泡换成听懂的。"""
    st = env["state"]
    st.voice_listen = None                       # 用真的 hearing.listen
    st.agent.llm = MockLLM([
        {"role": "assistant", "content": '{"text": "那奖励给你一个亲亲吧嗯。", "changed": true}', "tool_calls": []},
        {"role": "assistant", "content": "嘿嘿，那我收下啦。", "tool_calls": []}])
    brain = env["app"].state.make_voice_brain()
    events = []
    assert brain.run("那奖励给你一个千亲吧嗯。", events.append) == "嘿嘿，那我收下啦。"
    hear = [e for e in events if e["type"] == "user_understood"]
    assert hear == [{"type": "user_understood", "text": "那奖励给你一个亲亲吧嗯。", "raw": "那奖励给你一个千亲吧嗯。",
                     "secs": hear[0]["secs"]}]
    said = st.agent.llm.calls[1][-1]["content"]
    assert "那奖励给你一个亲亲吧嗯。（电话里说的）（识别原文：那奖励给你一个千亲吧嗯。）" in said
    assert "识别原文" in st.agent.llm.calls[1][0]["content"]      # 系统提示里告诉她这是什么
    user = st.agent.history[0]
    assert user["content"] == "那奖励给你一个亲亲吧嗯。" and user["heard"] == "那奖励给你一个千亲吧嗯。" and user["voice"]
    from yuandai.agent import plain_context
    assert "（识别原文：那奖励给你一个千亲吧嗯。）" in plain_context(st.agent.history)[0]["content"]


def test_voice_brain_hands_over_unchanged_words_as_before(env):
    st = env["state"]
    st.voice_listen = None
    st.agent.llm = MockLLM([
        {"role": "assistant", "content": '{"text": "我今天洗头了", "changed": false}', "tool_calls": []},
        {"role": "assistant", "content": "香香的～", "tool_calls": []}])
    brain = env["app"].state.make_voice_brain()
    events = []
    brain.run("我今天洗头了", events.append)
    assert not [e for e in events if e["type"] == "user_understood"]
    assert "识别原文" not in st.agent.llm.calls[1][-1]["content"] and "heard" not in st.agent.history[0]


# ---------------------------------------------------------------- 12-03：怎么叫她接电话、随时待命 / 释放内存、接通用了多久
def test_start_mode_settings_and_old_wake_switch(env):
    c = env["client"]
    info = c.get("/api/voice").json()
    s = info["settings"]
    assert s["start"] == "hotkey" and s["wake"] is False and s["ready"] == "warm"      # 默认：不听麦克风、模型留着
    assert [m["id"] for m in info["start_modes"]] == ["wake", "always", "hotkey"]
    assert [m["id"] for m in info["ready_modes"]] == ["warm", "free"] and info["hotkey"] == "Ctrl+Alt+空格"
    r = c.post("/api/voice/settings", json={**s, "start": "always", "ready": "free"}).json()["voice"]["settings"]
    assert r["start"] == "always" and r["wake"] is False and r["ready"] == "free"
    r = c.post("/api/voice/settings", json={**r, "start": "wake"}).json()["voice"]["settings"]
    assert r["start"] == "wake" and r["wake"] is True                                  # wake 跟着 start
    # 老网页只发“喊名字”开关（start 还是原来的）：开关说了算
    r = c.post("/api/voice/settings", json={**r, "wake": False}).json()["voice"]["settings"]
    assert r["start"] == "hotkey" and r["wake"] is False
    r = c.post("/api/voice/settings", json={**r, "wake": True}).json()["voice"]["settings"]
    assert r["start"] == "wake"
    bad = c.post("/api/voice/settings", json={**r, "start": "telepathy", "ready": "?"}).json()["voice"]["settings"]
    assert bad["start"] == "wake" and bad["ready"] == "free"                          # 不认识的不改


def test_old_settings_migrate_start_from_wake():
    assert vc.VoiceSettings.from_local({"voice": {"wake": True}}).start == "wake"
    assert vc.VoiceSettings.from_local({"voice": {"wake": False}}).start == "hotkey"
    s = vc.VoiceSettings.from_local({"voice": {"wake": True, "start": "always", "ready": "free"}})
    assert (s.start, s.wake, s.ready) == ("always", False, "free")
    assert vc.VoiceSettings.from_local({"voice": {"ready": "nope"}}).ready == "warm"


def test_call_timing_goes_to_cloud(env, monkeypatch):
    from yuandai import diagnostics as diag
    got = []
    monkeypatch.setattr(diag, "event", lambda t, **d: got.append((t, d)) or True)
    c = env["client"]
    r = c.post("/api/voice/timing", json={"how": "wake", "first": True,
                                          "ms": {"spotted": 310, "mic": 420, "connected": 900, "speaking": 2100, "bad": -5, "x": "y"}})
    assert r.json() == {"ok": True}
    t, d = got[-1]
    assert t == "call.started" and d["start"] == "wake" and d["first"] is True and d["setting"] == "hotkey"
    assert d["ms_spotted"] == 310 and d["ms_speaking"] == 2100 and "ms_bad" not in d and "ms_x" not in d
    assert d["ready"] == "warm" and d["stt_loaded"] in (True, False)
    c.post("/api/voice/timing", json={"how": "teleport"})
    assert got[-1][1]["start"] == "other"


def test_voice_ready_keeps_or_releases_local_stt(tmp_path, monkeypatch):
    from yuandai import local_stt
    from yuandai import voice_ready as vr
    loads = []
    monkeypatch.setattr(local_stt, "available", lambda: True)
    monkeypatch.setattr(local_stt, "ready", lambda d: True)
    local_stt._rec.clear()
    now = [1000.0]
    r = vr.VoiceReady(clock=lambda: now[0], background=False)
    fac = lambda **k: loads.append(1) or object()        # noqa: E731
    assert r.tick("warm", True, tmp_path, fac) == "load" and local_stt.loaded(tmp_path) and loads == [1]
    assert r.tick("warm", True, tmp_path, fac) == ""                       # 已经在了：不再加载
    now[0] += vr.FREE_AFTER + 1
    assert r.tick("warm", True, tmp_path, fac) == ""                       # 随时待命：多久不用都留着
    assert r.tick("free", True, tmp_path, fac) == "release" and not local_stt.loaded(tmp_path)
    assert not r.keep("free") and r.keep("warm")
    r.use()                                                                 # 喊名字 / 接电话：马上加载回来
    assert r.keep("free") and r.tick("free", True, tmp_path, fac) == "load" and loads == [1, 1]
    assert r.tick("free", False, tmp_path, fac) == ""                      # 用的是云端识别：不管
    local_stt._rec.clear()


def test_free_mode_turns_local_tts_off_when_idle(env):
    from yuandai import voice_ready as vr
    st, c = env["state"], env["client"]
    s = c.get("/api/voice").json()["settings"]
    c.post("/api/voice/settings", json={**s, "tts": "local", "ready": "free"})
    want = st.tts_want()
    st.voice_ready.last_use -= vr.FREE_AFTER + 1
    assert st.tts_want() == "" and st.tts_want(now=False) == want          # 引擎关掉，但显存位置照样留着
    st.voice_ready.use()
    assert st.tts_want() == want


def test_global_hotkey_with_fake_windows():
    from yuandai import hotkey as hk
    pressed = []

    class FakeUser32:
        def __init__(self, free=True):
            self.free, self.msgs, self.unreg = free, [(hk.WM_HOTKEY, hk.HOTKEY_ID), (hk.WM_HOTKEY, 99)], 0

        def RegisterHotKey(self, hwnd, id_, mods, vk):
            assert (id_, vk) == (hk.HOTKEY_ID, hk.VK_SPACE) and mods & hk.MOD_CONTROL and mods & hk.MOD_ALT
            return self.free

        def GetMessageW(self, ref, *a):
            if not self.msgs:
                time.sleep(0.01)
                return 0 if getattr(self, "quit", False) else self.GetMessageW(ref)
            m, w = self.msgs.pop(0)
            obj = getattr(ref, "_obj", ref)
            if hasattr(obj, "wParam"):
                obj.message, obj.wParam = m, w
            else:
                obj._message, obj._wparam = m, w
            return 1

        def UnregisterHotKey(self, *a):
            self.unreg += 1

        def PostThreadMessageW(self, tid, msg, *a):
            self.quit = True

    class FakeKernel32:
        def GetCurrentThreadId(self):
            return 7

    u = FakeUser32()
    h = hk.GlobalHotkey(lambda: pressed.append(1), user32=u, kernel32=FakeKernel32())
    assert h.start() == (True, "")
    for _ in range(100):
        if pressed:
            break
        time.sleep(0.01)
    assert pressed == [1]                                                   # 别的快捷键 id 不算
    h.stop()
    assert u.unreg == 1 and not h.on
    taken = hk.GlobalHotkey(lambda: None, user32=FakeUser32(free=False), kernel32=FakeKernel32())
    ok, why = taken.start()
    assert not ok and "占用" in why


def test_window_api_hotkey_passes_through():
    from yuandai.window_frame import WindowApi

    class Owner:
        def set_hotkey(self, on):
            return (on, "" if on else "")
    assert WindowApi(Owner()).hotkey(True) == {"on": True, "why": ""}
    assert WindowApi(object()).hotkey(True)["on"] is False


def test_webui_has_voice_line_and_start_settings():
    web = Path(__file__).resolve().parents[1] / "yuandai" / "webui"
    html = (web / "index.html").read_text(encoding="utf-8")
    js = (web / "app.js").read_text(encoding="utf-8")
    css = (web / "style.css").read_text(encoding="utf-8")
    for i in ("voice-line", "vl-canvas", "vl-hang", "vl-sub", "v-start", "v-ready", "update-pill"):
        assert f'id="{i}"' in html
    assert 'id="update-banner"' not in html and 'id="v-wake"' not in html            # 弹出来的更新条、老的开关拿掉了
    assert "createAnalyser" in js and "getByteFrequencyData" in js                   # 线跟着真实的声音
    assert "window.yuandaiCall" in js and "api.hotkey(true)" in js and "/api/voice/timing" in js
    assert "LINE_IDLE_MS = 120000" in js                                             # 两分钟没人说话收起
    assert "body.in-call .composer" in css and "data-callsub=faint" in css
    # 沉浸：输入框平时收起、回复小字淡出 / 只留星、打电话的字幕、不动就藏按钮——都是外观里能换的设置
    for name in ("ui-composer", "ui-reply", "ui-callsub"):
        assert f'name="{name}"' in html
    assert 'name="ui-chrome"' in html and "subtitleRest" in js and "composer-peek" in css and "ui-idle" in css


def test_webui_quiet_composer_and_themed_line_after_238():
    """12-03（#238 之后）：输入框不弹不滑、只在原地显 / 隐；回复字贴着输入框、点字打开对话（没有“看完整的”按钮）；
    线和发送按钮跟着时段的颜色。"""
    web = Path(__file__).resolve().parents[1] / "yuandai" / "webui"
    html = (web / "index.html").read_text(encoding="utf-8")
    js = (web / "app.js").read_text(encoding="utf-8")
    css = (web / "style.css").read_text(encoding="utf-8")
    assert 'id="stage-more"' not in html and "看完整的 ›" not in html
    assert '$("#stage-sub-text").addEventListener("click"' in js
    imm = css[css.index("沉浸（12-03 他说"):]
    assert "translateY(14px)" not in imm                                    # 不再滑上来
    assert "bottom .35s" not in imm                                         # 字不跟着跳
    for p in ("", "[data-p=day]", "[data-p=morning]", "[data-p=noon]"):
        block = css[css.index(f":root[data-theme]{p} {{\n  --x-veil"):][:200]
        assert "--x-wave-a" in block and "--x-wave-c" in block
    assert 'lineColor("--x-wave-a"' in js and '"#E2A8B2"), ink' not in js
    assert ":root .composer .send-btn { color: var(--x-faint); }" in css


def test_hangup_words_setting_round_trip(env):
    c = env["client"]
    s = c.get("/api/voice").json()["settings"]
    assert s["hangup_words"] == ["先挂了", "挂了吧"]                       # 默认两句
    r = c.post("/api/voice/settings", json={"hangup_words": ["拜拜 远黛", "挂了吧", "挂了吧", "a"]})
    assert r.json()["voice"]["settings"]["hangup_words"] == ["拜拜远黛", "挂了吧"]   # 去空白、去重、太短的不要
    r = c.post("/api/voice/settings", json={"turn_wait": "normal"})       # 不传 = 不改
    assert r.json()["voice"]["settings"]["hangup_words"] == ["拜拜远黛", "挂了吧"]
    r = c.post("/api/voice/settings", json={"hangup_words": []})           # 空 = 不用口令
    assert r.json()["voice"]["settings"]["hangup_words"] == []
    from yuandai import voice as vc
    assert vc.resolve(vc.VoiceSettings(), {})["hangup"] == ["先挂了", "挂了吧"]


@needs_voice
def test_hangup_word_matching():
    from yuandai.voice_pipeline import hangup_said
    words = ["先挂了", "挂了吧"]
    for yes in ("先挂了", "先挂了。", "远黛，先挂了吧", "好，先挂了", "挂了吧", "挂了", "嗯先挂了哈"):
        assert hangup_said(yes, words), yes
    for no in ("你说先挂了是什么意思", "我先挂了一个号再说", "", "挂", "电话先别挂了，我还要问"):
        assert not hangup_said(no, words), no
    assert not hangup_said("先挂了", [])


@needs_voice
def test_hangup_word_hangs_up_without_interrupting_her(env):
    """电话里说了口令：告诉网页挂断，不交给她、不算插话（她手上的事不停）。"""
    import asyncio
    from pipecat.frames.frames import LLMContextFrame, StartFrame
    from pipecat.processors.aggregators.llm_context import LLMContext
    from pipecat.processors.frame_processor import FrameDirection
    from yuandai.voice_pipeline import Brain, YuanDaiBrain

    calls = {"run": 0, "interject": 0}
    brain = Brain(run=lambda t, e: calls.__setitem__("run", calls["run"] + 1) or "", stop=lambda: None,
                  interject=lambda: calls.__setitem__("interject", calls["interject"] + 1))
    seen: list[dict] = []
    yd = YuanDaiBrain(brain, seen.append, hangup=["先挂了"])

    async def go():
        yd._wake = asyncio.Event()
        yd._busy = True
        ctx = LLMContext()
        ctx.add_message({"role": "user", "content": "先挂了吧"})
        await yd.process_frame(LLMContextFrame(context=ctx), FrameDirection.DOWNSTREAM)

    async def noop(*_a, **_k):
        return None
    yd.push_frame = noop
    from pipecat.processors.frame_processor import FrameProcessor
    orig = FrameProcessor.process_frame
    FrameProcessor.process_frame = noop
    try:
        asyncio.run(go())
    finally:
        FrameProcessor.process_frame = orig
    assert seen == [{"type": "voice_hangup_word", "text": "先挂了吧"}]
    assert calls == {"run": 0, "interject": 0} and yd._pending == []


def test_status_after_talk_stays_thinking_while_busy():
    """12-04：她先说一句开场白 / “嗯我想想”，说完线就变成“正在听”，可她还在后台做事——光点只走一下就不动了。
    还在做事时，她说完、你说完都回到“在想”；做完了才是“正在听”。"""
    pytest.importorskip("pipecat")
    from yuandai.voice_pipeline import StatusReporter
    busy = {"on": True}
    r = StatusReporter(lambda ev: None, busy=lambda: busy["on"])
    assert r._after_talk() == "thinking"
    busy["on"] = False
    assert r._after_talk() == "listening"
    assert StatusReporter(lambda ev: None)._after_talk() == "listening"          # 没给 busy：照旧
    assert StatusReporter(lambda ev: None, busy=lambda: 1 / 0)._after_talk() == "listening"


def test_clone_keeps_settings_changed_during_remote_request(env, monkeypatch):
    import asyncio
    import threading
    from concurrent.futures import ThreadPoolExecutor
    from yuandai import voice_clone

    client = env["client"]
    entered, release = threading.Event(), threading.Event()

    async def fake_make(*args, **kwargs):
        entered.set()
        assert await asyncio.to_thread(release.wait, 5)
        return {"id": "speech:test:voice", "secs": 5, "cut": False, "text": "测试"}

    monkeypatch.setattr(voice_clone, "make_voice", fake_make)
    with ThreadPoolExecutor(max_workers=1) as pool:
        future = pool.submit(client.post, "/api/voice/clone", json={"audio": "mock", "name": "新声音"})
        try:
            assert entered.wait(5)
            response = client.post("/api/voice/settings", json={"stt": "siliconflow", "tts": "edge", "tts_voice": "zh-CN-YunxiNeural"})
            assert response.status_code == 200
            assert client.post("/api/model/auto-stronger", json={"on": False}).status_code == 200
        finally:
            release.set()
        assert future.result(timeout=10).status_code == 200
    from yuandai.config import read_local_settings
    local = read_local_settings(env["state"].local_path)
    assert local["auto_stronger"] is False
    assert local["voice"]["tts"] == "edge" and local["voice"]["tts_voice"] == "zh-CN-YunxiNeural"
    assert any(v["id"] == "speech:test:voice" for v in local["voice"]["custom_voices"])

"""语音对话：设置、朗读前的文字整理、识别/合成接口、完整管道（真实的说话检测和说完判断）、启动器安装。"""
from __future__ import annotations

import asyncio
import importlib.util
import io
import json
import sys
import time
import wave
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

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
    s = vc.VoiceSettings.from_local({"voice": {"stt": "nope", "tts": "edge", "tts_voice": " zh-CN-YunxiNeural "}})
    assert s.stt == "siliconflow" and s.tts_voice == "zh-CN-YunxiNeural"
    r = vc.resolve(s, {"SILICONFLOW_API_KEY": "sk-sf"})
    # 和模型服务里的硅基流动共用同一个 Key
    assert r["stt"]["api_key"] == "sk-sf" and r["stt"]["model"] == "FunAudioLLM/SenseVoiceSmall"
    assert r["tts"]["id"] == "edge" and r["tts"]["voice"] == "zh-CN-YunxiNeural"
    assert vc.problems(r) == []
    r = vc.resolve(vc.VoiceSettings(), {})
    assert r["tts"]["voice"] == "zh-CN-XiaoxiaoNeural"
    assert any("还没有填它的 Key" in p and "设置 → 语音对话" in p for p in vc.problems(r))
    r = vc.resolve(vc.VoiceSettings(stt="custom", tts="siliconflow"), {})
    probs = vc.problems(r)
    assert any("接口地址" in p for p in probs) and any("语音合成" in p for p in probs)
    assert all("config.yaml" not in p for p in probs)


def test_agent_voice_prompt():
    from yuandai.config import Settings

    agent = Agent(Settings(data_dir=Path("/tmp/yd-voice-test")), MockLLM([]))
    assert "## 语音对话" not in agent.system_prompt()
    assert "## 语音对话" in agent.system_prompt(voice=True)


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
    return {"client": client, "state": state, "tmp": tmp_path, "app": app}


def test_voice_api_settings_and_problems(env):
    c = env["client"]
    info = c.get("/api/voice").json()
    assert info["settings"]["stt"] == "siliconflow" and info["settings"]["tts"] == "edge"
    assert info["installed"] == HAS_VOICE and info["active"] is False
    assert info["problems"] and "Key" in info["problems"][0]
    assert {v["id"] for v in info["voices"]["edge"]} >= {"zh-CN-XiaoxiaoNeural", "zh-CN-YunxiNeural"}
    if HAS_VOICE:
        r = c.post("/api/voice/offer", json={"sdp": "v=0", "type": "offer"})
        assert r.status_code == 400 and "Key" in r.json()["detail"]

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
    assert c.post("/api/voice/hangup").json() == {"ok": True}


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
        return b"".join([c async for c in tts.synthesize("你好")]), tts

    pcm, tts = asyncio.run(go())
    assert seen["args"] == ("你好", "zh-CN-YunxiNeural")
    assert abs(len(pcm) // 2 - 12000) < 1200          # 0.5 秒 × 24 kHz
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
                                     http_transport=httpx.MockTransport(_fake_speech_api))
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
    assert stopped                             # 挂断时会让远黛停下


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
    monkeypatch.setattr(vi, "mark_launcher_done", lambda r: None)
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

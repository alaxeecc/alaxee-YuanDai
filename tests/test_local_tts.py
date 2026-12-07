"""本机朗读（local_tts.py，#100；Qwen3-TTS 他说不要了，只剩 VoxCPM2）：下载 VoxCPM2、做她的声音、开关朗读用的 llama-server、合成时边收边转成 24 kHz。
都用假的：假引擎文件、假进程、假的 llama-server（httpx.MockTransport），不真下 5 GB、不真开显卡。"""
from __future__ import annotations

import asyncio
import base64
import io
import json
import wave
from pathlib import Path

import httpx
import pytest

np = pytest.importorskip("numpy")   # 语音组件里才有；只装核心依赖时整份跳过

from tests._sparse import write_sparse_bytes

from yuandai import local_brain as lb
from yuandai import local_tts as lt
from yuandai import voice as vc
from yuandai.net import Source

HAS_VOICE = vc.installed()["installed"]
needs_voice = pytest.mark.skipif(not HAS_VOICE, reason="没装语音组件（requirements-voice.txt）")


class FakeProc:
    def __init__(self, pid=777):
        self.code, self.pid, self.terminated = None, pid, False

    def poll(self):
        return self.code

    @property
    def returncode(self):
        return self.code

    def terminate(self):
        self.terminated, self.code = True, 0

    def wait(self, timeout=None):
        return self.code

    def kill(self):
        self.code = -9


class Popen:
    def __init__(self):
        self.calls, self.procs = [], []

    def __call__(self, cmd, **kw):
        self.calls.append(cmd)
        p = FakeProc(pid=1000 + len(self.procs))
        self.procs.append(p)
        return p


def pcm_tone(secs: float, rate: int, channels: int = 1) -> bytes:
    n = int(secs * rate)
    a = (np.sin(np.arange(n) * 2 * np.pi * 220 / rate) * 8000).astype(np.int16)
    if channels > 1:
        a = np.repeat(a, channels)
    return a.tobytes()


def fake_server(seen: list, rate: int = 48000, health: int = 200):
    """假的朗读 llama-server：/health；POST /tts 记下请求，按文字长短回 pcm16（响应头写采样率）。"""

    def handler(req: httpx.Request) -> httpx.Response:
        if req.url.path == "/health":
            return httpx.Response(health, json={"status": "ok"})
        if req.url.path == "/tts":
            body = json.loads(req.content)
            seen.append(body)
            return httpx.Response(200, content=pcm_tone(1.0, rate),
                                  headers={"content-type": f"audio/pcm;rate={rate};encoding=signed-int;bits=16"})
        return httpx.Response(404)
    return httpx.MockTransport(handler)


@pytest.fixture
def small_models(monkeypatch):
    """把模型换成几 KB 的假文件（大小写在 MODELS 里，下载时按大小核对）。"""
    for m, size in (("voxcpm2", 5000),):
        monkeypatch.setitem(lt.MODELS, m, {**lt.MODELS[m], "model": (f"{m}.gguf", size, ""),
                                           "mmproj": (f"mmproj-{m}.gguf", size // 2, "")})


def engine_at(tmp_path: Path, tag: str = "b12844") -> Path:
    d = tmp_path / "data" / "brain" / "engine" / tag
    d.mkdir(parents=True, exist_ok=True)
    exe = d / lb.exe_name()
    exe.write_text("x", encoding="utf-8")
    return exe


def make(tmp_path, engine=None, seen=None, rate=48000, **kw) -> tuple[lt.LocalTTS, Popen]:
    popen = Popen()
    t = lt.LocalTTS(tmp_path / "data", engine=lambda: engine, popen=popen,
                    transport=fake_server(seen if seen is not None else [], rate), background=False, **kw)
    return t, popen


def put_models(t: lt.LocalTTS, *models) -> None:
    for m in models:
        for part in ("model", "mmproj"):
            p = t.path(m, part)
            write_sparse_bytes(p, b"", lt.MODELS[m][part][1])


def put_refs(t: lt.LocalTTS) -> None:
    (t.root / "voices").mkdir(parents=True, exist_ok=True)
    for v, *_ in lt.VOICES:
        t.ref_path(v).write_bytes(lt.make_wav(pcm_tone(2.0, 24000), 24000))


# ---------------------------------------------------------------- 小工具


def test_voices_and_models_listed_for_the_picker():
    ids = dict(lt.voice_ids())
    assert len(ids) == len(lt.ORDER) * len(lt.VOICES) and lt.DEFAULT_VOICE in ids
    assert lt.ORDER == ("voxcpm2",) and list(ids) == ["voxcpm2:su"]  # Qwen3-TTS 他说不要了：只剩 VoxCPM2；12-03 预设只剩没有他的声音时用的酥酥
    assert all("温柔" in d and "甜" in d for _v, _n, d, _s in lt.VOICES)         # 他要的：温柔甜美、轻声细语
    # 12-03 他要的：干净、害羞、黏人、酥、魅惑、挑逗 —— 默认的那个都写进描述；念的那句话也是撩人的
    su = lt.VOICES[0][2]
    assert lt.DEFAULT_VOICE == "voxcpm2:" + lt.VOICES[0][0] == "voxcpm2:su"
    assert all(w in su for w in ("干净", "害羞", "黏人", "酥", "挑逗", "骚骚", "不要"))   # 他们一起写定的那段，一字不改
    assert len(lt.clean_desc(su)) > 150 and lt.clean_desc(su).endswith("娃娃音")   # 贴进“描述”也不会被截掉
    assert lt.ref_line("su") != lt.REF_TEXT and lt.ref_line("whisper") == lt.REF_TEXT
    assert all(lt.LINE_MIN <= len(x) <= lt.LINE_MAX for x in lt.PRESET_LINES.values())
    assert lt.split_voice("voxcpm2:shy") == ("voxcpm2", "su")                 # 12-03 删掉的预设：换成酥酥
    assert lt.split_voice("nope") == ("voxcpm2", "su") and lt.split_voice("") == ("voxcpm2", "su")
    assert lt.split_voice("voxcpm2:soft") == ("voxcpm2", "su")                 # 去掉了的老预设：换成默认
    assert lt.split_voice("qwen3tts:my-abcdef") == ("voxcpm2", "my-abcdef")       # 以前选的 Qwen3-TTS 的声音：同一个声音换 VoxCPM2 念
    assert 3.3 < lt.total_gb() < 3.8
    # 一句话最多生成多少帧：够说完，又不会无限重复下去
    n = lt.max_frames("voxcpm2", "你好呀，今天累不累？")
    assert 15 < n < 60
    # 念得多细：语音条按他选的，打电话最多 CALL_STEPS（要快开口）
    assert lt.steps_for("fast") == 10 and lt.steps_for("fine") == 16 and lt.steps_for("best") == 24
    assert lt.steps_for("best", call=True) == lt.CALL_STEPS == 16 and lt.steps_for("乱写") == lt.steps_for(lt.DEFAULT_QUALITY)
    assert lt.build_no(Path("/x/engine/b12844/llama-server.exe")) == 12844 and lt.build_no(None) == 0
    assert lt.rate_of("audio/pcm;rate=48000;encoding=signed-int;bits=16") == 48000 and lt.rate_of("") == 24000
    assert lt.channels_of("audio/pcm;rate=24000;channels=2") == 2 and lt.channels_of("audio/pcm") == 1


def test_rate_stream_halves_48k_and_mixes_stereo_across_odd_chunks():
    src = pcm_tone(0.5, 48000)
    conv = lt.RateStream(48000, 24000)
    out = b"".join(conv.feed(src[i:i + 333]) for i in range(0, len(src), 333))      # 从奇数字节处切开
    assert len(out) == len(src) // 2
    a = np.frombuffer(out, dtype=np.int16)
    assert 7000 < np.abs(a).max() < 8100                                            # 220 Hz 的声音还在
    st = lt.RateStream(24000, 24000, channels=2)
    out = st.feed(pcm_tone(0.1, 24000, channels=2)[:-3]) + st.feed(b"")
    assert len(out) % 2 == 0 and len(out) <= int(0.1 * 24000) * 2
    assert lt.RateStream(24000, 24000).feed(b"\x01\x02\x03") == b"\x01\x02"         # 半个采样留到下一块
    odd = lt.RateStream(22050, 24000).feed(pcm_tone(1.0, 22050))
    assert abs(len(odd) // 2 - 24000) < 5


# ---------------------------------------------------------------- 引擎、开关


def test_engine_must_be_new_enough(tmp_path):
    t, _ = make(tmp_path, engine=None)
    assert t.engine_ok() == (False, "还没有 llama.cpp 引擎")
    t, _ = make(tmp_path, engine=engine_at(tmp_path, "b12530"))
    ok, why = t.engine_ok()
    assert not ok and "b12530" in why and str(lt.MIN_BUILD) in why
    other = tmp_path / "LocModel" / lb.exe_name()
    other.parent.mkdir()
    other.write_text("x", encoding="utf-8")
    t, _ = make(tmp_path, engine=other)
    assert not t.engine_ok()[0] and "看不出" in t.engine_ok()[1]                # 借用的别的程序的引擎：看不出版本
    t, _ = make(tmp_path, engine=engine_at(tmp_path))
    assert t.engine_ok() == (True, "")


def test_start_runs_a_second_llama_server_the_brain_leaves_alone(tmp_path):
    t, popen = make(tmp_path, engine=engine_at(tmp_path))
    assert t.start("voxcpm2") is False and "下载" in t.error                     # 还没下模型
    put_models(t, "voxcpm2")
    assert t.start("voxcpm2") is True and t.ready("voxcpm2")
    cmd = popen.calls[-1]
    assert cmd[cmd.index("--port") + 1] == str(lt.PORT) != str(lb.PORT)
    assert cmd[cmd.index("--mmproj") + 1].endswith(lt.MODELS["voxcpm2"]["mmproj"][0])
    assert "--tts-lang" not in cmd
    alias = cmd[cmd.index("--alias") + 1]
    assert lb.ALIAS in alias and alias != lb.ALIAS                                 # 本机大脑不把它当成别的程序（不会等它关）
    # 本机大脑认它是自己人：不算“LocModel 之类还开着”
    b = lb.LocalBrain(tmp_path / "data", lambda: lb.BrainConf(enabled=True), processes=lambda: [
        {"pid": 1000, "cmd": " ".join(cmd), "exe": cmd[0]}], hardware=lambda: {}, background=False)
    assert b.foreign(force=True) == []
    t.stop()
    assert popen.procs[-1].terminated and t.running == "" and not t.ready("voxcpm2")


def test_only_the_fallback_voice_is_made_and_only_once(tmp_path):
    """12-03 他说预设的声音不要了：“羞羞”“悄悄”不再做，只有“酥酥”——他一个自己的声音都没有时用。
    升级上来（做过别的声音）还没有酥酥的自动补做一次，不用他去设置里点。"""
    assert [v for v, *_ in lt.VOICES] == ["su"]
    t, popen = make(tmp_path, engine=engine_at(tmp_path))
    put_models(t, "voxcpm2")
    (t.root / "voices").mkdir(parents=True, exist_ok=True)
    t.ref_path("my-abc123").write_bytes(lt.make_wav(pcm_tone(2.0, 24000), 24000))    # 只有他做的
    asked = []
    t.prepare = lambda *a, **k: asked.append(1)
    t.tick("voxcpm2")
    assert asked == [1] and popen.calls == []
    t.tick("voxcpm2")
    assert asked == [1]                                          # 只自动试一次（没做成不会一直重试）


def test_changed_preset_description_does_not_remake_an_existing_reference(tmp_path, monkeypatch):
    """12-03 他说预设描述改了就自动重做“没必要”：有参考录音的不再重做，只做缺的。"""
    seen: list = []
    t, _ = make(tmp_path, engine=engine_at(tmp_path), seen=seen)
    put_models(t, "voxcpm2")
    put_refs(t)
    monkeypatch.setattr(lt, "VOICES", [(v, n, d + "，再甜一点", sd) for v, n, d, sd in lt.VOICES])
    t.start("voxcpm2")
    assert t.make_voices() == [] and seen == []
    t.ref_path("su").unlink()
    assert t.make_voices() == ["su"] and len(seen) == 1


def test_new_settings_move_from_old_presets_to_the_new_default():
    old = vc.VoiceSettings.from_local({"voice": {"tts": "local", "tts_voice": "voxcpm2:whisper"}})
    assert old.tts_voice == ""                                   # 还在用以前的预设：换成新的默认（酥酥）
    assert vc.VoiceSettings.from_local({"voice": {"tts": "local", "tts_voice": "voxcpm2:sweet"}}).tts_voice == ""
    mine = vc.VoiceSettings.from_local({"voice": {"tts": "local", "tts_voice": "voxcpm2:my-abcdef"}})
    assert mine.tts_voice == "voxcpm2:my-abcdef"                 # 他自己做的声音不动
    again = vc.VoiceSettings.from_local({"voice": {**old.to_local(), "tts_voice": "voxcpm2:whisper"}})
    assert again.tts_voice == "voxcpm2:whisper"                  # 换过以后他再选回“悄悄”：不再改


def test_engine_that_exits_shows_why(tmp_path):
    t, popen = make(tmp_path, engine=engine_at(tmp_path))
    put_models(t, "voxcpm2")

    def dying(cmd, stdout=None, **kw):
        stdout.write("load_model: unknown model architecture: 'voxcpm2'\n")
        stdout.flush()
        p = FakeProc()
        p.code = 1
        return p
    t.popen = dying
    assert t.start("voxcpm2") is False and "unknown model architecture" in t.error
    assert not t.ready("voxcpm2")


def test_tick_keeps_only_the_chosen_model_running(tmp_path):
    t, popen = make(tmp_path, engine=engine_at(tmp_path))
    t.tick("voxcpm2")
    assert popen.calls == []                                     # 还没下：不开
    put_models(t, "voxcpm2")
    t.tick("voxcpm2")
    assert t.ready("voxcpm2") and len(popen.calls) == 1
    t.tick("voxcpm2")
    assert len(popen.calls) == 1                                 # 开着就不动
    popen.procs[-1].code = 1                                     # 意外退出：重开
    t.tick("voxcpm2")
    assert len(popen.calls) == 2 and t.ready("voxcpm2")
    t.tick("qwen3tts")                                           # 去掉了的模型：不认识，当没选
    assert t.proc is None and t.want == ""
    # 没选本机朗读时试听：借用一会儿，tick 不把它关掉
    t.borrow("voxcpm2")
    assert t.start("voxcpm2")
    t.tick("")
    assert t.ready("voxcpm2")
    t._hold = ("voxcpm2", 0.0)                                   # 借用时间到了：按他选的（没选 = 关掉）
    t.tick("")                                                   # 不用本机朗读了：关掉，显存还给本机大脑
    assert t.proc is None and popen.procs[-1].terminated
    assert t.reserve_mib() == 0
    t.tick("voxcpm2")
    assert t.reserve_mib() == lt.MODELS["voxcpm2"]["vram_mib"]
    t.shutdown()
    t.tick("voxcpm2")
    assert t.proc is None                                        # 远黛要退出了：不再开


def test_leftover_tts_engine_from_last_time_is_killed(tmp_path):
    killed = []
    procs = [{"pid": 51, "cmd": f"llama-server -m a.gguf --port {lt.PORT} --alias {lt.ALIAS}"},
             {"pid": 52, "cmd": f"llama-server -m b.gguf --port {lb.PORT} --alias {lb.ALIAS}"},   # 本机大脑：不碰
             {"pid": 53, "cmd": "LocModel llama-server -m c.gguf --port 8092"}]                  # 别的程序：不碰
    t, _ = make(tmp_path, engine=engine_at(tmp_path), processes=lambda: procs, killer=killed.append)
    put_models(t, "voxcpm2")
    assert t.start("voxcpm2") and killed == [51]


# ---------------------------------------------------------------- 准备：下载、做她的声音


def ranged(body: bytes, req: httpx.Request) -> httpx.Response:
    rng = req.headers.get("range")
    if rng:
        a, b = rng.split("=")[1].split("-")
        a, b = int(a), min(int(b), len(body) - 1)
        return httpx.Response(206, content=body[a:b + 1], headers={"content-range": f"bytes {a}-{b}/{len(body)}"})
    return httpx.Response(200, content=body)


def test_prepare_downloads_both_models_and_designs_her_voices(tmp_path, small_models, monkeypatch):
    seen, got = [], []
    files = {f"/{lt.MODELS[m]['repo']}/resolve/main/{lt.MODELS[m][p][0]}": bytes(lt.MODELS[m][p][1])
             for m in lt.ORDER for p in ("model", "mmproj")}
    llama = fake_server(seen, 48000)

    def handler(req: httpx.Request) -> httpx.Response:
        if req.url.host == "127.0.0.1":
            return llama.handle_request(req)
        got.append(req.url.host)
        return ranged(files[req.url.path], req) if req.url.path in files else httpx.Response(404)

    eng = {"path": engine_at(tmp_path, "b12500")}
    calls = []

    def get_engine():
        calls.append(1)
        eng["path"] = engine_at(tmp_path, "b12844")
    popen = Popen()
    t = lt.LocalTTS(tmp_path / "data", engine=lambda: eng["path"], get_engine=get_engine, popen=popen,
                    transport=httpx.MockTransport(handler), background=False)
    monkeypatch.setattr(t, "sources", lambda repo, name: [Source("HF", f"https://hf-mirror.com/{repo}/resolve/main/{name}")])
    job = lt.LocalTTS.real_prepare(t, wait=True)
    assert job["running"] is False and not t.job["error"], t.job
    assert calls == [1]                                           # 引擎太老：先下新的
    assert all(t.downloaded(m) for m in lt.ORDER) and "hf-mirror.com" in got
    # 她的几种声音：用 VoxCPM2 按描述做，固定种子；存成 24 kHz 的参考录音
    assert popen.calls and lt.MODELS["voxcpm2"]["model"][0] in " ".join(popen.calls[0])
    assert len(seen) == len(lt.VOICES)
    for (vid, _name, desc, seed), body in zip(lt.VOICES, seen):
        assert body["input"] == desc + lt.ref_line(vid) and body["seed"] == seed and body["response_format"] == "pcm16"
        with wave.open(str(t.ref_path(vid)), "rb") as w:
            assert w.getframerate() == 24000 and abs(w.getnframes() - 24000) < 10
    assert t.proc is None                                         # 做完关掉（tick 再开他选的那个）
    assert "准备好了" in t.job["progress"] and t.job["done"]
    # 再准备一次：都有了，不重下、不重做
    n = len(seen)
    lt.LocalTTS.real_prepare(t, wait=True)
    assert len(seen) == n


def test_prepare_reports_a_plain_reason(tmp_path, monkeypatch):
    from yuandai import checkup
    seen = []
    monkeypatch.setattr(checkup, "mark", lambda run, cap, outcome, why="", **d: seen.append((cap, outcome, d.get("which"))))
    t, _ = make(tmp_path, engine=None)
    lt.LocalTTS.real_prepare(t, wait=True)
    assert t.job["running"] is False and "本机朗读没准备好" in t.job["error"] and "引擎" in t.job["error"]
    assert seen == [("voice_prepare", "failed", "tts")]            # 运行账本第二批：没准备好也记账
    ok, why = t.voice_ready(lt.DEFAULT_VOICE)
    assert not ok and "下载朗读模型" in why


# ---------------------------------------------------------------- 接到语音设置


def test_resolve_uses_local_voice_once_loaded_and_edge_until_then(tmp_path):
    t, _ = make(tmp_path, engine=engine_at(tmp_path))
    s = vc.VoiceSettings(tts="local", tts_voice="voxcpm2:su")
    r = vc.resolve(s, {}, tts_state=t)["tts"]
    assert r["id"] == "edge" and r["instead_of"] == "local" and "下载" in r["why"] and r["local_voice"] == "voxcpm2:su"
    put_models(t, "voxcpm2")
    put_refs(t)
    r = vc.resolve(s, {}, tts_state=t)["tts"]
    assert r["id"] == "edge" and "加载" in r["why"]               # 下好了、还没开
    assert t.start("voxcpm2")
    r = vc.resolve(s, {}, tts_state=t)["tts"]
    assert r["id"] == "local" and r["ready"] and r["base_url"] == f"http://127.0.0.1:{lt.PORT}"
    assert r["model"] == "voxcpm2" and r["ref"].endswith("su.wav") and r["ref_text"] == ""
    assert r["extra"] == {"seed": 42, "flow_steps": 16}                         # 默认“细”
    fast = vc.resolve(vc.VoiceSettings(tts="local", tts_voice="voxcpm2:su", tts_quality="best"), {}, tts_state=t)["tts"]
    assert fast["extra"]["flow_steps"] == 24
    assert vc.problems({"stt": {"id": "local", "ready": True}, "tts": r}) == []
    # 老设置还在用 Edge：换成本机朗读（他嫌 Edge 不好听）；设置过一次（tts_v 2）以后他再选 Edge 就不动
    old = vc.VoiceSettings.from_local({"voice": {"tts": "edge", "tts_voice": "zh-CN-XiaoyiNeural"}})
    assert old.tts == "local" and old.tts_voice == ""
    assert vc.VoiceSettings.from_local({"voice": {**old.to_local(), "tts": "edge"}}).tts == "edge"
    info = vc.public_info(s, {}, lambda k: k, None, t)
    assert info["local_tts"]["models"]["voxcpm2"]["downloaded"] and info["tts_now"].startswith("本机 VoxCPM2")
    assert info["tts_providers"][0]["id"] == "local" and [v["id"] for v in info["voices"]["local"]] == [lt.DEFAULT_VOICE]   # 预设不列出来，只留默认的
    assert [q["id"] for q in info["qualities"]] == ["fast", "fine", "best"]


@needs_voice
def test_local_tts_streams_her_cloned_voice_at_24k(tmp_path):
    from yuandai.voice_pipeline import LocalLlamaTTS, make_tts, preview_tts

    seen = []
    ref = tmp_path / "sweet.wav"
    ref.write_bytes(lt.make_wav(pcm_tone(1.0, 24000), 24000))
    tts = {"id": "local", "name": "本机朗读", "base_url": f"http://127.0.0.1:{lt.PORT}", "model": "voxcpm2",
           "voice": "voxcpm2:sweet", "ref": str(ref), "ref_text": "", "extra": {"seed": 42, "flow_steps": 24}}

    async def go():
        svc = make_tts(tts, lambda ev: None, transport=fake_server(seen, 48000))
        assert isinstance(svc, LocalLlamaTTS)
        chunks = [c async for c in svc.synthesize("（轻声）你回来啦？")]
        n = len(seen)
        quiet = [c async for c in svc.synthesize("（轻笑）……")]      # 没什么可念的：一小段静音，不问引擎
        assert len(seen) == n and quiet and not any(b for c in quiet for b in c)
        await svc._client.aclose()
        return chunks
    chunks = asyncio.run(go())
    assert sum(map(len, chunks)) == 24000 * 2                     # 48 kHz 的一秒 → 24 kHz 的一秒
    body = seen[-1]
    assert body["input"] == "你回来啦？"                           # 开头括号里的字 VoxCPM2 会当成声音描述：去掉
    assert body["stream"] is True and body["response_format"] == "pcm16" and body["seed"] == 42 and "lang" not in body
    assert base64.b64decode(body["speaker_ref_b64"]) == ref.read_bytes() and "speaker_ref_text" not in body
    assert body["n_predict"] == lt.max_frames("voxcpm2", "你回来啦？") and body["flow_steps"] == 24
    wav = asyncio.run(preview_tts(tts, "嗯，我在呢。", transport=fake_server(seen, 24000)))
    with wave.open(io.BytesIO(wav), "rb") as w:
        assert w.getframerate() == 24000 and w.getnframes() == 24000
    assert seen[-1]["flow_steps"] == 24                           # 语音条、试听：按他选的念得多细
    # 打电话：最多 CALL_STEPS 步（要快开口）
    asyncio.run(make_tts(tts, lambda ev: None, transport=fake_server(seen), call=True)._client.aclose())
    assert make_tts(tts, lambda ev: None, call=True)._extra["flow_steps"] == lt.CALL_STEPS
    # 朗读引擎没开：说清楚
    svc = make_tts(tts, lambda ev: None, transport=fake_server(seen))
    assert "本机朗读还没开好" in svc.explain(httpx.ConnectError("refused"))
    asyncio.run(svc._client.aclose())


@needs_voice
def test_silent_sentence_is_reported_and_does_not_mute_the_call(monkeypatch):
    """12-03：电话里几句没出声，Pipecat 默认连着 3 句就把朗读判死（这通电话剩下的只剩文字）。
    现在不判死；朗读引擎回了 200 却没声音，记一条“本机朗读没出声”（哪句、引擎回了什么）发到云端。"""
    from yuandai import diagnostics
    from yuandai.voice_pipeline import make_tts

    told = []
    monkeypatch.setattr(diagnostics, "report", lambda *a, **k: told.append((a, k)) or True)
    tts = {"id": "local", "name": "本机朗读", "base_url": f"http://127.0.0.1:{lt.PORT}", "model": "voxcpm2",
           "voice": "voxcpm2:sweet", "ref": "", "ref_text": "", "extra": {"seed": 42}}
    empty = httpx.MockTransport(lambda req: httpx.Response(200, headers={"content-type": "audio/pcm;rate=48000"},
                                                           content=b""))

    async def go():
        svc = make_tts(tts, lambda ev: None, transport=empty, call=True)
        assert svc._max_consecutive_zero_audio_contexts == 0          # 不会因为几句没声音整通电话哑掉
        chunks = [c async for c in svc.synthesize("嗯……")]
        await svc._client.aclose()
        return chunks
    assert asyncio.run(go()) == []
    (where, message, detail), kw = told[0]
    assert where == "本机朗读没出声" and "HTTP 200" in message and "收到 0 字节" in message
    assert "嗯……" in detail and kw["kind"] == "voice"


# ---------------------------------------------------------------- 用一句话描述做她的声音（#105）


def test_design_makes_a_reference_from_his_words(tmp_path):
    seen = []
    t, popen = make(tmp_path, engine=engine_at(tmp_path), seen=seen)
    with pytest.raises(RuntimeError, match="准备本机朗读"):
        t.design("清甜", 7, "my-abc123")                          # 还没下 VoxCPM2
    put_models(t, "voxcpm2")
    with pytest.raises(RuntimeError, match="想要什么样的声音"):
        t.design(" （） ", 7, "my-abc123")
    with pytest.raises(RuntimeError, match="编号"):
        t.design("清甜", 7, "../evil")
    t.design("二十出头的女生（声音清甜）\n有点慵懒", 4242, "my-abc123")
    body = seen[-1]
    assert body["input"] == "(二十出头的女生 声音清甜 有点慵懒)" + lt.REF_TEXT and body["seed"] == 4242
    assert lt.MODELS["voxcpm2"]["model"][0] in " ".join(popen.calls[-1])
    with wave.open(str(t.ref_path("my-abc123")), "rb") as w:
        assert w.getframerate() == 24000
    assert t.has_ref("my-abc123") and t.target() == t.want            # 做完不再占着：tick 换回他选的
    # 编号不对的当成默认
    assert lt.split_voice("voxcpm2:my-abc123") == ("voxcpm2", "my-abc123")
    assert lt.split_voice("voxcpm2:my-zz") == ("voxcpm2", lt.VOICES[0][0])
    t.forget("my-abc123")
    assert not t.has_ref("my-abc123")
    ok, why = t.voice_ready("voxcpm2:my-abc123")
    assert not ok


def test_design_many_with_his_line_and_style_carried_into_every_sentence(tmp_path):
    seen, got = [], []
    t, _ = make(tmp_path, engine=engine_at(tmp_path), seen=seen)
    put_models(t, "voxcpm2")
    line = "嗯～你回来啦（小声）……人家等你好久了嘛，过来抱抱我好不好呀"
    made = t.design_many("慵懒的年轻女生，气声多", [(11, "my-aaaaaa"), (22, "my-bbbbbb"), (33, "my-cccccc")],
                         line=line, style="语速很慢，懒洋洋地撒娇", progress=lambda i, n: got.append((i, n)))
    assert made == ["my-aaaaaa", "my-bbbbbb", "my-cccccc"] and got == [(1, 3), (2, 3), (3, 3)]
    clean = "嗯～你回来啦……人家等你好久了嘛，过来抱抱我好不好呀"              # 括号里的去掉（会被当成描述）
    assert [b["seed"] for b in seen[-3:]] == [11, 22, 33]
    assert all(b["input"] == "(慵懒的年轻女生，气声多)" + clean for b in seen[-3:])
    # VoxCPM2 每句话带语气（参考录音的文字它不用）
    x = t.info("voxcpm2:my-bbbbbb")
    assert x["style"] == "语速很慢，懒洋洋地撒娇" and x["ref_text"] == "" and x["ref"].endswith("my-bbbbbb.wav")
    assert t.meta("my-bbbbbb")["line"] == clean
    assert t.info("voxcpm2:whisper")["voice"] == "voxcpm2:su"                # 删掉的预设：用酥酥
    assert t.info("voxcpm2:su")["style"] == lt.PRESET_STYLES["su"]          # 12-03 新预设每句都带撩人的语气
    # 念的话太短：用默认那句
    assert lt.clean_line("嗯嗯") == lt.REF_TEXT and lt.clean_line("") == lt.REF_TEXT
    t.forget("my-bbbbbb")
    assert not t.meta_path("my-bbbbbb").exists() and t.meta("my-bbbbbb") == {}
    # 合成时：开头带“(语气)”，最多生成多少帧还是按要说的字算
    from yuandai import voice_pipeline as vp
    bodies = []

    def handler(req):
        bodies.append(json.loads(req.content))
        return httpx.Response(200, content=pcm_tone(0.2, 24000), headers={"content-type": "audio/pcm;rate=24000"})
    tts = vp.LocalLlamaTTS(base_url="http://127.0.0.1:1", ref=x["ref"], style=x["style"], model="voxcpm2",
                           voice="voxcpm2:my-aaaaaa", extra={}, transport=httpx.MockTransport(handler))

    async def go():
        return [p async for p in tts.synthesize("(乱写的)好呀，我陪你。")]
    assert asyncio.run(go())
    assert bodies[0]["input"] == "(语速很慢，懒洋洋地撒娇)好呀，我陪你。"
    assert bodies[0]["n_predict"] == lt.max_frames("voxcpm2", "好呀，我陪你。")


def test_designed_voices_in_settings_and_picker():
    s = vc.VoiceSettings.from_local({"voice": {"tts": "local", "local_voices": [
        {"id": "my-aaaaaa", "name": "第一", "desc": "温柔", "seed": 1},
        {"id": "bad", "name": "坏的"},
        {"id": "my-bbbbbb", "name": "第二", "desc": "慵懒", "seed": 2}]}})
    assert [v["id"] for v in s.local_voices] == ["my-aaaaaa", "my-bbbbbb"]
    local = vc.voices_for(s)["local"]
    assert [(v["id"], v["name"]) for v in local[:2]] == [("voxcpm2:my-bbbbbb", "第二"), ("voxcpm2:my-aaaaaa", "第一")]
    assert len(local) == 2 and lt.DEFAULT_VOICE == "voxcpm2:su"     # 预设不再列出来（12-03 他：“预设的声音还在”）
    # 没选过 / 选着预设 / 选的那个删了：换成他最新做的那个
    assert s.tts_voice == "voxcpm2:my-bbbbbb"
    for old in ("voxcpm2:su", "voxcpm2:whisper", "voxcpm2:my-cccccc"):
        assert vc.VoiceSettings.from_local({"voice": {**s.to_local(), "tts_voice": old}}).tts_voice == "voxcpm2:my-bbbbbb"
    assert vc.VoiceSettings.from_local({"voice": {**s.to_local(), "tts_voice": "voxcpm2:my-aaaaaa"}}).tts_voice == "voxcpm2:my-aaaaaa"
    assert vc.VoiceSettings.from_local({"voice": {**s.to_local(), "tts": "edge", "tts_voice": "zh-CN-XiaoyiNeural"}}
                                       ).tts_voice == "zh-CN-XiaoyiNeural"          # 用别家的不动
    assert vc.VoiceSettings.from_local({"voice": s.to_local()}).local_voices == s.local_voices
    assert lt.clean_desc("x" * 500) == "x" * lt.DESIGN_MAX


# ---------------------------------------------------------------- 2026-12-01：Qwen3-TTS 他说效果不好、不要了；VoxCPM2 念细一点


def test_old_qwen_files_are_deleted_and_his_old_choice_moves_to_voxcpm2(tmp_path):
    models = tmp_path / "data" / "voice" / "tts" / "models"
    models.mkdir(parents=True)
    for name in lt.OLD_FILES:
        (models / name).write_bytes(b"x" * 10)
    (models / (lt.OLD_FILES[0] + ".part")).write_bytes(b"x")
    keep = models / lt.MODELS["voxcpm2"]["model"][0]
    keep.write_bytes(b"y")
    make(tmp_path, engine=engine_at(tmp_path))                    # 一开就删
    assert sorted(p.name for p in models.iterdir()) == [keep.name]
    # 以前选的是 Qwen3-TTS 念的他做的声音：同一个声音换成 VoxCPM2 念；以前只删了 VoxCPM2 那份的（hidden）现在照样列出来
    s = vc.VoiceSettings.from_local({"voice": {"tts": "local", "tts_voice": "qwen3tts:my-aaaaaa", "tts_v": 2, "local_voices": [
        {"id": "my-aaaaaa", "name": "懒 1（我喜欢的）", "desc": "慵懒", "seed": 1, "hidden": ["voxcpm2"]}]}})
    assert s.tts_voice == "voxcpm2:my-aaaaaa" and "hidden" not in s.local_voices[0]
    assert [v["id"] for v in vc.voices_for(s)["local"]][0] == "voxcpm2:my-aaaaaa"
    assert vc.VoiceSettings.from_local({"voice": {"tts": "local", "tts_voice": "qwen3tts:whisper", "voice_v": 2}}
                                       ).tts_voice == "voxcpm2:su"        # “悄悄”删掉了：换成酥酥
    assert vc.VoiceSettings.from_local({"voice": {"tts_quality": "best"}}).tts_quality == "best"
    assert vc.VoiceSettings.from_local({"voice": {"tts_quality": "乱写"}}).tts_quality == lt.DEFAULT_QUALITY


@needs_voice
def test_voice_note_that_runs_long_is_said_again_with_another_seed(tmp_path):
    """VoxCPM2 偶尔停不下来、把几个字念好几遍（念到帧数上限）：语音条、试听换个种子再念一次。"""
    from yuandai.voice_pipeline import preview_tts, ran_long
    seeds = []
    text = "嗯，我在呢。"
    limit = lt.max_frames("voxcpm2", text) * lt.MODELS["voxcpm2"]["frame_ms"] / 1000

    def handler(req):
        body = json.loads(req.content)
        seeds.append(body["seed"])
        secs = limit if len(seeds) == 1 else 1.0                  # 第一次念到了上限（在重复），第二次正常
        return httpx.Response(200, content=pcm_tone(secs, 24000), headers={"content-type": "audio/pcm;rate=24000"})
    tts = {"id": "local", "name": "本机朗读", "base_url": "http://127.0.0.1:1", "model": "voxcpm2", "voice": "voxcpm2:soft",
           "ref": "", "ref_text": "", "extra": {"seed": 42, "flow_steps": 16}}
    wav = asyncio.run(preview_tts(tts, text, transport=httpx.MockTransport(handler)))
    assert seeds == [42, 49]
    with wave.open(io.BytesIO(wav), "rb") as w:
        assert w.getnframes() == 24000                            # 用的是第二次的
    assert ran_long(tts, text, int(limit * 24000) * 2) and not ran_long(tts, text, 24000 * 2)
    assert not ran_long({**tts, "id": "edge"}, text, 10 ** 9)     # 别的朗读不管


def test_engine_problem_is_shown_instead_of_loading_forever(tmp_path, small_models):
    """引擎没有 / 太老时 tick 不开：以前不写原因，设置页和通话一直说“正在加载”（他说“声音模型加载不了”）。"""
    t, popen = make(tmp_path, engine=None)
    put_models(t, "voxcpm2")
    put_refs(t)
    t.tick("voxcpm2")
    assert popen.calls == []
    ok, why = t.voice_ready("voxcpm2:sweet")
    assert not ok and "正在加载" not in why and "引擎" in why
    old = engine_at(tmp_path, "b9000")
    t.engine = lambda: old
    t.tick("voxcpm2")
    ok, why = t.voice_ready("voxcpm2:sweet")
    assert not ok and "太老" in why and "b9000" in why
    t.engine = lambda: engine_at(tmp_path)                       # 有了新引擎：开起来，原因清掉
    t.tick("voxcpm2")
    assert t.ready("voxcpm2") and t.error == "" and t.voice_ready("voxcpm2:sweet") == (True, "")


def test_installed_counts_as_ready_with_one_voice(tmp_path, small_models):
    """12-05 他：本机朗读已经装好了，还一直显示“准备本机朗读”。网页按“预设声音有 3 个”判断，
    12-03 预设只剩酥酥一个，永远凑不够。现在由后端判断：引擎够新、模型下完、至少一个能用的声音。"""
    t, _ = make(tmp_path, engine=engine_at(tmp_path))
    s = t.status()
    assert not s["ready"] and not s["models_ok"]                     # 什么都没有：要准备
    put_models(t, "voxcpm2")
    s = t.status()
    assert not s["ready"] and s["models_ok"]                         # 模型下好了、还没有声音：只差做声音
    put_refs(t)                                                      # 只有预设的酥酥
    assert len(t.status()["voices"]) == 1 and t.status()["ready"] and t.prepared()
    t.ref_path("su").unlink()                                        # 只有他自己做的声音也算
    (t.root / "voices" / "my-abc123.wav").write_bytes(lt.make_wav(pcm_tone(2.0, 24000), 24000))
    assert t.status()["ready"]
    # 引擎太老：模型和声音都在也要准备（换引擎）
    old, _ = make(tmp_path, engine=engine_at(tmp_path, "b9000"))
    assert old.status()["models_ok"] and not old.status()["ready"]


def test_preparing_again_when_installed_downloads_nothing(tmp_path, small_models):
    """装好了再点一次：已经下好的不重下、做过的声音不重做（不碰网络，不开 VoxCPM2）。"""
    seen: list = []
    t, popen = make(tmp_path, engine=engine_at(tmp_path), seen=seen)
    put_models(t, "voxcpm2")
    put_refs(t)
    lt.LocalTTS.real_prepare(t, wait=True)
    assert t.job["done"] and not t.job["error"], t.job
    assert seen == [] and popen.calls == [], (seen, popen.calls)

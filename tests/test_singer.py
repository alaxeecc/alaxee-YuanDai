"""12-03 他说“她不会唱歌”：本机 ACE-Step 1.5（audio.cpp）真的唱出来（singer.py）。引擎、模型、网络全是假的。"""
from __future__ import annotations

import io
import json
import subprocess
import wave
import zipfile
from pathlib import Path

import httpx
import pytest

from yuandai import expressive as ex
from yuandai import singer as sg
from yuandai.agent import Agent
from yuandai.config import Settings
from yuandai.models import MockLLM


def song_wav(seconds: float = 2.0, rate: int = 48000) -> bytes:
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(2)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(b"\x01\x00" * 2 * int(rate * seconds))
    return buf.getvalue()


class FakeCli:
    """假的 audiocpp_cli：记下命令行，按 --out 写一首歌；fail_on 里的后端失败。"""

    def __init__(self, fail_on=(), timeout_on=()):
        self.calls: list[list[str]] = []
        self.kw: list[dict] = []
        self.fail_on, self.timeout_on = set(fail_on), set(timeout_on)

    def __call__(self, cmd, **kw):
        self.calls.append(cmd)
        self.kw.append(kw)
        backend = cmd[cmd.index("--backend") + 1]
        if backend in self.timeout_on:
            raise subprocess.TimeoutExpired(cmd, kw.get("timeout"))
        if backend in self.fail_on:
            return subprocess.CompletedProcess(cmd, 1, "", "ggml_vulkan: Device memory allocation failed\nerror: out of memory")
        Path(cmd[cmd.index("--out") + 1]).write_bytes(song_wav())
        return subprocess.CompletedProcess(cmd, 0, "done", "")


def ready_singer(tmp_path, cli=None, free=16.0, ref=True) -> sg.Singer:
    data = tmp_path / "data"
    r = data / "voice" / "tts" / "voices" / "tease.wav"
    if ref:
        r.parent.mkdir(parents=True, exist_ok=True)
        r.write_bytes(song_wav(1.0, 24000))
    s = sg.Singer(data, ref=lambda: r if ref else None, gpu=lambda: (free, "AMD Radeon RX 9060 XT"),
                  runner=cli or FakeCli())
    exe = s.root / "engine" / sg.ENGINE_TAG / "bin" / "audiocpp_cli.exe"
    exe.parent.mkdir(parents=True, exist_ok=True)
    exe.write_bytes(b"MZ")
    s.model_path.parent.mkdir(parents=True, exist_ok=True)
    s.model_path.write_bytes(b"GGUF")
    return s


def opt(cmd: list[str], name: str) -> list[str]:
    return [cmd[i + 1] for i, x in enumerate(cmd) if x == name]


def test_sings_on_the_gpu_in_her_voice(tmp_path):
    cli = FakeCli()
    s = ready_singer(tmp_path, cli)
    assert s.ready() and s.status() == "能唱"
    got = s.sing("[verse]\n今天的风有点甜\n你在我身边\n[chorus]\n想你想你一整天", "慢一点的钢琴情歌", 40)
    assert ex.VOICE_NAME.match(got["file"]) and (s.media_dir / got["file"]).is_file()   # 和语音条一样的名字：网页能放
    assert got["backend"] == "vulkan" and got["same_voice"] and got["seconds"] == 2.0
    assert s.count == 1 and s.sung == [got["file"]] and not list(s.media_dir.glob("*.part.wav"))
    cmd = cli.calls[0]
    assert cmd[0].endswith("audiocpp_cli.exe") and opt(cmd, "--family") == ["ace_step"]
    assert opt(cmd, "--model") == [str(s.model_path)] and opt(cmd, "--task-route") == ["text2music"]
    assert opt(cmd, "--device-name") == ["AMD Radeon RX 9060 XT"]       # 按名字选显卡（第一个可能是核显）
    assert opt(cmd, "--language") == ["zh"] and opt(cmd, "--duration-seconds") == ["40"]
    assert opt(cmd, "--lyrics")[0].startswith("[verse]\n今天的风有点甜")
    text = opt(cmd, "--text")[0]
    assert text.startswith(sg.VOICE_CAPTION) and "慢一点的钢琴情歌" in text   # 她的声音（他要的甜、害羞、撩）+ 她写的曲风
    reqs = opt(cmd, "--request-option")
    assert "use_cot_caption=false" in reqs and any(r.startswith("reference_audio=") and r.endswith("tease.wav") for r in reqs)
    assert "ace_step.mem_saver=true" in opt(cmd, "--session-option")
    assert cli.kw[0]["timeout"] == sg.GPU_TIMEOUT


def test_gpu_busy_uses_cpu_and_gpu_failure_falls_back(tmp_path):
    cli = FakeCli()
    s = ready_singer(tmp_path, cli, free=4.0)                  # 本机大脑占着显卡：用 CPU 慢慢唱，不去关它
    got = s.sing("我想唱给你听\n轻轻的晚风", "")
    cmd = cli.calls[0]
    assert got["backend"] == "cpu" and opt(cmd, "--backend") == ["cpu"] and opt(cmd, "--threads")
    assert not opt(cmd, "--device-name") and cli.kw[0]["timeout"] == sg.CPU_TIMEOUT
    assert opt(cmd, "--duration-seconds") == [str(sg.SECONDS_DEFAULT)] and sg.DEFAULT_STYLE in opt(cmd, "--text")[0]
    cli2 = FakeCli(fail_on={"vulkan"})
    s2 = ready_singer(tmp_path / "b", cli2)
    got = s2.sing("显卡唱不动\n就换一个办法", "", 999)
    assert [opt(c, "--backend")[0] for c in cli2.calls] == ["vulkan", "cpu"] and got["backend"] == "cpu"
    assert opt(cli2.calls[0], "--duration-seconds") == [str(sg.SECONDS_MAX)]


def test_failure_says_why_and_leaves_no_half_file(tmp_path):
    s = ready_singer(tmp_path, FakeCli(fail_on={"vulkan", "cpu"}))
    with pytest.raises(sg.SingError, match="out of memory"):
        s.sing("唱不出来的歌\n真可惜", "")
    assert not list(s.media_dir.glob("*.wav")) and s.count == 0 and not s.singing
    assert "audiocpp_cli" in (s.root / "sing.log").read_text(encoding="utf-8")
    s2 = ready_singer(tmp_path / "t", FakeCli(timeout_on={"cpu"}), free=0)
    with pytest.raises(sg.SingError, match="还没唱完"):
        s2.sing("太慢了\n唱不完", "")
    with pytest.raises(sg.SingError, match="歌词"):
        s2.sing("[verse]\n  ", "")


def test_lyrics_cleaned_and_english_detected():
    assert sg.clean_lyrics("**第一句**\n\n\n\n第二句") == "[verse]\n第一句\n\n第二句"
    assert sg.clean_lyrics("[chorus]\nla la") == "[chorus]\nla la"
    assert not sg.is_chinese("hold me close tonight") and sg.is_chinese("轻轻的晚风吹过")
    assert sg.caption("x" * 500).endswith("x" * sg.STYLE_MAX)
    assert sg.asset_name("win32").endswith("windows-x64-vulkan.zip") and sg.ENGINE_TAG in sg.asset_name("win32")


def test_not_ready_tool_starts_preparing_and_is_honest(tmp_path):
    s = sg.Singer(tmp_path / "data", runner=FakeCli())
    started = []
    s.prepare = lambda wait=False: started.append(1)
    tool = sg.sing_tool(lambda: s)
    out = tool.fn(lyrics="你是我唯一\n想要的了解")
    assert started == [1] and "别把歌词打出来假装在唱" in out and "10 GB" in s.status()
    assert sg.sing_tool(lambda: None).fn(lyrics="x") .startswith("现在不能唱")


def test_tool_reply_tells_her_to_send_the_song(tmp_path):
    s = ready_singer(tmp_path, ref=False)
    out = sg.sing_tool(lambda: s).fn(lyrics="晚安晚安\n做个好梦", style="摇篮曲", seconds=20)
    assert "【歌：voice-" in out and "模型自己的女声" in out and "原歌词配新曲子" in out


def test_prepare_downloads_engine_and_model(tmp_path, monkeypatch):
    zbuf = io.BytesIO()
    with zipfile.ZipFile(zbuf, "w") as z:
        z.writestr("audio-v0.9.7/bin/audiocpp_cli.exe", b"MZ")
        z.writestr("audio-v0.9.7/bin/ggml-vulkan.dll", b"dll")
    zbytes = zbuf.getvalue()
    gguf = b"GGUF" + b"\0" * 1000
    name = "audio-v0.9.7-bin-windows-x64-vulkan.zip"
    monkeypatch.setattr(sg, "asset_name", lambda platform=None: name)
    seen = []

    def handle(req: httpx.Request) -> httpx.Response:
        seen.append(str(req.url))
        if req.url.host == "api.github.com":
            return httpx.Response(200, json={"tag_name": "v0.9.7", "assets": [
                {"name": name, "size": len(zbytes), "browser_download_url": f"https://github.com/x/{name}"}]})
        if req.url.path.endswith(name):
            return httpx.Response(200, content=zbytes)
        if "/api/models/" in req.url.path:
            return httpx.Response(200, json=[{"path": f"{sg.MODEL_DIR}/{sg.MODEL_FILE}", "size": 99,
                                              "lfs": {"size": len(gguf), "oid": ""}}])
        if req.url.path.endswith(sg.MODEL_FILE):
            return httpx.Response(200, content=gguf)
        return httpx.Response(404)

    s = sg.Singer(tmp_path / "data", transport=httpx.MockTransport(handle), runner=FakeCli())
    assert not s.ready()
    s.prepare(wait=True)
    assert not s.job.get("error"), s.job
    assert s.ready() and s.model_path.read_bytes() == gguf and s.engine_path().name == "audiocpp_cli.exe"
    assert any("hf-mirror.com" in u for u in seen) and not (s.root / "downloads" / name).exists()


# ---------------------------------------------------------------- 接到聊天里


def test_song_marker_and_media(tmp_path):
    text, media = ex.split_media("唱好啦～\n【歌：voice-20261203-120000-abcdef.wav】")
    assert text == "唱好啦～" and media == {"song": "voice-20261203-120000-abcdef.wav"}
    assert ex.media_at_start("【歌：voice-20261203-120000-abcdef.wav】\n后面") > 0 and ex.maybe_media("【歌：voi")
    assert "【歌：a.wav】" in ex.context_marks("唱好啦", {"song": {"file": "a.wav"}})


def make_agent(tmp_path, singer):
    a = Agent(Settings(working_dir=tmp_path, data_dir=tmp_path / "data"), MockLLM([]))
    a.singer = singer
    return a


def test_agent_sends_the_song_even_if_she_forgets_the_marker(tmp_path):
    s = ready_singer(tmp_path)
    a = make_agent(tmp_path, s)
    assert "sing" in a.tools.all_tools()
    a._sung_before = 0
    got = s.sing("给你唱\n小星星", "")
    notes = []
    a.voice_note = lambda say: notes.append(say) or {"file": "voice-x.wav", "seconds": 1}
    answer, media = a._send_media("唱给你听啦", {"voice": True}, lambda _r: None)
    assert media["song"]["file"] == got["file"] and media["song"]["seconds"] == 2.0
    assert "voice" not in media and notes == []                  # 唱了歌就不再录一条语音条
    a._sung_before = s.count
    _a, media = a._send_media("好", {"song": "../../etc/passwd"}, lambda _r: None)
    assert "song" not in media                                   # 不是她唱的文件不发


def test_prompt_is_honest_about_singing(tmp_path):
    s = sg.Singer(tmp_path / "data", runner=FakeCli())
    a = make_agent(tmp_path, s)
    text = a._expressive_prompt()
    assert "唱不了" in text and "文字不是唱歌" in text           # 以前：把歌词打出来说“唱了”
    a.singer = ready_singer(tmp_path / "r")
    text = a._expressive_prompt()
    assert "你会唱歌" in text and "【歌：文件名】" in text and "唱不了" not in text


def test_tool_registered_only_with_a_singer(tmp_path):
    a = Agent(Settings(working_dir=tmp_path, data_dir=tmp_path / "data"), MockLLM([]))
    assert "sing" not in a.tools.all_tools()
    a.singer = sg.Singer(tmp_path / "data", runner=FakeCli())
    assert "sing" in a.tools.all_tools()
    json.dumps(a.tools.schemas())

"""运行账本第二批补齐（12-09）：语音（朗读 / 识别）、自己上网、Skills 成功、云同步有改动才记。

账本记了什么，云端体检（checkup.check_caps）就能看见什么；失败照例每小时只记一条（fell_back）。
这里全部替换掉真实网络 / 模型，只验证“什么时候记一笔、带什么字段”。
语音相关用例没装语音组件（requirements-voice.txt）时自动跳过。
"""
from __future__ import annotations

import asyncio
from types import SimpleNamespace as NS

import pytest

from yuandai import checkup as health

needs_voice = pytest.mark.skipif(
    __import__("importlib.util", fromlist=["util"]).find_spec("pipecat") is None,
    reason="没装语音组件（requirements-voice.txt）")


# ---------------------------------------------------------------- 云同步：有改动才记 used（每 15 秒醒一次的空转不进账本）

def test_cloud_sync_used_only_when_something_shipped(monkeypatch):
    from yuandai import pi_cloud
    seen = []
    monkeypatch.setattr(health, "mark", lambda run, cap, outcome, why="", **d: seen.append((cap, outcome, d)))
    monkeypatch.setattr(health, "_TOLD", {})

    used = []
    for applied in (0, 3):
        memory = NS(flush=lambda client: {"applied": applied}, wake=None, refresh=lambda client: {})
        sync = pi_cloud.PISync(memory, NS(ship=lambda c: None), lambda: None)
        assert sync.cycle(NS(signed_in=True)) is True
        used = [s for s in seen if s[1] == "used"]
    assert used == [("cloud_sync", "used", {"applied": 3})]


# ---------------------------------------------------------------- Skills：加载成功也记 used

def test_skills_load_marks_used(monkeypatch):
    import yuandai.agent as agent_mod
    seen = []
    monkeypatch.setattr(health, "mark", lambda run, cap, outcome, why="", **d: seen.append((cap, outcome, d)))

    run = NS(event=lambda *a, **d: None)
    skill = NS(name="做报价表", version="3", model="", source="user",
               fingerprint=lambda: "fp123", criteria=lambda: [])
    agent_mod.Agent._skill_loaded(object(), run, None, skill)   # self 用不到（skill.model != "strong"）
    assert seen == [("skills", "used", {"name": "做报价表", "version": "3"})]


# ---------------------------------------------------------------- 自己上网：搜索

def test_web_search_marks_tavily_ok_and_error(monkeypatch):
    from yuandai import tools as tools_mod
    import yuandai.net as net_mod
    seen = []
    monkeypatch.setattr(health, "mark", lambda run, cap, outcome, why="", **d: seen.append((cap, outcome, why, d)))
    settings = NS(search_provider="tavily", tavily_api_key="tv-test")
    reg = tools_mod.ToolRegistry(settings)

    class R:
        def __init__(self, code):
            self.status_code, self.text = code, ""
        def json(self):
            return {"results": [{"title": "t", "url": "https://a.example/", "content": "c"}]}

    monkeypatch.setattr(net_mod, "NET", NS(post=lambda *a, **k: R(200)))
    assert "t" in reg._web_search("远黛")
    assert seen == [("web", "used", "", {"which": "search", "provider": "tavily", "hits": 1})]

    seen.clear()
    monkeypatch.setattr(net_mod, "NET", NS(post=lambda *a, **k: R(500)))
    assert reg._web_search("远黛").startswith("错误：Tavily 返回 500")
    assert seen and seen[0][1] == "failed" and seen[0][3]["provider"] == "tavily"

    seen.clear()
    def boom(*a, **k):
        raise RuntimeError("连不上")
    monkeypatch.setattr(net_mod, "NET", NS(post=boom))
    assert reg._web_search("远黛").startswith("错误：Tavily 搜索失败")
    assert seen and seen[0][1] == "failed" and "连不上" in seen[0][2]


def test_web_search_duckduckgo_and_bing_marks(monkeypatch):
    from yuandai import tools as tools_mod
    import yuandai.net as net_mod
    seen = []
    monkeypatch.setattr(health, "mark", lambda run, cap, outcome, why="", **d: seen.append((cap, outcome, why, d)))
    settings = NS(search_provider="duckduckgo", tavily_api_key="")
    reg = tools_mod.ToolRegistry(settings)

    DDG = ('<a class="result__a" href="https://a.example/">标题</a>'
           '<a class="result__snippet">摘要</a>')

    class DDGResp:
        text = DDG
        def raise_for_status(self):
            pass

    class FakeDDG:
        proxy = staticmethod(lambda: None)
        reachable = staticmethod(lambda url, timeout=5: True)
        get = staticmethod(lambda url, **kw: DDGResp())
    monkeypatch.setattr(net_mod, "NET", FakeDDG)
    assert "标题" in reg._web_search("远黛")
    assert seen and seen[0][3]["provider"] == "duckduckgo" and seen[0][1] == "used"

    seen.clear()

    class EmptyResp:
        text = "<html></html>"
        def raise_for_status(self):
            pass

    class FakeBing:
        proxy = staticmethod(lambda: None)
        reachable = staticmethod(lambda url, timeout=5: False)   # 不试 DDG
        get = staticmethod(lambda url, **kw: EmptyResp())
    monkeypatch.setattr(net_mod, "NET", FakeBing)
    assert reg._web_search("远黛").startswith("没有找到搜索结果")
    assert seen and seen[0][3].get("empty") is True and seen[0][1] == "used"


# ---------------------------------------------------------------- 自己上网：读网页

def test_web_fetch_marks_used_and_failed(monkeypatch):
    from yuandai import tools as tools_mod
    import yuandai.net as net_mod
    seen = []
    monkeypatch.setattr(health, "mark", lambda run, cap, outcome, why="", **d: seen.append((cap, outcome, why, d)))
    settings = NS(search_provider="duckduckgo", tavily_api_key="")
    reg = tools_mod.ToolRegistry(settings)

    class OkResp:
        text = "<html><head><title>t</title></head><body><p>你好，远黛</p></body></html>"
        def raise_for_status(self):
            pass

    class FakeOk:
        get = staticmethod(lambda url, **kw: OkResp())
    monkeypatch.setattr(net_mod, "NET", FakeOk)
    assert "你好" in reg._web_fetch("https://example.com/a")
    assert seen and seen[0][1] == "used" and seen[0][3]["host"] == "example.com"

    seen.clear()

    class _Resp:
        status_code = 403

    def blocked(url, **kw):
        e = RuntimeError("http 403")
        e.response = _Resp()
        raise e

    monkeypatch.setattr(net_mod, "NET", NS(get=blocked))
    out = reg._web_fetch("https://zhihu.com/question/1")
    assert out.startswith("错误：无法访问") and "403" in out
    assert seen and seen[0][1] == "failed" and seen[0][2] == "http 403" and seen[0][3]["host"] == "zhihu.com"


# ---------------------------------------------------------------- 语音：朗读 / 识别失败记账

@needs_voice
def test_voice_read_failure_is_marked(monkeypatch):
    seen = []
    monkeypatch.setattr(health, "mark", lambda run, cap, outcome, why="", **d: seen.append((cap, outcome, d)))

    from yuandai import voice_pipeline as vp

    class BoomTTS(vp._ChunkingTTS):
        def __init__(self):
            super().__init__(engine="fake-tts", voice="v", model="m")

        async def synthesize(self, text):
            raise RuntimeError("boom")
            yield b""

    tts = BoomTTS()
    async def _noop(*a, **k):
        return None
    tts.start_tts_usage_metrics = _noop                       # 不碰 pipecat 内部计量
    tts.stop_ttfb_metrics = _noop

    async def drain():
        return [f async for f in tts.run_tts("你好", "ctx-1")]

    frames = asyncio.run(drain())
    assert frames and "boom" in str(getattr(frames[0], "error", ""))
    assert seen and seen[0][0] == "voice_read" and seen[0][1] == "failed" and seen[0][2]["engine"] == "fake-tts"


@needs_voice
def test_voice_listen_failure_is_marked(monkeypatch):
    seen = []
    monkeypatch.setattr(health, "mark", lambda run, cap, outcome, why="", **d: seen.append((cap, outcome, d)))

    from yuandai import voice_pipeline as vp
    stt = vp.OpenAICompatSTT(base_url="http://127.0.0.1:9/v1", model="whisper",
                             report=lambda ev: None, engine="fake-stt")

    async def fake_transcribe(wav):
        raise RuntimeError("识别服务挂了")
    stt.transcribe = fake_transcribe

    async def drain():
        return [f async for f in stt.run_stt(b"RIFF")]

    frames = asyncio.run(drain())
    assert frames
    assert seen and seen[0][0] == "voice_listen" and seen[0][1] == "failed" and seen[0][2]["engine"] == "fake-stt"


@needs_voice
def test_make_tts_and_make_stt_carry_engine(monkeypatch, tmp_path):
    import yuandai.local_stt as local_stt_mod
    monkeypatch.setattr(local_stt_mod, "recognizer", lambda *a, **k: None)   # 不真的加载模型
    from yuandai import voice_pipeline as vp

    tts = vp.make_tts({"id": "edge", "voice": "zh-CN-XiaoxiaoNeural"}, lambda ev: None)
    assert tts._engine == "edge"

    stt = vp.make_stt({"id": "dashscope", "base_url": "http://127.0.0.1:9/v1", "model": "whisper",
                       "api_key": "k", "extra": {}}, lambda ev: None)
    assert stt._engine == "dashscope"

    stt_local = vp.make_stt({"id": "local", "dir": str(tmp_path / "voice" / "sensevoice")}, lambda ev: None)
    assert stt_local._engine == "local"

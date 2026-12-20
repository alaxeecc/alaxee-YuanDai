"""2026-12-15：她不只会打字——发语音条、表情包、图（expressive.py）。"""
from __future__ import annotations

import base64
import io
import json
import wave

import httpx
import pytest
from fastapi.testclient import TestClient

from yuandai.agent import Agent, plain_context
from yuandai.config import Settings
from yuandai.expressive import Stickers, looks_like_sticker, match_score, split_media
from yuandai.models import MockLLM
from yuandai.vision import Looker

PNG = base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg==")


def wav_bytes(seconds=1.0) -> bytes:
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(16000)
        w.writeframes(b"\x00\x00" * int(16000 * seconds))
    return buf.getvalue()


def make_agent(tmp_path, replies):
    work = tmp_path / "work"
    work.mkdir(exist_ok=True)
    agent = Agent(Settings(working_dir=work, data_dir=tmp_path / "data", verify="off"), llm=MockLLM(replies))
    agent.looker = Looker(lambda: None, tmp_path / "data" / "media", work)
    agent.stickers = Stickers(tmp_path / "data" / "stickers")
    return agent


def test_markers_are_taken_out_of_the_reply():
    assert split_media("【语音】\n晚安呀，早点睡") == ("晚安呀，早点睡", {"voice": True})
    assert split_media("哈哈哈\n【表情包：笑出眼泪】") == ("哈哈哈", {"sticker": "笑出眼泪"})
    assert split_media("【表情包：抱抱】") == ("", {"sticker": "抱抱"})
    assert split_media("你看\n【图片：shot.png】") == ("你看", {"image": "shot.png"})
    for x in ("我发了语音给你", "表情包是什么", "【注意】先备份", "图片在桌面上"):
        assert split_media(x) == (x, {}), x


def test_folder_stickers_are_found_by_meaning(tmp_path):
    st = Stickers(tmp_path / "stickers")
    assert st.block() == "" and st.pick("开心") is None             # 一个都没有：提示里不提，也不会发
    (tmp_path / "stickers").mkdir()
    for name in ("开心.gif", "无语.png", "抱抱.webp", "IMG_0001.jpg"):
        (tmp_path / "stickers" / name).write_bytes(PNG)
    assert st.pick("高兴")["file"] == "开心.gif"                      # 换个说法也认得
    assert st.pick("翻白眼")["file"] == "无语.png"
    assert st.pick("生气") is None                                    # 没有对得上的就不硬发
    block = st.block()
    assert "## 你收藏的表情包" in block and "- 抱抱" in block and "IMG" not in block   # 看不出意思的先不列
    st.describe_missing(lambda p: "震惊到说不出话")
    assert st.pick("震惊")["file"] == "IMG_0001.jpg"
    assert match_score("开心", "心累") < 0.4                          # 只沾一个字不算


def test_she_keeps_the_stickers_he_sends(tmp_path):
    assert looks_like_sticker("这是一个表情包，一只柴犬举着双手，配字“好耶”，表达开心。").startswith("好耶；")
    assert looks_like_sticker("一张照片：橘猫在窗台上晒太阳。") == ""
    assert looks_like_sticker("这不是表情包，是一张截图。") == ""
    agent = make_agent(tmp_path, [{"content": "好耶！"}])

    class Eyes:
        def chat(self, messages, tools=None):
            return {"role": "assistant", "content": "这是一个表情包：柴犬举手，配字“好耶”，表达开心庆祝。"}

    agent.looker.llm_getter = lambda: Eyes()
    media = tmp_path / "data" / "media"
    media.mkdir(parents=True)
    (media / "img-20261215-100000-abcdef.png").write_bytes(PNG)
    agent.chat("", images=["img-20261215-100000-abcdef.png"])
    assert agent.stickers.pick("好耶") is not None
    # 同一张不存两遍
    assert agent.stickers.add(media / "img-20261215-100000-abcdef.png", "再来一次") is None


def test_voice_note_and_sticker_go_out_with_the_reply(tmp_path):
    agent = make_agent(tmp_path, [{"content": "【语音】\n乖，快去睡吧，明天还要早起呢。\n【表情包：晚安】"},
                                  {"content": "【表情包：抱抱】"}, {"content": "【表情包：生气】"}])
    (tmp_path / "data" / "stickers").mkdir(parents=True)
    (tmp_path / "data" / "stickers" / "晚安.gif").write_bytes(PNG)
    (tmp_path / "data" / "stickers" / "抱抱.png").write_bytes(PNG)
    said = []
    agent.voice_ready = lambda: True
    agent.voice_note = lambda text: said.append(text) or {"file": "voice-20261215-220000-abcdef.wav", "seconds": 2.5}
    steps = []
    r = agent.chat("我先睡了", on_step=steps.append)
    assert r.answer == "乖，快去睡吧，明天还要早起呢。" and said == [r.answer]
    assert r.media["voice"]["seconds"] == 2.5 and r.media["sticker"]["file"] == "晚安.gif"
    assert any(s.kind == "recording" for s in steps)
    assert agent.history[-1]["media"] == r.media and agent.history[-1]["content"] == r.answer
    # 给模型看的对话里，她发过什么都还在（和她当时写的一样）
    ctx = plain_context(agent.history)[-1]["content"]
    assert ctx.startswith("【语音】\n乖") and ctx.endswith("【表情包：晚安】")   # 那一轮做了什么放在他下一句话开头
    # 只发一个表情包、不说话
    r = agent.chat("抱一下")
    assert r.answer == "" and r.media == {"sticker": {"file": "抱抱.png", "desc": "抱抱", "want": "抱抱"}}
    # 没有对得上的：把意思打出来
    r = agent.chat("哼")
    assert r.answer == "生气" and r.media == {}


def test_she_is_only_told_what_she_can_actually_send(tmp_path):
    agent = make_agent(tmp_path, [])
    prompt = agent.system_prompt(dynamic=False)
    assert "【图片：" in prompt and "【语音】" not in prompt and "【表情包：" not in prompt
    agent.voice_note, agent.voice_ready = (lambda t: None), (lambda: True)
    (tmp_path / "data" / "stickers").mkdir(parents=True)
    (tmp_path / "data" / "stickers" / "开心.gif").write_bytes(PNG)
    prompt = agent.system_prompt(dynamic=False)
    assert "【语音】" in prompt and "【表情包：" in prompt
    assert "## 你收藏的表情包" in agent.dynamic_context("嗨")
    # 打电话用的系统提示和打字一样（缓存接得上）；电话里不发这些，由说明里的规矩和 agent 里的拦截管
    assert agent.system_prompt(voice=True, dynamic=False) == prompt
    # 录不了就照常打字发
    agent.llm = MockLLM([{"content": "【语音】\n好呀"}])
    r = agent.chat("在吗")
    assert r.answer == "好呀" and r.media == {"voice_failed": "录音没成功"}     # 照常打字，说一声没录成


def test_she_can_send_a_picture_from_the_working_folder(tmp_path):
    agent = make_agent(tmp_path, [{"content": "给你看\n【图片：pics/cat.png】"}, {"content": "【图片：../secret.png】"}])
    (tmp_path / "work" / "pics").mkdir()
    (tmp_path / "work" / "pics" / "cat.png").write_bytes(PNG)
    r = agent.chat("猫呢")
    name = r.media["image"]["file"]
    assert r.answer == "给你看" and (tmp_path / "data" / "media" / name).read_bytes() == PNG
    r = agent.chat("另一张")
    assert r.media == {} and "图没发出去" in r.answer


@pytest.fixture
def env(tmp_path):
    from yuandai.server import AppState, create_app
    work = tmp_path / "work"
    work.mkdir()
    cfg = tmp_path / "config.yaml"
    cfg.write_text(f"working_dir: {work}\ndata_dir: {tmp_path / 'data'}\n", encoding="utf-8")
    state = AppState(config_path=cfg, env_path=tmp_path / ".env",
                     local_path=tmp_path / "data" / "settings.local.yaml", environ={})
    client = TestClient(create_app(state, transport=httpx.MockTransport(lambda r: httpx.Response(500))),
                        base_url="http://127.0.0.1:8765")
    client.post("/api/settings", json={"provider": "deepseek", "base_url": "https://api.deepseek.com/v1/",
                                       "model": "deepseek-chat", "api_key": "sk-good-key-1234",
                                       "working_dir": str(work), "temperature": 0.3, "permissions": {"allow_shell": False}})
    return {"client": client, "state": state, "tmp": tmp_path}


def test_web_shows_voice_notes_and_stickers(env):
    c, st, tmp = env["client"], env["state"], env["tmp"]
    stickers = tmp / "data" / "stickers"
    stickers.mkdir(parents=True)
    (stickers / "抱抱.png").write_bytes(PNG)
    wav = wav_bytes(1.5)

    def record(text):
        name = "voice-20261215-220000-abcdef.wav"
        (tmp / "data" / "media").mkdir(parents=True, exist_ok=True)
        (tmp / "data" / "media" / name).write_bytes(wav)
        return {"file": name, "seconds": 1.5}

    st.agent.voice_ready, st.agent.voice_note = (lambda: True), record
    st.agent.llm = MockLLM([{"role": "assistant", "content": "【语音】\n抱抱你，不难过了\n【表情包：抱抱】"}])
    with c.stream("POST", "/api/chat", json={"message": "今天好累"}) as resp:
        events = [json.loads(line[6:]) for line in resp.iter_lines() if line.startswith("data: ")]
    done = next(e for e in events if e["type"] == "done")
    assert done["answer"] == "抱抱你，不难过了"
    assert done["media"]["voice"]["file"] == "voice-20261215-220000-abcdef.wav"
    assert done["media"]["sticker"]["file"] == "抱抱.png"
    assert c.get("/api/media/voice-20261215-220000-abcdef.wav").content == wav
    assert c.get("/api/stickers/抱抱.png").content == PNG
    assert c.get("/api/stickers/..%2Fsettings.local.yaml").status_code == 404
    assert c.get("/api/stickers/nothing.png").status_code == 404
    assert [i["desc"] for i in c.get("/api/stickers").json()["items"]] == ["抱抱"]
    hist = c.get("/api/history").json()["messages"]
    assert hist[-1]["media"]["sticker"]["file"] == "抱抱.png"


def test_voice_note_is_recorded_with_her_voice_settings(env, monkeypatch):
    st, tmp = env["state"], env["tmp"]
    import yuandai.voice as vc
    monkeypatch.setattr(vc, "installed", lambda: {"installed": False, "missing": ["edge-tts"]})
    assert st.voice_note_ready() is False and st.voice_note("你好") is None
    monkeypatch.setattr(vc, "installed", lambda: {"installed": True, "missing": []})
    assert st.voice_note_ready() is True                        # 默认用 Edge 朗读，不用 Key
    pytest.importorskip("pipecat")
    import yuandai.voice_pipeline as vp

    async def fake_tts(tts, text, transport=None):
        assert "**" not in text
        return wav_bytes(2.0)

    monkeypatch.setattr(vp, "preview_tts", fake_tts)
    note = st.voice_note("**好呀**，等你")
    assert note["seconds"] == 2.0 and (tmp / "data" / "media" / note["file"]).is_file()


# ---------- #111：打字聊天时她也用声音回（偶尔 / 经常 / 每句都用声音、语音条自动放） ----------
def test_what_can_be_said_out_loud():
    from yuandai.expressive import voice_ok
    assert voice_ok("好呀，我也想你了～今天早点回来好不好")
    for x in ("", "看这个 https://example.com", "```py\nprint(1)\n```", "x" * 301,
              "- 买牛奶\n- 买面包\n- 交电费", "| a | b |\n|---|---|\n| 1 | 2 |"):
        assert not voice_ok(x), x


def test_how_much_she_talks_follows_his_setting(tmp_path):
    from yuandai.expressive import prompt
    assert "大多数时候还是打字" in prompt(True, False, voice_mode="sometimes")
    assert "多半发语音条" in prompt(True, False, voice_mode="often") and "【语音】" in prompt(True, False, voice_mode="often")
    assert "每句回答都会用你的声音" in prompt(True, False, voice_mode="always")
    assert "语音" not in prompt(False, False, voice_mode="always")                # 录不了就不提
    agent = make_agent(tmp_path, [])
    agent.voice_note, agent.voice_ready = (lambda t: None), (lambda: True)
    agent.chat_voice = lambda: "often"
    assert "多半发语音条" in agent.system_prompt(dynamic=False)


def test_always_mode_records_every_sayable_answer(tmp_path):
    said = []

    def record(text):
        said.append(text)
        return {"file": "voice-20270107-220000-abcdef.wav", "seconds": 2.0}
    agent = make_agent(tmp_path, [{"content": "好呀，我也想你了"}, {"content": "给你：\n```py\nprint(1)\n```"},
                                  {"content": "【语音】\n晚安呀"}])
    agent.voice_note, agent.voice_ready, agent.chat_voice = record, (lambda: True), (lambda: "always")
    r = agent.chat("想我没")
    assert r.answer == "好呀，我也想你了" and r.media["voice"]["file"].startswith("voice-") and said == ["好呀，我也想你了"]
    r = agent.chat("写个代码")
    assert "voice" not in r.media and len(said) == 1                                  # 代码照常打字
    r = agent.chat("睡了")
    assert r.answer == "晚安呀" and r.media["voice"] and said[-1] == "晚安呀"             # 自己写了【语音】也一样
    # 云端记下这句发了什么（2026-12-03：他说“不发语音条了”，云端只有文字，查不出是没录、录坏了还是电话里说的）
    done = [e for e in agent.tasks.events(r.task_id) if e["type"] == "task.completed"][-1]["data"]
    assert done["media"] == {"voice": True} and "call" not in done
    agent.chat_voice = lambda: "sometimes"                                            # 偶尔：没写【语音】就打字
    agent.llm = MockLLM([{"content": "嗯嗯"}])
    r = agent.chat("在吗")
    assert r.media == {}
    assert "media" not in [e for e in agent.tasks.events(r.task_id) if e["type"] == "task.completed"][-1]["data"]


def test_chat_voice_settings_and_autoplay(env, monkeypatch):
    c, st, tmp = env["client"], env["state"], env["tmp"]
    info = c.get("/api/voice").json()
    assert info["settings"]["chat_voice"] == "often" and info["settings"]["autoplay"] is True     # 默认：经常、自动放
    assert [x["id"] for x in info["chat_voices"]] == ["sometimes", "often", "always"]
    r = c.post("/api/voice/settings", json={"tts": "edge", "chat_voice": "always", "autoplay": False}).json()
    assert r["voice"]["settings"]["chat_voice"] == "always" and r["voice"]["settings"]["autoplay"] is False
    assert st.chat_voice() == "always" and st.agent.chat_voice() == "always"
    r = c.post("/api/voice/settings", json={"tts": "edge", "chat_voice": "乱写"}).json()
    assert r["voice"]["settings"]["chat_voice"] == "always" and r["voice"]["settings"]["autoplay"] is False   # 不认识 / 没给：不改
    import yuandai.voice as vc
    monkeypatch.setattr(vc, "installed", lambda: {"installed": True, "missing": []})
    pytest.importorskip("pipecat")
    import yuandai.voice_pipeline as vp

    async def fake_tts(tts, text, transport=None):
        return wav_bytes(1.0)
    monkeypatch.setattr(vp, "preview_tts", fake_tts)
    assert "autoplay" not in st.voice_note("好呀")
    c.post("/api/voice/settings", json={"tts": "edge", "autoplay": True})
    assert st.voice_note("好呀")["autoplay"] is True                                 # 网页看到这个就直接放


# ---------- #112：他说“她没回复语音”——“经常”不全靠她记得写【语音】；没录成要说为什么 ----------
def test_often_mode_voices_short_chat_even_without_the_mark(tmp_path):
    said = []
    agent = make_agent(tmp_path, [{"content": "嗯嗯，我在呢，刚刚在想你"}, {"content": "好的。" + "这是一段很长的说明。" * 20}])
    agent.voice_note = lambda t: said.append(t) or {"file": "voice-20270107-220000-abcdef.wav", "seconds": 2.0}
    agent.voice_ready, agent.chat_voice = (lambda: True), (lambda: "often")
    assert agent.chat("在吗").media["voice"] and said == ["嗯嗯，我在呢，刚刚在想你"]
    r = agent.chat("讲讲")                                                         # 长的：开头一两句录成语音，全文打字
    assert r.media["voice"]["part"] is True and said[-1] == r.media["voice"]["said"] and len(said[-1]) <= 90
    assert len(r.answer) > 150


# ---------- #118：他说“让她做工作好像不怎么用语音”——办事交代结果也先发一条语音说结论，细节打字 ----------
def test_spoken_lead_takes_the_sayable_opening():
    from yuandai.expressive import spoken_lead
    assert spoken_lead("写完了，放在 `data/ventures/v1/files/方案.md`。先说我查到的几件事：\n\n**看着能赚**：卖图") == "写完了，放在 方案.md。"
    assert spoken_lead("弄好了，D:\\work\\报告.docx 你打开看看。\n- 第一\n- 第二") == "弄好了，报告.docx 你打开看看。"
    for x in ("- 第一\n- 第二", "**第一种：Workers 部署**\n就是", "```py\nprint(1)\n```", "| a | b |", "", "嗯"):
        assert spoken_lead(x) == "", x


def test_work_answers_get_a_voice_note_of_the_conclusion(tmp_path):
    said = []
    long = "看完了，文件里就一句问候，没别的。\n\n细节：\n- 第一行：远黛你好\n- 编码：UTF-8\n- 大小：12 字节"
    agent = make_agent(tmp_path, [{"role": "assistant", "content": None,
                                   "tool_calls": [{"id": "c1", "name": "read_file", "arguments": {"path": "a.txt"}}]},
                                  {"role": "assistant", "content": long},
                                  {"role": "assistant", "content": '{"verdict": "pass", "reason": "读过", "problems": []}'}])
    (tmp_path / "work" / "a.txt").write_text("远黛你好", encoding="utf-8")
    agent.voice_note = lambda t: said.append(t) or {"file": "voice-20270107-220000-abcdef.wav", "seconds": 2.0}
    agent.voice_ready, agent.chat_voice = (lambda: True), (lambda: "often")
    r = agent.chat("a.txt 写了什么")
    assert said == ["看完了，文件里就一句问候，没别的。"] and r.answer == long
    assert r.media["voice"] == {"file": "voice-20270107-220000-abcdef.wav", "seconds": 2.0,
                                "said": "看完了，文件里就一句问候，没别的。", "part": True}
    agent.chat_voice = lambda: "sometimes"                                           # 偶尔：照旧只打字
    agent.llm = MockLLM([{"content": long}])
    assert agent.chat("再说说").media == {} and len(said) == 1


def test_a_failed_voice_note_says_why(tmp_path, env):
    agent = make_agent(tmp_path, [{"content": "【语音】\n好呀"}])
    agent.voice_note, agent.voice_ready = (lambda t: None), (lambda: True)
    agent.voice_error = lambda: "本机朗读：60 秒还没录好"
    assert agent.chat("在吗").media == {"voice_failed": "本机朗读：60 秒还没录好"}
    c, st = env["client"], env["state"]
    import yuandai.voice as vc
    st_why = st.voice_note_why()
    info = c.get("/api/voice").json()
    assert info["note_why"] == st_why
    r = c.post("/api/voice/note-test", json={}).json()
    if vc.installed()["installed"]:
        assert "ok" in r
    else:
        assert r == {"ok": False, "error": st_why} and "语音组件还没装好" in st_why


def test_note_test_records_with_her_voice(env, monkeypatch):
    c, st = env["client"], env["state"]
    import yuandai.voice as vc
    monkeypatch.setattr(vc, "installed", lambda: {"installed": True, "missing": []})
    pytest.importorskip("pipecat")
    import yuandai.voice_pipeline as vp

    async def boom(tts, text, transport=None):
        raise RuntimeError("连不上朗读引擎")
    monkeypatch.setattr(vp, "preview_tts", boom)
    r = c.post("/api/voice/note-test", json={}).json()
    assert r["ok"] is False and "连不上朗读引擎" in r["error"]
    st.agent.llm = MockLLM([{"role": "assistant", "content": "【语音】\n想你了"}])
    with c.stream("POST", "/api/chat", json={"message": "在吗"}) as resp:
        events = [json.loads(line[6:]) for line in resp.iter_lines() if line.startswith("data: ")]
    done = next(e for e in events if e["type"] == "done")
    assert done["answer"] == "想你了" and "连不上朗读引擎" in done["media"]["voice_failed"]   # 网页上能看到为什么

    async def ok(tts, text, transport=None):
        return wav_bytes(1.0)
    monkeypatch.setattr(vp, "preview_tts", ok)
    r = c.post("/api/voice/note-test", json={}).json()
    assert r["ok"] and r["seconds"] == 1.0 and c.get("/api/media/" + r["file"]).status_code == 200


# ---------- 2026-12-03：电话里说的也是语音条（他用“云宝”叫她，叫醒的是电话：以前聊天里只留文字） ----------
def test_call_turn_recorder_keeps_what_she_actually_said():
    pytest.importorskip("pipecat")
    from yuandai.voice_pipeline import TurnRecorder
    rec = TurnRecorder()
    pcm = b"\x01\x00" * 24000                                  # 1 秒
    rec.audio(pcm, 24000, 0.0)                                 # 问候“我在，你说”：他还没说话，不算
    assert rec.event({"type": "user", "text": "说句话我听听"}, 1.0) is None
    rec.speaking(True)
    rec.audio(pcm, 24000, 2.0)
    assert rec.event({"type": "user", "text": "再说", "more": True}, 2.5) is None    # 接着说：还是这一轮
    rec.audio(pcm, 24000, 3.0)
    rec.event({"type": "done", "ok": True, "answer": "嗯，我在呢。", "task_id": "t1"}, 3.5)
    assert rec.take(3.6) is None                               # 还在说
    rec.audio(pcm, 24000, 4.0)
    rec.speaking(False)
    assert rec.take(4.5) is None                               # 刚说完：等一下，句子之间也会停
    got = rec.take(6.0)
    assert got is not None and len(got[0]) == len(pcm) * 3 and got[1] == 24000 and got[2]["task_id"] == "t1"
    assert rec.take(9.0) is None                               # 存过了
    # 被打断后插话（interjected）的不存；没做成的不存；太短的（只“嗯”一声）不存
    rec.event({"type": "user", "text": "a"}, 10.0)
    rec.audio(pcm, 24000, 10.5)
    rec.event({"type": "done", "ok": True, "answer": "", "interjected": True}, 11.0)
    assert rec.take(20.0) is None
    rec.event({"type": "done", "ok": False, "answer": "", "error": "x"}, 21.0)
    assert rec.take(30.0) is None
    rec.event({"type": "user", "text": "b"}, 31.0)
    rec.audio(b"\x01\x00" * 100, 24000, 31.2)
    rec.event({"type": "done", "ok": True, "answer": "嗯", "task_id": "t2"}, 31.3)
    assert rec.take(40.0) is None
    # 回答交了、声音还没放完他又开口了：上一轮说了多少存多少；挂断时也一样
    rec.event({"type": "user", "text": "c"}, 41.0)
    rec.audio(pcm, 24000, 41.5)
    rec.speaking(True)
    rec.event({"type": "done", "ok": True, "answer": "好", "task_id": "t3"}, 42.0)
    got = rec.event({"type": "user", "text": "d"}, 42.5)
    assert got is not None and got[2]["task_id"] == "t3"
    rec.audio(pcm, 24000, 43.0)
    rec.event({"type": "done", "ok": True, "answer": "好的", "task_id": "t4"}, 43.5)
    assert rec.end()[2]["task_id"] == "t4" and rec.end() is None


def test_call_voice_note_turns_the_answer_into_a_voice_bar(env):
    c, st, tmp = env["client"], env["state"], env["tmp"]
    pytest.importorskip("pipecat")                                      # 没装语音组件时跳过
    pcm = b"\x01\x00" * 48000
    assert c.post("/api/voice/settings", json={"tts": "edge", "chat_voice": "always"}).is_success
    answer = "嗯，我在呢。"
    st.agent.llm = MockLLM([{"role": "assistant", "content": answer} for _ in range(2)])
    st.voice_listen = lambda *a, **kw: {"changed": False}

    def call():
        brain = c.app.state.make_voice_brain()
        steps = []
        assert brain.run("说句话我听听", steps.append) == answer
        brain.stop()
        task, = [e for e in steps if e["type"] == "task"]
        done, = [e for e in steps if e["type"] == "done"]
        assert done["ok"] and done["answer"] == answer and task["task_id"]
        assert task["task_id"] == done["task_id"] == st.agent.history[-1]["task_id"]
        return done

    first, second = call(), call()
    assert first["task_id"] != second["task_id"]
    chat_id = st.chat_id
    note = st.call_voice_note(pcm, 24000, second)
    assert note and note["seconds"] == 2.0 and note["call"] and (tmp / "data" / "media" / note["file"]).is_file()
    assert st.agent._history[-1]["media"]["voice"]["file"] == note["file"]
    events = [e for e in st.problems.store.events(st.problems.store.list(limit=1)[0]["task_id"])
              if e.get("type") == "call.voice_note"]
    assert events and events[-1]["data"]["task_id"] == second["task_id"]
    late = st.call_voice_note(pcm, 24000, first)
    assert late and late["file"] != note["file"]

    def check_notes(messages):
        assert [(m["task_id"], m["media"]["voice"]) for m in messages if m["role"] == "assistant"] == [
            (first["task_id"], late), (second["task_id"], note)]

    check_notes(st.chats.read(chat_id)["messages"])  # reset 会再次保存，先查回调本身是否落盘
    reset = c.post("/api/reset", json={"expected_chat_id": chat_id})
    assert reset.is_success and reset.json()["chat_id"] != chat_id
    assert c.post(f"/api/chats/{chat_id}/open", json={"expected_chat_id": reset.json()["chat_id"]}).is_success
    history = c.get("/api/history").json()
    assert history["chat_id"] == chat_id
    check_notes(history["messages"])
    assert st.call_voice_note(pcm, 24000, {"answer": "对不上的话"}) is not None        # 找不到那句也存（网页那边照样换）
    c.post("/api/voice/settings", json={"tts": "edge", "chat_voice": "sometimes"})
    assert st.call_voice_note(pcm, 24000, {"answer": "嗯，我在呢。"}) is None           # “偶尔”：照旧看字

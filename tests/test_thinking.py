"""先想清楚、再动手、做完复盘（thinking.py）：更强的模型管“想”，快的模型管“做”。"""
from __future__ import annotations

import dataclasses
from datetime import datetime

import pytest

from yuandai import thinking
from yuandai import ventures as vt
from yuandai.agent import Agent
from yuandai.config import load_settings
from yuandai.memory import FileMemoryService
from yuandai.models import MockLLM
from yuandai.ventures import Ventures


def ts(text: str) -> float:
    return datetime.strptime(text, "%Y-%m-%d %H:%M").timestamp()


def call(name, **args):
    return {"role": "assistant", "content": None, "tool_calls": [{"id": f"c-{name}", "name": name, "arguments": args}]}


def say(text):
    return {"role": "assistant", "content": text, "tool_calls": []}


@pytest.fixture
def settings(tmp_path):
    work = tmp_path / "work"
    work.mkdir()
    cfg = tmp_path / "config.yaml"
    cfg.write_text(f"working_dir: {work}\ndata_dir: {tmp_path / 'data'}\n", encoding="utf-8")
    return load_settings(cfg, env_path=tmp_path / ".env", environ={}, local_path=tmp_path / "local.yaml")


PLAN = "关键假设：这个平台能在电脑网页上发帖。先打开发帖页确认，看到“请下载 App”就停下换路。"
REVIEW = ("假设：没验证成——发帖页显示“请在 App 内操作”。\n方向：换方向 —— 网页端发不了。\n下一段：查知乎好物的网页端门槛。\n"
          "经验：先确认平台能在电脑网页上完成全部操作，再投入。")


def test_think_then_do_then_review_with_the_stronger_model(settings, tmp_path):
    s = Ventures(tmp_path / "ventures", clock=lambda: ts("2026-12-03 10:00"), cost_of=lambda _p: 0.0)
    _m, v = s.create("什么值得买", "写文章拿激励", "1. 写文章 2. 发布")
    strong = MockLLM([say("<think>先想想</think>" + PLAN), say(REVIEW)])
    hands = [call("web_fetch", url="https://post.example.com/new"),
             call("venture_log", summary="发帖页要 App", next_step="换平台", next_in_hours=1), say("网页端发不了。")]
    seen = {}

    def make(folder):
        a = Agent(dataclasses.replace(settings, working_dir=folder, data_dir=folder.parent / "data"), MockLLM(hands),
                  memory=FileMemoryService(settings.memory_file))
        a.tools._tools["web_fetch"].fn = lambda url: "请在 App 内操作"
        a.strong_llm = strong
        seen["a"] = a
        return a
    out = vt.run_session(s, v, make, should_stop=lambda: False)
    assert out["thought"] and out["reviewed"]
    think_prompt = strong.calls[0][0]["content"]
    assert "什么值得买" in think_prompt and "关键假设" in think_prompt                 # 想的时候看得到项目全部情况
    first = seen["a"].llm.calls[0]
    sent = next(m["content"] for m in first if m["role"] == "user")
    assert "这一段先想好的" in sent and PLAN in sent and "<think>" not in sent         # 动手的模型照着想好的做
    review_prompt = strong.calls[1][0]["content"]
    assert PLAN in review_prompt and "web_fetch" in review_prompt and "请在 App 内操作" in review_prompt   # 复盘看的是工具原文
    after = s.get(v["id"])
    assert after["reviews"][-1]["direction"] == "换方向"
    assert s.lessons()[-1]["text"] == "先确认平台能在电脑网页上完成全部操作，再投入。"
    _m, w = s.create("知乎好物", "带货", "1. 看门槛")
    b = s.brief(w)
    assert "以前做项目攒下的经验" in b and "电脑网页上完成全部操作" in b                # 经验所有项目都看得到
    assert "上次复盘" in s.brief(s.get(v["id"])) and "上次复盘" not in b


def test_without_a_stronger_model_nothing_changes(settings, tmp_path):
    s = Ventures(tmp_path / "ventures", clock=lambda: ts("2026-12-03 10:00"), cost_of=lambda _p: 0.0)
    _m, v = s.create("模板小店", "卖模板", "1. 做")

    def make(folder):
        return Agent(dataclasses.replace(settings, working_dir=folder, data_dir=folder.parent / "data"),
                     MockLLM([call("venture_log", summary="做了", next_step="接着", next_in_hours=1), say("好")]),
                     memory=FileMemoryService(settings.memory_file))
    out = vt.run_session(s, v, make, should_stop=lambda: False)
    assert not out["thought"] and not out["reviewed"] and "reviews" not in s.get(v["id"])


def test_failures_and_parsing():
    class Boom:
        def chat(self, *_a, **_k):
            raise RuntimeError("down")
    assert thinking.think(Boom(), "x", 20) == "" and thinking.review(Boom(), "p", "d", "a") == {}
    assert thinking.review(MockLLM([say("x")]), "", "d", "a") == {}                  # 没想过就不复盘
    r = thinking.review(MockLLM([say("假设：验证了。\n方向：继续 —— 好。\n经验：无")]), "p", "d", "")
    assert r["direction"] == "继续" and r["lesson"] == ""
    d = thinking.Digest()

    class Step:
        def __init__(self, kind, data):
            self.kind, self.data = kind, data
    for i in range(400):
        d.on_step(Step("tool_call", {"name": f"t{i}", "arguments": {"q": "x" * 50}}))
        d.on_step(Step("tool_result", {"result_preview": "结果" * 100}))
    text = d.text()
    assert len(text) < thinking.MAX_DID + 50 and "t0(" in text and "t399(" in text and "中间省略" in text
    assert thinking.Digest().text() == "（这一段没用工具）"


def test_lessons_are_shared_deduplicated_and_capped(tmp_path):
    s = Ventures(tmp_path / "ventures", clock=lambda: ts("2026-12-03 10:00"), cost_of=lambda _p: 0.0)
    _m, v = s.create("A", "a", "1")
    s.add_review(v["id"], {"text": "t", "lesson": "先验证再投入。", "direction": "继续"})
    s.add_review(v["id"], {"text": "t", "lesson": "先验证 再投入", "direction": "继续"})     # 只是标点空格不同
    assert len(s.lessons()) == 1
    for i in range(vt.KEEP_LESSONS + 3):
        s.add_review(v["id"], {"text": f"r{i}", "lesson": f"经验{i}", "direction": ""})
    assert len(s.lessons()) == vt.KEEP_LESSONS and s.lessons()[-1]["text"] == f"经验{vt.KEEP_LESSONS + 2}"
    assert len(s.get(v["id"])["reviews"]) == vt.KEEP_REVIEWS
    s.add_review(v["id"], {})                                                            # 复盘失败：什么都不记

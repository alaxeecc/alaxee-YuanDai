"""做长任务时退一步看（stepback.py）：每做一段请真正更强的那个模型判断一次，判断附给她当建议；程序不因为它停任务。"""
from __future__ import annotations

import dataclasses

import pytest

from yuandai import stepback as sb
from yuandai.agent import Agent
from yuandai.config import load_settings
from yuandai.memory import FileMemoryService
from yuandai.models import MockLLM
from yuandai.tasks import PAUSED


def call(name, i, **args):
    return {"role": "assistant", "content": None, "tool_calls": [{"id": f"c{i}", "name": name, "arguments": args}]}


def say(text):
    return {"role": "assistant", "content": text, "tool_calls": []}


@pytest.fixture
def settings(tmp_path):
    work = tmp_path / "work"
    work.mkdir()
    cfg = tmp_path / "config.yaml"
    cfg.write_text(f"working_dir: {work}\ndata_dir: {tmp_path / 'data'}\nverify: off\n", encoding="utf-8")
    s = load_settings(cfg, env_path=tmp_path / ".env", environ={}, local_path=tmp_path / "local.yaml")
    return dataclasses.replace(s, cost={**s.cost, "stepback_every": 3})


def agent(settings, script, strong=None):
    a = Agent(settings, MockLLM(script), memory=FileMemoryService(settings.memory_file))
    a.tools._tools["web_fetch"].fn = lambda url: f"页面 {url}：请先登录"
    a.strong_llm = strong
    a.progress = lambda _l: None
    return a


GO_ON = "进展：打开了三个页面，都要登录。\n判断：换办法\n理由：网页都卡在登录。\n下一步：查有没有不用登录的公开接口。"
STOP = "进展：三次都卡在登录页。\n判断：停下汇报\n理由：登录只有他能做。\n下一步：跟他说要先扫码登录。"


def test_unit_parsing_and_counting():
    b = sb.StepBack(2)
    b.add("update_plan", {}, "", real=False)
    b.add("web_fetch", {"url": "https://a"}, "请先登录")
    assert not b.due()
    b.add("web_fetch", {"url": "https://b"}, "请先登录")
    assert b.due() and "web_fetch(url=https://b)" in b.prompt("帮我找价格", "")
    assert b.take("<think>嗯</think>" + STOP) == "停下汇报" and not b.due() and b.since == 0
    assert "是建议" in b.note("pro") and "扫码登录" in b.note("pro")
    assert sb.StepBack(2).take("胡说一通") == ""


def test_every_n_real_steps_the_stronger_model_steps_back(settings):
    script = [call("web_fetch", i, url=f"https://s{i}.example.com") for i in range(4)] + [say("要先登录，我换个办法。")]
    strong = MockLLM([say(GO_ON)])
    a = agent(settings, script, strong)
    r = a.chat("帮我查一下这几个网站的价格")
    assert "要先登录" in r.answer
    assert len(strong.calls) == 1                                       # 做了 3 步才看一次，第 4 步没到下一段
    asked = strong.calls[0][0]["content"]
    assert "帮我查一下这几个网站的价格" in asked and "https://s2.example.com" in asked and "请先登录" in asked
    seen = a.llm.calls[3]                                               # 第 4 次问做事的模型：看得到判断
    assert any("退一步看" in str(m.get("content")) and "公开接口" in str(m.get("content")) for m in seen)
    done = [e for e in a.tasks.events(r.task_id) if e["type"] == "stepback.done"]
    assert len(done) == 1 and done[0]["data"]["verdict"] == "换办法"


def test_told_to_stop_is_only_advice(settings):
    """12-04 减法：判断“停下汇报”只是建议，她还有路就接着做，程序不替她把任务停了。"""
    script = [call("web_fetch", i, url=f"https://p{i}.example.com") for i in range(10)] + [say("好了")]
    strong = MockLLM([say(STOP), say(STOP), say(STOP)])
    a = agent(settings, script, strong)
    r = a.chat("帮我登录这个网站")
    assert r.status != PAUSED and r.answer == "好了" and not a.llm.script
    assert not [e for e in a.tasks.events(r.task_id) if e["type"] == "task.stepback_stop"]


def test_only_the_real_strong_model_judges_never_a_weaker_backup(settings):
    """12-02 两次判停都是 pro 用不了、换成 flash-1017-free 判的。只请“复杂任务”那一栏本身：它不行这次就不看；
    已经换成它做事了也不看（自己看自己）。"""
    from yuandai.routing import RoutedLLM

    class Down:
        calls = 0

        def chat(self, messages, tools=None, **kw):
            Down.calls += 1
            raise RuntimeError("ConnectError")
    script = [call("web_fetch", i, url=f"https://w{i}.example.com") for i in range(4)] + [say("做完了")]
    weak = MockLLM([say(STOP)])
    a = agent(settings, list(script), RoutedLLM([("复杂任务", Down()), ("备用", weak)], kind="strong"))
    r = a.chat("查价格")
    assert r.answer == "做完了" and Down.calls == 1 and weak.calls == []
    assert [e for e in a.tasks.events(r.task_id) if e["type"] == "stepback.failed"]
    strong = MockLLM([say(GO_ON)])
    a = agent(settings, list(script), RoutedLLM([("复杂任务", strong)], kind="strong"))
    a.chat("查价格")
    assert len(strong.calls) == 1
    same = MockLLM([say(GO_ON)])
    a = agent(settings, list(script), same)
    a.llm = same                                                        # 正在做事的就是它
    assert a._judge_llm() is None


def test_off_and_failures_do_not_get_in_the_way(settings):
    script = [call("web_fetch", i, url=f"https://o{i}.example.com") for i in range(4)] + [say("做完了")]

    class Broken:
        calls = 0

        def chat(self, messages, tools=None, **kw):
            Broken.calls += 1
            raise RuntimeError("429")
    a = agent(settings, list(script), Broken())
    assert a.chat("查价格").answer == "做完了" and Broken.calls == 1      # 看不了就照旧做
    off = dataclasses.replace(settings, cost={**settings.cost, "stepback_every": 0})
    strong = MockLLM([say(GO_ON)])
    a = agent(off, list(script), strong)
    assert a.chat("查价格").answer == "做完了" and strong.calls == []


def test_local_model_is_not_asked(settings):
    """本机模型只有一个位置：另问一段会把正在做的上文挤掉，所以本机的不退一步看。"""
    import types
    script = [call("web_fetch", i, url=f"https://l{i}.example.com") for i in range(4)] + [say("做完了")]
    strong = MockLLM([say(GO_ON)])
    strong.settings = types.SimpleNamespace(base_url="http://127.0.0.1:8080/v1", model="yuandai-brain")
    a = agent(settings, script, strong)
    assert a.chat("查价格").answer == "做完了" and strong.calls == []


def test_without_a_stronger_model_nothing_extra(settings):
    script = [call("web_fetch", i, url=f"https://n{i}.example.com") for i in range(7)] + [say("做完了")]
    a = agent(settings, script, None)
    r = a.chat("查价格")
    assert r.answer == "做完了" and len(a.llm.calls) == 8           # 做事的模型一次都没被拿去“退一步看”


def test_judge_sees_her_tool_groups_and_no_hardcoded_rules(settings):
    """给它看她有哪些工具组（是事实，留着）；12-02 #172 写死的“注意”几条撤掉（违背“不加任何写死的规则”）。"""
    b = sb.StepBack(2)
    b.add("run_command", {"command": "dir C:\\Users\\someone\\Projects"}, "alaxee-Personal-Site")
    asked = b.prompt("帮我梳理一下我的 GitHub 仓库", "", "browser、github、windows")
    assert "browser、github、windows" in asked and "注意：" not in asked and "步数上限" not in asked
    assert "（没有）" in sb.StepBack(2).prompt("x", "")
    script = [call("web_fetch", i, url=f"https://g{i}.example.com") for i in range(4)] + [say("好")]
    strong = MockLLM([say(GO_ON)])
    a = agent(settings, script, strong)
    a.tools.lazy_groups = lambda tools=None: {"github": ["github__get_me"], "browser": ["browser_navigate"]}
    a.chat("帮我查一下这几个网站的价格")
    assert "browser、github" in strong.calls[0][0]["content"]


def test_stuck_without_an_outside_judge_she_steps_back_herself(settings):
    """12-06：本机模型做 NEON ASSAULT，同一个错撞了十几次，没人从外面看。卡住时请她自己退一步（不多问一次模型）。"""
    import types
    script = [call("web_fetch", i, url=f"https://s{i}.example.com") for i in range(5)] + [say("网站都连不上")]
    strong = MockLLM([say(GO_ON)])
    strong.settings = types.SimpleNamespace(base_url="http://127.0.0.1:8080/v1", model="yuandai-brain")
    a = agent(settings, script, strong)
    a.tools._tools["web_fetch"].fn = lambda url: "错误：连不上"
    r = a.chat("查价格")
    assert r.answer == "网站都连不上" and strong.calls == [] and len(a.llm.calls) == 6
    seen = "\n".join(m["content"] for m in a.llm.calls[-1] if m.get("role") == "tool")
    assert "自己退一步看" in seen and "你认为的原因" in seen
    assert "stepback.self" in [e["type"] for e in a.tasks.events(r.task_id)]
    # 没卡住、只是到了一段：不打扰
    ok = agent(settings, [call("web_fetch", i, url=f"https://o{i}.example.com") for i in range(5)] + [say("好")], None)
    ok.chat("查价格")
    assert all("自己退一步看" not in m["content"] for m in ok.llm.calls[-1] if m.get("role") == "tool")

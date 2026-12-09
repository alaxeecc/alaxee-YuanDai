"""按任务选模型（routing.py）：设置、出错自动换、多步骤任务换强模型、检查员用强模型、后台的事用后台模型。不联网。"""
from __future__ import annotations

import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from yuandai import routing
from yuandai.agent import Agent
from yuandai.config import Settings
from yuandai.memory import FileMemoryService
from yuandai.models import MockLLM
from yuandai.server import AppState, create_app
from yuandai.tools import ToolRegistry

PASS = {"role": "assistant", "content": '{"verdict": "pass", "reason": "有证据", "problems": []}'}
FAIL = {"role": "assistant", "content": '{"verdict": "fail", "reason": "没写文件", "problems": ["文件没写"]}'}


def call(name, args, cid="c1"):
    return {"role": "assistant", "content": "", "tool_calls": [{"id": cid, "name": name, "arguments": args}]}


def answer(text):
    return {"role": "assistant", "content": text, "tool_calls": []}


class Broken:
    def __init__(self, error="RateLimitError: 429 Too Many Requests"):
        self.error, self.calls = error, 0

    def chat(self, messages, tools=None):
        self.calls += 1
        raise RuntimeError(self.error)


def labeled(llm, label):
    llm.label = label
    return llm


@pytest.fixture
def settings(tmp_path):
    work = tmp_path / "work"
    work.mkdir()
    (work / "a.txt").write_text("一", encoding="utf-8")
    return Settings(working_dir=work, data_dir=tmp_path / "data", max_steps=12)


def make_agent(settings, main, strong=None, verify=None):
    agent = Agent(settings, main, ToolRegistry(settings), FileMemoryService(settings.memory_file))
    agent.strong_llm, agent.verify_llm = strong, verify
    agent.progress = lambda _l: None
    return agent


# ---------------------------------------------------------------- 设置

def test_resolve_roles():
    env = {"DEEPSEEK_API_KEY": "sk-1"}
    r = routing.resolve({}, env, [])
    assert not r["strong"]["enabled"] and not r["background"]["enabled"] and r["verifier"] == "strong"
    local = {"routing": {"strong": {"provider": "deepseek", "model": "deepseek-v4-pro"},
                         "background": {"provider": "zhipu", "model": "glm-4.7-flash"}, "verifier": "nope"}}
    r = routing.resolve(local, env, [])
    assert r["strong"]["enabled"] and r["strong"]["base_url"] == "https://api.deepseek.com/v1"
    assert r["strong"]["api_key"] == "sk-1"
    assert not r["background"]["enabled"] and "智谱" in r["background"]["problem"] and "Key" in r["background"]["problem"]
    assert r["verifier"] == "strong"
    r = routing.resolve({"routing": {"strong": {"provider": "c-gone", "model": "x"}}}, env, [])
    assert "删除" in r["strong"]["problem"]
    r = routing.resolve({"routing": {"background": {"provider": "ollama", "model": "qwen3"}}}, {}, [])
    assert r["background"]["enabled"]                              # 本机程序不需要 Key


def test_routed_llm_falls_back_and_says_so():
    good = labeled(MockLLM([answer("好")]), "flash")
    broken = Broken()
    llm = routing.RoutedLLM([("glm-flash", broken), ("flash", good)])
    assert llm.chat([{"role": "user", "content": "hi"}])["content"] == "好"
    # 12-07 起换模型不打扰：限流这种不用他管的不在对话里说，只记下经过（任务记录里的 model.fallback）
    assert llm.take_notice() == ""
    switched = llm.take_switched()
    assert "glm-flash（限流）" in switched and "这次用 flash 答的" in switched and llm.take_switched() == ""
    both = routing.RoutedLLM([("a", Broken("ConnectError")), ("b", Broken("Timeout"))])
    with pytest.raises(RuntimeError, match="ConnectError"):        # 都不行：报第一个错
        both.chat([])


def test_build_orders_and_verifier(settings):
    made = {}

    def factory(s):
        made[s.model] = MockLLM([])
        made[s.model].settings = s
        return made[s.model]

    base = Settings(model="flash", base_url="https://api.deepseek.com/v1", routes={
        "strong": {"enabled": True, "model": "pro", "base_url": "https://api.deepseek.com/v1", "api_key": "k"},
        "background": {"enabled": True, "model": "glm", "base_url": "https://open.bigmodel.cn/api/paas/v4",
                       "api_key": "z"},
        "verifier": "strong"})
    main = factory(base)
    out = routing.build(base, main, factory)
    assert [lab for lab, _ in out["main"].chain] == ["flash", "pro", "glm"]
    assert [lab for lab, _ in out["strong"].chain] == ["pro", "flash", "glm"]
    assert [lab for lab, _ in out["background"].chain] == ["glm", "flash"]      # 后台不换到贵的
    assert out["verify"] is out["strong"]
    assert made["glm"].settings.api_key == "z"
    # 什么都没设置：和以前完全一样
    plain = routing.build(Settings(model="flash"), main, factory)
    assert plain["main"] is main and plain["strong"] is None and plain["background"] is None and plain["verify"] is None


# ---------------------------------------------------------------- 换强模型

def test_multi_step_task_switches_to_strong_model(settings):
    settings.cost = dict(settings.cost, escalate="plan")           # 以前的做法：一分步骤就换
    main = MockLLM([call("update_plan", {"steps": [{"text": "读文件", "status": "in_progress"},
                                                  {"text": "回答", "status": "pending"}]}, "p1")])
    strong = labeled(MockLLM([
        call("read_file", {"path": "a.txt"}, "r1"),
        call("update_plan", {"steps": [{"text": "读文件", "status": "done"}, {"text": "回答", "status": "done"}]}, "p2"),
        answer("文件里是“一”"),
        PASS,
    ]), "deepseek-v4-pro")
    agent = make_agent(settings, main, strong, verify=strong)
    steps = []
    r = agent.chat("看看 a.txt 写了什么，分步做", on_step=steps.append)
    assert r.ok and r.answer == "文件里是“一”"
    assert len(main.calls) == 1 and len(strong.calls) == 4        # 第一轮之后全由强模型做，检查也是
    notes = [s.data for s in steps if s.kind == "model"]
    assert len(notes) == 1 and "换成 deepseek-v4-pro" in notes[0]["text"] and notes[0]["kind"] == "escalated"
    meta = agent.tasks.meta(r.task_id)
    assert meta["escalated"] is True
    assert any(e["type"] == "model.escalated" for e in agent.tasks.events(r.task_id))
    # 下一件简单的事又从日常模型开始
    main.script.append(answer("在呢"))
    agent.chat("在吗")
    assert len(main.calls) == 2


def test_default_keeps_daily_model_for_multi_step_task(settings):
    """默认（省钱）：分步骤做也先用日常模型，不换。"""
    main = MockLLM([
        call("update_plan", {"steps": [{"text": "读文件", "status": "in_progress"}, {"text": "回答", "status": "pending"}]}, "p1"),
        call("read_file", {"path": "a.txt"}, "r1"),
        call("update_plan", {"steps": [{"text": "读文件", "status": "done"}, {"text": "回答", "status": "done"}]}, "p2"),
        answer("文件里是“一”"),
    ])
    strong = labeled(MockLLM([PASS]), "deepseek-v4-pro")
    agent = make_agent(settings, main, strong, verify=strong)
    steps = []
    r = agent.chat("看看 a.txt 写了什么，分步做", on_step=steps.append)
    assert r.ok and r.answer == "文件里是“一”"
    assert len(main.calls) == 4 and len(strong.calls) == 1            # 强模型只做了检查
    assert not [s for s in steps if s.kind == "model"]


def test_default_stuck_asks_strong_to_think_but_daily_model_keeps_doing(settings):
    """默认（12-02 他说复杂模型太贵）：连着出错时请强模型退一步看（只读摘要、给判断），接着还是日常模型做——
    以前是换强模型把剩下的全做完（带着全部上文，云端记录里一换就是 72、96、252 步）。"""
    bad = [call("read_file", {"path": f"nope{i}.txt"}, f"r{i}") for i in range(3)]
    main = MockLLM(bad + [call("read_file", {"path": "a.txt"}, "r9"), answer("文件里是“一”")])
    advice = answer("进展：三次都是文件不存在。\n判断：换办法\n理由：文件名猜错了。\n下一步：先列出目录里的文件。")
    strong = labeled(MockLLM([advice, PASS]), "pro")
    agent = make_agent(settings, main, strong, verify=strong)
    steps = []
    r = agent.chat("读一下那个文件", on_step=steps.append)
    assert r.ok and r.answer == "文件里是“一”"
    assert len(main.calls) == 5 and len(strong.calls) == 2            # 强模型：退一步看一次 + 检查一次
    assert "nope2.txt" in strong.calls[0][0]["content"]                 # 它看的是摘要，不是整段上文
    assert any("先列出目录" in str(m.get("content")) for m in main.calls[3])
    assert not any(s.kind == "model" and s.data.get("kind") == "escalated" for s in steps)
    assert not agent.tasks.meta(r.task_id).get("escalated")


def test_simple_chat_never_uses_strong(settings):
    main = MockLLM([answer("你好呀")])
    strong = labeled(MockLLM([]), "pro")
    agent = make_agent(settings, main, strong, verify=strong)
    assert agent.chat("你好").ok
    assert strong.calls == []


def test_verifier_fail_daily_model_repairs_and_strong_checks(settings):
    """检查员（强模型）说不对：问题它已经想清楚写出来了，日常模型照着改，不换强模型来做。"""
    main = MockLLM([call("read_file", {"path": "a.txt"}, "r1"), answer("写好了"),
                    call("read_file", {"path": "a.txt"}, "r2"), answer("其实只读了文件，内容是“一”")])
    strong = labeled(MockLLM([FAIL, PASS]), "pro")
    agent = make_agent(settings, main, strong, verify=strong)
    steps = []
    r = agent.chat("读 a.txt", on_step=steps.append)
    assert r.ok and "内容是" in r.answer
    assert len(main.calls) == 4 and len(strong.calls) == 2           # 强模型只检查了两次
    assert not any(s.kind == "model" and s.data.get("kind") == "escalated" for s in steps)


def test_plan_mode_still_switches_on_verifier_fail(settings):
    settings.cost = dict(settings.cost, escalate="plan")
    main = MockLLM([call("read_file", {"path": "a.txt"}, "r1"), answer("写好了")])
    strong = labeled(MockLLM([FAIL, call("read_file", {"path": "a.txt"}, "r2"), answer("其实只读了文件，内容是“一”"),
                              PASS]), "pro")
    agent = make_agent(settings, main, strong, verify=strong)
    steps = []
    r = agent.chat("读 a.txt", on_step=steps.append)
    assert r.ok and "内容是" in r.answer and len(main.calls) == 2
    assert any(s.kind == "model" and "检查发现做得不对" in s.data["text"] for s in steps)


def test_no_strong_model_is_the_old_behaviour(settings):
    main = MockLLM([call("update_plan", {"steps": [{"text": "回答", "status": "done"}]}, "p1"), answer("好")])
    agent = make_agent(settings, main)
    steps = []
    assert agent.chat("分步做", on_step=steps.append).ok
    assert not [s for s in steps if s.kind == "model"]


def test_fallback_is_silent_in_chat(settings):
    """换模型：12-07 是完全不打扰；12-08 他改主意了（small_line）——回答底下加一行小字“这次换成 X 答的”，
    不弹窗、不打断，任务记录里照记（model.fallback）。"""
    llm = routing.RoutedLLM([("flash", Broken()), ("glm", MockLLM([answer("我在")]))])
    agent = make_agent(settings, llm)
    steps = []
    r = agent.chat("在吗", on_step=steps.append)
    assert r.ok and r.answer == "我在"
    # 12-08 他定（small_line）：静默换的也在回答底下加一行小字（不弹窗、不打断）
    line = [s.data for s in steps if s.kind == "model"][0]
    assert line["kind"] == "fallback" and line["text"] == "这次换成 glm 答的"
    ev = [e for e in agent.tasks.events(r.task_id) if e["type"] == "model.fallback"]
    assert ev and ev[0]["data"]["silent"] is True and "flash（限流）" in ev[0]["data"]["reason"]


def test_fallback_that_needs_him_is_said(settings):
    """Key 不对这种要他动手的：说一句（怎么办），回答下面也标出来。"""
    llm = routing.RoutedLLM([("flash", Broken("模型接口返回 401: invalid api key")), ("glm", MockLLM([answer("我在")]))])
    agent = make_agent(settings, llm)
    steps = []
    r = agent.chat("在吗", on_step=steps.append)
    assert r.ok and r.answer == "我在"
    note = [s.data for s in steps if s.kind == "model"][0]
    assert note["kind"] == "fallback" and "flash：Key 不对" in note["text"] and "换成 glm" in note["text"]
    ev = [e for e in agent.tasks.events(r.task_id) if e["type"] == "model.fallback"]
    assert ev and ev[0]["data"]["silent"] is False
    agent._stats = {"calls": 1, "model": "glm"}
    agent._swap = note["text"]
    assert "Key 不对" in agent._stats_brief(r)["swap"]


def test_same_fallback_is_said_once_per_task(settings):
    """12-01：复杂任务的模型超时后，一分钟里每走一步都记一条“暂时用不了，换成 flash”（10 条同一件事）。只说第一次。"""
    llm = routing.RoutedLLM([("pro", Broken()), ("flash", MockLLM([call("read_file", {"path": "a.txt"}, "r1"),
                                                                   call("read_file", {"path": "b.txt"}, "r2"),
                                                                   answer("读完了")]))])
    agent = make_agent(settings, llm)
    steps = []
    r = agent.chat("读两个文件", on_step=steps.append)
    assert r.ok
    # 12-08 他定：静默换也要一行小字，但同一次换只说一次（10 步也只 1 条）
    assert len([s for s in steps if s.kind == "model" and s.data["kind"] == "fallback"]) == 1
    assert len([e for e in agent.tasks.events(r.task_id) if e["type"] == "model.fallback"]) == 1


def test_resume_keeps_strong_model(settings):
    settings.cost = dict(settings.cost, escalate="plan")
    main = MockLLM([call("update_plan", {"steps": [{"text": "读", "status": "in_progress"}]}, "p1")])
    strong = labeled(MockLLM([call("read_file", {"path": "a.txt"}, "r1")]), "pro")
    agent = make_agent(settings, main, strong)
    stop = {"n": 0}

    def should_stop():
        stop["n"] += 1
        return stop["n"] > 2            # 做两轮后停下
    r = agent.chat("分步读 a.txt", should_stop=should_stop)
    assert not r.ok
    strong.script += [answer("内容是“一”"), PASS]
    agent2 = make_agent(settings, MockLLM([]), strong)
    r2 = agent2.resume(r.task_id)
    assert r2.ok and agent2.llm.calls == []                       # 继续时接着用强模型


# ---------------------------------------------------------------- 网页接口与后台

@pytest.fixture
def client(tmp_path):
    cfg = tmp_path / "config.yaml"
    cfg.write_text(f"working_dir: {tmp_path}\ndata_dir: {tmp_path / 'data'}\n", encoding="utf-8")
    state = AppState(config_path=cfg, env_path=tmp_path / ".env",
                     local_path=tmp_path / "data" / "settings.local.yaml", environ={})
    made = []

    def factory(s):
        m = MockLLM([])
        m.settings = s
        made.append(m)
        return m
    state.client_factory = factory
    state.reload()
    return TestClient(create_app(state), base_url="http://127.0.0.1:8765"), state, tmp_path


def _first(llm):
    return llm.chain[0][1] if hasattr(llm, "chain") else llm      # 接了免费模型池时日常模型也是一串


def test_hidden_routing_and_cost_settings_are_removed(tmp_path):
    """“按任务分工”“花费”两页早就没了，可存过的“复杂任务用 deepseek-v4-pro”还在悄悄换模型、花钱（云端 model.escalated ×14）。
    12-02 他：“选项都没了，怎么可能还要保存我的设置”——看不到的设置一律不生效，并从文件里删掉（另存一份备查）。"""
    import yaml
    from yuandai.config import read_local_settings, write_local_settings
    cfg = tmp_path / "config.yaml"
    cfg.write_text(f"working_dir: {tmp_path}\ndata_dir: {tmp_path / 'data'}\n", encoding="utf-8")
    local = tmp_path / "data" / "settings.local.yaml"
    write_local_settings({"thinking": True,
                          "routing": {"strong": {"provider": "deepseek", "model": "deepseek-v4-pro"},
                                      "background": {"provider": "deepseek", "model": "deepseek-v4-pro"},
                                      "verifier": "strong"},
                          "cost": {"monthly_budget": 5, "escalate": "plan", "prices": {"x": {"in": 1, "out": 2}}}}, local)
    (tmp_path / ".env").write_text("DEEPSEEK_API_KEY=sk-deep-123456\n", encoding="utf-8")
    st = AppState(config_path=cfg, env_path=tmp_path / ".env", local_path=local, environ={})
    st.client_factory = lambda s: MockLLM([])
    st.reload()
    assert not any(r.get("enabled") for r in st.settings.routes.values() if isinstance(r, dict))
    assert st.agent.strong_llm is None and st.agent.verify_llm is None          # 不会再换成 pro
    assert st.background_llm().chain[0][1] is _first(st.agent.llm)
    assert st.settings.cost["monthly_budget"] == 0 and st.settings.cost["escalate"] == "think" and not st.settings.cost["prices"]
    saved = read_local_settings(local)
    assert "routing" not in saved and "cost" not in saved and saved["thinking"] is True   # 别的设置不动
    backup = yaml.safe_load((local.parent / "hidden_settings_removed.yaml").read_text(encoding="utf-8"))
    assert backup["routing"]["strong"]["model"] == "deepseek-v4-pro"
    c = TestClient(create_app(st), base_url="http://127.0.0.1:8765")
    for path in ("/api/routing", "/api/usage/settings", "/api/free_check/apply", "/api/brain/use"):
        assert c.post(path, json={}).status_code in (404, 405)                   # 没有界面的写入口也拿掉了


def test_routed_streaming_does_not_switch_model_after_speaking():
    from yuandai.routing import RoutedLLM

    class Half:
        def chat(self, messages, tools=None, on_text=None):
            on_text("我先说一句，")
            raise RuntimeError("断了")

    class Backup:
        def __init__(self):
            self.used = False

        def chat(self, messages, tools=None):          # 不支持边写边传的旧接入：整段交给 on_text
            self.used = True
            return {"role": "assistant", "content": "备用模型的回答。", "tool_calls": []}

    b = Backup()
    seen = []
    with pytest.raises(RuntimeError):
        RoutedLLM([("a", Half()), ("b", b)]).chat([], on_text=seen.append)
    assert seen == ["我先说一句，"] and not b.used          # 换模型会从头再说一遍：直接报错

    class Down:
        def chat(self, messages, tools=None, on_text=None):
            raise RuntimeError("连不上")

    seen.clear()
    r = RoutedLLM([("a", Down()), ("b", Backup())])
    assert r.chat([], on_text=seen.append)["content"] == "备用模型的回答。" and seen == ["备用模型的回答。"]


def test_fallback_reason_is_specific_not_just_error():
    """以前除了限流/超时/Key 之类，别的都只说“出错”（他看到的“deepseek-v4-pro（出错）暂时用不了”）。"""
    from yuandai.routing import _brief
    e = RuntimeError('模型接口返回 400: {"error":{"message":"The `reasoning_content` in the thinking mode must be passed back"}}')
    assert _brief(e) == "要传回思考内容"
    assert _brief(RuntimeError("模型接口返回 400: request (39982 tokens) exceeds the available context size (32768 tokens)")) \
        == "话太长，放不下"
    assert _brief(RuntimeError("模型接口返回 404: model not found")) == "模型名不对 / 下架了"
    assert _brief(RuntimeError("模型接口返回 418: teapot")) == "出错 418"

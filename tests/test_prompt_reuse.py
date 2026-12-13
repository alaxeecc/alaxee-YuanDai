"""2026-11-17：每句话都“正在读你们的对话和她记得的事 45%（8192/18122）”——整段从头重读。

- 每句话附的背景以前下一句就拿掉、换一整段新的：发给模型的内容在他上一句那里就和上次不一样，
  本机的混合模型（Qwen3.6）缓存接不上，只能从头读。现在附过的背景跟着那句话留着，新的一句只附新的和变了的。
- 她回答 / 做事的时候他可以接着打字补充：不打断她；她在做好几步的事，下一步之前就看到；
  只是回一句话的，答完由网页接着发给她（done 里的 unread）。
"""
from __future__ import annotations

import json
import sys
import threading
from pathlib import Path

import httpx
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from yuandai.agent import ADDED_NOTE, Agent
from yuandai.config import Settings
from yuandai.conversation import CONTEXT_KEEP, SAME_AS_BEFORE, fresh_background, trim_contexts
from yuandai.models import MockLLM
from yuandai.server import AppState, create_app
from yuandai.tools import Tool, ToolRegistry


def _agent(tmp_path, script, world=None):
    s = Settings(working_dir=tmp_path, data_dir=tmp_path / "data", verify="off")
    llm = MockLLM(script)
    agent = Agent(s, llm=llm)
    if world is not None:
        agent.world_parts = world
    return agent, llm


def test_each_turn_only_adds_to_what_was_sent(tmp_path):
    """第二句、第三句发给模型的，开头和上一句发的一模一样（连当时附的背景），只在后面加长：引擎不用从头读。"""
    agent, llm = _agent(tmp_path, [{"content": "早呀"}, {"content": "团子很乖"}, {"content": "好"}])
    for i in range(12):
        agent.remember(f"他喜欢第{i}样东西：猫、咖啡、爬山{i}")
    agent.chat("早")
    agent.chat("猫呢")
    agent.chat("那咖啡呢")
    a, b, c = llm.calls
    assert b[:len(a)] == a and c[:len(b)] == b                   # 前面的一条都没变
    assert "爬山3" in a[-1]["content"]                            # 第一句：记忆附在后面
    assert "爬山3" not in b[-1]["content"] and "爬山3" not in c[-1]["content"]   # 附过的不再重复
    # 记进对话的是原话；当时附的背景另外存着（网页上不显示）
    assert agent.history[0]["content"] == "早" and "爬山3" in agent.history[0]["context"]


def test_new_and_changed_background_is_still_attached(tmp_path):
    """变了的（她在做的事换了）、新记住的，照样附上；还说一声前面附过的照样有效。"""
    doing = {"now": "她在看书"}
    agent, llm = _agent(tmp_path, [{"content": "好"}, {"content": "好的"}],
                        world=lambda: ("## 你的屏幕小世界（虚构）\n说明", doing["now"]))
    agent.remember("他养了一只猫叫团子")
    agent.chat("早")
    doing["now"] = "她在浇花"
    agent.remember("他下周六要搬家")
    agent.chat("在干嘛")
    last = llm.calls[1][-1]["content"]
    assert "她在浇花" in last and "下周六要搬家" in last and SAME_AS_BEFORE in last
    assert "团子" not in last and "她在看书" not in last


def test_cached_background_does_not_resurrect_replaced_or_withdrawn_facts(tmp_path):
    from yuandai.memory_tools import correct

    agent, llm = _agent(tmp_path, [{"content": "好"} for _ in range(4)])
    old = agent.remember("周报发给甲组")
    agent.chat("先看周报")
    _, new = correct(agent.memory, old.id, "收件人改了", "周报发给乙组")
    agent.chat("确认收件人")
    assert "周报发给甲组" not in llm.calls[-1][1]["content"]
    current, history = llm.calls[-1][-1]["content"].split("以前的情况（")
    assert "周报发给乙组" in current and "周报发给甲组" in history
    assert agent.restore(old.id)
    agent.chat("再确认一次")
    prompt = "\n".join(m["content"] for m in llm.calls[-1])
    assert "周报发给甲组" in prompt and "周报发给乙组" not in prompt
    assert agent.forget(old.id, "取消")
    agent.chat("现在呢")
    prompt = "\n".join(m["content"] for m in llm.calls[-1])
    assert "先看周报" in prompt and "周报发给甲组" not in prompt.split("否定过下面这些")[0]
    assert new.id not in prompt


def test_what_he_asks_of_her_stays_next_to_every_question():
    """“他对你的要求”每句都附（要紧挨着要回答的地方才管用）；一般的记忆附过就不重复。"""
    bg = ("此刻：11-17 周二 14:05\n\n## 你记得的关于他的事（长期记忆）\n说明\n- [m1] 他养猫\n- [m2] 他在上海\n\n"
          "## 他对你的要求（这次回答前逐条对照）\n说明\n- [m3] 回答简短")
    seen = "此刻：11-17 周二 14:01\n\n## 你记得的关于他的事（长期记忆）\n说明\n- [m1] 他养猫\n\n" \
           "## 他对你的要求（这次回答前逐条对照）\n说明\n- [m3] 回答简短"
    out = fresh_background(bg, seen)
    assert "14:05" in out and "[m2] 他在上海" in out and "[m1]" not in out
    assert "## 他对你的要求（这次回答前逐条对照）\n说明\n- [m3] 回答简短" in out
    # 一段里的记忆全附过了：连标题和说明一起不要
    out = fresh_background("## 你记得的关于他的事（长期记忆）\n说明\n- [m1] 他养猫\n\n此刻：14:06", seen)
    assert "长期记忆" not in out and "此刻：14:06" in out
    assert fresh_background(bg, "") == bg                        # 窗口里什么都没附过：原样


def test_old_backgrounds_leave_with_the_window_and_when_too_many():
    earlier = [{"role": "user", "content": "老话", "context": "x" * 100}]
    recent = [{"role": "user", "content": f"第{i}句", "context": "y" * 3000} for i in range(6)]
    n = trim_contexts(earlier, recent)
    assert "context" not in earlier[0]                          # 滑出窗口的不带了
    left = sum(len(m.get("context", "")) for m in recent)
    assert left <= CONTEXT_KEEP // 2 and n == 1 + sum(1 for m in recent if "context" not in m)
    assert "context" in recent[-1]                               # 拿掉的是最早的


def test_he_adds_something_while_she_works_and_she_sees_it_next_step(tmp_path):
    """她在做好几步的事：他补充的话下一步之前就交给她，不打断、不扔掉做了的；记进对话。"""
    s = Settings(working_dir=tmp_path, data_dir=tmp_path / "data", verify="off")
    tools = ToolRegistry(s)
    holder = {}

    def look(**_):
        holder["agent"].add_while_busy("对了，要红色的")        # 她在用工具的时候，他打字补充
        return "找到了三种"
    tools.register(Tool(name="find_thing", description="找东西", parameters={"type": "object", "properties": {}},
                        fn=look, read_only=True))
    llm = MockLLM([{"content": None, "tool_calls": [{"id": "c1", "name": "find_thing", "arguments": {}}]},
                   {"content": "那就红色这款"}])
    agent = Agent(s, llm=llm, tools=tools)
    holder["agent"] = agent
    r = agent.chat("帮我挑个杯子")
    assert r.ok and r.unread == []
    second = llm.calls[1]
    assert second[-1] == {"role": "user", "content": ADDED_NOTE.format(text="对了，要红色的")}
    assert [m["content"] for m in agent.history] == ["帮我挑个杯子", "对了，要红色的", "那就红色这款"]
    assert agent.history[1].get("added") is True


def test_added_after_her_last_step_is_left_for_the_page(tmp_path):
    """只是回一句话（只问一次模型）：补充的话她这一轮看不到，交回给网页，答完接着发。"""
    agent, llm = _agent(tmp_path, [])

    class Slow(MockLLM):
        def chat(self, messages, tools=None, **kw):
            agent.add_while_busy("还有，晚上吃什么")
            return super().chat(messages, tools, **kw)
    agent.llm = Slow([{"content": "早呀"}])
    r = agent.chat("早")
    assert r.ok and r.unread == ["还有，晚上吃什么"]
    assert agent._left_unread() == []                             # 交出去了就不留着


def test_page_can_add_while_she_answers(tmp_path):
    work = tmp_path / "work"
    work.mkdir()
    cfg = tmp_path / "config.yaml"
    cfg.write_text(f"working_dir: {work}\ndata_dir: {tmp_path / 'data'}\n", encoding="utf-8")
    st = AppState(config_path=cfg, env_path=tmp_path / ".env", local_path=tmp_path / "data" / "s.yaml", environ={})
    c = TestClient(create_app(st, transport=httpx.MockTransport(lambda r: httpx.Response(404))),
                   base_url="http://127.0.0.1:8765")
    c.post("/api/settings", json={"provider": "deepseek", "base_url": "https://api.deepseek.com/v1", "model": "m",
                                  "api_key": "sk-x-1234", "working_dir": str(work), "permissions": {"allow_shell": False}})
    assert c.post("/api/chat/add", json={"message": "补一句"}).status_code == 409   # 她没在回答：照常发
    gate, added = threading.Event(), {}

    class Waits(MockLLM):
        def chat(self, messages, tools=None, **kw):
            gate.wait(5)
            return super().chat(messages, tools, **kw)
    st.agent.llm = Waits([{"content": "早呀"}])

    def add_later():
        import time
        for _ in range(100):
            if st.busy:
                break
            time.sleep(0.02)
        added["code"] = c.post("/api/chat/add", json={"message": "还有，晚上吃什么"}).status_code
        gate.set()
    threading.Thread(target=add_later, daemon=True).start()
    with c.stream("POST", "/api/chat", json={"message": "早"}) as r:
        events = [json.loads(line[6:]) for line in r.iter_lines() if line.startswith("data: ")]
    assert added["code"] == 200
    done = events[-1]
    assert done["type"] == "done" and done["ok"] and done["unread"] == ["还有，晚上吃什么"]
    # 网页拿到的对话记录里没有当时附的背景
    assert all("context" not in m for m in c.get("/api/history").json()["messages"])


def test_reading_progress_says_how_much_was_reused():
    from yuandai import models as m
    from yuandai.models import OpenAICompatibleClient

    def handler(req):
        lines = [{"choices": [], "prompt_progress": {"total": 1000, "cache": 900, "processed": 1000, "time_ms": 800}},
                 {"choices": [{"delta": {"content": "好"}}]}]
        body = "".join(f"data: {json.dumps(x)}\n\n" for x in lines) + "data: [DONE]\n\n"
        return httpx.Response(200, text=body, headers={"content-type": "text/event-stream"})
    s = Settings(base_url="http://127.0.0.1:8091/v1", model="yuandai-brain", api_key="x")
    c = OpenAICompatibleClient(s, transport=httpx.MockTransport(handler))
    got = []
    m.with_progress(lambda d, t, sec, reused=0: got.append((d, t, reused)),
                    lambda: m.chat_with(c, [{"role": "user", "content": "hi"}], None, lambda _t: None))
    assert got == [(100, 100, 900)]                              # 只新读了 100 个词，前面 900 个接着用


def test_when_the_window_jumps_old_backgrounds_are_cut_back_at_the_same_time():
    """窗口往后跳那句本来就要整个窗口重读：顺便把附过的背景减到 JUMP_KEEP（以后几句重读的少），平常的句子不动。"""
    from yuandai.conversation import JUMP_KEEP
    recent = [{"role": "user", "content": f"第{i}句", "context": "y" * 1500} for i in range(4)]
    assert trim_contexts([], recent) == 0 and all("context" in m for m in recent)         # 平常：不动（不多一次重读）
    n = trim_contexts([{"role": "user", "content": "老话"}], recent, jumped=True)
    left = sum(len(m.get("context", "")) for m in recent)
    assert n == 2 and left <= JUMP_KEEP and "context" in recent[-1] and "context" not in recent[0]


def test_a_long_chat_rereads_less_when_the_window_jumps(tmp_path):
    """#92 模拟：每 4 句有 1 句窗口往后跳，要重读约 1.2 万字（一大半是以前附的背景）。现在跳的那句顺便减背景，别的句子照样只在后面加。"""
    import yuandai.models as m
    topics = ["猫", "咖啡", "爬山", "电影", "工作", "面试", "搬家", "游戏", "音乐", "旅行"]
    agent, llm = _agent(tmp_path, [{"content": f"好呀，第{i}句回答，" + "嗯" * 120} for i in range(60)])
    for i in range(60):
        agent.remember(f"他关于{topics[i % 10]}的事第{i}条：" + "细节" * 20)
    old = list(m._sent)
    m._sent.clear()
    whys, sizes, prev = [], [], ""
    try:
        for i in range(40):
            agent.chat(f"第{i}句：说说{topics[i % 10]}和{topics[(i + 3) % 10]}" + "，聊聊" * 20)
            msgs = llm.calls[-1]
            whys.append(m.note_sent(msgs))
            s = "".join(json.dumps(x, ensure_ascii=False) for x in msgs)
            k = 0
            while k < min(len(s), len(prev)) and s[k] == prev[k]:
                k += 1
            sizes.append(len(s) - k)
            prev = s
    finally:
        m._sent[:] = old
    assert set(whys[1:]) <= {"", "window"}                                 # 只有窗口跳的那几句接不上
    at = [i for i, w in enumerate(whys) if w == "window"]
    # #99 他说“聊两句她就会读之前的内容”：以前每 4 句整段重读一次（40 句 7 次），现在窗口开头尽量不动，十来句才跳一次
    assert 1 <= len(at) <= 3 and all(b - a >= 10 for a, b in zip(at, at[1:])), at
    jumps = [n for w, n in zip(whys, sizes) if w == "window"]
    assert jumps and max(jumps) < 10000                                   # 以前约 1.2–1.3 万字


def test_the_window_start_stays_put_until_it_is_long_then_jumps_short():
    """#99：窗口开头不动（缓存接得上），长到 RECENT_HIGH 才跳；一跳跳到 RECENT_LOW，跳出去的进“更早的”。"""
    from yuandai.conversation import RECENT_HIGH, RECENT_HIGH_MAX, RECENT_LOW, msg_key, split
    hist, key, starts = [], None, []
    for i in range(80):
        hist.append({"role": "user", "content": f"第{i}句" + "话" * 150, "t": f"t{i}u"})
        hist.append({"role": "assistant", "content": f"回答{i}" + "嗯" * 250, "t": f"t{i}a"})
        early, recent = split(hist, keep=key)
        assert early + recent == hist and recent[0]["role"] == "user"
        assert sum(len(m["content"]) for m in recent) <= RECENT_HIGH + 500 and len(recent) <= RECENT_HIGH_MAX
        key = msg_key(recent[0])
        starts.append(len(early))
    jumps = [i for i in range(1, len(starts)) if starts[i] != starts[i - 1]]
    assert jumps and all(b - a >= 10 for a, b in zip(jumps, jumps[1:])), jumps   # 十来句才动一次
    for j in jumps:                     # 跳完剩得短：之后能接着长十来句
        n = len(hist[:2 * (j + 1)]) - starts[j]
        assert sum(len(m["content"]) for m in hist[starts[j]:2 * (j + 1)]) <= RECENT_LOW + 500, n
    # 没给 keep（刚打开、换了对话）：照老办法切
    assert split(hist)[1] and split(hist, keep="不认识")[1] == split(hist)[1]

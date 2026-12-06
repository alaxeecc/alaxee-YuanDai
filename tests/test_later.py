"""答应他以后接着做的事（later.py）：兑现不了的话不说；答应了的到时候真的接着做、做完主动发给他。不联网。"""
from __future__ import annotations

import time
from datetime import datetime

import httpx
import pytest
from fastapi.testclient import TestClient

from yuandai import later as lt
from yuandai.agent import Agent
from yuandai.config import Settings
from yuandai.later import Later, backed, promised_ahead
from yuandai.memory import FileMemoryService
from yuandai.models import MockLLM
from yuandai.reminders import PROMISE
from yuandai.server import AppState, create_app
from yuandai.tools import ToolRegistry


def ts(text: str) -> float:
    return datetime.strptime(text, "%Y-%m-%d %H:%M").timestamp()


class Clock:
    def __init__(self, text: str):
        self.t = ts(text)

    def __call__(self) -> float:
        return self.t


def call(name, cid="c1", **args):
    return {"role": "assistant", "content": None, "tool_calls": [{"id": cid, "name": name, "arguments": args}]}


def say(text):
    return {"role": "assistant", "content": text, "tool_calls": []}


# ---------------------------------------------------------------- 认出“答应以后再做 / 再找他”

@pytest.mark.parametrize("text", [
    "那我先去翻翻看。你先忙你的，我这边有眉目了再回来找你。",
    "我给自己定的节奏是：今天晚一点先给你一版初步筛出来的，明后天再把证据补齐。",
    "pandas 正在后台装着，等我装完再看看，要是非那个 key 不可再来找你。",
    "查完了我就告诉你～",
    "有结果了第一时间跟你说",
    "明天给你发一份完整的",
    # 12-01 下午云端三句：没说“给你 / 告诉你”，以前认不出；他问“为什么是明天去做？”，她承认没有非等明天的理由
    "你之前说更想要倒卖、游戏币那种快钱，我明天把这块也翻一遍，找出一个能让你我一上手就跑的。",
    "明天上午我把能真正开工的一两条挑出来给你，不再拿一堆清单敷衍你。",
    "所以该找的是量大的活，明天我就照这个标准去筛，不再拿人人都能干的清单凑数了。",
])
def test_promises_she_cannot_keep_by_herself_are_found(text):
    assert promised_ahead(text)


@pytest.mark.parametrize("text", [
    "好，记着了。",
    "你明天记得告诉我面试怎么样呀",
    "我觉得这个方向不太行，风险太大了。",
    "做好了，文件在 report.md，你看看。",
    "哈哈你又熬夜",
    "你回头问我一声，我接着弄。",                 # 检查要她改成的实话本身不算
    "明天我休息一下，看看书。",
    "跟我说说你明天要做什么",
    "我今天把这块翻了一遍，找到两个。",
])
def test_ordinary_answers_are_left_alone(text):
    assert promised_ahead(text) == []


def test_whole_sentence_is_quoted_and_backing_tools_count():
    got = promised_ahead("嗯。我先开个项目。你先忙你的，我这边有眉目了再回来找你。其他的晚点说。")
    assert got[0] == "你先忙你的，我这边有眉目了再回来找你。"
    assert backed([{"role": "assistant", "tool_calls": [{"name": "promise_later"}]}])
    assert backed([{"role": "assistant", "tool_calls": [{"function": {"name": "set_reminder"}}]}])
    assert not backed([{"role": "assistant", "tool_calls": [{"name": "read_file"}]}, {"role": "user", "content": "x"}])


# ---------------------------------------------------------------- 记下、轮到、重试、放弃

def test_promise_later_tool_needs_a_reason_it_cannot_be_done_now(tmp_path):
    """12-01 14:40 她用 promise_later 定了“明天上午把能开工的挑出来”——挑一挑当时就能做。
    工具要她说清为什么现在不能做；说不出来就别定。定时去做的、等后台命令的不用说。"""
    from yuandai.later import register_later_tools
    clock = Clock("2026-12-01 14:40")
    s = Later(tmp_path / "later.json", clock=clock)
    reg = ToolRegistry(Settings(working_dir=tmp_path, data_dir=tmp_path / "data"))
    register_later_tools(reg, s)
    tool = reg._tools["promise_later"]
    assert "why_later" in tool.parameters["properties"]
    out = tool.fn(what="把能真正开工的一两条挑出来给他", at="2026-12-02 10:00")
    assert out.startswith("错误") and "why_later" in out and "现在就用工具做完" in out and s.pending() == []
    assert tool.fn(what="把能开工的挑出来", at="2026-12-02 10:00", why_later="明天").startswith("错误")   # 太短，说不出来
    ok = tool.fn(what="看千图审核结果，过了就接着传下一批", at="2026-12-02 10:00", why_later="千图审核要一天，明早才出结果")
    assert ok.startswith("答应好了 [l1]")
    assert s.pending()[0]["why"] == "千图审核要一天，明早才出结果"
    assert "当时没马上做，是因为：千图审核要一天" in s.brief(s.pending()[0])
    assert tool.fn(what="装好依赖后接着试", after_job="job1-1").startswith("答应好了")
    assert tool.fn(what="每天看看有没有新单", at="2026-12-02 09:00", repeat="daily").startswith("定好了")
    assert s.add("直接调用的老写法不受影响", in_minutes=5).startswith("答应好了")


def test_guard_says_do_not_push_it_to_tomorrow_without_a_reason():
    from yuandai.later import GUARD_PROMPT
    assert "为什么是明天去做" in GUARD_PROMPT and "why_later" in GUARD_PROMPT
    assert GUARD_PROMPT.index("现在就做完") < GUARD_PROMPT.index("promise_later")

def test_add_needs_a_time_and_due_waits_for_the_job(tmp_path):
    clock = Clock("2026-12-01 15:00")
    s = Later(tmp_path / "later.json", clock=clock)
    assert "错误" in s.add("")
    assert "说不出时间" in s.add("给他一版初步筛选")                     # 没时间、也不等命令：不让含糊答应
    assert "已经过去" in s.add("x", at="2026-12-01 09:00")
    assert "最远" in s.add("x", at="2026-12-20 09:00")
    out = s.add("给他一版初步筛出来的股票", at="2026-12-01 21:00", said="今天晚一点先给你一版")
    assert out.startswith("答应好了 [l1]") and "21:00" in out
    assert "已经答应过了" in s.add("给他一版初步筛出来的股票", at="2026-12-01 21:10")
    assert s.add("装好依赖后扒几只票试试", after_job="job1-1").startswith("答应好了 [l2]")
    note = s.note()
    assert "[l1]" in note and "等后台命令 job1-1 跑完" in note and "cancel_later" in note
    # 定的具体时间写出来（11-30 她把 23:55 说成“十一点半之前”）；他问起 / 在等就现在做，不再写“不用现在做”
    assert "21:00" in note and "就现在做" in note and "不用现在做" not in note
    assert s.due(lambda _j: False) is None                               # l1 没到点，l2 命令还在跑
    assert s.due(lambda _j: True)["id"] == "l2"
    clock.t = ts("2026-12-01 21:00")
    assert s.due(lambda _j: False)["id"] == "l1"
    assert "取消了" in s.cancel("l2") and "错误" in s.cancel("l2")


def test_retry_then_give_up(tmp_path):
    clock = Clock("2026-12-01 15:00")
    s = Later(tmp_path / "later.json", clock=clock)
    s.add("整理方案", in_minutes=1)
    clock.t += 120
    for i in range(lt.MAX_TRIES):
        x = s.due()
        assert x is not None and x["id"] == "l1"
        s.start("l1")
        assert s.due() is None                                           # 正在做：不重复开
        x = s.retry("l1", "他来找你说话了")
        clock.t += lt.RETRY_MINUTES * 60 + 1
    assert x["status"] == lt.GAVE_UP and s.pending() == []
    assert "之前接着做过" not in s.brief({**x, "notes": []}) and "他来找你说话了" in s.brief(x)


def test_covers_the_matching_selfhood_promise(tmp_path):
    clock = Clock("2026-12-01 15:00")
    s = Later(tmp_path / "later.json", clock=clock)
    s.add("给他一版初步筛出来的股票", at="2026-12-01 21:00", said="今天晚一点先给你一版初步筛出来的")
    assert s.covers("今天晚上给他一版初步筛出来的股票", ts("2026-12-01 15:05"))
    assert not s.covers("周末陪他布置房间", ts("2026-12-01 15:05"))


# ---------------------------------------------------------------- 回答交出去之前：没安排好就提醒一次

@pytest.fixture
def settings(tmp_path):
    work = tmp_path / "work"
    work.mkdir()
    return Settings(working_dir=work, data_dir=tmp_path / "data", max_steps=12)


def make_agent(settings, script):
    llm = MockLLM(script)
    agent = Agent(settings, llm, ToolRegistry(settings), FileMemoryService(settings.memory_file))
    agent.progress = lambda _l: None
    return agent, llm


def test_unbacked_promise_gets_one_check_then_she_arranges_it(settings):
    agent, llm = make_agent(settings, [
        say("好呀，你先忙你的，我这边有眉目了再回来找你。"),
        call("promise_later", what="把能做的赚钱方向整理成三条，带理由发给他", in_minutes=120,
             said="有眉目了再回来找你", why_later="要等几家平台的客服回复开放地区"),
        say("好呀，我先琢磨着，两个小时后把整理好的三个方向发你。"),
    ])
    steps = []
    r = agent.chat("你自己想想能做点什么赚钱", on_step=steps.append)
    assert r.ok and r.answer == "好呀，我先琢磨着，两个小时后把整理好的三个方向发你。"
    check = llm.calls[1][-1]
    assert check["role"] == "user" and "【你这句回答里答应了以后的事】" in check["content"]
    assert "有眉目了再回来找你" in check["content"] and "promise_later" in check["content"]
    # 12-01：那版回答他看不到（只进了思考），最后的回答会替换它——判断、二维码要照样写进去；也不是他说的
    assert check["content"].startswith("（这条不是他发的") and "替换掉它" in check["content"] and "二维码" in check["content"]
    assert [s.data["content"] for s in steps if s.kind == "thought"] == ["好呀，你先忙你的，我这边有眉目了再回来找你。"]
    assert agent.later.pending()[0]["what"].startswith("把能做的赚钱方向")
    assert "answer.promise_check" in [e["type"] for e in agent.tasks.events(r.task_id)]
    assert "你答应他、还没做的事" in agent.dynamic_context("x")       # 下句话她知道自己答应过


def test_backed_or_plain_answers_are_not_checked_and_only_once(settings):
    agent, llm = make_agent(settings, [
        call("promise_later", what="晚上给他初步的结果", at="2026-12-31 21:00", why_later="今天的行情晚上收盘才有"),
        say("行，晚上九点前后给你一版初步的。"),
    ])
    assert agent.chat("你帮我筛一下").answer == "行，晚上九点前后给你一版初步的。" and len(llm.calls) == 2
    agent2, llm2 = make_agent(settings, [say("哈哈你又熬夜")])
    assert agent2.chat("还没睡").answer == "哈哈你又熬夜" and len(llm2.calls) == 1
    agent3, llm3 = make_agent(settings, [say("晚点告诉你"), say("你回头问我一声就行，我接着弄。")])
    assert agent3.chat("那个怎么样了").answer == "你回头问我一声就行，我接着弄。"
    agent4, llm4 = make_agent(settings, [say("晚点告诉你"), say("嗯晚点告诉你")])
    assert agent4.chat("那个怎么样了").answer == "嗯晚点告诉你" and len(llm4.calls) == 2   # 只问一次，不无限循环


def test_prompt_tells_her_a_turn_ends_when_she_stops(settings):
    agent, _llm = make_agent(settings, [say("好")])
    prompt = agent.system_prompt(dynamic=False)
    assert "一轮回答说完你就停下了" in prompt and "promise_later" in prompt


# ---------------------------------------------------------------- 服务：到时候真的接着做、做完发给他

@pytest.fixture
def env(tmp_path):
    work = tmp_path / "work"
    work.mkdir()
    cfg = tmp_path / "config.yaml"
    cfg.write_text(f"working_dir: {work}\ndata_dir: {tmp_path / 'data'}\n", encoding="utf-8")
    st = AppState(config_path=cfg, env_path=tmp_path / ".env",
                  local_path=tmp_path / "data" / "settings.local.yaml", environ={})
    st.mind_every = None
    app = create_app(st, transport=httpx.MockTransport(lambda r: httpx.Response(200, json={"data": []})))
    return st, app


def test_server_does_the_promised_work_when_due_and_tells_him(env):
    st, app = env
    with TestClient(app, base_url="http://127.0.0.1:8765") as c:
        later = st.agent.later
        assert st.later_once(force=True, wait=True)["outcome"] == "idle"          # 什么都没答应
        later.add("把三个赚钱方向整理好发给他", in_minutes=1, said="有眉目了再回来找你")
        items = later._load()
        items[0]["due"] = time.time() - 1
        later._save(items)
        assert st.later_once(wait=True)["outcome"] == "idle"                      # 他刚还在聊：等他歇一会儿
        st.busy = True
        assert st.later_once(force=True, wait=True)["outcome"] == "idle"
        st.busy = False
        notes: list[str] = []
        st.desktop_notify = notes.append
        st.later_llm_factory = lambda s: MockLLM([
            call("write_file", path="方向.md", content="1. 模板\n2. 资料整理\n3. 代写简历"),
            say("诶，整理好了：我挑了三个方向，写在 方向.md 里，最推荐做 Excel 模板。")])
        r = st.later_once(force=True, wait=True)
        assert r["outcome"] == "said" and r["id"] == "l1"
        text = "诶，整理好了：我挑了三个方向，写在 方向.md 里，最推荐做 Excel 模板。"
        assert notes == [text] and (st.settings.working_dir / "方向.md").exists()
        h = c.get("/api/history").json()["messages"]
        assert h[-1]["content"] == text and "想起答应他的" in h[-1]["proactive"]["about"][0]
        assert later.get("l1")["status"] == lt.DONE and later.pending() == []
        assert st.later_once(force=True, wait=True)["outcome"] == "idle"          # 只做一次


def test_server_retries_when_interrupted_and_owns_up_after_giving_up(env):
    st, app = env
    with TestClient(app, base_url="http://127.0.0.1:8765"):
        later = st.agent.later
        later.add("给他一版初步筛出来的股票", in_minutes=1)

        def due_now():
            items = later._load()
            items[0]["due"] = time.time() - 1
            later._save(items)
        notes: list[str] = []
        st.desktop_notify = notes.append

        class Interrupts:
            def chat(self, *_a, **_k):
                st.busy = True                    # 做着做着他来了
                return {"role": "assistant", "content": "", "tool_calls": [
                    {"id": "c", "name": "list_files", "arguments": {}}]}
        st.later_llm_factory = lambda s: Interrupts()
        for _ in range(lt.MAX_TRIES):
            due_now()
            st.busy = False
            r = st.later_once(force=True, wait=True)
        st.busy = False
        assert r["outcome"] == "gave_up" and "还没弄完" in r["text"] and "他来找你说话了" in r["text"]
        assert notes == [r["text"]]


def test_waits_for_the_background_job(env, monkeypatch):
    st, app = env
    from yuandai import jobs

    class Job:
        id, code, running = "job9-1", 0, True

        def label(self):
            return "装依赖"
    job = Job()
    monkeypatch.setattr(jobs.JOBS, "get", lambda jid: job if jid == "job9-1" else None)
    with TestClient(app, base_url="http://127.0.0.1:8765"):
        st.agent.later.add("装好依赖后扒几只票试试，把结果告诉他", after_job="job9-1")
        assert st.later_once(force=True, wait=True)["outcome"] == "idle"          # 还在装
        job.running = False
        # 没用 check_command 看结果就说“装好了、拉得下来”：话要有凭证（honesty.unbacked）问她一次，她照实改口
        llm = MockLLM([say("依赖装好了，数据都拉得下来。"), say("装依赖的命令跑完了，显示成功；输出我还没看。")])
        st.later_llm_factory = lambda s: llm
        assert st.later_once(force=True, wait=True)["outcome"] == "said"
        brief = llm.calls[0][-1]["content"]
        assert "job9-1（装依赖）跑完了，成功" in brief and "装好依赖后扒几只票试试" in brief
        assert "对不上这一轮做过的事" in llm.calls[1][-1]["content"]
        assert st.agent.history[-1]["content"] == "装依赖的命令跑完了，显示成功；输出我还没看。"


def test_selfhood_promise_already_arranged_is_not_asked_again(env):
    st, app = env
    with TestClient(app, base_url="http://127.0.0.1:8765"):
        st.agent.later.add("给他一版初步筛出来的股票", in_minutes=300, said="今天晚一点先给你一版初步筛出来的")
        st.agent.reminders.add_followup("今天晚上给他一版初步筛出来的股票", time.strftime(
            "%Y-%m-%d %H:%M", time.localtime(time.time() + 7200)), "今天晚一点先给你一版", by=PROMISE)
        item = st.agent.reminders._load()[0]
        item["due"] = time.time() - 1
        st.agent.llm = MockLLM([say("要不要现在弄？")])
        r = st.reminders_once(wait=True)
        assert r["items"][0].get("covered") and r["items"][0]["text"] == ""
        assert st.agent.llm.calls == []


def test_guard_asks_to_do_it_now_first():
    from yuandai.later import GUARD_PROMPT
    assert GUARD_PROMPT.index("现在就做完") < GUARD_PROMPT.index("promise_later")


# ---------- 定时去做（2026-12-03，PLAN“每天该做的事到点自己去做”） ----------

def test_routine_repeats_at_the_same_hour_and_keeps_last_result(tmp_path):
    clock = Clock("2026-12-03 20:00")
    later = Later(tmp_path / "later.json", clock=clock)
    assert "错误" in later.add("看新单", in_minutes=10, repeat="daily")          # 定时去做的要写钟点
    assert "错误" in later.add("看新单", at="2026-12-04 09:00", repeat="monthly")
    r = later.add("打开云译客工作台看有没有能接的新单，有就告诉他单价和交稿时间", at="2026-12-04 09:00", repeat="daily")
    assert r.startswith("定好了 [l1]") and "每天 09:00" in r
    assert later.add("一次性的事", at="2026-12-05 21:00").startswith("答应好了")   # 和答应的事分开算
    clock.t = ts("2026-12-04 09:40")                                        # 晚做了 40 分钟
    item = later.due()
    assert item["id"] == "l1"
    brief = later.brief(item)
    assert "每天 09:00" in brief and "第 1 次" in brief and "【不说】" in brief and lt.CANCEL_MARK in brief
    assert "第一次做" in brief                                               # 第一次：没有上次可比，告诉他一次
    later.start("l1")
    later.finish("l1", "")                                                  # 没新情况：没说
    x = later.get("l1")
    assert x["status"] == lt.PENDING and x["due"] == ts("2026-12-05 09:00") and x["runs"] == 1   # 钟点不漂
    assert "没新情况" in x["last"]
    clock.t = ts("2026-12-05 09:05")
    later.start("l1")
    later.finish("l1", "有两单：英译中 3000 字 60 元，明晚交")
    clock.t = ts("2026-12-05 12:00")
    note = later.note()
    assert "你定时去做的事" in note and "每天 09:00" in note and "有两单" in note and "一次性的事" in note
    assert "上次" in later.brief(later.get("l1")) and "第 3 次" in later.brief(later.get("l1"))
    assert later.cancel("l1").startswith("取消了") and all(x["id"] != "l1" for x in later.pending())


def test_routine_gives_up_one_round_but_keeps_the_next(tmp_path):
    clock = Clock("2026-12-03 08:00")
    later = Later(tmp_path / "later.json", clock=clock)
    later.add("每天签到", at="2026-12-03 09:00", repeat="workdays")
    clock.t = ts("2026-12-03 09:00")
    for i in range(lt.MAX_TRIES):
        later.start("l1")
        x = later.retry("l1", "页面打不开")
        clock.t += 31 * 60
    assert x["status"] == lt.GAVE_UP                                        # 这一次没做成：告诉他
    kept = later.get("l1")
    assert kept["status"] == lt.PENDING and kept["due"] == ts("2026-12-04 09:00") and kept["tries"] == 0
    clock.t = ts("2026-12-04 10:00")                                        # 周五做完 → 下次是周一
    later.start("l1")
    later.finish("l1", "")
    assert later.get("l1")["due"] == ts("2026-12-07 09:00")


def test_server_routine_skips_quietly_and_cancels_when_told(env):
    st, app = env
    with TestClient(app, base_url="http://127.0.0.1:8765"):
        later = st.agent.later
        at = time.strftime("%Y-%m-%d %H:%M", time.localtime(time.time() + 120))
        assert later.add("看看云译客有没有新单", at=at, repeat="daily").startswith("定好了")

        def due_now():
            items = later._load()
            items[0]["due"] = time.time() - 1
            later._save(items)
        notes: list[str] = []
        st.desktop_notify = notes.append
        due_now()
        st.later_llm_factory = lambda s: MockLLM([say("【不说】\n云译客工作台 0 单，和昨天一样")])
        assert st.later_once(force=True, wait=True)["outcome"] == "skipped"
        assert notes == [] and later.get("l1")["status"] == lt.PENDING and later.get("l1")["runs"] == 1
        assert "0 单" in later.get("l1")["last"] and "没发给他" in later.get("l1")["last"]   # 留给下次对比，他看不到
        assert "0 单" in later.brief(later.get("l1"))
        due_now()
        st.later_llm_factory = lambda s: MockLLM([say("有一单新的：中译英 2000 字，80 元，后天交。要接吗？")])
        assert st.later_once(force=True, wait=True)["outcome"] == "said" and len(notes) == 1
        assert later.get("l1")["status"] == lt.PENDING                       # 说了也还在，明天照做
        due_now()
        st.later_llm_factory = lambda s: MockLLM([say(lt.CANCEL_MARK)])
        assert st.later_once(force=True, wait=True)["outcome"] == "cancelled"
        assert later.pending() == []

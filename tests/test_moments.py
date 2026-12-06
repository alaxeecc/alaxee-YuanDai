"""做着做着该想起的记忆（moments.py：D2 开始一件事 / D3 第一次去某个网站或用某个外部服务 / D6 交差前）。

前半是挑记忆的规则，后半走真的 Agent 循环（MockLLM 当模型），看她拿到的工具结果和运行账本。不联网、不要 Key。
"""
from __future__ import annotations

import pytest

from yuandai.agent import Agent
from yuandai.config import Settings
from yuandai.memory import FileMemoryService, Memory
from yuandai.models import MockLLM
from yuandai.moments import Moments, page_name, site_key, sites_in, situational
from yuandai.planning import Plan
from yuandai.tools import Tool, ToolRegistry

PASS = {"role": "assistant", "content": '{"verdict": "pass", "reason": "有证据", "problems": []}'}

XHS_RULE = "他说过：在小红书发帖前必须先给他看一眼，不要直接发"
LOGIN_LESSON = "填网页表单之前先确认已经登录，没登录就先告诉他扫码，别反复刷新页面"
INVOICE = "他的发票抬头是远山科技有限公司，税号 91310000XXXX"


def fillers(n=140):
    """凑够条数：D1 放不下全部，得按他的原话挑（真实情况他有八百多条）。"""
    things = ["雨伞", "台灯", "茶杯", "围巾", "钥匙扣", "书签", "相框", "毛毯", "闹钟", "花盆"]
    return [Memory(content=f"杂事{i}：{things[i % 10]}放在第{i}个柜子里，颜色是第{i % 7}种", kind="fact", id=f"f{i}",
                   created_at=1000 + i) for i in range(n)] + \
        [Memory(content=f"做事方法{i}：整理{things[i % 10]}时按第{i}种顺序摆放，摆完拍照", kind="lesson", id=f"l{i}",
                created_at=1000 + i) for i in range(60)]


def mem(content, kind="fact", id="", created_at=5000, **kw):
    return Memory(content=content, kind=kind, id=id or f"m{abs(hash(content)) % 10**8}", created_at=created_at, **kw)


# ---------------------------------------------------------------- 规则

@pytest.mark.parametrize("host,key", [
    ("www.xiaohongshu.com", "xiaohongshu"), ("creator.xiaohongshu.com", "xiaohongshu"), ("news.bbc.co.uk", "bbc"),
    ("localhost:8765", ""), ("127.0.0.1", ""), ("192.168.1.5:3000", ""), ("github.com", "github"), ("x.com", ""),
])
def test_site_key(host, key):
    assert site_key(host) == key


def test_sites_and_page_name():
    assert sites_in({"url": "https://www.xiaohongshu.com/explore?x=1"}) == [("www.xiaohongshu.com", "xiaohongshu")]
    assert sites_in({"code": "await page.goto('http://localhost:3000')"}) == []
    assert page_name("- Page URL: https://x\n- Page Title: 小红书 - 你的生活指南") == "小红书"
    assert page_name("- Page Title: GitHub - foo/bar") == ""          # 英文词太泛，不拿来对
    assert page_name("没有标题") == ""


def test_situational_needs_two_rare_words_and_skips_common_ones():
    pool = fillers() + [mem(LOGIN_LESSON, "lesson", "login"), mem("他喜欢在网页上看新闻", id="news")]
    got = situational(pool, "打开报名网页，填写表单，提交")
    assert [m.id for m in got] == ["login"]               # “网页”“表单”都对上；只对上“网页”的不算
    assert situational(pool, "整理一下房间") == []         # 只对上很常见的词（“整理”在六十条里都有）
    assert situational(pool, "") == []


def test_situational_also_takes_close_meaning():
    class Near:
        def similarities(self, query, items):
            return {k: (0.7 if k == "inv" else 0.3) for k, _t in items}
    pool = fillers() + [mem(INVOICE, id="inv")]
    assert situational(pool, "帮我报销") == []
    assert [m.id for m in situational(pool, "帮我报销", meaning=Near())] == ["inv"]


def test_d2_first_plan_then_only_new_steps():
    pool = fillers() + [mem(LOGIN_LESSON, "lesson", "login"), mem(INVOICE, id="inv")]
    mo = Moments(goal="帮我报名周六的活动", shown={"l1"})
    plan = Plan()
    plan.update(requirements=["周六上午那场"], steps=["打开报名网页", "填写表单并提交"])
    text, data = mo.on_plan(plan, pool)
    assert "【开工前想起的】" in text and "先确认已经登录" in text
    assert data["point"] == "D2" and data["memories"] == ["login"] and data["first"] is True
    assert "inv" not in data["memories"]                    # 关于他的普通事实不在 D2 给（不是规矩、不是做事方法）
    plan.update(steps=[{"text": "打开报名网页", "status": "done"}, {"text": "填写表单并提交", "status": "in_progress"}])
    assert mo.on_plan(plan, pool) == ("", {})               # 只改了状态：不再查
    plan.update(steps=["打开报名网页", "填写表单并提交", "再填一张网页表单"], reason="还有第二张")
    text, data = mo.on_plan(plan, pool)
    assert text == "" and data["memories"] == []           # 想起过的不再给第二遍；没查到也记一笔


def test_d3_first_visit_matches_site_name_literally():
    pool = fillers() + [mem(XHS_RULE, "preference", "xhs"), mem("小红书的创作者中心在 creator.xiaohongshu.com", id="cc")]
    mo = Moments(goal="发出去")
    text, data = mo.on_tool("browser_navigate", {"url": "https://www.xiaohongshu.com/"},
                            "- Page Title: 小红书 - 你的生活指南", lambda: pool)
    assert "【第一次用到" in text and "必须先给他看一眼" in text and "creator" in text
    assert data == {"point": "D3", "where": "xiaohongshu、小红书", "memories": ["xhs", "cc"]}   # 规矩排在前面
    assert mo.on_tool("browser_click", {"url": "https://www.xiaohongshu.com/x"}, "", lambda: pool) == ("", {})
    text, data = mo.on_tool("cloudflare__deploy", {}, "ok", lambda: pool)
    assert text == "" and data["where"] == "cloudflare"     # 第一次用这个服务，记忆里没有：只记一笔


def test_d3_skips_tool_notes_and_local_pages():
    pool = [mem("github 的 create_issue 要先填 owner", "lesson", "t", tags=["tool:github__create_issue"]),
            mem("他的 github 账号是 alaxee", id="acc")]
    mo = Moments()
    text, data = mo.on_tool("github__create_issue", {}, "ok", lambda: pool)
    assert data["memories"] == ["acc"]                      # 工具经验已经在工具说明里了
    assert mo.on_tool("browser_navigate", {"url": "http://localhost:8765"}, "", lambda: pool) == ("", {})


def test_d6_once_when_all_steps_are_closed():
    pool = fillers() + [mem(XHS_RULE, "preference", "xhs"), mem("他喜欢小红书上的猫", id="cat")]
    mo = Moments(goal="把这篇笔记发到小红书")
    plan = Plan()
    plan.update(requirements=["发到小红书"], steps=["写笔记", "发帖"])
    assert mo.on_done(plan, pool, tool_calls=9) == ("", {})          # 还有没做完的步骤
    plan.update(steps=[{"text": "写笔记", "status": "done"}, {"text": "发帖", "status": "dropped"}])
    text, data = mo.on_done(plan, pool, tool_calls=9)
    assert text.startswith("【交差前对一下】") and "他这次的原话：“把这篇笔记发到小红书”" in text
    assert "必须先给他看一眼" in text and "猫" not in text                # 只摆规矩
    assert data == {"point": "D6", "memories": ["xhs"], "goal": True}
    assert mo.on_done(plan, pool, tool_calls=9) == ("", {})          # 一个任务只说一次


def test_d6_short_task_without_rules_says_nothing():
    mo = Moments(goal="算一下")
    plan = Plan()
    plan.update(steps=[{"text": "算", "status": "done"}])
    text, data = mo.on_done(plan, fillers(), tool_calls=2)
    assert text == "" and data == {"point": "D6", "memories": [], "goal": False}


# ---------------------------------------------------------------- 真的 Agent 循环

@pytest.fixture
def settings(tmp_path):
    work = tmp_path / "work"
    work.mkdir()
    return Settings(working_dir=work, data_dir=tmp_path / "data", max_steps=14)


def call(name, args, cid):
    return {"role": "assistant", "content": "", "tool_calls": [{"id": cid, "name": name, "arguments": args}]}


def answer(text):
    return {"role": "assistant", "content": text, "tool_calls": []}


def test_agent_recalls_at_plan_first_visit_and_before_delivering(settings):
    reg = ToolRegistry(settings)
    reg.register(Tool(name="browser_navigate", description="打开网页（测试）",
                      parameters={"type": "object", "properties": {"url": {"type": "string"}}},
                      fn=lambda url="": f"- Page URL: {url}\n- Page Title: 小红书 - 你的生活指南", read_only=True))
    mem_store = FileMemoryService(settings.memory_file)
    # 记得早（D1 挑剩下的字数时先放新的），和他这句话的字也对不上：D1 挑不到
    for m in fillers() + [mem(XHS_RULE, "preference", "xhs", created_at=1), mem(LOGIN_LESSON, "lesson", "login", created_at=1)]:
        mem_store.add(m)
    plan1 = {"requirements": ["发一篇介绍新品的笔记"], "steps": ["打开发帖网页", "填写表单并提交"]}
    done = {"steps": [{"text": "打开发帖网页", "status": "done"}, {"text": "填写表单并提交", "status": "done"}]}
    llm = MockLLM([call("update_plan", plan1, "c1"),
                   call("browser_navigate", {"url": "https://www.xiaohongshu.com/"}, "c2"),
                   call("update_plan", done, "c3"),
                   answer("笔记写好了，发之前先给你看一眼：……"), PASS, PASS])
    agent = Agent(settings, llm, reg, mem_store)
    agent.progress = lambda _l: None
    r = agent.chat("帮我把新品介绍发出去")
    best = max(llm.calls, key=lambda ms: sum(1 for m in ms if m["role"] == "tool"))
    res = [m["content"] for m in best if m["role"] == "tool"]
    assert "【开工前想起的】" in res[0] and "先确认已经登录" in res[0]
    assert "【第一次用到" in res[1] and "必须先给他看一眼" in res[1]
    assert "【交差前对一下】" in res[2] and "必须先给他看一眼" in res[2]   # 交差前再摆一遍（做得久了开头的会被挤掉）
    ev = [e for e in agent.tasks.events(r.task_id) if e["type"] == "recall.moment"]
    points = [(e.get("data") or e)["point"] for e in ev]
    assert points == ["D2", "D3", "D6"]


def test_d3_puts_lessons_and_rules_before_old_chats():
    pool = [mem(f"他让远黛排查 cloudflare 上第{i}个项目", "event", f"e{i}", created_at=9000 + i) for i in range(10)] + \
        [mem("cloudflare 上两个没挂域名的 Pages 是代理节点，要保留", id="keep", created_at=10),
         mem("排查 cloudflare 项目先看代码和配置，别凭访问量猜", "lesson", "how", created_at=5)]
    text, data = Moments().on_tool("cloudflare__list", {}, "ok", lambda: pool)
    assert data["memories"] == ["how", "keep", "e9"]


def test_d6_does_not_call_a_program_prompt_his_words():
    mo = Moments(goal="（这条不是他发的，是远黛程序给你的提示，他看不到。）\n这是你做自己项目的时间")
    plan = Plan()
    plan.update(steps=[{"text": "做", "status": "done"}])
    assert mo.on_done(plan, fillers(), tool_calls=20) == ("", {"point": "D6", "memories": [], "goal": False})

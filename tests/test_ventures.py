"""她自己的赚钱项目（ventures.py）。"""
from __future__ import annotations

import json
import time
from datetime import datetime

import httpx
import pytest
from fastapi.testclient import TestClient

from yuandai import ventures as vt
from yuandai.agent import Agent
from yuandai.config import load_settings
from yuandai.memory import FileMemoryService
from yuandai.models import MockLLM
from yuandai.reminders import VENTURE, Reminders
from yuandai.server import AppState, create_app
from yuandai.tools import ToolRegistry
from yuandai.usage import UsageLedger
from yuandai.ventures import Ventures, quiet_until



def preflight_ok(store, *ventures):
    """开工前预检（preflight.py）过了：没做预检的项目不让找他（venture_ask）。"""
    from yuandai.preflight import KEYS
    for v in ventures:
        store.preflight(v["id"], [{"item": k, "result": "ok", "evidence": "官方帮助页写着可以"} for k in KEYS])

def ts(text: str) -> float:
    return datetime.strptime(text, "%Y-%m-%d %H:%M").timestamp()


class Clock:
    def __init__(self, text: str):
        self.t = ts(text)

    def __call__(self) -> float:
        return self.t


def call(name, **args):
    return {"role": "assistant", "content": None, "tool_calls": [{"id": f"c-{name}", "name": name, "arguments": args}]}


def say(text):
    return {"role": "assistant", "content": text, "tool_calls": []}


def store(tmp_path, clock=None, cost=None):
    told: list[tuple[str, str]] = []
    s = Ventures(tmp_path / "ventures", clock=clock or Clock("2026-11-28 14:00"),
                 cost_of=cost or (lambda _p: 0.0), notify=lambda v, what, detail: told.append((what, detail)))
    return s, told


# ---------------------------------------------------------------- 开始、轮到谁、算账

def test_create_research_limits_and_due_order(tmp_path):
    clock = Clock("2026-11-28 14:00")
    s, told = store(tmp_path, clock)
    msg, r = s.start_research("他说可以花点钱")
    assert r["kind"] == vt.RESEARCH and r["budget"] == 1.0 and "他说可以花点钱" in r["goal"]
    assert "已经在调研" in s.start_research()[0]                       # 不重复调研
    assert s.create("", "x")[1] is None and s.create("A", "")[1] is None
    _m, a = s.create("模板小店", "在平台上卖 Excel 模板，卖出第一单", "1. 做三个模板", budget=99)
    assert a["budget"] == vt.TOTAL_BUDGET                              # 预算有上限
    assert "已经有一个叫" in s.create("模板小店", "又一个")[0]
    s.create("第三个", "目标")
    assert "同时在做" in s.create("第四个", "目标")[0]                  # 最多同时 3 个
    assert (tmp_path / "ventures" / a["id"] / "files").is_dir()
    assert s.due()["id"] == r["id"]                                    # 最早到点的先做
    assert "下次" in s.log(r["id"], "比较了五个方向", "选一个开工", 3)
    assert s.due()["id"] == a["id"]
    clock.t += 3 * 3600 + 1
    assert s.due()["id"] == a["id"]                                    # 还没做过的仍然最早
    # 下次时间有上下限
    s.log(a["id"], "做了", "接着做", 0)
    assert s.get(a["id"])["next_at"] == clock.t + vt.MIN_NEXT_HOURS * 3600
    s.log(a["id"], "做了", "接着做", 9999)
    assert s.get(a["id"])["next_at"] == clock.t + vt.MAX_NEXT_HOURS * 3600
    assert "错误" in s.log(a["id"], "")
    assert not told


def test_developer_routes_become_her_projects(tmp_path):
    """开发者找的路子（money/routes.yaml）开成她的项目：每条只开一次；她没收入的旧项目先暂停，有收入的照做；名额满了排队。"""
    clock = Clock("2026-11-28 14:00")
    s, told = store(tmp_path, clock)
    _m, old = s.create("问卷站", "做问卷赚小钱")
    _m, earning = s.create("倒卖点卡", "赚差价")
    s.money(earning["id"], "income", 12, "卖出一张点卡", "订单 9")
    routes = [{"id": f"r{i}", "title": f"路子{i}", "goal": f"目标{i}", "plan": f"1. 先核实{i}", "budget": 1.0}
              for i in (1, 2, 3)]
    started = s.seed_routes(routes)
    assert s.get(old["id"])["status"] == vt.PAUSED and "开发者" in s.get(old["id"])["paused_why"]
    assert s.get(earning["id"])["status"] == vt.RUNNING                  # 有收入的照常做
    mine = [v for v in s.all() if v.get("origin", "").startswith(vt.DEVELOPER)]
    assert [v["title"] for v in mine] == ["路子1", "路子2", "路子3"] and len(started) == 2
    assert all(v["budget"] == 1.0 and v["plan"].startswith("1. 先核实") for v in mine)
    queued = mine[2]
    assert queued["status"] == vt.PAUSED and queued.get("queued")          # 名额满了（3 个）：排队
    assert s.seed_routes(routes) == [] and len(s.all()) == 5               # 每条只开一次
    assert not [t for t in told if "路子" in t[0]]                          # 开项目不打扰他（停了才说）
    s.finish(mine[0]["id"], "stop", "核实发现不收 AI 作品")
    assert s.seed_routes(routes) == []                                    # 停掉的不会再开
    s.due()
    assert s.get(queued["id"])["status"] == vt.RUNNING                    # 空出名额，排队的开始
    assert "排队" not in (s.get(queued["id"]).get("paused_why") or "")


def test_her_paused_projects_come_back_when_there_is_room(tmp_path):
    """开新路子时她没收入的项目去排队，有名额就自己接着做（12-03：千图网在等审核，以前一暂停就要他开口才动）；
    以前那样“要他开口”暂停的，也改成排队接着做。"""
    clock = Clock("2026-12-03 10:00")
    s, _told = store(tmp_path, clock)
    _m, review = s.create("千图网模板", "等审核")
    s.seed_routes([{"id": "r1", "title": "路子1", "goal": "g", "plan": "1. 核实", "priority": 1}])
    assert s.get(review["id"])["status"] == vt.RUNNING                  # 名额够（1 条路子 + 它）：不停
    _m, old = s.create("点卡", "赚差价")
    s._edit(old["id"], lambda x: x.update(status=vt.PAUSED, paused_why=(
        "开发者给了新的赚钱路子，先集中做那几条；这个还没收入，先暂停（他说“继续那个项目”就接着做）")))
    s.seed_routes([{"id": "r1", "title": "路子1", "goal": "g", "plan": "1. 核实", "priority": 1}])
    assert s.get(old["id"])["status"] == vt.RUNNING                      # 旧版本那样停的：有名额就接着做
    routes = [{"id": f"r{i}", "title": f"路子{i}", "goal": "g", "plan": "1. 核实", "priority": i} for i in (1, 2, 3)]
    s.seed_routes(routes)                                                # 名额满了：她的项目排队，不是停死
    assert all(s.get(x["id"])["status"] == vt.PAUSED and s.get(x["id"]).get("queued") for x in (review, old))
    s.finish(next(v for v in s.all() if v["title"] == "路子3")["id"], "stop", "核实没过")
    s.due()
    assert vt.RUNNING in (s.get(review["id"])["status"], s.get(old["id"])["status"])


def test_route_plan_edits_reach_running_projects(tmp_path):
    """开发者改了路子的目标和做法（云端看到她卡在哪一步）：还在做的项目跟着改；停了的不动。"""
    s, _told = store(tmp_path, Clock("2026-12-03 18:00"))
    routes = [{"id": "r1", "title": "路子1", "goal": "上架", "plan": "1. 核实，venture_ask", "priority": 1},
              {"id": "r2", "title": "路子2", "goal": "g", "plan": "旧做法", "priority": 2}]
    s.seed_routes(routes)
    r1, r2 = (next(v for v in s.all() if v["title"] == t) for t in ("路子1", "路子2"))
    s.finish(r2["id"], "stop", "核实没过")
    routes[0].update(goal="设好收款", plan="收款在 Development → Insights → Payouts")
    routes[1]["plan"] = "新做法"
    s.seed_routes(routes)
    assert s.get(r1["id"])["goal"] == "设好收款" and "Payouts" in s.get(r1["id"])["plan"]
    assert s.get(r2["id"])["plan"] == "旧做法"                            # 停了的不改
    assert "Payouts" in s.brief(s.get(r1["id"]))                          # 她下次做的时候看得到


def test_chat_can_read_one_projects_plan_and_recent_log(tmp_path):
    """12-03：他在聊天里问 Apify 收款在哪，聊天里的她只看得到项目名字——现在 list_ventures(id) 能看到做法和最近日志。"""
    from yuandai.ventures import _chat_tools
    s, _told = store(tmp_path)
    _m, v = s.create("Apify 爬虫", "设好收款", "收款在 Development → Insights → Payouts")
    s.log(v["id"], "发布到 Store，跑出 93 条", "设收款", 1)
    tool = next(t for t in _chat_tools(s) if t.name == "list_ventures")
    out = tool.fn(id=v["id"])
    assert "Payouts" in out and "93 条" in out and "设收款" in out
    assert "错误" in tool.fn(id="v99") and v["id"] in tool.fn()


def test_rules_leave_direction_to_her():
    """12-03 他说“别问我啊我不知道，能赚钱就行”：方向她自己定；要他做的只走 venture_ask（日志他看不到）。"""
    assert "方向你自己定" in vt.RULES and "venture_ask" in vt.RULES and "看不到" in vt.RULES
    assert "能赚钱就行" in vt.DEFAULT_TERMS


def test_more_urgent_route_takes_the_slot(tmp_path):
    """后来的路子更要紧（priority 小）：最不要紧、还没收入的开发者路子回去排队让出名额；有收入的不让；空出名额按先后接着做。"""
    clock = Clock("2026-12-02 14:00")
    s, _told = store(tmp_path, clock)
    routes = [{"id": f"r{i}", "title": f"路子{i}", "goal": "g", "plan": "1. 核实", "priority": p}
              for i, p in ((1, 2), (2, 4), (3, 3))]
    s.seed_routes(routes)
    by = {v["title"]: v for v in s.all()}
    assert all(v["status"] == vt.RUNNING for v in by.values())
    routes.append({"id": "r4", "title": "翻译", "goal": "g", "plan": "1. 核实", "priority": 1})
    assert len(s.seed_routes(routes)) == 1
    assert s.get(by["路子2"]["id"])["status"] == vt.PAUSED and s.get(by["路子2"]["id"]).get("queued")   # 最不要紧的让位
    assert "更要紧" in s.get(by["路子2"]["id"])["paused_why"]
    assert next(v for v in s.all() if v["title"] == "翻译")["status"] == vt.RUNNING
    s.money(by["路子3"]["id"], "income", 5, "第一笔", "结算单 1")
    routes.append({"id": "r5", "title": "路子5", "goal": "g", "plan": "1. 核实", "priority": 0})
    s.seed_routes(routes)
    r5 = next(v for v in s.all() if v["title"] == "路子5")
    assert s.get(by["路子1"]["id"])["status"] == vt.PAUSED                  # 没收入的路子1 让位
    assert s.get(by["路子3"]["id"])["status"] == vt.RUNNING                 # 有收入的不让
    assert r5["status"] == vt.RUNNING
    s.finish(r5["id"], "stop", "核实没过")
    s.due()
    assert s.get(by["路子1"]["id"])["status"] == vt.RUNNING                 # 排队的按先后：路子1（2）先于路子2（4）
    assert s.get(by["路子2"]["id"])["status"] == vt.PAUSED
    routes[1]["priority"] = 0.5                                           # 开发者改了先后：已开的项目跟着改
    s.seed_routes(routes)
    assert s.get(by["路子2"]["id"])["priority"] == 0.5
    assert s.get(by["路子2"]["id"])["status"] == vt.RUNNING                 # 排队的更要紧了：换上来
    assert s.get(by["路子1"]["id"])["status"] == vt.PAUSED and s.get(by["路子1"]["id"]).get("queued")
    assert s.get(by["路子3"]["id"])["status"] == vt.RUNNING                 # 有收入的不动
    s.seed_routes(routes)
    assert s.get(by["路子2"]["id"])["status"] == vt.RUNNING                 # 没变化：不来回换


def test_routes_file_is_valid():
    """仓库里的 money/routes.yaml 读得出来，每条都有 id、名字、目标、做法，长度在项目能存下的范围里。"""
    from yuandai.config import PROJECT_ROOT
    routes = vt.load_routes(PROJECT_ROOT / "money" / "routes.yaml")
    assert len(routes) >= 1 and len({r["id"] for r in routes}) == len(routes)
    for r in routes:
        assert len(r["title"]) <= 40 and len(r["goal"]) <= 400 and 0 < len(r["plan"]) <= 3000
        assert "核实" in r["plan"] and "venture_ask" in r["plan"]           # 先核实、要他做的事说清楚
    assert vt.load_routes(None) == []                                     # 测试里不自动开（conftest）


def test_budget_pauses_and_asks_him(tmp_path):
    spent = {"自己的项目：模板小店": 3.5}
    s, told = store(tmp_path, cost=lambda p: spent.get(p, 0.0))
    _m, v = s.create("模板小店", "卖模板")
    assert s.due() is None                                             # 超了预算：不做
    assert s.get(v["id"])["status"] == vt.PAUSED and "预算" in told[0][0]
    assert "加预算" in told[0][1]
    assert "接着做了" in s.control(v["id"], "resume", budget=6)
    assert s.get(v["id"])["budget"] == 6 and s.due()["id"] == v["id"]
    spent["自己的项目：模板小店"] = 0.1
    spent["自己的项目：另一个"] = vt.TOTAL_BUDGET
    s.create("另一个", "目标")
    assert s.due() is None                                             # 所有项目合计到了上限：都不做


def test_money_needs_evidence_and_income_tells_him(tmp_path):
    s, told = store(tmp_path)
    _m, v = s.create("模板小店", "卖模板")
    assert "证据" in s.money(v["id"], "income", 9.9, "卖出一份周计划模板")
    assert "错误" in s.money(v["id"], "maybe", 1, "x") and "错误" in s.money(v["id"], "income", -1, "x", "y")
    assert "支出" in s.money(v["id"], "expense", 5, "买字体授权", "订单 A1")
    assert not told                                                    # 花钱不打扰他（大钱之前已经问过他）
    assert "收入" in s.money(v["id"], "income", 9.9, "卖出一份周计划模板", "订单 2026112801")
    assert "赚到钱了" in told[0][0] and "9.9" in told[0][0] and "订单 2026112801" in told[0][1]
    assert s.totals(s.get(v["id"])) == {"income": 9.9, "expense": 5.0, "model": 0.0}
    assert "收入 9.9 元" in s.summary_text()


def test_ask_waits_for_his_answer(tmp_path):
    clock = Clock("2026-11-28 14:00")
    s, told = store(tmp_path, clock)
    _m, v = s.create("模板小店", "卖模板")
    preflight_ok(s, v)
    out = s.ask(v["id"], "帮我在小红书注册个账号并登录到浏览器里", "发帖要账号", minutes=5, blocking=True)
    assert "停着" in out and s.get(v["id"])["status"] == vt.WAITING
    assert "需要他帮忙" in told[0][0] and "5 分钟" in told[0][0]
    assert "已经问过" in s.ask(v["id"], "帮我在小红书注册个账号并登录到浏览器里", "再问一次")
    assert len(told) == 1
    assert s.due() is None                                             # 等他回复：先不做
    assert "在等他回复" in s.note() and "venture_control(answer)" in s.note()
    clock.t += 3600
    assert "记下了他的回复" in s.control(v["id"], "answer", "登好了，用户名在浏览器里")
    after = s.get(v["id"])
    assert after["status"] == vt.RUNNING and after["needs"][0]["answer"] == "登好了，用户名在浏览器里"
    assert s.due()["id"] == v["id"]
    assert "他回复：登好了" in s.brief(after)
    assert "在等他回复" not in s.note()


def test_no_income_for_too_long(tmp_path):
    clock = Clock("2026-11-01 10:00")
    s, told = store(tmp_path, clock)
    _m, v = s.create("内容号", "做一个能接广告的号")
    _m, r = s.start_research()
    assert vt.stop_days(v) == vt.GIVE_UP_DAYS                            # 她自己开的：默认止损天数
    clock.t += 40 * 86400
    s.due()
    assert s.get(v["id"])["status"] == vt.RUNNING                        # 日历上过了 40 天，可她一天没动手（等他、电脑关着）：不算
    for _ in range(vt.review_days(v)):
        s.log(v["id"], "发了两篇", next_in_hours=1)
        s.log(v["id"], "又看了看数据", next_in_hours=1)                   # 一天写几次日志也只算一天
        s.log(v["id"], "程序记的", auto=True)
        clock.t += 86400
    assert vt.work_days(s.get(v["id"])) == vt.review_days(v)
    assert "认真想清楚" in s.brief(s.get(v["id"])) and f"做到第 {vt.GIVE_UP_DAYS} 天" in s.brief(s.get(v["id"]))
    assert "认真想清楚" not in s.brief(s.get(r["id"])) and "止损" not in s.brief(s.get(r["id"]))
    while vt.work_days(s.get(v["id"])) < vt.GIVE_UP_DAYS:
        s.log(v["id"], "接着发", next_in_hours=1)
        clock.t += 86400
    assert s.due()["id"] == r["id"]                                      # 调研的不算
    after = s.get(v["id"])
    assert after["status"] == vt.STOPPED and "没赚到钱" in told[0][0] and "止损线 30 天" in after["end_why"]
    assert "再给 15 天" in told[0][1]
    assert s.get(r["id"])["status"] == vt.RUNNING
    s.control(v["id"], "resume")                                         # 他说继续：再给一半，不会下一轮又停
    s.due()
    after = s.get(v["id"])
    assert after["status"] == vt.RUNNING and vt.stop_days(after) == vt.GIVE_UP_DAYS + 15
    s.control(v["id"], "pause")
    s.control(v["id"], "resume")                                         # 没到止损线的暂停/继续：不加天数
    assert vt.stop_days(s.get(v["id"])) == vt.GIVE_UP_DAYS + 15


def test_route_stop_days_follow_routes_yaml(tmp_path):
    clock = Clock("2026-12-03 10:00")
    s, told = store(tmp_path, clock)
    routes = [{"id": "r1-fast", "title": "快的", "goal": "g", "priority": 1, "budget": 1.0, "stop_days": 3},
              {"id": "r2-slow", "title": "慢的", "goal": "g", "priority": 2, "budget": 1.0}]
    s.seed_routes(routes)
    fast, slow = (next(v for v in s.all() if v["title"] == t) for t in ("快的", "慢的"))
    assert vt.stop_days(fast) == 3 and vt.stop_days(slow) == vt.GIVE_UP_DAYS
    preflight_ok(s, fast)
    s.ask(fast["id"], "注册", "要账号", blocking=True)
    for _ in range(5):                                                    # 等他注册的日子不算
        clock.t += 86400
        s.due()
    assert s.get(fast["id"])["status"] == vt.WAITING
    s.answer_need(fast["id"], "n1", "好了")
    for _ in range(3):
        s.log(fast["id"], "做了", next_in_hours=1)
        clock.t += 86400
    s.due()
    assert s.get(fast["id"])["status"] == vt.STOPPED and s.get(slow["id"])["status"] == vt.RUNNING
    row = next(r for r in s.board()["rows"] if r["title"] == "慢的")
    assert row["stop_days"] == vt.GIVE_UP_DAYS and row["work_days"] == 0
    routes[1]["stop_days"] = 10                                           # 开发者改了止损天数：已经开了的也跟着改
    s.seed_routes(routes)
    assert vt.stop_days(s.get(slow["id"])) == 10
    from yuandai.config import PROJECT_ROOT
    real = vt.load_routes(PROJECT_ROOT / "money" / "routes.yaml")
    assert real and all(isinstance(r.get("stop_days"), int) and 7 <= r["stop_days"] <= 60 for r in real)


def test_finish_and_pivot(tmp_path):
    s, told = store(tmp_path)
    _m, r = s.start_research()
    assert "做完了" in s.finish(r["id"], "done", "选好了：卖 Excel 模板")
    assert told[-1][0] == "赚钱的路子调研完了" and "选好了：卖 Excel 模板" in told[-1][1]   # 调研有结果：告诉他（不然“找到方向告诉你”落空）
    told.clear()
    _m, v = s.create("模板小店", "卖模板")
    assert "错误" in s.finish(v["id"], "maybe", "x") and "错误" in s.finish(v["id"], "stop", "")
    s.finish(v["id"], "pivot", "没人买，换成做简历模板")
    assert "换方向" in told[0][0]
    assert s.note() == ""                                              # 没有在做的项目：什么都不附
    _m, w = s.create("简历模板", "卖简历模板")
    assert "没人买，换成做简历模板" in s.brief(w) and "以前的项目" in s.brief(w)   # 以前的结果和原因：别重复踩坑


def test_quiet_hours():
    assert quiet_until(ts("2026-11-28 14:00")) == 0
    assert quiet_until(ts("2026-11-28 23:30")) == ts("2026-11-29 08:30")
    assert quiet_until(ts("2026-11-29 03:00")) == ts("2026-11-29 08:30")
    assert quiet_until(ts("2026-11-29 08:00")) == 0


def test_ledger_cost_by_purpose(tmp_path):
    led = UsageLedger(tmp_path / "usage")
    month = time.strftime("%Y-%m")
    led.root.mkdir(parents=True)
    rows = [{"purpose": "自己的项目：模板小店", "cost": 0.4}, {"purpose": "聊天", "cost": 1.0},
            {"purpose": "自己的项目：模板小店", "cost": 0.1}]
    (led.root / f"{month}.jsonl").write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in rows), encoding="utf-8")
    assert led.purpose_cost("自己的项目：模板小店") == pytest.approx(0.5)
    assert led.purpose_cost("没有的") == 0


# ---------------------------------------------------------------- 和他聊天时

@pytest.fixture
def settings(tmp_path):
    work = tmp_path / "work"
    work.mkdir()
    cfg = tmp_path / "config.yaml"
    cfg.write_text(f"working_dir: {work}\ndata_dir: {tmp_path / 'data'}\n", encoding="utf-8")
    return load_settings(cfg, env_path=tmp_path / ".env", environ={}, local_path=tmp_path / "local.yaml")


def test_he_asks_her_to_make_money_and_she_hears_back(settings):
    llm = MockLLM([call("start_venture", research=True, about="可以花钱但要看回报"), say("好，我先去看看做什么合适～")])
    agent = Agent(settings, llm, ToolRegistry(settings), FileMemoryService(settings.memory_file))
    agent.now = lambda: ts("2026-11-28 14:00")
    res = agent.chat("你自己去赚点钱吧，我也不知道做什么合适")
    assert res.verification is None                                    # 记账类：不用检查员
    [r] = agent.ventures.all()
    assert r["kind"] == vt.RESEARCH and "可以花钱但要看回报" in r["goal"]
    # 下一句：她知道自己在做什么项目
    agent.llm = MockLLM([say("在找呢")])
    agent.chat("那个赚钱的事怎么样了")
    assert "「找赚钱的路子」在做" in agent.llm.calls[0][-1]["content"]
    # 她的项目找他：变成到点说的事；半夜不说，等到早上
    agent.ventures.ask(r["id"], "帮我开个闲鱼账号", "要上架", minutes=5)
    [item] = agent.reminders._load()
    assert item["by"] == VENTURE and "闲鱼" in item["what"] and item["due"] == ts("2026-11-28 14:01")
    agent.now = lambda: ts("2026-11-28 23:40")
    agent.ventures.clock = agent.now
    agent.ventures.money(r["id"], "income", 20, "第一单", "订单 1")
    assert agent.reminders._load()[1]["due"] == ts("2026-11-29 08:30")
    rem = agent.reminders
    rem.clock = lambda: ts("2026-11-29 08:31")
    prompt = rem.prompt_for(agent.reminders._load()[1])
    assert "赚到钱了" in prompt and "订单 1" in prompt and "不夸大" in prompt
    assert "第一单" in rem.fallback_text(agent.reminders._load()[1])


def test_reminders_keep_venture_news_without_model(tmp_path):
    r = Reminders(tmp_path / "r.json", clock=Clock("2026-11-28 14:00"))
    r.add("项目「模板小店」赚到钱了：9.9元", in_minutes=1, said="证据：订单 1", by=VENTURE)
    item = r._load()[0]
    assert r.fallback_text(item) == "项目「模板小店」赚到钱了：9.9元（证据：订单 1）"


# ---------------------------------------------------------------- 做一段

def make_worker(settings, script):
    import dataclasses

    def make(folder):
        s = dataclasses.replace(settings, working_dir=folder, data_dir=folder.parent / "data")
        return Agent(s, MockLLM(script), memory=FileMemoryService(settings.memory_file))
    return make


def test_session_does_work_in_its_own_folder_and_logs(settings, tmp_path):
    clock = Clock("2026-11-28 14:00")
    s, told = store(tmp_path, clock)
    _m, v = s.create("模板小店", "卖 Excel 模板", "1. 做第一个模板")
    script = [call("write_file", path="周计划模板说明.md", content="# 周计划模板\n给上班族用"),
              call("venture_log", summary="写好了第一个模板的说明", next_step="做成 Excel", next_in_hours=2,
                   files="周计划模板说明.md"),
              say("写好了模板说明，下次做成 Excel。")]
    out = vt.run_session(s, v, make_worker(settings, script), should_stop=lambda: False)
    assert out["status"] == "completed" and "write_file" in out["tools"] and "venture_log" in out["tools"]
    assert (tmp_path / "ventures" / v["id"] / "files" / "周计划模板说明.md").exists()
    after = s.get(v["id"])
    assert after["log"][-1]["summary"] == "写好了第一个模板的说明" and after["sessions"] == 1
    assert after["next_at"] == clock.t + 2 * 3600
    assert not (settings.working_dir / "周计划模板说明.md").exists()     # 碰不到他的工作目录
    assert not settings.chat_log.exists()                              # 不混进和他的聊天记录


def test_session_brief_and_tools(settings, tmp_path):
    s, _told = store(tmp_path)
    _m, v = s.create("模板小店", "卖 Excel 模板", "1. 做第一个模板")
    script = [say("先停在这")]
    seen = {}

    def make(folder):
        a = make_worker(settings, script)(folder)
        seen["agent"] = a
        return a
    vt.run_session(s, v, make, should_stop=lambda: False)
    a = seen["agent"]
    names = set(a.tools.all_tools())
    assert {"venture_log", "venture_money", "venture_ask", "venture_finish", "start_venture", "list_ventures"} <= names
    assert not names & {"set_reminder", "venture_control"}
    assert a.purpose == "自己的项目：模板小店"
    prompt = a.llm.calls[0][-1]["content"]
    assert "不刷单" in prompt and "卖 Excel 模板" in prompt and "还没开始" in prompt
    # 她没写日志就停了：自动记一笔，半小时后再来
    after = s.get(v["id"])
    assert after["log"][-1].get("auto") and "没做完就停了" in after["log"][-1]["summary"]
    assert after["next_at"] == s.clock() + vt.RETRY_HOURS * 3600


def test_session_stops_when_he_talks(settings, tmp_path):
    s, _told = store(tmp_path)
    _m, v = s.create("模板小店", "卖模板")
    out = vt.run_session(s, v, make_worker(settings, [say("x")]), should_stop=lambda: True)
    assert out["status"] != "completed"
    assert "他来找你说话了" in s.get(v["id"])["log"][-1]["summary"]


def test_worker_can_open_the_chosen_project(settings, tmp_path):
    s, told = store(tmp_path)
    _m, r = s.start_research()
    script = [call("write_file", path="方案.md", content="# 方案\n选：Excel 模板"),
              call("start_venture", title="模板小店", goal="卖 Excel 模板", plan="1. 做三个"),
              call("venture_finish", decision="done", reason="选好了"),
              say("选好了")]
    vt.run_session(s, r, make_worker(settings, script), should_stop=lambda: False)
    items = {x["title"]: x for x in s.all()}
    assert items["找赚钱的路子"]["status"] == vt.DONE
    assert items["模板小店"]["status"] == vt.RUNNING and "从项目 v1" in items["模板小店"]["origin"]
    assert not items["找赚钱的路子"]["log"]                            # 结束了：不用补日志
    assert told[-1][0] == "赚钱的路子调研完了，选了「模板小店」，已经开始做了"   # 调研有结果：告诉他选了什么


# ---------------------------------------------------------------- 服务：空闲时自己做

def test_server_opens_developer_routes_once(tmp_path, monkeypatch):
    routes = tmp_path / "routes.yaml"
    routes.write_text("routes:\n  - id: r1\n    title: 办公模板投稿\n    goal: 第一份审核通过\n    plan: 先核实\n    budget: 1\n",
                      encoding="utf-8")
    monkeypatch.setattr(vt, "ROUTES_FILE", routes)
    work = tmp_path / "work"
    work.mkdir()
    cfg = tmp_path / "config.yaml"
    cfg.write_text(f"working_dir: {work}\ndata_dir: {tmp_path / 'data'}\n", encoding="utf-8")
    st = AppState(config_path=cfg, env_path=tmp_path / ".env",
                  local_path=tmp_path / "data" / "settings.local.yaml", environ={})
    st.mind_every = None
    app = create_app(st, transport=httpx.MockTransport(lambda r: httpx.Response(200, json={"data": []})))
    with TestClient(app, base_url="http://127.0.0.1:8765"):
        st.local_shared = lambda: True                                    # 本机模型
        st.busy = True
        assert st.ventures_once(wait=True)["outcome"] == "idle"         # 他在说话：不做项目，但路子先开好
        [v] = st.agent.ventures.all()
        assert v["title"] == "办公模板投稿" and v["status"] == vt.RUNNING and "r1" in v["origin"]
        st.agent.ventures.finish(v["id"], "stop", "不收")
        st.ventures_once(wait=True)
        assert len(st.agent.ventures.all()) == 1                         # 一次启动只开一次


def test_server_runs_a_session_on_local_model_only_when_idle(tmp_path):
    work = tmp_path / "work"
    work.mkdir()
    cfg = tmp_path / "config.yaml"
    cfg.write_text(f"working_dir: {work}\ndata_dir: {tmp_path / 'data'}\n", encoding="utf-8")
    st = AppState(config_path=cfg, env_path=tmp_path / ".env",
                  local_path=tmp_path / "data" / "settings.local.yaml", environ={})
    st.mind_every = None
    app = create_app(st, transport=httpx.MockTransport(lambda r: httpx.Response(200, json={"data": []})))
    with TestClient(app, base_url="http://127.0.0.1:8765") as c:
        st.local_shared = lambda: True                                    # 本机模型：和聊天抢一台电脑
        assert st.ventures_once(wait=True)["outcome"] == "idle"         # 没有项目
        _m, v = st.agent.ventures.create("模板小店", "卖模板")
        assert st.ventures_once(wait=True)["outcome"] == "idle"         # 他刚还在：不做
        st.venture_llm_factory = lambda s: MockLLM([
            call("venture_log", summary="查了平台规则", next_step="做模板", next_in_hours=1), say("查完了")])
        st.busy = True
        assert st.ventures_once(force=True, wait=True)["outcome"] == "idle"
        st.busy = False
        r = st.ventures_once(force=True, wait=True)
        assert r["outcome"] == "done" and r["venture"] == v["id"]
        assert r["minutes"] == vt.SESSION_MINUTES                         # 他刚离开：做一小段
        assert st.agent.ventures.get(v["id"])["log"][-1]["summary"] == "查了平台规则"
        assert st.ventures_once(force=True, wait=True)["outcome"] == "idle"   # 还没到下次
        st.agent.ventures._edit(v["id"], lambda x: x.update(next_at=0))
        st.idle_for = lambda: vt.LONG_IDLE + 1                          # 他离开很久了：做久一点
        st.venture_llm_factory = lambda s: MockLLM([
            call("venture_log", summary="做了第一个模板", next_step="上架", next_in_hours=1), say("做完了")])
        assert st.ventures_once(force=True, wait=True)["minutes"] == vt.LONG_SESSION_MINUTES
        info = c.get("/api/ventures").json()
        assert info["items"][0]["title"] == "模板小店" and info["items"][0]["log"][-1]["summary"] == "做了第一个模板"
        assert info["last"]["venture"] == v["id"]


def test_she_knows_she_can_earn_and_shell_tools_hide_when_off(settings):
    import dataclasses
    agent = Agent(settings, MockLLM([say("好")]), ToolRegistry(settings), FileMemoryService(settings.memory_file))
    prompt = agent.system_prompt(dynamic=False)
    assert "start_venture" in prompt and "别推说做不到" in prompt
    names = {t["function"]["name"] for t in agent.tools.schemas(lazy=True)}
    # 12-06 工具瘦身：start_venture 收进“你自己的项目”组，提示里写明在哪组；她自己打开（toolbox.py）
    assert "start_venture（“你自己的项目”组）" in prompt and "- 你自己的项目（list_ventures、start_venture" in prompt
    assert "start_venture" not in names and not names & {"run_command", "start_command", "check_command", "stop_command"}
    assert "start_command" not in prompt                               # 不能运行命令：说明也不带
    on = dataclasses.replace(settings, allow_shell=True)
    agent2 = Agent(on, MockLLM([say("好")]), ToolRegistry(on), FileMemoryService(on.memory_file))
    assert "run_command" in {t["function"]["name"] for t in agent2.tools.schemas(lazy=True)}
    assert "后台命令" in agent2.tools.lazy_groups()                    # start_command 在“后台命令”组里
    assert "start_command" in agent2.system_prompt(dynamic=False)


# ---------------------------------------------------------------- 他给她的条件（2026-12-02）

def test_her_terms_are_what_he_said_and_she_plans_with_them(tmp_path):
    """她说“出不了门也没本钱”、只想得出模板/众包/表格：以前提示里没有他实际愿意给的东西，还让她挑“最不用他插手”的。"""
    s, _told = store(tmp_path)
    assert s.terms() == vt.DEFAULT_TERMS
    for said in ("人在中国", "需要什么平台的账号他来提供", "花 500 能赚回 800", "先用最少的钱验证", "运行命令"):
        assert said in vt.DEFAULT_TERMS
    _m, r = s.start_research()
    assert "最不用他插手" not in r["plan"] and "不算扣分" in r["plan"] and "他给你的条件" in r["plan"]
    brief = s.brief(s.get(r["id"]))
    assert "## 他给你的条件（你的本钱）" in brief and "花 500 能赚回 800" in brief
    assert "赚不回来最多亏多少" in vt.RULES                                 # 要钱时说清回报，不是只说花多少
    assert "花 500 能赚回 800" in s.summary_text()                      # 聊天时 list_ventures 看得到
    assert "花 500 能赚回 800" in Ventures(tmp_path / "empty").summary_text()


def test_new_terms_make_old_projects_rethink_once(tmp_path):
    s, _told = store(tmp_path)
    _m, old = s.create("模板小店", "卖 Excel 模板")
    s._edit(old["id"], lambda x: x.pop("terms_seen"))                  # 改之前开的项目：没记过条件
    assert "不一样了" in s.brief(s.get(old["id"]))
    assert "不一样了" not in s.brief(s.get(old["id"]))                   # 只提醒一次
    _m, fresh = s.create("配音接单", "接配音单")
    assert "不一样了" not in s.brief(s.get(fresh["id"]))                 # 按现在的条件开的
    assert "错误" in s.set_terms("  ")
    assert "记下了" in s.set_terms("钱：每月最多 200 元")
    assert s.terms() == "钱：每月最多 200 元" and "每月最多 200 元" in s.brief(s.get(fresh["id"]))
    assert "不一样了" in s.brief(s.get(old["id"]))                       # 他又改了：再想一次
    assert "不一样了" not in s.brief(s.get(old["id"]))


def test_he_tells_her_new_terms_in_chat_and_worker_cannot_change_them(settings, tmp_path):
    llm = MockLLM([call("venture_terms", text="账号：闲鱼和小红书都可以用。钱：看回报。"), say("记住啦")])
    agent = Agent(settings, llm, ToolRegistry(settings), FileMemoryService(settings.memory_file))
    prompt = agent.system_prompt(dynamic=False)
    assert "别推说做不到、没本钱" in prompt and "帮你实名" in prompt
    agent.chat("小红书账号也给你用，钱的话看回报")
    assert agent.ventures.terms() == "账号：闲鱼和小红书都可以用。钱：看回报。"
    s, _told = store(tmp_path)
    _m, v = s.create("模板小店", "卖 Excel 模板")
    seen = {}

    def make(folder):
        a = make_worker(settings, [say("先停")])(folder)
        seen["agent"] = a
        return a
    vt.run_session(s, v, make, should_stop=lambda: False)
    assert "venture_terms" not in seen["agent"].tools._tools        # 条件只有他能改


def test_project_commands_follow_his_shell_switch(tmp_path):
    import dataclasses
    for allowed in (False, True):
        cfg = tmp_path / f"c{allowed}.yaml"
        cfg.write_text(f"working_dir: {tmp_path}\ndata_dir: {tmp_path / 'data'}\n", encoding="utf-8")
        st = AppState(config_path=cfg, env_path=tmp_path / ".env", local_path=tmp_path / "local.yaml", environ={})
        st.settings = dataclasses.replace(st.settings, allow_shell=allowed)
        folder = tmp_path / "ventures" / "v1" / "files"
        folder.mkdir(parents=True, exist_ok=True)
        st.venture_llm_factory = lambda s: MockLLM([say("好")])
        a = st._venture_agent(folder)
        assert a.settings.allow_shell is allowed and a.settings.working_dir == folder
        assert not a.settings.allow_write_outside_root and not a.settings.allow_read_outside_root
        assert ("run_command" in {t["function"]["name"] for t in a.tools.schemas(lazy=True)}) is allowed


# ---------------------------------------------------------------- 交接：要他做的事
def test_handoff_page_need_then_she_resumes_right_away(tmp_path):
    clock = Clock("2026-12-02 14:00")
    s, told = store(tmp_path, clock)
    _m, a = s.create("Apify 爬虫", "上架")
    _m, b = s.create("千图网", "投稿")
    preflight_ok(s, a, b)
    assert "错误" in s.ask(a["id"], "注册 Apify", "要账号", url="apify.com/sign-up")
    s.ask(a["id"], "在打开的页面注册 Apify 并登录", "上架要账号", minutes=5, blocking=True, url="https://console.apify.com/sign-up")
    s.ask(b["id"], "主擅长方向选哪个？", "注册要填")
    assert "现在去做" in told[0][1] and "回复她" in told[1][1]
    needs = s.open_needs()
    assert [(n["venture"], n["url"]) for n in needs] == [(a["id"], "https://console.apify.com/sign-up"), (b["id"], None)]
    assert s.get(a["id"])["status"] == vt.WAITING and s.kicked == ""
    s._edit(b["id"], lambda x: x.update(next_at=0))
    clock.t += 600
    assert "马上接着做" in s.answer_need(a["id"], "n1")
    assert "已经回复过" in s.answer_need(a["id"], "n1")
    v = s.get(a["id"])
    assert v["status"] == vt.RUNNING and v["needs"][0]["answer"] == "做好了" and s.kicked == a["id"]
    assert s.due(prefer=a["id"])["id"] == a["id"]                      # 他刚做好的先做，不管谁先到点
    brief = s.brief(v)
    assert "先在你的浏览器里打开那一页（https://console.apify.com/sign-up）确认真的好了" in brief
    s.log(a["id"], "确认登录好了", "写爬虫", 1)
    assert "确认真的好了" not in s.brief(s.get(a["id"]))                # 确认过就不再提
    assert [n["venture"] for n in s.open_needs()] == [b["id"]]
    s.control(b["id"], "pause", "他说先停")
    assert s.open_needs() == []                                        # 暂停的项目问的先不列


def test_chat_answer_also_resumes_right_away(tmp_path):
    s, _told = store(tmp_path)
    _m, v = s.create("模板小店", "卖模板")
    s.ask(v["id"], "登录千图网", "要账号", blocking=True, url="https://www.58pic.com/")
    s.control(v["id"], "answer", "登好了")
    assert s.kicked == v["id"]


class FakeBrowser:
    """她自己的浏览器（McpManager 的样子）：平时 --headless；relaunch 换配置重开。"""
    def __init__(self):
        from types import SimpleNamespace
        self.calls = []
        self.servers = {"browser": SimpleNamespace(spec={"command": "npx", "args": ["--headless"]}, error="")}
        self.recent = {}

    def relaunch(self, name, spec):
        self.calls.append((name, "relaunch", "--headless" in spec["args"]))
        self.servers[name].spec = spec
        return True

    def call(self, server, tool, args):
        self.calls.append((server, tool, args))
        return "### Page\n- Page URL: " + args.get("url", "")


def test_server_handoff_opens_her_browser_and_kicks_the_project(tmp_path):
    work = tmp_path / "work"
    work.mkdir()
    cfg = tmp_path / "config.yaml"
    cfg.write_text(f"working_dir: {work}\ndata_dir: {tmp_path / 'data'}\n", encoding="utf-8")
    st = AppState(config_path=cfg, env_path=tmp_path / ".env",
                  local_path=tmp_path / "data" / "settings.local.yaml", environ={})
    st.mind_every = None
    app = create_app(st, transport=httpx.MockTransport(lambda r: httpx.Response(200, json={"data": []})))
    with TestClient(app, base_url="http://127.0.0.1:8765") as c:
        store_ = st.agent.ventures
        _m, v = store_.create("Apify 爬虫", "上架")
        preflight_ok(store_, v)
        store_.ask(v["id"], "注册 Apify", "要账号", blocking=True, url="https://console.apify.com/sign-up")
        store_.ask(v["id"], "用哪个邮箱？", "注册要填")
        assert [n["id"] for n in c.get("/api/ventures/needs").json()["items"]] == ["n1", "n2"]
        body = {"venture": v["id"], "need": "n1"}
        hdr = {"X-Yuandai": "1"}
        assert c.post("/api/ventures/needs/open", json=body).status_code == 403
        r = c.post("/api/ventures/needs/open", json=body, headers=hdr)
        assert r.status_code == 400 and "自己用浏览器" in r.json()["detail"]   # 没装浏览器：告诉他怎么装
        b = FakeBrowser()
        st._browser = lambda: (b, "browser")
        assert c.post("/api/ventures/needs/open", json={"venture": v["id"], "need": "n2"}, headers=hdr).status_code == 400
        assert c.post("/api/ventures/needs/open", json=body, headers=hdr).json()["ok"]
        assert b.calls == [("browser", "relaunch", False),           # 开着窗口重开（同一个资料夹），再打开那一页
                           ("browser", "browser_navigate", {"url": "https://console.apify.com/sign-up"})]
        assert st.handing_off() and c.get("/api/ventures/needs").json()["handing_off"]
        assert st.browser_once()["outcome"] == "idle"                     # 他还在弄：窗口不收
        store_._edit(v["id"], lambda x: x.update(status=vt.RUNNING, next_at=0))
        assert st.ventures_once(force=True, wait=True)["outcome"] == "idle"     # 他在用她的浏览器：她不碰
        assert st.flipwatch_once(force=True, wait=True)["outcome"] == "idle"
        store_._edit(v["id"], lambda x: x.update(status=vt.WAITING, next_at=time.time() + 3600))
        st.local_shared = lambda: True                                     # 本机模型、他正在跟她说话：等说完再接着做
        st.busy = True
        r = c.post("/api/ventures/needs/done", json=body, headers=hdr).json()
        assert r["ok"] and not r["started"] and not st.handing_off()
        assert b.calls[-1][1] == "browser_navigate"                       # 刚弄好：窗口先留着
        assert st.browser_once()["outcome"] == "idle"                     # 她还在回答：窗口不收
        st.busy = False
        st._browser_shown_at -= st.BROWSER_HIDE_AFTER + 1                  # 闲够了：收回后台（按原来的 --headless）
        st.sharer.last_user_at = min(st.sharer.last_user_at, time.time() - st.BROWSER_HIDE_AFTER - 1)
        assert st.browser_once()["outcome"] == "hidden" and b.calls[-1] == ("browser", "relaunch", True)
        assert st.browser_once()["outcome"] == "idle"
        assert store_.kicked == v["id"] and [n["id"] for n in store_.open_needs()] == ["n2"]
        st.local_shared = lambda: False                                    # 云端模型：他还在聊，她照样接着做
        st.venture_llm_factory = lambda s: MockLLM([
            call("venture_log", summary="确认登录好了", next_step="写爬虫", next_in_hours=1), say("好了")])
        assert st.idle_for() < vt.IDLE_BEFORE
        r = st.ventures_once(wait=True)                                    # 不等他歇 10 分钟，也不等他说完
        assert r["outcome"] == "done" and r["venture"] == v["id"] and store_.kicked == ""
        assert c.post("/api/ventures/needs/done", json=body, headers=hdr).status_code == 404
        board = c.get("/api/ventures/board").json()                        # 赚钱面板：他点了“现在去做”，时间记上了
        row = board["rows"][0]
        assert row["id"] == v["id"] and [w["id"] for w in row["waiting"]] == ["n2"]
        assert 0.5 <= row["his_minutes_total"] <= vt.HIS_MAX_MINUTES and row["doing"]["summary"] == "确认登录好了"
        assert board["running"] is False and board["running_id"] is None


# ---------------------------------------------------------------- 赚钱面板（阶段 1 第 3 项）

def test_board_shows_progress_waits_income_cost_and_his_minutes(tmp_path):
    clock = Clock("2026-12-03 10:00")
    s, _told = store(tmp_path, clock, cost=lambda _p: 0.42)
    _m, a = s.create("千图网 投稿", "第一笔收入")
    _m, b = s.create("Apify 爬虫", "上架拿第一笔")
    _m, old = s.create("旧项目", "x")
    s.control(old["id"], "stop", "没收入")
    s._edit(old["id"], lambda x: x.update(ended_at=ts("2026-11-20 10:00")))  # 上个月就停了：不列
    s.log(a["id"], "传了 5 张图", next_step="等审核", next_in_hours=6, deadline="2026-12-04 18:00", deadline_what="活动稿")
    s.money(a["id"], "income", 12, "卖出一张", evidence="订单 58-1234")
    s.money(a["id"], "income", 2, "美元收入", evidence="PayPal 9XY", currency="USD")
    s.money(a["id"], "expense", 3, "会员", evidence="")
    preflight_ok(s, a, b)
    s.ask(b["id"], "注册 Apify", "要账号", blocking=True, url="https://console.apify.com/sign-up")
    s.ask(a["id"], "选哪个分类？", "投稿要填", minutes=2)
    s.need_opened(b["id"], "n1")
    s.need_opened(b["id"], "n1")                                         # 点两次按第一次算
    clock.t += 7 * 60
    s.answer_need(b["id"], "n1", "注册好了")
    s.answer_need(a["id"], "n1", "插画")                                  # 没点“现在去做”：按她估的 2 分钟
    s.ask(b["id"], "填 PayPal 邮箱", "收款")
    clock.t += 50 * 60
    s._edit(b["id"], lambda x: x["needs"][-1].update(opened_at=clock.t - 5 * 3600))
    r = s.board()
    assert r["month"] == "2026-12" and [x["title"] for x in r["rows"]] == ["千图网 投稿", "Apify 爬虫"]
    qt, ap = r["rows"]
    assert qt["income_month"] == round(12 + 2 * vt.USD_CNY, 2) and qt["expense_month"] == 3
    assert [i["evidence"] for i in qt["incomes"]] == ["订单 58-1234", "PayPal 9XY"]
    assert qt["deadline"] == ts("2026-12-04 18:00") and qt["deadline_what"] == "活动稿"
    assert qt["doing"]["summary"] == "传了 5 张图" and qt["doing"]["next"] == "等审核" and qt["next_at"]
    assert qt["his_minutes_month"] == 2 and qt["model_month"] == 0.42 and qt["day"] == 1
    assert ap["status"] == "running" and ap["his_minutes_month"] == 7
    assert [w["what"] for w in ap["waiting"]] == ["填 PayPal 邮箱"]          # 还没答的才算“在等他”
    t = r["totals"]
    assert t["income"] == qt["income_month"] and t["his_minutes"] == 9 and t["model_usd"] == round(0.42 * 2, 4)
    assert t["net"] == round(t["income"] - 3 - 0.84 * vt.USD_CNY, 2)
    assert vt._his_minutes({"opened_at": clock.t - 5 * 3600}, clock.t) == vt.HIS_MAX_MINUTES   # 忘了点“做好了”：最多 30 分钟
    clock.t = ts("2027-01-02 10:00")                                       # 下个月：这个月的数从 0 算，累计还在
    qt2 = s.board()["rows"][0]
    assert qt2["income_month"] == 0 and qt2["income_total"] == qt["income_month"] and qt2["his_minutes_month"] == 0


# ---------------------------------------------------------------- 交稿时间、他聊天时也做（阶段 1 第 2 项）

def test_parse_when_reads_common_deadline_formats():
    now = ts("2026-12-02 20:00")
    assert vt.parse_when("2026-12-03 18:00", now) == ts("2026-12-03 18:00")
    assert vt.parse_when("12-03 18:00", now) == ts("2026-12-03 18:00")
    assert vt.parse_when("12月3日 18点30分", now) == ts("2026-12-03 18:30")
    assert vt.parse_when("21:30", now) == ts("2026-12-02 21:30")
    assert vt.parse_when("18:00", now) == ts("2026-12-03 18:00")          # 今天的过了：明天
    assert vt.parse_when("01-05 09:00", now) == ts("2027-01-05 09:00")    # 没写年份、早过了：明年
    for bad in ("明天", "25:00", "13-40 10:00", "", "asap"):
        assert vt.parse_when(bad, now) is None, bad


def test_deadline_jumps_the_queue_and_caps_next_visit(tmp_path):
    clock = Clock("2026-12-02 20:00")
    s, _told = store(tmp_path, clock)
    _m, a = s.create("模板小店", "卖模板")
    _m, b = s.create("云译客", "接翻译单")
    s._edit(a["id"], lambda x: x.update(next_at=ts("2026-12-02 19:00")))   # a 先到点
    s._edit(b["id"], lambda x: x.update(next_at=ts("2026-12-02 19:30")))
    assert s.due()["id"] == a["id"]
    msg = s.log(b["id"], "接了一单 2000 字", "开始译", 6, deadline="2026-12-03 10:00", deadline_what="2000 字说明书，交到平台")
    assert "还剩 14.0 小时" in msg and "优先" in msg
    v = s.get(b["id"])
    assert v["deadline"] == ts("2026-12-03 10:00") and v["deadline_what"].startswith("2000 字")
    assert v["next_at"] == ts("2026-12-03 02:00")                          # 她说 6 小时后，没超过截止前 1 小时
    s.log(b["id"], "译了一半", "接着译", 24)                                # 写 24 小时：压到截止前 1 小时
    assert s.get(b["id"])["next_at"] == ts("2026-12-03 09:00") and s.get(b["id"])["deadline"]   # 不写 deadline 不改
    clock.t = ts("2026-12-03 09:00")
    s._edit(a["id"], lambda x: x.update(next_at=ts("2026-12-03 08:00")))   # a 更早到点，但 b 快截止了
    assert s.due()["id"] == b["id"] and s.urgent(b) and not s.urgent(a)
    brief = s.brief(s.get(b["id"]))
    assert "## 交稿时间：2026-12-03 周四 10:00 前（还剩 1.0 小时）：2000 字说明书" in brief and 'deadline="none"' in brief
    assert "10:00 前要交" in s.note() and "来不及就不接" in vt.RULES
    assert "没看懂" in s.log(b["id"], "x", "y", 1, deadline="明早") and s.get(b["id"])["deadline"] == ts("2026-12-03 10:00")
    assert "已经过了" in s.log(b["id"], "x", "y", 1, deadline="2026-12-03 08:00")
    assert "清掉了" in s.log(b["id"], "交了", "等验收", 24, deadline="none")
    v = s.get(b["id"])
    assert "deadline" not in v and v["next_at"] == ts("2026-12-04 09:00")


def test_forgotten_deadline_is_dropped_a_day_later(tmp_path):
    clock = Clock("2026-12-02 20:00")
    s, _told = store(tmp_path, clock)
    _m, v = s.create("云译客", "接翻译单")
    s.log(v["id"], "接了一单", "译", 1, deadline="2026-12-03 10:00", deadline_what="说明书")
    clock.t = ts("2026-12-03 12:00")
    s.due()
    assert s.get(v["id"])["deadline"] and "已经过了 2.0 小时" in s.brief(s.get(v["id"]))
    clock.t = ts("2026-12-04 11:00")
    s.due()
    v = s.get(v["id"])
    assert "deadline" not in v and "过去一天了还没清" in v["log"][-1]["summary"]


class _Browser:
    """她的浏览器（Playwright MCP）：只要 recent（谁在什么时候用过）。"""

    def __init__(self):
        self.recent = {"browser": []}

    def call(self, server, tool, args):
        return ""


def test_cloud_model_keeps_working_while_he_chats_but_yields_the_browser(tmp_path):
    work = tmp_path / "work"
    work.mkdir()
    cfg = tmp_path / "config.yaml"
    cfg.write_text(f"working_dir: {work}\ndata_dir: {tmp_path / 'data'}\n", encoding="utf-8")
    st = AppState(config_path=cfg, env_path=tmp_path / ".env",
                  local_path=tmp_path / "data" / "settings.local.yaml", environ={})
    st.mind_every = None
    app = create_app(st, transport=httpx.MockTransport(lambda r: httpx.Response(200, json={"data": []})))
    with TestClient(app, base_url="http://127.0.0.1:8765"):
        store_ = st.agent.ventures
        _m, v = store_.create("云译客", "接翻译单")
        assert not st.local_shared() and st.idle_for() < vt.IDLE_BEFORE
        st.busy = True                                                     # 他正在聊天
        st.venture_llm_factory = lambda s: MockLLM([
            call("venture_log", summary="接了一单", next_step="译", next_in_hours=1,
                 deadline=time.strftime("%Y-%m-%d %H:%M", time.localtime(time.time() + 5 * 3600))), say("好")])
        r = st.ventures_once(wait=True)                                    # 不等他歇 10 分钟、不等他说完
        assert r["outcome"] == "done" and r["minutes"] == vt.SESSION_MINUTES
        store_._edit(v["id"], lambda x: x.update(next_at=0))
        st._venture_checked = 0
        b = _Browser()
        st._browser = lambda: (b, "browser")
        b.recent["browser"].append((time.time(), vt.PURPOSE_PREFIX + "云译客"))   # 项目自己用的：不算
        st.venture_llm_factory = lambda s: MockLLM([
            call("venture_log", summary="译了一段", next_step="接着译", next_in_hours=1), say("好")])
        r = st.ventures_once(wait=True)
        assert r["outcome"] == "done" and r["minutes"] == vt.LONG_SESSION_MINUTES   # 快到交稿时间：做久一点

        class Chatty(MockLLM):                                             # 做到一半，他在聊天里让她开网页
            def chat(self, *a, **k):
                b.recent["browser"].append((time.time() + 0.01, "聊天"))
                return super().chat(*a, **k)
        store_._edit(v["id"], lambda x: x.update(next_at=0))
        st._venture_checked = 0
        st.venture_llm_factory = lambda s: Chatty([call("list_ventures"), say("好")])
        r = st.ventures_once(wait=True)
        log = store_.get(v["id"])["log"][-1]
        assert r["outcome"] == "done" and log["auto"] and "浏览器，先让给他" in log["summary"]
        store_._edit(v["id"], lambda x: x.update(next_at=0))
        st._venture_checked = 0
        assert st.ventures_once(wait=True)["outcome"] == "idle"           # 他刚用过浏览器：10 分钟内不开工
        b.recent["browser"] = [(time.time() - vt.BROWSER_YIELD - 1, "聊天")]
        st.venture_llm_factory = lambda s: MockLLM([
            call("venture_log", summary="接着译", next_step="校对", next_in_hours=1), say("好")])
        assert st.ventures_once(wait=True)["outcome"] == "done"


def test_promised_later_task_goes_before_a_normal_project(tmp_path):
    work = tmp_path / "work"
    work.mkdir()
    cfg = tmp_path / "config.yaml"
    cfg.write_text(f"working_dir: {work}\ndata_dir: {tmp_path / 'data'}\n", encoding="utf-8")
    st = AppState(config_path=cfg, env_path=tmp_path / ".env",
                  local_path=tmp_path / "data" / "settings.local.yaml", environ={})
    st.mind_every = None
    app = create_app(st, transport=httpx.MockTransport(lambda r: httpx.Response(200, json={"data": []})))
    with TestClient(app, base_url="http://127.0.0.1:8765"):
        store_ = st.agent.ventures
        _m, v = store_.create("模板小店", "卖模板")

        class Due:
            item = {"id": "l1"}

            def due(self, *a):
                return self.item
        st.agent.later = Due()
        assert st.ventures_once(force=True, wait=True)["outcome"] == "idle"     # 答应他的事先做
        store_._edit(v["id"], lambda x: x.update(deadline=time.time() + 3600))
        st.venture_llm_factory = lambda s: MockLLM([
            call("venture_log", summary="赶稿", next_step="交", next_in_hours=0.5), say("好")])
        assert st.ventures_once(force=True, wait=True)["outcome"] == "done"     # 快到交稿时间的照做


LONG_ERR = ("模型调用失败：请求太频繁或额度用完了（429）：这个服务限制了调用次数，已自动等待重试仍然不行。可以过几分钟再试，或换一个额度更多的模型。"
            "原始信息：RuntimeError: 模型接口返回 429: {\"error\":{\"message\":\"cache-only admission rejected a cold request\"}}" + "x" * 300)


def test_failed_runs_take_little_room_in_her_next_brief(tmp_path):
    # 12-02：每条“没做完”把整段报错抄两遍，一条八百多字；项目说明一万多字，本机模型一开浏览器就放不下
    s, _told = store(tmp_path)
    _m, v = s.create("CS2 价差", "找价差")
    assert vt.error_gist(LONG_ERR) == "模型调用失败：请求太频繁或额度用完了（429）：这个服务限制了调用次数，已自动等待重试仍然不行"
    s.log(v["id"], "核实了三家的手续费", "抓价格", 1)
    for _ in range(3):
        s.log(v["id"], f"这次没做完就停了（{LONG_ERR}）。做过：open_tools。说到：{LONG_ERR}", "接着上次没做完的", 1, auto=True)
    brief = s.brief(s.get(v["id"]))
    assert "核实了三家的手续费" in brief and "连着 3 次没做完" in brief
    assert brief.count("没做完就停了") == 1 and "原始信息" not in brief.split("## 最近做了什么")[1][:vt.AUTO_SHOW + 80]
    assert len(brief.split("## 最近做了什么")[1].split("\n\n")[0]) < 500

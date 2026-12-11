"""倒卖账本（flips.py）：价格 → 净价差 → 模拟单 → 有实绩才找他投钱。"""
from __future__ import annotations

from datetime import datetime

from yuandai import flips as fl
from yuandai import ventures as vt
from yuandai.flips import Flips
from yuandai.ventures import Ventures

URL = "https://example.com/item/1"


class Registry:
    def __init__(self):
        self._tools = {}

    def register(self, tool) -> None:
        self._tools[tool.name] = tool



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

    def go(self, text: str) -> None:
        self.t = ts(text)


def test_prices_need_real_evidence_and_fees_are_checked(tmp_path):
    f = Flips(tmp_path, Clock("2026-12-03 10:00"))
    assert "错误" in f.note_price("v1", "金币 1000", "A站", "ask", 10, "")             # 没出处的价格不算
    assert "错误" in f.note_price("v1", "金币 1000", "A站", "low", 10, URL)
    assert "错误" in f.note_price("v1", "金币 1000", "A站", "ask", 0, URL)
    assert "错误" in f.note_price("v1", "", "A站", "ask", 10, URL)
    msg = f.note_price("v1", "金币 1000", "A站", "ask", 10, URL)
    assert "记下了" in msg and "flip_fees" in msg                                      # 费用没记：提醒补
    assert "错误" in f.set_fees("v1", "A站", sell_pct=-1)
    assert "错误" in f.set_fees("v1", "A站", sell_pct=100)
    assert "2.5%" in f.set_fees("v1", "B站", sell_pct=2.5, withdraw_pct=1, lock_days=7)
    assert "flip_fees" not in f.note_price("v1", "金币 1000", "B站", "bid", 11, URL)


def test_scan_deducts_fees_prefers_instant_sale_and_flags_one_off_spreads(tmp_path):
    clock = Clock("2026-12-03 10:00")
    f = Flips(tmp_path, clock)
    f.set_fees("v", "A站", buy_pct=1)
    f.set_fees("v", "B站", sell_pct=5, withdraw_pct=1)
    f.note_price("v", "点卡 100", "A站", "ask", 90, URL)
    f.note_price("v", "点卡 100", "B站", "ask", 99, URL)
    f.note_price("v", "点卡 100", "B站", "bid", 97, URL)
    f.note_price("v", "皮肤", "A站", "ask", 50, URL)
    f.note_price("v", "皮肤", "B站", "bid", 50, URL)                                  # 账面持平，扣费就亏
    rows = f.scan("v")
    best = rows[0]
    assert best["item"] == "点卡 100" and best["buy_at"] == "A站" and best["sell"] == 97 and best["instant"]
    expected = 97 * 0.95 * 0.99 - 90 * 1.01                                            # 用求购价，扣两边费用
    assert abs(best["profit"] - round(expected, 2)) < 0.01
    skin = next(r for r in rows if r["item"] == "皮肤" and r["buy_at"] == "A站")
    assert skin["profit"] < 0                                                           # 不扣费会以为能做
    text = f.scan_text("v")
    assert "只看到过一天" in text
    clock.go("2026-12-05 10:00")                                                        # 两天后：旧价格过期了
    assert "还算不出价差" in f.scan_text("v")


def test_scan_reports_persistence_and_worst_drop_inside_lock(tmp_path):
    clock = Clock("2026-12-01 10:00")
    f = Flips(tmp_path, clock)
    f.set_fees("v", "BUFF", lock_days=7)
    for day, buy, sell in (("01", 80, 100), ("02", 80, 100), ("03", 80, 70), ("04", 80, 100)):
        clock.go(f"2026-12-{day} 10:00")
        f.note_price("v", "刀", "BUFF", "ask", buy, URL)
        f.note_price("v", "刀", "Steam", "bid", sell, URL)
    r = next(x for x in f.scan("v") if x["buy_at"] == "BUFF")
    assert r["days_seen"] == 4 and r["days_good"] == 3
    assert abs(r["worst_drop"] - (-0.3)) < 1e-9                                        # 锁 7 天里卖价从 100 跌到 70
    assert "最多跌过 30.0%" in f.scan_text("v") and "锁 7 天" in f.scan_text("v")
    assert "提不成现金" in f.set_fees("v", "Steam", sell_pct=13, cash_out=False)
    assert "平台余额，不是现金" in f.scan_text("v")                                      # Steam 卖掉是钱包余额


def test_paper_trades_cannot_use_hindsight_and_ready_needs_a_real_record(tmp_path):
    clock = Clock("2026-12-03 10:00")
    f = Flips(tmp_path, clock)
    f.set_fees("v", "A站", lock_days=7)
    f.set_fees("v", "B站", sell_pct=2)
    assert "错误" in f.paper_open("v", "金币", "A站", "B站")                           # 没有刚看到的价
    f.note_price("v", "金币", "A站", "ask", 100, URL)
    assert "错误" in f.paper_open("v", "金币", "A站", "A站")
    clock.go("2026-12-03 17:00")
    assert "6 小时" in f.paper_open("v", "金币", "A站", "B站")                         # 价格太旧
    clock.go("2026-12-03 11:00")
    assert "[p1]" in f.paper_open("v", "金币", "A站", "B站", qty=2)
    f.note_price("v", "金币", "B站", "bid", 130, URL)                                  # 锁定期里看到的高价
    assert "锁定期" in f.paper_close("v", "p1")
    clock.go("2026-12-10 12:00")
    assert "解锁以后" in f.paper_close("v", "p1")                                      # 锁定期里的价不能用
    f.note_price("v", "金币", "B站", "bid", 110, URL)
    msg = f.paper_close("v", "p1")
    assert "赚 15.60 元" in msg                                                         # (110×0.98 − 100) × 2
    assert "已经平过" in f.paper_close("v", "p1")
    s = f.stats("v")
    assert s["closed"] == 1 and s["profit"] == 15.6 and not s["ready"]
    assert "再平 4 张" in f.report("v")
    for _ in range(4):                                                                   # 再四张：两赚两亏，合计净赚但胜率不够
        clock.go("2026-12-11 10:00")
        f.note_price("v", "金币", "A站", "ask", 100, URL)
        tid = f.paper_open("v", "金币", "A站", "B站").split("[")[1].split("]")[0]
        clock.go("2026-12-19 10:00")
        f.note_price("v", "金币", "B站", "bid", 101 if int(tid[1:]) % 2 else 105, URL)
        f.paper_close("v", tid)
    s = f.stats("v")
    assert s["closed"] == 5 and s["wins"] == 3 and s["ready"]                           # 3/5 = 60%，合计净赚
    assert "已经算验证过了" in f.report("v")


def test_ventures_wire_flips_into_tools_brief_and_asks(tmp_path):
    clock = Clock("2026-12-03 10:00")
    told: list[tuple[str, str]] = []
    s = Ventures(tmp_path / "ventures", clock=clock, cost_of=lambda _p: 0.0,
                 notify=lambda v, what, detail: told.append((what, detail)))
    _m, v = s.create("点卡差价", "低买高卖点卡", "1. 记价格 2. 模拟单")
    preflight_ok(s, v)
    assert "倒卖账本" not in s.brief(v)                                                 # 没用过就不占提示
    reg = Registry()
    vt.register_worker_tools(reg, s, v["id"])
    names = set(reg._tools)
    assert {"flip_price", "flip_fees", "flip_scan", "flip_paper"} <= names
    reg._tools["flip_price"].fn(item="点卡 100", platform="A站", side="ask", price=90, url=URL)
    reg._tools["flip_price"].fn(item="点卡 100", platform="B站", side="bid", price=97, url=URL)
    assert "flips.json" in str(s.flips.path(v["id"])) and not str(s.flips.path(v["id"])).startswith(str(s.folder(v["id"])))
    b = s.brief(s.get(v["id"]))
    assert "倒卖账本" in b and "点卡 100" in b and "模拟单" in b
    s.ask(v["id"], "投 200 元买点卡", "价差稳定")
    assert "一张都没平过" in told[-1][1]                                                # 他看到的是：没验证过
    assert "一张都没平过" in s.get(v["id"])["needs"][-1]["why"]


def test_rules_allow_flipping_but_not_usdt_and_rule_changes_trigger_one_rethink(tmp_path, monkeypatch):
    assert "倒卖" in vt.RULES and "USDT" in vt.RULES and "担保" in vt.RULES and "炒币" not in vt.RULES
    assert "flip_paper" in vt.RULES
    s = Ventures(tmp_path / "ventures", clock=Clock("2026-12-03 10:00"), cost_of=lambda _p: 0.0)
    _m, v = s.create("什么值得买", "写文章拿激励", "1. 写")
    assert "不一样了" not in s.brief(s.get(v["id"]))
    monkeypatch.setattr(vt, "RULES", vt.RULES + "\n- 新规矩")
    assert "不一样了" in s.brief(s.get(v["id"]))                                        # 规矩变了也想一次方向
    assert "不一样了" not in s.brief(s.get(v["id"]))
    assert fl.READY_TRADES >= 3


# ---------------------------------------------------------------- 自动看价

def test_parse_price_and_json_pick():
    assert fl.parse_price("¥ 1,234.50") == 1234.5 and fl.parse_price("1.2万") == 12000
    assert fl.parse_price("在售 12.3 元") == 12.3 and fl.parse_price("暂无") is None
    assert fl.json_pick({"data": {"items": [{"price": "9.9"}]}}, "data.items.0.price") == "9.9"
    assert fl.json_pick({"data": []}, "data.0.price") is None and fl.json_pick({"a": 1}, "b") is None


def test_watch_add_tries_once_and_runs_without_her(tmp_path):
    clock = Clock("2026-12-03 10:00")
    f = Flips(tmp_path, clock)
    assert "用不了" in f.watch_add("v", "点卡", "A站", "ask", URL, "page", ".price")      # 没接上读取器
    page = {"text": "¥ 95.5"}
    f.reader = lambda w: page["text"]
    assert "错误" in f.watch_add("v", "点卡", "A站", "ask", URL, "page", "")              # 没写选择器
    assert "错误" in f.watch_add("v", "点卡", "A站", "ask", "ftp://x", "page", ".price")
    page["text"] = "错误：页面上找不到这个元素"
    msg = f.watch_add("v", "点卡", "A站", "ask", URL, "page", ".nope")
    assert "没读到价格" in msg and "找不到这个元素" in msg and "不加" in msg              # 读不到不加，告诉她读到了什么
    assert f.watch_list("v") == "还没有自动看的价。"
    page["text"] = "¥ 95.5"
    assert "[w1]" in f.watch_add("v", "点卡", "A站", "ask", URL, "page", ".price", every_hours=0.1)
    assert "已经在盯" in f.watch_add("v", "点卡", "A站", "ask", URL, "page", ".price")
    d = f._load("v")
    assert d["watch"][0]["every"] == fl.WATCH_MIN_HOURS and d["prices"][-1]["price"] == 95.5   # 加的时候那次也记了
    assert f.watch_due(["v"]) == []
    clock.go("2026-12-03 11:01")
    assert f.watch_due(["v"]) == [("v", "w1")]
    page["text"] = "¥ 97"
    assert f.watch_run("v", "w1") is True
    assert f._load("v")["prices"][-1]["price"] == 97 and f._load("v")["prices"][-1]["note"] == "自动看价"
    f.set_fees("v", "B站")
    f.note_price("v", "点卡", "B站", "bid", 120, URL)
    for i in range(fl.WATCH_FAILS):                                                      # 页面改版：连着读不到
        clock.go(f"2026-12-03 1{3 + i}:00")
        page["text"] = "错误：页面上找不到这个元素"
        assert f.watch_run("v", "w1") is False
    assert f.watch_due(["v"]) == []                                                      # 坏了就不再白读
    assert "坏了" in f.brief("v") and "要修" in f.brief("v")
    assert "不盯 w1" in f.watch_remove("v", "w1") and "错误" in f.watch_remove("v", "w1")


def test_reader_uses_the_browser_result_only_and_json_paths():
    calls = []

    def mcp(server, tool, args):
        calls.append((server, tool, args))
        if tool == "browser_navigate":
            return "### Page\n- Page URL: https://x"
        return '### Result\n"¥ 88.8"\n\n### Ran Playwright code\n```js\nawait page.evaluate(\'() => 12345\');\n```'
    read = fl.make_reader(mcp, lambda url: None, browser="edge")
    assert fl.parse_price(read({"how": "page", "url": URL, "pick": "div.price"})) == 88.8   # 不会读到代码里的 12345
    assert calls[0][:2] == ("edge", "browser_navigate") and '"div.price"' in calls[1][2]["function"]
    assert "找不到" in fl.mcp_result("### Result\nnull\n")
    assert fl.mcp_result("错误：MCP 服务 browser 没有连接").startswith("错误")
    assert "浏览器自动化没装好" in fl.make_reader(None, lambda u: None)({"how": "page", "url": URL, "pick": "x"})

    class R:
        def json(self):
            return {"success": True, "lowest_price": "¥ 12.34"}
    read = fl.make_reader(None, lambda url: R())
    assert read({"how": "json", "url": URL, "pick": "lowest_price"}) == "¥ 12.34"
    assert read({"how": "json", "url": URL, "pick": "median"}).startswith("错误")


def test_server_reads_due_prices_only_when_he_is_away(tmp_path):
    import httpx
    from fastapi.testclient import TestClient

    from yuandai.server import AppState, create_app
    work = tmp_path / "work"
    work.mkdir()
    cfg = tmp_path / "config.yaml"
    cfg.write_text(f"working_dir: {work}\ndata_dir: {tmp_path / 'data'}\n", encoding="utf-8")
    st = AppState(config_path=cfg, env_path=tmp_path / ".env", local_path=tmp_path / "data" / "settings.local.yaml", environ={})
    st.mind_every = None
    app = create_app(st, transport=httpx.MockTransport(lambda r: httpx.Response(200, json={"data": []})))
    with TestClient(app, base_url="http://127.0.0.1:8765"):
        store = st.agent.ventures
        assert st.flipwatch_once(force=True, wait=True)["outcome"] == "idle"              # 没有项目
        _m, v = store.create("点卡差价", "低买高卖")
        prices = iter(["¥ 90", "¥ 91"])
        st._flip_reader = lambda s: setattr(s.flips, "reader", lambda w: next(prices))
        st._flip_reader(store)
        assert "[w1]" in store.flips.watch_add(v["id"], "点卡", "A站", "ask", URL, "page", ".p")
        assert st.flipwatch_once(force=True, wait=True)["outcome"] == "idle"              # 还没到点
        d = store.flips._load(v["id"])
        d["watch"][0]["next"] = 0
        store.flips._save(v["id"], d)
        assert st.flipwatch_once(wait=True)["outcome"] == "idle"                          # 他刚还在
        st.venturing = True
        assert st.flipwatch_once(force=True, wait=True)["outcome"] == "idle"              # 她在用浏览器做项目
        st.venturing = False
        assert st.flipwatch_once(force=True, wait=True) == {"outcome": "done", "read": 1, "failed": 0}
        assert store.flips._load(v["id"])["prices"][-1]["price"] == 91
        store.control(v["id"], "pause")
        d = store.flips._load(v["id"])
        d["watch"][0]["next"] = 0
        store.flips._save(v["id"], d)
        assert st.flipwatch_once(force=True, wait=True)["outcome"] == "idle"              # 暂停的项目不读


def test_watch_concurrent_add_rechecks_after_trial_read(tmp_path):
    import threading
    from concurrent.futures import ThreadPoolExecutor
    f = Flips(tmp_path)
    barrier = threading.Barrier(2)
    def reader(_w):
        barrier.wait(timeout=5)
        return "12"
    f.reader = reader
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(lambda _: f.watch_add("v", "物品", "平台", "ask", URL, "page", ".p"), range(2)))
    data = f._load("v")
    assert len(data["watch"]) == 1 and len(data["prices"]) == 1
    assert sum("盯上了" in result for result in results) == 1
    assert sum("已经在盯" in result for result in results) == 1


def test_removed_watch_late_result_cannot_update_replacement(tmp_path):
    import threading
    from concurrent.futures import ThreadPoolExecutor
    f = Flips(tmp_path)
    f.reader = lambda _w: "10"
    f.watch_add("v", "物品", "平台", "ask", URL, "page", ".old")
    entered, release = threading.Event(), threading.Event()
    def reader(w):
        if w["pick"] == ".old":
            entered.set()
            assert release.wait(5)
            return "999"
        return "20"
    f.reader = reader
    with ThreadPoolExecutor(max_workers=1) as pool:
        future = pool.submit(f.watch_run, "v", "w1")
        try:
            assert entered.wait(5)
            assert f.watch_run("v", "w1") is False
            f.watch_remove("v", "w1")
            f.watch_add("v", "物品", "平台", "ask", URL, "page", ".new")
        finally:
            release.set()
        assert future.result(timeout=5) is False
    data = f._load("v")
    assert data["watch"][0]["pick"] == ".new"
    assert data["watch"][0]["last"] == 20
    assert [p["price"] for p in data["prices"]] == [10, 20]

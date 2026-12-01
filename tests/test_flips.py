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

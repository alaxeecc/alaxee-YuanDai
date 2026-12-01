"""倒卖 / 赚差价的账本（2026-12-02）：价格记录 → 程序算净价差 → 模拟单验证 → 有了实绩才找他投真钱。

他说：“我更偏向走偏门，比如倒卖、游戏货币、各种虚拟资源……成交周期短，少了很多长期维护的麻烦。”
又说“让她去研究赚钱她似乎没有那个能力”。以前她“研究”就是上网看一圈、写一份方案，数字全靠她自己估，
估错了也没人知道，走到半路才撞墙。倒卖这类路子靠的是数：同一样东西，在 A 处买、到 B 处卖，扣掉手续费、
提现费，再扛过锁定期里的价格波动，还剩不剩钱。这种事不该让模型心算，所以这里：

- 价格（flip_price）：她在网页上看到的真实挂价，每条必须带出处网址和时间；只认记录，不认“大概”。
- 平台费用（flip_fees）：买入费、卖出费、提现费、到手后要等几天才能卖（锁定期，比如 Steam 交易保护 7 天）。
- 价差（flip_scan）：程序用最近的价格算每样东西每一对平台的净赚和利润率，还看它是不是天天都有
  （只有一次的价差多半是看错了或一闪而过），以及卖出那边的价格在一个锁定期里最多跌过多少（风险）。
- 模拟单（flip_paper）：按当时记录的买价“假装买入”，等锁定期过了，只能用解锁以后新记录的卖价“假装卖出”，
  不能拿事后的价格倒推——这样算出来的赚赔才是真能做到的。
- 有了实绩才找他：同一个项目里的 venture_ask 会自动附上模拟单成绩，他看到的是数，不是她的估计。
  模拟单够多、净赚、胜率够高才算“验证过”（ready）。

数据存在 data/ventures/<编号>/flips.json——在项目 files 文件夹外面，她的读写文件工具碰不到，只能通过这些工具改，
所以成绩没法被“修饰”。
"""
from __future__ import annotations

import json
import threading
import time
from pathlib import Path
from typing import Callable

from .memory import day_label

FRESH_HOURS = 24          # 算价差、开模拟单只用这么新的价格
KEEP_PRICES = 400         # 每个项目最多留多少条价格记录（旧的丢掉）
READY_TRADES = 5          # 至少平掉这么多张模拟单
READY_WIN = 0.6           # 胜率至少这么高
SHOW_SCAN = 5             # 提示里给她看前几个价差
ASK, BID = "ask", "bid"   # ask：最低的卖家挂价（你能买到的价）；bid：最高的求购价（你能马上卖出的价）
SIDE_TEXT = {ASK: "在卖最低价", BID: "求购最高价"}


def _num(x, default=None):
    try:
        v = float(x)
    except (TypeError, ValueError):
        return default
    return v if v == v else default      # NaN


def _clean(s, limit: int) -> str:
    return " ".join(str(s or "").split())[:limit]


class Flips:
    def __init__(self, root: Path, clock: Callable[[], float] = time.time):
        self.root = Path(root)            # data/ventures
        self.clock = clock
        self._lock = threading.RLock()

    # ---------- 存取 ----------
    def path(self, vid: str) -> Path:
        return self.root / str(vid) / "flips.json"

    def _load(self, vid: str) -> dict:
        try:
            d = json.loads(self.path(vid).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            d = {}
        if not isinstance(d, dict):
            d = {}
        d.setdefault("fees", {})
        d.setdefault("prices", [])
        d.setdefault("paper", [])
        return d

    def _save(self, vid: str, d: dict) -> None:
        p = self.path(vid)
        p.parent.mkdir(parents=True, exist_ok=True)
        tmp = p.with_suffix(".tmp")
        tmp.write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8")
        tmp.replace(p)

    def used(self, vid: str) -> bool:
        return self.path(vid).exists()

    # ---------- 平台费用 ----------
    def set_fees(self, vid: str, platform: str, buy_pct=0, sell_pct=0, withdraw_pct=0, lock_days=0, note: str = "",
                 cash_out: bool = True) -> str:
        platform = _clean(platform, 40)
        if not platform:
            return "错误：platform 要写平台名字"
        vals = {"buy_pct": _num(buy_pct, 0.0), "sell_pct": _num(sell_pct, 0.0),
                "withdraw_pct": _num(withdraw_pct, 0.0), "lock_days": _num(lock_days, 0.0)}
        if any(v is None or v < 0 for v in vals.values()) or vals["buy_pct"] >= 100 or vals["sell_pct"] >= 100 \
                or vals["withdraw_pct"] >= 100:
            return "错误：费率写百分数（比如卖出手续费 2.5% 就写 2.5），锁定期写天数，都不能是负数"
        with self._lock:
            d = self._load(vid)
            d["fees"][platform] = {**vals, "cash_out": cash_out is not False and str(cash_out).lower() != "false",
                                   "note": _clean(note, 200), "t": round(self.clock(), 1)}
            self._save(vid, d)
        return (f"记下了「{platform}」的费用：买入 {vals['buy_pct']:g}%、卖出 {vals['sell_pct']:g}%、提现 {vals['withdraw_pct']:g}%、"
                f"买到后 {vals['lock_days']:g} 天才能再卖。"
                + ("" if d["fees"][platform]["cash_out"] else "在这里卖掉拿到的是平台余额，提不成现金。"))

    def fee(self, d: dict, platform: str) -> dict:
        return d["fees"].get(platform) or {"buy_pct": 0.0, "sell_pct": 0.0, "withdraw_pct": 0.0, "lock_days": 0.0, "cash_out": True,
                                            "unknown": True}

    # ---------- 价格 ----------
    def note_price(self, vid: str, item: str, platform: str, side: str, price, url: str, note: str = "") -> str:
        item, platform, url = _clean(item, 80), _clean(platform, 40), _clean(url, 300)
        side = str(side or "").strip().lower()
        price = _num(price)
        if not item or not platform:
            return "错误：item（东西的名字，同一样东西每次写法要一样）和 platform 都要写"
        if side not in (ASK, BID):
            return "错误：side 写 ask（在卖的最低价，你能买到的价）或 bid（求购最高价，你能马上卖掉的价）"
        if price is None or price <= 0:
            return "错误：price 写页面上的价格（元）"
        if not url.startswith(("http://", "https://")):
            return "错误：url 写你看到这个价格的网页地址（没有出处的价格不算）"
        with self._lock:
            d = self._load(vid)
            d["prices"].append({"item": item, "platform": platform, "side": side, "price": round(price, 4), "url": url,
                                "note": _clean(note, 120), "t": round(self.clock(), 1)})
            d["prices"] = d["prices"][-KEEP_PRICES:]
            self._save(vid, d)
            known = platform in d["fees"]
        return (f"记下了：「{item}」在「{platform}」{SIDE_TEXT[side]} {price:g} 元。"
                + ("" if known else f"「{platform}」的手续费、锁定期还没记，算价差会当成 0，记得用 flip_fees 补上。"))

    def _latest(self, d: dict, item: str, platform: str, side: str, after: float = 0.0, fresh: float = FRESH_HOURS) -> dict | None:
        now = self.clock()
        rows = [p for p in d["prices"] if p["item"] == item and p["platform"] == platform and p["side"] == side
                and p["t"] >= after and now - p["t"] <= fresh * 3600]
        return rows[-1] if rows else None

    def _sell_quote(self, d: dict, item: str, platform: str, after: float = 0.0) -> tuple[dict | None, bool]:
        """卖出那边用什么价：有求购价用求购价（马上能卖掉）；没有就用在卖最低价（挂上去未必马上卖掉）。"""
        bid = self._latest(d, item, platform, BID, after)
        if bid:
            return bid, True
        return self._latest(d, item, platform, ASK, after), False

    def net(self, d: dict, buy_platform: str, buy_price: float, sell_platform: str, sell_price: float) -> tuple[float, float]:
        """买一件、卖一件，扣完费用后净赚多少（元）、利润率（相对投入）。"""
        b, s = self.fee(d, buy_platform), self.fee(d, sell_platform)
        cost = buy_price * (1 + b["buy_pct"] / 100)
        got = sell_price * (1 - s["sell_pct"] / 100) * (1 - s["withdraw_pct"] / 100)
        return got - cost, (got - cost) / cost if cost else 0.0

    # ---------- 算价差 ----------
    def _history(self, d: dict, item: str, bp: str, sp: str) -> tuple[int, int, float | None]:
        """这对平台以前每天的情况：有几天两边都有价、其中几天扣完费用还有赚；卖出那边一个锁定期内最大跌幅。"""
        days: dict[str, dict] = {}
        for p in d["prices"]:
            if p["item"] != item:
                continue
            day = time.strftime("%Y-%m-%d", time.localtime(p["t"]))
            if p["platform"] == bp and p["side"] == ASK:
                days.setdefault(day, {})["buy"] = p["price"]
            elif p["platform"] == sp and (p["side"] == BID or "sell" not in days.get(day, {})):
                days.setdefault(day, {})["sell"] = p["price"]
        both = [x for x in days.values() if "buy" in x and "sell" in x]
        good = sum(1 for x in both if self.net(d, bp, x["buy"], sp, x["sell"])[0] > 0)
        lock = self.fee(d, bp)["lock_days"]
        sells = [(p["t"], p["price"]) for p in d["prices"] if p["item"] == item and p["platform"] == sp]
        worst = None
        if lock > 0 and len(sells) >= 2:
            for i, (t0, p0) in enumerate(sells):
                later = [p for t, p in sells[i + 1:] if t - t0 <= lock * 86400]
                if later:
                    drop = (min(later) - p0) / p0
                    worst = drop if worst is None else min(worst, drop)
        return len(both), good, worst

    def scan(self, vid: str) -> list[dict]:
        d = self._load(vid)
        items = list(dict.fromkeys(p["item"] for p in d["prices"]))
        platforms = list(dict.fromkeys(p["platform"] for p in d["prices"]))
        out = []
        for item in items:
            for bp in platforms:
                buy = self._latest(d, item, bp, ASK)
                if not buy:
                    continue
                for sp in platforms:
                    if sp == bp:
                        continue
                    sell, instant = self._sell_quote(d, item, sp)
                    if not sell:
                        continue
                    profit, margin = self.net(d, bp, buy["price"], sp, sell["price"])
                    seen, good, worst = self._history(d, item, bp, sp)
                    out.append({"item": item, "buy_at": bp, "buy": buy["price"], "sell_at": sp, "sell": sell["price"],
                                "instant": instant, "profit": round(profit, 2), "margin": round(margin, 4),
                                "days_seen": seen, "days_good": good, "worst_drop": worst,
                                "lock_days": self.fee(d, bp)["lock_days"],
                                "cash_out": self.fee(d, sp).get("cash_out", True) is not False,
                                "fees_unknown": bool(self.fee(d, bp).get("unknown") or self.fee(d, sp).get("unknown"))})
        out.sort(key=lambda r: r["margin"], reverse=True)
        return out

    def scan_text(self, vid: str, limit: int = 12) -> str:
        rows = self.scan(vid)
        if not rows:
            return (f"还算不出价差：要同一样东西在至少两个平台都有 {FRESH_HOURS} 小时内的价格"
                    "（买的那边记 ask，卖的那边最好记 bid）。先用 flip_price 记。")
        lines = [f"按利润率排（扣了手续费和提现费；只用 {FRESH_HOURS} 小时内的价格）："]
        for r in rows[:limit]:
            extra = []
            if not r["instant"]:
                extra.append("卖价是挂价，未必马上卖掉")
            if not r["cash_out"]:
                extra.append(f"在{r['sell_at']}卖掉拿到的是平台余额，不是现金")
            if r["lock_days"]:
                extra.append(f"买到后锁 {r['lock_days']:g} 天")
            if r["worst_drop"] is not None:
                extra.append(f"卖出价一个锁定期内最多跌过 {-r['worst_drop'] * 100:.1f}%" if r["worst_drop"] < 0 else "锁定期内没见跌过")
            if r["days_seen"] > 1:
                extra.append(f"记了 {r['days_seen']} 天，{r['days_good']} 天有赚")
            else:
                extra.append("只看到过一天，可能是一闪而过")
            if r["fees_unknown"]:
                extra.append("有平台费用没记，结果偏乐观")
            lines.append(f"- 「{r['item']}」{r['buy_at']} 买 {r['buy']:g} → {r['sell_at']} 卖 {r['sell']:g}：每件净赚 "
                         f"{r['profit']:g} 元（{r['margin'] * 100:.1f}%）；" + "，".join(extra))
        return "\n".join(lines)

    # ---------- 模拟单 ----------
    def paper_open(self, vid: str, item: str, buy_at: str, sell_at: str, qty=1, why: str = "") -> str:
        item, buy_at, sell_at = _clean(item, 80), _clean(buy_at, 40), _clean(sell_at, 40)
        qty = int(_num(qty, 1) or 1)
        if qty < 1:
            return "错误：qty 至少 1"
        with self._lock:
            d = self._load(vid)
            buy = self._latest(d, item, buy_at, ASK, fresh=6)
            if not buy:
                return (f"错误：「{item}」在「{buy_at}」没有 6 小时内的在卖价（ask）。模拟单只按刚看到的真实价格开，先去看一眼、用 flip_price 记下。")
            if sell_at == buy_at:
                return "错误：卖出平台要和买入平台不一样（同一个平台低买高卖就是赌涨价，不是价差）"
            lock = self.fee(d, buy_at)["lock_days"]
            tid = f"p{len(d['paper']) + 1}"
            now = self.clock()
            d["paper"].append({"id": tid, "item": item, "buy_at": buy_at, "sell_at": sell_at, "qty": qty,
                               "buy": buy["price"], "buy_url": buy["url"], "opened": round(now, 1),
                               "unlock": round(now + lock * 86400, 1), "why": _clean(why, 200), "status": "open"})
            self._save(vid, d)
        when = day_label(now + lock * 86400, with_time=True) if lock else "现在就"
        return (f"模拟买入 [{tid}]：「{item}」×{qty}，在「{buy_at}」按 {buy['price']:g} 元。{when}可以卖："
                f"到时去「{sell_at}」看最新价，flip_price 记下后用 flip_paper(action=close, trade_id={tid}) 平掉。")

    def paper_close(self, vid: str, trade_id: str) -> str:
        with self._lock:
            d = self._load(vid)
            tr = next((x for x in d["paper"] if x["id"] == str(trade_id).strip()), None)
            if tr is None:
                return f"错误：没有模拟单 {trade_id}"
            if tr["status"] != "open":
                return f"模拟单 {tr['id']} 已经平过了"
            now = self.clock()
            if now < tr["unlock"]:
                return f"还在锁定期：{day_label(tr['unlock'], with_time=True)} 以后才能卖。"
            sell, instant = self._sell_quote(d, tr["item"], tr["sell_at"], after=max(tr["unlock"], tr["opened"]))
            if not sell:
                return (f"错误：「{tr['item']}」在「{tr['sell_at']}」还没有解锁以后（{day_label(tr['unlock'], with_time=True)} 之后）"
                        f"记的价格。按事后才看到的价格算才真实：先去看一眼、用 flip_price 记下再平。")
            profit, margin = self.net(d, tr["buy_at"], tr["buy"], tr["sell_at"], sell["price"])
            tr.update(status="closed", sell=sell["price"], sell_url=sell["url"], instant=instant, closed=round(now, 1),
                      profit=round(profit * tr["qty"], 2), margin=round(margin, 4))
            self._save(vid, d)
        word = "赚" if profit > 0 else "亏"
        return (f"模拟卖出 [{tr['id']}]：在「{tr['sell_at']}」按 {sell['price']:g} 元，扣费后{word} {abs(profit * tr['qty']):.2f} 元"
                f"（{margin * 100:.1f}%）。" + ("" if instant else "注意：用的是挂价，真卖未必这个价马上卖掉。") + "\n" + self.report(vid))

    def stats(self, vid: str) -> dict:
        d = self._load(vid)
        closed = [x for x in d["paper"] if x["status"] == "closed"]
        opened = [x for x in d["paper"] if x["status"] == "open"]
        wins = sum(1 for x in closed if x["profit"] > 0)
        total = round(sum(x["profit"] for x in closed), 2)
        invested = sum(x["buy"] * x["qty"] for x in closed)
        days = [(x["closed"] - x["opened"]) / 86400 for x in closed]
        rate = wins / len(closed) if closed else 0.0
        due = [x for x in opened if self.clock() >= x["unlock"]]
        return {"closed": len(closed), "open": len(opened), "due": [x["id"] for x in due], "wins": wins, "win_rate": rate,
                "profit": total, "invested": round(invested, 2), "avg_days": round(sum(days) / len(days), 1) if days else 0.0,
                "ready": len(closed) >= READY_TRADES and total > 0 and rate >= READY_WIN}

    def report(self, vid: str) -> str:
        s = self.stats(vid)
        if not s["closed"] and not s["open"]:
            return "模拟单：还没开过。"
        txt = (f"模拟单：平了 {s['closed']} 张（赚的 {s['wins']} 张，胜率 {s['win_rate'] * 100:.0f}%），"
               f"合计净{'赚' if s['profit'] >= 0 else '亏'} {abs(s['profit']):g} 元（投入 {s['invested']:g} 元，平均 {s['avg_days']:g} 天一轮）；"
               f"还开着 {s['open']} 张" + (f"，其中 {'、'.join(s['due'])} 已经可以平了" if s["due"] else "") + "。")
        if s["ready"]:
            txt += "已经算验证过了：可以用 venture_ask 找他投一小笔真钱（成绩会自动附上），先按模拟单一样的量做。"
        else:
            need = []
            if s["closed"] < READY_TRADES:
                need.append(f"再平 {READY_TRADES - s['closed']} 张")
            if s["closed"] and s["profit"] <= 0:
                need.append("合计要净赚")
            if s["closed"] and s["win_rate"] < READY_WIN:
                need.append(f"胜率到 {READY_WIN * 100:.0f}%")
            txt += "还不算验证过（" + "，".join(need) + "）。"
        return txt

    def paper_list(self, vid: str) -> str:
        d = self._load(vid)
        if not d["paper"]:
            return "还没开过模拟单。"
        rows = []
        for x in d["paper"][-15:]:
            if x["status"] == "open":
                rows.append(f"- [{x['id']}] 「{x['item']}」{x['buy_at']} 买 {x['buy']:g}×{x['qty']} → 去 {x['sell_at']} 卖；"
                            f"{day_label(x['unlock'], with_time=True)} 解锁")
            else:
                rows.append(f"- [{x['id']}] 「{x['item']}」{x['buy_at']} {x['buy']:g} → {x['sell_at']} {x['sell']:g}：净 {x['profit']:g} 元")
        return "\n".join(rows) + "\n" + self.report(vid)

    # ---------- 给她看的、给他看的 ----------
    def brief(self, vid: str) -> str:
        """项目提示里的一段：只在这个项目用过倒卖账本时出现。"""
        if not self.used(vid):
            return ""
        rows = self.scan(vid)[:SHOW_SCAN]
        out = [self.report(vid)]
        if rows:
            out.append(self.scan_text(vid, SHOW_SCAN))
        return "\n".join(out)

    def for_him(self, vid: str) -> str:
        """找他要钱时自动附上的成绩：他看的是数。"""
        if not self.used(vid):
            return ""
        s = self.stats(vid)
        if not s["closed"]:
            return "（模拟单还一张都没平过：这是没验证过的想法。）"
        return (f"（模拟单成绩：平了 {s['closed']} 张，赚的 {s['wins']} 张，合计净{'赚' if s['profit'] >= 0 else '亏'} "
                f"{abs(s['profit']):g} 元，投入 {s['invested']:g} 元，平均 {s['avg_days']:g} 天一轮；"
                + ("已经验证过。）" if s["ready"] else "还没验证够。）"))


def register_worker_tools(registry, flips: Flips, vid: str) -> None:
    """做项目时的倒卖工具（每个项目都有；用不用看她选的路子）。"""
    from .tools import Tool
    registry.register(Tool(
        name="flip_price",
        description="记一条你在网页上亲眼看到的真实价格（倒卖、赚差价用）。同一样东西每次 item 写法要一样；"
                    "ask=在卖的最低价（你能买到的价），bid=求购最高价（你能马上卖掉的价）。必须写看到价格的网址。",
        parameters={"type": "object", "properties": {
            "item": {"type": "string", "description": "东西的名字（写全，比如带磨损/区服/面值）"},
            "platform": {"type": "string", "description": "平台名字，每次写法一样"},
            "side": {"type": "string", "enum": [ASK, BID]}, "price": {"type": "number", "description": "单价（元）"},
            "url": {"type": "string"}, "note": {"type": "string"}}, "required": ["item", "platform", "side", "price", "url"]},
        fn=lambda item, platform, side, price, url, note="": flips.note_price(vid, item, platform, side, price, url, note),
        bookkeeping=True))
    registry.register(Tool(
        name="flip_fees",
        description="记一个平台的费用（查平台的收费说明，写出处在 note）：买入手续费%、卖出手续费%、提现费%、买到后几天才能再卖（锁定期）；"
                    "卖掉只能拿到平台余额、提不成现金的（比如 Steam 钱包）cash_out=false。",
        parameters={"type": "object", "properties": {
            "platform": {"type": "string"}, "buy_pct": {"type": "number"}, "sell_pct": {"type": "number"},
            "withdraw_pct": {"type": "number"}, "lock_days": {"type": "number"}, "cash_out": {"type": "boolean"},
            "note": {"type": "string"}},
            "required": ["platform"]},
        fn=lambda platform, buy_pct=0, sell_pct=0, withdraw_pct=0, lock_days=0, note="", cash_out=True:
            flips.set_fees(vid, platform, buy_pct, sell_pct, withdraw_pct, lock_days, note, cash_out),
        bookkeeping=True))
    registry.register(Tool(
        name="flip_scan",
        description="程序按你记的价格算价差：每样东西在哪买、到哪卖，扣完费用每件净赚多少、天天有没有、锁定期里卖价跌过多少。"
                    "别自己心算，用这个。",
        parameters={"type": "object", "properties": {}},
        fn=lambda: flips.scan_text(vid), read_only=True, bookkeeping=True))
    registry.register(Tool(
        name="flip_paper",
        description="模拟单（不花钱，验证价差是不是真能赚到）：open 按刚记的在卖价假装买入；锁定期过后，去卖出平台看最新价、"
                    "flip_price 记下，再 close 平掉（只认解锁以后记的价）；list 看全部和成绩。成绩够了才找他投真钱。",
        parameters={"type": "object", "properties": {
            "action": {"type": "string", "enum": ["open", "close", "list"]},
            "item": {"type": "string"}, "buy_at": {"type": "string"}, "sell_at": {"type": "string"},
            "qty": {"type": "integer"}, "why": {"type": "string"}, "trade_id": {"type": "string"}},
            "required": ["action"]},
        fn=lambda action, item="", buy_at="", sell_at="", qty=1, why="", trade_id="":
            flips.paper_open(vid, item, buy_at, sell_at, qty, why) if action == "open"
            else flips.paper_close(vid, trade_id) if action == "close" else flips.paper_list(vid),
        bookkeeping=True))

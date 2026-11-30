# -*- coding: utf-8 -*-
"""A 股小工具（技能 a-stock 用）：找代码、看技术指标、挑小资金买得起的票、按真实规则回测。

数据和算法都在项目里的 stock/ 包（他电脑上写好、核对过的那套）：
新浪 → 腾讯 → 东方财富 三个免费数据源轮着用，本地缓存；指标口径和同花顺 / 通达信一样。

用法（输出都是 JSON，中文不转义）：
    python a_stock.py find 茅台
    python a_stock.py analyze 600519 [--days 60]
    python a_stock.py affordable [--cash 2000] [--top 20]
    python a_stock.py backtest 000725 601398 [--rule MACD] [--cash 2000] [--start 20230101]
"""
from __future__ import annotations

import argparse
import json
import math
import sys
import time
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]          # skills/a-stock/scripts/a_stock.py → 项目根目录
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

INSTALL = "python -m pip install -U akshare pandas pyarrow"
DISCLAIMER = "以上是按历史行情算出来的技术指标，只能参考，不构成买卖建议；股市有风险，亏损自己承担。"
NAMES_TTL = 7 * 86400


def out(obj: dict, code: int = 0) -> None:
    try:
        sys.stdout.reconfigure(encoding="utf-8")       # Windows 控制台默认 GBK，中文会乱码
    except (AttributeError, ValueError):
        pass
    print(json.dumps(obj, ensure_ascii=False, indent=1, default=_plain))
    sys.exit(code)


def fail(error: str, hint: str = "") -> None:
    out({"ok": False, "error": error, **({"hint": hint} if hint else {})}, 1)


def _plain(v):
    if hasattr(v, "isoformat"):
        return v.isoformat()[:10]
    if hasattr(v, "item"):
        return v.item()
    return str(v)


def num(v, nd: int = 2):
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    return None if math.isnan(f) or math.isinf(f) else round(f, nd)


# ---------------------------------------------------------------- 名字 ↔ 代码


def names() -> list[dict]:
    """全部 A 股的代码和名字（缓存 7 天）。"""
    from stock.data import CACHE
    p = CACHE / "names.json"
    if p.is_file() and time.time() - p.stat().st_mtime < NAMES_TTL:
        try:
            return json.loads(p.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            pass
    import akshare as ak
    rows: list[dict] = []
    try:
        df = ak.stock_info_a_code_name()
        rows = [{"code": str(c).zfill(6), "name": str(n).replace(" ", "")} for c, n in zip(df["code"], df["name"])]
    except Exception:  # noqa: BLE001  这个接口偶尔连不上：换新浪的全市场快照
        from stock.data import universe
        u = universe()
        rows = [{"code": c, "name": str(n).replace(" ", "")} for c, n in zip(u["code"], u["name"])]
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(rows, ensure_ascii=False), encoding="utf-8")
    return rows


def find(query: str, limit: int = 10) -> list[dict]:
    q = query.strip().replace(" ", "").upper()
    rows = names()
    exact = [r for r in rows if q in (r["code"], r["name"].upper())]
    part = [r for r in rows if r not in exact and (q in r["name"].upper() or r["code"].startswith(q))]
    return (exact + part)[:limit]


def name_of(code: str) -> str:
    try:
        return next((r["name"] for r in names() if r["code"] == code), "")
    except Exception:  # noqa: BLE001  名字查不到不影响看指标
        return ""


def resolve(query: str) -> tuple[str, str]:
    """6 位代码（可以带 sh / .SZ）或名字 → (代码, 名字)。"""
    from stock.data import bare
    try:
        code = bare(query)
        return code, name_of(code)
    except ValueError:
        pass
    hits = find(query, 5)
    if not hits:
        fail(f"找不到“{query}”这只股票", "换个写法，或者直接给 6 位代码")
    if len(hits) > 1 and hits[0]["name"].upper() != query.strip().upper():
        fail(f"“{query}”对得上好几只，要哪一只？", "；".join(f"{h['code']} {h['name']}" for h in hits))
    return hits[0]["code"], hits[0]["name"]


# ---------------------------------------------------------------- 看指标


def _cross_info(dates, up, down, look: int = 20) -> str:
    """最近 look 个交易日里最后一次金叉 / 死叉。"""
    n = len(dates)
    for i in range(n - 1, max(-1, n - 1 - look), -1):
        ago = n - 1 - i
        when = f"{_plain(dates[i])}（{'最后一个交易日' if ago == 0 else f'{ago} 个交易日前'}）"
        if bool(up[i]):
            return "金叉 " + when
        if bool(down[i]):
            return "死叉 " + when
    return f"最近 {look} 个交易日没有交叉"


def analyze(query: str, days: int = 60) -> dict:
    from stock import indicators as ind
    from stock.data import history
    code, name = resolve(query)
    days = max(20, min(int(days), 500))
    start = (date.today() - timedelta(days=int(days * 1.6) + 150)).strftime("%Y%m%d")   # 多取一段，MA60 算得出来
    df = ind.add_all(history(code, start))
    if len(df) < 30:
        fail(f"{code} 的行情太少（{len(df)} 天），算不了指标", "可能是刚上市或长期停牌")
    last, prev = df.iloc[-1], df.iloc[-2]
    c = float(last["close"])
    ma = {f"ma{n}": num(last[f"ma{n}"]) for n in (5, 10, 20, 60)}
    vals = [ma[k] for k in ("ma5", "ma10", "ma20", "ma60")]
    if None in vals:
        trend = "数据不够，算不出排列"
    elif vals == sorted(vals, reverse=True):
        trend = "多头排列（MA5>MA10>MA20>MA60，偏强）"
    elif vals == sorted(vals):
        trend = "空头排列（MA5<MA10<MA20<MA60，偏弱）"
    else:
        trend = "均线交织（方向不明）"

    dates = list(df["date"])
    macd_cross = _cross_info(dates, list(ind.cross_up(df["dif"], df["dea"])), list(ind.cross_down(df["dif"], df["dea"])))
    kdj_cross = _cross_info(dates, list(ind.cross_up(df["k"], df["d"])), list(ind.cross_down(df["k"], df["d"])))
    j, k = num(last["j"]), num(last["k"])
    kdj_state = ("超买（J>100 或 K>80，短线可能回落）" if (j is not None and j > 100) or (k is not None and k > 80) else
                 "超卖（J<0 或 K<20，短线可能反弹）" if (j is not None and j < 0) or (k is not None and k < 20) else "中性")
    r6 = num(last["rsi6"])
    rsi_state = ("超买（RSI6>80）" if r6 is not None and r6 > 80 else "超卖（RSI6<20）" if r6 is not None and r6 < 20 else
                 "偏强（RSI6 50~80）" if r6 is not None and r6 >= 50 else "偏弱（RSI6 20~50）" if r6 is not None else "算不出")
    up, mid, low = num(last["boll_up"]), num(last["boll_mid"]), num(last["boll_low"])
    if None in (up, mid, low):
        boll_pos = "算不出"
    elif c > up:
        boll_pos = "在上轨上方（强势，也可能过热）"
    elif c >= mid:
        boll_pos = "在中轨和上轨之间（偏强）"
    elif c >= low:
        boll_pos = "在下轨和中轨之间（偏弱）"
    else:
        boll_pos = "跌破下轨（弱势，也可能超跌）"
    vol, vol5 = num(last["volume"], 0), num(last["vol_ma5"], 0)
    ratio = round(vol / vol5, 2) if vol and vol5 else None
    vol_state = ("放量（是 5 日均量的 1.5 倍以上）" if ratio and ratio >= 1.5 else
                 "缩量（不到 5 日均量的 0.6）" if ratio and ratio < 0.6 else "正常")

    signals = [f"均线：{trend}",
               f"MACD：DIF {'在' if float(last['dif']) > float(last['dea']) else '不在'} DEA 上方，{macd_cross}",
               f"KDJ：{kdj_state}，{kdj_cross}", f"RSI：{rsi_state}", f"布林带：收盘价{boll_pos}", f"成交量：{vol_state}"]
    if num(prev["ma20"]) is not None and ma["ma20"] is not None:
        if float(prev["close"]) < float(prev["ma20"]) and c >= ma["ma20"]:
            signals.append("最后一个交易日站上了 20 日均线")
        elif float(prev["close"]) >= float(prev["ma20"]) and c < ma["ma20"]:
            signals.append("最后一个交易日跌破了 20 日均线")
    recent = df.tail(min(days, 10))
    return {
        "ok": True, "code": code, "name": name, "data_until": _plain(last["date"]),
        "note": "前复权日线；data_until 是最后一个交易日，盘中看到的是上一个交易日收盘后的数据",
        "close": num(c), "pct_chg": num(last["pct_chg"]),
        "period": {"days": min(days, len(df)), "high": num(df["high"].tail(days).max()), "low": num(df["low"].tail(days).min()),
                   "change_pct": num((c / float(df["close"].iloc[-min(days, len(df))]) - 1) * 100)},
        "ma": ma, "ma_trend": trend,
        "macd": {"dif": num(last["dif"], 3), "dea": num(last["dea"], 3), "hist": num(last["macd_hist"], 3), "last_cross": macd_cross},
        "kdj": {"k": k, "d": num(last["d"]), "j": j, "state": kdj_state, "last_cross": kdj_cross},
        "rsi": {"rsi6": r6, "rsi12": num(last["rsi12"]), "rsi24": num(last["rsi24"]), "state": rsi_state},
        "boll": {"up": up, "mid": mid, "low": low, "position": boll_pos},
        "volume": {"today": vol, "ma5": vol5, "ratio": ratio, "state": vol_state},
        "atr14": num(last["atr14"], 3),
        "signals": signals,
        "recent": [{"date": _plain(r["date"]), "open": num(r["open"]), "high": num(r["high"]), "low": num(r["low"]),
                    "close": num(r["close"]), "pct": num(r["pct_chg"]), "volume": num(r["volume"], 0)}
                   for _, r in recent.iterrows()],
        "disclaimer": DISCLAIMER,
    }


# ---------------------------------------------------------------- 小资金买得起的 / 回测


def affordable(cash: float = 2000, top: int = 20) -> dict:
    from stock.screen import affordable as pick
    df = pick(cash)
    rows = [{"code": r["code"], "name": r["名称"], "board": r["board"], "price": num(r["price"]),
             "one_lot": num(r["lot_cost"], 0), "amount_yi": num(float(r["amount"]) / 1e8), "pct": num(r["涨跌幅"])}
            for _, r in df.head(max(1, min(int(top), 100))).iterrows()]
    return {"ok": True, "cash": cash, "count": int(len(df)), "top": rows,
            "rule": "去掉 ST / 退市、北交所、科创板、停牌；一手（100 股）不超过本金；当天成交额 3000 万以上；按成交额排",
            "disclaimer": DISCLAIMER}


def backtest(codes: list[str], rule: str = "MACD", cash: float = 2000, start: str = "20230101") -> dict:
    from stock.backtest import RULES, batch, load_pool
    if rule not in RULES:
        fail(f"没有“{rule}”这个规则", "可以用：" + "、".join(RULES))
    pool = load_pool([resolve(c)[0] for c in codes], start)
    if not pool:
        fail("一只的行情都没取到", "过一会儿再试（数据源偶尔会限流）")
    df = batch(pool, RULES[rule], cash)
    return {"ok": True, "rule": rule, "cash": cash, "start": start,
            "rules": "T+1、一手 100 股、佣金万 2.5 最低 5 元、卖出印花税 0.05%、过户费、滑点 0.1%、一字涨跌停成交不了、8% 止损",
            "results": json.loads(df.to_json(orient="records", force_ascii=False)),
            "available_rules": list(RULES), "disclaimer": "回测是历史，不代表以后。" + DISCLAIMER}


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description="A 股行情、技术指标、选股、回测（免费数据源）")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("find", help="按名字或代码找股票")
    p.add_argument("query")
    p = sub.add_parser("analyze", help="技术指标分析")
    p.add_argument("query")
    p.add_argument("--days", type=int, default=60)
    p = sub.add_parser("affordable", help="小资金买得起、还算活跃的票")
    p.add_argument("--cash", type=float, default=2000)
    p.add_argument("--top", type=int, default=20)
    p = sub.add_parser("backtest", help="按真实交易规则回测")
    p.add_argument("codes", nargs="+")
    p.add_argument("--rule", default="MACD")
    p.add_argument("--cash", type=float, default=2000)
    p.add_argument("--start", default="20230101")
    a = ap.parse_args(argv)
    try:
        if a.cmd == "find":
            hits = find(a.query)
            out({"ok": bool(hits), "results": hits} if hits else {"ok": False, "error": f"找不到“{a.query}”"}, 0 if hits else 1)
        elif a.cmd == "analyze":
            out(analyze(a.query, a.days))
        elif a.cmd == "affordable":
            out(affordable(a.cash, a.top))
        else:
            out(backtest(a.codes, a.rule, a.cash, a.start))
    except ModuleNotFoundError as e:
        fail(f"缺少 Python 组件 {e.name}", f"先运行一次：{INSTALL}（只要一次），再重新运行刚才的命令")
    except SystemExit:
        raise
    except Exception as e:  # noqa: BLE001
        text = str(e)
        hint = "数据源暂时连不上或限流了，过几分钟再试" if "取数失败" in text or "Connection" in text or "Timeout" in text else ""
        fail(f"{type(e).__name__}: {text[:400]}", hint)


if __name__ == "__main__":
    main()

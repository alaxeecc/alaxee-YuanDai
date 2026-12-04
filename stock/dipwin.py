# -*- coding: utf-8 -*-
"""低估值买入能不能真的提高胜率？

做法：对每个交易日，算当日收盘价在过去 LOOKBACK 个交易日里的百分位。
按分位分档，统计每档持有 HOLD 日后的胜率、中位、最差（扣真实佣金、整手买入）。
如果"低分位买入"的胜率明显高于"高分位买入"，那才是能提高概率的规则。
"""
from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
CACHE = ROOT / "data" / "stock" / "etf"
if not CACHE.exists():
    # 缓存不进 git：在别处的副本里跑时，回落到主目录的数据
    alt = Path(r"C:\AData\Projects\alaxee-YuanDai\data\stock\etf")
    if alt.exists():
        CACHE = alt
OUT = ROOT / "data" / "stock" / "reports"
OUT.mkdir(parents=True, exist_ok=True)

ETFS = {
    "510050": "上证50ETF",
    "510300": "沪深300ETF",
    "510880": "红利ETF",
    "159915": "创业板ETF",
}

CASH = 2000.0
RATE = 0.00025
MIN_FEE = 5.0
LOOKBACK = 750      # 约 3 年
HOLDS = [63, 250]


def load(code: str) -> pd.DataFrame:
    p = CACHE / f"{code}.hfq.parquet"
    if not p.exists():
        raise FileNotFoundError(f"缺少 {p.name}，先跑 python stock/fetch_etf.py")
    return pd.read_parquet(p)


def pct_rank(close: np.ndarray, window: int) -> np.ndarray:
    """当日收盘价在过去 window 日（含当日）中的百分位，0=最低，1=最高。"""
    n = len(close)
    out = np.full(n, np.nan)
    for i in range(window - 1, n):
        seg = close[i - window + 1:i + 1]
        out[i] = (seg <= close[i]).sum() / window
    return out


def bucket_ret(close: np.ndarray, pr: np.ndarray, hold: int) -> dict:
    """按分位分档，算每档的真实到手收益。"""
    m = len(close) - hold
    idx = np.arange(m)
    prm = pr[idx]
    ok = ~np.isnan(prm)
    buy = close[idx]
    sell = close[idx + hold]
    shares = (CASH // (buy * 100)) * 100
    ok &= shares > 0
    buy_amt = shares * buy
    sell_amt = shares * sell
    pnl = (sell_amt - np.maximum(sell_amt * RATE, MIN_FEE)
           - buy_amt - np.maximum(buy_amt * RATE, MIN_FEE))
    ret = pnl / CASH

    buckets = {
        "最低20%": (prm <= 0.20),
        "20-40%": (prm > 0.20) & (prm <= 0.40),
        "40-60%": (prm > 0.40) & (prm <= 0.60),
        "60-80%": (prm > 0.60) & (prm <= 0.80),
        "最高20%": (prm > 0.80),
    }
    res = {}
    for name, mask in buckets.items():
        sel = mask & ok
        if sel.sum() < 30:
            continue
        r = ret[sel]
        res[name] = {
            "样本": int(sel.sum()),
            "胜率": float((r > 0).mean()),
            "中位": float(np.median(r)),
            "平均": float(r.mean()),
            "最差": float(r.min()),
        }
    return res


def main() -> None:
    rows = []
    for code, name in ETFS.items():
        df = load(code)
        close = df["close"].to_numpy(dtype=float)
        pr = pct_rank(close, LOOKBACK)
        for hold in HOLDS:
            res = bucket_ret(close, pr, hold)
            print(f"\n【{name}】持有 {hold} 个交易日（约 {hold/250:.1f} 年），"
                  f"按买入时价格在过去 {LOOKBACK} 日的位置分档")
            print(f"  {'分位档':<8} {'样本':>6} {'胜率':>7} {'中位':>8} {'平均':>8} {'最差':>8}")
            for b, st in res.items():
                print(f"  {b:<8} {st['样本']:>6} {st['胜率']*100:>6.1f}% "
                      f"{st['中位']*100:>7.1f}% {st['平均']*100:>7.1f}% {st['最差']*100:>7.1f}%")
                rows.append({"代码": code, "名称": name, "持有日": hold,
                             "分位档": b, **st})

    pd.DataFrame(rows).to_csv(OUT / "dipwin.csv", index=False, encoding="utf-8-sig")

    # 对照：低分位买入 vs 不分位（全样本）
    print("\n" + "=" * 86)
    print("对照：只在最低 20% 分位买入，比随便哪天买强多少")
    print("=" * 86)
    for code, name in ETFS.items():
        df = load(code)
        close = df["close"].to_numpy(dtype=float)
        pr = pct_rank(close, LOOKBACK)
        for hold in HOLDS:
            res = bucket_ret(close, pr, hold)
            low = res.get("最低20%")
            high = res.get("最高20%")
            if not low or not high:
                continue
            print(f"  {name:<10} 持有{hold:>3}日：最低20%胜率 {low['胜率']*100:>5.1f}% / "
                  f"最高20%胜率 {high['胜率']*100:>5.1f}%  差 "
                  f"{(low['胜率']-high['胜率'])*100:+.1f} 个百分点")


if __name__ == "__main__":
    main()

# -*- coding: utf-8 -*-
"""对"低分位买入"做样本外验证。

怀疑：dipwin.py 里"最低20%分位买入胜率更高"可能是样本内挑出来的。
做法：
1. 把历史切成前半段/后半段，前半段定规则（哪一档最好），后半段只验证一次。
2. 不重叠切块，避免重叠样本把胜率撑虚。
3. 把"最低20%档"和"全样本随便买"的差，按年份逐年看，看优势是稳定的还是集中在某几年。
"""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
from dipwin import ETFS, LOOKBACK, load, pct_rank, CASH, RATE, MIN_FEE

HOLD = 250


def ret_series(close: np.ndarray, hold: int) -> np.ndarray:
    """每个起点的真实到手收益（整手 + 最低5元佣金），买不起记 nan。"""
    m = len(close) - hold
    buy = close[:m]
    sell = close[hold:hold + m]
    shares = (CASH // (buy * 100)) * 100
    out = np.full(m, np.nan)
    ok = shares > 0
    buy_amt = shares * buy
    sell_amt = shares * sell
    pnl = (sell_amt - np.maximum(sell_amt * RATE, MIN_FEE)
           - buy_amt - np.maximum(buy_amt * RATE, MIN_FEE))
    out[ok] = (pnl / CASH)[ok]
    return out


def summarize(r: np.ndarray) -> str:
    r = r[~np.isnan(r)]
    if len(r) == 0:
        return "无样本"
    return (f"样本{len(r):>4} 胜率{(r>0).mean()*100:>5.1f}% "
            f"中位{np.median(r)*100:>+6.1f}% 最差{r.min()*100:>+6.1f}%")


def main() -> None:
    print("=" * 90)
    print(f"验证：只在价格处于过去 {LOOKBACK} 日最低 20% 分位时买入，持有 {HOLD} 日")
    print("=" * 90)

    print("\n一、前半段找规律 → 后半段只验一次（真正的样本外）")
    for code, name in ETFS.items():
        df = load(code)
        close = df["close"].to_numpy(dtype=float)
        pr = pct_rank(close, LOOKBACK)
        ret = ret_series(close, HOLD)
        m = len(ret)
        half = m // 2
        date = df["date"].to_numpy()

        print(f"\n【{name}】")
        dts = pd.to_datetime(df["date"])
        for tag, sl in (("前半段", slice(0, half)), ("后半段", slice(half, m))):
            r = ret[sl]
            p = pr[:m][sl]
            low = r[(p <= 0.20)]
            allr = r
            print(f"  {tag} {dts.iloc[sl.start]:%Y-%m}~{dts.iloc[min(sl.stop, len(dts)-1)]:%Y-%m}")
            print(f"    最低20%档：{summarize(low)}")
            print(f"    随便哪天买：{summarize(allr)}")

    print("\n" + "=" * 90)
    print("二、逐年看：低分位买入的优势是稳定的，还是集中在某几年")
    print("=" * 90)
    for code, name in ETFS.items():
        df = load(code)
        close = df["close"].to_numpy(dtype=float)
        pr = pct_rank(close, LOOKBACK)
        ret = ret_series(close, HOLD)
        m = len(ret)
        yrs = pd.to_datetime(df["date"].iloc[:m]).dt.year.to_numpy()
        print(f"\n【{name}】持有{HOLD}日，按买入年份分组（胜率 低分位档 / 全样本）")
        line = []
        for y in sorted(set(yrs)):
            sel = yrs == y
            r = ret[sel]
            p = pr[:m][sel]
            low = r[(p <= 0.20)]
            low = low[~np.isnan(low)]
            allr = r[~np.isnan(r)]
            if len(allr) < 5:
                continue
            a = f"{(low>0).mean()*100:.0f}%" if len(low) >= 3 else "--"
            b = f"{(allr>0).mean()*100:.0f}%"
            n = f"({len(low)})"
            line.append(f"{y}:{a}{n}/{b}")
        print("  " + "  ".join(line))

    print("\n" + "=" * 90)
    print("三、分位档是否单调（单调才算真规律，锯齿状多半是噪声）")
    print("=" * 90)
    for code, name in ETFS.items():
        df = load(code)
        close = df["close"].to_numpy(dtype=float)
        pr = pct_rank(close, LOOKBACK)
        ret = ret_series(close, HOLD)
        m = len(ret)
        p = pr[:m]
        r = ret
        bins = np.arange(0, 1.01, 0.1)
        out = []
        for lo, hi in zip(bins[:-1], bins[1:]):
            sel = (p >= lo) & (p < hi) & ~np.isnan(r)
            if sel.sum() < 20:
                out.append("  --  ")
                continue
            out.append(f"{(r[sel]>0).mean()*100:>5.1f}%")
        print(f"  {name:<10} 分位 0-10%..90-100%： " + " ".join(out))


if __name__ == "__main__":
    main()

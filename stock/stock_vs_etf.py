# -*- coding: utf-8 -*-
"""个股 vs 宽基 ETF：2000 元真实约束下，谁更容易赚钱？

用本地已缓存的 54 只个股（前复权日线，2021-01 起，新浪源）+ 4 只宽基 ETF，
同一套约束：整手 100 股、佣金万 2.5 最低 5 元、买卖各扣一次、股票印花税卖出千分之 0.5（ETF 免）。

回答三个问题：
1. 随机买一只个股，持有 N 天，胜率多少？和 ETF 比高还是低？
2. 个股的尾部风险（最差、5% 分位）比 ETF 大多少？
3. 2000 元买个股，会不会因为一手太贵而根本买不起？
"""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
from dipwin import ETFS, load

ROOT = Path(__file__).resolve().parent.parent
SINA = ROOT / "data" / "stock" / "cache" / "sina"
if not SINA.exists():
    # 缓存不进 git：在别处的副本里跑时，回落到主目录的数据
    alt = Path(r"C:\AData\Projects\alaxee-YuanDai\data\stock\cache\sina")
    if alt.exists():
        SINA = alt
OUT = ROOT / "data" / "stock" / "reports"
OUT.mkdir(parents=True, exist_ok=True)

CASH = 2000.0
RATE = 0.00025
MIN_FEE = 5.0
STAMP = 0.0005          # 股票卖出印花税，ETF 没有
HOLDS = [63, 250, 500]


def stock_close(p: Path) -> pd.Series | None:
    try:
        d = pd.read_parquet(p)
    except Exception:
        return None
    if "date" not in d or "close" not in d or len(d) < 700:
        return None
    return d.set_index("date")["close"].astype(float)


def single_stats(close: np.ndarray, hold: int, stamp: float) -> dict | None:
    m = len(close) - hold
    if m < 200:
        return None
    buy = close[:m]
    sell = close[hold:hold + m]
    shares = (CASH // (buy * 100)) * 100
    ok = shares > 0
    if ok.sum() < 100:
        return None
    buy_amt = shares * buy
    sell_amt = shares * sell
    pnl = (sell_amt * (1 - stamp) - np.maximum(sell_amt * RATE, MIN_FEE)
           - buy_amt - np.maximum(buy_amt * RATE, MIN_FEE))
    r = (pnl / CASH)[ok]
    return {"样本": int(ok.sum()), "胜率": float((r > 0).mean()),
            "中位": float(np.median(r)), "最差": float(r.min()),
            "5%分位": float(np.percentile(r, 5)),
            "买不起占比": float(1 - ok.mean())}


def main() -> None:
    files = sorted(SINA.glob("*.parquet"))
    print("=" * 96)
    print(f"个股 {len(files)} 只（新浪前复权，2021-01 起）vs 宽基 ETF，本金 {CASH:.0f} 元")
    print(f"约束：整手 100 股、佣金万2.5最低5元、股票卖出印花税 0.05%、ETF 免印花税")
    print("=" * 96)

    rows = []
    for hold in HOLDS:
        st = {}
        for p in files:
            s = stock_close(p)
            if s is None:
                continue
            d = single_stats(s.to_numpy(), hold, STAMP)
            if d:
                st[p.stem] = d
        if not st:
            continue
        win = np.array([v["胜率"] for v in st.values()])
        med = np.array([v["中位"] for v in st.values()])
        worst = np.array([v["最差"] for v in st.values()])
        p5 = np.array([v["5%分位"] for v in st.values()])
        unafford = np.array([v["买不起占比"] for v in st.values()])

        print(f"\n持有 {hold} 个交易日（约 {hold/250:.1f} 年）  可用个股 {len(st)} 只")
        print(f"  个股：胜率 中位 {np.median(win)*100:.1f}%  "
              f"最好 {win.max()*100:.0f}% 最差 {win.min()*100:.0f}%")
        print(f"        收益中位 {np.median(med)*100:+.1f}%  "
              f"5%分位中位 {np.median(p5)*100:+.1f}%  最差 {worst.min()*100:+.1f}%")
        print(f"        一手买不起的起点占比：中位 {np.median(unafford)*100:.1f}% "
              f"最高 {unafford.max()*100:.1f}%")

        # ETF 同口径
        etf_win, etf_med, etf_worst = [], [], []
        for code in ETFS:
            try:
                df = load(code)
            except Exception:
                continue
            c = df["close"].to_numpy(dtype=float)
            d = single_stats(c, hold, 0.0)
            if d:
                etf_win.append(d["胜率"])
                etf_med.append(d["中位"])
                etf_worst.append(d["最差"])
        if etf_win:
            print(f"  ETF ：胜率 {np.mean(etf_win)*100:.1f}%（{min(etf_win)*100:.0f}%~{max(etf_win)*100:.0f}%）"
                  f"  收益中位 {np.mean(etf_med)*100:+.1f}%  最差 {min(etf_worst)*100:+.1f}%")

        for k, v in st.items():
            rows.append({"持有日": hold, "代码": k, **v})

    pd.DataFrame(rows).to_csv(OUT / "stock_vs_etf.csv", index=False, encoding="utf-8-sig")

    print("\n" + "=" * 96)
    print("同区间对照：全部只取 2021-01-04 之后（个股数据就从这开始，ETF 也切到同一段才公平）")
    print("=" * 96)
    cut = pd.Timestamp("2021-01-04")
    for hold in HOLDS:
        etf_win, etf_med, etf_worst, etf_p5 = [], [], [], []
        for code in ETFS:
            try:
                df = load(code)
            except Exception:
                continue
            df = df[pd.to_datetime(df["date"]) >= cut]
            if len(df) < hold + 200:
                continue
            d = single_stats(df["close"].to_numpy(dtype=float), hold, 0.0)
            if d:
                etf_win.append(d["胜率"])
                etf_med.append(d["中位"])
                etf_worst.append(d["最差"])
                etf_p5.append(d["5%分位"])
        st = [r for r in rows if r["持有日"] == hold]
        if not st or not etf_win:
            continue
        win = np.array([v["胜率"] for v in st])
        med = np.array([v["中位"] for v in st])
        p5 = np.array([v["5%分位"] for v in st])
        print(f"\n持有 {hold} 日  个股 {len(st)} 只 / ETF {len(etf_win)} 只（同一时间窗）")
        print(f"  个股：胜率中位 {np.median(win)*100:.1f}%（{win.min()*100:.0f}%~{win.max()*100:.0f}%）"
              f"  收益中位 {np.median(med)*100:+.1f}%  5%分位中位 {np.median(p5)*100:+.1f}%")
        print(f"  ETF ：胜率中位 {np.median(etf_win)*100:.1f}%（{min(etf_win)*100:.0f}%~{max(etf_win)*100:.0f}%）"
              f"  收益中位 {np.median(etf_med)*100:+.1f}%  5%分位中位 {np.median(etf_p5)*100:+.1f}%")
        print(f"  胜率谁高：{'ETF 高' if np.median(etf_win) > np.median(win) else '个股高'}"
              f"（差 {abs(np.median(etf_win)-np.median(win))*100:.1f} 个百分点）")

    print("\n" + "=" * 96)
    print("持有 250 日：胜率最高的 5 只 / 最低的 5 只（说明个股之间差距有多大）")
    print("=" * 96)
    r250 = [r for r in rows if r["持有日"] == 250]
    r250.sort(key=lambda x: -x["胜率"])
    for r in r250[:5]:
        print(f"  高 {r['代码']:<10} 胜率 {r['胜率']*100:>5.1f}% 中位 {r['中位']*100:>+6.1f}% 最差 {r['最差']*100:>+6.1f}%")
    for r in r250[-5:]:
        print(f"  低 {r['代码']:<10} 胜率 {r['胜率']*100:>5.1f}% 中位 {r['中位']*100:>+6.1f}% 最差 {r['最差']*100:>+6.1f}%")


if __name__ == "__main__":
    main()

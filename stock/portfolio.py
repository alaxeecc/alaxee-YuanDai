# -*- coding: utf-8 -*-
"""2000 元买一只 vs 分散买四只：分散到底能不能降赔钱概率？

约束全按真实来：
- 整手 100 份，按不复权挂牌价算一手多少钱（真实下单就是这个价）
- 佣金万 2.5、最低 5 元，买一次卖一次各扣
- ETF 免印花税
- 收益按后复权算（分红再投不丢）

对照三组：
  A 全押一只（每只各算一遍）
  B 四只各一手（剩余现金不动）
  C 四只按金额尽量平均分（能分几手分几手）
"""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
from dipwin import ETFS, load

CASH = 2000.0
RATE = 0.00025
MIN_FEE = 5.0
HOLDS = [63, 250, 500]
OUT = Path(__file__).resolve().parent.parent / "data" / "stock" / "reports"
OUT.mkdir(parents=True, exist_ok=True)


def fee(amount: np.ndarray) -> np.ndarray:
    return np.maximum(amount * RATE, MIN_FEE)


def build(hold: int):
    """把四只对齐到共同交易日，返回后复权收盘矩阵 + 不复权收盘矩阵。"""
    hfq, raw = {}, {}
    for code in ETFS:
        hfq[code] = load(code).set_index("date")["close"]
        raw[code] = pd.read_parquet(
            Path(__file__).resolve().parent.parent / "data" / "stock" / "etf" / f"{code}.raw.parquet"
        ).set_index("date")["close"]
    H = pd.DataFrame(hfq).dropna()
    R = pd.DataFrame(raw).reindex(H.index)
    return H.to_numpy(dtype=float), R.to_numpy(dtype=float), list(H.columns)


def sim(hfq: np.ndarray, raw: np.ndarray, hold: int, plan: str):
    """plan: 'all' 全押第一只 / 'each1' 每只一手 / 'even' 按金额尽量平均。"""
    m = len(hfq) - hold
    out = np.full(m, np.nan)
    n_asset = hfq.shape[1]
    for i in range(m):
        lots = np.zeros(n_asset, dtype=int)
        if plan == "all":
            lots[0] = int(CASH // (raw[i, 0] * 100))
        elif plan == "each1":
            lots[:] = 1
        else:  # even：轮着补，每次补最便宜的那只
            budget = CASH
            while True:
                cost = (lots + 1) * raw[i] * 100
                need = cost - lots * raw[i] * 100
                can = np.where(need <= budget - 0, True, False)
                if not can.any():
                    break
                # 选当前"已用金额最少"的那只补一手
                used = lots * raw[i] * 100
                cand = np.where(can)[0]
                j = cand[np.argmin(used[cand])]
                lots[j] += 1
                budget -= need[j]
        if lots.sum() == 0:
            continue
        buy_amt = lots * raw[i] * 100
        # 卖出按后复权算涨幅，再折回真实金额
        ratio = hfq[i + hold] / hfq[i]
        sell_amt = buy_amt * ratio
        pnl = (sell_amt - fee(sell_amt)).sum() - (buy_amt + fee(buy_amt)).sum()
        out[i] = pnl / CASH
    return out[~np.isnan(out)]


def stat(r: np.ndarray) -> str:
    if len(r) == 0:
        return "无样本"
    return (f"样本{len(r):>5} 胜率{(r>0).mean()*100:>5.1f}% "
            f"中位{np.median(r)*100:>+6.1f}% 平均{r.mean()*100:>+6.1f}% "
            f"5%分位{np.percentile(r,5)*100:>+6.1f}% 最差{r.min()*100:>+6.1f}%")


def main() -> None:
    print("=" * 96)
    print(f"本金 {CASH:.0f} 元，整手买入 + 佣金万2.5最低5元，ETF免印花税，收益按后复权")
    print("=" * 96)
    rows = []
    for hold in HOLDS:
        hfq, raw, codes = build(hold)
        span = f"{codes[0]}等{len(codes)}只"
        print(f"\n持有 {hold} 个交易日（约 {hold/250:.1f} 年）  共同区间样本 {len(hfq)-hold} 天  {span}")
        for plan, label in (("all", "全押一只(上证50)"), ("each1", "四只各一手"), ("even", "四只按金额平均")):
            r = sim(hfq, raw, hold, plan)
            print(f"  {label:<16} {stat(r)}")
            rows.append({"持有日": hold, "方案": label, "样本": len(r),
                         "胜率": float((r > 0).mean()) if len(r) else np.nan,
                         "中位": float(np.median(r)) if len(r) else np.nan,
                         "最差": float(r.min()) if len(r) else np.nan})
    pd.DataFrame(rows).to_csv(OUT / "portfolio.csv", index=False, encoding="utf-8-sig")

    print("\n" + "=" * 96)
    print("全押每一只，各自的结果（持有 250 日）")
    print("=" * 96)
    hfq, raw, codes = build(250)
    for j, code in enumerate(codes):
        single = np.full(len(hfq) - 250, np.nan)
        for i in range(len(single)):
            lots = int(CASH // (raw[i, j] * 100))
            if lots == 0:
                continue
            buy_amt = lots * raw[i, j] * 100
            sell_amt = buy_amt * hfq[i + 250, j] / hfq[i, j]
            pnl = sell_amt - fee(np.array([sell_amt]))[0] - buy_amt - fee(np.array([buy_amt]))[0]
            single[i] = pnl / CASH
        single = single[~np.isnan(single)]
        print(f"  {ETFS[code]:<10} {stat(single)}")


if __name__ == "__main__":
    main()

# -*- coding: utf-8 -*-
"""拆解小资金的两个隐性成本：手续费 + 仓位利用率。

小资金最要命的不是佣金，是"买不满"：
一手 100 股是硬门槛，1000 元买 4.7 元的票只能买 2 手（950 元），
股票涨到 5 元后，1000 元只够买 1 手（500 元），一半现金被迫躺着。
这个损耗在回测里会伪装成"收益率下降"，看不出原因，所以要单独量。
"""
from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

from stock.data import history
from stock import indicators as ind
from stock.engine import run, Fees
from stock.backtest import RULES, load_pool, OUT


def analyze_utilization(pool: dict[str, pd.DataFrame], rule_fn, cash: float,
                        stop_loss=0.08) -> dict:
    """统计平均仓位利用率（持仓市值/总资产），以及因整手限制闲置的钱。"""
    utils = []
    idle_days = 0
    total_days = 0
    for code, df in pool.items():
        sig = rule_fn(df)
        limit = 0.30 if code.startswith("30") else (0.20 if code.startswith("68") else 0.10)
        r = run(df, sig, cash=cash, fees=Fees(), limit_pct=limit, stop_loss=stop_loss)
        eq = r.equity
        if eq is None or eq.empty:
            continue
        # 只在"想持有"的日子统计利用率
        pos = eq["shares"] > 0
        days = eq[pos]
        if len(days):
            u = (days["shares"] * days["close"] / days["value"]).mean()
            utils.append(u)
        # 想买但资金不足的次数
        for d, side, why in r.blocked:
            if side == "买入" and "资金不足" in why:
                idle_days += 1
        total_days += len(eq)
    return {
        "本金": cash,
        "平均持仓利用率": round(float(np.mean(utils)) * 100, 1) if utils else 0,
        "资金不足错过的买点": idle_days,
    }


def check_survivorship(pool: dict[str, pd.DataFrame]) -> pd.DataFrame:
    """同期这批样本的买入持有涨幅，用来判断是不是样本本身在涨（存活偏差）。"""
    rows = []
    for code, df in pool.items():
        r = None
        first = df["close"].iloc[0]
        last = df["close"].iloc[-1]
        rows.append({
            "code": code,
            "期初": round(first, 2),
            "期末": round(last, 2),
            "买入持有涨幅": round((last / first - 1) * 100, 1),
        })
    return pd.DataFrame(rows).sort_values("买入持有涨幅", ascending=False)


if __name__ == "__main__":
    POOL = [
        "000725", "601398", "601288", "000100", "600839", "600103", "601988",
        "601169", "300059", "002185", "300324", "600186", "002815", "000530",
    ]
    print("加载数据…")
    pool = load_pool(POOL)

    print("\n" + "=" * 78)
    print("一、这批样本本身涨了多少（判断是不是样本偏差）")
    print("=" * 78)
    sv = check_survivorship(pool)
    print(sv.to_string(index=False))
    print(f"\n14 只等权买入持有平均涨幅: {sv['买入持有涨幅'].mean():.1f}%")
    print(f"中位数: {sv['买入持有涨幅'].median():.1f}%")

    print("\n" + "=" * 78)
    print("二、仓位利用率（规则：MA10/MA60，交易最少，最能看清仓位问题）")
    print("=" * 78)
    rows = []
    for cash in (1000, 2000, 3000, 5000, 20000):
        d = analyze_utilization(pool, RULES["MA10/MA60"], cash)
        rows.append(d)
    print(pd.DataFrame(rows).to_string(index=False))

    print("\n" + "=" * 78)
    print("三、单只股票的逐笔账单（1000 元买京东方，看每笔费用吃掉多少）")
    print("=" * 78)
    df = pool["000725"]
    r = run(df, RULES["MA10/MA60"](df), cash=1000, fees=Fees(), stop_loss=0.08)
    from stock.engine import trade_log
    tl = trade_log(r)
    if not tl.empty:
        tl["费用占比"] = (tl["fee"] / tl["amount"] * 100).round(2).astype(str) + "%"
        print(tl.head(20).to_string(index=False))
    print("\n汇总:", r.summary())
    print("未成交记录:", r.blocked[:6])
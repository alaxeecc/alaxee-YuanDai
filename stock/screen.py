# -*- coding: utf-8 -*-
"""筛选：小资金（一两千）真的买得起的票。

条件：
- 剔除 ST / *ST / 退市（名字带）
- 剔除北交所（成交量小、滑点大、很多券商不开通）
- 剔除科创板（要 50 万+2年门槛，可能开不了）
- 剔除停牌（最新价为 0）
- 一手（100股）金额 <= 本金
- 日均成交额 >= 3000万（不然一两千块进出也会有滑点，但更主要是说明这票还能交易）
"""
from __future__ import annotations

import pandas as pd

from stock.data import CACHE, universe, spot


def affordable(cash: float = 2000, max_lot_cost: float | None = None,
               boards=("主板", "创业板"), min_amount: float = 3e7,
               exclude_st: bool = True) -> pd.DataFrame:
    max_lot_cost = max_lot_cost or cash
    u = universe()
    s = spot()
    m = s.merge(u[["symbol", "code", "name", "board"]], on="symbol", how="inner", suffixes=("", "_u"))
    m["price"] = pd.to_numeric(m["最新价"], errors="coerce")
    m["amount"] = pd.to_numeric(m["成交额"], errors="coerce")
    m = m[m["price"] > 0]
    if exclude_st:
        m = m[~m["名称"].str.contains("ST|退", na=False)]
    m = m[m["board"].isin(boards)]
    m = m[m["amount"] >= min_amount]
    m["lot_cost"] = m["price"] * 100
    m = m[m["lot_cost"] <= max_lot_cost]
    out = m[["symbol", "code", "名称", "board", "price", "lot_cost", "amount", "涨跌幅"]]
    if "换手率" in m.columns:
        out = m[["symbol", "code", "名称", "board", "price", "lot_cost", "amount", "涨跌幅", "换手率"]]
    return out.sort_values("amount", ascending=False).reset_index(drop=True)


if __name__ == "__main__":
    for cash in (1000, 2000, 3000):
        df = affordable(cash)
        print(f"\n=== 本金 {cash} 元：能买 {len(df)} 只 ===")
        if len(df):
            print(df.head(15).to_string(index=False))
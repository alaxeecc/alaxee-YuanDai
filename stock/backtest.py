# -*- coding: utf-8 -*-
"""多标的回测 + 小资金费用对比。

核心要回答的问题：一两千块本金，交易成本到底吃掉多少？

做法：同一套规则、同一批标的、同一时间区间，只改本金（1000/2000/5000/20000/100000），
看收益率、交易次数、总费用怎么变。费用占比是这里最要紧的数字。
"""
from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

from stock.data import history, CACHE
from stock import indicators as ind
from stock.engine import run, Fees, trade_log

OUT = Path(__file__).resolve().parent.parent / "data" / "stock" / "reports"
OUT.mkdir(parents=True, exist_ok=True)


# ---------------- 规则 ----------------

def rule_ma_cross(df: pd.DataFrame, fast=5, slow=20) -> pd.Series:
    """快线上穿慢线持有，下穿空仓。"""
    s = pd.Series(0, index=df.index)
    s[df[f"ma{fast}"] > df[f"ma{slow}"]] = 1
    s[df[f"ma{slow}"].isna()] = 0
    return s


def rule_macd(df: pd.DataFrame) -> pd.Series:
    """DIF > DEA 持有。"""
    s = pd.Series(0, index=df.index)
    s[df["dif"] > df["dea"]] = 1
    s[df["dea"].isna()] = 0
    return s


def rule_boll_revert(df: pd.DataFrame) -> pd.Series:
    """收盘跌回布林中轨下方后、重新站上中轨买；跌破下轨卖（反转思路）。"""
    s = pd.Series(0, index=df.index)
    hold = 0
    for i in range(len(df)):
        c, mid, low = df["close"].iloc[i], df["boll_mid"].iloc[i], df["boll_low"].iloc[i]
        if pd.isna(mid):
            s.iloc[i] = 0
            continue
        if c < low:
            hold = 0
        elif c > mid:
            hold = 1
        s.iloc[i] = hold
    return s


RULES = {
    "MA5/MA20": lambda d: rule_ma_cross(d, 5, 20),
    "MA10/MA60": lambda d: rule_ma_cross(d, 10, 60),
    "MACD": rule_macd,
    "BOLL反转": rule_boll_revert,
}


# ---------------- 批量跑 ----------------

def load_pool(codes: list[str], start: str = "20230101") -> dict[str, pd.DataFrame]:
    out = {}
    for c in codes:
        try:
            out[c] = ind.add_all(history(c, start))
        except Exception as e:
            print(f"  跳过 {c}: {str(e)[:80]}")
    return out


def batch(pool: dict[str, pd.DataFrame], rule_fn, cash: float,
          stop_loss=0.08, take_profit=None) -> pd.DataFrame:
    rows = []
    for code, df in pool.items():
        sig = rule_fn(df)
        is_bj = code.startswith(("8", "4", "9"))
        limit = 0.30 if code.startswith("30") else (0.20 if code.startswith("68") else 0.10)
        r = run(df, sig, cash=cash, fees=Fees(), is_bj=is_bj,
                limit_pct=limit, stop_loss=stop_loss, take_profit=take_profit)
        d = r.summary()
        d["code"] = code
        rows.append(d)
    return pd.DataFrame(rows)


def compare_capital(pool, rule_fn, cash_list=(1000, 2000, 5000, 20000, 100000),
                    stop_loss=0.08) -> pd.DataFrame:
    rows = []
    for cash in cash_list:
        df = batch(pool, rule_fn, cash, stop_loss=stop_loss)
        if df.empty:
            continue
        ret = df["收益率"].str.rstrip("%").astype(float)
        fee = df["总费用"].sum()
        invested = cash * len(df)
        rows.append({
            "本金": cash,
            "平均收益率": round(ret.mean(), 2),
            "收益率中位数": round(ret.median(), 2),
            "赚钱的标的数": int((ret > 0).sum()),
            "总标的数": len(df),
            "平均交易次数": round(df["交易次数"].mean(), 1),
            "总费用": round(fee, 0),
            "费用/投入本金": f"{fee/invested*100:.2f}%",
            "平均每笔费用": round(fee / max(df["交易次数"].sum(), 1), 2),
        })
    return pd.DataFrame(rows)


if __name__ == "__main__":
    # 挑各价位、各板块、成交活跃的样本，避免只挑一两只碰运气
    POOL = [
        "000725",  # 京东方A  4.7元 大盘
        "601398",  # 工商银行 8.9元
        "601288",  # 农业银行 7.6元
        "000100",  # TCL科技  4.9元
        "600839",  # 四川长虹 7.3元
        "600103",  # 青山纸业 4.2元
        "601988",  # 中国银行 7.2元
        "601169",  # 北京银行 6.1元
        "300059",  # 东方财富 19元 创业板
        "002185",  # 华天科技 15元
        "300324",  # 旋极信息 6.8元 创业板
        "600186",  # 莲花控股 10.6元
        "002815",  # 崇达技术 17.5元
        "000530",  # 冰山冷热 16元
    ]
    print("加载数据…")
    pool = load_pool(POOL)
    print(f"拿到 {len(pool)} 只，区间 {next(iter(pool.values()))['date'].min().date()} → "
          f"{next(iter(pool.values()))['date'].max().date()}")

    all_rows = []
    for name, fn in RULES.items():
        print(f"\n{'='*70}\n规则：{name}\n{'='*70}")
        tb = compare_capital(pool, fn)
        print(tb.to_string(index=False))
        tb.insert(0, "规则", name)
        all_rows.append(tb)

    out = pd.concat(all_rows, ignore_index=True)
    p = OUT / "小资金费用对比.csv"
    out.to_csv(p, index=False, encoding="utf-8-sig")
    print(f"\n已存 {p}")
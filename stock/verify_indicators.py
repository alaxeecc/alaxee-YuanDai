# -*- coding: utf-8 -*-
"""指标独立校验：用纯 Python 循环重算一遍，跟 indicators.py 的向量化结果对比。

两套实现写法完全不同，如果结果一致，说明指标没算错（至少不是实现 bug）。
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from stock.data import history
from stock import indicators as ind


def ema_loop(xs, n):
    out = [None] * len(xs)
    a = 2.0 / (n + 1)
    prev = None
    cnt = 0
    for i, x in enumerate(xs):
        cnt += 1
        if prev is None:
            prev = x
        else:
            prev = a * x + (1 - a) * prev
        if cnt >= n:
            out[i] = prev
    return out


def sma_cn_loop(xs, n, m=1):
    a = m / n
    out = []
    prev = None
    for x in xs:
        prev = x if prev is None else a * x + (1 - a) * prev
        out.append(prev)
    return out


def rsi_loop(close, n):
    diff = close.diff().fillna(0).tolist()
    up = [max(d, 0.0) for d in diff]
    dn = [max(-d, 0.0) for d in diff]
    au = sma_cn_loop(up, n)
    ad = sma_cn_loop(dn, n)
    out = []
    for u, d in zip(au, ad):
        out.append(50.0 if (u + d) == 0 else u / (u + d) * 100)
    return out


def kdj_loop(df, n=9):
    h = df["high"].tolist()
    l = df["low"].tolist()
    c = df["close"].tolist()
    rsv = []
    for i in range(len(c)):
        if i < n - 1:
            rsv.append(50.0)
            continue
        hh = max(h[i - n + 1:i + 1])
        ll = min(l[i - n + 1:i + 1])
        rsv.append(50.0 if hh == ll else (c[i] - ll) / (hh - ll) * 100)
    k = sma_cn_loop(rsv, 3)
    d = sma_cn_loop(k, 3)
    j = [3 * a - 2 * b for a, b in zip(k, d)]
    return k, d, j


def check(code="600519", start="20240101"):
    df = ind.add_all(history(code, start))
    close = df["close"]

    e12 = ema_loop(close.tolist(), 12)
    e26 = ema_loop(close.tolist(), 26)
    dif_ref = [np.nan if (a is None or b is None) else a - b for a, b in zip(e12, e26)]
    raw_dif = [x for x in dif_ref if not np.isnan(x)]
    # DEA 用「有效 DIF 序列」算，再按位置对齐回去
    first = next(i for i, x in enumerate(dif_ref) if not np.isnan(x))
    dea_tail = ema_loop(raw_dif, 9)
    dea_ref = [np.nan] * first + dea_tail
    k_ref, d_ref, j_ref = kdj_loop(df)
    rsi6_ref = rsi_loop(close, 6)

    def cmp(name, a, b, tol=1e-6):
        a = np.asarray(a, dtype=float)
        b = np.asarray(b, dtype=float)
        mask = ~np.isnan(a) & ~np.isnan(b)
        if mask.sum() == 0:
            print(f"  {name}: 无可比点位 (NaN)")
            return False
        diff = np.abs(a[mask] - b[mask])
        ok = diff.max() < tol
        print(f"  {name}: 可比值 {mask.sum()} 个, 最大差 {diff.max():.2e} {'OK' if ok else '❌ 不一致'}")
        return ok

    print(f"{code} 指标独立校验（{len(df)} 根K线）")
    res = [
        cmp("DIF", dif_ref, df["dif"]),
        cmp("DEA", dea_ref, df["dea"]),
        cmp("K", k_ref, df["k"]),
        cmp("D", d_ref, df["d"]),
        cmp("J", j_ref, df["j"]),
        cmp("RSI6", rsi6_ref, df["rsi6"]),
        cmp("MA20", close.rolling(20).mean(), df["ma20"]),
    ]
    print("结论:", "全部一致" if all(res) else "有指标不一致，需要查")
    return all(res)


if __name__ == "__main__":
    check("600519")
    print()
    check("000001")
    print()
    check("300750")
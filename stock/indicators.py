# -*- coding: utf-8 -*-
"""技术指标：MA / EMA / MACD / RSI / KDJ / BOLL / ATR。

只用 pandas，不用 talib。口径按国内行情软件（同花顺/通达信/东财）的习惯：
- MACD: EMA12-EMA26 = DIF，DEA=EMA(DIF,9)，柱=2*(DIF-DEA)
- RSI: 通达信口径，SMA(X,N,1) 平滑（等价 Wilder）
- KDJ: RSV=(C-LLV(L,9))/(HHV(H,9)-LLV(L,9))*100，K=SMA(RSV,3,1)，D=SMA(K,3,1)，J=3K-2D
- BOLL: MID=MA(C,20)，上下轨=MID±2*STD20（总体标准差 ddof=0）
"""
from __future__ import annotations

import numpy as np
import pandas as pd


def ma(s: pd.Series, n: int) -> pd.Series:
    return s.rolling(n, min_periods=n).mean()


def ema(s: pd.Series, n: int) -> pd.Series:
    return s.ewm(span=n, adjust=False, min_periods=n).mean()


def sma_cn(s: pd.Series, n: int, m: int = 1) -> pd.Series:
    """通达信 SMA(X,N,M)，等价于 alpha=m/n 的递归平滑。"""
    return s.ewm(alpha=m / n, adjust=False).mean()


def macd(close: pd.Series, fast: int = 12, slow: int = 26, signal: int = 9) -> pd.DataFrame:
    dif = ema(close, fast) - ema(close, slow)
    dea = dif.ewm(span=signal, adjust=False, min_periods=signal).mean()
    hist = (dif - dea) * 2
    return pd.DataFrame({"dif": dif, "dea": dea, "macd_hist": hist})


def rsi(close: pd.Series, n: int = 14) -> pd.Series:
    """通达信口径：RSI = SMA(MAX(C-LC,0),N,1)/SMA(ABS(C-LC),N,1)*100"""
    diff = close.diff()
    up = diff.clip(lower=0)
    dn = (-diff).clip(lower=0)
    au = sma_cn(up.fillna(0), n, 1)
    ad = sma_cn(dn.fillna(0), n, 1)
    total = (au + ad).replace(0, np.nan)
    out = au / total * 100
    out.iloc[: n - 1] = np.nan  # 前 N-1 根样本不足
    return out


def kdj(df: pd.DataFrame, n: int = 9, k_n: int = 3, d_n: int = 3) -> pd.DataFrame:
    low_n = df["low"].rolling(n, min_periods=n).min()
    high_n = df["high"].rolling(n, min_periods=n).max()
    rng = (high_n - low_n).replace(0, np.nan)
    rsv = (df["close"] - low_n) / rng * 100
    rsv = rsv.fillna(50.0)
    k = sma_cn(rsv, k_n, 1)
    d = sma_cn(k, d_n, 1)
    j = 3 * k - 2 * d
    return pd.DataFrame({"k": k, "d": d, "j": j, "rsv": rsv})


def boll(close: pd.Series, n: int = 20, k: float = 2.0) -> pd.DataFrame:
    mid = close.rolling(n, min_periods=n).mean()
    std = close.rolling(n, min_periods=n).std(ddof=0)
    return pd.DataFrame({"boll_mid": mid, "boll_up": mid + k * std, "boll_low": mid - k * std,
                         "boll_width": (4 * std) / mid})


def atr(df: pd.DataFrame, n: int = 14) -> pd.Series:
    prev_close = df["close"].shift(1)
    tr = pd.concat([df["high"] - df["low"],
                    (df["high"] - prev_close).abs(),
                    (df["low"] - prev_close).abs()], axis=1).max(axis=1)
    return tr.ewm(alpha=1 / n, adjust=False, min_periods=n).mean()


def add_all(df: pd.DataFrame) -> pd.DataFrame:
    """给日线加全套指标列。df 需含 date/open/high/low/close。"""
    out = df.copy().reset_index(drop=True)
    c = out["close"]
    for n in (5, 10, 20, 60):
        out[f"ma{n}"] = ma(c, n)
    out = pd.concat([out, macd(c), kdj(out), boll(c)], axis=1)
    out["rsi6"] = rsi(c, 6)
    out["rsi12"] = rsi(c, 12)
    out["rsi24"] = rsi(c, 24)
    out["atr14"] = atr(out, 14)
    out["vol_ma5"] = ma(out["volume"], 5)
    out["pct_chg"] = c.pct_change() * 100
    return out


def cross_up(a: pd.Series, b: pd.Series) -> pd.Series:
    """a 上穿 b（今天 a>b，昨天 a<=b）"""
    return (a > b) & (a.shift(1) <= b.shift(1))


def cross_down(a: pd.Series, b: pd.Series) -> pd.Series:
    return (a < b) & (a.shift(1) >= b.shift(1))


if __name__ == "__main__":
    from stock.data import history
    d = add_all(history("600519", "20250101"))
    cols = ["date", "close", "ma20", "dif", "dea", "macd_hist", "k", "d", "j", "rsi6", "boll_up", "boll_low"]
    print(d[cols].tail(5).to_string(index=False))
    print("NaN 检查:", {c: int(d[c].isna().sum()) for c in ["ma5", "ma20", "ma60", "dif", "dea", "k", "rsi6"]})
# -*- coding: utf-8 -*-
"""A股数据层：本地缓存 + 多数据源兜底。

数据源优先级：新浪历史（stock_zh_a_hist_sina，稳、可前复权）> 腾讯 > 东方财富。
东财 push2 接口有 IP 限流（触发后 5~40 分钟），只在前面都失败时才碰。

缓存：data/stock/cache/<source>/<symbol>.parquet（按"前复权"存），
增量更新——已有缓存只请求缺失的尾部区间。
"""
from __future__ import annotations

import os
import time
from datetime import date, datetime, timedelta
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
CACHE = ROOT / "data" / "stock" / "cache"

_CN_COLS = {
    "date": "date", "日期": "date",
    "open": "open", "开盘": "open",
    "high": "high", "最高": "high",
    "low": "low", "最低": "low",
    "close": "close", "收盘": "close",
    "volume": "volume", "成交量": "volume",
    "amount": "amount", "成交额": "amount",
    "turnover": "turnover", "换手率": "turnover",
}


def to_symbol(code: str) -> str:
    """600519 / sh600519 / 600519.SH → sh600519"""
    c = str(code).strip().lower().replace(".sh", "").replace(".sz", "").replace(".bj", "")
    c = c.replace("sh", "").replace("sz", "").replace("bj", "")
    if not c.isdigit() or len(c) != 6:
        raise ValueError(f"不是 6 位 A 股代码: {code}")
    if c[0] in "56":
        return "sh" + c
    if c[0] in "0123":
        return "sz" + c
    if c[0] in "489":
        return "bj" + c
    raise ValueError(f"不知道这个代码属于哪个市场: {code}")


def bare(code: str) -> str:
    """sh600519 → 600519"""
    return to_symbol(code)[2:]


def _norm(df: pd.DataFrame) -> pd.DataFrame:
    df = df.rename(columns={k: v for k, v in _CN_COLS.items() if k in df.columns})
    keep = [c for c in ["date", "open", "high", "low", "close", "volume", "amount", "turnover"] if c in df.columns]
    df = df[keep].copy()
    df["date"] = pd.to_datetime(df["date"]).dt.normalize()
    for c in df.columns:
        if c != "date":
            df[c] = pd.to_numeric(df[c], errors="coerce")
    df = df.dropna(subset=["open", "high", "low", "close"]).drop_duplicates("date")
    return df.sort_values("date").reset_index(drop=True)


def _fetch_sina(sym: str, start: str, end: str) -> pd.DataFrame:
    import akshare as ak
    df = ak.stock_zh_a_hist_sina(symbol=sym, start_date=start, end_date=end, adjust="qfq")
    return _norm(df)


def _fetch_tx(sym: str, start: str, end: str) -> pd.DataFrame:
    import akshare as ak
    df = ak.stock_zh_a_hist_tx(symbol=sym, start_date=start, end_date=end, adjust="qfq")
    return _norm(df)


def _fetch_em(sym: str, start: str, end: str) -> pd.DataFrame:
    import akshare as ak
    df = ak.stock_zh_a_hist_em(symbol=bare(sym), period="daily",
                              start_date=start, end_date=end, adjust="qfq")
    return _norm(df)


SOURCES = [("sina", _fetch_sina), ("tx", _fetch_tx), ("em", _fetch_em)]


def _cache_path(source: str, sym: str) -> Path:
    p = CACHE / source
    p.mkdir(parents=True, exist_ok=True)
    return p / f"{sym}.parquet"


def _read_cache(source: str, sym: str) -> pd.DataFrame | None:
    p = _cache_path(source, sym)
    if not p.exists():
        return None
    try:
        return pd.read_parquet(p)
    except Exception:
        return None


def _write_cache(source: str, sym: str, df: pd.DataFrame) -> None:
    if df is None or df.empty:
        return
    try:
        df.to_parquet(_cache_path(source, sym), index=False)
    except Exception:
        df.to_csv(_cache_path(source, sym).with_suffix(".csv"), index=False)


def history(code: str, start: str = "20200101", end: str | None = None,
            use_cache: bool = True, retries: int = 2) -> pd.DataFrame:
    """前复权日线。start/end 格式 YYYYMMDD 或 YYYY-MM-DD。

    返回列：date open high low close volume amount turnover（volume 单位=股）
    """
    sym = to_symbol(code)
    start = str(start).replace("-", "")
    end = str(end or date.today().strftime("%Y%m%d")).replace("-", "")
    s_dt, e_dt = pd.to_datetime(start), pd.to_datetime(end)

    errors = []
    for name, fn in SOURCES:
        cached = _read_cache(name, sym) if use_cache else None
        if cached is not None and not cached.empty:
            lo, hi = cached["date"].min(), cached["date"].max()
            if lo <= s_dt and hi >= e_dt - pd.Timedelta(days=4):
                part = cached[(cached["date"] >= s_dt) & (cached["date"] <= e_dt)]
                if len(part) > 20:
                    return part.reset_index(drop=True)
            # 增量：只补缺口
            need_head = lo > s_dt
            need_tail = hi < e_dt - pd.Timedelta(days=4)
            try:
                if need_head:
                    head = fn(sym, start, (lo - pd.Timedelta(days=1)).strftime("%Y%m%d"))
                    cached = pd.concat([head, cached], ignore_index=True)
                if need_tail:
                    tail = fn(sym, (hi + pd.Timedelta(days=1)).strftime("%Y%m%d"), end)
                    cached = pd.concat([cached, tail], ignore_index=True)
                if need_head or need_tail:
                    cached = cached.drop_duplicates("date").sort_values("date").reset_index(drop=True)
                    _write_cache(name, sym, cached)
                part = cached[(cached["date"] >= s_dt) & (cached["date"] <= e_dt)]
                if len(part) > 20:
                    return part.reset_index(drop=True)
            except Exception as e:
                errors.append(f"{name}-incr: {e}")
                continue

        for attempt in range(retries):
            try:
                df = fn(sym, start, end)
                if df is not None and not df.empty:
                    _write_cache(name, sym, df)
                    return df
                errors.append(f"{name}: 空数据")
                break
            except Exception as e:
                errors.append(f"{name}: {type(e).__name__}: {str(e)[:120]}")
                time.sleep(1.5 * (attempt + 1))
    raise RuntimeError(f"{sym} 取数失败 | " + " || ".join(errors[-4:]))


def universe() -> pd.DataFrame:
    """全 A 股代码+名称（新浪快照，约 5500 只）。带 symbol 列。"""
    p = CACHE / "universe.parquet"
    fresh = p.exists() and (time.time() - p.stat().st_mtime) < 12 * 3600
    if fresh:
        return pd.read_parquet(p)
    import akshare as ak
    df = ak.stock_zh_a_spot_sina()[["代码", "名称"]].copy()
    df["symbol"] = df["代码"].map(to_symbol)
    df["code"] = df["代码"].str[2:]
    df["board"] = df["code"].map(_board)
    out = df[["symbol", "code", "名称", "board"]].rename(columns={"名称": "name"})
    try:
        out.to_parquet(p, index=False)
    except Exception:
        pass
    return out


def _board(code: str) -> str:
    if code.startswith("688") or code.startswith("689"):
        return "科创板"
    if code.startswith("30"):
        return "创业板"
    if code.startswith(("8", "4", "9")):
        return "北交所"
    return "主板"


def spot() -> pd.DataFrame:
    """实时快照（新浪），列：code name price 等。"""
    import akshare as ak
    df = ak.stock_zh_a_spot_sina().copy()
    df["code"] = df["代码"].str[2:]
    df["symbol"] = df["代码"].map(to_symbol)
    return df


if __name__ == "__main__":
    u = universe()
    print("全市场", len(u), "只")
    print(u["board"].value_counts().to_string())
    d = history("600519", "20230101")
    print(d.tail(3).to_string())
    print("行数", len(d), "区间", d["date"].min().date(), "→", d["date"].max().date())
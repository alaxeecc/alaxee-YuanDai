# -*- coding: utf-8 -*-
"""拉 ETF 后复权日线，存到 data/stock/etf/<code>.hfq.parquet

为什么用腾讯源的后复权：
- 新浪 / 东财的"前复权"是减法调整，红利这类分红多的 ETF 早期价格会被减成负数
  （实测 510880 在 2008-11 出现 close=-0.279），收益率全废。
- 腾讯的后复权以最新价为基准、历史价格按累计分红因子前除，不会出现负价，
  且总涨幅严格大于不复权（差额就是分红再投的部分）——这里就校验这一点。
"""
from __future__ import annotations

import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
CACHE = ROOT / "data" / "stock" / "etf"
CACHE.mkdir(parents=True, exist_ok=True)

CODES = ["510050", "510300", "510500", "510880", "159915"]


def prefix(code: str) -> str:
    return ("sh" if code[0] == "5" else "sz") + code


def via_tx(code: str, adjust: str) -> pd.DataFrame:
    import akshare as ak
    df = ak.stock_zh_a_hist_tx(symbol=prefix(code), start_date="20050101",
                               end_date="20261231", adjust=adjust)
    df["date"] = pd.to_datetime(df["date"])
    keep = [c for c in ["date", "open", "high", "low", "close", "volume", "amount"] if c in df.columns]
    return df[keep].sort_values("date").reset_index(drop=True)


def main() -> None:
    for code in CODES:
        try:
            hfq = via_tx(code, "hfq")
            raw = via_tx(code, "")
        except Exception as e:
            print(f"{code} 拉取失败: {type(e).__name__} {str(e)[:100]}")
            continue
        if len(hfq) < 500:
            print(f"{code} 数据太少 {len(hfq)}")
            continue
        if (hfq["close"] <= 0).any():
            print(f"{code} 后复权出现非正价格，弃用")
            continue
        # 校验：后复权总涨幅必须 >= 不复权总涨幅（差额是分红再投）
        h_gain = hfq["close"].iloc[-1] / hfq["close"].iloc[0] - 1
        r_gain = raw["close"].iloc[-1] / raw["close"].iloc[0] - 1
        if h_gain + 1e-9 < r_gain:
            print(f"{code} 后复权涨幅 {h_gain:.3f} 反而小于不复权 {r_gain:.3f}，口径可疑，弃用")
            continue
        p = CACHE / f"{code}.hfq.parquet"
        hfq.to_parquet(p)
        # 不复权价：只用来算"一手要多少钱"，收益率一律用后复权
        raw.to_parquet(CACHE / f"{code}.raw.parquet")
        print(f"{code}: {len(hfq)} 行 {hfq['date'].min():%Y-%m-%d}~{hfq['date'].max():%Y-%m-%d} "
              f"后复权总涨幅 {h_gain*100:.1f}% / 不复权 {r_gain*100:.1f}% "
              f"（分红再投多 {(h_gain-r_gain)*100:.1f} 个百分点）"
              f" | 最新不复权价 {raw['close'].iloc[-1]:.3f} 元")


if __name__ == "__main__":
    try:
        main()
    except Exception:
        import traceback
        traceback.print_exc()
        sys.exit(1)

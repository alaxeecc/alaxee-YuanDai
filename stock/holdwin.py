# -*- coding: utf-8 -*-
"""持有期胜率研究：最笨的方法到底有多大概率赚钱。

回答的问题（全用真实历史数据）：
1. 随机挑一天买入宽基ETF，持有多久之后，赚钱的概率是多少？
2. 最坏的情况有多坏（买在最高点，要等多久回本）？
3. 小资金 2000 元，双边手续费 10 元（0.5%）吃掉多少？
4. 买一只个股 vs 买宽基ETF，胜率差多少？
5. 一次性买入 vs 每月定投，哪个胜率高？

口径：所有起点（每一天）都当作一次"随机买入"，重叠样本会高估独立性，只当概率估计用。
复权：前复权（分红再投已含）。
"""
from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
CACHE = ROOT / "data" / "stock" / "etf"
if not CACHE.exists():
    # 缓存不进 git：在别处的副本里跑时，回落到主目录的数据
    alt = Path(r"C:\AData\Projects\alaxee-YuanDai\data\stock\etf")
    if alt.exists():
        CACHE = alt
CACHE.mkdir(parents=True, exist_ok=True)
OUT = ROOT / "data" / "stock" / "reports"
OUT.mkdir(parents=True, exist_ok=True)

ETFS = {
    "510050": "上证50ETF",
    "510300": "沪深300ETF",
    "510880": "红利ETF",
    "159915": "创业板ETF",
}

HOLDS = [5, 20, 60, 120, 250, 500, 750, 1250]

# 2000 元本金，佣金双边各 5 元（最低收费），ETF 免印花税
CASH = 2000.0
FEE_ROUND = 10.0
FEE_PCT = FEE_ROUND / CASH


def load_etf(code: str) -> pd.DataFrame:
    """读本地缓存的后复权日线（由 stock/fetch_etf.py 从腾讯源拉取并校验）。"""
    p = CACHE / f"{code}.hfq.parquet"
    if not p.exists():
        raise FileNotFoundError(f"缺少 {p.name}，先跑 python stock/fetch_etf.py")
    df = pd.read_parquet(p)
    if (df["close"] <= 0).any():
        raise ValueError(f"{code} 价格出现非正值，复权数据不可用")
    return df


def hold_stats(close: np.ndarray, n: int, fee: float = 0.0) -> dict | None:
    """所有起点买入、持有 n 个交易日的收益分布（已扣 fee）。"""
    if len(close) <= n + 1:
        return None
    r = close[n:] / close[:-n] - 1.0 - fee
    return {
        "n": n,
        "样本": len(r),
        "胜率": float((r > 0).mean()),
        "中位": float(np.median(r)),
        "均值": float(r.mean()),
        "5%分位": float(np.percentile(r, 5)),
        "最差": float(r.min()),
        "最好": float(r.max()),
    }


def next_ge_index(close: np.ndarray) -> np.ndarray:
    """对每个 i，找最小的 j>i 使 close[j] >= close[i]；没有则返回 len(close)。"""
    n = len(close)
    res = np.full(n, n, dtype=np.int64)
    stack: list[int] = []
    for i in range(n - 1, -1, -1):
        while stack and close[stack[-1]] < close[i]:
            stack.pop()
        res[i] = stack[-1] if stack else n
        stack.append(i)
    return res


def recovery(close: np.ndarray) -> dict:
    """买入后要等多久才回本（含 0.5% 手续费，所以要比买入价高 0.5% 才算回本）。"""
    target = close * (1.0 + FEE_PCT)
    n = len(close)
    res = np.full(n, n, dtype=np.int64)
    stack: list[int] = []
    for i in range(n - 1, -1, -1):
        while stack and close[stack[-1]] < target[i]:
            stack.pop()
        res[i] = stack[-1] if stack else n
        stack.append(i)
    wait = np.where(res < n, res - np.arange(n), 10**6)  # 没回本记 1e6 天
    never = int((res >= n).sum())
    ok = wait[wait < 10**6]
    return {
        "起点数": n,
        "到期末还没回本": never,
        "中位等待(交易日)": float(np.median(ok)) if len(ok) else None,
        "最长等待(交易日)": float(ok.max()) if len(ok) else None,
        "超过1年才回本占比": float((wait > 250).mean()),
        "超过3年才回本占比": float((wait > 750).mean()),
    }


def dca_stats(df: pd.DataFrame, fee: float = 0.0) -> dict:
    """每月第一个交易日定投，统计每一笔持有到期末的收益。"""
    d = df.copy()
    d["ym"] = d["date"].dt.to_period("M")
    first_idx = d.groupby("ym").head(1).index.to_numpy()
    close = d["close"].to_numpy(dtype=float)
    last = close[-1]
    rets = last / close[first_idx] - 1.0 - fee
    return {
        "定投笔数": len(rets),
        "单笔胜率": float((rets > 0).mean()),
        "单笔中位": float(np.median(rets)),
    }


def lot_check(code: str, name: str, cash: float = CASH) -> dict:
    """2000 元能买几手，以及一手占本金多少。价格用不复权（真实挂牌价）。"""
    raw = pd.read_parquet(CACHE / f"{code}.raw.parquet")
    px = float(raw["close"].iloc[-1])
    lot_cost = px * 100
    lots = int(cash // lot_cost)
    return {
        "名称": name,
        "最新价": px,
        "一手成本": lot_cost,
        "能买手数": lots,
        "用掉本金": lots * lot_cost,
        "闲置占比": 1.0 - lots * lot_cost / cash,
    }


def round_trip_cost(amount: float, rate: float = 0.00025, minimum: float = 5.0) -> float:
    """真实往返费率：佣金 max(成交额×万分之2.5, 5 元) 买一次卖一次；ETF 免印花税。"""
    return 2.0 * max(amount * rate, minimum) / amount


def path_stats(close: np.ndarray, n: int, cash: float = CASH,
               rate: float = 0.00025, minimum: float = 5.0) -> dict | None:
    """在"一手 100 份 + 最低 5 元佣金"的真实约束下，持有 n 天的完整画像。"""
    m = len(close) - n
    if m < 200:
        return None
    buy = close[:m]
    sell = close[n:n + m]
    shares = (cash // (buy * 100)) * 100          # 整手买入
    ok = shares > 0                                # 买不起一手的起点剔除
    if ok.sum() < 200:
        return None
    buy_amt = shares * buy
    sell_amt = shares * sell
    pnl = (sell_amt - np.maximum(sell_amt * rate, minimum)
           - buy_amt - np.maximum(buy_amt * rate, minimum))
    ret = (pnl / cash)[ok]

    win = np.lib.stride_tricks.sliding_window_view(close, n + 1)[:m]
    low = win.min(axis=1)[ok]
    dd = low / buy[ok] - 1.0                       # 期间最深浮亏

    return {
        "样本": int(ok.sum()),
        "胜率": float((ret > 0).mean()),
        "中位": float(np.median(ret)),
        "平均": float(ret.mean()),
        "5%分位": float(np.percentile(ret, 5)),
        "最差": float(ret.min()),
        "平均最深浮亏": float(dd.mean()),
        "最深浮亏": float(dd.min()),
    }


def nonoverlap(close: np.ndarray, n: int) -> dict:
    """不重叠切块：真正独立的样本只有这么多，用来判断胜率有多可信。"""
    m = len(close) // n
    rets = np.array([close[(k + 1) * n] / close[k * n] - 1.0 for k in range(m)])
    return {
        "独立样本": int(m),
        "胜率": float((rets > 0).mean()),
        "中位": float(np.median(rets)),
        "最差": float(rets.min()),
        "最好": float(rets.max()),
    }


def batch_compare(close: np.ndarray, n: int, k: int, gap: int,
                  cash: float = CASH, rate: float = 0.00025,
                  minimum: float = 5.0) -> dict | None:
    """把 2000 元分 k 批、每批隔 gap 个交易日买入，持有 n 天后全卖。

    和一次性买入比，看分批到底降风险还是白送佣金。
    """
    m = len(close) - n - (k - 1) * gap
    if m < 200:
        return None
    per = cash / k
    rets = []
    for i in range(m):
        shares_total = 0.0
        for j in range(k):
            px = close[i + j * gap]
            shares_total += per / px * (1.0 - max(rate, minimum / per))
        sell = close[i + n + (k - 1) * gap]
        gross = shares_total * sell
        fee_sell = max(gross * rate, minimum)
        rets.append((gross - fee_sell - cash) / cash)
    rets = np.array(rets)
    return {
        "批次": k,
        "样本": len(rets),
        "胜率": float((rets > 0).mean()),
        "中位": float(np.median(rets)),
        "平均": float(rets.mean()),
        "最差": float(rets.min()),
    }


def main() -> None:
    data = {}
    for code, name in ETFS.items():
        try:
            df = load_etf(code)
        except Exception as e:
            print(f"  {name} 读取失败: {str(e)[:80]}")
            continue
        data[code] = df

    print("=" * 86)
    print(f"一、真实约束下的持有胜率：本金 {CASH:.0f} 元，整手买入、佣金万2.5 且最低 5 元")
    print("    （ETF 免印花税；买一次卖一次各扣一次佣金；收益率按后复权，含分红再投）")
    print("=" * 86)

    all_rows = []
    for code, df in data.items():
        name = ETFS[code]
        close = df["close"].to_numpy(dtype=float)
        span = f"{df['date'].iloc[0]:%Y-%m-%d} ~ {df['date'].iloc[-1]:%Y-%m-%d}"
        print(f"\n【{name} {code}】{len(close)} 个交易日  {span}")
        print(f"{'持有':>6} {'样本':>6} {'胜率':>7} {'中位':>8} {'5%分位':>8} "
              f"{'最差':>8} {'平均浮亏':>9}")
        for n in HOLDS:
            st = path_stats(close, n)
            if not st:
                continue
            print(f"{n:>6} {st['样本']:>6} {st['胜率']*100:>6.1f}% "
                  f"{st['中位']*100:>7.1f}% {st['5%分位']*100:>7.1f}% "
                  f"{st['最差']*100:>7.1f}% {st['平均最深浮亏']*100:>8.1f}%")
            all_rows.append({"代码": code, "名称": name, "持有日": n, **st})
    pd.DataFrame(all_rows).to_csv(OUT / "holdwin_etf.csv", index=False, encoding="utf-8-sig")

    print("\n" + "=" * 86)
    print("二、胜率有多少是重叠样本堆出来的：不重叠切块对照")
    print("=" * 86)
    for code, df in data.items():
        close = df["close"].to_numpy(dtype=float)
        print(f"\n【{ETFS[code]}】")
        for n in (21, 63, 250, 500):
            a = path_stats(close, n)
            b = nonoverlap(close, n)
            if not a:
                continue
            label = {21: "约1个月", 63: "约1季度", 250: "约1年", 500: "约2年"}[n]
            print(f"  持有{n}日({label})：逐日滚动 {a['样本']} 个样本胜率 {a['胜率']*100:.1f}%"
                  f" → 不重叠只有 {b['独立样本']} 块，胜率 {b['胜率']*100:.1f}%，"
                  f"中位 {b['中位']*100:+.1f}%，最差 {b['最差']*100:+.1f}%")

    print("\n" + "=" * 86)
    print("三、分批买 vs 一次性买（同样持有到第 n 天全卖，扣真实佣金）")
    print("=" * 86)
    for code, df in data.items():
        close = df["close"].to_numpy(dtype=float)
        print(f"\n【{ETFS[code]}】")
        base = path_stats(close, 250)
        if base:
            print(f"  一次性：胜率 {base['胜率']*100:.1f}%，中位 {base['中位']*100:+.1f}%，"
                  f"最差 {base['最差']*100:+.1f}%，平均最深浮亏 {base['平均最深浮亏']*100:.1f}%")
        for k, gap in ((2, 10), (4, 10), (4, 20)):
            b = batch_compare(close, 250, k, gap)
            if not b:
                continue
            print(f"  分{b['批次']}批（每批隔{gap}日）：胜率 {b['胜率']*100:.1f}%，"
                  f"中位 {b['中位']*100:+.1f}%，最差 {b['最差']*100:+.1f}%")

    print("\n" + "=" * 86)
    print("四、2000 元实际能买几手（按不复权挂牌价）")
    print("=" * 86)
    for code in data:
        lc = lot_check(code, ETFS[code])
        print(f"  {lc['名称']:<10} 价 {lc['最新价']:>6.3f} 元  一手 {lc['一手成本']:>7.0f} 元  "
              f"能买 {lc['能买手数']} 手  闲置 {lc['闲置占比']*100:>5.1f}%")

    # ---- 独立复算断言 ----
    close = data["510300"]["close"].to_numpy(dtype=float)
    n = 250
    r1 = close[n:] / close[:-n] - 1.0
    r2 = (data["510300"]["close"] / data["510300"]["close"].shift(n) - 1.0).dropna().to_numpy()
    assert len(r1) == len(r2) and abs((r1 > 0).mean() - (r2 > 0).mean()) < 1e-12, "复算不一致"
    print(f"\n复算校验 OK：沪深300持有250日胜率 {(r1>0).mean()*100:.2f}%（两种算法一致）")

    # 后复权口径断言：分红多的标的，后复权涨幅必须高于不复权
    for code in ("510880", "510050"):
        if code not in data:
            continue
        h = data[code]["close"].iloc[-1] / data[code]["close"].iloc[0] - 1
        raw = pd.read_parquet(CACHE / f"{code}.raw.parquet")
        r = raw["close"].iloc[-1] / raw["close"].iloc[0] - 1
        assert h > r, f"{code} 后复权涨幅未高于不复权，口径有误"
        print(f"复算校验 OK：{ETFS[code]} 后复权 {h*100:.1f}% > 不复权 {r*100:.1f}%")


if __name__ == "__main__":
    main()

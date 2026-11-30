# -*- coding: utf-8 -*-
"""A股回测引擎：严格按真实交易规则走，不美化。

规则（2026 年现行）：
- T+1：当日买入的股票，次一交易日才能卖
- 最小交易单位 100 股（一手），卖出可以不足一手（余股一次性）
- 佣金：成交额 × 费率，单笔不足 5 元按 5 元收（监管硬性规定，不能"免五"）
- 印花税：仅卖出，成交额 × 0.05%（北交所免征）
- 过户费：沪深双向，成交额 × 0.001%
- 滑点：买入价 = 开盘 × (1+滑点)，卖出价 = 开盘 × (1-滑点)
- 涨跌停：开盘一字涨停买不进、一字跌停卖不出
- 信号在收盘产生，次日开盘成交（不用未来数据）
"""
from __future__ import annotations

from dataclasses import dataclass, field, asdict

import numpy as np
import pandas as pd


@dataclass
class Fees:
    commission_rate: float = 0.00025   # 万2.5，散户默认水平
    commission_min: float = 5.0        # 单笔最低佣金
    stamp_tax: float = 0.0005          # 卖出印花税 0.05%
    transfer_fee: float = 0.00001      # 过户费 0.001%，双向
    slippage: float = 0.001            # 滑点 0.1%

    def buy_cost(self, amount: float, is_bj: bool = False) -> float:
        c = max(self.commission_min, amount * self.commission_rate)
        return c + amount * self.transfer_fee

    def sell_cost(self, amount: float, is_bj: bool = False) -> float:
        c = max(self.commission_min, amount * self.commission_rate)
        stamp = 0.0 if is_bj else amount * self.stamp_tax
        return c + stamp + amount * self.transfer_fee


@dataclass
class Trade:
    date: str
    side: str          # buy / sell
    price: float
    shares: int
    amount: float      # 成交额
    fee: float         # 全部费用
    reason: str = ""


@dataclass
class Result:
    code: str
    start_cash: float
    end_value: float
    trades: list = field(default_factory=list)
    equity: pd.DataFrame | None = None
    blocked: list = field(default_factory=list)   # 因涨跌停/资金不足没成交的

    @property
    def total_fee(self) -> float:
        return sum(t.fee for t in self.trades)

    @property
    def n_trades(self) -> int:
        return len(self.trades)

    @property
    def ret(self) -> float:
        return self.end_value / self.start_cash - 1

    def summary(self) -> dict:
        eq = self.equity
        out = {
            "code": self.code,
            "期初资金": round(self.start_cash, 2),
            "期末总资产": round(self.end_value, 2),
            "收益率": f"{self.ret*100:.2f}%",
            "交易次数": self.n_trades,
            "总费用": round(self.total_fee, 2),
            "费用占期初": f"{self.total_fee/self.start_cash*100:.2f}%",
        }
        if eq is not None and len(eq) > 1:
            peak = eq["value"].cummax()
            dd = (eq["value"] / peak - 1).min()
            out["最大回撤"] = f"{dd*100:.2f}%"
            days = (eq["date"].iloc[-1] - eq["date"].iloc[0]).days
            if days > 0:
                ann = (1 + self.ret) ** (365 / days) - 1
                out["年化"] = f"{ann*100:.2f}%"
        return out


def _is_limit_up(row, prev_close, pct=0.10):
    """一字涨停：最低价都到了涨停价附近"""
    if prev_close is None or prev_close <= 0 or np.isnan(prev_close):
        return False
    limit = round(prev_close * (1 + pct), 2)
    return row["low"] >= limit - 0.011


def _is_limit_down(row, prev_close, pct=0.10):
    if prev_close is None or prev_close <= 0 or np.isnan(prev_close):
        return False
    limit = round(prev_close * (1 - pct), 2)
    return row["high"] <= limit + 0.011


def run(df: pd.DataFrame, signals: pd.Series, cash: float = 2000.0,
        fees: Fees | None = None, is_bj: bool = False,
        limit_pct: float = 0.10, pos_size: float = 1.0,
        stop_loss: float | None = None, take_profit: float | None = None,
        holding_limit: int | None = None, verbose: bool = False) -> Result:
    """单标的回测。

    df: 含 date/open/high/low/close 的日线（升序）
    signals: 与 df 等长，1=想持有 / 0=想空仓（在当日收盘后生效，次日开盘执行）
    pos_size: 每次建仓用可用现金的比例
    stop_loss / take_profit: 相对成本价的止损/止盈比例（如 0.08 = 亏 8% 卖），
                             盘中触及即按触价成交（更接近真实）
    """
    fees = fees or Fees()
    df = df.reset_index(drop=True)
    sig = pd.Series(signals).reset_index(drop=True)

    cash_left = float(cash)
    shares = 0
    cost_price = 0.0
    buy_date = None
    pending = None          # ('buy'|'sell', reason)
    trades: list[Trade] = []
    blocked: list = []
    eq_rows = []

    prev_close = None
    for i in range(len(df)):
        row = df.iloc[i]
        d = row["date"]
        o, h, l, c = row["open"], row["high"], row["low"], row["close"]

        # ---- 1. 开盘执行昨日收盘的挂单 ----
        if pending and not (np.isnan(o) or o <= 0):
            side, reason = pending
            if side == "buy" and shares == 0:
                if _is_limit_up(row, prev_close, limit_pct):
                    blocked.append((str(d.date()), "买入", "一字涨停，买不进"))
                else:
                    px = o * (1 + fees.slippage)
                    budget = cash_left * pos_size
                    # 预留费用，算最大可买手数
                    lots = int(budget // (px * 100))
                    while lots > 0:
                        amt = px * lots * 100
                        fee = fees.buy_cost(amt, is_bj)
                        if amt + fee <= cash_left + 1e-9:
                            break
                        lots -= 1
                    if lots > 0:
                        amt = px * lots * 100
                        fee = fees.buy_cost(amt, is_bj)
                        cash_left -= amt + fee
                        shares = lots * 100
                        cost_price = (amt + fee) / shares
                        buy_date = d
                        trades.append(Trade(str(d.date()), "buy", round(px, 3),
                                            shares, round(amt, 2), round(fee, 2), reason))
                    else:
                        blocked.append((str(d.date()), "买入",
                                        f"资金不足一手（需约{px*100:.0f}元+费用）"))
            elif side == "sell" and shares > 0:
                if buy_date is not None and d <= buy_date:
                    blocked.append((str(d.date()), "卖出", "T+1，当天买入不能卖"))
                elif _is_limit_down(row, prev_close, limit_pct):
                    blocked.append((str(d.date()), "卖出", "一字跌停，卖不出"))
                else:
                    px = o * (1 - fees.slippage)
                    amt = px * shares
                    fee = fees.sell_cost(amt, is_bj)
                    cash_left += amt - fee
                    trades.append(Trade(str(d.date()), "sell", round(px, 3),
                                        shares, round(amt, 2), round(fee, 2), reason))
                    shares = 0
                    cost_price = 0.0
                    buy_date = None
            pending = None

        # ---- 2. 盘中：止损/止盈（按触价成交，模拟真实挂单） ----
        if shares > 0 and buy_date is not None and d > buy_date:
            hit = None
            if stop_loss is not None:
                trigger = cost_price * (1 - stop_loss)
                if l <= trigger:
                    hit = (trigger, f"止损{stop_loss*100:.0f}%")
            if hit is None and take_profit is not None:
                trigger = cost_price * (1 + take_profit)
                if h >= trigger:
                    hit = (trigger, f"止盈{take_profit*100:.0f}%")
            if hit is not None:
                px = hit[0] * (1 - fees.slippage)
                amt = px * shares
                fee = fees.sell_cost(amt, is_bj)
                cash_left += amt - fee
                trades.append(Trade(str(d.date()), "sell", round(px, 3),
                                    shares, round(amt, 2), round(fee, 2), hit[1]))
                shares = 0
                cost_price = 0.0
                buy_date = None
                pending = None

        # ---- 3. 持仓到期强制平仓 ----
        if (holding_limit is not None and shares > 0 and buy_date is not None
                and (d - buy_date).days >= holding_limit):
            if not _is_limit_down(row, prev_close, limit_pct):
                px = c * (1 - fees.slippage)
                amt = px * shares
                fee = fees.sell_cost(amt, is_bj)
                cash_left += amt - fee
                trades.append(Trade(str(d.date()), "sell", round(px, 3),
                                    shares, round(amt, 2), round(fee, 2), "持满到期"))
                shares = 0
                cost_price = 0.0
                buy_date = None

        # ---- 4. 收盘记净值 ----
        eq_rows.append({"date": d, "value": cash_left + shares * c,
                        "cash": cash_left, "shares": shares, "close": c})

        # ---- 5. 收盘后按信号挂次日单 ----
        s = sig.iloc[i]
        if not pd.isna(s):
            if s >= 0.5 and shares == 0:
                pending = ("buy", "信号买入")
            elif s < 0.5 and shares > 0:
                pending = ("sell", "信号卖出")

        prev_close = c

    # 期末强平（按最后收盘价，含费用）
    if shares > 0:
        last = df.iloc[-1]
        px = last["close"] * (1 - fees.slippage)
        amt = px * shares
        fee = fees.sell_cost(amt, is_bj)
        cash_left += amt - fee
        trades.append(Trade(str(last["date"].date()), "sell", round(px, 3),
                            shares, round(amt, 2), round(fee, 2), "期末平仓"))
        shares = 0
        eq_rows[-1]["value"] = cash_left
        eq_rows[-1]["cash"] = cash_left
        eq_rows[-1]["shares"] = 0

    return Result(code="", start_cash=cash, end_value=cash_left,
                  trades=trades, equity=pd.DataFrame(eq_rows), blocked=blocked)


def trade_log(res: Result) -> pd.DataFrame:
    if not res.trades:
        return pd.DataFrame(columns=["date", "side", "price", "shares", "amount", "fee", "reason"])
    return pd.DataFrame([asdict(t) for t in res.trades])


if __name__ == "__main__":
    from stock.data import history
    from stock import indicators as ind

    df = ind.add_all(history("600519", "20240101"))
    # 简单规则：MA5 上穿 MA20 买，下穿卖
    sig = pd.Series(0, index=df.index)
    hold = 0
    for i in range(len(df)):
        if pd.isna(df["ma20"].iloc[i]):
            sig.iloc[i] = 0
            continue
        if df["ma5"].iloc[i] > df["ma20"].iloc[i]:
            hold = 1
        else:
            hold = 0
        sig.iloc[i] = hold
    r = run(df, sig, cash=2000)
    print("茅台 2000元本金 MA5/MA20：")
    for k, v in r.summary().items():
        print(f"  {k}: {v}")
    print(trade_log(r).to_string(index=False))
    print("未成交:", r.blocked[:5])
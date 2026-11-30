---
name: a-stock
description: A 股（沪深京）行情和技术分析：按名字找代码，看 MA / MACD / KDJ / RSI / 布林带 / 成交量，挑一两千块本金也买得起的票，按真实交易规则（T+1、一手 100 股、最低 5 元佣金）回测。用户问某只股票走势、指标、能不能买、小资金怎么选、某个规则赚不赚钱时使用。免费，不用注册、不用 Key。
compatibility: 要开“执行系统命令”；第一次用要装 akshare、pandas（下面有命令）
metadata:
  version: "1"
---

# A 股行情和技术分析

数据和算法在项目里的 `stock/` 包：新浪 → 腾讯 → 东方财富三个免费数据源轮着用，取过的存在本地（`data/stock/cache`），
指标口径和同花顺 / 通达信一样（已用两套写法互相核对过）。

## 怎么跑

用 run_command 运行本技能的脚本，`timeout` 给 180（选股 `affordable` 要扫全市场，给 300）。输出是 JSON：

```
python "<技能目录>/scripts/a_stock.py" find 茅台
python "<技能目录>/scripts/a_stock.py" analyze 600519 --days 60
python "<技能目录>/scripts/a_stock.py" affordable --cash 2000 --top 20
python "<技能目录>/scripts/a_stock.py" backtest 000725 601398 --rule MACD --cash 2000 --start 20230101
```

- 股票可以写 6 位代码，也可以直接写名字（`analyze 贵州茅台`）；名字对得上好几只时，脚本会列出来，问用户要哪只。
- 就写 `python`，别写完整路径、别加 `| more`（没人按键，会一直卡住）。
- 返回 `"ok": false` 时看 `error` 和 `hint`：
  - 缺少组件（akshare / pandas）：照 `hint` 运行一次 `python -m pip install -U akshare pandas pyarrow`，再重跑刚才那条。
    装要一两分钟，先跟用户说一声。
  - 数据源连不上 / 限流：过几分钟再试一次；还不行就如实告诉用户，**不要自己编数字**。
- 回测的规则有：`MA5/MA20`、`MA10/MA60`、`MACD`、`BOLL反转`。

## 怎么说

- 先说结论：现在偏强还是偏弱、最近有没有金叉死叉、是不是超买超卖，再挑两三个关键数字，不要把 JSON 整个念一遍。
- 一定带上 `data_until`（数据截止哪天）。今天还没收盘时，看到的是上一个交易日的数据，要说清楚。
- 小资金的事情要说实话：一两千块，单笔不足 5 元也按 5 元收佣金，买卖一次就是本金的 0.5% 以上；
  一手 100 股买不满，钱会闲着。这些回测结果里都有（`总费用`、`交易次数`）。
- 结尾用一句平常话提醒：指标只是参考，不是买卖建议（`disclaimer` 的意思，不用照抄）。

## 验收标准

- 数字都来自脚本的输出，没有编的
- 说了数据截止哪天
- 提醒了只是参考、不是买卖建议

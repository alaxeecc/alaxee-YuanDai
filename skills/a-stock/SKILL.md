---
name: a-stock
description: A 股行情、股票代码、走势与技术指标（MA/MACD/KDJ/RSI/布林带）、小资金选股和交易规则回测。
compatibility: 要开“执行系统命令”；第一次用要装 akshare、pandas（下面有命令）
metadata:
  version: "2"
---

# A 股行情和技术分析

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
  - 缺组件先告知用户，再按 `hint` 安装并重试；规则不支持就按 `hint` 列出选项。
  - 数据源连不上 / 限流：稍后重试，失败如实报告，不编数字。

## 怎么说

- 先说结论：现在偏强还是偏弱、最近有没有金叉死叉、是不是超买超卖，再挑两三个关键数字，不要把 JSON 整个念一遍。
- 有 `data_until` 就带上，缺失时明确说未提供（数据截止哪天）。今天还没收盘时，看到的是上一个交易日的数据，要说清楚。
- 小资金的事情要说实话：一两千块，单笔不足 5 元也按 5 元收佣金，买卖一次就是本金的 0.5% 以上；
  一手 100 股买不满，钱会闲着。这些回测结果里都有（`总费用`、`交易次数`）。
- 结尾用一句平常话提醒：指标只是参考，不是买卖建议（`disclaimer` 的意思，不用照抄）。

## 验收标准

- 数字都来自脚本的输出，没有编的
- 说了数据截止哪天
- 提醒了只是参考、不是买卖建议

# 事实库 Schema (facts.jsonl)

每条记录适用机器、模型、软件、项目、精确值、单位、来源、首次记录时间、最后核实时间及可信状态。

## 字段定义

| 字段 | 说明 |
|---|---|
| `fact_id` | 事实唯一 ID（UUID 或命名规则） |
| `entity_id` | 实体 ID（机器 / 模型 / 软件 / 项目） |
| `machine_id` | 当前设备 Machine ID |
| `name` | 事实名称 |
| `value` | 当前值 |
| `unit` | 单位（GB / Q4_K-M / 等，无单位则留空） |
| `applies_to` | 适用环境（适用机器 / 模型 / 软件 / 项目） |
| `current_status` | 可信状态：verified / user_confirmed / file_present / unknown / pending |
| `source` | 来源：read_file / read_api / scan_disk / user_confirmed / inference（禁用） |
| `first_recorded` | 首次记录时间 (ISO 8601, UTC) |
| `last_verified` | 最后核实时间 (ISO 8601, UTC) |
| `verification_result` | 验证结果（null 表示未验证） |
| `history` | 追加式历史数组（旧值 / 新值 / 原因 / 时间 / 来源 / 验证结果） |

## 状态说明

- `verified` — 经程序化或磁盘实测确认可信
- `user_confirmed` — 用户明确确认可信
- `file_present` — 磁盘存在，但来源未知、未安装
- `unknown` — 无法确定
- `pending` — 待验证

## 参数变更历史

参数变更采用追加式历史：
```json
{"old_value": "旧值", "new_value": "新值", "reason": "原因", "timestamp": "ISO8601 UTC", "source": "来源", "verification_result": "结果"}
```

未经验证的推测不得成为事实。

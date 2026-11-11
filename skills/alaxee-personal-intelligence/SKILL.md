# Global Skill: alaxee-personal-intelligence

个人 AI 记忆与模型资产系统的 Global Skill。

## 何时使用

当任务涉及：
- 跨任务/跨项目/跨电脑的记忆需求
- 本地模型资产管理
- 个人偏好、机器指纹、模型可用性查询

## 工具列表

| 工具 | 功能 | 参数 |
|---|---|---|
| `memory_search` | 搜索个人记忆 | `query` |
| `memory_get` | 读取指定事实 | `fact_id` |
| `memory_record` | 写入新事实 | `fact_id`, `entity_id`, `name`, `value`, `applies_to`, `source`, `unit`, `current_status` |
| `memory_update` | 更新事实值与状态（追加历史） | `fact_id`, `new_value`, `new_status` |
| `memory_history` | 查询事实变更历史 | `fact_id` |
| `environment_check` | 报告当前机器环境 | 无 |
| `model_profile` | 读取模型档案 | `model_key` |
| `memory_sync` | 触发同步（本地 → GitHub） | 无 |
| `memory_status` | 报告个人记忆系统状态 | 无 |

## 安全边界

- 写操作只能触及个人知识库允许路径
- 不采集硬件序列号、MAC、设备品牌
- Machine ID 使用随机 UUID

## 语言

面向用户自然语言使用简体中文。

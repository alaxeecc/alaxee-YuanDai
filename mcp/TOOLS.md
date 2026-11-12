# Alaxee Personal Intelligence — 9 工具 MCP 参考

本地 MCP 服务实现（Node.js `server.mjs` + Python `server.py`,逻辑对齐）。
实现 9 个工具：`memory_search`、`memory_get`、`memory_record`、`memory_update`、`memory_history`、`environment_check`、`model_profile`、`memory_sync`、`memory_status`。

## 统一约定

- **入口**：`handleRequest(req)` / `handle_request(req)`，输入 `{ method, params }`。
- **路径边界**：所有读写限定于 `data/` 目录下：`memory/`、`models/`、`machine/`。写操作不可越界。
- **JSONL 读取**：先整体 `JSON.parse`（支持单对象或数组），失败再按行 split。
- **JSONL 写入**：追加式 `appendFileSync`，每条记录后跟换行。
- **时间格式**：ISO 8601 UTC，格式 `YYYY-MM-DDTHH:MM:SSZ`。
- **Machine ID**：随机 UUID，存储于 `data/machine/machine_id.txt`，不采集硬件信息。

## 工具详解

### memory_search(query)
在 `data/memory/` 下所有 `.jsonl` 文件中做子串匹配。

| 参数 | 类型 | 说明 |
|---|---|---|
| `query` | string 或 `{query}` / `{q}` 对象 | 搜索关键词（大小写不敏感） |

返回值：`{ status, count, results[] }`。匹配不到时 `count=0`、`results=[]`；空查询返回 `count=0`；错误类型返回 `{ status:"error", message }`。

### memory_get(fact_id)
按 `fact_id` 精确读取一条事实。

| 参数 | 类型 | 说明 |
|---|---|---|
| `fact_id` | string | 事实唯一 ID |

返回值：命中 `{ status:"ok", fact }`；未命中 `{ status:"not_found", fact_id }`。

### memory_record(...)
向 `data/memory/facts.jsonl` 追加一条新事实。

| 参数 | 类型 | 默认 | 说明 |
|---|---|---|---|
| `fact_id` | string | — | 事实唯一 ID（必填） |
| `entity_id` | string | — | 实体 ID（机器/模型/软件/项目） |
| `name` | string | — | 事实名称（必填） |
| `value` | any | — | 当前值（必填） |
| `applies_to` | string | `""` | 适用环境 |
| `source` | string | `inference` | 来源 |
| `unit` | string | `""` | 单位 |
| `current_status` | string | `pending` | 可信状态 |

内部补全：`machine_id`、`first_recorded`、`last_verified`、`verification_result:null`、`history:[]`。
返回值：`{ status:"ok", fact_id }`。`fact_id` 已存在时返回 `{ status:"duplicate", fact_id }`（不追加、不修改原记录）。

### memory_update(fact_id, new_value, new_status)
更新已存在事实的值与状态，并追加历史。

| 参数 | 类型 | 默认 | 说明 |
|---|---|---|---|
| `fact_id` | string | — | 目标事实（必填） |
| `new_value` | any | — | 新值（必填） |
| `new_status` | string | `""` | 新状态 |

未命中返回 `{ status:"not_found", fact_id }`。历史条目含 `old_value`、`new_value`、`timestamp`、`source`。

### memory_history(fact_id)
查询事实的变更历史。

| 参数 | 类型 | 说明 |
|---|---|---|
| `fact_id` | string | 目标事实 |

返回值：命中 `{ status:"ok", fact_id, history[] }`；未命中 `{ status:"not_found" }`。

### environment_check()
报告当前机器环境，无参数。

返回值：`{ status:"ok", machine_id, hostname, os, arch }`。

### model_profile(model_key)
读取模型档案（来自 `data/models/assets.jsonl`）。

| 参数 | 类型 | 说明 |
|---|---|---|
| `model_key` | string | 模型标识，如 `ornith-1.5-35b` |

返回值：命中 `{ status:"ok", model }`；未命中 `{ status:"not_found", model_key }`。

### memory_sync()
触发同步（本地 → GitHub）。实际执行由 `scripts/sync.ps1` 完成。

返回值：`{ status:"ok", command:"scripts\\sync.ps1" }`。

### memory_status()
报告个人记忆系统状态，无参数。

返回值：`{ status:"ok", machine_id, facts_count, models_count, data_dir }`。`data_dir` 指向 `data/` 目录。

## CLI 用法

```powershell
# Node.js 版本（推荐）
node mcp/server.mjs <tool> '{"param":"value"}'

# 示例
node mcp/server.mjs memory_status '{}'
node mcp/server.mjs model_profile '{"model_key":"ornith-1.5-35b"}'
node mcp/server.mjs memory_record '{"fact_id":"tf-2","entity_id":"ornith-1.5-35b","name":"size","value":20.22,"unit":"GiB","source":"user_confirmed"}'

# Python 版本（逻辑对齐，需 Python 环境）
python mcp/server.py memory_status '{}'
```

无参调用可省略 JSON（传 `{}` 或留空）。

## 安全边界

- 写操作仅限 `data/memory/`、`data/models/`、`data/machine/` 路径。
- 不采集硬件序列号、MAC、设备品牌；Machine ID 为随机 UUID。
- 严禁提交密码、API Key、Token、SSH 私钥到 Git；严禁提交 GGUF 模型文件。
- 同步冲突不自动覆盖；同步失败保留本地数据。

## 验证状态

- `node mcp/server.mjs model_profile` → `status: ok`（已验证）
- `node mcp/server.mjs memory_status` → `status: ok`，`facts_count=1`、`models_count=1`、`data_dir` 指向 `data/`（已验证）
- `node mcp/server.mjs memory_search '{"query":"ornith"}'` → 命中（对象参数归一化，已验证）
- `memory_record` 重复写入 → 返回 `duplicate`，原记录不变（临时副本内已验证）
- `memory_record` 并发重复写入（Promise.all ×10）→ 1 ok + 9 duplicate，文件仅 1 条（临时副本内已验证）
- Python 版本与 Node.js 版本参数与返回语义对齐（静态审查，本机无 Python 环境，未运行验证）

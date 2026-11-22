# 五维模型档案 Schema

## 维度 1: assets.jsonl (LocModel 模型资产库)

| 字段 | 说明 |
|---|---|
| `model_key` | 模型标识 (如 ornith-1.5-35b) |
| `model_path` | 磁盘绝对路径 |
| `file_size_bytes` | 精确字节 |
| `file_size_gib` | 换算 GiB |
| `quantization` | 量化类型 (Q4_K-M / FP16 / 等) |
| `backend` | 后端 (llamacpp / torch) |
| `file_present` | 磁盘存在性 |
| `locmodel_imported` | 是否已导入 |
| `locmodel_installed` | 是否已安装 |
| `locmodel_loadable` | 是否可加载 |
| `locmodel_active` | 是否当前活动 |
| `api_exposed` | 是否 API 暴露 |
| `cline_registered` | 是否 Cline 登记 |
| `tool_calling_verified` | 工具调用是否验证 |
| `streaming_verified` | 流式是否验证 |
| `provenance` | 来源 (user_confirmed / unknown) |
| `recorded_at` | 记录时间 (ISO8601 UTC) |
| `verified_at` | 最后核实时间 (ISO8601 UTC) |
| `source` | read_file / read_api / scan_disk / user_confirmed |

## 维度 2: cline_registry.jsonl (Cline 模型登记)

| 字段 | 说明 |
|---|---|
| `model_id` | Cline 登记的原始 Model ID (原样保留) |
| `provider_base_url` | API Base URL |
| `context_window` | contextWindow |
| `registered_at` | 登记时间 |
| `source` | read_file |

## 维度 3: api_registry.jsonl (API 暴露列表)

| 字段 | 说明 |
|---|---|
| `model_id` | API 暴露的 Model ID |
| `endpoint` | API 端点 |
| `exposed_at` | 暴露时间 |
| `source` | read_api |

## 维度 4: active.jsonl (LocModel 活动模型, 最多 1 个)

| 字段 | 说明 |
|---|---|
| `model_key` | 当前活动模型标识 |
| `locmodel_active` | true |
| `active_since` | 活动开始时间 |
| `source` | user_confirmed / read_api |

## 维度 5: verification.jsonl (模型验证记录)

| 字段 | 说明 |
|---|---|
| `model_key` | 验证模型标识 |
| `test_type` | conversation / streaming / tool_call / load |
| `status` | verified / failed / pending |
| `evidence` | 验证证据 |
| `verified_at` | 验证时间 (ISO8601 UTC) |

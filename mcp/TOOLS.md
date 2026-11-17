# ALAXEE Personal Intelligence — 本地 9 工具参考

当前 Git 交付状态以 [PROJECT_STATE](../PROJECT_STATE.md) 为准。以下 PI-0.1 数字是已保存的验证快照。

当前实现：Node.js `server.mjs` 与 Python `server.py` 中的**本地工具函数、请求分发器和 CLI**。不是已经实现完整传输协议的 MCP Server，也不是云端记忆服务。

> PI-0.1 定向整改已完成本地隔离验证，尚未提交/推送。**更新后的最新版本读取和历史聚合尚未修复，留待 PI-0.2。** 精确范围、版本、结果和限制见 [验证说明](../docs/verification/PI_0_1_STABILIZATION.md)。

## 初始化与路径边界

- 默认根目录为仓库 `data/`，按功能读取 `memory/`、`models/`、`machine/`。写入仅限 `memory/` 中的新事实文件或匹配记录原文件。
- 宿主/测试可在可信代码中使用 `createTools({dataDir})` / `create_tools(data_dir)` 创建独立实例；**这不是工具参数，不可由请求指定**，也未注册为第十个工具。
- 目录需已存在。初始化和导入模块没有存储 IO，不会创建目录或 Machine ID。
- 工具参数严格校验；`__extra_mem_dir`、`dataDir`、`memoryDir` 等目录覆盖参数会被拒绝。`fact_id` 是字符串键，不拼入存储路径。
- `memory/` 递归扫描普通 `.jsonl` 文件，包含隐藏子目录；扩展名区分大小写；排除符号链接，按相对 POSIX 路径的 Unicode 码点排序。枚举/读取错误不会被当作空结果继续写入。
- 这些是受信本地进程的路径检查，不是针对同用户恶意并发文件系统操作的完整沙箱；不得未经设计就对外暴露为远程服务。

## 调用与共享数据契约

统一分发入口：`handleRequest(req, tools?)` / `handle_request(req, tools=None)`。

请求参数按首个存在的候选选择：

`params.arguments > params.tool_call.arguments > tool_call.arguments > arguments > params 本身 > {}`

选中的候选必须是普通对象；无效候选不回退。空对象有效。`parameters` 不属于候选键。工具只按注册表中的字符串名称分发。

- 成功分发返回 `{result: <工具返回值>}`；参数错误为 `{error:"INVALID_PARAMS"}`。存储/数值/schema 致命异常带稳定的 `code` 并向上传播，不承诺跨语言堆栈或完整消息相同。
- 以下参数表描述统一请求中的 arguments 对象。直接调用时，Node 函数通常接收该对象；Python 使用相应命名参数，例如 `tools["memory_record"](fact_id=..., entity_id=..., name=..., value=...)`。
- reader：严格 UTF-8 → 整体 JSON → 逐行 JSON → 历史完整对象恢复；只有语法失败允许恢复。BOM/NBSP 等外边界采用相同 trim 集合，NEL 不属于 trim。
- JSON 数值必须有限；整数型数值必须在 `[-9007199254740991, 9007199254740991]` 内，超出请使用字符串。禁止 `NaN` / `Infinity` / 数值溢出。非 JSON 值和循环引用不能写入。
- 稳定错误类别：`INVALID_PARAMS`、`FILE_READ_ERROR`、`FILE_DECODE_ERROR`、`NUMERIC_CONTRACT`、`RECORD_SCHEMA`、`FILE_WRITE_ERROR`。
- 时间格式：UTC `YYYY-MM-DDTHH:MM:SSZ`。保留 legacy 自动补充字段，**不等于其内容已经经过事实验证**。
- 写入仍是追加格式：Node 保留格式化对象追加，Python 使用单行对象追加；空白/Unicode 转义风格不要求字节相同。没有批量重写、修复或迁移真实文件。

## 工具

### `memory_search`

| 参数 | 类型 | 说明 |
|---|---|---|
| `query` 或 `q` | string | 对记录的 JSON 序列化文本做不区分大小写的子串搜索；两者同时存在时 `query` 优先 |

返回 `{status:"ok", count, results}`。空白查询返回空结果；查询类型错误返回 `{status:"error", message}`。Node 直接函数调用另外支持字符串；Python 直接函数使用字符串/命名参数。此处不是语义检索，不保证不同语言所有数字格式/字符串转义细节的搜索结果相同。

### `memory_get`

| 参数 | 类型 | 说明 |
|---|---|---|
| `fact_id` | 非空 string | 精确 ID |

命中 `{status:"ok", fact}`；否则 `{status:"not_found", fact_id}`。

**当前按固定文件顺序返回首个历史匹配，不是最新版本。** 命中后不继续读取后续文件，与写操作的完整预检不同。

### `memory_record`

向 `memory/facts.jsonl` 追加新事实。

| 参数 | 类型 | 默认 | 说明 |
|---|---|---|---|
| `fact_id` | 非空 string | 必填 | 事实 ID |
| `entity_id` | 非空 string | 必填 | 实体 ID |
| `name` | 非空 string | 必填 | 名称 |
| `value` | JSON 值 | 必填 | 使用上述共享数值范围 |
| `applies_to` | string | `""` | 适用环境 |
| `source` | string | `"inference"` | 来源 |
| `unit` | string | `""` | 单位 |
| `current_status` | string | `"pending"` | legacy 状态字段 |

内部补充 `machine_id`、`first_recorded`、`last_verified`、`verification_result:null`、`history:[]`。只读取已有 Machine ID，缺失时使用 `unknown`；不自动生成标识或采集硬件序列号。

完成候选文件预检后，重复 ID 返回 `{status:"duplicate", fact_id}`，不修改文件；不重复时追加并返回 `{status:"ok", fact_id}`。发现重复也不能隐藏后续致命扫描错误。

### `memory_update`

| 参数 | 类型 | 默认 | 说明 |
|---|---|---|---|
| `fact_id` | 非空 string | 必填 | 已有事实 ID |
| `new_value` | JSON 值 | 必填 | 新值 |
| `new_status` | string | `""` | 非空时更新 legacy 状态和 `last_verified` |

完整预检通过后，基于**首个匹配历史记录**构造一条追加版本；每次最多追加一次。匹配记录的 `history` 必须是数组；历史条目包含 `old_value`、`new_value`、`timestamp`、`source`。

返回 `{status:"ok", fact_id}` 或 `{status:"not_found", fact_id}`。致命预检错误不追加，即使已经读到目标记录。**这未解决最新版本选择、历史合并、并发事务或写入失败回滚；`ok` 不代表随后 get 会读到新值。**

### `memory_history`

参数 `{fact_id: <非空字符串>}`。命中返回 `{status:"ok", fact_id, history}`，未命中返回 `{status:"not_found"}`。

当前沿用 `memory_get` 的首匹配版本，可能返回旧/空历史，不是所有更新的汇总。

### `environment_check`

无参数。返回 `{status:"ok", machine_id, hostname, os, arch}`。平台字段自然因环境而不同；不采集 MAC、硬件序列号，不创建 Machine ID。

### `model_profile`

参数 `{model_key: <非空字符串>}`，读取 `models/assets.jsonl`。命中 `{status:"ok", model}`，否则 `{status:"not_found", model_key}`。

### `memory_sync`

无参数。**不触发同步，不执行脚本，不产生网络访问**，仅保留兼容返回：

`{status:"ok", command:"scripts\\sync.ps1"}`

`command` 是历史占位值，不是已执行的动作或执行授权。历史脚本尚未完成安全重审，禁止自动运行。

### `memory_status`

无参数。返回 `{status:"ok", machine_id, facts_count, models_count, data_dir}`。

`facts_count` 是 `memory/facts.jsonl` 中可读取的物理记录数，**不是**递归全库的唯一事实/最新事实数量。`models_count` 来自 `models/assets.jsonl`；相应文件缺失/无效会报错，不把失败伪装成零。

## CLI 与验证入口

CLI 形式：

```text
node mcp/server.mjs <tool> '<arguments JSON>'
<已确认的 Python 可执行文件> -B mcp/server.py <tool> '<arguments JSON>'
```

不传 arguments 时默认为 `{}`。CLI 输出工具返回值；无效参数/未知工具返回错误并退出 1，致命异常也非零退出。CLI 直接使用默认存储，**不应拿真实目录做写入试验**。

支持的安全验证入口：

```sh
# 默认不探测、不启动 Python
node scripts/verify_pi01.mjs

# 本次已验证的 Arena Linux 双语言命令；不代表 Windows 路径或运行时已确认
node scripts/verify_pi01.mjs --python /usr/bin/python3 --report docs/verification/pi01-validation.json
```

验证只复制白名单源码/合成 fixture 到临时目录，不复制仓库数据，结束后清理。默认 Node-only 模式不会调用 Python；工作站仍须遵守 `AGENTS.md` 的运行时确认限制。

## 当前验证状态与限制

2026-11-17，Arena Linux x64，Node v22.22.3 / Python 3.11.2：

- Node：86 条共享 reader fixture、97 条 V2 断言、29 个安全回归测试通过，正式 skip 0。
- Python：自动发现 88 个方法（reader 1 个方法含 86 个 subTest + V2 57 + 安全回归 30），全部通过，正式 skip 0。
- 16 个共享请求用例包含在安全回归内；九个工具名的合成存储调用路径均有 smoke 回归。
- 六类故意失败对照均退出 1；两项 skip 对照未计为通过。不能把这些对照混入产品通过总数。
- 真实运行时数据未改动。未做 Windows、Cline 集成、跨进程并发、崩溃恢复、云端或完整 MCP 协议验收。过去的 `Promise.all` 同步调用结果不作为跨进程并发安全证明。

详细证据以 [验证报告](../docs/verification/PI_0_1_STABILIZATION.md) 和 [检查点](../PROJECT_STATE.md) 为准，不沿用历史计数或“所有逻辑已完全对齐”的泛化结论。

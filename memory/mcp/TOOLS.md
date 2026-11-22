# ALAXEE Personal Intelligence — 本地 9 工具参考

当前交付、分支与阶段以 [PROJECT_STATE](../PROJECT_STATE.md) 为准。本页描述 **PI-0.2**，不是旧 PI-0.1 快照。

Node.js `server.mjs` 与 Python `server.py` 提供**本地工具函数、请求分发器和 CLI**；不是完整 MCP 传输实现，也不是已部署的云端记忆服务。实现与证据见 [PI-0.2 验证说明](../docs/verification/PI_0_2_UPDATE_INTEGRITY.md)；[PI-0.1 说明](../docs/verification/PI_0_1_STABILIZATION.md) 仅保留历史快照。

## 初始化与路径边界

- 默认根目录为仓库 `data/`，按功能读取 `memory/`、`models/`、`machine/`。写入仅限 `memory/` 的新事实文件或匹配记录原文件。
- 宿主/测试可在可信代码中使用 `createTools({dataDir})` / `create_tools(data_dir)` 创建独立实例；**不是工具参数，不可由请求指定**，也不是第十个工具。
- 目录需已存在。初始化/导入模块没有存储 IO，不创建目录或 Machine ID。
- 参数严格校验；`__extra_mem_dir`、`dataDir`、`memoryDir` 等覆盖参数被拒绝。`fact_id` 是字符串键，不拼入文件路径。
- `memory/` 递归扫描普通 `.jsonl` 文件，包含隐藏子目录；仅排除内部保留的根锁 `.pi-write.lock` 和各层 `.pi-write-*.tmp`，避免写入清理竞态。扩展名区分大小写；排除符号链接，按相对 POSIX 路径的 Unicode 码点排序。其他枚举/读取错误不会当作空结果继续写入。
- 路径检查只面向受信本地进程，不是抵御同用户恶意文件系统操作的完整沙箱；不得直接暴露为可处理真实数据的远程服务。

## 调用与共享数据契约

分发入口：`handleRequest(req, tools?)` / `handle_request(req, tools=None)`。

参数按首个存在的候选选择：

`params.arguments > params.tool_call.arguments > tool_call.arguments > arguments > params 本身 > {}`

选中候选必须是普通对象；无效候选不回退。空对象有效。`parameters` 不属于候选键。只分发注册表中的字符串工具名。

- 成功分发返回 `{result:<工具返回值>}`；参数错误为 `{error:"INVALID_PARAMS"}`。致命存储/数值/schema 异常向上传播并带稳定 `code`；不保证跨语言堆栈和完整消息一致。
- 参数表描述统一请求中的 arguments。Node 直接调用一般接收对象；Python 使用命名/位置参数，例如 `tools["memory_record"](fact_id=..., entity_id=..., name=..., value=...)`。
- reader：严格 UTF-8 → 整体 JSON → 非空行 JSON → 历史完整对象恢复；只有语法失败允许恢复。BOM/NBSP 等边界采用共享 trim 集合，NEL 不属于 trim。可读不等于可安全追加。
- JSON 数值必须有限；整数型数值必须在 `[-9007199254740991,9007199254740991]` 内，超出请用字符串。禁止 `NaN` / `Infinity` / 溢出；非 JSON 值、循环引用不能写入。
- 错误类别：`INVALID_PARAMS`、`FILE_READ_ERROR`、`FILE_DECODE_ERROR`、`NUMERIC_CONTRACT`、`RECORD_SCHEMA`、`FILE_WRITE_ERROR`、`MEMORY_CONFLICT`、`WRITE_BUSY`。
- UTC 时间格式：`YYYY-MM-DDTHH:MM:SSZ`。沿用 legacy 自动字段，**不代表内容已获事实验证**。
- 两种写入者均保留原字节，只补必要换行并增加一条紧凑单行 JSON 完整版本；Unicode 转义风格不要求相同。没有真实文件格式转换、批量迁移或历史删除。

## 当前版本、冲突与写入模型

- **单文件按物理顺序取最后版本**，不以墙上时钟、文件名推断新旧。
- 同一 ID 跨文件且各文件最后记录规范化后一致，允许读取；不一致报 `MEMORY_CONFLICT`。**跨文件更新一律拒绝**，包括相同副本/no-op，不自行选择权威文件。
- 历史为有序多重集合并集：累计前缀不膨胀，单个数组中的重复事件保留次数；不虚构缺失事件、不修复 legacy `old_value`、不按时间重排。
- 目标记录缺失 `history` 视为空数组；非数组报 `RECORD_SCHEMA`。get/history 检查该 ID 的所有版本历史，search/status 检查所有有效 ID；致命文件扫描错误不能被先前命中遮蔽。
- record/update 共用独占目录锁 `memory/.pi-write.lock`。已存在报 `WRITE_BUSY`，不等待/自动抢锁；读取不加锁。
- 实际写入使用同目录排他临时文件、短写重试、临时文件 fsync、替换前原字节检查、rename / `os.replace`。替换前可捕获失败保留原文件并清理临时文件。
- 已提交但锁清理失败返回原结果及 `warning:"WRITE_LOCK_CLEANUP_REQUIRED"`，不虚报写失败。剩余锁需检查；不可自动删锁重试。
- 不提供自动崩溃恢复、目录 fsync/掉电保证或跨文件事务；只协调采用该锁协议的写入者。全文件复制/扫描不代表可扩展数据库。原子替换改变 inode，未保证 ACL/owner/扩展属性保留。详见验证说明中的边界。

## 工具

### `memory_search`

| 参数 | 类型 | 说明 |
|---|---|---|
| `query` 或 `q` | string | 当前记录 JSON 文本的不区分大小写子串搜索；同时存在时 `query` 优先 |

返回 `{status:"ok",count,results}`。有效 ID 的旧物理版本不重复命中，`history` 不用于搜索，但返回记录带可用历史。无有效 ID 的 legacy 非事实记录仍按 reader 结果搜索，不会自动改造成事实。空白查询返回空结果；类型错误返回 `{status:"error",message}`。

Node 直接函数另外支持字符串；Python 使用字符串/命名参数。不是语义检索；不保证不同语言的数字格式/字符串转义等所有序列化细节产生相同搜索命中。

### `memory_get`

| 参数 | 类型 | 说明 |
|---|---|---|
| `fact_id` | 非空 string | 精确 ID |

命中 `{status:"ok",fact}`，`fact` 为当前版本及合并历史；未命中 `{status:"not_found",fact_id}`。全库完成扫描后选择版本，遇到冲突/致命读取错误不返回误导的旧值。

### `memory_record`

向 `memory/facts.jsonl` 增加新事实版本。

| 参数 | 类型 | 默认 | 说明 |
|---|---|---|---|
| `fact_id` | 非空 string | 必填 | 事实 ID |
| `entity_id` | 非空 string | 必填 | 实体 ID |
| `name` | 非空 string | 必填 | 名称 |
| `value` | JSON 值 | 必填 | 遵守共享数值范围 |
| `applies_to` | string | `""` | 适用环境 |
| `source` | string | `"inference"` | 来源 |
| `unit` | string | `""` | 单位 |
| `current_status` | string | `"pending"` | legacy 状态 |

内部补充 `machine_id`、`first_recorded`、`last_verified`、`verification_result:null`、`history:[]`。只读已有 Machine ID，缺失用 `unknown`；不生成标识或采集硬件序列号。

锁内完成候选文件预检；重复 ID 返回 `{status:"duplicate",fact_id}`，不修改数据文件；不重复时增加一个版本并返回 `{status:"ok",fact_id}`。重复不能遮蔽后续致命文件扫描错误。record 不负责清理/选择已存在的冲突副本。

### `memory_update`

| 参数 | 类型 | 默认 | 说明 |
|---|---|---|---|
| `fact_id` | 非空 string | 必填 | 已有事实 ID |
| `new_value` | JSON 值 | 必填 | 新值 |
| `new_status` | string | `""` | 非空时更新 legacy 状态及 `last_verified` |

锁内完整预检后，根据单文件最后版本及已有累计历史，最多增加一个完整版本和一个事件：`old_value`、`new_value`、`timestamp`、`source:"memory_update"`。未知 legacy 字段保留，不重写旧版本。

返回：

- `{status:"ok",fact_id}`：实际更新；随后正常读取可得到新值。
- `{status:"unchanged",fact_id}`：JSON 值相同、无状态变化；不增历史/版本，数据文件字节和 inode 不变，但仍有扫描/加锁 IO。
- `{status:"not_found",fact_id}`：无此 ID。
- 多文件副本/检测到目标改变报 `MEMORY_CONFLICT`；无法安全扩展的 legacy 格式报 `RECORD_SCHEMA`；现有锁报 `WRITE_BUSY`。

对象键顺序不影响 no-op，布尔/数字不同，缺失 value 与 null 不同。旧值缺失时，新事件以 null 表示旧值未知；不会补写历史事实。状态单独改变也是真实更新。本实现不是 exactly-once 请求协议或跨文件事务。

### `memory_history`

参数 `{fact_id:<非空字符串>}`。命中 `{status:"ok",fact_id,history}`，未命中 `{status:"not_found"}`。

返回所有可用版本中已有历史的聚合视图，规则如上；不是原始记录文件导出，不保证能补出历史写入者从未保存的事件。

### `environment_check`

无参数，返回 `{status:"ok",machine_id,hostname,os,arch}`。平台字段随环境变化；不采集 MAC/硬件序列号，不创建 Machine ID。

### `model_profile`

参数 `{model_key:<非空字符串>}`，读取 `models/assets.jsonl`。命中 `{status:"ok",model}`，否则 `{status:"not_found",model_key}`。

### `memory_sync`

无参数。**不触发同步、不执行脚本、不产生网络访问**，仅保留兼容占位返回：

`{status:"ok",command:"scripts\\sync.ps1"}`

command 不是执行记录或授权。历史脚本尚未完成安全重审，禁止自动运行。

### `memory_status`

无参数，返回 `{status:"ok",machine_id,facts_count,models_count,data_dir}`。

`facts_count` 是递归全库中**有效非空字符串 fact_id 的唯一数**，不再是 `facts.jsonl` 的物理版本数；冲突报错而非猜测数量。`models_count` 仍为 `models/assets.jsonl` 的 reader 记录数；相应文件缺失/无效会报错，不伪装成零。默认工具可能返回可信本地路径，不能未经裁剪直接作为真实数据 HTTP API。

## CLI、假数据演示与验证

CLI：

```text
node mcp/server.mjs <tool> '<arguments JSON>'
<已确认的 Python 可执行文件> -B mcp/server.py <tool> '<arguments JSON>'
```

不传 arguments 默认为 `{}`。输出工具结果；无效参数/未知方法退出 1，致命异常也非零退出。CLI 使用默认存储，**不要拿真实目录试写**。

可安全体验的独立示例：

```sh
node demo/server.mjs
```

打开临时服务即可用三个预置假数据选项验证“记录 → 更新 → 重新读取 → 历史 → no-op”。页面下方还可运行只读检查，或选择正常、跨文件冲突、写入锁、UTF-8 错误、旧数组格式五种固定样本；样本不修改上面的会话记忆。服务只创建隔离临时存储，不接收自由文本/任意工具/真实存储路径；并非正式管理界面、部署或云端服务。

独立的 Node 只读验证入口（**不在九工具注册表内**）：

```sh
node scripts/check_memory.mjs --example healthy
node scripts/check_memory.mjs --example conflict
```

`--example` 只创建/清理自己的合成临时目录；`mcp/inspect.mjs` 中的检查器只读取。返回 `clear` / `attention` / `blocked` / `incomplete`，未知总数为 `null`，不返回记忆内容、ID、文件名、路径或异常消息；不加写锁、不修复、不删锁、不转换格式、不上传。`clear` 退出 0，其余报告状态退出 1，参数错误退出 2；不传参数不会读取默认 `data/`。

可信本地调用 `inspectMemory({dataDir, maxFiles?, maxBytes?})` 和 CLI 的 `--data-dir` 均需显式绝对数据根目录，不是可由工具/HTTP 请求选择的根目录。仅检查其中 `memory/`，不读取 Machine ID/模型；本轮仅在合成目录验证，未对真实存储执行。默认 1000 文件/16 MiB 观察预算**不是硬资源安全界限**；检查无一致性快照、写入许可或内容真实性认证，可能只报告首个当前视图错误。没有 Python 检查器或自动恢复功能，详细语义/限制见 [只读检查说明](../docs/verification/PI_0_2_UPDATE_INTEGRITY.md#41-只读检查的契约与边界)。

标准库验证入口：

```sh
# 默认不探测、不启动 Python
node scripts/verify_pi02.mjs

# 本轮已验证的 Arena Linux 命令；不是 Windows 运行时声明
node scripts/verify_pi02.mjs --python /usr/bin/python3 --report docs/verification/pi02-validation.json
```

只复制白名单源码/合成 fixture 到临时目录，不复制仓库数据，结束后清理。工作站仍须遵守 `AGENTS.md` 的运行时确认限制。`verify_pi01.mjs` 和 pi01 报告保留作历史基线；新代码应使用 PI-0.2 入口和新指纹。

2026-11-17，Arena Linux x64，Node v22.22.3 / Python 3.11.2：

- Node：reader 86 条 fixture；V2 97 条断言；安全 29、更新 36、只读检查 30、演示 HTTP 12 个测试；全通过、正式 skip 0。
- Python 自动发现 109 个方法：reader 1（含 86 subTest）+ V2 57 + 安全 30 + 更新 17（含 18 共享更新 subTest）+ 跨运行时 4；全通过、正式 skip 0。两语言读写实现本次未改动，完整入口已连同新增检查组重跑。
- 16 个共享请求用例包含在安全回归；11 类故意失败、2 项模拟 skip 的 runner 对照另列，不混入产品通过数。Node-only 六组与 7 项对照也实际通过，未启动 Python。
- 可选本地 Chromium 15 个页面流程检查通过，含故障样本和检查结果失效；依赖不加入项目，准确窗口、输入指纹、命令和限制见 [PI-0.2 报告](../docs/verification/PI_0_2_UPDATE_INTEGRITY.md)。用户已确认上一版假数据体验无功能问题，不等于本轮新增入口、Windows、外部预览链或整个产品已验收。
- 未改真实数据，未做 Windows、完整 MCP/Cline、自动崩溃恢复、掉电持久化或云端验收。

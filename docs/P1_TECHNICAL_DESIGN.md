# P1 技术设计说明（Yuandai Agent Runtime v0.1）

> 本文档对应 docs/DEVELOPMENT_ROADMAP.md 的 P1 阶段实施结果，
> 并回答 docs/DECISIONS_AND_OPEN_QUESTIONS.md 中部分待研究问题（标注【已决策】）。

## 1. 技术选型【已决策】

| 项目 | 选择 | 理由 |
|---|---|---|
| 语言 | **Python 3.10+**（本机 3.14） | AI 生态最全；用户机器已装 |
| HTTP | `httpx` | 现代、同步即可（P1 不需要异步） |
| CLI | `rich` + 原生 `input()` | 轻量，无重型终端框架依赖 |
| 模型接口 | **OpenAI Chat Completions 兼容** | 一个客户端覆盖 DeepSeek / OpenAI / 通义 / Moonshot / Ollama / vLLM，实现"模型无关"（已确认方向 #5） |
| 状态/记忆存储 | **JSONL 文件**（`data/memory/`） | P1 零依赖、可审查、可手工编辑；`MemoryService` 协议已抽象，P3 可整体替换为 ALAXEE Personal Intelligence |
| 配置 | `config.yaml` + 环境变量或本机 `.env`（API Key） | Key 不提交；环境变量优先于 `.env` |
| 测试 | `pytest` + `MockLLM` | 不花 token 验证循环逻辑 |

**不预设的部分**（保持后续可换）：向量数据库、沙箱、形象 —— 均未引入。（MCP 与语音对话已在后续加入，见 README 第 9 节与 PROJECT_STATE。）

## 2. 代码结构

```
yuandai/
  config.py    配置加载（网页保存的 data/settings.local.yaml > config.yaml；Key：环境变量 > .env）
  server.py    网页界面后端（FastAPI，仅本机访问）；webui/ 为页面（原生 HTML/CSS/JS）
  providers.py 常见模型服务预设（仅用于一键填地址，任何 OpenAI 兼容接口都可自定义）
  models.py    模型适配层
               OpenAICompatibleClient — 任何 OpenAI 兼容端点
               MockLLM                — 测试用脚本回放
  tools.py     工具注册表 ToolRegistry
               read_file / write_file / list_files / search_files
               run_command / web_search / web_fetch
  memory.py    MemoryService 协议 + FileMemoryService（P1 实现）
               Memory 数据结构（内容/标签/来源/时间戳/id）
  skills.py    技能：Agent Skills 格式（SKILL.md），渐进加载；load_skill / read_skill_file / save_skill
  mcp_client.py 外部服务：MCP 客户端（官方 SDK 2.x），data/mcp.json，后台保持连接
  extensions.py 把技能和 MCP 挂到 Agent（系统提示 + 工具注册表）
  agent.py     Agent 核心循环（P1 主体）
  cli.py       命令行交互入口（python -m yuandai）
tests/
  test_p1.py / test_server.py / test_extensions.py  单元/集成测试（共 45 项）
  fixtures/mcp_demo_server.py  测试用的最小 MCP 服务
config.yaml    运行配置（模型、预算、权限、搜索）
```

## 3. Agent 循环设计（对应"动态工作流"方向）

```
用户输入
  │
  ├─ 长期记忆：放进系统提示（放得下全放，放不下按相关程度挑；见 docs/MEMORY.md）
  │
  ├─ 组装 messages：system 人格 + 最近 12 轮会话 + 当前输入
  │
  └─ 循环（最多 max_steps 次模型调用）：
       模型响应
       ├─ 有 tool_calls → 记录思考 → 逐个执行工具
       │    工具结果（含错误）以 role=tool 回传 → 下一轮
       └─ 无 tool_calls → 最终回答，结束
```

关键设计决策：

1. **动态而非固定流程**：每轮由模型基于观察决定"调哪个工具 / 换路线 / 直接回答"，
   代码里没有任何"必须走五步"的硬流程（对应 COGNITION_AND_WORKFLOW.md 的自适应工作流）。
2. **工具失败回传给模型**：工具异常不崩溃，错误文本作为观察回传，由模型决定恢复策略
   （换参数 / 换工具 / 如实告知用户）。
3. **运行预算**：max_steps（模型调用次数）、tool_output_limit（结果截断）、
   tool_timeout（命令超时）三重护栏，防止无限循环烧 token【已决策：P1 用固定上限，
   动态预算 P4 再做】。
4. **证据优先**：system prompt 要求结论可追溯到工具结果/来源；回答"完成"前
   要求用工具验证产物（写文件后回读等）。
5. **上下文管理**：会话只保留最近 12 轮；工具输出超限截断 —— 两个最常见的
   "上下文塞爆"死因在 P1 就被堵住。
6. **权限最小化**：文件工具（读、写、列目录、搜索）路径解析（含符号链接）后必须落在
   working_dir 内；读和写可分别用 `allow_read_outside_root` / `allow_write_outside_root`
   放开，默认都关；shell 默认关闭（`allow_shell: false`）。

## 4. 记忆设计（P1 → P3 的桥）

```
MemoryService（协议）
  ├─ FileMemoryService   ← P1 实现：JSONL + 关键词 bigram 检索
  └─ ALAXEE Memory API   ← P3 实现：同一接口，Agent 代码零改动
```

- 记忆条目 = 内容 + 标签 + 来源（user_stated / agent_inferred / system；旧文件里的 user_confirmed 读取时按 user_stated 处理）+ 时间戳 + id。
- **写入走"提案-确认"**：CLI `/remember` 由用户明确触发；P2+ 由模型提出、用户确认。
- **检索**：中文二元组 + 英文整词切分 → 关键词重叠打分；2026-11-22 起记忆不多时全部放进系统提示，只在放不下时用它挑选。写入：对话工具 remember / correct_memory + 对话后自动整理，见 docs/MEMORY.md。
- **对话日志** `chat_history.jsonl` 全量留存，为 P3 的记忆挖掘留原始数据。
- 每条记忆可 `/forget <id> [原因]` 否定：不删除，原文与经过（`status`、`events`）保留，只是不再作为依据；`/restore <id>` 撤回否定 —— 满足"可撤回、可追溯"，与 PI“什么都不删”一致。

## 5. 工具集（P1 的 7 个工具）

| 工具 | 能力 | 权限 |
|---|---|---|
| read_file | 读文件（带行号） | 工作区内（含符号链接检查；`allow_read_outside_root` 可放开） |
| write_file | 写/覆盖文件 | 工作区内 |
| list_files | 目录树 | 工作区内 |
| search_files | 全文搜索 | 工作区内 |
| run_command | 系统命令（Windows 由 cmd、Linux/macOS 由 sh 执行） | 默认关闭（`allow_shell`） |
| web_search | DuckDuckGo（默认）/ Tavily | 网络 |
| web_fetch | 抓网页正文 | 网络 |

新工具 = 一个函数 + 一段 JSON Schema + 一次 `_add()`，注册表模式。

### 5.1 技能与外部服务（2026-11-22 新增）

| 机制 | 格式 / 实现 | 给模型的形式 |
|---|---|---|
| 技能 | 开放的 Agent Skills 格式：`skills/`、`data/skills/` 下的文件夹 + `SKILL.md`（YAML 头 `name`、`description`） | 系统提示只列名字和描述；`load_skill` 读全文，`read_skill_file` 读附带文件（限技能目录内）；`save_skill` 新建技能，状态“待确认”，用户启用才生效 |
| 外部服务 | MCP（官方 Python SDK 2.x），`data/mcp.json`，`mcpServers` 格式与 Claude Desktop 通用；stdio / Streamable HTTP / SSE | 每个 MCP 工具注册为 `服务名__工具名`（按函数名规则清洗，≤64 字符），参数直接用其 JSON Schema |

- `ToolRegistry.add_provider()`：动态工具来源，每次取工具列表时调用，MCP 重连后自动更新。
- MCP 连接在独立线程的 asyncio 循环里常驻，Agent 同步调用；切换模型、修改设置时连接保留。
- 失败隔离：某个服务连不上只影响它自己，原因显示在“Skills / MCP”页；服务 stderr 写入 `data/logs/`。
- 选型理由（按“效果优先”）：Agent Skills 与 MCP 是目前跨厂商通用的开放标准，生态里现成的技能和服务最多，且都与模型无关；没有更好的替代方案。

### 5.2 任务可靠性（2026-11-22 新增，P4 的第一部分）

| 部分 | 实现 |
|---|---|
| 任务与事件（`tasks.py`） | 每条请求（以及每次“继续”）属于一个任务，编号形如 `t20261122-135755-ab12cd`。事件只追加、带连续序号，写入 `data/tasks/<编号>/events.jsonl`，每条写完立即落盘；格式 `yuandai.task_event/0.1`：`event_id`（= 任务编号:序号，稳定、可去重）、`task_id`、`session_id`、`seq`、`ts`、`type`、`actor`、`data`，按《集成契约》§3.1 的最低字段设计。事件里不存密钥（字段名像密钥的整体替换，`sk-…`/`Bearer …` 打码），长参数截短（完整内容在检查点里）。`check_sequence()` 检查缺号、重复、乱序；写到一半的最后一行（断电）读取时跳过 |
| 检查点 | 每次模型回复和每个工具结果之后，原子替换 `checkpoint.json`（完整消息列表）。`meta.json` 存任务概况（状态、计数、检查结论），列表页只读它 |
| 状态与继续 | 状态：进行中 / 已完成 / 出错 / 已停止 / 步数用完 / 被中断。后四种可以 `Agent.resume()`：从检查点恢复完整上下文继续，不从头再来。启动时 `TaskStore.recover()` 把其他进程留下的“进行中”标记为“被中断” |
| 中断时结果不明的调用 | 只可能是最后一条带 `tool_calls` 的消息。只读工具（`Tool.read_only=True`：读文件、列目录、搜索、联网搜索/抓取、读 Skill；MCP 工具仅在服务声明 `readOnlyHint` 时）直接重做；其他工具不重做，回传“【结果不明】先检查再决定”，记 `tool.unknown_outcome` 事件。对应契约“不得重复执行原任务动作”的要求 |
| 完成检查（`verify.py`） | 用过工具的任务给出回答后：①客观核对（不花钱）：每个写过的文件现在是否存在、内容是否等于写入内容（之后有其他可能改文件的操作则标注“未核对”）；失败的工具调用之后有没有成功重试；结果不明的调用。②检查员（`verify: auto`，默认开）：同一个模型、单独的提示词、不带对话上下文，只看“用户要求 + 工具记录 + 客观核对 + 最终回答”，输出 `pass/fail/unsure` 的 JSON。客观核对不通过时结论一定是 fail（检查员说通过也不行）。检查员调用失败 → unsure，不影响回答 |
| 自我修正 | 结论 fail 且还有修正次数（`budget.repair_rounds`，默认 1）：把问题作为一条用户消息交还远黛继续做，再检查一次；修正次数用完就如实显示“检查发现问题”。 |
| 能力评估（`evals.py` + `evals/daily_tasks.yaml`） | 15 个固定日常任务，覆盖简单问答、读取资料、写文件、数据处理、多步骤、错误恢复、诚实边界、安全边界、长期记忆、模糊需求。每个任务在临时文件夹里运行，关闭命令执行、不接 MCP；只用程序可判定的检查（回答包含、文件内容/顺序、文件未改动、运行检查代码等）。报告存 `data/evals/`，记录模型、远黛版本指纹（提示词哈希）、任务集版本、检查员与客观结果不一致的次数。测试里每个任务都有一份“标准做法”必须全部通过、“什么都不做”必须基本全部不通过，证明检查项本身写对了 |
| 模型调用出错（2026-11-22 补充） | 用户第一次真实评估得到 0/15：每个任务都是“任务出错”，说明模型根本没调通，而不是远黛做不好。处理：①`models.py` 对 408/409/425/429/5xx 和网络错误自动重试 3 次（等 2、5、12 秒；有 `Retry-After` 按它，最长 30 秒），400/401/403/404 不重试；②`explain_error` 把常见错误翻译成原因 + 处理办法（限流/Key/模型名/不支持工具调用/连不上），附原始信息；③评估开始前用同样的设置和工具定义调用一次模型，不通就不开始、不存报告，醒目显示原因；④连续 2 个任务都是模型调用出错就停下；⑤这类结果标为“模型调用出错”并单独计数，不算作远黛能力不行 |
| 免费额度限流（2026-11-22 第二轮） | 用户第二次评估（AgnesAI 免费额度）：部分任务 429、速度慢、每次结果不同。处理：①同一个模型（地址+模型名+Key）共用调用节奏 `Pacer`：被 429 后两次调用至少间隔 2→4→8…最长 20 秒，成功后逐步缩短，对话和评估都生效；②评估用更耐心的重试（等 5/15/30/60/60 秒，`Retry-After` 最长按 120 秒），进度里显示“被限流，等 N 秒后第 k 次重试”；③第一遍结束后把模型出错的任务补做一次；④成绩 = 通过数 / 有效任务数（模型出错的不算进分母），`summary.valid`；⑤没通过的任务显示远黛的原话（最多 300 字）；回答为空时写明“模型没有返回文字”；去掉回答前的 `<think>…</think>`；⑥任务集 version 2：honest-missing 多认几种“文件不存在”的说法 |
| 界面 | 对话里显示“已检查：通过/发现问题/无法确认”；停止、出错、步数用完后有“继续这个任务”按钮；左侧“任务”页列出任务、过程记录和“继续”，并有“能力评估”按钮和历史成绩；设置里可以关掉检查员。命令行：`/tasks`、`/resume`、`/evals` |

**选型说明（效果优先）**：本地 JSONL + 原子替换的检查点是“断电不丢、可恢复”的最直接实现，不引入数据库；LangGraph 等框架的检查点能力类似，但会把整个 Agent 循环绑到框架上，目前没有效果上的收益。检查员用同一个模型是因为模型无关、零额外配置；独立性不如换一个模型，这一点已在评估报告里用“检查员与客观结果不一致次数”度量，以后可以加“检查模型”设置。

**未做（需要 PI 侧接口）**：持久 Outbox 与 PI 摄取/幂等回执（契约 §3.1 第 3–5 步）。本地事件格式已按契约准备，PI 提供摄取接口后由 Outbox 原样发送。任务记录目前不自动清理（保留期限按契约 §2.1 由 PI 治理，尚未确定）。

## 6. 已知限制与下一步

| 限制 | 计划 |
|---|---|
| 记忆检索是关键词匹配，语义相似度弱 | P3 换向量检索 + ALAXEE 接入 |
| 任务事件只存在本机，还没有发给 PI（无 Outbox） | P3：PI 提供摄取接口后接入 |
| 检查员与执行者是同一个模型 | 用评估报告里的不一致次数衡量，必要时加“检查模型”设置 |
| 会话上下文靠滑动窗口，长对话会丢早期信息 | P3：摘要压缩 |
| CLI 交互，无 GUI / 语音 | P6 |
| web_search 用 DuckDuckGo HTML 接口，稳定性一般 | 可用 Tavily（填 key）或 P2 换接口 |

**P2 首要任务**：用真实模型跑评估任务集得到基线成绩；在此基础上做任务分类
（简单问答/信息查证/多步任务/产物生成）→ 不同分支的提示词与验证标准，每次改动用评估集对比。

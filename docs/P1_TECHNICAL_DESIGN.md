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

**不预设的部分**（保持后续可换）：向量数据库、MCP、沙箱、语音、形象 —— 均未引入。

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
  ├─ 记忆检索：关键词匹配长期记忆 → 注入本轮 user 消息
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
- **检索**：中文二元组 + 英文整词切分 → 关键词重叠打分（P1 够用；P3 换向量检索）。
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

## 6. 已知限制与下一步

| 限制 | 计划 |
|---|---|
| 记忆检索是关键词匹配，语义相似度弱 | P3 换向量检索 + ALAXEE 接入 |
| 无任务持久化，中断后不能恢复 | P4：执行轨迹落盘 + 恢复 |
| 无独立评估器，"完成"仍依赖模型自检 + 工具验证 | P4 |
| 会话上下文靠滑动窗口，长对话会丢早期信息 | P3：摘要压缩 |
| CLI 交互，无 GUI / 语音 | P6 |
| web_search 用 DuckDuckGo HTML 接口，稳定性一般 | 可用 Tavily（填 key）或 P2 换接口 |

**P2 首要任务**：任务分类（简单问答/信息查证/多步任务/产物生成）→ 不同分支
的提示词与验证标准；并把 P1 评估任务集（10-20 个真实日常任务）跑起来记录成功率。

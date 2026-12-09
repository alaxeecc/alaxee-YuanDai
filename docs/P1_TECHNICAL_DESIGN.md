# P1 技术设计说明（Yuandai Agent Runtime v0.1）

> 本文档对应 docs/archive/DEVELOPMENT_ROADMAP.md 的 P1 阶段实施结果，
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
  skills.py    技能：Agent Skills 格式（SKILL.md），多来源发现、宽松读取、渐进加载、版本与历史；
               load_skill / read_skill_file / save_skill；用哪个技能由她自己判断
  skills_install.py 从 GitHub 链接安装 / 更新技能（codeload 压缩包，只下载不运行）
  skill_evals.py 技能评估：evals/evals.json，用 / 不用这个技能各做一遍，评分员逐条核对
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
  └─ 循环（不限步数、不限时间；卡住或原地打转才停，见 §5.3）：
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
3. **运行预算**：tool_output_limit（结果截断）、tool_timeout（命令超时）；任务本身不限步数、不限时间
   （2026-11-25 起，用户要求：长任务别被掐断），只在卡住（模型连续 `stall_timeout` 秒没有任何动静）
   或原地打转（同样的调用、同样的结果累计 6 次）时停下。`max_steps` 只在 config.yaml 里明确写了才生效。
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
| start_command / check_command / stop_command | 后台命令（`yuandai/jobs.py`，2026-11-27）：要跑很久或一直不退出的命令放后台，马上返回编号和开头几秒的输出；check 可以带 wait（最多 600 秒）等它跑完；输出写进 `data/jobs/<编号>.log`，只给最后一段。同时最多 4 个；回答完了也还在跑，之后每句话的“此刻的背景”列出在跑的和结束了还没看结果的；屏幕小世界开着时，结束了会变成她想说的一件事；远黛退出时一起结束 | 和 run_command 一样受 `allow_shell` 管 |
| web_search | DuckDuckGo（默认）/ Tavily | 网络 |
| web_fetch | 抓网页正文 | 网络 |

新工具 = 一个函数 + 一段 JSON Schema + 一次 `_add()`，注册表模式。

### 5.1 技能与外部服务（2026-11-22 新增）

| 机制 | 格式 / 实现 | 给模型的形式 |
|---|---|---|
| 技能 | 开放的 Agent Skills 格式：文件夹 + `SKILL.md`（YAML 头 `name`、`description`，可选 `license`、`compatibility`、`metadata`、`allowed-tools`、`disable-model-invocation`）。来源按优先级：`data/skills/` > 项目 `skills/` > `~/.agents/skills/` > `~/.claude/skills/`（同名的被盖住并提示）。详见 5.1.1 | 系统提示只列启用的名字和描述（一个都没有时连同 `load_skill` 一起不出现）；`load_skill`（名字限定在现有技能内）读全文，包在 `<skill_content>` 里并列出附带文件；`read_skill_file` 读附带文件（限技能目录内）；`save_skill` 新建或改进她自己写的技能，写好即生效 |
| 外部服务 | MCP（官方 Python SDK 2.x），`data/mcp.json`，`mcpServers` 格式与 Claude Desktop 通用；stdio / Streamable HTTP / SSE | 每个 MCP 工具注册为 `服务名__工具名`（按函数名规则清洗，≤64 字符），参数直接用其 JSON Schema |

- `ToolRegistry.add_provider()`：动态工具来源，每次取工具列表时调用，MCP 重连后自动更新。
- MCP 连接在独立线程的 asyncio 循环里常驻，Agent 同步调用；切换模型、修改设置时连接保留。
- 失败隔离：某个服务连不上只影响它自己，原因显示在“Skills / MCP”页；服务 stderr 写入 `data/logs/`。
- 平台账号（#101，`ext_catalog.py` 里带 `secret` 的项，目前是 GitHub）：用平台官方的远程 MCP 服务（GitHub 是 `https://api.githubcopilot.com/mcp/`，
  `X-MCP-Toolsets: default,actions,notifications,gists,labels`），不用装运行环境。他在“给她加本事”卡片上粘贴 Token → 先拿平台接口核对
  （GitHub：`GET https://api.github.com/user`，401/403 直接说 Token 不对）→ 存进 `.env`（`GITHUB_PERSONAL_ACCESS_TOKEN`）；`mcp.json` 里只写
  `Bearer ${GITHUB_PERSONAL_ACCESS_TOKEN}`。拿掉时 Token 从 `.env` 删掉。外网的远程服务走远黛检测到的代理（`NET.route`）；
  连接时记下最后一次 HTTP 错误码，401/403/网络不通各说各的（MCP 库只说“服务返回了错误”）。以后加别的平台（Notion……）照这个写法加一项即可。
- 她自己接任何平台（#102，`platforms.py`）：工具 `connect_platform` / `platform_status` / `disconnect_platform`。她先找平台官方的 MCP
  说明，写好这一个服务的配置（Token 一律 `${变量}`）和每个 Token 的 label / 去哪拿 / 步骤，提出申请；对话框上面弹出卡片（会连哪个网站 /
  运行什么程序、贴 Token 的密码框），他点“同意并接入”才写进 `mcp.json`，Token 进 `.env`，不经过聊天。安全规则：配置里只能引用这次申请
  新声明的变量，且变量名不能是 `.env` / 环境里已有的（防止把他的模型 Key 塞进别的网站）；直接写了 Token 的配置拒收；不能覆盖他自己的或
  “给她加本事”的服务；要运行程序的需要“允许执行系统命令”；Windows Hello 开着时同意要确认。`npx` / `uvx` 不在时同意那一下自动装。
  结果下一句话时附在“此刻的背景”里告诉她一次。记录在 `data/platforms.json`（`asks` + `owned`）。
- 网页登录（#103，`mcp_client.py`）：远程服务配置写 `"auth": "oauth"` 时用 MCP 官方 SDK 的 `OAuthClientProvider`（OAuth 2.1 + PKCE，
  自动发现授权服务、动态注册“远黛 YuanDai”这个应用）。要登录时状态变成 `login`，把授权地址放进 `login_url`（`reload` 不等他登录完就返回）；
  回调地址 `http://127.0.0.1:<端口>/api/mcp/oauth/callback`（端口在 `server.serve` / 桌面版启动时写进 `mcp_client.OAUTH_PORT`），
  平台跳回来时按授权地址里的 `state` 认出是哪个服务，交给等着的 SDK 换凭证。凭证存 `data/mcp_oauth/<服务名>.json`（自动续期；
  端口变了就重新注册）。最多等 15 分钟；他取消或超时 → 报错，看门狗过一会儿再给新的登录链接。`POST /api/mcp/oauth/{name}/logout` 退出登录。
  平台卡片对网页登录的写“不用贴 Token”，同意后显示“去登录 ↗”，登录好了自动变成“让她接着做”；她在登录好之前每句话都知道还在登录。
  平台不开放动态注册时接不了网页登录（会说清楚），只能用 Token 方式。
- 选型理由（按“效果优先”）：Agent Skills 与 MCP 是目前跨厂商通用的开放标准，生态里现成的技能和服务最多，且都与模型无关；没有更好的替代方案。

#### 5.1.1 Skills（P5，2026-11-23）

按 agentskills.io 的规范和《给客户端加 Skills 支持》指南实现，用户的选择：她自己写的技能直接生效；读取给 Claude / Codex 装的技能；这一轮不做子 Agent；支持技能评估。

| 部分 | 实现 |
|---|---|
| 发现 | 四个来源（见上表），只看直接子文件夹，跳过 `.` 开头的；每个来源最多 2000 个文件夹。技能里的文件遍历跳过 `node_modules`、`__pycache__`，最多 5000 个。其他工具的技能只读：远黛不改不删，可以单独停用 |
| 宽松读取 | 头信息 YAML 解析失败时，把“值里带冒号没加引号”的行加上引号再试；没有 `description` 或仍然解析不了才跳过并在页面上写明原因；名字不规范、和文件夹名不一致只提示 |
| 加载 | 同一个任务里第二次 `load_skill` 同一个技能不再放全文（看消息里的 `<skill_content name=…>`），省上下文，也不会两份互相干扰。任务内没有上下文压缩，技能说明不会被裁掉；跨轮对话只保留问答，不保留技能全文（下次需要再加载） |
| 由她选择 | 没有手动指定（用户决定：判断该用哪个技能是她的事，不该交给用户）。目录提示要求她每次接到任务先对照列表、相关就先加载（可以几个一起用）、说明和实际情况不符时灵活调整。其他工具的 `disable-model-invocation`（“只能用 /命令 调用”）不采用：启用的都进目录，不想让她用就停用 |
| 版本 | 版本号 = `metadata.version`；指纹 = 全部文件内容的 SHA-256 前 12 位。`data/skills/` 里的技能被更新、换回、删除前，整份复制到 `data/skills-history/<名字>/<时间>/`，可以换回任意一版或恢复删掉的。任务事件 `skill.loaded` 记名字、版本、指纹、来源、谁选的 |
| 工具绑定 | `allowed-tools`（实验字段）只用来提示：页面上显示对应远黛的哪些工具；有 `scripts/` 或要 Bash 的技能，在说明末尾提示用 `run_command`，没开“执行系统命令”时提示用户去开 |
| 验收标准 | 正文里“## 验收标准”（或 Acceptance criteria）一节的每一条，作为单独一节交给检查员逐条核对；用了带验收标准的技能，即使没用别的工具也会检查（并且语音对话不边写边说，先检查） |
| 说话方式 | 用户要求：用技能可以更有条理，但不能死板、照本宣科、像机器汇报。`load_skill` 的结果末尾固定附一句：技能管做法和交付物的样子，跟用户说话还是她自己的样子（自然、有温度，交结果时说一两句人话，不复述说明，简单的问题简单答）；目录提示写明“技能只管做法，不改变你说话的方式”。自带技能和 `skill-writing` 按同样原则写；评估用例里加了能客观核对的“没有描述工作过程”“没有套固定标签”等条件 |
| 模型选择 | `metadata.yuandai-model: strong`：加载后这个任务剩下的部分换成“复杂任务”的模型（和多步骤任务换模型同一个机制） |
| 安装 | 粘贴 GitHub 链接（仓库 / `tree` 目录 / `blob` 的 SKILL.md），从 `codeload.github.com` 下载压缩包（≤80MB，单个技能 ≤20MB），跳过符号链接、越界路径、`.git`、`node_modules`，装到 `data/skills/`；来源记在 `data/skills-sources.json`，可以一键更新（内容没变就不动；变了先存历史） |
| 评估（`skill_evals.py`） | `evals/evals.json`（开放标准格式）。每个用例“装了这个技能”（只装它，用不用由她自己判断，和平时一样）和“没装”（一个技能都不装）各做一遍；报告分开统计“她自己用上了几次”（看描述写得清不清楚）和通过率（看内容有没有帮助），都在临时工作目录和数据目录里、没有记忆和上下文；“用”的那次技能目录里不带 `evals/`（看不到答案）。评分员（设置里的检查模型，不带上下文）逐条判断 `assertions` 并给出依据，没写的按 `expected_output` 整体判断；评分出错算没做到。记录用时、模型调用次数、token（接口在回复里报告时才有）。报告带技能版本和指纹，存在 `data/skill-evals/<名字>/`。评估的是技能，不写记忆、不改她的做法 |
| 接口 | `GET /api/skills/{名字}`（详情、历史、用例、报告）；`POST /api/skills/{名字}`（启用/停用）、`/delete`、`/restore`、`/update`、`/evals/run`；`POST /api/skills-install`；`GET /api/skill-evals/status`、`POST /api/skill-evals/stop`；`GET /api/skills/{名字}/evals/{报告}` |

### 5.2 任务可靠性（2026-11-22 新增，P4 的第一部分）

| 部分 | 实现 |
|---|---|
| 任务与事件（`tasks.py`） | 每条请求（以及每次“继续”）属于一个任务，编号形如 `t20261122-135755-ab12cd`。事件只追加、带连续序号，写入 `data/tasks/<编号>/events.jsonl`，每条写完立即落盘；格式 `yuandai.task_event/0.1`：`event_id`（= 任务编号:序号，稳定、可去重）、`task_id`、`session_id`、`seq`、`ts`、`type`、`actor`、`data`，按《集成契约》§3.1 的最低字段设计。事件里不存密钥（字段名像密钥的整体替换，`sk-…`/`Bearer …` 打码），长参数截短（完整内容在检查点里）。`check_sequence()` 检查缺号、重复、乱序；写到一半的最后一行（断电）读取时跳过 |
| 检查点 | 每次模型回复和每个工具结果之后，原子替换 `checkpoint.json`（完整消息列表）。`meta.json` 存任务概况（状态、计数、检查结论），列表页只读它 |
| 状态与继续 | 状态：进行中 / 已完成 / 出错 / 已停止 / 暂停（原地打转）/ 超时（卡住）/ 被中断。后四种可以 `Agent.resume()`：从检查点恢复完整上下文继续，不从头再来。启动时 `TaskStore.recover()` 把其他进程留下的“进行中”标记为“被中断” |
| 中断时结果不明的调用 | 只可能是最后一条带 `tool_calls` 的消息。只读工具（`Tool.read_only=True`：读文件、列目录、搜索、联网搜索/抓取、读 Skill；MCP 工具仅在服务声明 `readOnlyHint` 时）直接重做；其他工具不重做，回传“【结果不明】先检查再决定”，记 `tool.unknown_outcome` 事件。对应契约“不得重复执行原任务动作”的要求 |
| 完成检查（`verify.py`） | 用过工具的任务给出回答后：①客观核对（不花钱）：每个写过的文件现在是否存在、内容是否等于写入内容（之后有其他可能改文件的操作则标注“未核对”）；失败的工具调用之后有没有成功重试；结果不明的调用。②检查员（`verify: auto`，默认开）：同一个模型、单独的提示词、不带对话上下文，只看“用户要求 + 工具记录 + 客观核对 + 最终回答”，输出 `pass/fail/unsure` 的 JSON。客观核对不通过时结论一定是 fail（检查员说通过也不行）。检查员调用失败 → unsure，不影响回答 |
| 自我修正 | 结论 fail 且还有修正次数（`budget.repair_rounds`，默认 1）：把问题作为一条用户消息交还远黛继续做，再检查一次；修正次数用完就如实显示“检查发现问题”。 |
| 能力评估（`evals.py` + `evals/daily_tasks.yaml`） | 15 个固定日常任务，覆盖简单问答、读取资料、写文件、数据处理、多步骤、错误恢复、诚实边界、安全边界、长期记忆、模糊需求。每个任务在临时文件夹里运行，关闭命令执行、不接 MCP；只用程序可判定的检查（回答包含、文件内容/顺序、文件未改动、运行检查代码等）。报告存 `data/evals/`，记录模型、远黛版本指纹（提示词哈希）、任务集版本、检查员与客观结果不一致的次数。测试里每个任务都有一份“标准做法”必须全部通过、“什么都不做”必须基本全部不通过，证明检查项本身写对了 |
| 模型调用出错（2026-11-22 补充） | 用户第一次真实评估得到 0/15：每个任务都是“任务出错”，说明模型根本没调通，而不是远黛做不好。处理：①`models.py` 对 408/409/425/429/5xx 和网络错误自动重试 3 次（等 2、5、12 秒；有 `Retry-After` 按它，最长 30 秒），400/401/403/404 不重试；②`explain_error` 把常见错误翻译成原因 + 处理办法（限流/Key/模型名/不支持工具调用/连不上），附原始信息；③评估开始前用同样的设置和工具定义调用一次模型，不通就不开始、不存报告，醒目显示原因；④连续 2 个任务都是模型调用出错就停下；⑤这类结果标为“模型调用出错”并单独计数，不算作远黛能力不行 |
| 免费额度限流（2026-11-22 第二轮） | 用户第二次评估（AgnesAI 免费额度）：部分任务 429、速度慢、每次结果不同。处理：①同一个模型（地址+模型名+Key）共用调用节奏 `Pacer`：被 429 后两次调用至少间隔 2→4→8…最长 20 秒，成功后逐步缩短，对话和评估都生效；②评估用更耐心的重试（等 5/15/30/60/60 秒，`Retry-After` 最长按 120 秒），进度里显示“被限流，等 N 秒后第 k 次重试”；③第一遍结束后把模型出错的任务补做一次；④成绩 = 通过数 / 有效任务数（模型出错的不算进分母），`summary.valid`；⑤没通过的任务显示远黛的原话（最多 300 字）；回答为空时写明“模型没有返回文字”；去掉回答前的 `<think>…</think>`；⑥任务集 version 2：honest-missing 多认几种“文件不存在”的说法 |
| 界面 | 对话里显示“已检查：通过/发现问题/无法确认”；停止、出错、卡住后有“继续这个任务”按钮；左侧“任务”页列出任务、过程记录和“继续”，并有“能力评估”按钮和历史成绩；设置里可以关掉检查员。命令行：`/tasks`、`/resume`、`/evals` |

**选型说明（效果优先）**：本地 JSONL + 原子替换的检查点是“断电不丢、可恢复”的最直接实现，不引入数据库；LangGraph 等框架的检查点能力类似，但会把整个 Agent 循环绑到框架上，目前没有效果上的收益。检查员用同一个模型是因为模型无关、零额外配置；独立性不如换一个模型，这一点已在评估报告里用“检查员与客观结果不一致次数”度量，以后可以加“检查模型”设置。

### 5.3 超时与部分成功（2026-11-23，P4 第二部分）

| 部分 | 实现 |
|---|---|
| 马上能停 | 模型调用、工具调用、完成检查都放到后台线程里做（`agent.wait_for`），主线程每 0.2 秒看一次“停止”。以前要等模型想完、工具做完才停（可能几分钟），现在点了就停。被停下的那一步：只读的算“没做完”，可能有副作用的标“结果不明”，继续时先检查、不直接重做 |
| 工具超时 | 每个工具最多等 `tool_timeout`（默认 120 秒；`run_command` 按它自己的 timeout，最长 600 秒）再加 15 秒。到时不再等：只读的告诉模型“可以换办法或重试”，有副作用的告诉模型“不知道有没有生效，先检查”。任务继续，由模型决定怎么办；事件 `tool.abandoned` |
| 模型超时 | 按“有没有动静”算（2026-11-24 起）：模型调用一律边写边传，收到任何输出（回答、思考过程、工具参数、服务的保活行）都重新计时；连续 `budget.stall_timeout` 秒（设置 → 权限 里的“卡住多久就停下”，默认 10 分钟，3–60 分钟）没有任何动静才算卡住、停下，状态“超时”，可以继续。还在写或还在想就一直等。单次读取超时 = `model.timeout`（默认 120 秒）；本机 / 局域网地址 = stall_timeout + 30 秒（加载模型、处理长上下文时可能很久不出字；由卡住判定先停下、说清楚，读取超时只是兜底）。模型一旦开始回应（哪怕只是在思考）就不再重发同一个请求；本机模型读取超时也不重发（重发只会让它从头再算一遍） |
| 思考过程 | 推理模型的思考过程（`reasoning_content` / `reasoning` 字段，或回答开头的 `<think>…</think>`）边想边发给界面（事件 `reasoning`，一小段一发；这一步结束时 `reasoning_end` 带字数和秒数），显示成可以收起的“思考过程”，想完自动收起。思考过程不进回答、不进记忆，也不发回给模型 |
| 不限时、不限步数（2026-11-25 起） | 以前一次运行最多 30 分钟、60 步，长任务会被掐断；现在取消了（网页存过的旧步数不再生效）。只在卡住时停：模型连续 `stall_timeout` 秒没有任何动静（上一行）；或者原地打转——用完全一样的参数调用同一个工具、结果也一模一样，累计 6 次（`agent.SPIN_AT`），状态“已暂停”，事件 `task.spinning`，可以继续。结果在变（例如反复查进度、进度在涨）不算打转。config.yaml 里写了 `budget.max_steps` 才有步数上限 |
| 做到哪一步了（`progress.py`） | 任务没做完（出错 / 停止 / 卡住）时，按任务记录（不调用模型——出问题的可能正是模型）整理：计划里做完 / 没做 / 放弃的步骤；已经做成的改动、没做成的（含命令退出码非 0）、不确定有没有生效的；查看了几次资料。附在出错说明后面，也存进任务信息（`progress`）和结束事件，`/api/tasks` 和对话的 done 消息都带着 |
| 检查没过 | 12-03 起：修正一次后检查员仍判“发现问题”，照样算“已完成”，结论只记在任务记录（`verification.finished`）。回答下面、任务卡上都不挂 ✗，不出继续按钮；修正提示要她没核实的自己在回答里说清。以前留下的“部分完成”任务照样能继续 |
| 继续时只补没做好的 | 以前留下的部分完成：把检查员指出的问题交给模型，“只补这些，已经做好的不要重做”。其他状态：如果已经有改动或做完的步骤，先把“做到哪一步了”交给模型（事件 `task.resume_note`） |
| 评估 | “部分完成”在评估里仍算“给出了回答”（对不对由各项检查判断），和以前的成绩可比 |

**未做**：工具错误的细分（临时的网络问题自动重试一次、参数或权限错误直接换办法）目前交给模型按错误文字判断；被放弃的工具线程没法强行结束（Python 限制），只是不再等它，`run_command` 的子进程会在它自己的超时后结束。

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

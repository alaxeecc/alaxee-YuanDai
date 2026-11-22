# PROJECT_STATE

- **项目：** 远黛（Yuandai Agent），长期记忆模块 ALAXEE Personal Intelligence 位于 `memory/`（其状态见 [memory/PROJECT_STATE.md](memory/PROJECT_STATE.md)）。
- **最新检查点（2026-11-22）：仓库合并。** 按用户决定，远黛与 PI 合为一个仓库：外层是远黛，PI 整体移入 `memory/`，两边提交历史全部保留。
  - 远黛来源：用户本地 bundle（sha256 `99e5369a…2b4ddc`）。本地 `main` = GitHub `main` `c902c043889292e241a44d82948be07e68a01eda`；原 Draft PR #1 `research/core-cognitive-architecture` `ce5c579a5ca5a65e2ad1129668b9905cfd8c20f6` 与 Draft PR #2 `docs/yuandai-pi-integration-contract` `faac6b42bae6b7ae6e617b49c7960448293132ca` 的提交均已并入。唯一未推送内容是本地未提交的 `docs/PI_INVESTIGATION_REPORT.md`，已原样提交并加过时说明。
  - PI 来源：`main` 合并 PR #7 后的 `64c861424f7a024fcfb7d6105cbb0fb0005617b8`。
  - 远黛 × PI 契约只保留一份：`docs/architecture/YUANDAI_PI_INTEGRATION_CONTRACT.md`（两边原副本逐字节一致）。
  - 原远黛仓库 `alaxeecc/YuanDai` 及其两个 Draft PR 尚未归档或关闭，由用户在 GitHub 上处理；GitHub 仓库改名同样由用户完成。
- **技术方向（2026-11-22 讨论）：** 原则见 `AGENTS.md`“技术选型原则”（每层按效果选、不绑定硬件、能放云端的放云端）。按此原则的分层推荐：大脑与学习/自我优化用 Python（远黛现有代码继续沿用，不重写）；声音用 Python 实时语音框架与选定的语音模型；记忆沿用 PI（PostgreSQL 为核心）；设置界面、网页与手机入口用 TypeScript；身体（房间与人物）首选 Unreal Engine 5 + MetaHuman，风格（写实或风格化）、面部动画等跨硬件方案到形象阶段再定。各层之间用 JSON Schema 格式约定和实时连接通信。除“大脑用 Python”外，其余各层到对应阶段再逐项确认。
- **修复（2026-11-22）：用户反馈“模型一个都不显示、选不了”。** 原因：拉取更新后，之前的远黛黑色窗口没关，再次双击时启动器直接打开了还在运行的旧后台；旧后台读的是新网页文件，但返回旧格式（纯字符串）的模型列表，新网页取不到名字。已在沙箱用旧后台 + 新网页复现。修复：① 网页兼容两种格式；② `/api/ping` 返回程序版本，文件已更新但进程还是旧的时，网页顶部红色提示“关掉所有远黛窗口再重开”；③ 启动器只复用同一版本的远黛，新版本会自动让旧版本退出（`/api/shutdown`，需自定义请求头）；更早的版本没有这个功能，就换一个端口启动并提示关掉旧窗口。
  - 用户随后反馈“已经更新，网页仍提示旧版本”（多半是旧进程仍在运行或页面开着旧地址；未能在用户机器上确认具体原因）。进一步改进：① 更早的版本不响应 `/api/shutdown` 时，启动器按端口找到它的进程（Windows 用 `netstat -ano`，macOS/Linux 用 `lsof`/`ss`）直接结束，不再需要用户自己找窗口；② 网页提示里加“立即重启远黛”按钮：后台以退出码 75 退出，`launch.py` 重新检查依赖后在同一地址重启，页面自动刷新；③ 读文件时重试，避免偶发占用造成误报。沙箱验证：旧版 e622dba 在 8765 运行时，通过 launch.py 启动新版 → 旧进程被结束、新版占用 8765；修改文件后点“立即重启” → 同一地址重启、提示消失。**Windows 上的 netstat/taskkill 路径：未验证**（有解析测试）。
- **最新进展（2026-11-22）：技能 + 外部服务（MCP）。** 用户要求远黛能用 skills 和各种 API。两者都与模型无关，换模型不用重新设置：
  - 技能（`yuandai/skills.py`）：采用开放的 Agent Skills 格式（文件夹 + `SKILL.md`，YAML 头信息 `name`/`description`），为 Claude、Codex 写的技能大多可直接放入。扫描 `skills/`（随项目）和 `data/skills/`（用户自己的，同名优先）。渐进加载：系统提示里只放名字和描述，模型按需调用 `load_skill` 读全文、`read_skill_file` 读附带文件（限定在技能目录内）。附带脚本经 `run_command` 运行，仍受“执行系统命令”开关约束。
  - 远黛自己写技能：`save_skill` 只能新建、不能覆盖；新技能状态为“待确认”，用户在“扩展”页启用后才进入系统提示（自我改进的“提出 → 用户确认 → 生效”的第一步）。启用状态存 `data/skills-state.json`。随项目附带示例技能 `skills/skill-writing`。
  - 外部服务（`yuandai/mcp_client.py`）：官方 MCP Python SDK 2.x（`mcp>=2.3,<3`，Windows/Python 3.14 有预编译包，约 8 MB）。配置 `data/mcp.json`，与 Claude Desktop / Cursor 的 `mcpServers` 格式通用：`command`/`args`/`env`（本机启动）或 `url`（Streamable HTTP，`type: sse` 为旧版 SSE）+ `headers`；值里的 `${变量}` 从环境变量 / `.env` 读取；`disabled: true` 可暂停。后台线程保持连接；工具以 `服务名__工具名` 提供给模型；结果转文字，`is_error` 以“错误：”回传；调用超时 120 秒；单个服务失败（找不到程序、连不上、配置错）只显示原因，不影响启动和其他服务；服务自己的输出写 `data/logs/mcp-<服务名>.log`。
  - 网页“扩展”页（临时界面，从简）：技能列表（启用/停用、打开技能文件夹）、外部服务状态与工具、粘贴配置“保存并连接”。命令行新增 `/skills`，`/tools` 包含 MCP 工具。
  - 验证：pytest 45 passed（新增 9 项：技能扫描/覆盖/渐进加载/路径限制/待确认流程，MCP 配置解析、真实 stdio 连接与调用、错误回传、重连、坏配置，Agent 端到端使用技能和 MCP 工具，网页接口）；无头浏览器操作“扩展”页截图检查，控制台无错误。**真实第三方 MCP 服务（npx/uvx/远程 HTTP）与 Windows 上的子进程：未验证**（沙箱无法访问外网服务，需用户本机测试）。
- **用户首次实测（2026-11-22）：** 已在 Windows 上双击启动并完成第一次对话。期间修复：启动脚本误用只有 `py` 启动器而无实际 Python 的情况（改为逐个验证 `py`/`python`/`python3` 与常见安装目录，找不到时可用 winget 安装）；依赖安装改为显示进度、20 秒超时并自动换清华/阿里云镜像。用户网络需开启 Clash 的 TUN 模式才能下载（只开系统代理不行），已写进安装失败提示。
  - 用户反馈并已修复：① 模型列表“只读出一种类型”——原因是浏览器自带的候选框会按输入框已有文字过滤；改为完整列表 + 搜索，画图/向量/语音等非聊天模型单独归组，OpenRouter 等会标出“不支持工具”。② 换模型要进设置页——对话页顶部新增模型切换器（最近使用 + 当前服务全部模型，一键切换）。
- **最新进展（2026-11-22）：网页界面 + 双击启动。** 按用户要求（“喜欢可视化，不想改文件”）：
  - 双击 `启动远黛.bat`（macOS/Linux 为 `启动远黛.command`）→ `launch.py` 自动建 `.venv`、装依赖（依赖变化时才重装）→ 启动本机服务并自动打开浏览器。
  - 网页界面（`yuandai/server.py` FastAPI + `yuandai/webui/` 原生 HTML/CSS/JS，无需构建）：对话（流式显示思考、工具调用及结果，可停止、可开新对话）、设置（12 个服务预设 + 自定义，获取模型列表、测试连接、权限开关）、记忆（添加、否定、撤回）。首次打开自动进入设置页。
  - 设置存 `data/settings.local.yaml`、Key 存 `.env`（各服务独立变量名），都被 git 忽略；完整 Key 不回传浏览器。只允许本机 Host 访问，拒绝跨站 Origin。
  - `python -m yuandai` 默认打开网页界面，`--cli` 为命令行界面。
  - 界面暂用原生 JS：好处是不需要构建工具，双击即用。技术方向里“界面用 TypeScript”指以后正式的设置界面和手机入口，到那一阶段再按原则评估。
  - 验证：pytest 34 passed（新增 9 项后端测试）；沙箱里用 launch.py 从零建环境并启动，用无头 Chromium 实际操作首次设置、对话（含工具调用）、记忆、手机宽度布局并截图检查，控制台无错误。**真实模型与 Windows 双击启动：未验证**（需用户本机运行）。
- **此前进展（2026-11-22）：远黛可以实际使用。** 修复了之前调查发现的 4 个问题，并做到“换模型只改配置”：
  - 工具调用按 Chat Completions 标准格式回传（`type=function`、参数为原样 JSON 字符串）；模型给出非法参数时不执行工具，把错误回传让模型重发；服务没给调用 id 时自动补上。
  - 任何 OpenAI 兼容接口都能接：云端 API 或本机 Ollama / LM Studio / llama.cpp / vLLM；没有 Key 时不发认证头；`temperature` 可配置；Key 可放项目根目录 `.env`（环境变量优先）。
  - 读、写、列目录、搜索都限定在工作目录内，符号链接逃逸也拦截；可分别用 `allow_read_outside_root` / `allow_write_outside_root` 放开。
  - `run_command` 默认关闭（`allow_shell: false`）；开启后仍由系统 shell 执行，原因写在代码注释里。
  - `/forget` 改为“否定”：不删除，保留原文和经过（`status`、`events`），不再注入上下文；新增 `/restore` 撤回。旧记忆文件可直接读取。
  - CLI：`/remember` 内容可含空格（标签用 `#`）；启动时显示当前模型；新增 `/model`。
  - 验证：pytest 25 passed；另用本机假模型服务走完整 CLI → HTTP → 工具调用 → 回答闭环。**真实模型端到端：未验证**（需用户本机配置 Key 或本机模型后运行）。
- **当前阶段：** P1 — 最小 Agent Runtime（已完成首版实现）
- **当前目标：** 远黛可接收目标、调用模型、调用受控工具、观察结果并完成闭环任务；已具备基础记忆与权限护栏。
- **已完成：**
  - P0 立项文档（愿景、架构、认知工作流、评估、决策记录）。
  - P1 技术选型：Python + httpx + rich + pytest（设计文档写 3.14；2026-11-22 在云端沙箱用 3.11.2 运行测试）；模型走 OpenAI 兼容接口（模型无关）；记忆 JSONL 落盘并抽象 MemoryService 协议。详见 `docs/P1_TECHNICAL_DESIGN.md`。
  - P1 代码实现：Agent 核心循环（动态规划/观察/重规划 + 预算护栏）、7 个工具（文件读写/搜索/命令执行/网页搜索/网页抓取）、记忆系统（提案-确认写入、来源追溯、可否定可撤回）、CLI 交互入口。
  - 自动化测试 48 项（2026-11-22），全部通过；不需要 API Key、不联网。
  - 架构研究（原 Draft PR #1，仅文档）：Hermes Agent、Letta Code、LangGraph、Pydantic AI、OpenHands SDK 的首轮对照；开源 Agent 研究、核心认知架构、Harness 与持续进化机制、研究待办四份文档。初步方向：动态认知策略、结构化决策、任务状态、独立验证、受控经验到 Skill 的晋升。
- **尚未完成：** P2 任务分类与动态规划细化；P3 记忆检索升级与 PI 接入（按契约：任务事件、持久 Outbox、幂等回执、时间线检索，两边均未实现）；P4 任务持久化/恢复/独立评估器；10–20 个真实日常任务的评估基准集。
- **已知问题：** 之前调查发现的 4 个问题已修复（见上）。仍缺：任务 ID、任务事件、Outbox、检查点、PI 客户端（属 P3/P4）。记忆来源 `user_stated` 已与 PI 同名；接入 PI 时 `agent_inferred` 映射为 `inferred`。
- **约束：** 权限最小化（文件读写限定工作目录，shell 默认关闭）；API Key 只放环境变量或本机 `.env`（不提交）；不擅自产生充值或其他费用。仓库级规则见 `AGENTS.md`。
- **下一步：**
  1. 用户在“扩展”页接一个真实 MCP 服务、放一个技能，实测技能与外部服务。
  2. 建立 P1 评估任务集，记录真实任务成功率。
  3. 进入 P2：任务分类分支与验证标准；或先按契约阶段 B 冻结远黛 × PI 的任务事件格式。

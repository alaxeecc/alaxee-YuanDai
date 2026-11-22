# 远黛（Yuandai）Agent

> 远山如黛，秋水为神。
>
> 远黛是一个面向长期个人使用的、模型无关、记忆驱动、能够规划与执行任务的个人 AI 智能体。它既能与用户持续交流，也能在授权范围内研究问题、使用工具、完成任务并验证结果。

**项目状态：P1 最小 Agent Runtime 已实现（Agent 循环 + 7 工具 + 记忆 + CLI，12 项测试通过）**  
**仓库：** 本仓库同时包含远黛（根目录）和它的长期记忆模块 ALAXEE Personal Intelligence（[`memory/`](memory/README.md)）。见下方“仓库结构”。

## 仓库结构

2026-11-22 起，用户决定把两个项目放进同一个仓库，外层是远黛，记忆是其中一个模块，以便共享代码、测试和状态。

| 位置 | 内容 | 语言 / 运行时 |
|---|---|---|
| 根目录：`yuandai/`、`tests/`、`docs/`、`config.yaml`、`requirements.txt` | 远黛 Agent | Python |
| [`memory/`](memory/README.md) | ALAXEE Personal Intelligence：长期记忆的契约、本地数据库实现与验证。原 PI 仓库根目录完整迁入，保留全部提交历史 | Node.js 22 |
| [`docs/architecture/YUANDAI_PI_INTEGRATION_CONTRACT.md`](docs/architecture/YUANDAI_PI_INTEGRATION_CONTRACT.md) | 远黛与 PI 的边界契约（唯一副本） | — |

放在同一个仓库不等于职责合并：两者的数据所有权、数据库角色与 Schema、API 和生命周期仍按契约分开，远黛只通过 PI 的接口使用记忆。协作规则见根目录 [AGENTS.md](AGENTS.md) 和 [memory/AGENTS.md](memory/AGENTS.md)。

## 1. 项目定位

远黛不是某个基础模型，也不只是一个聊天界面或虚拟角色。远黛是由 Agent Runtime、模型适配、认知与决策机制、记忆接入、工具与技能、验证与安全控制，以及交互呈现共同组成的完整智能体。

用户看到的角色形象、声音和界面，是远黛的交互载体；其身份、人格、记忆和智能核心应保持一致，不因模型或外观更换而改变。

## 2. 核心目标

- **持续理解：** 理解用户表达的目标、上下文、偏好和约束。
- **合理思考：** 对复杂问题进行诊断、假设构建、证据分析和多方案比较。
- **动态规划：** 根据任务性质、风险、资源与完成标准选择工作策略。
- **可靠行动：** 在授权范围内调用工具、执行任务并保存执行状态。
- **结果验证：** 通过测试、数据、来源或其他外部证据检查任务结果。
- **错误恢复：** 根据失败与新证据修正判断、调整计划，而不是机械重试。
- **长期连续：** 通过 ALAXEE Personal Intelligence 使用长期记忆，并沉淀经过确认的经历和经验。
- **模型无关：** 能够替换或组合云端、本地及未来模型，而不迁移或重建个人记忆。

## 3. 核心设计原则

1. 模型无关，智能体身份与底层模型解耦。
2. 记忆外置，长期个人记忆由独立的 ALAXEE Personal Intelligence 管理。
3. 动态工作流，不以固定的长流程处理所有任务。
4. 证据优先，区分事实、推测、未知和已验证结果。
5. 先验证再认定完成，模型自述不能代替外部验证。
6. 权限最小化，读取、写入、执行、外部发布和高风险操作分开授权。
7. 可观测、可恢复，保留任务状态、工具结果和关键决策轨迹。
8. 渐进建设，先做好一个主 Agent，再按实际需要扩展专业角色或多 Agent 协作。

## 4. 系统关系

- **远黛（Yuandai Agent）：** 负责理解、推理、规划、决策、工具调度、执行、验证与交互。
- **ALAXEE Personal Intelligence：** 独立的个人智能与记忆中枢，负责长期事实、偏好、对话原始记录、事件、项目上下文、决策和经验的保存、组织与检索。
- **模型：** 提供语言理解、生成与推理能力，由模型适配层接入；不持有远黛的身份所有权或长期记忆所有权。
- **工具与 Skills：** 为远黛提供外部行动能力和专业工作方法。
- **交互形象：** 未来可提供桌面、网页、移动端、语音及 2D/3D 形象；不同呈现共享同一远黛身份和记忆。

## 5. 初步架构

```text
用户 / 交互界面（文字、语音、桌面角色、未来 2D/3D 形象）
                         │
                         ▼
                 Yuandai Agent Runtime
        ┌────────────────────────────────────┐
        │ 任务理解 / 状态管理 / 动态调度       │
        │ 推理与决策 / 规划 / 上下文组装       │
        │ Skills / 工具注册与执行              │
        │ 结果评估 / 证据检查 / 错误恢复       │
        │ 人格契约 / 权限与审批                │
        └────────────────────────────────────┘
              │            │            │
              ▼            ▼            ▼
       模型适配层    Personal Intelligence   工具与外部服务
       本地/云端模型    统一记忆 API             浏览器/文件/代码/API
```

上述为概念边界，不代表技术选型、部署形态或接口协议已经最终确定。

## 6. 推荐建设阶段

| 阶段 | 重点 | 阶段结果 |
|---|---|---|
| P0 立项与规格 | 产品愿景、身份、边界、架构和未决问题 | 可审查的项目蓝图 |
| P1 基础运行时 | 单 Agent Loop、任务状态、模型适配、工具协议 | 可独立运行的最小 Agent |
| P2 认知与规划 | 任务分类、问题诊断、动态规划、决策策略 | 能处理多步骤任务 |
| P3 记忆与连续性 | 接入 Personal Intelligence、上下文组装、记忆写入提案 | 能利用长期个人上下文 |
| P4 验证与恢复 | 结果评估、证据检查、失败恢复、执行轨迹 | 任务结果更可靠、可追踪 |
| P5 Skills 与能力扩展 | 专业技能、工具目录、按需模型路由 | 能处理不同领域的专业任务 |
| P6 人格与交互形态 | 日常互动、语音、桌面呈现、角色形象 | 同一个远黛拥有多种交互载体 |

阶段顺序和范围可在后续研究后调整；不预设具体开发周期。

## 7. 当前不做的事

- 当前阶段不训练或微调基础模型。
- 当前阶段不确定具体编程语言、框架、数据库或模型供应商。
- 当前阶段不构建多 Agent 集群；优先研究单主 Agent 的完整闭环。
- 当前阶段不开发 2D/3D 形象、动画或语音产品。
- 当前阶段不允许 Agent 自主修改自身核心代码、权限策略或生产环境。
- 当前阶段不把未经验证的模型输出自动写成长期事实或成功经验。

## 8. 文档索引

- [产品愿景与身份定义](docs/PRODUCT_VISION.md)
- [总体架构大纲](docs/ARCHITECTURE_OVERVIEW.md)
- [认知、决策与任务工作流](docs/COGNITION_AND_WORKFLOW.md)
- [开发路线图](docs/DEVELOPMENT_ROADMAP.md)
- [质量与评估框架](docs/EVALUATION_FRAMEWORK.md)
- [已确认方向与待研究问题](docs/DECISIONS_AND_OPEN_QUESTIONS.md)
- [P1 技术设计](docs/P1_TECHNICAL_DESIGN.md)

### 核心技术研究（原 Draft PR #1，设计草案，未实现）
- [开源 Agent 架构研究](docs/research/OPEN_SOURCE_AGENT_RESEARCH.md)
- [核心认知架构设计](docs/architecture/CORE_COGNITIVE_ARCHITECTURE.md)
- [Agent Harness 与持续进化机制](docs/architecture/AGENT_HARNESS_AND_EVOLUTION.md)
- [Agent 研究待办](docs/research/RESEARCH_BACKLOG.md)

### 与长期记忆（PI）的关系
- [远黛 × PI 边界契约](docs/architecture/YUANDAI_PI_INTEGRATION_CONTRACT.md)（0.1-draft，原 Draft PR #2）
- [PI 仓库调查报告](docs/PI_INVESTIGATION_REPORT.md)（迁移前写成，仅供参考）
- [ALAXEE Personal Intelligence](memory/README.md)

### 协作与状态
- [项目协作规则](AGENTS.md)
- [项目状态](PROJECT_STATE.md)

## 9. 当前状态与快速开始

P1 已实现：Agent 核心循环、7 个工具、记忆系统、技能（Agent Skills 格式）、外部服务（MCP）、网页界面（另有命令行界面）。详见 [P1 技术设计](docs/P1_TECHNICAL_DESIGN.md)。

### 启动（不用改任何文件）

1. 需要 Python 3.10 或更高版本。Windows 上如果没找到可用的 Python，启动脚本会询问是否自动安装（按 Y，用系统自带的 winget 安装 Python 3.13）；也可以[手动下载](https://www.python.org/downloads/)，安装时勾选 “Add python.exe to PATH”。
2. **Windows：双击 `启动远黛.bat`。** macOS / Linux：双击或在终端运行 `启动远黛.command`。
3. 浏览器会自动打开远黛。第一次会先准备运行环境（大约一分钟，只有这一次），以后几秒就能打开。
4. 第一次打开会进入设置页：**选服务 → 粘贴 Key（本机模型不需要）→ 点“获取列表”选模型 → 测试连接 → 保存**，然后就能聊天。
   - 本机模型：点“查找本机正在运行的模型程序”，自动找出开着的 Ollama、LM Studio、Lemonade、llama.cpp、Jan、KoboldCpp、text-generation-webui、GPT4All、vLLM、Xinference、LocModel。
   - 列表里没有的服务（或改过端口的本机程序）：点“＋ 添加自定义接口”，起个名字、填地址。**可以添加多个**，各自保存自己的 Key，互不覆盖；不用的可以点“删除这个接口”。

以后换模型也在“设置”页里点几下即可。关掉启动时出现的那个窗口，远黛就退出了。

- 网页里保存的设置存在 `data/settings.local.yaml`，Key 存在 `.env`，都只在你电脑上，不会被 git 提交。
- 所选模型和服务必须支持工具调用（function calling），远黛靠它读写文件、搜索和执行命令。
- 默认权限最保守：文件读写、列目录、搜索都限定在工作目录内（指向外面的符号链接也拦截），执行系统命令默认关闭；需要时在设置页的“权限”里打开。
- 网页只允许本机访问，并拒绝其他网站发起的请求。
- “记忆”页可以添加记忆，也可以“否定”不再适用的记忆（不删除，原文和原因保留，可撤回）。

### Skills 和 MCP（“Skills / MCP”页）

- **技能**：把技能文件夹（里面有 `SKILL.md`）放进 `data/skills/`（“Skills / MCP”页点“打开 Skills 文件夹”），点“刷新”即可。格式是开放的 Agent Skills 标准，为 Claude、Codex 写的技能大多能直接用。写法见 [skills/README.md](skills/README.md)。远黛自己写的技能要你点“启用”才生效。
- **外部服务（MCP）**：在 MCP 服务的说明页复制配置（以 `{"mcpServers":` 开头），粘贴到“Skills / MCP”页，点“保存并连接”。用 `npx` 启动的服务需要先装 [Node.js](https://nodejs.org/)，用 `uvx` 的需要先装 [uv](https://docs.astral.sh/uv/)。Key 可以写成 `${变量名}`，从 `.env` 读取。配置存在 `data/mcp.json`。
- 两者与模型无关：换模型不用重新设置。注意：外部服务能做什么由服务本身决定，只接你信任的服务。

### 任务、完成检查和能力评估（“任务”页）

- **任务能继续**：每件事都是一个任务，每一步都会记下来。被停止、出错、步数用完，或远黛被关掉时没做完的，点对话里的“继续这个任务”，或左边“任务”页里的“继续”，会从断开的地方接着做。
- **做完会检查**：用过工具的任务做完后，远黛会核对文件是否真的写好，再请“检查员”对照证据看一遍。回答下面会显示“已检查：通过 / 发现问题 / 无法确认”；发现问题会先让远黛自己修正一次。每个任务多用一次模型调用，不想要可以在设置里关掉。
- **能力评估**：“任务”页点“开始评估”，用 15 个固定的日常任务测试当前的模型和设置，大约几分钟，在临时文件夹里进行，不动你的文件。成绩会保存，以后换模型或更新远黛时可以对比。如果模型调不通（例如免费服务限流、Key 不对、模型不支持工具调用），评估会先停下并用红字写明原因，不会给出一个没意义的 0 分。免费服务限流时，评估会自动放慢、多等一会儿，进度里会写“被限流，等 N 秒”，所以可能要十几分钟；偶尔被限流的任务最后会补做一次，补做还不行的不算进成绩。没通过的任务下面会显示远黛的原话。

### 其他方式（开发者）

```powershell
python -m pip install -r requirements-dev.txt
python -m yuandai              # 网页界面
python -m yuandai --cli        # 命令行界面（/help 查看指令）
python -m yuandai.evals        # 能力评估（命令行版，结果存 data/evals/）
python -m pytest -q tests      # 自测，不需要 Key、不联网
python tests/e2e/run_ui_check.py  # 网页界面自检（先在 tests/e2e 运行 npm install）
```

也可以直接编辑 `config.yaml`（里面有云端与本机模型的写法示例）；网页里保存的设置会覆盖其中的同名项。

**P1 前，文档中的概念方案不自动构成技术决策或实现授权。**

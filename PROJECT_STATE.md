# PROJECT_STATE

- **项目：** 远黛（Yuandai Agent），长期记忆模块 ALAXEE Personal Intelligence 位于 `memory/`（其状态见 [memory/PROJECT_STATE.md](memory/PROJECT_STATE.md)）。
- **最新检查点（2026-11-22）：仓库合并。** 按用户决定，远黛与 PI 合为一个仓库：外层是远黛，PI 整体移入 `memory/`，两边提交历史全部保留。
  - 远黛来源：用户本地 bundle（sha256 `99e5369a…2b4ddc`）。本地 `main` = GitHub `main` `c902c043889292e241a44d82948be07e68a01eda`；原 Draft PR #1 `research/core-cognitive-architecture` `ce5c579a5ca5a65e2ad1129668b9905cfd8c20f6` 与 Draft PR #2 `docs/yuandai-pi-integration-contract` `faac6b42bae6b7ae6e617b49c7960448293132ca` 的提交均已并入。唯一未推送内容是本地未提交的 `docs/PI_INVESTIGATION_REPORT.md`，已原样提交并加过时说明。
  - PI 来源：`main` 合并 PR #7 后的 `64c861424f7a024fcfb7d6105cbb0fb0005617b8`。
  - 远黛 × PI 契约只保留一份：`docs/architecture/YUANDAI_PI_INTEGRATION_CONTRACT.md`（两边原副本逐字节一致）。
  - 原远黛仓库 `alaxeecc/YuanDai` 及其两个 Draft PR 尚未归档或关闭，由用户在 GitHub 上处理；GitHub 仓库改名同样由用户完成。
- **技术方向（2026-11-22 讨论）：** 原则见 `AGENTS.md`“技术选型原则”（每层按效果选、不绑定硬件、能放云端的放云端）。按此原则的分层推荐：大脑与学习/自我优化用 Python（远黛现有代码继续沿用，不重写）；声音用 Python 实时语音框架与选定的语音模型；记忆沿用 PI（PostgreSQL 为核心）；设置界面、网页与手机入口用 TypeScript；身体（房间与人物）首选 Unreal Engine 5 + MetaHuman，风格（写实或风格化）、面部动画等跨硬件方案到形象阶段再定。各层之间用 JSON Schema 格式约定和实时连接通信。除“大脑用 Python”外，其余各层到对应阶段再逐项确认。
- **当前阶段：** P1 — 最小 Agent Runtime（已完成首版实现）
- **当前目标：** 远黛可接收目标、调用模型、调用受控工具、观察结果并完成闭环任务；已具备基础记忆与权限护栏。
- **已完成：**
  - P0 立项文档（愿景、架构、认知工作流、评估、决策记录）。
  - P1 技术选型：Python + httpx + rich + pytest（设计文档写 3.14；2026-11-22 在云端沙箱用 3.11.2 运行测试）；模型走 OpenAI 兼容接口（模型无关）；记忆 JSONL 落盘并抽象 MemoryService 协议。详见 `docs/P1_TECHNICAL_DESIGN.md`。
  - P1 代码实现：Agent 核心循环（动态规划/观察/重规划 + 预算护栏）、7 个工具（文件读写/搜索/命令执行/网页搜索/网页抓取）、记忆系统（提案-确认写入、来源追溯、可删除）、CLI 交互入口。
  - 自动化测试 12 项：2026-11-22 仓库合并后在云端沙箱复跑，12 passed。
  - 架构研究（原 Draft PR #1，仅文档）：Hermes Agent、Letta Code、LangGraph、Pydantic AI、OpenHands SDK 的首轮对照；开源 Agent 研究、核心认知架构、Harness 与持续进化机制、研究待办四份文档。初步方向：动态认知策略、结构化决策、任务状态、独立验证、受控经验到 Skill 的晋升。
- **尚未完成：** P2 任务分类与动态规划细化；P3 记忆检索升级与 PI 接入（按契约：任务事件、持久 Outbox、幂等回执、时间线检索，两边均未实现）；P4 任务持久化/恢复/独立评估器；10–20 个真实日常任务的评估基准集。
- **已知问题（只读调查发现，未修复）：** 多轮 tool-call 消息被扁平化后回填，可能与真实 Chat Completions 接口不兼容；读文件、列目录、全文搜索不限制在工作目录内；`run_command` 使用 `shell=True` 且默认开启；`/forget` 物理删除与 PI“什么都不删”的决定冲突，接入 PI 前需决定映射方式。
- **约束：** 权限最小化（文件写入限定工作目录，shell 可配置关闭）；API Key 只走环境变量；不擅自产生充值或其他费用。仓库级规则见 `AGENTS.md`。
- **下一步：**
  1. 用户配置 `YUANDAI_API_KEY`，实际对话跑通端到端（当前阻塞项）。
  2. 建立 P1 评估任务集，记录真实任务成功率。
  3. 进入 P2：任务分类分支与验证标准；或先按契约阶段 B 冻结远黛 × PI 的任务事件格式。

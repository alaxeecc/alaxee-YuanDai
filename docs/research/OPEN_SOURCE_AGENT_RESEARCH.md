# 开源 Agent 架构研究

> P0 研究材料 v0.1 · 2026-11-21

## 1. 结论

本轮核对 Hermes Agent、Letta Code、LangGraph、Pydantic AI、OpenHands Software Agent SDK，以及 Long-Horizon Agents 综述和 AHE-Beta。

结论：

1. 不应整体复制某一个开源 Agent。它们的产品目标、运行环境、抽象层级和记忆所有权不同。
2. 最有价值的参考组合：Hermes 的模块化 Agent Loop 与经验转 Skill；Letta Code 的长期身份、经历和技能演进；LangGraph 的状态检查点与中断恢复；Pydantic AI 的类型化接口与耐久执行；OpenHands 的隔离工作空间和执行事件。
3. 不应把五套框架叠加。远黛应保有统一 Runtime 和状态模型，经过原型评估后选择性复用成熟组件。
4. Harness 能提高模型在真实任务中的有效性、连续性和可靠性，但不能凭空突破基础模型的推理上限。模型能力、Harness 贡献和端到端表现要分别评测。
5. 远黛的优势应集中在长期任务、个人化上下文、可验证的经验转化和跨模型连续性，而不是工具或 Agent 数量。

## 2. 项目比较

| 项目 | 主要定位 | 观察入口 | 借鉴方向 | 不宜照搬 |
|---|---|---|---|---|
| Hermes Agent | 完整个人型 Agent | run_agent.py、agent/conversation_loop.py、agent/turn_*.py、agent/tool_executor.py、agent/prompt_builder.py | 入口、循环、轮次阶段、工具执行和上下文组装分层；经验转 Skill；会话恢复；模型切换 | 整个平台、渠道网关、众多工具及平台状态 |
| Letta Code | 有状态、长期运行的 Agent Harness | letta-ai/letta-code 的 src、python、docs、Hooks、MemFS、Skills | 身份与经验连续性；Skill 和上下文演进；Git 跟踪上下文变化 | 复制 PI 个人事实仓库；允许无审查地改 Runtime/安全规则 |
| LangGraph | 有状态图式编排 | StateGraph、Command、Checkpointer、Store、Interrupt、Durability | 显式状态、检查点、暂停/恢复、人工审批 | 所有认知活动都硬编码成固定图；图编排本身不会让模型更聪明 |
| Pydantic AI | 类型化、模型无关的 Agent 框架 | Agent、依赖注入、Toolsets、结构化输出、Validators、Durable Execution | 结构化决策、工具参数验证、受控重试、耐久执行 | 未经原型测试就决定整个 Runtime 必须使用它 |
| OpenHands SDK | 软件环境执行型 Agent SDK | Agent、Conversation、Workspace、Tools、Events、Agent Server、REST/WebSocket | 终端/文件执行、隔离 Workspace、事件流、执行环境边界 | 直接将偏软件工程 SDK 作为所有任务的默认架构 |

## 3. 重点项目观察

### 3.1 Hermes Agent

仓库：https://github.com/NousResearch/hermes-agent

官方开发文档将 run_agent.py 作为公开入口门面；对话循环在 agent/conversation_loop.py，轮次阶段拆分到 agent/turn_*.py，工具执行在 agent/tool_executor.py，上下文组装在 agent/prompt_builder.py。

值得学习：

- 避免巨型单体控制函数。
- 将 API 调用、工具执行、错误/上下文溢出处理和恢复拆为可观察阶段。
- 组装上下文时纳入人格、记忆、Skills 和项目上下文，并管理上下文长度。
- 会话可恢复；压缩上下文前先保存需保留的记忆与消息。
- 将复杂任务中可复用步骤提炼为 Skill，并允许评估和改进。
- 模型供应商可替换，Agent 身份不绑定单一模型。

边界：Hermes 是含多平台网关、CLI、定时任务和工具后端的完整产品。远黛应研究核心执行路径，不需要复制整个产品平台。其“自我改进”必须拆解成可审查的数据/Skill 更新机制，Agent 自述学会不等于能力已验证。

### 3.2 Letta / Letta Code

仓库：
- https://github.com/letta-ai/letta
- 当前活跃 Harness 源码：https://github.com/letta-ai/letta-code

版本辨析：letta 仓库说明，当前活跃 Harness、终端 UI、App Server、Channels 和 Runtime 在 letta-code；旧仓库的历史 API 服务不应误当作当前完整 Agent 实现。

值得研究：

- 跨时间延续的身份、记忆和经历。
- 可管理的记忆上下文与 Skills。
- MemFS 将上下文变更纳入 Git 跟踪。
- 跨会话搜索、Hooks、权限模式、定时运行和子 Agent。
- 对 Skills、提示词和上下文进行演进的机制。

对远黛的判断：

- 身份与人格契约应独立于模型 Prompt。
- Personal Intelligence 继续作为个人事实、原始对话、事件和决策历史的权威来源。
- 远黛只维护任务状态、执行轨迹、临时上下文和经验证的程序性经验。
- Skill 候选可以自动生成，但晋升为正式 Skill 必须有适用范围、来源、测试案例和版本记录。
- Runtime、权限策略和安全策略不能由 Agent 未经审查修改。

### 3.3 LangGraph

仓库：https://github.com/langchain-ai/langgraph

官方文档区分 Checkpointer 与 Store：前者保存线程/运行过程状态，用于中断恢复、人工介入和故障恢复；后者保存跨线程的长期应用数据。Interrupt 允许流程暂停等待外部输入，再通过相同 Thread ID 和 Command 恢复。Durability 区分同步、异步和退出时持久化。

值得学习：

- 任务状态显式建模，而不是只存在对话历史里。
- 高风险操作变成可暂停、可审批、可恢复的状态转换。
- 运行状态与个人长期记忆是不同的数据域。
- 对副作用步骤考虑恢复重放时的幂等性，避免重启重复执行。

避免：把认知过程完全静态化；将 Checkpointer 误认为跨任务学习；把 LangGraph Store 与 Personal Intelligence 混为双重记忆源。

### 3.4 Pydantic AI

仓库：https://github.com/pydantic/pydantic-ai

值得研究：

- Agent 将模型、指令、依赖、工具、输出类型和重试策略组织为明确对象边界。
- 结构化输出和验证器将模型意图变成程序可检查的数据。
- 工具参数、输出与重试可明确约束。
- Durable Execution 通过外部引擎记录模型请求和工具调用，使长任务跨进程停止、崩溃或 API 故障继续。
- 文档明确区分耐久执行与普通状态存储。

对远黛的价值：关键决策应有版本化 Schema；工具调用不能只靠自由文本解析；任务状态、模型调用日志、工具副作用和恢复策略应分别定义。是否采用其框架应由原型对比决定。

### 3.5 OpenHands Software Agent SDK

仓库：https://github.com/OpenHands/software-agent-sdk

其 SDK/Agent Server 覆盖 Agents、Tools、Conversations、Workspaces、Events、REST/WebSocket API 和客户端访问；Agent 可在本机或 Docker/Kubernetes 等隔离工作空间运行。

值得学习：Agent 决策与 Workspace 生命周期分开；文件/终端工具有明确接口；事件记录任务进度；代码修改等高影响任务使用隔离工作空间；客户端通过稳定 API 消费执行事件。

不应默认采用全部技术栈；远黛先抽象通用工具协议和执行边界。

## 4. 跨项目提炼的 Harness 基础组成

Long-Horizon Agents 综述将常见 Harness 组件归纳为六类：

1. Loops & Workflows：模型调用、动作、反馈和循环控制。
2. Context & Memory：上下文挑选、预算管理、持久化与检索。
3. Tools, MCP & Skills：外部能力接口和可复用专业流程。
4. Orchestration：任务分解、路由、并行和协作。
5. Hooks & Policies：在输入、工具和交付边界执行允许、拒绝或交接规则。
6. Verification：在步骤、轨迹和结果层面核验正确性、安全性与证据充分性。

这六项是评估清单，不代表必须拆成六个微服务或六个独立 Agent。

## 5. 对远黛的初步借鉴矩阵

| 远黛能力 | 参考 | 拟采用原则 | 状态 |
|---|---|---|---|
| Agent Loop 分层 | Hermes | 入口、循环、轮次阶段、工具执行和上下文组装分离 | 建议 |
| 身份与长期连续性 | Letta Code | 身份、经验、Skill 跨会话延续 | 建议 |
| 个人长期记忆边界 | Letta + PI | PI 是个人事实与历史权威源；Agent 不复制个人记忆库 | 已确认方向 |
| Task State 和恢复 | LangGraph / Pydantic AI | 快照、事件日志、中断恢复、耐久步骤 | 建议 |
| 决策接口 | Pydantic AI | 强类型决策对象、Schema 验证、有限重试 | 建议 |
| 执行隔离 | OpenHands | 高影响任务使用隔离 Workspace | 建议 |
| 技能学习 | Hermes / Letta Code | 经验产生候选 Skill，测试通过后版本化 | 建议 |
| 自我改进治理 | AHE-Beta | 改动来自真实需求和失败证据，经审查与回归测试后采用 | 建议 |

## 6. 研究来源

项目与官方文档：

- Hermes Agent：https://github.com/NousResearch/hermes-agent
- Hermes Agent Loop Internals：https://github.com/NousResearch/hermes-agent/blob/main/website/docs/developer-guide/agent-loop.md
- Letta：https://github.com/letta-ai/letta
- Letta Code：https://github.com/letta-ai/letta-code
- LangGraph：https://github.com/langchain-ai/langgraph
- LangGraph Persistence：https://docs.langchain.com/oss/python/langgraph/persistence
- LangGraph Interrupts：https://docs.langchain.com/oss/python/langgraph/interrupts
- Pydantic AI：https://github.com/pydantic/pydantic-ai
- Pydantic AI Durable Execution：https://ai.pydantic.dev/durable_execution/
- OpenHands Software Agent SDK：https://github.com/OpenHands/software-agent-sdk

研究论文与综述：

- Towards Long-Horizon Agents: A Survey：https://long-horizon-agents.github.io/
- Awesome Long-Horizon Agents Reading List：https://github.com/RUC-NLPIR/Awesome-Long-Horizon-Agents
- Agentic Harness Engineering Beta（2026-11-18 预印本）：https://arxiv.org/abs/2611.24924

可信度说明：项目 README 的自我描述不等于独立性能证明；Star 数和单一基准分数不等于通用能力；预印本应标注为研究结果；本文借鉴矩阵不代表技术选型或实现完成。

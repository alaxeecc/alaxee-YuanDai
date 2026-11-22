# 远黛 Agent Harness 与持续进化机制

> 研究草案 v0.1 · 2026-11-21

## 1. Harness 的定义

远黛的 Agent Harness 是围绕基础模型运行的一整套外部控制系统。它管理目标、上下文、任务状态、工具、执行权限、恢复和结果验证。

Harness 不是基础模型，也不是 Prompt 的别称。它决定模型如何接入任务、收到什么信息、能执行什么动作、如何保持目标、观察结果、处理失败，以及何时可以宣布完成。

Harness 可以提高可用模型在具体任务中的有效性与可靠性，但不能绕过模型自身能力限制。

## 2. Harness 的核心组成

参考 Long-Horizon Agents 综述，远黛至少应研究六项能力：

| 组成 | 主要职责 | 对应远黛模块 |
|---|---|---|
| Loops & Workflows | 控制模型调用、动作、反馈和任务循环 | Runtime / Agent Loop |
| Context & Memory | 选择上下文、压缩、持久化与检索 | Context Builder / PI Client / Task State |
| Tools, MCP & Skills | 接入外部能力和可复用专业流程 | Tool Gateway / Skill Manager |
| Orchestration | 任务分解、路由、并行和协作 | Planner / Dispatcher |
| Hooks & Policies | 在输入、工具和交付边界执行规则 | Policy Engine / Approval Manager |
| Verification | 检查步骤、执行轨迹和最终结果 | Observer / Verifier / Evaluator |

这是能力清单，不意味着必须拆成六个微服务或六个独立 Agent。

## 3. Manager–Executor–Auditor 职责分离

值得进一步验证的模式是 MEA：

**Manager**
- 保持用户目标、约束和整体任务状态。
- 决定当前应推进哪个子任务。
- 根据新证据调整计划。
- 管理资源预算和依赖。
- 对最终交付负责。

**Executor**
- 接收边界明确的子任务。
- 获取所需最小上下文和工具。
- 在授权范围内执行。
- 返回真实产物、日志和结果摘要。

**Auditor**
- 尽量独立读取实际环境状态和产物。
- 检查结果是否满足验收条件。
- 识别遗漏、矛盾、未验证结论和副作用。
- 将验证结果反馈给 Manager。

初期不必把三个角色做成三个模型。可由同一主模型在不同阶段承担，程序和独立检查器负责权限与验证。复杂或高风险任务再评估异构模型/子 Agent。

审计者不能只问执行者“是否成功”，而应尽量检查实际结果。

## 4. 经验到能力的晋升流水线

远黛不应把所有对话、模型输出和失败记录自动变成长期经验或 Skill。

建议流水线：

任务执行轨迹  
→ 经验候选提取  
→ 事实/推测/失败/环境特例分类  
→ 识别可复用根因或方法  
→ 生成 Skill 或策略改进候选  
→ 定义适用范围与失败条件  
→ 建立验证用例和回归用例  
→ 在隔离环境中评估  
→ 未改善或产生回归则拒绝  
→ 经人工或策略授权版本晋升  
→ 版本化发布、监控和可回滚

经验形态：

| 形态 | 含义 | 保存位置建议 |
|---|---|---|
| 原始经历 | 对话、工具输入输出、任务实际发生过程 | PI 原始记录或受控 Trace 存储 |
| 任务状态 | 当前目标、计划、节点、待办和审批状态 | Agent Task Store |
| 经验候选 | 可能可复用的教训 | Agent Learning Queue |
| Skill | 经测试的操作流程、知识和检查标准 | 版本化 Skill Registry |
| 个人事实 | 用户的稳定或阶段性事实 | Personal Intelligence |
| 评测结果 | 模型/策略/Skill 在案例中的表现 | Evaluation Store |

一个 Skill 至少包含唯一标识和版本、描述与触发条件、适用范围和排除条件、所需工具/权限/输入、步骤和预期输出、验证方式、来源任务和证据、正反案例、兼容性和回归测试结果。

Skill 不应只是模型上次回答的摘要。

## 5. Harness 持续改进循环

建议需求驱动而非单纯分数驱动：

1. 捕捉真实用户体验和任务失败。
2. 将反馈归类为具体、可验证的需求。
3. 识别多次失败的共同根因。
4. 提出通用机制改进，而非单案例补丁。
5. 为改进写 RFC、验收条件和回归测试。
6. 在隔离分支或实验 Harness 中实现。
7. 比较旧版和新版在同一测试集上的表现。
8. 检查用户需求是否解决，以及是否产生回归。
9. 经审查后晋升正式版本。
10. 保留版本、证据和回滚能力。

约束：
- 不只根据单一 Benchmark 选择改动，避免过拟合。
- 不以 Token 或时间节省替代质量。
- 不把一次成功解释为稳定能力。
- 不允许 Agent 未经审批修改生产 Runtime 或权限机制。

## 6. 模型路由与认知资源管理

模型路由是资源调度，不是简单排行榜。候选维度：

- 任务类别与能力需求。
- 历史实测成功率。
- 结构化输出与工具调用可靠性。
- 延迟和吞吐。
- Token/API 成本。
- 上下文长度和多模态能力。
- 隐私与数据驻留约束。
- 可用性、故障和回退能力。

先使用明确能力要求和实测结果，再考虑学习型路由。早期不应让模型只凭自我评价挑选模型。

需要设置模型不可用时的回退、协议不兼容时的停止策略、输出 Schema 适配、路由成本/结果追踪，以及敏感上下文的云端传输策略。

## 7. 最小科学评估方法

每项能力改进都应遵循：

- 固定输入，保持任务和环境可比较。
- 明确基线，记录改动前结果。
- 多案例验证，避免单例结论。
- 区分开发集、验证集和保留测试集。
- 记录成功率、质量、时间、Token 和工具调用数。
- 做回归检查，不只测新功能。
- 记录人工反馈，基准分数不能替代用户体验。
- 保留可复现轨迹：模型版本、Skill 版本、工具版本、输入摘要和证据。

## 8. 明确禁止的“伪进化”

- 仅仅把更多聊天记录塞进上下文。
- 无验证地扩张系统提示词。
- 无依据自动改写人格和身份。
- 将模型推测直接升级为个人事实。
- 让 Agent 自动给自己打高分。
- 用单一测试集提升宣称通用智能提升。
- 未经审查修改权限、沙箱、安全策略或生产代码。
- 通过不断调用更多模型或子 Agent 掩盖策略不清晰。

## 9. 参考资料

- Long-Horizon Agents Survey：https://long-horizon-agents.github.io/
- Reading list：https://github.com/RUC-NLPIR/Awesome-Long-Horizon-Agents
- Agentic Harness Engineering Beta（2026-11-18 预印本）：https://arxiv.org/abs/2611.24924
- Hermes Agent：https://github.com/NousResearch/hermes-agent
- Letta Code：https://github.com/letta-ai/letta-code
- LangGraph Persistence：https://docs.langchain.com/oss/python/langgraph/persistence
- Pydantic AI Durable Execution：https://ai.pydantic.dev/durable_execution/

## 10. 当前结论

远黛应把持续改进定位为受控的软件工程闭环：从真实需求和执行证据中发现问题，提出可验证改进，经测试、审查、版本化后晋升。

第一阶段先定义执行轨迹、任务状态、验证器和 Skill Registry 接口；暂不开发自动修改 Runtime 或模型权重的自主进化系统。

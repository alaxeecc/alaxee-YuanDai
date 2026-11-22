# 远黛 Agent 研究待办

> P0 研究队列 v0.1

## P0-A：开源架构源码研究

| 优先级 | 研究项 | 具体问题 | 产出 |
|---|---|---|---|
| P0 | Hermes Agent | 对话循环、轮次阶段、工具执行、Prompt/Context 组装、Memory/Skill 学习机制如何分层？ | 模块对照和关键源码入口 |
| P0 | Letta Code | Agent State、MemFS、Skill learning、Hooks、权限和自我修改机制如何协作？ | 长期身份与经验机制分析 |
| P0 | LangGraph | Checkpoint、Thread State、Store、Interrupt、重放和副作用处理怎样设计？ | 任务状态与恢复设计 |
| P0 | Pydantic AI | Agent/Tool/Output/Validator/Deps 和 Durable Execution 的边界是什么？ | 结构化决策协议建议 |
| P1 | OpenHands SDK | Workspace、Conversation、Event Stream、Agent Server 和隔离执行如何分工？ | 工具执行环境设计 |

## P0-B：认知架构

- [ ] 定义 Task Frame：目标、交付物、约束、风险、歧义和成功标准。
- [ ] 定义任务类别和认知策略族。
- [ ] 定义 Dynamic Planner 的任务节点、依赖、分支和停止条件。
- [ ] 定义 Decision Contract 的动作类型和 Schema。
- [ ] 定义模型路由输入、输出和回退逻辑。
- [ ] 明确何时主 Agent 处理、何时使用子 Agent。
- [ ] 定义 Manager / Executor / Auditor 的职责与数据边界。

## P0-C：状态、上下文和记忆边界

- [ ] 定义远黛 Task State 与 Personal Intelligence 的字段边界。
- [ ] 定义原始执行轨迹、任务快照和经验候选的存储边界。
- [ ] 定义上下文预算、检索优先级、来源标注和时间有效性。
- [ ] 定义暂停、跨会话恢复、异常重放和幂等调用。
- [ ] 定义 Memory API 的最小读取/写入能力、权限与来源契约。

## P0-D：验证和能力评估

- [ ] 建立覆盖日常交流、研究、诊断、软件任务和长期任务的任务集。
- [ ] 区分可自动验证与必须人工判断的结果。
- [ ] 建立模型基线与 Harness 基线。
- [ ] 建立执行轨迹与成本指标。
- [ ] 建立回归测试、保留测试集和版本比较规则。
- [ ] 建立 Skill 候选晋升与回滚标准。

## P0-E：技术选型实验

架构问题明确后，通过最小原型比较：

1. 自研最小 Runtime。
2. Pydantic AI 作为模型/工具/结构化输出层。
3. LangGraph 作为有状态工作流和恢复层。
4. 必要时组合耐久执行引擎与隔离 Workspace。

比较控制流可预测性、动态规划能力、状态恢复、模型兼容性、工具协议与验证、PI API 耦合度、运行复杂度、可测试性、Windows 本地和未来云端适配。

## 进入 P1 的门槛

开始 Runtime 代码实现前至少完成：

- 被审查的核心架构设计。
- Runtime 模块与接口边界草案。
- 任务状态与事件模型草案。
- 权限和工具调用安全模型。
- 最小评测任务集与验收标准。
- 框架选择实验结论，或明确决定先自研最小闭环。

本研究队列不授权提前实现上述模块。

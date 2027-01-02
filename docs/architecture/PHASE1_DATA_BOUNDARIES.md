# 阶段一：冻结数据边界

> 文档 ID `YD-DATA-BOUNDARIES-1`
>
> 版本 `0.3-review-draft`
>
> 主线锚点 `main@9f8f9c4464b43a14e2867632e8303a17a67fa954`（PR #501 合入后的文档提交）
>
> 日期 `2027-01-02`
>
> 状态 阶段一审阅完成，阶段二文档路线与验收矩阵审阅中

## 1. 目的和状态标记

阶段一只固定数据对象、权威来源、状态语义、关联关系和后续迁移顺序。本文不接入新运行路径，不改变现有产品行为，不访问真实云端，不做数据迁移，也不把本阶段设计直接解释为已经存在的 PI 能力。

本文是远黛本地阶段一补充，沿用现有的 [核心认知架构](CORE_COGNITIVE_ARCHITECTURE.md)、[Agent Harness 设计](AGENT_HARNESS_AND_EVOLUTION.md) 和 [YuanDai × PI 集成契约](YUANDAI_PI_INTEGRATION_CONTRACT.md)。它不替代跨仓库集成契约，也不单方面修改跨仓库契约版本。

本文使用以下状态标记。

| 标记 | 含义 |
|---|---|
| 现状 | 当前代码或现有设计文档可以直接证明 |
| 冻结 | 阶段一确定的边界语义，后续实现必须遵守 |
| 待实现 | 契约需要的对象或规则，当前代码尚未提供 |
| 待验证 | 当前仓库无法证明，必须在后续隔离环境或授权环境验证 |
| 兼容 | 阶段一保留的现有行为，后续迁移必须提供兼容适配 |

本文所称“权威”按数据用途理解。运行时权威负责当前动作和控制，事件权威负责已经发生的事实，长期时间线权威负责跨任务保存，UI 只负责展示投影。

## 2. 总体边界

远黛 Agent Runtime 负责当前请求理解、任务计划、模型调用、工具执行、运行时状态、检查点、验证编排和最终交付。PI 负责经授权的长期任务经历、来源、事件时间线、知识视图、授权治理和撤回后的检索约束。UI 负责把运行时状态和交付结果展示给用户，并把用户操作转交给运行时接口。

远黛不得绕过 PI 的长期记忆写入入口直接维护 PI 的长期权威数据。PI 的历史时间线不能反过来接管远黛的实时调度。任何模型、工具结果、网页内容或 UI 临时状态都不能自行提升权限、改变授权、把候选变成知识或证明任务完成。

跨边界数据必须携带来源、状态、时间和关联 ID。无法提供来源或无法判断适用范围的内容只能作为未验证背景，不能作为执行依据或完成证据。


## 2.1 六类用户结果与阶段一边界的对齐

下面六类是本轮依据 `docs/PRODUCT_VISION.md`、`docs/PRIORITIES.md` 和 `docs/DECISIONS_AND_OPEN_QUESTIONS.md` 归并的用户结果主轴。它们不是新的管理模块，也不替代 `PRIORITIES.md` 的 P0、P1、P2、P3 排序。

| 用户结果主轴 | 阶段一必须守住的边界 | 主要依据 |
|---|---|---|
| 统一身份与关系连续 | Companion 与办事能力共享同一身份、会话连续性和经授权的长期背景；Identity、Turn 和 Grant 不能由模型或客户端临时自造 | [产品愿景](../PRODUCT_VISION.md)、[已确认方向](../DECISIONS_AND_OPEN_QUESTIONS.md) |
| 认识你与记忆连续 | 记忆候选要有证据、适用性和授权，撤回、更正、来源失效和回退可追溯；候选不能在治理前自动作为知识使用 | [记忆范围决策](../decisions/0023-memory-scope.md)、[PI 集成契约](YUANDAI_PI_INTEGRATION_CONTRACT.md) |
| 授权内办事与可靠交付 | Task、ToolCall、ToolResult、VerificationEvidence 和 Delivery 必须可关联；没有有效验证证据不能宣称 `completed` | [近期优先级](../PRIORITIES.md)、[结果优先决策](../decisions/0028-outcome-delivery.md) |
| 模型与工具切换下的能力连续 | 路由可以替换模型或工具适配器，但不能丢失任务状态、身份、授权、原始结果和验证关系；失败和降级要留下可复核事实 | [核心认知架构](CORE_COGNITIVE_ARCHITECTURE.md)、[任务与路由实现](../../yuandai/tasks.py) |
| 在成长且保住旧能力 | Lesson、Review 和方法候选不能自动升级为可执行知识；改进须有独立判分、回归、撤回和版本关系 | [Agent Harness 设计](AGENT_HARNESS_AND_EVOLUTION.md)、[进化路线](../EVOLVE_ROADMAP.md) |
| 交互载体保持同一段关系 | 文字、语音、形象和生活世界都消费同一 Runtime/PI 契约；呈现层不能持有决策、权限、长期记忆或完成状态权威 | [产品愿景](../PRODUCT_VISION.md)、[优先级 P3](../PRIORITIES.md) |

这些主轴是产品结果的交叉检查表。UI、桌面窗口、语音、形象、外部环境、CUA、扬声器和 KR2 不构成本阶段的产品架构阻塞项，它们只在各自获得授权后作为呈现、适配或现场验证范围处理。阶段一不因它们未接入而改变数据边界，也不把其环境证据写成 Runtime、PI 或核心产品能力的完成证据。

## 2.2 当前独立窗口与责任状态

以下状态只依据 2027-01-02 的 Git 分支、任务卡和 scripts/workflow_next.py 输出核对，未把 worker 报告当作事实。未登记工作区只作为现场提示，不能作为完成证据或下一步授权。

| 窗口或来源 | 已核对状态 | 责任与停止点 |
|---|---|---|
| main@9f8f9c4464b43a14e2867632e8303a17a67fa954 | PR #501 已合入，内容是阶段一数据边界文档 | 阶段一审阅已完成；对象命名和停止点作为阶段二文档的前置边界，运行接入仍受阶段一门槛约束 |
| alaxeecc/architecture-audit-20270102 | 当前工作树从 d7f99072917a69986e2f7f4e10f570124ded7c1a 带入文档改动 | 本窗口只维护本文件、DEV_MAP.md 和生成 HTML；定向检查后回报并停止 |
| alaxeecc/phase1-data-boundaries-20270102 | 分支停在 aab40c7852，属于 PR #501 的来源窗口 | PR #501 已由 main 锚点核实，来源分支不再替代主线证据，也不继续派生实现 |
| alaxeecc/phase1-pr501-review | 分支停在 d7f99072917a69986e2f7f4e10f570124ded7c1a | 旧审阅指针，不能覆盖 main@9f8f9c4 的状态 |
| alaxeecc/ui-system-audit-20270102 | 分支指向 9f8f9c4464b43a14e2867632e8303a17a67fa954，工作流扫描标为未登记 | UI 窗口独立推进，不等待、不接管阶段一数据边界，也不构成远黛产品阻塞 |
| TERMINAL-EVENT-META | 任务卡为 review，下一责任人为 coordinator | 只核对其冻结矩阵和定向证据，不改本阶段文档范围 |
| MODEL-ROUTING-STABILITY | 工作流扫描报告任务卡缺失字段，状态无效 | 不把该窗口报告当作当前主线事实，等待任务卡补齐或协调者重新核对 |
| MERGED-RECOVERY / ACCEPTANCE-LOOP | 两张任务卡仍为 review，分别由 main 和 acceptance-loop 责任窗口收口 | 继续按卡上的 next_action 复核，不把 review 当 done，也不阻塞本阶段文档审阅 |

已完成事项包括 PR #501 文档提交进入目标主线、阶段一文档审阅、P1.2 合入核验和 WORKFLOW-FOLLOWUP 的既有收口。当前等待事项包括 MERGED-RECOVERY 与 ACCEPTANCE-LOOP 的卡片收口、TERMINAL-EVENT-META 的独立复核；P1.3 尚未启动。阶段一文档审阅完成前，阶段二清单保持 ⬜，不得派生运行代码或数据迁移。当前门槛已经满足，阶段二路线和验收矩阵进入 🔄 文档审阅与拆卡状态，但不代表运行能力已完成。

## 3. 统一对象定义

### 3.1 Identity

**定义**

`Identity` 表示参与数据产生、读取、执行、验证或授权的主体。主体可以是用户、远黛 Agent、UI 会话、工具服务、验证器或人工审阅者。

**最小字段**

| 字段 | 要求 |
|---|---|
| `identity_id` | 唯一且不可复用的稳定不透明 ID |
| `kind` | `user`、`agent`、`session`、`service`、`verifier` 或 `operator` |
| `source` | 身份登记来源或认证来源 |
| `status` | `active`、`suspended` 或 `revoked` |
| `created_at` | 身份建立时间 |
| `updated_at` | 最近状态变更时间 |

**关联和幂等**

Identity 是 Grant、Scope、Task、Event、ToolCall、VerificationEvidence 和 MemoryProposal 的主体或受益主体。身份登记和状态变更必须以 `identity_id` 幂等。已撤销的身份不能凭旧 ID 继续建立新的有效 Grant。

**现状和待实现**

现状有 `PIClient` 保存的 PI 用户 ID、`Agent.session_id` 和事件中的 `actor`，但没有统一 Identity 对象。统一身份目录和认证绑定属于待实现。阶段一不改变现有登录、会话或本地权限行为。

### 3.2 Turn

**定义**

`Turn` 是一次用户输入到一次运行时交付或等待结果的交互单元。它可以创建一个 Task，也可以只完成澄清、简单回答或 UI 交互。Turn 不等同于模型调用，也不等同于 Task 的全部生命周期。

**最小字段**

| 字段 | 要求 |
|---|---|
| `turn_id` | 唯一且不可复用 |
| `identity_id` | 发起用户或主体 |
| `session_id` | 所属交互会话 |
| `task_id` | 关联任务，可为空 |
| `sequence` | 会话内单调序号 |
| `status` | `open`、`completed`、`failed`、`interrupted` 或 `waiting` |
| `started_at`、`ended_at` | Turn 起止时间，未结束时 `ended_at` 为空 |
| `source` | UI、语音、API 或其他已登记入口 |

**关联和幂等**

一个 Turn 可以关联一个主 Task 和多个只读子操作。Turn 里的事件必须引用 `turn_id`，缺少 Turn ID 的历史事件只能按兼容旧数据处理。相同入口请求若携带同一幂等键，不得重复建立同一 Turn。

**现状和待实现**

现状 `Agent._chat_turn`、`TurnMemory`、`Focus` 和 `session_id` 已表达部分 Turn 语义，但当前事件没有统一 `turn_id` 字段。稳定 Turn ID 和会话序号属于待实现。

### 3.3 Task

**定义**

`Task` 是一个具有目标、约束、交付物和完成判据的工作单元。Task 可以跨多个 Turn 继续，可以有子 Task，但每个子 Task 都必须有自己的 `task_id` 和事件序列。

**最小字段**

| 字段 | 要求 |
|---|---|
| `task_id` | 唯一且不可复用。现状格式为 `tYYYYMMDD-HHMMSS-<随机串>`，子任务使用父 ID 加后缀 |
| `owner_identity_id` | 任务归属主体 |
| `source` | 创建入口、项目或任务来源 |
| `session_id` | 创建任务的会话 |
| `parent_task_id` | 子任务的父任务，可为空 |
| `goal` | 原始目标或其受控摘要 |
| `status` | 见下方状态语义 |
| `created_at`、`updated_at` | 任务时间 |
| `schema` | 任务数据契约版本 |
| `required_deliverables` | 交付物和完成判据引用 |
| `verification_summary` | 验证状态摘要，不替代证据对象 |

**状态语义**

| 状态 | 语义 | 是否可宣称完成 |
|---|---|---|
| `running` | 任务正在执行或等待当前步骤返回 | 否 |
| `completed` | 所有必需交付物有有效通过证据，且没有未处理矛盾 | 是 |
| `failed` | 任务无法完成，或关键步骤/验证失败 | 否 |
| `partial` | 已交付可用部分，但仍有明确未完成项或验证缺口 | 否 |
| `paused` | 因预算、反复障碍或人工决定暂停，后续可恢复 | 否 |
| `stopped` | 用户要求停止当前任务 | 否 |
| `interrupted` | 进程关闭、崩溃或运行通道中断 | 否 |
| `timed_out` | 任务或模型超过时限 | 否 |
| `dismissed` | 用户决定不再继续，历史仍保留 | 否 |

`waiting` 是交互层的语义类别。现有代码使用 `paused`、`stopped`、`interrupted` 或 `timed_out` 表示不同等待原因，阶段一不新增运行时状态常量。没有验证证据时，Task 不能进入 `completed`，只能进入 `failed`、`partial` 或根据阻塞原因进入可等待状态。

**关联和幂等**

Task 关联 Turn、Event、ToolCall、ToolResult、VerificationEvidence、MemoryProposal 和 Delivery。Task 状态变更必须由追加的生命周期 Event 驱动或可由事件重建。重复接收同一 `task_id` 和同一事件 ID 不得生成第二份任务历史。

**现状**

`yuandai/tasks.py` 已有 `TaskRun`、`TaskStore`、上述状态常量、`meta.json`、`events.jsonl`、`checkpoint.json` 和 `task_id`。现有 `meta.json` 是本地任务概况，长期任务经历的权威保存方在现有代码注释中仍标为 PI，PI 接入状态不在本阶段重新判定。

### 3.4 Event

**定义**

`Event` 是不可变的、按任务追加的事实记录。Event 描述发生过什么，不描述下一步应该发生什么。计划、模型判断和工具结果可以产生 Event，但 Event 本身不能授予权限。

**最小字段**

| 字段 | 要求 |
|---|---|
| `event_id` | 全局可识别且不可复用。现状为 `task_id:seq` |
| `schema` | 事件契约版本。现状为 `yuandai.task_event/0.1` |
| `source` | 产生事件的运行时、服务或适配器 |
| `task_id` | 所属任务 |
| `turn_id` | 所属 Turn，旧事件可为空 |
| `session_id` | 所属会话 |
| `seq` | Task 内单调连续序号 |
| `ts` | 事件发生时间 |
| `type` | 稳定事件类型 |
| `actor` | 产生主体 |
| `ingest_status` | `local`、`accepted` 或 `rejected`，只描述接收状态，不改写事件事实 |
| `data` | 经脱敏的事件载荷 |
| `idempotency_key` | 重试去重键，待实现时必须稳定 |

**当前事件命名**

当前代码已经使用 `task.started`、`task.resumed`、`task.interrupted`、`task.completed`、`task.failed`、`task.stopped`、`task.paused`、`task.timed_out`、`task.partial`、`task.dismissed`、`tool.called`、`tool.finished`、`model.failed`、`model.fallback`、`model.escalated`、`verification.finished`、`plan.updated`、`check.recorded` 和 `cap.*` 等事件。阶段一沿用这些名称，新增事件必须说明来源、状态和兼容关系。

**幂等和排序**

同一 `event_id` 的重复追加必须得到同一结果，不能重复改变历史。跨服务传输允许至少一次投递，接收方必须按 `event_id` 去重并检查 `seq` 缺口、重复和乱序。事件写入失败不能伪称已经进入长期时间线。

**现状**

`TaskRun.event()` 生成 `schema`、`event_id`、`task_id`、`session_id`、`seq`、`ts`、`type`、`actor` 和脱敏 `data`，写入 `events.jsonl`。事件记录失败目前不会让任务本身失败。这个兼容行为阶段一保留，但后续 PI 对账必须显式呈现记录缺口。

### 3.5 ToolCall

**定义**

`ToolCall` 表示 Agent 或受控执行器请求执行一次工具。ToolCall 是动作意图和执行尝试，不能把模型给出的参数当作已执行结果。

**最小字段**

| 字段 | 要求 |
|---|---|
| `tool_call_id` | 唯一且不可复用。现状工具消息使用 `call_id` |
| `task_id`、`turn_id` | 所属 Task 和 Turn |
| `tool_name` | 工具注册名 |
| `source` | 工具注册表或执行适配器来源 |
| `arguments` | 经 Schema 校验和敏感过滤的参数摘要或引用 |
| `requested_by` | 发起主体 |
| `grant_ids`、`scope` | 本次调用使用的授权和范围 |
| `requested_at`、`started_at` | 请求和执行开始时间 |
| `status` | `requested`、`started`、`finished`、`failed`、`abandoned` 或 `wound_down` |
| `idempotency_key` | 有副作用的调用必须提供 |

工具调用只能使用当前有效的 Grant 和 Scope。工具输出里的网页、文件或服务文本属于不可信输入，不能修改工具权限或任务授权。

**现状**

`Tool` 数据类已经有 `name`、`description`、`parameters`、`read_only`、`bookkeeping`、`timeout`、`impact`、`winds_down` 和 `when_to_use`。`agent.py` 的 `tool.called` 事件已记录 `name`、`call_id`、参数摘要和 `read_only`。统一 Grant、Scope 和跨调用幂等键属于待实现。

### 3.6 ToolResult

**定义**

`ToolResult` 是一次 ToolCall 的真实观察结果。它必须区分成功、失败、未知结果、取消、超时和已收尾，不能用空字符串或模型复述代替。

**最小字段**

| 字段 | 要求 |
|---|---|
| `tool_result_id` | 唯一且不可复用 |
| `tool_call_id` | 对应 ToolCall |
| `task_id`、`turn_id` | 所属上下文 |
| `status` | `succeeded`、`failed`、`unknown`、`cancelled`、`timed_out` 或 `wound_down` |
| `observed_at` | 结果观测时间 |
| `exit_code` 或 `error_code` | 可用时记录 |
| `output_ref` 或 `output_preview` | 受控结果引用或短摘要 |
| `effect_summary` | 可观察副作用摘要 |
| `content_digest` | 结果完整性摘要，若存在长输出 |
| `source` | 执行后端或服务来源 |

**幂等**

同一 ToolCall 的重试必须先查询是否已经产生 ToolResult。对有副作用的工具，未知结果时不得盲目重新执行。重复读取可以依据工具的 `read_only` 语义重做，但仍要追加新的尝试 Event。

**现状**

`tool.finished` 已记录 `name`、`call_id`、`ok`、`unknown`、`result_preview`、`result_chars` 和耗时。现状没有独立 `tool_result_id`、统一 `status` 枚举或副作用摘要字段，属于待实现。

**原文保留和复盘关系**

ToolResult 的原文权威属于当前 Task 的完整消息和 checkpoint。现有 `agent.py` 将工具消息以 `role=tool` 和完整 `content` 放进 `_task_messages`，`task_recall` 可以按 Task、step 或 query 取回原文。`tool.finished` 事件只保存受控 `result_preview` 和 `result_chars`，不能替代完整结果。

复盘可以使用 `thinking.Digest` 的有界摘要。当前 Digest 保留工具名、参数要点和每个结果的短预览，默认最多 5000 字，并把中间内容压缩掉。摘要只服务于复盘输入，必须保留对应 `tool_call_id`、Event 或 checkpoint step 的来源引用。复盘结论、Lesson 和 VerificationEvidence 都不能把 Digest 当成原文权威。

需要验证的主张必须引用原始 ToolResult 或受控 Artifact。VerificationEvidence 可以保存短摘录、`content_digest` 和 `source_refs`，但读取者必须能够从这些引用回到原文。原文不可读、只有摘要或摘要与原文不一致时，证据只能是 `inconclusive` 或 `failed`，不能凭复盘文本通过完成硬门槛。

### 3.7 VerificationEvidence

**定义**

`VerificationEvidence` 是针对任务目标、交付物或中间主张的可审计验证证据。它记录观察和判定依据，不记录模型的隐藏思维过程。

**最小字段**

| 字段 | 要求 |
|---|---|
| `evidence_id` | 唯一且不可复用 |
| `task_id`、`turn_id` | 所属上下文 |
| `subject_refs` | 被验证的交付物、事件、工具结果或主张 |
| `source` | 产生证据的验证通道 |
| `method` | 测试、文件状态、外部来源、计算复核、人工复核或其他登记方法 |
| `verifier_identity_id` | 产生验证的主体 |
| `verdict` | `passed`、`failed`、`inconclusive` 或 `stale` |
| `checks` | 实际检查项及结果 |
| `observed_at`、`created_at` | 观测和记录时间 |
| `source_refs`、`artifact_refs` | 可回查来源和产物 |
| `content_digest` | 证据内容的完整性摘要 |
| `scope` | 证据适用的环境、版本和边界 |
| `reason`、`problems` | 失败或限制的结构化说明 |

证据必须覆盖必需交付物，且适用范围必须包括当前任务环境和版本。仅有模型自评、最终回答或 UI 显示不能单独构成通过证据。证据失效、来源变化或适用范围不一致时，任务不能继续使用它宣布完成。

**现状**

当前代码有 `verification.finished` 事件，载荷包括 `verdict`、`reason`、`problems`、`checks`、`by_model` 和可选的 `rechecked`。`checkpoint.json` 还可以保存 `document_proofs`。现状仍缺少统一证据 ID、来源引用和完整性摘要，且部分简单澄清路径会直接完成任务而不产生验证事件。这些是兼容缺口，阶段一不在运行路径修复。

VerificationEvidence 与复盘的关系是单向引用。复盘可以提出“继续”“换方向”“暂停”或“停止”的建议，验证器仍要依据原始 ToolResult、Artifact、任务要求和独立检查形成证据。Review 的方向字段不能替代 `verdict`，Review 的短文本也不能替代 `source_refs`、`artifact_refs` 或原始结果完整性摘要。

### 3.8 MemoryProposal

**定义**

`MemoryProposal` 是从当前 Turn、Task Event 或外部来源提出的长期知识候选。候选是待治理输入，不能自动成为可用知识。

**最小字段**

| 字段 | 要求 |
|---|---|
| `proposal_id` | 唯一且不可复用 |
| `proposed_by` | 提案主体 |
| `source` | 候选来源类型，例如 `turn`、`task_event`、`artifact` 或 `manual` |
| `content` | 候选内容或受控引用 |
| `kind` | 现有记忆类别或后续 PI 类别 |
| `source_refs` | 产生候选的 Task、Turn、Event 或 Artifact |
| `evidence_refs` | 支持候选的原话、工具结果或验证证据 |
| `applicability` | 主体、项目、时间、条件和排除范围 |
| `grant_ids`、`scope` | 提案和后续使用所需授权 |
| `status` | `candidate`、`accepted`、`rejected`、`withdrawn`、`superseded` 或 `expired` |
| `created_at`、`updated_at` | 提案时间 |
| `idempotency_key` | 重试去重键 |

**硬规则**

候选只有在证据存在、适用性明确、授权有效并完成规定的接受或审核后，才能形成可供普通检索使用的 KnowledgeView。候选、来源事件和最终知识视图必须保持可回查关系。候选被拒绝或撤回后，普通检索不能把它重新作为知识返回。

**现状和兼容关系**

现有 `Memory` 字段包括 `content`、`tags`、`source`、`created_at`、`id`、`status`、`events`、`kind`、`evidence`、`via` 和 `replaces`。`remember()` 当前通过 `add_checked()` 直接写入本地 `Memory`，成功记录通常是 `active`。这表示现有实现尚未形成独立的 Proposal 与 KnowledgeView 两层。阶段一只冻结两层语义，不改变当前记忆候选的写入行为。后续迁移必须先提供兼容适配和独立回归，再决定如何映射旧 `Memory`。

### 3.9 KnowledgeView

**定义**

`KnowledgeView` 是经治理后供当前任务读取的只读知识投影。它不是原始事件、不是候选草稿，也不是 UI 文本。

**最小字段**

| 字段 | 要求 |
|---|---|
| `knowledge_view_id` | 唯一且不可复用 |
| `record_id`、`version` | 对应长期知识记录和版本 |
| `source` | 知识记录所在的长期存储或治理域 |
| `content` | 可供上下文使用的内容 |
| `source_refs`、`evidence_refs` | 原始来源和证据引用 |
| `applicability` | 适用主体、范围、条件、有效时间和排除条件 |
| `standing` | `accepted`、`candidate`、`denied`、`superseded` 或 `unknown` |
| `grant_ids`、`scope` | 本次读取的授权依据 |
| `revocation_state` | 当前撤回状态快照 |
| `retrieved_at`、`as_of` | 读取和内容时间 |

普通检索只能返回 `standing=accepted`、当前适用、授权有效且 `revocation_state` 没有生效撤回的视图。历史审计可以在额外授权下看到被否定或撤回的记录，但不能把它们当作普通上下文依据。

**现状和待实现**

现有 `FileMemoryService.search()` 只返回 `status=active` 的 `Memory`。这是“撤回后普通检索失效”在本地记忆路径上的已有行为，但它不是统一 KnowledgeView 契约。PI 侧的统一视图、适用性判定和撤回屏障属于待实现和待验证。

### 3.10 Grant

**定义**

`Grant` 是授权主体在限定范围内执行读取、写入、调用、验证或交付动作的可审计授权记录。身份存在不等于拥有 Grant。

**最小字段**

| 字段 | 要求 |
|---|---|
| `grant_id` | 唯一且不可复用 |
| `subject_identity_id` | 被授权主体 |
| `issuer_identity_id` | 授权主体 |
| `source` | 授权签发入口或策略域 |
| `purpose` | 明确用途 |
| `scope` | 资源、动作、项目、Task、数据类别和环境范围 |
| `issued_at`、`expires_at` | 授权有效时间 |
| `status` | `active`、`suspended`、`revoked` 或 `expired` |
| `revocation_ref` | 撤销记录引用，可为空 |
| `constraints` | 审批、预算、频率、只读或人工确认条件 |
| `created_at`、`updated_at` | 记录时间 |

Grant 必须按最小权限发放，按用途和范围核对，不能由工具结果、模型输出或 UI 临时状态自行扩大。撤销 Grant 后，后续读取和动作必须重新检查，不能使用旧缓存继续作为有效授权。

**现状和待实现**

现有代码分散使用 `allow_shell`、`allow_read_outside_root`、`allow_write_outside_root`、工具 `read_only`、`impact`、本地确认和 PI 登录状态等权限信号，尚无统一 Grant 对象。统一授权目录属于待实现。

### 3.11 Scope

**定义**

`Scope` 是 Grant、KnowledgeView、VerificationEvidence 和 ToolCall 使用的受限适用范围。Scope 同时限定资源和用途，不能只写一个用户 ID。

**最小字段**

| 字段 | 要求 |
|---|---|
| `scope_id` | 唯一且不可复用 |
| `source` | 范围生成入口或策略域 |
| `owner` | 所属 Identity 或项目 |
| `status` | `active`、`suspended`、`expired` 或 `revoked` |
| `resources` | 可读取或操作的资源集合 |
| `actions` | `read`、`propose`、`use`、`execute`、`verify` 或 `deliver` |
| `purpose` | 当前用途 |
| `task_ids`、`project_ids` | 任务和项目边界，可为空但不能隐式扩张 |
| `data_classes` | 允许的数据类别和敏感级别 |
| `valid_from`、`valid_until` | 时间范围 |
| `conditions` | 适用条件和排除条件 |

Scope 的判断必须是可审计的。任务历史 ID、相同用户身份或同一设备本身都不能自动替代 Scope。

**现状和待实现**

`turn_scope.py` 和 `Focus` 表达当前请求的适用范围，`precheck.py` 表达高影响动作前的条件核对。它们不是跨模块授权 Scope。统一 Scope 属于待实现。

### 3.12 RevocationState

**定义**

`RevocationState` 表示某个对象或授权被撤回、否定、暂停或替代后的当前可用性。撤回是可审计的状态变更，不是静默删除。

**最小字段**

| 字段 | 要求 |
|---|---|
| `revocation_id` | 唯一且不可复用 |
| `target_ref` | 被撤回的 MemoryProposal、KnowledgeView、Grant 或其他对象 |
| `source` | 撤回请求的入口或治理域 |
| `requested_by` | 提出撤回的主体 |
| `reason` | 撤回理由 |
| `status` | `active`、`restored`、`superseded` 或 `rejected` |
| `requested_at`、`effective_at`、`updated_at` | 撤回时间 |
| `evidence_refs` | 支持撤回的原话、事件或审阅证据 |
| `scope` | 撤回适用的范围 |

`status=active` 时，目标不得出现在普通知识检索、默认上下文组装或普通工具建议中。历史审计可以保留原始内容和撤回经过。恢复必须是新的、有来源的授权动作，不能由缓存刷新或重复提案自动恢复。撤回 Grant 后，新 Grant 也必须重新签发，旧 Grant 不自动恢复。

**现状**

现有记忆使用 `status=negated`、`events`、`negate()`、`restore()` 和 `replaces` 表达部分撤回、否定和更正。普通本地搜索会跳过非 `active` 记忆。统一的 RevocationState 对象和跨对象撤回屏障属于待实现。

### 3.13 项目 Plan、Review 和 Lessons

这组对象属于本地项目运行域，当前由 `yuandai/ventures.py` 管理。它们与 Task Event、MemoryProposal 和 KnowledgeView 保持来源关联，不能互相冒充长期 PI 知识。

| 对象 | 权威来源 | 当前状态 | 关联关系和规则 |
|---|---|---|---|
| 项目 Plan | 当前代码的 `data/ventures/ventures.json` 中对应项目的 `plan` 字段 | 随项目保存，当前没有独立版本状态 | 由 `venture_id` 归属。每次 `run_session` 生成的本段思路通过任务消息和 checkpoint 进入该段 Task 记录，引用项目 Plan 和本段任务。 |
| Review | 同一项目记录的 `reviews` 列表 | 当前每个项目保留最近 5 条，记录 `{t, text, direction}` | 由 `venture_id` 归属。Review 必须关联本段的 Plan、Task、工具结果摘要和最终运行状态。当前代码只保存时间、文本和方向，缺少稳定 `review_id`、`task_id`、`plan_ref` 和 `tool_result_refs`，这些字段属于待实现。 |
| Lessons | `data/ventures/lessons.json`，由 `Ventures.lessons_path` 读取和原子替换 | 当前文件中存在的条目视为可显示经验，去重后最多保留 12 条 | 每条当前记录为 `{t, text, from}`，其中 `from` 是来源 `venture_id`。Lesson 只能由 Review 的 `lesson` 字段派生，必须能回查 Review、Task、ToolResult 和 VerificationEvidence。 |

当前仓库没有名为 `plan/review/lessons.json` 的独立文件。若后续将这个路径作为契约中的逻辑分组，权威仍按上表分别落在项目记录、项目复盘列表和共享经验文件，不能把它解释为一个新的 PI 存储或 Memory 文件。

Plan、Review 和 Lesson 的目标字段应至少补充 `plan_id` 或稳定版本、`review_id`、`lesson_id`、`venture_id`、`task_id`、`source_refs`、`evidence_refs`、`status`、`created_at` 和 `updated_at`。目标状态建议使用 `draft`、`active`、`recorded`、`withdrawn`、`superseded` 和 `expired`，但现有代码尚未实现这些显式状态，当前兼容映射以文件存在、项目归属、时间、方向和来源编号为准。

Review 文本中的方向是建议结果。它不能单独改变项目状态，也不能把 Lesson 自动提升为 KnowledgeView。状态转换必须由项目控制动作和生命周期 Event 记录，经验使用仍需走证据、适用性和授权规则。

## 4. 权威来源和状态关系

### 4.1 四类持久状态

| 数据 | 权威来源 | 可做什么 | 不能做什么 |
|---|---|---|---|
| 任务运行状态 | Agent Runtime 的 `TaskRun` 和当前任务状态投影 | 决定下一步、停止、恢复、重试和运行锁 | 不能替代长期历史，也不能凭自己证明结果正确 |
| 任务 Event 账本 | 当前运行产生的不可变事件序列 | 重建当前任务发生过什么，检查顺序和缺口 | 不能通过修改旧事件静默改写历史 |
| 本地 checkpoint | 当前 Task 的最近可恢复快照 | 恢复消息、计划和待处理上下文 | 不能授权动作，不能替代事件，也不能作为完成证据 |
| PI 长期时间线 | PI 已确认持久化的 Task Event 和关联 Artifact | 跨会话查询、审计、历史关系和治理 | 不能直接控制当前 Runtime，不能把摘要当原始经历 |
| UI 临时状态 | 当前 Runtime 通过 API/SSE/WebSocket 发出的投影 | 显示进度、草稿、等待、错误和按钮状态 | 不能直接写 Task 状态、Grant、Memory 或 VerificationEvidence |

### 4.2 关系规则

1. Runtime 先产生 Event，再由本地任务账本保存。PI 时间线只有在收到可核对的持久化确认后，才称为长期已保存。
2. checkpoint 必须引用 `task_id`、对应 `seq` 和保存时间。恢复时要重新核对事件尾部、工具副作用、授权和当前环境，不能直接重放未知副作用调用。
3. PI 时间线保留事件顺序、失败、重试、验证和交付关联。派生摘要、KnowledgeView 和统计都必须能回到原始 Event 或 Artifact。
4. UI 可以显示“同步中”“未同步”“验证失败”或“等待处理”，但 UI 的显示结果不能反向改变权威状态。
5. Outbox、`tasks_sent.json` 和回执是传输缓冲及发送账本。它们不能成为第二份长期知识库，也不能把未确认发送当作 PI 已持久化。
6. 发生冲突时，当前运行控制以 Agent Runtime 为准，已经发生的长期历史以 PI 已确认时间线为准，UI 以最新可读取的 Runtime 投影为准。冲突必须追加诊断事件，不能静默覆盖。

### 4.3 当前代码对照

现状 `tasks.py` 在 `data/tasks/<task_id>/events.jsonl` 追加事件，在 `checkpoint.json` 原子保存检查点，在 `meta.json` 保存列表页使用的任务概况。`pi_cloud.py` 的 `TaskShipper` 按事件顺序调用 `pi_task_append`，以 `event_id` 去重，并把发送进度记入 `tasks_sent.json`。本阶段不访问真实 PI，不把本地替身、测试 shim 或客户端代码描述为真实长期服务验收证据。

## 5. 模块输入输出边界

| 模块 | 输入 | 输出 | 权威责任 | 边界限制 |
|---|---|---|---|---|
| Agent 判断 | Turn、Task 状态、允许的 KnowledgeView、工具目录、Grant、Scope、模型路由结果 | 结构化计划、动作意图、MemoryProposal、验证请求或交付请求 | 当前目标理解和决策 | 不能凭模型文本改变 Grant 或把候选当知识 |
| 记忆接入 | 查询、Task/Turn、Grant、Scope、撤回状态和候选来源 | KnowledgeView、提案回执、拒绝原因和来源引用 | PI 长期知识治理 | 不返回无证据、超范围或已撤回的普通知识 |
| 任务运行 | 用户请求、Agent 决策、工具结果、验证结果 | Task 状态、Event、checkpoint、Delivery 输入 | 当前运行控制和恢复 | 不把 checkpoint 当历史或权限 |
| 工具执行 | ToolCall、工具 Schema、Grant、Scope、执行环境 | ToolResult、Artifact 引用和 Tool Event | 真实动作和结果观测 | 不接受外部内容改变权限，不盲目重做未知副作用 |
| 模型路由 | Task 类型、能力需求、预算、隐私和可用模型 | 路由决定、模型响应、失败/回退 Event | 模型资源选择 | 不能声明任务成功，不能签发授权 |
| 验证交付 | 交付物、目标、要求、工具结果、Artifact 和验证规则 | VerificationEvidence、任务状态建议和问题列表 | 结果是否满足目标的独立判定 | 模型自评不能单独完成硬门槛 |
| UI 展示 | Runtime 投影、Event、VerificationEvidence 摘要和同步状态 | 用户可见文本、按钮和停止/恢复请求 | 临时展示和用户交互 | 不直接写长期权威，不凭显示结果完成任务 |

### 5.1 项目中的 Pro 与 Flash 边界

项目分段的既有约束是 `pro` 只负责想和复盘，`flash` 负责执行。`pro` 在 `thinking.think` 中给出本段计划，在 `thinking.review` 中对照执行记录复盘。它不能调用项目工具、写项目文件、记项目日志、改变项目状态或直接产生交付物。项目 Agent 的 `chat` 和工具调用继续由日常执行模型承担，历史上该角色称为 `flash`。

这条约束只冻结 `thinking.py` 和 `ventures.run_session` 这条项目分段链路。它不改写通用模型路由、检查员、后台任务或用户明确选择的其他模型配置。`model.escalated` 等通用路由事件仍按各自契约记录，不能被解释为项目复盘链路自动把执行切换到 `pro`。

复杂任务模型未配置时，`think` 和 `review` 跳过，项目仍按原有单模型流程执行，计划注入、复盘保存、Lesson 写入和新增状态转换都不发生。`pro` 调用失败时，当前 `thinking.think()` 和 `thinking.review()` 会吞异常并返回空字符串或空对象，`ventures.run_session` 继续既有日常流程，但不会持久化失败原因、异常类型或可回查的失败 Event。因而“继续执行”是现状兼容行为，“记录可审计的失败或缺失原因”只是待实现契约，不能写成当前能力；后续实现必须在不改变单模型继续执行语义的前提下补齐持久化和引用关系。

模块之间只传稳定契约对象和引用。不得把内部数据库表、内存对象、UI DOM 状态或模型提示词当跨边界 API。

## 6. 记忆和撤回契约

### 6.1 候选不等于知识

MemoryProposal 的产生只证明“有人提出了一个候选”。普通使用至少需要三项依据同时成立。

1. **证据**。候选必须引用原话、Task Event、ToolResult、Artifact 或 VerificationEvidence。摘要不能替代来源。
2. **适用性**。必须知道候选适用于谁、哪个项目或任务、哪些条件、什么时间，以及哪些情况排除。范围不明时只能保留为背景或待审核候选。
3. **授权**。当前读取者、Task、用途和数据类别必须有有效 Grant 与 Scope。历史记录 ID 不能作为永久访问凭据。

通过治理后形成 KnowledgeView，使用方仍必须保留 `knowledge_view_id`、版本、来源引用、证据引用、适用性和授权依据。没有这些信息的纯文本不能作为可审计知识输入。

### 6.2 普通检索和撤回

普通检索只返回当前有效、适用、已接受且授权允许的 KnowledgeView。`RevocationState.status=active`、Memory `status=negated`、Proposal `status=withdrawn` 或 superseded 的对象不能作为普通检索结果、默认系统提示或工具建议。

撤回后可以保留历史审计视图。审计视图必须显式标明撤回状态和读取授权，不能被普通上下文装配路径复用。撤回、恢复、更正和替代都追加新的状态事件，不能静默改写原文和原始证据。

### 6.3 与当前记忆行为的兼容关系

阶段一不改变 `remember`、`correct_memory`、自动整理、`Memory.status`、本地文件和 PI 同步现有行为。当前 `Memory` 的 `source`、`evidence`、`via`、`replaces` 和否定事件继续按现有代码运行。Proposal 与 KnowledgeView 的独立生命周期、PI 侧撤回屏障和适用性授权检查必须在后续阶段以适配层和专项测试落地，不能在本文发布后被默认为已经接入。

### 6.4 Review 方向和项目状态转换

Review 先产出建议，项目控制动作再提交状态变更。以下转换冻结了四种方向的边界。

| Review 方向 | 项目状态转换 | 必须保留的关联 | 当前代码对照 |
|---|---|---|---|
| `继续` | 保持 `running`，生成下一段 `run_session`。项目原有 `plan`、Review 历史和 Lessons 继续可读。 | 当前 Review、原始 ToolResult、下一段计划和 `venture_id` | `thinking.review` 只返回方向，`run_session` 不自动改状态，项目保持现状继续排程。 |
| `换方向` | 先用 `start_venture` 创建新项目，再用 `venture_finish(decision=pivot)` 将旧项目置为 `stopped`，写入 `ended_at`、`end_why` 和 `decision=pivot`。 | 旧项目、Review、证据、新项目和 `origin=从项目 <旧 id> 来的` | `Ventures.finish` 已实现旧项目结束和新项目来源约定，创建新项目仍需由执行链路显式调用。 |
| `暂停` | 用 `venture_control(action=pause)` 将项目置为 `paused`，写入 `paused_why`，保留计划、Review、工具结果和 Lessons，等待恢复。 | 暂停原因、触发 Review、当前 Task 和项目 ID | 当前 `thinking.review` 解析器不产生 `暂停`，暂停由显式控制动作处理。Review 到暂停的自动适配属于待实现。 |
| `停止` | 用 `venture_finish(decision=stop)` 将项目置为 `stopped`，写入 `ended_at` 和 `end_why`，保留完整历史，不创建新项目。 | 停止理由、Review、验证证据、任务和项目 ID | `Ventures.finish` 已实现 `stop`。Review 只提供建议，不能直接改变状态。 |

`继续` 不能把已经 `stopped` 的项目静默复活。已暂停项目的恢复必须使用 `venture_control(resume)`，已停止项目若要重新尝试应创建新项目或由明确的恢复契约重新打开，并追加来源事件。`换方向`、`暂停` 和 `停止` 都不能删除原计划、原始 ToolResult、Review 或 VerificationEvidence。

当前运行路径没有统一的 Review 状态转换事件，也没有稳定 `review_id`。阶段一先固定上述映射，后续实现必须为建议、控制动作和最终状态分别追加 Event，并让 UI 展示中间的“建议”和已经提交的“状态”两个事实。

## 7. 任务完成硬门槛

Task 只有在以下条件同时满足时才能进入 `completed`。

1. 必需交付物已经产生，并且每项都能通过 `subject_refs` 关联到实际 Artifact、文件、回答或外部结果。
2. 每项必需交付物至少有一条对应的 `VerificationEvidence`，其 `verdict=passed`，来源和方法可回查。
3. 证据的 `scope` 覆盖当前任务、版本、环境和用户要求，且 `observed_at` 之后没有已知会使其失效的变化。
4. 没有未处理的 `failed`、`unknown`、`inconclusive`、序列缺口、未同步关键事件或未解决的交付问题。
5. 需要独立检查时，证据不能只来自执行同一动作的模型自评。`by_model=true` 可以作为辅助证据，但不足以单独通过硬门槛。
6. 最终交付引用任务状态和证据摘要，不能只依据 UI 显示或模型一句“完成了”。

缺少证据时，Task 只能进入以下结果之一。

| 情况 | 结果 |
|---|---|
| 已有部分交付，剩余项或验证项明确缺失 | `partial` |
| 关键动作或验证失败，无法继续 | `failed` |
| 等待用户授权、外部服务、环境恢复或人工检查 | `paused`、`stopped`、`interrupted` 或 `timed_out`，并记录等待原因 |

“模型给出了回答”只表示有输出，不表示任务完成。当前代码已有 `verification.finished` 和部分交付审查路径，但硬门槛尚未在所有入口统一强制。阶段一记录该差距，不修改运行逻辑。

## 8. 兼容迁移顺序

后续实现应按以下顺序推进，每一步单独核对兼容性和回滚点。

1. **文档和命名冻结**。维护本文件、现有 PI 集成契约和代码命名对照。任何新字段先进入契约审查，不直接写入运行路径。
2. **离线结构化示例和只读检查**。在合成数据上校验 ID、状态、关联、时间、撤回屏障、事件序列和幂等规则。检查器不得连接真实 PI、生产服务或凭据。
3. **兼容适配层**。为现有 `TaskRun`、`Memory`、`Tool`、模型路由和验证结果提供只读映射，保留旧字段和旧文件格式。适配层先输出诊断，不改变行为。
4. **事件和检查点对账**。只在本地隔离环境验证事件连续性、checkpoint 恢复前核对、未知副作用处理和 `tasks_sent.json` 发送前缀。缺口必须可见，不能伪造同步成功。
5. **MemoryProposal 与 KnowledgeView 双层试验**。先用合成候选和禁网 PI 替身验证证据、适用性、授权和撤回后的普通检索失效。现有 `remember` 行为保持兼容，直到迁移方案有独立验收和明确授权。
6. **PI 事件时间线接入**。先做只读或禁用适配，再做受控写入。真实云端、生产服务、身份凭据和迁移都需要单独授权与验证，不能由阶段一文档自动开启。
7. **完成硬门槛接入**。在所有正常入口、恢复入口、子任务入口和澄清入口补齐 VerificationEvidence 关联和回归测试，再决定是否把 `completed` 约束接入运行时。
8. **UI 映射最后接入**。UI 只消费稳定投影，保留旧字段兼容和临时状态，不把 UI 状态写回权威对象。

任何一步发现撤回失效、越权读取、事件丢失、未知副作用被重复执行或完成状态无证据，停止扩大范围，保留失败证据和回滚点。

## 9. 阶段一明确不改变的行为

本阶段不修改或接入以下内容。

- `server.py`、`agent.py`、`memory.py`、`memory_keeper.py`、`tasks.py`、`tools.py`、`routing.py` 的运行逻辑
- Web UI、桌面窗口、语音、更新流程和任何现有产品入口
- 当前记忆候选的写入、自动整理、搜索、否定、恢复和同步行为
- 当前任务状态常量、事件写入格式、checkpoint 文件格式和 UI 现有状态流
- 现有模型选择、自动回退、模型调用和工具执行路径
- 真实云端、生产服务、凭据、KR2、CUA 和扬声器环境
- 数据迁移、数据库迁移、出包、部署、发布、推送、PR 和合并

本文件中的新对象和新硬门槛都只是阶段一冻结的契约目标。没有实现、测试和授权证据时，不能在状态、UI、发布说明或任务交付中写成已接入。

## 10. 阶段一验收清单

### 文档完整性

- [x] 已定义 Identity、Turn、Task、Event、ToolCall、ToolResult、VerificationEvidence、MemoryProposal、KnowledgeView、Grant、Scope 和 RevocationState。
- [x] 每个对象都有最小字段、唯一 ID、来源、状态、时间、关联关系和幂等要求。
- [x] 已明确任务 Event、checkpoint、PI 长期时间线和 UI 临时状态的权威关系。
- [x] 已写出 Agent 判断、记忆接入、任务运行、工具执行、模型路由、验证交付和 UI 展示的输入输出边界。
- [x] 已写出候选、证据、适用性、授权、KnowledgeView 和撤回后的普通检索规则。
- [x] 已写出无验证证据时的完成硬门槛和失败、部分完成、等待处理结果。
- [x] 已写出兼容迁移顺序和本阶段不改变的现有行为。
- [x] 已明确项目 Plan、Review、Lessons 的当前权威文件、状态和关联关系。
- [x] 已明确项目链路中 `pro` 只负责想和复盘，`flash` 负责执行的边界。
- [x] 已明确工具结果原文、Digest 复盘摘要和 VerificationEvidence 之间的保留与引用关系。
- [x] 已明确没有复杂任务模型或 `pro` 失败时保持原有单模型行为的规则。
- [x] 已明确 Review 的继续、换方向、暂停和停止分别对应的项目状态转换。
- [x] 已写出阶段一停止点，防止文档完成后直接扩大开发范围。

### 命名和现状核对

- [x] 与 `yuandai/tasks.py` 的 `TaskRun`、`TaskStore`、任务状态、事件字段和 checkpoint 文件名对齐。
- [x] 与 `yuandai/agent.py` 的 `StepRecord`、`RunResult`、`tool.called`、`tool.finished` 和 `verification.finished` 对齐。
- [x] 与 `yuandai/memory.py` 和 `yuandai/memory_tools.py` 的 `Memory` 字段、`source`、`evidence`、`via`、`replaces`、`active`、`negated`、`remember` 和 `correct` 对齐。
- [x] 与 `yuandai/tools.py` 的 `Tool` 字段、`call_id`、`read_only`、`impact`、`when_to_use` 和 `winds_down` 对齐。
- [x] 与 `yuandai/pi_cloud.py` 的 `outbox.jsonl`、`receipts.jsonl`、`tasks_sent.json`、`TaskShipper`、`pi_task_append` 和 `event_id` 幂等描述对齐。
- [x] 与 `yuandai/ventures.py` 的 `ventures.json`、项目 `plan`、`reviews`、`lessons.json`、`venture_control` 和 `venture_finish` 对齐。
- [x] 与 `yuandai/thinking.py` 和 `run_session` 的 `think`、`review`、`Digest`、`strong_llm` 及单模型兼容分支对齐。
- [x] 已记录当前 Review 没有稳定 ID、Digest 只有有界预览、Review 不能自动改变项目状态等实现缺口。
- [x] 无法由当前代码证明的统一 Identity、Turn ID、Grant、Scope、MemoryProposal、KnowledgeView、RevocationState、跨模块硬门槛和真实 PI 长期验收已标为待实现或待验证。

### 本阶段停止点

阶段一在以下条件全部满足后停止，交由协调者审阅。停止后不得直接实现适配层、迁移、PI 写入、UI 接线或完成门槛，除非另有明确任务授权。

- [ ] 协调者确认对象命名、权威关系和状态语义。
- [ ] 协调者确认 `MemoryProposal` 与当前 `Memory` 兼容迁移的方向。
- [ ] 协调者确认完成硬门槛中需要独立验证的入口集合。
- [ ] 协调者确认 Plan、Review、Lessons、Pro/Flash、工具原文保留和 Review 状态转换补充契约。
- [ ] 后续阶段有独立任务卡、隔离工作区和验证矩阵。


## 11. 下一阶段文档维护清单

阶段一停止点通过前，只维护契约文档、代码对照和验收矩阵，不接入运行路径。协调者审阅通过后，下一阶段按以下顺序更新文档，每项都要保留主线 SHA、适用范围、责任窗口和停止点。

1. **对象与代码入口对照**。把 Identity、Turn、Task、Event、ToolCall、ToolResult、VerificationEvidence、MemoryProposal、KnowledgeView、Grant、Scope 和 RevocationState 逐项映射到 `yuandai/agent.py`、`tasks.py`、`tools.py`、`routing.py`、`memory*.py`、`pi_cloud.py` 和 API 入口，分开记录现状、兼容字段和待实现字段。
2. **任务账本与 PI 时间线权威关系**。维护本地 `TaskStore`、`events.jsonl`、`checkpoint.json`、`outbox.jsonl`、`receipts.jsonl`、`tasks_sent.json` 与 PI 长期时间线的对账说明，明确本地已写、已发送、已确认和未同步的不同状态。
3. **工具原文和 Artifact 引用**。补齐 ToolResult 原文、`tool.finished` 预览、Digest 摘要、受控 Artifact 和 VerificationEvidence 的引用表，确保摘要不能替代原文，未知副作用不能被盲目重做。
4. **完成硬门槛入口矩阵**。以正常任务、澄清、恢复、子任务、停止/超时和交付失败入口为行，记录每个入口的必需交付物、证据来源、独立性、失败状态和回退点。没有矩阵前不把 `completed` 硬门槛接入运行代码。
5. **记忆治理迁移说明**。维护 `MemoryProposal`、`KnowledgeView`、Grant、Scope、RevocationState 的生命周期、候选隔离、来源失效、适用性、授权、审计、撤回和回退示例。候选在治理前不得进入普通上下文注入，不能用“有限灰度”代替治理语义。
6. **Plan、Review、Lessons 与 Pro/Flash**。继续记录当前文件权威、稳定 ID 缺口、Review 建议与实际状态变更的分离、Pro 失败原因持久化缺口，以及单模型兼容路径。不得把“流程继续”写成“失败已审计”。
7. **路由与降级证据**。维护主模型、复杂任务模型、后台模型、备用模型和视觉模型的路由事件、预算、失败原因、切换后的任务连续性和不可证明项。路由记录不等于任务完成证据。
8. **用户结果验收交叉表**。用 P1.1/P1.2/P1.3、P2.1/P2.2 和 P3 的现有验收口径覆盖六类用户结果，记录合成验证、未验证现场和停止条件，不以界面显示、外部环境、CUA、扬声器或 KR2 作为远黛产品阻塞或核心完成证据。
9. **发布和窗口支撑说明**。仅维护窗口、更新、发布、语音和其他呈现支撑与 Runtime/PI 契约的接口关系，注明它们是独立支撑窗口和现场验证项。它们不能写入长期权威、签发 Grant 或替代任务验证。

下一阶段的停止点是：对象命名、权威关系、候选准入、完成硬门槛和责任窗口仍有未决分歧时停在文档审阅；只有在每项都有独立任务卡、隔离工作区、定向验证矩阵和回滚说明后，才可进入兼容适配或受控接线。真实云端、生产服务、凭据、数据迁移、部署、发布和现场硬件验证继续按原授权边界单独处理。

本轮已把上述清单整理为 [阶段二连续开发路线](PHASE2_DEVELOPMENT_ROUTE.md)。路线只用于审阅和拆卡，阶段一停止点仍约束运行实现、兼容适配和受控接线的启动。

## 12. 本地检查结果

本次只做本地文档和仓库结构检查。没有访问真实云端、生产服务、凭据、KR2、CUA 或扬声器环境。

| 检查 | 结果 |
|---|---|
| 主线锚点 | `main@9f8f9c4464b43a14e2867632e8303a17a67fa954`，对应 PR #501 合入后的文档提交 |
| 当前工作区范围 | 仅修改 `docs/architecture/PHASE1_DATA_BOUNDARIES.md`、`docs/DEV_MAP.md` 和由脚本生成的 `docs/DEV_MAP.html`，不改运行代码、迁移或产品行为 |
| 运行逻辑改动 | 未改动用户明确禁止的运行文件 |
| 云端体检 | 未执行。用户明确禁止访问真实云端 |
| `scripts/workflow_next.py` | 已执行，仍报告仓库既有未登记工作区和在途异常；本任务没有修改或清理这些外部工作区 |
| `git diff --check` | 通过，使用 `core.whitespace=cr-at-eol` 兼容生成 HTML 的既有行尾格式 |
| `tests/test_guards.py -k dev_map` | 通过，5 passed，45 deselected |
| `tests/test_guards.py tests/test_no_console_window.py tests/test_workflow_next.py` | 通过，121 passed |
| `tests/test_context_contracts.py` | 通过，24 passed；相对 Markdown 链接专项 1 passed |
| `scripts/context_audit.py --check` | 通过，预算内且引用可解析 |
| 阶段一补充契约核对 | 已对照 `yuandai/ventures.py`、`yuandai/thinking.py`、`run_session`、`TaskRun`、`task_recall` 和历史项目状态记录，五项补充缺口已写入，并保留当前实现缺口标记 |
| 开发树 HTML 同步 | 已运行 `python scripts/build_dev_map_html.py`，索引同步检查通过。生成的 HTML 含生成器既有行尾空格，未在本阶段做无关格式化 |

# ALAXEE Personal Intelligence

以用户为中心、云端优先、跨 Agent、跨项目、跨设备的个人智能基础设施。持续积累用户、项目、模型与 Agent、设备环境、工程、工具/API 和任务上下文知识，并在相关工作中提供可追溯的智能上下文。

## 产品总蓝图与当前进度

- [Personal Intelligence Master Plan](docs/architecture/PERSONAL_INTELLIGENCE_MASTER_PLAN.md)：唯一全局产品蓝图、八个知识领域和 PI-0 至 PI-7 阶段路线图
- [Personal Intelligence 统一系统架构](docs/architecture/PERSONAL_INTELLIGENCE_SYSTEM_ARCHITECTURE.md)：产品层次、公共数据模型、Memory API、Runtime、Personal Intelligence Card、权限治理和阶段依赖
- [Personal Identity & Companion 产品与架构方向](docs/architecture/PERSONAL_IDENTITY_AND_COMPANION.md)：个人画像、交互适应、长期经历和 ALAXEE Companion 的体验细化
- [PROJECT_STATE.md](PROJECT_STATE.md)：当前阶段、唯一工作单元、分支/提交/PR、验证结果和下一步
- [Agent Operating Rules](AGENTS.md)：所有 AI Agent 必须遵循的 Plan / Act、范围纪律、验证、Git 和安全规则
- [Engineering Intelligence 子路线图](docs/architecture/engineering-intelligence-roadmap.md)：工程智能模块的详细路线，服从全局 Master Plan

## 产品知识领域

1. 用户与个人记忆
2. 项目智能
3. 模型与 Agent 智能
4. 设备与环境智能
5. 工程智能（Engineering Intelligence）
6. 工具与 API 智能
7. 任务与会话连续性
8. 知识关系与关联

Engineering Intelligence 是 Personal Intelligence 的一个子模块，不代表整个产品。

## 当前阶段

以 [PROJECT_STATE.md](PROJECT_STATE.md) 为准。当前按 PI-0 建立统一治理与数据基线，后续严格按 PI-0 → PI-7 顺序推进；不得跳阶段或并行开展未批准的工作单元。

## 技术方向

- 云端长期知识目标权威存储：Supabase PostgreSQL（需先完成 PI-1 设计与审批，当前不代表已部署）
- 身份与访问隔离：目标采用 Supabase Auth / RLS，具体设计和变更须审批
- Agent 接入：统一 MCP 能力 + 各 Agent 独立适配器，首先核实 Cline 的真实事件能力
- 本地职责：必要的 MCP/Agent 入口、设备专属能力、缓存和离线队列
- GitHub：源码、架构、迁移、测试与运维文档，不作为运行时记忆权威存储

## 安全边界

- 严禁提交密码、API Key、Token、SSH 私钥、Cookie、认证头等凭据
- 严禁提交 GGUF 等大型模型文件
- 不采集不必要的硬件标识；Machine ID 使用随机 UUID
- 仅归档用户明确启用并授权的对话来源；不无差别抓取未授权会话、完整 Shell 历史或无关文件
- 不擅自修改生产数据库、Schema、Auth、RLS、密钥、DNS、部署配置或生产数据
- 数据迁移、删除、覆盖、持续收费资源和不可逆操作须事先取得明确批准
- 不直接向 main 推送，不绕过分支保护，不擅自合并 PR

## 当前仓库能力

- 本地 MCP：memory_search、memory_get、memory_record、memory_update、memory_history、environment_check、model_profile、memory_sync、memory_status
- Global Skill：alaxee-personal-intelligence
- 本地模型资产与环境档案：以 `data/models/`、`data/machine/` 中的实际数据和对应 Schema 为准

## 语言

面向用户的自然语言默认使用简体中文；技术标识符、命令和原始错误保留原文。

# CLAUDE.md — ALAXEE Personal Intelligence 规则

本文件提供 Claude Code 的项目补充约定。仓库级共享规则以根目录 `AGENTS.md` 为准；本文件不得削弱或覆盖共享安全边界。

## 开始任何工作前

1. 读取根目录 `AGENTS.md`；
2. 读取 `docs/architecture/PERSONAL_INTELLIGENCE_MASTER_PLAN.md`；
3. 读取 `PROJECT_STATE.md`；
4. 读取 `docs/architecture/PERSONAL_INTELLIGENCE_SYSTEM_ARCHITECTURE.md` 与 `docs/architecture/PERSONAL_IDENTITY_AND_COMPANION.md`；
5. 读取当前工作单元涉及的模块路线图及相关实现/证据；
6. 检查当前 Git 分支、HEAD SHA、工作区状态和相关 PR。

长期记忆、模型可替换、云端多设备与一位兼具陪伴/助手能力的伙伴是整体目标。不得把 Companion 和助手拆成两个必选角色，也不只按工程子路线理解产品；技术模块和可选外部 Agent 不等于多个人格。统一体验不合并安全主体或授予全部资料/工具权限，目标架构不代表已部署。设备是可撤销入口而非记忆归属，形象是可替换表现；采集、持久化、共享仍须授权。资料积累不自动训练模型或证明可靠；未来电脑操作先验证相应任务能力再另行授权，当前没有对用户电脑的读屏、文件读取、命令执行或后台监控许可。

当前工作单元及阶段顺序以 `PROJECT_STATE.md` 和 Master Plan 为准。Plan 阶段只读；只有用户审查 Plan 并明确切换 Act 后才可实现。不得跳阶段、扩大范围、推送 main、合并 PR 或自行修改生产资源。

## 个人知识库

- 历史本地 `data/` 与 JSONL 不是已经上线的跨电脑云端服务；未来账号归属和云端权威遵循 Master Plan，不用 Git 复制私人记忆。
- 个人知识可以作为事实依据，但只在当前目标明确授权范围内读取并检查适用性；必读文档不包括自动扫描运行数据，单次许可不能沿用或跨目标扩展。
- 历史 Machine ID 路径为 `data/machine/machine_id.txt`，只是设备标识，不是账号或登录凭据；不得为文档核对读取其实值。

## 五维模型档案

- `data/models/assets.jsonl`：模型资产库
- `data/models/cline_registry.jsonl`：Cline 模型登记
- `data/models/api_registry.jsonl`：API 暴露列表
- `data/models/active.jsonl`：LocModel 活动模型（最多 1 个）
- `data/models/verification.jsonl`：模型验证记录

实际字段和可用记录以当前文件及对应 Schema 为准，不得将历史摘要当作实时数据。

## 安全红线

- 严禁提交密码、API Key、Token、SSH 私钥、Cookie、认证头等凭据
- 严禁提交 GGUF 等大型模型文件
- 不采集硬件序列号、MAC 地址等不必要硬件标识
- Machine ID 使用随机 UUID，不采集硬件信息
- 不默认上传完整会话、完整 Shell 历史或无关项目文件
- 未获明确授权不得修改生产数据、数据库 Schema、Auth、RLS、密钥、DNS、部署配置或执行不可逆数据操作
- 历史 `memory_sync` / `scripts/sync.ps1` 在完成安全重审前不得用于自动同步

## 语言

面向用户自然语言使用简体中文；技术标识符、命令和原始错误保留原文。

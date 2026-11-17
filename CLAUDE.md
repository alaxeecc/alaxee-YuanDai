# CLAUDE.md — ALAXEE Personal Intelligence 规则

本文件提供 Claude Code 的项目补充约定。仓库级共享规则以根目录 `AGENTS.md` 为准；本文件不得削弱或覆盖共享安全边界。

## 开始任何工作前

1. 读取根目录 `AGENTS.md`；
2. 读取 `docs/architecture/PERSONAL_INTELLIGENCE_MASTER_PLAN.md`；
3. 读取 `docs/architecture/PERSONAL_INTELLIGENCE_SYSTEM_ARCHITECTURE.md`；
4. 读取 `PROJECT_STATE.md`；
5. 读取当前工作单元涉及的模块路线图；
6. 检查当前 Git 分支、HEAD SHA、工作区状态和相关 PR。

当前工作单元及阶段顺序以 `PROJECT_STATE.md` 和 Master Plan 为准。Plan 阶段只读；只有用户审查 Plan 并明确切换 Act 后才可实现。不得跳阶段、扩大范围、推送 main、合并 PR 或自行修改生产资源。

## 个人知识库

- 涉及个人画像、长期经历、Personal Intelligence Card 或 Companion 时，额外读取 `docs/architecture/PERSONAL_IDENTITY_AND_COMPANION.md`。
- `alaxee-personal-intelligence/` 为个人全局记忆（跨电脑）
- 个人知识库是个人事实来源；涉及个人记忆时优先读取并检查适用范围
- Machine ID 存储于 `data/machine/machine_id.txt`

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
- 不得读取或上传未授权来源的完整会话。对用户明确启用并授权的会话归档，按 `docs/architecture/PERSONAL_IDENTITY_AND_COMPANION.md` 的采集、敏感过滤、保留和删除策略处理；不得将完整 Shell 历史或无关项目文件作为默认来源。
- 未获明确授权不得修改生产数据、数据库 Schema、Auth、RLS、密钥、DNS、部署配置或执行不可逆数据操作
- 历史 `memory_sync` / `scripts/sync.ps1` 在完成安全重审前不得用于自动同步

## 语言

面向用户自然语言使用简体中文；技术标识符、命令和原始错误保留原文。

# CLAUDE.md — ALAXEE 个人记忆系统规则

本文件定义个人 AI 记忆与模型资产系统的使用约定。当涉及个人记忆与模型资产操作时，遵守以下规则。

## 个人知识库

- `alaxee-personal-intelligence/` 为个人全局记忆（跨电脑）
- 个人知识库为权威事实来源；涉及个人记忆时优先读取
- Machine ID 存储于 `data/machine/machine_id.txt`

## 五维模型档案

- `data/models/assets.jsonl`：模型资产库
- `data/models/cline_registry.jsonl`：Cline 模型登记
- `data/models/api_registry.jsonl`：API 暴露列表
- `data/models/active.jsonl`：LocModel 活动模型（最多 1 个）
- `data/models/verification.jsonl`：模型验证记录

## 安全红线

- 严禁提交密码、API Key、Token、SSH 私钥到 Git
- 严禁提交 GGUF 模型文件到 Git
- 不采集硬件序列号、MAC、设备品牌
- Machine ID 使用随机 UUID，不采集硬件信息

## 语言

面向用户自然语言使用简体中文。

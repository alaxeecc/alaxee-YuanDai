# Alaxee Personal Intelligence

个人 AI 记忆与模型资产系统。支持跨 Task、跨项目、跨模型、跨电脑持续使用。

## 定位

- 个人全局记忆（跨电脑）+ 项目专属记忆（各项目仓库权威文件）
- 五维模型数据管理
- 接入 VS Code Cline 扩展（共享 SDK 数据目录 `C:\Users\Alaxee\.cline\data`）

## 安全红线

- **严禁** 提交密码、API Key、Token、SSH 私钥到仓库
- **严禁** 提交 GGUF 模型文件到 Git
- GitHub 仓库为 Private
- 同步冲突不自动覆盖；同步失败保留本地数据

## 目录结构

```
alaxee-personal-intelligence/
├── data/
│   ├── models/       # 五维模型档案
│   ├── memory/       # 事实库与记忆
│   └── machine/      # Machine ID / Profile
├── mcp/              # 本地 MCP 服务
├── skills/
│   └── alaxee-personal-intelligence/
├── scripts/          # 同步、备份、迁移脚本
└── backups/
```

## 接入方式

- **MCP 工具**：memory_search、memory_get、memory_record、memory_update、memory_history、environment_check、model_profile、memory_sync、memory_status
- **Global Skill**：alaxee-personal-intelligence

## 语言

面向用户自然语言使用简体中文，技术标识符、命令和原始错误保留原文。

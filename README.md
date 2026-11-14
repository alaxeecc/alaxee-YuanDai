# Alaxee Personal Intelligence

个人智能记忆与工程经验系统。支持跨 Task、跨项目、跨模型、跨电脑持续使用，并从日常 AI 工作中积累可验证、可复用的个人知识与工程经验。

## 定位

- 个人全局记忆（跨电脑）+ 项目专属记忆（各项目仓库权威文件）
- **Engineering Intelligence**：持续积累编码偏好、项目规范、故障根因、已验证解决方案、工具/API 经验和架构决策
- 通过任务前检索和任务后反馈，让不同 Agent 复用有效经验
- 五维模型数据管理
- 接入 VS Code Cline 扩展（共享 SDK 数据目录由本地配置决定）

## 发展路线

- [持续学习与工程智能路线图](docs/architecture/engineering-intelligence-roadmap.md)：产品目标、知识分类、自动采集与验证闭环、检索策略、安全边界和分阶段实施计划
- 当前工作单元：修复现有 JSONL 记忆更新的数据完整性问题
- 长期方向：云端权威记忆、标准 MCP、自动经验提炼、跨设备与跨 Agent 复用

## 安全红线

- **严禁** 提交密码、API Key、Token、SSH 私钥到仓库
- **严禁** 提交 GGUF 模型文件到 Git
- GitHub 仓库为 Private；GitHub 只保存源码、迁移文件和技术文档，不作为运行时个人记忆的长期权威存储
- 同步冲突不自动覆盖；同步失败保留本地数据
- 项目专属规则与全局用户偏好必须区分作用域，不能跨项目误用

## 目录结构

```
alaxee-personal-intelligence/
├── data/
│   ├── models/       # 五维模型档案
│   ├── memory/       # 事实库与记忆
│   └── machine/      # Machine ID / Profile
├── docs/
│   └── architecture/ # 架构和持续学习路线图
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

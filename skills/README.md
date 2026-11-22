# 技能（Skills）

技能 = 一个文件夹，里面有一个 `SKILL.md`，告诉远黛“某类任务具体怎么做”。格式是开放的
[Agent Skills](https://agentskills.io) 标准，为 Claude、Codex 等写的技能大多可以直接放进来用。

## 放在哪里

| 位置 | 用途 | 是否提交到 git |
|---|---|---|
| `skills/`（这里） | 随项目提供的技能 | 是 |
| `data/skills/` | 你自己装的技能、远黛自己写的技能 | 否（个人数据） |

同名时 `data/skills/` 里的优先。网页界面“Skills / MCP”页有“打开 Skills 文件夹”按钮，会直接打开 `data/skills/`。

## 一个技能长什么样

```
data/skills/
└── weekly-report/          ← 文件夹名 = 技能名（小写字母、数字、连字符）
    ├── SKILL.md            ← 必需
    ├── references/         ← 可选：参考资料，远黛需要时才读
    ├── assets/             ← 可选：模板等
    └── scripts/            ← 可选：脚本（运行脚本需要在设置里开启“执行系统命令”）
```

`SKILL.md` 开头是一段头信息，后面是正文：

```markdown
---
name: weekly-report
description: 按公司格式写周报。用户提到“周报”“本周总结”时使用。
---

# 写周报

1. 先问清楚本周做了哪些事……
2. ……
```

- `description` 最重要：远黛平时只看到名字和这句描述，据此判断要不要加载这个技能。要写清楚
  “做什么”和“什么时候用”。
- 正文只在需要时才读进来，所以装很多技能也不会拖慢对话。

## 远黛自己写技能

对话中如果你同意，远黛可以把一套做法保存成新技能（`save_skill`）。新技能放在
`data/skills/`，状态是“待确认”，你在“Skills / MCP”页点“启用”之后才会生效。

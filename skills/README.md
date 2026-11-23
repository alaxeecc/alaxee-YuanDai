# 技能（Skills）

技能 = 一个文件夹，里面有一个 `SKILL.md`，告诉远黛“某类任务具体怎么做”。格式是开放的
[Agent Skills](https://agentskills.io) 标准，为 Claude、Codex 等写的技能大多可以直接放进来用。

## 怎么安装

最简单：在网页界面“Skills / MCP”页，把 GitHub 上 Skill 的网页地址（整个仓库，或其中某个 Skill 文件夹）
粘贴进去，点“安装”。装好的 Skill 记得来源，以后可以点“更新”。也可以手动把 Skill 文件夹放进 `data/skills/`。

## 放在哪里

| 位置 | 用途 | 是否提交到 git |
|---|---|---|
| `data/skills/` | 你装的、你自己放的、远黛自己写的技能 | 否（个人数据） |
| `skills/`（这里） | 随项目提供的技能 | 是 |
| `~/.agents/skills/`、`~/.claude/skills/` | 你给其他 AI 工具（Claude Code、Codex 等）装的技能，远黛也能用，但不会修改或删除它们 | — |

同名时按上表从上到下优先，被盖住的会在页面上提示。每个技能都可以单独停用。网页界面有“打开 Skills 文件夹”按钮，
会直接打开 `data/skills/`。

## 一个技能长什么样

```
data/skills/
└── weekly-report/          ← 文件夹名 = 技能名（小写字母、数字、连字符）
    ├── SKILL.md            ← 必需
    ├── references/         ← 可选：参考资料，远黛需要时才读
    ├── assets/             ← 可选：模板等
    ├── scripts/            ← 可选：脚本（运行脚本需要在设置里开启“执行系统命令”）
    └── evals/evals.json    ← 可选：评估用例（见下文）
```

`SKILL.md` 开头是一段头信息，后面是正文：

```markdown
---
name: weekly-report
description: 按公司格式写周报。用户提到“周报”“本周总结”时使用。
metadata:
  version: "2"              # 可选：版本号，任务记录里会写明用的是哪一版
  yuandai-model: strong     # 可选：用这个技能时换成“复杂任务”的模型
---

# 写周报

1. 先问清楚本周做了哪些事……
2. ……

## 验收标准

- 有“本周完成”和“下周计划”两部分
- 不超过 300 字
```

- `description` 最重要：远黛平时只看到名字和这句描述，据此判断要不要加载这个技能。要写清楚
  “做什么”和“什么时候用”。
- 正文只在需要时才读进来，所以装很多技能也不会拖慢对话。同一个任务里只加载一次。
- “验收标准”一节（可选）：用了这个技能的任务，检查员会逐条核对。
- `disable-model-invocation: true`：远黛不会自己决定用它，只有你在消息开头写 `/weekly-report` 时才用。
- 任何技能都可以这样手动指定：消息开头写 `/技能名`，后面接要做的事。
- 头信息里值带冒号又没加引号（其他工具能接受的写法）也能读；没有 `description` 的会跳过，并在页面上提示原因。

## 版本和历史

每个技能显示版本号（`metadata.version`）和“指纹”（全部文件内容的哈希，改过一个字就会变）。`data/skills/`
里的技能被更新、换回旧版、删除之前，都会完整保存一份到 `data/skills-history/`，在技能“详情”里可以换回任意一版，
删掉的可以在列表下方恢复。

## 评估一个技能

技能文件夹里有 `evals/evals.json`（[开放标准的格式](https://agentskills.io/skill-creation/evaluating-skills)）时，
“详情”里可以点“一键评估”：每个用例“用这个技能”和“不用”各做一遍（都在临时文件夹里，不碰你的文件），
评分员逐条核对 `assertions`，并列出用时、token、模型调用次数。用来判断这个技能到底有没有用、改过之后是变好还是变差。
评估的是技能，不会影响远黛的记忆和做法。报告保存在 `data/skill-evals/`。

```json
{"skill_name": "weekly-report", "evals": [
  {"id": 1, "prompt": "帮我写这周的周报，我做了……", "expected_output": "按公司格式的周报",
   "files": ["evals/files/notes.txt"], "assertions": ["有“下周计划”一节", "不超过 300 字"]}]}
```

## 远黛自己写技能

远黛在对话中发现一套以后还会用到的做法（比如你纠正过她几次）时，会用 `save_skill` 写成技能，写好马上生效，
并告诉你写了什么。不对的话在“Skills / MCP”页停用或删除。她改进自己写的技能时会变成新版本，旧版本保留在历史里。

# 技能（Skills）

技能 = 一个文件夹，放 `SKILL.md` 说明"某类任务怎么做"，可附 references/、assets/、scripts/、evals/。
格式按开放标准 [Agent Skills](https://agentskills.io) ；完整契约见 `yuandai/skills.py` 的模块 docstring。

## 项目自带的技能

运行 `python -m scripts.context_audit --catalog` 看当前内置清单、描述和评估数。带评估的 Skill（如 `meeting-minutes`、`korean-translation`）
在“Skills / MCP”页点详情 → “一键评估”，看“装了 / 没装”差异与是否被用到；不需要就点“停用”。

## 怎么安装

最简单：在网页界面“Skills / MCP”页把 GitHub 上 Skill 的网页地址（整个仓库，或其中某个 Skill 文件夹）粘贴进去，点“安装”。装好的保留来源，以后可“更新”。
也可手动把 Skill 文件夹放进 `data/skills/`。

## 放在哪里

| 位置 | 用途 | 是否提交到 git |
|---|---|---|
| `data/skills/` | 你装的、你自己放的、远黛自己写的技能 | 否（个人数据） |
| `skills/`（这里） | 随项目提供的技能 | 是 |
| `~/.agents/skills/`、`~/.claude/skills/` | 你给其他 AI 工具装的技能，远黛也能读，但不会修改或删除 | — |

同名时按上表从上到下优先，被盖住的会在页面上提示。每个技能都可以单独停用。网页“打开 Skills 文件夹”会直接打开 `data/skills/`。

## 一个技能长什么样

```
data/skills/
└── weekly-report/          ← 文件夹名 = 技能名（小写英文、数字、连字符）
    ├── SKILL.md            ← 必需（头信息 name/description + 正文）
    ├── references/         ← 可选：参考资料，远黛需要时才读
    ├── assets/             ← 可选：模板等
    ├── scripts/            ← 可选：脚本（带脚本的技能要先过沙箱自测，再入库）
    └── evals/evals.json    ← 可选：评估用例（见下）
```

`SKILL.md` 头信息的 name/description 决定远黛平时看到哪些技能和用途；正文只在任务命中时加载。description 写不清（模糊、没含关键词）就换不到合适的时机——评估的 with/without 对比能看出她是否用到。版本（`metadata.version`）和指纹保存在技能库里；带脚本的技能须先真跑自测。

## 评估一个技能

`evals/evals.json` 格式见 [开放标准](https://agentskills.io/skill-creation/evaluating-skills)。
“详情”点“一键评估”：每个用例“装了这个技能”和“没装”各做一遍，与临时目录隔离；装了的那次不告诉她用不用（与平时相同），评分员按 `assertions` 逐条打分；报告存 `data/skill-evals/`。
评估的是技能是否有用、改过后是否变好，不是在给模型出考题。

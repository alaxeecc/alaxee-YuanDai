# 0004 智能体上下文进预算：入口只收硬规则，规格按需读

日期：2026-12-12　状态：部分沿用；以下盘点和决定是当日快照。

2026-12-13 更新：`02602fd` 已撤下 PI 独立入口及其技能，开发入口仅根 `AGENTS.md`。历史基线固定在 `03c2031`，浅克隆没有快照时标为不可测。远黛运行时的内置技能目录由 `skills_prompt()` 生成，独立计量。`python scripts/context_audit.py --census --json` 列出逐文件大小与用途，包含 Cursor 规则。实际打开记录、任务效果和盲评成绩不能从文件大小推断。

## 背景

审计 2026-12-12：仓库面向智能体的非结构化文本存在三类病，字节数确定、token 估算为字符启发式（CJK 每字符约 1 token；非 CJK 每 4 字符约 1 token）。

1. **重复/膨胀**：根 `AGENTS.md` 23764 B、`memory/AGENTS.md` 13118 B——同一批规则（不合并授权、路径暂存、安全、验证命令）在三份文件里重复，合计远超硬规则本身的需要。
2. **强制全量阅读链**：`memory/AGENTS.md` 第 1 节要求每次开工按顺序全量读取 5 件：`memory/AGENTS.md`（13118 B）、`PERSONAL_INTELLIGENCE_MASTER_PLAN.md`（43695 B）、`PROJECT_STATE.md`（**518633 B**，单文件约 159K tokens）、`PERSONAL_INTELLIGENCE_SYSTEM_ARCHITECTURE.md`（80754 B）、`PERSONAL_IDENTITY_AND_COMPANION.md`（63207 B）。合计 **719407 B，约 225–232K tokens**——在 200K 窗口下开工还没说一句好话，~90% 的上下文已被历史吃光。
3. **两条失效约束**：`memory/skills/alaxee-personal-intelligence/SKILL.md` 声称 `memory_sync` 会“触发同步”，但实现（`memory/mcp/server.mjs` 与 `memory/mcp/server.py` 同为惰性占位）只返回命令名不执行同步。`skills/a-stock/SKILL.md` 要求“带上 `data_until`”，但脚本只有 `find`/`analyze` 输出 `data_until`，`affordable`/`backtest` 两条路缺字段。UE 两技能正文各占 7–11 KB。

这不是“删了规格”——规格留在 `docs/`、`memory/docs/`、skills 正文的 references 里，由按需加载机制读取；只动开工时默认的负担。

## 决定

1. 入口文件预算并落入 CI：`AGENTS.md` ≤ 3 KB、`memory/AGENTS.md` ≤ 2 KB、`memory/CLAUDE.md` ≤ 512 B、PI Skill ≤ 1.5 KB。
2. `memory/AGENTS.md` 只承重硬约束，不再强制全量读取：历史 §1 的五件换成“核对最新检查点 + 按需读 Master Plan/架构对应章节”。全量历史（PROJECT_STATE 历史条目、专项设计）只在改方向/阶段时按需读。
3. `memory/CLAUDE.md` 改成 `@../AGENTS.md` + `@AGENTS.md`（共享规则只一份，Claude 专属文件只补充）。
4. PI Skill 改为“按本地工具契约查询；`memory_sync` 是兼容占位，不是同步”，不谎称能力。
5. Skills 正文超 2 KB 的拆分为 `references/`，正文留接收动作（ue-room-lighting、ue-body-motions）；`skill-writing` 去掉冗余步骤段，a-stock 修正 data_until 规则矛盾。每个技能 metadata.version 更新。
6. `scripts/context_audit.py` 提供默认阅读链、历史全量、预算、目录、引用可解析五项，`--check` 是 CI 红灯；`tests/test_context_contracts.py` 守这些预算。
7. 推送门统一到 `scripts/verify.py`（pytest + e2e 自检；改界面加 `--ui`），README、AGENTS.md 与 `.github/workflows/pre-merge-gate.yml` 对齐。

## 考虑过的其他做法

- 把 5 件全量读取改为“读最新一节”：仍强迫加载 81KB 的架构文件，不如按需。
- 把预算全放 CI 拦全部文档：会和只改文档的 PR 路径过滤冲突，本次只拦入口和目录。
- 全部改成 YAML frontmatter schema：过头，与现有 YAML 体系重复。

## 代价

- AGENTS.md 从 185 行压到 2 个部分；丢的是“我们以前怎么做”的举例。那些举例本来就应该从 git 历史和 PR 评论找，不算规格。
- 上下文估算是启发式，不等于真实 tokenizer 数（沙箱无法取编码数据，真实值需在有真实 tokenizer 的环境下重测）。

## 语料盘点（2026-12-12 实跑，scripts/context_audit.py --census）

| 类别 | 文件 | 字节 | 约 token |
|---|---|---|---|
| spec | 140 | 2,474,127 | 763,162 |
| history | 14 | 1,069,515 | 328,456 |
| design | 25 | 189,834 | 57,563 |
| skill | 12 | 35,369 | 10,872 |
| research | 3 | 22,634 | 7,116 |
| human | 1 | 21,568 | 6,604 |
| tooling | 6 | 13,619 | 4,127 |
| record | 9 | 13,237 | 4,066 |
| other | 2 | 7,739 | 2,207 |
| entry | 4 | 5,257 | 1,646 |

开工必读上限 = entry + 技能目录约 1.6–1.7K token（字节确定、token 启发式估算）；
剩下的 3,803,048 字节全在按需/历史/设计三类里，已不再占开工现场。

## 什么时候重新看

- 预算触碰：CI 持续撞同一条就放一次 15% 上限，并在 PR 说明为什么。
- 真实任务失败后第一时间查：是不是因为入口没说清/没读对？那个就说明压缩过头；反之，入口瘦下来而模型表现不降，则证据落地。
- 重头评估：三个月之后再拿 `scripts/context_audit.py` 跑同样的报告，确认默认链没有复胖。

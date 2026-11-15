# PROJECT_STATE — ALAXEE Personal Intelligence

> 最后更新：2026-11-15 14:00 UTC+8
> 本文件记录重要检查点，不记录逐条操作日志。状态以 GitHub 当前提交和 PR 为准。

## 当前项目状态

- **全局阶段：** PI-0 — 现有基础稳定化与项目治理
- **已完成工作单元：** PI-0.GOV — 建立全局 Master Plan、Agent 执行规则和项目状态基线（由 PR #3 交付）
- **已完成工作单元：** PI-0.1 — JSONL 读取兼容性与 Node.js/Python 行为统一（由 PR #4 交付）
- **下一工作单元：** PI-0.2 — 修复记忆更新、重复记录和写入完整性问题
- **状态：** PI-0.1 已完成，Draft PR #4 已创建
- **本次交付分支：** `pi-0.1-jsonl-read-compat`
- **PR #4：** [Draft PR #4](https://github.com/alaxee99/Alaxee-Personal-Intelligence/pull/4)，以 `main` 为 base，提交 SHA `e29ed48`

## 当前工作单元目标

将 Personal Intelligence 整体产品目标、统一架构方向、PI 全局阶段、Agent Plan/Act 规则、范围控制、安全边界和 Git 交付流程正式建立在仓库中，使后续所有 Agent 有统一且可追溯的执行依据。

### 本单元包含

- 建立 `docs/architecture/PERSONAL_INTELLIGENCE_MASTER_PLAN.md`；
- 建立根目录 `AGENTS.md` 作为共享 Agent 执行规则；
- 建立本文件作为项目状态检查点；
- 将 README 与 CLAUDE.md 接入统一规则和全局蓝图；
- 将 Engineering Intelligence 路线图标识为子模块，并与 PI 全局阶段编号区分。

### 本单元不包含

- 不修改 MCP 运行时代码或 JSONL 真实数据；
- 不创建 Supabase 项目、数据库、Schema、Auth、RLS 或收费资源；
- 不进行数据迁移、自动采集、Cline 适配器或检索功能开发；
- 不合并现有 PR，不推送 main，不部署。

## 已确认的仓库基线

- `main` 在本次检查时指向 `c2b7e34f999c4fd058a9d478ac14f570c9b4f930`。
- Draft PR #1：`chore/harden-local-data-ignores`，SHA `0cbb86d0a0b7c5e9bb4beee77e60d175008f919b`，独立于当前工作。
- PR #2：`docs/engineering-intelligence-roadmap`，SHA `9c6d117a17d2bf2b35f1417fd3147bee057f70dd`，已合并。
- PR #1：`chore/harden-local-data-ignores`，仍为独立的 open Draft PR，本工作不更改它。
- 当前可见代码基线中尚未确认存在云端长期记忆服务；Supabase 仅作为目标架构方向，须待 PI-1 设计和用户批准。

## 当前阶段与后续顺序

| 顺序 | 工作单元 | 目标 | 状态 |
|---|---|---|---|
| 1 | PI-0.GOV | 建立 Master Plan、Agent 规则和项目状态基线 | 已完成（PR #3 合并后生效） |
| 2 | PI-0.1 | 统一 JSONL 读取逻辑，支持多格式（prettified/JSONL/数组） | 已完成（PR #4 Draft） |
| 3 | PI-0.2 | 修复记忆更新、重复记录和写入完整性问题 | 下一工作单元；待开始 |
| 4 | PI-0 收尾 | 验证本地数据基线并更新检查点 | 待开始 |
| 5 | PI-1 | 整体技术架构与云端数据契约设计 | 后续阶段 |

不得跳过当前顺序，也不得因为某个子模块路线图详细而提前执行后续阶段。

## Engineering Intelligence 子模块状态

- 详细路线图：`docs/architecture/engineering-intelligence-roadmap.md`。
- 子路线编号使用 EI-0 至 EI-6；全局阶段编号使用 PI-0 至 PI-7。
- 工程智能是整个 Personal Intelligence 的一个领域/能力模块，不是独立的全局产品路线。
- 子模块实现必须服从 Master Plan 的阶段依赖与当前工作单元。

## 当前本地运行时约束

- 用户已确认当前 Windows 工作站未安装 Python。
- 本工作站上的 Agent 不得调用 `python`、`python3`、`py`，不得触发 Microsoft Store 别名或自行安装 Python。
- 后续验证优先使用本机已安装且经实际检查可用的 Node.js 工具链。
- 若某项 Python 专属验证无法在当前工作站运行，必须明确标记未验证；不得将其说成通过。Python 源码仍可保留供其他已安装 Python 的环境使用。

## 关键决策与限制

- 云端优先；长期个人知识的目标权威存储为 Supabase PostgreSQL，但资源与数据设计尚未批准或实施。
- GitHub 保存代码、迁移、架构与运维文档，不作为运行时记忆权威数据源。
- 自动采集先评估 Cline 的真实 Hook/事件支持；不得假设 MCP 能读取任意 Agent 的完整对话。
- 候选、推断、用户确认、已验证和已废弃知识必须区分；不得无证据提升为 verified。
- 项目知识必须作用域隔离；权威项目规则继续由对应项目仓库文件维护。
- 历史同步入口 `scripts/sync.ps1` / `memory_sync` 尚未完成安全重审，重新设计并获批准前不得用于自动同步。

## 验证记录

- PI-0.GOV：文档和治理基线工作，不涉及运行时代码测试。
- PI-0.1：
  - Node.js `readJsonl`：12/12 测试通过，包括单行 JSONL、prettified 对象、JSON 数组、多行对象、空文件、Unicode、转义字符等。
  - 真实数据文件验证：`data/memory/facts.jsonl`（1 条记录）、`data/models/assets.jsonl`（1 条记录）均正确读取。
  - Python `_read_jsonl`：静态审查确认三策略回退逻辑与 Node.js 等价；**未验证**（当前工作站无 Python 运行时）。
  - 当前 Windows 工作站不得调用 Python 命令。
- PR #2 已合并；PR #3 已合并；PR #4 为 open draft。

## 下一步

PI-0.1 已完成。下一步仅启动 PI-0.2 的只读 Plan：检查现有 `memory_record` 写入逻辑的追加 vs 覆盖问题、重复记录检测和 `memory_update` 写入行为；Plan 经审查批准后才能切换 Act。
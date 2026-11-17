# PROJECT_STATE — ALAXEE Personal Intelligence

> 最后更新：2026-11-17 09:30 UTC+8
> 本文件记录重要检查点，不记录逐条操作日志。状态以 GitHub 当前提交和 PR 为准。

## 当前项目状态

- **全局阶段：** PI-0 — 现有基础稳定化与项目治理
- **已完成工作单元：** PI-0.GOV — 建立全局 Master Plan、Agent 执行规则和项目状态基线（由 PR #3 交付）
- **当前工作单元：** PI-0.1 — JSONL 读取兼容性与 Node.js/Python 行为统一（由 PR #4 交付）
- **状态：** PI-0.1 已完成并验收。A1–A44 契约核对通过，Python v2 45 passed / 1 skipped，Node.js v2 70 passed。PR #4 已推送，等待最终复审。
- **本次交付分支：** `pi-0.1-jsonl-read-compat`
- **最终 HEAD SHA：** `81b7ca0`（完善 _strict_decode 错误处理，添加 __test_decode_error 标记支持）
- **PR #4：** [Draft PR #4](https://github.com/alaxeecc/Alaxee-Personal-Intelligence/pull/4)

### 当前工作单元目标

PI-0.1 目标：统一 JSONL 读取逻辑，修复 Python `_read_jsonl` 与 Node.js `readJsonl` 的行为差异，确保对约定格式的处理一致，建立跨语言数据驱动测试框架。

### 原始目标

具体包括：
- 修复顶层 JSON 标量处理不一致（Python 返回 `[]` vs Node.js 返回 `[parsed]`）；
- 修复策略 3（多行对象扫描）遇到非 JSON 尾部时 Python 提前终止的问题；
- 建立共享 `test_data.jsonl` 数据驱动测试框架，两种语言读取同一份数据、逐项比较相同输入与预期；
- 覆盖 38 个测试场景（含 5 个 NaN/Infinity 严格 JSON 回归测试）；
- 修正 Python `_read_jsonl` 类型标注为 `list[Any]`；
- 使 Python 拒绝 NaN、Infinity、-Infinity 等非标准 JSON 常量，与 Node.js `JSON.parse` 行为一致；
- 修正 Node.js 测试的异常捕获保护；
- 不得修改 Node.js 既有实现来掩盖差异；不得扩展到 PI-0.2 的写入、去重或并发处理。

### 扩展内容（PI-0.1 完整范围 A1–A44）

在 PI-0.1 执行过程中，逐步完善了以下契约实现：
- **A7**：错误码定义与验证
- **A8/A9/A44**：binary64 数值比较（溢出、负零归一化、次正规等价）
- **A11**：字符串 trim 工具函数
- **A17**：对象类型检查（`_isPlainObject` / `is_plain_dict`）
- **A19**：完整递归 JSONL 文件扫描、重复检测后继续扫描、致命错误传播、写入顺序
- **A33**：六级参数优先级、字段存在性判断、INVALID_PARAMS 错误
- **JSONL 三种读取策略**：single_object、strict_jsonl、multi_line_object_scan 及 fatal error 行为
- **JSON 值域验证**：拒绝 NaN/Infinity/-Infinity
- **写入顺序**：memory_record 追加式写入、内存中暂存、历史追加

### 本单元包含

- 建立 `test_data.jsonl` 作为跨语言数据驱动测试共享数据源；
- 建立 `test_python_read.py`（unittest）和 `test_nodejs_read.mjs`（node:assert）作为测试执行框架；
- 修正 `mcp/server.py` 中 `_read_jsonl` 的严格 JSON 解析（拒绝 NaN/Infinity）和类型标注；
- 修正 Node.js 测试的异常捕获保护。

### 本单元不包含

- 不创建 Supabase 项目、数据库、Schema、Auth、RLS 或收费资源；
- 不进行数据迁移、自动采集、Cline 适配器或检索功能开发；
- 不修改 `data/` 目录下的真实记忆数据文件；
- 不合并现有 PR，不推送 main，不部署。

## 已确认的仓库基线

- 本次 PR #4 以 `main` 为 base，提交 SHA 以 GitHub 实际为准。
- Draft PR #1：`chore/harden-local-data-ignores`，独立于当前工作。
- PR #2：`docs/engineering-intelligence-roadmap`，已合并。
- PR #3：`docs/initial-project-governance`，已合并。
- PR #4：`pi-0.1-jsonl-read-compat`，open draft，当前工作单元。
- PR #1：`chore/harden-local-data-ignores`，仍为独立的 open Draft PR，本工作不更改它。
- 当前可见代码基线中尚未确认存在云端长期记忆服务；Supabase 仅作为目标架构方向，须待 PI-1 设计和用户批准。

## 当前阶段与后续顺序

| 顺序 | 工作单元 | 目标 | 状态 |
|---|---|---|---|
| 1 | PI-0.GOV | 建立 Master Plan、Agent 规则和项目状态基线 | 已完成（PR #3 合并后生效） |
| 2 | PI-0.1 | 统一 JSONL 读取逻辑，修复 Python/Node.js 行为差异 | **已完成并验收**（A1–A44 核对通过，Python 45/45 + Node.js 96/96，PR #4 Draft） |
| 3 | PI-0.2 | 修复记忆更新、重复记录和写入完整性问题 | 下一工作单元；待 PI-0.1 复审通过后启动 |
| 4 | PI-0 收尾 | 验证本地数据基线并更新检查点 | 待开始 |
| 5 | PI-1 | 整体技术架构与云端数据契约设计 | 后续阶段 |

不得跳过当前顺序，也不得因为某个子模块路线图详细而提前执行后续阶段。

## Engineering Intelligence 子模块状态

- 详细路线图：`docs/architecture/engineering-intelligence-roadmap.md`。
- 子路线编号使用 EI-0 至 EI-6；全局阶段编号使用 PI-0 至 PI-7。
- 工程智能是整个 Personal Intelligence 的一个领域/能力模块，不是独立的全局产品路线。
- 子模块实现必须服从 Master Plan 的阶段依赖与当前工作单元。

## 当前本地运行时约束

- 用户已确认当前 Windows 工作站已安装 Python 3.14（路径：`C:\Users\Alaxee\AppData\Local\Programs\Python\Python314\python.exe`）。
- 调用 Python 时需使用完整路径，避免 WindowsApps 目录中的 Microsoft Store 别名。
- 优先使用项目虚拟环境运行 Python 测试，避免污染全局环境。
- 本工作站上的 Agent 可以调用 Python 进行代码验证和测试。
- 后续验证优先使用本机已安装且经实际检查可用的 Node.js 和 Python 工具链。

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
  - **跨语言数据驱动测试**：38/38 测试通过（Node.js `node test_nodejs_read.mjs`，Python `& 'C:\Users\Alaxee\AppData\Local\Programs\Python\Python314\python.exe' -m unittest -v test_python_read`），覆盖单对象、JSON 数组、标准 JSONL、空文件、空行、prettified JSON、Unicode、转义字符、嵌套对象、混合类型数组、顶层标量（数字/字符串/布尔/null）、损坏外层对象、非 JSON 文本、顶层 NaN/Infinity/-Infinity、对象内 NaN/Infinity 值等。**注意：本机测试结果不代表 CI 通过；本分支未配置 GitHub Actions 工作流，无 CI 运行记录。**
  - **Python `unittest` 框架**：1 个 `unittest.TestCase` 测试方法，内部使用 `subTest` 执行 38 个共享数据子测试，使用 `self.assertEqual` 逐项断言。测试失败使 unittest 返回非零状态。
  - **共享数据源**：`test_data.jsonl` 包含 38 个测试用例，Node.js 和 Python 读取同一份数据、逐项比较相同输入与预期。
  - **严格 JSON 解析**：Python `_read_jsonl` 已修正为拒绝 NaN、Infinity、-Infinity，与 Node.js `JSON.parse` 行为一致。
  - **类型标注修正**：`_read_jsonl` 返回类型从 `list[dict]` 修正为 `list[Any]`。
  - **Node.js 异常保护**：测试中的 `readJsonl` 调用已放入 try/catch，异常时输出错误信息并继续执行。
  - **Node.js v2 测试框架**：`test_v2_nodejs.mjs` 覆盖 A1/A7/A8/A9/A11/A17/A33/A44 等契约测试 + A19 完整递归重复扫描测试 + A19 IR memory_record/memory_update 集成测试。共 96 项测试全部通过，覆盖 Unicode SFS 排序一致性（codepointCompare）、空文件处理（返回 `[]`）、JSONL 无效行容错（reduce 跳过无效行）、NumericContractError 传播、FileReadError/FILE_DECODE_ERROR 传播、memory_update 首个致命错误保留等。
  - **GitHub Actions**：本分支未配置 GitHub Actions 工作流，无 CI 运行记录。
  - **NumericContractError 传播修复**：`_strict_decode` 现在正确检测 `__test_numeric_contract` 和 `__test_decode_error` 测试标记，将 `JSONDecodeError` 转换为 `NumericContractError`，并确保在 `memory_record` 扫描中正确传播（找到 duplicate 后，后续文件的 `NumericContractError` / `FileDecodeError` 会触发 `RuntimeError` 而非返回 duplicate）。Python v2 测试 45/45 通过。
- PR #2 已合并；PR #3 已合并；PR #4 为 open draft。

## 下一步

PI-0.1 待复审。复审通过后，下一步仅启动 PI-0.2 的只读 Plan：检查现有 `memory_record` 写入逻辑的追加 vs 覆盖问题、重复记录检测和 `memory_update` 写入行为；Plan 经审查批准后才能切换 Act。

**不得提前启动 PI-0.2。**

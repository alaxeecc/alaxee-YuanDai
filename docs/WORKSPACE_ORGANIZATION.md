# 工作区与文件整理（2026-12-20）

> 目的：把本地开发目录、工作区和仓库分支里的“源文件 / 临时产物 / 本机私有数据”分清，并把已验证但未提交的组合版工作安全同步到仓库分支。本文只记录目录、规则和回滚方式，不改程序行为。

## 本次整理结果

- 整理分支：`chore/organize-20261220`。从最新远端 `origin/main`（`8e9c671`）出发，带上本地已有提交 `e4ed907`、`6f030ee`，再提交 2026-12-19 已验证的组合版工作（`a0cda9c`）与本次整理。
- 同步进分支的组合版工作：23 个已跟踪文件修改 + 33 个新文件，来自 `stage1-g3-turn-memory` 工作区。包括回合记忆（`yuandai/turn_memory.py`、`yuandai/turn_semantics.py`）、对话聚焦与回放（`yuandai/dialog_focus.py`）、语音通话编号与挂断隔离（`yuandai/voice_calls.py`）、任务停止未确认与续办（`yuandai/jobs.py` 等）、设置重载、界面写操作交互与状态文案，以及对应测试与决策/复盘文档。
- 临时审计入口：`tests/e2e/ui_layout_regression.mjs` 会动态加载 `tests/e2e/settings_write_interactions.mjs` 与 `tests/e2e/status_copy.mjs`。2026-12-19 在 1280/760/390/320 四档宽度下均为 0 项异常；保留原样，是否长期保留由主人决定。
- 忽略规则：`.gitignore` 增加 `.worker-call-baseline/`（隔离快照、基线副本、worker 报告），并去掉重复的一行 `/tmp_*`。
- 自检脚本：`scripts/check_workspace_hygiene.py`，检查索引里有没有不该进仓库的路径、大文件或疑似密钥。提交前运行 `python scripts/check_workspace_hygiene.py --staged`。
- 进度记录：`PROJECT_STATE.md` 顶部与 `docs/DEV_MAP.md` 的 H 线已同步；`docs/DEV_MAP.html` 由 `scripts/build_dev_map_html.py` 重新生成。

## 目录分工

| 位置 | 是什么 | 是否进 Git |
|---|---|---|
| 仓库工作树（`main`、`handoff`、`integration/stage1-memory`、`stage1-g2-memory`、`stage1-g3-turn-memory`、`yd-b-task-control`、`yd-c-chat-ui`、`yd-d-quality`） | 同一仓库的不同分支工作区，各自独立 | 只提交各分支确认过的源文件 |
| `g3-integration-1219/`、`g3-evidence-1219/` | 2026-12-19 G3 集成阶段的报告、补丁、测试日志、隔离运行环境与虚拟环境 | 否：散落工作产物，只留本机并做本地备份与目录索引 |
| 各工作区的 `.worker-call-baseline/` | worker 隔离快照、基线副本、临时报告 | 否：已加入 `.gitignore` |
| `tmp_*`、`screenshots/clarity/`、`.venv/`、`node_modules/`、`__pycache__/`、`.pytest_cache/` | 本机临时文件、依赖、缓存、截图 | 否：已被 `.gitignore` 忽略 |
| 根目录 `data/`、日志、个人数据库、凭据、模型权重 | 本机运行数据与私人内容 | 绝不进 Git |

## 没纳入本次同步的内容

- 其它工作区各自的未提交改动（如 `yd-d-quality` 的门禁与忽略规则调整、`yd-c-chat-ui` 的界面实验补丁、`yd-b-task-control` 的分支提交）保留原分支、原工作区，不合并、不覆盖。
- 其它克隆里的未提交工作（`ui/flow-171-audit` 的界面原型、`feat/independent-dev` 的记忆线实验）不属于本仓库工作树，未并入本分支。
- 历史分支（包括旧的 `integration/stage1-memory`）不合并、不删除、不改写。
- 所有原件均未移动或删除，因此没有路径映射需要维护。

## 本地备份与恢复

- 整理前已在仓库之外的本机备份目录（`%LOCALAPPDATA%/YuanDaiBackups/` 下 2026-12-20 的快照）保存：工作区 Git 可见文件（含未提交与未跟踪）的内容寻址对象、快照哈希清单、证据小文件、大目录索引、隔离快照与提交 bundle、SHA-256 总清单，以及 `verify-backup.py` / `restore.py`。
- 核验：在备份目录运行 `python -B verify-backup.py`。
- 恢复：`python -B restore.py list` 查看编号，`python -B restore.py <编号> <不存在的新目录>` 恢复某个工作区，不写回原目录。
- 备份目录含本机路径与未公开材料，只在本机保管，不上传、不进 Git。

## 回滚本次整理

- 本分支只新增提交，不改写历史：撤销本次整理可 `git revert <提交号>`；未合并前可直接删除远端分支。
- 组合版工作仍原样保留在 `stage1-g3-turn-memory` 工作区与本地备份中；即使本分支被删除，也可以从备份的 `isolated-d35.bundle`（隔离快照 `e2782e5`）与快照对象找回整理前状态。

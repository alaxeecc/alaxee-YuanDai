task: WORKFLOW-FOLLOWUP
status: review
owner: main
branch: fix/workflow-followup-20261229
next_owner: main
next_action: 核对 PR #473 最新提交的四项修正、独立复审及快测结果，记录未决问题；合并前仍须完整验证和另行授权
stop_point: 用户批准提交、推送并更新 PR #473 复审；不合并、不发布、不删分支、不启动 P1.3
trigger: 复审或快测返回，或用户明确改变授权范围
blocked_by:
authorized: true

验收：主窗口看得见未收尾项，能在 worker 返回或会话恢复时继续处理；不自动激活未授权任务。核对合入要能经受 main 前进、回退与脏树；不能凭回执标志或空队列宣称完成。回退：保留主线版本，人工核对原卡和 Git 证据；保留既有回执。

用户确认的[分工](../COORDINATION.md)：用户定方向、做重要决定、体验结果；主窗口在授权内持续推进。验收场景：新窗口只收到「继续开发远黛」，能自行说清还欠什么、可做什么、何处须停。此次只验证开发交接。P1.3 仍是[候选](../PRIORITIES.md)，须用户另行确认范围后才能开始。

**PR #473 后续**（2026-12-29）：`b430009` 的 GitHub 快测通过，独立审查提出四项问题。原全测超时，未进入 UI 阶段；`tests/test_magnitude_engine.py:361` 在该提交和主线 `9b7eb58` 上均能复现失败。

- 本地修正：继承旧尾注时找回未提交的工作并阻止错派；同一份改动只续派一次；无尾注时凭明确分支和 Git 证据人工收尾；同时显示阻塞原因与重查条件。操作边界见[协同手册 §8](../COORDINATION.md#8-收口即续派主窗口负责)。
- `d9ba290` [新增 6 个回归用例](../../tests/test_workflow_next.py)，修正前 5 失败、1 通过，修正后全部通过。下列四个测试文件合计 112 项通过，`tests/outcome_smoke.py` 12/12，入口检查和 `git diff --check` 通过。扫描 23 棵工作树，原回执未变。
- [复审反馈](https://github.com/alaxeecc/alaxee-YuanDai/pull/473#issuecomment-8186635184)：无尾注时，主线可能给自身作合入证明。已排除主工作区和主线分支，增加 5 个拒绝用例和 1 个快进合入正例。无尾注专项 8 项通过。最新复审与快测见 [PR #473](https://github.com/alaxeecc/alaxee-YuanDai/pull/473)，本轮未跑 L3。

原本地证据（2026-12-29，基线 `9b7eb58`）：

- [漏判复盘](../postmortems/2026-12-29-workflow-followup.md)：首批四个回归中三个失败。两轮独立审查后，补强回执动作校验和重启回归。主工作区旧尾注掩盖执行分支、错配回执覆盖负责人两项均先复现再修正。
- `python -I -B -X utf8 -m pytest -q -p no:cacheprovider tests/test_workflow_next.py tests/test_context_contracts.py tests/test_guards.py tests/test_no_console_window.py` 通过 106 项；`python scripts/context_audit.py --check` 通过；`python -I -B -X utf8 tests/outcome_smoke.py` 通过 12 项，零跳过。
- 两个独立 Python 进程扫描 23 棵工作树，结果一致。P1.2 和 WORKFLOW 均为 `done`，本卡未提交时仍能定位到隔离分支。回执文件逐字节不变。
- 换目录对照：旧主工作区没有当前卡和扫描脚本。即使用本分支脚本指向旧目录，也读到零张卡。通过 `git worktree list` 找回持有本卡的唯一分支后，能确认两项已收尾、本项当时等授权。不能据此推断任意目录能自动恢复。
- 新会话只读演练：在本分支仅凭仓库识别了项目目标、本地交付状态、下一步及权限边界。首次汇报同时询问后续合并和产品选题，已将汇报要求收窄为当前决定。未验证长期无人值守执行。
- `git -c core.whitespace=cr-at-eol diff --check` 通过。默认检查仅报生成文件 `docs/DEV_MAP.html` 的 CRLF，保留原行尾。未重启 OpenCode 服务，未跑批次全测。跨工具接手见[协同手册 §8](../COORDINATION.md#8-收口即续派主窗口负责)，远端检查以本分支 PR 对应提交为准。

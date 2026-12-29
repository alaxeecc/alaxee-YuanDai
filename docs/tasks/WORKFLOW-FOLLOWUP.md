task: WORKFLOW-FOLLOWUP
status: review
owner: main
branch: fix/workflow-followup-20261229
next_owner: main
next_action: 按分支和提交核对现有 PR、检查结果及未决意见，避免重复提交或开单；反馈结果后等待合并授权
stop_point: 用户批准提交、推送本分支并创建 PR；不合并、不发布、不删分支、不启动 P1.3
trigger: PR 检查或审查返回，或用户明确改变授权范围
blocked_by:
authorized: true

验收：主窗口看得见未收尾项，能在 worker 返回或会话恢复时继续处理；不自动激活未授权任务。核对合入要能经受 main 前进、回退与脏树；不能凭回执标志或空队列宣称完成。回退：保留主线版本，人工核对原卡和 Git 证据；保留既有回执。

用户确认的[分工](../COORDINATION.md)：用户定方向、做重要决定、体验结果；主窗口在授权内持续推进。验收场景：新窗口只收到「继续开发远黛」，能自行说清还欠什么、可做什么、何处须停。此次只验证开发交接。P1.3 仍是[候选](../PRIORITIES.md)，须用户另行确认范围后才能开始。

本地证据（2026-12-29，基线 `9b7eb58`）：

- [漏判复盘](../postmortems/2026-12-29-workflow-followup.md)：首批四个回归中三个失败。两轮独立审查后，补强回执动作校验和重启回归。主工作区旧尾注掩盖执行分支、错配回执覆盖负责人两项均先复现再修正。
- `python -I -B -X utf8 -m pytest -q -p no:cacheprovider tests/test_workflow_next.py tests/test_context_contracts.py tests/test_guards.py tests/test_no_console_window.py` 通过 106 项；`python scripts/context_audit.py --check` 通过；`python -I -B -X utf8 tests/outcome_smoke.py` 通过 12 项，零跳过。
- 两个独立 Python 进程扫描 23 棵工作树，结果一致。P1.2 和 WORKFLOW 均为 `done`，本卡未提交时仍能定位到隔离分支。回执文件逐字节不变。
- 换目录对照：旧主工作区没有当前卡和扫描脚本。即使用本分支脚本指向旧目录，也读到零张卡。通过 `git worktree list` 找回持有本卡的唯一分支后，能确认两项已收尾、本项当时等授权。不能据此推断任意目录能自动恢复。
- 新会话只读演练：在本分支仅凭仓库识别了项目目标、本地交付状态、下一步及权限边界。首次汇报同时询问后续合并和产品选题，已将汇报要求收窄为当前决定。未验证长期无人值守执行。
- `git -c core.whitespace=cr-at-eol diff --check` 通过。默认检查仅报生成文件 `docs/DEV_MAP.html` 的 CRLF，保留原行尾。未重启 OpenCode 服务，未跑批次全测。跨工具接手见[协同手册 §8](../COORDINATION.md#8-收口即续派主窗口负责)，远端检查以本分支 PR 对应提交为准。

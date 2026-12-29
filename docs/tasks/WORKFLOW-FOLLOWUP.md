task: WORKFLOW-FOLLOWUP
status: blocked
owner: main
branch: fix/workflow-followup-20261229
next_owner: main
next_action: 四项复审已通过；先取得 L3 隔离长验证授权并执行完整验证，合并另等明确授权
stop_point: 本轮仅授权修复、提交、推送、更新 PR #473 和复审；未授权 L3 长验证、合并或启动 P1.3
trigger: 用户明确授权 L3 验证或新的复审反馈
blocked_by: 四项修复已通过复审和快测；等待 L3 长验证授权，合并另等明确授权
authorized: true

验收：主窗口看得见未收尾项，能在 worker 返回或会话恢复时继续处理；不自动激活未授权任务。核对合入要能经受 main 前进、回退与脏树；不能凭回执标志或空队列宣称完成。回退：保留主线版本，人工核对原卡和 Git 证据；保留既有回执。

用户确认的[分工](../COORDINATION.md)：用户定方向、做重要决定、体验结果；主窗口在授权内持续推进。验收场景：新窗口只收到「继续开发远黛」，能自行说清还欠什么、可做什么、何处须停。此次只验证开发交接。P1.3 仍是[候选](../PRIORITIES.md)，须用户另行确认范围后才能开始。

**PR #473 后续**（2026-12-29）：`e597b9a` 为最新提交。此前完整测试超时、未进入 UI 阶段；`tests/test_magnitude_engine.py:361` 在旧提交和主线 `9b7eb58` 上均能复现失败。最新 L3 尚无通过证据。

- 本地修复五类交接错误：继承旧尾注时保留新任务的未提交现场；防止相同工作重复续派；无尾注时仅凭唯一、已授权的独立交付分支和 Git 证据人工收尾；拒绝主工作区及主线自证；完整显示阻塞原因与重查条件。实现边界见[协同手册 §8](../COORDINATION.md#8-收口即续派主窗口负责)。
- `d9ba290` 新增 6 个交接回归用例：修正前 5 失败、1 通过。`e597b9a` 增加 5 个主线误收尾反例和 1 个独立快进交付正例：修正前 5 失败、1 通过。
- [原审查反馈](https://github.com/alaxeecc/alaxee-YuanDai/pull/473#issuecomment-8186635184)及[最终复审结论](https://github.com/alaxeecc/alaxee-YuanDai/pull/473#issuecomment-8187194953)：原审查者已确认四项修复及主线自证修正，无遗留问题。本地复审不等于 GitHub 平台审批。
- 最新四个测试文件合计 118 passed；`tests/outcome_smoke.py` 12/12，零跳过；`scripts/context_audit.py --check` 和差异检查通过。无尾注专项 8 项通过，含拒绝错误回执、主线分支与授权反例。
- 代码复审提交 `e597b9a` 的 GitHub PR fast：447 passed、25 skipped，合成 12/12。对应合并预演提交 `a1d36a97a06e397737665de69502f49717427b36` 的 tree `cb5126f4e9a8c0d2978d47e9d493e92282466f29`，与本地代码验证树一致。其后只补任务卡与检查点，无运行代码变化；主线 `9b7eb58edf83fc3152e2d3b70f37c4da0faf91dc` 未变。
- 干净 Git 克隆中，无原会话和本机回执，扫描仍能找回本卡、分支及停止点。原 dispatch 回执未修改。
- L3 完整验证没有同树通过记录。此前约 81% 超时、未进入 UI；基线复现的单项失败也未在新树解决。本轮没有重跑 L3。

**当前交接**：PR #473 的代码修正已更新，最后一项独立复审和最新 `fast` 通过；本轮仅追加状态记录。PR 保持打开，未合并。接下来需用户明确授权运行耗时较长的隔离 L3 验证；先冻结含状态记录的最终合并树再验。合并需另外授权。P1.3 未启动。

原本地证据（2026-12-29，基线 `9b7eb58`）：

- [漏判复盘](../postmortems/2026-12-29-workflow-followup.md)：首批四个回归中三个失败。两轮独立审查后，补强回执动作校验和重启回归；主工作区旧尾注掩盖执行分支、错配回执覆盖负责人，均先复现再修正。
- `python -I -B -X utf8 -m pytest -q -p no:cacheprovider tests/test_workflow_next.py tests/test_context_contracts.py tests/test_guards.py tests/test_no_console_window.py` 通过 106 项；`python scripts/context_audit.py --check` 通过；`python -I -B -X utf8 tests/outcome_smoke.py` 通过 12 项，零跳过。
- 两个独立 Python 进程扫描 23 棵工作树，结果一致。P1.2 和 WORKFLOW 均为 `done`，任务卡未提交时仍能定位隔离分支；回执逐字节不变。
- 旧主工作区没有当前卡和扫描脚本；指向旧目录的扫描读取零张卡。按 `git worktree list` 找回唯一持卡分支后，能确认两项已收尾、本项当时等授权。不能据此推断任意目录可自动恢复。
- 新会话只读演练识别了项目目标、本地交付、下一步和授权边界。首次汇报同时询问后续合并与产品选题，已收窄为当前决定。未验证长期无人值守执行。
- `git -c core.whitespace=cr-at-eol diff --check` 通过。生成文件 `docs/DEV_MAP.html` 保留原 CRLF。未实际重启 OpenCode，未运行此前的批次全测。跨工具接手见[协同手册 §8](../COORDINATION.md#8-收口即续派主窗口负责)。

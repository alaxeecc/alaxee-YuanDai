task: TERMINAL-EVENT-META
status: review
owner: worker/task-45-terminal-meta
branch: worker/task-45-terminal-meta
base_sha: 351f5860
next_owner: coordinator
next_action: 独立复核冻结矩阵、文件范围、正向行为与定向复现证据
stop_point: 独立复核点；不提交、不建 PR、不合并、不接触 KR2、真实云端、凭据或生产服务
trigger: 独立复核发现同类缺口，或收到后续收口指令
blocked_by:
authorized: true

## 事项117六步闭环审计记录

本任务只处理终态事件、任务 meta 和恢复流程的一致性。唯一执行人按同一规则修复整类终态状态失配，先完成定向回归，再逐项核对冻结矩阵、必要守门、`py_compile`、`git diff --check` 和 `scripts/workflow_next.py`。

开发前基线为 `origin/main@351f5860`。基线重放在 Windows 本地临时目录完成，先写 `task.completed` 事件，再让 `meta.json` 写入抛出 `OSError`。重启入口 `TaskStore.recover()` 随后把仍为 `running` 的任务错误改成 `interrupted`，形成终态丢失和错误恢复证据。

事项117六步在本任务中的固定口径如下。

1. 已完成风险面和入口矩阵审计，以下矩阵冻结为本任务验收范围。
2. 由当前唯一执行人按终态事件推导一致状态的统一规则修复，不按单条输入追加补丁。
3. 实现后逐行自验正向行为和冻结反例，并记录命令、结果和未验证边界。
4. 自验通过后停在一次独立复核点，由非作者只读核对矩阵、差异、回归和正向行为。
5. 基线中失败的 meta 写入反例进入仓内永久回归，避免只留在临时重放日志。
6. 同一终态写入失败机制的新输入只扩充本矩阵和同一规则。只有发现不同根因或边界类别才回到规则设计。

## 冻结反例矩阵

| 编号 | 风险面 | 入口/触发 | 正向行为 | 冻结反例（输入 → 禁止结果） | 永久回归位置 | 执行人自验 | 独立复核 |
|---|---|---|---|---|---|---|---|
| R1 | 当前任务终态 | 当前 Agent 完成或失败 | 事件和 meta 都保持同一终态，列表和详情一致 | `task.completed` 或 `task.failed` 已追加 → meta 仍为 `running` | `tests/test_tasks.py::test_terminal_event_recovers_meta_after_write_failure` | 通过，完成/失败各 1 项 | 待复核 |
| R2 | 子任务终态 | delegate/research 子任务结束 | 子任务状态按终态收敛，父任务不被误改 | 子任务终态事件写入后 meta 写失败 → 子任务被恢复为 `running` 或被重复派发 | `tests/test_tasks.py::test_child_terminal_event_is_reconciled_without_recovery_dispatch` | 通过，子任务重启回写且无中断事件 | 待复核 |
| R3 | 历史恢复 | 进程重启调用 `TaskStore.recover()` | 真实仍在运行的任务继续按既有规则标记 `interrupted` | 历史任务已有终态事件且 meta 为 `running` → 新增 `task.interrupted` 或重置为 `running` | `tests/test_tasks.py` 新增终态恢复回归，既有中断恢复用例保留 | 通过，终态恢复返回空且无 `task.interrupted` | 待复核 |
| R4 | 正常完成 | 正常报告交付、`task.completed` | 保留完成事件、报告交付和 `completed` meta | 正常完成路径 → 任务列表仍显示进行中，或完成任务可续接 | `tests/test_tasks.py` 与 `tests/test_report_delivery.py` | 通过，任务 29 项、报告 58 项通过 | 待复核 |
| R5 | 失败终态 | 模型失败、验证失败、超时/停止等已有失败路径 | 保留失败事件、错误和现有可恢复状态 | `task.failed` 已追加 → meta 仍为 `running`，重启后被当作新运行 | `tests/test_tasks.py` 与 `tests/test_reliability.py` | 通过，失败重放与可靠性 16 项通过 | 待复核 |
| R6 | meta 写入失败 | 终态事件成功、`meta.json` 原子写入抛出 `OSError` | 进入可恢复或可重试路径，重启后按事件恢复 meta，不丢终态 | 写入失败被吞掉 → 任务继续显示 `running`，恢复追加错误中断事件 | `tests/test_tasks.py::test_terminal_event_recovers_meta_after_write_failure` | 通过，立即显示终态并标记 pending，重启成功回写 | 待复核 |
| R7 | 重复续接 | 任务详情、重启恢复、resume API 重复触发 | 已完成/失败终态不会再次派发，既有失败/停止/部分完成续接保持不变 | 同一终态恢复后再次 `resume` → 重复派发、追加 `task.resumed` 或重复报告交付 | `tests/test_tasks.py`、`tests/test_report_delivery.py` 与服务端任务入口测试 | 通过，完成任务 `resume` 拒绝，报告/服务端回归通过 | 待复核 |
| R8 | 跨轮累计计数 | 历史 meta 已有调用计数，本轮终态事件再写增量 | 终态事件携带可靠累计值，恢复后保留累计模型/工具调用和 verifier 计数 | raw `model_calls/tool_calls=5/3`，本轮 `2/1` → 恢复成 `2/1`，或 verifier 调用未计入模型总数 | `tests/test_tasks.py::test_terminal_event_recovery_preserves_cumulative_calls_and_verifier` | 通过，`7/4` 与含 verifier 的 `8/4` 均通过 | 待复核 |
| R9 | 真实 research child | `yuandai/research.py` 子任务完成或失败 | `research.finished` 后追加 `task.completed/failed`，累计计数和 pending 可恢复 | 只写 `research.finished`，child meta 写失败后重启仍为 `running` | `tests/test_research.py::test_research_child_terminal_write_failure_recovers_without_redispatch` | 通过，`recover` 与 `recover_stuck` 各 1 项，完成/失败事件均有覆盖 | 待复核 |
| R10 | 真实 subagent child | `yuandai/subagents.py` 子任务完成或失败 | `subagent.finished` 后追加 `task.completed/failed`，累计计数和 pending 可恢复 | 只写 `subagent.finished`，child 被父子恢复跳过后继续显示 `running` | `tests/test_subagents.py::test_subagent_child_terminal_write_failure_recovers_without_redispatch` | 通过，`recover` 与 `recover_stuck` 各 1 项，完成/失败事件均有覆盖 | 待复核 |

## 基线复现

临时目录重放结果为：事件序列 `task.completed`，写入失败后 meta 状态仍为 `running`，调用 `recover()` 返回该任务并追加 `task.interrupted`，最终 meta 状态为 `interrupted`。该结果是 R3、R5、R6、R7 的共同根因证据。

## 新类别复核与累计计数规则

独立复核发现终态事件中的 `model_calls`、`tool_calls` 是本轮增量，而 `meta.json` 保存累计值。修复保持原增量字段，新增 `total_model_calls`、`total_tool_calls`，并把 `verify_calls` 计入 `total_model_calls`。恢复只用显式累计字段覆盖 raw meta，缺少累计字段的历史终态事件继续保留 raw meta 计数，因此 raw `5/3` 加本轮 `2/1` 会恢复为 `7/4`，含一次 verifier 时模型累计为 `8`。

新增永久回归覆盖跨轮累计、verifier 计数、completed 终态、meta 写失败后的 pending 状态以及历史事件兼容性。

本轮独立复核发现两个真实 child 入口缺少 `task.*` 终态事件。`research.py` 和 `subagents.py` 现沿用同一累计计数规则，分别在 `research.finished`、`subagent.finished` 后追加 `task.completed` 或 `task.failed`，恢复入口先按事件修复 child meta，再保持父子任务不重复派发。

## 自验记录

## 自验结果

- 定向回归：`python -I -B -X utf8 -m pytest -q -p no:cacheprovider tests/test_tasks.py`，29 passed。
- 受影响任务/报告/恢复专项：`tests/test_research.py` 15 passed，`tests/test_report_delivery.py` 58 passed、1 skipped，`tests/test_core_stages.py` 10 passed，`tests/test_subagents.py` 14 passed，`tests/test_reliability.py` 16 passed，`tests/test_server.py -k 'task or resume or recover'` 7 passed、74 deselected。
- 必要守门：`tests/test_context_contracts.py tests/test_guards.py tests/test_no_console_window.py tests/test_workflow_next.py`，145 passed；`python -I -B -X utf8 scripts/context_audit.py --check` 通过；`python -I -B -X utf8 -m py_compile yuandai/tasks.py yuandai/agent.py yuandai/research.py yuandai/subagents.py tests/test_tasks.py tests/test_research.py tests/test_subagents.py` 通过；`git diff --check` 通过；`python -I -B -X utf8 scripts/workflow_next.py` 退出 0，当前卡为 `worker-check-needed`。
- 终态故障重放：完成和失败两种场景均在 meta 写入失败后立即返回有效终态与 `meta_write_pending`，重启 `recover()` 返回空，meta 回写为对应终态，`task.interrupted` 数量为 0。

实现范围为 `yuandai/tasks.py`、`yuandai/agent.py`、`yuandai/research.py`、`yuandai/subagents.py`、`tests/test_tasks.py`、`tests/test_research.py`、`tests/test_subagents.py` 和本任务卡。未运行真实云端、KR2、凭据、生产服务或真实委派。L2 CI、L3 批次全量和非作者独立复核仍未验证，当前停在独立复核点。

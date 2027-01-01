task: ACCEPTANCE-LOOP
status: review
owner: acceptance-loop
branch: alaxeecc/yd-117-acceptance-loop
next_owner: main
next_action: 复核本地候选，决定是否提交、推送或进入后续集成
stop_point: 本地候选复核点；当前不创建 PR，不改产品代码、其他在途 PR 或真实云端
trigger: 本地候选复核完成
blocked_by:
authorized: true

验收：后续任务在开工前冻结风险面和入口矩阵，唯一执行人一次修复整类反例，完成定向回归、完整矩阵和必要门禁自验，只做一次不重复常规测试的独立复核，失败反例进入永久回归，只有新类别回到规则设计。

改动：

- [验收说明](../VERIFICATION.md)新增“验收闭环（开发前冻结反例）”六步和冻结矩阵模板。
- [协同手册](../COORDINATION.md)接入开工、验证、复核和收口入口；PR 模板增加冻结矩阵、独立复核、永久回归和新类别回流检查。
- [决策 0030](../decisions/0030-acceptance-loop.md)记录问题、取舍和重看条件；[开发树](../DEV_MAP.md)与生成页同步；`tests/test_context_contracts.py` 守住这些入口。

验证：

- `python -I -B -X utf8 -m pytest -q -p no:cacheprovider tests/test_context_contracts.py tests/test_guards.py tests/test_no_console_window.py tests/test_workflow_next.py`：145 passed。
- `python -I -B -X utf8 tests/outcome_smoke.py`：12 passed，零跳过。
- `python -I -B -X utf8 scripts/context_audit.py --check`：预算内，引用可解析。
- `git diff --check`：通过。

边界：只改流程文档、任务卡、生成页和文档守门；未改产品运行代码，未运行 L3，未提交、未建 PR、未合并。独立复核、CI 快测和合入后核对仍待后续授权。

# 主线语义整合证据

日期：2026-12-31
基线：`c88ac8e`（`origin/main`）
范围：只从主线和独立工作树提炼增量，未使用事项69组合副本作为产品基底。

## 改动

- `yuandai/memory.py` 接入显式 `YUANDAI_MEMORY_TRIAL` 试行开关，增加项目/仓区范围收窄、预算内语义筛选和相似度门槛。未设置开关时保留原路径。
- `yuandai/memory_merge.py` 在 `C3` 试行路径核对项目、数量、条件和否定范围，冲突时跳过合并并留下 checkup 记录。
- `yuandai/memory_tools.py` 在 `A2` 试行路径收紧引文、记忆写入和更正边界，在 `D2` 路径复用范围收窄。查询结果仍按全部有效记忆计数。
- `yuandai/agent.py` 在系统提示构造前保存全量记忆状态，只把当前仓区候选送入选择和背景，切换仓区时不会复用上一仓区背景。
- `tests/test_memory.py` 增加东、西、新仓及混仓查询、空结果提示和同轮仓区切换回归。
- `yuandai/webui/app.js` 让失败回执以任务编号、状态、续办关系和历史时间判断可见性，过滤迟到进度和已被续办取代的暂停回执，失败轮次只展示实际已核实交付的文件。
- `yuandai/server.py` 在 `done` 事件中明确 `progress.delivered_documents` 契约。字段始终为实际文件卡片路径数组，由现有 `result.files` 和文件存在性核验生成，成功和失败共用，未交付时为 `[]`，不读取回答文字。
- `yuandai/memory_trial.py`、`tests/test_memory_trial.py`、`tests/memory_trial_cases.json` 提供隔离的记忆试行入口和对照回归。

## 已复用的主线能力

当前基线已经包含 `yuandai/document_delivery.py` 及其在 `agent.py`、`doc_writer.py`、`pulse.py`、`tasks.py` 和 `tools.py` 的临时文件、检查点、续办核对与最终确认接线。本轮没有复制事项69的文档守卫实现，使用现有 `tests/test_report_delivery.py` 回归核对一次交付和改稿失败零交付。

## 最小回归

- `python -m pytest -q tests/test_memory.py tests/test_memory_trial.py tests/test_memory_merge.py tests/test_memory_scope.py tests/test_report_delivery.py`
  - 结果：181 passed，1 skipped，110.86s
- `python -I -B -X utf8 tests/test_memory_trial.py`
  - 结果：隔离对照通过，越界记录 0
- `python -m pytest -q -p no:cacheprovider tests/test_context_contracts.py tests/test_guards.py tests/test_no_console_window.py tests/test_workflow_next.py`
  - 结果：144 passed，198.95s
- `node --check yuandai/webui/app.js`
  - 结果：通过
- `python scripts/context_audit.py --check`
  - 结果：预算内，引用可解析
- `git -c core.whitespace=cr-at-eol diff --check`
  - 结果：通过
- `python -m pytest -q tests/test_done_event_delivery.py`
  - 结果：3 passed，覆盖成功交付、失败零交付和失败后已有文件已交付
- `python -m pytest -q tests/test_report_delivery.py`
  - 结果：58 passed，1 skipped
- `python -m pytest -q -p no:cacheprovider tests/test_context_contracts.py tests/test_guards.py`
  - 结果：73 passed
- `node --check yuandai/webui/app.js`
  - 结果：通过

## 尚存阻塞和未验证项

- 未连接真实模型、真实 PI、云端或线上服务。
- 浏览器端失败回执只做了 JavaScript 语法检查，未跑完整网页 L3。
- Unicode 边界、并发和中断恢复之外的扩展场景按用户要求后置。
- 当前工作树保持未提交、未推送、未合并、未创建 PR。

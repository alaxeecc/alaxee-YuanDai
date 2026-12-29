task: MERGED-RECOVERY
status: review
owner: main
branch: fix/workflow-merged-recovery-20261229
next_owner: main
next_action: 先查 #474 对应 PR 的独立审查、快测和新克隆结果，按当前提交核对未决事项，合并另等授权
stop_point: 限扫描器、回归、交接文档与 GitHub 进度同步；保留原分支，不合并新 PR、不发布、不启动 P1.3
trigger: 收到独立审查、快测结果或新的交接冲突
blocked_by:
authorized: true

[GitHub #474](https://github.com/alaxeecc/alaxee-YuanDai/issues/474) 跟进 [#473](https://github.com/alaxeecc/alaxee-YuanDai/pull/473) 合入后的交接问题。基线 `a59adfc`。主窗口负责，普通开发流程修复，不改产品运行行为。

验收要求为旧 `blocked` 尾注不能掩盖已核实的合入。仅当前卡明确完成、交付归属唯一且有 Git 证据时才可重查。未提交改动不丢失，真实阻塞不派工，无有效回执不自动确认完成。重启后不重复派工，缺回执或主线回退时不得假完成。

## 交接证据

- 修复前，两个已合入场景均误报 `blocked`，七个对照场景通过。修复后，Windows 工作流与守卫 130 项通过，含本次新增 12 个场景。`tests/outcome_smoke.py` 合成回归 12/12，入口检查通过。
- 在 [#473 原交付分支](WORKFLOW-FOLLOWUP.md) 核对两份收尾记录并备份，实际经历 `merged_dirty` → `merged` → 人工核验 `merge-check` → `done`。新进程重扫未重复派工，前六条回执保留。
- 独立本地克隆未带本机回执。在副本放入扫描器、检查点和两张卡后，新会话只读找回 #473 合入证据、#474 三处修改和一张未跟踪卡、负责人和停止点。会话结束后单独补写隔离回执，再次扫描保留 #474，#473 显示 `done`。
- 换机先取得含本卡的分支。只克隆基线 `a59adfc` 会读到旧卡。要重查 #473，需在独立工作树检出 `fix/workflow-followup-20261229`，从持有最新卡的工作树运行 `python -I -B -X utf8 scripts/workflow_next.py`。核对原 PR 与 Git 后才能补本机回执。新克隆不会带来未提交文件或后台进程。

若出现误收尾，保留收尾记录与回执，恢复基线扫描器，按 PR 与 Git 人工核对旧尾注。当前修复未合入，#473 的 L3 仅对应原验证树。

task: MERGED-RECOVERY
status: review
owner: main
branch: fix/workflow-merged-recovery-20261229
base_sha: a59adfc016c4eca8d2f83de893e3caa4f7f11be7
next_owner: main
next_action: 保持 review，按当前主线核对 PR #475 的合入证据；PR #476 是旧基线 Draft，不能用其分支 done 改写本卡状态
stop_point: 限扫描器、回归、交接文档与 GitHub 进度同步；保留原分支，不合并新 PR、不发布、不启动 P1.3
trigger: 收到独立审查、快测结果或新的交接冲突
blocked_by:
authorized: true

[GitHub #474](https://github.com/alaxeecc/alaxee-YuanDai/issues/474) 跟进 [#473](https://github.com/alaxeecc/alaxee-YuanDai/pull/473) 合入后的交接问题。基线 `a59adfc`。主窗口负责，普通开发流程修复，不改产品运行行为。

验收要求为旧 `blocked` 尾注不能掩盖已核实的合入。仅当前卡明确完成、交付归属唯一且有 Git 证据时才可重查。未提交改动不丢失，真实阻塞不派工，无有效回执不自动确认完成。重启后不重复派工，缺回执或主线回退时不得假完成。

## 交接证据

- 修复前，两个已合入场景均误报 `blocked`，七个对照场景通过。独立审查另找出主线分支识别、完整撤销、重复提示及并发恢复提示四项缺口。首轮修订在 Windows 通过 138 项工作流和守卫测试、12 项合成回归及入口检查。后续复核增加合并提交、额外路径、逐笔恢复、多提交快进和其他尾注的反例。按 [PR #475](https://github.com/alaxeecc/alaxee-YuanDai/pull/475) 最新提交核对最终测试及审查结果。
- 在 [#473 原交付分支](WORKFLOW-FOLLOWUP.md) 核对两份收尾记录并备份，实际经历 `merged_dirty` → `merged` → 人工核验 `merge-check` → `done`。新进程重扫未重复派工，前六条回执保留。
- 第一轮隔离会话在独立克隆中放入扫描器、检查点和任务卡后，只读找回 #473 合入证据与 #474 现场、负责人和停止点。第二轮另建隔离仓，仅从 GitHub 获取修复与原交付分支，没有本机回执、手工复制卡片或改动。接手时找回 #475 的审查任务；加入原交付分支后，#473 可从 `merged` 经核验转为 `done`。新进程找回独立审查收尾回执，没有重复派审。三棵树均保持干净。
- 换机先取得含本卡的分支。只克隆基线 `a59adfc` 会读到旧卡。要重查 #473，需在独立工作树检出 `fix/workflow-followup-20261229`，从持有最新卡的工作树运行 `python -I -B -X utf8 scripts/workflow_next.py`。核对原 PR 与 Git 后才能补本机回执。新克隆不会带来未提交文件或后台进程。

历史记录（2026-12-30 合入前）：若出现误收尾，保留收尾记录与回执，恢复基线扫描器，按 PR 与 Git 人工核对旧尾注。当时修复尚未合入，#473 的 L3 仅对应原验证树。

## 当前主线状态 · 2027-01-01

- PR [#475](https://github.com/alaxeecc/alaxee-YuanDai/pull/475) 已合入 `be6b26b`，但当前主线仍保留本卡的 `review` 快照，不能从其他分支的回执或任务卡状态推断本卡已完成。
- PR [#476](https://github.com/alaxeecc/alaxee-YuanDai/pull/476) 是旧基线冲突的 OPEN Draft。其分支把本卡写成 `done`，该状态不代表当前主线完成，也不修改该 PR。
- 文档收口 PR [#489](https://github.com/alaxeecc/alaxee-YuanDai/pull/489) 已公开合入 `main`，合并提交为 `c28773ec8d1ac3a9c0c84317fc7cf4bf7ef7750e`，合并后的 `main` tree 为 `bc6815223807e1798cbafaec13ec634365774fae`。GitHub item 112（PR [#112](https://github.com/alaxeecc/alaxee-YuanDai/pull/112)）保持 `MERGED`，本次只更新进度记录。
- 浏览器 L3 的稳定本地重放入口为 `python -B scripts/verify.py --ui`。真实模型、云端、生产服务仍未验证；云同步告警须等脱敏原始字段对账。

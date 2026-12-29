task: MERGED-RECOVERY
status: done
owner: main
branch: fix/workflow-merged-recovery-20261229
base_sha: a59adfc016c4eca8d2f83de893e3caa4f7f11be7
next_owner: main
next_action: #475 已合入并核验 be6b26b。新环境缺回执时先核对原 PR 与 Git，再补本机回执，避免重复派工
stop_point: 用户授权的 #475 squash 合并和核验已完成，保留交付分支，不发布、不启动 P1.3
trigger: 主线撤销交付、交付分支出现新差异或回执与 Git 证据不符时，由主窗口复核
blocked_by:
authorized: true

[GitHub #474](https://github.com/alaxeecc/alaxee-YuanDai/issues/474) 跟进 [#473](https://github.com/alaxeecc/alaxee-YuanDai/pull/473) 合入后的交接问题。基线 `a59adfc`。主窗口负责，普通开发流程修复，不改产品运行行为。

验收要求为旧 `blocked` 尾注不能掩盖已核实的合入。仅当前卡明确完成、交付归属唯一且有 Git 证据时才可重查。未提交改动不丢失，真实阻塞不派工，无有效回执不自动确认完成。重启后不重复派工，缺回执或主线回退时不得假完成。

## 交接证据

- 修复前，两个已合入场景均误报 `blocked`，七个对照场景通过。独立审查发现的四项问题均已修正，[最终复核](https://github.com/alaxeecc/alaxee-YuanDai/pull/475#issuecomment-8190828898)通过。Windows 工作流及守卫 144 项通过，合成回归 12/12。[GitHub 快测](https://github.com/alaxeecc/alaxee-YuanDai/actions/runs/52554364369/job/162604736317) 447 项通过、25 项跳过。
- 在 [#473 原交付分支](WORKFLOW-FOLLOWUP.md) 核对两份收尾记录并备份，实际经历 `merged_dirty` → `merged` → 人工核验 `merge-check` → `done`。新进程重扫未重复派工，前六条回执保留。
- 第一轮隔离会话在独立克隆中放入扫描器、检查点和任务卡后，只读找回 #473 合入证据与 #474 现场、负责人和停止点。第二轮另建隔离仓，仅从 GitHub 获取修复与原交付分支，没有本机回执、手工复制卡片或改动。接手时找回 #475 的审查任务；加入原交付分支后，#473 可从 `merged` 经核验转为 `done`。新进程找回独立审查收尾回执，没有重复派审。三棵树均保持干净。

## 合入核验 · 2026-12-30 01:01:26 UTC+8

- 按用户授权将 [#475](https://github.com/alaxeecc/alaxee-YuanDai/pull/475) 的 `532530cd9381cd6fda3f1fb37abfa97c4f89a9f7` squash 合入 [`be6b26b`](https://github.com/alaxeecc/alaxee-YuanDai/commit/be6b26b87dfdc590a01e967f132e05b0a04c299a)。远端 `main` 与 `origin/main` 一致，唯一父提交为本卡 `base_sha`，10 个文件的完整差异一致。保留 #473 和 #475 交付分支。
- 主线与已验树均为 `c7b2232b152591247e9664a6f810aedae94c17dc`。按合并 SHA 复查 L3 通过。pytest 3,221 项通过、68 项跳过，网页 88/88，四档交互和界面体检无异常。跳过原因和验证限制见 PR。
- 本机扫描识别为 `merged`，核对后追加 `merge-check`，保留此前八条回执。独立克隆拉取实际主线后，空回执时 #473、#475 均待核验。逐项核验后，两处新进程复扫均为 `done`，无重复派工。

新环境重查时分别检出 `fix/workflow-followup-20261229` 和本卡交付分支，在持有最新卡的工作树运行 `python -I -B -X utf8 scripts/workflow_next.py`。物理换机和后台自动恢复未验证。若有局部撤销、手工改写或旧快进缺少分叉点，保留回执，逐项核对原 PR 与 Git。误收尾时恢复基线扫描器并人工核对旧尾注。

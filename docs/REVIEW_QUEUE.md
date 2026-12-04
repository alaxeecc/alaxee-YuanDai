# 待复验清单（三家共用）

规则见 `AGENTS.md` 的“三家协作”：先合后验。每合一份在“待复验”加一行；任何一家开工先挑别家的一两条验掉，
在那个 PR 下按 `docs/TRIPARTITE_REVIEW.md` 的模板留言，没问题挪到“已验”，有问题开修复 PR。

## 待复验

| PR | 谁做的 | 改了什么 | 重点看 |
|---|---|---|---|
| #278 | ARENA | 每日体检 + 运行账本（`checkup.py`）；版本号规则（过渡版，`packaging/version.py`）。出包流程的改动有他“版本号用这套规则”的授权 | 体检门槛对不对（`cloud_checks.sql` 0b 对照）；`ci.ps1` 定版本号那段在 Windows 上真跑通（看这次发布的标题）；`version_key` 新旧号比较 |
| #277 | ARENA | 星海复位 / 再打开时不再飞速旋转（转角只走近路）；方案 `docs/PLAN_AGENT_CORE.md` | `starmap.js` tick 里两行转角处理；`test_reset_after_long_follow_does_not_spin` |
| #279 | 豆包 | 记忆星海（真三维）接进仓库：新 `starmap-webgl.js` + `vendor/three.min.js`，和 2D 星图开关并存，默认关（#277 号被 ARENA 的星海复位占用了，这份是 279） | `tests/test_starmap_webgl.py`；记忆页“星海/星图”按钮切一次，看画面和 2D 版是不是同一份记忆、点星是否停在正中 |
| #276 | ARENA | 界面文字两批复查补漏；Key 提示改成实话；记忆星图镜头不再“往前推又往后跳” | `starmap.js` 的 `glide`：滚轮、点星、飞到一半换一颗；`tests/test_starmap.py::test_camera_does_not_push_then_jump_back` |
| #274 | ARENA | 本机朗读装好了就认出来 | 他电脑上装好 VoxCPM2 后设置页是否显示“已经准备好” |
| #271 #273 | ARENA | 记忆以新的为准（云端迁移 `pi_memory_newest` 已上线） | 两台电脑先后改同一条，留下的是不是后改的；他说过的，猜的推不翻 |

## 等主人家改完再验

| PR | 谁做的 | 卡在哪 |
|---|---|---|
| #275 | 远黛 | 他选了 ubuntu-latest；还要并 main、版本号改 v2131、concurrency 兜底、装依赖带锁文件（改法在 PR 评论里） |
| #272 | 远黛 | Draft；建议补：旧 Draft 留下的三个缺口（.gitignore、A33 测试、最小权限）列进待验项 |

## 已验

| PR | 谁做的 | 谁验的 | 结论 |
|---|---|---|---|
| #268 | 豆包 | ARENA | 可合，已合（`/openapi.json` 修好，166 条 path） |
| #266 | 豆包 | ARENA | 可合，已合（记忆接口拆出，架构守门测试） |

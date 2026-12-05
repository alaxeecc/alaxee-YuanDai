# 待复验清单（三家共用）

规则见 `AGENTS.md` 的“三家协作”：先合后验。每合一份在“待复验”加一行；任何一家开工先挑别家的一两条验掉，
在那个 PR 下按 `docs/TRIPARTITE_REVIEW.md` 的模板留言，没问题挪到“已验”，有问题开修复 PR。

## 待复验

| PR | 谁做的 | 改了什么 | 重点看 |
|---|---|---|---|
| #288 | ARENA | 他反馈房间页下面超出屏幕却滚不动：原来只有记忆 / 设置 / 任务三页点名能滚，改成除了对话每一页都能滚（`tests/test_webui_feel.py` 守住）。顺带修了截图里看到的：她自己上网没去成以后每分钟重试、房间页一条条排满——现在等半小时再试，同样原因合成一条“试了 N 次”，出错原文只留前面那句人话（`outing.py` `FAIL_GAP`） | 他电脑上房间页往下滚到“让她现在上网”；断网一会儿，房间页只多一条“没去成” |
| #286 | ARENA | 他问“重装后会不会退化”：复查同步，补上网站经验、“一直记着”的那份（含他提醒过一次的）、技能来源；防漏测试改成绕路的路径也认（马上又抓到 skills-history）；改掉两条不属实的“云端另有一份”。`memory_core.CoreIndex` 文件被同步换了会重读。星海去掉“跟随”按钮和卡片上的 ×（回去只留“← 回到星海”），提示改短 | 两台电脑：A 上她记一条网站经验、被提醒一次，B 同步后有没有；星海上点开 / 拖动 / 再点同一颗，跟随对不对 |
| #285 | ARENA | 主人 #284 之后定的两件：① 同步要全——技能（整个文件夹）、做事方法、提醒跟着账号走，`data` 里每一样都在 `cloud_settings.SYNCED` / `NOT_SYNCED` 里写清（测试扫全部代码，漏一样就红）；`reminders.py` 文件被同步改了会重读。② 记忆星海就是记忆星图：去掉开关，有 WebGL 就用星海、没有退回 2D；three 第一次打开记忆页才加载；照豆包原型补“← 回到星海”、五片星域和颗数（点一片飞过去）、右键拖动转向、提示文字；摘掉换回 2D 后残留的监听。高风险（技能 / Key 同步）：他原话“做” | 两台电脑各装一个技能后同步，两个都在（不是一个盖掉另一个）；他电脑上右键拖动是不是“站在原地转头”；没有显卡加速的电脑是不是还是 2D 星图 |
| #284 | ARENA | 主人 12-05 定的几件：设置同步冲突要本机确认（`yuandai/cloud_settings.py` `ASK_ON_CONFLICT`：Key、MCP、平台两边都改过时等他点“用这台 / 用云端”，右上角“要你做的事”）；本机删掉的记忆留 30 天可找回、过期彻底删（`yuandai/memory.py` `PURGED_DAYS`，记忆页“最近删除”）；练习 / 考试不能上网（`yuandai/evals.py` `needs_web`）；2D 星图关系线改直线；`docs/TOP_AGENT.md` 收了另一家进化方案里核对属实的部分。高风险（删除、同步 Key / MCP）：他原话“这个可以有”“这个做”，按 `AGENTS.md` 已授权 | 两台电脑同时改 MCP 后看是不是只问不盖；删一条记忆后“最近删除”里能找回；过 30 天的会不会真没了（`tests/test_memory_purge.py`） |
| #283 | ARENA | 顶级 Agent 第一批：`obstacles.py`（同一类坎第 3 次叫停，第一次撞查记忆）、`precheck.py`（收不回来的工具先对他立过的规矩，一个任务一个工具最多拦一次）、`tests/test_guards.py`（迁移授权、规则引用、提示字数）；进度 `docs/TOP_AGENT.md` | 坎的分类会不会误认（`test_classify` 里加你见过的原话）；拦一次会不会挡住正常干活（看云端 `cloud_checks.sql` 0e 的 precheck.held）；高影响名单漏没漏 |
| #282 | ARENA（接豆包 #280） | 记忆星海（真三维）接进仓库，默认关，记忆页“星海/星图”按钮切换。复查修了 9 处：点星镜头最多转 179°（绕到背面）、每颗星都长十字光芒、换回 2D 时整片黑、显存泄漏、改过的记忆点开还是旧的、← → 没关系线就不动、减少动态效果时还在呼吸、按钮压在关闭按钮上、看不见的球挡点击 | 他电脑上打开星海：点不同星域的星，镜头不转、停在正中；`tests/test_starmap_webgl.py` 12 条 |
| #278 | ARENA | 每日体检 + 运行账本（`checkup.py`）；版本号规则（过渡版，`packaging/version.py`）。出包流程的改动有他“版本号用这套规则”的授权 | 体检门槛对不对（`cloud_checks.sql` 0b 对照）；`ci.ps1` 定版本号那段在 Windows 上真跑通（看这次发布的标题）；`version_key` 新旧号比较 |
| #277 | ARENA | 星海复位 / 再打开时不再飞速旋转（转角只走近路）；方案 `docs/PLAN_AGENT_CORE.md` | `starmap.js` tick 里两行转角处理；`test_reset_after_long_follow_does_not_spin` |
| #276 | ARENA | 界面文字两批复查补漏；Key 提示改成实话；记忆星图镜头不再“往前推又往后跳” | `starmap.js` 的 `glide`：滚轮、点星、飞到一半换一颗；`tests/test_starmap.py::test_camera_does_not_push_then_jump_back` |
| #274 | ARENA | 本机朗读装好了就认出来 | 他电脑上装好 VoxCPM2 后设置页是否显示“已经准备好” |
## 等主人家改完再验

| PR | 谁做的 | 卡在哪 |
|---|---|---|
| #275 | 远黛 | 他选了 ubuntu-latest；还要并 main、版本号改 v2131、concurrency 兜底、装依赖带锁文件（改法在 PR 评论里） |
| #272 | 远黛 | Draft；建议补：旧 Draft 留下的三个缺口（.gitignore、A33 测试、最小权限）列进待验项 |

## 已验

| PR | 谁做的 | 谁验的 | 结论 |
|---|---|---|---|
| #271 #273 | ARENA | Cline | 已验：本地离线跑 `tests/test_memory_newest.py`（以新的为准、只留最新、旧标“被更新的改动替代：”不删、restore 找回）、`tests/test_memory_core.py`（常记着/填表资料 `is_profile`）、`tests/test_memory_purge.py`（30 天可找回），27 passed、2 skipped；Python 逻辑与 `memory/supabase/migrations/20261205140000_pi_memory_newest.sql` 标记一致（`test_sql_marks_match_python`）。云端迁移已上线，Supabase 只读查询需凭证，本地无法查云端，其余逻辑已闭环。 |
| #268 | 豆包 | ARENA | 可合，已合（`/openapi.json` 修好，166 条 path） |
| #266 | 豆包 | ARENA | 可合，已合（记忆接口拆出，架构守门测试） |

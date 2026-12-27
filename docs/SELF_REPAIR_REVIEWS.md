# 远黛自己修程序：开发者审查记录

审查流程见文末。每审一个就加一行，按时间顺序。

## 现在的放开程度

**第 0 级（2026-12-02 起）**：她只能在副本里改；程序把关（禁改 .env / config.yaml / data/ / memory/ / AGENTS.md，
≤15 个文件、≤800 行，必须动 tests/，全部测试不能被她改坏）；用户点“同意”才在他电脑上生效；开发者事后逐个审查，审过的才合进 main。

以后要放开（例如小改动不用他点同意、允许改更多文件），由用户根据下面的成绩决定。

## 成绩

| 审查日期 | 编号 / 任务 | 问题（谁发现的） | 用户 | 开发者结论 | 说明 |
|---|---|---|---|---|---|
| 2026-12-02 | selfrepair.failed（12-02 10:31 UTC） | — | 没到他那一步 | 不用审：没出补丁 | 模型接口 429（cache_only_cold，免费模型过载），只读了 2 个文件就停了，没改任何代码。根子是那天所有模型额度都用完（见 PROJECT_STATE 12-02 审查一节），不是自我修复本身的问题 |
| 2026-12-03 | fix001（12-01 17:22 UTC 开始，状态仍是 working） | 她反复遇到 `browser__browser_run_code_unsafe` 的 locator 超时 | 没到他那一步 | 不用审：没出补丁 | 查云端 `pi_task_timeline` 和本机 `data/self_repair/fix001`：她读了 AGENTS.md、PROJECT_STATE.md、tools.py、detours.py、evolve.py 等 10 来个文件，只在读，没动任何代码；那次模型调用之后没有下文，所以没有 patch、没有 tests.txt。云端这个任务的 id 在本机记录里但云端已查不到（`pi_unknown_task`），只能按本机副本判断 |
| 2026-12-27 | fix002 后续复核 | 在无关项目目录 `git -C <其他仓库> commit` 曾被自身项目保护误拦 | 未涉及用户审批 | 修复已落地并有正常用例回归 | 重新读当前 `main`：`yuandai/tools.py::_command_touches_own` 现在按命令 cwd/repo 判定（实现 929–959），执行入口 1263、1441 均接入；`tests/test_tools_reliable.py::test_other_projects_and_venture_files_are_not_mistaken_for_her_own`（433–460）覆盖 `git -C` 外部仓库提交放行和本仓库写操作仍拦截。无需重复改代码；本次只对目标用例作定向复跑，不代表所有命令组合或安全边界都已证明 |
| 2026-12-03 | fix002（12-02 18:30 UTC） | 在无关项目目录里 `git commit` 被“会改远黛程序自己的东西”拦住 | 没到他那一步 | 不用审：没出补丁 | 同上面 12-02 那条 `selfrepair.failed`：429，没改代码。这条提的问题本身是真的——`tools.py::_command_touches_own` 里 `_GIT_WRITE` 只要命令里有 `git commit` 就拦，不看 `-C` 指到哪个仓库；`where` 只在 `at_root` 时才算，但 `at_root` 是按工具调用的 `cwd` 算的，而 `git -C 别处` 的实际仓库不在 `where` 里。**当时待办**：把 git 写操作的判断改成按命令里 `-C`/`--git-dir` 指向的真实仓库判断；当前处置见上方 2026-12-27 复核 |

## 他电脑上跑的是哪一版（2026-12-02，updates.py）

每个任务开头的记录 `task.started` 带 `version`（启动时的短提交号，有没提交的改动加“+改动”），会同步到云端：
`select ts, data->>'version' from pi.task_events where type='task.started' order by ts desc limit 5`。
看云端记录里她的毛病之前先对一下版本：旧版本上的老毛病已经修过的，别再补一遍。新版本他要在网页顶上点“更新”才用上
（远黛隔几个小时 `git fetch` 看一眼，只看不改）；没有 version 的是这个功能之前的旧版。
他电脑上的程序跟的是开发者的工作分支（不是 main）：更新跟“main 和他分支跟着的远端分支谁新跟谁”。所以推到工作分支前
照旧先合 origin/main；换新的工作分支后，旧分支合进 main 了，他那边会自动转去跟 main。

## 远黛自己修的改动：开发者把关（用户 2026-12-02 要求）

远黛会自己改自己的程序（`yuandai/self_repair.py`）：在副本里改、程序跑全部测试，用户点“同意”后在他电脑上本地提交（作者“远黛”）。
用户说：以后开发者检查，有她提交的修改要把关；等确认她足够可靠了再慢慢放开。所以**每次开始开发时**：

1. 查云端（Supabase 项目 `tctpvythljtfetyeyelc`，schema `pi`，只读）：
   `select task_id, seq, ts, type, data from pi.task_events where type like 'selfrepair.%' order by ts`
   （`proposed` 带完整 patch、她写的原因和测试结果；`applied` = 用户同意了；`merged` = 他更新后程序认出已经在新版里；`failed` / `discarded` / `undone`）。
   不合的、还在等他同意的，要跟用户说一声“那条别点同意”。
2. 对每个还没审过的（以 `docs/SELF_REPAIR_REVIEWS.md` 为准）逐个审：问题是不是真的、原因找得对不对、改法是不是最小且不引入新问题、
   测试是不是真的证明了修好（改之前会失败）、有没有碰到不该碰的（权限、安全、密钥、记忆模块、用户的设置）。
3. 结论写进 `docs/SELF_REPAIR_REVIEWS.md`：
   - **合进 main**：审过没问题的（他同意过的 applied，或还在等他同意的 proposed）→ 在当前分支 `git apply` 她的 patch **原样**提交，
     补全检查后随 PR 合进 main。他电脑上：同意过的，本地那次提交和 main 上的改动一模一样，git pull 不冲突；
     还没同意的，他更新后程序自己认出“已经在新版里了”（`SelfRepair.sync`，倒着套得上就是有了），不再让他点同意。
   - **改了再合**：方向对但有问题 → **先原样提交她的 patch，再另起一个提交改**，记下她错在哪。
     直接合改过的版本的话：同意过的，他 pull 时那几个文件会冲突（他不是开发者，解不了）；没同意的，程序认不出来，还会让他点。
   - **不合 / 要撤回**：有问题的 → 不合；如果用户已经同意、在他电脑上生效了，告诉用户去“她自己修程序”里点撤回，并说明原因。
   - 没被同意的（proposed / failed / discarded）也看一眼，记下她修得怎么样，作为可靠程度的依据。
4. 放开多少由用户决定：开发者只根据记录的成绩提建议（例如“连续 N 次审过都没问题，可以考虑小改动不用你点同意”），不自行放宽
   `self_repair.py` 的把关（禁改文件、大小上限、必须有测试、必须他同意）。

# 远黛自己修程序：开发者审查记录

规则见 [AGENTS.md](../AGENTS.md)「远黛自己修的改动：开发者把关」。每审一个就加一行，按时间顺序。

## 现在的放开程度

**第 0 级（2026-12-02 起）**：她只能在副本里改；程序把关（禁改 .env / config.yaml / data/ / memory/ / AGENTS.md，
≤15 个文件、≤800 行，必须动 tests/，全部测试不能被她改坏）；用户点“同意”才在他电脑上生效；开发者事后逐个审查，审过的才合进 main。

以后要放开（例如小改动不用他点同意、允许改更多文件），由用户根据下面的成绩决定。

## 成绩

| 审查日期 | 编号 / 任务 | 问题（谁发现的） | 用户 | 开发者结论 | 说明 |
|---|---|---|---|---|---|
| 2026-12-02 | selfrepair.failed（12-02 10:31 UTC） | — | 没到他那一步 | 不用审：没出补丁 | 模型接口 429（cache_only_cold，免费模型过载），只读了 2 个文件就停了，没改任何代码。根子是那天所有模型额度都用完（见 PROJECT_STATE 12-02 审查一节），不是自我修复本身的问题 |
| 2026-12-03 | fix001（12-01 17:22 UTC 开始，状态仍是 working） | 她反复遇到 `browser__browser_run_code_unsafe` 的 locator 超时 | 没到他那一步 | 不用审：没出补丁 | 查云端 `pi_task_timeline` 和本机 `data/self_repair/fix001`：她读了 AGENTS.md、PROJECT_STATE.md、tools.py、detours.py、evolve.py 等 10 来个文件，只在读，没动任何代码；那次模型调用之后没有下文，所以没有 patch、没有 tests.txt。云端这个任务的 id 在本机记录里但云端已查不到（`pi_unknown_task`），只能按本机副本判断 |
| 2026-12-03 | fix002（12-02 18:30 UTC） | 在无关项目目录里 `git commit` 被“会改远黛程序自己的东西”拦住 | 没到他那一步 | 不用审：没出补丁 | 同上面 12-02 那条 `selfrepair.failed`：429，没改代码。这条提的问题本身是真的——`tools.py::_command_touches_own` 里 `_GIT_WRITE` 只要命令里有 `git commit` 就拦，不看 `-C` 指到哪个仓库；`where` 只在 `at_root` 时才算，但 `at_root` 是按工具调用的 `cwd` 算的，而 `git -C 别处` 的实际仓库不在 `where` 里。**待办（不在本 PR）**：把 git 写操作的判断改成按命令里 `-C`/`--git-dir` 指向的真实仓库判断 |

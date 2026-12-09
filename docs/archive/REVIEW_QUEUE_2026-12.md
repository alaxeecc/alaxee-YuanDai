# REVIEW_QUEUE 已验老账（2026-12-09 移入 docs/archive/）

> 原位置：`docs/REVIEW_QUEUE.md` 的「已验」一节。已经三方验过收、不再占待验清单；
> 要查某条的结论，在这里找。复活方式：`git log --follow` 回老版本 `docs/REVIEW_QUEUE.md`。

## 已验

| PR | 谁做的 | 谁验的 | 结论 |
|---|---|---|---|
| #271 #273 | ARENA | Cline | 已验：本地离线跑 `tests/test_memory_newest.py`（以新的为准、只留最新、旧标“被更新的改动替代：”不删、restore 找回）、`tests/test_memory_core.py`（常记着/填表资料 `is_profile`）、`tests/test_memory_purge.py`（30 天可找回），27 passed、2 skipped；Python 逻辑与 `memory/supabase/migrations/20261205140000_pi_memory_newest.sql` 标记一致（`test_sql_marks_match_python`）。云端迁移已上线，Supabase 只读查询需凭证，本地无法查云端，其余逻辑已闭环。 |
| #268 | 豆包 | ARENA | 可合，已合（`/openapi.json` 修好，166 条 path） |
| #266 | 豆包 | ARENA | 可合，已合（记忆接口拆出，架构守门测试） |

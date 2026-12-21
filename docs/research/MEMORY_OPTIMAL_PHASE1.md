# item42 Phase1 离线证据摘要

Phase1 的可重复离线评测脚本、证据 JSON 与补记报告位于共享证据目录 C:/AData/Projects/stage1/g3-evidence-1221/item42/，不属于本私有仓版本管理。

- 统一入口：python -X utf8 C:/AData/Projects/stage1/g3-evidence-1221/item42/run_all.py
- 结果与边界：MEMORY_DEEPDIVE_PHASE1_RESULTS.md
- 命令、随机种子、阈值：README.md

摘要：在合成语料上，A2 总误接受率 33.75%→0%，D2 top8 命中率 60%→100%，C3 矛盾组拒绝率 6.25%→100%。真实模型、真实 Supabase/账号、真实数据均未验证，Phase2 接入建议见补记报告。

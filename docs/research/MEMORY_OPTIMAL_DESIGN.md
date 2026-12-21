# MEMORY OPTIMAL DESIGN（研究/设计阶段 / item42）

目标：把远黛记忆体系从“规则链路通了”推进到“质量可量化、可回归、可长期演化最优”。本设计不要求重写产品默认行为；先做离线最优解原型与可重复评测。

---

## 1. 约束与现状（为什么现在不是最优）

- 写入质量：当前证据落点主要依赖字符串证据+相似度，不做语义蕴含/否定极性一致性；这会把“否定反转/条件从句/反话示例”等语义相反句当作同一证据轮次。
- 检索装配：当前预算装配缺少多样性与最小相关性门槛，量大时更容易选进冗余或弱相关条。
- 合并与长期演化：merge 有硬约束但缺少语义矛盾二次校验与质量度量；长期噪声没有体量衰减/归档策略。
- 评测：memory_exam 目前主要验证链路与检查项匹配，缺少对抗证据反转与长期噪声退化的稳定门槛。

本设计对应的风险证据（合成/离线）：

- exp_quoted_bigram_edgecases.json：否定反转句在证据回合匹配上可能被误接入。

---

## 2. 最优解路线（分 5 个关键决策点）

### 决策点 A：写入质量闸门（证据语义）

推荐：A2（证据置信度三档）+ A1（否定极性规则过滤）。

- 新增字段（不影响现有行为前提下先做离线原型）：
  - evidence_confidence: {high, mid, low}
  - polarity_consistent: true/false/unknown
  - evidence_role: {quote, example, hypothesis, report, joke, reset}
- 写入策略（研究原型）：
  - high：said_by_user = true
  - mid：said_by_user = false（进入“远黛猜的/用户否定过”分区逻辑）
  - low：不写入 active（进入待核对或直接跳过，取决于产品允许的研究接入点）

### 决策点 B：冲突与长期一致性（跨设备）

短期：保持 existing latest-by-said_at + stale slack 逻辑。

长期：引入 HLC/device_seq：
- op 带 device_id 与 device_seq
- 云端按 HLC 排序
- 本机 overlay 对 stale 事件做“可见性一致化”（保证两端审计一致）

### 决策点 C：检索装配（多样性 + 门槛）

推荐：D2（预算解剖 + 多样性 + 门槛）。

- 把预算拆分为：core/要求/近期纠正/话题相关
- 在预算追加阶段用 MMR 去冗余：max(score - λ*max_sim)
- 引入最小相关性阈值（BM25/RRF 相对分数）防弱相关灌入

### 决策点 D：合并与长期演化

推荐：短期 C3（合并前语义一致性验证 + 合并失败拒绝）。

- 合并后验证失败：保留旧条，不写入新的 merged 条
- 合并质量度量（离线可做）：
  - contradiction_rate（矛盾引入率）
  - detail_coverage（数字/英文词覆盖率）
  - denotation_shift（否定极性是否保持）

长期：cold/candidate 层（不删原文、可撤回）。

### 决策点 E：评测与回归

推荐：F2（扩展程序化离线评测 + 可 CI 门槛）。

- 扩展 memory_exam 对抗样例：证据反转、条件从句、反话、上下文撤回
- 增加检索端 benchmark：topK 覆盖率/冗余度/预算利用效率

---

## 3. 分期路线图与离线验收（可复制命令）

### 第 1 期：离线最优解验证（只离线，不改产品默认行为）

离线命令（示例）：

- 现有回归先跑：
  - python -m pytest -q tests/test_memory_merge.py tests/test_memory_newest.py tests/test_memory_prefetch.py tests/test_meaning.py tests/test_memory_cues.py tests/test_memory_core.py tests/test_memory_exam.py
- 运行新离线评测脚本：
  - python -m yuandai.memory_optimal_regression --case evidence_polarity --seed 7
  - python -m yuandai.memory_optimal_regression --case retrieval_diversity --seed 7

通过标准：

- P0-1：否定反转误接入率从基线大于 0 的情况降到 0（对合成对抗集）
- P1：多样性原型在 1000 条合成集上提升关键约束类命中率 >= +10%

需要主人授权：否

### 第 2 期：带 feature flag 接入（默认关闭/灰度）

需要实现的落点（未来任务分解）：

- yuandai/memory_tools.py：证据置信度计算与 said_by_user 策略接入
- yuandai/memory.py：select_for_prompt 追加 MMR 与门槛
- yuandai/memory_merge.py：合并后语义一致性验证与失败回退

需要主人授权：可选（若加入真实模型 shadow-eval/真实 embedding）

### 第 3 期：跨设备与隐私治理（需 PI 迁移与产品策略拍板）

需要授权：是（真实 Supabase、真实数据导出/删除策略、权限 scope）

---

## 4. 交付物对齐

- 本设计文档：已在本分支落盘。
- 深度审查报告：在 item42 证据目录落盘（MEMORY_DEEPDIVE_REPORT.md）。
- 离线证据目录：exp_*.json 为合成实验输出，可复现。


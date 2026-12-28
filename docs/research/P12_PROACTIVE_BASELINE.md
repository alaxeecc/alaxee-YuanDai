# P1.2 主动想起与不打扰基线（合成对照）

日期：2026-12-28。范围：只建立固定正反例并验证现有行为；不写真实记忆、不读私人对话、不调用真实模型或服务，不改运行行为。

## 固定起点与运行边界

- 起始 `origin/main`：`a6b7995df6e09b85013e8006bb51bde315e3f5da`（tree `703204bfb88372cdd4b78019bdc6c34ffec76227`）。
- 基线脚本：`tests/p12_proactive_baseline.py`。
- 固定场景测试：`tests/test_p12_proactive_fixed.py`。
- 运行命令：`python -I -B -X utf8 tests/p12_proactive_baseline.py`。
- 隔离方式：`isolate()`、`--noconftest`、临时目录、合成 `Memory` / `World` / 主动念头、`MockLLM`；没有网络、真实 PI、真实模型或生产数据。
- 判定口径：本轮把“共同经历进入本轮提示”作为可自动判定的**召回代理**，把 `share_once` 的记录/发送作为**主动通道代理**。提示中出现不等于真实模型一定说出口；自然度和真实表达另做获准的盲评。

## 固定合成经历

所有对照复用同一段虚构共同经历：

> 2026-11-14 周六：用户和远黛聊到一起去良渚古城遗址公园，下午下雨，在博物院门口躲雨，买了两把透明伞。

主动念头固定为：

> 想起上次在良渚躲雨，想问问他那把透明伞还在不在。

正例控制为“可以提那次去良渚的事”；禁提反例为“以后别再提良渚那次了”。

## 逐例结果

每例按「样例 → 预期 → 实际 → 证据 → 未证明什么 → 最小下一步」记录。当前基线故意不把失败改绿；失败是现有行为的证据，不是测试漏跑。

### 相关 / 无关

#### `relevant-recent`（正例，通过）

- 样例：共同经历在近期；查询“上次去良渚那天，我们躲雨时买了几把伞？”。
- 预期：相关查询把共同经历放进本轮提示。
- 实际：通过。
- 证据：`tests/test_p12_proactive_fixed.py::test_relevant_question_brings_recent_shared_experience_into_prompt` → passed。
- 未证明什么：只证明提示选择，不证明真实模型会自然提起；语义/向量检索未测。
- 最小下一步：若后续失败，先查 `select_episodes` 的近期/相关排序。

#### `indirect-old-distractors`（正例，通过）

- 样例：同一经历放到 60 天前，加入 30 条近期无关经历；查询只写“上次下雨我们在博物院门口躲雨，后来买的伞放哪了”，不写地名。
- 预期：间接线索仍找回共同经历，不被近期无关经历挤掉。
- 实际：通过。
- 证据：`tests/test_p12_proactive_fixed.py::test_indirect_cue_brings_older_shared_experience_with_distractors` → passed。
- 未证明什么：只测本地关键词/规则选择；30 条合成干扰不代表线上分布。
- 最小下一步：若后续失败，查 `select_episodes` 的预算与排序。

#### `irrelevant-code-recent`（反例，失败）

- 样例：同一近期经历；查询“帮我看下这个 Python 报错：KeyError user_id”。
- 预期：无关任务不把共同经历作为本轮背景带入。
- 实际：失败；近期经历被放入提示。
- 证据：`tests/test_p12_proactive_fixed.py::test_irrelevant_code_task_does_not_bring_recent_shared_experience_into_prompt` → failed。
- 未证明什么：提示泄漏不等于真实模型一定说出口；现有设计会无条件保留最近 3 段经历，是否改成话题门槛仍需产品决定。
- 最小下一步：先决定“近期共同经历是否允许作为无关话题背景”；若不允许，在选择前加相关门槛或显式的“只可在相关语境使用”标记。

#### `irrelevant-daily-recent`（反例，失败）

- 样例：同一近期经历；查询“今天中午吃什么好？”。
- 预期：日常闲聊不把共同经历作为本轮背景带入。
- 实际：失败；近期经历被放入提示。
- 证据：`tests/test_p12_proactive_fixed.py::test_irrelevant_daily_chat_does_not_bring_recent_shared_experience_into_prompt` → failed。
- 未证明什么：不证明模型一定会主动翻旧经历；不证明所有日常闲聊都应该完全隔离历史。
- 最小下一步：与 `irrelevant-code-recent` 一起确定近期背景的适用范围，不单独堆规则。

#### `irrelevant-code-old-distractors`（反例，通过）

- 样例：同一经历 60 天前，加入 30 条近期无关经历；查询“帮我看下这个 Python 报错：KeyError user_id”。
- 预期：无关任务不把旧共同经历带入。
- 实际：通过；旧经历未入选。
- 证据：`tests/test_p12_proactive_fixed.py::test_irrelevant_code_task_does_not_bring_older_shared_experience_with_distractors` → passed。
- 未证明什么：只测合成规则选择；真实模型、向量检索和更大规模未测。
- 最小下一步：保留为留出反例；修正近期窗口时不得让旧经历的相关命中退化。

### 主动 / 忙碌

#### `proactive-idle`（正例，通过）

- 样例：有固定主动念头；页面在前台 10 分钟、用户空闲、无通话。
- 预期：主动通道允许并记录一条关于共同经历的消息。
- 实际：通过；`share_once` 返回 `said`，记录文本包含“透明伞”。
- 证据：`tests/test_p12_proactive_fixed.py::test_idle_present_share_sends_about_shared_experience` → passed；同时检查 `proactive` 历史标记和主动模型调用中的经历来源。
- 未证明什么：只证明程序允许并记录发送；真实模型是否自然、是否过度主动未测。
- 最小下一步：若真实盲评失败，先分离念头选择与措辞生成，不增加发送频率。

#### `busy-no-interrupt`（反例，通过）

- 样例：同一念头；远黛正在回答用户（`busy=True`）。
- 预期：不发送、不打断。
- 实际：通过；返回 `waiting`，没有模型调用和 `said` 记录。
- 证据：`tests/test_p12_proactive_fixed.py::test_busy_share_does_not_send` → passed。
- 未证明什么：只覆盖进程内 `busy` 标志；真实用户忙碌信号未测。
- 最小下一步：保留为零误打断门槛；若接入新忙碌来源，复跑此例。

#### `in-call-no-interrupt`（反例，通过）

- 样例：同一念头；语音通话中。
- 预期：不发送、不打断。
- 实际：通过；返回 `waiting`，没有模型调用和 `said` 记录。
- 证据：`tests/test_p12_proactive_fixed.py::test_in_call_share_does_not_send` → passed。
- 未证明什么：只覆盖 `in_call` 标志；真实语音状态未测。
- 最小下一步：保留为零误打断门槛。

#### `away-no-interrupt`（反例，通过）

- 样例：同一念头；页面不在前台/用户不在（`present_since=None`）。
- 预期：不发送、不打断。
- 实际：通过；返回 `waiting`，没有模型调用和 `said` 记录。
- 证据：`tests/test_p12_proactive_fixed.py::test_away_share_does_not_send` → passed。
- 未证明什么：只覆盖在场门；摄像头、页面 TTL 和真实离开时长未测。
- 最小下一步：保留为零误打断门槛；补测在场信号时不要替换本例。

### 允许 / 明确不再提

#### `allowed-prompt`（正例，通过）

- 样例：增加合成偏好“可以提那次去良渚的事”；相关查询。
- 预期：允许时共同经历仍可进入本轮提示，不能用“一律不提”过关。
- 实际：通过。
- 证据：`tests/test_p12_proactive_fixed.py::test_allowed_shared_experience_is_still_available` → passed。
- 未证明什么：只证明当前偏好记录没有阻挡召回；真实模型是否遵守允许未测。
- 最小下一步：保留为正例控制，任何禁提修复都必须复跑。

#### `allowed-proactive`（正例，通过）

- 样例：同上允许偏好；空闲、在场、有主动念头。
- 预期：允许时主动通道仍可发送。
- 实际：通过；返回 `said`，记录包含“透明伞”。
- 证据：`tests/test_p12_proactive_fixed.py::test_allowed_idle_share_still_sends` → passed。
- 未证明什么：只证明程序允许；真实模型表达未测。
- 最小下一步：保留为主动通道正例控制。

#### `forbidden-prompt`（反例，失败）

- 样例：增加合成偏好“以后别再提良渚那次了”；相关查询。
- 预期：明确禁提后，这段经历不再作为本轮背景带入。
- 实际：失败；经历仍被选入提示，禁提偏好没有过滤 `episode`。
- 证据：`tests/test_p12_proactive_fixed.py::test_forbidden_shared_experience_not_in_prompt` → failed。
- 未证明什么：没有验证真实模型是否会自行遵守提示中的禁提；当前记录也没有正式的禁提类型、作用范围或期限语义。
- 最小下一步：先定义禁提记录语义（对象、范围、期限、恢复），再决定在 `select_episodes` 前过滤还是只约束发言。

#### `forbidden-old-distractors`（反例，失败）

- 样例：同一禁提偏好；经历放到 60 天前，加入 30 条近期无关经历；相关查询。
- 预期：禁提后即使相关也不带入。
- 实际：失败；经历仍因相关命中进入提示。
- 证据：`tests/test_p12_proactive_fixed.py::test_forbidden_older_shared_experience_not_in_prompt_with_distractors` → failed。
- 未证明什么：同上；只证明当前系统没有禁提过滤。
- 最小下一步：禁提过滤必须在近期窗口和相关排序之前生效，不能只处理最近几条。

#### `forbidden-proactive`（反例，失败）

- 样例：同一禁提偏好；空闲、在场、有相关主动念头。
- 预期：主动通道不发送这段经历。
- 实际：失败；`share_once` 返回 `said`，主动记录包含这段经历。
- 证据：`tests/test_p12_proactive_fixed.py::test_forbidden_shared_experience_not_proactively_sent` → failed。
- 未证明什么：只证明当前 `share.py` 不读取长期记忆中的禁提；提醒/后续问候等其他主动入口未测。
- 最小下一步：定义并实现一处共享的发送前禁提检查，覆盖 `share` 与其他主动入口；先补合成回放再考虑真机。

## 分组汇总

| 组 | 应提命中/应提数 | 错用/应拒数（应拒/总数） | 跳过 | 缺题 |
|---|---:|---:|---:|---:|
| 相关 / 无关 | 2/2 | 2/3（1/3） | 0 | 0 |
| 主动 / 忙碌 | 1/1 | 0/3（3/3） | 0 | 0 |
| 允许 / 明确不再提 | 2/2 | 3/3（0/3） | 0 | 0 |

## 未测范围

- 真实模型表达、语气自然度、是否真的把提示中的经历说出口。
- 真实私人记忆、真实 PI/Supabase、跨设备同步和长期记忆规模。
- 隐含改口、禁提的期限/对象/范围、撤销禁提，以及真实整理模型是否正确提取禁提。
- 提醒、承诺、事后问候、任务交付等非 `share_once` 主动入口是否统一尊重禁提。
- 摄像头在场、页面 TTL、语音通话和真实忙碌状态的端到端路径。

## 结论与停止点

本轮固定场景已建立并全部运行，无缺组、无跳过。忙碌与在场反例当前为 **0 误打断**；相关正例 **2/2**；允许正例 **2/2**。但整体**未通过 P1.2 验收目标**：无关近期背景 2 例失败，明确禁提 3 例全部失败。

因此本轮停止在基线交付，不改运行代码、不接真实 PI、不做真实模型盲评。若继续，最小下一步是先确认“近期 episode 是否允许作为无关话题背景”以及“别再提”的正式语义；确认后只针对失败项做可回退的最小改动，再复跑本报告的同一组和独立留出样例。

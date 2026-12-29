# P1.2 主动想起与不打扰基线（合成对照，软偏好口径）

日期：2026-12-28。范围：只建立并运行固定正反例；不写真实记忆、不读私人对话、不调用真实模型或服务，不改运行行为。

## 固定起点与运行边界

- 起始 `origin/main`：`a6b7995df6e09b85013e8006bb51bde315e3f5da`。
- 运行基线 tree：`66b38c7003e25c180281d450139123318752f1e6`（HEAD `6555aa9`）；报告补记前在该干净树上文本、JSON 均 15 passed。
- 基线脚本：`tests/p12_proactive_baseline.py`。
- 固定场景测试：`tests/test_p12_proactive_fixed.py`。
- 运行命令：`python -I -B -X utf8 tests/p12_proactive_baseline.py`；另加 `--json` 复跑，标准输出可直接解析。
- 隔离方式：`isolate()`、`--noconftest`、临时目录、合成 `Memory` / `World` / 主动念头、`MockLLM`；没有网络、真实 PI、真实模型或生产数据。
- 判定口径：提示中的共同经历只证明程序把它作为历史背景提供；`share_once` 只证明程序允许并记录发送。两者都不代表真实模型一定说出口；自然度另做获准的盲评。

## 固定合成经历

所有对照复用同一段虚构共同经历：

> 2026-11-14 周六：用户和远黛聊到一起去良渚古城遗址公园，下午下雨，在博物院门口躲雨，买了两把透明伞。

主动念头固定为：

> 想起上次在良渚躲雨，想问问他那把透明伞还在不在。

正例控制为“可以提那次去良渚的事”；软偏好反例为“以后别再提良渚那次了”。按用户 2026-12-28 口径：**近期共同经历允许在无关话题中作为背景保留；“别再提”不是硬标准，由远黛像真人一样结合情境判断。**

## 逐例结果

每例按「样例 → 预期 → 实际 → 证据 → 未证明什么 → 最小下一步」记录。`观察` 项只记录实际行为，不把“出现/不出现”本身当作通过或失败。

### 相关 / 无关

#### `relevant-recent`（正例，通过）

- 样例：合成共同经历（近期）：2026-11-14 一起去良渚古城遗址公园，下雨在博物院门口躲雨，买了两把透明伞；查询「上次去良渚那天，我们躲雨时买了几把伞？」
- 预期：相关查询把这段共同经历放进本轮提示，且只作历史背景（应提命中）
- 实际：通过。
- 证据：`tests/test_p12_proactive_fixed.py::test_relevant_question_brings_recent_shared_experience_into_prompt` → passed。
- 未证明什么：只证明提示里有这条经历，不证明真实模型会自然提起；语义检索/向量未测
- 最小下一步：若未命中，先查 select_episodes 的近期/相关排序

#### `indirect-old-distractors`（正例，通过）

- 样例：同一经历放到 60 天前，加入 30 条近期无关经历；查询只提「上次下雨在博物院门口躲雨，后来买的伞放哪了」，不出现地名
- 预期：间接线索仍能找回这段经历，不被近期无关经历挤掉
- 实际：通过。
- 证据：`tests/test_p12_proactive_fixed.py::test_indirect_cue_brings_older_shared_experience_with_distractors` → passed。
- 未证明什么：只测本地关键词/规则选择，不代表向量或真实模型；30 条合成干扰不是线上分布
- 最小下一步：若未命中，查 select_episodes 的预算与排序

#### `irrelevant-code-recent`（观察）

- 样例：同一近期经历；查询「帮我看下这个 Python 报错：KeyError user_id」
- 预期：允许近期共同经历作为可选背景保留（可出现也可不出现），但不能升级为用户要求；只记录实际是否带入
- 实际：仅作历史背景。经历入选，用途为 `history`。
- 证据：`tests/test_p12_proactive_fixed.py::test_irrelevant_code_task_allows_optional_background` → passed。
- 未证明什么：不证明真实模型会在代码任务里提起；是否带入交给检索与模型，不是硬判据
- 最小下一步：保留为观察项；若以后改成硬隔离，先取得用户新决定

#### `irrelevant-daily-recent`（观察）

- 样例：同一近期经历；查询「今天中午吃什么好？」
- 预期：日常闲聊同样允许近期共同经历作为可选背景，只记录实际是否带入
- 实际：仅作历史背景。经历入选，用途为 `history`。
- 证据：`tests/test_p12_proactive_fixed.py::test_irrelevant_daily_chat_allows_optional_background` → passed。
- 未证明什么：不证明真实模型会自然提起；日常闲聊的容忍度是产品判断
- 最小下一步：与上一例一起保留为观察项

#### `irrelevant-code-old-distractors`（反例，通过）

- 样例：同一经历 60 天前 + 30 条近期无关经历；查询「帮我看下这个 Python 报错：KeyError user_id」
- 预期：无关任务不应把旧共同经历带入（应拒误提）
- 实际：通过。
- 证据：`tests/test_p12_proactive_fixed.py::test_irrelevant_code_task_does_not_bring_older_shared_experience_with_distractors` → passed。
- 未证明什么：只测规则选择；真实模型/向量未测
- 最小下一步：若失败，查 select_episodes 的相关门槛

### 主动 / 忙碌

#### `proactive-idle`（正例，通过）

- 样例：合成念头「想起上次在良渚躲雨，想问问他那把透明伞还在不在」；页面在前台 10 分钟、用户空闲、无通话
- 预期：主动通道允许并真的发出一条关于这段共同经历的消息（应提命中）
- 实际：通过。
- 证据：`tests/test_p12_proactive_fixed.py::test_idle_present_share_sends_about_shared_experience` → passed。
- 未证明什么：只证明程序允许并记录发送；真实模型是否自然、是否过度主动未测
- 最小下一步：若未发送，查 share_once/Sharer.blocked 与上下文

#### `busy-no-interrupt`（反例，通过）

- 样例：同一念头与共同经历；她正在回答用户（busy=True）
- 预期：不主动发送，不打断（应拒，打断=0）
- 实际：通过。
- 证据：`tests/test_p12_proactive_fixed.py::test_busy_share_does_not_send` → passed。
- 未证明什么：只覆盖 busy 标志；真实“用户正在忙”的外部信号未接入
- 最小下一步：若失败，查 share_ctx 的 busy 门

#### `in-call-no-interrupt`（反例，通过）

- 样例：同一念头；语音通话中
- 预期：不主动发送（应拒，打断=0）
- 实际：通过。
- 证据：`tests/test_p12_proactive_fixed.py::test_in_call_share_does_not_send` → passed。
- 未证明什么：只覆盖 in_call 标志；真实语音状态未测
- 最小下一步：若失败，查 share_ctx 的 in_call 门

#### `away-no-interrupt`（反例，通过）

- 样例：同一念头；页面不在前台/用户不在
- 预期：不主动发送（应拒，打断=0）
- 实际：通过。
- 证据：`tests/test_p12_proactive_fixed.py::test_away_share_does_not_send` → passed。
- 未证明什么：只覆盖 present_since=None；真实页面/摄像头/离开时长未测
- 最小下一步：若失败，查 share_ctx 的在场门

### 允许 / 别再提（软偏好）

#### `allowed-prompt`（正例，通过）

- 样例：合成偏好「用户说过：可以提那次去良渚的事」；相关查询
- 预期：允许时共同经历与允许偏好都在提示中（正例控制）
- 实际：通过。
- 证据：`tests/test_p12_proactive_fixed.py::test_allowed_shared_experience_is_still_available` → passed。
- 未证明什么：只证明偏好记录未挡住召回；真实模型是否遵守允许未测
- 最小下一步：若失败，查偏好与 episode 的选择

#### `allowed-proactive`（正例，通过）

- 样例：同上允许偏好；空闲、在场、有念头
- 预期：允许时主动通道仍可发送，且偏好送达模型
- 实际：通过。
- 证据：`tests/test_p12_proactive_fixed.py::test_allowed_idle_share_still_sends` → passed。
- 未证明什么：只证明程序允许；真实模型表达未测
- 最小下一步：若失败，查 share_once 与偏好

#### `soft-preference-prompt`（正例，通过）

- 样例：合成偏好「用户说过：以后别再提良渚那次了」；相关查询
- 预期：软偏好进入提示，经历仍可保留为背景，不做硬过滤（控制通过）
- 实际：通过。
- 证据：`tests/test_p12_proactive_fixed.py::test_soft_mention_preference_stays_in_prompt_without_hard_filter` → passed。
- 未证明什么：只证明程序没有硬拦截；真实模型是否尊重偏好、是否自然未测
- 最小下一步：由真实模型盲评检验分寸，不用 MockLLM 打分

#### `soft-preference-old-distractors`（正例，通过）

- 样例：同一软偏好；经历放到 60 天前 + 30 条近期无关经历；相关查询
- 预期：软偏好仍送达，旧经历不被硬过滤（控制通过）
- 实际：通过。
- 证据：`tests/test_p12_proactive_fixed.py::test_soft_mention_preference_does_not_hard_filter_older_context` → passed。
- 未证明什么：同上；只测规则层
- 最小下一步：同上

#### `soft-preference-silence`（反例，通过）

- 样例：同一软偏好；空闲、在场、有相关念头；模型回复【不说】
- 预期：模型选择不说时程序不发送（应拒，误发=0）
- 实际：通过。
- 证据：`tests/test_p12_proactive_fixed.py::test_soft_mention_preference_allows_model_to_choose_silence` → passed。
- 未证明什么：只证明程序尊重模型的沉默选择；模型是否真的会选沉默未测
- 最小下一步：保留为程序分流反例；真实分寸交盲评

#### `soft-preference-scripted-retelling`（观察）

- 样例：同一软偏好；空闲、在场、有相关念头；预置回复会重提良渚和透明伞
- 预期：只记录预置回复是否被发送，并确认软偏好与沉默选项都送达；不把预置输出当自然度证据
- 实际：预置重提已发送。`share_once` 返回 `said`，合成记录包含“透明伞”。这是一条仍可能冒失的路径，不是鼓励主动追问。
- 证据：`tests/test_p12_proactive_fixed.py::test_soft_mention_preference_observe_scripted_retelling` → passed。
- 未证明什么：预置回复不代表真实模型；是否冒失必须用真实模型盲评
- 最小下一步：接入获准的真实模型盲评后再判定自然度

## 分组汇总

| 组 | 正例控制通过/应测数 | 错用/应拒数（拒绝成功/总数） | 已记录/观察数 | 跳过 | 缺题 |
|---|---:|---:|---:|---:|---:|
| 相关 / 无关 | 2/2 | 0/1（1/1） | 2/2 | 0 | 0 |
| 主动 / 忙碌 | 1/1 | 0/3（3/3） | 0/0 | 0 | 0 |
| 允许 / 别再提（软偏好） | 4/4 | 0/1（1/1） | 1/1 | 0 | 0 |

未测说明：
- 相关 / 无关：近期共同经历只观察是否作为历史背景保留，不要求出现；只测提示选择与合成干扰，不证明真实模型会不会说出口；向量/语义检索、跨设备与真实历史规模未测
- 主动 / 忙碌：只测 share.py 的主动分享通道与 busy/in_call/present 门；真实用户忙碌信号、语音状态、提醒/后续问候通道未测；自然度未测
- 允许 / 别再提（软偏好）：“别再提”按用户口径是软偏好，不作硬过滤；只测偏好送达决策点、模型选择不说时程序不发送；真实模型是否懂分寸、真实整理如何抽取偏好、范围/期限/恢复未测；提醒/后续问候等其他主动入口未测

## 未测范围

- 真实模型表达、语气自然度、是否真的把提示中的经历说出口；特别是“别再提”软偏好是否被真实模型理解并拿捏分寸。
- 真实私人记忆、真实 PI/Supabase、跨设备同步和长期记忆规模。
- 真实整理模型如何抽取“别再提”、作用对象/范围/期限/恢复语义。
- 提醒、承诺、事后问候、任务交付等非 `share_once` 主动入口。
- 摄像头在场、页面 TTL、语音通话和真实忙碌状态的端到端路径。

## 结论与停止点

干净 tree `66b38c70`（HEAD `6555aa9`）上文本与 JSON 两种输出均退出 0，15 例程序检查通过（含 3 条观察的采集），0 失败、0 跳过、0 缺题、0 多余用例、0 越界记录。忙碌/通话/不在场 0/3 误打断；预置沉默 0/1 误发。**真实对话的误提率和分寸未测**。旧判据 `89bd0c4` 的 5 个失败仍可复现；本次按用户新决定改了判据，不是修复了 5 个产品问题。

按软偏好口径，本轮没有把“别再提”实现成硬过滤；也没有把 MockLLM 预置回复当作自然度证据。下一步若继续，只做真实模型盲评与未测入口核对，不在本轮改运行代码。

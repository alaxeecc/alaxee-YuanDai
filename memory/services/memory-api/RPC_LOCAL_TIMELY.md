# 本地“合适的时候主动想起”（timely-local.3）：测试用本地接口，不是 API 0.1 变更

> **timely-local.3：每条候选多一个 `source`（用户选择“猜的事情，用得小心点”）：** 每条拿出来的记忆再多一个“是谁的”：`user_stated`（你说的）、`inferred`（它猜的，你确认过也还是猜的）、`observed`、`unknown`，用词和 0.1 记录的 `assertion_basis` 一样。例如“你好像不爱早起”你说了“对”，这里仍标 `inferred`，只能当参考、说法留余地，不能说成“你说过”。只读；回复形状变了，版本号升级，旧版本请求被拒绝。见 [猜的事情，用得小心点](RPC_LOCAL_GUESS.md)。
>
> **“别再提了”说一次就记住（用户选择 `do_not_mention`）：** 关于一条记忆的 `timely.quiet`（“别再提复查了”）现在不只管主动提醒：它也不拿这条开玩笑（[banter-local.1](RPC_LOCAL_BANTER.md) 的 `quiet`），也不再就它提新问题（[问一句](RPC_LOCAL_TENSION.md)）。还是只有你之后说的话（`timely.lift`）能放开。“这几天别提醒我了”（关于全部）仍然只管提醒。本叠加层新增 `hush_of`／`hush_document`（只读）和问题表上的插入前检查；本接口的请求和回复形状不变。见 [“别再提了”说一次就记住](RPC_LOCAL_HUSH.md)。

> **timely-local.2（用户选择“各处都带上‘是玩笑’”）：** 每条候选在 `standing` 之外再多一个 `tone`。取值：`plain`（照字面）、`joke`（你说是玩笑）、`earnest`（你说是认真的）、`maybe_joke`（伙伴觉得可能是玩笑）；没装语气叠加层时一律 `plain`。
> 例如：你说过“明天我就把老板炒了”，到了“明天”它仍可能成为候选，但标着 `joke`：要提也应该是“那次你开玩笑说……”，而不是“今天要去辞职吗？”。要不要提仍由将来的模型判断。
> 只读：不改记忆、不改“能不能当依据”（玩笑不是否定）。**不需要 `tone` 授权**：藏起来会让玩笑被当成字面事实（`tone` 仍控制记语气和查看完整经过）；网关不能直接调用。回复形状变了，版本号随之升级，旧版本请求被拒绝。

> **timely-local.1（用户选择“各处都带上‘你否定过’”）：** 每条结果多一个 `standing`：`basis`（可以作为依据）或 `negated`（你用自己的话否定过）。被否定的记忆**照样出现**，不隐藏、不是禁忌，只是标明不再作为依据；要不要提、怎么提仍由将来的模型判断。没装纠正叠加层时不可能有否定，一律 `basis`。回复格式变了，所以版本从 .0 升为 .1。

> 产品方向（用户选择 `timely_recall`）：你说过“下周三要去医院复查”，到了那几天能想起来；母亲节快到时，能想起你说过“我妈很喜欢兰花”。
> **这一层不决定说不说话。** 它只回答“现在可能值得想起什么、为什么”，给出候选、线索和以前提起时你的反应；要不要提、什么时候提、怎么说，留给将来接入的模型去判断。没有接入任何模型。
> 建立在 [想起你说过的话](RPC_LOCAL_RECALL.md)、[反应也是经历](RPC_LOCAL_MOMENT.md)、[按意思找经历](RPC_LOCAL_MEANING.md) 之上，只在全新临时 PostgreSQL 17.11＋合成数据上运行；没有云端、真实账号／数据、费用或部署。

## 1. 怎么工作

1. **你说过的时间 → 日期线索（在设备上读）：** [timely-cues.mjs](timely-cues.mjs) 的 `resolveDateWords(words, saidOn)` 按你说话那天，把“今天／明天／后天／大后天”“这周／下周／下下周 + 星期几”“这周末／下周末”“5月12号／12号”读成日期，读不懂就返回 null，不猜。设备调用 `timely.anchor` 记下：哪条记忆、哪个版本、哪几个字、哪一天、是否每年一次。
2. **节日只给名字：** `occasionsBetween(today, days)` 列出接下来的节日（元旦、情人节、妇女节、劳动节、儿童节、教师节、国庆节、平安夜、圣诞节、母亲节、父亲节，以及 2026–2030 年的除夕、春节、元宵、端午、七夕、中秋）。节日本身不对应任何记忆，**和哪条记忆有关由意思判断**：设备把“母亲节”交给本机模型变成数字，作为 `timely.candidates` 的 `meaning` 一起发送。
3. **候选：** `timely.candidates` 返回最多 `limit` 条候选。每条带上它为什么出现（`cues`：你说过的日期离现在几天，以及／或者意思有多接近）和最近 3 次被提起的事实（`brought_up`：伙伴做了什么、你回了话还是没回）。排序只是顺序：先按最近的日期，再按意思接近程度，再按 id，**不是“值不值得说”的打分**。
4. **你说了算：** “别再提复查了”（`timely.quiet`，关于一条记忆）或“这几天别提醒我了”（`about_record_id` 为空，全部静默，可带截止日期）；之后“还是提醒我吧”（`timely.lift`）。`timely.quiets` 列出所有静默，你随时能看到、能改。

## 2. 只写死的信任底线（没有分寸规则）

| 底线 | 说明 | 测试 |
|---|---|---|
| 只提你能想起的、并且要授权 | 只对你当前能想起的记忆（与 recall 同一范围）；需要新授权动作 `timely`（默认无人拥有）。被拒绝的记忆不再出现；撤销授权后立即不再给候选，也不能再记日期或设静默；意思线索还需要 `meaning` 授权 | TM01、TM02、TM03、TM04 |
| 从不编造理由 | 日期必须是这条记忆**当前文字里你说过的字**，否则 FORBIDDEN；日期绑定那个版本，文字变了旧日期就不用；同一句话读出不同日期不会被悄悄替换（VERSION_CONFLICT）；每个版本最多记 5 个时间 | TM01、TM07 |
| 别提就不提 | 静默必须基于你自己的话（`user_stated`；AI 推测即使已确认也不行）。静默期间该记忆不出现；全部静默期间一条都不给；截止日期过后自动恢复；改变授权不会让静默失效；同一个静默改内容：VERSION_CONFLICT | TM03、TM04 |
| 只有你能改主意 | 解除必须是你**在静默之后**说的话，更早的话不能推翻后来的请求（FORBIDDEN）；静默基于的话被你拒绝（“我没说过”），静默不再生效 | TM03、TM05 |
| 只给事实，不下结论 | 回复里没有“该不该说”“现在提醒”之类的字段，客户端发现就当伪造（INTEGRITY_ERROR）；以前的反应只给“回了话／没回／没记录”；没有授权 `moment` 的经历不显示 | TM06、TM09 |
| 什么都不删 | 就算记忆被墓碑化（底层尚未开放的机制，用户已决定不提供），它的日期、关于它的静默、静默和你那句话之间的链接都还在；被引用的记忆删不掉（外键直接拒绝）；角色没有删除权限，也没有任何清除触发器 | TM08 |
| 记忆本身不动 | 记日期、给候选都不改变任何记忆（数据／策略 epoch 不变）；角色唯一可写的表是 `timely_anchors`、`timely_quiets` | TM01、TM10 |
| 不会把伪造的回复当成功 | 天数与日期对不上、没请求却带意思分数、多于 3 次经历、顺序不对、静默期间还给候选、日期被改、request_id 不符：INTEGRITY_ERROR；默认关闭；结果未知即 UNAVAILABLE、单次发送 | TM09 |
| 日期是你的日子 | “今天”只能和服务器的 UTC 日期相差一天以内（时区）；静默的截止日期不能早于昨天。设备先检查，数据库自己再检查一遍 | TM04 |

**刻意没有的东西：** 提醒频率上限、“提前几天提醒”、相关度阈值、“该不该说”的判断。这些是分寸，交给模型和相处中的反馈（[Companion §4.6](../../docs/architecture/PERSONAL_IDENTITY_AND_COMPANION.md#character-and-judgment)）。

## 3. 接口（本地，`timely-local.3`）

请求格式：`{ version:'timely-local.3', request_id, operation, context, body }`，context 由**未改动**的 0.1 校验器检查。日期写成 `YYYY-MM-DD`。

- `timely.anchor` `{ record_id, version, words, on, yearly }`：`words` 1–40 字、不含控制字符。返回 `{ anchor:{ record_id, version, words, on, yearly, anchored_at }, created }`。
- `timely.candidates` `{ today, horizon_days, meaning, limit }`：`horizon_days` 0–30，`limit` 1–10，`meaning` 为 `null` 或 `{ model_id, vector }`（数字写法同 meaning-local.2）。返回 `{ quiet, candidates:[{ record_id, version, cues, brought_up, standing:'basis'|'negated', tone, source }] }`。全部静默时 `quiet` 为 `{ quiet_id, until }`、`candidates` 为空。线索：`{ type:'date', words, on, days_away }`、`{ type:'meaning', score }`；经历：`{ moment_id, kind, at, reaction:'words'|'no_reply'|null }`。每年一次的日期按下一次到来计算（2 月 29 日在平年落到 2 月 28 日）。
- `timely.quiet` `{ quiet_id, about_record_id|null, said_record_id, until|null }`：`quiet_id` 由调用方选（重发安全）。返回 `{ quiet, created }`。
- `timely.lift` `{ quiet_id, said_record_id }`：返回 `{ quiet, changed }`。
- `timely.quiets` `{ today }`：最多 20 条，最近的在前。

## 4. 组成

| 部分 | 文件 |
|---|---|
| 设备端读日期、列节日 | [timely-cues.mjs](timely-cues.mjs)（纯函数，无 I/O、不读时钟）、[timely-cues.test.mjs](timely-cues.test.mjs) |
| 数据库叠加层 | [sql/timely-fixture.sql](sql/timely-fixture.sql)：`timely_anchors`、`timely_quiets`、角色 `pi1_memory_rpc_timely_v1`（只读 meaning／moment 表）、`apply_timely`／`run_timely`／`timely_dispatch` |
| 本地校验 | [timely-request.mjs](timely-request.mjs)：严格请求解码、日期范围检查、回复校验（天数一致、不许带结论、有序、限长）|
| 宿主侧后端 | [timely-rpc-backend.mjs](timely-rpc-backend.mjs)：由 meaning 后端派生，传输防护相同（单次发送、严格限长回复、结果未知即 UNAVAILABLE、默认关闭）|
| 测试 | [timely-rpc-sql.test.mjs](timely-rpc-sql.test.mjs)、[timely-sql-fixtures.mjs](timely-sql-fixtures.mjs)，通过 verify-sql 白名单运行；意思用**真实的本机模型**计算 |

**未改动：** API 0.1 契约、严格 JSON 解码器、读取／写入／审阅／recall／tension／moment／meaning 叠加层与后端、`rpc-backend.mjs`、`run_read`、identity SQL、`fingerprint.mjs`。授权动作约束 `grants_actions_check` 在本叠加层中重新定义，仅加入 `timely`。

## 5. 验证

- **TM 套件：** Node v22.22.3、PostgreSQL 17.11（无 TCP，fsync on）。TM01–TM10 **10/0／7776.558825ms**，exit 0，清理确认，网络拒绝 0。
- **读日期／节日：** TC01–TC04 **4/0／78.506432ms**（纯函数，无数据库）。
- **变异测试：** 47 个临时变异检出 46 个，覆盖授权、版本绑定、日期范围、每年一次、条数与顺序、不许带结论、原话检查、静默／截止／拒绝／解除、以前的经历、两种忘记、角色边界、数据库自己的日期检查、后端回复校验、默认关闭、请求校验。第一轮有 6 个未检出，都是测试缺口（被拒绝的记忆、有日期的候选超过条数、“日期优先”排序、撤销授权后重记日期、没授权设静默、数据库自己的日期检查），已补测试。剩下的 `eligible_ignores_recallable`（候选不检查“能否想起”）在现有写入路径下是等价变异：确认／拒绝都会产生新版本，旧日期因版本绑定失效；墓碑化未开放（用户已决定不提供，装上守护后被数据库拒绝）；别人的记忆按人过滤；记日期时已检查能否想起。用管理员直接改状态模拟会违反底层修订一致性检查，所以没有硬造。
- **开发中发现的问题：** ①查不到记忆时，记录变量未赋值导致报错，被报成 UNAVAILABLE 而不是 NOT_FOUND，已修正；②过期的“今天”／截止日期由数据库拒绝时，后端按设计只能报 UNAVAILABLE，现改为设备端先用本机时钟拒绝（INVALID_REQUEST），数据库检查保留。
- **timely-local.2 复验：** 10/0／6703.397212ms（TM01 检查 `tone`；TM09 新增：旧版本号被拒绝，伪造回复缺 `tone`／未知的词；TM10：timely 角色能调用 `tone_now`，网关不能）。真实语气由 TO10 验证。
- **timely-local.1 复验：** TM01–TM10 **10/0／8094.887322ms**，exit 0，清理确认；变异 49/50（1 个与此前相同的等价变异）（新增：候选不带 standing、不给 timely 角色执行权、校验接受任意 standing）。TC 读日期套件只改了注释，未重跑。
- **其他套件：** verify-sql 白名单只增加了一项；其他套件不加载本叠加层，未重跑。

## 6. 如实说明

- **这是 API 0.1 之外的本地接口**，0.1 宿主和官方客户端都不支持；若要成为正式接口，需要单独的契约版本。
- **不会自己开口：** 没有接入模型，也没有定时器或推送。谁来定期调用 `timely.candidates`、拿到候选后说不说，都还没有。
- **农历只到 2030 年：** 春节、元宵、端午、七夕、中秋按 2026–2030 年的公历日期表（来自公开日历，2029 年逐条核对过）；表外年份 `lunar_known:false`，不猜。清明、重阳等未列入。
- **读日期的范围有限：** 只认上面列出的说法；“月底”“过两天”“国庆后”之类读不懂，返回 null。“12号”只往后看一个月。
- **小模型会漏：** 母亲节 → 兰花（.492）、父亲节礼物 → 保温杯（.584）、中秋 → “中秋想回老家”（.697）都排第一，但分数彼此接近；“春节快到了”**没找到对的**（排第一的是中秋，.499）。所以只给候选，不设阈值。
- **没有“一并清除”：** 用户决定什么都不删。早先这里有“记忆被墓碑化／删除时一并清除”的触发器和级联外键，装上 [keep-local.0](RPC_LOCAL_KEEP.md) 后已走不到，现已拿掉。TM08 现在验证相反的事：在管理员事务里墓碑化相关的每条记忆，日期、静默和链接原样都在；删除被引用的记忆被数据库拒绝；随后回滚（基线完整性检查要求墓碑在已绑定的调用上下文中提交）。“忘了”是纠正，见 [correction-local.0](RPC_LOCAL_CORRECTION.md)。 TM07 中“文字变了”由管理员直接改数据模拟。
- **复验（清理旧的“一并清除”）：** 本叠加层的清除触发器、级联／置空外键和角色的删除权限已拿掉，旧测试改为“什么都不删”版本。TN 12/0（8829.131411ms）、MO 11/0（6037.437151ms）、MN 10/0（6539.142852ms）、TM 10/0（7151.397369ms）、CR 11/0（8040.427269ms）、KP 5/0（2264.67215ms），均 exit 0、清理确认、网络拒绝 0；变异 TN 33/33、MO 22/22、MN 37/38、TM 52/53、CR 53/53、KP 27/28（未检出的都是此前记录过的等价变异）。
- **都是合成数据：** `timely`／`meaning`／`moment` 授权与 Client 是合成管理员数据。
- **不是托管服务：** 桥接只是测试序列化，不是 PostgREST 或网络；本地事务原子性不等于可靠的托管服务。

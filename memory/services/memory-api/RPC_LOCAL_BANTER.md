# 本地“拿共同经历开个小玩笑”（banter-local.1）——测试用本地接口，不是 API 0.1 变更

> **banter-local.1（用户选择“‘别再提了’说一次就记住”）：** 你说过“别再提复查了”（[timely.quiet](RPC_LOCAL_TIMELY.md)，关于这一条），它就连玩笑也不开：`why_not: 'quiet'`，每条回答旁边多一个 `quiet`（那句“别再提了”：`{ quiet_id, said_record_id, until, set_at }`，没有就是 `null`），设备据此核对。只有你**之后**说的话（`timely.lift`）能放开；你否认说过的那句不再算数；“这几天别提了”到期就放开（服务器拿不到你那边的日期，宁可多安静一天）。判断顺序：`not_yours` → `all_held` → `held` → `quiet` → `earnest`。回复形状变了，版本号从 .0 升为 .1，旧版本请求被拒绝；日期检查顺带收紧，不再接受“2月30日”这种不存在的日子。见 [“别再提了”说一次就记住](RPC_LOCAL_HUSH.md)。

> 用户选择（2026-11-17，`shared_joke_back`）：**能拿共同经历开个小玩笑**。比如你又说“今晚一定早睡”，它可以轻轻接一句“上次你也这么说的哦”——只在气氛合适、你开得起玩笑的时候。
> 产品方向见 [Companion §4.6](../../docs/architecture/PERSONAL_IDENTITY_AND_COMPANION.md#character-and-judgment)：底线写死，分寸靠相处。**什么时候开、怎么开、要不要开，是将来模型的判断**，参考的是经历：它开过的玩笑和你当时的反应已经由 [moment-local](RPC_LOCAL_MOMENT.md) 记下（`kind: 'joke'`，你的原话或“没回”）。本单元**不替它判断**，只守住开错了就挽回不了的那几条线，并让你自己说了算。
> 本单元只在全新临时 PostgreSQL 17.11＋合成数据上运行；没有云端、真实账号／数据、费用或部署，也没有接入任何大模型。

## 1. 只写死的信任底线

| 底线 | 例子 | 测试 |
|---|---|---|
| 只拿**你说过的**事开玩笑 | AI 对你的推测（哪怕已确认）不是你们的共同经历，标为 `not_yours`；你的话也不能把它变成玩笑素材 | BA05 |
| 你说过“我是认真的”就不拿它开玩笑 | “我爸住院了”被你标成认真的（[tone-local.0](RPC_LOCAL_TONE.md) 的 `earnest`）→ `earnest`；**之后**你说“这个现在可以开玩笑了”才放开；你再说一次“我还是认真的”又收回。早先的“可以开玩笑”打不开之后才说的“认真”；伙伴觉得“可能是玩笑”不影响任何一边 | BA04 |
| “别拿这个开玩笑”只管这一条 | 你说了之后这条标为 `held`，别的照常；你后来说“这个可以开玩笑了”就放开。也可以是同一句话：“我爸住院了，别拿这个开玩笑” | BA02 |
| “先别跟我开玩笑”管所有 | 标为 `all_held`，连你单独放开过的、之后才说的都算在内；你说“好了，可以开玩笑了”才放开，单独说过“别拿这个开玩笑”的那条仍然不开 | BA03 |
| 只有你自己的话算数 | 必须是你本人说的、现在能想起的话（`user_stated`），并有新的授权动作 `banter`（默认无人拥有）；伙伴不能替你“暂停”或“放开”；在那条记忆出现**之前**说的话不算是关于它的（FORBIDDEN）；你否认说过的话（“我没说过”）不再算数，历史照样显示 | BA05 |
| 否定过的不是禁区 | 你后来否定的话照样能拿来开玩笑（“你以前还说……”），`standing: negated` 一并给出（[§4.5](../../docs/architecture/PERSONAL_IDENTITY_AND_COMPANION.md) 第 9 条：否定不是禁忌） | BA04 |
| 不悄悄覆盖 | 同一个 id 重发同样内容得到原来那条（`created:false`）；内容不同返回 VERSION_CONFLICT；同时到达也只存一条 | BA06 |
| 什么都不删 | 你的每一句“别…／可以了”都只增加、不修改、不删除（改主意就是新的一句，全都留着）；外键不级联，没有任何清除触发器；问一下“能不能开玩笑”不改任何记忆、语气或其他叠加层 | BA01、BA08 |

**刻意没有的东西：** 频率限制、冷却时间、“一天最多开几次”、心情／分数／“他烦了”这类字段。数据库表里也没有这样的列（BA08 检查）。

## 2. 接口（本地，`banter-local.1`）

请求格式：`{ version:'banter-local.1', request_id, operation, context, body }`，context 由**未改动**的 0.1 校验器检查。

- `banter.say` `{ word_id, about_record_id|null, stance:'hold'|'allow', said_record_id }`：记下你的话。`about_record_id` 为 `null` 表示关于“开玩笑”这件事本身（“先别跟我开玩笑”／“好了，可以开玩笑了”）。`said_record_id` 是你说这句话的那条记忆，**必填**，伙伴没有自己的“暂停”。每条记忆、以及“关于开玩笑本身”，各最多 20 句（存储上限，不是分寸规则）。返回 `{ word, created }`。
- `banter.may` `{ record_ids }`（1–20 条互不相同）：按请求顺序回答每条现在能不能拿来开玩笑。返回 `{ all_held, all_words, records:[{ record_id, standing, tone, may_joke, why_not, words, quiet }] }`。`why_not` ∈ `not_yours`／`all_held`／`held`／`quiet`／`earnest`，能开时为 `null`。只读。

每句话的形状：`{ word_id, about_record_id, stance, said_record_id, applies, made_at }`；你现在想不起的话（被否认、超出范围）不指向原话（`said_record_id: null`），`applies` 说明它还算不算数。

**判断顺序（写死的只有这些）：** 不是你说的 → `not_yours`；你说过先别开玩笑 → `all_held`；你说过别拿这条开玩笑 → `held`；你说过别再提这条 → `quiet`；你说过是认真的、之后没说可以 → `earnest`；否则可以。设备端会按回复里附带的“你的话”逐条核对这些结论（`not_yours` 除外，设备看不到来源），对不上就当伪造回复。

以前开过的玩笑和你的反应，用 `moment.list { about_record_id, kind:'joke' }` 就能看到（BA01 演示）；本接口不重复存。

## 3. 组成

| 部分 | 文件 |
|---|---|
| 数据库叠加层 | [sql/banter-fixture.sql](sql/banter-fixture.sql)：只能插入的角色 `pi1_memory_rpc_banterer_v1`（无 UPDATE、无 DELETE；对语气表只读）、`banter_words` 表、按对象的事务级咨询锁、`banter_why_not`／`apply_banter`／`run_banter`／`banter_dispatch` |
| 本地校验 | [banter-request.mjs](banter-request.mjs)：严格的请求解码与回复校验（多出任何字段都拒绝，包括“心情”“冷却”字段） |
| 宿主侧后端 | [banter-rpc-backend.mjs](banter-rpc-backend.mjs)：由语气后端派生，传输防护相同（单次发送、严格限长回复、结果未知即 UNAVAILABLE、默认关闭） |
| 测试 | [banter-rpc-sql.test.mjs](banter-rpc-sql.test.mjs)、[banter-sql-fixtures.mjs](banter-sql-fixtures.mjs)，通过 verify-sql 白名单运行 |

**未改动：** API 0.1 契约、严格 JSON 解码器、读取／写入／审阅／recall／tension／moment／meaning／timely／correction／keep／tone 叠加层的代码与测试、`rpc-backend.mjs`、`run_read`、`fingerprint.mjs`。只改了 verify-sql 白名单（加入本测试）；授权动作约束 `grants_actions_check` 在本叠加层中重新定义，仅加入 `banter`，保留原有动作。

## 4. 验证

- **BA 套件：** Node v22.22.3、PostgreSQL 17.11（无 TCP，fsync on）。BA01–BA08 **8/0／9593.291733ms**，exit 0，清理确认，网络拒绝 0。
- **变异测试：** 72 个临时变异全部检出：首轮 71/72（覆盖四条底线的判断顺序、“我是认真的”之后才放开、伙伴的“可能是玩笑”不影响、被否认的话不算数、只看同一对象、你的话的来源／授权／时间、不悄悄覆盖、并发、存储上限、数据库形状检查、只能插入、外键不级联、无触发器、无“冷却”列、内部函数不可达、设备端逐条核对）；唯一漏网的是“找最近一句时忘了按主人过滤”（别人的“先别开玩笑”会管到你），随即在 BA03 补上另一位用户的一行，该变异单独复跑检出，BA 套件复跑即上面的结果。
- **其他套件：** 其他叠加层的代码未改，不加载本叠加层，未重跑（verify-sql 只多了一个白名单项）。

## 5. 如实说明

- **这是 API 0.1 之外的本地接口**，0.1 宿主和官方客户端都不支持。若要成为正式接口，需要单独的契约版本。
- **数据库拦不住嘴：** `banter.may` 是开口前必须问的答案，伙伴改不了它，只有你的话能改；但真正说什么由将来的模型决定，本单元管不到说出口的那一刻。开过的玩笑照样如实记进 moment（记录永远不会被拒绝，否则就成了隐瞒经历）。
- **不判断、不理解：** 什么时候气氛合适、你开不开得起玩笑、怎么接得自然，都是模型的工作，没有接入；测试由测试本身扮演伙伴和你。
- **识别“别开了”这类话不在这里：** 从对话里听出“别拿这个开玩笑”并记成 `hold`，要靠将来的模型；本单元只保存记下的结果。
- **“先别开玩笑”不会自己过期：** 没有计时，直到你说可以为止；要不要轻轻问一句“现在可以了吗”，也是模型的分寸。
- **都是合成数据：** `banter` 授权与 Client 是合成管理员数据。
- **不是托管服务：** 桥接只是测试序列化，不是 PostgREST 或网络；本地事务原子性不等于可靠的托管服务。

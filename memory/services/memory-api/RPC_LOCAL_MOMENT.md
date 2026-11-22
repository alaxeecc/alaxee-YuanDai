# 本地“你的反应也是经历”（moment-local.3）——测试用本地接口，不是 API 0.1 变更

> **moment-local.3：每件事多一个 `about_source`（顺序同 `about_record_ids`），你用话回的反应多一个 `source`（“没回”为 `null`）（用户选择“猜的事情，用得小心点”）：** 每条拿出来的记忆再多一个“是谁的”：`user_stated`（你说的）、`inferred`（它猜的，你确认过也还是猜的）、`observed`、`unknown`，用词和 0.1 记录的 `assertion_basis` 一样。例如“你好像不爱早起”你说了“对”，这里仍标 `inferred`，只能当参考、说法留余地，不能说成“你说过”。只读；回复形状变了，版本号升级，旧版本请求被拒绝。见 [猜的事情，用得小心点](RPC_LOCAL_GUESS.md)。
>
> **moment-local.2（用户选择“各处都带上‘是玩笑’”）：** 每件事再多一个 `about_tone`（关于的每条记忆怎么说的，顺序同 `about_record_ids`），每条用你的话回应的反应再多一个 `tone`（“没回”为 `null`）。取值：`plain`（照字面）、`joke`（你说是玩笑）、`earnest`（你说是认真的）、`maybe_joke`（伙伴觉得可能是玩笑）；没装语气叠加层时一律 `plain`。
> 例如：伙伴提议“要不要帮你写辞职信？”，你回“哈哈开玩笑的，别写”。如果这句回应标成玩笑，就不会被当成你的真实感受；“炒老板”那句的语气也一并给出。
> 只读：不改记忆、不改“能不能当依据”（玩笑不是否定）。**不需要 `tone` 授权**：藏起来会让玩笑被当成字面事实（`tone` 仍控制记语气和查看完整经过）；网关不能直接调用。回复形状变了，版本号随之升级，旧版本请求被拒绝。

> **moment-local.1（用户说“继续”，接着“各处都带上‘你否定过’”做）：** 每件事多一个 `about_standing`（这件事关于的每条记忆还能不能当依据，顺序同 `about_record_ids`），每条用你的话回应的反应多一个 `standing`（“没回”为 `null`）。取值只有 `basis` 或 `negated`。
> 例如：伙伴提议“要不要再点那家外卖？”，你回“别提了，烦”；后来你说“其实那次没生气”。这件事和你的原话照样都在，只是那句回应标成 `negated`，不会再被当成你的感受。
> 仍然只存经历、不存结论：标记不是“评价”，只是告诉使用的人你否定过哪句话。**不需要 `correct` 授权**；只读，不改经历、不改记忆。回复形状变了，版本号从 `moment-local.0` 升为 `moment-local.1`。

> 产品方向（用户，见 [Companion §4.6](../../docs/architecture/PERSONAL_IDENTITY_AND_COMPANION.md#character-and-judgment)：底线写死，分寸靠相处）：
> 伙伴做过的事（问了一句、提了个建议、开了个玩笑、送了东西、提醒、安慰）和**你实际怎么回应的**（你自己的话，或者就是没回）都记成经历。
> 例如：你说过“这家外卖味道一般”，它下次提议“换一家吧？”，你回了“别了，换一家吧”——这一来一回都留下来，下次它就有经历可参考。
> **只存经历，不存结论：** 没有“他烦了”“他喜欢”“打分”这类字段，也不加“多久才能再问”之类的分寸规则。怎么理解这些经历，留给将来接入的模型在用的时候判断。
> 本单元建立在 [“想起你说过的话”](RPC_LOCAL_RECALL.md) 之上，只在全新临时 PostgreSQL 17.11＋合成数据上运行；没有云端、真实账号／数据、费用或部署。

## 1. 只写死的信任底线

下面这些错了就无法挽回，所以写成强制规则；除此之外不设任何判断规则。

| 底线 | 说明 | 测试 |
|---|---|---|
| 反应只能是你自己的话 | “用话回应”必须是你本人说的记忆（`user_stated`），而且是在这件事**之后**记下的。AI 的推测（哪怕已确认）、你以前说过的旧话，都不能冒充你的反应（FORBIDDEN／NOT_FOUND）；它所关于的那条记忆本身也不能当作回应（INVALID_REQUEST）| MO04 |
| 伙伴的话不会变成“你说过的” | 伙伴说的原文单独存放，recall 永远搜不到它 | MO01 |
| “没回”只是事实 | 没回之后你又回了，可以补上；但你已经回过话，就再也不能记成“没回”（VERSION_CONFLICT）。两者同时到达时由数据库逐个处理，不会同时成立 | MO03、MO09 |
| 不悄悄覆盖 | 同一个 id 重发同样内容，得到原来那条（`created:false`）；内容不同返回 VERSION_CONFLICT | MO02 |
| 只关于你能想起的事，并且要授权 | 所关于的每条记忆都必须是你当前能想起的（与 recall 同一范围），并有新的授权动作 `moment`（默认无人拥有）。不可见返回 NOT_FOUND，没授权返回 FORBIDDEN | MO05、MO11 |
| 被拒绝就不再用 | 被拒绝的回应不再显示；所关于的记忆被拒绝时，整件事不再显示，也不能再补记反应 | MO07 |
| 什么都不删 | 就算记忆被墓碑化（底层尚未开放的机制，用户已决定不提供），关于它的经历（连同伙伴原话）和它作为回应的那一条都还在；被引用的记忆删不掉（外键直接拒绝）；角色没有删除权限，也没有任何清除触发器 | MO08 |
| 记忆本身不动 | 记录经历不修改任何记忆（数据／策略 epoch 不变）| MO01 |

**刻意没有的东西：** 情绪／评价／分数字段、频率限制、“只能问一次”、冷却时间。数据库表里也没有这样的列（MO11 检查）。

## 2. 接口（本地，`moment-local.3`）

请求格式：`{ version:'moment-local.3', request_id, operation, context, body }`，context 由**未改动**的 0.1 校验器检查。

- `moment.record` `{ moment_id, kind, text, about_record_ids }`：记下伙伴做的一件事。`kind` ∈ question／suggestion／joke／gift／reminder／comfort／other；`text` 1–300 字、单行；`about_record_ids` 1–5 条互不相同的记忆。返回 `{ moment, created }`。
- `moment.react` `{ moment_id, reaction:{ type:'words', record_id } }` 或 `{ moment_id, reaction:{ type:'no_reply' } }`：记下你的反应。每件事最多 20 条话语回应（存储上限，不是分寸规则）；“没回”最多一条。
- `moment.list` `{ about_record_id|null, kind|null }`：最近 20 件仍可见的事，按时间从新到旧，可按记忆或类型筛选。想起某条记忆时，可以一并看到“这件事上我做过什么、你是怎么回应的”。

每件事的形状：`{ moment_id, kind, text, about_record_ids, about_standing, recorded_at, reactions:[{ type, record_id, standing, noted_at }] }`。

## 3. 组成

| 部分 | 文件 |
|---|---|
| 数据库叠加层 | [sql/moment-fixture.sql](sql/moment-fixture.sql)：只能插入的角色 `pi1_memory_rpc_momenter_v1`（无 UPDATE、无 DELETE）、`moments`／`moment_about`／`moment_reactions` 表、按事件的事务级咨询锁、`apply_moment`／`run_moment`／`moment_dispatch` |
| 本地校验 | [moment-request.mjs](moment-request.mjs)：严格的请求解码与回复校验（多出任何字段都拒绝，包括“评价”字段）|
| 宿主侧后端 | [moment-rpc-backend.mjs](moment-rpc-backend.mjs)：由 tension 后端派生，传输防护相同（单次发送、严格限长回复、结果未知即 UNAVAILABLE、默认关闭）|
| 测试 | [moment-rpc-sql.test.mjs](moment-rpc-sql.test.mjs)、[moment-sql-fixtures.mjs](moment-sql-fixtures.mjs)，通过 verify-sql 白名单运行 |

**未改动：** API 0.1 契约、读取／写入／审阅／recall／tension 叠加层与后端、`rpc-backend.mjs`、`run_read`、identity SQL、`fingerprint.mjs`。授权动作约束 `grants_actions_check` 在本叠加层中重新定义，仅加入 `moment`，保留原有动作。

## 4. 验证

- **moment-local.2 复验：** 11/0／5972.590317ms（MO01 检查 `about_tone`／反应的 `tone`；MO10 新增：旧版本号被拒绝，伪造回复语气缺失、数量不对、未知的词、你的话缺语气、给“没回”加语气，均 INTEGRITY_ERROR；MO11：momenter 能调用 `tone_now`，网关不能）。真实语气由 TO10 验证。
- **moment-local.1 复验：** MO01–MO11 **11/0／6372.091084ms**（MO01 检查标记；MO10 新增伪造回复：标记缺失、数量不对、未知的词、你的话缺标记、给“没回”加标记，均 INTEGRITY_ERROR）。真实否定后的标记由 CR13 验证。变异 32/32（新增 10 个）。
- **MO 套件：** Node v22.22.3、PostgreSQL 17.11（无 TCP，fsync on）。MO01–MO11 **11/0／6297.381043ms**，exit 0，清理确认，网络拒绝 0。
- **变异测试：** 21 个临时变异全部检出（覆盖授权、可见性、覆盖保护、“没回”规则、串行化、回应来源与时间、拒绝隐藏、两个忘记触发器、筛选、后端回复校验、默认关闭、不允许评价字段）。变异测试之后只改了守卫报错名（`…REQUIRES_FRESH_RECALL_OVERLAY`，不在任何变异点上），随后 MO 复跑即上面的结果。
- **开发中修正的两处：** ①只能插入的角色不能用 `SELECT … FOR UPDATE` 加锁，改为按事件的事务级咨询锁；②测试里一条“回应”误在事件之前保存，按底线本应被拒，已调整测试顺序。
- **其他套件：** verify-sql 白名单变更后，TN01–TN12 复跑 **12/0**。WS／WR／D／RS／RC 不加载本叠加层，未重跑。

## 5. 如实说明

- **这是 API 0.1 之外的本地接口**，0.1 宿主和官方客户端都不支持。若要成为正式接口，需要单独的契约版本。
- **不判断、不理解：** 什么时候提议、怎么说、从经历里读出“他不喜欢这样”，都是模型的工作，本单元不做，也没有接入任何大模型或嵌入模型。测试由测试本身扮演伙伴。
- **“没回”由调用方记录：** 何时算“没回”没有内置计时，由对话层决定；之后补回的话仍可记下。
- **没有“一并清除”：** 用户决定什么都不删。早先这里有“记忆被墓碑化／删除时一并清除”的触发器和级联外键，装上 [keep-local.0](RPC_LOCAL_KEEP.md) 后已走不到，现已拿掉。MO08 现在验证相反的事：在管理员事务里墓碑化相关的每条记忆，经历、伙伴原话和你的回应原样都在；删除被引用的记忆被数据库拒绝；随后回滚（基线完整性检查要求墓碑在已绑定的调用上下文中提交）。“忘了”是纠正，见 [correction-local.0](RPC_LOCAL_CORRECTION.md)。
- **复验（清理旧的“一并清除”）：** 本叠加层的清除触发器、级联／置空外键和角色的删除权限已拿掉，旧测试改为“什么都不删”版本。TN 12/0（8829.131411ms）、MO 11/0（6037.437151ms）、MN 10/0（6539.142852ms）、TM 10/0（7151.397369ms）、CR 11/0（8040.427269ms）、KP 5/0（2264.67215ms），均 exit 0、清理确认、网络拒绝 0；变异 TN 33/33、MO 22/22、MN 37/38、TM 52/53、CR 53/53、KP 27/28（未检出的都是此前记录过的等价变异）。
- **都是合成数据：** `moment` 授权与 Client 是合成管理员数据。
- **不是托管服务：** 桥接只是测试序列化，不是 PostgREST 或网络；本地事务原子性不等于可靠的托管服务。

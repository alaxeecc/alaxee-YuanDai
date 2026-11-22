# 本地“发现矛盾时问一句”（tension-local.4）——测试用本地接口，不是 API 0.1 变更

> **tension-local.4：每个问题多 `record_source`（两边各一个，顺序同 `record_ids`）和 `answer_source`（没回答时为 `null`）。问“你之前不是说……”之前，先看那条是不是它猜的（用户选择“猜的事情，用得小心点”）：** 每条拿出来的记忆再多一个“是谁的”：`user_stated`（你说的）、`inferred`（它猜的，你确认过也还是猜的）、`observed`、`unknown`，用词和 0.1 记录的 `assertion_basis` 一样。例如“你好像不爱早起”你说了“对”，这里仍标 `inferred`，只能当参考、说法留余地，不能说成“你说过”。只读；回复形状变了，版本号升级，旧版本请求被拒绝。见 [猜的事情，用得小心点](RPC_LOCAL_GUESS.md)。
>
> **喜好变了，自然地问一句（用户选择 `preference_conflict`）：** 就一条喜好问的问题，还在等你回答时，[“你说过的喜好”清单](RPC_LOCAL_PREFER.md)（prefer-local.1）会把这条标为 `asking`，不悄悄照旧做；你的回答也跟着那条喜好一起给出。问和答都不把旧的喜好标成否定。本接口代码、请求和回复都没改。

> **“别再提了”说一次就记住（用户选择 `do_not_mention`）：** 装了[合适的时候主动想起](RPC_LOCAL_TIMELY.md)这一层之后，你说过“别再提复查了”的记忆，不能再拿来**提新问题**（无论在问题的哪一边，FORBIDDEN，什么都不存）。以前问过的问题照样在，你照样能回答，也能说“别问了”。由 timely 叠加层在问题表上加的一个“插入前”检查实现；请求和回复形状不变，版本号不变。见 [“别再提了”说一次就记住](RPC_LOCAL_HUSH.md)。

> **tension-local.3（用户选择“各处都带上‘是玩笑’”）：** 每个问题再多两个字段：`record_tone`（两边那两条记忆各自怎么说的，顺序同 `record_ids`）和 `answer_tone`（你的回答怎么说的；还没回答时为 `null`）。取值：`plain`（照字面）、`joke`（你说是玩笑）、`earnest`（你说是认真的）、`maybe_joke`（伙伴觉得可能是玩笑）；没装语气叠加层时一律 `plain`。
> 例如：伙伴问“你说要炒老板，又说喜欢现在的工作？”，如果“炒老板”那句你说过是玩笑，问题里就标着 `joke`，这本来就不是矛盾；你回“哈哈开玩笑的”，回答本身也可以标成玩笑。
> 只读：不改记忆、不改“能不能当依据”（玩笑不是否定）。**不需要 `tone` 授权**：藏起来会让玩笑被当成字面事实（`tone` 仍控制记语气和查看完整经过）；网关不能直接调用。回复形状变了，版本号随之升级，旧版本请求被拒绝。

> **tension-local.2（用户说“继续”，接着“各处都带上‘你否定过’”做）：** 每个问题多两个字段：`record_standing`（问题两边那两条记忆各自还能不能当依据，顺序同 `record_ids`）和 `answer_standing`（你的回答还能不能当依据；还没回答时为 `null`）。取值只有 `basis`（可以当依据）或 `negated`（你否定过）。
> 例如：伙伴问过“你说外卖一般，又说挺好吃？”，你答“那天换了厨师”；后来你说“其实不是换厨师，是我那天没胃口”。这个问题照样能看到、回答原文也在，只是回答标成 `negated`，不再被当作理由。撤回否定后又回到 `basis`。
> 标记由纠正叠加层实时算出，**不需要 `correct` 授权**（藏起来会让被否定的话被当作依据）。只读：不改问题、不改记忆。因为回复多了字段，版本号从 `tension-local.1` 升为 `tension-local.2`，旧版本请求被拒绝。

> **上一版（tension-local.1）的变化（用户选择“放宽规矩”，[Companion §4.6](../../docs/architecture/PERSONAL_IDENTITY_AND_COMPANION.md#character-and-judgment)：底线写死，分寸靠相处）：**
> tension-local.0 曾写死三条分寸：“同一对只问一次”“一次只问一件”“24 小时自动关闭”。它们不再强制执行，只作为**可参考的默认做法**保留在 `TENSION_SUGGESTED_DEFAULTS`（`enforced:false`）里，供将来的对话层／模型参考，再根据你实际的反应（见 [moment-local.0](RPC_LOCAL_MOMENT.md)）调整。
> 仍然强制的只有不可挽回的信任底线：只问能想起的话、“别问了”永久有效、回答必须是你本人的话、“没回”不能记在回话之后、不悄悄覆盖、什么都不删。
> 因为请求和回复的形状变了（提问需要自带 `tension_id`、新增“没回”、去掉 `closes_at` 和 BUSY），版本号从 `tension-local.0` 升为 `tension-local.1`。

> 产品方向（用户，见 [Companion §4.5](../../docs/architecture/PERSONAL_IDENTITY_AND_COMPANION.md#memory-is-experience)）：
> 你说过的两件事好像对不上时，自然地问一句（“你之前不是说超爱香菜吗？”）；**你的解释会成为一条新记忆**。
> 原来的话不会被覆盖、作废，也不会变成规则。
> 本单元建立在 [“想起你说过的话”](RPC_LOCAL_RECALL.md) 之上，只在全新临时 PostgreSQL 17.11＋合成数据上运行；没有云端、真实账号／数据、费用或部署。

## 1. 分工：谁发现，谁来管

- **判断“对不上”是模型的工作，本单元不做。** 测试里由测试本身扮演“发现矛盾”的模型。
- **问不问、什么时候问、隔多久再问、一次问几件，也是判断**，交给将来的对话层／模型，本单元不再替它决定。
- 本单元负责的是**问得诚实**：只问能想起的话、回答怎么记、“别问了”怎么守住、问过的一条不删，以及把以前问过什么、你怎么回答的留给它参考。

## 2. 强制的底线

| 底线 | 说明 | 测试 |
|---|---|---|
| 只问能想起的话 | 两条记忆都必须是本人当前能想起的（与 recall 同一可见范围）。没确认的 AI 推测、被拒绝的话、别人的记忆，一律当作不存在（NOT_FOUND）| TN06 |
| 需要明确授权 | Grant 动作 `ask`，默认没有人拥有；没有它返回 FORBIDDEN | TN06、TN12 |
| “别问了”永久有效 | 任何时候都可以说：问题还在等回答、你没回、甚至已经回答过（回答保留）。之后这一对记忆（不分先后）的任何新问题都被拒绝（FORBIDDEN），也不能再补答或记成“没回” | TN04 |
| 回答必须是你的话 | 回答必须是你自己说的（`user_stated`），并且是在被问之后记下的。即使是已确认的 AI 推测，或你以前说过的旧话，也不能冒充回答（FORBIDDEN）；回答不能是被问的两条之一 | TN07 |
| 只记一次 | 用同一个回答重发，结果不变；换一个回答返回 VERSION_CONFLICT，不会悄悄覆盖 | TN07 |
| “没回”只是事实 | 由对话层记录，没有内置期限；回过话之后不能再记成“没回”（VERSION_CONFLICT）；“没回”之后你又回答了，照样记下 | TN05、TN07 |
| 重发不会变成第二个问题 | 提问由调用方自带 `tension_id`：同一 id、同样内容重发，拿回原来那个问题（`created:false`）；同一 id 换了内容返回 VERSION_CONFLICT | TN02 |
| 同一个问题不会同时挂两遍 | 同一对记忆已有一个在等回答时，新的提问返回 VERSION_CONFLICT（先记下回答或“没回”）。同时到达的两个提问由数据库逐个处理，只会成立一个 | TN02、TN10 |
| 记忆本身不动 | 提问和回答都不修改任何记忆（数据／策略 epoch 不变，三条都还是 candidate＋user_stated、版本 1）| TN01 |
| 被拒绝就不再显示 | 涉及的任何一条（包括回答）被拒绝后，这个问题不再列出，也不能再处理 | TN08 |
| 什么都不删 | 就算记忆被墓碑化（底层尚未开放的机制，用户已决定不提供），所有提到它的问题（连同问题原文和回答）一条不少；被引用的记忆删不掉（外键直接拒绝）；角色没有删除权限，也没有任何清除触发器 | TN09 |

## 3. 不再强制、改为参考的默认做法

| 以前写死的分寸 | 现在 | 测试 |
|---|---|---|
| 同一对只问一次 | 回答过或没回之后，可以过些时候再问（例如“最近还爱吃香菜吗？”）；以前问过的问题和你的回答都还列着，供它判断该不该再问 | TN03 |
| 一次只问一件 | 可以同时有几个问题在等回答；不再返回 BUSY | TN03 |
| 24 小时自动关闭 | 没有期限，也没有 `expired` 状态；什么时候算“没回”由对话层决定，晚到的回答照样记下 | TN05 |

这三条原值保存在 [tension-request.mjs](tension-request.mjs) 的 `TENSION_SUGGESTED_DEFAULTS`（冻结、`enforced:false`），服务端代码不读取它；TN12 检查它已冻结且标明不强制，并确认数据库里已没有期限列。

## 4. 接口（本地，`tension-local.4`）

请求格式：`{ version:'tension-local.4', request_id, operation, context, body }`，其中 context 由**未改动**的 0.1 校验器检查。

- `tension.raise` `{ tension_id, record_ids:[a,b], question }`：提出一个问题（1–300 字，单行），返回 `{ tension, created }`。
- `tension.resolve`：
  - `{ tension_id, outcome:'answered', answer_record_id }`：记下回答；
  - `{ tension_id, outcome:'unanswered' }`：记下你没回；
  - `{ tension_id, outcome:'dismissed' }`：记下“别问了”。
- `tension.list` `{ record_id|null }`：最近 20 个仍可见的问题，从新到旧。想起某条记忆时，可以一并看到“这件事问过几次、你是怎么回答的、有没有说过别问了”。

每个问题的形状：`{ tension_id, record_ids:[a,b], question, state, raised_at, resolved_at, answer_record_id, record_standing:[a的,b的], answer_standing }`。

问题状态：`open`（在等回答）、`unanswered`（没回）、`answered`（已回答）、`dismissed`（别问了，若之前回答过则保留回答）。

## 5. 组成

| 部分 | 文件 |
|---|---|
| 数据库叠加层 | [sql/tension-fixture.sql](sql/tension-fixture.sql)：只读记忆＋只能写问题表的角色 `pi1_memory_rpc_asker_v1`、`tensions` 表（调用方选 id、每对最多一个 open 的部分唯一索引、外键不级联：被问到过的记忆删不掉）、按人的事务级咨询锁、`apply_tension`／`run_tension`／`tension_dispatch` |
| 本地校验 | [tension-request.mjs](tension-request.mjs)：严格的请求解码与回复校验，以及只供参考的 `TENSION_SUGGESTED_DEFAULTS` |
| 宿主侧后端 | [tension-rpc-backend.mjs](tension-rpc-backend.mjs)：由 recall 后端派生，传输防护相同（单次发送、严格限长回复、结果未知即 UNAVAILABLE、默认关闭）；本版只改了版本号和 profile id |
| 测试 | [tension-rpc-sql.test.mjs](tension-rpc-sql.test.mjs)、[tension-sql-fixtures.mjs](tension-sql-fixtures.mjs)，通过 verify-sql 白名单运行 |

**未改动：** API 0.1 契约、读取／写入／审阅／recall／moment 叠加层、`rpc-backend.mjs`、`run_read`、identity SQL、`fingerprint.mjs`。

## 6. 验证

- **tension-local.3 复验：** 12/0／7287.846945ms（TN01 检查 `record_tone`／`answer_tone`；TN11 新增：旧版本号被拒绝，伪造回复缺语气、只有一个、未知的词、没回答却带语气、回答了却缺语气或用未知的词，均 INTEGRITY_ERROR；TN12：asker 能调用 `tone_now`，网关不能）。真实语气由 TO10 验证。
- **tension-local.2 复验：** TN01–TN12 **12/0／7815.799213ms**（TN01 检查标记；TN11 新增伪造回复：缺标记、只有一个、未知的词、没回答却带标记、回答了却缺标记或用未知的词，均 INTEGRITY_ERROR）。真实否定后的标记由 CR13 验证（见 [纠正](RPC_LOCAL_CORRECTION.md)）。变异 44/44（新增 11 个；TN12 另查网关不能调用 `standing`）。
- **共用的 `standing` 函数：** tension-local.2 时曾由本叠加层定义；recall-local.1 起改由 recall 叠加层定义（它最先给出记忆），本叠加层只授予执行权并检查它存在。行为不变：TN01–TN12 **12/0／7967.945557ms**，变异 42/42。
- **TN 套件（tension-local.1）：** Node v22.22.3、PostgreSQL 17.11（无 TCP，fsync on）。TN01–TN12 **12/0／7705.905856ms**，exit 0，清理确认，网络拒绝 0。
- **变异测试：** 31 个临时变异全部检出，其中包括“仍然只问一次”“仍然一次一件”这两个把旧规矩加回去的变异，以及“别问了被拒”“回答被清掉”“晚到的回答被拒”“回过话后记成没回”等底线变异。第一轮漏掉 1 个（回复校验重新接受 BUSY）：原因是测试伪造的 BUSY 回复本来就带了错误的 retryable 值，补上一个 retryable 正确的伪造回复后已检出。
- **其他套件：** moment 叠加层装在本叠加层之上，所以复跑了 MO01–MO11 **11/0／6384.679555ms**。RC／WS／WR／D／RS 不加载本叠加层，未重跑。
- **上一版（tension-local.0，5a4b987）** 的结果（TN 12/0，21 个变异）只对旧规则有效，不能代替本版结果。

## 7. 如实说明

- **这是 API 0.1 之外的本地接口**，0.1 宿主和官方客户端都不支持它。若要成为正式接口，需要单独的契约版本。
- **放宽不等于有了判断**：服务不再拦，但“该不该再问、隔多久、一次几件”的判断要靠将来接入的模型和对话层，现在还没有接入任何模型。在那之前，调用方应参考 `TENSION_SUGGESTED_DEFAULTS`。
- **不判断矛盾**：判断要靠模型，什么时候说出口、怎么措辞也由对话层决定。这里只保存模型给出的问题原文（≤300 字）。
- **“别问了”按一对记忆生效**：它不会自动扩展到“这类话题都别问”；那需要理解意思，属于模型的工作。
- **没有“一并清除”：** 用户决定什么都不删。早先这里有“记忆被墓碑化／删除时一并清除”的触发器和级联外键，装上 [keep-local.0](RPC_LOCAL_KEEP.md) 后已走不到，现已拿掉。TN09 现在验证相反的事：在管理员事务里墓碑化相关的每条记忆，问题、原文和回答原样都在；删除被引用的记忆被数据库拒绝；随后回滚（基线完整性检查要求墓碑在已绑定的调用上下文中提交）。“忘了”是纠正，见 [correction-local.0](RPC_LOCAL_CORRECTION.md)。
- **复验（清理旧的“一并清除”）：** 本叠加层的清除触发器、级联／置空外键和角色的删除权限已拿掉，旧测试改为“什么都不删”版本。TN 12/0（8829.131411ms）、MO 11/0（6037.437151ms）、MN 10/0（6539.142852ms）、TM 10/0（7151.397369ms）、CR 11/0（8040.427269ms）、KP 5/0（2264.67215ms），均 exit 0、清理确认、网络拒绝 0；变异 TN 33/33、MO 22/22、MN 37/38、TM 52/53、CR 53/53、KP 27/28（未检出的都是此前记录过的等价变异）。
- **都是合成数据**：`ask`／`recall` 授权与 Client 都是合成管理员数据。
- **不是托管服务**：桥接只是测试序列化，不是 PostgREST 或网络；本地事务原子性也不等于可靠的托管服务。

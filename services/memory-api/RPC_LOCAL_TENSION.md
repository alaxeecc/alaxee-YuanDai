# 本地“发现矛盾时问一句”（tension-local.0）——测试用本地接口，不是 API 0.1 变更

> **后续说明（用户方向，[Companion §4.6](../../docs/architecture/PERSONAL_IDENTITY_AND_COMPANION.md#character-and-judgment)：底线写死，分寸靠相处）：**
> 下文规则分两类。“必须是用户本人的话”“别问了即永久”“忘记时一并清除”“只问能想起的话”属于不可挽回的信任底线，保持强制。
> “同一对只问一次”“一次只问一件”“24 小时自动关闭”则是替伙伴定的分寸，属于临时默认值，待后续单元降为可参考的默认、交由将来的判断，不是最终设计。

> 产品方向（用户，见 [Companion §4.5](../../docs/architecture/PERSONAL_IDENTITY_AND_COMPANION.md#memory-is-experience)）：
> 你说过的两件事好像对不上时，自然地问一句（“你之前不是说超爱香菜吗？”）；**你的解释会成为一条新记忆**。
> 原来的话不会被覆盖、作废，也不会变成规则。
> 本单元建立在 [“想起你说过的话”](RPC_LOCAL_RECALL.md) 之上，只在全新临时 PostgreSQL 17.11＋合成数据上运行；没有云端、真实账号／数据、费用或部署。

## 1. 分工：谁发现，谁来管

- **判断“对不上”是模型的工作，本单元不做。** 测试里由测试本身扮演“发现矛盾”的模型。
- 本单元负责的是**问得诚实、有分寸**：问什么、问几次、什么时候不再问、回答怎么记、忘记时怎么清除。

## 2. 规则

| 规则 | 说明 | 测试 |
|---|---|---|
| 只问能想起的话 | 两条记忆都必须是本人当前能想起的（与 recall 同一可见范围）。没确认的 AI 推测、被拒绝的话、别人的记忆，一律当作不存在（NOT_FOUND）| TN06 |
| 需要明确授权 | 新 Grant 动作 `ask`，默认没有人拥有；没有它返回 FORBIDDEN | TN06、TN12 |
| 同一对话题只问一次 | 无论已回答、“别问了”还是没回应，同一对记忆（不分先后）永远不会再问；重发会拿回原来那个问题（`created:false`），不会产生第二条 | TN02、TN04、TN05 |
| 一次只问一件事 | 同一个人同时最多一个待回答的问题，其他的返回 BUSY（可稍后再试）；同时提出的两个问题由数据库串行决定，只会成立一个 | TN03、TN10 |
| 不追问 | 没回应的问题 24 小时后悄悄关闭（显示为 expired）：不再挡住别的问题，也不能再补答 | TN05 |
| “别问了” | 记为 dismissed，永久生效；之后既不能补答，也不会重提 | TN04 |
| 回答必须是你的话 | 回答必须是你自己说的（`user_stated`），并且是在被问之后记下的。即使是已确认的 AI 推测，或你以前说过的旧话，也不能冒充回答（FORBIDDEN）；回答不能是被问的两条之一 | TN07 |
| 只记一次 | 用同一个回答重发，结果不变；换一个回答返回 VERSION_CONFLICT，不会悄悄覆盖 | TN07 |
| 记忆本身不动 | 提问和回答都不修改任何记忆（数据／策略 epoch 不变，三条都还是 candidate＋user_stated、版本 1）| TN01 |
| 被拒绝就不再显示 | 涉及的任何一条（包括回答）被拒绝后，这个问题不再列出，也不能再处理 | TN08 |
| 忘记就真的忘记 | 涉及的记忆一旦被墓碑化（tombstone）或删除，所有提到它的问题（连同问题原文）立即在同一事务中删除；如果“忘记”没有提交，就什么也不删 | TN09 |

## 3. 接口（本地，`tension-local.0`）

请求格式：`{ version:'tension-local.0', request_id, operation, context, body }`，其中 context 由**未改动**的 0.1 校验器检查。

- `tension.raise` `{ record_ids:[a,b], question }`：提出一个问题（1–300 字，单行），返回 `{ tension, created }`。
- `tension.resolve` `{ tension_id, outcome:'answered', answer_record_id }` 或 `{ tension_id, outcome:'dismissed' }`：记下回答或“别问了”。
- `tension.list` `{ record_id|null }`：最近 20 个仍可见的问题。想起某条记忆时，可以一并看到“这件事问过、你是这么解释的”。

## 4. 组成

| 部分 | 文件 |
|---|---|
| 数据库叠加层 | [sql/tension-fixture.sql](sql/tension-fixture.sql)：只读记忆＋只能写问题表的角色 `pi1_memory_rpc_asker_v1`、`tensions` 表（每对唯一、外键级联删除）、墓碑触发器、`apply_tension`／`run_tension`／`tension_dispatch` |
| 本地校验 | [tension-request.mjs](tension-request.mjs)：严格的请求解码与回复校验 |
| 宿主侧后端 | [tension-rpc-backend.mjs](tension-rpc-backend.mjs)：由 recall 后端派生，传输防护相同（单次发送、严格限长回复、结果未知即 UNAVAILABLE、默认关闭）|
| 测试 | [tension-rpc-sql.test.mjs](tension-rpc-sql.test.mjs)、[tension-sql-fixtures.mjs](tension-sql-fixtures.mjs)，通过 verify-sql 白名单运行 |

**未改动：** API 0.1 契约、读取／写入／审阅／recall 叠加层、`rpc-backend.mjs`、`run_read`、identity SQL、`fingerprint.mjs`。

## 5. 验证

- **TN 套件：** Node v22.22.3、PostgreSQL 17.11（无 TCP，fsync on）。TN01–TN12 **12/0／7235.913478ms**，exit 0，清理确认，网络拒绝 0。
- **变异测试：** 21 个临时变异全部检出。第一轮漏掉的“默认关闭”是测试缺口（测试显式传了 `enabled:false`），补测后已检出。
- **其他套件：** verify-sql 白名单变更后，RC01–RC10 复跑 **10/0／4732.913541ms**。WS／WR／D／RS 不加载本叠加层，未重跑。

## 6. 如实说明

- **这是 API 0.1 之外的本地接口**，0.1 宿主和官方客户端都不支持它。若要成为正式接口，需要单独的契约版本。
- **不判断矛盾**：判断要靠模型，什么时候说出口、怎么措辞也由对话层决定。这里只保存模型给出的问题原文（≤300 字）。
- **“忘记”的测试是替身**：真正的忘记操作尚未开放。TN09 在管理员事务里墓碑化／删除记录，证明问题会在同一事务中被清除；随后回滚，因为基线完整性检查要求在已绑定的调用上下文中才能提交墓碑。
- **都是合成数据**：`ask`／`recall` 授权与 Client 都是合成管理员数据；24 小时窗口和“一次一个”是固定值，尚无用户设置。
- **不是托管服务**：桥接只是测试序列化，不是 PostgREST 或网络；本地事务原子性也不等于可靠的托管服务。

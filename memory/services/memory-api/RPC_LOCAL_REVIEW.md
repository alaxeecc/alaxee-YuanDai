# 本地“确认生效”链路（knowledge.review：confirm / reject）

> **产品方向更新（2026-11-17 用户反馈）：** 用户明确：记忆是经历而不是铁律，亲口说过的话本身就是记忆，不应只有“已确认”才算数，也不需要改标为“已确认”。因此本单元的“确认”只定位为 AI 推断与拒绝内容的技术底座；下文 §3.1 中“以后让读取显示 `user_confirmed`”的设想**不再作为方向**。原则见 [Companion §4.5](../../docs/architecture/PERSONAL_IDENTITY_AND_COMPANION.md#memory-is-experience)。

**按用户在检查点 `after_local_write` 选择的 `local_review`，已在全新临时 PostgreSQL＋全合成数据上打通“保存 → 确认 → 读取”：** 保存的候选记忆经用户确认后变为 active，现有读取（get/search）即可看到；拒绝则变为 rejected 并阻止同一内容被自动再次提交。不是云端、部署、真实账号或真实数据；其余六个写操作（deprecate／delete／revoke／pause 等）仍未开放。写入后端仍默认关闭。

父提交 `d4305f332f3695534cabb11f980d212a06c52c7a`。改动：[sql/write-fixture.sql](sql/write-fixture.sql)（新增审阅角色、审阅 Client 登记表、审阅记录表与 `apply_review`）、[write-rpc-backend.mjs](write-rpc-backend.mjs)（允许 `knowledge.review` 并核对 receipt），新增 [review-rpc-sql.test.mjs](review-rpc-sql.test.mjs) 与本说明；[verify-sql.mjs](verify-sql.mjs) 白名单加一项。**读取 overlay `read-fixture.sql`、`read_api_fixture.sql`、读取后端 `rpc-backend.mjs`、`run_read`、PI-1.13 `fingerprint.mjs`、宿主、调用器、schema、依赖与 lock 均未改。**

## 1. 产品保证与对应证据

| 保证 | 做法 | 测试 |
|---|---|---|
| 确认后真的能读到 | confirm 把**当前候选**复制为下一版本、状态 active；未改动的读取路径随即可 get／search 到，内容与确认时所见一致 | WR01、WR05、WR06 |
| 模型不能“自己确认” | 只有被显式登记为“用户本人审阅界面”的 Client 才能审阅；同一 Actor 下的代理／模型 Client 即使拥有 review 授权也得 FORBIDDEN；请求体不能夹带 `claimed_basis` 等字段（调用器、后端、数据库三层都拒绝） | WR03、WR07 |
| 只确认用户看到的那一版 | 在 Owner 行锁下原子核对 `expected_version` 且必须仍是 candidate；不符得 `VERSION_CONFLICT`，不泄露新版本 | WR05、WR06、WR09 |
| 网络出问题不会重复确认，也不会误报 | 同键同请求重发＝回放原 receipt（含已拒绝记录的回放）；**没有** `unchanged` 路径；同键换决定得 `IDEMPOTENCY_CONFLICT`；发送后结果未知一律 `UNAVAILABLE`，重发取回原结果 | WR04、WR10、WR11 |
| 拒绝的内容不会被自动塞回来 | reject 留下最小标记（内容摘要）；代理 Client 再次提交**完全相同**内容得 FORBIDDEN，用户本人审阅界面仍可有意重新保存 | WR02 |

其余：确认与拒绝并发时一方胜出、另一方确在 Owner 锁上等待后得 `VERSION_CONFLICT`（WR09）；无 review 授权／他人记录／不存在记录得 `NOT_FOUND`，只读 Client 得 FORBIDDEN，失效令牌／被撤销会话得 UNAUTHENTICATED，均零写入（WR07）；回放先核**当前**授权与登记状态，过期 receipt 绝不重新执行（WR08）；网关角色对审阅函数与审阅表无任何权限，写入角色不能把任何记录变为 active，登记变更会推进 policy epoch（WR12）。

## 2. 链路与数据库设计

链路与本地写入相同：官方调用器 → 测试专用内存 HTTP 桥接 → 受限宿主（不监听）→ 写入后端（实际 SDK、ES256、PI-1.13 摘要，单次发送）→ 测试专用 SDK/PG 桥接 → 全新 PG 17.11（仅 Unix socket）`write_dispatch` → 观察到的 COMMIT；确认后再经**未改动的**读取链路 get／search。

- **独立审阅角色 `pi1_memory_rpc_reviewer_v1`：** 只有它能把 candidate 变为 active／rejected；它不能新建条目，内容只从当前版本复制，请求只提供 record_id、expected_version、decision。写入角色（propose／revise）依旧只能写 candidate。
- **显式 `review` 授权动作：** 本合成目标在 PI-1.4 的四个 Grant 动作外加入 `review`，默认无人拥有；审阅需同时满足“review 授权＋登记的审阅 Client”。
- **`review_clients` 登记表：** 哪些 Client 是用户本人的确认界面。只有测试管理员能登记（无任何端点可登记），变更推进 policy epoch。
- **`review_records` 审阅记录：** 每次审阅由服务端写下谁（Actor）、经哪个 Client、何时、审了哪个版本，以及被审内容的摘要（不存正文）。reject 记录同时充当“不自动重提”标记（只匹配完全相同的内容，近似内容不识别）。
- 已用键表、Owner 锁、先核授权再查已用键、同一事务写入、子事务内撤销已知错误、两个镜像约束提前检查等，均沿用本地写入的做法。

## 3. 必须如实说明的设计结果

1. **确认后的记忆其依据仍显示为原先声明的值（例如 `user_stated`），没有改标为 `user_confirmed`。** API 0.1 规定 `user_confirmed` 必须附带至少一条 Evidence 引用，但当前切片没有 Evidence／Source 表，现有读取也会拒绝任何非空 `evidence_refs`。为了不伪造“已确认”标签、也不悄悄放宽读取，本单元把确认事实记在服务端的 `review_records` 中，但**尚未通过读取接口公开**。要让读取显示 `user_confirmed`＋确认证据，需要以后单独设计 Evidence 的存储与读取（WR01 固定了这一现状）。
2. **只能审阅当前候选。** 已生效记忆不能“再确认”（得 `VERSION_CONFLICT`）；纠正它会回到候选，再确认即可（WR06）。
3. **rejected 是终态：** 不可再纠正（NOT_FOUND），读取不可见；只有那次拒绝的原请求可回放。
4. **拒绝标记是最小实现：** 精确内容摘要（领域、类型、标题、正文、范围）匹配；不防改写措辞后的再提交，也不拦截把另一条记录纠正成被拒内容。
5. 审阅 Client 的登记、Grant 的 review 动作均为合成管理员数据；真实的“用户本人界面”认定、登记流程与撤销流程是上线前须设计并批准的门槛。
6. 后端对 review receipt 的额外核对（record_id、版本＋1、confirm⇒confirmed/active、reject⇒rejected/rejected）与共享契约校验器完全重叠，属于第二道防线；变异测试中去掉它不会被发现（见 §4，等价变异）。

## 4. 验证（Node v22.22.3，各一轮，exit 0，stderr 空，临时目录清理确认）

- 新增 WR01–WR12 **12/0／6199.645292ms**（真实临时 PG，网络拒绝 0）。
- 因写入 overlay 与写入后端变更而重跑 WS01–WS15 **15/0／4196.605221ms**。D01–D20、RS01–RS09 不加载写入 overlay／后端，`verify-sql.mjs` 仅白名单一行变化，未重跑。
- 审阅变异 15 个，14 个被检出（每次运行后源文件按哈希恢复）：去掉登记检查（WR03/07/08）、revise 授权即可审阅（WR07/08）、去掉版本核对（WR05）、任意状态可审阅（WR04/06）、同键不比对决定（WR04）、不查已用键（WR04/08/10）、过期仍回放（WR08）、拒绝后回放得 NOT_FOUND（WR04）、去掉拒绝标记（WR02）、标记连用户本人也拦（WR02）、伪造 user_confirmed（WR01 等 7 项）、不写审阅记录（WR01/02/09/10）、登记不推进 epoch（WR12）、后端不开放 review（全部）。**未检出 1 个：** 去掉后端 review receipt 核对——四种篡改（决定不符、版本不符、candidate、confirmed＋rejected）均已被共享契约校验器拒绝，为等价变异。
- 本地写入原有 12 个变异重跑后全部仍被检出（其中 5 个改为只变异 `apply_write` 内的那一处）。

## 5. 没有做／边界

- 桥接为测试序列化，不是 undici／TLS／网络／PostgREST，不验证网关 JWT；“COMMIT 之后才回复”只在本地模拟，**未在任何托管平台证明**。
- 本地事务原子性不等于可靠的托管写入；云端权威、当前性、备份与恢复仍未验收。
- Evidence／Source 的存储、授权与读取未实现；`user_confirmed` 未对外呈现。
- 不读／哈希 `data/`，无真实账号／密钥／数据库，无资源／费用／部署；SQL 文件不得贴入 Supabase 或 migration。

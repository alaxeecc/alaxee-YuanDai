# 本地“保存／纠正记忆”写入链路（knowledge.propose / knowledge.revise）

> **后续单元：** `knowledge.review`（确认／拒绝）已在 [RPC_LOCAL_REVIEW.md](RPC_LOCAL_REVIEW.md) 开放；下文“review 尚未开放”等表述仅指本单元交付时点。

**按用户在检查点 `next_product_direction` 选择的 `local_write`，已在全新临时 PostgreSQL＋全合成数据上实现并验证两项写入：保存（propose）与纠正（revise）。** 不是云端、部署、真实账号或真实数据；不开放其余七个写操作（review／deprecate／delete／revoke／pause 等）。写入后端默认关闭。

父提交 `69a3bc9ce880e3ce40216ac6d73e3a4db8b41d8d`。新增 [sql/write-fixture.sql](sql/write-fixture.sql)、[write-rpc-backend.mjs](write-rpc-backend.mjs)、[write-sql-fixtures.mjs](write-sql-fixtures.mjs)、[write-rpc-sql.test.mjs](write-rpc-sql.test.mjs) 与本说明；[verify-sql.mjs](verify-sql.mjs) 白名单加一项。**读取 overlay `read-fixture.sql`、读取后端 `rpc-backend.mjs`、PI-1.13 `fingerprint.mjs`、宿主、调用器、schema、依赖与 lock 均未改。**

## 1. 三项产品保证与对应证据

| 保证 | 做法 | 测试 |
|---|---|---|
| 网络出问题也不会重复保存 | 幂等键按 `(Owner, Actor, operation, HMAC(key))` 记入已用键表，同表保存最小 receipt（record_id／revision_id／version／outcome／lifecycle_state，不存正文／原始键／request_id）。同键同请求重发＝回放原 receipt，零新写入 | WS03、WS05、WS11 |
| 不会误报“已记住” | 后端只发送一次、从不自动重试；只有“200＋严格解码＋与请求一致”的回复才算成功。发送后的任何传输失败／COMMIT 失败／超时／畸形回复一律 `UNAVAILABLE`（可重试，用同一键重发即可安全取回原结果），不报成功，也不报最终错误 | WS05、WS06、WS15 |
| 两处同时改不会悄悄覆盖 | 首次执行在 Owner 行锁下原子核对 `expected_version`；不符返回 `VERSION_CONFLICT`（不泄露新版本／正文），无 last-write-wins | WS09、WS10 |

其余：同键异请求 `IDEMPOTENCY_CONFLICT`（WS04）；回放先核**当前**授权（撤销 Grant 后回放得 FORBIDDEN，WS13）；receipt 过期后同键 `IDEMPOTENCY_EXPIRED`、绝不重新执行（WS13）；只读 Actor／未授权范围／未验证来源引用／他人记录／被撤销会话均零写入（WS12）；完全相同的纠正得 `unchanged`、不新建版本（WS07）。

## 2. 链路

官方调用器 → 测试专用内存 HTTP 桥接 → 受限宿主（真实 Node parser，不监听）→ **写入后端**（实际 SDK、ES256、PI-1.13 摘要）→ 测试专用 SDK/PG 桥接 → 全新 PG 17.11（仅 Unix socket）`write_dispatch` → 观察到的 COMMIT。

- **宿主侧：** 严格解码 → PI-1.13 计算 `request_digest`（RFC 8785 规范化）与 `key_digest`（HMAC，密钥由宿主 Secret 绑定提供）→ 单次发送 → 严格校验回复（schema、请求关联、revise 的 record_id／版本递增、propose 必为 version 1／created／candidate；回复上限 4 KiB）。
- **身份占位说明：** PI-1.13 接口要求传入 Owner/Actor，但两个摘要都**不含**身份（仅回显）。宿主并不知道 Owner/Actor（由数据库按会话解析），因此传入显式全零占位、校验原样回显后**丢弃**；发送给数据库的只有六个与身份无关的字段，数据库把已用键绑定到会话解析出的 Owner/Actor。WS14 固定“摘要与身份无关”这一前提，一旦 PI-1.13 未来改为绑定身份会立即失败。
- **数据库侧（write-fixture.sql，叠加在未改动的读取 overlay 之上）：** 与读取相同的会话／Client／authority 绑定；独立的最小权限写入角色（读取执行者不获得任何表写权限）；Owner `FOR UPDATE` 锁串行化同一 Owner 的写入直到 COMMIT（同键并发者等待后回放，WS11 用 `pg_stat_activity` 证实确在锁上等待）；锁后复核 Client 仍有效；先核当前授权再查已用键；条目／版本／元数据／原因码／已用键同一事务。所有已知错误在子事务内整体撤销。
- **完整性检查：** 既有“当前版本镜像”约束触发器通过绑定上下文的 RLS 读取，而函数返回前会删除绑定，故这两个触发器在函数内（仍绑定时）以 `SET CONSTRAINTS … IMMEDIATE` 提前执行；其余延迟约束仍在真正 COMMIT 时检查（WS06 正是借此模拟 COMMIT 失败）。

## 3. 必须如实说明的设计结果

1. **保存的是“候选”（candidate），不是已生效记忆。** 现有读取（get/search）只显示 active，所以刚保存的内容读不到（WS02）。
2. **纠正一条已生效记忆，会让它回到候选状态并暂时从读取中消失**（API 0.1 契约：revised ⇒ candidate；WS08）。把候选转为生效需要 `knowledge.review`，属另一个尚未开放的操作；本单元**没有**为了“看得见”而放宽读取或自动生效。
3. 来源引用（source_refs）的授权尚未实现：非空即 FORBIDDEN，不保存无人验证的引用。只支持 standard 敏感度。
4. 指纹由受信宿主计算；数据库只检查其形状与操作绑定，**不**重新计算摘要（HMAC 密钥不进数据库）。
5. receipt 保留窗口取自显式合成策略行（测试用 10 分钟）；真实保留期、HMAC 密钥轮换与已用键清理仍是上线前须批准的门槛（API README §4.6），本单元不承诺任何时长。

## 4. 验证（Node v22.22.3，各一轮，exit 0，stderr 空，临时目录清理确认）

- 新增 WS01–WS15 **15/0／5135.208111ms**（真实临时 PG）。
- 因 `verify-sql.mjs` 白名单变更而重跑：D01–D20 **20/0**、RS01–RS09 **9/0**。其余套件未受影响，未重跑；PI-1.13 源码最终未改，未计入。
- 12 个临时变异全部被检出（每次运行后源文件按哈希恢复）：去掉版本核对（WS09/WS10）、去掉 Owner 锁（WS11）、回放沿用旧授权（WS13）、同键不比对正文（WS04/WS13）、过期仍回放（WS13）、不查已用键（WS03/04/05/11/13）、无法识别 no-op（WS07）、接受未验证来源（WS12）、后端自动重试一次（WS01/03/05/15）、发送后把未知结果报成最终错误（WS15）、把占位身份发给数据库（WS01–WS13）、默认开启（WS14）。

## 5. 没有做／边界

- 内存 HTTP 桥接与 SDK/PG 桥接均为测试序列化，不是 undici／TLS／网络，也不是 PostgREST；桥接不验证网关 JWT。真实网关须在观察到 COMMIT 之后才发出回复，这一点在本地由桥接模拟，**未在任何托管平台证明**。
- 本地事务原子性不等于完整可靠的托管写入：没有跨库协调、备份、恢复或托管准入；云端权威、当前性与恢复仍未验收。
- 不读／哈希 `data/`，无真实账号／密钥／数据库，无资源／费用／部署；SQL 文件不得贴入 Supabase 或 migration。

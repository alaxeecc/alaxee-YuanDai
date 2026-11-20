# 单 DO 网关凭据保管候选：本地实现与验证

> **`LOCAL_SYNTHETIC_ONLY`，默认关闭、未部署。** 本单元按 `managed_gateway_credential_custody_local_act → approve_local_credential_custody` 实现内部 Durable Object 候选，并实际运行官方本地 workerd／SQLite；不是已接通的 Memory API、真实 Auth 刷新或生产凭据交接。原 [`HOSTED_ADMISSION_NOT_ESTABLISHED`](../POSTGREST_READ_INTEGRATION.md#hosted-admission-review) 不变。

这是[托管 Auth 网关候选](../MANAGED_GATEWAY_CANDIDATE.md#credential-custody-local)的凭据模块，不是第二个调用服务／token 服务。它不存记忆、不替代权威 PostgreSQL、不引入第三供应商。共享项目签发根仍只是**不同于原独立根 P01 的新候选**；原适配器、PI-1.4–1.6／读取 SQL、P01–P12、工作流及冻结报告均未修改。

> 旧DO最新刷新前保护与结果见[§3.4](#pending-stored-set-check)；前置完成写入保护见[§3.3](#completion-stored-set-check)，已由`522e862`交付至[Draft PR7](https://github.com/alaxeecc/Alaxee-Personal-Intelligence/pull/7)。PR6现已合并；§4中旧分支／原Draft交付文字保留为历史，其保护门槛仍有效。当前固定分支以独立提交／PR7评论交付，不把历史通过数、PR合并或本地修复当托管准入。
>
> **独立后续：** [§6的新registry首次材料日志](#registry-bootstrap-local)已完成真实本地pending／sync／未知保持验证，最终RB01–15为15／0；它不修改本DO、不接真实Auth、不发布凭据或完成生产交接。旧V17／RP16等未重跑、不同suite不相加。

## 1. 实现边界

| 文件／接口 | 作用与限制 |
|---|---|
| [custody.mjs](custody.mjs) | `GatewayCredentialCustody extends DurableObject`。唯一凭据 RPC 为无参数 `credentials()`，仅返回 `{apiKey,gatewayToken}`，不返回 refresh token；HTTP 始终 404／no-store。没有 enrol／reset／admin RPC、alarm、定时刷新或重新登录 |
| [policy.mjs](policy.mjs) | 固定可信配置、公钥 ES256 验签、精确服务元组、AES-256-GCM 整套封装；复用原严格 JSON 解码器，不进行 JWKS 发现／网络取 key，不把验签当数据库当前授权 |
| [storage.mjs](storage.mjs) | SQLite 单表 `gateway_credentials_v1`、单槽。新建只插入 `isolated`／version 0；重建对象不把现有 pending／isolated 改成 active。版本、绑定、期限、操作 ID 是非秘密控制信息，access＋refresh 只放在同一个密文 envelope 中 |
| [worker-buffer.mjs](worker-buffer.mjs) | 构建时为**未改动**的原解码器注入 `node:buffer`；不改全局。此次实际 bundle 使用 `nodejs_compat`，不是完整 Memory API 已兼容 Worker 的证明 |
| [worker-fixture.mjs](worker-fixture.mjs)、[driver-fixture.mjs](driver-fixture.mjs)、[fixtures.mjs](fixtures.mjs) | **仅本地测试**。前者默认 HTTP 404；无路由的 driver 通过真实 DO binding 等待 Workers RPC，Node 经 `getWorker().fetch()` 读取结果。它不在公开 router 上，亦无部署配置；不是生产 token HTTP 入口。Miniflare 的 `unsafeInspectDurableObjects` 仅供测试宿主向自有新 SQLite seed／注入故障，不加到 DO 的 RPC 中 |
| [custody.test.mjs](custody.test.mjs)、[verify.mjs](verify.mjs) | 定向合成验证与一次性受限 launcher；不安装、不读云配置、无外部目标参数 |

对象只接受自己配置的 `GATEWAY_CREDENTIALS` namespace 中固定名字 **`managed-gateway-credentials.v1`** 的 ID；其他 ID 拒绝。它不是“整个账号／所有 namespace 只能有一个对象”的平台证明：将来仍须可信部署保证只有这一条 binding／实例路径，没有并行持有者。当前**没有** wrangler 配置、云 binding／Secret、资源创建或原适配器接线。

### 显式可信配置，不从调用请求取权限

- `CUSTODY_CONFIGURATION` 缺失／`enabled !== true` 时关闭，不需要读取 wrapping key；即使显式 enabled，新空存储仍是 isolated，不能自助登记。
- 开启形状要求规范化 HTTPS `origin`、publishable routing `apiKey`、精确 `subject`／`sessionId`／`generation`／`credentialEpoch`、`validUntil`、`wrapKeyId` 和 1–4 个**只有公钥字段**的 P-256／ES256 JWKS；可选本地总期限 `timeoutMs` 为 10–10000 ms，默认 10000 ms。不是 service_role、项目签名私钥、完整 Auth 配置或用户 JWT。
- `CUSTODY_WRAPPING_KEY` 必须为显式 32-byte base64url AES key，导入为不可导出的 CryptoKey。代码没有读 `.env`／`.dev.vars`、登录、Secrets API 或磁盘凭据的路径。**本次只由测试随机生成它；真实 Secret 绑定、交接、轮换和运维恢复没有实现。**
- SHA-256 `binding` 承诺 profile、固定名字／对象 ID、origin／routing key、subject／session、generation／epoch、登记期限、wrapKeyId 与静态 JWKS；AEAD AAD 再绑定凭据集版本和 JWT exp。换配置会隔离，不自动热换 key；换 wrapping key 导致解密失败也隔离，恢复旧配置不会自动重开。
- 已验证 JWT 必须有固定 issuer／audience／网关 role、非匿名、指定 subject／session 和精确 profile／generation／epoch；顶层 `client_id` 必须不存在（见下方后续修复），不按空值／真假值放过。严格头、规范 base64url、签名及所有 JSON 重复字段检查；JWT ≤8192 chars、寿命 ≤300 秒。**这是对配置和签名的验证，不是 auth.sessions、Hook 真实签发或数据库现行登记证明；无 client_id 也不是 native session 未绑定 OAuth client 的证明。**

## 2. 状态与发布顺序

1. **所有取得入口均进入短 DO input gate。** `blockConcurrencyWhile` 覆盖读取状态、解密／验签和必要的 pending 转换；不只在内存中给某一个 refresh 加互斥。完整新集的写入／sync 也在同一类短 gate 内。普通拒绝在 callback 内捕获，避免把策略拒绝变成重置对象；平台自身超时／重置仍是失败，不宣称避免它。
2. **先 durable pending，再且仅再一次 Auth POST。** 在短 gate 内，用 `storage.transactionSync()` 包住 `active → refresh_pending` 条件 SQLite `UPDATE … RETURNING`、完整游标／version／op 断言，以及实际唯一基行的十字段后置条件；基础 version／tuple binding／exp 与旧 nonce＋envelope 必须完整保留，只转换 state／reason 并写随机唯一 op ID，任一同步异常回滚（[刷新前整套核对](#pending-stored-set-check)）。事务正常返回后明确等待 `storage.sync()`，再核状态／墙钟／单调期限，才向固定 `/auth/v1/token?grant_type=refresh_token` 发一次请求。op ID 不是 Auth 幂等键。Auth I/O 期间不持 input gate，因此并发入口能看见 pending 并拒绝，不能得到仍未过期的旧 JWT。
3. **完整验证后保存整套新集，再发布。** 响应只收原 URL 的 HTTP 200／JSON／无 content coding，≤65536 bytes 且到完整 EOF；声明长度与实际长度核对，重复键／尾随内容拒绝。Workers 不支持 `redirect:error`，故采用 `manual` 并拒绝任何非 200／重定向，不跟随。验证 access JWT／元组／时间，以及 refresh token 的有界形状和与旧值不同（不是服务端真实轮换语义实证）；不拿 `expires_in`／`expires_at` 或 unrelated user metadata 代替 JWT。只有原 pending／base version／binding／op 均匹配，才在 `storage.transactionSync()` 中执行条件 UPDATE、消费 RETURNING 并核行数／version，原子保存**新的 access＋refresh 密文、JWT exp、version+1 和 active**；事务正常返回后再等待 sync（[完成异常回滚修复](#completion-transaction-rollback)）。发布前再次核当前版本／状态／期限，之后没有 await。凭据集 version 不等于授权 epoch，最大版本为 9007199254740990，不能滚回或绕过上限。
4. **不确定时不猜、不重试、不回退旧 token。** Auth 超时／异常／完整响应无效、SQLite 写入中止、未收到回复或运行时终止，均不清除 durable pending。激活后本地发布检查失败则尝试持久隔离；隔离写也失败时本对象停止，没有内存旧凭据 fallback。任何写／sync 未确认都不能对外宣称“隔离已持久化”；此次没有模拟所有真实磁盘、复制或同时故障。
5. **无自助恢复。** 仅可信控制面才能将来确认旧 session／轮换结算，按需要撤销／换 session／generation、递增数据库 epoch 并确认提交，再作可信交接。本次没有实现这个生产通道。测试的 host-only SQL seed 只在新 isolated/version 0 行上使用，不是产品接口。

**DO pending 不等于数据库／全局撤销。** 已离开对象的 bearer 不能被 DO 收回；要求其他持有者也拒绝时，仍需数据库可信登记停用／递增 epoch 并确认 COMMIT。跨 DO／Auth／PostgreSQL 没有原子事务或 exactly-once；整库／DO 旧快照回滚也不由 AEAD 或本地 version 计数检测。不能以这个模块绕过独立当前性、旧执行者排除与恢复防复活。

## 3. 实际依赖与验证

独立 [package.json](package.json)／[package-lock.json](package-lock.json) 精确固定：`jose@6.2.17`、官方 `miniflare@4.20260730.0`／`workerd@1.20260730.1`、构建器 `esbuild@0.28.2`，Node ≥22。选定版本的公开元信息按 2026-11-17 截点核过；不宣称整个传递树经过安全审计或永远最新。实际已从公开 npm 安装 32 packages，禁 lifecycle／audit／fund，使用自有空配置／临时缓存并确认清理；原父包／身份包 manifest 与 lock 不变。lock 含其他平台 optional 记录，不表示都已安装／运行。

本次真实执行（仓库根）：

```sh
for source in services/memory-api/credential-custody/*.mjs; do
  NODE_OPTIONS= NODE_DISABLE_COMPILE_CACHE=1 node --check "$source"
done
NODE_OPTIONS= NODE_DISABLE_COMPILE_CACHE=1 node services/memory-api/credential-custody/verify.mjs
```

9 个 MJS 语法检查通过。**最终 V01–V10：10 passed，0 failed／cancelled／skipped／todo，exit 0，TAP duration 17910.246583 ms。** launcher：`cleanup_confirmed=true`、`timed_out=false`；`network_denials=0`、`unexpected_outbound=0`、`open_runtimes=0`。**22 是合成 refresh 调用次数，不是 22 项测试／真实 Auth 请求或云端样本。**

| 测试 | 实际覆盖 |
|---|---|
| V01 | 缺配置／未交接关闭、HTTP 404、driver 不在公开 router、没有 enrol／reset RPC、其他对象 ID 不服务 |
| V02 | 真正终止／重建本地 runtime 后仍从 SQLite 取得原 active 集；多余 RPC 参数拒绝；持久文件不含两种 token 的明文 |
| V03 | outbound 已到达时 host 读取到 pending／version 1／唯一 op；12 个并发取得均拒绝；只有一次 refresh；JWT exp 而非夸大的 Auth 期限成为存储 exp；成功 version 2 的完整 access＋rotated refresh 在新 runtime 中解封／读取，持久文件没有新旧 token 明文 |
| V04 | 重复／截断 JSON、错误签名／issuer／subject／role／session／generation／epoch、过期、未轮换 refresh、超限、503 和 302 均不发布；保持 pending，后续不重试 |
| V05 | **实际 SQLite BEFORE UPDATE 触发器 RAISE(ABORT)**：pending 写失败时 outbound 0 且隔离；新集写失败时 outbound 1 且 pending。旧密文／version／binding／exp 未被半写，重建后仍拒绝 |
| V06 | refresh 等待期间由本地可信宿主隔离，迟到成功不能覆盖隔离／发布；重建仍拒绝 |
| V07 | 实际定时 abort；迟到有效回复和随后 runtime 重建都不能重试／发旧 JWT |
| V08 | 密文篡改、generation／wrapping key 替换或显式 disabled 均锁存 isolated；恢复旧配置不复活 |
| V09 | 请求已发出且 synthetic Auth 尚不释放回复时，官方 Miniflare dispose 终止其自有 workerd；**仍要求 <3 秒**，不是等 10 秒超时冒充中断。调用失败／没有凭据，复建使用相同 SQLite 后 pending/version/binding/op 完整保持，无第二次 refresh |
| V10 | 流式完整 JSON 后的尾随字节、无预知长度的流式溢出、有效 JSON 前缀但 EOF 停滞均不发布；等待迟到数据后仍 pending/version 1／不重试 |

launcher 使用清空后的白名单环境、0700 随机 HOME／TMPDIR／状态目录及 0600 所有权标记，文件测试上限 120 秒、外层 150 秒；结束检查自有进程组退出和目录 inode／标记后才删除。Miniflare 的回环桥与 synthetic `outboundService` 不接触实际 Auth，Node network tripwire 拒绝非回环／非自有 Unix socket；**这不是 OS 沙箱或所有依赖的恶意行为隔离**。没有持久测试数据库／bundle／私钥进入 Git，没有新增机器报告或改旧运行证据。

### 开发期错误没有隐藏或删断言

- 初始本地装载因临时 bundle 未指定 modulesRoot 触发 workerd 的 `..` 越界拒绝；失败后未完整处置全部 runtime 又造成一次文件级 120 秒超时。修正模块根与逐个／allSettled 清理，launcher 该轮也确认自有组退出／目录清理，不当作业务通过。
- 实际 API 要求显式 `unsafeInspectDurableObjects`；Node proxy 不能直接解出 Workers RPC promise，故改为无路由的真实 binding 测试驱动，并补齐 driver 的 `nodejs_compat`。这些失败发生在测试装载／驱动，不拿它们证明刷新安全。
- 后续刷新在 pending 之后、outbound 之前失败。临时**仅合成构建**诊断定位为 Workers 拒绝 `redirect:error`；已经改为 manual＋200／原 URL 校验，并增加 302 不跟随反例。诊断变换已删除，交付源码／最终验证不反射原始异常。此前尝试消费 SQL cursor／改用 RETURNING 并非该失败原因；RETURNING 保留作明确的条件行转换证明。
- 第一轮原 8 项通过后补全部入口 gate、整套新集重启、真实中断与完整流测试。新增 eviction 中断断言实际失败（9 pass／1 fail）：该本地 API 等到在途工作结束，不是强制终止。**没有放宽 <3 秒断言或删除该测试**，改为实际终止 workerd 后，才得到上述 10 项全通过。各轮不累计通过数，不将单元次数冒充链路验收。

<a id="refresh-token-only-boundary"></a>

### 3.1 后续修复：已存集与刷新回复都拒绝 client_id

本节记录 `011e0f2` 后的局部修复；上面的 V01–V10／17910.246583 ms 是 `2b1e3ff` 单元的历史结果，不覆盖或累加本轮。原 [准入条件](../MANAGED_GATEWAY_CANDIDATE.md#native-admission-review)已排除需要 OAuth client 认证的任意 session，但旧 `verifyAccess` 在有效签名／服务元组之外没有拒绝顶层 `client_id`，可能先发布不受支持的集，或把不受支持的刷新回复持久为 active。固定 Auth [刷新 client 匹配](https://github.com/supabase/auth/blob/387e91f37e00b64b9060352988066bbb685f6e45/internal/tokens/service.go#L298-L314)是该既有限制的公开依据，不是实际 Auth 请求结果。

**方案与实际改动仅为拒绝：** `verifyAccess` 在两条调用路径共用处要求顶层 client_id 不存在，包括 historical=true 的已存集检查；即使空串、null 或对象也拒绝。不增加 client secret／请求字段／OAuth 能力，不删字段放行，不动 custody 状态机、SQLite schema、launcher、host-only fixture、依赖／lock、超时、JWT≤300 秒或 pending／sync 顺序。候选 [Hook／RPC gate 同步拒绝](../MANAGED_GATEWAY_CANDIDATE.md#refresh-token-only-boundary)；没有接线到原生产适配器。

原 V01–V10 全部源字节／断言不改，只追加两项：

| 新方法 | 实际合成覆盖 |
|---|---|
| V11 | 先在新的本地 isolated/version0 存储 seed 合法集，再由**测试宿主**用同一 AEAD／binding／version 包装并替换一个签名正确、其余元组正确但含 client_id 的 token；不是坏签名／密文篡改反例或生产交接。覆盖有效 UUID／空串／null／对象，UUID 另含接近刷新期限一例。要求不发布、不 refresh，active 锁存 isolated，被注入的整套凭据／version 保持不变、不自动修复为合法集，真正终止／重建 runtime 后仍拒绝，合成出站增量 0 |
| V12 | 从合法近到期集开始，唯一一次合成 refresh 返回签名正确但带上述四种 client_id 的 JWT；不得发布／写 version2，完整旧 access＋refresh 集不变。必须保留同一 refresh_pending／op／version1／binding／exp，随后取得与 runtime 重建均拒绝，不再外发 |

实际命令（此外改动的 G 测试也通过 node --check）：

```sh
NODE_OPTIONS= NODE_DISABLE_COMPILE_CACHE=1 node --check services/memory-api/credential-custody/policy.mjs
NODE_OPTIONS= NODE_DISABLE_COMPILE_CACHE=1 node --check services/memory-api/credential-custody/custody.test.mjs
NODE_OPTIONS= NODE_DISABLE_COMPILE_CACHE=1 node services/memory-api/credential-custody/verify.mjs
```

- **先追加反例、未改 policy：V01–V12 为 10 pass／2 fail，exit 1，18957.499888 ms。** V11、V12 均为 `Missing expected rejection`：旧代码实际接受了不支持的集／回复。原十项都通过，未 skip／删断言。
- **加拒绝守卫后：V01–V12 为 12 pass／0 fail／cancelled／skipped／todo，exit 0，23730.53498 ms。** 两轮均 cleanup_confirmed=true、timed_out=false；最终 network_denials=0、unexpected_outbound=0、open_runtimes=0。**26 是该轮合成 refresh 调用数，不是测试数或真实 Auth 请求**；新 V11 无出站，V12 仅四次不重试的合成调用。

本轮复用已安装固定官方 Miniflare／workerd 与 jose／esbuild，未安装／升级或执行 vendor lifecycle。V11 的本地 SQL 注入没有加入产品 RPC，不是可用 handoff；初次可信交接若需 refresh 仍必须先持久 pending，不能用成功结果 seed 掩盖未知窗口。没有字段也**不能证明**真实 session 未绑定 OAuth client；未来仍须可信 native 资格，不准剥掉字段或改用普通用户 token／service_role。DO 隔离／pending 仍不等于数据库或原生撤销；未知结算不清 pending、不回退旧 JWT、不盲重试。未运行真实 Auth／PostgREST／HTTP／云端／恢复／CI，未创建 binding／Secret／资源或改变账号设置；G／V 分别记录，H／D／R／P01–P12 与冻结报告不重跑或改写，托管准入不放行。

<a id="completion-transaction-rollback"></a>

### 3.2 后续修复：完成写入抛错时必须回滚，不能遗留可发布的 active

本节是 `7d67beb` 之后、同一托管准入目标内的有界修复。复核「外部轮换成功、存储完成写入失败」时发现：旧代码把条件 UPDATE／RETURNING 消费成功之后才设置 `activated=true`，隐含依赖「SQL 抛错就没有更新」。原 V05 的 BEFORE UPDATE `RAISE(ABORT)` 不能证明 AFTER UPDATE `RAISE(FAIL)` 也回滚。新增 V13 在**真实本地 workerd／SQLite** 复现：完成语句报错，但新密文／version2／active 已留下；原调用返回 UNAVAILABLE，后续取得却发布新 JWT，真正终止／重建 runtime 后仍发布。旧错误处理只尝试隔离基础 version1，不能覆盖已遗留的 version2。

**故障注入与边界：** AFTER UPDATE 触发器仅由本地可信测试宿主通过已有 unsafe storage 安装，不加入产品 schema／RPC，也不是外部用户可调用的通道；Auth 回复／签名／凭据均为合成。不声称真实项目已有此触发器、发生过该故障或存在已利用的云端漏洞。此反例证明不能把语句异常当作无效果依据，不等于真实磁盘／复制／sync 故障全覆盖。

**有界方案与实际改动：** 仅在原完成短 input gate 内，用 DO 原生 **`storage.transactionSync()`** 包住条件 UPDATE、完整消费 RETURNING cursor 及返回行数／version 断言。callback 内没有 await／Auth I/O；任一同步异常传播出 callback 时回滚整次完成转换，保留原 pending／op／基础版本与旧整套密文。仅事务正常返回后设置 activated 标志，随后原 storage.sync、当前元组／期限复核、发布前检查与异常隔离逻辑不变。不修改 pending-before-refresh、唯一一次 POST、验签／client_id 拒绝、JWT≤300 秒、加密／binding、版本上限、schema 或生产交接／恢复通道，也不建立跨 Auth／DO／PG 事务。

原 V01–V12 的源字节／断言完整保留，只追加 **V13**：出站时读取原 pending（含 op／version1／binding／exp）；对完成 UPDATE 安装实际 AFTER UPDATE FAIL。原调用必须拒绝；pending 全部元数据、原 version／binding／exp／nonce／envelope 及解封的整套旧 access＋refresh 均不变。后续取得与实际 runtime 重建均继续拒绝，只有一次合成 refresh，不重试、不发旧 JWT。测试保留旧代码若错误激活时的诊断分支：实际读取新 JWT、重建后再读一次，随后明确 fail；绝不把不安全分支当另一种通过方式。

实际运行：

```sh
NODE_OPTIONS= NODE_DISABLE_COMPILE_CACHE=1 node --check services/memory-api/credential-custody/custody.test.mjs
NODE_OPTIONS= NODE_DISABLE_COMPILE_CACHE=1 node --check services/memory-api/credential-custody/custody.mjs
NODE_OPTIONS= NODE_DISABLE_COMPILE_CACHE=1 node services/memory-api/credential-custody/verify.mjs
```

- **先只加 V13、未改实现：V01–V13 为 12 pass／1 fail，exit1，27290.245805 ms。** 精确失败 `CUSTODY_COMPLETION_WRITE_FAILED_BUT_NEW_SET_PUBLISHED_AND_SURVIVED_RESTART`，实际先观察调用拒绝，再证明错误激活的新集能发布并跨 runtime 重建保留；原十二项均通过，无 skip／减断言。
- **只加同步完成事务后：V01–V13 为 13 pass／0 fail／cancelled／skipped／todo，exit0，26785.991492 ms。** 原 V03 的完整 version2 持久化与并发取得、V05 的 ABORT、V09 的在途实际终止等断言也保留并通过。两轮 cleanup_confirmed=true、timed_out=false，network_denials=0／unexpected_outbound=0／open_runtimes=0；各 **27 次合成 refresh**，不是 27 项测试或真实 Auth 请求。复用已有固定依赖，无安装／升级／vendor lifecycle／fixture 或 launcher 变更。

本轮仅 custody.mjs、custody.test.mjs、本 README、候选说明与 PROJECT_STATE 五路径；原 SQL／Hook／RPC／适配器／PI-1.4–1.6／P01–P12／依赖 lock／工作流／冻结报告不改。G／H／D／R、真实 Auth／PostgREST／HTTP／托管事务／恢复／CI 均未运行，历史结果不累计；无新增公开源抓取、连接器／目标访问、真实配置／凭据读取、云写入／资源／费用／部署。DO pending 仍不等于登记／native 已提交撤销；可信初始交接／处置、有效配置／最小权限、原生资格检查至 COMMIT 及独立当前性／恢复依然阻塞。六项显示声明与 Hook「未配置」保持不动，`LOCAL_SYNTHETIC_ONLY`／`HOSTED_ADMISSION_NOT_ESTABLISHED` 不变。

<a id="completion-stored-set-check"></a>

### 3.3 新分支修复：完成事务必须核对实际保存的整套密文，不只看 RETURNING／元数据

本节为 PR6 合并提交`d9e86795448bd8e58a1a87043acf71703ef8dd9a`之后，在新固定分支`arena/07d7ea5f-alaxee-personal-intelligence`沿既有本地低风险委托完成的独立修复。上方各节的旧结果保持各自历史范围，不累计为本轮通过数；真实托管准入未因此开启。

**发现与本地反例：** 原§3.2已用transactionSync保证完成语句／RETURNING断言抛错时回滚，但完成时只核RETURNING version，随后`#matches`只比元数据，没有核实际基行nonce／envelope。新增两条真实本地SQLite AFTER UPDATE故障，使完成语句仍成功、state/version/binding/exp等元数据正常，但把新nonce或envelope的一个base64url字符确定性改写。旧实现实际返回新JWT，而已持久的整套密文无法解封为应有的新access＋refresh；重建runtime后才因解封失败隔离。**这不是V13那种新集可跨重启继续发布的反例，也不是发现真实项目已损坏或可被普通用户安装触发器。**

**修复仅增加事务内后置条件：** 保留原UPDATE／完整RETURNING消费与version断言，在同一个`storage.transactionSync()` callback、仍可回滚时，另SELECT实际基行，要求唯一行的slot／schema_version／state／version／binding／expires_at／nonce／envelope／op_id／reason均与本次完成转换精确一致。特别比较生成的nonce和整套密文，不能只把RETURNING改成更多字段或在事务返回后发现损坏。任一不一致同步抛错，完成更新与触发器副作用一同回滚，**恢复原refresh_pending／同一op／基础version（本反例为1）／binding／旧完整加密集**；不清pending、不发布新JWT或回退旧access、不重试外部refresh。只有事务正常返回，才保持原activated／sync／发布前检查顺序。没有在callback中加await／Auth I/O，没有改schema、AEAD／AAD、配置、身份、版本或时间上限。

原`custody.test.mjs`前19714bytes／V01–V13逐字保留（SHA-256 `e87e9c68153e06aa0fb5741e5c70a6118554c29c52aa193784cc5aa14a42d353`），只追加：

| 新方法 | 本地故障／必须观察 |
|---|---|
| V14 | 实际AFTER UPDATE只改完成行nonce，语句成功／元数据保留；原调用拒绝，整行精确回滚为原pending／唯一op／旧nonce＋envelope，能解封旧整套凭据但不得发布它；后续取得与真正终止／重建runtime均拒绝，合成refresh只一次 |
| V15 | 同V14，独立改envelope而不改nonce；同样要求完整整行回滚／同pending跨runtime保留，不重发、不回退。两个反例都保留旧实现若意外发布时的实际发布／解封失败／重启隔离诊断，随后显式fail，不能当另一种通过路径 |

实际命令（仓库根；完整runtime套件红／绿各一次，未为文档交付再跑）：

```sh
NODE_OPTIONS= NODE_DISABLE_COMPILE_CACHE=1 node --check services/memory-api/credential-custody/custody.test.mjs
NODE_OPTIONS= NODE_DISABLE_COMPILE_CACHE=1 node --check services/memory-api/credential-custody/custody.mjs
# 原launcher继续提供私有临时目录／标记、限定子环境、120秒测试与150秒外层及自有进程组清理。
env -i PATH=/usr/local/bin:/usr/bin:/bin NODE_OPTIONS= NODE_DISABLE_COMPILE_CACHE=1 LANG=C LC_ALL=C TZ=UTC /usr/local/bin/node services/memory-api/credential-custody/verify.mjs
```

- **先追加V14／V15、实现未改：13 pass／2 fail，exit1，25174.178965ms。** 精确失败分别为`CUSTODY_COMPLETION_PUBLISHED_WITH_MISMATCHED_PERSISTED_NONCE`／`CUSTODY_COMPLETION_PUBLISHED_WITH_MISMATCHED_PERSISTED_ENVELOPE`；旧13项全通过，新方法均已实际走到显式fail，未skip／删断言。
- **只补事务内基行完整核对后：V01–V15为15 pass／0 fail／cancelled／skipped／todo，exit0，25779.60188ms。** 两项语法检查通过；原V03成功持久化／完整新集重启、V09在途终止、V13 AFTER FAIL回滚等均保留且通过。两轮各自cleanup_confirmed=true、timed_out=false、network_denials=0／unexpected_outbound=0／open_runtimes=0，各29次**合成**refresh，不是29项测试或真实Auth请求，不累计两轮。

新checkout没有node_modules，故仅按原custody lock执行`npm ci --ignore-scripts --no-audit --no-fund --registry=https://registry.npmjs.org`恢复34个包；使用自有空user/global npm配置、私有HOME／cache／TMP并核所有权后清理，没有读用户npm凭据。原manifest／lock逐字不变，依旧jose6.2.17／Miniflare4.20260730.0／workerd1.20260730.1／esbuild0.28.2，不升级、不跑lifecycle／audit／fund；node_modules由原父目录规则忽略。准备阶段误读不存在的custody/.gitignore后，已改读父／根规则，未重复错误路径；首次限定文档QA因候选摘要缺红轮耗时25174.178965ms而exit1，补齐摘要与不重试表述后保留原断言重核，不再跑runtime。没有新增供应商源码审计，不能把原pin或包数当最新／完整安全证明。

**范围与局限：** 本单元只改custody.mjs、追加测试、本README、候选§6.15与PROJECT_STATE五路径；policy／storage schema／fixture／driver／launcher、原SQL／Hook／RPC／适配器、strict witness与exit2、B研究／native模型、PI-1.4–1.6／其他套件、依赖lock／工作流／冻结报告不改。G／H／D／R／N／P01–P12／恢复／CI不跑；原V套件因实现改变作必要回归，不是重复不变结果凑数。

这里证明的是指定本地触发器故障下的逻辑后置条件与同步事务回滚，不证明物理磁盘／复制或所有损坏模式、不抵御恶意宿主／特权改schema／事后篡改，不提供独立反回滚／真实恢复；仍须原sync且不能把SELECT或RETURNING当持久副本证明。没有真实Auth／Hook／JWT／PostgREST／业务HTTP／项目或连接器操作、配置／用户session／业务或记忆／凭据／Secrets／日志／账单、云资源／binding／Hook启用／费用／部署／CI，未重试公开问询。native权威来源／有效策略／实际最后检查对应和其他旧阻塞保持；B在途窗口不变，DO pending不等于全局撤销，**`LOCAL_SYNTHETIC_ONLY`／`HOSTED_ADMISSION_NOT_ESTABLISHED`不变。**

<a id="pending-stored-set-check"></a>

### 3.4 刷新发出前的独立修复：pending必须保留原完整加密集，不能只核元数据

本轮在同一固定分支`arena/07d7ea5f-alaxee-personal-intelligence`、前置提交`522e8628d94e40c3733817268d47da16c6e180e4`上继续。前置§3.3已实际交付[Draft PR7](https://github.com/alaxeecc/Alaxee-Personal-Intelligence/pull/7)，其完成事务保护逐字保持；本节只补更早的“是否可以发出refresh”边界，不把前置结果累计或当托管准入。

**原缺口与实际本地反例：** pending条件UPDATE虽然完整消费RETURNING并核version／op，随后等sync、再比state／version／binding／exp／op，但没有核实际保留的nonce／envelope，也没有可回滚整次pending转换的显式同步事务。V16／V17分别在真实本地SQLite AFTER UPDATE成功时，只改变旧nonce或envelope一个base64url字符、保持合法行形状和其余元数据。旧实现实际发出一次合成refresh；在outbound handler入口读到的完整pending行正是被改写的旧集，已不能解封。测试随后返回合成503，原调用拒绝、不发布JWT，坏pending／同一op跨真正runtime重建保留且不重试，最后明确fail。**不声称这两例已发布新JWT、服务实际轮换、真实项目损坏或普通用户能安装触发器；这是刷新前边界反例，与§3.3的完成后发布反例不同。**

**有界修复：** 只在原短input gate内，用原生`storage.transactionSync()`包住原pending UPDATE／完整RETURNING消费及行数／version／op断言；之后在同一callback另SELECT实际唯一基行，要求slot／schema_version／state／version／binding／expires_at／nonce／envelope／op_id／reason精确等于预期pending，尤其旧nonce＋envelope／基础version／binding／exp不变，op为本次新值。任一不符同步抛错，pending更新和触发器副作用一同回滚。**此时尚未外发，原错误处理再将完整原active集锁存isolated／credential_rejected，而不是保留损坏pending或再次刷新；原凭据可在测试中解封核对，但不能对外发布。**

事务正常返回后才执行未改的sync／时钟及元组核对，再进入原一次refresh；callback没有新await或Auth I/O。**外部已请求但结算未知时的原pending不清理、不回退、不重试**，与本轮“外发前回滚后隔离”明确区分；没有恢复／reset／可信交接新接口。完成写入事务、验签／client_id、JWT≤300秒／余量30秒、schema／AEAD／AAD、版本上限、登记generation／epoch锁与B在途窗口均不动。

原`custody.test.mjs`前23150bytes／V01–V15逐字保留，SHA-256 `c7977c823d4e51a5de47083e23fa7c2d8b39dae50d1d43e3ad152ff11c2d0c3a`；只追加52行／3714bytes：

| 新方法 | 必须观察 |
|---|---|
| V16 | pending AFTER UPDATE只改nonce；原调用拒绝，refresh发出0／重试0，无新旧凭据发布；完整行除isolated／reason外等于原active，尤其旧完整密文／基础版本／binding／exp不变，可解封核旧access＋refresh；后续取得及真正终止／重建runtime都拒绝，隔离和完整旧集保持 |
| V17 | 独立只改envelope，其余断言同V16；两个方法均保留旧实现若发出请求时的真实基行／503后损坏pending／重建诊断，并最后显式fail，不将该分支当另一种通过路径 |

实际命令（仓库根；原受限launcher及120秒测试／150秒外层／自有组与目录清理不改）：

```sh
NODE_OPTIONS= NODE_DISABLE_COMPILE_CACHE=1 /usr/local/bin/node --check services/memory-api/credential-custody/custody.test.mjs
NODE_OPTIONS= NODE_DISABLE_COMPILE_CACHE=1 /usr/local/bin/node --check services/memory-api/credential-custody/custody.mjs
env -i PATH=/usr/local/bin:/usr/bin:/bin NODE_OPTIONS= NODE_DISABLE_COMPILE_CACHE=1 LANG=C LC_ALL=C TZ=UTC /usr/local/bin/node services/memory-api/credential-custody/verify.mjs
```

- **先仅追加测试、未改实现：V01–V17为15pass／2fail，exit1，27627.317315ms。** 两项精确失败`CUSTODY_REFRESH_DISPATCHED_WITH_MISMATCHED_PERSISTED_NONCE`／`CUSTODY_REFRESH_DISPATCHED_WITH_MISMATCHED_PERSISTED_ENVELOPE`，旧15项全部通过，新反例均走完实际dispatch／损坏／重建诊断后显式fail，不skip／删断言。
- **只补pending同步事务与基行完整核对后：17pass／0fail／cancelled／skipped／todo，exit0，29406.91114ms。** 两项语法检查通过；V03成功刷新／完整新集重启、V05写入abort、V09真正在途终止、V13 AFTER FAIL与V14／V15完成整套回滚等保留且通过。红绿各完整一次，未为文档／交付再跑。
- 两轮均cleanup_confirmed=true、timed_out=false、network_denials=0／unexpected_outbound=0／open_runtimes=0。红轮31次**合成**refresh（新增两项各1），绿轮29次（新增两项各0），不是31／29项测试或真实Auth样本，不累计轮次／其他suite。

复用已装Node22.22.3和原锁jose6.2.17／Miniflare4.20260730.0／workerd1.20260730.1／esbuild0.28.2，依赖可用与精确pins已核，无安装／升级／lifecycle／audit、manifest／lock变更或新供应商审计。仅custody实现、追加测试、本README、候选§6.16与PROJECT_STATE五路径；policy／storage／fixture／driver／launcher、SQL／Hook／RPC／适配器／strict witness与exit2／B／native模型／PI-1.4–1.6／其他suite／工作流／冻结报告均不改。G／H／D／R／N／P01–P12／恢复／CI不跑，无新公开抓取、真实项目／连接器／配置／数据／凭据／资源／费用／部署或公开问询重试。当前固定分支独立提交／推送并在原Draft PR7追加评论，原正文保持、不Ready／合并；实际SHA／评论以GitHub回读为准。

这只证明指定本地触发器故障下的事务内逻辑后置条件、旧集回滚和外发前阻断；不是物理磁盘／持久复制／全损坏或恶意宿主防护，也不是独立反回滚／恢复／native资格与有效策略／真实最后检查证明，原sync仍必需，不能从回读行推导物理副本。可信初次交接／最小ACL／Secret生命周期及独立当前头／旧执行者排除等仍阻塞，DO pending不等于全局撤销，共享根不等于独立根P01；**`LOCAL_SYNTHETIC_ONLY`／`HOSTED_ADMISSION_NOT_ESTABLISHED`不变。**

## 4. 证据限制与下一停点

- 官方本地 runtime＋真实本地 SQLite、合成签名／验签及故障注入是本次新增证据；**不是**真正 Auth refresh／Hook 签发／真实 session 当前性、PostgREST／业务 HTTP／TLS、托管持久复制／跨地区／PITR 或真实磁盘／限额灾难。V05 是真实 SQL statement abort，不是物理磁盘损坏或 `storage.sync()`／复制失败的完整仿真。
- AEAD 只保护持久 envelope，不承诺同进程／宿主／环境／依赖／内存绝密，亦不提供备份删除、反回滚或安全生产 handoff。首个可信 subject/session、控制面安全交接／处置、真实 Secret 生命周期、全部可达入口排除仍未完成。
- [SQLite API](https://github.com/cloudflare/cloudflare-docs/blob/70104effd4fc45829b2dbabf929eae4f9d44ea9b/src/content/docs/durable-objects/api/sqlite-storage-api.mdx)／[storage.sync 与事务](https://github.com/cloudflare/cloudflare-docs/blob/70104effd4fc45829b2dbabf929eae4f9d44ea9b/src/content/partials/durable-objects/api-storage-other-methods.mdx)／[单对象存储边界](https://github.com/cloudflare/cloudflare-docs/blob/70104effd4fc45829b2dbabf929eae4f9d44ea9b/src/content/partials/durable-objects/api-storage-introduction.mdx)是此次已核固定官方依据：sync 等待 pending writes 达到 disk；SQLite API 的每操作原子性不延伸到外部 Auth，亦不能据此推导「语句抛错就一定已回滚」（见 [AFTER UPDATE FAIL 实测与显式事务修复](#completion-transaction-rollback)），PITR 本地不支持。所核三文件 SHA-256 分别为 `39a64021d6c3424a05124207ff5f1f2caee0675a0c755f8f96e2a86400508eb8`、`a3cc9e908c66d98dcae1e76cebd72ac8af67ed721a2a9ea03d8f6b557585779a`、`749f1b19c5413610c783a36acd01271aa441c97516a97884fefaa3422b127938`；不是目标账号权益／托管实测。
- 无真实配置／凭据／Auth／memory／Secrets／账单／日志读取，无连接器业务调用、目标端点探测、云资源／binding／账号／session／Hook 创建、部署或费用；目录及两次 CI 许可均已消费，workflow 维持 disabled_manually，无第三次 CI。旧 Worker20／Vercel12 未动且不可转移。
- 仅当前固定分支、父提交 `920790364770c3a9a6c95c1cc8959e2561e39f33`，经原 [Draft PR #6](https://github.com/alaxeecc/Alaxee-Personal-Intelligence/pull/6) 独立提交／评论交付，保留正文、不 Ready／合并／部署；最终 SHA 以实际 Git／PR 回读为准。

下一步是集中审查真实签发／native-session 当前性、可安全核对的托管事务配置、可信初始交接和故障处置的最小准入；不是重跑更多旧 suite 或自动创建资源。原 Hook／PG 9 项、H／D／R 只保持各自历史范围，P01–P12 未运行。独立加密备份／E01/E03/E04/E07、十一操作、整个 PI-1／PI-2 与真实服务仍未验收；任何真实访问／资源动作需要对应批准。

## 5. 独立registry-authority后续模块：不是本DO已切换profile

新[停用／初次交接协议](../REGISTRY_GATEWAY_HANDOFF.md)及[registry-policy.mjs](registry-policy.mjs)属于另行获批的`supabase-auth-registry-read.v1-local-candidate`，不修复／替换本说明的旧native／B保证。primitive只复用未修改的严格配置／JSON及AEAD工具，固定独立profile／authority／singleton／binding，不执行IO或持久化，没有DO／HTTP／`credentials()`／enrol／reset／管理或恢复接口；旧`policy.mjs`、`custody.mjs`、storage／fixture／driver／launcher与V01–17全部不动，旧DO没有引用它。

专用[纯内存验证](../REGISTRY_GATEWAY_HANDOFF.md#registry-handoff-validation)RP01–16仅一次**16pass／0fail／exit0／292.443393ms**，cleanup_confirmed=true；没有运行workerd／SQLite或真实Auth，不重跑／累计原V17／RG12等结果。`unseal`返回只供私人历史检查，不是发布／refresh授权；RP16明确观察合法旧版本仍可打开，不声称反回滚／恢复。在c652基线，新profile仍无durable pending／完整存储行与sync／发布接线；[首次普通session→新proof的衔接点](../REGISTRY_GATEWAY_HANDOFF.md#registry-bootstrap-protocol)不能用旧active→pending或host seed冒充。后续本地journal仅完成的部分见§6，生产来源认证与发布接线仍未建立。

[缺陷追溯索引](../REGISTRY_GATEWAY_HANDOFF.md#registry-defect-lineage)将V13、V14／15、V16／17分别对应原修复提交及main／PR7归属；不是本轮重新发现／重新修复或保证全仓无未知bug。全项目仍未部署，PR6误点合并不构成验收／发布许可；原公开问询暂停、真实准入／恢复／数据与资源权限保持。

<a id="registry-bootstrap-local"></a>

## 6. 独立registry首次材料日志：只到sealed-unreleased，不是本DO的enrol入口

新[registry-bootstrap.mjs](registry-bootstrap.mjs)是内部本地SQLite／短gate原语；[详细边界、状态与证据](../REGISTRY_BOOTSTRAP_LOCAL.md)独立记录。初始refresh只信任将来受保护内部来源，不验证普通access／登录或证明唯一holder；先加密stage、再原子pending并确认真实sync，才允许同一实例的一次合成exchange。未知／重建不恢复dispatch lease、不重试／清journal；结果严格验签与整套密封后也只为sealed-unreleased，所有返回的凭据发布／授权／登记COMMIT flags恒false。没有新生产Worker／RPC／HTTP或旧custody接线，测试DO／driver只由本地Miniflare加载，初始行**没有host seed**。

[RB01–15](../REGISTRY_BOOTSTRAP_LOCAL.md#bootstrap-local-evidence)最终**15pass／0fail／cancelled／skipped／todo，23773.698074ms／exit0**，cleanup_confirmed=true／stderr空，network_denials／unexpected_outbound／open_runtimes均0；22次是合成refresh调用。三阶段实际ABORT／AFTER FAIL／nonce与envelope后写改写、并发、超时、迟到隔离与实际终止／重建均覆盖。初版14／0后发现[RB15隔离ACK未知确认缺陷](../REGISTRY_BOOTSTRAP_LOCAL.md#bootstrap-isolation-ack-regression)，实际红14／1→只补已isolated重新sync／整行核验→绿15／0；不隐藏失败、不声称已部署事故，sync-ACK故障是在真实sync成功后模拟，不是物理／复制失败证明。

仅按原lock恢复34个含dev依赖，八份manifest／lock不变；旧实现／V01–17／RP01–16／RG01–12／B／native／strict及exit2均不改不重跑、不累计。可信控制认证／同事务登记回执与未知对账、真实初始session与Secret生命周期、当前登记／原用户业务／发布接线、独立当前头／旧holder排除／恢复仍开放；本地隔离不能替代可靠登记COMMIT。真实访问、Hook／ACL／账号／部署／资源费用或CI没有授权扩大，仍需对应具体决定；下一本地优先收敛登记回执／未知结算，不把本日志接成可用服务。

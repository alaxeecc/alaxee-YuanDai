# 托管 Auth 网关候选：本地 SQL 实现与凭据生命周期边界

> **`LOCAL_SYNTHETIC_ONLY`：已实现并验证一个新的本地候选，不是已接通的 Memory API。** 真实项目仍为 [`HOSTED_ADMISSION_NOT_ESTABLISHED`](POSTGREST_READ_INTEGRATION.md#hosted-admission-review)。没有启用 Hook、创建真实服务主体／会话、读取凭据、部署 Worker／Durable Object 或触发 CI。

用户明确批准 `managed_gateway_candidate_local_act → approve_managed_gateway_local_slice`：实现仓库内 Hook、可信服务登记和同一 get/search 事务的网关 gate，进行必要的临时 PG 合成验证，沿用原 Draft PR 交付。**共享项目 Auth 签发根只作为不同的新候选接受，不追认与原独立根 P01 等价。** 原适配器、PI-1.4–1.6／读取 SQL、P01–P12 和冻结报告均不修改；真实 Auth／项目／Secrets／云资源／费用／部署许可不包含在内。

## 1. 已实现的局部边界

新增 [managed-gateway-fixture.sql](sql/managed-gateway-fixture.sql)，仅在既有新建、TCP 关闭的 PG17.11 夹具上运行；同时要求原 fresh 标记、新 `pi1.managed_gateway_fixture='fresh-local-only-v1'`、固定管理员／版本，并拒绝重复安装。**不能粘贴到托管 SQL Editor，也不是迁移文件。**

| 项目 | 本地实现 |
|---|---|
| 新 profile／入口 | `supabase-auth-managed-read.v1-candidate`；`pi1_mgw_rpc_v1.read_dispatch(text,jsonb,jsonb)`，不是原适配器绑定的 profile／schema |
| 可信登记 | `pi1_mgw_control_v1.gateway` 单槽登记：issuer、专用 subject、指定 session、generation、credential_epoch、有效窗口／TTL；默认 disabled／isolated。runtime 与 Hook 调用角色均不能登记／修改／删除；不存在自助授权 RPC |
| Hook | `pi1_mgw_hook_v1.custom_access_token(jsonb)`，受限 NOLOGIN definer owner、固定 search_path、只授权合成 `supabase_auth_admin` 调用。只从可信登记与下述合成原生会话投影提升 role，不从 user_metadata／app_metadata 取权限；清除输入顶层 `pi1_gateway`，由 Hook 重新生成保留字段 |
| 签发资格 | 未登记、新 session、停用／过期或会话不匹配不获网关能力；合法普通 authenticated 事件保留其余 claims。登记命中时输出指定网关 role、profile／generation／epoch，并将 exp 限制为原 exp、登记窗口、会话窗口和配置 TTL 的最小值（默认 300 秒）。异常输入／非 READ COMMITTED 失败关闭；未运行真正签名器 |
| 当前网关 gate | 在解释／信任调用者 `p_identity` **之前**，核实际 login／事务角色／POST／READ COMMITTED、claims 类型及界限、issuer／subject／session／audience、当前登记状态／generation／epoch 和合成会话当前性；业务返回之后再核一次。不把网关 subject 当用户或 Owner |
| 原业务复用 | `run_managed_read` 只调用原封不动的 `pi1_memory_rpc_private_v1.run_read` 完成用户绑定、当前授权、get/search、游标与清理。末尾 gate 失败抛出异常，整个 SELECT 的事务效果回滚；不另建调用服务或 token 服务 |
| 防绕过 | 新外层 invoker、内层受限 definer；撤销 PUBLIC 默认 EXECUTE。内置 anon／authenticated／service_role 即使可由合成 authenticator 切换，也不能调用新入口。仅在此新一次性数据库中撤销网关对原未加 gate wrapper／run_read 的 EXECUTE，原 SQL 文件不改 |
| 本地撤销排序 | 登记读取／Hook 用固定共享事务 advisory lock `(1446972231,1)`；登记 INSERT／UPDATE 的语句触发器用排他锁，持有到事务结束。取锁后才读取登记，等待中的调用须看到已提交撤销；已完成函数的读取仍阻止登记写入，直到其 COMMIT |
| 本地防复活 | 登记任何其他字段改变都必须递增 epoch，epoch 不能倒退；DELETE／TRUNCATE 被拒绝。停用后原样重启不复活旧 claims。此约束不抵御超级用户绕过触发器，也不证明整库回滚／备份恢复后的独立当前性 |

`pi1_mgw_native_fixture_v1.sessions` **只是本测试显式填入的 subject／session／active／expires_at 投影**，不是 `auth.sessions`，没有安装 Auth 或模拟其内部刷新协议。没有在该投影上安装同类锁触发器去假装平台会配合；它的末尾复核与真实 Auth 的事务／时限语义必须分开理解。

### 与原独立签名根方案的关系

原 P01 仍要求“用户 signer 签的网关 role token”返回 401。新候选的原生 Auth 可以为用户与服务签名，**不同 bearer／role／subject 不构成独立签名根**；共享根遭破坏时不能提供原根隔离保证。新候选依靠原生签发路径受控、专用 session 可信登记、ACL 和每次 RPC 当前 gate 限权，但这不是对该差异的消除。没有把 401 改成 403、删除 P01 或声称 P01 已运行。

固定官方 [Auth v2.197.0 签发代码](https://github.com/supabase/auth/blob/4eee58f296d9698a1c2c0ae14d7a0b379c7622d3/internal/tokens/service.go#L670-L759)及[输出校验](https://github.com/supabase/auth/blob/4eee58f296d9698a1c2c0ae14d7a0b379c7622d3/internal/tokens/service.go#L1004-L1095)支持 Hook 修改 role 后仍由项目同一配置签名的判断；不是目标版本／配置／权益实测。服务无需也不得持有项目签名私钥，不使用 service_role 作为捷径。

## 2. 实际验证及精确范围

新增 [managed-gateway.test.mjs](managed-gateway.test.mjs) 与[专用 launcher](verify-managed-gateway.mjs)，复用原 [sql-fixtures.mjs](sql-fixtures.mjs)、PG cluster 和 get/search 样本；没有新增依赖／lock、安装包、并行调用服务或生产 runtime 接线。

```sh
NODE_OPTIONS= NODE_DISABLE_COMPILE_CACHE=1 node --check services/memory-api/managed-gateway.test.mjs
NODE_OPTIONS= NODE_DISABLE_COMPILE_CACHE=1 node --check services/memory-api/verify-managed-gateway.mjs
NODE_OPTIONS= NODE_DISABLE_COMPILE_CACHE=1 node services/memory-api/verify-managed-gateway.mjs
```

launcher 不接收外部目标／数据，子进程使用限定环境与固定测试路径；新建私有、带所有权标记的临时目录，复用原私有 Unix socket、PG17.11／SCRAM、`fsync=on`／`synchronous_commit=on`、TCP 关闭及连接／SQL 超时。文件预算 60 秒、外层 90 秒，清理不确定时保留目录而不扫其他目标。网络 tripwire 为测试进程检查，不是 OS 沙箱。

| 实际执行 | 覆盖 |
|---|---|
| G01 | 默认关闭、普通 claims／恶意 metadata 不提升、保留字段清理、指定 subject/session、TTL、Hook 拒绝不安全隔离级别 |
| G02 | 真实角色 flags、ACL、固定 search_path／invoker-definer、内置角色拒绝、无表访问／提权／旧入口绕过、重复／错误标记安装拒绝 |
| G03 | 新入口复用实际 get/search、完整存储 DTO、跨 Owner 不可见、数据库游标及真实 PG COMMIT；不合并服务与用户身份 |
| G04 | 未过期旧 claims 在撤销／替换 session／generation／epoch 后被拒绝；旧 session 不能向 Hook 取得新能力 |
| G05 | 缺失／畸形／外源／过期 claims、错 role／method／隔离级别／profile、旧 definer 直接调用拒绝；无合法网关时不信任自报用户身份 |
| G06 | 当前 disabled／refresh_pending／epoch／时间窗口与合成会话停用／到期／错主体／删除检查 |
| G07 | 真实 PG 并发锁等待：撤销先提交后读到新状态，Hook 同样不提升；读函数返回后登记写入仍等到 COMMIT |
| G08 | 初始 gate 已过、等待业务 Owner 锁时发生合成会话撤销或 access claims 到期；末尾 gate 拒绝，游标为零、绑定状态不变 |
| G09 | 控制面遗漏 epoch 递增、倒退、清表重置均拒绝；合法停用／重新启用后旧未过期 claims 仍不复活 |

**最终 G01–G09：9 passed，0 failed/cancelled/skipped/todo，exit 0；TAP duration 7454.952767 ms，`cleanup_confirmed=true`、`timed_out=false`。** PG `170011`、TCP 空、fsync/sync on；Hook 连接全部关闭，`network_denials=0`。本地 test 显式 `SET LOCAL request.jwt.claims`，Hook 输入也是合成 JSON，**没有 JWT 验签／Auth 签发／PostgREST／HTTP／TLS／云访问证据**。辅助 `read` 只在观察到 PG COMMIT tag 后返回，不能外推为托管 HTTPS 事务确认。

实际修复历史保留：首次 1 pass／8 fail，是新合成 Hook 角色缺少 CONNECT；仅补该角色连接权限。第二次 1 pass／8 fail，是新测试误将原 seed 的 4 条管理员绑定当作泄漏；保留原夹具，改为先确认 `[4,0,0]` 管理员基线，再要求所有绑定表完整前后不变且 authenticator 绑定为零，未减掉清理断言。随后 9 pass；静态复核补 Hook 的 READ COMMITTED 拒绝与相应反例后，得到上述最终 9 pass。无失败被 skip／删断言，未改原安全 profile 来配合结果。

未重跑原 H／D／R suites、P01–P12、恢复实验或 CI；历史结果不合并成新的“总通过数”。原工作流继续停用，没有第三次 CI 许可／运行。

## 3. 仍未建立的托管保证

- **真实发行与普通 Auth 兼容性：** 本地 Hook 是实际 PostgreSQL 函数，但其 Auth 事件／会话投影是注入的。尚未证明目标会调用它、接受自定义 role、保持全部普通登录／MFA／刷新行为，或以所需隔离级别执行。固定 [`token.go`](https://github.com/supabase/auth/blob/4eee58f296d9698a1c2c0ae14d7a0b379c7622d3/internal/api/token.go)和 [OAuth handler](https://github.com/supabase/auth/blob/4eee58f296d9698a1c2c0ae14d7a0b379c7622d3/internal/api/oauthserver/handlers.go)未提供这里可直接采用的 client_credentials 路径；不是对所有托管 M2M 能力的否定。专用非人类主体／首个可信 session 的建立与登记仍未做，不让新登录自动取得特权。
- **真实 native-session 当前性：** [固定会话文档](https://github.com/supabase/supabase/blob/d7ead91b9fb4de21a077cc31323fe6e7f34caceb/apps/docs/content/guides/auth/sessions.mdx)说明退出／会话撤销不自动使未过期 JWT 失效，部分时限清理渐进进行。因此仅有行存在性不够，当前到期／撤销／时间策略映射还须证实。我们的登记锁覆盖自有登记到 COMMIT，**不覆盖真实 Auth 写入**；投影末尾检查之后至 COMMIT 的原生会话变化也没有被本测试排除，不能称所有撤销与提交原子。
- **真正 HTTP／事务与有效权限：** PostgREST 签名验证、托管实际 schema／旧入口／ACL 全部可达面、有效事务结束与偏好覆盖／pool／丢回复行为未建立。本地 PG COMMIT 不替代它们；函数返回仍在 COMMIT 前，没有 `committed:true` 自报或写入／幂等许可。原适配器仍绑原 profile、默认关闭，本候选尚未接线。
- **恢复与运营：** epoch 触发器不产生独立当前头或排除旧执行者的恢复设施；从旧备份恢复后仍必须满足隔离、防复活与独立证据要求。独立加密备份／E01/E03/E04/E07、十一操作、全链路成本和整个 PI-1／PI-2 未验收。

<a id="credential-custody-local"></a>

## 4. 凭据生命周期：一个 Durable Object，默认关闭的本地实现

用户随后批准 `managed_gateway_credential_custody_local_act → approve_local_credential_custody`，现已交付[内部 DO 代码与本地验证](credential-custody/README.md)：**一个 Cloudflare 原生、稳定 ID 的 Durable Object** 持久、串行管理网关 access／refresh 凭据及非秘密版本状态；**不存记忆内容、不替代权威 PostgreSQL、不引入第三供应商**。所有取得入口与完成写入经短 input gate，外部 refresh 前以条件 SQLite 写入 durable pending／base version／tuple binding／唯一 op 并 sync，完整验签后原子保存加密整套新凭据／递增版本并 sync，再经发布前复核返回。没有 public token HTTP、enrol／reset／admin RPC 或自动恢复。

**V01–V10 实际 10 passed／0 failed，exit 0，cleanup_confirmed=true**，包含并发 pending、整套新凭据重启、实际 SQLite 写入中止、在途 workerd 终止与完整 EOF／超时。详情、开发期失败和精确限制见新说明；这些是本地合成 JWT／Auth transport 与官方 workerd／SQLite，不补充 §2 的 PG 结果为真实 Auth 链路。没有云资源／binding／Secret 创建、真实凭据／账号权益／费用读取，可信初始交接和处置通道仍未实现。普通 Worker 内存、多个实例各自刷新或重启时清 pending／盲重试都不合格。

以下最小状态机要求继续适用；本地 seed 不是第 1／5 项生产控制面实现，托管证据与准入仍待补齐：

1. **isolated → active：** 可信建立主体／指定 session／当前登记，安全交接最小凭据；DO 持久记录登记 generation／epoch、凭据集版本和必要期限。不得持项目签名私钥或 service_role；本地 AEAD envelope 已实现，但真实可信交接、Secret 绑定和密钥轮换尚未实施，不能把“有持久存储”当已解决生产安全托管。
2. **active → refresh_pending：** 在任何外部 Auth refresh **之前**，用本地原子事务保存 pending、唯一操作 ID、基础版本／登记元组；所有凭据取得／刷新入口检查此状态并串行，不继续向并发请求发放旧 access token。操作 ID 不是 Auth 已支持幂等的证明。
3. **确定成功 → active：** 只在完整响应验证、主体／session／登记元组仍匹配后，原子保存整套新凭据及递增的凭据集版本，再对外释放。写入失败或返回身份改变则不发布；登记 epoch 与 DO 凭据集版本不是同一个计数，不能把每次刷新当新授权。
4. **任何不确定 → 保留 pending／isolated 并停止：** 超时、丢回复、对象重启、异常／并发重入、平台限额或 Auth 已轮换但新凭据未落盘，均不能盲重试旧 refresh token，也不能因旧 access JWT 未过期就继续服务。重启必须先读持久状态，不能清 pending／重新初始化为 active。即使崩溃发生在尚未发送前，只要无法证明，就接受暂不可用而不猜测。
5. **可信处置：** 无法可靠结算的 pending 需要可信控制面确认／撤销旧 session、必要时递增登记 epoch／更换 generation 并重新可信登记；没有实现自动管理员 RPC 或让网关自助重开。**DO pending 不是数据库撤销**：若要求旧 bearer 在其他持有者手中也被拒绝，还须使可信登记停用／revoked／refresh_pending 且递增 epoch，并确认其提交；未经确认不能声称全局撤销完成。跨 DO／Auth／数据库没有原子提交保证，任何未知继续关闭。

SQLite 的事务不能和外部 Auth refresh 一起提交；一个对象也不自动消除异步 `await` 重入或实现外部请求 exactly-once。固定 Cloudflare [state 文档](https://github.com/cloudflare/cloudflare-docs/blob/70104effd4fc45829b2dbabf929eae4f9d44ea9b/src/content/docs/durable-objects/api/state.mdx)说明 `blockConcurrencyWhile` 的异常及 30 秒超时会重置对象；[SQLite 文档](https://github.com/cloudflare/cloudflare-docs/blob/70104effd4fc45829b2dbabf929eae4f9d44ea9b/src/content/docs/durable-objects/api/sqlite-storage-api.mdx)的输入／输出 gate 也不提供跨 Auth 事务。需要持久 pending、版本 fencing、先持久后发布和崩溃窗口验证，不能只包一层内存互斥。

原生 refresh 的单次使用／有限复用与恢复例外不等于可无限重试；错误复用可能结束 session。未决定轮询保活、定时任务或自动重新登录。固定 [DO 定价文档](https://github.com/cloudflare/cloudflare-docs/blob/70104effd4fc45829b2dbabf929eae4f9d44ea9b/src/content/docs/durable-objects/platform/pricing.mdx)说明 Free 超限相关操作失败、日限额 UTC 零点重置；这不是实际账号权益、永久在线／永久免费或包含 Auth／备份／流量／模型的总成本证明。额度／持久写入失败须关闭，不回退到内存旧凭据。

## 5. 交付与下一停点

前置 SQL 单元沿固定分支 `arena/ea1d33df-alaxee-personal-intelligence`，父提交 `65364cbc8afe973e55e26c553888b83779bf8003`，已由 `920790364770c3a9a6c95c1cc8959e2561e39f33` 经原 [Draft PR #6](https://github.com/alaxeecc/Alaxee-Personal-Intelligence/pull/6) 独立提交／评论交付。本次凭据保管单元以前述 `9207903` 为父提交，仍只同一固定分支／原 Draft PR 交付，不改旧正文、不 Ready／合并／部署；本次实际提交 SHA 以 PR 交付评论和 Git 回读为准。

本地新增风险已有上述验证，不为堆数量继续重跑旧套件。下一步应集中审查真实原生签发／session 当前性、有效事务配置的安全核对途径，以及最小 Auth／对象权限／凭据生命周期准入与失败停点；必要真实访问／资源动作须取得对应授权，已消费目录读取和两次 CI 许可均不续用。**在这些依据建立之前，本候选不能接到真实记忆或作为已可用云服务。**

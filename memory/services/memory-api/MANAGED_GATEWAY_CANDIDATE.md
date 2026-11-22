# 托管 Auth 网关候选：本地 SQL 实现与凭据生命周期边界

> **`LOCAL_SYNTHETIC_ONLY`：已实现并验证一个新的本地候选，不是已接通的 Memory API。** 真实项目仍为 [`HOSTED_ADMISSION_NOT_ESTABLISHED`](POSTGREST_READ_INTEGRATION.md#hosted-admission-review)。没有启用 Hook、创建真实服务主体／会话、读取凭据、部署 Worker／Durable Object 或触发 CI。
>
> 后续[原生当前性与可信交接准入复核](#native-admission-review)已取得新批准的 **1 次 Auth 健康元信息**：服务自报 `v2.198.0`／`ACTIVE_HEALTHY`。仅这一读取已完成且许可用尽，不是配置／会话／Hook／托管服务验收；公开同名 tag 的定向复核与仍缺依据见 §6。用户此后回传的六项[控制台显示声明](#console-session-declaration)另列 §6.6；不升级为有效运行配置，剩余一次性取证请求见 §6.7。

用户明确批准 `managed_gateway_candidate_local_act → approve_managed_gateway_local_slice`：实现仓库内 Hook、可信服务登记和同一 get/search 事务的网关 gate，进行必要的临时 PG 合成验证，沿用原 Draft PR 交付。**共享项目 Auth 签发根只作为不同的新候选接受，不追认与原独立根 P01 等价。** 原适配器、PI-1.4–1.6／读取 SQL、P01–P12 和冻结报告均不修改；真实 Auth／项目／Secrets／云资源／费用／部署许可不包含在内。

## 1. 已实现的局部边界

新增 [managed-gateway-fixture.sql](sql/managed-gateway-fixture.sql)，仅在既有新建、TCP 关闭的 PG17.11 夹具上运行；同时要求原 fresh 标记、新 `pi1.managed_gateway_fixture='fresh-local-only-v1'`、固定管理员／版本，并拒绝重复安装。**不能粘贴到托管 SQL Editor，也不是迁移文件。**

| 项目 | 本地实现 |
|---|---|
| 新 profile／入口 | `supabase-auth-managed-read.v1-candidate`；`pi1_mgw_rpc_v1.read_dispatch(text,jsonb,jsonb)`，不是原适配器绑定的 profile／schema |
| 可信登记 | `pi1_mgw_control_v1.gateway` 单槽登记：issuer、专用 subject、指定 session、generation、credential_epoch、有效窗口／TTL；默认 disabled／isolated。runtime 与 Hook 调用角色均不能登记／修改／删除；不存在自助授权 RPC |
| Hook | `pi1_mgw_hook_v1.custom_access_token(jsonb)`，受限 NOLOGIN definer owner、固定 search_path、只授权合成 `supabase_auth_admin` 调用。只从可信登记与下述合成原生会话投影提升 role，不从 user_metadata／app_metadata 取权限；清除输入顶层 `pi1_gateway`，由 Hook 重新生成保留字段 |
| 签发资格 | 未登记、新 session、停用／过期或会话不匹配不获网关能力；合法普通 authenticated 事件保留其余 claims。登记命中时输出指定网关 role、profile／generation／epoch，并将 exp 限制为原 exp、登记窗口、会话窗口和配置 TTL 的最小值（默认 300 秒，[登记硬上限 300 秒](#gateway-ttl-ceiling)，可在 60–300 秒内收紧）。异常输入／非 READ COMMITTED 失败关闭；未运行真正签名器 |
| 当前网关 gate | 在解释／信任调用者 `p_identity` **之前**，核实际 login／事务角色／POST／READ COMMITTED、claims 类型及界限、issuer／subject／session／audience、当前登记状态／generation／epoch 和合成会话当前性；业务返回之后再核一次。不把网关 subject 当用户或 Owner |
| 原业务复用 | `run_managed_read` 只调用原封不动的 `pi1_memory_rpc_private_v1.run_read` 完成用户绑定、当前授权、get/search、游标与清理。末尾 gate 失败抛出异常，整个 SELECT 的事务效果回滚；不另建调用服务或 token 服务 |
| 防绕过 | 新外层 invoker、内层受限 definer；撤销 PUBLIC 默认 EXECUTE。内置 anon／authenticated／service_role 即使可由合成 authenticator 切换，也不能调用新入口。仅在此新一次性数据库中撤销网关对原未加 gate wrapper／run_read 的 EXECUTE，原 SQL 文件不改 |
| 本地撤销排序 | RPC／可能提升的 Hook 权威登记读取仍用共享事务 advisory lock `(1446972231,1)`；登记 INSERT／UPDATE 用排他锁到事务结束。Hook 另有[只拒绝、不授权的无锁预筛](#hook-lock-isolation)，不匹配的普通会话不等待此锁；匹配者仍取锁后重新读取全部资格，看到已提交撤销，并持锁到 COMMIT |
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

<a id="hook-lock-isolation"></a>

### 2.1 后续修复：普通未登记会话不再排队等待登记写锁

本节为 `0ced9ec` 之后的新局部修复；§6 各次「仅文档／不重跑 G」保留为当时范围，不覆盖本轮实际 SQL 及 G10 回归。

本次按既有低风险仓库委托继续审查普通登录影响，发现旧 Hook 在判定 subject／session／issuer 是否属于网关之前，就取得共享登记锁。受信任写入持有排他锁时，无关的普通事件也会等待，甚至触发超时；不是用户缺少配置。固定公开 [Auth PG Hook dispatcher](https://github.com/supabase/auth/blob/387e91f37e00b64b9060352988066bbb685f6e45/internal/hooks/hookspgfunc/hookspgfunc.go#L87-L115)会沿传入事务执行并设置 statement_timeout，文件默认值为 2 秒；这解释了锁等待可能影响签发，但**不是目标超时／构建或真实登录行为证明**。该文件 2634 bytes、SHA-256 `994feef154423665795a1756a073a2c7a3b1708fcf87ee8c330af2a821e37d5b`；仅在内存定向核公开源码，未安装／执行 Auth。

修复仅在本地 Hook 的取锁之前增加 **deny-only MVCC 预筛**：可信登记没有同一 subject／session／issuer 时，只返回清除保留字段后的普通 claims。这个无锁读取绝不授予网关能力；若恰逢并发登记，该次可以保守地不提升，不能据此让客户端盲刷新重试。元组匹配者仍执行原共享锁、锁后重新读取与全部状态／epoch／期限／合成会话检查。RPC 的前后 gate、登记锁至 COMMIT、ACL、原业务 SQL 与全部旧断言均保留；没有新增 Auth 原生锁合作，也未修复原生检查至 COMMIT 的缺口。

新增 **G10**：真实新临时 PG 内，写事务已更新登记但未提交、仍持排他锁；分别调用普通另一 subject、新 session、合成外源 issuer 三种 Hook 输入，每个设置 `lock_timeout=250ms`。要求调用成功且原普通 claims 完整保留、保留顶层字段清除、不提升 role、不持 advisory lock，并确认写者仍持原锁；最后回滚写者、核 epoch／绑定／游标不变且正常网关仍可用。这里的 250ms 是锁等待失败界限，不是整次调用耗时保证；合成外源事件也不声称可由真实 Auth 产生。未改的 G07 同轮继续证明匹配元组必须等待、锁后见撤销，以及 RPC 持锁到 COMMIT。

- **修复前先复现：** 加 G10、未改 SQL 时，G01–G09 通过，G10 以 `55P03 / canceling statement due to lock timeout` 失败；**9 pass／1 fail，exit 1，8343.999375 ms**，cleanup_confirmed=true、timed_out=false。没有把失败当通过或 skip。
- **修复后最终：** `node --check services/memory-api/managed-gateway.test.mjs` 通过；`NODE_OPTIONS= NODE_DISABLE_COMPILE_CACHE=1 node services/memory-api/verify-managed-gateway.mjs` 为 **G01–G10：10 pass／0 fail／cancelled／skipped／todo，exit 0，7523.619799 ms**，cleanup_confirmed=true、timed_out=false、hook_connections=0、network_denials=0。PG170011、TCP 空、fsync／sync on；复用已安装的固定本地依赖，无安装或 lock 改动。

前述 §2 的 9 项结果保留为历史，不与本轮／V／H／D／R 累加。此次只改候选 SQL、其测试、本说明与 PROJECT_STATE；原适配器、读取 SQL、PI-1.4–1.6、P01–P12、依赖／lock、工作流／冻结报告和 DO 实现不动。没有重跑 V／H／D／R、真实 Auth／PostgREST／HTTP／TLS／恢复／CI，没有目标读取或云写入。Hook「未配置」仍只是用户回传，真实项目不启用；这一局部并发修复不等于全部普通登录兼容性、有效配置、原生当前性、可信交接或托管准入已成立。

<a id="gateway-ttl-ceiling"></a>

### 2.2 后续修复：登记参数不能放大 300 秒网关寿命上限

本节为 `34eebca` 之后、同一准入目标内的有界修复。继续核对既有 `exp-iat<=300` 要求时发现，旧登记列虽 **default=300**，其 CHECK 却允许 `max_token_seconds` 达到 **3600**；Hook 与 RPC gate 均按这个受保护登记值计算期限。因此默认值与旧默认配置测试不能证明「所有允许配置均不超过 300 秒」，也不能只靠 custody 拒绝来掩盖数据库仍接收长寿命网关 claims 的缺口。这不是用户修改了配置，也不是发现真实项目已发出长令牌。

**方案与实际改动：** 只将本地候选登记列 CHECK 从 `60..3600` 收紧为 **`60..300`**，并加一行网关／普通 Auth 期限分离注释；默认 300 与最小 60 不变。原 Hook／gate 函数、受限 owner／ACL／RLS、登记锁至 COMMIT、epoch 守卫、client_id 拒绝、原业务 SQL 与 custody 不改。它们继续从受保护、受约束的登记读取 TTL，不把项目普通 Auth 期限当网关上限；不承诺抵御特权创建者删除／绕过约束或整库回滚。

只追加 **G13**，原 G01–G12 的源字节与断言完整保留：

- 尝试把登记 TTL 改成 3600／301，必须得到该列 CHECK 的 `23514`，完整登记行及 epoch 不变。测试中保留旧实现若意外接受时的诊断：实际调用 Hook、执行原 get 并观察本地 COMMIT，然后明确 fail，绝不把「参数被接受」当另一种通过方式。
- 允许的 60／300 与合成上游原寿命 120／3600 做四组交叉；Hook 输出必须为两者最小值且≤300，保留精确 profile／generation／当前 epoch，并能正常执行 get。伪造超过当前登记 TTL 一秒的 claims 必须被 RPC gate 拒绝，无绑定／游标残留。
- 未登记普通输入的 3600 秒 claims 原样保留，完整登记不变；这只是合成普通事件兼容性，不是实际 Auth 登录或全局设置生效证据。

实际执行：

```sh
NODE_OPTIONS= NODE_DISABLE_COMPILE_CACHE=1 node --check services/memory-api/managed-gateway.test.mjs
NODE_OPTIONS= NODE_DISABLE_COMPILE_CACHE=1 node services/memory-api/verify-managed-gateway.mjs
```

- **先加 G13、未改 SQL：G01–G13 为 12 pass／1 fail，exit1，8763.794259 ms。** 精确反例为 `MGW_UNSUPPORTED_TTL_ACCEPTED_HOOK_3600_SECONDS_RPC_OK`：旧登记接受 3600，实际本地 Hook 输出寿命 3600 的合成 claims，RPC 也完成读取／COMMIT。没有 JWT 签名／Auth 发行或云端请求；失败原样保留，没有 skip／减断言。
- **收紧 CHECK 后：G01–G13 为 13 pass／0 fail／cancelled／skipped／todo，exit0，8967.890576 ms。** 两轮均 cleanup_confirmed=true、timed_out=false；最终 PG170011、TCP 空、fsync／sync on、hook_connections=0、network_denials=0。复用已安装固定 PG／pg，无安装、依赖或 runner 变更。

**边界不变：** 仅候选 SQL、G 测试、本说明与 PROJECT_STATE 四路径；V／H／D／R、P01–P12、真实 Auth／JWT／PostgREST／HTTP／托管事务／恢复与 CI 均不运行，旧结果不累计。没有新增公开来源抓取、连接器／目标读取、真实配置／会话／凭据访问或云写入／资源／费用／部署。六项显示声明（包括普通 access expiry=3600 秒）与 Hook「未配置」均保持不动、不升级为有效配置证明；本地硬上限不证明真实 Hook 已收紧签名令牌。原生资格检查至 COMMIT、实际事务／权限、可信交接／处置与独立恢复仍阻塞，`LOCAL_SYNTHETIC_ONLY`／`HOSTED_ADMISSION_NOT_ESTABLISHED` 不变；本 fixture 仍不是托管迁移，不可粘贴到 SQL Editor。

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

<a id="refresh-token-only-boundary"></a>

### 4.1 后续修复：把「不支持 OAuth-client session」落实到本地拒绝边界

本节是 `011e0f2` 后、同一托管准入目标内的有界修复，不是开启 OAuth、真实交接或云端变更。§6.4 已明确 custody 只发送 refresh_token、不做 OAuth client 认证；继续复核发现旧 Hook、网关 gate 与 custody 仍会接受其余元组完全匹配、但顶层含 `client_id` 的合成 claims。固定 [Auth 刷新检查](https://github.com/supabase/auth/blob/387e91f37e00b64b9060352988066bbb685f6e45/internal/tokens/service.go#L298-L314)要求 OAuth session 的 client 匹配，[签发路径](https://github.com/supabase/auth/blob/387e91f37e00b64b9060352988066bbb685f6e45/internal/tokens/service.go#L702-L745)将 client_id 带入 Hook claims；公开文件的 bytes／摘要沿用 §6.2。这里定向核固定公开源码，不安装／运行 Auth，不把它当目标构建或真实会话行为证明。

**有界方案与实现：** 不增加 client 凭据／认证流程，只把现有 refresh-token-only 限制收紧为顶层 `client_id` **必须不存在**；空串、null、对象同样不属于候选，不按真假值放过。Hook 在取登记锁前保留普通 claims、仅清除保留字段，不提升 role／不缩短普通 exp；RPC 在解释用户身份前拒绝；custody 的同一个验签入口同时覆盖已存集与刷新回复，historical 检查也不能绕过。没有改登记元组、ACL、原业务 SQL、300 秒上限、durable pending／整套持久化顺序或刷新请求；不新增 OAuth 认证、生产 handoff／reset／admin 能力。

新增 G11／G12，原 G01–G10 的源字节和断言完整保留：

- **G11：** 四种顶层 client_id（规范合成 UUID／空串／null／对象），即使 subject／session／issuer 命中已启用登记，也只返回清除保留字段后的原普通 claims，事务不持 advisory lock。嵌在 user_metadata 的同名数据不成为资格来源；没有顶层字段的原有效候选仍能提升。登记 epoch／绑定／游标不变。
- **G12：** 上述四种 client_id 既不能在合法用户身份下读出／创建游标，也不能以畸形用户身份把错误降为业务返回；必须先得到 `42501 / MGW_GATEWAY_REJECTED`，绑定和游标不变。无该字段的原 get 正例保留。

实际命令与红绿结果：

```sh
NODE_OPTIONS= NODE_DISABLE_COMPILE_CACHE=1 node --check services/memory-api/managed-gateway.test.mjs
NODE_OPTIONS= NODE_DISABLE_COMPILE_CACHE=1 node services/memory-api/verify-managed-gateway.mjs
```

- **先加反例、未改 SQL：G01–G12 为 10 pass／2 fail，exit 1，8031.635734 ms。** G11 实际把含 client_id 的普通 claims 提升成网关 role；G12 为 `Missing expected rejection (gateError)`。未 skip 或减断言。
- **仅加入拒绝守卫后：G01–G12 为 12 pass／0 fail／cancelled／skipped／todo，exit 0，8129.421745 ms。** 两轮均 cleanup_confirmed=true、timed_out=false；最终 PG170011、TCP 空、fsync／sync on、hook_connections=0、network_denials=0。G07／G10 的原登记锁排序／无关事件不等锁检查继续通过。
- custody 的独立 [V11／V12 红绿证据](credential-custody/README.md#refresh-token-only-boundary)同步证明：已存的签名合成 client-bound 集先隔离、无外发；刷新回复不得激活／替换原集，原 pending／op／version 在 runtime 重建后仍保留、不重试。最终 V01–V12 单独为 12 pass／0 fail；**不与 G 或历史结果相加**。

**限制不变：** client_id 缺失只是本地必要条件，不能证明真实 native session 的 `oauth_client_id` 为空或当前有效；仍需可信交接／原生资格依据，不能删字段把 OAuth session 变成可接收者。畸形字段用例是合成拒绝边界，不是声称真实 Auth 会发出这些形状。没有真实签发／普通 OAuth 登录／HTTP／PostgREST／托管集成证据；也不因 `session_id` 在某些类型中可省略就宣称真实登录失败。Hook「未配置」及六项设置仍仅用户声明，全部保留不改；原生检查至 COMMIT、有效事务／最小权限、初始交接／处置及独立恢复仍未建立。本次只改这两处候选源／两份测试／两份说明与 PROJECT_STATE，无安装、连接器／目标读取、云资源／写入／费用／部署或 CI，`LOCAL_SYNTHETIC_ONLY`／`HOSTED_ADMISSION_NOT_ESTABLISHED` 不变。

### 4.2 后续修复：完成写入异常不等于无效果，必须显式回滚

`7d67beb` 后的凭据故障复核发现，旧完成 UPDATE 若在 AFTER UPDATE `RAISE(FAIL)` 处抛错，可遗留 version2／active，后续及真正 runtime 重建后仍发布新 JWT，违反「完成写失败不发布」要求。原 V05 的 BEFORE／ABORT 不能覆盖这一分支；这是真实本地 SQLite 故障注入，不是真实 Auth／云端事故或生产触发器。

仅在原短完成 gate 内以原生 `storage.transactionSync()` 包住条件 UPDATE、RETURNING 全消费与行数／version 断言，异常回滚到原 pending／op／基础版本／完整旧密文；正常返回后仍须 sync／元组与时间复核才发布。事务 callback 无 await／外部 I/O；pending-before-refresh、整套加密、client_id 拒绝、JWT≤300 秒、schema／请求、原 PG／Hook／RPC／适配器不改，不增加生产管理／恢复能力。

新增 V13、原 V01–V12 字节不变：**12 pass／1 fail（27290.245805ms）→13 pass／0 fail（26785.991492ms）**，两轮均 cleanup_confirmed=true／timed_out=false，具体命令、失败标记及隔离／重建断言见 [custody §3.2](credential-custody/README.md#completion-transaction-rollback)。27 是各轮合成 refresh 次数，不与 G 或历史计数相加；本轮不运行 G／H／D／R／P01–P12、真实 Auth／HTTP／托管事务／恢复或 CI，无安装、公开源新增抓取、连接器／目标访问、云写入／资源／费用／部署。仅 custody 实现／测试、两份说明与 PROJECT_STATE 五路径，前置历史保留；原生资格至 COMMIT、有效配置／最小权限、可信交接／处置与独立恢复仍阻塞，`LOCAL_SYNTHETIC_ONLY`／`HOSTED_ADMISSION_NOT_ESTABLISHED` 不变。

## 5. 交付与下一停点

前置 SQL 单元沿固定分支 `arena/ea1d33df-alaxee-personal-intelligence`，父提交 `65364cbc8afe973e55e26c553888b83779bf8003`，已由 `920790364770c3a9a6c95c1cc8959e2561e39f33` 经原 [Draft PR #6](https://github.com/alaxeecc/Alaxee-Personal-Intelligence/pull/6) 独立提交／评论交付。本次凭据保管单元以前述 `9207903` 为父提交，仍只同一固定分支／原 Draft PR 交付，不改旧正文、不 Ready／合并／部署；本次实际提交 SHA 以 PR 交付评论和 Git 回读为准。

本地新增风险已有上述验证，不为堆数量继续重跑旧套件。下一步应集中审查真实原生签发／session 当前性、有效事务配置的安全核对途径，以及最小 Auth／对象权限／凭据生命周期准入与失败停点；必要真实访问／资源动作须取得对应授权，已消费目录读取和两次 CI 许可均不续用。**在这些依据建立之前，本候选不能接到真实记忆或作为已可用云服务。**

<a id="native-admission-review"></a>

## 6. 原生当前性、有效配置与首次可信交接：准入复核

### 6.1 本次范围与唯一新增目标读取

这是前述局部实现后的证据收口，不是新的 Auth／SQL／DO 实现或托管迁移。沿既定低风险仓库委托记录公开源码结论、必要前向说明与状态；不改代码、SQL、依赖／lock、P01–P12、工作流或冻结报告，不改变共享签发根与原独立根的区别。上轮只读审查结论在此落入仓库；没有把一般“继续”解释成真实配置／数据访问许可。

2026-11-17，用户新选择 **`managed_gateway_auth_version_read → approve_auth_health_once`**，仅允许对先前已唯一核实、与 Start 分离的专用记忆目标读取一次 Auth 管理面健康元信息。实际调用 `get_project_health` **1 次，services 仅为 `["auth"]`**，返回且只返回一个 auth 项：`status=ACTIVE_HEALTHY`、`healthy=true`、`error=null`、`info.name=GoTrue`、`info.version=v2.198.0`。没有重新列项目／get_project、SQL、其他服务健康读取或失败后的补探；**本项 1/1 已用完**，不续用早前目录或 CI 许可。这里只保存上述有限汇总，不提交目标 ref／host／组织 ID 或连接器原始响应。

这是一次真实目标管理面读取，不写成“云访问 0”。它不是登录／刷新／用户／会话读取，不含完整 Auth 配置、JWT／JWKS、key／Secrets、日志／账单或记忆；没有任何云写入、资源／账号／session／Hook 创建、费用或部署。`ACTIVE_HEALTHY` 不证明配置、签发成功、长期可用性、费用或恢复。**版本字符串是服务自报，不是部署二进制摘要、补丁清单或所有实例一致性的证明；没有读出实际 PostgREST 版本。**

### 6.2 对齐自报版本的固定公开源码，不把版本号当准入

官方同名 tag `v2.198.0` 解析到 **`387e91f37e00b64b9060352988066bbb685f6e45`**。只把它作为与自报版本对应的公开参考，不能据此断言目标逐字运行该提交。本次针对下表 7 文件核 decoded size、Git blob SHA-1 与 SHA-256，并与前置 `v2.197.0`／`4eee58f296d9698a1c2c0ae14d7a0b379c7622d3` 的已核摘要比较；3 个变化文件补读定向差异及相关片段。全部只在内存处理，没有保存／执行供应商代码、安装依赖或运行 Auth；**不是整个版本差异或供应链安全审计。**

| `supabase/auth` 固定文件 | bytes | SHA-256 | 与前置已核文件 |
|---|---:|---|---|
| `internal/models/sessions.go` | 14030 | `955c8cc20bd534973a6b5dcce9bffa06886fc931331a199755bf9cad43f51ab0` | 有变化，定向复核 |
| `internal/models/refresh_token.go` | 5908 | `d9618f9b927c45262159a24b00f4266a950f0e32fc90ca98a100b6b301d47cf2` | 字节相同 |
| `internal/models/user.go` | 38985 | `adf6685fc2cb6f1bf849fc89fe2f926a37711d097163b36ac2c44747e292158a` | 有变化，定向复核 |
| `internal/api/logout.go` | 1691 | `de117309d7e81c12cc4ee8152060bc3b5e8d8279e7f3dd6faa6b72fd8c4c3c76` | 字节相同 |
| `internal/api/token_refresh.go` | 1675 | `cb42859267f8878c01263175cc6276e6cdd6d48f100bc6da4d00cd1878fe7c97` | 字节相同 |
| `internal/conf/configuration.go` | 55430 | `1b309af54de1048e409c17baacf3bb36df5af46a1daec062bdfb75ab7bbddfc7` | 有变化，定向复核 |
| `internal/tokens/service.go` | 38240 | `03f7185ad7055dee171b03aac2076203635409fcc314dc987f880626aefcd8e9` | 字节相同 |

与本候选直接相关的结论：

- **会话行存在性不足。** [`CheckValidity`](https://github.com/supabase/auth/blob/387e91f37e00b64b9060352988066bbb685f6e45/internal/models/sessions.go#L205-L239)检查 NotAfter、Timebox、InactivityTimeout、AllowLowAAL；[`SessionsConfiguration`](https://github.com/supabase/auth/blob/387e91f37e00b64b9060352988066bbb685f6e45/internal/conf/configuration.go#L275-L298)还包括 SinglePerUser／Tags。刷新路径另查[用户封禁／缺 session](https://github.com/supabase/auth/blob/387e91f37e00b64b9060352988066bbb685f6e45/internal/tokens/service.go#L213-L267)，并在单会话模式下比较[同 tag 其他有效会话的刷新时间](https://github.com/supabase/auth/blob/387e91f37e00b64b9060352988066bbb685f6e45/internal/tokens/service.go#L316-L368)。最高可达 AAL 来自[用户已验证 MFA factors](https://github.com/supabase/auth/blob/387e91f37e00b64b9060352988066bbb685f6e45/internal/models/user.go#L730-L740)。不能把本地 active／expires_at 投影机械改名为 `auth.sessions`；实际策略与所需最小读取权限均未建立。
- **撤销路径并非一种。** [登出模型](https://github.com/supabase/auth/blob/387e91f37e00b64b9060352988066bbb685f6e45/internal/models/sessions.go#L363-L380)删除相应 session；旧式 [RevokeTokenFamily](https://github.com/supabase/auth/blob/387e91f37e00b64b9060352988066bbb685f6e45/internal/models/refresh_token.go#L86-L109)更新 refresh token 的 revoked，而新式计数器错误复用的[部分分支会删除 session](https://github.com/supabase/auth/blob/387e91f37e00b64b9060352988066bbb685f6e45/internal/tokens/service.go#L481-L595)。父 token／有限复用例外不授权本模块在未知结算后重试。refresh 算法、升级比例、rotation、reuse interval／allow-reuse 均是[运行配置](https://github.com/supabase/auth/blob/387e91f37e00b64b9060352988066bbb685f6e45/internal/conf/configuration.go#L925-L937)，目标取值未知；不需要也不允许为此读取 token 明文或会话 HMAC key。
- **不能忽略版本差异。** `sessions.go` 新增 OAuth 会话分类，低 AAL 批量失效 SQL 改为包含 `aal IS NULL` 且排除 `oauth_client_id IS NOT NULL`；`user.go` 新增密码重加密条件写及密码行锁方法；配置文件主要新增 OTP 相关项。相关片段有定向复核，但没有据此采用密码登录／OTP 或推断目标账号行为。[7 文件以外的变化](https://github.com/supabase/auth/compare/4eee58f296d9698a1c2c0ae14d7a0b379c7622d3...387e91f37e00b64b9060352988066bbb685f6e45)未作完整审计。
- **自有登记锁仍不等于原生撤销排序。** Auth 的[refresh 事务](https://github.com/supabase/auth/blob/387e91f37e00b64b9060352988066bbb685f6e45/internal/tokens/service.go#L269-L315)和 [`FOR UPDATE SKIP LOCKED`](https://github.com/supabase/auth/blob/387e91f37e00b64b9060352988066bbb685f6e45/internal/models/sessions.go#L275-L305)并不使用我们的 advisory lock。仅在末尾再 SELECT，仍不能排除该检查之后至 COMMIT 的原生变化；仅补一个行锁也没有证明其他会话／MFA／用户与配置变化、锁序及等待上界全部覆盖。没有添加 Auth 表触发器或扩大权限假装平台已配合，真实当前性仍未成立。
- **既有 JWT exp 优先规则应保留。** Hook 后的 claims 被[实际签名](https://github.com/supabase/auth/blob/387e91f37e00b64b9060352988066bbb685f6e45/internal/tokens/service.go#L688-L759)，而 refresh 的[响应期限字段](https://github.com/supabase/auth/blob/387e91f37e00b64b9060352988066bbb685f6e45/internal/tokens/service.go#L633-L640)取函数返回的 expiresAt，不能拿这些 metadata 代替 Hook 修改后 JWT 的 exp。这里是源码依据，不是一次真实签发／刷新成功。

### 6.3 托管有效配置：白名单与当前不可用的读取路径

PostgREST 14.18 固定参考 `6fafa601d13b15f9875e3a70e733ddd6f38f633e` 内存在值得明确标注的**文档／实现不一致**：[配置文档](https://github.com/PostgREST/postgrest/blob/6fafa601d13b15f9875e3a70e733ddd6f38f633e/docs/references/configuration.rst#L516-L543)将 `db-tx-end` 列为 Reloadable=N，但 [`Config.Database`](https://github.com/PostgREST/postgrest/blob/6fafa601d13b15f9875e3a70e733ddd6f38f633e/src/PostgREST/Config/Database.hs#L45-L72)读取名单包含 `db_tx_end`；[`Config`](https://github.com/PostgREST/postgrest/blob/6fafa601d13b15f9875e3a70e733ddd6f38f633e/src/PostgREST/Config.hs#L364-L373)解析四种事务结束模式，[配置重载](https://github.com/PostgREST/postgrest/blob/6fafa601d13b15f9875e3a70e733ddd6f38f633e/src/PostgREST/AppState.hs#L387-L426)替换运行配置，[请求处理](https://github.com/PostgREST/postgrest/blob/6fafa601d13b15f9875e3a70e733ddd6f38f633e/src/PostgREST/App.hs#L128-L138)重新读取它。前置记录“文档标 N”保留为所读文档事实，**不能升级成“托管一定不可重载”或“ALTER ROLE／NOTIFY 已经生效”的结论**；也没有实际执行重载。

[`Preferences`](https://github.com/PostgREST/postgrest/blob/6fafa601d13b15f9875e3a70e733ddd6f38f633e/src/PostgREST/ApiRequest/Preferences.hs#L130-L172)按 AllowOverride 决定是否采用 tx 偏好，[事务结束代码](https://github.com/PostgREST/postgrest/blob/6fafa601d13b15f9875e3a70e733ddd6f38f633e/src/PostgREST/MainTx.hs#L242-L252)可将成功查询的事务标为 rollback。因此 HTTP 200、单个 `current_setting`、没有 `Preference-Applied` 或客户端发 `Prefer: tx=commit` 都不是完整有效配置／提交证明。get/search 本身有受控游标写入，不能把“只读业务”当作忽略事务结束的理由。没有改原固定 commit／不允许请求覆盖的候选要求。

| 后续需要的非秘密依据 | 当前状态与取证限制 |
|---|---|
| Auth 实际版本与来源 | 已有本次管理面自报 v2.198.0；公开同名 tag 已定向对齐，部署构建身份仍未证明 |
| Auth 会话／刷新策略与 Hook | 六项显示值及 Hook「未配置」的用户回传已收于 [§6.6](#console-session-declaration)，不是运行生效证明；其余 Sessions／Security 值、未来受信任函数与最小权限、生效来源／时间仍缺。不取 Hook secret、完整 URI 凭据、密码、token 或 HMAC key |
| PostgREST 事务／身份／暴露面 | 实际版本、有效 db-tx-end 与偏好覆盖、READ COMMITTED、配置来源／重载状态、具名角色／schema／旧入口权限映射仍缺；不从空目录设置、健康或上游默认推断 |
| DO 与可信运维边界 | 唯一 namespace／稳定对象 binding、初始交接与处置调用者权限、wrapping key 的受控生命周期及旧执行者排除未实现；只需权限／过程依据，不在报告索取 secret 值 |

本次重新发现的连接器工具中，`get_auth_config` **只接受 project_ref，没有字段投影**；固定 [Management OpenAPI](https://github.com/supabase/supabase/blob/d7ead91b9fb4de21a077cc31323fe6e7f34caceb/apps/docs/spec/api_v1_openapi.json)的完整 Auth 配置响应类型包含 SMTP／provider／Hook 等敏感字段，PostgREST 配置 GET 也可能包含 jwt_secret。两者均未调用；不“先读完整响应、再过滤显示”，不以 PATCH 回显、数据库日志、密钥列表或新业务端点探测绕过。此次健康读取是明确批准的另一种管理面操作，**不是配置白名单投影，不能补上述策略／事务值**。

后续只接受经过核实的服务端字段投影，或项目管理员／平台支持在发送前整理的非秘密白名单证据；必须区分控制台／配置声明与真实运行生效依据，不把截图或自填值自动当跨所有实例的证明。**当前尚未建立可执行的安全自动配置取证路径。** 不能为补缺而扩大到全量配置或再消费旧目录许可；也不为健康接口再探其他服务。取得新权限、对应渠道和足够有效性依据之前维持关闭，不要求注册新供应商或以更多相同本地通过数代替。

### 6.4 首次可信交接与不确定故障：必须另行满足的准入

1. **指定身份，不自动收编新登录。** 由受信任控制面核实专用非匿名 subject／指定 native session 及其当前资格，登记新的 generation／递增 epoch。UUID、未验签输入、metadata 或“第一次看到它”都不是资格。当前 custody 只发送 refresh_token，没有 OAuth client 认证；固定 Auth 的 [OAuth session 刷新检查](https://github.com/supabase/auth/blob/387e91f37e00b64b9060352988066bbb685f6e45/internal/tokens/service.go#L298-L314)要求匹配 client。不能任意交接 OAuth-client session，也没有批准／选定真实账号创建与首次登录方式。
2. **明确的一次性可信通道，而非 env 自激活。** 当前[存储初始化](credential-custody/storage.mjs)仍只生成 isolated/version 0，[内部类](credential-custody/custody.mjs)没有交接／重置方法。将来须设计并批准只对指定对象／配置／tuple／版本生效、持久防重复、可撤回且不向普通 runtime 授予重新登记能力的最小交接通道；不建公共 token／通用管理员服务，不把本地 unsafe seed 当产品 API，不直接手改平台 Auth 表或复制凭据到 Git／聊天。通道尚未实施，不能仅打开 enabled 就宣称可用。
3. **初始提升同样不能绕过 pending。** 若首次取得网关能力需要一次外部 refresh，必须先有可持久追踪的交接／pending、op 与基础版本；不能在另一个脚本里盲刷新后把“只有确定结果”的样本塞进 DO，掩盖未知崩溃窗口。跨 Auth／DO／PG 不存在本次已证明的原子提交或 exactly-once，原 §4 要求不变。
4. **停止发布与撤销授权分开确认。** 可信处置先阻断正常发布；若要求已外发旧 bearer 也不能进入候选 RPC，还须可信登记停用／隔离并递增 epoch，确认 COMMIT，再处理旧 native session 与必要的新 tuple／交接。原生撤销未确认就不能称 Auth 撤销完成；登记修改也不证明所有旧入口已排除。任何一侧结果未知都不继续激活，不以旧的 generation／epoch 组合重开旧凭据，不让 runtime 清除原 pending；没有把每次正常刷新改成更换登记 generation／epoch。
5. **恢复不是普通重新登记。** DO／数据库旧快照或失去独立当前性时，仍须独立恢复准入与旧执行者排除证据；新 session、新 key、健康状态或本地 version 递增都不能恢复原已撤权能力。没有恢复真实数据、演练云端故障或扩大既有权限。

### 6.5 交付与下一硬停点

本次仅本说明、[PostgREST 说明](POSTGREST_READ_INTEGRATION.md#hosted-admission-review)的前向澄清及 [PROJECT_STATE](../../PROJECT_STATE.md)三份 Markdown；父提交 `2b1e3ff35b7a09af87cf67f02f1b84330ab9f3ea`，同一固定分支／原 Draft PR #6 独立文档提交与评论交付，不改原正文、不 Ready／合并／部署。只做有限文档／链接／历史保持／diff 与交付状态检查，不产生新的运行测试通过数。G／V／H／D／R 保持各自历史结果，P01–P12／真实 Auth 刷新／托管事务集成／恢复与 CI 均不运行；两次 CI 许可已消费、workflow 维持停用。

已完成的是：明确当前参考版本、原生当前性的具体缺口、事务文档／实现差异、不可越过的配置读取边界及可信交接条件；**不是这些条件的生产实现或验收**。下一硬停点是取得确切且获准的白名单有效配置证据与必要最小权限依据，然后才提出一个真实 Auth／Hook／受限 RPC／内部 DO 的有界合成身份联调方案；没有这些依据，不直接创建主体／Hook／角色／对象／Secret、开启 Data API 或部署。十一操作、独立加密备份／E01/E03/E04/E07、整个 PI-1／PI-2 与真实记忆服务仍未验收。

<a id="console-session-declaration"></a>

### 6.6 用户回传的控制台声明：六项会话设置与 Hook 状态

2026-11-17，用户按前轮专用记忆项目／Authentication → Sessions 的只读指引，回传以下非秘密文本；来源是**用户报告的页面显示值**，不是 Agent 独立读取／核验项目或服务端配置。没有页面快照、完整响应、生效时间或跨实例依据，不擅自补零值／默认值或将 never 解释为服务永久有效。§6.1–6.5 保留前置检查点范围，以下仅更新六项显示声明的已知状态。

| 页面字段 | 用户回传值 | 与现有候选的关系，不是托管验收 |
|---|---|---|
| Access token expiry time | **3600 秒** | 项目显示期限不等于网关 JWT 寿命；仍要求 Hook 收紧实际签名的 exp，custody 只接受 `exp - iat <= 300` |
| Detect and revoke potentially compromised refresh tokens | **开** | 与轮换候选方向不冲突；不证明某类 token 的算法、撤销行为或每次返回新值 |
| Refresh token reuse interval | **10 秒** | 不授予客户端重试权；超时／丢回复／重启仍保留 durable pending，不按窗口盲重试旧 refresh |
| Enforce single session per user | **关** | 不能单靠此声明删去原生当前性判断，也不自动授予任何新 session 网关资格 |
| Time-box user sessions | **never** | 仅记录该项显示；不排除单个 session 的 not_after、撤销或其他资格条件 |
| Inactivity timeout | **never** | 不证明低 AAL 策略、封禁／MFA、token family 或登记资格仍然有效 |

标签、单位及显示机制沿用前轮已核的[固定公开 Studio 表单](https://github.com/supabase/supabase/blob/d7ead91b9fb4de21a077cc31323fe6e7f34caceb/apps/studio/components/interfaces/Auth/SessionsAuthSettingsForm/SessionsAuthSettingsForm.tsx#L134-L155)：19356 bytes，SHA-256 `1b77ae8edcbb231f8cc28394e753348cf5789ad24dab19f442575011fed7f46c`。公开表单含缺值回退，故显示值不自动证明服务端原字段存在或全部实例已采用；这是标签／单位核对，不是目标页面或供应商整版审计。本轮不重复抓取该公开文件，也未运行供应商代码。

**建议保持这六项现值，不修改／Save／升级套餐。** 项目 3600 秒与候选短期网关 token 可以有条件并存，但当前没有真实 Hook 缩期／签名证据；若实际网关 JWT 仍为 3600 秒，现有 [custody 验证](credential-custody/policy.mjs)会拒绝，不放宽 300 秒断言、不拿 refresh 响应的 expires_in 替代验签结果。声明为 never／关也不消除 §6.2 的撤销／资格与末尾检查至 COMMIT 的竞争缺口。

**后续新增回传：Custom Access Token Hook＝「未配置」。** 用户按 Authentication → Hooks 的只读指引报告；这是页面状态声明，不是 Agent 独立读取、服务端 enabled 字段、全部实例状态或数据库中函数是否存在的证明。本轮没有连接器／目标调用，也不取 Hook URI／secret。按此回传，本候选所设计的「由 Hook 根据可信登记赋予后端专用 role／claims 并收紧 JWT exp」签发路径尚未接入；不是用户漏做账号步骤，也不是据此判定普通登录故障。不能改用普通用户 token／service_role，或放宽网关断言绕过。

**先不创建／启用。** 仓库中的 Hook 仍是本地候选，§1 的 fixture 不能粘贴到真实 SQL Editor。Hook 配置会进入项目令牌签发路径，错误实现或权限可能影响正常登录／刷新，不能把「选择一个函数并打开」当成完整部署。后续若进入真实项目，涉及安装经审查的受限角色／函数／登记与权限、配置 Hook；云对象／Secret 交接另属 Cloudflare 操作。这只是未来变更类别，不是可执行联调方案或授权。须先补齐原生当前性、有效事务／最小权限等技术依据，再就具体目标／改动／验证／失败停点取得相应批准；本轮全部不做，不因报告「未配置」就开启功能。

用户只需保留当前设置；不再逐项搜内部参数或判断安全取舍。剩余技术核对由 Agent 负责；确需用户登录控制台的操作应说明项目、页面、具体动作及是否改变配置，不能以所有者身份推断 Agent 获得全量读取／项目写入权限。

<a id="safe-admin-evidence-request"></a>

### 6.7 一次汇总的管理员／平台白名单请求与硬停点

**术语和责任澄清：** 此处「管理员」指能管理项目的人；用户已说明自己就是账户拥有者，不要求再找第三人。「平台」眼下指专用记忆项目所在的 Supabase；Cloudflare 不在本轮操作范围。「白名单」只表示限定需要的非秘密字段，不是控制台中要创建／开启的功能。以下保留为 **Agent 的技术取证参考**，不是让用户自行研究／逐项完成的操作清单，也不要求现在联系官方支持。

不要求用户重复六项、读取浏览器网络响应或执行 SQL。确需平台内部依据且有安全渠道时，才由 Agent 说明准确问题，供拥有者通过已有可信项目渠道转交；不在 Git／聊天附目标 ref／host／组织 ID、账号、用户／session 标识或凭据。Agent 没有代为联系、开工单或取得新读取许可；现有渠道不可用就记录 unavailable，不以升级／付费／新资源补齐。

> 请仅提供只读、非秘密、按字段列出的证据；不得为本请求修改配置、启用 Hook／Data API、创建对象或导出任何用户／session／业务行。请使用已有受控资料或真正的服务端白名单投影；若可用接口只能返回含秘密的完整配置，请不要为本请求先取全量再删字段，逐项答 unknown／not available 并说明渠道限制。
>
> 1. **Auth 有效策略及 Hook：** 核实上述六项当前运行值；补会话低 AAL 允许时长／tags 规则、refresh token 算法／升级比例／allow-reuse 的非秘密有效值。Custom Access Token Hook 仅需 enabled、类型；若为数据库 Hook，只提供 schema／函数名／签名及调用角色／owner／最小 EXECUTE 权限依据。若禁用／不存在就注明，不启用／创建；不提供 Hook secret、完整 URI、JWT／JWKS／签名密钥、token、HMAC key 或其他配置字段。
>
> 2. **PostgREST 有效事务与最小权限元数据：** 实际运行版本、有效 db-tx-end（含是否允许请求覆盖）、候选 RPC 路径的事务隔离级别，以及配置优先来源／加载状态。仅列 Data API 已暴露 schema、相关连接／切换／执行角色名及其 LOGIN／SUPERUSER／BYPASSRLS／INHERIT／CREATEROLE／CREATEDB／REPLICATION flags 与成员关系、候选及旧 get/search 入口的签名／owner／EXECUTE／必要 schema 权限；不含密码／散列／连接串或其他角色字段。不存在就答 absent，不补建，不含数据行。候选要求仍为 commit 且不允许请求覆盖、READ COMMITTED，不从默认值或空目录设置推断达标。
>
> 3. **证据范围和可信度：** 每组注明采集时间、来源、是控制面声明还是实际运行依据、覆盖哪些实例，以及配置变更后加载／重启与一致性的已知情况。只知道声明就明确写 declared-only；没有安全渠道或跨实例依据就写 unknown，不用健康、HTTP 200 或截图代替。

这是 Agent 后续技术核对的参考，不是用户必须完成的操作或已获证据，也不授权再读健康／目录／配置。当前没有已核实且获准的自动有效配置白名单通道，**证据不足就保持关闭**；Hook／原生当前性、实际事务／ACL、可信初始交接／Secret 生命周期和独立恢复准入仍阻塞。仅本说明与 PROJECT_STATE 做文档核对／同一固定分支原 Draft PR 交付；不改代码／SQL／依赖／工作流，不重跑旧 G／V／H／D／R 或运行 P01–P12／CI，无真实登录／刷新、云写入／资源／费用／部署。`LOCAL_SYNTHETIC_ONLY`／`HOSTED_ADMISSION_NOT_ESTABLISHED` 不变。

<a id="native-commit-window-witness"></a>

### 6.8 原生检查至 COMMIT：可重现的负面证据，不是新增准入通过

`9b6aff8` 后继续同一准入目标，先只读核对既有当前性要求、候选 SQL 与夹具，再形成有界计划：**只把「最后一次原生检查之后、RPC COMMIT 之前」的缺口做成可重现反例，不改授权条件或假装修复平台。** G08 原来只覆盖业务锁等待期间发生、能被末尾检查看到的撤销；它不能证明末尾检查之后也与原生变化排序。配置／权限取证即便齐全，也不能独自排除此窗口，不应再把逐项参数收集当成距离放行只差一步。

新增[独立负面 witness](managed-gateway-commit-window.mjs)与[自有一次性 launcher](verify-managed-gateway-commit-window.mjs)，不接入 G／V／P 套件或 CI，不增加安全通过数。只复用固定 PG17.11／pg、原 SQL 与合成 fixture；新建私有目录／SCRAM／Unix socket、TCP 关闭，子进程白名单环境、固定脚本／零参数、90秒外层期限与自有进程组／目录 inode／标记清理。网络 tripwire 不是 OS 沙箱；不接受外部目标／现有库／凭据，没有启动 Auth／PostgREST／HTTP。

实际严格排序（不是 sleep 猜测）：

1. 在新的临时库可信登记合成机器元组，显式 SET LOCAL claims；调用**未修改**的完整候选 read_dispatch／原 search，响应形状有效、两条合成记录与 next_cursor 已返回。两次网关 gate 均已结束，但 RPC 事务尚未 COMMIT；另一连接看不到新游标。
2. 核实 RPC 仍持原登记共享 advisory lock；另一独立事务将**合成 native 投影** active 改为 false 并观察 COMMIT，提交后重新 SELECT 看到 false。登记完整行／epoch 不变，原登记共享锁仍持有，没有给投影加锁触发器。
3. 原 RPC 仍实际 COMMIT 成功，另一连接看见新游标；绑定回到原精确基线，说明不是篡改业务 SQL、绕过 gate 或只看函数自报。
4. 同一 claims 随后再次调用，确实得到 `42501 / MGW_GATEWAY_REJECTED`；没有新游标或登记／绑定变化。这反而表明 gate 有效但只覆盖检查时刻，不能撤销已返回函数之后的提交窗口。

实际执行：

```sh
NODE_OPTIONS= NODE_DISABLE_COMPILE_CACHE=1 node --check services/memory-api/managed-gateway-commit-window.mjs
NODE_OPTIONS= NODE_DISABLE_COMPILE_CACHE=1 node --check services/memory-api/verify-managed-gateway-commit-window.mjs
NODE_OPTIONS= NODE_DISABLE_COMPILE_CACHE=1 node services/memory-api/verify-managed-gateway-commit-window.mjs
```

**结果为有意保留的非零 exit2，不是「安全通过」。** `NATIVE_POSTCHECK_COMMIT_WINDOW_REPRODUCED`，duration_ms=1080.955712；PG170011、TCP空、fsync／sync on、network_denials=0；`strict_native_currentness_through_commit=false`、`hosted_admission=false`。launcher 回报 `counterexample_reproduced=true`、`admission_accepted=false`、`cleanup_confirmed=true`、`timed_out=false`。两项入口拒绝控制另核：launcher 带额外参数、probe 缺专用 runner 标记均 exit1，未启动 PG；这些是入口检查，不计入准入通过。没有修改失败断言、改成绿色退出或重跑旧套件堆分。

**证明范围：** 这是新临时 PG 的真实事务／游标提交与合成投影反例，不是真实 auth.sessions、目标 Auth 写入／配置或已利用的托管漏洞。它证明**现有候选即使对投影也没有提供该排序保证**；不是对所有未来托管方案作不可能性证明。§6.2 原有固定公开源码结论只作关联依据，本轮未重新抓取／执行 Auth，也不把同名版本当目标构建。原登记锁可覆盖自己的登记到 COMMIT，不能据此推出原生撤销、用户／MFA／策略变更都使用它。

**技术决定与下一步：** 不删除末尾 gate、不放宽到「行存在就行」，不把投影换名为 auth.sessions，也不加一个投影锁或额外 SELECT 就宣称闭环。直接补原生行锁仍缺全部资格变更／策略来源／完整锁序与等待影响的证据，不能在真实 Auth 表上试装。保持现有安全要求，先由 Agent 核实是否有覆盖真实原生失效与受控提交的权威排序／协调能力；没有就维持未准入，必要实质取舍另行提出影响／推荐／对应批准。**有效配置与 ACL 是必要条件，不是充分条件；在排除此窗口之前不提出 Hook 开启或真实联调变更。** §6.7 仍仅 Agent 参考，不转派用户搜参数或联系支持。

本轮仅两个独立诊断 MJS、本说明与 PROJECT_STATE 四路径；原 SQL／Hook／RPC／custody／G01–G13／V01–V13／适配器／PI-1.4–1.6／P01–P12／依赖与 lock／原 fixture／launcher／工作流／冻结报告均不改。G／V／H／D／R、P01–P12、真实 Auth／JWT／HTTP／托管事务／恢复／CI 未运行，无新增公开源抓取、连接器或真实项目读取、云写入／资源／费用／部署；六项显示声明与 Hook「未配置」保留。目录／Auth-health／两次CI许可仍已消费；本 witness 不补可信交接／Secret 生命周期、独立当前性／恢复或共享根与独立根 P01 的差异。`LOCAL_SYNTHETIC_ONLY`／`HOSTED_ADMISSION_NOT_ESTABLISHED` 不变。

<a id="native-commit-coordination-review"></a>

### 6.9 原生失效—RPC 提交协调复核：行锁有局部作用，但完整闭环尚未建立

`3198f60` 后按既定低风险委托继续：先只读核分支／Draft、当前约束、官方固定源码中的实际写入与 PostgreSQL 锁语义；再仅把证据、影响和技术决定收于本节及 PROJECT_STATE。**本轮不是原生行锁实现、Auth 集成或另一轮通过数；§6.8 的负面 witness 与有意 exit2 原样保留，未重跑。**

#### 要解决的是哪一个保证

仍须排除§6.8的顺序：影响当前资格的原生撤销先 COMMIT，依赖此前检查的 RPC 后 COMMIT 并发布游标／结果；不能换成「函数检查时有效」或「下一次调用会拒绝」。登记 epoch 的提交排序与原生资格的提交排序是两件事。时间失效、MFA／用户状态与实际策略还须各自有依据；以下定向源码复核**不自动定义所有刷新失败都等于已发 access bearer 被撤销**，也不声称目标逐字运行所读提交。

#### 实际写入与可能的冲突面

Auth 固定参考仍为 `v2.198.0 / 387e91f37e00b64b9060352988066bbb685f6e45`；PG17.11 官方 tag `REL_17_11` 此次解析为 `083ac033419f690758508e08c1736089384bbee8`。后者只给 PostgreSQL 原语依据，不是目标数据库构建或配置证明。

| 资格／失效来源 | 已核公开路径 | 对协调能力的具体判断 |
|---|---|---|
| 我们自己的登记／epoch | 原候选登记触发器与共享事务 advisory lock；§2／§6.8 | 只覆盖采用该锁的自有登记。[PG 说明](https://github.com/postgres/postgres/blob/083ac033419f690758508e08c1736089384bbee8/doc/src/sgml/mvcc.sgml#L1525-L1555)明确 advisory lock 的使用由应用自行遵守；不能让未采用它的 Auth 写入自动等待。原本地证据保留，未重新计数。 |
| 指定 native session 的删除／更新 | [`Logout` API](https://github.com/supabase/auth/blob/387e91f37e00b64b9060352988066bbb685f6e45/internal/api/logout.go#L46-L65)在事务内调用模型；[`Logout/LogoutSession/LogoutAllExceptMe`](https://github.com/supabase/auth/blob/387e91f37e00b64b9060352988066bbb685f6e45/internal/models/sessions.go#L363-L375)直接 DELETE session；AAL 变更另有 UPDATE | **真实冲突行锁是可用的局部原语，不必要求 Auth 主动采用我们的 advisory lock。** 如果 RPC 确实锁住同一行、持有到事务结束，且锁模式冲突，该行 DELETE／UPDATE 就不能先完成；但本候选未实现这件事，更未证明它等于全部原生资格。 |
| 用户封禁 | [`adminUserUpdate`](https://github.com/supabase/auth/blob/387e91f37e00b64b9060352988066bbb685f6e45/internal/api/admin.go#L376-L390)在事务内调用 [`User.Ban`](https://github.com/supabase/auth/blob/387e91f37e00b64b9060352988066bbb685f6e45/internal/models/user.go#L1048-L1064)，只更新用户行的 banned_until；刷新另查 IsBanned | 只锁 session 不能由此获得用户行的保护；不能假定「封禁必然先删除指定 session」。要扩大锁集合，须先核完整依赖、最小权限与锁序，而不是直接授予 Auth 表写权限。 |
| 其他 session／同 tag 策略 | 刷新在 [`SinglePerUser` 分支](https://github.com/supabase/auth/blob/387e91f37e00b64b9060352988066bbb685f6e45/internal/tokens/service.go#L316-L368)读取其他有效 session 并比较刷新时间 | 锁一条旧 session 不等于保护其他行／空集合后的新增；须证明相关集合、并发创建／刷新与策略版本的协调。控制台「off」仍不是目标所有实例有效／不变的策略证明；没有断言目标现在启用该策略。 |
| MFA／可达 AAL 与关联状态 | [`HighestPossibleAAL`](https://github.com/supabase/auth/blob/387e91f37e00b64b9060352988066bbb685f6e45/internal/models/user.go#L730-L740)来自已验证 factors；[`Factor.UpdateStatus/DowngradeSessionsToAAL1`](https://github.com/supabase/auth/blob/387e91f37e00b64b9060352988066bbb685f6e45/internal/models/factor.go#L427-L463)写 factor／AMR／关联 session；[`UnenrollFactor`](https://github.com/supabase/auth/blob/387e91f37e00b64b9060352988066bbb685f6e45/internal/api/mfa.go#L1079-L1114)和 [`adminUserDeleteFactor`](https://github.com/supabase/auth/blob/387e91f37e00b64b9060352988066bbb685f6e45/internal/api/admin.go#L668-L682)在各自事务中删除并降级 | 部分路径也修改指定 session，若同一事务在该行被阻塞，确实可能获得局部排序；不能反过来假定每个影响资格的 factor／集合变化都触碰该行。本轮没有完成所有调用者、关联约束／新增行与锁序的全程序证明，也没有声称已复现 MFA 绕过。 |
| 会话时限与进程策略 | [`CheckValidity`](https://github.com/supabase/auth/blob/387e91f37e00b64b9060352988066bbb685f6e45/internal/models/sessions.go#L215-L239)组合 NotAfter／Timebox／InactivityTimeout／AllowLowAAL；[`confload`](https://github.com/supabase/auth/blob/387e91f37e00b64b9060352988066bbb685f6e45/internal/conf/confload/confload.go#L86-L122)从环境构造配置，[`Loader`](https://github.com/supabase/auth/blob/387e91f37e00b64b9060352988066bbb685f6e45/internal/conf/confload/loader.go#L49-L103)另有启动／重载读取 | SQL 行锁不会停止时钟，也不会自动锁住 Go 进程的配置。目标的加载路径、策略版本／生效范围与真实提交期限均未建立；没有据此宣称目标支持或已经执行热重载。即使数据写入全被锁住，也不能把最后一次时间检查自动升级成直到 COMMIT 的时间保证。 |

另外，旧式 [`RevokeTokenFamily`](https://github.com/supabase/auth/blob/387e91f37e00b64b9060352988066bbb685f6e45/internal/models/refresh_token.go#L86-L109)可只更新 refresh_tokens；**刷新家族状态、native session 存在性与已发 JWT 的当前授权并不互相等价。** 这要求明确语义，而不是读取 refresh token 明文／HMAC key 来猜测资格；本轮没有读取任何真实行或秘密。

#### 为什么几个看似简单的修复还不能采用

1. **不是「所有行锁都没用」，也不是「加一把锁就解决」。** 固定 PG 文档的[行锁语义](https://github.com/postgres/postgres/blob/083ac033419f690758508e08c1736089384bbee8/doc/src/sgml/mvcc.sgml#L1241-L1346)说明 `FOR SHARE` 阻塞同一返回行的 UPDATE／DELETE，锁持有至事务结束；`FOR KEY SHARE` 则允许不改键的 UPDATE，不能只因名字中有 SHARE 就拿它保护 banned_until／AAL 等非键值。它们不自动锁住未返回／新出现的依赖行；实际 Auth schema／外键与 ACL 也还未获准核验。不能将合成投影加锁的绿色结果替代这些依据。
2. **锁会改变真实刷新／撤销的等待面。** Auth 的 [`FindSessionByID`](https://github.com/supabase/auth/blob/387e91f37e00b64b9060352988066bbb685f6e45/internal/models/sessions.go#L275-L304)使用 `FOR UPDATE SKIP LOCKED`。刷新在[事务内遇到 not-found 时进入内部重试](https://github.com/supabase/auth/blob/387e91f37e00b64b9060352988066bbb685f6e45/internal/tokens/service.go#L269-L295)，[耗尽则返回 Conflict](https://github.com/supabase/auth/blob/387e91f37e00b64b9060352988066bbb685f6e45/internal/tokens/service.go#L644-L667)；因此不能称新增锁对刷新零影响，也不能误读为遇锁就永久删除 session。撤销可能被推迟，跨用户的粗锁还会扩大普通登录等待面，完整锁序／死锁受害者／期限须先论证。**这不是 custody 在未知刷新后重试的许可**，没有发出真实请求来测等待。
3. **签发 Hook 不是通用撤销协调器。** 已核 [`configByName`／dispatch](https://github.com/supabase/auth/blob/387e91f37e00b64b9060352988066bbb685f6e45/internal/hooks/v0hooks/manager.go#L46-L67)列出自定义 access token、验证、邮件／短信及用户创建等点；没有从这里取得覆盖登出、封禁、所有因素／策略变化与受控 RPC COMMIT 的通用 fence。既有 token 的 RPC 也不会因再次调用而自动重走签发 Hook。这是所读路径的边界，不是所有托管扩展都不存在的证明；不启用 Hook 来碰运气。
4. **Serializable／多做一次 SELECT 不是提交先后的替身。** 固定 PG 的 [Serializable 文档](https://github.com/postgres/postgres/blob/083ac033419f690758508e08c1736089384bbee8/doc/src/sgml/mvcc.sgml#L620-L637)保证可等价为某个串行执行，并说明[谓词锁不阻塞](https://github.com/postgres/postgres/blob/083ac033419f690758508e08c1736089384bbee8/doc/src/sgml/mvcc.sgml#L694-L706)；[一致性前提](https://github.com/postgres/postgres/blob/083ac033419f690758508e08c1736089384bbee8/doc/src/sgml/mvcc.sgml#L1655-L1675)还涉及所有相关读写。对相互重叠的事务，可串行化不自行要求按实际 COMMIT 时刻排列；不能凭「换隔离级别」就声称§6.8顺序会被禁止。本轮保留 READ COMMITTED 拒绝及末尾 gate，不试改 Auth 隔离或自动重试原业务。
5. **配置／期限证据仍必要，但不是另一个补洞借口。** 300 秒 JWT 上限与 custody 30 秒余量不等于获得了最后检查至数据库 COMMIT 的硬上界；行锁不冻结过期时刻，这是原语边界的推论，**本轮未另跑时间窗口反例**。事务模式、ACL、健康或 HTTP 成功也不能补上述协调缺口。DO 单例／pending 不改变其他 Auth 写入的提交序，不能借此声称跨 DO／Auth／PG 原子性。

#### Agent 的技术决定与下一硬边界

**推荐并已执行的范围内决定：保持原安全要求与关闭状态，不采用不完整的原生行锁补丁，不开启 Hook／真实联调，不继续把收集六项显示值当主要解法。** 本轮已把「可能有用的原语」与「现成可用的完整能力」分开：同一行的冲突锁有正式依据；覆盖全部资格来源、实际配置版本／提交期限、完整锁序、普通登录影响与最小权限的托管协调能力**尚未建立**。这仍不是对所有未来方案的不可能性证明。

若继续研究最小影响路径，应由 Agent 先给出**专用身份的完整资格依赖／写入闭包、每一类失效对应的阻塞或失败规则、锁后重读／新增依赖处理、进程策略与时间边界、可执行验证和故障停点**，并证明无需把普通用户纳入全局 Auth 锁。缺其中任何一类就不进入真实变更；不能先在 Auth 表安装触发器、授予额外权限、锁全表或另建服务再补说明。公开源码定向审读不提供目标数据访问／安装／联调许可，本节不是可直接执行的托管变更方案。

把规则改成「最终检查时有效即可，检查之后发生的原生失效允许本次 RPC 仍提交」，会使§6.8反例成为**允许行为**；这是一项实质安全语义取舍，不是修复，**不推荐、未采纳、未获本轮委托自动授权**。同样，改成只由自有登记负责撤销而忽略 native 当前性，也不是原要求的等价实现。若未来确需改变保证／架构，须另给普通登录与撤销影响、具体推荐、验证及对应批准；不把零散参数问题或支持联系转派用户。当前 Cloudflare HTTPS→官方 Supabase 窄 RPC／权威 PG 与独立加密恢复方向不变。

#### 来源指纹、复核范围与交付

本轮通过 GitHub 固定树／contents 只在内存获取、核对 decoded size、Git blob SHA-1 与 SHA-256，仅读上述相关片段，未保存／执行供应商源码；不是整个 Auth／PG 版本或全部调用链审计。**12 个不同 Auth 文件共 245967 bytes，PG 文档 82106 bytes，合计 13 文件／328073 bytes**；重复提取不重复计数，更不是测试通过数。Auth 表内路径相对于 `internal/`：

| 固定 Auth 文件 | bytes | SHA-256 |
|---|---:|---|
| api/admin.go | 22928 | `d172f492bf020d12727bac2166af4e3f32b9f840f49f0dd23b544616b4392a2f` |
| api/mfa.go | 37632 | `f00cdf9b49077fb87c1d43580baa80c06e168b44fc87b974b58befd502ee107b` |
| api/logout.go | 1691 | `de117309d7e81c12cc4ee8152060bc3b5e8d8279e7f3dd6faa6b72fd8c4c3c76` |
| models/sessions.go | 14030 | `955c8cc20bd534973a6b5dcce9bffa06886fc931331a199755bf9cad43f51ab0` |
| models/user.go | 38985 | `adf6685fc2cb6f1bf849fc89fe2f926a37711d097163b36ac2c44747e292158a` |
| models/factor.go | 15121 | `02568f625f3b00b80fe59a353a9e8f425f58f906fed1c8fb4a31f0c3c2a05624` |
| models/refresh_token.go | 5908 | `d9618f9b927c45262159a24b00f4266a950f0e32fc90ca98a100b6b301d47cf2` |
| tokens/service.go | 38240 | `03f7185ad7055dee171b03aac2076203635409fcc314dc987f880626aefcd8e9` |
| hooks/v0hooks/manager.go | 5428 | `6f958ea1038bf44f469d6b47ea0b511b2d12f973c268683ada78b4f2555b6cc3` |
| conf/configuration.go | 55430 | `1b309af54de1048e409c17baacf3bb36df5af46a1daec062bdfb75ab7bbddfc7` |
| conf/confload/confload.go | 3653 | `68df6cdd11ccdcfc948d5d7c6e568e55086ef335d848c368a18566627b75fa01` |
| conf/confload/loader.go | 6921 | `e29b21df03bb98368a4012f663c9ce087128e3e01a7384678db614bbf853d3eb` |

PG `doc/src/sgml/mvcc.sgml`：Git blob `380d0c9e8051ed123fd196d464d310dcb72d9c62`，SHA-256 `b0dafb2a3fd2d9204deb075ed2cb2d74b6496523bb5d4867a2f4a3d9758a6314`。首个只读提取脚本因 `Row-level`／`Row-Level` 标题大小写不匹配而 exit1；改按已核章节行号取出所需文本，不改源文，不计作运行安全测试或通过数。

本轮仅本说明与 PROJECT_STATE 两个 Markdown；做新增内容／指纹表合计、链接、历史字节保持、凭据形状、diff 与 Draft 交付核验。**零新增运行安全通过数**；原 SQL／Hook／RPC／custody／fixture／G／V／H／D／R／P01–P12／独立 witness 与 launcher／依赖 lock／工作流／冻结报告不改不跑。没有连接器或真实项目访问，未读取真实配置值／用户 session／业务或记忆／凭据／JWT／JWKS／key／Secrets／日志／账单；没有真实 Auth／PostgREST／HTTP／登录／刷新请求、云资源／binding／账号／部署／费用／支持工单／CI。两次 CI、目录和 Auth-health 的许可仍已消费；workflow424704588 保持停用，六项显示声明及 Hook「未配置」原样保留。可信交接／处置／Secret 生命周期、独立当前性／恢复、实际事务／ACL 和共享根与独立根 P01 的差异仍未解决。固定分支以 `3198f60aa0afc7943944fe86d6f85592fdac41c9` 为父，独立文档提交／推送并评论原 Draft PR #6，保留原正文，不 Ready／合并。`LOCAL_SYNTHETIC_ONLY`／`HOSTED_ADMISSION_NOT_ESTABLISHED` 不变。

<a id="commit-deadline-decision-boundary"></a>

### 6.10 事务超时不是持久提交截止线：当前实现停点与一次保证范围决定

`e253507` 后继续同一目标，本轮有界 Plan 不再扩展逐项参数清单：先只读核官方 PG 提交源码与 PostgREST 事务／响应边界，判断「短事务／超时／延迟触发器」能否补上§6.9剩余的时间保证；再仅将证据和可决定的路线写入本说明与 PROJECT_STATE。没有实现新锁、安装 Auth／扩展或做云端试验。

**新增结论：不能以 `transaction_timeout` 承诺一定在令牌／native 时限之前完成持久 COMMIT。** 所核 PG17.11 在真正记录提交前就屏蔽取消／终止中断，并关闭事务超时；此前即使把所有相关数据行锁全，仍没有从这些原语获得时间截止线。因此当前候选不具备可直接落地、满足原保证的完整修复方案；不再以另一轮不完整锁／超时补丁冒充推进。这个结论针对以下固定参考与已证能力，**不是目标运行行为实测，也不是所有未来托管机制的不可能性证明**。

#### 固定源码给出的严格先后顺序

PG 固定 `083ac033419f690758508e08c1736089384bbee8`（官方 REL_17_11），PostgREST 固定 `6fafa601d13b15f9875e3a70e733ddd6f38f633e`（14.18 公开参考）；均不作为目标构建／有效配置证明。

| 顺序／边界 | 已读源码 | 不能据此许诺的内容 |
|---|---|---|
| 用户定义的延迟触发器先运行 | [`CommitTransaction` 2210–2241](https://github.com/postgres/postgres/blob/083ac033419f690758508e08c1736089384bbee8/src/backend/access/transam/xact.c#L2210-L2241)：循环执行 AfterTriggerFireDeferred／PreCommit_Portals，然后进入其余提交处理 | 延迟触发器不是持久提交之后仍可回滚的检查点。把末尾 gate 挪到 deferred trigger 也仍有后续提交过程，不能自动得到直到持久 COMMIT 的期限保证；本轮未添加这种触发器。 |
| 之后屏蔽中断、关闭事务计时器 | [`xact.c` 2301–2325](https://github.com/postgres/postgres/blob/083ac033419f690758508e08c1736089384bbee8/src/backend/access/transam/xact.c#L2301-L2325)：HOLD_INTERRUPTS → TRANS_COMMIT → disable_timeout(TRANSACTION_TIMEOUT,false) → RecordTransactionCommit | 事务超时不是覆盖整个持久提交过程的硬截止线。[ProcessInterrupts](https://github.com/postgres/postgres/blob/083ac033419f690758508e08c1736089384bbee8/src/backend/tcop/postgres.c#L3271-L3276)在 holdoff／critical section 非零时直接返回；不能以外部 cancel 请求等同于成功阻止 COMMIT。 |
| 再记录／刷 WAL、标记已提交 | [`RecordTransactionCommit` 1425–1437](https://github.com/postgres/postgres/blob/083ac033419f690758508e08c1736089384bbee8/src/backend/access/transam/xact.c#L1425-L1437)写提交记录；[1487–1497](https://github.com/postgres/postgres/blob/083ac033419f690758508e08c1736089384bbee8/src/backend/access/transam/xact.c#L1487-L1497)的同步分支 XLogFlush 后标记事务树；[1536–1546](https://github.com/postgres/postgres/blob/083ac033419f690758508e08c1736089384bbee8/src/backend/access/transam/xact.c#L1536-L1546)还可能等待同步复制 | 此阶段没有本候选已证明的有限耗时上界；时钟仍会前进。不能由 300 秒 token 上限、30 秒 custody 余量或一次快速本地运行，推出期间绝不会越过失效时刻。也没有断言目标配置了同步复制。 |
| 提交后的错误不能撤回事务 | [`xact.c` 2344–2368](https://github.com/postgres/postgres/blob/083ac033419f690758508e08c1736089384bbee8/src/backend/access/transam/xact.c#L2344-L2368)明确：RecordTransactionCommit 后的 post-commit cleanup 出错已经太晚，不能 abort；锁稍后释放 | 客户端断开／Worker 超时／提交后拒绝回包，不证明数据库已回滚。隐藏响应至多是不向当前调用者发布，不能倒退已提交游标／状态；凭据刷新／发布结果未知时仍按原 pending／隔离规则处置，不能据超时允许旧凭据回退。 |

官方[超时配置文档](https://github.com/postgres/postgres/blob/083ac033419f690758508e08c1736089384bbee8/doc/src/sgml/config.sgml#L9457-L9564)也须按对象区分：statement_timeout 针对语句／协议消息范围，lock_timeout 只针对每次取锁等待，transaction_timeout 针对事务时长；**它们不是可互换的持久提交截止证明**。这里核了实际提交实现，不因文档一句「terminate」就扩大保证。没有修改任何超时、fsync／synchronous_commit，也没有借异步提交逃避持久性要求。

PostgREST 的 [`MainTx`](https://github.com/PostgREST/postgrest/blob/6fafa601d13b15f9875e3a70e733ddd6f38f633e/src/PostgREST/MainTx.hs#L96-L110)先在事务 handler 内设置变量、运行 pre-request，再执行主操作；[RPC 分支](https://github.com/PostgREST/postgrest/blob/6fafa601d13b15f9875e3a70e733ddd6f38f633e/src/PostgREST/MainTx.hs#L172-L180)取得 SQL 结果后还在该事务内。其 [`App`](https://github.com/PostgREST/postgrest/blob/6fafa601d13b15f9875e3a70e733ddd6f38f633e/src/PostgREST/App.hs#L181-L206)把 handler 交给事务 session／连接池，再构造 HTTP 响应；[`PreQuery`](https://github.com/PostgREST/postgrest/blob/6fafa601d13b15f9875e3a70e733ddd6f38f633e/src/PostgREST/Query/PreQuery.hs#L36-L64)构造的是事务变量与前置查询，不是把我们的函数搬到持久提交之后的可回滚授权点。仅这些路径没有提供本候选所需的截止能力；本轮未审计 Hasql 全部内部实现，**不据此证明目标实际 commit 模式，也不把 HTTP 成功升级为提交证据**。

#### 已收口的技术决定，不自动改安全契约

原问题有两个独立门槛：**数据失效的完整排序闭包**（§6.9仍缺）和**时间资格直到持久提交的保证**（本节说明标准超时不能充当证明）。只解决其中之一也不能放行。Agent 默认继续保留原保证、暂停此候选的真实接入；不扩大已消费的目录／Auth-health／CI许可来验证一个尚无完整依据的补丁，不让用户继续找零散参数或联系支持。

现在需要决定的是保证范围，而不是数据库参数。可选路线及影响如下；**未明确选择时执行 A，不把「继续」当作同意 B**：

| 路线 | 实际含义／普通登录影响 | 验证与停止条件 |
|---|---|---|
| **A：保留原保证、暂停该托管候选（推荐／默认）** | 不接受撤销或到期后在途 RPC 仍可提交这一行为；不启用 Hook、不改普通登录、不部署，不再试装不完整锁／超时方案。保留现有本地实现、反例与审查证据。 | 只有出现覆盖全部资格写入、进程策略与提交期限的新权威协调机制，形成完整可验证方案后，才重开实现评审。当前没有这样的已证机制；暂停此候选不等于批准跳阶段、换供应商或付费。 |
| **B：明确批准另一种保证的本地设计／合成验证** | 仅对网关服务凭据的 native／时间资格，允许「最后一次网关检查通过的在途 RPC，在随后登出／封禁／过期后仍可能提交」。不能称其直到持久 COMMIT 都有效，**不承诺固定 30 秒或其他已证完成上界**。自有登记 epoch 的锁至 COMMIT、原业务身份／权限、300 秒上限、custody 不确定隔离等要求不放宽。只做本地工作，普通登录和真实项目完全不动。 | 新语义必须单独命名／报告；验证失效早于最后检查时拒绝、业务等待中的失效不绕过末尾 gate，并明确验证／标注检查后失效仍可能提交的允许窗口。原§6.8 witness及exit2不改成通过，P01／原契约不改；不能由新语义的通过数追认原保证、native真实集成或托管准入。若不能保持这些边界或需新数据／资源则停止、另行决定。 |

B 是**真实安全语义放宽的候选研究许可，不是一次上线批准**；当前未选择、未实施，也不保证它能解决其他 native 资格、可信交接、实际权限／事务与独立恢复阻塞。A 保留原安全要求但暂停该候选的可用服务推进，这是本次推荐所明确接受的进度影响。没有增加第三方、平行服务、key／secret 读取或通用管理员入口；产品与既定 Cloudflare→官方 Supabase 窄 RPC／权威 PG 方向不变。后续不以反复追加相同「仍未准入」说明代替上述实质决定。

#### 本轮来源与准确验证范围

只在内存获取以下**7 个不同公开文件／912791 bytes**，核固定树条目、decoded size、Git blob SHA-1 与 SHA-256，仅读所需片段，无保存／编译／执行供应商代码。PG 路径相对于其仓库，PostgREST 路径亦然；没有读取目标配置。重复提取被工具截断的片段不重复计数。

| 来源／固定文件 | bytes | SHA-256 |
|---|---:|---|
| PG src/backend/access/transam/xact.c | 187259 | `0b5feef266271e810f6a716169761ad2fc28e27d1b319c721e6a933f1cfd5649` |
| PG src/backend/tcop/postgres.c | 146926 | `79f40b23cf42bedbe664480a93cdba06f5824d1a4f8f607ca082386951d0b4be` |
| PG doc/src/sgml/config.sgml | 547553 | `19dd4f7a4ef62d902947c778333dbad8f8c6f60f94af1893b0d72816c7046c9f` |
| PostgREST src/PostgREST/App.hs | 11702 | `69e85b6a02f06fdf95c3a196424be609804c5e78e191e5d6970b206602ea643b` |
| PostgREST src/PostgREST/MainTx.hs | 12835 | `c744801e644730fd76a329296f008d469c8728fc6499b7f542cbe2c5f4376a28` |
| PostgREST src/PostgREST/Query/PreQuery.hs | 3407 | `121c07d7219b352ceac971fbd76f19b23c3bd900d9f67dcc7f76e74225cb5e33` |
| PostgREST src/PostgREST/Query.hs | 3109 | `15704c7698960493885f82ad49fe0c5b6033e676ca487da0fb572f13e92293c4` |

本轮仅本说明与 PROJECT_STATE 两个 Markdown，执行新增内容／表合计／链接／历史字节保持／凭据形状／diff 与交付核验，**零新增运行安全通过数**；没有重跑任何 G／V／H／D／R／P01–P12／时间或提交窗口实验。原 SQL／Hook／RPC／custody／适配器／PI-1.4–1.6／fixture／独立 witness 与 launcher／依赖 lock／工作流／冻结报告均不改。没有连接器或真实项目访问、真实配置值／用户session／业务或记忆／凭据／JWT／JWKS／key／Secrets／日志／账单读取，没有真实 Auth／PostgREST／HTTP／登录／刷新请求、云资源／binding／账号／支持联系／工单／费用／部署／CI。六项显示声明与 Hook「未配置」不动；目录／Auth-health／两次CI许可仍已消费，workflow424704588继续停用。父提交 `e2535075318a81bd9ce4f352a520043c3e8bd221`，同一固定分支独立文档提交／推送、原Draft PR #6评论交付，原正文保留，不Ready／合并。`LOCAL_SYNTHETIC_ONLY`／`HOSTED_ADMISSION_NOT_ESTABLISHED`不变；路线B仍须明确决定。

<a id="checkpoint-study-approved"></a>

### 6.11 用户已明确选择 B：单独命名的本地最终检查语义研究

§6.10记录的是提出选项时的状态；之后用户明确选择 **`gateway_commit_guarantee_decision=approve_checkpoint_local_design`**，批准 B 的另一种保证之本地设计／合成验证，未批准真实接入或放宽登记／原业务权限。本轮据此形成[独立研究契约与六时序观察](MANAGED_GATEWAY_CHECKPOINT_STUDY.md)，标签 **`managed-native-final-check.v1-local-study`**；它不是新的可部署 RPC／JWT profile，也不把原严格 profile 改名放行。

新增独立 probe／专用 launcher，仅复用未修改的本地候选SQL和新临时PG。CP1入口前native投影失效、CP2业务等待中投影失效、CP4业务等待中合成claims到期均拒绝／回滚，无新游标；CP3末尾检查后投影撤销先COMMIT、CP5末尾检查后claims先到期，原RPC随后仍COMMIT且游标可见，按B明确标为**允许在途窗口而非严格修复**，相同claims下次均拒绝。CP6仍观察登记writer被RPC共享锁阻塞至RPC提交，writer之后才COMMIT撤销／epoch+1，旧claims拒绝。完整绑定基线[4,0,0]不变，最终精确3个已提交游标；每条观察均新元组／严格递增epoch，不复活旧元组。

两个node --check通过；完整研究仅一次，**exit0／9242.92733ms／local_study_completed=true／admission_accepted=false／strict_candidate_repaired=false／cleanup_confirmed=true／timed_out=false**。PG170011／TCP空／fsync与sync on／network_denials0，无stderr。两项额外参数／缺runner标记入口控制各预期exit1、未进入PG启动路径；不计准入通过数。研究exit0不是把原witness的exit2变绿：原两脚本逐字保留且未重跑，输出仍明确strict_native_currentness_through_commit=false／claims_currentness_through_commit=false／duration_bound_proven=false／hosted_admission=false／real_native_eligibility=false。

本轮只两新MJS、独立研究说明、本说明与PROJECT_STATE五路径；原SQL／Hook／RPC／custody／fixture／原launcher／适配器／PI-1.4–1.6／依赖lock／工作流／冻结报告均不改；本研究加载原SQL并执行原RPC，不执行Hook／custody，不改或重跑原G／V／H／D／R／P01–P12套件，无新增公开源／真实项目／Auth／JWT／PostgREST／HTTP／恢复／CI、云资源／费用／部署。B只完成局部设计与合成观察，真实native事实／有效策略／ACL、可信交接与独立恢复等仍缺；下一在B范围内设计最终检查所需的最小权威输入与缺依据拒绝，不再试图把原生行锁包装成直到持久COMMIT保证。父提交`78672e33ace3f797bca56e3b92587aab3f9a93c0`，固定分支／原Draft PR6独立交付、正文保留；**`LOCAL_SYNTHETIC_ONLY`／`HOSTED_ADMISSION_NOT_ESTABLISHED`不变，Hook及真实接入仍不启用。**

<a id="native-evidence-obligations"></a>

### 6.12 B 的必要依据矩阵与合成清单检查：缺失／无法确认不放行

用户进一步要求普通技术判断由Agent负责，无必须决策事项不用停下。本轮在B本地研究／既有低风险持续委托内形成[必要依据与默认拒绝规则](MANAGED_GATEWAY_NATIVE_EVIDENCE.md)，研究标签`managed-native-evidence.v1-local-study`。复用§6.2／6.9已有固定源码结论，零新增公开抓取；列11项已知必要义务、user／session／factors／peer_sessions／policy／revocation六类来源及最少敏感面，不声称已证明最小／穷尽全部native语义，不复制Auth失效公式。

新增纯合成清单检查器与14组定向测试：显式无效、缺失／unknown、错元组／请求／阶段／业务等待后的检查点／快照／策略版本均不得满足清单；不适用须显式策略依据，不能拿控制台never／off或claims／health替代。全部正面假设也只返回synthetic_requirements_satisfied，source_authority_established／reference_coverage_complete／authorization_granted／real_native_eligibility／hosted_admission／operational_profile_added／strict_currentness_through_commit／duration_bound_proven恒false。同标签可重放的局限在N12显式保留，matching labels≠真实性／新鲜性，不能接线为runtime授权器；真实观察与判定的检查点关系、数据／进程策略关联仍未建立，不把较早快照冒称最后检查通过。

两项node --check通过；新纯Node套件仅一次，**N01–N14：14 pass／0 fail／cancelled／skipped／todo，exit0／218.121864ms／Node22.22.3／无stderr**。只改两新MJS、独立说明、本候选／PROJECT_STATE五路径；原SQL／Hook／RPC／custody／原strict witness及exit2／原B时序研究／适配器／依赖lock／工作流／冻结报告不改不跑，无安装／PG／Auth／JWT／PostgREST／HTTP／恢复／CI／目标访问／资源／费用／部署，不累加旧通过数。下一需现有官方组件内窄化权威来源及关联依据，先公开／本地设计，不靠堆更多合成清单替代；若进入新访问／资源／保证边界再集中决策。父提交`dbb7eb2045d270720ddd4d2578bbf35a4c5445f9`，固定分支／原Draft PR6独立交付、正文保留；**`LOCAL_SYNTHETIC_ONLY`／`HOSTED_ADMISSION_NOT_ESTABLISHED`不变，Hook保持未配置、真实接入关闭。**

<a id="native-user-route-source-review"></a>

### 6.13 官方用户读取路径不足以替代完整的最后native检查

§6.12后继续公开／本地分析，[固定Auth路由与认证链审查](MANAGED_GATEWAY_NATIVE_EVIDENCE.md#native-source-review)给出具体来源与不采用捷径的技术决定。GET /user使用requireAuthenticationAllowOAuthClient；authenticateBearerToken确有JWT解析验签、用户／有session_id时的会话行读取及IsBanned检查，并非只在客户端解码。但参考GET明确允许OAuth-client，UserGet核audience后返回user，所追链没有建立完整CheckValidity／MFA／single-session义务或本候选所需的策略／最终检查回执，不能用200成功推断全资格。middleware中带CheckValidity的是管理端requireAdminCredentials，不是GET路径；不为借用它改用service_role或管理权限，也不宣称参考GET已发生真实绕过。

Agent决定不实现“RPC前／后调用getUser即可补native gate”：前查仍早于业务锁等待，后查不能撤回已可能COMMIT的游标；完整权威来源和真实最终检查对应仍缺，不把较早快照当最后检查通过。本轮核4个不同官方公开文件53295bytes／size与Git blob SHA-1／SHA-256，原model／token-service／配置／Hook／PG／PostgREST源不重抓。首次按middleware找定义得0条函数体、恢复提取selected>0断言exit1；定位auth.go后补取实际链，失败及范围调整在独立说明保留，不计运行安全通过。

本轮只追加三Markdown／零运行测试，不改不跑原SQL／Hook／RPC／custody／原strict witness及exit2／B时序／native合成模型与14组／旧套件／适配器／依赖lock／工作流／冻结报告。无真实getUser／JWT／Auth／PG／PostgREST／HTTP／恢复／CI、连接器／目标／配置／用户session／业务或记忆／凭据／Secrets／日志／账单读取，亦无资源／账号／Hook／支持工单／费用／部署；无需用户现在找参数、提供token或操作控制台。父提交`edbfe75b18a478f04a2a843bfb930bbc28270b3d`，固定分支／原Draft PR6独立交付、正文保留；权威窄通道与有效策略关联仍需具体方案，**`LOCAL_SYNTHETIC_ONLY`／`HOSTED_ADMISSION_NOT_ESTABLISHED`不变，不启用Hook／真实联调。**

<a id="native-capability-question-boundary"></a>

### 6.14 当前窄化来源仍缺：收口公开Settings／工具目录，准备一次非秘密能力询问

[来源收口与新决定边界](MANAGED_GATEWAY_NATIVE_EVIDENCE.md#native-capability-gap)核了同一Auth参考中新3593bytes的settings.go，size／Git blob SHA-1／SHA-256完整；其公开响应不含完整会话策略／运行版本／指定native资格回执。另一次list_connector_tools(supabase)仅发现schema、enabled，get_auth_config仍只有project_ref且无fields／select；未调用任何项目工具或Settings端点，不重读旧公开源码、不再增加同类模拟。以上是已核路径不足，不是所有托管能力不可能的证明；B不自动补权威通道，真实接入仍关闭，不写假就绪适配器、不取全量配置／token或增加管理权限。

已准备[一次通用公开能力询问草稿](MANAGED_GATEWAY_CAPABILITY_QUESTION.md)，状态DRAFT_NOT_SENT。公开只读元信息／分类已核supabase/supabase Discussions → Questions可用；问题不含本仓库、目标项目／用户资料／配置实值／凭据，不是漏洞指控或付费支持请求。会通过用户已连接GitHub账号发布且账号身份可见，故须单独明确同意至多一个新讨论及回读；本地持续委托不等于对外沟通许可，不批准／跳过就不发，也不自动跟帖、项目操作或续用旧读取／CI权限。

本轮仅四Markdown／运行测试0，无项目读取／登录／刷新／Auth／JWT／PG／PostgREST／HTTP／恢复／CI、资源／费用／部署，不改或重跑原SQL／Hook／RPC／custody／strict witness与exit2／B研究／native模型与14组／旧套件／适配器／依赖／工作流／冻结报告。公开查重首个search HTTP422经显式is:issue／is:pull-request纠正，旧固定issue-template目录HTTP404未重试，错误在说明保留，不把搜索结果当能力缺失证明。父提交`f7ce9949211b8b41f4aadcab6894b8200bcbf469`，固定分支／原Draft PR6独立交付、正文保留；**`LOCAL_SYNTHETIC_ONLY`／`HOSTED_ADMISSION_NOT_ESTABLISHED`不变；下一只集中询问一次新的公开发帖许可，不把技术参数交给用户猜。**

**后续发布结果（独立于上述d05d05d草稿状态）：** 用户已明确批准一次原题文公开讨论及回读；唯一一次createDiscussion被`Resource not accessible by integration`拒绝／gh exit1，未返回讨论ID／URL，**发布成功未证实，不能说已经发出或正在等待平台回复**。发送前已持久记意图；一次最多10条近期公开元信息未见同标题，不作不存在证明，未知结果不重试／换渠道／跟帖／自动轮询。详见[native§8.4](MANAGED_GATEWAY_NATIVE_EVIDENCE.md#native-capability-gap)与[原题文／单次失败记录](MANAGED_GATEWAY_CAPABILITY_QUESTION.md#capability-question-dispatch-record)。当前是Arena GitHub集成发帖权限边界，不是目标项目／托管能力结论；要恢复代发须先处理连接／授权并确认原帖，重连不保证第三方仓库权限，不索取token或让用户判断技术参数。该后续四文档限定验证、运行测试0，未动任何真实项目／连接器／配置／凭据／资源／费用／部署／CI；原安全门槛与`LOCAL_SYNTHETIC_ONLY`／`HOSTED_ADMISSION_NOT_ESTABLISHED`不变。

<a id="custody-completed-set-postcondition"></a>

### 6.15 合并后独立本地修复：凭据完成写入须核实际整行／完整密文

前置PR6已按用户明确要求合并，`d9e86795448bd8e58a1a87043acf71703ef8dd9a`是新固定分支`arena/07d7ea5f-alaxee-personal-intelligence`的基线，不再向已合并PR6交付新实现。沿既有低风险委托继续[凭据完成后置条件](credential-custody/README.md#completion-stored-set-check)，发现原transactionSync只保护UPDATE／RETURNING version断言；若实际AFTER UPDATE成功改写nonce／envelope而保留元数据，旧代码仍会发新JWT，但持久整套新集不能解封，重启才隔离。

新增V14／V15在官方本地workerd／真实SQLite独立复现nonce／envelope故障：先13pass／2fail／exit1／25174.178965ms，精确失败与发布／重启隔离诊断保留。只在原同步完成事务内，RETURNING之后另读基行并精确核slot／schema／state／version／binding／exp／nonce／envelope／op／reason；不符同步抛错，完整回滚原pending／op／基础version和旧加密集，不发布新JWT／不回退旧access／不重试refresh。原19714bytes／V01–V13不改，最终15pass／0fail／exit0／25779.60188ms，红绿各一次、各29次合成refresh、cleanup_confirmed=true、timed_out=false、网络拒绝／意外出站／残存runtime均0；不是托管通过数或真实Auth结果。

仅custody实现／追加测试／README、本节和PROJECT_STATE五路径；新checkout只按原lock禁scripts／audit／fund恢复依赖34包，不升级或改lock。原policy／schema／fixture／launcher、SQL／Hook／RPC／适配器、strict witness及exit2／B／native模型／PI-1.4–1.6／其他套件／工作流／冻结报告不动不跑，无项目／连接器／真实凭据／配置／数据／资源／费用／部署／CI或问询重试。读基行只补局部逻辑后置条件，不证明物理复制／全损坏／恶意宿主防护、native当前性或独立恢复；原sync、300秒／client_id、pending-before-refresh、登记epoch与B窗口全部保留，**`LOCAL_SYNTHETIC_ONLY`／`HOSTED_ADMISSION_NOT_ESTABLISHED`不变。** 当前分支独立提交并开新Draft PR→main，不Ready／合并；原缺权威native／有效策略／最后检查依据等准入停点不变。

<a id="custody-pending-set-postcondition"></a>

### 6.16 刷新发出前：pending事务也必须保留并核对原整套密文

前置§6.15已由`522e8628d94e40c3733817268d47da16c6e180e4`交付至[Draft PR7](https://github.com/alaxeecc/Alaxee-Personal-Intelligence/pull/7)。继续同一准入目标内低风险审查发现，刷新前pending UPDATE虽核RETURNING version／op并等sync，之后仍只比元数据，可能在原nonce／envelope被成功AFTER UPDATE改写后照样发出合成refresh；完成写入保护不覆盖这一更早边界。此次仅补[刷新前基行完整后置条件](credential-custody/README.md#pending-stored-set-check)，不是扩展真实权限或native依据。

V16／V17独立注入pending nonce／envelope故障，原V01–V15前23150bytes逐字不变。红轮一次**15pass／2fail／exit1／27627.317315ms**，明确观察一次刷新已发出时完整基行损坏、合成503后同一坏pending跨真正runtime重建保留，再显式fail；没有发布JWT，也不证明服务实际轮换或真实项目损坏。只用transactionSync包原pending UPDATE／完整RETURNING断言，再SELECT实际唯一行并精确核十字段，尤其旧nonce／envelope；不符同步抛错回滚，原错误处理再隔离完整旧集，刷新发出数必须0。与外部请求后结果未知仍保持pending的路径严格区分，不清理后者／不回退／不重试。

绿轮一次**V01–V17：17pass／0fail／cancelled／skipped／todo，exit0／29406.91114ms**，两项语法检查通过；新两项都要求完整旧集／基础版本／binding／期限保留及隔离跨重建、无凭据发布／refresh。红轮各案例1次合成调用，整轮31；绿轮新增案例0，整轮29；两轮cleanup_confirmed=true、timed_out=false，network_denials／unexpected_outbound／open_runtimes均0，不累计轮次／其他suite。复用已装固定依赖，无安装／升级／lock变更，完成事务与其§6.15保护逐字不动，文档交付不再跑runtime。

仅custody实现／追加52行测试／README、本节／PROJECT_STATE五路径，当前固定分支以522e862为父独立提交／推送，在原Draft PR7追加可回读评论并保留正文，不Ready／合并／部署。policy／schema／fixture／driver／launcher、SQL／Hook／RPC／适配器／strict exit2／B／native模型／PI-1.4–1.6／依赖lock／工作流／冻结报告不动；G／H／D／R／N／P01–P12／恢复／CI不跑，无新公开抓取、真实项目／连接器／配置／数据／凭据／资源／费用或问询重试。此为指定本地故障的逻辑事务保护，不是物理复制／所有损坏／恶意宿主或独立反回滚／恢复证明；原sync、≤300秒／30秒余量／client_id、登记generation／epoch锁与B窗口不变，缺完整native／有效策略／真实最后检查来源等阻塞不变，**`LOCAL_SYNTHETIC_ONLY`／`HOSTED_ADMISSION_NOT_ESTABLISHED`不变。**

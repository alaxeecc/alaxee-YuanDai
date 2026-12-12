# Memory API：受限读取 RPC 后端边界

memory-api 逐轮开发记录见各自说明文件（均含完整结果、变异检出数与限制）：

- 只读叠加层（recall／纠正／喜好／玩笑／时机／语气，均只读、默认关闭）：[RPC_LOCAL_RECALL.md](RPC_LOCAL_RECALL.md)、[RPC_LOCAL_CORRECTION.md](RPC_LOCAL_CORRECTION.md)、[RPC_LOCAL_PREFER.md](RPC_LOCAL_PREFER.md)、[RPC_LOCAL_BANTER.md](RPC_LOCAL_BANTER.md)、[RPC_LOCAL_TIMELY.md](RPC_LOCAL_TIMELY.md)、[RPC_LOCAL_MEANING.md](RPC_LOCAL_MEANING.md)、[RPC_LOCAL_MOMENT.md](RPC_LOCAL_MOMENT.md)、[RPC_LOCAL_TENSION.md](RPC_LOCAL_TENSION.md)、[RPC_LOCAL_HUSH.md](RPC_LOCAL_HUSH.md)、[RPC_LOCAL_DISLIKE.md](RPC_LOCAL_DISLIKE.md)、[RPC_LOCAL_GUESS.md](RPC_LOCAL_GUESS.md)、[RPC_LOCAL_TONE.md](RPC_LOCAL_TONE.md)、[RPC_LOCAL_FEEDBACK.md](RPC_LOCAL_FEEDBACK.md)、[RPC_LOCAL_KEEP.md](RPC_LOCAL_KEEP.md)、[RPC_LOCAL_REVIEW.md](RPC_LOCAL_REVIEW.md)
- 本地 HTTP 宿主 / 分块 / 1 MiB 兼容：[RPC_HTTP_HOST.md](RPC_HTTP_HOST.md)、[RPC_REQUEST_STREAM.md](RPC_REQUEST_STREAM.md)
- 本地写链路：[RPC_LOCAL_WRITE.md](RPC_LOCAL_WRITE.md)
- SQL 合成切片：[SQL_READ_BACKEND.md](SQL_READ_BACKEND.md)
- 托管准入复核 / 网关候选 / 凭据保管：[POSTGREST_READ_INTEGRATION.md](POSTGREST_READ_INTEGRATION.md)、[MANAGED_GATEWAY_CANDIDATE.md](MANAGED_GATEWAY_CANDIDATE.md)、[credential-custody](credential-custody/README.md)
- registry 本地接线：[REGISTRY_CONTROL_ENTRY_LOCAL.md](REGISTRY_CONTROL_ENTRY_LOCAL.md)、[REGISTRY_CONTROL_DATABASE_LOCAL.md](REGISTRY_CONTROL_DATABASE_LOCAL.md)、[REGISTRY_CONTROL_JOURNAL_LOCAL.md](REGISTRY_CONTROL_JOURNAL_LOCAL.md)、[REGISTRY_CONTROL_ADMISSION.md](REGISTRY_CONTROL_ADMISSION.md)、[REGISTRY_BOOTSTRAP_LOCAL.md](REGISTRY_BOOTSTRAP_LOCAL.md)、[REGISTRY_STOP_LOCAL.md](REGISTRY_STOP_LOCAL.md)、[REGISTRY_STOP_INTENT_LOCAL.md](REGISTRY_STOP_INTENT_LOCAL.md)、[REGISTRY_STOP_SETTLEMENT_LOCAL.md](REGISTRY_STOP_SETTLEMENT_LOCAL.md)

> 完整历史由 git 保留；本 README 只保留当前架构、准入边界与验证证据。当前进度以 [PROJECT_STATE](../../PROJECT_STATE.md) 为准。

**已实现的是默认关闭的服务端模块，不是已经可用的云端 Memory API。**

它位于受控 Memory API 服务内部：完整请求字节 → 原严格解码/契约 → 原 ES256 身份断言 → **一次官方 SDK RPC** → 完整有界响应 → 原 DTO。不是新增客户端、第二主库或另一台常驻服务。只支持 `knowledge.get` / `knowledge.search` 的现有 active 只读 profile；其余九操作在凭据/HTTP 前拒绝。

本节所说“本轮”为原始适配器单元时点；当时没有 SQL 函数、数据库安装、HTTP listener、Worker 入口或部署产物。测试中的 HTTP 与数据库响应明确为注入值；**当前会话/Grant/撤销、跨 Owner 隔离、真实分页和 COMMIT 均未因此通过。** 新数据库身份方案仍是具名候选，不替代冻结的直连 PG 安全 profile，也不授权开启 Data API。

## 1. 官方组件与实际改动

- [rpc-backend.mjs](rpc-backend.mjs)：`createReadRpcBackend`、冻结 `RPC_READ_PROFILE` / `RPC_READ_LIMITS`。无环境变量读取、目标发现、凭据持久化、日志、自动监听或安装 SQL。
- [package.json](package.json) / [package-lock.json](package-lock.json)：精确固定 **`@supabase/postgrest-js@2.119.0`**（MIT，Node ≥22），唯一新增传递依赖 **`tslib@2.8.1`**（0BSD）。这是 Supabase 官方数据库 HTTP 组件，复用成熟 RPC 请求构造，不引入不使用的 Auth/Storage/Realtime 客户端。选版按已核公开 npm 元信息的 **2026-11-17 截点**，不是对运行环境日期或此后最新版本的断言。
- 复用[严格字节解码](../../contracts/memory-api/raw-json/README.md)的固定响应 profile；原请求导出／256 KiB 行为、[API 0.1 校验](../../contracts/memory-api/README.md)和[静态公钥 ES256 验签](../../contracts/identity/supabase-es256/README.md)不变。身份断言的 `currentness_proven` / `authorization_granted` / `service_allowed` 仍为 false；不把它们改成授权结果。
- 源码核对发现 SDK 重试默认开启、响应经 `text()` / `JSON.parse()`，部分 404 会标准化。本模块显式两处 `retry:false`，并在 SDK 读取前收完/严格解析有界原响应，SDK 只读取重新编码后的有限 JSON；非 200 在 SDK 标准化前就失败。没有改 vendor 源码，也不声称完成全依赖安全审计。

公开包：[固定版本元信息](https://registry.npmjs.org/@supabase%2fpostgrest-js/2.119.0)。已检查安装包的 `src/PostgrestClient.ts`、`PostgrestBuilder.ts`、`fetchWithRetry.ts` 相关实现；lock 保留 npm integrity。只下载公开包，不查询项目/Auth/Secrets。

## 2. 私有调用接口与失败关闭

`await createReadRpcBackend(configuration)` 返回冻结 `{ dispatch(bytes, authorization, options?), createBody() }`。原 dispatch 行为不变；createBody 只返回冻结的 write／finish／abort collector，不接收 parsed 请求或认证回调。构造不调用凭据回调或 fetch。配置只接受以下数据属性，不能从请求/模型输出构造：

| 可信宿主配置 | 行为 |
|---|---|
| `origin` | 固定、规范化 HTTPS origin，无路径/端口/账号/query/hash；只到它的 `/rest/v1/rpc/read_dispatch`。不重定向、换源或发现备用地址 |
| `identity` | 原 ES256 factory 的 issuer/publicJWKS/maxTokenLifetimeSeconds/可选 clock；issuer 必须恰为 `origin + '/auth/v1'`。公钥在首个 await 前快照，不自动发现/刷新 |
| `credentials` | 每次验签后才调用的可信宿主函数，返回且仅返回 `{apiKey, gatewayToken}`；未实现真实 Secret 绑定，不读普通文件或环境。不向此接口传项目签名私钥 |
| `enabled` | **默认 false**，此时合法 get/search 返回 UNAVAILABLE、凭据/HTTP 0。代码内设 true 不是云端/配置/部署批准 |
| `fetchImpl` | 默认原生 fetch；测试注入。宿主/运行时/依赖属于 TCB，不是任意插件或恶意同进程代码的沙箱 |
| `timeoutMs` / `maxInFlight` | 默认 10,000 ms / 4；可分别配 1..60,000 / 1..16。只约束这个实例的本地工作，不是云端总配额 |

`dispatch` 的正文必须是宿主确认 **完整 EOF** 的 Uint8Array/Buffer；同步复制并复用原解码器，失败不借未接纳的 ID。独立 `authorization` 是调用用户的 Bearer，不能放在 JSON；可选 `{signal}` 仅供可信宿主取消本地等待。本模块不接收/证明 HTTP framing、原始 path/重复头、TLS 或上游代理来源，不能直接拿标准化 Request/Headers 补旧 ingress 证据。

`createBody()` 的分块接口、单次终止、凭据只在 finish 提供、共享工作额度及[宿主 framing／接收期限责任](RPC_REQUEST_STREAM.md#3-执行与容量不是两套后端)见独立说明；无 finish 的完整 JSON 仍不分发。collector 不自行证明 HTTP EOF，也不为接收阶段提供连接／超时／全进程限流，不借旧 HTTP suite 证明新链路已接上网络。

验签之后，只把 `{issuer, subject, session_id, issued_at, expires_at}` 交给 DB。**不把用户 JWT、JWKS、Owner/Actor 自报值、权限布尔值或网关凭据塞进记忆请求。** 验签不代替数据库当前性。搜索仅接受默认/唯一 active 状态；游标原样交 DB，不在这个实例里建立不可靠的进程内权威。

请求和响应都保留完整 DTO，不截记录、删引用或补造来源。非空 Source/Evidence/verification_at 与旧只读实现一样整条 UNAVAILABLE；candidate 等非 active 成功输出为 INTEGRITY_ERROR。这个受限 profile 不是完整来源授权实现。

### 出站与返回边界

- 固定 `POST`、固定 schema/function，参数仅为 `p_profile` / `p_identity` / `p_request`。schema/URL/方法/序列化正文/认证头/信号与预期不符则不发送；额外单次调用门防止意外 SDK 重试。无任意表查询、SQL、函数名、认证刷新、fallback 或自动重发接口。
- 用 publishable routing key + **独立的受限网关 JWT**；本地只检查 token 的有界/规范传输形状和 payload 中的精确候选 role，拒绝 `service_role` / `authenticated` / `anon` 等。**本地 role 解码不是验签或权限证明**；真正验证网关凭据及角色权限须由 PostgREST/PG 执行。它和用户 JWT 是不同凭据。
- 原生 fetch 设置 `redirect:error`、`credentials:omit`、`cache:no-store`、`referrerPolicy:no-referrer`、`Accept-Encoding:identity`。响应必须来自精确 URL、未重定向、HTTP **200**、JSON、no-store、无 content coding / Cookie / Preference-Applied，完整收到 EOF 后再发布。
- 请求原字节仍 ≤262,144；RPC 包装后仍 ≤266,240；**响应现为固定 1,048,576 bytes（1 MiB）**，复用原文件内私有共享 parser，不放宽请求或网关 JWT 的解码 profile。声明长度只接受无前导零的 1–7 位十进制正整数且 ≤1 MiB，有声明则 EOF 后核对实际长度，无声明仍逐块累计。超限／不匹配整条 INTEGRITY_ERROR；不截断。UTF-8、重复键、数值失真、尾随内容、结构预算、完整 schema、关联/目标/排序/查询/条数都保留；仅传输兼容，不是线上可用证明。
- RPC 正常执行可以在 HTTP 200 的 JSON 标量中返回相关联的原 API 成功/业务失败 DTO；这是私有 DB wire，不是公共 API 的 HTTP 状态规则。未来 HTTP 外壳仍须按冻结 manifest 发状态。网关 401/403/404、503/520、空/数组结果、异常/断流不能冒充业务 NOT_FOUND 或空搜索。
- 本地异常只变成固定 DTO：身份失败 UNAUTHENTICATED、管理搜索 FORBIDDEN、坏响应 INTEGRITY_ERROR、禁用/容量/超时/传输/凭据异常 UNAVAILABLE；不反射原始异常、上游错误正文、URL、token 或 SQL。完整相关联业务错误不改成成功。契约 `retryable` 字段不是本模块自动重试、清 pending 或改键的许可。
- 绝对单调期限覆盖验签、凭据回调、HTTP、EOF/解码和发布；回调迟到也检查。取消/超时不证明 SQL 回滚。本地执行 Promise 未结算时不提前释放实例容量，迟到结果不发布并尝试取消其 body；不能强杀 JS、保证任意自定义流配合、证明远端 drain 或全局静止，也没有网络发送/撤权原子性。

## 3. 具名候选 DB profile：尚未部署/验收

固定标识为 `supabase-https-rpc-read.v1-candidate`，不是“官方 SDK 等价于旧直连 PG”的声明。以下是未来实现/准入必须满足的边界，**不是实际云端角色/ACL 观察**：

| 身份/入口 | 候选映射与必须验证的保证 |
|---|---|
| PostgREST 登录 | 预期 `session_user=authenticator`，与旧 `pi15_gateway` / `pi1_probe_runtime_v1` 不同；目标实际值/成员关系未核，不能先改旧检查放行 |
| 事务调用角色 | 专用 `pi1_memory_rpc_gateway_v1`，不是用户 token 的 authenticated、anon 或管理员。网关 JWT 受控签发/轮换与 Supabase 实际兼容尚未实施；服务宿主不应持项目签名私钥 |
| 暴露入口 | 仅 `pi1_memory_rpc_v1.read_dispatch(p_profile text,p_identity jsonb,p_request jsonb)` 返回一个 JSON 对象；无表接口、旧 binder 或通用 set-context RPC。固定 profile/参数仍须 SQL 端验证 |
| Invoker/definer | 推荐外层 invoker 核精确事务角色/登录；内部必要的 definer 仅非登录、非 superuser/BYPASSRLS 的受限 owner，固定 search_path/全限定对象。不把 definer 的 current_user 混同事务角色 |
| 最小权限 | runtime 无表 DML/DDL/继承提权/任意角色切换；撤销 PUBLIC 默认 EXECUTE、核旧 schema 与所有可达入口，基表 RLS/所有权与 helper 授权共同核验。`Content-Profile` 不是权限边界 |
| 用户/当前授权 | 根据服务验签的 issuer+subject+session 元组查**当前**登记，派生 Owner/Actor/Client/destination/credential_epoch，核 scope/purpose/Grant/到期/撤销。网关 `auth.uid()` 不能冒充调用用户；请求/上下文/UUID 都不是 Grant |

**一次 RPC 必须完成整个数据库读取事务：** 验调用身份 → 绑定当前 backend PID/xid/login 与已核用户上下文 → 当前身份/Grant/Owner 状态 → get 或受限 search/游标核验 → 完整 DTO/来源支持检查 → 当前状态/epoch/时间边界复查 → 清理绑定 → 由 PostgREST 结束事务。不能把原 binder、查询、复查拆成多个 HTTP RPC，也不能依赖跨请求连接状态。不可见与损坏、NOT_FOUND 与缺函数、游标过期与撤权须保持原区别。分页还须绑定查询/过滤/limit、scope/purpose/destination、用户元组、凭据/policy/data epoch、时间转换与恢复代际；测试只检查转发，未实现这些 DB 检查。

**事务确认不伪造：** SQL 函数在 COMMIT 前返回，不能自己签一个 `committed:true` 充当提交确认。将来必须核 PostgREST 实际事务结束配置/版本及异常响应，排除强制 rollback/客户端偏好覆盖，再以该 profile 的完整 HTTPS 响应作为有明确前提的服务确认；它不是原生 PG `COMMIT` command tag。丢响应/超时没有未提交证明。当前仅只读适配，写入/幂等 receipt/未知提交结算未实现，九操作继续关闭。

**旧入口排除仍是停点：** 本模块不导入旧 executor/SQL/部署，也不创建第二个可服务入口；但这不证明现有云端执行者已撤销。正式准入前必须审核并排除旧凭据/入口的可达权限，完成未决工作隔离与所需独立当前头/恢复证据。此前仅查已知探针对象不存在，不等于全库/入口为空。没有执行撤权、drop、清 pending 或迁移。

## 4. 已执行验证与准确范围

最新请求分块单元的精确命令／21+14 方法与未运行边界见 [RPC_REQUEST_STREAM.md](RPC_REQUEST_STREAM.md#4-本次实际验证)；下方保留前置响应兼容与初版成绩，不混作本单元新结果。

### 本次固定 1 MiB 响应兼容

经有界依赖恢复批准，只从三份既有 lock 恢复九个必要包，禁 lifecycle／audit／fund，未升级或改六份 manifest／lock；没有安装 PG／Miniflare 或复原旧 RCD 证据。精确安装参数、白名单环境、四份直接相关 suite 与全部六项语法检查见[共享验证记录](../../contracts/memory-api/raw-json/README.md#5-复现与实际证据)。

Node v22.22.3，实际测试参数如下（仓库根；由无业务／凭据环境的白名单子进程运行）：

```sh
node --import ./contracts/identity/supabase-es256/network-guard.mjs \
  --test --test-concurrency=1 --test-reporter=tap --test-timeout=10000 services/memory-api/rpc-backend.test.mjs
```

**R01–R21：21 passed／0 failed／0 cancelled／0 skipped／0 todo，exit 0，1076.815235 ms**；stderr 0，signal/error=null，after hook 网络尝试 0。实际官方 SDK／原 jose／validator 未替换：R17 的 get/search DTO 各 >1,000,000 bytes，在跨旧上限的多块流中用七位声明长度和无声明两种路径保持完整；R18 的重复转义键／失真数字／坏尾部放在旧上限之后；R19 大 JSON 无 EOF 仍超时、取消且仅发一次；R20 保持请求字节上限／传输前拒绝；R21 保持长度规范、匹配与上限。原 R10 精确容量和额外一 byte 反例随固定响应 cap 到 1 MiB，原其余方法不删不降。

共享请求／响应方法与 Node 调用器结果另列，不把历史绿轮叠成新证据；未跑 PG／Miniflare／RCD、未受影响旧 suite、CI、真实网络／账号／数据库或部署。默认关闭、active get/search 与其余九操作禁用、全部身份／授权／registry／SQL 语义不变；不把超时说成远端 rollback，也不据此越过托管准入停点。

### 初版 R01–R16（历史，非本次重跑报告）

以下安装／开发失败／最后通过描述前置适配器原时点，保留历史而非本次依赖恢复或 21 方法的成绩。

新增 [rpc-backend.test.mjs](rpc-backend.test.mjs)，真实使用本次固定官方 SDK、原 decoder/validator 和原 jose 验签；测试临时生成不可导出的 ES256 私钥/合成用户 token，所有 `.invalid` HTTP 响应注入。网关凭据仅是故意未签名的测试形状，不是实际签发/验证。复用既有测试进程网络 tripwire，计数 0；不是 OS 隔离或平台级证据。

```sh
# 本轮新增包安装；仅公开 registry，禁 lifecycle/audit/fund，未重装原 Ajv/jose。
cd services/memory-api
npm install --ignore-scripts --no-audit --no-fund --registry=https://registry.npmjs.org
NODE_OPTIONS= NODE_DISABLE_COMPILE_CACHE=1 node --check rpc-backend.mjs
NODE_OPTIONS= NODE_DISABLE_COMPILE_CACHE=1 node --check rpc-backend.test.mjs
NODE_OPTIONS= NODE_DISABLE_COMPILE_CACHE=1 node --test --test-reporter=tap --test-timeout=10000 rpc-backend.test.mjs
```

最终 **R01–R16：16 passed，failed/cancelled/skipped/todo 全 0，exit 0**。覆盖默认关闭/固定配置、一次 SDK get/search、严格输入/九操作关闭、真实验签拒绝、广权凭据误用、业务错误转发、404 标准化/重试阻断、严格完整响应、EOF/字节/断流、超时/未结算本地容量/迟到响应、取消/调度迟到、快照/凭据更新、来源失败关闭及发布前身份过期。

首轮实际 11 passed / 5 failed，失败均在新测试样本的 schema 前置断言：将 user_confirmed 的 evidence 留空、或给非 verified 样本单加 verification_at 都违反旧契约。修正**测试构造**为显式 observed/active 合成记录，并为验证日期反例配齐 tool_verified/evidence 后，保留原 schema/断言，完整 16 项通过；未降低公共契约。没有运行/改写旧 suite、PG harness、冻结报告或生成新机器报告。

独立复现还需要按原各自 lock 安装 `contracts/memory-api` 的 Ajv 和 `contracts/identity` 的 jose；本轮它们已存在。本模块跨目录复用 Node 的 fs/Buffer 校验路径，**不是可直接上传 Worker 的 bundle**；尚未决定另一家 Node 宿主，Cloudflare 主线不因此更换。

## 5. 下一步与云端停止点

> 本节“下一单元”保留初版适配器原时点的依赖叙述，不重新开启已交付的 SQL／registry／RCD 单元。本次响应兼容完成后先复审新 diff；真实托管准入与账号／权限／费用停点仍未通过，以 PROJECT_STATE 和上方各轮说明文件为准。

下一单元应实现/验证上面的**单事务 DB 函数及身份/当前授权**，不是继续添加调用器或把注入响应算成后端完成。只有实际 DB/RPC 合成集成，才能证明权限/撤销/分页/事务语义；本轮尚无这项证据。

真实接通前集中明确目标、影响、验证和失败关闭方案，取得必要的更广 ACL/入口核对、受控网关凭据/签发、新角色/函数、Data API 开关/暴露面、Secrets 和部署决定；此前一次元信息许可已消费，不因连接器可用而续期。Data API 当前状态仍未知且未改，旧 Worker20 / Vercel12 不转作本路径许可。本轮只有公开包安装和仓库开发，无云端请求/SQL/Auth/账号/账单/秘密访问或资源/费用/部署，Start/个人站点不变。

[云本决策与权限边界](../../docs/architecture/PI_1_CLOUD_LOCAL_ARCHITECTURE_DECISION.md#7-后续核对精简部署但不省略必要保护)、[当前状态](../../PROJECT_STATE.md)仍有效。独立加密备份、E01/E03/E04/E07、删除/撤权防复活、旧执行者排除与完整运营成本没有被 SDK 取代；真实服务、恢复和 PI-2 继续关闭。

# RPC 读取后端：受限 HTTP/1.1 宿主 factory

**已实现不自动监听的 HTTP/1.1 宿主 factory，把既有 RPC 读取后端接到真实 Node HTTP parser 的 framing／期限／准入门；不是部署、公网入口或云端接通。** 用户已明确持续委托普通开发、技术判断、针对性验证与同分支 Draft 交付；本单元承接上一单元 [分块请求接入](RPC_REQUEST_STREAM.md)留给宿主的责任，不改变云端主线、业务操作或认证／授权规则。

父提交 `f7b5859d181051d7eac3dc6e4dff6b46e64453ac`。本单元新增 [rpc-http-host.mjs](rpc-http-host.mjs)、[rpc-http-host.test.mjs](rpc-http-host.test.mjs) 与本说明，并更新模块 README／PROJECT_STATE。**rpc-backend.mjs、原 RPC／分块测试、decoder／validator／schema／身份 verifier 与网络 guard、依赖与 lock 均不改**；旧 PI-1.12 [http-read-server.mjs](../../contracts/identity/http-read-server.mjs)（绑定旧 raw-read／PG 链路）也不改。

## 1. 为什么做这一步

分块入口的 `finish()` 只是“宿主声称已完整接收”，本身不证明 HTTP framing／EOF，也不设接收期限或连接数量。若宿主各自拼装，容易出现：JSON 看起来闭合就提前分发、重复／冲突头被 Node 合并后另作解释、慢客户端无限续期、超时后提前释放仍在执行的额度、或超时结果迟到后仍被当成功发布。

旧 PI-1.12 factory 已在合成 PG 链路上验证过一套严格 profile，但它绑定旧 raw-read 实现，且其测试需要临时 PostgreSQL；为不重跑无关的 PG 套件、不改已交付历史源码，本单元在 services 下**按同一严格 profile 独立实现**宿主，只接受既有 RPC 后端对象。两份 framing 代码目前并存，后续若要合并须连同旧 H01–H40 一并复验，不在本单元范围。

## 2. 接口

```js
import { createReadRpcBackend } from './rpc-backend.mjs';
import { createReadRpcHttpServer } from './rpc-http-host.mjs';

const backend = await createReadRpcBackend(trustedConfiguration); // 默认 enabled:false
const server = createReadRpcHttpServer(backend, { authority: 'memory.synthetic.invalid' });
// 返回未监听的普通 Node http.Server；本仓库、测试与本说明都不调用 listen，不是部署入口。
```

- `backend` 必须是冻结、且仅含 `createBody`／`dispatch` 两个数据函数属性的对象（即 createReadRpcBackend 的返回值）。这只是形状检查，**不是来源证明**；backend 与 policy 都是可信宿主配置，不来自请求。
- `policy` 必须是普通对象：`authority` 必填（小写主机／可选数字端口），其余 `maxConnections`／`maxInFlight`（1..32）、`headersTimeoutMs`／`receiveTimeoutMs`／`workTimeoutMs`／`sendTimeoutMs`（1..60000 ms）可选；未知键、类实例或越界一律 `TypeError('INVALID_RPC_HTTP_CONFIGURATION')`，不泄露具体原因。
- 导出冻结 `RPC_HTTP_LIMITS`：header 16384 bytes／32 对，连接 8，宿主 in-flight 4（与后端默认一致），header 5000、接收 10000、工作 15000、发送 5000 ms。均为**每个 factory 实例**，不是全进程／多 worker／OS 或公网限流。

## 3. 受限 profile（与 PI-1.12 相同的严格门）

- 仅 HTTP/1.1、精确 `POST /memory/v0.1/dispatch` origin-form；唯一且匹配 authority 的 Host；唯一 `application/json`（可带 `charset=utf-8`）；必须有正整数、无前导零、≤262144 的 Content-Length。
- 检查完整 `rawHeaders`：**任意重复名字**拒绝；拒绝 Transfer-Encoding、Content-Encoding（含 identity）、Trailer、TE、Expect、Upgrade、Origin、Cookie、Proxy-Authorization、Proxy-Connection；Expect／Upgrade／CONNECT／parser 错误走固定拒绝，不自动 Continue、不切协议、不回显 parser 文本。
- 一连接只处理一个请求，响应恒 `Connection: close`；同连接的第二个请求不会被分发，整个连接只得到一个固定 `INVALID_REQUEST`。
- 仅在真实 IncomingMessage `end`、`req.complete`、未中断、实际字节恰等于声明长度、无 trailers、未逾接收期限时才调用 `body.finish()`；JSON 提前闭合、截断或中断都不分发前缀。每块到达立即交给后端严格 collector，坏 UTF-8 等立即固定失败。
- 输出先经原 validator 校验、序列化并检查 1 MiB 响应预算，再一次性发送定长 JSON 与固定安全头（no-store／nosniff／close，401 加 `WWW-Authenticate: Bearer`），无 Date／Cookie／CORS／压缩／chunked。宿主层失败（framing、期限、BUSY、宿主异常、坏内层输出）均为 `request_id/operation=null` 的固定 DTO；完整请求通过后的身份／操作／后端错误保留后端原有关联。

## 4. 与 RPC 后端的组合差异

1. **Authorization 时序：** HTTP 头必然先于正文到达，宿主只在本连接内存里保存该头值，接收期间不验签、不取凭据、不调用 SDK；真实 EOF 后才一次传给 `finish(authorization, { signal })`，随即从连接上下文清除。
2. **本地取消传递：** 每个请求一个 AbortController；工作期限到达、客户端断开或连接被丢弃时 abort，后端据此停止本地等待／发布并取消迟到 body。**这仍不是远端 SQL 取消／rollback 或全局停发证明**，后端也不重试。
3. **两层额度：** 宿主 in-flight 在完整 framing 后、finish 前计入，直到 finish Promise 实际结算才释放（即使先发出了 503）；满时为未关联 `BUSY`。后端自身 active 额度另行持有到其本地执行真正结算，因此宿主超时后紧接的请求可能得到后端的已关联 `UNAVAILABLE`。
4. header／data／end 与编码前后都检查 `performance.now()` 单调期限，timer 迟到时也不发布逾期成功；无法抢占正在阻塞的 JS，已排入 socket 的字节不可召回，本地 Writable finish 不是客户端收到的确认。

## 5. 本次实际验证

使用现有锁定依赖，**没有安装／升级、manifest／lock 变化或依赖替换**。Node v22.22.3。测试把**内存 Duplex 对象**作为连接交给从未 listen 的 `http.Server`，真实走 Node HTTP/1.1 parser、RPC 后端、官方 SDK、原严格 parser／validator 与 ES256 验签；仅 SDK 的 HTTP fetch 与宿主凭据为注入合成值，签名／公钥进程内生成，不写文件。预载原网络 tripwire（禁止 createServer／listen／connect／fetch 等），after hook 断言网络尝试 0——没有任何 TCP／Unix socket 或监听；tripwire 不是 OS 沙箱。

仓库根实际命令（两文件 `node --check` 均 exit 0）：

```sh
env -i PATH=/usr/local/bin LANG=C.UTF-8 TZ=UTC NODE_OPTIONS= NODE_DISABLE_COMPILE_CACHE=1 \
  /usr/local/bin/node --import ./contracts/identity/supabase-es256/network-guard.mjs \
  --test --test-concurrency=1 --test-reporter=tap --test-timeout=10000 services/memory-api/rpc-http-host.test.mjs
```

| 方法 | pass / fail | TAP duration_ms |
|---|---:|---:|
| RH01–RH15 新增宿主组合 | 15 / 0 | 1131.249024 |

正式一轮 exit 0，cancelled／skipped／todo 0，stderr 空。覆盖：factory 惰性／不监听／坏 backend 与 policy；get/search 逐字节 framing 成功；JSON 闭合但 Content-Length 未满不分发、截断不分发；31 种请求行（方法／目标／版本）及缺失／重复／冲突／编码／不支持头的情形（RH04 `cases` 数组，后续单元复核为 31 项）与 3 种 parser／CONNECT 错误及超长 header 均固定 400 且 0 凭据／0 发送；精确 256 KiB 成功与坏正文早停；缺失／坏签名 401、九操作与 disabled 后端保持关联错误；绝对接收期限不被慢字节续期；未发 header 的连接占准入并得到 header 期限失败；工作期限 503＋abort 传递＋后端额度保持到结算；宿主 BUSY；客户端断开本地中止、无输出、不重试；阻塞事件循环后迟到成功不发布；同连接第二请求与交错连接不串关联；宿主异常不外泄文本；后端忽略 abort 时宿主额度仍保持到结算。

开发过程的失败如实记录：首轮 14 项中 11 通过、3 失败，均为测试自身问题——search 夹具未让标题包含查询（契约要求）、签名篡改写法可能未改变签名、对 Node 管线化请求的预期写错（实际行为为整连接固定 400、0 分发，测试改为断言这一更严格行为）；修正后又发现缺失 Authorization 的用例因默认参数实际仍带了头，改为直接构造无头请求。**产品源码未因这些失败修改。** 另为让“服务端挂起”成为断言失败而不是整文件取消，为测试客户端加入 3 秒安全上限。

开发期变异对照（仅在 `/tmp` 临时副本中破坏宿主源码，已删除，不属正式结果）：首块即分发、去重复头门、去 Host 门、不传 abort、去单调发送门、超时提前释放额度、去接收期限、去连接准入、去 BUSY 门，**9 个变异均被至少一个方法以断言失败检出**，未变异副本全通过。

未运行：未变化的 R01–R21／RB01–RB14（rpc-backend.mjs 指纹未变）、client／raw／response 套件、旧 PI-1.12 PG 套件、Miniflare／RCD／CI；没有读取或哈希 `data/`，没有真实账号／数据库／密钥。

## 5A. 后续单元：调用器→宿主→后端的本地端到端组合

父提交 `dc6780446a8e6ea615475f38b4e65f632d2a10d8`。只新增 [rpc-http-e2e.test.mjs](rpc-http-e2e.test.mjs)，并更新本说明、模块 README 与 PROJECT_STATE；**调用器 [client.mjs](../../clients/memory-api/client.mjs)、宿主、后端源码均未修改**（指纹与上一单元一致）。

目的：三段代码分别通过各自测试，不等于能组合使用。本测试让既有官方调用器 `createMemoryApiClient` 的一次 `dispatch` 真实穿过宿主严格 profile 与 RPC 后端（官方 SDK、严格 parser／validator、ES256），再把宿主字节交回调用器的严格响应检查。

**测试专用桥接的边界：** 调用器的 `fetchImpl` 被替换为测试桥接——用标准 `Request` 规范化调用器的请求，序列化为 HTTP/1.1 字节写入内存 Duplex，再把宿主输出解析为 `Response`。它**不是 Node／undici 的真实线上编码、TLS、DNS 或网络**；附加的 `connection／accept-language／sec-fetch-mode／user-agent` 只是模拟常见 fetch 元数据以证明宿主容忍，不是对 undici 实际输出的抓取。上游 PostgREST 响应仍为合成值。无监听／socket，网络 tripwire after 断言 0。

| 方法 | 实际覆盖 |
|---|---|
| RE01 | get/search 全链成功，返回深冻结 DTO，后端只收到一次原请求与已验签身份，Bearer 不进上游正文 |
| RE02 | 调用器头集合（含／不含 fetch 元数据、逐字节写入）通过宿主：无重复头，无 Origin／Cookie／编码／Expect／Upgrade，Accept-Encoding 为 identity |
| RE03 | 坏签名 401、九操作 400、后端 disabled 503 均为已关联服务错误，调用器正常返回而非抛错；0 凭据／0 上游发送 |
| RE04 | 宿主 BUSY 与工作期限 503 为未关联错误，调用器接受且不重试；超时传递 abort，后续请求成功 |
| RE05 | 调用器自身期限到达：抛 `DEADLINE_EXCEEDED`、`submission:unconfirmed`，桥接断开连接，后端本地 abort，一次发送不重试 |
| RE06 | 宿主 authority 与调用器 origin 不一致时固定未关联 400，0 后端工作 |
| RE07 | 大于 1,000,000 bytes 的有效响应完整穿过宿主与调用器的 1 MiB 固定 profile |
| RE08 | 无效请求／令牌形状／选项在调用器即失败（`not_sent`），宿主与后端零接触 |

仓库根实际命令（`node --check` exit 0）：

```sh
env -i PATH=/usr/local/bin LANG=C.UTF-8 TZ=UTC NODE_OPTIONS= NODE_DISABLE_COMPILE_CACHE=1 \
  /usr/local/bin/node --import ./contracts/identity/supabase-es256/network-guard.mjs \
  --test --test-concurrency=1 --test-reporter=tap --test-timeout=10000 services/memory-api/rpc-http-e2e.test.mjs
```

**RE01–RE08：8 / 0，TAP duration_ms 874.514638**；正式一轮 exit 0，cancelled／skipped／todo 0，stderr 空。开发时第一次运行即 8/8 通过（非正式）。另在 `/tmp` 临时副本做 4 个变异（宿主去掉 no-store、BUSY 改 400、宿主拒绝 Accept-Encoding、桥接重复 Content-Length），每个都使套件失败，未变异副本通过；已删除，不属正式结果。

未重跑 RH01–RH15、R01–R21、RB01–RB14、C01–C18（被组合源码均未改）；无安装、data/ 读取、真实账号／数据库或部署。此组合仍不证明真实 fetch 线上字节、TLS、代理或托管身份。

## 5B. 后续单元：全链读取到真实临时 PostgreSQL，并合并重复的请求检查代码

父提交 `1e850968675874602814d6d5383d9bc919d97be6`。用户选择 `restore_local_pg`：只按 [contracts/postgres](../../contracts/postgres/) 原 lock 重新取回本地测试数据库组件（`npm ci --include=dev --ignore-scripts`，无升级，manifest／lock 指纹不变），数据库每次运行时新建、结束即删除，无真实账号或费用。

**全链：** 官方调用器 → 测试专用内存 HTTP 桥接 → 受限宿主（真实 Node parser，从不 listen）→ RPC 后端（实际 SDK、ES256 验签）→ 测试专用 SDK↔PG 桥接（[sql-fixtures.mjs](sql-fixtures.mjs)，一次 `read_dispatch` 与实际 COMMIT）→ 全新 PostgreSQL 17.11，仅私有 Unix socket、TCP 关闭。**不是 PostgREST**（SQL 桥接不验证 gateway JWT，gateway token 故意不签名），HTTP 桥接也不是 undici／TLS／网络；无云端。

| 方法 | 实际覆盖 |
|---|---|
| RS01 | 已签名 get 经 HTTP→RPC→PG 返回完整存储记录；一次事务 BEGIN／ROLE／METHOD／RPC／COMMIT |
| RS02 | 数据库分页（3 页）经全链返回每个可见记录恰好一次 |
| RS03 | Owner 隔离与如实 NOT_FOUND 作为已关联服务错误到达调用器；另一 Owner 的合法读取成功 |
| RS04 | 同一未过期 JWT 在数据库侧会话撤销后变为 UNAUTHENTICATED |
| RS05 | JSON 已闭合但 Content-Length 未满时不开任何数据库事务 |
| RS06 | 数据库工作被挂起时调用器期限到达：`DEADLINE_EXCEEDED／unconfirmed`；数据库仍可实际 COMMIT 而不发布，一次发送不重试 |
| RS07 | 宿主 in-flight 满时返回 BUSY，不开第二个数据库事务；释放后正常 |
| RS08 | 九个停用操作经全链均 INVALID_REQUEST，零 SQL |
| RS09 | 签名有效但 Host 指向其他 authority 的请求固定 400，零 SQL |

**合并重复的请求检查代码：** 新单元宿主与旧 PI-1.12 [http-read-server.mjs](../../contracts/identity/http-read-server.mjs) 原各有一份同一严格 profile（原始头／重复头／编码／Host／Content-Length／真实 EOF／绝对期限／连接与 in-flight 准入／输出门）。现提取为唯一共享核心 [restricted-http-host.mjs](../../contracts/identity/restricted-http-host.mjs)，两个 factory 仅保留各自的 policy 校验、默认值与绑定（旧：raw-read／PG；新：冻结 RPC 后端 `createBody`）。核心由 rpc-http-host 的现行版本机械生成，与旧版唯一行为差异是旧 `finish(authorization)` 现多收一个本地 signal 参数（raw-read collector 忽略它）。测试的内存 HTTP 桥接同样从 RE 测试移入 [http-client-bridge-fixture.mjs](http-client-bridge-fixture.mjs) 供 RE／RS 共用。[verify_pi112.mjs](../../scripts/verify_pi112.mjs) 的输入清单（26→27）与源码变异锚点改指共享核心；未用 `--report` 覆盖历史 [pi112-validation.json](../../docs/verification/pi112-validation.json)。[verify-sql.mjs](verify-sql.mjs) 增加固定白名单参数（默认仍 D01–D20）。

**实际结果（Node v22.22.3，PG 170011，各一轮，exit 0，stderr 空，cancelled／skipped／todo 0）：**

| 套件 | 结果 | 说明 |
|---|---|---|
| RS01–RS09（新） | **9/0，6721.295542ms**，cleanup_confirmed=true | `node services/memory-api/verify-sql.mjs rpc-http-sql.test.mjs` |
| D01–D20 | **20/0，14236.638012ms**，cleanup_confirmed=true | runner 改动后重跑 |
| RH01–RH15 | **15/0，1090.256468ms** | 宿主改为共享核心后重跑 |
| RE01–RE08 | **8/0，921.571347ms** | 桥接移出后重跑 |
| PI-1.12 H01–H40 | **40/40**，16 项 runner 控制全部检出，输入指纹前后不变，临时集群清理完成 | 改动前基线一轮同为 40/40；前后 16 项控制的失败方法 ID／退出码／故障码逐项一致 |

另在原位临时变异共享核心并以哈希核对还原：首字节即分发→RS01–RS09 全失败；去掉 in-flight 计数→RS07；去掉 Host 绑定→最初 RS01–RS08 均未检出，因此新增 RS09，之后检出（未变异 9/0）。开发中 RS09 首次失败为测试写法（原始解析结果未冻结），产品源码未因此修改。未重跑 R01–R21／RB01–RB14／C01–C18（后端与调用器源码未改）。

## 5C. 后续单元：有界本地停机（drain）

父提交 `c57f33d5c1e10bb6c3a45342031cfdab7b0debc2`。§6 原列"没有优雅停机"；任何真实宿主进程在退出前都需要它，且这是纯本地逻辑。共享核心新增 `shutdownRestrictedHttpServer(server, graceMs)`（RPC 宿主以 `shutdownReadRpcHttpServer` 再导出同一函数），只对本核心创建的 server 生效，`graceMs` 为 1–60000 的整数。

| 阶段（调用时） | 处理 | 理由 |
|---|---|---|
| 新连接 | 立即销毁，0 字节 | 停机后不接纳 |
| 仍在发送请求头 | 断开，0 字节 | 尚未成帧，不可能已分发 |
| 已有头、正文未收完 | 固定未关联 503 `UNAVAILABLE`（retryable），collector abort，从不 finish | 从未到达后端，重试安全 |
| 已分发（working） | 保留原工作／发送期限，可正常回复 | 已发出的工作不中途丢弃 |
| grace 到期 | 剩余连接断开、本地 signal abort，不追加任何回复 | 有界退出 |

返回冻结对象 `{ drained, abandoned_connections, unsettled_work }`：全部连接关闭且宿主工作都已实际结算时 `drained: true`；grace 到期则 `drained: false`，`unsettled_work` 为当时 finish() 仍未结算的数量——**这不证明远端已取消或回滚**。工作期限先到时回复 503，但 drain 仍等待 finish() 实际结算（同原额度语义）。重复调用返回首次的同一 promise。核心仍从不 listen，**调用方自己 listen 的话须自己关闭监听器**。旧 PI-1.12 factory 共享同一核心，但未新增导出，原行为不变。

新增 [rpc-http-shutdown.test.mjs](rpc-http-shutdown.test.mjs)（SD01–SD08，内存连接＋真实 Node parser，collector 为合成以精确控制结算时机）。正式一轮（Node v22.22.3，各 exit 0，stderr 空，cancelled／skipped／todo 0）：

| 套件 | 结果 |
|---|---|
| SD01–SD08（新） | **8/0，613.874179ms** |
| RH01–RH15 | **15/0，1109.816083ms** |
| RE01–RE08 | **8/0，874.665607ms** |
| RS01–RS09（真实临时 PG） | **9/0，6636.104594ms**，cleanup_confirmed=true |
| PI-1.12 H01–H40 | **40/40**，16 项控制与改动前基线逐项一致，输入指纹不变，清理完成 |

7 个临时变异（哈希核对还原）全部被检出：停机仍接纳新连接（SD02/05）、保留头阶段连接（SD03/08）、未收完请求仍可分发（SD04/08）、不等工作结算即完成（SD07）、无 grace 期限（SD06）、到期仍报 drained（SD06）、接受任意 grace（SD01）。其中"无 grace 期限"首次只表现为整文件超时，随后给 SD06 加测试侧上限后按名检出。开发中 SD05 首次失败为测试假设错误（核心在回复后的清理中总会 abort 本地 signal；改为断言结算前未 abort），产品源码未因此修改。D01–D20、R／RB／C 未受影响，未重跑。

## 6. 仍未完成与边界

- 没有 listen、TLS、反向代理／双 parser 兼容、HTTP/2、浏览器／CORS、压缩、长连接或多进程全局限流（单进程有界本地停机见 §5C，不含信号处理／进程管理）；本 profile 不是一般互联网部署方案，返回 `http.Server` 不构成监听许可。
- 托管身份／当前授权／恢复与生产发布仍未建立；后端仍默认关闭，只支持 get/search，另外九个操作关闭。本单元不是云端接通或 PI-1／PI-2／伙伴体验验收。
- 无持久数据或迁移；撤回本单元只移除新增宿主 factory，既有后端与分块入口不受影响。（5B 之后，严格 profile 位于共享核心，撤回须同时保留旧 PI-1.12 wrapper 对核心的引用。）

[模块 README](README.md) · [当前状态](../../PROJECT_STATE.md) · [分块请求接入](RPC_REQUEST_STREAM.md) · [调用器](../../clients/memory-api/README.md) · [旧 PI-1.12 profile](../../contracts/identity/HTTP_READ_API.md)

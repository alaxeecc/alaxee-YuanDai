# 登记停用控制入口：默认关闭的本地边界候选

> **后续独立数据库切片：** [原日志→标准pg／CloudflareSocket→双原生本地binding模型→全新PG](REGISTRY_CONTROL_DATABASE_LOCAL.md)首轮RCD01–09为9／0／0cancelled／0skipped／exit0，cleanup=true；实际writer和observer自己的COMMIT／关闭、合成丢ACK及重建不重发已在该本地路径验证。不是托管Hyperdrive、真实Access／完整ACL或生产准入；不改变原入口／SQL／日志、pending／sealed-unreleased和false flags。新说明同时记录保全wrapper超范围摘要读取与其后仅模块白名单收尾决定。以下481／be5正文完整保留各原时点，不追认其旧MOCK结果。

> **后续原生日志集成：** 在本文父481交付之后，新增[独立的本地Worker／SQLite日志接线单元](REGISTRY_CONTROL_JOURNAL_LOCAL.md)，RCJ01–13最终13／0／0cancelled／exit0；保留2／10、3／10两轮失败与RPC生命周期接线修复。该单元实际调用未改entry／intent／settlement，不再MOCK私有日志能力；**Access身份／ctx及外部数据库传输／观察值仍合成或MOCK，没有PG／Hyperdrive／真实认证或部署**。默认关闭、原同实例lease／pending／sealed-unreleased与生产flags不变。本文以下原RC20／“未集成”措辞保留481当时范围，不追认其为原生接线或把新结果补成真实准入；当前状态见新说明／PROJECT_STATE。

> **`LOCAL_ENTRY_IMPLEMENTED / SYNTHETIC_SIGNATURE_AND_MOCK_CAPABILITY_ONLY / HOSTED_ADMISSION_NOT_ESTABLISHED`。**
> 用户已明确选择 `registry_control_source_candidate → approve_local_control_source_candidate`，接受 Access＋隔离控制 Worker＋双禁缓存 Hyperdrive 作为**不同的仓库内候选**，允许默认关闭的 stop／status／原 op observe 实现和针对性验证。这个决定不是实际账号、数据／凭据、资源、付款、部署或独立恢复许可。
> 本单元只完成入口边界；Access 真实人类来源、Worker／DO／PG／Hyperdrive 接线和生产准入仍未建立。原 pending／十一字段原像／sealed-unreleased、用户权限及 B／native／strict／允许在途窗口保持。整个项目及 main 仍未部署、处初始调试。

<a id="registry-control-entry-scope"></a>

## 1. 批准后的有界落点

父提交 `e0e2b84db77d27d58ee0e671bc3f1cfcd070c38d` 的[控制准入说明](REGISTRY_CONTROL_ADMISSION.md)是已交付的文档快照；其“待决定／仅文档”不覆盖此后明确的本地批准，也不把真实准入条件判为通过。固定分支 `arena/07d7ea5f-alaxee-personal-intelligence`；开始时本地／origin／PR7 head 一致、工作区 clean，[PR7](https://github.com/alaxeecc/Alaxee-Personal-Intelligence/pull/7) OPEN／Draft／base main。main 核值 `d9e86795448bd8e58a1a87043acf71703ef8dd9a`；原误合并基线保留，不视为验收。

按本地批准和既有有界开发委托，先核实际 intent／settlement 方法、严格解码器、现有 jose 包及 runner；只实现静态签名事实＋直接上下文约束＋同源／一次性确认＋固定私有能力调用。不增加真实目标适配器，也不先写一个返回 `ready` 的 Hyperdrive 假实现。旧 SQL／日志／保管器／身份与业务代码／测试／依赖锁均不改、不重跑；不把更多局部通过数当托管依据。

| 新文件 | 实际作用 |
|---|---|
| [Access 本地 verifier](../../contracts/identity/cloudflare-access-local/verifier.mjs) | 固定小型静态公钥集，RS256 签名与 issuer／AUD／唯一 sub／app／时间约束，只产出不可变时间事实 |
| [registry-control-entry.mjs](registry-control-entry.mjs) | 默认关闭的 Request → Response factory；固定四条 POST／固定目标和能力快照／确认／未知保持／安全响应 |
| [专用 test](../../contracts/identity/cloudflare-access-local/control-entry.test.mjs) | RC01–20：新生成内存 RSA key、合成 token／ctx、原生 Request／Response、**明确 MOCK 私有能力** |
| [一次性 runner](verify-registry-control-entry.mjs) | 无参数、白名单子进程环境、限时／限输出、准确测试发现／scope／源码指纹／独占临时目录清理 |

另新增本文并前向更新 PROJECT_STATE、模块 README、控制准入说明，共八路径。复用现存 `contracts/identity` 的 `jose@6.2.17`，不改变 package／lock，不安装或执行 vendor lifecycle。本地测试使用签名库和 Web Crypto；没有读取实际 Access JWT／JWKS／密钥，也没有导出／落盘临时私钥。

## 2. 签名事实、直接上下文和真实来源不是同一件事

配置只从宿主显式传入的有界原始 JSON 字符串解码。缺省／`enabled` 不严格为 true 时返回 null，不检查私有能力，不导入公钥；非法／重复 JSON 仍拒绝。启用时只允许以下固定公共配置，不能从浏览器、模型输出或普通数据面请求自动建立：

- `controlOrigin`：规范 HTTPS origin；不接受路径、用户信息或端口别名。
- `accountId`、Cloudflare Access `issuer`、唯一 `audience`、唯一 `controllerId`：账号／团队 issuer／应用／人类 UUID 的**可信配置映射**。`accountId` 不是 token 中已认证的账号 claim；本地校验仅核配置形状，未证明真实映射、账号成员关系或唯一拥有者。
- 固定 `objectId`／`targetId`、配置 `validUntil`，及静态 `publicJWKS`；不发现、刷新、下载 JWKS，不按请求 kid／jku 换源。最多四个显式 public RSA verification keys，2048／3072／4096 bit、RS256、sig／verify；拒私钥成员、重复 kid、弱／错误算法及远端键字段。
- `timeoutMs` 默认 1000、限 50–3000；`confirmationMs` 默认 30000、限 100–30000。这些只是本地等待／确认约束，不是全局停用期限、服务 SLO 或云配置建议。

验签固定 RS256／JWT header 和已配置 kid；严格有界 base64url／UTF-8／JSON，无重复字段。issuer、仅含固定 AUD 的数组、固定 UUID sub、`type=app` 必须相符；显式 service-token 标记拒绝。iat／exp／可选 nbf 逐项核，token 寿命最多 900 秒且不越配置期限，无时钟宽限。这个窄格式／期限在实际 Access 中是否匹配**未验证**；不因为本地可签出它就自动改变真实 Access 策略或放宽验证。

每次请求还要求宿主实际传入 `ctx.access`、其字符串 aud 与固定 AUD 匹配、存在 `getIdentity` 方法；**不调用 `getIdentity()` 拉取完整用户档案**。必要身份来自单独验签的最小 token tuple，而不是 email／owner／role／account／groups 自报值。验签方法只返回 `{issuedAt, expiresAt}`，不返回 claims、密钥或授权布尔值；附加业务／角色 claim 不增加权限。

**来源限制：** runtime ctx、受保护配置、模块／宿主与私有 binding 的正确组装都在 TCB。一个合成的 `{access:{aud,getIdentity}}` 不是 Cloudflare 证明，匹配静态公钥也不证明这些公钥来自真实 Access。这里没有 JS 沙箱能认证恶意宿主；没有人类登录／点击的实证。真实准入仍须核全部入口／策略优先级、账号／issuer／应用／人类关联和人类发起的明确确认，不把仅仅匹配账号成员、应用 token 类型或请求字段当唯一项目拥有者。

官方固定[Worker Access 说明](https://github.com/cloudflare/cloudflare-docs/blob/70104effd4fc45829b2dbabf929eae4f9d44ea9b/src/content/docs/workers/configuration/cloudflare-access.mdx)只用于核准确 API：直接 invocation 的 `ctx.access.aud`／`getIdentity`、上下文不向 binding／DO 传播、Static Assets 内部路由限制及 dev 模拟。此次定向重读无实际账号查询；没有采用 account-wide 保护。不能用这个本地 factory 证明实际全部路由受保护或原始 HTTP framing／重复头／代理来源；标准 Request 已经做过规范化。

<a id="registry-control-entry-routes"></a>

## 3. 四条固定入口与私有能力

所有路径都只接受 **POST**，规范 URL 必须恰为固定 origin＋下列 path，无 query／fragment／变体；GET、HEAD、OPTIONS、CORS preflight、激活／enrol／reset／release／恢复路径均无行为。要求 `Origin` 严格同源、`Sec-Fetch-Site: same-origin`、`Sec-Fetch-Mode: same-origin`、`Sec-Fetch-Dest: empty`、`X-Registry-Control: 1`、精确 `Content-Type: application/json`；拒 Authorization／service-token headers／内容编码／transfer-encoding。读取完整 EOF 后才解析，最多 512 bytes，声明长度如存在须准确，额外／重复 body 字段拒绝。

| 固定 path | 唯一 body | 私有调用与结果 |
|---|---|---|
| `/registry-control/status` | `{}` | 零参数 intent.status 和 settlement.status；只投影 phase／revision 与有界历史事实；旧 ACK 不补认 |
| `/registry-control/stop/confirmation` | `{}` | 仅零参数 intent.status；必须已有 staged 原操作，生成短期一次性随机确认，不 prepare／分配新 op 或读 PG |
| `/registry-control/stop` | 仅 `confirmation` 字符串 | 核同一 token 指纹／确认／期限后先消费，再核同一 staged op；一次零参数 dispatch；仅接受同 op pending 回执，返回 `DISPATCH_UNCONFIRMED` |
| `/registry-control/observe-original` | `{}` | 先核原 pending；一次零参数 settlement.observe，再核同 op pending 未换；投影历史及仅本次观察写 ACK，不 dispatch |

factory 的私有描述符只接受旧 registry profile＋同一 object／target 和两组**窄方法副本**：intent 仅 status／dispatch，settlement 仅 status／observe。需由未来可信组装代码分别闭包到[现有 intent](registry-stop-intent.mjs)和[现有 settlement](registry-stop-settlement.mjs)的方法；本单元没有这个真实组装。描述符／函数均在第一个 key import await 前同步快照，只读 data property，不执行 getter。这个描述符是内部约束，**不是目标认证证据**，一致的 echo 不能抵御恶意 trusted seam。

请求不能挑目标、profile、op、前后像、SQL、函数／方法、URL／transport、principal、session／generation，也不能传成功／currentness 标志或 bearer 到私有能力。控制入口不持有 prepare／初始登录／激活／发布方法，数据面和 credential holder 不在这个接口中；没有新 Memory API、数据库或并行业务服务。

原始意图和完整十一字段像仍由未改日志持有；本入口只核其非秘密最小回执，不把客户端参数还原成整行像。这里的 observe 对权威 PG 应是原操作只读；底下现有 settlement **会另写私有观察历史**，不是声称它完全无存储写入。本轮两者均未实际运行，原本地 SQLite／PG 证据只保留原范围，不能混称本次端到端接线通过。

## 4. 一次性确认、单次调用与未知

- 确认值为 32 bytes 随机数，只在同源确认响应返回，不落盘／记日志。仅保留其内存值、固定原 op、已验签 token 的 SHA-256 指纹及单调／墙钟期限；不长期保留原 token。新确认替换旧确认；token 换发／过期、原 op／phase 改变、实例重建均不能续用。
- 匹配的确认在任何私有 await **之前**清空并消耗本实例 stopAttempted；即使随后私有 status／dispatch 失败、返回伪成功、op 不符或丢 ACK，都不再确认／重发 stop。并发请求不能重入私有工作。错误确认不获得能力，不自动调用任何其他动作。
- 私有等待抛错／返回无法接受时，只给粗粒度 UNAVAILABLE；原 stop 仍可能已 COMMIT，不能当回滚。调用已明确结束后可由用户另行显式 status／原 op observe；不自动观察／重试／清槽。普通成功 transport 也只承认 pending，不报告停用成功。
- 超时／请求 abort 只结束本入口的等待；没有向零参数能力传 abort／目标等参数，也没有声称取消 PG／DO 或强制回滚。只要已经进入私有调用，该实例 sealed，迟到结果不再被接纳，后续请求不调用私有能力；busy 只在实际异步工作结束时释放，sealed 不解除。
- 若身份／慢 body 已耗尽期限，后续 live 检查阻止迟到私有调用；每个私有 await 后重新核 token／配置期限及墙钟不倒退。非合作 seam／同步 CPU 卡住不具有 JS 强制完成上界。
- 确认和 stopAttempted 只是**易失入口约束**，不是持久幂等／跨进程防重放设施。先 durable pending／sync 后单次 send、未知／重建不清槽不续发仍属于未改原 intent；不能靠重建入口给原 staged／pending 重新发 lease，也不能把这个测试的内存 mock 当其证明。

观察响应严格核有限 history 的序号／phase／outcome／布尔关系和所有原 false flags，数组 getter 不读取。历史 exact COMMIT、`currentRowMatchedWhenObserved` 的旧快照／null、独立当前性保持分开；`observationWriteAcknowledged` 只对应**这次私有观察写**，status 一律 false。缺回执／高 epoch／同样 revoked 均不能由本入口推论原提交或回滚；本轮所谓历史值全部来自明确模拟。

所有响应固定 no-store／no-cache、nosniff、no-referrer、DENY／frame-ancestors none；无 CORS／Cookie／重定向，不回传原 token、原始异常、账号／人类／目标／op ID、key 或十一字段像。失败统一 503／`REGISTRY_CONTROL_UNAVAILABLE`。成功也始终包含 `registryStopConfirmed / authorizationGranted / credentialsPublished / hostedAdmission / independentCurrentnessEstablished / productionControlAuthenticated = false`；这里的 HTTP200 不是生产认证／COMMIT／可靠停用证明，调用者不得把这些否认字段当实现真实 gate 的替代。

<a id="registry-control-entry-verification"></a>

## 5. 实际验证：一轮，不是旧套件累计

已确认现有 Node／npm 命令及 identity／custody 依赖目录；使用 **Node22.22.3**，无安装／升级／Python。此前猜测的模块根 `verify-registry-policy.mjs` 不存在，随后定位到 `credential-custody/verify-registry-policy.mjs` 仅只读复用 runner 模式；不是测试失败，也没有运行该旧 suite。

实际命令：

```sh
# 下列操作实际由 env -i 白名单环境的 Node one-shot wrapper 执行并记录；不是 npm install 或全仓测试。
node --check contracts/identity/cloudflare-access-local/verifier.mjs
node --check services/memory-api/registry-control-entry.mjs
node --check contracts/identity/cloudflare-access-local/control-entry.test.mjs
node --check services/memory-api/verify-registry-control-entry.mjs
node services/memory-api/verify-registry-control-entry.mjs unexpected-argument
node contracts/identity/cloudflare-access-local/control-entry.test.mjs
node services/memory-api/verify-registry-control-entry.mjs
```

四份新 MJS 语法 exit0。两项入口负控（额外参数／缺专用标记）各 expected exit1／stdout0／suite 未启动，不计入 RC20；stderr 分别 648／776 bytes。runner 子进程不继承账号环境；安装网络／监听 tripwire 后才加载 jose／产品模块；独占 0700 临时目录和 0600 随机所有权 marker，清理前核 inode／mode／marker／目录内容及子进程组退出。tripwire 是 Node 进程内保护，不是 OS sandbox。

| 唯一完整新套件轮次 | tests／pass／fail／cancelled | suites／skipped／todo | exit／stderr／signal／外层 error | TAP／wrapper ms | cleanup／timeout／overflow |
|---|---|---|---|---|---|
| 1 | 20／20／0／0 | 0／0／0 | 0／0 bytes／null／null | 750.778993／840.991773 | true／false／false |

stdout **7194 bytes**，SHA-256 `99b1f44a79056502552f795f9b19caa965c188ce7df149d926cb2c61905a7c41`；四源码运行前后相同。没有失败轮、重试轮或为了凑数重跑的旧套件；随后源码复核未修改四源码，直接复用本结果。

| 新测试 | 本次可支持的事实，全部限合成／MOCK |
|---|---|
| RC01–03 | 默认 off、不触及私有输入、严格配置／公共 RSA key、私钥／弱 key／远端键拒绝 |
| RC04–07 | 真正本地 RS256 验签、固定 tuple／时间事实、伪签名／算法／kid／service 标记／重复 JSON／编码／大小负例 |
| RC08–10 | 匹配 ctx 与签名缺一拒绝，不调用 getIdentity；固定路由／POST／同源／CSRF／有界完整 body，不接受选择器 |
| RC11–13 | 零参数状态与安全投影、只有 staged 原操作可确认、一次 transport 仍仅原 pending，所有生产 flags false |
| RC14–16 | 并发单次、替换／过期／token／op／重建绑定、已抛错或伪成功仍消耗确认、不清 pending／重发 |
| RC17 | 调用后 timeout／abort、模拟迟到返回不能解除 sealed，不当 rollback 或真实取消 |
| RC18–20 | 显式原 op 观察及历史／ACK 区分，固定能力快照／getter拒绝、慢 body取消／时间变化不迟发、坏投影粗粒度拒绝 |

事实行：`request_response_only=true`、`private_capabilities_mocked=true`、`local_synthetic_signatures=true`；网络尝试 **0**、完整身份读取 **0**、mock private calls **69**。69 不是数据库调用数或可靠停用次数。`auth_started / http_listener_started / do_runtime_started / database_started / hyperdrive_started / cloud_access / production_control_authenticated / registry_stop_confirmed / authorization_granted / credentials_published / hosted_admission / independent_currentness_established` 全 false。

四份运行源码指纹（不是依赖完整审计或签名公钥来源证据）：

| 路径 | bytes | SHA-256 |
|---|---:|---|
| `contracts/identity/cloudflare-access-local/verifier.mjs` | 6756 | `14bdd7015836d9a037fcc31e41057fa943d7d59d139607f11cb8f0acb71a3ced` |
| `services/memory-api/registry-control-entry.mjs` | 14155 | `d8d0dd3b8f2c47f3ed32477bb6d1e78ac1a28ccbc78c91abc97a06c798ce3c9b` |
| `contracts/identity/cloudflare-access-local/control-entry.test.mjs` | 30292 | `8d3e9800561b006d888479de73ec8fff354b18b7680fc62599d54f4f5cb3274e` |
| `services/memory-api/verify-registry-control-entry.mjs` | 6596 | `75732cf216d32f4e166fbb924d0ac4bed04f667f41c96190daf6d26058a4ee36` |

## 6. 保全、交付和未完成停点

运行前保存本模块／identity／memory 契约／workflow 共137个既有 tracked 文件的 bytes／mode／SHA；本次前向更新的两份模块文档外，其余135个逐项保持；两份旧文档及 PROJECT_STATE 的原正文完整保留。Git diff 限定八路径，依赖／旧 SQL／intent／observer／settlement／bootstrap／custody／旧 verifier／原业务契约／冻结报告／工作流均不改。RGS20／RGI17／RS17／RB15／RP16／RG12／V17、原 B／native／strict／P01–P12／恢复模型／CI 均未重跑，不和 RC20 混计。静态链接／片段／UTF-8／LF／mode、历史保留、源码指纹与增量凭据形状检查在提交前核对。

固定分支独立 commit／普通 push，原 PR7 OPEN／Draft／base main、6977 bytes 原正文保留，本单元一次评论并精确回读；实际 SHA／评论以 Git／GitHub 为准。不重复 e0／f68／c78 或更早的已完成交付，不 Ready／合并／部署，不 main／force-push。

**未访问／未改变：** 无云连接器或 Cloudflare／Supabase 真实账号／项目、配置／用户 session／业务记忆／JWT／JWKS／key／Secrets／日志／账单；无实际登录／refresh／目标请求／数据库操作、资源／CA／binding／Hook／ACL／Data API／付款／套餐／部署或 CI。app 开启不扩权，旧一次性许可不续用；公开问询仍 `MANUAL_HANDOFF_PAUSED_UNCONFIRMED`，不查／不补发／不换渠道／不派用户查帖。

**下一本地依赖：** 受信宿主的窄能力组装、真实原 intent／settlement 的有界集成仍未实现或验证；不要把本次显式 MOCK 替换成一个返回成功的 Hyperdrive adapter 后称已接通。没有 Wrangler／默认 Worker 导出、Static Assets／UI、DO namespace／binding、Hyperdrive／PG connector、部署或 recovery API；也未证明实际人类明确确认、不可信模型／同源脚本不能驱动操作。

**真实准入继续按[原清单](REGISTRY_CONTROL_ADMISSION.md#control-admission-acceptance)逐项独立批准／验证：** 全路由 Access 与唯一人类来源、实际最小 ACL／RLS／成员边／旧入口、双配置禁缓存、预期 CA／主机名、事务局部设置／锁／实际 COMMIT 与未知 ACK／无隐式重放、独立当前头／连续性／旧执行者排除及可运营性。原账号 Zero Trust 状态仍未知，Free 首次 onboarding 要付款信息仍是停点，不代开／绑卡／升级／宣称总价0。新账号／凭据／资源／费用动作须集中给出具体影响、推荐、验证／失败停止和工具安全投影再获批准，不索要 token 或让用户猜安全参数。

初始 session 来源／唯一 holder、安全交接／publication／registry profile refresh、Hook／普通登录兼容和完整用户授权接线仍分开。sealed-unreleased 不发布；可靠停用仍须覆盖入口下可信撤销实际 COMMIT 且精确结算可确认，ban／logout／JWT≤300秒／Access session 期限不产生全系统固定停用上界。整个 PI-1／PI-2、十一操作及单一伙伴／壁纸世界体验没有因此验收。

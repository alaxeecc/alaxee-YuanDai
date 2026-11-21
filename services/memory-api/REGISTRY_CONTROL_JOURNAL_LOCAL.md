# 控制入口接通原日志：本地 Worker／SQLite 集成

> **后续独立数据库单元：** be5交付闭环后，用户另准[标准驱动／双原生本地binding到全新PG的切片](REGISTRY_CONTROL_DATABASE_LOCAL.md)，新RCD01–09首轮9／0／0cancelled／0skipped／exit0，cleanup=true；原SQL／日志／observer／本文RCJ测试和证据未改、不重跑。实际CloudflareSocket及COMMIT／未知ACK只证明新本地模型；不把本文RCJ的MOCK传输追认为真实PG，也不把新模型称托管Hyperdrive／真实Access或准入。保全范围误读7份既有数据文件字节做摘要及已批准的模块白名单收尾，在新说明如实记录；原pending／sealed-unreleased及生产flags不变。以下正文完整保留be5原范围与两轮失败。

> **`LOCAL_JOURNAL_WIRING_VERIFIED / SYNTHETIC_ACCESS_AND_MOCK_DATABASE_TRANSPORT / HOSTED_ADMISSION_NOT_ESTABLISHED`。**
> 默认关闭的本地入口现已通过实际隔离 control Worker／原生私有 DO RPC，调用**未改的原 intent／settlement 日志和真实本地 SQLite**。最终新套件 RCJ01–13：**13pass／0fail／0cancelled／exit0／11278.54983ms，cleanup=true**。
> **Access 身份／直接 ctx 仍为合成；外部数据库传输和观察事实仍为明确 MOCK。没有运行 PG／Hyperdrive 或真实认证，不是端到端数据库、可靠停用、独立当前性或生产准入证明。** 原 pending／十一字段原像／sealed-unreleased、原用户授权及 B／native／strict／允许在途窗口保持。整个项目及 main 仍未部署、处初始调试。

<a id="registry-control-journal-scope"></a>

## 1. 批准、基线与本单元范围

用户此前明确选择 `registry_control_source_candidate → approve_local_control_source_candidate`，允许 Access＋隔离控制 Worker＋双禁缓存 Hyperdrive 这个**不同的默认关闭仓库内候选**的 stop／status／原 op observe 实现与针对性验证。本次继续及测试后“按推荐继续”只沿用这一有界本地范围与常规复核／Draft 交付委托，不新增真实账号／数据／凭据／资源／费用／部署／独立恢复许可。

父提交 `481823130af3d2f5be6b40231c0633309f73f1b7` 已交付[入口边界及 RC01–20](REGISTRY_CONTROL_ENTRY_LOCAL.md)；那一轮为合成签名／ctx、Request／Response 和 **MOCK 私有能力**，不是本次原生日志接线证据。原交付已闭环，不重发或修改其评论。固定分支 `arena/07d7ea5f-alaxee-personal-intelligence`；本地／origin／PR7 head 在本单元开始为父 SHA，工作区原 clean，PR7 OPEN／Draft／base main，main 核值 `d9e86795448bd8e58a1a87043acf71703ef8dd9a`。误合并基线保留，不视为阶段验收。

先只读核治理／阶段、入口／原日志／已有本地 fixture 和 runner，再实现本单元六份新 MJS、一份新说明，并前向整合 PROJECT_STATE／模块 README／入口说明／控制准入说明，共十一条路径。没有修改原入口、Access verifier、intent、settlement、observer、SQL、bootstrap／custody、旧测试、依赖／lock 或 workflow；不重跑旧套件，也不伪装一个返回 ready 的 Hyperdrive adapter。

| 新文件 | 实际作用 |
|---|---|
| [registry-control-journal-worker-fixture.mjs](registry-control-journal-worker-fixture.mjs) | **仅本地测试**的隔离 control Worker 和 SQLite DO；实例化原日志，四个固定零参数能力通过原生 DO RPC 调用；合成 ctx，不是可部署身份入口 |
| [registry-control-journal-driver-fixture.mjs](registry-control-journal-driver-fixture.mjs) | 仅 guarded getWorker 测试驱动；可信 setup／快照／drain 与控制请求分开，不把 prepare 暴露给控制入口 |
| [registry-control-rpc-value.mjs](registry-control-rpc-value.mjs) | 仅供固定可信私有 RPC 的有界 DTO 快照与结果生命周期清理，不是来源认证或通用用户输入转换器 |
| [registry-control-journal-fixtures.mjs](registry-control-journal-fixtures.mjs) | 独占临时目录、实际 Miniflare／workerd／SQLite 与重建、内存 RSA／合成 token、两个精确 URL 的**模拟数据库传输**、持久行／出站计数与清理 |
| [registry-control-journal.test.mjs](registry-control-journal.test.mjs) | RCJ01–12 实际本地运行时／日志集成；RCJ13 单独验证新快照边界及合成 disposer 反例 |
| [verify-registry-control-journal.mjs](verify-registry-control-journal.mjs) | 无参数 one-shot runner；依赖版本／源码 hash、白名单子进程、限时／限输出／进程组、测试发现／范围及独占目录清理核验 |

## 2. 接线的可信边界和实际运行路径

本地测试路径：**内存合成 RS256 token＋显式合成直接 ctx → 实际隔离 control Worker 内的原 entry factory → 固定窄闭包／原生 DO RPC → 实际私有 SQLite DO 内的原 intent／settlement → 两个精确拦截的模拟出站动作**。这里没有真实 Access 登录，也没有把 Access ctx 或 token 传进 DO；`getIdentity()` 在 fixture 中为抛错／计数方法，最终读取数为 0。

控制端仅组装原 registry profile、原生 singleton object ID、固定 target 和四个闭包：intent.status／dispatch、settlement.status／observe。闭包不接受参数；DO 只接受由该接线代码创建的固定 `{profile, objectId, targetId}` 服务端 envelope，逐项匹配后才调用原日志的零参数方法。这些对象／配置／binding 和运行时仍属 TCB，形状相符不是恶意宿主的来源证明。普通调用者不能选择目标、principal、SQL、方法、transport、op 或前后像。

测试 setup 是**另外的可信驱动操作**：只在新 DO／新表的同一原 intent 实例 prepare 一次十一字段 before image，原语自行生成原 op／固定 revoked＋epoch+1 后像。控制入口从来没有 prepare 能力。已有 empty／staged／pending SQLite 的实际 runtime 重建不恢复分配或 dispatch lease；不能为通过集成测试而重建／重 seed、换 op 或给原日志新增恢复许可。

持久化和模拟传输之间有两层检查：

1. 原日志仍执行真实 `transactionSync`／`storage.sync()`；fixture 在真实 sync 之后记阶段，再按测试需要**合成丢 ACK／600ms 延迟**。这不是真实磁盘失败或云复制证据。
2. stop／observe 出站前检查最近对应 sync 已到 pending／observing、原 op 相同。Node 的固定拦截器另读实际 SQLite，逐项核原 target／op／十一字段前后像；观察还核本次序号和完整 `intent_image`。只有两个固定 `.synthetic.invalid` URL／POST 可出站，其他动作拒绝并计数；control Worker 和 driver 不允许出站。

拦截器返回的 HTTP200／`synthetic_transport_completed`、UNRESOLVED／MATCH／DIFF 是**测试构造值**。没有执行 stop SQL、原 observer 的 PG 事务或任何真实 COMMIT。MATCH／DIFF 测试只验证原结算日志／入口如何保留和投影这些值，不把它们称为已观察数据库事实。

测试中的 HTTP fetch 只用于 guarded getWorker 驱动；普通默认 Worker／control HTTP／DO fetch 均 404。没有生产默认入口、Wrangler、真实 DO namespace／binding、UI、Hyperdrive／PG connector 或新的业务 API。Miniflare 的本地测试监听和 Node tripwire 不构成公网入口或 OS sandbox。

<a id="registry-control-journal-rpc-regression"></a>

## 3. 真实接线暴露的两个边界问题；没有放宽原校验

**第一次完整运行不是成功证据：12 项仅 2pass／10fail。** 绝大多数在 confirmation 503 停止，stop／observe 模拟桥接均 0。诊断 1 显示签名／ctx 后已进入原生 intent.status，原行不变；当时仍未区分方法错误、返回值或入口校验，不把它误报为身份失败。

诊断 2 仅记录无 token／身份／op／像值的粗类型元信息，实际 status 返回的是 plain object，原字段外另有一个 own `Symbol.dispose` 函数。原入口用 `Reflect.ownKeys` 做精确 DTO 校验，因这个运行时结果生命周期元数据而拒绝；不是要接纳更多业务字段或认证标志。诊断临时字段随后全部从新 worker fixture 移除。

新快照模块仅在固定可信 RPC 接线处处理这个边界：

- 必须有 own data-property `Symbol.dispose` 函数；不读取其 getter，不将这个符号称为 runtime／人类／目标来源证明。
- 只跳过已核的**根部这一项**生命周期元数据；其他 symbol、业务 getter／function、隐藏字段、非普通对象和无效 primitive 均拒绝。不用 JSON.stringify／toJSON 静默过滤坏值。
- 业务字符串键全部保留，再交给**未改入口**的精确字段／原 false flags 校验；不能通过丢掉 unexpected 字段或把 true 改 false 来制造成功。
- 有界深度 8／节点 4096／数组 64／对象 own keys 33／键长度 64；所有键和值字符串的 UTF-8 合计最多 32768 bytes，编码前也限长度。复制后深冻结，既不暴露原 RPC 结果，也不保留其后续变更。
- 已取得可信 data disposer 后，不论快照成功还是业务形状拒绝都调用一次；disposer 异常也只给粗粒度 UNAVAILABLE。该可信回调／运行时仍属 TCB，不能用它沙箱化恶意同进程代码。

**只加快照仍没有修完：第二轮 13 项为 3pass／10fail。** confirmation 已能返回，但后续跨请求复用先前捕获的 DO stub 的接线没有正常推进，stop／observe 仍 0；RCJ13 快照反例通过不等于日志集成通过。随后只在新接线中改为：每次固定能力调用都从原 namespace／同一 singleton 取得新的 stub，不跨请求缓存该 stub；固定 profile／object／target 和原日志实例资格不变。一次有界诊断 4 见 confirmation／stop／status 均200、原 staged→pending、同原像且只有1次模拟 stop；最终完整第三轮通过。

这证明的是所测试版本下这种生命周期接线可工作，**没有记录／公开原始 RPC 异常或审计内核根因，也不声称已证明“dispose 必然使所有 stub 失效”**。没有修改原 entry／身份 verifier／日志来绕过问题。

补充诊断不计套件轮次：诊断 3 的运行结果没有在清理断言前持久记录，结果保持 UNKNOWN；Node 退出后仅见本次 owned Miniflare cache／workflows 临时目录残留，无 workerd／esbuild 进程。单独核父／root inode、uid、mode、marker、有限无 symlink 树后完成只针对该目录的清理，不扫其他目录。此前 eval 诊断还曾被无参数 guard 拦截于 runtime 前，其 marker-only 目录也已单独所有权核验清理；没有削弱 guard 或当测试通过。

<a id="registry-control-journal-verification"></a>

## 4. 实际验证与全部三轮

现存依赖版本：Node **22.22.3**、Miniflare **4.20260730.0**、workerd **1.20260730.1**、esbuild **0.28.2**、jose **6.2.17**。无安装／升级／lock 变更或 Python。实际命令由 `env -i` 白名单 Node one-shot wrapper 执行并独占记录：

```sh
node --check services/memory-api/registry-control-journal-worker-fixture.mjs
node --check services/memory-api/registry-control-journal-driver-fixture.mjs
node --check services/memory-api/registry-control-journal-fixtures.mjs
node --check services/memory-api/registry-control-journal.test.mjs
node --check services/memory-api/verify-registry-control-journal.mjs
# 新增 RPC 快照及实际改变的源另做语法检查；没有因此重跑旧测试。
node --check services/memory-api/registry-control-rpc-value.mjs
node services/memory-api/verify-registry-control-journal.mjs unexpected-argument
node services/memory-api/registry-control-journal.test.mjs
node services/memory-api/verify-registry-control-journal.mjs
```

初始五源及后续改变源的语法检查均 exit0。额外参数／缺专用 marker 的两项启动负控各 expected exit1／stdout0／suite 未启动；stderr657／748 bytes，单列不计13项。最终源变化后只检查改变源，未重跑无变化的旧套件。

| 完整新套件轮次 | tests／pass／fail／cancelled | exit | TAP ms | wrapper ms | stdout bytes／SHA-256 |
|---|---|---:|---:|---:|---|
| 1：原始接线 | 12／2／10／0 | 1 | 6055.37511 | 6169.811509 | 15692／`7231ef90ce0bffefcb0b14a073bd365fb72dc1127eef2a6b9e310c2815172ed0` |
| 2：快照＋新增 RCJ13，仍缓存 stub | 13／3／10／0 | 1 | 6970.305653 | 7071.2537680000005 | 15345／`63f9f1a67ecaec9d4c1c5871697be7fa4ca96b930bec39daa0189609ad83e0b3` |
| 3：每次能力调用取得固定 stub，补根数组清理反例 | **13／13／0／0** | **0** | **11278.54983** | **11368.235785** | **6547／`8ed6d5178ce06418e182a5cdbaf08629677d945d35ef1db5b95737c08e07df64`** |

三轮各 suites／skipped／todo=0，stderr0，signal／外层 error=null，cleanup=true／timed_out=false／output_overflow=false；各运行前后所列源码 hash 一致。不是累计38项通过，也不将诊断或先前 RC20／RGS20 等相加。原 RCJ01–12 的前 **17949 bytes** 始终不变，SHA-256 `0d51e407088fd90bbc869c8727eb9933ba83b6a6e5454b16406348257af9f6b3`；只追加 RCJ13 并完善其根数组反例，没有删掉或降低原失败断言。

前两轮 runner 在已记录 test_exit1／cleanup 后，又因正向桥接数为0给出 generic assertion failure tag；那不是原控制路径根因。最终 runner 先明确检查 `RCJ_TESTS_FAILED`，仍保留正向桥接计数断言并加具体标签，不以修改报告器让测试变绿。

| 最终新测试 | 本轮实际支持的有限事实 |
|---|---|
| RCJ01 | 默认关闭／缺直接合成 ctx／坏请求不进入私有原日志；三种普通 HTTP 路径404 |
| RCJ02 | 实际 Worker 验合成 RS256、原 pending／真实 sync 在模拟 send 前，显式观察另表写入，原意图逐字段保留 |
| RCJ03 | 一个确认并发时只能进入一次原 dispatch／模拟 send；busy 期间其他请求不再进私有能力 |
| RCJ04 | 真实 pending sync 后合成丢 ACK，无 send；实际 runtime 重建保留原行，仅显式原 op 观察 |
| RCJ05 | 已有 empty／staged／pending SQLite 重建均不恢复 prepare／dispatch lease，旧确认无效，不分配替代 op |
| RCJ06 | 模拟观察 envelope 错 op 时留 observing／原像，原实例及实际重建不覆盖／重观／重发 |
| RCJ07 | 模拟 MATCH 后 DIFF 分别持久，旧历史不抹除；status／重建不补认旧写 ACK，不授予当前权限 |
| RCJ08 | control 等待超时 seal，但 DO 观察可迟到 recorded；不是返回 ACK／取消／回滚证明；重建仅读历史 |
| RCJ09 | 私有 status 迟到时不再 dispatch；重建 staged 不续原 lease |
| RCJ10 | 固定 server envelope／target／object 不符在原方法前拒绝，浏览器选择器不能改目标 |
| RCJ11 | 已调用原 dispatch、pending sync 后合成 ACK 延迟超过 control 期限，DO 仍可随后发送**一次**；seal／重建不重放 |
| RCJ12 | 真实 recorded sync 后合成丢 ACK，当前原实例不补认；重建 status 只读，新的显式观察只追加同原 op 的新序号 |
| RCJ13 | 可信根生命周期符号清理一次；其他 symbol／getter／function／隐藏值／环／越界拒绝，业务额外键保留，getter／toJSON 不执行，失败含 disposer 错误不泄漏原异常 |

最终计数：**26 次 runtime 启动**（含重建，不是26项测试）；**8 次模拟 stop 桥接／8 次模拟 observe 桥接**，不是 SQL／COMMIT／可靠停用次数。open_runtimes／network_denials／unexpected_outbound 最终0；完整身份读取0。前两轮分别启动15／17次，桥接均0。

范围事实为 `actual_isolated_control_worker / actual_original_journals / synthetic_access_identity / external_transport_mocked = true`；`private_capabilities_mocked / public_http_entry / real_auth / database_started / hyperdrive_started / cloud_access / production_control_authentication / registry_stop_confirmed / credentials_published / authorization_granted / hosted_admission / independent_currentness / duration_bound_proven = false`。RCJ13 的 disposer 是单独合成反例，不改变原日志能力确实走原生 RPC 的事实，也不当运行时来源认证。

最终六份新运行源码（运行前后相同；不是完整供应商审计）：

| 路径（`services/memory-api/` 下） | bytes | SHA-256 |
|---|---:|---|
| `registry-control-journal-worker-fixture.mjs` | 9022 | `bd3f1468b4c609f18d870af5b56298c78d9e500d8df84e03c1e370c1afad5bed` |
| `registry-control-journal-driver-fixture.mjs` | 1237 | `b4341e5be67781462739d0b2e240e119bfb42a0a00ecaa98e8ecae52e56905b6` |
| `registry-control-journal-fixtures.mjs` | 13020 | `40c4226f09ff328212a5005d9e5d8df3d9e12e0e6c82ac7bde7a1783e890f33a` |
| `registry-control-journal.test.mjs` | 21256 | `4296792ef8938f43b8cd58b563a0d484ed3c1d26e481b8278a196fec85835659` |
| `registry-control-rpc-value.mjs` | 2956 | `e97974f8809f644358f82e84828210113c86e908e715533d78b08e35cbb7f051` |
| `verify-registry-control-journal.mjs` | 7948 | `eab80d027b59d1e3292ce1db279cd1c07fe71d049c675495dd2872bf9fb4e0da` |

各轮／诊断独占证据位于 ignored `services/memory-api/node_modules/.registry-control-journal-*`，不提交机器输出、临时目录、token 或 key。它们可能不随 workspace snapshot 保留；本文记录必要投影与指纹，不在缺失时重造旧结果／重跑旧 suite／重发已关闭交付。

## 5. 保全、Draft 交付及下一真实停点

运行前142个既有 tracked 文件的 bytes／mode／SHA 已保全；实现／测试后全部仍匹配。文档阶段只前向整合其中三份模块文档，其余139个保持；PROJECT_STATE 原正文也保留。旧 SQL／入口／verifier／intent／observer／settlement／bootstrap／custody／业务契约／旧测试／依赖与锁／workflow／冻结报告不改。最终仅文档及静态核对，不为文档再跑已经通过且无变化的运行源码；RC20、RGS／RGI／RS／RB／RP／RG／V、B／native／strict／P01–P12／恢复模型／CI 均未重跑。

当前固定分支独立 commit／普通 push，原 [Draft PR7](https://github.com/alaxeecc/Alaxee-Personal-Intelligence/pull/7)一次本单元交付评论并精确回读，6977bytes 原 PR 正文保持；实际 SHA／评论以 Git／GitHub 为准。不 main／force-push、Ready／合并或部署，不重复父481或更早已闭环交付。

**未访问或修改：** 无云连接器或 Cloudflare／Supabase 真实账号／项目、配置／用户 session／业务或记忆、JWT／JWKS／key／Secrets、日志或账单；无真实登录／refresh／数据库／目标请求、资源／CA／binding／Hook／ACL／Data API／付款／套餐／部署或 CI。仅新临时本地 SQLite 含合成测试资料。app 开启不扩权、旧一次性许可不续用；公开问询继续 `MANUAL_HANDOFF_PAUSED_UNCONFIRMED`，不查询／补发／换渠道或派用户查帖。

**下一本地依赖先做有界可行性收口：** 检查现有依赖／原 observer 在 Worker 中的窄数据库传输接线、两条 stop／observe 能力隔离和可验证的失败停点；不把 Node 私有 MOCK 拦截器改名 Hyperdrive 就称完成，也不先接真实账号碰运气。实际 PG／Hyperdrive 事务、COMMIT／未知 ACK／无隐式重放尚未在本接线上建立；需要改变原确认语义或新的资源／权限时必须集中提出具体影响、推荐、验证和失败停止，再取得明确决定。

**真实准入继续按[原清单](REGISTRY_CONTROL_ADMISSION.md#control-admission-acceptance)独立核验／批准：** 全入口 Access／唯一人类来源与明确动作确认；最小 caller／NOLOGIN definer／RLS／默认 grants／全部旧入口；双 Hyperdrive 显式禁缓存／预期 CA 与 hostname／事务锁／实际 COMMIT 和无重放；独立当前头／连续性／旧执行者排除、恢复及运营成本。原账号 Zero Trust 状态未知，Free 首次 onboarding 要付款信息仍为停点，不代开／绑卡／升级或宣称总价0，不索 token，不让用户猜 SQL／安全参数。

初始 session 来源／安全交接／唯一 holder、registry profile refresh／publication、Hook／普通登录兼容及完整用户授权接线仍分开，sealed-unreleased 不发布。历史精确 COMMIT、当时行匹配和独立当前权限不合并；ban／logout／JWT≤300秒／Access 期限不产生全系统固定停用上界。整个 PI-1／PI-2、十一操作与同一伙伴／壁纸世界体验均未因此验收。

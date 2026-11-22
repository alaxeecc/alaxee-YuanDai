# 控制入口到真实临时 PG：标准驱动的本地切片

> **`LOCAL_PG_BINDING_MODEL_VERIFIED / SYNTHETIC_ACCESS / HOSTED_ADMISSION_NOT_ESTABLISHED`。**
> 新 RCD01–09 首轮 **9pass／0fail／0cancelled／0skipped／exit0／17039.920263ms，cleanup=true**。实际隔离控制 Worker／私有 DO RPC／原日志和 SQLite，经标准 **pg／pg-cloudflare／CloudflareSocket＋两个原生本地 Hyperdrive binding 模型＋仅转发 PG 字节的 loopback→Unix relay**，到全新自有 PG17.11。不是把旧 Node SQL／HTTP MOCK 桥改名 Hyperdrive。
> **这不是托管 Hyperdrive、禁缓存／TLS／池／无隐式重放、真实 Access 或生产可靠停用的准入证明。** 原 pending／完整十一字段原像、同实例 lease／sealed-unreleased 及用户权限／B／native／strict／允许在途窗口不变；所有生产认证／停用／授权／发布／独立当前性 flags 仍 false。整个项目及 main 仍未部署、处初始调试。

<a id="registry-control-database-scope"></a>

## 1. 批准、基线与保全范围纠正

前置 [be5 日志接线](REGISTRY_CONTROL_JOURNAL_LOCAL.md)已经交付：提交 `be5bfffb85091661a88fbfb86e4d7dec35e30019`，[评论 7054956833](https://github.com/alaxeecc/Alaxee-Personal-Intelligence/pull/7#issuecomment-7054956833)一次 POST／独立精确 GET 闭环。不重新提交、推送、评论或运行该单元；其 RCJ13／两轮失败仍只属于原 MOCK 数据库传输范围。

随后只读可行性复核完成，用户明确选择 `registry_control_database_local_slice → continue_recommended`：允许最小新本地数据库接线及针对性测试，**仅全新合成临时 PG、两个固定私有本地 binding、stop／observe、真实事务 ACK／丢 ACK 后不重发**。原 SQL／日志／observer／旧测试和证据保持，不接真实账号、资源或部署；标准驱动路径若失败就保留错误并停，不换自定义驱动。固定分支仍为 `arena/07d7ea5f-alaxee-personal-intelligence`，本单元父 HEAD 为 be5；未切换／新建分支。

**本轮有一项必须保留的范围问题：** one-off 保全 wrapper 误把全部 363 个 tracked 文件作为哈希输入，前后各一次读取了其中 **7 份既有资料／事实／模型登记数据文件的字节**。没有解析、显示或修改它们，内容未写入证据、测试库或远端；只在 ignored 本地 pretest 记录中存了路径／大小／SHA。**计算摘要仍是读取，不能称本轮“没有接触既有数据”。** 没有另行读取 `machine_id.txt` 或调用凭据接口；未检查这七份文件的内容，不能据摘要保证其中无敏感信息。测试 PG 的输入全部来自新合成 fixture，不将保全哈希当授权或数据库输入。

发现后暂停收尾并如实报告；用户通过实际按钮选择 `registry_control_database_scope_containment → continue_recommended`，只准**模块白名单静态复核、如实文档和当前分支 Draft 交付**，不是扩大数据权限。不再读取／哈希 `data/`，不重跑已通过测试，不调用真实账号或创建资源。后续 QA 先按模块路径筛选旧摘要记录，再读取明确允许的模块源码／合成契约／说明／manifest；不再全仓读取。新范围事件记录与原证据均留在 ignored 目录，不进入 Git，也不在 PR 中附数据内容或数据摘要。

## 2. 新文件和实际路径

| 新文件（本目录下） | 作用 |
|---|---|
| [registry-control-database.mjs](registry-control-database.mjs) | 默认关闭、固定 profile／object／target 的可信协议接缝；stop 最多一次，严格前后像／结果，实际 COMMIT 和关闭后才完成传输；observe 复用未改原 observer |
| [registry-control-database-worker-fixture.mjs](registry-control-database-worker-fixture.mjs) | 仅本地新 SQLite DO，组装原 intent／settlement、两个固定原生本地 binding 的标准 pg Client；复用原隔离 entry／RPC 快照，不转发 Access ctx |
| [registry-control-database-fixtures.mjs](registry-control-database-fixtures.mjs) | 独占临时目录／原 Unix-only PG helper／原样 SQL 安装、临时 caller、原生本地 binding、raw-byte relay／受控 ACK 故障和实际 runtime 重建；无 SQL 响应 MOCK |
| [registry-control-database.test.mjs](registry-control-database.test.mjs) | 九项独立新测试；第一项失败即停止后续尝试，后续标为 skipped，runner 不会将其算通过；本轮 skipped 实际为 0 |
| [verify-registry-control-database.mjs](verify-registry-control-database.mjs) | 无参数 one-shot runner：固定依赖／源码指纹、白名单子进程、限时／限输出／进程组、发现数／scope 和独占目录清理核验 |

另新增本文，并仅前向补 PROJECT_STATE、模块 README、原 journal／entry／admission 说明，保留旧正文。原实现、SQL、测试、依赖／lock、工作流和冻结报告不改。

实际本地路径：**内存合成 RS256 token＋合成直接 ctx → 原 entry 所在隔离 Worker → 原固定四个零参数闭包／原生私有 DO RPC → 原 intent／settlement＋实际 SQLite → 新固定协议接缝 → 标准 CloudflareSocket → LOCAL_STOP_DATABASE／LOCAL_OBSERVE_DATABASE → 两个 owned loopback byte relay → 原 helper 的全新 Unix-only PG**。

- 仅 DO worker 拥有两个 binding；control worker／driver 没有它们，普通调用者不能选择 URL、SQL、角色、目标、方法、transport、op 或像。真实 Access／人类来源仍未实现，`getIdentity()` 不用于补读档案。
- 另一个 guarded 测试驱动只在全新原实例 prepare 一次；控制入口没有 prepare／reset／seed／替代 op。已有 empty／staged／pending 不恢复 lease 的原代码未改，本轮实际验证 pending 的 runtime 重建不续发。
- pg 使用官方包的 `workerd` 条件和原 stream 选择；esbuild 只解析既存固定 pg 路径，**没有替换 pg stream、注入 `stream`／自定义 connection 或复用历史 TLS probe**。构建核包含原 pg-cloudflare 和 `cloudflare:sockets`；实际连接构造器逐次检查为 `CloudflareSocket`，不是 Node Socket。
- 原 [cluster helper](../../contracts/postgres/cluster.mjs)保持 `listen_addresses=''`／host reject／Unix0700。新 relay 只把本次 loopback 字节转到本次 Unix socket；不执行 SQL、不返回伪 DataRow。它解析后端 frame 仅用于记录非秘密 command tag／受控丢 ACK 或暂扣 ACK，不保存认证或行数据。
- 两条本地模型的前／后通道显式本地无 TLS；随机临时密码只在内存和 owned PG cluster 中。**这不是关闭生产 TLS 校验的许可或生产连接配置**，未改任何原直连／CA／hostname 断言。本地模型也没有提供可验的托管缓存／连接池开关；不伪造 `caching_disabled` 属性或托管配置。
- 原 SQL 安装保持空登记／空回执；可信 fixture 随后只在新库插入随机 target／合成登记，临时将原两个 LOCAL caller 设 LOGIN。没有 SET ROLE 冒充 `session_user`，没有改原 SQL 的字面 caller／NOLOGIN definer／ACL／RLS／原锁 `(1446972231,2)`。这不是生产 ACL 全覆盖审计。

## 3. 事务、未知和历史的不同边界

stop 之前，原 intent 已把原 op／target／完整十一字段前后像变为 pending 并完成真实 SQLite sync；新接线再核当前阶段／原 op 与最近 sync。新协议只发 `BEGIN ISOLATION LEVEL READ COMMITTED`、固定 local timeouts、原 `stop_gateway` 的参数化 SELECT、一次 COMMIT，最后关闭连接；函数返回必须是精确原像和 `STOP_APPLIED_IN_CALLER_TX`，**仍不代表 COMMIT**。

stop 的同实例发送资格在任何可失败 validation／connect 前消耗；没有 Pool、重连、重试、备用 binding 或 replacement op。COMMIT tag 未收到、关闭未知、超时或异常只返回粗粒度失败；即便完整 transport 成功，原日志也只给 `DISPATCH_UNCONFIRMED`，原 pending 逐字段不变，不清槽／发布。

observe 先由原 settlement 另表持久 observing／序号／原 intent_image 并 sync，才调用未改 [observer](registry-stop-observer.mjs)。它自己的 `READ COMMITTED READ ONLY`／共享锁／精确参数／有界严格结果、**自己的 COMMIT tag 和 session 关闭确认**全部完成后，才能向原 settlement 返回绑定的观察事实并记录。observer COMMIT ACK 丢失时不把 SELECT 内容当已确认观察；原 observing 及 pending 跨重建保留，不自动重观或重发 stop。

writer ACK 故障由 relay 在收到**真实 PostgreSQL COMMIT CommandComplete**后、转发给 Worker 前断开两端；Worker 的 COMMIT 因 `Connection terminated unexpectedly` 失败，另一个实际会话见原回执／后像。显式 observe 可另记历史事实，但不“补认”原 send ACK。observer 的 ACK 故障同理；这是**真实本地 COMMIT 后的合成 wire 故障**，不是物理掉电／磁盘／复制或公网自然故障。

RCD07 则在真实 stop SELECT 的 CommandComplete 到达 relay 后暂扣 ACK，让新协议的本地期限先到；本次随后不调用 COMMIT，关闭仅为 best-effort retirement，释放延迟响应／drain／实际 runtime 重建均不复用发送资格。测试中旧行／无回执和后来的 UNRESOLVED 仍不构成“timeout 必定回滚”的证明。**已调用的私有工作可能迟到，超时不是远端取消；更不改变原 RCJ11 在已调用 dispatch／延迟 pending sync ACK 后仍可发送一次的语义。**

历史精确 COMMIT、观察时行相同、独立当前主库／当前权限分开。RCD08 实际 MATCH 后推进登记，再实际 DIFF，分别保存且旧历史不抹除；所有生产 flags 恒 false。无回执、同 revoked 行或高 epoch 仍不能证明原 COMMIT／rollback，更不能给重发、清 pending 或发布权限。

<a id="registry-control-database-verification"></a>

## 4. 实际命令、结果和证据指纹

现存版本：Node22.22.3、pg8.23.1、pg-cloudflare1.4.1、embedded-postgres17.11.0-beta.19（实际引擎17.11）、Miniflare4.20260730.0、workerd1.20260730.1、esbuild0.28.2、jose6.2.17；**无安装／升级／lifecycle／lock 变更或 Python 调用**。原 PG preparation 只在新测试启动时核原十四项 package-local library symlink／可执行文件；不改变原 helper。

由 `env -i` 白名单 wrapper 执行并独占记录：

```sh
# 五份新 MJS 各 node --check，均 exit0；只做语法，不启动 runtime。
node services/memory-api/registry-control-database-fixtures.mjs
node services/memory-api/verify-registry-control-database.mjs --forbidden
# 上述两项启动负控各 expected exit1／stdout0，分别缺 marker／多参数，suite 未启动。
node services/memory-api/verify-registry-control-database.mjs
```

**只有一轮新完整套件：RCD01–09，9／9／0／0cancelled／0skipped／0todo／exit0。** TAP **17039.920263ms**，外层 wrapper **17155.036733ms**。stdout **24189bytes／SHA-256 `28d962b480e0399c917d72155832559b1dc137797b77df65520198b603b47892`**；stderr0，signal／外层 error=null，cleanup=true／timed_out=false／output_overflow=false。五份新运行源码和既有模块／旧证据运行前后摘要相同；文档／静态收尾不再运行这轮，也不累计旧 RCJ13／RC20／RGS20 等计数。

| 新测试 | 仅本轮实际支持的事实 |
|---|---|
| RCD01 | 默认关闭不查看 connector；固定绑定／getter 拒绝；无效 send 也不恢复一次性资格或建立连接 |
| RCD02 | 实际完整本地路径；pending／真实 sync 在连接前；writer COMMIT／end 后，再 observer 自己 COMMIT／end，最后真实 SQLite recorded；两连接均 CloudflareSocket，原 intent 不变，完整身份读取计数0 |
| RCD03 | 真实 writer COMMIT tag 后丢 wire ACK；Worker 没收到 COMMIT 返回，原 pending 不变；显式精确观察及实际 runtime 重建均不续发，stop 连接始终1 |
| RCD04 | 真实 observer 自己 COMMIT tag 后丢 ACK；历史留 observing，不补录／重观；实际重建仍原观察行／pending，observe 连接始终1 |
| RCD05 | 新库专用 deferred 故障令实际 COMMIT 抛40001；函数返回不当提交成功，无回执／原行保留，独立只读观察 UNRESOLVED，不重试 writer |
| RCD06 | 测试宿主故意对调两个本地 binding，实际 observe caller 执行 stop 被原 ACL 以42501拒绝；无 COMMIT／回执，未扩大权限 |
| RCD07 | 实际 SELECT ACK 暂扣后私有期限到；本次没有迟到 COMMIT，pending／一次连接保持，释放／drain／实际重建后只显式观察 UNRESOLVED，不据此声称 timeout 取消 |
| RCD08 | 实际 PG 的历史 COMMIT／观察时 MATCH 与随后 DIFF；两个分别 COMMIT 的 read-only session，旧 SQLite 历史不变，重建 status 不补 ACK／不连接 PG |
| RCD09 | 缺固定原生 binding／禁用新候选均在任何 Worker PG 连接前失败，无 URL／角色发现或 fallback |

本轮 **13 次 runtime 启动、8 个全新临时 PG、14 次 relay 接受的原生 socket 连接、11 个后端 COMMIT tag、2 次合成 COMMIT ACK 丢失**。这些不是13项／14次可靠停用：包含重建、观察、拒绝和故障；11 tag 里包含丢给 Worker 的2个。open runtime／database／relay、network_denials／unexpected_outbound 最终全0；引擎 version170011／TCP空／fsync及synchronous_commit=on。Node tripwire 不是 OS 沙箱。后续只读进程列表另未见 postgres／workerd 残留。

五份新运行源码从唯一绿轮至文档收尾保持：

| 文件 | bytes | SHA-256 |
|---|---:|---|
| `registry-control-database.mjs` | 8955 | `373199cc18d8765c1cfc0f4bf065b511017a97c553fc6a7a9b540c5138d5e72b` |
| `registry-control-database-worker-fixture.mjs` | 8586 | `8f2c7ef4954899b01059c537f1375dc7275159cc31f0e6d0db8c7e0874353807` |
| `registry-control-database-fixtures.mjs` | 18658 | `27c45ae9fb2310b591ca5ab1e7dfcab0b774fde2f9f881750e5d9f98ecc7afb7` |
| `registry-control-database.test.mjs` | 14808 | `1c5ace2c44a3d4919da8f0db7302c843207586e2ade85aabedb9036be1a9fc12` |
| `verify-registry-control-database.mjs` | 9668 | `0df3e3730aff6c3899643580fa42264ee4e9e9f3079486bb6dc91655dbd79d67` |

只读复核的三项原源指纹也未变：observer8983bytes／`312634d1f220968665242bc9805e0cafbc5317a7b025415145685dcd2ea231e2`；pg stream2132bytes／`0bd4001775301604ddf7c94152e05f6f30a9354876717bdae2ab636d00eb12ba`；pg-cloudflare adapter5712bytes／`fdd631639301f2a7478a4770415fafcde43209cdd54b6caa73154ca423137ebd`。这是来源／运行标识，不是整个供应链审计。

独占0600机器证据前缀为 ignored `services/memory-api/node_modules/.registry-control-database-`：pretest、run-1.intent.json／run-1.json／stdout／stderr、scope-review 和后续静态／交付记录。不提交这些输出、临时目录、数据哈希、token 或 key；它们可能不随 workspace snapshot 保留，缺失不授权重造结果或重跑／重发旧交付。

## 5. 可行性依据与仍不能推出的结论

前置只读资料固定于 Cloudflare docs ref **`70104effd4fc45829b2dbabf929eae4f9d44ea9b`**：

- [node-postgres 示例](https://api.github.com/repos/cloudflare/cloudflare-docs/contents/src/content/docs/hyperdrive/examples/connect-to-postgres/postgres-drivers-and-libraries/node-postgres.mdx?ref=70104effd4fc45829b2dbabf929eae4f9d44ea9b)转入两 partial；不是账户／生产观察。
- [驱动建议](https://api.github.com/repos/cloudflare/cloudflare-docs/contents/src/content/partials/hyperdrive/node-postgres-recommendation.mdx?ref=70104effd4fc45829b2dbabf929eae4f9d44ea9b)及[查询示例](https://api.github.com/repos/cloudflare/cloudflare-docs/contents/src/content/partials/hyperdrive/use-node-postgres-to-make-query.mdx?ref=70104effd4fc45829b2dbabf929eae4f9d44ea9b)给出 pg 最低8.16.3，现存8.23.1满足尝试条件；不证明本项目未知 ACK／无重放。
- [node compatibility 要求](https://api.github.com/repos/cloudflare/cloudflare-docs/contents/src/content/partials/hyperdrive/hyperdrive-node-compatibility-requirement.mdx?ref=70104effd4fc45829b2dbabf929eae4f9d44ea9b)与本地实现源支持采用官方兼容路径。前置已核解码 size／Git blob SHA；本轮没有为文档刷新外部资料或查询真实账号。

历史 `experiments/session-runtime-probe/build.mjs`强制换成自定义 Node TLS stream，不能作本次标准路径证据；本轮未运行／修改／复用它。这里的 Node relay 是固定本地 byte 转发／故障 harness，不替换 Worker driver，也不等于托管 Hyperdrive。

**仍须独立明确范围和证据的真实停点：** [控制准入清单](REGISTRY_CONTROL_ADMISSION.md#control-admission-acceptance)中的全部入口 Access／唯一人类来源及固定账号-团队-应用-UUID映射、完整窄 caller／NOLOGIN-definer ACL／RLS／默认 grants／旧入口排除、两个真实 Hyperdrive 显式禁缓存、预期 CA／hostname／TLS、托管池／真实事务锁／COMMIT／未知 ACK 与无隐式重放、独立当前头／连续性／旧执行者排除和运营／恢复／总成本。本地模型不提供这些托管保证；不以更多类似本地分数补证。

本轮未调用云连接器或真实 Cloudflare／Supabase 账号／项目／身份／session／JWT／JWKS／key／Secrets／日志／账单；无真实登录／refresh／目标数据库请求、资源／Hook／ACL／binding／CA／Data API／付款／升级／部署或 CI 触发。上文已明确的本地数据摘要读取例外不得被这段云端边界掩盖。Zero Trust 原账号状态未知，Free 首次 onboarding 要付款信息仍停，不代开／绑卡／换平台或宣称总价0；应用开启不扩权、旧许可不续用。公开问询继续 `MANUAL_HANDOFF_PAUSED_UNCONFIRMED`，不查询／补发／换渠道或派用户查帖。

首次 session 来源／安全交接／唯一 holder、新 profile refresh／publication、Hook／普通登录兼容和完整用户授权接线仍分开，sealed-unreleased 不发布。ban／logout／JWT≤300秒／Access期限不提供全系统固定停止上界；整个 PI-1／PI-2、十一操作、同一伙伴与壁纸世界体验均未因此验收。本单元仅按已批准范围完成当前分支独立提交／普通 push／原 Draft PR7 一次新评论及精确回读；实际 SHA／评论以 Git／GitHub 为准，旧 be5 交付保持闭环。

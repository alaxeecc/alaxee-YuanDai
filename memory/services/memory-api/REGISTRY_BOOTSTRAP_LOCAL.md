# Registry 首次交接材料日志：本地实现与回归

> **`LOCAL_SYNTHETIC_ONLY`／`REGISTRY_AUTHORITY_LOCAL_ONLY`／`HOSTED_ADMISSION_NOT_ESTABLISHED`。** 已实现首次 refresh 材料的加密暂存、外发前 durable pending、单次合成 exchange、未知跨真实 runtime 重建保持；**不是生产交接、登录／身份认证、登记管理或可发布凭据服务。** 成功只到 `sealed_unreleased`，所有接口均不返回 access／refresh，授权与登记 COMMIT flags 恒 false。

<a id="bootstrap-local-boundary"></a>

## 1. 本次范围与仍未建立的前提

父提交 `c652f8b24986ead834262e33f2fae30f46404476`，固定分支 `arena/07d7ea5f-alaxee-personal-intelligence`；核到 [PR7](https://github.com/alaxeecc/Alaxee-Personal-Intelligence/pull/7) OPEN／Draft／base main，main 为 `d9e86795448bd8e58a1a87043acf71703ef8dd9a`。前置已只读收敛[交接要求](REGISTRY_GATEWAY_HANDOFF.md#registry-bootstrap-protocol)并说明有界方向，本轮继续读旧测试／驱动／launcher 接线；初始新源码只是草稿，以下以实际运行证据为准。持续低风险委托与既定 registry 本地许可覆盖本次实现／必要故障回归／同分支 Draft 交付，不覆盖真实账号或控制面。

范围为六个新 MJS、本说明及 HANDOFF／候选说明／custody README／PROJECT_STATE，共十一文件。旧 `policy`／`storage`／`custody`／fixtures／driver／launcher／V01–17、registry-policy／RP01–16、SQL／Hook／RPC／adapter、B／native／strict witness 及 intentional exit2、依赖声明／lock、工作流与冻结报告均不改。

**输入信任不能被省略：** `stage(refreshToken)` 只接受**将来可信内部交接方已经取得并限定好来源**的有界字符串；它不接收／验证普通 access token，不实现初次登录，也不证明该 refresh 确属指定 session、非 OAuth 或唯一持有者。测试使用合成普通 session 的 refresh 材料，并验证其普通 access 不能通过新 profile verifier；不是实际 Auth session 创建／刷新或可信来源认证证据。真实初次登录前意图、结果未知处置、认证通道、最小 ACL、Secret 生命周期、旧 holder／旁路排除仍开放。不得用本模块代替这些门槛。

模块不读取环境、磁盘凭据或账号，只接受显式参数；没有生产 Worker／HTTP／RPC 入口、namespace／云 binding、登记读取／DML、Auth client 或发布接口。只有**独立本地测试 fixture**提供真实 DO 外壳和无路由驱动，不被任何部署配置或旧 runtime 引用。全项目／main 仍未部署，保留合并现状，不因 PR6 误点合并追认验收。

## 2. 新代码与状态的精确含义

| 文件 | 职责 |
|---|---|
| [registry-bootstrap.mjs](credential-custody/registry-bootstrap.mjs) | `createLocalRegistryBootstrap(ctx, rawConfiguration, wrappingKey, objectId, exchange)`；内部 SQLite／短 gate 日志原语，不是生产 DO 类。缺配置／disabled 返回 null，不触 key／storage；启用无效则统一拒绝 |
| [registry-bootstrap-worker-fixture.mjs](credential-custody/registry-bootstrap-worker-fixture.mjs) | 仅本地 DO 外壳、固定 registry singleton、真实 `storage.sync()` 观测与可选**sync 已完成之后丢 ACK**故障；合成 transport 读满 EOF，默认 HTTP 404 |
| [registry-bootstrap-driver-fixture.mjs](credential-custody/registry-bootstrap-driver-fixture.mjs) | 只由 `Miniflare.getWorker()` 访问的本地驱动，await 真实 Workers RPC；不在 HTTP router，非控制面认证／生产入口 |
| [registry-bootstrap-fixtures.mjs](credential-custody/registry-bootstrap-fixtures.mjs) | 自有新目录／真实 SQLite；随机合成 ES256／wrapping key／session／refresh，outboundService 只接固定 synthetic.invalid；host SQL 仅做故障和检查，**没有 seed 方法** |
| [registry-bootstrap.test.mjs](credential-custody/registry-bootstrap.test.mjs)、[verify-registry-bootstrap.mjs](credential-custody/verify-registry-bootstrap.mjs) | 独立 RB01–15、零参数受限 launcher、发现数／TAP／范围 flags／清理核验，不安装、不接旧 suite |

新本地表 `registry_bootstrap_v1`，仅 slot1／schema_version1，和旧 `gateway_credentials_v1` 分开，不迁移／重用旧 active 集。只有全新表才插入 empty；**已有表缺行／结构异常不补回空行**。完整读核十一字段，条件转换前后都比对唯一实际整行。

| phase | revision／credential_version | 含义与允许动作 |
|---|---|---|
| empty | 0／0 | 无凭据，无权限；同一实例可尝试一次 stage |
| staged | 1／0 | 只有初始 refresh 密文／binding／随机 op，尚未 exchange；仅完成 stage 的**同一实例**持有一次易失 dispatch lease |
| pending | 2／0 | 同一 op／完整初始密文保持，pending 已明确 sync 后才允许那一次 exchange；后续 attempt／stage 都拒绝 |
| sealed_unreleased | 3／1 | 新 profile access＋rotated refresh 整套密封，signed exp 入行且 sync；**没有发布／授权或已激活登记含义**，也不允许继续 refresh |
| isolated | 1–4／保留原值 | 保留 op／原完整密文（若已有）与原因；没有 reset／enrol／重新 stage／恢复路径，不等于数据库撤销 |

`revision` 只数本地状态转换，不是 Auth 幂等号、登记 epoch 或独立当前头。凭据集版本本工作只使用0→1，不实现稳态刷新／轮换。每次构造均不恢复 dispatch lease：即使 staged 明知尚未外发，也保守地不自动继续；pending／sealed／isolated 重建都不提供新 exchange 或凭据。恢复旧空库／快照仍可能呈现 empty，本模块**不能识别这种全局回退**，更不能当恢复准入 gate。

## 3. 实际顺序与失败关闭

1. **加密暂存而非 host seed。** `stage` 在短 `blockConcurrencyWhile` 内读 empty、先消耗实例一次 stage 机会、分配随机 UUIDv4，再用 AES-256-GCM 封装唯一 `{refreshToken}`。AAD 为 `registry-bootstrap-initial.v1-local-candidate`／新 profile binding／op／初始格式1，与已提升整套 envelope 分域；binding 沿用独立 registry-policy，包含指定配置／对象身份。新材料只作为密文写入 staged；同步事务实际整行后置条件与 `storage.sync()` 都通过后才交出**非秘密元数据**。
2. **外发前 pending 与确认缺一不可。** 同一实例的 `attempt` 进入短 gate，核 staged／binding／易失 lease，先消耗 lease，解开初始材料，再在 `transactionSync` 中条件转 pending，核保留的 nonce／envelope／op 等实际完整行。明确 await sync 并再次核行／期限后才离开 gate。exchange 前最后同步核 pending；不在 Auth I/O 期间持 gate。
3. **仅一次受限 exchange。** 内部原语只调用显式注入的 complete-bytes seam 一次，**没有 fetch／重试／任意 URL 参数**；它依赖可信 seam 提供完整 EOF，而不能自己从 bytes 证明传输已结束。只有本地 fixture 实现固定合成 URL、manual redirect／原 URL HTTP200／JSON／无 coding／声明长度／完整≤65536 bytes EOF，并以真实 sync 完成后的 op 标记供测试观测。该 fixture 不是可直接接入真实 Auth 的适配器。
4. **严格验证后也只密封、不发布。** 完整 bytes 通过原严格 JSON decoder；bearer／不同 refresh 的有界形状、新 profile 严格 ES256／服务元组／proof／≤300秒／signed exp 和配置截止均核验，signed exp 必须剩余>30秒。`expires_in`／metadata 不代替签名期限。新双 token 经 registry-policy 密封后，只能对精确原 pending／op／整套初始密文作条件完成事务；实际十一字段后置条件、sync、期限及最终状态都通过才返回 sealed-unreleased 元数据。所有返回值的 `credentialsPublished`／`authorizationGranted`／`registryCommitConfirmed` 均为 false。
5. **任何同步 SQL 异常或成功语句的后置行不符都仍可回滚。** 实际 BEFORE ABORT／AFTER FAIL／nonce或envelope改写分别在 stage／pending／completion 验证。前两阶段不能 exchange，尽力锁存隔离；完成事务失败保留精确旧 pending／op／初始整套密文。物理 COMMIT／sync 不可确认时不能据此断言某行必未持久，只能不发布／不重试；本次 SQL 实验不是所有物理故障证明。
6. **未知／迟到不重开。** 超时、无效完整结果、在途进程终止均不清 pending、不重用初始 refresh、不换 session／generation或回退普通 access。显式本地隔离可在 exchange 等待中完成，保留 journal／op／密文，迟到结果不能覆盖它；不是把 pending 清掉后再试。完成写入后 sync 未确认时尝试隔离，隔离也失败就实例 halted，不报告持久成功。状态读取只是本地快照，不是结算／当前授权证明。

`status`、`stage`、`attempt`、`isolateLocally` 是返回对象的内部方法，不是已认证 API；固定 object ID 的 namespace 核对只在本地外壳中演示。无对外 token、enrol、reset、alarm 或自动登录。**可靠停用仍只有可信登记实际 COMMIT 且精确结算可确认才成立**；本地 isolated、签名成功、≤300秒或一次 sync 均不能替代，亦没有固定全系统停止／COMMIT 完成上界。

<a id="bootstrap-isolation-ack-regression"></a>

## 4. 本轮发现与修复：同态隔离不能用内存读替代新的 sync 确认

初版 RB01–14 全绿后，有界复查发现新 primitive 的 `isolate` 对已 isolated 行直接 return。若**同一实例**前一次隔离写后 sync ACK 未知，第二次**显式本地隔离调用**便只读到内存行，未重新等待 sync 就正常返回。它没有发凭据／重开，但不能作为这次隔离操作的新持久化确认；属于本次新实现缺陷，不是已部署事故或旧 custody 缺陷。

- 只追加 RB15，原 RB01–14 **前24088bytes／SHA-256 `619e1341abb84fbe9a7b694f1298d4b472121a59cbbbdbee675ff7f0b1dd65a0`**不动。fixture 先真实完成 sync 再抛合成 ACK-unknown；第一次隔离拒绝，第二次显式隔离必须增加一次实际 sync 观测，不能只 return。实现仍未改时真实得到 **14pass／1fail／exit1**，精确失败 `ISOLATION_UNKNOWN_ACK_REPORTED_SETTLED_WITHOUT_RECONFIRMING_SYNC`，观测1而要求2。
- 只修已 isolated 分支：再次 await `storage.sync()`，核实际整行仍等于同一行后才 return。不增加 UPDATE／新 op／revision、不清 halted、不重开，不把它扩成 Auth／登记写重试或自动恢复。随后 RB01–15 **15pass／0fail**；测试、fixture、driver 与 launcher 自红轮到绿轮逐字不变。
- 此处只证明指定本地 ACK 丢失故障下正确等待确认；故障是**实际 sync 成功后可信测试外壳抛错**，不是真实磁盘／云复制失败。任何真正不能确认的隔离仍不能报持久成功；返回的 registry COMMIT／授权 flags 始终 false。

<a id="bootstrap-local-evidence"></a>

## 5. 实际验证、失败记录与执行指纹

已核命令存在；Node22.22.3。前置只按原 custody lock 执行 `npm ci --include=dev --ignore-scripts --no-audit --no-fund --registry=https://registry.npmjs.org --fetch-retries=0`，恢复34包／3秒／exit0；使用空私有 npm 配置、白名单环境、自有临时 cache 并确认清理，保全并逐字恢复原9份自有证据。`jose6.2.17`／`miniflare4.20260730.0`／`workerd1.20260730.1`／`esbuild0.28.2` pins 及四子包八份 manifest／lock 不变。不是依赖升级／供应链审计；不调用／安装 Python。

实际等价命令（仓库根，证据由受限 Node 捕获到 ignored `node_modules/.registry-bootstrap-*`，不入 Git）：

```sh
for p in registry-bootstrap.mjs registry-bootstrap-worker-fixture.mjs \
         registry-bootstrap-driver-fixture.mjs registry-bootstrap-fixtures.mjs \
         registry-bootstrap.test.mjs verify-registry-bootstrap.mjs; do
  NODE_OPTIONS= NODE_DISABLE_COMPILE_CACHE=1 /usr/local/bin/node --check "services/memory-api/credential-custody/$p"
done

env -i PATH=/usr/local/bin:/usr/bin:/bin LANG=C LC_ALL=C TZ=UTC NODE_OPTIONS= NODE_DISABLE_COMPILE_CACHE=1 \
  /usr/local/bin/node services/memory-api/credential-custody/verify-registry-bootstrap.mjs
```

六新 MJS 语法通过；增加 RB15／launcher 发现数后重查这两份，修复后只再查改变的实现。额外 launcher 参数、直接 test 缺 runner 标记两项入口控制均预期／实际exit1，stdout空，suite／密钥生成未开始，单列不计通过数。

| 轮次 | 实际 TAP 结果／耗时／exit | TAP bytes／SHA-256 |
|---|---|---|
| 初版新功能 RB01–14 | 14pass／0fail，24265.052837ms，exit0；不是旧缺陷红轮 | 6339／`e64461181fb383a80ce49307221ce20843f57f138ce0d0fe63ca26417d7dae96` |
| 只追加 RB15，隔离实现未修 | 14pass／1fail，23741.742436ms，exit1；上述精确失败 | 7514／`6a447c8ce3843ac75959de4fcad2e92239dae86cef34a0d0f64bb91e253b3555` |
| 只修同态隔离确认，RB01–15最终 | **15pass／0fail／cancelled／skipped／todo，23773.698074ms，exit0** | 6720／`a22b63c546e279b759beab22500d3abff6b969170e9fc472f394279f297a0af5` |

三轮各自完整一次，均 `cleanup_confirmed=true`／`timed_out=false`／`output_overflow=false`，stderr空、`network_denials=0`／`unexpected_outbound=0`／`open_runtimes=0`；各22次**合成** refresh，不累计为更多测试／Auth样本。最终 `local_journal_verified=true`，`credentials_published=false`／`hosted_admission=false`。文档／交付不再重跑未变代码。

| ID | 实际验证的关键分支 |
|---|---|
| RB01–02 | 默认关闭不触输入能力、empty无服务、无公开 route／credentials／enrol／reset、错对象拒绝；普通 token不提升，初始材料密封且真实重建不恢复 dispatch lease |
| RB03–04 | pending实际整行及**真实 sync 返回之后**才到 outbound，12个并发 attempt拒绝、exchange仅1；新双token完整解封／signed exp及重建sealed-unreleased；坏参数不改状态、并发stage唯一胜者、配置到期拒绝 |
| RB05–07 | stage／pending／completion各自 BEFORE ABORT、AFTER FAIL、成功AFTER nonce改写、成功AFTER envelope改写，共12种本地 SQL 故障；前两阶段exchange为0，完成失败为1且精确初始pending跨重建保持 |
| RB08–09 | 严格完整响应／普通role／错session／proof epoch／不轮换／≤30秒拒绝；超时后迟到回复及重建不清pending、不重试 |
| RB10–11 | 等待exchange时本地隔离能完成，迟到有效结果不能覆盖；真正 dispose 自有workerd打断在途，使用同一SQLite重建精确pending／op／原密文，不等到10秒超时冒充中断 |
| RB12 | stage／pending／completion三处**真实sync成功后丢ACK**：stage隔离、pending不dispatch且保留、complete隔离并保存完整新集但不发布；相同状态跨重建 |
| RB13–14 | 初始密文篡改／配置绑定变化隔离，disabled不改原staged但重建不恢复lease；已有表缺行不seed；测试transport完整EOF／尾随／溢出／停滞／302不跟随／503／错MIME拒绝 |
| RB15 | 隔离ACK未知后，显式再隔离重新确认sync；原整行／halted关闭不变，不增加exchange，实际重建仍拒绝 |

launcher 每测试20秒／文件120秒／外层150秒，固定15发现数和TAP／flags；0700自有 HOME／TMPDIR／状态目录、0600随机 marker、进程组／inode／marker核验后只清理本次目录。workerd通过Miniflare回环桥与合成outboundService，不接真实端点；Node tripwire不允许非回环／非自有Unix socket，**不是 OS 沙箱或恶意宿主／依赖隔离**。持久文件对指定测试新旧token／wrapping key做无明文检查，不是内存擦除、备份擦除或全副本绝密证明。

| 最终新增执行源 | SHA-256 |
|---|---|
| credential-custody/registry-bootstrap.mjs | `eedabd7e1bb47eaa382c425636b1e15e1ca22a591a3b44e977c3cd97fb795c4f` |
| credential-custody/registry-bootstrap-worker-fixture.mjs | `c2f6a52985ae472012a280f8036cd9d9141fc48129d449e54247abf61d6b8df2` |
| credential-custody/registry-bootstrap-driver-fixture.mjs | `11c85860de4d6eb97af9c4ba5413629da63eb56f895c5b2276cba14d273f7b91` |
| credential-custody/registry-bootstrap-fixtures.mjs | `10e202bcbd5da94d97683983d8868df0104b33ddb393cad2884af49931b4f2c7` |
| credential-custody/registry-bootstrap.test.mjs | `1d2e7fe109597940d5b335999a480a8ef26eccdf8ff8db8b2235fb7ace76f7d7` |
| credential-custody/verify-registry-bootstrap.mjs | `069bd5b984c413830ce3b49fbda7e681e9f9398526b5034ff770ac1cf0a154c5` |

这是六新增源的执行指纹，不是完整传递依赖审计。旧 RP16／292.443393ms、RG12／10205.620053ms、V17／29406.91114ms 等只保留原范围，不重跑／累加。没有运行真实 Auth／Hook／PostgREST／PG业务、旧 B／native／strict／G／V／RG／RP／H／D／R／N／P01–P12／恢复或CI。

## 6. 交付与下一项仍须关闭的能力

同一固定分支独立提交／push，经原Draft PR7追加一次交付评论并回读，保留6977bytes原正文；实际提交SHA／评论以GitHub回读为准，不Ready／合并／部署、不直接main／force-push。源码、RB15和修复同一提交交付，上述红／绿执行指纹用于区分开发中反例；不是把初版14项新功能通过冒充全部缺陷消除。

下一本地目标优先收敛可信登记操作的**同事务精确回执／未知结算有界对账**，继续沿[停用协议](REGISTRY_GATEWAY_HANDOFF.md#registry-stop-protocol)，不能拿当前本地隔离代替。真实控制认证／ACL与原始session安全交接、真实签发／普通登录兼容、所有旧入口与并行holder排除、当前登记与原业务接线、Secret生命周期、独立当前头／连续性／恢复均未完成；**sealed-unreleased不能作为发布或恢复就绪**。后续仍需据具体目标／影响／验证／失败停点取得相应真实动作批准，无需用户现在猜SQL、安全参数或取token。

本次无Supabase连接器／真实项目、配置／用户session／记忆／业务、JWT／JWKS／key／Secrets／日志／账单读取或真实登录／刷新、Hook／ACL／账号／资源／binding／费用／部署／CI动作；Supabase app开启不扩大许可。已消费的目录／Auth-health／两次CI／单次公开问询不续用，原 [`MANUAL_HANDOFF_PAUSED_UNCONFIRMED`](MANAGED_GATEWAY_CAPABILITY_QUESTION.md#manual-capability-question-paused)保持，不搜索／轮询／补发／换渠道或派用户查帖。原用户鉴权／撤权、B允许在途窗口、P01差异不变；整个PI-1／PI-2、十一操作与单一伙伴／壁纸世界尚未验收。

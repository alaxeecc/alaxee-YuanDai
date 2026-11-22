# 登记停用：同事务精确回执与未知 COMMIT 的本地只读观察

> **`LOCAL_SYNTHETIC_ONLY`／`REGISTRY_AUTHORITY_LOCAL_ONLY`／`HOSTED_ADMISSION_NOT_ESTABLISHED`。** 新临时 PostgreSQL17.11 的 SQL／组件证据，不是生产管理入口、可信当前性设施或可靠停用服务。最终 RS01–17 **17pass／0fail／exit0／4136.117551ms，cleanup_confirmed=true**。
>
> 保留 RS16 的真实缺陷链：**16／1红轮 → 只修SQL提交期约束 → 测试逐字不变的17／0**；之后仅加强同一方法的晚序延迟触发器反例，再得上述最终17／0。不是旧 custody／已部署故障，也不是整个项目验收。main及整个项目仍未部署，误点合并的基线保留，不回滚或改写历史。

<a id="registry-stop-local-boundary"></a>

## 1. 本轮目标、依赖与范围

父提交 `983434c609e8dc73802ff067c5b59a6be1eeee07`；固定分支 `arena/07d7ea5f-alaxee-personal-intelligence`，开始时本地／origin／[PR7](https://github.com/alaxeecc/Alaxee-Personal-Intelligence/pull/7) head一致，OPEN／Draft／base main；main为`d9e86795448bd8e58a1a87043acf71703ef8dd9a`。复核治理、Master Plan／PROJECT_STATE、系统与Companion设计、[停用协议](REGISTRY_GATEWAY_HANDOFF.md#registry-stop-protocol)、原registry SQL／RG、PG harness及相关历史后，沿持续低风险委托收敛本地单元：**精确原操作＋前后像与停用同事务，未知只读原操作、不重放写入，验证回滚／并发／丢ACK／后续登记变化**。

| 新文件 | 实际职责 |
|---|---|
| [registry-stop-fixture.sql](sql/registry-stop-fixture.sql) | 仅在新自有registry fixture安装的扩展：目标标签／不可改回执、有限stop／只读observe、同一登记锁、提交期整行约束。**不是migration，不用于SQL Editor／既有库** |
| [registry-stop-observer.mjs](registry-stop-observer.mjs) | 默认关闭的内部Node只读primitive，严格捕获原期望，单次有界观察、严格投影、真实观察事务COMMIT后才给本地事实 |
| [registry-stop-fixtures.mjs](registry-stop-fixtures.mjs) | 新合成PG／临时本地caller身份、真正事务与非事务尝试计数、显式ACK／传输故障；不是生产控制认证 |
| [registry-stop.test.mjs](registry-stop.test.mjs)／[launcher](verify-registry-stop.mjs) | RS01–17、零目标参数／私有目录／限定环境／进程与输出／发现数和清理检查 |

另新增本说明，前向集成HANDOFF、候选说明、模块README及PROJECT_STATE，共十路径。原SQL源、业务授权、RPC adapter、旧policy／custody／bootstrap、RP／RB／RG／V测试及launcher、B／native／strict witness与exit2、依赖声明／lock、工作流和冻结报告均不改。不重跑未变旧suite，不安装或升级依赖，不执行vendor lifecycle或Python。

**不做真实权限动作：** 不使用云连接器／真实项目，不读配置、用户session／记忆／业务、JWT／JWKS／key／Secrets、日志或账单；没有真实登录／refresh、Hook／ACL／Secret／binding、资源费用／部署或CI动作。已开启app不是这些许可。原公开问询保持[`MANUAL_HANDOFF_PAUSED_UNCONFIRMED`](MANAGED_GATEWAY_CAPABILITY_QUESTION.md#manual-capability-question-paused)，不搜索／轮询／补发／换渠道或让用户查帖。

## 2. SQL 原子范围与真实结算

### 安装不等于登记或认证

fresh guard限定新自有PG17.11、Unix socket／TCP空、测试管理员和两个明确fixture标记；不是恶意宿主的安全沙箱。新`pi1_rgc_control_v1.target`／`receipts`均空，安装不插入或启用网关。fixture随后显式插入随机目标标签，并以新随机临时密码启用两个**仅本地测试**caller LOGIN；分发SQL中的caller与writer／reader均默认NOLOGIN，非superuser／BYPASSRLS／建库／建角色。

两个新表ENABLE＋FORCE RLS，PUBLIC无schema／函数权限。stop与observe caller没有原表SELECT／DML或definer membership；运行网关、anon／authenticated／service_role／Hook调用者也无新控制能力。writer仅能读登记／目标／回执、改登记`enabled/state/credential_epoch`及INSERT回执；reader只有SELECT。definer固定`search_path=pg_catalog`／UTC，owner不是表Owner。不存在管理HTTP／RPC路由或真实项目拥有者认证。

### 一次 stop 的精确范围

1. 可信内部调用方显式提供目标标签、原随机op及完整前像；本轮**没有实现先行持久控制意图**，也不从数据面请求／旧bearer推导权限。SQL只对本地测试caller接纳READ COMMITTED、可写事务。
2. 先取得原registry排他**事务锁`(1446972231,2)`**，再读目标与实际登记。前像覆盖完整十一字段：singleton、issuer、subject、session_id、generation、credential_epoch、enabled、state、valid_from、valid_until、max_token_seconds。精确不符或已disabled＋revoked就拒绝；不自动升级epoch／换op。已存在op写入一律拒绝，不通过重放stop发现结算。
3. 条件UPDATE只将`enabled=false/state=revoked/epoch+1`；其他字段不变。核实际行数及数据库中完整行，不只看RETURNING；插入回执后再核完整回执行及登记，防止AFTER trigger改写。推进不能超过SQL／JS安全整数`9007199254740991`；回绕／重置仍禁止。
4. 同事务INSERT不可改回执：op、target、固定profile、完整前后像、原`xid8`。CHECK限制后像恰为规定转换；UPDATE／DELETE／TRUNCATE拒绝，不能清历史腾槽。xid不是跨库证书，回执未包含token／私钥，也不是公共API响应或永久保留策略批准。
5. [RS16修复](#registry-stop-commit-regression)在receipt与gateway**双侧**排入deferred约束，按本事务原xid核最终实际整行／目标。函数返回后的延迟写也必须通过提交期检查；不是提交中途的某个正确镜像就足够。
6. 函数返回仍只有`STOP_APPLIED_IN_CALLER_TX`，**不报告COMMIT／可靠停用**。本轮writer由测试harness显式BEGIN／COMMIT或ROLLBACK；没有可供生产调用的Node writer。只有真正COMMIT后的回执对另一事务可见。

原业务get/search依然验证用户Owner／Actor／Client-session／Grant／scope／purpose／destination、RLS及末尾检查。RS09只把新stop函数接入原合成登记gate的锁排序：读先持锁时可先COMMIT，stop须等待；stop函数已返回但未COMMIT时仍不能称停用。stop提交后同一旧claims拒绝。**没有固定等待／全系统停止上界**，JWT≤300秒不构成这种证明，ban／logout也不是登记COMMIT。

## 3. 未知结果：只观察原操作，不重试写

`observe_stop`只允许本地observe caller的**READ COMMITTED READ ONLY**事务：先取同一登记共享锁，再按原op查回执并比对target／profile／完整原前后像，读取当前完整登记。writer尚未结算时它可能等待或超时，不用旧快照absence判回滚。

| 私有SQL状态 | 可以说明的本地事实 | 不能说明 |
|---|---|---|
| `UNRESOLVED` | 没有精确原回执；当前行即使恰为同一revoked后像也不确认本操作 | 不证明ROLLBACK／没发过，不准重放stop、清意图或重开 |
| `EXACT_COMMITTED_CURRENT_MATCH` | 在本次可信本地读取中，原精确回执已可见且当前行恰为后像 | 不是独立当前主库、未来持续停用或全入口排除的证据 |
| `EXACT_COMMITTED_CURRENT_DIFFERS` | 原操作确曾在本地提交，但当前登记已不同 | **不能报告现在仍停用**；不追随新epoch自动改期望 |

新`createLocalRegistryStopObserver(configuration, connect)`不读环境或发现连接／凭据。默认关闭不调用connector；显式可信配置仅目标标签和50–3000ms本地deadline。输入同步捕获无getter／额外字段的自有数据属性，UTC时间文本保留PG原精度；这是窄本地profile，不是全PG时间范围或生产参数兼容证明。

一次observe最多一条连接、一次固定私有SELECT；事务只读，`lock_timeout=500ms/statement_timeout=1000ms`，响应≤16384bytes，复用未改严格raw decoder检查重复键／数值与闭合投影，独立比对完整原像与status／当前像。不把SQL布尔值或某个更大epoch直接当原操作证明。**观察事务的COMMIT也必须真实返回`COMMIT`**；`ROLLBACK` command tag、丢ACK、畸形响应均不成功。每实例仅一flight；BUSY不接第二条连接，故障／超时后该实例halted，不自动再观察。

组件只返回冻结的本地outcome与`localExactCommitObserved/localCurrentRowMatches`，不返回原像、UUID、receipt或xid。**`registryStopConfirmed/authorizationGranted/credentialsPublished/hostedAdmission`恒false**；本地精确观察不是生产可靠停用回执。超时只尝试关闭自己拥有的只读session，迟到连接只能退役、迟到结果不能COMMIT／发布，**不关闭或回滚原未知writer**。

这些是进程内逻辑与可信connector上的有界等待／最佳努力清理，不是OS级硬资源或耗时保证。恶意／永不结算connector、宿主停顿与跨实例资源上界不由此解决；250ms关闭等待后仍不明则该实例保持关闭，不能据此认证远端释放。没有自动恢复／重启门禁／持久halted或跨进程控制意图。

<a id="registry-stop-commit-regression"></a>

## 4. RS16：中间态回执缺陷 → 真实回归 → 只修 SQL

新草稿最初仅在stop函数返回前核登记／回执；真实PG延迟触发器可以随后、COMMIT期间改登记TTL并再推进epoch，于是**停用中间态从未单独持久提交，却留有那个精确后像的回执**。这不是生产攻击／事故，触发器仅由可信测试管理员安装，普通caller没有该能力。

排除接线问题后，独立完整红轮RS01–17 **16pass／1fail／exit1／4353.411297ms**，唯一失败RS16精确断言：

```text
RGC_INTERMEDIATE_STOP_IMAGE_COMMITTED_WITH_EXACT_RECEIPT
```

只改`registry-stop-fixture.sql`：新增按原xid索引及受限reader拥有的提交期检查，receipt INSERT与gateway INSERT／UPDATE双侧排队，要求本事务所有原回执的精确后像与实际最终登记／目标一致。**不UPDATE回执、不补op／重放写、不清pending、不改旧SQL源／锁／业务权限。** gateway上的检查使“原检查已运行后又有延迟gateway写”仍排入新的检查，而不是依赖某个触发器名字恰先执行。

红轮→首个绿轮仅上述SQL改变；observer／fixture／test／launcher四份MJS逐字不变，RS16得到真正COMMIT抛`40001/RGC_STOP_COMMIT_POSTCONDITION_FAILED`，数据库恢复原登记且没有原回执。完整 **17／0／exit0／4019.273071ms**。随后只将RS16的原`aa_`反例保留并加`zz_`晚序反例（原receipt检查已先运行）；实现不变，最终再次 **17／0／4136.117551ms**。没有删除测试、降低断言或把计数累计。

它不抵抗恶意特权管理员disable triggers、篡改函数／恢复整库；这些仍在TCB／独立恢复门槛内。

<a id="registry-stop-local-evidence"></a>

## 5. 实际执行与可复查证据

已核命令存在，复用现有Node22.22.3、pg8.23.1、PG包17.11.0-beta.19、Ajv／jose／postgrest-js原依赖；本轮**没有安装**。十二份tracked manifest／lock保留原字节，旧suite输入保持原提交。复现只运行无目标参数的本地launcher：

```sh
for p in services/memory-api/registry-stop-observer.mjs \
         services/memory-api/registry-stop-fixtures.mjs \
         services/memory-api/registry-stop.test.mjs \
         services/memory-api/verify-registry-stop.mjs; do
  NODE_OPTIONS= NODE_DISABLE_COMPILE_CACHE=1 /usr/local/bin/node --check "$p"
done

env -i PATH=/usr/local/bin:/usr/bin:/bin LANG=C LC_ALL=C TZ=UTC \
  NODE_OPTIONS= NODE_DISABLE_COMPILE_CACHE=1 \
  /usr/local/bin/node services/memory-api/verify-registry-stop.mjs
```

四新MJS语法检查通过；两次测试构造修改后只检查变化test。两个入口负控：多余launcher参数、缺专用runner标记，均expected／actual exit1、stdout空、suite／PG未开始，单列不计通过。没有在交付阶段再跑runtime。

| 独立执行 | 真实结果 | 含义 |
|---|---|---|
| 1 | 1／16，2783.627595ms，exit1 | 新LOCAL caller漏授临时数据库CONNECT，调用失败；只补新fixture拓扑的CONNECT，不扩大表／函数权限。**不是RS16被检出的红轮** |
| 2 | 15／2，3958.823921ms，exit1 | RS16真实缺陷＋RS04错误预期：target单独TRUNCATE先被FK以0A000拒绝，不会到42501 trigger。修测试为核精确FK拒绝、再核联合TRUNCATE的immutable trigger；不减保护／移除FK。另将uppercase UUID负例改为固定大写A，排除随机串偶然全数字 |
| 3 | **16／1，4353.411297ms，exit1** | 接线已正确，只有RS16指定内容断言失败 |
| 4 | **17／0，4019.273071ms，exit0** | 只修SQL，四份MJS与第3轮逐字相同 |
| 5／最终 | **17／0，4136.117551ms，exit0** | 只加强RS16晚序延迟反例，实现与第4轮不变 |

五轮各自为一个新自有PG；不是85项或生产验收。各轮17方法完整发现、suites／cancelled／skipped／todo=0，stderr空，signal／外层error=null，`cleanup_confirmed=true`、`timed_out/output_overflow=false`；PG17.11／170011，TCP空、fsync／synchronous_commit on。每轮前后五执行源hash相同。第一轮runner因实际receipt尝试数为0先落通用assert失败tag，TAP的1／16仍完整保留，没有冒称为有效RS16对照。

最终37条本地观察连接、`open_connections=0/network_denials=0`；非事务sequence记录`gateway_updates=40/receipt_inserts=15`，**包含激活／故障／回滚尝试，不是40次停用或15次提交**。没有Auth／JWT验签／PostgREST／HTTP／云访问；RS10 ACK丢失是**实际成功COMMIT以后**外壳丢ACK，不是物理网络／磁盘／复制故障。RS12是定点终止本次自有未提交backend；不认证任意远端操作已回滚。

| 方法 | 实际覆盖摘要 |
|---|---|
| RS01–02 | 默认关闭、严格输入／不触getter／零连接；实际ACL／RLS／固定definer／调用者与只读限制、重复安装拒绝 |
| RS03–05 | 函数返回≠COMMIT、真实ROLLBACK、精确同事务回执可见／不可改、同op写拒绝、相同revoked行缺回执仍未知 |
| RS06–08 | 实际SQL错误／aborted COMMIT、两个AFTER写后改行反例、并发持原锁与陈旧前像在DML尝试前拒绝 |
| RS09–12 | 原业务读先COMMIT／stop等待与旧claims拒绝、原writer成功COMMIT后丢ACK、在途writer使只读观察锁超时且不被清理、真实定点终止 |
| RS13–15 | 原提交与当前登记差异、目标／op／原像替换、严格响应及观察COMMIT／丢ACK、同步快照／BUSY／迟到连接与结果不发布 |
| RS16–17 | 两种延迟触发器排序均真正COMMIT失败／整事务回滚；最后可预留安全整数停用及已关闭耗尽不重开／绕回 |

launcher限定每测试15秒／文件60秒／外层90秒，stdout／stderr各≤64KiB；0700随机HOME／TMPDIR、0600随机所有权marker、进程组消失与inode／仅剩marker核对后清理。Node网络tripwire不是OS沙箱，原PG prepare仅按原清单处理包内14个library links。未运行未变RG12／RP16／RB15／V17、B／native／strict／其他业务／恢复／CI，也不混计其历史证据。

### 执行指纹

最终五新执行输入如下；不是全传递依赖审计或全仓覆盖率：

| 文件 | bytes | SHA-256 |
|---|---:|---|
| sql/registry-stop-fixture.sql | 13919 | `f1921c0f2c284664cc6939930533a6252edb211e015d24df8571831cff9cf776` |
| registry-stop-observer.mjs | 8983 | `312634d1f220968665242bc9805e0cafbc5317a7b025415145685dcd2ea231e2` |
| registry-stop-fixtures.mjs | 9066 | `7ee141673d716ca69993b54662fb0f35284ad6a777b0d28030c3ec4476774fd0` |
| registry-stop.test.mjs | 30399 | `de74e537f6659deee69dbb399bd0ed6296ac990ddc8f745424aaafd11ae3ca06` |
| verify-registry-stop.mjs | 6214 | `5b71f3d1f6610a54e3d159f272728fccd7892862d2af32accf44258c7d4156c4` |

第3轮／第4轮test SHA同为`01a883002a8a52ec71c20d794c27432e591faaf1892bfa0373024e9c785ba914`；修前SQL为`b1e5e74ebfd360f062da1fc0c195cf8c0219b40bf9b77aeb4e81dceff2c1c49e`。捕获stdout为TAP＋launcher末行，不含stderr：红轮7800bytes／SHA`dcf660e3b33a131fc26b056e7725feeda484c37d0d3eacdc6abaf561b9e308e5`；首绿7106bytes／SHA`127872f1aaa1730533627aaedac40a68493eb6f4ac90156bdf74031db4d07c38`；最终7110bytes／SHA`22f5c933286cf5fa348a4d390bdfea84e8e50471363096aae7fd715ead26c358`，最终wrapper4220.535078ms。自有捕获／QA放ignored `node_modules/.registry-stop-*`；快照丢失不构成历史重跑或再次评论的理由，持久证据以本文与提交／PR回读为准。

## 6. 真正停点与下一依赖

**本地回执只补原结算依据，不补权威来源：** target UUID／xid／事务锁／不可改行仍在同一数据库与可信宿主内，旧快照同时恢复目标／登记／回执仍可自洽。没有独立当前头、不同恢复／权限域、旧执行者排除或恢复准入。不能把某次当前行匹配推广为未来持续停用，也不保证同库恶意特权方不能绕过。

下一本地优先收敛**控制操作先行持久意图／单次派发／未知跨重建保持**：保留精确原op／目标／前后像，意图写入未知不派发，未知不制造第二次停用、激活或登录；本轮只读observer不代替这个日志，也没有生产writer／安全管理身份。真实控制认证／最小ACL、可信初始session来源／唯一holder、安全交接、所有入口／当前登记／用户业务／发布接线和独立恢复仍开放；[bootstrap](REGISTRY_BOOTSTRAP_LOCAL.md)的sealed-unreleased不能直接发布。

涉及真实账号／Hook／ACL／Secrets／部署、新数据资源费用或实质保证取舍，须形成具体影响、推荐／验证／失败停点后取得明确决定，不让用户猜SQL或找token。同分支独立提交／push、原Draft PR7单次评论交付并回读，原6977bytes PR正文保留；不Ready／merge／部署，不直接main／force-push。实际SHA／评论以Git／GitHub为准。整个PI-1／PI-2、十一操作与同一伙伴／壁纸世界没有因此验收。

# 停用控制意图：先落盘、单次派发与未知跨重建保持（仅本地）

> **`LOCAL_SYNTHETIC_ONLY`／`REGISTRY_AUTHORITY_LOCAL_ONLY`／`HOSTED_ADMISSION_NOT_ESTABLISHED`。**
> 新增内部非秘密日志，**不是生产管理服务、控制认证、可信当前主库或恢复设施**。最终 RGI01–17 **17pass／0fail／exit0／25483.517142ms**，`cleanup_confirmed=true`。两条新日志缺陷分别有红→仅修原语→绿证据；不是旧 SQL／custody 或已部署事故。
> `registryStopConfirmed / authorizationGranted / credentialsPublished / hostedAdmission` 始终 **false**；完整 HTTP200、原历史精确 COMMIT 或当前行匹配均不使日志清 pending、重发或发布凭据。

## 1. 有界目标、基线与改动

父提交 `219a8be7eb13266043cddfa54dde9423f4f3117d`，固定分支 `arena/07d7ea5f-alaxee-personal-intelligence`；[PR7](https://github.com/alaxeecc/Alaxee-Personal-Intelligence/pull/7)核为 OPEN／Draft／base main，main 保持 `d9e86795448bd8e58a1a87043acf71703ef8dd9a`。上轮[停用回执与只读观察](REGISTRY_STOP_LOCAL.md)已提交／交付，本轮不是重做或补发它。

在既定 registry 本地目标／低风险持续委托内，先复核治理、现状、相关协议及 bootstrap 的真实 SQLite／sync／重建接线，再限定：**控制意图持久化→pending 持久确认→单次派发；结果未知不重试，原 op／目标／完整前后像跨真正 workerd 终止与重建保持。** 不把只读 observer 当控制日志。

新增六份 MJS 与本说明，仅前向整合 PROJECT_STATE、模块 README、候选说明及 HANDOFF，共十一文件：

| 文件 | 职责 |
|---|---|
| [registry-stop-intent.mjs](registry-stop-intent.mjs) | 默认关闭的内部 SQLite 日志原语，只接显式可信 storage／object ID／配置／send seam |
| [worker fixture](registry-stop-intent-worker-fixture.mjs)／[driver fixture](registry-stop-intent-driver-fixture.mjs) | 仅本地未路由 DO／服务绑定测试外壳，普通 HTTP一律404，无部署配置 |
| [fixtures](registry-stop-intent-fixtures.mjs) | 新自有 PG／实际 workerd＋SQLite、合成私有桥接、SQL 故障及实际 dispose／重建 |
| [tests](registry-stop-intent.test.mjs)／[launcher](verify-registry-stop-intent.mjs) | RGI01–17 与零参数、自有临时目录／进程组的单次验证器 |

**不改／不重跑：** 原 SQL／Hook／RPC／adapter、stop observer／SQL／RS suite、bootstrap／RB、policy／RP、custody／V、RG、原 B／native／strict witness及 intentional exit2、冻结报告／工作流。原用户 Owner／Actor／Client-session／Grant／scope／purpose／destination、RLS／final-check 及允许在途窗口不变；新网关主体不能代替用户。

## 2. 日志实际语义与不开放的能力

### 2.1 非秘密记录与完整行核对

`createLocalRegistryStopIntent(ctx, configuration, objectId, send)` 只供将来受保护的内部调用，不从请求、环境或用户文件发现目标；未配置或 `enabled !== true` 返回 null 且不触 storage／sender。开启后配置闭合、target UUID／64位小写 hex object ID 绑定；**格式和同库标签不构成来源认证或当前性证明**。

新表 `registry_stop_intent_v1` 记录固定 profile、object／target、phase／revision、随机原 operation ID、完整十一字段 before／after JSON、原因。只有全新表创建 empty；已有表缺行／坏行／绑定不符一律拒绝，不补种。**没有 access／refresh／JWT／私钥／wrapping key，也没有读取这些材料的接口。**

- `prepare(beforeImage)` 在首个 await 前复制自有数据属性；拒绝 getter／toJSON／隐藏或 symbol 额外键／自定义 prototype／缺字段。此本地窄 profile 只接受规范 HTTPS issuer、PG UTC 原文时间、可精确推进 epoch（1–9007199254740990）、TTL60–300；不改写原时间或把浮点近似用于撤销。
- after 固定为 before 的 `enabled=false, state=revoked, credential_epoch+1`，其余完整保留；不接调用方 op／任意 after，不改 session／generation。
- 每次转换使用实际 `transactionSync`，在事务仍可回滚时核转换前完整行、条件 UPDATE／RETURNING，**再查实际完整行**，不能只核返回计数。成功后实际 `storage.sync()` 及完整行／单调期限都通过，才产生本实例的一次易失派发资格。

### 2.2 状态与未知

| 状态 | 实际含义与后续 |
|---|---|
| empty／rev0 | 没有持久原操作；只有**本构造函数刚创建表且 startup sync 已确认**才可 prepare 一次。任何重建，包括 untouched empty，都不恢复分配资格 |
| staged／rev1 | 原 op／完整前后像已写入。正常 prepare 返回才表明其本地 sync 已确认；**status／readOriginal 看到 staged 不是前次未知写入的补确认** |
| pending／rev2 | 在调用 sender 前，原 staged 的同一完整原操作已转 pending 并实际 sync；之后不论 transport 成功、异常、超时、COMMIT ACK丢失或迟到，均保持原行 |
| isolated／rev1 | prepare 事务回滚后，若仍能存储，用**同一原 op／前后像**另记不可派发的 `prepare_unconfirmed` 失败标记；不是重试 prepare 或登记写入，不发新 op |

`dispatch()` 在任何 fallible pending 工作前消耗唯一 staged lease。pending 事务与 sync／实际完整行／期限确认后，才在输入 gate 外调用 **一次** sender；并发 dispatch 无第二次出站。没有 alarm、重试、reset、激活、enrol、恢复、发布、清 pending 或分配替代 op 接口。

- stage／pending 的 sync ACK未知：本实例关闭前进；既有非空行不覆盖、不重新 sync 后冒称原 ACK成功。后来的 status／readOriginal 仅是私有历史元数据。
- 连失败标记也写不了：本实例 halted，**任何重建的旧 empty 也禁止 prepare**；不会因移除故障或重启再造 op。此分支没有持久原记录，因此从未允许出站，也不宣称保存了写不进去的材料。
- prepare／dispatch 的本地期限只阻止迟到后继续；外部不合作的 storage／send 属 TCB，不能被 JS 强制终止。pending sync迟到即使以后可读也不得派发；发送后超时／abort 不证明远端回滚。
- 完整 transport 返回（连伪造 `registryStopConfirmed:true` 等字段）也只返回原 pending 的全 false 元数据。**原语没有接受 registry 结算的代码。** 不能把方法 resolve 当停用成功，不能用只读查询替代 journal。
- 重建是实际 `Miniflare.dispose()` 终止 workerd，再以同一持久目录创建新的 Miniflare／workerd；不是重新 new 一个 JS 日志对象。所有重建都无 prepare／dispatch lease。

## 3. 实际桥接范围：不是生产控制 writer

仅新自有 PG17.11／Unix socket 安装**未改的**核心／identity／read／registry／stop fixtures；安装时登记／target／receipt 均为空，然后 harness 显式合成登记、target 和临时随机 caller 登录。运行前后明确激活是**独立测试之间／指定历史变化反例的可信宿主动作**，不是日志能力。

workerd 外壳只 fetch 固定 `.synthetic.invalid/stop`，由 Miniflare `outboundService` 在本进程接收，先检查实际 pending 完整行、op 及真实 sync trace，再通过受限本地 caller 调用原 stop SQL／实际 COMMIT 或 ROLLBACK。这不是公网 HTTP、托管 Auth、真实控制认证或把 PG 驱动接进生产 Worker。

- 原 SQL 仍先取 `(1446972231,2)` 排他事务锁／核完整 before，停用和精确 op／前后像／xid 回执同事务，deferred 双侧检查最终 COMMIT；函数返回／UPDATE 数量不是 COMMIT。
- `db.observe(original)` 另开受限 READ ONLY 原 op 观察，复用未改 observer、自己的实际 COMMIT；只报告原历史精确提交与当前登记是否相同。没有回执仍 UNRESOLVED，不把 revoked／更大 epoch／timeout 当提交或回滚证明。
- 即使另行观察到精确原 COMMIT，日志仍为原 pending；此单元**不提供生产可信当前来源、持久结算 API或跨库原子性**。同库 UUID／xid／receipt、SQLite行或新进程都不能证明 hosted 当前主库、连续历史、排除旧执行者或恢复。

<a id="registry-stop-intent-regressions"></a>

## 4. 两条新日志缺陷：保留反例，不抹红轮

### RGI05：prepare 失败后仅内存 halted，留下可复用空槽

初稿 prepare 的实际事务 ABORT 后行仍 empty，原 op／前后像未留下失败记录。首轮 **15／1／21524.247178ms**，唯一失败为 `RGI_FAILED_PREPARE_LEFT_REUSABLE_EMPTY_SLOT`；红轮确实观察到 empty，**没有观察到派发，也不声称红轮执行了后续重建分支**。

只改新日志原语：在失败后原行仍确切 empty 时，将**原计划、原 op、完整原像**写到 isolated 并实际 sync／核行；已经 staged／pending 或写入 ACK未知的非空行不动。不发新 op，不重试 prepare／sender，也不声称原 prepare 成功。test／worker／driver／fixtures／launcher 五份逐字未改，第二轮 **16／0／24061.923968ms**；五种 stage SQL故障／实际重建分支均执行通过。

### RGI17：连隔离标记也失败，重建 empty 又可分配新 op

复查该失败分支时，追加 RGI17：实际 SQLite trigger 拒绝所有意图／失败标记 UPDATE，原 empty 保留；可信 harness 移除**故障 trigger**（不 reset 行），终止并重建真实 workerd，再请求 prepare。未修代码真的接受了新 prepare，第三轮 **16／1／25324.894503ms**，`Missing expected rejection: RGI_EMPTY_RECREATION_ALLOCATED_REPLACEMENT_OP`。**只到重新分配，没有第二次 stop／出站**。

只改原语为：prepare 资格默认已消耗，仅本构造函数新建表后才暂置可用；startup sync 不确认就不暴露实例。任何已有表，包括 empty，都不恢复该资格。无再写／新持久标记／新 generation／自动恢复。RGI17、其余16项和 fixture／launcher 五份红绿逐字未改，第四轮 **17／0／25483.517142ms**。

追加 RGI17 前，原 RGI01–16 **前26079bytes**完整保留，SHA-256 `4b3498b803074aca409b4bdd6cfcdd3891cbe8fae5380b0f7d7e584abfcfdc87`。两次修复均为新 primitive 的本地缺陷，不归因旧 SQL、bootstrap、云事故或用户误点合并。

<a id="registry-stop-intent-local-evidence"></a>

## 5. 实际验证、准确计数与复查命令

| ID | 实际覆盖 |
|---|---|
| RGI01 | 默认关闭无 capability 访问、严格配置／getter拒绝、固定 singleton、所有普通 HTTP404、无管理／凭据 API |
| RGI02 | 完整原像／同一 op持久 stage、await前快照、真实重建后 staged 不续发 |
| RGI03 | 两个 prepare仅一胜者、完整 pending／真实 sync先于单次实际 stop、12并发拒绝、成功 transport也不清原行 |
| RGI04 | 非闭合／非法完整像、epoch耗尽／类型／时间等拒绝；实际 worker 中 getter／toJSON／隐藏／symbol／prototype 不执行／拒绝 |
| RGI05–06 | 两阶段各 ABORT／AFTER FAIL／有效但非预期 op、before／after像改写，共十个真实 SQLite反例；事务回滚、失败保留／单次 lease消耗及实际重建 |
| RGI07 | 真实 stage／pending sync之后外壳合成丢ACK；后来读取／重建不能补认，零派发 |
| RGI08–10 | 真正 stop COMMIT后合成丢ACK、实际 ROLLBACK＋HTTP200、SQL完整陈旧前像拒绝；原 journal均不清除／替换 |
| RGI11 | 本地超时后桥接仍真正 COMMIT，迟到结果不改原 pending／不重发 |
| RGI12 | stop函数返回但原 PG事务未COMMIT时终止真实 workerd；同SQLite新runtime仍pending，旧桥接随后COMMIT也不能使新实例续发 |
| RGI13–14 | redirect／非200／超限／未完EOF拒绝；伪造成功flags不可信；历史精确COMMIT与后续当前行不同分开，journal不变 |
| RGI15 | 损坏op／target不符／配置关闭／已有表缺行均失败关闭，恢复配置也无 lease，不补种 |
| RGI16–17 | 真实sync后ACK迟于单调期限仍零派发；失败标记也写不入／旧空槽在实际重建后不分配新op |

已核存在的 Node22.22.3；依赖全部已存在，**本轮安装／升级0**：Miniflare4.20260730.0、workerd1.20260730.1、esbuild0.28.2、pg8.23.1、embedded PG17.11.0-beta.19。十二份 tracked manifest／lock 原字节保持；未调用／探测／安装 Python。

仓库根可复查（这里是已执行命令的复查入口，**不是要求重复运行**）：

```sh
for p in services/memory-api/registry-stop-intent.mjs \
         services/memory-api/registry-stop-intent-worker-fixture.mjs \
         services/memory-api/registry-stop-intent-driver-fixture.mjs \
         services/memory-api/registry-stop-intent-fixtures.mjs \
         services/memory-api/registry-stop-intent.test.mjs \
         services/memory-api/verify-registry-stop-intent.mjs; do
  NODE_OPTIONS= NODE_DISABLE_COMPILE_CACHE=1 /usr/local/bin/node --check "$p"
done

env -i PATH=/usr/local/bin:/usr/bin:/bin NODE_OPTIONS= NODE_DISABLE_COMPILE_CACHE=1 LANG=C LC_ALL=C TZ=UTC \
  /usr/local/bin/node services/memory-api/verify-registry-stop-intent.mjs
```

六 MJS 首轮语法通过；两次修复仅重查改变的 primitive，追加 RGI17 时仅重查 test／launcher。launcher 额外参数、直接test缺专用标记两入口负控各 **expected／actual exit1，stdout空，suite未开始**；单列，不计安全测试通过数。

| 独立轮次 | 发现／pass／fail | exit | TAP总耗时ms | 外层包装ms | stdout bytes／SHA-256 |
|---|---|---|---|---|---|
| 1：RGI05红 | 16／15／1 | 1 | 21524.247178 | 21616.7238 | 8724／`c6690e571b45a359bec0e74c915b9d3a9dc8a440d7e7d77dee163f6de4536bc2` |
| 2：仅修原语 | 16／16／0 | 0 | 24061.923968 | 24153.711543 | 7924／`344c43da1cd4525ce7c064dbd2b51a39847023a9e4fb4b7075c09fd53b7d69c4` |
| 3：追加RGI17红 | 17／16／1 | 1 | 25324.894503 | 25424.245451000003 | 9029／`0abbd9d10e0f2906d86569190b84ceae8b03e62eac84871d3bbd10be18b916a8` |
| 4：仅修原语，最终 | **17／17／0** | **0** | **25483.517142** | 25580.130079000002 | 8330／`cc282f3fa2ec2aebf928690db6c51361f68891bf90f25780dffd3c83a5074fac` |

不是累计66项通过，也不与 RS17／RB15／RP16／RG12／V17等历史结果相加。四轮 source hashes 在各自运行前后均不变；两组红绿中仅 primitive 改变。每轮 suites／cancelled／skipped／todo0，stderr0、signal／外层error=null，PG170011／TCP空／fsync及sync on；`cleanup_confirmed=true`、timeout／overflow=false。最终：

- **12** 次合成桥接派发，**7** 次实际 stop SQL调用，**5** 次已观察本地 stop COMMIT、**2** 次已观察ROLLBACK、**1** 次成功COMMIT后的合成ACK丢失。它们是不同边界的计数，不能称12次已提交停用。
- **72** 次新本地 runtime启动，包含故障及同目录重建，不是72项通过。open runtime／新caller connection、网络拒绝／意外出站均 **0**。
- launcher校验固定17发现、完整 TAP计数／范围flags、进程组退出、0700自有临时 HOME／TMPDIR与0600同值随机marker、目录inode／uid、PG目录已清、只删除本次自有目录。未知所有权／退出保留本次目录，不广扫、不恢复原writer。每测试20秒／文件120秒／外层150秒，stdout／stderr各≤64KiB；Node网络tripwire不是OS沙箱。

最终六源指纹（依赖由原lock、旧源码由父SHA限定；不是传递依赖审计）：

| 文件 | bytes | SHA-256 |
|---|---|---|
| registry-stop-intent.mjs | 11786 | `8258023aa53d90deaa1a5886fed2a7627c2bd3984b48d21e5b269f5a8b07d6ef` |
| registry-stop-intent-worker-fixture.mjs | 4418 | `f80f5e33a18b5830b128ea941dde9cae696d720e38515ef68eb956c2947d6fde` |
| registry-stop-intent-driver-fixture.mjs | 842 | `c8e6abe23481ad90ab1df73fa36d1658de12a733d92b1d761cdf950bc0287241` |
| registry-stop-intent-fixtures.mjs | 13813 | `6904305343a7a524d85465613c28a8a72d426f4611bd312968efd6c7f6cab1ba` |
| registry-stop-intent.test.mjs | 27616 | `44f08022763bc7b2666950b6debd96c581a39eefbd02c22146de65d3abb5281f` |
| verify-registry-stop-intent.mjs | 7193 | `6a6332a07d36cc8a13f1a1b4ac41bcbde9c0b20115c14ef4126de6f0a104a256` |

## 6. 未证明事项、权限与下一停点

ACK丢失／迟到是在**实际成功 sync／COMMIT之后测试外壳制造**；SQL ABORT／FAIL／整行改写是真实本地事务故障，不是物理断电／磁盘／云复制故障。若所有写入失败，不可能声称原op已持久；此实现只确保该分支无出站且重建不新分配。特权宿主删表／替换函数、整库旧快照／新空目录或恶意 connector不在本地保护内，缺独立当前头／连续性／旧执行者排除仍不能恢复或开放。

可靠停用依然须**可信登记撤销真正COMMIT且精确结算可确认**；ban／logout不是登记撤销，JWT≤300秒不是全系统固定停止界限。这里没有固定COMMIT耗时或所有旧入口已关闭的证明，没有控制身份／最小ACL生产接线、真实初始session来源／安全交接／唯一holder、原用户业务／发布接线或Secret生命周期；bootstrap的sealed-unreleased继续不发布。

仅当前固定分支独立提交／push，以原Draft PR7追加一次本单元交付评论并精确回读、保留6977bytes原正文；实际SHA／评论以Git／GitHub回读为准。**不Ready／合并／部署，不main／force-push。** 不读取真实项目、配置／session／记忆／业务／JWT／JWKS／key／Secret／日志／账单，不调用云连接器或真实Auth／Hook／ACL／资源／binding／费用／CI。app开启不扩权。原公开问询继续 `MANUAL_HANDOFF_PAUSED_UNCONFIRMED`，题文／复制稿不动，不搜索／轮询／补发／换渠道或派用户查帖；已消费的一次性许可不续用。

**下一本地优先：** 先有界收敛“读取原持久意图→原op只读精确观察→仅私有原操作结算事实持久化”的接线及验收；不据缺回执清槽，不重发stop，不把历史COMMIT当独立当前性／恢复或授权，不开放凭据。真实控制身份／来源／当前头、真实账号／Hook／ACL／Secrets／部署、新数据资源费用或实质保证取舍仍须具体影响、推荐、验证和失败停点后集中取得明确决定。整个PI-1／PI-2、十一操作、同一伙伴与壁纸世界均未因此验收。

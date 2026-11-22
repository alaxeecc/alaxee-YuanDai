# 原停用操作的只读观察与私有结算事实日志（仅本地）

> **`LOCAL_SYNTHETIC_ONLY`／`REGISTRY_AUTHORITY_LOCAL_ONLY`／`HOSTED_ADMISSION_NOT_ESTABLISHED`。**
> 已接通**读取原持久 pending → 原 op 精确只读观察／观察事务实际 COMMIT → 另表保存私有观察事实**。最终 RGS01–20 **20pass／0fail／0cancelled／exit0／41509.008913ms**，`cleanup_confirmed=true`。不是生产控制认证、可靠停用服务、独立当前性或恢复设施。
> 原 `registry_stop_intent_v1` **不 UPDATE／DELETE／清槽／重发**；`registryStopConfirmed / authorizationGranted / credentialsPublished / hostedAdmission / currentMatchEstablished / independentCurrentnessEstablished` 始终 **false**。历史精确 COMMIT、当时行匹配、独立可信当前性是三件不同的事。

## 1. 有界范围与基线

父提交 `c78c580e4e4e54a228bdb97238b075b48b09d626`，固定分支 `arena/07d7ea5f-alaxee-personal-intelligence`；[PR7](https://github.com/alaxeecc/Alaxee-Personal-Intelligence/pull/7)核为 OPEN／Draft／base main，main 仍 `d9e86795448bd8e58a1a87043acf71703ef8dd9a`。[前置意图单元](REGISTRY_STOP_INTENT_LOCAL.md)已经完成并交付，不补发、不改写其评论或证据。

按既定 registry 本地目标与持续低风险委托，先只读核治理、产品边界、现状、原意图／observer／SQL 及真实 workerd 接线，再说明本轮验收方向后实施。新增六份 MJS 和本说明，前向整合 PROJECT_STATE、模块 README、候选与 HANDOFF，共十一文件：

| 文件 | 职责 |
|---|---|
| [registry-stop-settlement.mjs](registry-stop-settlement.mjs) | 默认关闭的内部私有观察日志；只读原 pending，观察前写序号／sync，结果严格绑定后另表保存 |
| [worker fixture](registry-stop-settlement-worker-fixture.mjs)／[driver fixture](registry-stop-settlement-driver-fixture.mjs) | 仅本地 getWorker／服务绑定测试外壳，普通 HTTP404，无生产路由／部署配置 |
| [fixtures](registry-stop-settlement-fixtures.mjs) | 新自有 PG、实际 workerd／SQLite、受限 read-only caller、固定私有合成桥接与故障／实际重建 |
| [tests](registry-stop-settlement.test.mjs)／[launcher](verify-registry-stop-settlement.mjs) | RGS01–20，零参数、自有临时目录／进程组的单次验证器 |

**不改／不重跑：** 原 stop SQL／observer／RS、intent／RGI、bootstrap／RB、policy／RP、custody／V、RG、adapter／Hook／RPC／原用户业务、B／native／strict witness及 intentional exit2、冻结报告／工作流。220 个预检保全文件及十二份 manifest／lock 的模式、字节和 SHA-256 保持。原 Owner／Actor／Client-session／Grant／scope／purpose／destination、RLS／final-check、允许在途窗口及单一伙伴／壁纸产品目标不变。

## 2. 接口、绑定与真实记录

### 2.1 不是接受成功布尔值的 settle API

`createLocalRegistryStopSettlement(ctx, configuration, objectId, observeOriginal)` 只接显式可信内部 seam。缺配置或 `enabled !== true` 不触 storage／observer；开启时闭合数据属性配置、固定 profile、target UUID 和64位小写 hex object ID。无环境／目标发现、网络客户端、普通管理 HTTP、控制身份认证或凭据接口。

只暴露 `status()` 和**零参数** `observe()`；不存在 `settle(result)`、reset／clear／release／credentials。调用方不能选择 op、替换 before／after，或传入 `committed:true` 取得历史结算事实。

`observe()` 自行读取唯一原意图行：固定 slot／schema／profile／object／target，必须是 `pending / revision2 / dispatch_unconfirmed`，原 UUID 和完整十一字段 before／after 均严格验证。after 必须精确为同一 before 的 `enabled=false, state=revoked, credential_epoch+1`；其余身份、session、generation、时间与 TTL 不变。empty／staged、坏行／缺行／绑定不符不得观察或造新 op。

### 2.2 另表、先记观察再调用

新非秘密 SQLite 表 `registry_stop_observation_v1` 保存连续 `sequence`、固定绑定、原 operation ID、**完整原意图行的规范 JSON**、phase、outcome 和 `match_when_observed`。没有 access／refresh／JWT／私钥／wrapping key，也不读取 bootstrap／custody 的秘密表。

一次显式观察：

1. 短 gate 内重读原 pending 和全部既有历史；新序号只能是原历史长度＋1，最多64。真实 `transactionSync` 中 INSERT `observing`，核实际完整历史及原意图；真实 `storage.sync()` 和期限／完整历史复核成功后，才允许调用观察 seam。
2. gate 外**一次**调用 `observeOriginal`，传冻结的固定 profile／object／target、原 op／完整前后像、本次观察序号和 abort signal。不调用 stop sender，不生成替代 op／session／generation，也不分配原意图的 lease。
3. seam 必须返回闭合的**原绑定＋本次序号＋observer 结果**。同步复制自有数据属性；拒绝 getter／toJSON／symbol／隐藏额外键／自定义 prototype、裸成功布尔值、无绑定结果、错 profile／object／target／op／十一字段像／序号以及矛盾／放行 flags。只接受 `UNRESOLVED`、`EXACT_COMMITTED_CURRENT_MATCH`、`EXACT_COMMITTED_CURRENT_DIFFERS` 三个一致的本地观察结果。
4. 再入短 gate，重核**原 pending 与全部旧历史均未变**；真实事务将**本次 observing 行**变为 recorded，再核整份实际历史（不只 RETURNING）。真实 sync／期限／整行通过后，仅此次调用返回 `observationWriteAcknowledged:true`。

旧记录不 UPDATE；没有 DELETE／槽位回收。序号只是本地观察顺序，不是新 stop operation／独立时间锚或授权 epoch。64次容量满后失败关闭，不自动清理／换 journal。状态查询／构造函数均不自动查询 PG。

**信任前提不能省略：** `observeOriginal` 与配置／ctx／宿主仍是明确可信 seam；echo、格式、SQLite 或同库 UUID **不是签名、来源认证、独立当前头或远程证明**。完整恶意 seam 仍可制造一套完全一致的假历史，本轮不防；这里拒绝的是调用方输入、缺绑定／错绑定和无效结果，不能把本地严格形状核验说成生产控制认证。

## 3. 历史、当前快照与未知分开

| 字段／状态 | 唯一可表达的含义 |
|---|---|
| `NO_OBSERVATIONS` | 尚无私有观察记录；不表示原 stop 未执行／回滚或槽位可复用 |
| `OBSERVATION_PENDING`／observing | 本次观察未形成可确认的完整 recorded 结果；原操作结算仍不得据此推断 |
| recorded＋`UNRESOLVED` | 观察事务自身已按接口成功结算并保存，但没有精确原 op 回执；**不是原 COMMIT，也不是原 ROLLBACK 证明** |
| recorded＋`EXACT_COMMITTED_CURRENT_MATCH` | 此次只读观察看到了原精确历史 COMMIT，且观察快照的当前行恰与原 after 相同 |
| recorded＋`EXACT_COMMITTED_CURRENT_DIFFERS` | 原历史精确 COMMIT 仍在，但此次观察快照的当前行已不同／缺失；不能报当前停用 |
| `currentRowMatchedWhenObserved` | 只属于某次已保存快照，true／false；UNRESOLVED／observing 为 null。**没有“现在仍匹配”的字段** |
| `everHistoricalCommitObserved` | 私有旧记录中至少一次精确历史 COMMIT；不随当前行变化撤销旧事实，不代表最新当前性／服务许可 |
| `observationWriteAcknowledged` | 只在本次 `observe()` 的最终写入／sync／期限均确认时为 true。status／重建读取恒 false，不能补认旧 ACK；也不是原意图、原 writer COMMIT ACK或当前授权 |

- 缺回执、另一个 op 的回执、当前行恰为 revoked、更大 epoch、timeout、observer 出错／自己 COMMIT 未确认，都不能推断原 op 已 COMMIT 或 ROLLBACK。不清原 pending，不重放 stop。
- 观察未结算、无效结果或最终写失败时，本实例 halt 前进；只读 status 仍可报告可验证的既有历史。最后一行 observing 时，**实际重建也不能重试／覆盖它**。已 recorded 后可由内部调用者另起**新的显式只读观察序号**，不是自动重试旧操作或重认旧 ACK。
- observing 写事务完全回滚时没有持久观察事实，seam 从未被调用；不声称写失败的标记已经落盘。最终 recorded 的 sync ACK未知时，行可能实际已保存；以后仅读到 stored history，不补认旧调用成功、不恢复派发／发布。
- 旧历史曾精确 COMMIT，后续却缺精确回执时，不抹旧事实、不把 absence 写成 rollback；保留本次 observing／未知并 halt。整个 PG／SQLite 历史一起回退则仍无法靠同库材料检测，不能称恢复设施。
- 未确认／迟到的 callback 不得转 recorded；真实 workerd 终止／同 SQLite 新 Miniflare 重建后，旧观察者稍后真正 COMMIT 及返回，仍不能改新 journal、重新观察或恢复原 dispatch／release。

所有返回值的生产停用／授权／发布／hosted admission／当前匹配保证／独立当前性 flags 恒 false。即使 `observationWriteAcknowledged` 与历史 COMMIT 都为 true，原意图仍逐字段是原 pending；bootstrap 仍 sealed-unreleased，没有发布通路。

## 4. 实际只读接线，不是生产控制来源

只在新自有 PG17.11／Unix socket 安装**原样** core／identity／read／registry／stop fixtures；安装不登记 gateway／target／receipt。随后 harness 显式创建合成 target／登记及临时随机 caller 登录，非真实 Auth／控制身份。测试之间的 activate／指定历史变化和特权破坏是自有目标的可信故障设置，不是原语提供的功能。

实际 workerd／SQLite 通过固定 `.synthetic.invalid/observe`、Miniflare 私有 `outboundService`，先核实际 observing／完整原 pending／真实 sync trace，再使用原 `createLocalRegistryStopObserver`：新的 READ COMMITTED READ ONLY 事务、500ms锁／1000ms语句限制，精确原 target／op／前后像，SELECT 后**自己的真实 COMMIT 与连接关闭**才返回本地事实。真实 caller 的 `transaction_read_only=on` 与完整参数／步骤已核。

只读事务的 SELECT 返回不是结算；实际 aborted transaction 的 COMMIT 返回 ROLLBACK、查询错误、错原 op投影及成功只读 COMMIT后的合成丢 ACK均不能保存为精确事实。原 writer 的函数返回／UPDATE数仍不是其 COMMIT。观察者关闭自身只读连接不结算／取消原未知 writer。

fixture 的固定私有 `/stop` 仅用于先建立原意图／真实 stop／ROLLBACK／丢 ACK 等前置场景，复用原 intent 和 SQL；**新增 settlement 原语没有 stop 函数、sender 或 writer 权限接线**。所有普通 HTTP404，driver只由 getWorker 调用。桥接全量 EOF、严格 JSON／≤16384bytes等只是新本地测试外壳，不是经过 TLS／托管 Auth 验证的生产 transport。

<a id="registry-stop-settlement-regression"></a>

## 5. RGS14真实反例、失败尝试与最终修复

初稿将整次 observe（包含 gate／sync）放进总 `Promise.race`，并在观察开始就安排 abort timer。RGS14 在真实 sync 后合成延迟 ACK600ms、本地期限250ms；实际观察 RPC卡住，没有在故障延迟结束后结算。**没有观察到 stop 重发、pending清除或凭据发布。**

第一轮另有 RGS05 的可信“后续 revoke”测试构造漏推进 epoch，被未改 SQL 的 `RGW_REGISTRY_EPOCH_ADVANCE_REQUIRED` 正确拒绝。修正测试设置为同时推进 epoch，保留“高 epoch仍不证明原 op”断言；未改 SQL或降低原规则。RGS14的测试最初只给后续查询加有界等待，未覆盖卡住的 observe RPC本身，第二轮仍 timeout；两轮 RGS15–20 的 runtime-leak hook失败是该在途 case 直到 suite after 才退役的连带影响，不把它们算成通过或六个新产品缺陷。

随后将**observe RPC本身也纳入独立3秒反例 guard**，不放宽成功／未知／原 pending／期限断言。第三轮收敛为 **19pass／1fail／0cancelled／40920.016722ms**，唯一 `RGS_LATE_SYNC_INPUT_GATE_NOT_RELEASED`，其余19项及逐项清理通过。

只修新原语：先移除总 race、保留全程 abort timer，第四轮仍 **19／1／40517.858789ms**、同一错误；这次尝试**没有修好**，保留证据。最终只改新原语为：

- gate／sync始终由当前调用直接 await；**持 gate 等 sync 时没有竞争／abort timer**；sync返回后检查原单调 deadline、完整状态，不许迟到继续；
- timer／abort竞争只覆盖 gate **外**的那一次 read-only seam，按剩余期限设置；进入最终落盘 gate **前撤销 timer**；
- 保留 busy／halt、原完整绑定、观察前标记、最终整历史核验和所有放行 false，不以返回速度牺牲未知保持。

第五轮 **20pass／0fail／0cancelled／41509.008913ms／exit0**。第三→第四→第五轮的 test／worker／driver／fixtures／launcher **五份见证逐字不变**，只有新 primitive 改变；原语初稿 SHA `cf3c44081b17109b92c8068fd9a700f24c05b81ae15681bbe9ac902d15be78ed`，未成功中间尝试 `5a0fb9db2f1b7c69a34bea44f966ab4a45ea963ff5fee2e8c0c7035f1b9182b1`，最终见下表。这里只证明本地反例与修复后的行为，不猜测 workerd 内核机制、物理磁盘故障或整体停用上界。

**期限不是强制存储结算保证：** 不合作的可信 `storage.sync()` 不能被 JS强行终止；本实现等待 gate内工作真正返回再拒绝迟到，不能承诺任意卡死 seam 也按本地毫秒数完成。外部观察超时也不证明 SQL回滚。这个限制比把未退休的 gate 丢到后台后冒称完成更准确。

<a id="registry-stop-settlement-evidence"></a>

## 6. 实际验证与准确计数

| ID | 实际覆盖 |
|---|---|
| RGS01–02 | 默认关闭无 capability触碰、严格配置／getter不执行、singleton／HTTP404／无原始settle或release API；只能读原完整pending，空／staged不造op |
| RGS03–04 | 原 writer实际COMMIT后丢ACK／实际ROLLBACK＋HTTP200；自己的read-only COMMIT／close→私有sync，原pending不变；显式再次观察同原op而非重试stop |
| RGS05–06 | 别的op回执／相同revoked／高epoch仍UNRESOLVED；旧历史MATCH与后续DIFF分别保存，旧快照不当现在的授权 |
| RGS07–08 | SELECT后持住真实只读COMMIT仍observing、12并发拒绝／零额外connector；观察COMMIT ACK丢失／真正ROLLBACK tag／查询错误／错SQL原op拒绝 |
| RGS09–10 | 裸成功／无绑定、错profile／object／target／op／前后像／序号及矛盾flags；getter／toJSON／symbol／隐藏／prototype、重复JSON／redirect／非200／超限／未完EOF拒绝 |
| RGS11–12 | observing INSERT五种、recorded UPDATE五种真实SQLite ABORT／AFTER FAIL／原op／完整意图／原行或outcome改写，事务内实际整行回滚／完整历史核验 |
| RGS13–14 | 两阶段真实sync后的合成丢ACK／600ms迟ACK、迟到只读观察；读取／实际重建不补认，不继续／发布；RGS14完整红绿如上 |
| RGS15–16 | 真实workerd在观察COMMIT未结算时终止／同SQLite新runtime；旧COMMIT／结果迟到不复活；坏／缺原行、坏历史、gap／target不符／disabled不补种或清理 |
| RGS17–20 | 最多64次新的显式只读观察、满后／重建不回收；后来缺receipt不抹旧精确历史；AFTER INSERT改旧历史及观察在途改完整原像均拒绝最终保存 |

Node22.22.3及现有依赖已核：Miniflare4.20260730.0、workerd1.20260730.1、esbuild0.28.2、pg8.23.1、embedded PG17.11.0-beta.19；**本轮 npm安装／升级0，未调用／探测／安装Python**。六 MJS语法通过，之后只对发生变化的 test／primitive重查。launcher额外参数、直接test缺专用标记两入口负控均 **expected／actual exit1、stdout0、suite未启动**，单列不混入20项。

仓库根的实际命令（复查入口，**不是要求重复运行**）：

```sh
for p in services/memory-api/registry-stop-settlement.mjs \
         services/memory-api/registry-stop-settlement-worker-fixture.mjs \
         services/memory-api/registry-stop-settlement-driver-fixture.mjs \
         services/memory-api/registry-stop-settlement-fixtures.mjs \
         services/memory-api/registry-stop-settlement.test.mjs \
         services/memory-api/verify-registry-stop-settlement.mjs; do
  NODE_OPTIONS= NODE_DISABLE_COMPILE_CACHE=1 /usr/local/bin/node --check "$p"
done

env -i PATH=/usr/local/bin:/usr/bin:/bin NODE_OPTIONS= NODE_DISABLE_COMPILE_CACHE=1 LANG=C LC_ALL=C TZ=UTC \
  /usr/local/bin/node services/memory-api/verify-registry-stop-settlement.mjs
```

| 独立轮次 | tests／pass／fail／cancelled | exit | TAP总ms | 外层包装ms | stdout bytes／SHA-256 |
|---|---|---|---|---|---|
| 1：夹具epoch错误＋RGS14 timeout／连带hooks | 20／12／7／1 | 1 | 58104.729715 | 58214.442712 | 15802／`ccb10bee32f8705435198ab8c6dfe2fb4fd59f619e947e31e2f46cd98742f838` |
| 2：纠正epoch／后续查询guard仍未覆盖原RPC | 20／13／6／1 | 1 | 58009.660987 | 58111.389913 | 15101／`03086cb6586ffdf75a25f552dc447afab74e9300bdc5cfd2b01aed6388a1cad3` |
| 3：原RPC有界guard，唯一RGS14红 | 20／19／1／0 | 1 | 40920.016722 | 41039.95168 | 9540／`3f5b924ba99c320fc1bcb52b090353e4fbdcd476ddc5e4f4a4c555e87bdc0c6f` |
| 4：只修primitive移总race，仍红 | 20／19／1／0 | 1 | 40517.858789 | 40625.944774 | 9539／`5771ec96e45c9037f80ed3d9362104aa360a7bc66594431fdd6f325954cf2f33` |
| 5：只修primitive将timer严格移gate外，最终 | **20／20／0／0** | **0** | **41509.008913** | **41612.736889** | 9009／`369f4e4e9f1d0c06600949d8d70bd3a5ee9644c5440b443cba31b5aac7b29c85` |

五轮是独立运行，不累计为100项或与RGI17／RS17／RB15等相加。各轮 suites／skipped／todo0、stderr0、signal／外层error=null、源运行前后hash不变，最终清理都确认；前两轮cancelled1及连带hooks如实保留。新PG170011、TCP空、fsync／synchronous_commit on；安装不登记。最终：

- **60**次原 intent合成派发、**20**次真实stop SQL调用、**19**次harness观察到的writer COMMIT、**1**次ROLLBACK、**1**次实际成功COMMIT后合成丢stop ACK。这些包含故障／别的op反例，**不是60或19次生产可靠停用**。
- **120**次只读观察桥接、**115**条观察连接、**112**次harness看到的实际read-only COMMIT（其中**1**次之后合成丢ACK，还含迟到结果）。它们不是112次已确认私有保存或原writer COMMIT数。
- **97**次Miniflare/runtime启动含故障与同目录重建，不是97项测试。open runtime／caller connection、网络拒绝／意外出站最终均 **0**。
- launcher核20项固定发现／计数／flags、自有0700临时HOME／TMPDIR与0600同值随机marker／目录inode及uid、进程组退出、PG目录已清；只删除本轮自有目录。每case20秒、文件120秒、外层150秒、stdout／stderr各≤64KiB；未知所有权或进程结算保留本次目录，不广扫、不恢复原writer。

最终六源指纹（不是传递依赖安全审计）：

| 文件 | bytes | SHA-256 |
|---|---|---|
| registry-stop-settlement.mjs | 13503 | `5e0b2642a1d338e8bc5604fb4aa19dc4e6835cb779aa2b3882d34fc1afa791b2` |
| registry-stop-settlement-worker-fixture.mjs | 6587 | `640558cc671fa4f4b0a46edeacb9b3b553fa61084f33ecbffd00555b4fcd854f` |
| registry-stop-settlement-driver-fixture.mjs | 828 | `b88d48998f00fd6064059bf60516edb4c17aaacfd9e6c99947dee77fa79dab4a` |
| registry-stop-settlement-fixtures.mjs | 17117 | `e22cd918d0701ed9498adb3394cebe92a9278d833f6796cca2ff324a10e247e2` |
| registry-stop-settlement.test.mjs | 34398 | `d92eff1c2f8c9c4ce2ec0c36b81e01174158b4542f3dd663ec72ee87b59ef12d` |
| verify-registry-stop-settlement.mjs | 7413 | `47af6df780ac8c5f776a9edd45f18ae2a66825f95dff6a3f347afa3a9f6dcc56` |

<a id="registry-stop-settlement-boundaries"></a>

## 7. 未证明事项与权限保持

ACK丢失／迟到均是**真实成功sync／COMMIT之后的合成外壳故障**；SQL ABORT／FAIL／改行／div0和实际 aborted-transaction ROLLBACK是真实本地故障，不是磁盘／断电／复制、公网或托管实证。Node网络tripwire不是OS沙箱。特权宿主／connector、删表／新目录、整库旧快照或一致伪造的历史仍在信任边界外；同库receipt／xid／target、SQLite和新进程均不建立独立当前主库、连续性、旧执行者排除或恢复。

可靠真实停止仍须可信登记撤销真正COMMIT及精确结算。ban／logout不是登记撤销，JWT≤300秒不证明全系统固定停止界限；本轮没有全入口关闭、writer COMMIT或任意不合作seam的固定耗时上界。原用户权限、B／native／strict及原允许在途窗口不变，bootstrap sealed-unreleased没有被接到发布。

仅当前固定分支独立commit／普通push，以原Draft PR7一次本单元评论交付并精确回读；6977bytes原正文保留，实际SHA／评论以Git／GitHub为准。**不main／force-push，不Ready／合并／部署。** 无云连接器或真实项目、配置／session／记忆／业务／JWT／JWKS／key／Secret／日志／账单读取，无真实Auth／Hook／ACL／Secret／binding／资源费用／部署／CI。app开启不扩权。原公开问询继续 `MANUAL_HANDOFF_PAUSED_UNCONFIRMED`，不改题文／复制稿、不搜索／轮询／补发／换渠道或派用户查帖；已消费许可不续用。整个项目／main仍未部署，保留误合并基线正常开发，不当阶段验收。

<a id="registry-stop-settlement-next"></a>

## 8. 下一真实依赖停点

本地原意图、一次派发、精确只读观察及私有事实保存已有本轮证据；**下一先只读收敛受保护控制入口的可信来源／最小权限、当前登记与凭据发布的集成缺口和具体准入方案**，不继续把更多本地通过数当上线依据。

真实控制身份、初始session来源／安全交接／唯一holder、全部旧入口／原用户业务／当前登记及发布前门、Secret生命周期、独立当前头／连续性／排除旧执行者／恢复仍开放。涉及真实账号／Hook／ACL／Secrets／部署、新数据资源费用或实质安全保证取舍，仍先说明具体影响、推荐、验证与失败停点，再集中取得明确决定；不让用户猜SQL参数或找token。整个PI-1／PI-2、十一操作、同一伙伴及壁纸世界体验未因此验收。

# PI-1 合成会话存储／Worker 运行依赖验证

**原 Worker 状态仍为 `LOCAL_BLOCKED_WORKER_TLS_CLOUD_NOT_RUN`。另经明确批准的[本地 Node HTTPS 变体](node/README.md)为 `LOCAL_NODE_HTTPS_PASS_CLOUD_NOT_RUN`；二者不互相改写。不要部署任何候选，也不要在目标库运行这里的迁移。**

用户已明确“允许在现有 Worker＋专用 PG 上做一次仅合成数据的验证”，即批准[身份规格 §8.10](../../docs/architecture/PI_1_3_IDENTITY_CONTROL.md#synthetic-session-runtime-plan)。本目录是该单元的隔离实现与真实本地 PG 证据，不是新的离线状态模型、PI-1.24、登录服务或 PI-2。之后用户通过 `runtime_adjustment_plan → approve_local_node` 另行批准**仅本地 Node 请求入口适配与免费托管公开评估**，不创建资源／部署／读取秘密或真实数据；原 20 次 Worker 云端 Plan 不自动适用于新承载。原 Worker TLS 阻塞及通道／预算停点保留；**目标探测 0 次，目标 SQL／Secrets／部署写入均为 0**。现有入口未被 Agent 替换或探测。

## 1. 实际结果，不将阻塞改记为通过

[自审／修正及未解阻塞](REVIEW.md)；[前置完整本地报告](verification/local-validation.json)绑定 19 个输入文件 SHA-256 及候选 bundle 摘要。`f843f34` 交付已回归原 Worker 工程配方，`817fc00` 续作原生补充。本轮新增独立 Node HTTPS 集成；原主报告 19／原生报告 9 个输入均未改变，**两者复用、不重跑或重写**。新 Node 14 方法、原生 TLS 3 个 case、驱动函数 4 个控制与原主配方分开记数：

| 层次 | 实际结果与边界 |
|---|---|
| Node＋新临时 PostgreSQL 17.11 | N01–N14 **14/14** 通过；固定 20 槽配方的每个 handler 在一个新 Node 进程运行，20 个进程均退出，并发峰值 2。每 handler 一次 PG Client 连接尝试。另有单列的 admission COMMIT ACK 丢失测试；不把它加进目标 20 次配额 |
| 本地 workerd | W01–W06 的 6 项准备／权限／公共拒绝检查通过；其中公共请求通过实际 workerd，PG 准备与配置检查仍在 Node 测试宿主。W07 在第 1 槽 TLS 阶段**失败**，`ERR_OPTION_NOT_IMPLEMENTED`，`checkServerIdentity` 调用数 0；未进入合成记录种子步骤。后续 W08–W13 共 6 项因前置失败**未运行**，不是通过或被删除 |
| 总命令状态 | `npm --offline --ignore-scripts test` **退出 1**：20 passed／1 failed／6 not run。原失败断言保留，报告 `acceptance_passed=false`；不能以“预期阻塞”为由改成绿灯 |
| 原生 STARTTLS 补充（复用） | [独立报告](verification/native-tls-validation.json) T01–T03 **3/3，退出 0**；另有 D01–D04 实际 pg 函数控制 **4/4**（Node 内存调用、无 Client）。只发送本地固定 StartupMessage，读取完整服务端挑战；不发送认证响应或 SQL。`application_recipe_run=false`、`acceptance_passed=false`，不替换 W07，详见 §2.1–2.2 |
| 已批本地 Node HTTPS 变体（新增） | [专用报告](verification/node-entry-validation.json) H01–H14 **14/14，退出 0**；真实 HTTPS→原处理器→TLS PG，20 本地配方＋1 独立坏 CA 请求，共 21 连接／21 end；19 次完整 SCRAM-PLUS，CA／主机两反例 SQL 前拒绝。30 个边界请求零 PG，连接峰值 2／provider fetch 0，HTTP／PG／HOME 已清理。仅本地直接 TLS，不是托管／跨实例或原 Worker 通过；见 §2.3 |
| 新依赖 | [公开 registry 审计快照](verification/dependency-audit.json)最终 0 条已知漏洞；初次 3 个 high 包条目通过**仅新工程**的 Miniflare overrides 锁定 undici 7.30.1／sharp 0.35.5 修复。没有 `audit fix`、降级或改旧锁；不是供应链／原生二进制安全审计 |
| 清理 | 最终运行的 3 个自有临时 PG 均停止，全部本地 workerd／Node handler 退出，带 inode／所有权标记的临时材料已移除。没有目标云对象或凭据需要本轮撤销 |
| 尚未证明 | 托管 Worker 的运行时／证书和主机校验、共享事务池、现有资源免费权益／预算、目标 CPU／错误、完整 Auth 链、真实用户当前性、业务授权与恢复，均未通过 |

所有输出固定 `currentness_proven=false`、`authorization_granted=false`、`service_allowed=false`。本地 PG SCRAM 连接认证只使用本轮合成角色，不是托管 Auth 或产品登录。

## 2. TLS 停点与 bundle 的明确限制

- 锁定 pg 8.23.1；其自动 Cloudflare transport 与 Node transport 不是同一实现。本候选通过[构建器](build.mjs)仅替换 **bundle 内**经 SHA-256 核对的 `pg/lib/stream.js` 选择点，使用 [node:net／node:tls 薄适配](src/node-stream.cjs)。没有修改依赖源码、全局 navigator、旧工程或 Auth SDK，也没有退回默认 transport 碰运气。
- 适配要求可信 CA、`rejectUnauthorized:true`、实际执行主机校验且 `stream.authorized===true`；缺任一观察就拒绝，不把配置字段存在当作执行证明。本地 Node 的正确 CA／主机连接、错误 CA 及错误主机反例通过。
- 本地 workerd 1.20260730.1 明确拒绝 `checkServerIdentity` 选项。[固定公开依据](verification/runtime-tls-blocker.json)：tag `v1.20260730.1` → commit `26b5461b7dcc640bb16072f1ba6f2c6df82572ba`，5 份文件的大小及 Git blob 已重算；`internal_tls_wrap.ts` 223–234／705–712 表明该选项抛错或随兼容标志静默忽略，557–563 的取对端证书接口未实现。API 导出名不能证明调用选项受支持。
- 同一固定源码中 SecureContext 的 CA／版本定制及原生 `startTls` 有不同语义，不能靠字段同名推导等价；**不关闭抛错标志，不删除主机验证，不自行解析／实现 TLS 或新增网关**。这不证明所有 Cloudflare 原生 TLS 路径都不可行或不安全，也不是厂商漏洞结论；托管版本可能不同，尚无目标实证。

当前 bundle 是失败候选的可重现审查产物，不是可发布工件。[配置模板](worker.config.json)不含账号／Worker 名／目标 URL，`PROBE_ENABLED=false`、不自动开 workers.dev 或日志；不将它拿去新建服务或覆盖用户现有配置。

### 2.1 原生 STARTTLS 补充：局部通过，不是替代适配器

新增[独立 runner](verify-native-tls.mjs)、[宿主夹具](test/native-tls.mjs)和[本地 Worker](test/native-tls-worker.mjs)，仅访问同一轮自有 PG 的回环地址；不接收目标 URL、密码或外部配置，不被应用构建器包含，也不接入 `npm test` 或部署模板。使用原生默认 `socket.startTls()`，不传未经支持的 hostname override；本地网络只允许 `127.0.0.1/32`、关闭浏览器 CA、仅信任该 case 指定 CA。

| 补充 case | 实际证据 |
|---|---|
| T01 可信 CA＋匹配 `localhost` | SSLRequest 后通过原生 TLS 发送固定合成 StartupMessage，读取**完整** AuthenticationSASL 帧（≤4096 bytes／整体 3 秒），实际提供 PLUS 与普通 SCRAM；仅记录闭合机制名。对这份实际列表调用 pg 的选择函数，在生成初始响应前即明确要求 peer certificate；未发送任何认证响应 |
| T02 无关 CA＋同一主机 | 无服务端挑战；本 case 单请求／单连接的自有 workerd 原生校验器明确报告 `unable to get local issuer certificate`，报告仅保留 `untrusted_ca` 类别 |
| T03 可信 CA＋同一 PG 的 IP 不在 SAN | 同一张仅 DNS:localhost 的证书，通过回环 IP 连接；无服务端挑战，原生校验器的主机／IP mismatch 只保留为 `hostname` 类别 |

**关键纠正：三个 case 的 `socket.opened` 都曾兑现，包括两个证书反例；它不能单独证明握手／校验完成。** Worker 在反例中只获得无细节的失败，仍如实记为 `rejection=unclassified`，没有改名伪装成可见的证书错误。反例通过依据来自本 case 独占的本地运行时，不是普通断线／超时／选项不支持。8 个固定分类控制拒绝泛化、缺少原生来源或互相冲突的错误；它们不是新的应用配方通过数。stderr 只在内存保留末尾 8192 字符，报告不保留原日志、堆栈、路径、证书或生成材料。

[补充报告](verification/native-tls-validation.json)绑定 9 个输入；runner 另核 7 个依赖版本、3 个已安装驱动文件的大小／SHA-256 及既有 lock-bound 审计快照。最终 PG 停止、3 个 workerd 销毁、runner HOME 移除已确认。较早启动失败时未确认的 HOME 残留经单独具名所有权／静止检查清理，见 [REVIEW](REVIEW.md#原生路径续作与证据边界)。

**应用仍受阻。** [公开源码与驱动审查](verification/native-tls-source-review.json)使用明确的 2026-11-17 源码截点；较新 tag 的 metadata 不等于已检查／安装的修复，未改变任何依赖、lock、兼容日期或适配器。PLUS 分支仍需要实际 `getPeerCertificate().raw`，原生路径未建立等价 API，`pg-cloudflare` 也没有该转发；但不能把这一条件扩大为所有共享池必然需要它，见下节。本地 network trust store 不是托管 Worker 自定义 CA／Secrets 的证明；不假装 Node 的 CA 选项已转交原生路径，也不接受 `authorized` 单值。原 W07、应用 PG 配方、目标池／TLS／预算／CPU 与 Auth 均未解决。

### 2.2 机制协商纠偏：保留选项，不等于强制 PLUS

**现有 `enableChannelBinding=true` 是 opportunistic，不是 require-PLUS。** 实际 pg 8.23.1 的 `startSession` 在收到 PLUS 时优先选择它；缺真实证书接口就抛错，不能在失败后改选普通 SCRAM。若服务端原本只提供普通 SCRAM，则保持 truthy stream／既有选项也会选择它，并生成 GS2 `y,,`。**普通 SCRAM 本身不是已完成通道绑定；旧候选也从未实现“必须 PLUS”的策略。** 本次纠正过宽的接口阻塞推论，不降低应用 TLS 断言或改选项。

D01–D04 直接调用已核大小／SHA-256 的**真实已安装驱动函数**，不是重写协商算法或增加离线会话模型：

| 驱动控制（非网络／非完整认证） | 实际结果 |
|---|---|
| D01 只提供普通 SCRAM | 选择普通 SCRAM＋GS2 `y,,`；不需要 peer-certificate API |
| D02 提供普通及 PLUS（故意先列普通） | 仍优先 PLUS；缺证书接口明确拒绝，不回退 |
| D03 只提供 PLUS | 同样明确拒绝 |
| D04 未知机制 | 拒绝，不换 MD5／明文或关闭选项试通 |

这些控制使用没有证书接口的 truthy opaque stand-in，**不是实际 TLS socket／PG Client 或完整 SCRAM 交换**。函数生成的 nonce／初始响应仅留在内存，既不报告也不发送。T01 则独立记录真实本地 PG 的两机制列表；将该列表交给同一函数也得到 `peer_certificate_required`，没有冒称已尝试应用认证。

固定公开 Supavisor `v2.10.1` → `83ca93e1f463f37ff7882aaa87f810a0de5ef9cc` 的 5 份文件大小／Git blob 已重算：其 **SCRAM 分支**只广告普通机制，接受 `y,,` 并用于签名 transcript。因此存在“不关选项也可能兼容”的源级共享池候选，不能再因缺 peer-certificate API 一律排除。**未安装／启动 Supavisor 或执行其认证；目标版本、实际机制未观察。** 同一公开源码还有 TLS 认证 feature flag，不能从 TLS 或版本号推断目标必走 SCRAM，也不读取租户混合配置来补证。

后续仍须证明受支持传输实际执行 CA／主机校验、连接生命周期及完整 workerd PG 配方。目标机制只能在同一个获准、受保护的 **20 次预算内**观察，不能额外连一次试探、重复已消费 Auth 目录 Act、过滤服务端 PLUS 或自行实现认证代理；通道／免费预算等门禁未满足就维持本地。此处未选定替代适配器，不触发云端步骤。

### 2.3 已批准的本地 Node 执行层：完整 HTTPS 集成通过，PG 云端仍未批准／执行

用户通过 `approve_local_node` 同意仅本地入口适配及免费托管公开评估。本轮新增 [Node listener／专用测试与 runner](node/README.md)，复用原处理器、TLS、加密和 SQL，未关通道绑定或修改原输入。H01–H14 **14 passed／0 failed／0 not run**，实际回环 HTTPS＋新临时 PG 完整执行 20 槽；独立坏 CA 反例另计，不挪用云预算。19 条成功连接均观察到真实 peer raw 存在及实际协商 SCRAM-SHA-256-PLUS，另两连接在 SQL 前因 CA／主机拒绝，21 条均 end；不输出证书或认证材料。

新入口库不自行启动服务／读取环境，只接受可信注入的配置及真实 Node 直接 TLS、精确原始路径／Host，拒绝代理头和重复关键头；正文整体 1 秒／32 bytes，超时／截断／无效输入在数据库前封闭。它**不能直接部署到代理型 serverless 宿主**，不能接受 X-Forwarded-* 伪装 TLS；平台 Web Request／raw-body／origin／关闭语义仍需单独落实。当前只是同一 Node 进程内每 handler 新 Client，不冒称新跨实例证据。

[公开评估](node/README.md#3-有界运行层评估公开资料不是选型部署)核到固定 Supabase Edge Node polyfill 的 peer-certificate 占位及空 identity 实现，不能当作现 pg 的直接替代；不据此否定所有 Edge TLS。Vercel 官方文档提供标准 Node／22.x／Hobby 免费候选，但没有读取账号／权益、选定供应商或保证费用。该前置本地许可止于本地；其后独立无数据库入口验证的批准与当前停点见下一小节，**原 Worker 20 次仍为 0/20**。

### 2.4 后续已批准的无数据库入口验证：本地观察器通过，云端0/12

用户随后明确批准 [HOSTING_PLAN §6](node/HOSTING_PLAN.md#ingress-pilot-approved)的有条件单个免费新项目／受保护部署、无数据库／应用秘密、最多12次我方串行外部发送与限定撤回清理；不重复申请、不转移Worker预算或授权PG。新 [独立观察器／测试／runner](ingress-pilot/README.md)最终L01–L10 **10/10**、34个自有回环HTTP请求／4个server／34个handler结算、socket0，PG及外部请求0；不与14/14或旧结果相加。默认禁用、来源／raw-wire／授权／服务恒false，原direct-TLS／处理器／SQL／依赖／报告不改，不冒充生产平台证明。前次Vercel目录为disconnected，尚无生产可信引导、上传包或云执行器，创建／部署／云探测0。**最新用户要求长期稳定、尽可能免费，新增平台先说明作用／必要性并论证最优；当前暂停账号准备和云端pilot，不用继续收短信／注册／连接平台。** 见 [证据比较与当前不新增平台的决定](node/HOSTING_PLAN.md#long-term-hosting-decision)；不把本地通过或原条件批准当Vercel长期最优证明，不自动换另一家。不要Secret／SQL／ACL或手工部署。

## 3. 真实 PG 协议：先失效，再交换，后发布

实现：[认证加密](src/crypto.mjs)、[协议](src/protocol.mjs)、[受限 SQL 适配](src/database.mjs)、[Worker](src/worker.mjs)。只有八个固定 fixture，版本限定 0→1，**不是生产 session 通用实现**。

1. 事务先将 `active_lookup` 移到 `retired_lookup`、清空可用查找、写 `in_flight`／原版本／随机 operation，**等已知 COMMIT**后才解密旧合成材料。没有该确认就不做交换。
2. 另一个已确认事务写一次 exchange marker，才进行一次本地合成变换；值带 `NOT-A-PROVIDER-CREDENTIAL:` 前缀，从不调用提供商。marker 是合成尝试上界，不是供应商端 exactly-once 证明。
3. successor 密文和新查找摘要提交到 `sealed`，此阶段所有句柄均不可用；新版本和原 operation 精确匹配才可单独发布。只有发布 COMMIT 已知成功才生成带 `Secure; HttpOnly; SameSite=Strict; Path=/` 的合成 Cookie 响应。
4. seal 提交未知时，状态只能保留 in-flight 或已封存，旧句柄均无查找；publish 提交未知时数据库可能已 active 新版本，但**该未知请求不发新 Cookie**，旧句柄仍被持久退休。数据库约束也禁止把退休摘要重新作为 active／candidate，不能只靠应用分支自觉。
5. 丢响应、崩溃或重新部署不清 pending、不重发旧材料、不按 case 补发未知后继、不定时抢占或恢复旧快照。合成句柄由独立域 HMAC 推导只为跨新进程复现测试输入，不是生产发行器或恢复通道。

AES-256-GCM 每次新 96-bit IV，AAD 绑定格式／run／fixture／版本；独立 256-bit HMAC key 用于查找，控制 MAC 又用第三把不同 key。数据库仅收密文、摘要、版本及最少未决状态，key 不作为 SQL 参数或数据库配置传入。此分离不构成独立治理／备份恢复权限域，也不保证内存字符串可擦除。

每次变更在同一 SQL 事务内使用 `synchronous_commit=on`，检查 `fsync/full_page_writes=on`，新表必须 logged；不依赖继承的角色／连接默认值。测试故意把新本地 runtime 的默认 synchronous_commit 设为 off，验证函数在事务内强制 on、结束后不留下跨事务依赖。控制未初始化、run 为 NULL／错误、过期／禁用均拒绝。没有实际断电或独立存储故障域证明。

## 4. 精确新对象与权限停点

[只读门禁](sql/000_preflight.sql) → [非幂等安装](sql/001_install.sql)，**当前都不得在目标执行**。

| 新对象 | 唯一用途 |
|---|---|
| Schema `pi1_session_probe_v1` | 本单元独占；重名就停，不用 IF NOT EXISTS 覆盖 |
| `pi1_probe_owner_v1` | NOLOGIN／非 superuser／无 BYPASSRLS、建库、建角色、复制能力的对象 owner |
| `pi1_probe_runtime_v1` | 初始 NOLOGIN、无密码；非 owner／无上述特权／无角色成员关系／无直接表权；连接上限 3，仅容纳并发对，不是每 handler 三条连接 |
| `control`／`calls`／`sessions` | 单一 run 的窗口／配额、请求状态、八个合成密文／版本／未决状态；PK／UNIQUE 自动产生 6 个索引，无序列 |
| 3 条 `probe_owner_only` policy | 仅这 3 张新表 ENABLE＋FORCE RLS，受限 definer owner 可访问；PUBLIC／runtime 没有直接表授权 |
| 11 个固定函数 | `initialize`、内部 `guard`、以及 runtime 仅可执行的 `claim/complete/seed/reserve/note_exchange/save/publish/observe/finish` 九项；固定 search_path、参数化，无任意 SQL／URL |

维护者仅在这两个**新角色**上持有 PG17 自动授予的 ADMIN，安装／精确维护时临时允许 SET 新 owner，结束关闭 SET／INHERIT。runtime 本身没有任何角色成员关系，不使用管理员连接处理请求。只修改新 owner 的默认函数 ACL，不改已有创建身份、Auth、既有 RLS、Data API 或回调。

**PUBLIC 权限不可假装为不存在。** 新角色若仍继承 PUBLIC TEMP／Schema CREATE，就仍有 DDL 能力，不能靠“不单独 GRANT”或角色默认设置否认。安装先检查并拒绝这种环境；本批准只覆盖新对象，不自动授权改既有数据库／Schema 的 PUBLIC ACL。正向本地夹具仅在本轮新临时数据库里移除该默认 TEMP，**不是目标修复脚本**。当前目标是否满足这些新门禁未查询；不为试通先建宽权角色。

## 5. 固定 20 槽配方（目标未运行）

仅精确 POST 路径 `/__pi1_synthetic_probe/v1`，规范小 JSON 只含 step 整数，HMAC 绑定 run／step；可信配置还绑定精确 HTTPS origin 及最多 1 小时的**实验窗口**，不是 Console 的寿命参数。其他公共请求、坏 MAC／正文／origin／配置持续返回 `Intelligence entry is not enabled.`，不读库。每 handler 一条新连接，事务内顺序查询，无命名 prepared statement、pipeline、会话锁或跨 handler socket。

| 槽 | 合成动作／明确注入 |
|---|---|
| 1 | TLS／自身受限权限／新对象检查；**当前 workerd 在这里停止** |
| 2 | 加密写入 8 个新 fixture |
| 3–4 | 正常封存／发布，实际 Cookie 属性／解析，旧拒绝、新可用 |
| 5＋6 | 唯一一次并发对，计 2 次：仅一方占有／交换／发布 |
| 7 | 新请求核对竞争后的版本 1／marker 1／旧拒绝 |
| 8–9 | 合成交换响应丢失注入，再以原句柄验证不重发 |
| 10–12 | 实际 seal COMMIT 后隐藏 ACK，以及实际 ROLLBACK 后隐藏 ACK，两分支分别封闭并回读 |
| 13–14 | 实际 publish COMMIT 后隐藏 ACK；不发 Cookie，再验旧拒绝 |
| 15–16 | 已知发布提交后丢弃成功／Cookie 候选，返回分类 503；再验旧拒绝。这是**应用层响应抑制注入，不是自然网络丢包** |
| 17–18 | reserve 实际 COMMIT 后隐藏 ACK，交换 marker 仍 0；回读及 AAD／篡改／错误 key 检查 |
| 19 | 错主机证书反例：仅一次连接尝试，应在 SQL 前失败；其名额在 18 提前入账 |
| 20 | 持久禁用 run，保留 4 个未决 fixture，检查 20 个已分配名额和零 open call |

20 是批准的**实际执行预算**，并发不能按一轮只算一次。SQL 账本不是 Edge 全部 HTTP 到达数的独立计量：19 不能先成功连库再开第二条坏 TLS 连接，只能前置预留；重复请求也不能靠账本“已拒绝”就不计实际尝试。因此未来云端仍须用户控制的一次性执行器在发送前记账、无自动重试／续跑，完成或失败后关闭入口／撤销访问；**本地测试器不是可指向云端的执行器**。现阶段不生成绕过 TLS 停点的云端控制脚本或让用户手工拼请求。

## 6. 失败、保留与精确清理

- 发生自然网络／COMMIT 未知、TLS／权限／预算／CPU 不满足就停，不把注入与自然失败混记。原连接失效时不开第二条连接补日志；未知 admission 也保留 open call，不因 claim ACK 未收到就声称“未占用”。N14 真实提交后隐藏 ACK，验证零交换、open call 保留，清理即使有人填确认标志也拒绝。
- 云端如已执行，先在受控通道恢复未启用响应，再用 [090](sql/090_disable_runtime.sql)锁住本单元三表作为事务屏障，禁用 control、精确撤销九个函数／Schema 的 runtime 访问并 NOLOGIN；不删除未决状态。不明／超时不盲重发。
- [091](sql/091_drop_exact.sql)只在已知撤权提交、**真实 Worker／请求均已静止**且无 open call 后，按具名对象 `RESTRICT` 删除。其 `worker_quiescent` 确认值只是防误操作，不是平台证明、runtime 权威或替代证据。未知就保持禁用／保留并报告残留，不 CASCADE／DROP OWNED、不杀其他会话，不按时间清 pending、不回滚数据库或 Secret 快照。
- 本地精确清理的通过只属于完全拥有、全部 handler 与数据库进程已能追踪退出的临时夹具，不能转称已部署 Worker 的排空证明。本轮云端未动，无云端清理调用。

## 7. 复现与用户侧动作

本地验收仅 Node ≥22／Linux x64／已存在的 OpenSSL；**不用也不安装 Python**。只在本目录 `npm ci --ignore-scripts --no-audit --no-fund` 安装新锁，随后：

```sh
NODE_DISABLE_COMPILE_CACHE=1 NODE_OPTIONS= npm test
```

当前主配方仍是上述 **exit 1 的真实阻塞**，不要 `|| true`、改兼容日期或跳过 W07 来消除失败。原生补充须另行执行，不会替代或消除该失败：

```sh
env -i PATH=/usr/local/bin:/usr/bin:/bin LANG=C.UTF-8 LC_ALL=C.UTF-8 TZ=UTC NODE_DISABLE_COMPILE_CACHE=1 NODE_OPTIONS= node verify-native-tls.mjs
```

补充命令本次 exit 0／TLS 3 passed，另列驱动函数控制 4 passed、原因分类控制 8 项；不合并计数，也不声称完整认证通过。状态仍是 `LOCAL_NATIVE_TLS_ONLY_PASS_APPLICATION_BLOCKED_CLOUD_NOT_RUN`，不授权云端执行。两个 runner 都清理 PG 环境变量、隔离 HOME，启动自有回环 TLS PG／新 Node 进程及本地 workerd，不接收外部数据库 URL。主配方内部 pipe 只在自有父子进程间传递短命合成材料，不输出 raw TAP、Cookie、凭据、SQL 错误详情或证书私钥；补充报告也只保留闭合分类与计数。生成的 node_modules、bundle、缓存、私有测试目录均忽略，不提交。

**现在不需要用户填写 Secret、执行 SQL、改权限或部署。** Worker 原路线继续受阻；Node本地完整变体与新增无数据库观察器分别通过，后者的有条件云端入口验证已获准，但账号连接／实际免费权益／隐私前置仍未满足，**尚未创建／上传／部署或执行云端请求**。原 [账号准备交接现已暂停](ingress-pilot/README.md#4-当前需要的一组用户侧准备)：先证明新增平台的作用／必要性与长期选型优势，再考虑确实必要的用户动作；现在不用继续注册／连接，不重复批准、不索取凭据。技术正确性和比较论证由Agent负责，不要求用户降低TLS保证。以下保留原Worker Plan的后续交接要求，不是让用户现在执行，也不直接套到本次无数据库宿主；PG／专用Secrets仍另行审批：

1. 仅非秘密确认原两专用资源仍免费／本轮预算可用、入口无新功能／用户改动；不读取账单、其他项目或混合配置。
2. 经用户控制的部署／Secrets 通道管理该单元受限 PG 登录、独立加密／查找／控制 MAC key；不在聊天、Git、工具日志或普通文件交付这些值。配置字段清单由 `readConfig` 定义，当前不索取任何值。
3. 有界执行、提供目标 Worker 的非秘密 CPU／错误汇总、恢复未启用／撤销权限及安全清理证据。没通道或任一免费／权限／TLS 门禁不满足就不动云端，不增服务／付费或借其他 app／管理员。

真实 Auth、同源 Console／成熟服务端 PKCE、不透明浏览器会话、账号当前性、Owner／Actor／Grant／最终治理 gate 仍是分开的未来依赖；第 6 节建议寿命参数未批准。PI-1/G03/G07/P-03/R 未验收，真实登录、业务、记忆持久化及恢复继续禁用。最新交付与阶段见 [PROJECT_STATE](../../PROJECT_STATE.md)。

# Memory API 0.1 — 可执行契约，不是云端服务

> PI-1.2；2026-11-17（UTC）。本包只供开发时离线校验。产品仍然**云端优先**，目标权威库为 Supabase PostgreSQL；没有启动服务、创建数据库或实现跨软件同步。
> 依据：[PI-1.1 基础契约](../../docs/architecture/PI_1_FOUNDATION_CONTRACTS.md)、[访问/生命周期](../../docs/architecture/PI_1_ACCESS_LIFECYCLE.md)、[legacy/恢复](../../docs/architecture/PI_1_LEGACY_AND_RECOVERY.md)。配套：[最小存储/安全设计](../../docs/architecture/PI_1_2_STORAGE_SECURITY.md)。

## 1. 文件与运行

| 文件 | 职责 |
|---|---|
| [v0.1/schema.json](v0.1/schema.json) | JSON Schema Draft 2020-12；`$defs.Request` / `$defs.Response` 为请求、响应入口；根可校验二者之一 |
| [v0.1/operations.json](v0.1/operations.json) | 操作与 Schema 对应、HTTP 映射、允许错误和字节预算 |
| [v0.1/cases.jsonl](v0.1/cases.jsonl) | 固定、纯虚构的正/反例；每行有唯一 case ID、类型、期望及预期拒绝层 |
| [schema_source.mjs](schema_source.mjs)、[fixture_source.mjs](fixture_source.mjs) | 上述三个产物的审查用作者源；可 `--write` 再生、`--check` 对账，不是从被测校验器推导期望 |
| [validate.mjs](validate.mjs) | Ajv 严格结构校验 + 有界 JSON、时间区间、页内顺序/唯一性与请求响应绑定；只返回固定诊断码 |
| [test.mjs](test.mjs)、[verify_pi12.mjs](../../scripts/verify_pi12.mjs) | 单元测试；固定白名单副本、指纹和故意失败对照的离线 runner |
| [idempotency/README.md](idempotency/README.md) | PI-1.13 新增严格 raw mutation 的 RFC 8785/SHA-256 与版本化 HMAC 元数据前置；无权限/ledger/receipt/写入或 HTTP 集成 |
| [raw-json/README.md](raw-json/README.md) | 共享严格字节 parser，固定请求 262144／响应 1048576 bytes；既有 Node 调用器与 RPC 后端已接入响应 profile，原请求入口不放宽 |

需要已确认存在的 **Node.js 22+ / npm**；以下从仓库根运行，仅下载公开的固定开发依赖。安装禁止 lifecycle scripts，不添加现有九工具的生产依赖。`node_modules/` 与 `.scratch/` 均被本目录忽略。

```sh
npm ci --prefix contracts/memory-api --ignore-scripts --no-audit --no-fund
node contracts/memory-api/validate.mjs
node scripts/verify_pi12.mjs --report docs/verification/pi12-validation.json
```

`npm test --prefix contracts/memory-api` 仅运行 Node 单元测试，不代替带 runner 对照的完整命令。`--report` 只允许上述公开报告路径；无此选项仅输出结果。校验 CLI 默认只读取固定假数据；`--cases <path>` 供显式指定的合成用例/runner 对照使用，**不是检查真实记忆的授权或工具**。不默认读取 `data/`、环境凭据、私有检查点或调用网络。

修改契约时同步修改作者源与产物；普通验证不会自动重写期望、下载依赖或修复 fixture。固定直接开发依赖为 `ajv@8.20.0`、`ajv-formats@3.0.1`；锁文件固定六个开发包的版本、registry URL 与 SHA-512 integrity。`npm ci` 的完整性校验不等于第三方安全审计；runner 检查安装版本及锁文件，不独立审计依赖源码。

## 2. 未来 wire 入口

设计入口为 `POST /memory/v0.1/dispatch`，JSON 请求体用 `operation` 分流；成功通常 HTTP 200，删除接受为 202。**这个 URL 目前没有实现**。未来 MCP 适配器只转换协议，调用相同治理 API；不得把当前本地 dispatcher 直接暴露给远端，也不新增/替换现有九工具。

请求公共字段：`api_version: "0.1"`、小写 UUID `request_id`、`operation`、`context`、`body`；写入另必填 `idempotency_key`。所有契约对象拒绝未声明字段；只有 `payload` 和命名空间 `extensions` 接受受限 JSON。

- 身份凭据在未来认证传输层提交，不在知识 JSON 内。服务端验证身份与 Actor 注册关系，推导 Owner/Actor；请求 envelope/草稿不接受 `owner_id`、可信状态、`policy_version` 或服务特权等控制字段。payload 中的同名键仍只是数据，不产生权限。
- `context = {purpose, scope, destination_id}` 只是**请求使用场景**，不是 Grant。purpose 暂定为 development/research/personal/maintenance；目的地必须绑定真实受支持的注册接收方，并通过当前外发许可检查，不能用随意 UUID 替换实际模型/应用。后续转发仍需单独约束，不能承诺客户端不会复制已收到内容。
- scope 为 `{kind:"user"}`，或 `{kind:"restricted", project_id?, device_id?, task_id?, agent_id?, model_id?, tool_id?}`，后者至少一个选择器且全部 **AND**。user 只表示某 Owner 内的适用范围，不等于公开或跨项目授权；缺省/未知不升级为 user。
- 无隐式默认值或类型转换；要求显式 null 的字段不能省略。UUID/版本仅为选择器，不是凭据。

成功响应：`api_version`、原 `request_id`、同一 `operation`、`status:"ok"`、服务端发布决策点的 `policy_version`、操作专用 `data`。policy_version 是 Owner 的治理 epoch，不是知识版本、时间戳或永久有效的访问票据。

### 最小操作集合

| operation | body / 主要结果 | 首次执行语义（均须当前授权） |
|---|---|---|
| `knowledge.get` | record_id → 当前 Record | 普通复用限可用当前版本；管理入口可有权查看 candidate 等状态；不是历史版本选择器 |
| `knowledge.search` | query、filter、page → items / next_cursor | 在可见范围内查询；缺省 states 为 active；显式非 active 筛选另需管理权限 |
| `knowledge.history` | record_id、page → revisions / next_cursor | 授权历史视图；不返回已擦除/已删除正文，不是普通任务上下文 |
| `knowledge.propose` | record 草稿 → record/revision ID、version=1、created/candidate | 无论 Agent 推断或用户陈述都先 candidate；不接受客户端指定 record ID 或可信依据 |
| `knowledge.revise` | record_id、expected_version、完整草稿、reason_code → revised/unchanged receipt | 非 patch；允许 candidate/active/deprecated 的修订。实质变更产生下一版 candidate，不沿用确认/验证背书；rejected/superseded/tombstoned 不经此入口复活 |
| `knowledge.review` | record_id、expected_version、confirm/reject → 新 revision receipt | 仅审核当前 candidate；confirm 产生 active/user_confirmed 和服务端绑定的确认 Evidence，reject 产生 rejected 与阻止自动重放的最小标记；模型自评不是确认 |
| `knowledge.deprecate` | record_id、expected_version、reason_code → deprecated/unchanged | 当前 candidate/active/deprecated 可废弃；已 deprecated 且基版本相符可 no-op；不抹去来源 |
| `knowledge.delete` | record_id、expected_version → accepted、operation_id、resource_version、blocked | 事务先建立访问/重放屏障，版本加一；异步清除不是在 202 时全部完成 |
| `consent.revoke` | grant_id、expected_version → revoked/unchanged、version | 撤销指定 Grant，不能扩大权限；不自动删除知识，也不取消真正独立的其他有效许可 |
| `source.pause` | connection_id、expected_version → paused/unchanged、version | 暂停该连接的新接收与旧 capture 任务提交；已有内容的 use 权限单独判定 |
| `operation.get` | operation_id → 有权查看的删除工作状态 | 不提供任意后台作业/他人作业枚举 |

Grant 的建立、来源连接启用、Evidence 验证写入、导出/恢复、声明替代与领域关系图 API **不在最小集合**；未定义操作默认禁用。kind=relation 只表示普通候选载荷，不创建可绕过端点权限的关系边。没有这些控制入口的实现与验证，不得开启真实采集/持久化；本包不是可投入使用的半成品云服务。

## 3. Record、数值与输入边界

Draft 要求 domain/kind/title/payload/scope/source_refs/claimed_basis/observed_at/valid_from/valid_until；source_refs 是 `{id,version}` 数组，可为空，空不产生虚构来源。claimed_basis 仅 unknown/inferred/user_stated/observed；即使通过结构校验也只是声明，服务端按来源/操作者/敏感过滤判定，不能视作已证明。

Record 另有服务端 owner_id/record_id/revision_id/version、sensitivity、evidence_refs、assertion_basis、lifecycle_state、created_at/updated_at/verification_at。sensitivity 为 standard/sensitive/restricted，来自可信分类与当前治理，不接受草稿自行降级。Record DTO 不复制 Grant、凭据、完整证据正文或内部审计。

- 八领域为 personal/project/agent_model/device/engineering/tool/task/relation；最小 kind 为 fact/preference/episode/decision/experience/task_state/relation。领域专属业务结构尚非全部定型；合法通用 JSON **不表示某领域逻辑已实现**。
- 保持 PI-1.1 的依据/生命周期分离。tool_verified / externally_verified 结构上必须有 Evidence 引用与 verification_at；user_confirmed 必须有 Evidence 引用，verification_at 仍为 null。校验器只检查这些**形状**，不核实引用存在、命题真伪或操作者身份。无权看到必要来源/证据引用时，不通过保留 verified 标签并泄露 ID 的方式降级，应停止返回该项。
- 普通内容响应禁止 tombstoned；历史快照可保留当时状态，当前是否可用必须重新判定。已擦除正文可以被跳过，因此历史版本有缺口不自动判损坏，不泄露被裁剪总数。
- 时间使用有效 UTC RFC 3339，秒或三位毫秒，拒绝偏移量/闰秒。valid_until 为排他上界；两端已知须 valid_from < valid_until。created_at ≤ updated_at，已知 verification_at ≤ updated_at；不把未知观察时间补成现在。
- 版本为 1..2^53−1 的安全整数，expected_version 上限再减一，禁止溢出/布尔/数字字符串。JSON 值仅有限数，整数须安全；大精度值应使用领域声明类型的字符串，不让隐式浮点舍入替代精度。
- 输入拒绝 NUL、未配对 surrogate、非 JSON JS 值；JSON 子数组/对象最多 128 项，字符串最多 16384 字符，extensions 最多 16 个 `namespace:key`。title 最长 200，query 最长 512；非空不等于自动 trim 或 Unicode 归一化。
- 辅助校验器限制整棵值树深度 32（根为 0）、值节点 20000；请求 UTF-8 序列化预算 262144 字节，响应 1048576。超限明确失败，不截断内容。未来 HTTP 层须在解析前另限**原始字节数**并严格拒绝重复键、精度不安全的数值词法。

现有 [Node 调用器](../../clients/memory-api/README.md)与 [RPC 后端](../../services/memory-api/README.md)的响应路径已用[固定 1 MiB 严格 raw profile](raw-json/README.md)，在完整 EOF 后检查 UTF-8、重复键、数值词法与原始 bytes，再做本包原校验；两处声明长度门也支持有界七位数并核对实际长度。请求仍为固定 256 KiB，不新增 HTTP 服务／操作或放宽当前授权。

**明确限制：**本校验器输入是已解析 JS/JSON 值，不是无损 JSON parser；JSON.parse 之前的重复属性、数字词法舍入、HTTP header/状态码/认证、流式读限额都不是该 parsed-value 校验器本身的职责。对象树防御也不是针对同进程恶意 JavaScript Proxy 的沙箱。extensions/payload 中看似权限或命令的文本仍是数据，不能执行、自授权或绕过独立敏感过滤；本单元没有实现敏感信息检测器。

## 4. 版本、no-op 与幂等

1. 第一次执行的已有对象变更先原子核对 expected_version；过期返回 VERSION_CONFLICT，不泄露对方正文/版本，不 last-write-wins。成功变更加一；new propose 为 1，unchanged 必须保持原 version/revision。
2. no-op 必须同时满足当前授权、基版本、全部可变内容/来源/范围/有效期/声明及可信治理计算相等；不是只比 payload。实质修订失效旧确认/验证。review 不提供普通 unchanged 路径，同键重试使用原 receipt。
3. 幂等键为 16..128 字符的随机 base64url/URL-safe 选择器，不是凭据。服务端按 `(Owner, Actor, operation, HMAC(key))` 唯一，绑定 api_version/operation/context/body 的 **RFC 8785 canonical JSON** 摘要；排除 request_id 与 key。对象键排序被归一化，数组次序、字符串/时间写法、缺失/null 均不做业务等价推断。同键异请求返回 IDEMPOTENCY_CONFLICT。
4. 首次执行、版本变更、最小 receipt 与作业登记同一事务。同键同请求不重复执行；pending 竞争返回 BUSY 或等待后复读，失败事务不留下“成功”receipt。重试可带新 request_id，响应相关 ID 随本次请求，receipt 的已提交版本保持原值。
5. 重放先检查**现行** Actor/Grant/目标/删除屏障，不能靠旧授权返回内容或复活记录。receipt 仅最小 ID/版本/结果，不缓存正文；删后仅当前有管理权限时允许最小删除 receipt，否则统一 NOT_FOUND。
6. receipt 保留窗口是后续运维/隐私配置的上线门槛，本版**不承诺某个小时数**。窗口结束，已用键的最小受保护 digest ledger 仍阻止复用，并返回 IDEMPOTENCY_EXPIRED，不能当新请求再执行。ledger 只能在该 Actor 永久退役/Owner 注销、旧身份不可再认证且治理对账允许后清理；身份 ID 不重用。其保留、HMAC 密钥轮换与退出方案须在真实使用前批准。若无法提供该条件则不启用写入，不静默缩短语义。

以上是完整 API 的设计语义，不是均已实现。前置 [PI-1.13 指纹](idempotency/README.md)（30/17）、[PI-1.14 本地效果/已用键事务](../postgres/idempotency/README.md)（44/16）和 [PI-1.15 控制存储](../postgres/governance/README.md)（42/17）分别交付。前置 [PI-1.16 两存储协调前置](../postgres/coordination/README.md)在两个新临时合成 PG/Unix socket 实际连接严格 raw 指纹→控制预留 COMMIT→本地无正文效果/原预留绑定/独立重算最小结果 digest COMMIT→控制确认 COMMIT→确认后本地重核并持 Owner 锁做 live-head 检查，34 方法/17 单列对照通过。它不是 API 成功/真实 Auth/session、业务 expected_version/完整 no-op 或 HTTP 写入；同主机非独立恢复域，无切代/fencing/取消/真实恢复，两边历史一起回退仍缺外部锚点。coordinated 结果的 authorization_granted=false，LOCAL 元数据也不是 wire receipt/授权；API 0.1 机器契约/只读入口/另外九操作不变。用户仅确认最小受保护防重放 marker 子规则，其他期限、真实数据/资源/上线门禁仍未通过。

前置 [PI-1.17 本地执行许可屏障](../postgres/fencing/README.md)只为新临时合成目标另立 admission epoch：protected backend/xid/login/Owner/Actor 许可、先 Owner 锁再读 fence，维护也条件持同锁（34 方法/20 单列对照）。维护先提交则旧许可零效果 INSERT 尝试；旧事务先持锁则必须等实际结算并保留已提交结果。JSON/GUC 不发许可，不改 API 字段/旧 generation/历史，不清 pending；不是完整切代/取消/恢复、真实 Auth/业务/HTTP、在线 cutover 或授权/receipt。后续新许可同键对账不重执行，当前 Grant、过期与 confirmed-but-missing-local 拒绝均保留。

前置 [PI-1.18 控制侧屏障 / 已提交 pending 对账](../postgres/reconciliation/README.md)在新临时合成库补控制侧精确事务许可/Owner 锁屏障，并由私有角色只读已有本地完整提交证明、独立重算最小结果 digest、核对原 reservation 后精确确认，持本地 Owner 到控制 COMMIT（39 方法/35 单列对照）。不调用效果执行或分配新预留；缺证明/回滚/未知继续隔离，不靠超时清 pending。过期 marker 可作当前私有授权下的内部治理确认，**不重发效果引用/receipt、不延长期限，普通同键仍 IDEMPOTENCY_EXPIRED**。新结果 authorization_granted=false；不改 API 0.1 机器契约、只读入口、九个禁用操作或旧源/SQL/报告/pins。两侧 epoch 非原子切代/独立恢复域，控制 SQL 仍信任宿主/connector 核实另一 PG，完整取消/代次/恢复、真实 Auth/业务/HTTP 与资源门禁不变。

前置 [PI-1.19 终态历史模型](../governance/outcome-history/README.md)以 30 离线方法/25 对照、9,216 限定调度区分 attempt_seq/effect_count，终止不遗忘原 key；实际 PG 方法 0，模型的原子动作/当前原目标前提不证明身份、权限或跨库 COMMIT。

前置 [PI-1.20 本地 terminal journal](../postgres/outcome-journal/README.md)在一个新临时合成 PG 验证实际原 intent 注册、Owner-first live fence、效果/键/终态/头同事务和严格关闭（39 方法/32 单列对照）。注册必须先 COMMIT，后继新许可不得升级原 execution_epoch；原注册/完整历史与严格后继 fence 缺一不关闭，已提交效果不谎称 aborted、原 key 不复用。实验入口摘要不发 receipt/效果引用且 authorization_granted=false，私有 proof 只在实际结算后读取。**没有控制库/确认、跨库清 pending、客户端取消或恢复**，合成发行者不是生产 Auth/远程预留证明，原目标权威当前性/不同恢复域仍缺。API 0.1 机器契约、11 操作/严格 raw/完整 fingerprint/到期与授权语义、只读入口和其余九操作不变；旧源/SQL/generation/报告/pins 保留。该单元本身不含控制确认，后续独立新控制 profile 见下；不在旧表删 pending 或塞取消行。

前置 [PI-1.21 新控制终态历史/精确配对](../postgres/terminal-confirmation/README.md)仅在新临时合成双 PG/Unix socket 实证 42 方法/37 单列对照。原控制预留和本地终态先 COMMIT，再重取本地 Owner/完整原证明/当前头并独立重算 digest，持至控制实际 COMMIT/ROLLBACK，只登记原 COMMITTED/ABORTED_FENCED，不执行效果/新预留/关闭或补造注册。原 key/seq/epoch/预留保留，旧 terminal 不越过后来 pending；不可观测控制结算时保留连接/锁并封闭该实例，无自动恢复/释放接口。内部结果 authorization_granted=false、不发 receipt/效果引用；reserve 也只出原 tuple＋state，不出效果/xid。控制 SQL 仍信任宿主/合成桥接，缺独立当前性/不同恢复域及完整取消/恢复；进程/会话丢失不保证锁存活。旧 API 0.1/11 操作、raw/HMAC、只读/HTTP 和其余九操作不变，无真实业务/来源/身份/数据或资源许可。

当前 [PI-1.22 存活窗口内未知结算再观测/隔离资源安全退役](../postgres/settlement-observation/README.md)在新临时合成双PG/Unix socket首次正式36方法/30单列对照；只管理自身新建配对实例的原捕获，不接管旧实例。原本地同一会话/xid/Owner仍存活时，新控制会话验当前许可、同live目标/精确原事务状态/保护admission及完整原预留/终态/当前头，观测实际COMMIT后再次核原本地事务，才有序退役。原事务结束与原预留状态分开，ABORTED不改掉先前COMMITTED，不清pending或重执行；再观测不执行效果/确认/新预留/关闭。未知观测自身也保留且最多一条，不靠Owner空闲/timeout/absence推回滚；本地窗口丢失拒绝，不提供跨实例持久隔离/启动恢复或独立当前头。retired仅资源结算摘要、authorization_granted=false，无receipt/效果引用/业务许可；API0.1/11操作/raw/HMAC/只读/HTTP/其余九操作及旧源/SQL/报告/pins不改，无真实数据/资源/云/费用。

## 5. 分页与查询

最小 query 为 title 的**大小写敏感、逐码点的字面子串**；不解释 SQL 通配符，不默认全文/向量/语义排序。filter 可筛 domains/kinds/states。服务端必须先按当前授权、来源和生命周期缩小可见集合，再匹配/排序/分页；不先对全库统计后裁剪。

- page 必填 `{limit:1..100,cursor:null|opaque}`；无 offset、总数或有权范围外的存在提示。items 按 record_id 升序，history 按 version 升序；页内身份/修订不重复。字节预算可让返回项数小于 limit，不截断单条正文。
- next_cursor=null 表示此授权快照没有后续可见项；非 null 页必须至少一项。授权范围内空结果是成功；认证失败、后端故障或请求级拒绝不能伪装为空数组。
- cursor 是服务端防篡改且不显露原始 ID 的 base64url token/随机服务端句柄。绑定 Owner/Actor、契约/操作、完整 context、query/filter/limit、policy_epoch/data_epoch、最后排序键及到期配置。不能仅编码 offset 或让客户端声称当前策略。
- 后续页的策略/数据 epoch、绑定参数或有效期不匹配返回 STALE_CURSOR，从第一页重新开始；不沿用旧快照泄露撤权/删除内容。缺乏权威策略时 UNAVAILABLE。初版保守地在 Owner 任意相关变更后失效整页序列，不承诺频繁写入下无重启分页。
- 此包只能检查 cursor 字符形状、**单页**约束、给定请求的 limit/filter/ID/版本绑定；不签名、不验证真实 token、不证明跨页无重复或实际查询正确。

## 6. 错误、删除状态与验证边界

错误响应没有 data/debug/message/body/current_version，只允许固定 `error:{code,retryable}`。不可解析/不可相关时 request_id/operation 可为 null；已接受的完整请求应相关，validateExchange 会检查。HTTP 映射以 operations.json 为准：

| code | HTTP | 含义 |
|---|---|---|
| INVALID_REQUEST / UNSUPPORTED_VERSION | 400 | 参数/未支持契约；先做有界解析，未知 operation 对外作 INVALID_REQUEST |
| UNAUTHENTICATED | 401 | 缺失或无效身份 |
| FORBIDDEN | 403 | 请求级能力/用途/目的地拒绝，不携带特定隐藏对象信息 |
| NOT_FOUND | 404 | 按 ID 不存在或无权/已 tombstoned 的统一外观；内部审计区别原因 |
| VERSION_CONFLICT / IDEMPOTENCY_CONFLICT / IDEMPOTENCY_EXPIRED / STALE_CURSOR | 409 | 相应冲突/失效，不自动覆盖或换键重试 |
| BUSY / UNAVAILABLE | 503 | 暂态竞争/权威服务不可用；只有这两者 retryable=true，须退避；写入重试保持同键/同请求 |
| INTEGRITY_ERROR | 500 | 无法可信返回/提交，停止操作；不是成功空结果 |

固定校验器的 SCHEMA_INVALID / SEMANTIC_INVALID / EXCHANGE_INVALID / JSON_VALUE_INVALID / LIMIT_EXCEEDED 是**开发诊断**，不是线上错误码或实际服务结果。即使传了伪造 UUID，只要形状符合也可能通过；真正拒绝必须由未来身份、数据库与策略服务实施。

删除 operation 的 state 为 pending/running/succeeded/partial/failed；失败/部分完成不解除 blocked 屏障。phase 区分 access_fenced/live_purged/backup_pending/complete；只有 complete 且备份 expired/not_present 才能 succeeded，完成范围固定为 managed_online_and_expired_backups。external_copy_status 仅 not_assessed/not_recallable，绝不表示远端收件人/离线文件全部擦除。此 Schema 只能约束状态表达，不能核实一次真实擦除。

实际执行结果见[PI-1.2 验证说明](../../docs/verification/PI_1_2_CONTRACT_VALIDATION.md)及[机器报告](../../docs/verification/pi12-validation.json)。PI-1.1 的 28 条规范场景、PI-0 历史运行证据和本包的契约用例不混算；**整个 PI-1 尚未完成，未进入 PI-2**。

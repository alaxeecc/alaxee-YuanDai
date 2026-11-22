# PI-1.22 — 存活窗口内未知结算再观测 / 隔离资源安全退役

> **两个新临时合成 PostgreSQL 的组件实验，不是崩溃恢复或业务成功。** 用户审查有界只读 Plan 后明确 `pi122_plan_review=approve_act`；本次批准仅覆盖新自有临时双 PG/Unix socket 与既有 pins，不扩大真实数据、云/资源/费用、保留或后续 Act 许可。前置 [PI-1.21](../terminal-confirmation/README.md) 与更早代码/SQL/历史/报告/依赖冻结。

## 1. 解决什么、不解决什么

PI-1.21 在控制 COMMIT/ROLLBACK 都无法观察时保留两连接和本地 Owner，并封闭实例；其内部没有释放/恢复 API。本单元**不接管那个旧实例**：新监督器自行建立一个全新的、冻结实现的 PI-1.21 实例，额外捕获它自己的原事务身份。只在**原本地会话、同一事务和 Owner 锁仍存活**的窗口内，用新控制会话核实原事务结算与原预留当前状态，满足条件后退役网络资源；退役后原执行实例仍不可复活。

| 文件 | 职责 |
|---|---|
| [identity.sql](identity.sql) | 两侧新目标中的 live server/session stamp；受限非登录角色仅获必要的 `pg_control_system()` EXECUTE |
| [local.sql](local.sql) | 重用冻结完整 proof/当前头/授权 gate，返回同一事务 stamp；不能重连或补注册/关闭 |
| [control.sql](control.sql) | 当前 admission/Owner-first 锁、精确原 admission/xid8 状态、完整原预留/证明/当前头的私有只读再观测；不增加历史表 |
| [supervisor.mjs](supervisor.mjs) | 自有新实例捕获、单 in-flight、有界隔离、观测自身实际结算和有序退役；不导入记录或接收自报回滚 |
| [fixtures.mjs](fixtures.mjs) / [test.mjs](test.mjs) | 新双 PG、合成许可/固定 connector、实际事务/锁/定点故障和非事务尝试计数 |
| [runner](../../../scripts/verify_pi122.mjs) / [报告](../../../docs/verification/pi122-validation.json) | 36 方法 / 30 单列对照、白名单副本与冻结/依赖指纹、清理 |

只在新目标请求开始前安装；不是 existing DB migration 或 online cutover。复用原 `@embedded-postgres/linux-x64@17.11.0-beta.19`、`pg@8.23.1` 等已锁开发依赖，无安装/升级/lifecycle、package/lock 或旧实现变更。停止/回退只结算本次自有测试事务、按所有权清理临时集群，不对现有数据库逆向迁移、删 pending 或导入旧快照。

## 2. 原捕获与只读再观测顺序

`createSettlementSupervisor` 只接收受信任的 `fingerprinter / connect_local / connect_control / connect_observer`，无 URL/目标发现/已有实例/恢复文件参数；连接必须新建、专用、已 BEGIN 且独立绑定 context/admission，setup 抛错由 connector 负责真实清理。不是连接池或生产 Auth。普通 `reconcile` 继续执行冻结 PI-1.21，包括严格 raw/身份/原选项同步捕获、完整原证明、独立 Node digest、原精确确认和真实 COMMIT；其确认不是本单元**再观测路径**的 DML。

1. 初次 pairing 在原本地 proof 事务内再次取得完整已提交终态，捕获 `system_identifier / server_started / database_oid / backend_pid / transaction_id / session_login`；原控制确认前也在其确切事务内捕获。原 17 字段/22 字段证明/key/generation/attempt_seq/reservation/原 execution_epoch 不改，不从 live fence 自动升级许可。
2. 只有该新实例自身实际遭遇未知控制结算，才保留内存中的原连接/冻结证明/精确身份。`reobserve()` 不接收参数，JSON/PID/xid/旧句柄不能导入；缺完整捕获就不可退役。
3. 先通过**同一原本地连接**重做 proof/当前授权并比较完整 stamp 与证明；不释放锁来重连，不用“同 PID”代替同一 xid。随后新控制会话按显式捕获的当前许可取 Owner，核对相同 live server incarnation 和数据库，再查保护 admission 中的原 backend+xid8+login+Owner/Actor。
4. `pg_xact_status(原 xid8)` 必须明确为 `committed` 或 `aborted`；NULL、in progress、错误、过旧不可查均拒绝。**Owner 锁空闲、后端不在、timeout、行 absence 或 driver 声称回滚均不独立构成该证据。** S08 实际 `ROLLBACK TO SAVEPOINT` 释放 Owner，但原顶层 xid 仍运行，观察仍拒绝。
5. 同一当前 Owner 锁下核对原预留/完整连续历史/当前头、完整本地终态形状及 SQL digest；原预留必须实际已提交。旧 terminal 不越过后来控制 pending。结果中的 24 字段私有行、原/观测事务身份再由 Node 严格核对；不是从一个状态字符串推导全部结果。
6. 观测函数返回不是观测事务结算：必须观察其真正 `COMMIT`，返回 `ROLLBACK` 不能冒充成功。原本地 Owner 保持到原控制和观测控制事务的结算都已明确；随后关闭已结算控制连接，再次检查同一原本地 proof/stamp，实际本地 `ROLLBACK` 并观察连接关闭，才报告资源退役。

此处“只读”指没有领域/历史/效果 DML；仍需 READ COMMITTED、非 `transaction_read_only` 的事务以取得 `FOR UPDATE` Owner 锁。再观测函数及其 reader/observer 无 effect/register/close/fence/reserve/confirm DML 或入口权限；初次 pairing 的新 `pi122_pairer` 单独继承旧私有 pairing 入口，**observer 不继承它**。

## 3. 原事务状态 ≠ 原预留状态 ≠ 业务授权

| 已观察原控制事务 | 原预留当前状态 | 处理 |
|---|---|---|
| ABORTED | PENDING | 只退役资源；原 pending/key/seq 保留，另一 key 仍 BUSY，不重新执行本地效果 |
| COMMITTED | 精确原 COMMITTED / ABORTED_FENCED | 只识别已经存在的原终态，不再次确认或更新；实际 COMMIT 后丢 ACK 不撤销它 |
| ABORTED | 此前已经确认的精确原终态 | 重复确认事务回滚不抹掉此前终态；不把已提交效果改称取消 |
| COMMITTED | PENDING | 只说明该原事务已结束；S33 显式 harness 提交未发确认的空事务，不能据此声称原预留已确认 |
| in progress / NULL / 不可观察 | 任意 / 查无行 | 不退役；不靠超时、旧快照 absence 或 end 伪造回滚 |

示例内部输出：

```json
{"retired":true,"contract":"alaxee.settlement-observation:0.1","control_transaction":"ABORTED","reservation_state":"PENDING","authorization_granted":false}
```

`control_transaction` 只描述**控制事务**，不是本地效果是否提交/取消。输出不含正文、原 key/预留 ID、digest、PID/xid、receipt、效果引用或任意异常文本；失败固定 `{retired:false,code,authorization_granted:false}`。普通 reconcile 仍沿用旧内部结果。二者都不是 Memory API 响应、当前发布许可或客户端收讫证明；观测结论是在受锁核对点成立，不承诺释放后当前头永不变化。

## 4. 隔离生命周期与权威前提

- 每实例一个 in-flight；未知后不再执行 pairing。最多保留原本地＋原控制＋**一条**观测连接。观测自身 COMMIT/ROLLBACK 未知时也保留它，不分配下一条；以后仅可先在该观测连接上观察真实 ROLLBACK/关闭，再重新完整观测，不把旧读结果当新证据。永久不可观察时可能永久不可用，不是超时回收或全局硬额度。
- 本地事务/会话结束、同 PID 新 xid、目标不符、权限失效、原 admission/证明/当前头缺失或不明，都不报告退役。退役后实例保持封闭；无取消、补注册/关闭、重新确认/效果、新预留或自动复活路径。关闭失败/本地 ROLLBACK ACK 丢失也不虚报全部网络资源已退役。
- **不提供进程/原本地会话丢失后的恢复。** 没有持久隔离表/启动监督/导入句柄或跨实例 Owner 全局不可服务门禁。该实例会失败关闭，但原行锁可已因会话丢失而释放；S12 真实定点结束本地 backend 后维护确实能继续，不声称旧锁还在。跨进程全局隔离仍需未来独立治理/门禁，本轮不能代替。
- live stamp 只在受信任固定 connector、当前存活原服务器/本地事务和未发生整体回退/fork 的窗口前提下有意义。两个 system identifier、postmaster 时间、数据库 OID/逻辑 target、hash chain **不是**外部权威当前头/不同恢复权限域、远程证明或防恶意管理员保证。PG 状态记录丢失/截断、独立当前性不能确认时不能套用成功路径。
- 复用的 issuer/桥接/管理员、私有 function Owner 与合作策略写者仍是 TCB；[PI-1.21 Q39/Q40 限制反例](../terminal-confirmation/README.md)不被新 stamp 修复。没有真实 Auth/session、维护身份/密钥连续性或外部恢复域；不暴露原始私有观察/确认入口。

## 5. 实际验证与开发失败

```sh
NODE_DISABLE_COMPILE_CACHE=1 NODE_OPTIONS= node scripts/verify_pi122.mjs --report docs/verification/pi122-validation.json
```

**首次正式 exit0，S01–S36：36/36 实际双 PG 方法＋30 单列对照**；fail/cancel/skip/todo 全0，UTC **2026-11-18T22:08:56.097Z–22:14:26.827Z**。非 root Linux x64 / Node v22.22.3 / 两侧 PG17.11(170011)、system identifier 不同、TCP空、fsync/synchronous_commit on；16语法模块、32具名输入/副本、21manifest、266依赖JS/JSON、3native及Node executable前后匹配，自有集群/socket/副本清理完成。

| 方法 | 实际重点 |
|---|---|
| S01–S06 | 原新实例/无导入、真实回滚/提交ACK丢弃、真实aborted COMMIT、重复确认回滚不抹旧终态、严格关闭终态 |
| S07–S13 | 真正等待原控制结算、savepoint锁释放≠xid结算、观测函数返回≠COMMIT、未知观测连接上限、aborted观测COMMIT、本地backend丢失/同PID新事务拒绝 |
| S14–S22 | 同live目标/精确原admission/完整17字段与22字段proof、后来pending/原行丢失、独立当前许可/Grant/epoch与最小角色 |
| S23–S29 | Node独立digest/原捕获与投影、观测后本地再核、真实SQL故障、同步捕获/拒绝自报参数、单in-flight/另一Owner独立 |
| S30–S36 | 原控制backend实际终止后精确状态再观测（本地仍存活）、关闭/本地ACK未知、原admission缺失、空事务COMMIT≠确认、缺本地terminal、计数器自检与私有入口自身gate |

开发实际为 **3/3→20/34→定向5/6→33/34→定向3/3→正式36/36**。最初复用 per-call counter 在失败观察后 DROP TRIGGER，被必须保留的读事务 relation 锁阻塞/57014，随后同名残留使多个测试42P07；改为请求前安装、随自有集群清理的固定 fixture-only 非事务 sequences/相对计数。另修正带参数多命令/无context触发deferred检查的假历史损失夹具、superuser session_login 本可 SET ROLE 的错误测试预期（改验真实membership/权限/API拒绝，未扩大SQL grants）。S23 暴露新 Guard 类跨冻结 PI121 被映射 UNAVAILABLE；新 wrapper 在旧真实finally完成后保留自身固定诊断，未改旧类/SQL。没有删测、放宽断言、用bootstrap/清理失败当安全破坏被检测，也没有把夹具问题包装为生产漏洞红→绿。

30＝4个实际Node空发现/错误计数/失败断言/skip探针＋1重复literal库存＋**25项临时新源码破坏（13 SQL / 12 JS）**。各完整发现36、exit1，指定S实际 `ERR_ASSERTION`；依报告失败方法数依次为 **12/1/1/1/1/1/1/2/1/1/1/1/1/2/1/3/1/19/1/1/2/1/1/1/1**。覆盖原xid状态/目标/原admission各维、当前许可/Grant、完整原绑定/SQLdigest/当前头、API私有权限/observer角色、同一本地事务/最终重核、真实观测COMMIT/ROLLBACK、过早释放/未知观测分配、非法输入/自动升级epoch、完整投影/事务身份及digest+捕获一致性。需同时去掉的冗余门禁明确以 together/query-and-RLS 命名，不冒充单一校验能被孤立突破。

S35 是真实回滚确认后，计数器仍增长且 guard 报错的自检，不是生产观察执行确认；其他再观测路径用同一计数器证明**零效果INSERT、零journal/控制历史DML尝试**。方法内情况、25破坏/30对照、旧套件和M场景不相加。driver异常/投影/ACK丢弃不是自然断网或崩溃；没有自然xid截断、真实重启/备份恢复或性能实证。

## 6. 下一依赖与未做

下一先有界只读 Plan 收敛**原本地会话/进程丢失后，跨实例不可服务门禁与原目标权威当前头/连续性的最小依赖**；没有独立依据就停止/隔离，不能用新 stamp 拼成恢复成功。再按依赖补缺注册/证明分支、完整 generation/取消/恢复和不同恢复/权限域、真实身份/业务/来源/密钥/用户控制。整个PI-1/G03/G07/P-03/R仍未验收，M01–M10未运行。

无真实记忆/私有检查点/聊天/设备/模型访问，无云/公共端口/HTTP/MCP/伙伴应用、安装/资源/费用/Actions/Ready/合并/部署/同步。0700副本/环境白名单、90秒/4×1024²字符/进程组及32输入指纹是有限测试保护，不是hermetic/OS沙箱、严格字节/内存/生产硬资源或供应链/安全审计。旧套件未重跑；报告输入不覆盖所有文档/整个仓库，依赖哈希不是执行覆盖率。

目标仍是一位陪伴与助手一体、账号归属且云端权威的长期记忆伙伴；本组件没有让用户登录、保存聊天或跨设备延续交流，不用底层通过数替代体验，也不扩大最小受保护marker以外的保留选择。

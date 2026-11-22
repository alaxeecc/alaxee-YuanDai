# PI-1.16 — 两存储无正文效果协调前置

> **实际两个 PostgreSQL 进程、分别 COMMIT 的固定目标合成原型，不是完整 P-03、独立恢复域或 Memory API 写入服务。**
> 两个新集群均在同一 Arena 主机、自有临时目录/Unix socket，仅合成身份/元数据/无正文效果；没有真实记忆/聊天、现有 DB、云资源、TCP/公共端口、模型或用户设备访问。
> 依据：[P-03 协调/恢复规格](../../../docs/architecture/PI_1_3_DATA_PROTECTION.md)、[存储/锁](../../../docs/architecture/PI_1_2_STORAGE_SECURITY.md)、[API 0.1](../../memory-api/README.md)。复用未改的 [PI-1.13 指纹](../../memory-api/idempotency/README.md)、[PI-1.14 本地效果/已用键](../idempotency/README.md)与 [PI-1.15 控制存储](../governance/README.md)；实际进度/权限见 [PROJECT_STATE](../../../PROJECT_STATE.md)。

## 1. 具体做到了什么

1. 完整 raw bytes 先经原严格 decoder/API 0.1 validator，再计算原 PI-1.13 canonical request SHA-256 / HMAC；只允许 propose/revise 的**无正文探针**。当前身份与 scope ID/固定 generation/显式 receipt_deadline 由可信宿主独立提供，不接受正文自报权限。
2. 控制 PG 预留原 tuple 的 reservation/seq，**实际 COMMIT 后**才访问数据 PG；同键重试关联原 pending/confirmed，异请求 CONFLICT，其他键遇未决 BUSY。
3. 数据 PG 同事务执行 PI-1.14 效果/已用键、绑定原预留并保存最小结果 digest/本地头；实际 COMMIT 成功后，协调器才发控制确认。
4. 协调器独立重算数据行 digest、核对身份/预留/效果引用；控制 PG 精确确认并实际 COMMIT。
5. 确认后重新进入数据 PG，要求**已有本地证明**、重核当前假身份/Grant/原 scope/结果，持有本地 Owner 锁时再进控制 PG 检查 live-head 无未决且与最新本地头相同。两个相关事务完成后才交付原型最小 metadata。

返回 `coordinated:true` 只说明当前固定目标原型走完了这套逻辑步骤；**authorization_granted 始终 false**，没有 API 0.1 status/Record、真实知识写入或网络交付确认。原 HTTP 仍仅 get/search，另外九操作/旧九工具与非空 Source/Evidence/verification_at 整条 UNAVAILABLE 规则不改。

| 条件/断点 | 实际行为 | 不会做的事 |
|---|---|---|
| 正常执行/换 request_id/重排对象/同键重试 | 原效果、原 reservation/seq/digest；不同 key/Actor/operation/Owner 各有对应命名空间 | 不把模块计数当知识版本/用户确认，不新增第二个效果 |
| 同 key 异 body/context digest | 控制层固定 CONFLICT、无本地连接 | 不换键、不覆盖、不返回旧结果引用 |
| 预留已 COMMIT，本地尚未 COMMIT | pending 留在控制库；同键可继续，其他键 BUSY | 不因超时、断开或本地“查无此行”清 pending |
| 本地已 COMMIT，确认/确认回复不明 | 不交付成功；下次同键读原本地绑定再确认 | 不补跑效果、不把 ROLLBACK 调用当已提交事务被撤销的证据 |
| 确认后有新 pending / 控制不可达 / 头不匹配 | 停止发布；旧 confirmed 元数据不是缓存许可 | 不跳过最终 gate 或返回旧成功 |
| 任一侧 Grant 在确认后撤销 | 确认后配对 gate 再检查，拒绝交付 | 不仅查控制库而漏掉数据侧撤权 |
| 本地原 receipt 到期 | EXPIRED、无结果引用，已用键/效果不变 | 不提供新 deadline 让原 key 变新鲜 |
| 控制已 confirmed，本地证明丢失 | INTEGRITY_ERROR；连准备回滚的新效果 INSERT 都不尝试 | 不按普通数据 RPO 同键补写，不能以最终回滚掩盖重执行 |

当前 false/error 码仅为内部原型固定结果，不是上线 wire 协议；没有 request_id/body/debug/任意异常文本。故障可能已留下有效本地提交/控制 pending 或 confirmed，不能据错误盲目换 key 或假设“一切回滚”。

## 2. 信任、接口与两个数据库

[`coordinator.mjs`](coordinator.mjs)导出 `createProbeCoordinator({fingerprinter,connect_local,connect_control})`，得到冻结的 `execute(bytes,trustedIdentity,trustedOptions)`。配置/身份/选项要求普通、精确 data properties；字节校验/身份/context/选项捕获在首次 await 前完成。选项必须明确给出 scope_id、安全整数 generation 和有限未来 UTC receipt_deadline，**无产品默认期限**。

两个 connector 是可信宿主回调，必须针对传入冻结 identity/context 返回**新的、已 BEGIN 并经可信绑定的事务连接**；协调器不找 URL/环境变量、不选择现有数据库、不注册身份、不验证 JWT 或生成权限。这里的 [fixture](fixtures.mjs)只让测试管理员绑定 backend PID+xid+login，credential_epoch 固定为假 1，独立使用传入的受信身份与 raw context。不能把这个接口暴露给模型/浏览器直接提供“可信”身份或 scope；真实 Auth/session 与请求→注册 scope 的解析仍未集成。

- 数据 PG：未改的 PI-1.4/1.14 加新 [`local.sql`](local.sql)；本单元只协调无正文 effects/used_keys、预留绑定与本地头，原假知识底座仍在但不写入。
- 控制 PG：未改的 PI-1.15，持久 pending/attempt/当前头，确认参数来自本单元协调器实际核对后的本地结果。
- 两个真实 `pg_control_system()` system identifier 不同；两侧实测 PG 17.11、TCP 空、fsync/synchronous_commit on。**进程/目录分开不是物理故障、权限运维或备份恢复域独立。**

SQL 中的原始接口依然信任协调宿主：DB 不能跨进程验证 reservation 的存在、HMAC 或确认来源；持有对应可信 DB/binder 权限的人仍是 TCB。Node 重算无密钥 SHA 不抵御能够一致伪造所有存储结果的恶意宿主；不是给不可信 Client 的签名凭据、密码学拜占庭容错或访问票据。

## 3. 数据侧最小结果绑定与权限

新 `pi116_core.bindings` 保留 Owner/Actor/operation、fingerprint/API/key_version/key_digest/request_digest、原 scope、generation/control_seq/reservation、效果 ID/version 与最小 commit_digest；PK 为完整已用键 tuple，另有 Owner/seq、Owner/reservation UNIQUE、原 used-key 与完整效果引用复合 FK。`heads` 只保存 Owner/固定代次/最后 seq/digest。

版本化结果 digest 为 `alaxee.local-control-result:0.1` 加固定顺序、换行分隔且末尾换行的 14 个非空 ASCII 字段：Owner、Actor、operation、fingerprint_contract、api_version、key_version、key_digest、request_digest、scope、generation、control_seq、reservation、effect ID、effect version。各字段由 UUID/受限枚举/hex/整数/原 key_version profile 保证无换行；SQL STRICT 函数和 Node createHash **分别实现并比较**。它不是请求的 RFC 8785 digest、加密或签名，不能隐藏低熵内容的可猜测性。

同事务保存 effects/used-key/绑定/头；deferred checker 验证序号连续/固定代次、绑定与原 used-key 元数据/效果匹配、独立重算 digest、最新本地头匹配。已有 used-key 却无预留绑定、旧绑定与新 reservation 不同都隔离，不擅自“修复”或重绑。控制已 confirmed 的初次重试和最终 gate 均要求 `require_existing=true`；T23/T34 用测试专用、非事务回退的 sequence 计数器确认**没有效果 INSERT 尝试**，不只比较最终行数。

两张新表 ENABLE+FORCE RLS；非登录/非表 Owner/无 superuser/BYPASSRLS 的 executor 按 Owner+Actor 访问 binding，私有 checker 仅为镜像约束读本 Owner 无正文元数据。API 无直表/DDL/TRUNCATE、角色或旧无绑定效果入口。checker 不提供客户端查询或知识正文访问；generation 无 API 修改权限。所有入口固定 search_path、撤销 PUBLIC EXECUTE；`apply_bound_probe` 按 Owner→本地头→key/binding 顺序加锁并复用当前 Grant/锁后时间 predicate。

配对发布 gate 的数据侧 Owner 锁保持到控制 live-head 检查完成，T33 实际用 pg_blocking_pids 观察合作本地策略写者在此等待。锁约束遵守协议的写者，不证明任意超级管理员/旁路写入安全；真实权限同步、跨目标故障切换/代次 fencing 均未完成。最后 gate 与客户端网络接收不是同一原子事件，已发字节不可召回，也没有 delivery receipt。

## 4. 明确未解决的恢复/密钥边界

- T25 仅逻辑清空**控制侧假历史**，本地原绑定还在：新 reservation 不能重绑原效果，失败关闭。这不是实际快照恢复服务。
- T23/T34 仅逻辑丢失**本地假证明**，控制 confirmed 还在：不得重执行；不自动回填丢失内容。
- **T26 两边假历史都被测试管理员重置到旧 genesis 后，相同 raw key 仍可再次获得新效果。** 这是缺少真正外部恢复锚点/不可回退当前性的实证，不是安全恢复验收；禁止在真实系统照做。固定目标原型不能自证两份存储是否一起回退。
- 没有 generation 切换/旧执行者 fencing、pending 取消/超时清理、目标 failover、压缩/退役、真实备份/WAL/掉电恢复、独立当前头证明或加密/密钥保管。若旧结果不可证，当前选择停止发布，不假称自动恢复。
- 单一明确 key_version 不保证同标签材料或跨版本连续性；PI-1.14 已演示悄换 secret 可生成另一 HMAC，这一宿主密钥缺口仍在。新组件不能被当成安全轮换。
- 本单元只保存假元数据；用户此前只确认删除正文后为去重/防复活/恢复对账保留受保护最小 ID/版本/digest，不含正文/聊天/凭据、不用于召回/画像/模型，安全退役与受控旧副本/队列对账后清理。没有真实数据、其他期限、独立设施或部署许可。

## 5. 实际验证与修复

确认 `node` 可用、审阅 runner 后，在仓库根目录：

```sh
NODE_DISABLE_COMPILE_CACHE=1 NODE_OPTIONS= node scripts/verify_pi116.mjs --report docs/verification/pi116-validation.json
```

[正式报告](../../../docs/verification/pi116-validation.json)：退出 **0**，runner UTC **2026-11-18T06:22:04.025Z–06:24:46.534Z**。Arena 非 root Linux x64 / Node v22.22.3；两个实际 PG 17.11/170011 均无 TCP，fsync/synchronous_commit on。**T01–T34 34/34**，fail/cancel/skip/todo 全 0；没有重跑未变的前置 suites，计量不相加为产品分数。

真实执行历史：首个 2 方法在 bootstrap 因新 SQL 的 IF/CASE 缺括号实际 42601、0 通过（方法正文未执行）；定向假集群诊断定位并修复，2/2。扩展 32/32 后复审加强 T21，实际定向 **0/1**：数据侧 Grant 在确认后撤销却 coordinated:true，预期 FORBIDDEN。补确认后本地重核与 Owner 锁内控制头 gate，定向 **1/1**，新增 T33/T34 后完整 34/34；最后 T14/T27 补驱动/镜像反例子情况，正式 runner 覆盖全部。没有删测、改为接受成功、虚构失败或把初版通过外推到后续变更。

| 方法 | 主要证据 |
|---|---|
| T01–T09 | 两个真实新 PG、正常同键/对象序/相关 ID、冲突与 key/Actor/Owner/operation、严格 raw/九操作拒绝/无连接、宿主形状/注册边界 |
| T10–T15 | 13 个驱动边界异常子情况和 5 个驱动行投影子情况；每个不确定结果保持不可发布，同 key 关联原尝试/效果 |
| T16–T18 | 新 pending 阻止旧确认发布、实际两协调实例争本地 Owner 锁/同一效果、另 key BUSY 且零本地租约 |
| T19–T22 | 两侧不同时点撤权与确认后双侧再核、原 receipt 到期不重执行 |
| T23–T29 | 缺本地证据零 INSERT 尝试、旧未绑定 key/控制历史丢失隔离、双方丢失的明确缺口；RLS/镜像、真实 deferred COMMIT 失败、定点 backend 终止 |
| T30–T34 | await 后输入不漂移、body-free/freeze/知识 epoch 不变、控制失联不能用缓存、真实最终配对锁、确认后本地证据丢失仍零 INSERT 尝试 |

**故障性质：**`*_before` 在目标语句/COMMIT 调用前抛异常，那个目标调用明确**没执行**；`*_after` 在实际 PG 结果之后向应用抛异常，commit_after 确实已提交；行投影反例修改实际查询返回给适配层的元数据。它们是测试专用 driver-boundary fault，不是物理断网或自然 wire 丢包；不能把这些受控异常/投影当成自然网络证据，底层未在 before 点被截断的查询与事务仍真实执行。真实 backend 终止、deferred trigger、锁等待另行有 SQL 实证。13/5 是方法内子情况，不加到 34 或下述独立对照。

**17 对照单列：**4 个实际 Node 空发现/错误计数/故意断言失败/skip 探针，1 重复 literal 库存，12 个仅 disposable 新 JS/SQL 副本的破坏；每个实际起两个新 PG、完整发现 34 方法且无 skip/cancel/todo，指定方法必须 `ERR_ASSERTION`，不拿 bootstrap 错误充数。

| 临时破坏 | 失败方法数 | 必须实际断言失败 |
|---|---:|---|
| 漏控制确认 | 27 | T02 |
| 漏最终配对 gate | 5 | T16/T21/T34 |
| 退回只查控制库/缓存本地结果 | 3 | T21/T33/T34 |
| 不实际 COMMIT | 30 | T02/T28 |
| 本地 COMMIT 前先确认 | 7 | T11/T28 |
| 已确认重试仍允许新执行 | 1 | T23（非事务计数器抓住即使最终回滚的 INSERT） |
| 最终 gate 允许新执行 | 2 | T34 |
| 漏 Node 独立结果 digest 比较 | 1 | T14 |
| 关新本地表 RLS | 1 | T27（实际另一 Owner/Actor 可见性） |
| 漏绑定 digest / 最新头 digest 镜像 | 各 1 | T27 |
| 忽略 live-head false | 1 | T16 |

14 模块语法、25 输入/副本、21 已装 manifest、266 依赖 JS/JSON 分发文件和 3 native 指纹前后相同；owned 两集群/副本已关闭/清理。沿用原两套 PG/pg/Ajv/formats pins，无安装/package/lock/lifecycle/旧源/SQL/报告变化。266 文件含未执行配置/测试，不是覆盖率或完整 native/供应链/独立安全审计；白名单副本/环境、0700 目录/socket、90 秒/4 MiB 子进程与进程组检查不是 hermetic/OS 沙箱/生产资源治理，强制关闭 sandbox/SIGKILL 不受清理保证。Owner 全历史镜像扫描未做性能/压缩或保留承诺。

## 6. 上线前仍缺

真正独立恢复/权限/故障域与当前头防回退依据，受控 generation 切换/旧执行者 fencing/pending 解决及恢复，密钥保管/连续性/加密/副本/备份；真实 Auth/session、可信 scope/来源/Evidence/删除屏障、业务 expected_version/完整 no-op/审核/历史与用户控制、必要敏感过滤和 HTTP/真实客户端集成。raw PG 错误可含 ID/digest，原型仅给固定结果，不允许将 driver detail 原样外发或落正文日志。

整个 PI-1/P-03/G03/R 未通过，M01–M10 未运行；不能持久化真实记忆、给旧工具加公网端口、转 Ready/合并、部署、同步或据源码推送声称跨设备伙伴可用。

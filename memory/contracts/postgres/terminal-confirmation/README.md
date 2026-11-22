# PI-1.21 — 新控制终态历史 / 原终态精确配对确认

> **实际双 PostgreSQL 组件实验，不是取消 API、独立治理设施或记忆服务。** 只在两个新建、自有、临时合成 PG/Unix socket 验证。新的控制历史不修改 PI-1.15/16 的旧镜像；本地复用冻结的 [PI-1.20 journal](../outcome-journal/README.md)。同主机两进程仍不是不同故障/恢复/权限域，整个 PI-1/G03/G07/P-03/R 未验收。

## 1. 批准范围与文件

本轮先只读复核规则、全局设计、状态、原 Draft、[P-03](../../../docs/architecture/PI_1_3_DATA_PROTECTION.md)及 [119 模型](../../governance/outcome-history/README.md)/120/旧对账；用户通过 Plan 审查明确选择 **“批准，进入 Act”** 后实施。该批准只覆盖本单元，不扩大真实数据、来源、保留期限、云/资源/费用或未来 Act 的许可。

| 文件 | 职责 |
|---|---|
| [control.sql](control.sql) | 新 profile/fence/admission/heads/attempts，原预留 COMMIT、连续原终态精确确认、Owner-first 当前许可及条件维护；不改旧控制表 |
| [local.sql](local.sql) | 新只读 wrapper：调用原私有 reader 取得 Owner/当前授权/完整历史/已提交终态，再要求原终态仍是当前完整本地头、没有后续本地 pending |
| [reconciler.mjs](reconciler.mjs) | 严格 raw/身份/原选项同步捕获、完整证明和独立 Node digest、持本地 Owner 至控制实际结算；不调用 reserve/effect/register/close/fence |
| [fixtures.mjs](fixtures.mjs) / [test.mjs](test.mjs) | 真正两个新 PG，显式合成桥接/许可/角色、实际锁与事务、非事务 DML 尝试计数及受控故障 |
| [runner](../../../scripts/verify_pi121.mjs) / [报告](../../../docs/verification/pi121-validation.json) | 42 方法、37 单列对照，固定发现数、临时新源码破坏、输入/依赖指纹与清理 |

仅复用既有锁定开发依赖，不安装/升级、不执行 lifecycle、不改 package/lock。新版本在请求前安装；回退是结算本次自有测试事务后停止并按所有权标记清理临时集群/副本，不对现有库做逆向迁移、删 pending 或导入旧快照。

## 2. 新历史与精确顺序

新控制查找键仍为 `(Owner, Actor, operation, key_digest)`，**key_version 不进入唯一键**；完整原元数据还绑定 fingerprint/api/key 版本、request digest、scope、history、两个 target、generation、原 execution_epoch、attempt_seq、reservation、previous_digest。旧键/序号/预留不复用，不改贴历史或自动升级原执行 epoch。

- `heads` 分开 `reserved_seq`、`settled_seq`、`tail_digest`；最多一个尾部 PENDING，所有终态形成连续前缀。`COMMITTED` 与 `ABORTED_FENCED` 均占原 seq，只有前者有效果。
- 原 attempt 只能 PENDING→一种终态一次；完整原字段、终态及历史不删除/覆盖。表 CHECK/唯一键/转移 trigger、SQL 全历史核对和 deferred COMMIT 检查共同约束，不以一个计数代替效果证明。
- 固定 generation=1、每 Owner 最多 8 尝试只是有界实验 profile，不是生产配额/保留期或完整代次机制。8 次全 aborted、0 效果仍耗尽尝试边界，不能删行腾槽；原键仍可查。

实际顺序：

1. 新控制 `reserve_probe` 先以 Owner→live admission/fence/当前 Actor/credential/Grant 锁序预留，再由调用者真正 COMMIT。同键同完整原元数据返回原尝试，异 request digest 冲突；另一键在 pending 时 BUSY。宿主显式捕获的 peer execution_epoch **不是**控制 SQL 独立观察 peer 的证据。
2. 合成桥接先从另一控制事务观察到原已提交预留，再将精确 17 字段写入本地保护 issue 并 COMMIT；本地 `register_intent` 再另行 COMMIT。桥接/发行仍是测试 TCB，不是远程提交证书。未提交预留不能桥接，控制同事务自确认也被 reserved_xid 拒绝。
3. 本地按原 PI-1.20 实现执行并 COMMIT；或以已提交严格后继 fence、已提交原注册/完整历史及实际排他结算形成 ABORTED_FENCED，再 **COMMIT**。本单元私有对账不帮助补建缺失 intent、关闭 pending 或执行效果。COMMITTED 不得改称取消。
4. 另起私有本地事务，**重新**取得 Owner，等待原执行/关闭真正结算，核对当前独立 context/admission/Actor/credential/Grant/原 scope、完整 issue/journal/effect/used-key/头及当前完整 terminal。函数返回或本地 COMMIT 后不会自动保留旧锁；不得拿旧快照 absence/timeout/他称回滚替代。
5. Node 核对完整原选项及 22 个原元数据/终态字段，独立重算 `alaxee.terminal-outcome-chain:0.1` 的 21 字段 SHA-256 framing，再按 **本地 Owner→控制 Owner** 锁序连接控制。控制重新验当前许可/授权、原预留/完整原 tuple/当前头、终态形状及 SQL digest；精确登记原 COMMITTED 或 ABORTED_FENCED。
6. 控制函数返回仍不是 COMMIT。**本地 Owner 一直保留至控制实际 COMMIT/ROLLBACK**，随后才结算本地只读事务。重复同原终态不推进序号、不再 UPDATE；旧终态不能越过后来控制 pending，本地有后来注册也不连接控制。

Q05 实际路径为 seq1 COMMITTED→seq2 ABORTED_FENCED→seq3 COMMITTED，两侧连续 3 个终态、仅 2 效果，不虚构第三效果。Q04 本地关闭已提交但控制未确认时仍 BUSY；只有原控制终态实际 COMMIT 后才能预留另一键，原 pending 行是转为终态，**不是删除**。

## 3. 未知结果与权限边界

### 真实结算，不是假清理

- 确认语句/COMMIT 前故障且观察到实际 ROLLBACK：保留原控制 pending、本地终态不变；不执行替代效果。
- 实际 COMMIT 后由 harness 丢弃 ACK：只能报固定失败，同原请求/原预留续核；随后 ROLLBACK 不撤销已提交结果。不能笼统声称“所有未知情况下数据库一定仍 pending”。
- COMMIT 返回真实 `ROLLBACK`（事务已 aborted）不是提交成功。
- **若控制 ROLLBACK 也无法被观察，保留两条连接和本地 Owner，并封闭该实例的后续调用。** 不运行会提前释放本地锁的 finally/end，不自动重试、超时腾槽或返回成功。每实例仅一个 in-flight，后续分别 BUSY/UNAVAILABLE；这不是跨实例/全局硬资源治理。
- Q18 在真实未提交控制事务上注入 driver COMMIT/ROLLBACK-before 异常，观察本地维护仍被锁阻塞；测试结束由 harness **先实际回滚控制，再实际回滚本地**。这是夹具清理，组件没有恢复/释放隔离句柄 API。

保留连接只是进程存活且会话未丢失时的保守策略，可能无限不可用；**不保证锁跨进程/会话丢失、强制 timeout、OS 故障存活**。夹具显式将本次事务的 idle timeout 置 0 以观测等待，不改变旧 cluster 源或生产配置。不提供长期运行服务、生产监督/回收协议或崩溃恢复承诺；这些仍是阻断门槛。

### 最小角色与输出

控制五表 ENABLE/FORCE RLS；guard/auditor/reserver/confirmer/maintenance/reconciler，及本地 reader/reconciler 均非登录、非表 Owner、无 superuser/BYPASSRLS/建库/建角色。SECURITY DEFINER 固定 search_path、PUBLIC EXECUTE 撤销。事务许可绑定 backend PID+xid8+session login+Owner/Actor；JSON/GUC/旧 xid/其他 backend 或身份不能发行许可，宿主不读 live fence 自动升级。

API 只有新控制 reserve；无表/DDL/角色/私有确认/证明/维护/旧效果入口权限。**reserve 只返回 17 个原字段＋state**，不返回效果引用、terminal digest、receipt 或 xid。它仍是受保护内部探针元数据，不是 Memory API 0.1 响应。配对角色没有 effects/used-key DML 或效果 entry EXECUTE，也不能注册/关闭/新预留。

对账成功只有：

```json
{"reconciled":true,"contract":"alaxee.terminal-confirmation:0.1","outcome":"COMMITTED_CONFIRMED","authorization_granted":false}
```

另一合法 outcome 为 `ABORTED_FENCED_CONFIRMED`。无正文、效果/预留 ID、digest、receipt、原 key 或任意异常文本；失败只有固定码。不是客户端已收到、当前业务执行许可或对外发布 gate，不重新签发/延长 receipt。现有 API 0.1/HTTP/只读入口/其他九操作完全不变。

### 必须保留的 TCB 与反例

控制 SQL 不能独立读取另一 PG，仍信任私有宿主/connector/合成管理员、桥接/许可发行与函数 Owner，合作策略写者须同 Owner 锁。严格 raw/HMAC 被复用但 SQL 不独立验 raw/HMAC，密钥标签不是材料连续性或安全轮换。

**Q40 是限制反例，不是安全关闭通过：** 私有测试调用者可伪造 hash 合法但无本地 issue/终态的 peer outcome，控制 SQL 会接受；新配对路径自身在本地缺证明时拒绝，连控制连接都不开。这不抵抗恶意特权宿主，不能暴露原始私有确认入口。

**Q39 是缺当前性的反例，不是备份恢复通过：** 管理员显式重置整个假 fixture 后，相同 raw key/原 profile/seq 可再次预留并执行，产生新 reservation/效果；新旧内部链均可一致。两个不同 system identifier/逻辑 target 名和 hash chain 不证明没有更新头，也不提供不同恢复/权限域或外部防整体回退锚点。

## 4. 实际验证与故障记录

```sh
NODE_DISABLE_COMPILE_CACHE=1 NODE_OPTIONS= node scripts/verify_pi121.mjs --report docs/verification/pi121-validation.json
```

最终正式 **exit 0，Q01–Q42：42/42 实际双 PG 组件方法＋37 单列对照**，fail/cancel/skip/todo 均 0。报告记录 UTC **2026-11-18T21:09:31.882Z–21:19:18.629Z**；Arena 非 root Linux x64、Node v22.22.3，两侧 PG17.11/170011、system identifier 不同、TCP 空、fsync/synchronous_commit on。15 模块语法、28 具名输入/副本、21 已锁 manifest、266 依赖 JS/JSON、3 native 和 Node executable 前后指纹相同，自有集群/socket/副本清理完成。

| 方法 | 实测重点 |
|---|---|
| Q01–Q06 | 真正原预留/注册、受限输出/角色、两个终态、3尝试≠2效果、缺证明零效果尝试/不分配新控制预留 |
| Q07–Q13 | 本地执行与关闭实际 COMMIT/ROLLBACK 等待、控制返回未提交、双侧维护及合作撤权跨控制结算的真实持锁 |
| Q14–Q18 | 明确 ACK 丢弃、COMMIT-before 故障、即时/deferred SQL 故障、真实 aborted COMMIT、未知结算保留连接/锁/实例隔离 |
| Q19–Q30 | 完整原绑定/当前授权/两侧独立 epoch、Owner-first 锁后读、另一 Owner 独立、精确 admission/连接复用/隔离级别和 key 命名空间 |
| Q31–Q38 | 损坏/完整重哈希仍绑定原证明、私有行投影/同步捕获/原始失败、8次零效果上界、未提交预留、21字段 SQL/Node framing 与条件 epoch 边界 |
| Q39–Q42 | 整体假重置/特权伪造的局限、原字段/终态不可改、真实 deferred head COMMIT 拒绝、无效证明在控制 DML 前失败 |

真实开发顺序为 2/2→25/28→39/40→40/40，再加强 Q38/新增 Q41/Q42 后定向 3/3。失败来自测试夹具的 scope/角色期望、维护角色不能直接锁表及重复 canonical scope；修正为正确私有/普通调用分离、显式管理员 Owner-only 锁、当前合成 Grant 同时覆盖两个不同 scope 后仍检验**精确原 scope**。没有扩大 SQL 权限、删除测试、降低断言或虚构 SQL 安全漏洞红→绿。正式前收紧 reserve 的返回类型，排除私有结果元数据。

首次正式正向 42/42，但第9个破坏只开放 EXECUTE、schema 仍挡住 API，runner 在 13 个已计对照后以 CHILD_EXIT_MISMATCH 停止（完整发现42、0失败），**没有冒充该破坏已被检测**。修正为明确同时开放 schema＋EXECUTE，定向检查第9–32项均触发指定 ERR_ASSERTION，再重跑完整正式得到以上 42＋37。最终报告没有沿用失败轮的通过标记。

37 = 4 实际 Node 空发现/错误计数/失败断言/skip 探针＋1 重复 literal 库存检查＋**32 个临时源码破坏（23 SQL/9 JS）**。每个破坏完整发现42、exit1，指定 Q 实际内容 ERR_ASSERTION；其他 SQL 错误不能代替指定断言，syntax/bootstrap/清理失败不充数。多层约束需同时破坏者在名称中明确。

| 临时破坏（按报告顺序） | 失败方法数 |
|---|---:|
| 缺控制 admission / 忽略 live epoch | 3 / 3 |
| 漏 backend / xid / login / Owner+Actor（查询＋RLS） | 1 / 2 / 1 / 1 |
| 漏 Owner-first / 锁前缓存 fence | 2 / 1 |
| API 同时获得私有 schema＋EXECUTE / 关新 RLS | 1 / 1 |
| 漏当前控制 scope/Grant / expected / 单调 fence | 1 / 1 / 1 |
| 漏完整原预留 / 控制 DML 前 digest gate / gate＋CHECK 接受相等关闭 epoch | 1 / 1 / 1 |
| 漏两个 deferred 历史检查 / framing 漏 request_digest | 1 / 25 |
| 漏本地当前头检查 / Node 原绑定 / Node digest / 控制投影核对 | 1 / 1 / 1 / 1 |
| 不确认 / 假 COMMIT / 接受 ROLLBACK command | 21 / 19 / 1 |
| 提前释放本地锁 / 未知结算也释放连接 / 自动升级私有宿主 epoch | 3 / 1 / 1 |
| 查找＋UNIQUE 遗忘终态 key / reserve 暴露私有结果 | 3 / 1 |
| 私有 confirm / reserve 漏 admission gate | 6 / 3 |

Q14/15/18/32/33 的 driver 异常/行投影、Q12/13 的 latch 是受控注入，不是自然断网、真实背压或性能证据；Q16/17/41 则使用真正 PG statement/deferred COMMIT/aborted transaction。非事务 sequence 保留回滚也抹不掉的 DML 尝试，不只比最终行数。方法、方法内子情况、32 个破坏、37 对照、旧套件和 M01–M10 不相加。

## 5. 仍缺与下一依赖

下一先有界只读 Plan 收敛**未知结算的跨会话再观测/隔离生命周期与原目标当前性前提**；缺原注册/证明、无法观察控制真实结算或权威当前头不明继续隔离。没有自动释放隔离连接、完整 generation/取消/恢复、独立当前头/不同恢复权限域、生产身份/桥接/业务 expected_version/完整 no-op、Source/Evidence/用户控制/密钥连续性、保留删除/备份/真实迁移。不能以组件内部对齐替代完整 P-03 或对外发布许可。

28 输入不覆盖全部文档/整个仓库；依赖分发文件可能含未执行测试/配置，哈希不是覆盖率/供应链审计。0700 自有副本、环境白名单、每子进程90秒/4×1024²字符/进程组检查，是有限测试保护，不是 hermetic/OS 沙箱、严格字节/内存或生产硬资源治理。未重跑未变旧 suites，未读取真实记忆/私有检查点/对话/用户设备/模型；无云/资源/费用/公共端口/HTTP/MCP/伙伴应用、Actions/Ready/合并/部署/同步，M01–M10 未运行。

目标仍是账号归属、云端权威、跨设备的一位陪伴与助手一体伙伴，不是 Git 复制记忆。删除后最小受保护 marker 的既有选择不批准其他期限、真实持久化或新资源。

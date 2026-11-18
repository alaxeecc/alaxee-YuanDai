# PI-1.18 — 控制侧许可屏障 / 已提交 pending 证明式对账

> **只处理“原本地效果已提交，控制确认尚未完成”的分支。** 两个新自有临时合成 PG、Unix socket、请求开始前安装 overlay；不是在线 migration、完整取消/切代/恢复或云端服务。前置 [PI-1.15](../governance/README.md)、[PI-1.16](../coordination/README.md)、[PI-1.17](../fencing/README.md) 的源码、SQL、报告、pins 与固定 deployment generation/历史镜像不改。

## 1. 具体能做什么

| 实际情况 | 本单元行为 |
|---|---|
| 控制维护先将 epoch 1→2 并 COMMIT | epoch=1 的迟到 reserve / confirm / live-head 访问先等待 Owner，再读当前 fence，固定拒绝；非事务 sequence 检查连准备回滚的控制 DML 都没有尝试 |
| 旧控制事务先取得 Owner，函数已经返回 | 维护仍等待原事务真正 COMMIT/ROLLBACK；已提交的 pending 或确认保留，不把函数返回、超时或推进 fence 当取消 |
| 只完成一侧 fence COMMIT | 另一侧没有自动切换；显式捕获旧配置的宿主不读 live fence 自行升级。两侧均须有匹配的当前事务许可，不声称原子双侧 cutover |
| 原本地效果/已用键/绑定/最小结果 digest/头已 COMMIT，控制仍 pending | 私有对账读取**已有证明**，校验完整原 fingerprint/Actor/scope/generation/seq/reservation、效果与 used-key、SQL 与独立 Node digest，再精确确认原 pending |
| 原本地事务的函数返回，但尚未结算 | 私有读取真实等待同一 Owner 锁；原事务 COMMIT 后才核对提交证明；ROLLBACK 后报 INTEGRITY_ERROR 并保留原 pending，另一 key 仍 BUSY |
| 缺本地证明、控制已 confirmed 但本地证明丢失、原 reservation/头不一致或缺当前 fence | 固定失败、继续隔离；不执行原效果，不分配新 reservation，不补造丢失正文，不清 pending |
| receipt 已过期，但受保护无正文提交 marker 仍在 | 仅在当前私有许可与两侧现行授权下完成治理确认；返回不含效果引用/receipt。普通同键协调仍 IDEMPOTENCY_EXPIRED，不延长期限或把键当新键 |
| 控制 confirm 返回，但 COMMIT 还没真正完成 | 本地 Owner 锁继续持有；本地合作撤权/维护与控制维护仍真实等待。未知 COMMIT 只报失败，同原请求/原 reservation 续核，不声称随后 ROLLBACK 撤销已提交确认 |
| 原记录已确认，但控制后来出现另一 pending | 本路径要求当前头仍是原 seq，不把历史 confirmed 记录当当前可用/发布许可；保持后来的 pending，不改写历史 |

对账成功仅返回冻结的：

```json
{"reconciled":true,"contract":"alaxee.committed-reconciliation:0.1","outcome":"COMMITTED_CONFIRMED","authorization_granted":false}
```

没有 effect ID、reservation ID、正文、digest、原始 key 或 correlation；这是内部合成治理结果，**不是 API 0.1 成功、可重发的 receipt、业务执行授权或客户端收到证明**。失败也只有固定码，不透传任意 PG/driver 错误。

## 2. 文件与实际顺序

| 文件 | 职责 |
|---|---|
| [control.sql](control.sql) | 新控制 admission/fence，两表 ENABLE/FORCE RLS；Owner-first gate 包住原 reserve / confirm / matches，撤销 API 对三个旧入口的 EXECUTE；私有条件单调维护与只读原 attempt 检查 |
| [local.sql](local.sql) | 私有 `read_committed_probe`，当前 context → Owner 锁 → 精确 backend+xid8+login+Owner/Actor admission 与 live 本地 fence → 当前 Actor/credential/Grant/key → 原完整提交证明；不调用 PI-1.14/16 的效果函数 |
| [reconciler.mjs](reconciler.mjs) | 严格完整 raw 解码/指纹和可信选项同步捕获 → 本地证明与独立 digest → 同时持本地 Owner 的控制 inspect / exact confirm / COMMIT → 本地读事务 COMMIT；不含 reserve 或 effect 执行调用 |
| [fixtures.mjs](fixtures.mjs) | 同主机两个新 PG，显式普通协调 adapter；管理员为每事务绑定独立 context/admission，并用 SET LOCAL ROLE 模拟私有 reconciler。旧/新 epoch 由可信宿主显式捕获，不由请求 JSON/GUC 发行 |
| [test.mjs](test.mjs) / [runner](../../../scripts/verify_pi118.mjs) / [报告](../../../docs/verification/pi118-validation.json) | 实际连接/锁/结算/最小元数据与受控故障分列；固定发现数、断言/skip 自检、一次性副本破坏对照 |

锁序为 **本地 Owner → 控制 Owner**，与普通协调器最后的配对 gate 相同；原 reserve / effect / confirm 各自先结算，不在持控制 Owner 时回头等本地。只支持 READ COMMITTED / 非 read-only 事务，Owner 等待后才读 live fence/证明。SQL 函数返回仍处于调用方事务中，不代表 COMMIT。

`pi118_reader`、`pi118_gate`、`pi118_inspector`、`pi118_maintenance`、两侧 `pi118_reconciler` 均 nonlogin/no superuser/BYPASSRLS、非表 Owner，固定 search_path。私有 proof reader 没有任何 effect entry EXECUTE 或 effects/keys/bindings INSERT/DELETE/UPDATE；仅 Owner/fence 行锁需要的列 UPDATE 受 WITH CHECK=false 限制。普通 API 无私有 proof/inspection/维护、admission 表、DDL/TRUNCATE 或角色 membership 权限。Owner/Actor RLS 与精确事务绑定同时检查；GUC、旧 xid、另一 backend/login/Actor、缺 context/admission、未来/旧编号都不能自授权。

## 3. 可信边界不能省略

- **控制 PG 仍不能独立验证另一 PG。** `confirm_admitted_probe` 仍接收可信宿主的 digest；受保护 admission 不是远程签名提交证明或 Auth。新 reconciler 实际执行本地只读证明/独立 digest/原控制绑定核对，但特权宿主、connector、管理员、私有维护函数 Owner 与发行过程仍是 TCB，不抵抗恶意宿主直接伪造确认参数。
- 原尝试没有新增生产发行/签名记录来证明“所有历史执行者归属于哪个 epoch”。测试明确构造旧配置 1、分别实际 COMMIT 屏障到 2、新配置 2；不保护任意未实现 gate 的历史 binary。对账函数自身不推进 fence，也不宣称调用一次就完成切代。当前 epoch 也不证明没有更新的独立控制头。
- 两侧 epoch 分别维护，不是 deployment generation、policy_epoch 或业务版本。PI-1.15/16 的 generation=1/连续全历史镜像原样保留；不能只改 head.generation 或删除一个 pending 让槽位空出来。
- 私有对账需要当前 Owner/Actor/credential/原 scope/Grant/用途/目的地/key 检查；已有证明或过期 marker 不绕过这些检查。合作策略写者必须同 Owner 锁；特权旁路写者、真实两侧权限同步、生产 admission/维护身份尚未实现。
- 两个进程在同一主机，不是不同权限/物理/故障/恢复域；双方假历史一起回退的外部当前性/防回退缺口仍在。摘要不是签名、加密、不可回退日志或业务成功证明。

## 4. 实际验证

复用原已存在的开发依赖与 native 文件，无安装、lifecycle 或 package/lock 变更。仓库根命令：

```sh
NODE_DISABLE_COMPILE_CACHE=1 NODE_OPTIONS= node scripts/verify_pi118.mjs --report docs/verification/pi118-validation.json
```

正式 runner 首轮 **退出 0**，UTC **2026-11-18T17:55:35.184Z–18:03:27.588Z**：

- **R01–R39：39/39**；fail/cancel/skip/todo 均 0。开发时先 4/4、扩展 19/19、38/38；之后增加 R39、加强 R34 的实际控制 RLS 与 R36 的直接私有检查，正式 39/39。没有删测、降低断言或虚构失败修复。
- Arena 非 root Linux x64 / Node v22.22.3；两侧 PG 17.11/170011、TCP 空、fsync/synchronous_commit on。17 模块语法，31 具名源/副本、21 manifest、266 依赖 JS/JSON、3 native 前后指纹匹配，自有副本/集群/socket 清理完成。
- **35 单列对照** = 4 实际 Node 空发现/错误计数/失败断言/skip 进程 + 1 重复 literal 库存检查 + 30 实际双 PG 临时源码破坏（23 SQL / 7 JS）。指定 R 反例均实际 ERR_ASSERTION，不用 bootstrap/SQL 语法错误/清理超时充数。计量与正式方法、旧套件或方法内子情况不相加。

| 临时副本破坏 | 实际失败方法数 |
|---|---:|
| 忽略控制 epoch / 接受缺控制 admission | 7 / 3 |
| 同时去策略与查询的 backend / xid / login / Owner+Actor 绑定 | 1 / 2 / 1 / 1 |
| 保留三个旧控制入口 / 去 gate Owner 锁 / 锁前缓存控制 fence | 1 / 1 / 2 |
| 去维护 Owner 锁 / 忽略 expected / 关新控制 RLS / 去单调约束 | 1 / 2 / 2 / 1 |
| 私有本地忽略 epoch / 接受缺 admission / 去 Owner 锁 | 1 / 1 / 3 |
| 去 used-key 镜像 / 效果存在核实 / SQL 结果 digest | 1 / 1 / 1 |
| 去原控制 inspection 完整绑定 | 1 |
| 不实际 confirm / 不实际控制 COMMIT | 11 / 10 |
| 接受 aborted COMMIT 的 ROLLBACK / 去独立 Node digest | 1 / 1 |
| 控制 COMMIT 前提前释放本地 Owner | 4 |
| 自动升级旧控制宿主 / 私有对账宿主两侧 epoch | 2 / 3 |
| confirm / live-head / inspection 漏 admission gate | 1 / 1 / 2 |

R01–R14/R37/R39 检查权限与真实控制竞争/结算；R15–R19 完整绑定、独立当前授权、部分屏障与过期；R20–R23 观察原本地结算及跨控制 COMMIT 的真实持锁；R24–R28 历史头、缺证明/原始输入与同步捕获；R29–R36 故障/投影、实际 COMMIT 错误与 aborted command、最小存储/RLS/私有许可；R38 原控制 inspection 及缺控制历史不补造。

**故障性质：** R29 的 10 个 before/after driver 异常与 R30 的 6 个结果投影是受控边界，不是自然断网。after 发生在实际 PG 结果之后，commit_after 确实提交；确认语句 after 但未 COMMIT 的异常则真实回滚。R31 是实际 deferred COMMIT trigger 错误；R32 是测试故意制造 22012 后 PG 返回 ROLLBACK。R25/R33/R38 的 TRUNCATE 是假元数据损失；R26 明示由合成管理员用 session_replication_role 绕约束制造破损行，验证只读 SQL 自己拒绝，不是普通客户端能力、备份或恢复。都不提供线上操作手册/许可。

白名单副本/子进程环境、0700 自有目录/socket、90 秒/4 MiB 子进程/进程组检查不是 hermetic/OS 沙箱或硬资源治理。具名哈希不覆盖所有文档/整个仓库；266 文件包含未执行的测试/配置，不代表覆盖率、native/供应链或独立安全审计。

## 5. 剩余门禁

本单元不解决已回滚/缺证明/未知 pending 的安全取消、完整 generation 切换/代次连续性、不同目标 failover、独立当前头防整体回退或真实恢复。已提交分支只确认原结果；已确认原结果丢失仍隔离，不能同键重建。下一先只读收敛剩余 pending 与连续历史模型，不靠超时/旧快照 absence 腾槽或改冻结历史。

没有真实 Auth/session、生产私有协调者/issuer、业务 expected_version/完整 no-op、Source/Evidence、删除屏障/用户控制/密钥连续性、真实保留/安全 marker 退役、HTTP/客户端或伙伴体验。用户只确认正文删除后可为去重/防复活/恢复对账保留受保护最小元数据，不含正文/聊天/凭据，不用于召回/画像/模型，安全退役与受控副本/队列对账后清理；不是其他期限、真实数据保存或资源许可。

无真实记忆/私有检查点/用户设备/模型访问、云资源/公共端口/费用、Actions/Ready/合并/部署/同步；不重跑未变旧套件。整个 PI-1 / G03 / G07 / P-03 / R 未验收，M01–M10 未运行；目标仍为账号归属、云端权威、跨设备的同一位陪伴与助手一体伙伴，不是设备文件/Git 记忆同步。

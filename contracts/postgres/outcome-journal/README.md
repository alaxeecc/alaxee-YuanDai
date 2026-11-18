# PI-1.20 — 本地 terminal journal / 原 intent 注册与严格关闭

> **实际 PostgreSQL 组件实验，不是跨库取消或记忆服务。** 仅一个新自有临时合成 PG/Unix socket；请求前安装新版本，不接既有库。前置 [PI-1.19 离线模型](../../governance/outcome-history/README.md)的原子步骤在这里部分映射为真实权限、Owner 锁、可见性与 COMMIT/ROLLBACK；**没有控制数据库、reserve/confirm、清 pending、客户端 cancel 或恢复入口**。旧 PI-1.14–1.19 源/SQL/历史/generation/报告/pins 不改。

## 1. 范围、依赖与回退

只读复核 [P-03.4](../../../docs/architecture/PI_1_3_DATA_PROTECTION.md)、旧 ledger/fence/对账、119 的注册/终态前提及原 Draft/分支后，按用户再次“继续”的持续自主工程指令限定 Act。只完成本地存储前提，不把旧实验或开启连接器追溯扩大为云操作许可。

复用原 `cluster.mjs` / `prepare.mjs`、baseline/context fixture、[PI-1.14 ledger](../idempotency/README.md) 和固定开发依赖，不安装、不改包/lock、不执行 lifecycle。新 [journal.sql](journal.sql) 在全新合成目标中先于请求安装；收回 API 对实际已安装旧 `apply_probe` 的 EXECUTE，baseline propose/revise 也已撤权。**不宣称已为未安装的其他历史入口或任意 unfenced binary 完成 online cutover。**

回退只需停止并按所有权标记删除本次临时集群/socket/副本；没有对现有库做逆向迁移、删真实 pending 或恢复快照。测试失败也先结算阻塞事务，再 DROP 测试触发器，保留原断言；不提供清理他人目录的命令。

## 2. 新存储 profile，而非旧镜像补丁

| 新表 | 约束和可信边界 |
|---|---|
| `profiles` | 每 Owner 固定 history/local/control target、generation=1、一个已配置 key_version；不同 target 标签不证明不同恢复域 |
| `issues` | **合成测试发行者**保护的完整原预留 tuple，普通 API/维护角色均无 INSERT/UPDATE/DELETE；不是控制库或其远程 COMMIT/当前性证明 |
| `admissions` / `fences` | PID+xid8+session login+Owner/Actor 的受保护事务许可；宿主显式捕获 epoch，维护 expected 精确匹配后 +1，无自动升级 |
| `heads` | registered_seq / terminal_seq / tail_digest，连续前缀、最多一个本地 PENDING；不能把 terminal_seq 当 effect_count |
| `journal` | 原 tuple/key/seq/reservation/previous_digest/原 execution_epoch 不变；PENDING→COMMITTED 或 ABORTED_FENCED，仅一次终态转移；终态不删除/覆盖，不复用原 key |

原查找唯一键为 `(Owner, Actor, operation, key_digest)`，**不包含 key_version**；aborted key 留在 journal，虽没有效果或 ledger used-key 行，也不能当新请求。一个 Owner 的三个尝试可以是提交/关闭/提交，seq=3 但只有两个效果（J04）。

**每 Owner 最多 8 尝试、固定 generation=1 只是本次有界实验 profile**，不是生产配额、保留期限或完整代次机制。已到 8 仍可重查旧 terminal，不回绕、删行腾槽或换历史继续。原 typed SQL 元数据由可信发行者提供；不是原 raw decoder/object 验证器的替代，也不改变 API 0.1。

原 fingerprint 来自复用的严格 raw→规范摘要/HMAC fixture，公开固定测试字节不是生产 secret/密钥保管。SQL 只保护已发行的元数据，**不独立验证 raw/HMAC、用户身份或另一目标的预留**。

## 3. 实际事务顺序

1. 测试发行者先 COMMIT 原 issue；API 的 `register_intent(reservation_id)` 只从保护表取原元数据。Owner-first 锁后重读独立 context/Actor/credential、精确 admission 和 live fence，当前 Grant/原 scope 仍须许可；首次注册要求原 execution_epoch=当前 epoch、原 seq/前缀匹配且没有另一 pending。后继 fence 下不能补造缺失旧 intent。
2. 注册必须另行 COMMIT。`registered_xid` 记录本地注册事务；同事务执行被拒绝，ROLLBACK 后没有可用于关闭的原注册。`issued_xid` 同样拒绝把发行者自己的未提交输入当持久发行。xid 只是这个原目标中的 MVCC/自事务保护字段，**不是跨库证书或独立防回退依据**。
3. `apply_registered_probe` 重新取得 Owner，按锁后 live fence/许可和当前授权验证完整历史。已有 terminal 只返回非授权摘要，不执行效果、不延长 receipt、不披露效果引用；PENDING 只有**原 execution_epoch 仍等于当前 epoch**才可执行。新 live permit 不能把旧 intent 升级为新执行（J07）。
4. 真正调用原 ledger 探针后，将效果、used-key、COMMITTED journal、terminal head 放在同一个调用方事务中；摘要由 SQL 重算，并核对原 issue、完整前缀、效果/键/计数镜像。`NEW_TERMINAL_IN_CALLER_TX` 不是 COMMIT；statement/deferred COMMIT 故障全部回滚，先前已提交的注册仍 PENDING。
5. 私有 `advance_fence` 也先取得同一 Owner。旧执行/注册已持锁时，它必须等真正 COMMIT/ROLLBACK/定点终止引发的实际回滚；函数返回不释放事务锁。fence 的返回值也可能被 ROLLBACK。维护先提交后，迟到旧许可在任何效果 INSERT 尝试前拒绝。
6. fence **另行 COMMIT** 后，新的私有维护事务以新受保护许可调用 `close_intent`：要求既存已提交原注册、完整原 issue/连续历史/镜像、Owner 排除仍执行的旧事务，以及 live fence 严格大于原 execution_epoch。条件缺一仍隔离；absence、timeout 或他称 rollback 本身均不够。COMMITTED 只能读回原终态，不能改成 aborted。关闭保留原 tuple/key/seq/execution_epoch，新增 closed_epoch 与 ABORTED_FENCED digest，无效果/效果引用。
7. 关闭事务还须真正 COMMIT。`read_terminal` 在**新的**私有事务重新取得 Owner，验证当前许可/授权和完整原终态；同事务未提交的 terminal_xid 不可当已提交证明。其他连接会等待原执行/关闭的真实结算；原事务 ROLLBACK 后只能看到 PENDING/拒绝。读者持 Owner 至自身 COMMIT/ROLLBACK，不假设锁跨过 COMMIT 自动保留。

`register` 返回本地 disposition，fence 返回本地 epoch；apply/close 摘要只有 disposition、terminal_state、terminal_digest、authorization_granted=false。私有 reader 返回原保护元数据（含效果引用与本地 xid），不是客户端 receipt、签名或业务发布许可。没有 coordinator/HTTP 接线；**本地 terminal 允许后续合成 issue，不等于真实控制 pending 已结算或可腾槽。**

## 4. 权限与审计边界

六表 ENABLE/FORCE RLS。guard/auditor/executor/maintenance 四角色均非登录、非表 Owner、无 superuser/BYPASSRLS/建库/建角色；SECURITY DEFINER 入口固定 search_path，PUBLIC EXECUTE 撤销。API 只获 register/apply 入口，无原表、issuer、binder、私有 proof/close/维护或角色 membership。GUC 不发行身份/许可，旧事务/其他 backend/xid/login/Owner/Actor 不能借用许可。

- guard 只负责 Owner 锁后当前 context/Actor/credential/admission/fence 检查；取锁所需列 UPDATE 的 WITH CHECK=false 不能实际改 principal/fence。
- auditor 仅读本 Owner 的完整 metadata/效果/used-key，核对原保护 issue、连续 seq/前缀、SQL 终态摘要、头及效果/键镜像；不读知识正文、不执行效果。
- executor 可新注册并经唯一私有 ledger 调用形成提交；maintenance 可更新本 Owner/Actor 的关闭终态/头和条件 fence，但**无效果 DML/效果函数 EXECUTE/新 journal 或 issue INSERT**。当前 Grant/原 scope 仍约束私有关闭/证明读取。
- 私有函数 Owner、合成管理员/发行者/binder、宿主和合作策略写者仍在 TCB；不声称已防恶意特权角色。策略变更必须合作取得同 Owner，J25 验证该锁顺序，不证明任意管理员不能绕过。

`alaxee.terminal-outcome-chain:0.1` 与 119 相同：版本标签＋21 个固定顺序业务字段/末尾换行，SHA-256；独立 Node 逐字段重算，J36 对每字段作实际 SQL 对比。不是 JCS request digest、签名、加密、独立当前头或不可回退日志。登记/终态 xid 不进入该业务 framing。J28 故意同时修复篡改后的本地 hash/head/used-key，仍须匹配原保护 issue。

**J35 是限制反例而非恢复通过：** 测试管理员显式重置整个合成 fixture 后，同一原 key/tuple 能再生成另一个效果；旧、新 hash 各自一致。这不是备份/崩溃恢复演练，说明本地权限/hash 不能自认证“权威当前的原目标”。不同失败/恢复/权限域、独立当前头/防整体回退依据、生产发行与身份仍缺，不能启用真实持久化或恢复。

## 5. 实际验证

```sh
NODE_DISABLE_COMPILE_CACHE=1 NODE_OPTIONS= node scripts/verify_pi120.mjs --report docs/verification/pi120-validation.json
```

[测试](test.mjs) / [fixture](fixtures.mjs) / [runner](../../../scripts/verify_pi120.mjs) / [报告](../../../docs/verification/pi120-validation.json)：正式首轮 **exit 0，39/39 实际 PG 方法＋32 单列对照**；fail/cancel/skip/todo 全 0。报告观测 UTC **2026-11-18T19:47:56.052Z–19:52:30.065Z**，Arena 非 root Linux x64、Node v22.22.3、PG17.11/170011、TCP 空、fsync/synchronous_commit on。开发 2/2→36/36，再定向 J01/J37–J39 4/4；正式前加强 J27 的伪摘要＋同假 head、J29 的 orphan key，没有删测/降断言或虚构失败修复。

| 方法 | 实测重点 |
|---|---|
| J01–J09 | 实际角色/撤权、注册与终态独立 COMMIT、严格关闭/原 key 保留、seq≠效果数、缺注册/未提交注册与原 epoch 不升级 |
| J10–J13 | context 与 admission 分离，PID/xid/login/Owner/Actor 隔离，事务复用无继承，等待 Owner 后才读 live fence |
| J14–J23 | 持锁至真正结算、注册/执行/关闭 COMMIT/ROLLBACK、定点 backend 终止、真实 lock timeout、证明等待、statement/deferred COMMIT 故障和明确的丢确认模拟 |
| J24–J31 | 当前 Grant/credential/原 scope、合作策略锁、Owner/Actor/操作命名空间、假 head/digest/原 issue/效果/键/历史损坏拒绝、不可变原字段与私有无效果权限 |
| J32–J39 | 八尝试/epoch 上界、隔离级别/只读/缺 fence、条件维护、整体重置局限、21 字段独立 framing、只持 Owner 尚未读 fence 的维护等待/另一 Owner 独立、BUSY/原 seq/前缀和未提交 issue 拒绝 |

32 = 4 个实际 Node 空发现/错误计数/失败断言/skip 探针＋1 重复 literal 库存检查＋**27 个临时源码破坏**。每个破坏均在自有副本起一个新 PG、完整发现 39 方法、exit 1，指定 J 实际 ERR_ASSERTION；不是语法/bootstrap 失败充数。部分其他失败可为受控 SQL/等待错误，不将其替代指定内容断言。gate＋约束等多层保护需要同时移除的对照在名称/runner 中明确，不冒充单层即可绕过。

| 破坏（按报告顺序） | 失败方法数 | 指定内容断言 |
|---|---:|---|
| 缺 admission / 忽略 live epoch | 3 / 4 | J10 / J07,J34 |
| 漏 backend / xid / login / Owner+Actor | 1 / 2 / 1 / 1 | J11 / J11,J12 / J11 / J11 |
| 保留旧效果入口 / 漏 Owner-first / 锁前缓存 fence | 1 / 5 / 2 | J01 / J37 / J13 |
| 后继 fence 补造注册 / 新许可升级原执行 | 1 / 1 | J05 / J07 |
| 接受未提交注册（gate＋trigger）/ 未提交 issue | 1 / 1 | J06 / J39 |
| 漏严格后继（gate＋CHECK）/ 未提交 terminal 提前出 proof | 2 / 1 | J03 / J03 |
| 漏原 issue 比较 / SQL 摘要重算 / head mirror | 1 / 1 / 1 | J28 / J27 / J27 |
| 漏 used-key metadata / 效果存在＋计数 | 1 / 1 | J29 / J29 |
| framing 漏 request_digest / 漏单调 fence | 7 / 1 | J02,J36 / J31 |
| 关 RLS / 忽略 expected / 自动升级宿主 | 1 / 1 / 3 | J01 / J34 / J07 |
| 私有 reader 漏 Owner/admission / 遗忘 aborted key（gate＋UNIQUE）| 3 / 2 | J21,J25 / J08,J09 |

24 具名输入/副本、21 已锁 manifest、266 依赖 JS/JSON、3 native 与 Node executable 前后指纹相同；13 模块语法检查。保护规格/119 模型只复制哈希，不运行旧 suite。0700 自有目录/socket/副本、环境白名单、每子进程 90 秒/4×1024² 字符/进程组检查与已完成清理，是有限测试防护，**不是 hermetic/OS 沙箱、严格字节/内存/生产全局资源治理或供应链/安全审计**。依赖分发文件可能包含未执行测试/配置，哈希不是覆盖率。报告不哈希全部文档/整个仓库，不重跑未变旧 suites；不同方法/子情况/对照不相加成全协议或产品验收。

## 6. 下一依赖与明确未做

下一先只读收敛**新版本控制侧 terminal history / 精确原终态确认**：原 pending 绑定不可重贴，本地已提交终态需重取 Owner 并持至控制实际 COMMIT/ROLLBACK；与新本地 journal 配对验证，而不是直接修改旧 PI-1.15/16 镜像或把局部关闭当完整跨库取消。缺注册/证明/原目标当前性或未知继续隔离；独立当前性、不同恢复/权限域、完整代次/恢复及真实业务仍是另外门槛。

无真实记忆/私有检查点/对话/用户设备/模型读取、云/资源/费用/公共端口、HTTP/MCP/伙伴页面、真实 Auth/业务/来源/Evidence/密钥连续性/保留删除/备份、Actions/Ready/合并/部署/同步。整个 PI-1/G03/G07/P-03/R 未验收，M01–M10 未运行。受保护最小 marker 的既有产品选择不批准其他期限/真实数据持久化；目标仍是账号归属、云端权威、跨设备的同一位陪伴与助手一体伙伴，不是 Git 记忆同步。

# PI-1.19 — 独立终态历史契约 / 有界离线模型

> **这是新的内部设计/可执行模型，不是 PostgreSQL 取消实现。** `alaxee.terminal-outcome-model:0.1` 只在内存中运行；本轮实际 PG 方法 **0**、数据库/网络操作 **0**。前置 [PI-1.15](../../postgres/governance/README.md)、[PI-1.16](../../postgres/coordination/README.md)、[PI-1.17](../../postgres/fencing/README.md)、[PI-1.18](../../postgres/reconciliation/README.md) 的源、SQL、报告、pins、固定 generation/历史均不改，不迁移既有目标，不给真实 pending 腾槽。

## 1. 为什么不能直接删除旧 pending

PI-1.15 `attempts.state` 仅 pending/confirmed，完整镜像要求 `count(attempts)=last_seq`、confirmed 数等于 confirmed_seq；PI-1.16 另要求 `count(effect bindings)=last_seq`。如果直接删除一个 pending、跳过其 seq 或只把旧 head 改到下一代，既破坏历史连续性，也可能遗忘已用 key。相应反例与已提交对账已经有前置证据，本模型不倒改旧约束以假装兼容。

本单元把 **attempt_seq（所有预留尝试）** 与 **effect_count（仅 COMMITTED）** 分开：

| 尝试 | 本地终态 | 控制终态 | 是否有效果 | 后续行为 |
|---|---|---|---|---|
| seq=1 | COMMITTED | COMMITTED | 有 | 原 key 仍绑定原提交 |
| seq=2 | ABORTED_FENCED | ABORTED_FENCED | 无，effect_id/version 均 null | 占用原序号并保留原 key，不作为新请求 |
| seq=3 | COMMITTED | COMMITTED | 有 | 连续 seq=3，effect_count=2；不是虚构第三个效果 |

这是 O04 的实际模型路径。控制仍最多一个未结算预留；本地形成终态后，**控制尚未 COMMIT 时仍 PENDING**，另一 key BUSY。同原请求/预留续核，不自动换 key。终态 marker 不是取消了某个知识对象，也不是 API 成功或客户端已收确认。

## 2. 独立版本的数据约束

[model.mjs](model.mjs) 是可执行的内部 profile 与状态机；[fixtures.mjs](fixtures.mjs) 是公开合成标签/独立逐字段 framing 参考；[test.mjs](test.mjs) 是离线反例。它们不导入旧协调器、不接 Memory API、不执行 SQL，也不改变 API 0.1 的机器契约。

- 一个实例固定一个 Owner、history_id、local_target_id、control_target_id、generation 与初始两侧 epoch。目标 ID 不相同只表示逻辑命名不同，**不证明不同故障/恢复/权限域**。没有 generation switch、restore/import 或发布方法。
- 原查找唯一键仍为 `(Owner, Actor, operation, key_digest)`；key_version 不进入唯一键。完整元数据包含 fingerprint_contract/api_version/key_version/request_digest/scope_id；同键异 request_digest 冲突，同标签重贴、scope 或原绑定不符拒绝。原 reservation_id、attempt_seq、previous_digest、目标/历史/generation 和**原 execution_epoch**不可替换或自动升级。
- 模型只验证这些摘要的形状与绑定，**不计算/验证原 raw 的规范指纹、HMAC 或授权**。fixture 的 key/request digest 是明确标注的合成 SHA-256 标签，不是 HMAC/业务证明。PI-1.13 的完整 raw/canonical/HMAC 规则保持不变，不能以本模型代替它或证明安全轮换。
- 控制头：`reserved_seq`、`settled_seq`、`tail_digest`；本地头：`terminal_seq`、`tail_digest`。每个 seq 永不重用；全部终态形成连续前缀，最多一个尾部 PENDING；key、reservation、非空 effect ID 不重复。两侧相同 seq 的原元数据和终态必须精确一致。
- 所有行有上述原元数据及 `state/effect_id/effect_version/closed_epoch/terminal_digest`。PENDING 的后四项必须 null；COMMITTED 有 UUID effect_id/version=1、closed_epoch=null；ABORTED_FENCED 无效果/引用、closed_epoch 严格大于原 execution_epoch。
- `alaxee.terminal-outcome-chain:0.1` 使用固定类型、ASCII、逐字段换行和末尾换行的 SHA-256 framing，绑定全部原字段、previous_digest、终态、效果或关闭 epoch。它**不是 JCS request digest、签名、加密、不可回退日志或当前性锚点**。独立 fixture 逐字段重算仅是本地参考，不是第三方 conformance/密码学审计。
- 精确自有 data-property 对象，无额外字段/getter/symbol/prototype decoration；数字是非负/正安全整数且拒绝 -0，UUID/摘要/操作/版本受限。输入 scalar 同步捕获、输出深冻结；拒绝正文、receipt、request_id、deadline 等额外字段。不是 raw JSON decoder、代理对象隔离或生产输入资源沙箱。
- **每实例最多 8 个尝试**仅为这个有界模型的范围，不是生产配额/保留窗口。达到边界仍可查原 key，但不能回绕、丢旧行后继续或把键变新。epoch 到 Number.MAX_SAFE_INTEGER 拒绝推进；两侧条件 +1 分别执行，不冒充原子 deployment generation 切换。

## 3. 抽象步骤与必须实现、但本轮没有实现的前提

模型把以下每个动作当作一个同步原子步骤；字面 COMMIT/ROLLBACK、Owner 句柄与 WAIT 都是**抽象状态**，没有实际事务、锁等待或磁盘持久化：

1. `reserve` 代表控制预留 COMMIT，固定原目标/历史/generation、key/fingerprint、seq/reservation/前缀和宿主捕获的 execution_epoch。只检查本侧 live control epoch；不能声称控制端独立核实 peer epoch。
2. `register` 代表原执行前，在**权威当前的原目标**保护下先持久记录原 intent；只能在匹配原 execution_epoch 的本地许可下首次建立。已经切换后不补造缺失 intent；既存行重读也不重新颁发执行权。
3. `beginExecution` 占用模型本地 Owner，必须当前本地 epoch 同时等于原 execution_epoch，intent 仍 PENDING；之后才增加**模型** effect_attempts。`finishExecution(COMMIT)` 形成 COMMITTED 终态；ROLLBACK 只回到未结算 intent，不发终止证明、不清控制 pending。维护在 Owner 占用时返回 WAIT，必须在结算后重新调用；不是函数返回就结算。
4. `closeLocal` **不接受 bare absence/超时/他人声称 rollback**。只有既存原 intent、排除仍在执行的原事务、严格后继 live fence、完整原前缀及无既存提交终态等前提满足，才抽象形成 ABORTED_FENCED 本地终态 COMMIT。已 COMMITTED 只能对账，不能改成 aborted。真实实现仍须证明当前性、受保护注册/发行、所有旧入口服从锁与 fence、实际 COMMIT/ROLLBACK、effects/used-key/提交证明的一致性；这里没有生产证书签发或可调用的数据库取消路径。
5. 关闭终态 COMMIT 是单独一步，不能假设同一 SQL 行锁跨过 COMMIT 自动保留。其后 `beginReconciliation` 重新取得**模型**本地 Owner，读取已有完整终态，只产生本实例 WeakMap 识别的模型句柄；不执行效果/新预留。再 `beginConfirmation`→`finishConfirmation(COMMIT/ROLLBACK)` 模拟精确控制确认。Owner 保持至控制事务结算，不能提前 end；控制 COMMIT 后重试同一原证明幂等，ROLLBACK/丢确认仍保留本地终态和原 pending。
6. `observe(TIMEOUT/ABSENT_SNAPSHOT/ROLLBACK_REPORTED/DELIVERY_UNKNOWN)` 均只返回 NO_SETTLEMENT_EVIDENCE，不改历史。当前头后面还有 pending 时，旧 terminal proof 不得越过它确认。

**不能省略的可信边界：** 模型拥有同进程两侧全部状态与句柄，假设 original/current target 的连续性、原子动作与合作锁已经成立；这不是跨库证明或模型对现实的观察。admission 只是可构造的合成字段，没有 JWT、backend/xid/login、credential_epoch、当前 Grant/用途/目的地/范围授权或生产 issuer 核验。fixture `current()` 只用于显式合成的新尝试/私有治理上下文；原 execution 始终保留独立捕获的旧 permit，不是允许老宿主自行升级。WeakMap 只防模型句柄误用/移植，不证明真实身份、远程 COMMIT 或防特权伪造。未来数据库适配必须重新实证这些前提，不能照搬对象相等和 UUID 标签当安全机制。

## 4. 结构一致不等于可以恢复或发布

`auditOutcomeHistory(snapshot)` 无 IO，只检查 profile、连续前缀、逐行摘要/唯一键、头与两侧原绑定/终态，返回 model_alignment=ALIGNED/PENDING 或固定 MODEL_* 错误；**所有结果均 currentness_proven=false、authorization_granted=false**。没有任何接入既有发布 gate 的代码。

O22 实际给它两份相同的旧 genesis/旧前缀，结构与 hash 可以完全有效，ALIGNED 仍不证明没有更新的头。O24 甚至将两侧 history_id 一起重贴并完整重算 hash，也不能自认证。单侧缺已提交结果/不符绑定则失败；双方同时整体回退依旧需要**不同恢复/权限/故障域、受保护发行与独立当前头/防回退依据**。这些外部设施/资源/成本未选定或创建，绝不因模型通过而开启恢复。

marker 最小字段仍可能是个人元数据；真实使用时仅可为去重、防复活、治理对账，不能用于记忆召回/画像/模型。保留/安全退役需相应身份永久退役、旧身份不可认证和受控副本/队列/治理对账等条件。这里没有真实个人元数据保存、保留期限、清理 API 或全新 retention 批准；没有重新发/延长 receipt 或效果引用的客户端路径。

## 5. 实际验证与计量

根目录命令：

```sh
NODE_DISABLE_COMPILE_CACHE=1 NODE_OPTIONS= node scripts/verify_pi119.mjs --report docs/verification/pi119-validation.json
```

[runner](../../../scripts/verify_pi119.mjs) / [机器报告](../../../docs/verification/pi119-validation.json)：正式首轮 **exit 0，30/30 离线方法＋25 单列对照**；fail/cancel/skip/todo 全 0。报告观测 UTC **2026-11-18T18:56:09.341Z–18:59:45.860Z**，Arena 非 root Linux x64/Node v22.22.3，零安装/外部依赖/lifecycle；实际 PG 方法 0。开发先 30/30；复审再加强 O07“不得替换仍持 Owner 的 execution”，正式验证通过，无删测/放宽断言或虚构失败修复。

O29 的**限定集合**为 `(24 个 start/finish/advance/close 排列 × 2 个 execution 决定 × 2 个 control 决定)² = 9,216` 条调度，最多两次不同 key 的尝试、local epoch 1..3；它穷尽这一明确定义的笛卡尔积，**没有穷尽协议/多实例/多线程/故障/所有 interleaving 或无限状态**。每条拒绝动作均核对历史和效果计数不变，每步检查结构/计数/非授权不变量。

| 实测项 | 数量与含义 |
|---|---|
| schedules | 9,216；有重复最终状态，不是唯一状态数/真实请求数 |
| attempts_registered | 11,616；第二次尝试有 6,816 条调度被原 pending 阻断，并非每条都执行两次 |
| accepted / rejected steps | 25,410 / 21,054；accepted 含 3,872 个抽象 WAIT，不等于提交数 |
| 最终 ALIGNED / PENDING | 625 / 8,591；均不授权、不证明当前性，不是成功率/可用性指标 |

25 单列对照 = 4 实际 Node 空发现/错误计数/失败断言/skip 子进程 + 1 重复 literal 库存 + **20 实际临时模型源码破坏**。每个破坏副本都调用完整 30 方法，指定 O 实际 ERR_ASSERTION；不是语法/bootstrap 错误充数。O29 遇首反例可停，不宣称每个破坏副本完成 9,216 条；after 仅报告缺失枚举、不用额外 hook 失败掩盖实际断言。

| 临时模型破坏 | 失败方法数 | 指定内容断言 |
|---|---:|---|
| 终态 seq 错绑 effect_count | 15 | O03 |
| observation 直接清 control pending | 3 | O05/O17 |
| 缺严格后继 fence / 补造缺失 registered intent | 2 / 2 | O06 / O05/O30 |
| 漏 live side epoch / 自动升级原执行 epoch | 3 / 1 | O09 / O09 |
| 遗忘 terminal key / 漏原 reservation 绑定 | 4 / 1 | O16 / O10 |
| 允许另一 pending / 漏本地 Owner 排他 | 6 / 1 | O05/O17 / O07 |
| 旧 Owner 尚持有就推进 / 控制 COMMIT 前释放本地 | 5 / 1 | O07/O14 / O14 |
| 假 control COMMIT / 把 control ROLLBACK 当 COMMIT | 22 / 2 | O02/O03 / O14/O17 |
| 旧终态越过新 pending 确认 | 1 | O23 |
| 漏连续 seq / key 唯一性 / 双侧原证明绑定 | 1 / 1 / 1 | O20 / O20 / O24 |
| 漏 request_digest 链绑定 / 将 alignment 当当前性及授权 | 2 / 18 | O21 / O22 |

10 具名输入/副本前后相同：4 新 Node 模块语法；6 既有规范/SQL **只哈希/复制，不执行**。Node 可执行文件另有前后 SHA-256；不代表其可信分发/供应链审计。自有 0700 副本/环境白名单、每子进程 90 秒/4×1024² 字符捕获检查/进程组检查并清理，不是 hermetic/OS 沙箱、严格字节/内存或生产硬资源治理。报告哈希不覆盖全部文档/整个仓库，不提供覆盖率、独立安全审计或全 PI 验收；不重跑未变化的旧 suites。

## 6. 下一依赖与未做

下一只选择把本模型的**新版本 terminal journal / 原 intent 注册与严格关闭前提**映射到新自有临时合成 PG，验证实际权限、Owner 锁顺序、执行入口撤权、COMMIT/ROLLBACK、丢确认/损坏证明及不可复用原 key；不直接改旧 PI-1.15/16 镜像，不在现有库在线迁移，不提前宣称跨库取消/安全恢复。独立当前性/不同恢复域/生产身份发行仍是另外的必要门槛，不可用双方旧 hash chain 自证。

本轮没有 SQL/数据库操作、服务或端口、真实 Auth/业务 expected_version/完整 no-op/Source/Evidence/用户控制/密钥轮换/备份/删除与退役实现、HTTP/MCP/伙伴体验，也没有真实记忆/私有检查点/用户设备/模型/云/费用/资源/Actions/Ready/合并/部署/同步。整个 PI-1/G03/G07/P-03/R 未通过，M01–M10 未运行。目标保持账号归属、云端权威、跨设备的同一位陪伴与助手一体伙伴，Git 仅发布公开代码/合成证据，不是运行时记忆。

# PI-1.15 — 持久 pending / 控制头的存储前置

> **一个实际 PostgreSQL 控制存储组件，不是独立恢复域、完整协调器或 Memory API 写入口。**
> 仅新自有临时合成 PG / Unix socket，无真实记忆/聊天、现有 DB、云/模型、公共端口或用户设备访问。“持久 pending”指本实验事务已 COMMIT、跨连接仍存在；没有断电/PG 重启/WAL 恢复证明。
> 依据：[P-02/03/04 保护规格](../../../docs/architecture/PI_1_3_DATA_PROTECTION.md)、[存储与锁](../../../docs/architecture/PI_1_2_STORAGE_SECURITY.md)、[API 0.1](../../memory-api/README.md)。复用未改的 [PI-1.13 指纹](../../memory-api/idempotency/README.md)、[PI-1.14 合成底座/当前 Grant predicate](../idempotency/README.md)；当前工作与权限见 [PROJECT_STATE](../../../PROJECT_STATE.md)。

## 1. 已有行为与明确禁止的外推

| 操作/条件 | 真实执行结果 | 不代表什么 |
|---|---|---|
| 已绑定的假 Owner/Actor/当前 Grant，第一次 reserve | 一个 `pending` attempt、随机 reservation ID、control_seq=1；Owner 头 last_seq=1 / confirmed_seq=0，事务一起 COMMIT | 不是知识写入或本地业务事务已经执行 |
| 同键、同完整 request_digest 重试 | 原 reservation / 原 seq，`PENDING_LOCAL`；不再消耗序号 | 不是重执行，也不代表已经确认 |
| 同键、不同 request_digest | `IDEMPOTENCY_CONFLICT`，元数据字段为 null | 不返回原预留引用、不换键或覆盖旧尝试 |
| 同 Owner 另一个键/Actor/operation，已有 pending | `BUSY`、无引用；一个 Owner 最多一个持久未决 | 不存在超时后偷偷腾槽、跳过未决序号或把 Actor 隔离误作可并行绕开 Owner fence |
| 精确匹配确认 | 同一事务把该 attempt 改为 confirmed、保存传入 digest、推进 confirmed_seq/头摘要；重复相同确认稳定 | **确认 digest 是可信调用方参数，不是本地提交证明或跨存储确认** |
| `matches_head` | 只有给定 generation/seq/digest 与**当前这份 PG** 头一致且 last_seq=confirmed_seq 才 true；未决或旧头 false | true 不是 Grant、长期发布许可、签名凭据或独立恢复域的当前性证明 |
| 已有旧 confirmed 结果，随后又有新 pending | 原 Actor 当前仍有权限时可查到旧最小确认元数据，但 live-head 检查 false | 旧 `CONFIRMED_LOCAL` 不能当新发布许可；历史查询和发布 gate 不同 |
| rollback / 语句故障 / 确认提交前定点终止 backend | 未提交预留不消耗 seq；未提交确认不清除更早已 COMMIT 的 pending；等待连接实际复读 | 不冒充 PG 整机崩溃/恢复或真实外部响应丢失演练 |

**没有自动清 pending、取消、切代、恢复、压缩或 DELETE API。** 当前调用方不能确认时，pending 保持受保护；不是把“不可用”伪装成已回滚。这里只覆盖既定 P-03 的存储依赖，P-03 整体仍未通过。

## 2. 两个特意执行的缺口反例

- **C40：无本地效果也可确认。** 任意形状合法的 64 位 hex 作为 caller commit_digest，就能把已预留记录确认并匹配当前头；PI-1.14 effects 和知识/epoch 均没变。这证明尚无本地结果核实、可信协调者或独立提交协议，不能开放业务写入。
- **C41：整个控制历史一起丢失时，组件不能自证最新。** 测试管理员仅在这个 disposable 假库清空两张新控制表、重建原假 genesis。旧已确认 seq/digest 不再匹配，但同样旧的 genesis 又能匹配，同 key 又可预留。它明确演示**缺少外部恢复锚点/独立已用键保护**；这是受控逻辑状态丢失，不是真实快照还原，不是安全恢复通过，更不是允许生产这样清理。旧 head 签名或 hash chain 本身同样不能证明不存在更新的头。

因此，本组件与未来数据面必须置于经批准的不同恢复/权限边界，通过真正的预留→本地提交→独立确认→当前性对账与发布协议连接；独立控制本身的回滚/丢失还须由可验证的恢复依据处理。不能将同一个临时 PG 的这两张表叫成“已实现独立治理”。

## 3. 存储与约束

[`control.sql`](control.sql)只用于新建合成集群，依赖未改的 PI-1.4 与 PI-1.14 overlay，不是生产 migration。旧内容写函数及旧效果 probe 只在这个新 overlay 撤销 API EXECUTE，不改变旧实验源或报告。

| 表 | 最小字段与防线 |
|---|---|
| `pi115_core.heads` | Owner PK/FK、显式 generation、last_seq、confirmed_seq、confirmed_digest。seq 为安全整数，0≤confirmed≤last、last−confirmed 为 0/1；空头使用显式全零 digest，无默认秘密/代次/期限 |
| `pi115_core.attempts` | Owner/Actor/operation/HMAC(key) PK，契约/API/key_version/request_digest、原 scope、generation/control_seq/reservation UUID、pending/confirmed 与最小 commit_digest；Owner/seq、Owner/reservation 唯一、Actor/scope 复合 FK、单一已知 key_version FK |
| `one_pending_per_owner` | **按 Owner、仅 state=pending 的实际 UNIQUE partial index**，不是只靠应用层先查再插 |

两张表 ENABLE + FORCE RLS。普通 API 登录只有三个 entry 的 EXECUTE，没有表读写/DDL/TRUNCATE、私有函数、执行者 membership 或旧效果入口。`pi115_executor` 是非登录/非表 Owner/非 superuser/无 BYPASSRLS 的受限角色，attempt 独立按 Owner **和 Actor** 可见；Owner 头仅供内部固定函数/检查使用，不是客户端自由查询接口。

私有非登录 `pi115_checker` 仅能读**本 Owner**的无正文控制元数据来验证跨 Actor 的 Owner-wide 单 pending/连续序号，不读知识正文、不提供客户端查询。actual API 不能成为这个角色。两个 deferred constraint trigger 在 COMMIT/SET CONSTRAINTS 时检查：记录数/最大 seq、confirmed 数、唯一末尾 pending、固定代次与头一致、最新确认摘要一致。不能只改头跳序号、丢 attempt、改其中一侧代次或让摘要分叉。

这份固定代次原型用全量合成历史检查连续性，约束检查扫描相应 Owner 的 attempts，未做大历史量性能/压缩；**不是生产保留或吞吐方案**。没有普通 API 的头初始化、清理或改 generation 权限。保留最小 ID/digest 的已批准用途仅为去重/防复活/恢复对账，不用于召回/画像/模型，不扩张到真实保存、其他期限或资源许可。

## 4. 三个入口及事务责任

- `reserve_probe(owner,actor,operation,fingerprint_contract,api_version,key_version,key_digest,request_digest,scope,generation)` → disposition/generation/control_seq/reservation_id/commit_digest。
- `confirm_probe(同一 tuple, expected_seq, reservation_id, commit_digest)` → 相同最小结果。无预留、错 ID/seq/原 scope/请求/代次不能确认；已经确认的不同 digest 报固定 `PI115_INTEGRITY_ERROR`。
- `matches_head(owner,actor,operation,scope,generation,expected_seq,expected_digest)` → boolean。false 只表示不匹配或有未决/无头，未来受控调用方必须停止发布；认证/Grant 不明仍是 SQL 拒绝，不能把错误当 true。

入口先检查独立 fixture context、READ COMMITTED/非 read-only、参数和当前 Owner/Actor/epoch，按 **Owner principals → control head → attempt** 加锁，再复用锁后时钟的完整 Grant predicate。确认/重试/头检查均不能借旧权限或另一个 scope；合作策略写者同样拿 Owner 锁，C42 实际观察阻塞后先提交撤销、预留拒绝。不是任意管理员/不合作写者的原子隔离证明。

只支持 `knowledge.propose/revise` 标签和 engineering/fact/standard 假 Grant；不执行同名业务。control_seq **不是 API policy_version 或知识版本**，新序号不更改知识/epoch。代次只精确匹配已选固定值，不存在受控切换/旧执行者 fencing，不能把标签检查称迟到提交防护。

[`fixtures.mjs`](fixtures.mjs)以完整 raw 合成请求经过原严格 decoder/validator/PI-1.13，再给 SQL 参数；DB 不验 HMAC/原始字节或确认摘要真实性。测试管理员的 backend+xid+login binding 不是真实 Auth/session/生产上下文注入器。入口结果在调用方事务内产生，仍须实际 COMMIT；`matches_head=true` 也不跨事务/进程/最终发送自动保持。原 PG 错误 detail 可带 ID/digest，没有 wire formatter，禁止直接发客户端或落正文日志。

## 5. 实际验证

先确认 `node` 可用、审阅 runner，再在仓库根目录运行：

```sh
NODE_DISABLE_COMPILE_CACHE=1 NODE_OPTIONS= node scripts/verify_pi115.mjs --report docs/verification/pi115-validation.json
```

[正式报告](../../../docs/verification/pi115-validation.json)：退出 **0**，runner UTC **2026-11-18T05:48:36.863Z–05:49:44.899Z**。Arena 非 root Linux x64 / Node v22.22.3，实际 PG 17.11/170011、TCP 空、fsync/synchronous_commit on。**C01–C42 42/42**、fail/cancel/skip/todo 全 0。初次 40/40 通过；复审修正过广的假管理员 UPDATE 范围在首次运行前完成，之后增加 C41 整体状态丢失反例/C42 合作策略锁，正式 runner 覆盖全部；未虚构红→绿或删除测试。

| 方法 | 关键证据 |
|---|---|
| C01–C04 | 真引擎/角色/FORCE RLS/partial unique、真实 API 拒绝直表/旧入口/角色、GUC 不建权、精确 genesis 比对 |
| C05–C10 | durable pending、同键关联原尝试/异请求冲突、Owner 内其他键/Actor BUSY、不同 Owner 独立 slot |
| C11–C18 | 精确确认/重复稳定/冲突 digest、错绑定拒绝、单调序号、旧确认不作当前许可、实际短等待不清 pending |
| C19–C24 | 当前 Actor/epoch/Owner/Grant/用途/目的地/原 scope；Actor/operation 命名空间不借元数据 |
| C25–C32 | 实际多连接锁竞争、rollback、不重复确认、语句故障、定点终止确认 backend 后更早 pending 仍在 |
| C33–C38 | 独立非 Owner 执行者 RLS、真实唯一/状态/FK、deferred 头/序号/摘要镜像与 COMMIT 拒绝、参数/固定代次/隔离门禁 |
| C39–C42 | 无正文/raw key/correlation/知识效果；无本地提交证明、无全控制库回滚自证的**缺口实证**；合作撤权锁顺序 |

**17 对照单列，不加到 42：**4 个真实 Node 空发现/错误计数/故意断言失败/skip 探针，1 个重复 literal 库存检查，12 个仅 disposable SQL 副本的破坏；每个实际新 PG/完整发现 42 方法、无 skip/cancel/todo，指定方法实际 `ERR_ASSERTION`，不拿启动 SQL 失败充数。

| 临时破坏 | 失败方法数 | 必须实际断言失败 |
|---|---:|---|
| live-head 忽略 pending | 9 | C05/C17/C18 |
| 忽略头 digest / generation | 各 1 | C04 |
| 忽略预留 request_digest 冲突 | 1 | C07 |
| pending 错标 confirmed | 5 | C06 |
| 漏确认原预留绑定 | 2 | C14/C23 |
| 忽略已确认 digest 冲突 | 2 | C13/C29 |
| 漏序号镜像 / 确认摘要镜像 | 各 1 | C35 / C36 |
| 关闭新表 RLS | 2 | C33（实际引用可见性，不只 catalog） |
| 漏现行 Grant / Owner-first 策略锁 | 3 / 1 | C20/C21 / C42 |

12 模块语法、22 输入/副本、21 已装 manifest、266 依赖 JS/JSON 分发文件与 3 native 指纹前后相同；owned 临时集群/副本已清理。沿用原 PG/pg/Ajv/formats pins，无安装、package/lock 或旧源/SQL/报告变化，不重跑未变旧 suites。266 文件含未执行配置/测试，哈希不是覆盖率或完整 native/供应链审计；白名单副本/环境、0700 自有目录/socket、90 秒/4 MiB 子进程和进程组检查不是 hermetic/OS 沙箱或生产资源治理，强制关闭 sandbox/SIGKILL 不受清理保证。

## 6. 下一依赖与权限

仍需把数据面与控制面真正组合：预留之前的当前认证/授权、本地事务验证预留与代次并保存绑定结果、独立确认可信提交结果、重试/失联/未知结果与发布时对账；以及受控代次切换/旧执行者 fencing 后才可解决 pending。之后才能安全研究取消/恢复，不以 timeout 或旧快照“查无行”自清 pending。

真实独立恢复/权限域、当前头不可回退依据、密钥保管/连续性、实际保留/压缩/退役、加密/备份/恢复和运行资源仍未验证/批准。也没有真实身份/session、来源/Evidence/删除屏障、业务 expected_version/完整 no-op/用户控制/写入、HTTP/客户端集成或伙伴体验。整个 PI-1/P-03/G03/R 未通过，M01–M10 未运行；源码交付不等于部署、同步或后台开发承诺。

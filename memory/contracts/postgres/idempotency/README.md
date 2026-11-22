# PI-1.14 — 已用键 / 最小回执的本地事务前置

> **实际 PostgreSQL 事务探针，不是 Memory API 写入服务、生产 migration 或独立治理。**
> 仅运行于新建、自有、一次性合成集群与 Unix socket。没有真实记忆/聊天、现有数据库、云资源、公共端口、模型或用户设备访问。
> 依据：[API 0.1 幂等语义](../../memory-api/README.md#4-版本no-op-与幂等)、[存储/锁/已用键设计](../../../docs/architecture/PI_1_2_STORAGE_SECURITY.md)、[独立保护与恢复规格](../../../docs/architecture/PI_1_3_DATA_PROTECTION.md)。前置 [PI-1.13 指纹](../../memory-api/idempotency/README.md)不改；当前状态见 [PROJECT_STATE](../../../PROJECT_STATE.md)。

## 1. 这一单元具体做到了什么

| 输入/动作 | 实际可观察结果 | 不能据此推导 |
|---|---|---|
| 已绑定的合成 Owner/Actor，有当前匹配 Grant，新键 | 在同一调用方事务内插入一个无正文的 `effects` 探针和一个 `used_keys`，返回 `NEW_LOCAL` + 随机 effect ID / version=1 | 不是创建/修订知识，未核任何业务 expected_version，也不是已经 COMMIT 或可对外发布 |
| 同 Owner/Actor/operation/key_digest、同 request_digest 重试 | 当前权限再核后，返回 `SAME_LOCAL` 和原最小引用；不插第二效果、不改原期限 | `SAME_LOCAL` 也可能出现在尚未提交的同一事务，不是独立已提交证明 |
| 同键、不同 request_digest | `IDEMPOTENCY_CONFLICT`，ID/version 均 null，效果与键不变 | 不替用户换键、不 last-write-wins、不返回旧正文或当前知识版本 |
| 同请求的 receipt_deadline 已过 | `IDEMPOTENCY_EXPIRED`，引用为 null；已用键仍在，即使提供新期限也不重新执行 | 不代表已清除最小引用/marker，也无自动定时器或真实保留窗口 |
| 两个实际连接争同键 | 后者在真实 PG 锁上等待；首个提交后复读同一结果/冲突，首个回滚后后者可首次执行 | 不是串行 mock；仍无性能/吞吐、全局公平、分布式或生产多进程证明 |
| 函数返回后、COMMIT 失败 | 实际 deferred trigger 导致 COMMIT 报错，效果与键一起不提交 | 不能把函数返回当最终成功或收到回执 |
| 提交前连接关闭 / 定点终止 blocker backend | 未提交效果/键回滚，等待者才继续并产生自己的结果 | 不是整台 PG 崩溃/断电/WAL 恢复或 COMMIT 响应丢失演练 |
| Actor/Owner/Grant 变化或 scope/purpose/destination 不匹配 | 首次与重试均先拒绝，不因旧 key 取得引用/冲突/过期信息 | 此处是管理员绑定的假上下文，不是 JWT、真实 session 或删除屏障实现 |

**局部事务原子性不是完整可靠写入。** 本单元只减少 G03 的一个依赖缺口；整个 PI-1/G03/R 门禁未通过，原 HTTP 仍只开放 get/search，另外九操作与旧九工具不动。候选/审核/历史/删除等业务入口没有接到这份 SQL。

## 2. 文件与信任边界

- [`ledger.sql`](ledger.sql)：仅叠加在新的 [PI-1.4 合成底座](../README.md)上；创建三张探针表、一个非登录执行者、RLS/约束/静态受控函数。在**这个新 overlay** 撤销 API 对旧实验 propose/revise 的 EXECUTE；不修改旧 SQL 或旧实验结果。
- [`fixtures.mjs`](fixtures.mjs)：完整 raw 合成请求经过未改的严格 decoder/API validator 与 PI-1.13；指纹再以参数传给 SQL。仅测试管理员能绑定 backend PID + transaction ID + session login，不能从自报 GUC 建权。
- [`test.mjs`](test.mjs)：L01–L44，实际 `pi14_api` 登录/多连接；约束试错用管理员，独立 RLS 检查 `SET LOCAL ROLE pi114_executor`。管理员本身可越权读取/破坏假库，是 TCB，不是假装不可见的攻击者。
- [`verify_pi114.mjs`](../../../scripts/verify_pi114.mjs) / [机器报告](../../../docs/verification/pi114-validation.json)：20 明确公开输入的副本、白名单环境、实际数据库套件及单列反向对照。没有安装依赖或执行 vendor lifecycle/wrapper/download。

SQL **不接原始 JSON，也不验 HMAC**。Owner/Actor 必须匹配独立 fixture binding，但已成形的 digest、scope 解析、密钥选择及其与原请求的对应关系仍属于可信宿主责任。L44 特意用任意合法 hex 摘要和不存在的 revise 目标取得一个探针，知识数据不变：这是未实现边界的实证，不是鉴权或 expected_version 测试通过。

## 3. 最小存储、锁与权限

### 存储

| 表 | 保存内容与约束 |
|---|---|
| `pi114_core.key_policy` | 必须由 fixture 显式选择的一个 key_version；singleton PK/格式/unique，UPDATE/DELETE trigger 拒绝；SQL 无默认版本或默认 secret |
| `pi114_core.effects` | Owner/Actor/operation/scope、随机 effect ID 与固定探针 version=1；复合 Actor/scope FK，无 title/payload/来源或请求内容 |
| `pi114_core.used_keys` | PK **`(owner_id,actor_id,operation,key_digest)`**；fingerprint_contract/API/key_version、request_digest、原 scope、效果 ID/version 与显式 receipt_deadline；完整复合 FK 必须指向同 Owner/Actor/operation/scope/ID/version 的效果 |

只支持探针动作 `knowledge.propose` / `knowledge.revise`，仅匹配 engineering/fact/standard 的现行 Grant。名称借用既有契约，不执行真实对应操作；version=1 是效果探针版本，不是知识 version。used_keys 中没有 raw key、request_id、请求/响应正文、凭据或可运行任务。没有 outbox/审计业务服务。

### 顺序与事务

1. 仅接受 READ COMMITTED 且非 read-only 的事务；核对明确元数据形状/支持版本。
2. 从独立 fixture 绑定读取 Owner/Actor，匹配参数；取得该 Owner principals 的 `FOR UPDATE` 锁，重读当前 Owner/Actor/credential_epoch。
3. 先核当前完整 Grant/scope/注册/purpose/destination，再核所选 key_version，然后按完整唯一 tuple `SELECT ... FOR UPDATE` 已用键。
4. 有键：原 scope 也必须仍许可且与本次 scope 相同；契约/key_version 一致，比较 request_digest，再判原 deadline；不同摘要即使过期也先报冲突。重试传入的 deadline 不覆盖原值。
5. 无键：显式有限 deadline 必须在当前时间以后，效果和键一起 INSERT；调用方负责实际 COMMIT/ROLLBACK。PG 内部异常不转成假成功。

Owner 内连**不同键**也串行，测试观察真实 blocker PID；不同 Owner 可在首个事务尚打开时独立提交。这是保守、易审查的锁粒度，不承诺高并发。竞争可受本实验 statement/lock timeout 中断；无 HTTP BUSY 映射、自动重试/换键或业务取消。

保留旧授权 predicate，并在拿到 Owner 锁后额外用 `clock_timestamp()` 检查 Grant 时间，避免 SQL 顶层 statement_timestamp 早于锁等待后的到期/deny 生效点。L35/L36 同时确认真实阻塞、服务端 query_start **确实早于**边界和实际 DB 时钟已跨界；使用精确 PG 时间文本而不经 JS 毫秒截断。这不是持续有效期租约、COMMIT 时刻重新验权或最终网络发送 gate。所有合作的策略写者都须遵循同一 Owner 锁；任意 superuser/不合作写者不在该序列化保证内。

### 权限

三张新表 ENABLE + FORCE RLS；执行者不是表 Owner、非登录/非 superuser、无 BYPASSRLS/建角色/建库。API 登录只有 entry schema USAGE/函数 EXECUTE，无表 DML/DDL、TRUNCATE、私有函数、执行者 membership 或旧内容写函数。执行者的表可见性独立按 Owner **及 Actor** 限定，不能读取另一 Actor 的最小引用。

为 row-locking SELECT 所需，执行者仅获 principals.data_epoch / used_keys.receipt_deadline 的列 UPDATE 权限，UPDATE policy 的 WITH CHECK=false，实际更新仍拒绝；无 DELETE/清 key 权限。受控函数固定 `search_path=pg_catalog`、静态参数化 SQL、撤销 PUBLIC EXECUTE。普通 PG 错误 detail 可能含受保护 ID/digest；**这里没有生产错误格式化器，不可把 driver error 原样发到客户端或正文日志。**

## 4. 到期、marker 与密钥边界

- fixture 明确给出 2999/2000 年的合成未来/过去时间，或 500ms Grant 边界；这些只是测试输入，**不是长期保留期限、24 小时默认值或已获准的服务承诺**。SQL 参数没有默认值。到期测试中管理员将假期限设为过去，证明分支与不重执行；不是实测某个真实保留天数。
- 到期只抑制引用输出，最小键、ID/version/digest 与 deadline 仍保留；不实施 receipt 擦除、永久退役清理、身份禁重用、删除工作流或恢复对账。进程结束后整个合成集群删除，不形成运行数据服务。
- 用户只确认 `deleted_memory_replay_marker_policy=allow_minimal_protected_markers`：正文删除后可为去重、防受控旧请求复活、恢复对账保留受保护最小 ID/版本/digest；无正文/聊天/凭据，不用于召回/画像/模型。须对应身份永久退役/旧凭据不可再认证，并对受控旧副本/队列安全对账后才清理。ID/digest 仍是个人元数据，SHA 不隐藏低熵内容的可猜测性。本次没有真实正文删除或持久化授权，其他 C-02 窗口未获准。
- **单一明确版本不等于轮换连续性。** 未知 version 在首次/重试都失败关闭，版本不能仅改标签；但 L43 实际证明：若可信宿主在同标签下偷偷换 secret，同 raw key 会得到另一个 HMAC，SQL 无法发现，会产生第二探针。这是阻止上线的缺口，不是安全轮换。还需密钥保管、绑定校验与旧键保留/双索引对账，不能直接把此探针接真实写入。

## 5. 已执行证据

在仓库根目录、先确认 `node` 存在且审阅脚本后：

```sh
NODE_DISABLE_COMPILE_CACHE=1 NODE_OPTIONS= node scripts/verify_pi114.mjs --report docs/verification/pi114-validation.json
```

正式退出 **0**，runner UTC **2026-11-18T05:30:11.002Z–05:31:23.460Z**。Arena 非 root Linux x64 / Node v22.22.3，实际 PostgreSQL 17.11 / 170011，TCP 空，fsync/synchronous_commit on。**L01–L44 44/44**，fail/cancel/skip/todo 全 0。初次直接套件 44/44 也通过；随后复审给时间竞争补“顶层语句先于边界”和无精度丢失的时间文本断言，正式 runner 覆盖这些改动；未虚构先失败或删除测试。

| 方法 | 主要行为 |
|---|---|
| L01–L03 | 引擎/角色/FORCE RLS/完整 PK、真实 API 直表/旧写/角色访问拒绝、GUC 不能建权 |
| L04–L10 | 提交前不可见/同事务重试、canonical/new request_id、异正文冲突、key/operation/Actor/Owner 独立命名空间 |
| L11–L16 | 参数不能借身份；当前注册/epoch/Owner/Actor/Grant/用途/目的地/scope；重试不保留旧权限、显式 deny 优先 |
| L17–L20 | 显式有限期限、重试不换窗、过期不新鲜、过期异摘要不泄露引用 |
| L21–L25 | 实际两连接同键同/异请求等待、前者 rollback、不同键 Owner 锁、不同 Owner 独立推进 |
| L26–L31 | rollback、真实 INSERT / deferred COMMIT trigger 故障、连接关闭、定点 backend 终止、真实 lock timeout |
| L32–L40 | 受限非 Owner 执行者的独立 RLS、真实 PK/CHECK/FK、单版本、跨锁时间/撤权、原 scope 防借、形状与隔离级别门禁 |
| L41–L44 | 无正文/key/correlation、知识/epoch 不变；同标签换 secret 与任意成形 digest 的**明确能力缺口** |

**16 项对照单列，不加到 44：**4 个实际 Node 子进程的空发现/错误发现数/故意断言失败/skip 探针，1 个重复 literal 库存检查，11 个仅在 disposable SQL 副本上的破坏。每个破坏实际启动新 PG，44 方法全部发现且无 skip/cancel/todo；指定方法必须报 `ERR_ASSERTION`，不以 SQL 启动失败当成功揭错。

| 临时破坏 | 失败方法数 | 必须实际断言失败 |
|---|---:|---|
| 忽略不同 request_digest | 3 | L06/L20/L22 |
| 将过期 receipt 当活跃重放 | 1 | L19 |
| 去 Owner-first 锁 | 6 | L24 |
| 去首次/重试现行 Grant 检查 | 6 | L13/L14 |
| 去独立 fixture 身份匹配 | 1 | L11（RLS 仍防旁路，错误边界改变也被断言抓住） |
| 禁用新表 RLS | 2 | L32（实际多 Owner/Actor 引用暴露，不仅 catalog） |
| 换新 scope 借原 receipt | 1 | L38 |
| 去已知 key_version gate | 1 | L34（FK 仍拦新未知版本，不把错误差异称安全轮换） |
| lookup 漏 operation | 1 | L08 |
| 用等待前 statement clock | 2 | L35/L36 |
| 漏 used-key 登记 | 29 | L04/L27/L28 |

11 模块语法、20 输入及副本、21 已装开发 manifest、266 依赖 JS/JSON 分发文件与 3 native 文件指纹在正式执行前后相同；owned 临时集群/副本已关闭/清理。复用 PG 17.11.0-beta.19 / pg 8.23.1 与 Ajv 8.20.0 / formats 3.0.1 的原锁，无 package/lock、安装或 lifecycle 变化；不重跑未变旧套件。266 文件含未执行配置/测试，指纹不是覆盖率、完整 native 库审计、hermetic/OS 隔离或独立安全审计。90 秒/4 MiB 子进程上限与进程组检查只是运行器保护，不是生产资源治理；强制关闭 sandbox/SIGKILL 不受清理保证。

## 6. 仍必须完成的依赖

- 可信 raw 请求/身份/session 到受限写事务的实际绑定，以及敏感过滤、真实来源/Evidence/当前披露授权/删除屏障；不能把 shaped fingerprint 或 fixture 当认证。
- 全部业务可变字段/来源/范围/依据/时限与治理的完整 no-op、expected_version、真实 Revision/审核/历史/删除与受控用户入口；探针不提供这些。
- 独立 pending/单调序号/当前头/代次 fence、远端确认后才发布、失联与未决冻结、旧副本/已用键的恢复对账；单库效果+ledger 不满足 P-03，也未做两故障域验证。
- 密钥保管/跨版本查找连续性、真实期限批准、marker 退役清理、加密/副本/备份恢复、明确环境/成本与上线许可。
- 本地探针到完整受治理服务的集成、HTTP/TLS/代理/浏览器/MCP/真实客户端与跨设备证据、最终发送/撤权与交付边界。没有后台开发/监听、同步或可用伙伴承诺，未来 M01–M10 未运行。

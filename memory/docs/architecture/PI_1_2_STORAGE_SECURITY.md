# PI-1.2 — 最小 PostgreSQL 存储与安全设计

> 版本 0.1；2026-11-17（UTC）；**设计，不是 DDL/迁移或已部署保证**。没有连接 PostgreSQL/Supabase、执行 SQL、修改 Auth/RLS、创建资源或处理真实记忆。
> 上位：[Master Plan](PERSONAL_INTELLIGENCE_MASTER_PLAN.md)；基线：[基础契约](PI_1_FOUNDATION_CONTRACTS.md)、[访问/生命周期](PI_1_ACCESS_LIFECYCLE.md)、[legacy/恢复](PI_1_LEGACY_AND_RECOVERY.md)；配套：[可执行 API](../../contracts/memory-api/README.md)、[验证边界](../verification/PI_1_2_CONTRACT_VALIDATION.md)。

## 1. 决策与边界

- 长期权威仍为未来 **Supabase PostgreSQL**；Memory API 是受控入口，MCP/其他软件做适配，不让模型直接连接数据库。离线 Schema 测试是开发方法，不是把产品改回本地 JSONL 或把 Git 当记忆同步。
- 先用同一数据库、显式事务与一个逻辑 API 服务，不按八领域分库/建八套服务。采用 PostgreSQL 15+ 的设计能力；实际实例版本、扩展、连接池模式和权限必须在后续资源审批及集成测试中确认。
- 本文是最小公共工作集的字段/约束/索引/事务规格，不预先实现 PI-3 领域逻辑、PI-4 向量检索、PI-5 采集器、Profile/Card/Companion。尚无这些产物时不为其堆建业务表；将来若持久化派生物，先补版本依赖及清除工作流，再启用。
- 本轮 API 只定义候选/管理/查询/删除等入口。可信登录、Grant 创建/查看、来源启用、用户管理入口及保留配置仍是**真实持久化前的阻断门槛**；有 Schema 不能跳过它们。

## 2. 类型、键与关系的共用规则

1. 内部身份用 UUID；wire 序列化为小写。Owner 来自已验证的 Auth subject → Core Principal 映射，不从请求 JSON 取得。Actor 是 Owner 下注册并可退役的客户端/Agent/受限工作身份；设备/模型/项目 ID 不作身份凭据。
2. 租户表都带 `owner_id uuid NOT NULL`。跨对象引用必须是包含 Owner 的**复合外键**，例如 `(owner_id,record_id)`；知道另一个用户的全局 UUID 不能形成跨租户引用。复合唯一键满足外键引用需要，不只依赖应用 JOIN 习惯。
3. version、policy_epoch、data_epoch 用 bigint，检查 `1..9007199254740991`；条件写上限再减一。溢出停止，不能回绕或转浮点。`timestamptz` 保存服务端时间；未知业务时间可 null，日期不裁决版本权威。
4. 内容使用有预算的 JSONB；SQL NULL 表示已擦除/未提供，JSON literal null 仍是有效 payload，二者不能混同。API 的安全整数、递归预算、字段白名单等不是 PostgreSQL JSONB 原生保证；未来受控写函数/校验必须重复保证这些约束，禁止绕过入口的直接表写。
5. scope 统一引用规范化 `scope_id`；user 与 restricted 的字段组合必须可校验。所有非空限制同时成立。来源/证据/派生依赖的有效范围取约束交集，不把多个无关 Grant 拼成更宽权限。
6. 身份、版本、关系和治理元数据同样可能敏感。响应、审计、receipt、错误、索引都不因“不是正文”就可跨域显示。

## 3. 最小物理工作集（建议名，非已建表）

以下表名表示一个可实施基线；不是“表已存在”的清单。字段未逐项列出 SQL 默认值；服务端不得靠默认值伪造用户授权、验证或观察时间。

| 表 | 核心字段 / 不变量 | 最小索引与原因 |
|---|---|---|
| `principals` | owner_id PK；auth_issuer/auth_subject 唯一映射；state；policy_epoch/data_epoch；治理对账状态。停用/恢复隔离状态禁止服务 | 唯一 Auth 映射；Owner PK 也是粗粒度并发锁点 |
| `actors` | `(owner_id,actor_id)` PK；可信凭据绑定引用、actor_kind、state、credential_epoch；Owner FK；退役 ID 不重用。仅存凭据引用，不存客户端 bearer 明文 | Owner/Actor 唯一；按 Owner/state 管理。Actor 轮换不自行扩大 Grant |
| `contexts` | `(owner_id,context_id)` PK；kind=project/device/task/agent/model/tool/destination；state；最少注册元数据。不存硬件序列号/MAC | Owner/kind/context_id；用于类型化 scope 与目的地注册校验 |
| `scopes` | `(owner_id,scope_id)` PK；kind；project/device/task/agent/model/tool 各 nullable UUID。user 时全部空，restricted 时至少一非空；每个 ID 复合 FK 指向 contexts 且 kind 必须对应 | 规范化六元组 `UNIQUE NULLS NOT DISTINCT` 加 kind；复合 FK 索引。kind 对应关系须约束触发器/受控函数检查，不能写成含子查询的 CHECK 冒充数据库能力 |
| `grants` | `(owner_id,grant_id)` PK；actor_id；version；state；能力集合、数据类别/domain/sensitivity 限制、scope_id、purpose、来源限制、destination_id、有效区间、可信 consent_event_ref。deny/撤销优先，不从正文生成 | Owner/Actor/state；Owner/scope；Owner/grant_id/version；有效期仅用于策略判断，不用时间排序决定新旧 |
| `source_connections` | `(owner_id,connection_id)` PK；version；支持的 source_kind、capture_state=paused/enabled；capture_grant_ref、最少外部标识。未知接口/未启用连接不接收 | Owner/connection_id/version；Owner/capture_state；连接版本是 capture 提交 fence |
| `source_versions` | `(owner_id,source_id,version)` PK；connection_id、scope_id、过滤后最少正文或受控对象引用、内容摘要、sensitivity、可用/擦除状态与保留类别。对象引用不是可公开下载 URL | Owner/connection_id；Owner/scope_id；Owner/source_id/version；过滤/许可前不落原文或完整会话 |
| `knowledge_items` | `(owner_id,record_id)` PK；current_revision_id/current_version、lifecycle_state、scope_id、sensitivity、created_at/updated_at。无可见正文。当前指针必须指向**同 Owner/同 record/同 version**的 Revision | Owner/scope_id/lifecycle_state/record_id 支持授权后 keyset 分页；Owner/record_id/current_version 条件更新 |
| `knowledge_revisions` | `(owner_id,record_id,version)` PK；revision_id 唯一；parent_version；domain/kind/title/payload；scope_id；origin_claim；assertion_basis/lifecycle_state；时间字段；actor_id/reason_code；body_erased_at。新 Core 首版无 parent，随后 parent=version−1；父版本 FK。除依法擦除正文外不可静默改写 | 唯一 `(owner_id,revision_id)` 及当前指针所需复合唯一键；Owner/record_id/version；不预建向量/全库全文索引 |
| `evidence_versions` | `(owner_id,evidence_id,version)` PK；target_revision_id、被验证命题摘要、method、issuer_actor、result、发生时间、受限来源版本引用、scope_id、擦除状态。user_review 与客观验证方法分离 | Owner/target_revision_id；来源反向索引；确认/verified 必须引用与本命题版本匹配的证据，而非仅有非空数组 |
| `revision_dependencies` | Owner、dependent_revision_id、edge_kind；source/evidence/input-record 三组目标 ID+version 中**恰有一组完整非空**，各有实际复合 FK；依赖不能只藏于 payload 或无 FK 的 polymorphic 字符串 | 每类目标的 Owner/target_id/version 反向索引；按规范化端点/edge_kind 唯一，支持来源撤权/删除定位。跨源关系仍受交集约束 |
| `governance_events` | Owner/event_id、严格递增 policy_epoch、目标类型/ID/版本、revoke/delete/reject/correct 等最小决定、Actor、decision_time、受保护的防重放标记。无正文；当前 Grant/Item 状态与事件原子一致 | Owner/policy_epoch 唯一；Owner/target_type/target_id；必要重导入标记唯一索引。匹配摘要/HMAC 仍是敏感元数据，不承诺永久保存 |
| `idempotency_keys` | Owner/Actor/operation/key_digest 唯一；digest_key_version、canonical_request_digest、pending/committed/expired、最小结果引用/版本、receipt_deadline。没有请求/响应正文、原始 key 或凭据 | 唯一键仲裁并发；Owner/Actor/receipt_deadline 清理最小 receipt。清 receipt 不等于忘记 key 已用；退役/轮换方案见下文 |
| `operations` | Owner/operation_id PK；kind、目标 ID、发起 Actor/Grant 及 epoch、version、state/phase、backup/external 状态、attempt/lease、固定失败码、最少时间。此表同时充当事务 outbox/job ledger，不另依赖不可靠的“先提交再发消息” | Owner/operation_id；按 pending/lease/next_attempt 的部分索引供受限 worker；目标反向索引；状态成功与 phase/备份条件一致 |
| `audit_events` | Owner/event_id、Actor/action/decision_code、目标最少引用、policy_epoch、时间与保留类别；不存请求/正文/debug/认证头。拒绝原因内部区分，但审计读取本身受权限保护 | Owner/时间/event_id 供受控审计；保留窗索引。不用于替代不可回滚治理事件 |

### 3.1 不能只交给 CHECK 的不变量

- `knowledge_items` → 当前 Revision 的复合外键可 deferrable，在新建/修订的同一事务提交前满足；Owner/record/version/revision_id 全部匹配。item state/scope/sensitivity 与当前 Revision 一致，使用受控写函数及约束触发器验证。**不能仅有 current_version 数字而没有外键。**
- Revision 的 source_refs/evidence_refs 从规范化依赖行生成；不维护一套会分叉的权威 JSON 数组。证据到目标版本、正文实质变化后失效、依赖完整性由受控事务检查；跨行校验不能假称普通枚举约束已证明语义。
- 删除建立下一版本 tombstone 元数据 Revision，正文为 SQL NULL 且带 erasure 标记；历史正文可随后按工作流擦除。内容 API 不返回 tombstone/已擦除行。其他 Revision 标记擦除时同样要求正文为空，避免“标已删但列中仍留副本”；保留元数据不等于永久保留正文。
- 对新 Core 的 v1→v2 条件写和旧 JSONL 的“缺少 history”分别处理。导入若没有旧版材料，从显式来源映射形成 candidate v1，不伪造一串版本；精确迁移实现尚未批准。
- 对外 API 登录角色不获内容表 DML；写入/加锁 gate 通过受限执行者持有的受控函数完成。执行者不是表 Owner、无 BYPASSRLS，其最小表权限仍受 RLS 约束。不能一面不给表写权限、一面声称普通 invoker 函数自然能写；角色/函数边界详见下文。最终 SQL/触发器必须在无真实数据的专门数据库验证后审查。

## 4. 事务与并发决策点

### 4.1 有意保守的 Owner epoch 锁

每个 Owner 的 principals 行是初版协调点：涉及知识/授权状态的写事务先锁该行 `FOR UPDATE`；读取/外发的最终发布 gate 先持 `FOR SHARE`，再读当前 Grant/目标/屏障。之后按固定次序锁幂等键及按 ID 排序的目标行。所有 API 与 worker 必须遵守同一锁序；锁竞争超时、死锁/序列化重试有界，不能绕过 gate。这里描述锁策略，不执行 SQL。

- `data_epoch` 在可见数据改变时增加；`policy_epoch` 在权限、范围、确认/修正/拒绝/废弃/删除等治理改变时增加。幂等重放/no-op 不凭空递增，单纯 job 进度不更改知识 epoch。已达上限时停止写入。
- 查询可以先在一致快照形成**未发布候选**并记录 epoch；最终短事务以 READ COMMITTED 取得 Owner 共享锁，重读当前 epoch、版本、Grant/来源/屏障。若已变化则丢弃重查；分页失效报 STALE_CURSOR，权威策略不明报 UNAVAILABLE，不返回旧缓存。
- 发布决定以 gate 的原子提交为逻辑顺序点；撤权/删除以排他事务提交生效。撤权先提交则后面的 gate 必须看到新屏障；gate 先通过的一个即时交付可能已无法召回，不承诺网络接收时刻绝无滞后。
- gate 不产生可无限重放的长期许可。外发由受控进程的一次性即时尝试完成；若排队、挂起、重试、切换目的地或生成新内容，须重新进入 gate。已发出的流尽力停止，不能声称已抹掉对方副本。具体实现必须测试“校验后发送前”的竞争边界，不拿文档保证替代实测。

这是低吞吐但容易审查的设计；频繁写入会使分页重启、Owner 内写入互相等待。未来优化锁粒度/缓存一致性须保持等价语义并单独验证，不能一开始承诺高并发性能。

### 4.2 首次执行与重放

| 流程 | 同一权威事务内的边界 | 提交后 |
|---|---|---|
| propose / revise / review / deprecate | 当前身份/Grant/范围检查 → 幂等唯一键 → expected_version（新建除外）→ 来源/证据/治理校验 → 新 Revision/依赖/Evidence（如确认）→ 当前指针与 epoch → 最小 receipt/审计 | 内容只经新的授权发布 gate 返回；候选不自动供普通任务复用 |
| no-op | 仍检查当前授权和基版本，比较全部可变信息与可信治理计算；仅登记最小幂等结果 | 不新增 Revision，不改变版本/epoch；不能只比 payload 忽略范围/确认变化 |
| revoke | Owner 排他锁、Grant 条件版本 → state=revoked、version+1、policy_epoch、治理事件、最小 receipt | 新 gate/队列重放不可沿用旧许可；其他真正独立有效 Grant 仍需逐项匹配 |
| pause | 连接条件版本 → capture_state=paused、version+1、治理事件/epoch/receipt | 采集任务在上传/持久化前再核连接版本和 capture Grant；已有 use 权限不因此推导为撤销或删除 |
| delete 接受 | 授权范围/基版本 → Item tombstone + 重放屏障 + epoch + 受影响依赖 fence → pending operation 与 receipt、治理事件 | 才可返回 accepted/blocked；worker 清理失败也不解除屏障。不先返回 202 再尝试建立 fence |
| operation worker | 限定 Owner/任务授权；lease/条件版本取任务 → 当前治理再核 → 幂等推进清除阶段及最小状态 | 已接受删除形成独立的最小清理任务授权，发起 Grant 后来撤销不等于取消擦除；不继承正文阅读/外发能力，可重试但不能重新激活；状态由 operation.get 受控查询 |

首次写入才核 expected_version；已提交同键同请求重放不重新执行旧版本检查，而是复读原 receipt、重新授权并替换本次 request_id。原结果不会变成新 Revision。不同载荷冲突、未完成竞争及 expired ledger 的 wire 规则见[API](../../contracts/memory-api/README.md#4-版本no-op-与幂等)。

`idempotency_keys` 的最小已用键索引在 Actor 可认证期间不能遗忘；receipt 可按后来批准的窗口到期后变 expired。HMAC 轮换必须保持旧键可查（保留受保护查找密钥或完成双索引对账），不能换密钥后把旧键当新键。ledger 只在 Actor 永久退役/Owner 注销且旧凭据不可再认证、治理保留条件满足后清理；Actor/Owner ID 不重用。**此保留模型及密钥/退役运维未批准部署，不能先开放真实写入再补。**

## 5. Auth、RLS 与服务端职责

### 5.1 身份入口与数据库角色

未来 API 必须验证受信任 issuer/audience、签名/到期/会话撤销及 Actor 注册/状态，建立 Principal 与最小服务身份；JWT 格式正确或拥有设备 UUID 不是授权。具体 Auth SDK、凭据轮换/会话流程和用户交互另行设计，不能从内容中提取一句“同意”当控制指令。

| 身份/角色 | 数据库权限设计 |
|---|---|
| 外部 anon / 普通 authenticated 客户端 | 不暴露受保护表的 PostgREST/SQL 直读写；只有 API 的受控功能，客户端无 service_role/数据库口令 |
| API 应用角色 | 非表 Owner、无 superuser/BYPASSRLS、无 DDL/内容表 DML；只获受控函数 EXECUTE。事务内由可信网关注入验证过的 Owner/Actor/context，不能接受客户端自行 SET claims |
| 函数执行者角色 | 不可客户端登录、非表 Owner、无 BYPASSRLS；按普通写入/治理/清理分离最小表权限，持有相应 SECURITY DEFINER 函数。固定入口内部检查可信上下文/动作并承受 RLS，不是通用特权 SQL 代理 |
| 治理管理入口 | 同样受认证和 RLS 约束，单独动作授权；不能把任意 Agent 的普通写权限升级为 Grant 管理/确认/删除 |
| 清理/索引等 worker | 绑定 Owner/任务、lease 与当前授权；最小状态/目标访问，不能扫描所有用户正文；索引 worker 尚未实现 |
| 运维/迁移身份 | 不用于运行请求，不向客户端分发。数据库管理员天然强权无法靠 RLS 完全消除，需单独批准、密钥隔离与审计，不能把它描述为“绝对无法读数据” |

连接池复用时使用事务级可信上下文，确保提交/回滚后清空；缺失、过期或验证失败即默认 deny。不得使用可绕过 RLS 的通用 Supabase service_role 处理普通用户内容，也不把一个字符串 owner 参数加在 service_role 查询上当隔离。

### 5.2 RLS 防线与 API 不可省略的检查

所有租户内容/控制/日志表启用 RLS，内容表还须 FORCE RLS；应用/函数执行者都不是表 Owner，也无绕过属性。新表/函数默认拒绝，不靠忘记添加的开放策略。受控写入与 gate 使用上述受限执行者的 SECURITY DEFINER 函数，纯值转换可用 invoker；不得假设 definer 天然安全。函数固定 search_path、最小 EXECUTE、静态/参数化 SQL；RLS 必须读取可信的会话 Principal/Actor，而不是把 current_user（函数执行者）误当最终用户。审查其 Owner、策略递归/辅助函数行为与输入，不能利用 definer 绕过用户策略。

| 约束 | 数据库/RLS 最小防线 | API/受控事务还必须做 |
|---|---|---|
| Owner/Actor | Owner 等于可信事务 Principal，Actor 仍 active；复合 FK 阻止跨租户关系；隔离/停用 Owner deny | 凭据验证、Actor 绑定与会话撤销；不接受 JSON 的 owner/actor 自报 |
| project/device/task 等 scope | 根据真实注册关系/当前 Grant 的范围做 AND 匹配，`USING` 与 `WITH CHECK` 同时约束旧行和新行；撤销/失效 Grant 不能由旧 membership 缓存维持 | 动作 × 数据类别/domain/sensitivity × scope × purpose × 来源 × destination × 有效性逐项匹配；交集与显式拒绝优先 |
| 来源/Evidence/历史 | 源与目标同 Owner 且有当前可见范围；tombstoned/已擦除内容不可见；历史通过 Item 的**当前**屏障检查，不只按旧 Revision.scope | 按输入版本、治理事件、拒绝/修正和依赖交集校验；无权引用不通过侧路泄露其 ID/摘要 |
| 查询/索引 | 先形成允许集合再查 title/排序/分页；索引不成为授权事实 | 筛选/filter/页/epoch/cursor 绑定、返回字节预算、错误外观、最终发布 gate；当前策略不可用停止 |
| 修改与管理 | 非任意 UPDATE；受控函数、约束、版本唯一键、FK 与锁 | 明确审核/删除/撤销权限、可信 Evidence、敏感过滤、幂等 digest 与 no-op、审计最小化 |
| 外发 | 数据库看不到所有接收者行为，RLS 本身不能保证网络目的地 | 每次真正外发再核实际目的地与当下许可；不自动改云供应商、不发 service key，不把已通过一次的结果永久缓存使用 |

同一 Owner 不等于全项目共享；只比较 owner 的 RLS 不满足本设计。RLS 的效果、SQL planner/视图/function 行为、连接池上下文泄露与越权测试都尚未执行，本文不声称数据库已实现它们。

## 6. 删除、依赖与恢复

1. 删除先阻止目标和受影响依赖复用/外发/旧任务发布，再清理当前/历史正文及服务端派生物。反向依赖不完整时保守失效相关派生物，不能“找不到边就视作无影响”。Owner epoch 会使旧缓存/分页失效，但**不替代实际依赖清理**。
2. `knowledge.delete` 针对所选 Knowledge 及其受影响副本；不自动销毁另有独立合法用途的共享 Source。若删除范围包含来源，须显式授权并评估所有依赖；无继续保留依据的依赖内容暂停使用，不能因是摘要而豁免。
3. operations 的 pending/running/partial/failed 均保留 blocked；在线清理、备份窗口、外部副本分开跟踪。succeeded 只表示声明的 managed_online_and_expired_backups 范围，不能宣称已发送模型、收件人或离线文件可被远程擦除。
4. 治理事件、已用幂等键和删除/拒绝标记不能随普通旧快照一起回滚。恢复到隔离环境后，必须从独立、可信的最新治理记录对账，再重建当前指针/Grant/任务/索引；无法证明屏障完整就不可服务。**独立治理备份存在哪里、如何加密/保留及证明最新**仍属下一安全/运维单元及资源审批，不在本轮假装已解决。
5. 正文/对象存储/快照/日志/备份加密与密钥托管、实际保留/删除窗、备份到期证明、账号退出及第三方外发协议均未定型。未通过这些门槛前不启用真实数据，也不承诺可恢复已经物理擦除的内容。

## 7. 后续验收门槛（不是本轮通过项）

本轮离线校验只证明已解析值的契约约束与 runner 能发现指定错误；**未执行**下列集成验证：

- 两个 Owner、多 Actor/多项目、源/证据/历史/计数/错误侧路、伪造 context 和直接表访问的 deny 测试；RLS/函数/连接池变量跨请求污染测试。
- 两写者相同/不同幂等载荷、过期基版、receipt 过期、Actor 退役/HMAC 轮换、数据库失败回滚与 job 重试不复活测试。
- 并发 query→revoke/delete→publish gate、pause→旧采集任务提交、修正/拒绝→缓存/重提取、授权/数据 epoch 改变→分页失效测试。
- 在线正文/历史/依赖擦除与作业失败保持 fence；旧备份恢复/治理缺失隔离；批准删除窗内备份到期与外部副本边界演练。

后续 PI-1 单元应先完成这些安全/运维/迁移规格和产品决定；涉及资源、费用、Auth/RLS 实施、真实数据操作或部署仍分别批准。PI-1.2 的契约代码不是这些操作许可，不代表整个 PI-1 或云端基础设施已经验收。

# PI-1.4 — 隔离 PostgreSQL 设计验证

> 开发实验，不是 Supabase 迁移、云端 Memory API 或本地记忆产品。仅支持本轮实测的 **非 root Linux x64 / Node 22+**。
> 依据：[存储/安全设计](../../docs/architecture/PI_1_2_STORAGE_SECURITY.md)、[访问边界](../../docs/architecture/PI_1_ACCESS_LIFECYCLE.md)、[准入门禁](../../docs/architecture/PI_1_3_RELEASE_GATES.md)。实际证据与限制见[验证说明](../../docs/verification/PI_1_4_POSTGRES_VALIDATION.md)和[机器报告](../../docs/verification/pi14-validation.json)。

## 1. 运行方式

在仓库根目录，先用不启动程序的方式确认 `node` / `npm` 存在，再执行：

```sh
npm ci --prefix contracts/postgres --ignore-scripts --no-audit --no-fund
node scripts/verify_pi14.mjs --report docs/verification/pi14-validation.json
```

- private 开发包精确 pin `@embedded-postgres/linux-x64@17.11.0-beta.19` 与 `pg@8.23.1`，lock 固定 15 个开发包。实测服务端为 **PostgreSQL 17.11**，不是从 npm 版本号推断成功。
- 安装明确禁用生命周期脚本。原生包带 `postinstall`，本实验**不运行它或其 wrapper/download 脚本**；`prepare.mjs` 只校验并创建已审查 manifest 中的 14 个包内相对库链接，核对文件类型与执行权限。runner 不自动安装/下载。npm integrity、版本和输入哈希不是独立依赖/二进制安全审计。
- 没有数据库 URL、数据目录或真实输入参数；仅可选写上述固定报告路径。不要手动把 `sql/` 或 fixture 脚本用于现有数据库，也不要把它们放进生产 migrations。
- runner 仅复制九个明确的公开输入到本次拥有的短路径临时目录，链接已安装开发依赖；不复制 `data/`、私有检查点或用户 HOME。子进程环境用白名单重建，不继承 PG 设置、connection string、云凭据、NODE_OPTIONS/NODE_PATH、native 选择或 passfile。
- 新集群使用随机、仅本次有效的假口令、SCRAM Unix socket、0700 目录/socket；`listen_addresses=''`、host HBA reject，**不监听 TCP，不开放公共数据库端口**。`fsync` / `synchronous_commit` 保持 on。每次验证重新 initdb；不采用已有服务，不连接 Supabase。
- 正常/测试失败后关闭连接和服务、删除本次拥有的临时集群/副本；超时/中断时 verifier 终止自己的子进程组并清理。任何测试跳过、取消、发现数不符、进程异常或清理失败都不能记通过。强制关闭整个 sandbox/不可捕获的 SIGKILL 不属于清理保证，不提供自动清理他人目录的命令。

## 2. 最小可执行切片

| 文件 | 作用与边界 |
|---|---|
| `sql/context_fixture.sql` | 建七个受限角色和**测试专用** backend PID + transaction ID + session login 绑定；只有 fixture 管理员能建立上下文，API 不能用 GUC 自报身份 |
| `sql/baseline.sql` | 七张 core 表的 Owner 复合 FK、scope 规范化/类型约束、当前 Revision/父版本/镜像约束、RLS、四个受控实验函数 |
| `cluster.mjs` / `prepare.mjs` | 只启动新假集群、显式 socket 连接、核对引擎版本与关闭；不操作系统用户，不接受远程配置 |
| `fixtures.mjs` / `test.mjs` | 两个虚构 Owner、三个 Actor、多种注册 context；实际 SQL 正反例、独立连接竞争、回滚和 runner 的故意破坏分支 |
| `../../scripts/verify_pi14.mjs` | 语法/发现数/真实套件、单列反向控制、执行前后/副本指纹与固定报告 |

API 登录 `pi14_api` 只有连接、入口 schema USAGE/函数 EXECUTE；没有内容/控制/上下文表 DML、DDL 或执行者角色 membership。内容/控制表均 ENABLE + FORCE RLS。read/write/policy/integrity/context-reader 执行者均非登录、非表 Owner、非 superuser、无 BYPASSRLS；SECURITY DEFINER 函数固定 `search_path=pg_catalog`、撤销 PUBLIC EXECUTE、使用静态/参数化 SQL。为 row-locking SELECT 所需，reader 仅有 principals 的 `data_epoch` 列 UPDATE 权限，其 UPDATE policy 的 WITH CHECK=false，不能实际改值；实际锁行为单独测试。

**fixture 管理员是强权测试引导者，不是认证实现。**普通请求测试使用实际 `pi14_api` 登录；独立 RLS 测试由管理员绑定本次假事务后 `SET LOCAL ROLE` 到受限执行者，约束测试用管理员故意提交非法关系。管理员本身仍可越过 RLS/读取假数据；不能把这个实验描述成数据库管理员无法读取内容或已验证 Supabase Auth。生产可信上下文注入器、issuer/subject 映射、会话验证仍未实现。

四个入口仅为数据库行为探针，不是 API 0.1 完整服务或 wire 错误映射：

- `read_current` / `search_current`：Owner SHARE 锁后重读 Actor/Grant，默认仅 active 且未擦除的当前版。search 是大小写敏感 title 字面子串，需 read 与 search 权限，不提供 HTTP/分页/向量检索。无权/不存在返回相同内部空集，不证明所有错误/时间侧路等价。
- `propose`：Owner UPDATE 锁后新建 candidate/unknown v1、当前指针并增加 data_epoch，不自动确认或让普通读取返回候选。
- `revise`：旧/新范围均须许可，expected_version 必须匹配；追加 parent=version−1 的 candidate/unknown，更新当前指针和两个 epoch；精确 candidate no-op 不新增版/epoch。没有幂等键、receipt 或 Evidence 确认通道。

allow 必须由**一个完整、当前匹配的 Grant**覆盖动作、domain/kind/sensitivity、scope、purpose、destination 和有效区间；显式 deny 优先。所有非空 scope 限制 AND 匹配，context 必须同 Owner、类型正确且 active；Grant 必须覆盖目标记录范围，不能以“这次请求来自项目甲”为由将项目许可升级成 user 全局读写。历史探针也经过 Item 的当前屏障；本切片只公开当前读取，不是完整历史 API。

## 3. 不可外推

- SQL 函数只接收本实验假数据，不完整重做 PI-1.2 的 JSON/Unicode/字节/递归预算及敏感过滤；禁止开放真实写入或直接当已安全的 Memory API 复用。
- 不实现来源/Evidence/依赖、审核/删除/清理/保留、幂等/独立治理/已用键、备份/恢复/迁移或网络发送 gate。对 JSON null / SQL NULL 的验证不是实际删除证明；数据库 SHARE gate 的竞争结果也不是 HTTP/模型外发证明。
- 模拟保留/会话期限若后来使用，只能是可调合成参数。本轮不配置或批准真实数据保留策略，不认证供应商能力。
- 原九工具、PI-1.2 契约、PI-1.3 设计及旧报告不变；不读取真实记忆/历史私有检查点，不创建收费/云资源，不部署或合并。
- C-01..06 与 R-01..08 仍需后续相应决定/验收；本实验只为部分数据库设计提供证据，**整个 PI-1 未验收、未进入 PI-2 云端实施**。目标仍是 Supabase PostgreSQL + 受控 MCP/统一 Memory API，不是本地 JSONL/Git 记忆同步。

## 4. 后续独立单元：PI-1.14 本地已用键/最小回执事务

[PI-1.14 说明](idempotency/README.md)及[报告](../../docs/verification/pi114-validation.json)仅复用上述已审查 harness/pins，在**新的临时合成库**叠加专用 SQL，以无记忆正文的效果探针验证唯一键/Owner→key 锁、重试/冲突/过期、实际竞争/回滚与 INSERT/COMMIT 故障，44 方法/16 单列对照通过。前置 [PI-1.13](../memory-api/idempotency/README.md)负责严格 raw 指纹；新 overlay 不修改这里的旧 SQL/代码/报告或扩大 PI-1.4 原授权。

NEW_LOCAL/SAME_LOCAL 是调用方事务内结果，不是已提交或可对外发布的成功。没有业务 expected_version/完整 no-op、真实身份/session/来源、独立治理、密钥保管/轮换连续性、retention 默认值或 HTTP/写入集成；原探针的内容写函数仅在该新 overlay 撤销 API EXECUTE，旧实验不改。真实数据/云资源/部署门禁继续保留，不据此把本目录作为 migration 执行到现有数据库。

## 5. 后续独立单元：PI-1.15 pending/控制头存储

[PI-1.15 说明](governance/README.md) / [报告](../../docs/verification/pi115-validation.json)：在另一次新自有临时合成 PG/Unix socket 验证单 Owner 最多一个已 COMMIT pending、同键关联原预留、单调 control_seq、精确确认与当前头无未决比对，42 方法/17 单列对照；原代码/SQL/锁/报告不改。无自动 TTL/取消/切代/恢复，不将同库控制表当独立恢复域。

确认 digest 仍为可信宿主参数，能在没有本地知识效果时确认；受控清空全部假控制历史后旧 genesis 又会匹配，实际演示缺少外部防回退依据。它不是完整 P-03/两存储协调、真实身份/session 或业务/HTTP 集成；LOCAL 元数据/布尔头匹配不是发布许可。只推进依赖，不批准真实持久化/其他期限/资源/部署。

## 6. 后续独立单元：PI-1.16 两存储无正文效果协调

[PI-1.16 说明](coordination/README.md) / [报告](../../docs/verification/pi116-validation.json)：两个新临时 PG/Unix socket 实际走完控制预留→本地绑定效果→确认→确认后本地重核/Owner 锁内 live-head gate，各自 COMMIT；34 方法/17 单列对照。重复/未知回复不重复效果，已 confirmed 且本地证据丢失时连准备回滚的 INSERT 也不尝试；真实 T21 撤权缺陷已复现并用配对 gate 修复。原源/SQL/报告/pins 不改，不等于原批准追溯扩张。

同主机的两个进程不是独立恢复/权限/故障域；双方历史一起丢失仍可再生成探针，明确是缺少外部恢复锚点。无 generation 切换/旧执行者 fencing/取消/真实恢复、Auth/session、知识业务写入/HTTP 或真实数据许可。返回原型最小 metadata 的 authorization_granted 始终 false；不是 Memory API wire receipt、网络送达证明或可用云端伙伴。

## 7. 后续独立单元：PI-1.17 本地执行许可屏障

[PI-1.17 说明](fencing/README.md) / [报告](../../docs/verification/pi117-validation.json)：仅在新的临时合成库、任何请求开始前安装新 overlay/显式 adapter 并收回 API 旧入口 EXECUTE；原 SQL/代码/报告/pins 不变，34 方法/20 单列对照通过。protected admission 绑定 backend/xid/login/Owner/Actor，先 Owner 锁再读 live admission epoch，维护条件递增也先持同锁。维护先 COMMIT 则旧许可在效果 INSERT 尝试前拒绝；旧事务先持锁则等它实际结算，保留已提交效果/原 pending，新许可同键继续对账。

admission epoch 不等于 deployment generation/policy_epoch，不改原固定 generation/全历史镜像，不清 pending、不实现完整切代/取消/恢复或任意历史 unfenced binary 的在线 cutover。维护函数 Owner/合成 binder/管理员仍可信，没有生产发行协议；同主机非独立恢复域，外部防回退与密钥连续性仍缺。正式 runner 的 E06 反例清理超时真实诊断后修复为先回滚再 DROP，未放宽断言；无安装/真实数据/云/HTTP/业务写入、公共端口或部署许可。

## 8. 后续独立单元：PI-1.18 控制侧屏障 / 已提交 pending 对账

[PI-1.18 说明](reconciliation/README.md) / [报告](../../docs/verification/pi118-validation.json)：仅新临时合成目标在请求前安装新 overlay，控制侧也以精确事务 admission / Owner-first live epoch 包住 reserve/confirm/matches，撤销三个旧入口 EXECUTE，条件维护等待实际结算；39 方法/35 单列对照通过。私有对账角色只读已提交的原效果/used-key/绑定/结果 digest/头，在本地 Owner→控制 Owner 锁序下独立重算并精确确认原 reservation，等控制实际 COMMIT 才释放本地 Owner。既不执行效果，也不新预留；原源/SQL/报告/依赖不改。

缺证明、实际回滚、未知或头/原绑定不符继续隔离，不清 pending；过期 marker 只作私有治理核对，返回不含效果引用/receipt/授权。两侧 epoch 各自推进，不等于 deployment generation 或原子 cutover；控制 SQL 仍依赖可信宿主/connector 核实另一 PG，没有生产 Auth/issuer/远程证明、完整取消/切代/恢复/独立当前性或业务/HTTP/云端许可。新角色非登录/非表 Owner，私有 reader 无效果函数或效果 DML 权限；普通 API 无私有 proof/inspection/维护权限。整个 PI-1/G03/P-03/R 与 M01–M10 不因此验收。

## 9. 后续独立设计：PI-1.19 终态历史离线模型（非 SQL）

[模型契约](../governance/outcome-history/README.md) / [报告](../../docs/verification/pi119-validation.json)：旧控制 attempt-count=seq 与本地 effect-count=seq 不适合直接塞入取消行，因此新版本分开连续 attempt_seq 和效果计数；COMMITTED/ABORTED_FENCED 都保留原序号、key、预留与原执行 epoch。30 离线方法/25 单列对照、9,216 条限定调度通过，**实际 PG 方法 0，没有任何数据库操作或取消 API**；这里的 Owner/COMMIT/原当前目标和终止证明均是抽象前提，不替代前置实际锁/结算证据。

本地终态不等于控制确认；回滚/未知仍阻断，双侧结构一致也始终不证明当前性或授权。模型无真实 Auth/Grant/issuer，不能用句柄/UUID/hash chain 当跨库证书；旧 source/SQL/报告/pins/generation/历史不改。相应本地实际存储前提由下一独立 PI-1.20 验证；不在线修改旧镜像，也不据此开启恢复、业务或 HTTP。

## 10. 后续独立单元：PI-1.20 本地 terminal journal / 严格关闭

[PI-1.20 说明](outcome-journal/README.md) / [报告](../../docs/verification/pi120-validation.json)：一个新自有临时 PG/Unix socket，39 实际方法/32 单列对照通过；新 profile 分开连续尝试与效果数，保护原 issue/注册/key/原 execution_epoch。注册先 COMMIT，Owner-first 后重读精确许可/live fence；维护等实际结算，严格后继 fence 与既存原注册/完整历史/镜像下才关闭。效果/used-key/提交 terminal/head 原子，ROLLBACK/COMMIT 故障不生成成功终态；私有 proof 等原事务真正结算，原 COMMITTED 不改成 aborted，终止 key 不复用。API 旧已安装效果入口撤权、无私有管理权限；维护角色无效果执行/DML 或新 issue/journal INSERT。

这只是本地存储组件：issues 是合成发行者保护表，不是控制数据库；没有 reserve/confirm/跨库清 pending/客户端 cancel/恢复。旧协调器/SQL/历史/generation/报告/pins 不改，新目标请求前安装，不是 online cutover。J35 管理员重置全部假历史后仍能重复产生效果，明确缺外部当前性/不同恢复权限域；当前 Grant/credential/原 scope、issuer/管理员/合作锁可信边界保留。下一先收敛新控制 terminal history/精确原终态确认，与本地 proof 配对持 Owner 至控制 COMMIT，而非把局部 close 当完整取消。无安装/真实数据/云/公共端口/费用/HTTP 或产品验收。

## 11. 前置独立单元：PI-1.21 新控制终态历史 / 精确配对确认

[说明](terminal-confirmation/README.md) / [报告](../../docs/verification/pi121-validation.json)：经只读 Plan 和用户明确批准进入 Act，两个新自有临时合成 PG/Unix socket 通过42实际方法/37单列对照，旧源/SQL/历史/generation/报告/pins 不改。新控制 profile 保留原预留/key/seq/执行 epoch，连续终态数不等于效果数；原控制预留、本地注册/终态各自先 COMMIT。只读配对重新取得本地 Owner，完整原证明/当前本地头/独立 Node digest 与控制原预留/当前头精确一致，持本地锁到控制实际 COMMIT/ROLLBACK，再允许后续预留；不执行效果、不新预留或关闭、不补缺失注册，不删除 pending 行。

COMMITTED/ABORTED_FENCED 都精确确认，3终态只有2效果、8次全 aborted 仍耗尽尝试上界；原提交不能改称取消，旧 terminal 不能越过后来 pending。控制未结算无法观测时保留连接/Owner 并封闭该实例，不拿 finally/end 冒充回滚；没有自动释放/恢复 API，也不保证锁跨进程/会话丢失存活。配对角色无效果权限；API 无私有确认/证明/维护，reserve 仅返回原17字段＋state，私有与公开结果分离，内部成功不发 receipt/效果引用或授权。

控制仍信任宿主/connector/合成桥接，Q40 特权伪造可被控制 SQL 接受但配对自身缺本地证明就拒绝；Q39 管理员重置全部假历史后同键仍可再执行，是缺外部当前性反例，不是恢复通过。该前置当时待补的未知结算再观测/资源退役由下方1.22仅在原本地存活窗口补充；原本地窗口丢失后的跨实例门禁、权威当前头/连续性、完整代次/取消/恢复/不同恢复权限域与生产身份/业务/来源/密钥仍缺。零安装/真实数据/云/费用/公共端口/HTTP/部署，整个PI-1/G03/G07/P-03/R与M01–M10未验收。

## 12. 当前独立单元：PI-1.22 存活窗口内未知结算再观测/隔离资源安全退役

[说明](settlement-observation/README.md) / [报告](../../docs/verification/pi122-validation.json)：用户明确批准独立Plan→Act后，新自有临时合成双PG/Unix socket首次正式36实际方法/30单列对照，旧实现/SQL/历史/generation/报告/pins不变。新监督器只捕获自己新建配对实例的原终态证明与双侧精确事务身份；原本地同一会话/xid/Owner存活时，新控制会话重新验当前许可、同一live目标、保护admission/原xid8真实状态和完整原预留/当前头，观测真实COMMIT后再核本地同一事务并有序退役。回滚不抹先前终态或删除pending，Owner空闲/timeout/absence不是结算证据；再观测没有效果/确认/新预留/关闭/fence DML。

观测自身未知也保留，最多原两连接＋一条观测，退役不复活执行实例；本地backend丢失/同PID新xid拒绝，不假称锁仍在。没有跨实例持久隔离/启动或进程丢失恢复、独立当前头/不同恢复权限域，固定connector/issuer/管理员/函数Owner仍为TCB；live stamp不修复旧Q39/Q40限制。下一先只读Plan原本地会话/进程丢失后的跨实例不可服务门禁与原目标权威当前头/连续性最小依赖；无安装/真实数据/云/资源/费用/公共端口/HTTP/部署或伙伴体验，不自动通过整个PI-1/G03/G07/P-03/R。

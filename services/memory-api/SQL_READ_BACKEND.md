# get/search 单事务 SQL 合成切片

**本轮已从手写数据库响应推进到真实 PostgreSQL 执行，但仍不是云端服务或生产迁移。**

实际链路：原严格字节/DTO → 原 ES256 验签 → 原官方 SDK 适配器 → **测试专用进程内传输桥** → 真正以 `authenticator` 登录的新临时 PostgreSQL 17.11 → 单函数读取事务/实际 COMMIT → 原严格响应校验。SQL 返回的是实际合成记录和数据库游标，不再由测试手写成功 DTO。

**D01–D20：20 passed；failed/cancelled/skipped/todo 全 0，最终 exit 0、cleanup_confirmed=true。** PostgreSQL 实测 `170011`、TCP 监听空、fsync/synchronous_commit on。没有运行 PostgREST、原生 HTTP/TLS 或云端；桥接器明确不验证网关 JWT，不冒充厂商 API。真实服务、其余九个操作及 PI-2 继续关闭。

## 1. 改动与复用

| 文件 | 本轮责任 |
|---|---|
| [sql/read-fixture.sql](sql/read-fixture.sql) | 新目标专用 overlay：invoker 单入口、受限 executor、Client/Session 映射、保护绑定/游标、合成 authority 代际和同事务读取 |
| [sql-fixtures.mjs](sql-fixtures.mjs) | 新建临时库/合成登记；SDK→真实 SQL 的**测试桥**，收到实际 COMMIT 才交完整响应；无可部署 listener |
| [sql.test.mjs](sql.test.mjs) | 20 项实际数据库/验签/SDK 组合验证；少量明确的故障注入，不运行旧 suite |
| [verify-sql.mjs](verify-sql.mjs) | 专用白名单环境、私有临时 HOME/TMPDIR、有限子进程运行与正常清理核对；不安装依赖/写旧报告 |
| [package.json](package.json) | 仅新增 `test:sql`；依赖/lock 不变，原 `test` 仍只跑前置适配器测试 |

复用且不修改原 [PG harness/基线](../../contracts/postgres/README.md)、[身份 fixture](../../contracts/identity/sql/identity_fixture.sql)、[完整读取元数据/查询](../../contracts/identity/sql/read_api_fixture.sql)、[签名 verifier](../../contracts/identity/supabase-es256/README.md)和[公共 API](../../contracts/memory-api/README.md)。旧 SQL 只作为新临时测试库的输入，不要求将历史实验的表/角色层层部署到云端，也不修改它们的字节、旧 manifest/lock 或报告。

SQL 起始 guard 要求指定合成标记、`pi14_admin`、PG 17.11 和禁用 TCP；runner 只自行 initdb，不接收 URL/现有数据库路径。**不要把本 SQL 粘贴到 Supabase、现有库或 migrations。** guard 是防误用，不是抵抗强权管理员的沙箱。没有新增依赖/下载、真实数据输入、云配置或资源操作。

## 2. 身份与权限：实现了什么

继续使用原候选标识 `supabase-https-rpc-read.v1-candidate`，没有把新安全 profile 追认为已正式采用。

- 暴露函数固定为 `pi1_memory_rpc_v1.read_dispatch(p_profile text,p_identity jsonb,p_request jsonb)`，返回原 API JSON 对象。外层 `SECURITY INVOKER` 同时检查**真实 session_user=authenticator / current_user=专用 gateway role**；内层 `run_read` 再核 transaction role、POST GUC 和 READ COMMITTED。不会把 definer 的 current_user 当客户端身份。
- `authenticator` NOINHERIT，仅可 SET 到 `pi1_memory_rpc_gateway_v1`；runtime 无表 SELECT/DML/DDL、无 executor membership，不能调用旧读取/binder。executor 非登录/非表 Owner/非 superuser/BYPASSRLS；函数固定 `search_path=pg_catalog`、全限定对象、新函数撤销 PUBLIC EXECUTE，新增五表均 FORCE RLS。实际拒绝方向由 D01/D13 核对。
- 网关只交验签后的 issuer/subject/session/issued_at/expires_at。SQL 根据当前 Session、身份外键、Client→Actor/destination、两类 credential_epoch、Owner 和 Grant 派生权限；不采信请求里的 Owner/Actor/认证布尔值，不用网关 `auth.uid()` 冒充调用用户。
- 沿用完整 Grant 的 domain/kind/sensitivity、scope 覆盖、purpose/destination/有效期和 deny 优先规则；get/search 分别守动作能力。Client 另有当前状态/epoch 约束，RLS 再查本次 backend PID/xid/login 对应的保护绑定。Owner 锁后和发布前都复查，避免 Client 撤销被伪装成 RLS 空集/NOT_FOUND。
- 只在这个全新自有目标、请求开始前撤销 `pi14_api` / `pi15_gateway` 的旧入口权限及登录/连接；没有对真实项目/旧运行资源执行撤权或 drop。**本地旧入口不可达不等于现有云端执行者已经排除。**

静态公钥验签的 currentness/authorization/service flags 仍 false；本地 SQL authority 仅 `synthetic_only`。没有真实 Auth 会话查询/刷新/登记通道、网关签发/轮换或真实授权准入。注册/管理员、代码、时钟、PG 及保护触发器仍属于本实验 TCB。

## 3. 单事务、期限和完整结果

一个函数 SELECT 内完成：验证参数/可信调用身份 → 解析当前登记 → 保护绑定 → Owner 锁及当前权限 → get/search/游标核对 → 完整 Record → epoch/期限/Client 复查 → 必要的游标插入 → 清三类绑定 → 返回。已知故障通过 PL/pgSQL 子事务回滚整段绑定/游标变化后生成固定失败；不外发 SQL、原始异常或数据库错误正文。函数返回仍在 COMMIT **之前**，没有 `committed:true` 或持久化成功伪标记。

两个实际适配点：

1. **清理不能套旧角色。** 原 `clear_context` 以 `pi15_binder` 运行，其固定 session_user 的 RLS 对 authenticator 会删除零行。新 executor 通过新 profile 自己的保护策略删除 Session/Context/Client 绑定，并逐项断言 ROW_COUNT=1；不修改旧登录名检查，也不再获得旧清理函数 EXECUTE。
2. **单 RPC 内 statement_timestamp 不推进。** 复用原 RLS 语义，同时把本语句起点后的下一 Grant/Record 时间边界与 `clock_timestamp()` 比较；即使在首次 Owner 锁等待中已经越界，也失败关闭。最终重复此 gate，不以“snapshot 字段没变”放行过期授权；新 Client gate 还调用未改的 `current_session_valid()`，在游标签发锁等待后重新核真实墙钟下的会话期限。D16 实际等待竞争验证已 COMMIT 的 Grant/Client 撤销，D17 分别验证 Owner 锁等待中 Grant 到期、游标锁等待中 Session 到期；不是暂停回调的 mock 结果。

SQL 设置事务本地 `response.headers` no-store，测试桥从真实 GUC 生成响应头。桥仅在观察到实际 COMMIT command 后向 SDK 提供完整响应；**这证明本地桥的发布顺序，不证明托管 PostgREST 的事务结束设置、代理缓存、TLS 或入口规范化。** 授权/时间 gate 在函数内；并未证明任意 COMMIT/回复延迟之后仍未到期，也没有据此验收冻结发布保证的全链路等价性。

来源/Evidence/verification_at 非空继续整条 UNAVAILABLE；元数据缺失为 INTEGRITY_ERROR，不能当 NOT_FOUND。SQL 结果用 `::text` 取出，避免 pg 自动 JSON.parse 先丢数值精度，再交未改适配器严格解码。响应仍为 256 KiB 窄 profile；搜索仅删去末尾的**整条**记录以生成下一页，游标指向最后实际包含的排序键，单条过大失败。公共服务 1 MiB 契约未改/未声称完整兼容。

参数 JSONB 的辅助形状检查不是第二套完整 raw/Unicode 数值解码器；可信网关先执行原 256 KiB 校验。SQL 的规范化文本另限 512 KiB，以免 JSONB 添加空格后误把合法原字节预算缩小；它不扩大外部原请求预算，也不证明直接公开 JSONB 的安全性。

## 4. 数据库游标与恢复边界

- 游标不依赖进程内 Map，新建 API 实例可继续同一页序。两个 PG core `gen_random_uuid()` 输出编码为 43 字符，32-byte 表示中共有 **244 随机 bits**，不是虚称 256 随机 bits；不新增扩展或自行实现加密算法。
- 保护表仅存 handle SHA-256、请求绑定 hash、Owner、policy/data epoch、下一时间边界、generation/admission epoch、最后包含的 ID 和到期点，不存 query/请求/记忆正文或原 handle。
- 绑定包含 API/操作/context、查询/过滤/limit、issuer/subject/session、Owner/Actor/Client 和各 credential epoch；request_id 不绑定，JWT 正常重新签发但仍为同一当前会话可继续。变化、伪造、跨 Owner/Actor/Session、到期或本地代际变化都不能继承旧授权。
- 每 Owner 至多 256 个未清理 handle：用带 profile 前缀的 Owner hash 获取事务 advisory lock，将清过期/计数/插入串行至 COMMIT，避免共享 Owner 锁下两个搜索同时越过上限；64-bit hash 碰撞仅增加竞争，不用于认证/隔离。D15 以 255 条占用让两个真实请求同时等锁，放行后恰一成功、一 UNAVAILABLE，最终 256 条。
- **60 秒仅为合成游标参数**，不是用户记忆/删除 marker 保留政策。只在签发下一 handle 时清该 Owner 已到期行，无后台清理/精确到期擦除承诺，不作回忆/模型上下文或业务 receipt。
- authority 表只是本地保护元信息；管理员若把**全部本地状态一起恢复为旧值**，它不提供独立当前性。D11 只证明“代际确实变化、其他 epoch 人为匹配”仍拒绝旧游标，不是恢复、防完整回退或旧执行者 fencing 验收。E01/E03/E04/E07 与独立备份/防复活义务仍在。

## 5. 验证证据与开发期失败

在 Arena Linux x64 / 非 root / Node v22.22.3，复用已安装的 `pg@8.23.1`、PG 17.11、官方 SDK 及原 Ajv/jose，无本轮安装。执行：

```sh
cd services/memory-api
NODE_OPTIONS= NODE_DISABLE_COMPILE_CACHE=1 node --check sql-fixtures.mjs
NODE_OPTIONS= NODE_DISABLE_COMPILE_CACHE=1 node --check sql.test.mjs
NODE_OPTIONS= NODE_DISABLE_COMPILE_CACHE=1 node --check verify-sql.mjs
NODE_OPTIONS= NODE_DISABLE_COMPILE_CACHE=1 node verify-sql.mjs
```

最终：**20/20，其他计数全 0，exit 0**；`RPC_SQL_LOCAL_VERIFICATION_EXIT` 为 `cleanup_confirmed:true,timed_out:false`，网络拒绝计数 0，实际网络仅新私有 Unix socket。进程 tripwire 不等于 OS 隔离。独立复现须预先按原各自 lock 安装依赖；runner 不安装。原 R01–R16/客户端/旧 SQL suites 不重跑或与本轮累计为新分数，没有生成/覆盖机器报告。

| 方法 | 实际覆盖 |
|---|---|
| D01–D07 | ACL/RLS/旧入口排除、完整真实 Record、跨实例分页、Owner/Actor/Client 隔离、原 JWT 遇当前撤销、完整 Grant/deny、字面搜索/过滤 |
| D08–D13 | 游标参数/身份/epoch/代际/到期绑定、九操作关闭/自报权限拒绝、SQL 参数防御、真实登录/角色切换/直读拒绝 |
| D14–D18 | 来源/元数据/数值失败关闭、整记录预算分页、游标并发容量上限、实际撤销与两类锁后到期竞争、显式 ROLLBACK 无可见游标/绑定 |
| D19 | **实际 COMMIT 后**由测试桥丢弃回复；API 为 UNAVAILABLE、没有自动重试，独立管理连接仍看见已提交游标，不谎称回滚 |
| D20 | 测试专用延迟约束触发器在真正 COMMIT 阶段抛错；非事务 sequence 计数证明故障确实执行，游标回滚/不发布成功。仅故障计数器临时授权，不属于候选 SQL 权限 |

开发过程未隐藏：首轮 10 passed / 10 failed，其中 7 项检出上述真实绑定清理问题；2 项新测试管理员更新漏原 fixture context，1 项延迟故障计数器缺执行角色权限。分别修新清理路径/测试构造，没有改旧 RLS 或删断言。第二轮 19 passed / 1 cancelled：原 CLI 10 秒是整文件时限，累计启动/20 次 reset/清理已到限，不是方法失败；当时 launcher 正确报告清理未确认并保留私有目录。随后只针对该新建目录核 UID/0700、两层 marker/inode、原 postmaster PID 已不存在后清理，不碰其他目录；没有把 timeout 当数据库已结算。最终保留每项 10 秒期限，文件 60 秒、外层 90 秒。复审先补锁后 Client 复查及竞争反例，后发现 count+insert 的游标容量竞态，补事务级签发锁、锁后 Session 时钟复查及针对性并发/到期反例；最终全部 20 项完整通过，各轮计数不累加。

正常运行完成后，连接/PG 服务/本次临时集群由原 harness 关闭，launcher 只在自有进程组已消失、私有父目录仅余自己的 marker 时删除父目录。异常/超时不确定时拒绝宣称清理成功，不提供扫描/删除历史目录的通用清理器。SIGKILL/宿主丢失、恶意同进程代码和全局资源静止不在保证内。

## 6. 尚未完成与继续点

1. **实际 PostgREST 集成未运行。** 网关 JWT 签发/验签、自定义 role 映射、真实暴露 schema/ACL、连接池、事务结束/强制 rollback/异常响应，以及 no-store GUC 到真实 HTTP 的传递都待验证；测试桥不是替代服务或云端等价证据。
2. **生产入口/宿主未交付。** 原适配器仍默认禁用、Node-only/256 KiB，不是可上传 Worker bundle；原始入口保证、Worker 支持、全链路成本/恢复未通过。不引入另一家宿主或改变云端唯一权威主线。
3. **真实云操作继续独立守门。** Data API 当前状态未知/未改，旧一次性元信息许可已消费，Worker20/Vercel12 仍 0。本轮无连接器、云 SQL/目标 HTTP、真实 Auth/业务/记忆/Secrets/账号/账单、外部资源/费用/部署/Ready/合并，Start/个人站点不变。
4. 下一只补真实 PostgREST/受控网关身份与入口的合成集成和相应准入决定，不再加调用器或重开泛化选型。若需真实目标更广 ACL/配置读取、API 设置/新角色/函数/Secrets/部署，先集中说明准确范围/影响/验证/失败停点并取得对应授权；本 SQL 与本地通过不代替许可。

<a id="postgrest-ci-stop"></a>

### 6.1 后续官方运行件与条件 CI 停点：未执行

用户确认聊天不接受 `.tar.xz`；此前要求下载后上传不可行，已撤回，不再让用户搬文件、改后缀或转码绕过附件限制。当前 Arena 未提供 PostgREST/Docker/构建工具；官方包的 HEAD 在 GitHub/API 端返回 302，目标分别为 `objects.githubusercontent.com` / `release-assets.githubusercontent.com`，不在本环境可访问主机范围，未跟随重定向、下载或运行。Node 原生 HEAD 曾失败，改用已存在 curl 才观察到该 302；没有把一次 fetch 失败直接当平台故障。同名 npm 包元信息指向第三方安装包装器，不当官方运行件替代，也未安装。

已核的官方候选仍为 Supabase 固定自托管配置采用的 [PostgREST v14.18](https://github.com/PostgREST/postgrest/releases/tag/v14.18)，不是实际云项目版本观察：源码 tag commit `6fafa601d13b15f9875e3a70e733ddd6f38f633e`；Linux static x86-64 asset `554580855`、4,364,832 bytes、发行元信息 SHA-256 `98de1c0be7787aea5f5e11a25f303ea0077634d6fc1000b687bfa825fd27d299`。目前只有公开元信息/配置与事务文档核对，未获取或校验发行包字节，不能写成已验真/执行。

用户通过 `postgrest_ci_scope → approve_ci_synthetic_once` 明确同意一次**有条件**仓库 CI：先只读核必要 Actions 额度/超额计费开关汇总元信息，不读账单明细或其他项目数据；只有可确认零新增费用才启动标准 Linux、最多一次/10 分钟的合成验证，不自动重跑。仅官方固定组件/新临时数据库，不使用项目 Secrets/真实云数据，不付费/升级/部署/合并，仍只当前分支/原 Draft 交付。不能把该范围转成直接云数据库/新的平台许可。

实际第一道权限核对即停止：仓库基本元信息确认私有；`GET /repos/{owner}/{repo}/actions/permissions` 返回 **403 `Resource not accessible by integration`**。故未继续请求额度/计费设置，当前免费余额/扣费防线和任务管理能力均未知。当前分支没有已跟踪 workflow，但该拒绝不证明远端所有分支/全仓库无任务；也不是用户名/密码错误或整个 GitHub 代码连接失效，不承诺简单重连能补 Actions 权限，不索取 Token。

**本次 CI 0/1，未创建/启用 workflow、触发任务、下载依赖、运行测试或创建资源。** 需先确认该仓库集成具备必要 Actions 权限（读取设置/结果，以及未来受控启动/停止能力）及零费用门槛；不能确认就保留阻塞，不绕过、不自动付费、不先推 workflow 再查费用。本次只更新本说明/PROJECT_STATE；D01–D20 是上方前置单元的真实结果，没有重跑或新增通过分数。云端/真实数据/PI-2 继续关闭，旧预算及一次性权限不转移。

上位边界：[云本决策](../../docs/architecture/PI_1_CLOUD_LOCAL_ARCHITECTURE_DECISION.md#7-后续核对精简部署但不省略必要保护)、[模块前置说明](README.md)、[PROJECT_STATE](../../PROJECT_STATE.md)。未实现写入/幂等回执/来源授权/删除与撤权防复活/独立当前头/备份恢复，整个 PI-1 不因此验收。

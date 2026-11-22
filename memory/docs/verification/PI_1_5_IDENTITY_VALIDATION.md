# PI-1.5 — 请求身份与数据库上下文隔离验证

> 已批准的合成 Act 交付；实际结果见 [JSON](pi15-validation.json)。不是 Supabase Auth、云服务或整个 PI-1 的验收。
> 设计依据：[身份/控制](../architecture/PI_1_3_IDENTITY_CONTROL.md)、[存储/安全](../architecture/PI_1_2_STORAGE_SECURITY.md)、[准入门禁](../architecture/PI_1_3_RELEASE_GATES.md)。实现及复现边界见 [identity README](../../contracts/identity/README.md)。

## 1. 授权与本次增量

用户选择 `pi15_identity_boundary_act_approval → approve_isolated_identity_act`：允许精确开发依赖 `jose@6.2.17`、临时签名材料、Arena 自有临时假 PostgreSQL、身份/上下文代码和实际测试、必要修复、固定分支独立提交、原 Draft PR 更新。只实现受信请求身份 → 受控 context → 限权数据库 read/search；不是真实登录/配对/刷新集成。云端仍只读、零新增费用，无公共端口、真实记忆、九工具、部署或合并。

前置 [PI-1.4](PI_1_4_POSTGRES_VALIDATION.md) 的管理员注入 context 只证明假定身份后的 SQL 设计，**不被重命名为 Auth**。本单元新增实际 ES256 验签，正常请求以固定 issuer/audience 公钥验签后才借连接；服务端登记把完整 issuer/subject/session 映射到 Owner/Actor/epoch/目的地。请求或 token 的附加 Owner/Actor/Grant claim 不成为权威。

新增 overlay 在新集群增加三张合成控制表、三个 nonowner/no-BYPASSRLS 角色及四个 gateway 入口。gateway 可执行受控 binder/read/search/clear，但不能直接读写受保护表、登记身份或 SET ROLE；session reader 的限定 definer 对当前 backend + xid8 + login 检查会话、token 时间、Actor/epoch/Owner 状态。新 restrictive RLS 和探针前后检查叠加于原有授权。源包/基础 SQL 保持原字节；没有对现有 Supabase 项目安装任何东西。

**TCB 限制：** gateway 及其数据库凭据受信任。数据库 binder 不验证 JWT；持有该后端能力者可传已登记身份，因此不允许向客户端暴露数据库登录/binder/任意 SQL。超级用户和同进程任意恶意代码不在该隔离保证内。SQL 检查不等于网络发送 gate。

## 2. 实际执行与计量

新增锁文件固定 `jose@6.2.17`（0 个传递依赖）；已审查实际安装 manifest 为 ESM、无依赖/生命周期脚本，并抽读本次用到的验签、claims、local JWKS 与 key generation 实现。没有执行 npm audit 或独立安全审计。此前 PG 15 包及 pin 不变。

```sh
npm install --prefix contracts/identity --package-lock-only --ignore-scripts --no-audit --no-fund
npm ci --prefix contracts/identity --ignore-scripts --no-audit --no-fund
node scripts/verify_pi15.mjs --report docs/verification/pi15-validation.json
```

最终命令退出 **0**；报告保留运行器实际 UTC 时间戳 **`2026-11-18T00:47:19.320Z` – `2026-11-18T00:47:32.300Z`**。Arena Linux x64 / UID 1001 / Node v22.22.3；实际启动 PostgreSQL **17.11 / 170011**，`listen_addresses=''`、fsync/synchronous_commit on。复用 `pg@8.23.1` 的真实一连接 pool；不是用户电脑或 Supabase 的运行结果。

| 检查 | 实际结果 | 计量限制 |
|---|---|---|
| 正式 I01–I44 | **44/44**，fail/cancel/skip/todo 均 0 | Node 身份边界方法；含 crypto-only 拒绝、catalog、实际 SQL 和明确故障注入，不说成 44 个 SQL 测试 |
| 语法 | 7 个 MJS | 包括复用 helper 与新 runner；不加成产品方法 |
| runner 对照 | **8 项**达到预期 | 三项实际破坏边界后失败；不与正式方法相加 |
| 输入完整性 | 14 个白名单源/package/SQL/runner 前后及副本一致 | 不读 data/、私有检查点或真实凭据 |
| 开发执行材料 | 16 个 manifest、46 个 JOSE webapi JS、3 个 native 文件前后指纹一致 | npm lock/integrity + 哈希不是独立供应链安全审计；未声称完整 native 库树都已 hash |
| 临时清理 | 报告 `completed` | 自有 0700 目录、Unix socket、随机假口令；无本单元 TCP listener |

开发时首次执行为 43/44：I39 发现 `BEGIN/ROLLBACK` 故障路径未将 discard 原因传给实际 pool release。已修复为无法确认事务清理时丢弃连接，断言观察新 backend PID 后才通过；没有删测试、改低预期或接受 skip。后续 stdout-only 完整执行成功；又补充请求鉴权字段在 clone 前的类型/大小检查、去掉 binder 未使用的身份表 SELECT、不可导出私钥断言等，故最终机器报告来自上述**新输入**的完整执行，未把开发重跑相加为新覆盖。

## 3. 正式方法映射

以下范围对应报告中精确的 44 个方法名；一个方法内部的多种 token/状态或 SQL 查询不另加数。

| ID | 实际验证内容 |
|---|---|
| I01–I03 | nonowner/no-BYPASSRLS/FORCE RLS catalog、实际 gateway 登录；签名 A/B 正向读；同 Owner 不同 Actor/session 不共享项目 Grant |
| I04–I06 | envelope/context/body 自报身份或未知动作被拒；已签名附加 Owner/Actor/role/Grant claim 不替换服务端登记 |
| I07–I10 | 篡改 payload、相同 kid 的错误私钥、none/HS256 混淆、自带 key/key URL/未知 header/错误 typ；无数据库借用，fetch trap 没有被调用 |
| I11–I15 | issuer/audience/数组 audience、exp/nbf/iat、必需 claim 的类型/缺失、寿命/顺序/数值边界、畸形/超长 bearer；拒绝不借数据库连接 |
| I16–I17 | 未登记、subject/session 拼接失败；刻意构造不同 issuer 下同 subject/session 碰撞，只有可信完整元组生效 |
| I18–I21 | 未过期有效签名也受 session 撤销/过期、Actor 退役/epoch 改变、Owner 隔离约束；独立 Owner 保持可用 |
| I22–I24 | scope/purpose/目的地不能扩大权限；六维限制 AND；当前 Grant 撤销和显式 deny 胜出 |
| I25–I26 | 合法空搜索不是拒绝；跨 Owner/不存在 ID 同为 NOT_FOUND；搜索不混入他人记录 |
| I27–I29 | 真实 gateway 无表 DML/DDL/角色提升；旧 API 登录不能 bind；伪造 request.jwt.claims/Owner/Actor GUC 不能建身份 |
| I30–I34 | 同 backend 的未清理 COMMIT 新事务、ROLLBACK、新 Owner 复用、拒绝后复用、bind 后另一连接提交 session 撤销再探针，都不能继承/续用旧身份 |
| I35–I36 | 实际撤掉会话元信息 SELECT 后拒绝且不泄原始诊断；给第二次绑定写加真实 CHECK(false) 后，第一笔 context INSERT 也回滚 |
| I37–I39 | 参数化搜索保持字面子串；连接获取故障无回退；模拟 BEGIN/ROLLBACK 传输失败时实际 pool 丢弃旧 backend，再成功借新连接 |
| I40–I42 | 异步前请求 snapshot；8 个 A/B 并发请求实际串行复用一个连接；可信 key 配置 snapshot、只接受 public key/唯一 kid、临时私钥不可导出 |
| I43–I44 | 成功后停用设备登记立即失去权限；read/search/缺失/拒绝不改变九张知识/权限逻辑表，正常或回滚后的 gateway 绑定不残留 |

I30 故意用受信 raw gateway 留下一条已提交旧事务记录，证明**旧记录存在仍不能继承**，不是假定每次都能清理。正常 dispatcher 删除当前记录；异常回滚也撤销本次绑定。不宣称长期 orphan 记录回收、PID/集群重建管理或生产 pool/proxy 已实现。

## 4. 8 项单列 runner 对照

| 对照 | 实际观察 |
|---|---|
| 空 inventory | `EMPTY_TEST_INVENTORY` |
| 重复方法/编号 | `DUPLICATE_TEST_INVENTORY` |
| 错误预期数 | `METHOD_INVENTORY_MISMATCH` |
| 故意 Node assertion | 子进程退出 1，runner 识别 `NODE_SUITE_FAILED` |
| 故意 skip | 子进程退出 0 仍被识别为失败，不接受跳过 |
| 在临时源码用未验签 JSON 替换 jwtVerify | 实际请求运行后退出 1；**I07/I08** 为 ERR_ASSERTION，错误 key 不再被挡住 |
| 在临时 SQL 关闭两处 session revoked 检查 | 新集群实际运行后退出 1；**I18/I34** 为 ERR_ASSERTION，暴露已撤销会话的结果 |
| 在临时 SQL 只对 gateway 放宽 xid8 gate | 新集群实际运行后退出 1；**I30** 为 ERR_ASSERTION，旧事务身份被错误续用 |

三项真实破坏必须完成相同 engine/bootstrap、44 方法均发现、无 cancel/skip/todo，且指定内容/错误边界断言失败；普通启动错误不能充数。修改只发生在自有临时副本，执行后还原并 hash，原 PI-1.4 文件不被改写。每次 child 有 90 秒/4 MiB 预算，环境白名单和进程组清理；结束后删除整个自有目录。

## 5. 发布前完整性与范围复核

提交前实际运行 fail-fast 的 Node 标准库内联检查与 `git diff --check`，结果如下；这些比较不算新的运行覆盖：

- 精确 **13 个**公开增量路径、UTF-8/换行/大小及增量凭据形状筛查通过；4 个 Markdown 的 **59 处**本地链接（含 **1 个**锚点）有效。形状筛查不是全历史秘密审计，不复制或读取私有数据。
- 新报告 14 个源输入与当前文件相同，正式 44 方法名/inventory、8 对照、7 语法及清理状态一致。**47 次**前置公开报告输入比较匹配；PI-0 的两份、PI-1.2、PI-1.4 共 **4 份**旧机器报告及 **3 份** PI-1.3 设计与父提交字节相同。前置 suites 未改动，不重跑/改写，不把比较次数当不同文件或新测试数。
- node_modules 仍忽略且无 tracked 依赖；观察不到 PI-1.5 临时根目录或该临时根下的 postgres 进程。没有启动/重新验证旧假数据网页。
- 本地有效 hook 仅为已读取的 commit-msg coauthor trailer；core.hooksPath/fsmonitor 未配置；远端 workflows 数 0，未添加/触发 Actions。PR #6 发布前为 open/draft/HEAD `1f90c72db804c06279928a0ba758ced77ebf230b`，main 为 `1ca9286275e1cb671a9501f305a8f87608c5fad9`。

本单元独立提交和原 Draft 的最终发布 SHA 以 Git/PR Commits 为准，不在文档内自填循环哈希；不改 PR #4/#5、Ready、base 或 main。暂存时逐路径列举并再次检查 whitespace/字节范围；数据库报告不为之后的文档编辑背书。

## 6. 云端准备结论与仍然阻断的事项

此前只查询必要的组织/项目元信息，没有业务行、用户列表、密钥、秘密或任意 SQL 读取，也没有 cloud write。用户确认组织为 Free，但**可用免费名额不足或未知**；不能从一个可见项目或健康状态推断已用尽或仍有名额。实际建项目权限、可建区域、独立账单/配额证据未确认。用户决定零新增费用、无硬性地域约束不等于创建许可；不通过 create_project 的 `plan:free` 参数试探额度、不自动升级，不删除/暂停/转移已有项目腾名额，不借现有项目验证。

公共官方资料（不是本账号证据）：[组织级计费与 Free 配额](https://github.com/supabase/supabase/blob/master/apps/docs/content/guides/platform/billing-on-supabase.mdx)、[API OpenAPI](https://github.com/supabase/supabase/blob/master/apps/docs/spec/api_v1_openapi.json)、[区域说明](https://github.com/supabase/supabase/blob/master/apps/docs/content/guides/platform/regions.mdx)。`create_project.plan` 在官方 schema 中为 ignored；动态区域列表不证明当前账号可建性。PI-1.5 没有新增云端调用或改变该停点。

本次仍不证明实际 Supabase 登录、PKCE/配对/刷新重放检测、注销、MFA/账号恢复、公网 TLS/Cookie/CSRF/Origin、真实目的地/客户端绑定、远程 JWKS/轮换、HTTP/raw JSON、完整 11 操作、独立治理/幂等/恢复/删除或迁移。没有网络发送最终原子屏障、生产池/代理或全故障证明；SQL 后再撤销的边界不被本次结果覆盖。

**C-01 来源、C-02 保留/退出、C-03 删除/备份残留、C-04 会话便利性、C-05 RPO/RTO 仍未批准；C-06 费用/地域仅部分澄清。** 不以本次 synthetic session 1 小时/token 300 秒替代真实产品决定；R-01..08 不整体通过、未进入 PI-2。已有九工具与 JSONL 的同文件 append 权威、跨文件冲突 MEMORY_CONFLICT、拒绝一切跨文件更新行为不变；不重读已耗尽单次权限的真实记忆/私有检查点。没有部署、Ready、合并、main 推送或对 PR #4/#5 的修改。

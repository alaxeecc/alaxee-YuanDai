# 真实 PostgREST 读取链路：一次性合成 CI

> 当前状态：`CI_ADMISSION_BLOCKED_NO_RUNNER_WORKFLOW_DISABLED`。按用户新答复“允许”执行了第二次、独立的一次性尝试：[run 44691676945](https://github.com/alaxeecc/Alaxee-Personal-Intelligence/actions/runs/44691676945) 为 completed / failure，原生 annotation 明确 job 因计费／限额准入问题未启动。**本次许可已用 1/1，runner 分配 0、执行步骤 0、P01–P12 未运行。** 具体是何种账号限制未获证实，不能将通用提示当付款失败或额度耗尽的确诊。workflow 已回读 `disabled_manually`；不重跑、不加付款方式／预算、不换资源。
>
> 前次历史：run `44689907917` 因我写的完整提交说明比较不兼容自动 Co-authored-by 而 skipped，runner/步骤同为 0。两次各有明确许可，没有自动续跑；原 D01–D20 证据不改写、不累计分数。
>
> 本轮仓库修复：[P10 原始头数组的 Host 缺失／假阳性](#http-wire-host-fix)已复现并修正，本地无数据库 HTTP 组件 **H01–H04 4 passed**；不等于 P01–P12 或 TLS/PostgREST 通过。本轮没有触发第三次 CI、安装依赖或启动数据库。
>
> 后续准入复核：[托管 Supabase 的签发／配置差异及一次新获批目录读取](#hosted-admission-review)已收口。候选角色／schema／函数尚不存在，托管实际事务配置仍未知；原生 Auth Hook 有公开源码依据，但不是原双签名根夹具的直接替换。**新只读许可已用完；没有启用 Hook、创建身份／对象、开启 Data API 或接通服务。**

## 1. 准入依据与一次性边界

用户既有 `postgrest_ci_scope → approve_ci_synthetic_once`：零新增费用后，一次标准 Linux job，最长 10 分钟，不自动重跑；只用官方固定运行件和新临时合成库，不用项目 Secrets / 真实云数据，不付费、升级、部署或合并。

用户随后从账号页面确认：本仓库允许 Actions；连接对应应用已有 Actions / workflows 读写权限。之前 403 所需的是查询仓库开关的 Administration read，不再要求扩大管理权限。页面权限不是已执行写操作的证据，不用无效 dispatch / cancel 请求试探。

用户最后明确 **Free，未设置付款方式**；所报金额是已经使用的免费用量，不是剩余额度，本报告不记录金额/付款细节。[官方无有效付款方式的超额规则](https://github.com/github/docs/blob/224ef8cce5fedf0d20ff67b9a33e3f4a572b32fc/data/reusables/billing/default-over-quota-behavior.md)为包含用量用尽即阻止使用。因此零新增付费有依据，**不等于还有可运行余额**。只尝试一次；若配额阻止或任务失败，不加付款方式/预算、不换资源、不自动重跑。没有请求私人账单或其他项目用量。

## 2. 组件、传输与不变部分

- [一次性工作流](../../../.github/workflows/memory-postgrest-once.yml)：配置标准 `ubuntu-24.04` x64，一个 job / 10 分钟；只固定 Arena 分支的指定提交标记 + 工作流路径 push，无 PR / schedule / workflow_dispatch / workflow_run / matrix / retry。第一次 skip 后已停用；采用允许自动 trailer 的标记前缀 + checkout 后精确 subject 核对，每次独立许可绑定独有标记/事件 before-SHA，后续 push 不能继承旧许可；本次新批准与结果见 §5。不是持续 CI 或 main 上线。
- 官方 `actions/checkout@11bd71901bbe5b1630ceea73d27597364c9af683`（v4.2.2）和 `actions/setup-node@49933ea5288caeca8642d1e84afbd3f7d6820020`（v4.4.0）；运行 Node **22.22.3**。runner 标签不是不可变整机镜像证明。
- 官方 [PostgREST v14.18](https://github.com/PostgREST/postgrest/releases/tag/v14.18)，源码 `6fafa601d13b15f9875e3a70e733ddd6f38f633e`；发行包 4,364,832 bytes、SHA-256 `98de1c0be7787aea5f5e11a25f303ea0077634d6fc1000b687bfa825fd27d299`。CI 必须核大小/完整包 hash/唯一成员后才解包执行；[官方打包定义](https://github.com/PostgREST/postgrest/blob/6fafa601d13b15f9875e3a70e733ddd6f38f633e/.github/workflows/release.yaml)匹配单个 `postgrest` 文件。不是 npm 同名第三方包装器，也不是实际 Supabase 托管版本观察。
- 原 lock 固定的 PostgreSQL **17.11** / `@embedded-postgres/linux-x64@17.11.0-beta.19`、`pg@8.23.1`、SDK **2.119.0**、jose **6.2.17** / API 校验器保持。仅对四个必要包目录 `npm ci --ignore-scripts --no-audit --no-fund`；不执行 vendor install scripts，不更新 lock。
- 稀疏工作树仅必要 `services/memory-api` / 三个 contracts 目录，不扫描运行数据。使用 GitHub 原生临时 **contents:read** job token，不引用项目 Secrets；测试子进程白名单环境不继承该 token。无上传 cache/artifact；npm 本地临时下载缓存随 runner 消失，不是 Actions cache 上传。

新增 [postgrest-fixtures.mjs](postgrest-fixtures.mjs)、[postgrest.test.mjs](postgrest.test.mjs)、[verify-postgrest.mjs](verify-postgrest.mjs)。原 adapter、SQL overlay、PG/身份 fixture、校验器、旧 runner、lock 和历史报告不改。仍默认关闭、只读两操作、256 KiB 响应 profile，其余九操作不开放。

实际待验路径是：原用户 ES256 验签 / 严格请求 / 官方 SDK → **真实 TLS + HTTP/1.1** 的测试专用转发入口 → **真实 PostgREST HTTP** → 新临时 PG 单函数 / 事务 → 原严格 DTO 校验。HTTP/TLS 都绑定私有 Unix socket，TLS 使用当次生成/销毁的自签合成证书，客户端必须验证指定 CA 和精确 hostname；不关闭 TLS 验证、不公开端口。自定义 fetch 只把固定逻辑 HTTPS origin 映射到该 socket，把真实完整 HTTP 字节转成 Response，不注入 SQL 成功响应。

该测试入口只作固定路径/方法/头/完整有界正文转发，**不是生产 Memory API listener、Cloudflare ingress、Supabase Kong / Data API / 实际用户接入保证**。公网入口的原始头边界、平台 TLS/代理及全局限流仍未验收；不能用本测试覆盖此前冻结的 Node/Worker 入口证据。

PostgREST 固定：`authenticator` 登录，仅 gateway role 可 SET；独立临时 ES256 网关签名 key / 指定 audience / 不设 anon；只暴露候选 schema、禁 DB 配置/通知通道、连接池 1、事务 `commit` 不允许请求覆盖。用户与网关 key 分离且不导出私钥；SQL 的实际登录/事务角色 guard 必须通过，不人为模拟 SET ROLE / COMMIT。

## 3. P01–P12 验收与证据口径

| 方法 | 要验证的边界 |
|---|---|
| P01 | 真实 PostgREST 拒绝错误签名、过期/错误 audience/用户 key 的网关 JWT、不可 SET 的现有角色、无凭据；无匿名回退 |
| P02 | 原 SDK 经真实验证 TLS/HTTP 取精确存储 Record，实际 no-store / 完整响应，非手写 DTO |
| P03 | 响应后可见的持久游标、跨 adapter 分页；同一 PG backend 复用且 Owner 切换/三类绑定清理，不继承前次授权 |
| P04 | 实际 schema 选择、基表/私有 executor/旧 binder 的 HTTP 不可达 |
| P05 | 同一未过期用户 JWT 在当前 Session/Client/Grant 撤销后拒绝 |
| P06 | SQL 不接受额外 Owner 身份断言、目的地授权；原严格 decoder 不让自报 Owner 穿过 adapter |
| P07 | 配置 `commit` 下 Prefer rollback 不覆盖，GET 不可执行 POST-only profile；不是函数自报提交 |
| P08 | 延迟事务结束约束故障经真实 PostgREST 返回 HTTP 失败，不发布成功/游标；不单凭 SQL 返回证明提交 |
| P09 | 真实 PostgREST 成功完整返回后测试入口丢 HTTPS 回复：UNAVAILABLE / 游标已提交 / 一次发送、无重试，不捏造回滚 |
| P10 | 测试入口拒绝改路径/query、schema、Prefer、Forwarded、重复 profile，不转发上游 |
| P11 | 默认关闭、过期用户 JWT、非法操作在真实 HTTP 前拒绝 |
| P12 | 缺可信 CA / 错 hostname 的 TLS 失败，正确 TLS 正例，不降级验证 |

P08/P09 是明确故障注入，不是自然网络事故或任意平台配置证明。函数内 gate 仍不能证明任意 COMMIT / 发送延迟后的授权当前性；`synthetic_only` authority 不提供独立恢复域、备份/恢复、旧云执行者排除或真实服务许可。

测试进程网络 tripwire 只放行当次新 PG / HTTP / TLS Unix socket；不是 OS 防火墙，PostgREST/PG/runner/管理员仍在 TCB。启动 OPTIONS 探针是有界 readiness，不是重跑 suite。新 runner：每项 10 秒、文件 120 秒、外层 150 秒；私有 HOME/TMPDIR、进程组、退出/目录 inode/marker/无残留核对；不确定则保留保护而不乱删。

结果输出为 TAP 和有界 `POSTGREST_SYNTHETIC_RESULT` 原生 Check annotation，仅合成版本/hash/计数/清理状态，不含请求/凭据正文。这样可从 `api.github.com` 读取证据，不为日志包跳转另开网络域/追加写权限/上传产物。没有把代码静态存在写成运行通过。

## 4. 前次第一次尝试与停点（历史）：未执行测试

- 本地：`node --check` 三个新 MJS、`git diff --check`、原两个 workflow shell block 的 `bash -n`、两项 launcher 拒绝控制（非 CI / attempt=2）、7 路径/12 方法/本地链接/原 SQL 及历史正文/原 PR 正文 hash 保持检查通过，标记 `POSTGREST_ONE_CI_PREPARE_QA_PASS`。环境无独立 YAML parser/actionlint，未为此安装依赖；限定静态核对没有覆盖平台自动追加 trailer 的真实输入，不能因此声称工作流已实际通过。旧 D01–D20 / R01–R16 不重跑。
- 唯一触发提交：`6e7acdaa2d1bb21cff8ea82dd427eb03e20de778`，父 `466082d1eeb247d563358a2e95fd4244ab92f78e`。7 路径、+642/-6；新增实现与静态证据，不是 PostgREST 执行通过。
- [实际 run 44689907917](https://github.com/alaxeecc/Alaxee-Personal-Intelligence/actions/runs/44689907917)：`event=push`、`run_attempt=1`、`status=completed`、`conclusion=skipped`、head SHA 精确匹配。
- Workflow `424704588`；job / check `136132961953`：`conclusion=skipped`、`runner_id=null`、`runner_name=null`、`steps=[]`，check annotations 为空。**没有分配 runner、安装依赖、下载/校验发行包、启动 PG/PostgREST/TLS 或执行 P01–P12**。真实运行件摘要/镜像/协议/事务结果均未观察；不能将 skip 当测试通过或配额耗尽证明。
- 根因：job `if` 误将完整 `head_commit.message` 与仅含 subject 的字符串精确比较。该 run 元信息显示平台已自动附加 Co-authored-by trailer，原比较实际为 false；这属于我的触发条件兼容性缺陷，不是用户设置/付款问题，也不是 SQL 或 PostgREST 的失败结果。
- 已执行该唯一 workflow 的 disable PUT 并 GET 回读 **`disabled_manually`**；证明这次实际停用控制可用，不再把 Actions 管理权限全记未知。未 re-enable / rerun / dispatch，未创建第二次任务。
- 仓库修正：job 门保留固定仓库/分支/attempt=1，改为标题标记前缀，checkout 后另核精确 git subject；增加原 `before=466082d…` 事件绑定，避免后续 push 继承旧执行授权。以本次真实含 trailer 的提交及错误标题/后缀、后续 before、attempt=2 做 **7 项有界本地条件回归**，三个 shell block 的 `bash -n`、历史/SQL/PR 正文保持及 run/job/停用回读均通过，标记 `POSTGREST_SKIPPED_ATTEMPT_CORRECTION_QA_PASS`。这些只是条件/脚本/交付检查，不是修正版 CI 或 P01–P12 运行。

**本次尝试计 1/1，实际 job 执行 0、P01–P12 执行 0。** 虽未分配 runner，也不借此自动续发第二次尝试；实际运行修正版须用户另行明确允许一次，然后使用新标记/事件绑定。不会要求再次说明已有 Free/无付款方式事实，若条件有变化再重新核对零费用边界。

<a id="second-explicit-attempt"></a>

## 5. 用户明确允许后的第二次尝试：准入阻止、未启动 job

- **许可与提交：** 用户的“允许”只续给本次一次尝试，原 no-Secrets / 合成数据 / 零费用 / 10 分钟 / 不自动重跑限制不变。触发提交 `3d99f22e95486e2b18e8d8a8ebdafcd9dfd3f38c`，父 `8da034eb7255f8609c716ac9d8b131f035ea5936`；4 路径、+24/-14。marker/concurrency/launcher sentinel 一致更新为 `pi1-postgrest-synthetic-02`，事件 before 绑定该父提交，仍拒绝 run_attempt≠1、允许自动 trailer 后核精确 subject。fixture、P01–P12、原 SQL / SDK / 依赖 / lock / 旧证据不变，launcher 只改 sentinel。
- **实际准备验证：** `node --check services/memory-api/verify-postgrest.mjs`、`git diff --check`、三个 shell block 的 `bash -n`、含上次真实 trailer 输入的 7 项条件回归、非 CI / attempt=2 两项 launcher 拒绝控制、四路径范围/逐字节变更限制/原历史正文/本地链接/原 PR 正文 hash 检查通过：`POSTGREST_SECOND_EXPLICIT_ATTEMPT_PREPARE_QA_PASS`；暂存字节核对 `SECOND_EXPLICIT_ATTEMPT_STAGED_BYTES_PASS`。没有独立 YAML/actionlint，没有运行旧 D/R suites 或新 P suite；条件回归不是平台运行通过。
- **实际启用与一次 push：** 对唯一已有 workflow `424704588` 执行 enable PUT，GET 确认 active、远端仍为父提交后，只推送一次新标记提交。未调用旧 run 的 rerun / dispatch API。
- **实际 run：** [44691676945](https://github.com/alaxeecc/Alaxee-Personal-Intelligence/actions/runs/44691676945)，head 精确为 `3d99f22…`，event=push / run_attempt=1 / completed / failure。job/check `136138716961`：runner_id=0、runner_name 为空、steps=[]。check 只有 1 条 failure annotation，summary/text 为空，没有 `POSTGREST_SYNTHETIC_RESULT`。

平台原文（通用文案，不是实际付款记录）：

> The job was not started because recent account payments have failed or your spending limit needs to be increased. Please check the 'Billing & plans' section in your settings

- **能确定／不能确定：** GitHub 在 runner/job 执行前拒绝了本次计费／限额准入；不是原来的 subject 条件 skip，也不是 PostgREST / SQL 测试失败。该提示不能区分账号的具体限制，不能据此声称付款失败、剩余额度为零、用量金额代表余额或用户设置错误。不重新索取已确认的 Free/无付款方式、私人账单或其他项目数据，不更改付款方式/预算/应用权限。
- **实际执行仍为零：** 没有 checkout/setup-node、npm 安装、发行包下载/核验/执行、PG/PostgREST/TLS 启动或 P01–P12 测试；没有这次运行件 hash/池化/事务/网络结果或清理通过证据。没有本次新测试资源需要删除，也不对既有云资源/其他进程声称全局静止。
- **实际停用：** 观测后执行 disable PUT；紧接的首个 GET 仍为 active，未把写请求成功冒称停用。后续独立 GET 已确认为 **disabled_manually**，updated_at=`2026-11-20T06:59:57.000Z`（平台记录）。不再 enable / rerun / dispatch / 自动追加尝试；原 before-SHA 也不允许后续提交继承本次许可。

| 独立许可 | 触发 run | 结论 | runner / 步骤 / P 测试实际执行 |
|---|---|---|---|
| 第一次 1/1 | 44689907917 | skipped，原触发条件缺陷 | 0 / 0 / 0 |
| 用户再次“允许” 1/1 | 44691676945 | failure，执行前计费／限额准入阻止 | 0 / 0 / 0 |

结果回填检查 `POSTGREST_SECOND_ADMISSION_BLOCKED_DOCS_QA_PASS`：三份文档范围/本地链接/原 SQL 与 STATE 历史正文保持、run/job/唯一 annotation/总 run 数 2/实际停用回读及原 Draft PR 正文 hash 均通过；源码与工作流不再改动，不运行 P suite 或旧测试。

本工作流总 run 数为 2，两次均未实际执行合成测试。当前没有第三次许可，不再通过盲目触发探测余额/条件；先停在此处，不自动改用真实 Supabase、其他宿主、用户电脑或旧 Worker/Vercel 许可。若将来继续，须有零新增费用且确实可用的执行条件及对应新许可；这不是要求添加付款方式或注册新平台。结果回填只改文档，沿用原 Draft PR #6、保留原正文、固定分支提交；不创建可部署服务。

<a id="http-wire-host-fix"></a>

## 6. 后续仓库修复：P10 原始头数组假阳性（本地 HTTP 组件，不是 P 测试通过）

用户“继续”按既有低风险仓库开发／定向验证／同分支原 Draft 交付委托执行，不续用已消费的 CI／元信息许可，不把执行前阻止改称运行通过。当前分支父提交 `985a32de739c703d7221c9852a460ecc8db2d8db`。

### 实际缺陷与修复

原 `wire` 只在 object headers 分支补 `Host`；P10 构造的 raw headers 数组没有 Host，测试入口本就会因此返回 400。仅断言重复 profile 的请求为 400，就可能未验证到重复 profile 拒绝。之前未运行的 P10 不能因此获得证据。

已只读核对 [Node v22.22.3 固定源码](https://github.com/nodejs/node/blob/fdfa0ff0dbaf0fbf4d7d6d89a2ab807f3177fa5c/lib/_http_client.js#L347-L397)：Host 自动补齐位于非数组分支。该文件 Git blob `68fec845695f2675ee3441cbbfcfc2580d139100`、SHA-256 `fc823a6d03e784b731c04746854ff087b956a9d1fe2d228b7c016afbc8a1352e` 均核对；这是源码依据，不代替下面的实际复现。

- 从现有 fixture 提取同一段收集完整 HTTP 字节的函数至 [postgrest-http-wire.mjs](postgrest-http-wire.mjs)，fixture 实际调用它；模块只定义测试函数，不读环境、不监听、不连 DB。原 owned-socket allowlist、严格 CA/hostname、9 秒请求期限、完整响应／同一字节上限／固定错误行为不变。
- raw array 缺少 Host 时补一次；大小写不敏感保留显式 Host，保留其他原始顺序／重复头，不修改调用方数组，不把重复 profile 合并成成功。object headers 行为保持。
- P10 现在必须让**同样的合法 raw array 先返回 200／完整且精确的真实记录**，再只追加重复 Content-Profile，要求 400 且上游 trace 不增加；其他拒绝路径仍要求上游 0。该 P10 源码已修正，**整条 P suite 仍未执行**。
- 新增 [postgrest-http-wire.test.mjs](postgrest-http-wire.test.mjs)，只用 Node 标准库、一个自有 0700 临时目录／0600 Unix HTTP socket，无数据库／PostgREST 二进制／TLS 证书／TCP 端口。响应只是明确的 HTTP probe 文本，不伪造 SQL、Record 或云服务成功。

### 实际验证及范围

- **修复前复现：** 原 header 分支原样提取后运行 H01/H02，结果 **1 passed / 1 failed，exit 1**；H01 实际收到 `400 !== 200`，证明缺 Host 会破坏合法 raw-array 正例；显式 Host 的 H02 已通过。不是原 P10／数据库失败。
- **修复后：** 四个改动／新增 MJS 的 `node --check` 通过；以下新组件测试 **H01–H04：4 passed，failed/cancelled/skipped/todo 全 0，exit 0**，`duration_ms=138.988049`，Node 实际版本 v22.22.3。

```sh
NODE_OPTIONS= NODE_DISABLE_COMPILE_CACHE=1 node --test --test-reporter=tap --test-timeout=5000 services/memory-api/postgrest-http-wire.test.mjs
```

| 本地方法 | 实际检查 |
|---|---|
| H01 | 缺 Host 的 raw array 被补且只有一个 Host；合法请求实际到达 HTTP handler、完整返回；调用方数组不变 |
| H02 | 显式混合大小写 Host 保留；合法对照成功，再以实际到达 handler 的两个 profile 拒绝，不能只凭缺 Host／解析错误满足断言 |
| H03 | 提取后仍拒绝 Content-Length 未收完整和超过收集预算的响应，不补造完整性 |
| H04 | 未列入自有 allowlist 的 Unix socket 在发送前拒绝 |

修复前／后的各次测试均 `cleanup_confirmed=true`、connections=0、network_denials=0、parser_errors=0；只在关闭自有 server/连接并核目录 inode/owner/marker/仅剩 marker 后删除自有目录，恢复测试进程的 connect/listen 钩子。不对其他进程或云资源声称全局静止。tripwire 不是 OS 隔离。

交付检查 `POSTGREST_HTTP_HOST_FIX_BOUNDED_QA_PASS`：六路径／有限本地链接／STATE 与两次 CI 报告历史／原 PR 正文保持通过；将新 wire 主体按提取差异逆向比对，除 header 修复外与原函数逐字相同，fixture 启动与 CI guard 不变；只加强 P10，P01–P09/P11–P12 原字节保持，工作流仍停用／总 run 数 2。

本轮未更改／执行生产适配器、SQL、PG/身份 fixture、API/验签契约、依赖/lock、CI workflow/launcher 或旧 D/R suites、冻结报告；没有取得／执行 PostgREST，没有 TLS／COMMIT／云端验收。工作流继续 disabled_manually，总 run 数仍为 2，原两次 CI 记录不改。修掉假阳性是同一集成单元内的仓库缺陷修复，不是越过真实集成阻塞或进入 PI-2。

真实 Supabase / Worker / Vercel / Secrets / 部署 / Ready / 合并 / PI-2 继续关闭；旧 Worker20 / Vercel12 不转移，此前元信息许可已消费。独立加密备份/恢复、完整十一操作和长期总成本不由本 CI 解决。

[前置 SQL 证据及准入历史](SQL_READ_BACKEND.md) · [模块边界](README.md) · [PROJECT_STATE](../../PROJECT_STATE.md)

<a id="hosted-admission-review"></a>

## 7. 托管准入复核：签发／配置差异与一次新获批目录读取

**结论：`HOSTED_ADMISSION_NOT_ESTABLISHED`，不是已接通，也不是证明 Supabase 不支持。** 原候选尚无真实签发／托管配置依据；本地可自行配置的两套签名根、唯一可切换角色和事务参数，不能外推为托管项目现状。保持既有云端主线，不导入项目签名私钥、不用 service_role 代替专用网关、不直接拿实验 SQL 上云。

### 7.1 本次独立批准及实际读取边界

公开资料复核起初只读仓库／第一方公开源码，不延用此前元信息或两次 CI 许可。提出具体缺口后，用户选择 **`hosted_rpc_admission_metadata_read → approve_hosted_metadata_once`**，新批准一次限定读取：基本列表唯一定位原专用项目、目标基本信息，以及最多 **1 条系统目录 SELECT**。这不是 Auth Hook／账号／签名 key／Data API／ACL／部署批准。

实际依次执行 `list_projects`、只对唯一匹配且与 Start 分离的目标 `get_project`、`execute_query` 各 1 次。最后一项为一条 WITH…SELECT，只查询已知候选命名空间／函数／五表的系统目录、七个相关角色及其权限、限定默认授权和 14 个白名单参数；返回 1 行聚合元信息，无错误、无追加／重写查询。涉及 `pg_roles`、`pg_auth_members`、`pg_namespace`、`pg_proc`、`pg_class`、`pg_default_acl`、`pg_db_role_setting`、仅用于当前库范围定位的 `pg_database` 及只读权限／设置函数；不取角色密码、函数正文、策略表达式或 Auth／业务表行。

**本许可已用完。** 未读真实用户／会话／记忆、完整 Auth 配置、JWT／JWKS／签名 key／Secrets、日志或账单；未进入 Start 内容。没有业务 REST/RPC 端点探测、DDL/DML、改配置、创建资源、费用或部署。这里只保存不含实际项目 ref／host／组织 ID 的汇总，不保存连接器原始输出。目录 SELECT 是一次实际云数据库读取，不能写成“云端／数据库访问 0”；不计入、更不续用旧 Worker20／Vercel12 或 CI 额度。

### 7.2 实际观察与不能推断的结论

| 本次实际结果 | 影响与边界 |
|---|---|
| 管理元信息 `ACTIVE_HEALTHY`、PG `17.12.0.000`；目录 `server_version_num=170012` | 不是套餐／费用、Auth/PostgREST 版本、持续可用性或恢复证明；不修改固定 PG17.11 合成夹具 |
| `pi1_memory_rpc_gateway_v1`／`pi1_memory_rpc_executor_v1` 不存在 | 专用凭据角色和受限 executor 尚未落地；不存在的角色 flags=null 不算最小权限通过 |
| 三个 `pi1_memory_rpc_{v1,private_v1,control_v1}` 候选 schema 均不存在；八个具名候选函数、五个具名控制表匹配数均 0 | 当前不能接通；schema owner=null、对象权限数组空是无对象／不适用，不是 ACL 验收。不是全项目空库或其他入口已排除 |
| `authenticator` 可登录、NOINHERIT，无 superuser／BYPASSRLS／建库／建角色／replication；对 `anon`、`authenticated`、`service_role` 三条直接成员边为 SET=true、INHERIT=false、ADMIN=false，范围内其他直接授予角色数 0 | 与本地“仅可 SET 专用网关角色”的夹具不同。这是已有平台权限，不擅自 REVOKE，也不代表任意请求能任选角色；实际 JWT 验证和对象权限仍是边界 |
| `service_role` 的 BYPASSRLS=true | 不能为了省签发工作把它交给 Memory API 作为专用网关替代；更不能交给客户端／模型 |
| `postgres` 创建者的全局函数默认 ACL，以及其 public schema 的函数／表／序列默认 ACL，返回项仅该创建者；共 4 行 | 这是该创建者的默认值，不代表所有既有对象或其他创建者。不得把官方默认示例当目标实际值，也不凭这 4 行宣布全库安全 |
| `supabase_admin` 在 public schema 的函数／表／序列默认 ACL 共 3 行，包含对 anon／authenticated／service_role 的 EXECUTE、表权限、序列权限等授予 | 默认权限依赖创建者和 schema。不是已有表数据暴露／RLS 绕过的证明；未来专用 schema、受限 owner、显式对象 ACL 仍必须核对。不照抄文档中面向三内置角色的 GRANT ALL 示例 |
| 14 个白名单 `current_setting(name,true)` 全为 null；限定全局／当前库及相关角色的持久白名单设置行数 0 | 只说明此次连接会话与该目录范围无这些值，**不是托管 PostgREST 的实际参数为空／采用默认／可任意改动**。文件、平台环境或其他配置来源未观察 |

参数白名单完整为 `pgrst.db_schemas`、`pgrst.db_extra_search_path`、`pgrst.db_pre_request`、`pgrst.db_pre_config`、`pgrst.db_tx_end`、`pgrst.db_anon_role`、`pgrst.db_config`、`pgrst.db_channel_enabled`、`pgrst.db_pool`、`pgrst.db_pool_max_idletime`、`pgrst.db_pool_max_lifetime`、`pgrst.jwt_aud`、`pgrst.jwt_role_claim_key`、`pgrst.jwt_cache_max_entries`。未查询 JWT secret／JWK、数据库连接串或未筛选的 setconfig。默认 ACL 的缺行不等于拒绝；按创建者的全局默认与 schema 附加项共同解释，仍不能代替现有对象的有效权限。

Data API 的开关／实际暴露列表、实际 PostgREST 版本／事务结束与偏好覆盖、完整旧入口排除、真实 Auth 当前性均仍未知且未改。不拿 healthy、候选对象缺失、参数 null 或公开 compose 配置去补这些事实。

### 7.3 网关签发：找到原生候选，但不是双签名根的等价证明

已核固定 Supabase 文档 [`signing-keys.mdx`](https://github.com/supabase/supabase/blob/d7ead91b9fb4de21a077cc31323fe6e7f34caceb/apps/docs/content/guides/auth/signing-keys.mdx#L150-L211)及 [JWT 说明](https://github.com/supabase/supabase/blob/d7ead91b9fb4de21a077cc31323fe6e7f34caceb/apps/docs/content/guides/auth/jwts.mdx)：托管签名私钥不可导出（legacy shared secret 情形另论）；自行签发的文档路线是导入自有 signing key 等受信任配置。publishable routing key 不是任意专用 role 的签发器；API key 的内部令牌也不能据此当可提取的网关 JWT。**当前宿主不应持项目签名私钥的约束不变**，不生成／导入／轮换 key，不回退 legacy secret 或 service_role。

[Custom Access Token Hook 文档](https://github.com/supabase/supabase/blob/d7ead91b9fb4de21a077cc31323fe6e7f34caceb/apps/docs/content/guides/auth/auth-hooks/custom-access-token-hook.mdx)包含修改顶层 role 的例子，但输入 schema 枚举 anon/authenticated，单看输入枚举不足以判定输出受限。进一步只读核对官方 Auth **v2.197.0 → `4eee58f296d9698a1c2c0ae14d7a0b379c7622d3`**：

- [`GenerateAccessToken`](https://github.com/supabase/auth/blob/4eee58f296d9698a1c2c0ae14d7a0b379c7622d3/internal/tokens/service.go#L670-L759)要求 session，调用 Hook、校验输出，再用 Auth 的同一 `config.JWT` 签名；不是把签名私钥交给 Hook 或 Memory API 宿主。
- [输出校验 schema](https://github.com/supabase/auth/blob/4eee58f296d9698a1c2c0ae14d7a0b379c7622d3/internal/tokens/service.go#L1004-L1095)把 role 定义为 string，未限制为那两个输入枚举。**这一固定源码存在自定义 role 输出路径**；未运行 Auth，也不知道目标部署版本，不能冒称目标已启用／已成功签发。
- [Hook 列表](https://github.com/supabase/supabase/blob/d7ead91b9fb4de21a077cc31323fe6e7f34caceb/apps/docs/content/guides/auth/auth-hooks.mdx)列出该 Hook 的 Free/Pro 可用性；不证明实际项目权益、整套长期运行／恢复免费或授权变更可直接执行。选取该 Auth tag 的依据只是同一固定公开 compose 引用，不是目标版本观察。

**工程判断：** 原生 Auth Hook 值得作为不把项目签名私钥放到宿主的候选，但当前不能直接采用，至少有三个实质差异需要集中审查：

1. **信任根不同。** 当前 P01 用两套临时 key，并要求“带网关 role、由用户 key 签”的 token 返回 401；原生 Hook 路线由项目 Auth 签网关与用户 token，不天然拥有两个隔离签发根。不同 role／不同 bearer 不等于不同签名根。若该差异不可接受，Hook 不是合格替换；不删 P01 或把 401 改成 403 来追认通过。若未来获准采用新的具名 profile，须证明普通用户无法获得／伪造网关 role，并单独验证现有保证的映射。
2. **需要受控服务身份，不是给用户加特权。** 专用非人类主体、可信登记／allowlist、失败关闭及 Hook 对其他登录的影响均待设计。角色来源不能相信可由用户编辑的 user_metadata 或请求字段；不直接把文档中 app_metadata 示例当完整权限方案。创建该主体／Auth 会话或启用 Hook 都不在本次只读许可内，也不要求用户注册另一平台。
3. **凭据生命周期未实现。** 短期 access token 的取得、refresh 凭据安全托管／并发轮换／失联处理、撤销传播，以及同一 RPC 在信任 `p_identity` 前检查网关当前登记／epoch 的方式仍缺。当前 SQL 仅有候选事务角色 guard，不存在已交付的网关 session 撤销 gate；不能把停刷新或短 TTL 宣称为未过期 JWT 即时失效，更不能把网关 subject 当调用用户或 Owner。

上述是需要明确决定的安全／Auth 变化，不是既有架构已获替换、已创建账号或可以开始云试跑。

### 7.4 托管配置：已有部分官方配置面，仍不能复制本地运行参数

- [自定义 schema 文档](https://github.com/supabase/supabase/blob/d7ead91b9fb4de21a077cc31323fe6e7f34caceb/apps/docs/content/guides/api/using-custom-schemas.mdx)说明 exposed schemas 与 schema/object grants 都需要配置。它不证明目标当前开关／暴露面；Content-Profile 也不能替代权限。没有添加 schema、开启 API 或照搬 GRANT ALL。
- [官方 pre-request 文档](https://github.com/supabase/supabase/blob/d7ead91b9fb4de21a077cc31323fe6e7f34caceb/apps/docs/content/guides/api/securing-your-api.mdx#L285-L318)有 authenticator 的 `pgrst.db_pre_request` 与 reload config 示例，证明存在部分数据库配置机制，不证明任意本地环境变量都能在托管中设置／即时生效。全局 pre-request 还影响其他 Data API 请求，不自动把它作为当前实现。
- 固定公开 [Management API v1 OpenAPI](https://github.com/supabase/supabase/blob/d7ead91b9fb4de21a077cc31323fe6e7f34caceb/apps/docs/spec/api_v1_openapi.json)的 `/v1/projects/{ref}/postgrest` GET 响应类型 **`PostgrestConfigWithJWTSecretResponse_Output` 含可选 `jwt_secret` 字段**。本次不获准读秘密，所以**没有调用该真实接口，更没有先取完整响应再只显示安全字段**。连接器也没有提供已限定的 PostgREST 配置读取工具；未借完整 Auth 配置、密钥列表或业务端点补探。
- 同一规范的 PATCH 仅列 `db_schema`、`max_rows`、`db_extra_search_path`、`db_pool`、`db_pool_acquisition_timeout`、`db_pool_max_lifetime`、`db_pool_max_idletime`；未列本地使用的独立 JWT 信任根／audience、`db-config=false` 或 `db-tx-end`。这只限定已核公开接口的证据，不证明平台所有其他配置途径都不可能；没有调用 PATCH。
- 固定 [PostgREST 14.18 配置源码文档](https://github.com/PostgREST/postgrest/blob/6fafa601d13b15f9875e3a70e733ddd6f38f633e/docs/references/configuration.rst#L516-L543)把 `db-tx-end` 默认列为 commit、**Reloadable=N**，另列可允许客户端偏好覆盖的模式。不能拿上游默认当目标有效值，也不能以一次 ALTER ROLE／NOTIFY 推定已切换。完整 HTTP 200、no-store、真实事务提交、延迟故障与丢回复处理仍须对应实际托管 profile 的证据；SQL 函数自报或本地组件通过均不补足。

> 后续[原生当前性／配置准入复核 §6.3](MANAGED_GATEWAY_CANDIDATE.md#native-admission-review)发现：同一固定版本的数据库配置名单、运行配置重载与每请求读取代码包含 `db_tx_end` 处理路径，与上述文档 Reloadable=N 标注存在不一致。保留“文档标 N”的原始观察，但不能据此断言托管不可重载，也不能反向断言目标已生效；实际目标版本／有效值／覆盖路径仍缺依据，没有执行配置写入或重载。

关键公开文件均按固定 ref 核 decoded size／Git blob SHA-1 并计算 SHA-256，内容只在内存阅读，未安装／执行／提交供应商源码。便于复核的核心摘要：

| 文件 | bytes | SHA-256 |
|---|---:|---|
| Supabase `auth/signing-keys.mdx` | 32011 | `461f73cbd2df9b57ef82fd3a6b0ee14f8c9fcbf60a187c892f9d9952937484bc` |
| Supabase `auth/auth-hooks/custom-access-token-hook.mdx` | 14731 | `7fb9bd7c0cb47cdefdd1125cb08eb25a7d7cf4f9af7d16ee0c282dc9fa13a563` |
| Auth `internal/tokens/service.go` | 38240 | `03f7185ad7055dee171b03aac2076203635409fcc314dc987f880626aefcd8e9` |
| Supabase `spec/api_v1_openapi.json` | 558388 | `ce6e8d89f6c701f65bbb5dc6c3a1ad7fbfe6450260fcc9e775952b2faf492868` |
| PostgREST `docs/references/configuration.rst` | 31803 | `448a01aa39a70e02a6f844bd979eb6156cdb9f9bdf2875afe95dbde0e163e314` |

一次公开 troubleshooting 目录定位返回 404，后续按真实公开目录定位规范；这不是用户连接／托管能力否定，没有改变身份／权限或重发同一请求绕过限制。公开资料与源码核对不是目标运行验证、完整供应链审计或平台 SLA。

### 7.5 收口与下一步

本轮仅结果文档／必要链接／状态更新；适配器、P01–P12、原 SQL、身份／PG fixture、依赖／lock、工作流及冻结报告不改。没有新组件测试或运行通过数，未启动本地 PG/PostgREST/Auth/TLS，未触发第三次 CI；原 H01–H04 与 D/R/P 结果和两次 CI 历史保持原口径。workflow 仍 disabled_manually，两次许可均已消费。

实际 `git diff --check` 与 `HOSTED_RPC_ADMISSION_DOCS_BOUNDED_QA_PASS` 通过：仅三份 Markdown、三处增量本地链接／显式锚点、UTF-8/LF/0644、增量隐私形状、原 STATE 历史后缀／完整旧报告与 README 保持；Git/原 PR OPEN-Draft-main／正文 hash、工作流 disabled_manually／总 run 数 2 回读相符。这是有限文档／交付核对，不是 SQL、Auth、PostgREST 或云服务验收。

**下一项应集中审查一个受控网关签发及托管 profile 的具体方案，而非再追加同目的组件测试／盲跑 CI。** 优先复用现有平台，但先明确签发根与角色隔离是否满足原目标、服务身份／刷新／撤销 gate、专用对象权限和可安全核对的有效事务配置；若无法等价，指出变化并取得决定，不能为了“成熟 SDK／简单”弱化保证。Hook／新主体、签名 key、角色／函数／默认权限、Data API／暴露面、Secrets／部署各项实质变更仍需对应具体批准，本次读取不预先授权它们；也不继续库存扫描。

真实服务、十一操作、独立加密备份／恢复、E01/E03/E04/E07、旧执行者排除及整个 PI-1／PI-2 仍未验收。旧 Worker20／Vercel12 未用且不可转移；Start／个人站点及单一伙伴／壁纸世界目标不变。只沿固定分支／原 Draft PR #6 独立文档提交与评论交付，原 PR 正文保留，不 Ready／合并／部署。

## 8. 后续已批准并实现的不同本地候选

用户随后批准 `managed_gateway_candidate_local_act → approve_managed_gateway_local_slice`，接受共享项目签发根**仅作为新候选而非原独立根的等价替换**。已交付[托管 Auth 网关本地候选](MANAGED_GATEWAY_CANDIDATE.md)：受限 Hook、默认关闭的专用 subject／指定 session／generation／epoch 登记、解释 p_identity 前及原 get/search 之后的同事务 gate、登记锁持有到 COMMIT 与本地 epoch 防复活；原业务 SQL／适配器／P01–P12 均不修改。G01–G09 在新临时 PG17.11 实际 **9 passed／0 failed，exit 0，cleanup_confirmed=true，network_denials=0**，不是 Auth／JWT／PostgREST／HTTP 验证，也不是 P01–P12 的代跑结果。

后续另获 `managed_gateway_credential_custody_local_act → approve_local_credential_custody` 批准，已实现[默认关闭的内部单 DO 凭据保管候选](credential-custody/README.md)：全部取得入口短 gate、refresh 前原子 durable pending／base version／tuple binding／op 与 sync、完整验签后整套新密文／递增版本持久化才发布；不确定时不发旧 JWT、不盲重试，无公开 token／管理 RPC。官方本地 workerd／SQLite 的 V01–V10 **10 passed／0 failed，exit 0，cleanup_confirmed=true**，含在途进程终止／新 runtime 读取同一 pending；不是托管复制／PITR、生产交接或外部 refresh exactly-once。未创建云 DO／binding／Secret，上述本地许可不续用目录读取／CI、不授权真实 Auth／会话／Hook／Secrets／云写入／费用／部署。§7 的实际项目观察与 `HOSTED_ADMISSION_NOT_ESTABLISHED` 不变，真实接通依然关闭。

此后用户新批准 `managed_gateway_auth_version_read → approve_auth_health_once`，已完成**唯一专用目标、services 仅 `["auth"]` 的 1 次管理面健康读取**，自报 GoTrue `v2.198.0`／`ACTIVE_HEALTHY`；1/1 许可已用完，无追加 SQL／项目／其他服务读取。已按[同名公开 tag 定向复核并收口交接准入](MANAGED_GATEWAY_CANDIDATE.md#native-admission-review)，不把健康／版本当部署构建身份、会话策略／Hook／事务配置或当前性证明。完整 Auth 配置无字段投影，未读取；没有登录／刷新、用户／会话／凭据访问或云写入。前述 §7 当时“版本未知”的历史事实保留；现仅补这一有限 Auth 自报版本，PostgREST 版本及 `HOSTED_ADMISSION_NOT_ESTABLISHED` 不变。本次仅三份 Markdown 的文档核对／原 Draft 交付，没有新运行通过数或 CI。

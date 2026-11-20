# 真实 PostgREST 读取链路：一次性合成 CI

> 当前状态：`CI_ADMISSION_BLOCKED_NO_RUNNER_WORKFLOW_DISABLED`。按用户新答复“允许”执行了第二次、独立的一次性尝试：[run 44691676945](https://github.com/alaxeecc/Alaxee-Personal-Intelligence/actions/runs/44691676945) 为 completed / failure，原生 annotation 明确 job 因计费／限额准入问题未启动。**本次许可已用 1/1，runner 分配 0、执行步骤 0、P01–P12 未运行。** 具体是何种账号限制未获证实，不能将通用提示当付款失败或额度耗尽的确诊。workflow 已回读 `disabled_manually`；不重跑、不加付款方式／预算、不换资源。
>
> 前次历史：run `44689907917` 因我写的完整提交说明比较不兼容自动 Co-authored-by 而 skipped，runner/步骤同为 0。两次各有明确许可，没有自动续跑；原 D01–D20 证据不改写、不累计分数。

## 1. 准入依据与一次性边界

用户既有 `postgrest_ci_scope → approve_ci_synthetic_once`：零新增费用后，一次标准 Linux job，最长 10 分钟，不自动重跑；只用官方固定运行件和新临时合成库，不用项目 Secrets / 真实云数据，不付费、升级、部署或合并。

用户随后从账号页面确认：本仓库允许 Actions；连接对应应用已有 Actions / workflows 读写权限。之前 403 所需的是查询仓库开关的 Administration read，不再要求扩大管理权限。页面权限不是已执行写操作的证据，不用无效 dispatch / cancel 请求试探。

用户最后明确 **Free，未设置付款方式**；所报金额是已经使用的免费用量，不是剩余额度，本报告不记录金额/付款细节。[官方无有效付款方式的超额规则](https://github.com/github/docs/blob/224ef8cce5fedf0d20ff67b9a33e3f4a572b32fc/data/reusables/billing/default-over-quota-behavior.md)为包含用量用尽即阻止使用。因此零新增付费有依据，**不等于还有可运行余额**。只尝试一次；若配额阻止或任务失败，不加付款方式/预算、不换资源、不自动重跑。没有请求私人账单或其他项目用量。

## 2. 组件、传输与不变部分

- [一次性工作流](../../.github/workflows/memory-postgrest-once.yml)：配置标准 `ubuntu-24.04` x64，一个 job / 10 分钟；只固定 Arena 分支的指定提交标记 + 工作流路径 push，无 PR / schedule / workflow_dispatch / workflow_run / matrix / retry。第一次 skip 后已停用；采用允许自动 trailer 的标记前缀 + checkout 后精确 subject 核对，每次独立许可绑定独有标记/事件 before-SHA，后续 push 不能继承旧许可；本次新批准与结果见 §5。不是持续 CI 或 main 上线。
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

真实 Supabase / Worker / Vercel / Secrets / 部署 / Ready / 合并 / PI-2 继续关闭；旧 Worker20 / Vercel12 不转移，此前元信息许可已消费。独立加密备份/恢复、完整十一操作和长期总成本不由本 CI 解决。

[前置 SQL 证据及准入历史](SQL_READ_BACKEND.md) · [模块边界](README.md) · [PROJECT_STATE](../../PROJECT_STATE.md)

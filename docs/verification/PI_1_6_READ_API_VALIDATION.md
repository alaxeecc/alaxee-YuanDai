# PI-1.6 — 受控 Memory API 只读链路验证

> 限定结论：**合成环境下的 API 0.1 `knowledge.get/search` 已解析值链路通过本轮测试**。不是完整 11 操作 API、HTTP/MCP 服务、Supabase Auth、生产安全审计或整个 PI-1 验收。运行器实际 UTC 以机器报告为准。

## 1. 批准、依赖与交付范围

用户批准 `pi16_read_api_act_approval → approve_isolated_read_api_act`：仅 get/search、契约 Record 与安全分页；复用现有固定依赖、Arena 全新临时合成 PostgreSQL/身份，实际测试及必要修复，当前固定分支独立提交并更新原 Draft。零新增费用，无云资源、真实数据、公共端口、九工具改动、部署或合并。

- 前置提交：`93d73fb6acc658a334fe3e74180da2d1a73dfaa4`（PI-1.5）；当前单元的独立提交精确 SHA 见本文件所在 Git commit / [Draft PR #6](https://github.com/alaxeecc/Alaxee-Personal-Intelligence/pull/6) Commits，避免自引用 SHA。
- 固定分支：`arena/ea1d33df-alaxee-personal-intelligence`，main 基线 `1ca9286275e1cb671a9501f305a8f87608c5fad9`。不切换/创建分支、不改 main、PR #4/#5、Ready 或合并状态。
- [实现与 TCB](../../contracts/identity/READ_API.md)、[受控入口](../../contracts/identity/read-api.mjs)、[新 SQL overlay](../../contracts/identity/sql/read_api_fixture.sql)、[合成 fixture](../../contracts/identity/read-api-fixtures.mjs)、[实际方法](../../contracts/identity/read-api-test.mjs)、[runner](../../scripts/verify_pi16.mjs)、[机器报告](pi16-validation.json)。
- API 0.1 Schema/操作表/作者源/原校验器、PI-1.3 三份规格、PI-1.4/1.5 原可执行文件及所有旧报告保持不变。只新增独立实验文件及说明/状态交叉引用，不重写旧证据。

**为何不是原 `rows` 的改名：** 当前修订缺少的完整 Record 日期/引用/扩展被显式加入临时元数据表并受复合 FK/RLS 保护，读取缺失即失败。新入口重新验签/登记后，按权限查询、转换、逐项与整页校验，并执行真实分页/epoch/故障路径。没有用虚构默认值凑过 Schema。

## 2. 实际命令、环境与最终结果

实际由已审查的 Node 包装器启动下列命令，包装器透传子进程非零退出码，控制台只裁去大段依赖指纹显示；机器报告仍由 runner 原样写入：

```sh
node scripts/verify_pi16.mjs --report docs/verification/pi16-validation.json
```

**最终退出码 0**；UTC **`2026-11-18T01:20:00.248Z` – `2026-11-18T01:21:15.306Z`**。

| 项目 | 实际结果 |
|---|---|
| 环境 | Arena Linux x64、非 root、Node v22.22.3；不是 Windows/Cline/LocModel |
| 原生数据库 | PostgreSQL 17.11 / `server_version_num=170011`；`listen_addresses=""`，fsync/synchronous_commit on |
| 连接与数据 | 原 harness 的自有 0700 Unix socket、随机临时 SCRAM 口令、真实 `pi15_gateway pg.Pool max:1`；固定假记录/身份 |
| 签名 | 临时 P-256 / ES256；不可导出的私钥只留进程内，固定本地公开 JWKS；无远程取 key 或提供商请求 |
| 正式方法 | **R01–R48，48/48 passed，fail/cancel/skip/todo 均 0** |
| runner 对照 | **10 项单列**，其中 5 项实际破坏副本上的安全路径；不是额外产品通过数 |
| 语法与输入 | 9 个模块语法；21 个命名公开输入，原文件执行前后与副本指纹一致 |
| 安装指纹 | 原有 22 个开发包 manifest、313 个分发 JS/MJS/CJS/JSON 文件、3 个 native 文件，执行前后匹配 |
| 清理 | 正式/对照的新集群与 runner 临时树全部关闭删除，报告 `temporary_cluster_and_runner_cleanup="completed"` |

本单元**没有安装或升级依赖**；复用前置精确 `jose 6.2.17`、`pg 8.23.1`、native `17.11.0-beta.19`、Ajv `8.20.0`、ajv-formats `3.0.1` 与原三份锁文件。不运行 npm lifecycle、vendor wrapper、旧同步/源码重写脚本或历史测试套件。313 个分发文件包含未执行的测试/配置，不称为 313 项执行覆盖；指纹/lock 完整性不是独立供应链审计。

## 3. 正式方法覆盖的是哪些边界

以下 R 编号是本轮测试方法 ID，**不是 PI-1.3 的发布门禁 R-01..08**，也不与 PI-1.2 的 159 条用例、PI-1.4 的 D01–D44、PI-1.5 的 I01–I44 相加。变体、SQL 查询、并发请求数和相同 corpus 的复用均不重复计分。

| 方法 | 实际断言 / 明确含义 |
|---|---|
| R01–R04 | 新 metadata FORCE RLS、nonlogin epoch role/限定 definer ACL；完整存储 Record 与 policy_version；跨 Owner/缺失统一 NOT_FOUND；同 Owner 不同 Actor 的独立 Grant |
| R05–R09 | 契约拒绝自报权限/坏形状/值树；真实篡改或 rogue 签名不借连接；issuer/audience/time/header/公开 key snapshot；JWT 附加 Owner/角色 claim 不产生权限 |
| R10–R13 | 默认 active、请求级失败与合法空集分开；domain/kind 交集；管理状态明确拒绝；大小写敏感字面查询/SQL 字符不执行；多页有序、无重复/漏项、无 totals/编码 ID cursor |
| R14–R18 | 未知/篡改句柄、跨 Owner（即使 epoch 数字相同）、跨 Actor、同 Actor 不同 session、query/filter/limit/完整 context 改变均 STALE_CURSOR |
| R19–R23 | policy/data 普通变更自动失效；另一 Owner 变化不串扰；到期/实例重建；容量满明确 UNAVAILABLE，不驱逐旧有效句柄 |
| R24–R26 | JWT 未到期但 session 已撤销时 get/search/翻页仍拒绝；Actor epoch/退役、Owner 隔离再激活与旧游标失效、context/destination、Grant 撤销/到期/显式 deny/search 权限检查 |
| R27–R30 | 缺元数据不造默认值、不假装空搜索；Source/Evidence 尚无授权实现时整体失败且不输出引用 ID；坏 payload 按契约拒绝；实际 PG JSONB 比较检出驱动小数精度损失 |
| R31 | 当前有效期排除过期/未来内容，保留未知 observed_at/JSON null；真实时间跨过预定 validity 与 Grant 边界，证明 epoch 未变仍 STALE_CURSOR，避免晚生效记录落在已读排序键之前 |
| R32–R34 | 元数据无默认值/精确 Owner 修订 FK/时间约束；多字节大 Record 页按整体字节预算缩短且完整续读；单条过大明确失败，不裁正文/返回空页假游标 |
| R35–R38 | 实际 CHECK 造成第二次绑定写入失败并原子回滚；获取连接失败；模拟 BEGIN/ROLLBACK 传输错误实际丢弃 pool 后端；异常 COMMIT 结果不得发布正文 |
| R39–R40 | 独立实际数据库连接观察 `pg_blocking_pids`：Owner SHARE gate 阻塞 metadata writer，读完成后写提交并使旧游标失效；等待中的读看见已提交 Grant 撤销，返回 FORBIDDEN 而非旧空结果 |
| R41–R44 | 同一实际 backend 上并发 A/B get/search 不串身份，健康租约不累计错误 listener；异步前请求 snapshot；成功/失败/过期/缺失读不改知识与权威表；其他 9 个契约操作不借连接 |
| R45–R48 | 未绑定直接 SQL 拒绝、gateway 无表/角色/epoch 写权限；rollback/epoch 溢出无半写；模拟驱动投影损坏由 Record/exchange 校验阻断；选中数据后真实终止**本实验单个 gateway backend**，最终检查失败且无数据/残留，再借新后端恢复 |

权限/故障管理由临时集群管理员对假数据实施。R37/R38 的传输/COMMIT 故障、R47 的驱动投影是明确的受控模拟，不冒称真实网络故障或数据库越权；R35/R39/R40/R48 则确实使用相应 PostgreSQL CHECK/锁/撤销/后端终止。签名提前拒绝不冒充一次 SQL 权限测试。

## 4. runner 对照必须真的检出破坏

runner 在白名单副本、相同引擎/安装/48 方法 inventory 上运行五项真实破坏；原源码不改，副本结束恢复并核对哈希。要求指定方法出现实际 `ERR_ASSERTION`、子进程退出 1、无取消/skip/todo，不能拿启动失败充数。

| 对照 | 最终报告实际观察 |
|---|---|
| 空清单 | `EMPTY_TEST_INVENTORY` |
| 重复清单 | `DUPLICATE_TEST_INVENTORY` |
| 错误期望方法数 | `METHOD_INVENTORY_MISMATCH` |
| 故意 Node 断言失败 | 子进程 1；runner 拒绝 |
| 故意 skip | 子进程本身 0，但 runner 按 skip 拒绝，不算通过 |
| 绕过新入口签名验证 | R07 断言失败 |
| 取消 cursor 身份/参数绑定 | R15/R16/R17/R18 失败；要求 R15/R16/R18 |
| 忽略 cursor data epoch | R20/R39 失败；要求 R20 |
| 忽略预定时间可见性边界 | R31 失败 |
| 绕过 Record exchange 校验 | R29/R47 失败；要求 R47 |

这是 10 项 runner 检错证据，不是把正式 48 方法重复执行五遍后宣称 288 个产品方法。对照检查的是列明的破坏，不声称覆盖所有可能绕过方式。

## 5. 失败、修复与最终输入归属

失败未删测、降断言、接受 skip 或通过全局 uncaughtException handler 隐藏。正式旧报告未被回填。

| 实际运行 UTC | 结果与处置 |
|---|---|
| 01:12:54.274–01:13:04.823 | 首次 stdout-only 退出 1，47/48；R48 原先把另一连接 REVOKE EXECUTE 当成当前事务内立即不可用的故障注入，但此时仍成功。该注入前提未成立，**不是一次已验证撤权屏障**。改为实际终止本实验 gateway backend，保持“选中后权威故障必须不返回正文”的断言，不宣称 mid-transaction ACL 撤销可保证即时生效 |
| 01:15:44.297–01:15:56.905 | 退出 1；48 个方法自身 ok，但真实后端终止产生迟到 socket 错误，没有 checked-out client error listener，文件级额外失败使 Node 总计 49 / pass 48 / fail 1。日志把异步活动关联到该复用连接早先创建的 R37，不误写成 R37 的 SQL 断言失败 |
| 修复 | **修复新 read-api 租约生命周期**：监听 checked-out error 并丢弃坏连接；健康还池移除本次处理器，坏连接到 end 才解除。测试 wrapper 转发真实事件；没有吞掉全局异常。R41 增加 listener 不累计断言，R48 保留实际后端终止/新 PID/无绑定残留 |
| 01:17:48.798–01:19:03.152 | 48/48 + 10 对照通过；随后源码复核补齐 Owner 状态隔离→再激活也自动增加 policy epoch，扩展原 R25，不把这次较早通过当作最终代码证据 |
| **01:20:00.248–01:21:15.306** | **最终 48/48 + 10 对照、退出 0、清理完成**；[本机器报告](pi16-validation.json)覆盖此后的当前可执行字节；其后只更新文档/状态与做静态发布检查 |

本次连接错误处理只属于新入口；不倒填 PI-1.5 旧探针的未测试能力。预定时刻可见性和 Owner 状态 epoch 是本轮分页一致性细化，不修改历史设计/契约/报告。

## 6. 信任、预算、恢复与未验证项

- **gateway 及其登录/配置/时钟/驱动是 TCB，DB binder 不验 JWT。** 没有任意 SQL JSON 字段不等于任意同进程恶意代码/Proxy 沙箱。管理员本身不受 RLS 约束。
- 请求仍是已解析 JS 值；原始 HTTP 字节预算、重复 JSON key、数值词法、认证 header/HTTP 状态、网络流控尚未实现。DB JSON 数值比较不扩张为已完成 raw parser。
- 有效空引用/active 子集不等于完整 get/search 管理与来源/Evidence 能力。非空引用 fail closed 是尚不可用，不是已经验证引用权限或事实真假。
- Owner epoch、触发器和 SHARE gate 只覆盖本 overlay 的普通相关变更；超级管理员 TRUNCATE/禁用约束/修改 epoch、旧库恢复/独立治理高水位、幂等 used-key/pending 协议仍未解决。
- 最后 SQL、COMMIT 和内存对象返回不证明网络最终外发/缓存/流式撤权原子性。没有生产池/代理、长期负载/可用性/资源硬上限、跨进程持久游标或时钟故障认证。
- cursor 默认 60 秒/256 容量、token 最长 300 秒、fixture session 1 小时只是合成配置；不是用户批准的真实数据保留、会话便利性政策或 SLA。容量满/实例重启按文档失败，不静默降级成 offset。
- 不实现其他 9 个契约操作、写入/审核/删除、控制台、真实 Auth/配对/刷新、远程 key 轮换、备份恢复/迁移/独立治理。整个 PI-1、发布门禁或 PI-2 不因局部通过而验收。
- **零新增费用、无云调用/资源、真实记忆或私有检查点再读。** Free 已确认但可用免费名额不足或未知，不断言耗尽，不借现有项目、不升级/删除/暂停/转移腾名额。C-01..05 未批准、C-06 部分澄清继续继承。
- 回滚只需后续受审查提交撤回本单元源码/说明；实验服务/签名材料/临时存储已清理，无线上 schema downgrade 或真实数据恢复。禁止对真实目标执行该 fixture SQL 或历史 sync 脚本。

复现方式见 [实现说明](../../contracts/identity/READ_API.md#6-复现和回滚)。GitHub 仅保存公开源/假数据/证据，不是个人记忆同步。

## 7. 发布前静态核对

- 明确范围为 11 个路径；暂存区与工作区字节一致，报告 21 个输入的暂存哈希匹配，`git diff --cached --check` 通过，未混入 node_modules/临时库/私有 checkpoint 或无关改动。
- 5 份仍有效的前置报告共 **61 次公开输入指纹比较**匹配；6 份历史 JSON 报告（含只作历史字节保留的 PI-0.1）与 3 份 PI-1.3 设计相对前置 HEAD 未改。不是重跑旧套件，不以 PI-0.1 的旧源码哈希证明当前源码。
- 5 个本轮 Markdown 文件合计 **82 处本地文件链接，其中 2 处带锚点**通过；增量凭据形状筛查通过，属于有限静态检查，不是秘密或供应链审计。
- 本次检查 UID 1001；未遗留 `/tmp/pi16-verify-*`。active hook 仅已审查的 coauthor commit-msg，hooksPath/fsmonitor 未配置；发布前远端 workflow 数为 0，未手动触发 Actions。
- 发布前本地/远端仍为 93d73fb，PR #6 open/draft、base main 1ca9286，main 未动。该行是发布前快照；本单元发布 SHA/推送/原 Draft 更新以 Git 与 PR 实际回读为准，文档本身不自证发布或部署成功。

# PI-1.4 — 隔离 PostgreSQL 设计验证证据

> 2026-11-17（UTC）；**真实数据库、纯合成输入、开发验证**。不连接 Supabase，不是生产迁移/认证/恢复验收。
> 入口：[开发包与边界](../../contracts/postgres/README.md)、[机器报告](pi14-validation.json)、[存储/安全设计](../architecture/PI_1_2_STORAGE_SECURITY.md)、[PI-1.3 门禁](../architecture/PI_1_3_RELEASE_GATES.md)、[当前状态](../../PROJECT_STATE.md)。

## 1. 授权及实际环境

用户明确选择 `pi14_isolated_postgres_act_approval → approve_isolated_postgres_act`：允许当前 Arena 新增固定版本开发依赖、仅新建临时假数据库、最小 SQL/权限/RLS/事务实测、必要修复及当前分支独立提交/原 Draft 更新。没有云资源/费用、真实数据、九工具改动、公开数据库端口、部署或合并许可。普通编辑/测试/修复自主完成，不逐步报批。

- 实测：Arena Linux x64，UID 非 0，Node **v22.22.3** / npm **10.9.8**；原 PATH 无 PostgreSQL/Docker/Podman，使用包内二进制，不安装系统服务/修改系统用户。
- private 开发包 pin `@embedded-postgres/linux-x64@17.11.0-beta.19`、`pg@8.23.1`；lock 固定 **15 个开发包**。没有新增生产依赖，原生包/数据库目录不提交。完整安装元数据含 `postinstall`，不能因简略 registry 元数据没列 scripts 就推断无 hook；安装禁用全部依赖生命周期脚本，改由本地受限 helper 校验/准备 14 个包内相对库链接。
- 实际执行 `postgres --version` 和 SQL `server_version_num` 分别得到 **PostgreSQL 17.11 / 170011**。`listen_addresses` 为空，host HBA reject，仅随机假口令的 SCRAM Unix socket/0700 目录；`fsync=on`、`synchronous_commit=on`，没有 TCP 监听。保留这些设置不等于验证掉电/崩溃恢复。
- 正式套件及故意关闭 RLS 对照各自 initdb 新假集群，测试方法之间只重置该集群的虚构表。fixture 管理员建立 backend/事务/login 绑定；普通请求用真实受限 API 登录，独立 RLS 探针用受限执行者；管理员权限不作 Auth 证明。
- verifier 只复制九个明确公开输入，子进程白名单环境/假 HOME 与显式 socket/口令避免 ambient PG/native/passfile 配置；没有读取 `data/`、真实记忆/对话或历史私有检查点。正常及已观察的测试失败均关闭服务并删除本次拥有的临时目录；最终报告记录 cleanup completed。

## 2. 实际命令与最终结果

```sh
npm install --prefix contracts/postgres --package-lock-only --ignore-scripts --no-audit --no-fund
npm ci --prefix contracts/postgres --ignore-scripts --no-audit --no-fund
node scripts/verify_pi14.mjs --report docs/verification/pi14-validation.json
```

安装退出 0（15 包）；最终 verifier **退出 0**，窗口 **2026-11-17T23:35:12.810Z – 23:35:18.989Z**。没有调用 Python、用户工作站或外部服务。机器报告不是模拟 SQL，也不把静态检查冒充数据库通过。

| 层 | 实际结果与单位 |
|---|---|
| 正式 PostgreSQL 套件 | **44 / 44 个 Node 测试方法**，fail/cancel/skip/todo 均 0，所有方法实际使用 PostgreSQL |
| Runner 对照 | **6 项达到预期，单列**；空发现/重复方法/发现数不符、故意断言失败、skip、故意关闭内容 RLS |
| 语法 | **5 个模块**（4 个实验模块 + runner）通过 `node --check`；SQL 由实际服务端解析/执行 |
| 输入完整性 | 九个公开源/SQL/package 输入执行前后与执行副本 SHA-256 一致；两个原生 executable 及链接 manifest 的执行前后哈希一致 |
| 清理 | 两个临时集群及 verifier 副本已关闭/删除；不保留公共端口或测试数据库服务 |

方法内部的多次断言、正式套件与反向对照的重复 corpus 不累计为更多产品用例；44 与 6 不合成“50 个产品测试”。哈希只证明所列输入一致，不是依赖安全、内容真实性或独立安全审计。

### 2.1 真实行为覆盖对应

精确方法名在机器报告与 `contracts/postgres/test.mjs`，这里按性质归类，不另计数量：

| 方法 | 观察内容 |
|---|---|
| D01–04、D41 | 角色属性、ENABLE/FORCE RLS、无 API executor membership；实际 API 登录无表/DDL/SET ROLE 权限；无绑定/伪造 GUC 拒绝；definer 非 owner/无 bypass、固定 search_path、无 PUBLIC EXECUTE；writer 无 Revision UPDATE |
| D05–19 | 合法当前值与 JSON null；跨 Owner/Actor/项目拒读；六个 scope 限制 AND、purpose/destination/类别/敏感度/有效期/deny；Actor 退役/credential epoch、Owner 隔离、context 类型/状态；字面搜索、当前屏障阻止旧 Revision |
| D20–28 | 同 Owner 复合 FK、typed context、NULLS NOT DISTINCT scope 唯一、当前指针同 record/version、镜像一致、连续 parent/真实 FK、安全整数与受限依据；JSON null 不等于已擦除，SQL NULL 擦除标记要求全部正文列清空 |
| D29–36 | 新建 candidate/unknown、未授权/坏正文无半写；完整 Grant 不拼接；过期基版冲突；追加修订/当前指针、candidate no-op；禁止范围扩大为 user 全局；显式 ROLLBACK 及 epoch 溢出回滚 |
| D37–40 | 同一数据库 backend 在 COMMIT/ROLLBACK 后没有继承身份；**独立连接**并发修改相同基版，实际 `pg_blocking_pids` 观测等待、提交后 stale loser；SHARE gate 先于 writer；等候读取在撤权提交后重读当前策略返回空集 |
| D42–44 | 跨 Owner 修改/引用拒绝且无行/epoch 变化；直接受限 writer 的 WITH CHECK 拒绝新 scope/伪 Actor；全局记录必须有独立完整覆盖许可，不能靠本次项目请求巧合放行 |

### 2.2 对照不是产品通过数

- 空 inventory、重复方法 ID、期望发现数错误，均被 verifier 拒绝。
- 人工失败的 Node 测试实际退出 1；人工 skip 测试进程虽然退出 0，仍被 validator 判 `NODE_SUITE_FAILED`。正式套件不接受任何 skip。
- 新假集群里**实际执行** `ALTER TABLE ... DISABLE ROW LEVEL SECURITY` 后，完整套件退出 1，19 个方法失败；包括 D02 受限执行者读到范围外行、D07 同 Owner 跨项目读取的内容断言失败。runner 要求同一引擎 metadata 及这两个 `ERR_ASSERTION`，不能拿启动/权限配置失败冒充“发现越权”。这是 RLS 反向敏感性对照，不是另 44 项新覆盖。

## 3. 开发期发现与修正

均是本轮未部署实验代码/测试中的问题，没有声称修复现有生产数据库：

1. 在固定 `search_path=pg_catalog` 的测试连接里，未限定 schema 的 `SET CONSTRAINTS current_revision_same_identity` 实际报 `42704`，而不是预期 FK 错误。改成明确 `pi14_core.current_revision_same_identity`；D24 同时验证错误 record 和错误 version 的 `23503`，没有弱化为“任意错误算拒绝”。
2. SQL CHECK 的 NULL 三值逻辑会让 version>1 且 parent=NULL 通过单纯 `parent_version=version-1` 表达式。约束显式要求后续版 parent 非 NULL；D26 检查错误首版 parent、缺 parent 及缺中间父版本分别真正拒绝。
3. 仅把记录 scope 与 Grant scope 各自匹配本次 context，会容许项目 Grant 作用于更宽 user 范围。新增完整 `scope_covers`：允许 Grant 必须包含目标范围，不能升级成全局；D35/D44 验证。六维 AND 正例的目标也须具备该较窄 scope，D09 更新假目标/Revision/Grant 保持一致，不放松拒绝断言。
4. runner 初版只期待 vendor scripts 中的 postinstall，而实装 manifest 另有开发命令，实际 fail-closed 为 `VENDOR_HOOK_DRIFT`。回读完整 manifest 后固定完整脚本清单；仍禁用生命周期脚本，不转而运行 vendor download/build/postinstall。

本节记录真实失败/静态审查与修正，不代表穷尽 SQL 安全问题；最终证据仅以上述机器报告和其输入指纹为准。

## 4. 对后续门禁的含义

- 本单元仅给 T-03 多主体/scope、T-04 部分物理约束、T-05 版本/锁/回滚、T-06 **数据库内**撤权 gate 的一个切片补充真实证据。未覆盖的来源、Evidence、关系/计数/错误时间/分页侧路等仍未验证，不能整族打勾。
- R-02/R-03 仅此临时假数据库实验取得专门批准；不是云端资源/PI-2 实施许可。R-04 只有部分证据，R-01..08 **没有因此整体通过**；C-01..06 产品/资源决定仍待后续确认，建议保留值没有对真实数据生效。
- 未实施/验证：Auth/JWT/issuer/subject/登录/真实可信 context、完整 HTTP/11 操作/无损 JSON/敏感过滤、来源/Evidence/依赖、幂等 receipt/已用键/独立治理、删除/到期/备份/恢复/迁移、真正网络发送/流/缓存/分页、云供应商/连接池、Windows/Cline/LocModel、MCP/客户端或跨设备同步。
- 数据库回滚/锁测试不是进程崩溃、掉电持久化、完整治理恢复证明。管理员造假上下文的便利也不是可直接搬到部署环境的认证方案。没有实际保留或删除策略实现，不把 SQL NULL 断言当用户删除承诺。
- 未改变九工具、PI-1.2 源码/lock/fixtures、PI-1.3 三份设计或旧运行报告；复用未变化的既有结果，不重跑无关回归、不为旧套件加分。跨文件冲突与多文件拒写规则继续保留。

## 5. 发布前静态核对

实际运行 `git diff --check`、`NODE_DISABLE_COMPILE_CACHE=1 node --input-type=module`（标准库内联检查）与 `git diff --cached --check`，最终均退出 0：

- **15 个明确增量文本路径**、UTF-8/暂存字节/范围及增量凭据形状核对通过；不是全历史秘密审计。**50 处本地链接（含 1 处锚点）**有效，九个 PI-1.4 输入与正式报告指纹一致、方法名/发现数一致。
- PI-1.2 的 10 项和 PI-0 的 28 次公开输入比较仍匹配；三份旧机器报告及 PI-1.3 三份设计与父提交 445efd8 字节一致。比较次数不是新测试数，不重跑未变化套件、不改旧证据。
- 发布前只读回查远端 workflows 数为 0，没有添加/手动触发 Actions；仅当前固定分支、原 Draft PR #6。没有 stage 二进制、node_modules、临时集群、真实数据或私有检查点。该核对不包含真实存储的再次读取。

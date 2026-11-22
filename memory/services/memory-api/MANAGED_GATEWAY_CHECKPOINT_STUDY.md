# B 路线：最终网关检查语义的本地研究

> **研究标签：`managed-native-final-check.v1-local-study`。仅本地合成研究，不是新的可部署 RPC／JWT profile，不是原严格候选修复，也不是托管准入。**
>
> 用户在[提交期限决定](MANAGED_GATEWAY_CANDIDATE.md#commit-deadline-decision-boundary)之后，明确选择 `gateway_commit_guarantee_decision=approve_checkpoint_local_design`。批准的是 B 的不同保证之本地设计／合成验证；没有批准真实项目接入、放宽原业务授权／P01、改普通登录、读取配置／凭据或新增资源／费用。

## 1. 决定、范围与有界计划

B 不再承诺网关凭据的 native／时间资格一直保持到持久 COMMIT：**最后一次网关检查已经通过的在途请求，随后发生的原生失效或令牌到期，仍可能先于本请求的提交；完成延迟的硬上界未证明。** 这是显式不同且较弱的保证，不是把原负面结果修成安全通过。

本次只研究两个具体输入：合成 native 投影的 active 变化，以及测试 SET LOCAL claims 的 exp。真实 Auth 的封禁／MFA／其他会话／策略版本／有效时限尚未接入，不能从投影的观察泛化为全部 native 资格。

有界 Plan：在固定分支的 `78672e33ace3f797bca56e3b92587aab3f9a93c0` 上，复核既有 gate／G08／独立 witness 和一次性 PG harness，新增一个独立研究 probe、专用自有 launcher 与本说明，前向补充候选／PROJECT_STATE。用新临时 PG 的六类顺序观察检验 B 的允许窗口和仍须拒绝的边界；不改 SQL、不创建新运行入口或真实账号，不重跑旧套件堆通过数。

**保留的边界：**

- 自有登记内容／generation／credential_epoch 的原事务锁与单调约束不改；登记写入不能越过仍持锁的 RPC 先提交。B 不是「只要曾经获准就永远可用」。
- 原业务身份／Owner／Actor／Client、授权、有效窗口与清理逻辑、原 READ COMMITTED 拒绝、前后两个网关 gate、client_id 拒绝、300 秒上限都不改；没有替登记有效窗口或原业务时限新增“直到 COMMIT”的已证保证。
- custody 的 pending／op／凭据版本、完成写入回滚、未知刷新不重试／不回退旧 access、可信登记处置与独立恢复要求不改。B 不提供 Auth／DO／PG 原子性或 exactly-once。
- [原严格负面 witness](managed-gateway-commit-window.mjs)及其[exit2 launcher](verify-managed-gateway-commit-window.mjs)逐字保留，本轮未运行。原 P01／契约／适配器／冻结报告不改，不能拿 B 的研究结果追认它们。

## 2. 研究标签不等于部署 profile

[研究 probe](managed-gateway-checkpoint-study.mjs)调用的是**未修改**的 `supabase-auth-managed-read.v1-candidate`／`pi1_mgw_rpc_v1.read_dispatch`，仅以它作为本地观察对象。`managed-native-final-check.v1-local-study` 只出现在研究报告中，不写入 claims、不注册角色／schema、不接线 runtime，不把现有 profile 改名成“已经满足 B 并可上线”。输出明确 `executed_rpc_profile` 为旧候选、`operational_profile_added=false`。

同一 RPC 函数保持原两个 gate，函数返回也仍早于事务 COMMIT。我们只在此研究中把**检查之后**的两类窗口标记为 B 已获准研究的允许行为；这不改变它们仍反驳原“直到 COMMIT 都有效”保证的事实。

未来若把 B 变成实现候选，仍须单独定义运行 profile／信任根差异／完整 native 输入与策略来源、当前性读取语义、最小权限和失败关闭条件；不能只修改文案／profile 字符串就迁移旧入口。当前没有这样的可部署交付。

## 3. 六类时序观察与实际结果

研究只用新临时 PG、合成登记／业务样本、SET LOCAL claims 与 native 投影；**没有 JWT 验签、Auth、PostgREST、HTTP 或目标项目**。每条观察使用新的 subject／session／generation，登记 epoch 按实际执行顺序严格增加 1–6，不复活旧元组。所有业务 get/search SQL 保持原样，本次选 search limit=2 验 DTO、两条结果与 43 字符游标。

| ID | 新语义要求／所排时序 | 本次真实 PG 观察 |
|---|---|---|
| CP1 | native 投影停用已 COMMIT 后才进入 RPC，仍必须拒绝 | 42501／MGW_GATEWAY_REJECTED；ROLLBACK 已观察；无新游标，登记与完整绑定基线不变。 |
| CP2 | 初始 gate 已过，业务 Owner 锁等待期间发生 native 停用，末尾 gate 不能被 B 绕过 | 观察到 RPC 的原登记共享锁及指定 Owner 阻塞者；停用／释放业务锁提交后，末尾 gate 拒绝，回滚后无新游标。 |
| CP3 | 两个 gate 已返回、事务未提交；另一事务先 COMMIT native 投影停用 | B 明确允许的在途窗口：原 RPC 随后实际 COMMIT，游标才对另一连接可见；相同 claims 下一次调用拒绝。**严格直到 COMMIT 当前性仍为 false。** |
| CP4 | 初始 gate 已过，业务 Owner 锁等待期间，合成网关 claims.exp 到期 | 以 PG clock_timestamp 等待并重新观察 exp 边界，而非猜主机 sleep；释放业务锁后末尾 gate 拒绝，回滚后无新游标。 |
| CP5 | 两个 gate 返回时 claims 尚未到期；保持原事务打开，等 PG 时钟实际越过 exp，再 COMMIT | B 明确允许的在途窗口：RPC 仍实际 COMMIT、游标可见；相同已过期 claims 的下一次调用拒绝。**不是实际 JWT／PostgREST 过期实验，也未证明完成时限。** |
| CP6 | 两个 gate 已返回，可信登记 writer 试图 state=revoked／epoch+1，原共享锁仍必须持到 COMMIT | 观察 writer 被该 RPC 阻塞且未完成；RPC 先 COMMIT，writer 才取到排他锁，未提交时登记对旁观者仍为原行；writer 再实际 COMMIT，完整新行只改变 state／epoch；旧 claims 下一次拒绝。 |

CP1／CP2／CP4 的增量为 0，CP3／CP5／CP6 各实际提交一个游标，最终精确 3 条；在成功函数返回后、COMMIT之前，新增游标仍对旁观连接不可见。原三张绑定表完整前后相等，基线条数 **[4,0,0]**，不是把原四条管理员夹具绑定误认为泄漏。除 CP6 的明确登记撤销外，每条观察的完整登记行均不变；没有仅凭函数自报 commit flag 判断提交。

## 4. 命令、退出语义与执行环境

实际执行：

```sh
NODE_OPTIONS= NODE_DISABLE_COMPILE_CACHE=1 node --check services/memory-api/managed-gateway-checkpoint-study.mjs
NODE_OPTIONS= NODE_DISABLE_COMPILE_CACHE=1 node --check services/memory-api/verify-managed-gateway-checkpoint-study.mjs
NODE_OPTIONS= NODE_DISABLE_COMPILE_CACHE=1 node services/memory-api/verify-managed-gateway-checkpoint-study.mjs
```

完整研究**仅运行一次**：`MGW_CHECKPOINT_LOCAL_STUDY_COMPLETED`，**exit0，duration_ms=9242.92733**；PG170011／postgres17.11，TCP空，fsync／synchronous_commit on，network_denials=0。launcher：`local_study_completed=true`、`admission_accepted=false`、`strict_candidate_repaired=false`、`cleanup_confirmed=true`、`timed_out=false`，无 stderr。

**exit0 只表示六条分别命名的研究预期均被观察到，不是六个新增准入安全通过，也不是把旧 exit2 变成了 exit0。** CP3／CP5 的分类为 `PERMITTED_INFLIGHT_WINDOW_NOT_STRICT_FIX`。输出始终包括：

- `strict_native_currentness_through_commit=false`
- `claims_currentness_through_commit=false`
- `duration_bound_proven=false`
- `hosted_admission=false`、`real_native_eligibility=false`
- `auth_started=false`、`postgrest_started=false`、`http_tested=false`、`cloud_access=false`

独立入口控制另外执行两项：launcher 多余参数 → 预期／实际 exit1、CHECKPOINT_STUDY_NO_ARGUMENTS；直接 probe 缺专用 runner 标记 → 预期／实际 exit1、USE_CHECKPOINT_STUDY_RUNNER。两者 stdout 空、拒绝发生在 PG 启动路径之前；只是入口控制，不计安全通过数。未运行任何原 G／V／H／D／R／P01–P12 或原 strict witness。

[专用 launcher](verify-managed-gateway-checkpoint-study.mjs)固定脚本／零参数、限定环境、独立0700目录与0600随机所有权标记、独立进程组、90秒外层期限；校验进程组结束、inode／marker与目录仅剩自有标记后才清理。stdout上限64KiB，必须恰有一条结构化完整研究结果，且全部未准入 flags 为 false；未知、超时、观测不符或清理不确定均 exit1，不自动重试、不扫其他目录。复用既有固定 PG／pg、私有 Unix socket 与 SCRAM，无安装／vendor wrapper import／依赖变更。测试进程网络 tripwire **不是 OS 沙箱**，不是生产授权层。

| 新增脚本 | bytes | SHA-256 |
|---|---:|---|
| managed-gateway-checkpoint-study.mjs | 13464 | `0ebd16dc3db90f65d6f599a711644f31e86b4d9bc03f5a4cc0267781d19524e6` |
| verify-managed-gateway-checkpoint-study.mjs | 4366 | `8dbef2c844c3ba3488f24572a0a39201e10fc33ea77ead17a8089c28e0edac16` |

## 5. 下一必要边界

本地结果表明：**B 可以把“必须拒绝的检查前失效”和“显式允许的检查后在途窗口”区分开，同时不移除登记提交排序或末尾 gate。** 它没有建立真实 Auth 资格。下一本地设计目标是完整列出真实 native 资格的最小事实／策略输入、在最终检查阶段的可靠读取和缺依据时拒绝的规则；尤其不能把多行／MFA／用户状态和进程策略随意压成 active。新的 B 范围不再要求拿 native 行锁维持到持久 COMMIT，但也不允许不检查 native。

尚缺有效策略／实际构建／完整 native 来源与 ACL、可信初始交接／处置／Secret 生命周期、真实 PostgREST 事务证据、独立当前性／恢复等；共享管理签发根仍不等于原独立根 P01。没有据此次研究请求新的目标访问、开启 Hook 或真实联调；旧目录／Auth-health／两次CI许可仍已消费，连接器启用不续权。普通登录及六项显示声明与 Hook「未配置」不动，真实项目和普通用户完全未接触。

本次仅新增两脚本／本说明，并前向补充候选与 PROJECT_STATE 五路径；父提交 `78672e33ace3f797bca56e3b92587aab3f9a93c0`，同一固定 Arena 分支独立提交／推送，原 Draft PR #6 评论交付，原正文不改。无新增公开源码抓取、连接器／真实项目访问、配置值／用户session／业务或记忆／凭据／JWT／JWKS／key／Secrets／日志／账单读取；无真实登录／刷新／HTTP、资源／binding／账号／支持工单／费用／部署／CI、Ready／合并。**`LOCAL_SYNTHETIC_ONLY`／`HOSTED_ADMISSION_NOT_ESTABLISHED`不变。**

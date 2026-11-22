# 可信登记决定网关权限：独立本地候选

> **`LOCAL_SYNTHETIC_ONLY`／`REGISTRY_AUTHORITY_LOCAL_ONLY`，默认关闭、未部署。** 这是用户明确同意的不同安全保证，不是原 B 的修复、完整平台会话校验或已接通的 Memory API。**`HOSTED_ADMISSION_NOT_ESTABLISHED` 不变。**
>
> 仅服务端持有的网关凭据改用本项目可信登记决定访问与可靠停用。**只在平台后台封禁／登出服务账号，不等于本项目已经停用；不承诺平台封禁后固定多久全系统停止。** 用户身份、权限和撤销要求没有改成这种较弱保证。

<a id="registry-authority-decision"></a>

## 1. 明确决定与有界 Plan

用户在获知上述行为差异、可信管理入口尚未上线，以及真实签发／交接／恢复等门槛不会自动消失后，选择：

- `gateway_registry_authority_local_candidate=approve_registry_authority_local_candidate`；`skipped=false`／`customResponse=null`。
- 只批准独立、默认关闭的本地候选设计、实现和必要验证；保留原 B、旧断言和现有凭据模块。没有真实项目／数据／凭据访问、部署、新云资源或付费许可。

**执行前只读形成的有界 Plan：** 以 `e34f7804a70be897ae0da8fc82c0d8f7f7ff3365` 为父，在同一固定分支新增本说明、独立 SQL fixture、针对性测试及自有 launcher，前向补 PROJECT_STATE，共五路径。复用未修改的业务 get/search SQL 与新临时 PG harness；新 profile／schema 不安装原 native／B fixture，不把它的必需检查删掉再称修复。验收包括默认拒绝、可信登记与最小权限、精确元组／期限／client_id、撤销的两种提交排序、业务撤权和末尾时间检查；同时明确观察检查后到期仍可提交的允许窗口。

### 与原 B 的区别

| 边界 | 原 B | 本独立候选 |
|---|---|---|
| 网关服务账号的完整平台资格 | RPC 最后检查必须取得完整、当前、可信的 native／有效策略依据；缺失即拒绝。该来源仍未建立。 | **不查询、也不宣称判定服务账号当下的完整平台资格。** 网关已签发 bearer 的本项目访问权以可信登记为准。这是明确同意的弱化，不是找到了原来源。 |
| 平台封禁／登出服务账号 | 检查前已知失效必须拒绝，检查后才发生的失效允许在途窗口。 | 平台操作本身不构成登记撤销。它可能影响未来签发／刷新，但本实验没有 Auth，不能保证具体映射或时延。可靠停用须可信登记事务成功 COMMIT。 |
| 本项目登记撤销 | 原 generation／epoch 锁到 COMMIT。 | 新独立登记沿用同类锁排序；只在新的临时目标安装，原登记与锁逐字不改。 |
| 用户 Owner／Actor／Client／session、Grant、scope、purpose、destination | 原业务要求保留。 | **完全保留。** 新外层不能把网关主体当用户，也不能绕过原业务绑定、RLS 和末尾复核。 |
| 时间边界 | 前后检查仍必要；最后检查到 COMMIT 无已证耗时上界。 | 同样前后检查 JWT／登记有效窗口，JWT≤300秒；最后检查通过后到期仍可能提交，不承诺全系统 300 秒停用或固定完成上界。 |

原 [B 研究](MANAGED_GATEWAY_CHECKPOINT_STUDY.md)、[native 必要依据](MANAGED_GATEWAY_NATIVE_EVIDENCE.md)、strict witness 及其 intentional exit2、P01–P12 与冻结报告均不变、不重跑。**新候选不向旧入口提供“native 已通过”回执，也不自动回退到较弱 profile。**

## 2. 实现与隔离

| 新文件 | 实际作用 |
|---|---|
| [registry-gateway-fixture.sql](sql/registry-gateway-fixture.sql) | 独立本地 SQL：`pi1_rgw_control_v1.gateway`、Hook、前后 gate 和只读入口。不是托管 migration，不可用于 SQL Editor。 |
| [registry-gateway.test.mjs](registry-gateway.test.mjs) | RG01–RG12；实际 PG 事务／角色／并发、显式合成 Hook 事件与 SET LOCAL claims，不运行 Auth／JWT 签名器。 |
| [verify-registry-gateway.mjs](verify-registry-gateway.mjs) | 无目标／零参数、白名单环境、自有目录／进程组、固定发现数与范围 flags、超时和清理检查。不会安装依赖。 |

- **独立 profile：** `supabase-auth-registry-read.v1-local-candidate`；入口 `pi1_rgw_rpc_v1.read_dispatch(text,jsonb,jsonb)`。新保留字段 `pi1_registry_gateway` 的闭合结构只允许 `profile`／字面量 `authority=project_registry`／`generation`／`credential_epoch`；这些不是调用方可选的授权模式。
- 新 Hook 仅受限合成 `supabase_auth_admin` 可调用；固定 `search_path=pg_catalog`、非登录／非表 Owner／无 BYPASSRLS 的 definer 只读登记。清除输入的两种保留字段，既不相信 user_metadata，也不相信 app_metadata。未登记／新 session／停用／隔离／pending／有效窗口外都不提升。
- 安装不插入登记；显式插入也默认 `enabled=false`／`isolated`。只能由测试可信管理员建立合成 issuer／subject／指定 session／generation／epoch 和有效窗口。没有自助登记、enrol／reset／恢复或生产管理 RPC。
- Hook 输出 exp 为原 exp、iat＋登记 TTL、登记 valid_until 三者最小值；TTL 默认300，可收紧至60–300。gate 在入口和业务之后均核同一精确登记元组与当前期限；claims 顶层出现任何 `client_id` 都拒绝，Hook 对这种输入仅保留普通权限。没有引入 OAuth client 认证；无该字段仍不证明真实 session 非 OAuth。
- 表 ENABLE＋FORCE RLS；Hook owner／业务 executor 只有登记 SELECT；运行角色与 Hook 调用角色没有控制表 DML，运行角色也无 SELECT。PUBLIC 无新函数 EXECUTE，内置 anon／authenticated／service_role 不能调用新入口。
- 原业务函数硬绑定 `pi1_memory_rpc_gateway_v1`，所以只在新临时库复用该受限角色，外层固定新 profile／proof。**这不是独立签发根，也不是两套候选可以直接共存的证明。** fresh guard 拒绝原 managed fixture／已存在对象；在新库请求前收回运行角色对旧 ungated wrapper／run_read 的 EXECUTE，旧 SQL 源文件不改。
- 本候选**没有 `auth` 或 `pi1_mgw_native_fixture_v1` schema**，测试核实不存在时仍执行新的 get/search。其含义是设计上不依赖服务账号 native 当前性，不是证明任何真实平台封禁／MFA／登出行为。
- 原 [RPC adapter](rpc-backend.mjs) 与 [custody](credential-custody/README.md) 的旧 profile／验签／proof、pending／整套加密持久化、≤300秒／30秒、未知不重试／不回退均未改。**它们没有被接到新入口，新 claims 不能冒充旧 proof；没有新的凭据保管或交接实现。**

SQL 接收的是 JSONB，不能据此声称验证了原始 JWT 的重复键、签名、HTTP framing 或托管事务。真实入口仍须有完整的严格解析、可信验签和受控身份注入，不能把本测试的 SET LOCAL 当成认证。

<a id="registry-stop-order"></a>

## 3. 可靠停用的准确含义

1. 新固定锁 `(1446972231,2)` 在登记写入前取排他事务锁；RPC 与匹配 Hook 先取共享锁，**再**读权威登记，直到事务结算。登记任意其他字段变更须推进 epoch；不准退 epoch／DELETE／TRUNCATE，重新启用不复活旧 bearer。这只证明本库合作路径的单调性。
2. **撤销先取锁并 COMMIT：** 等待的 RPC／匹配 Hook 重新读取已提交登记，旧 claims 拒绝／不再提升；不能拿等待前的旧快照授权。
3. **读取先取锁：** 即使函数已经返回，撤销 writer 仍等待读事务真正 COMMIT／ROLLBACK。读取可以先提交；撤销实际 COMMIT 后才可说登记停用已生效。发起操作、收到 UPDATE 行数或读到未提交变化都不是可靠停用确认；没有有限等待时长承诺。
4. 真实管理入口将来必须由可信控制面完成登记停用／epoch 推进并确认精确提交。**未知结算不能报告停用成功或自动重试／重开；具体对账与交接协议尚未实现。** 这不是现在交给用户执行的 SQL／控制台任务。
5. 最后 gate 与持久 COMMIT 之间仍有时间窗口：检查前到期拒绝并回滚，检查后才到期的在途事务仍可能提交。RG11 明确观察允许窗口，不能计作严格当前性修复。

DO 本地 pending 不等于数据库全局撤销，锁／计数也不能抵御特权绕过、整个数据库旧快照恢复或历史执行者。新候选没有跨 Auth／DO／PG 原子事务，没有独立当前头／独立恢复域或 exactly-once 证明。

## 4. 针对性验证的真实覆盖

所有业务记录、身份、事件和 claims 都是新建合成数据。测试成功 helper 只在观察到实际 PG COMMIT 后返回；函数返回自身不代表提交或对外送达。

| ID | 本地观察／断言 |
|---|---|
| RG01 | 空登记和列默认 disabled／isolated 均拒绝；普通用户／错 session／外 issuer、恶意 metadata 和旧保留字段不提升。 |
| RG02 | 新 profile／authority／元组准确绑定；300硬上限、60收紧、登记截止 capping；无效输入与任何 client_id 不获得网关能力。 |
| RG03 | 实际角色／函数／表 ACL、RLS、固定 search_path、无 PUBLIC／旧 ungated 路径；原 native／B schemas 不存在，重复／错误标记安装拒绝。 |
| RG04 | 原 get/search DTO、分页／游标、跨 Owner 不可见、网关≠用户、搜索动作授权仍有效，实际 COMMIT 后才发布测试结果。 |
| RG05 | 畸形／混合／旧 profile、角色／方法／隔离级别／epoch／期限错误先于不可信 identity 拒绝；特权测试宿主临时收回登记 SELECT 时同样失败关闭，无新游标。 |
| RG06 | 已撤销／替换／再启用后的旧未过期 claims 拒绝，epoch 不能倒退／重置；另用仅宿主可构造的**未签名合成**当前 epoch 输入，独立验证 disabled／各非 active 状态／未开始或已结束窗口都拒绝，不把 epoch 不匹配当全部状态覆盖。 |
| RG07 | 精确观察等待者被指定登记 writer 阻塞；writer 真正 COMMIT 后，RPC 拒绝并 ROLLBACK、匹配 Hook 仅普通 role，无游标效果。 |
| RG08 | search 函数返回而新游标对旁观连接仍不可见，登记共享锁仍在；撤销被该读事务阻塞。读先 COMMIT 后 writer 才完成 UPDATE，再确认撤销 COMMIT；旧 claims 下一次拒绝。 |
| RG09 | 业务 Owner 锁等待中提交用户 session／Client／Grant 撤销，仍分别返回原 UNAUTHENTICATED／FORBIDDEN，无游标、完整绑定基线不变。没有用弱网关语义放宽用户撤权。 |
| RG10 | 初始 gate 已过、业务等待中以 PG 时钟实际观察 claims 到期；最后 gate 拒绝，事务 ROLLBACK，无新游标。 |
| RG11 | 两个 gate 返回时未过期，随后 PG 时钟越过 exp 再实际 COMMIT；允许的在途窗口中一个游标才变为可见，相同到期 claims 下一次拒绝。**不是直到 COMMIT 都有效或真实 JWT 实验。** |
| RG12 | 登记 writer 未提交期间，不相关普通 Hook 和含 client_id 的输入不排队、不提升、普通 exp 不变；不安全 Hook 隔离级别仍拒绝。 |

每次业务 reset 保留原 seed 四条管理员 binding，完整基线 **[4,0,0]**；三张绑定表逐行前后比较、authenticator 行数为0，不删除原四条来制造“全库为空”。失败不会 skip／降低断言。

### 实际命令与结果

在已确认 `/usr/local/bin/node`／`npm` 存在、Node22.22.3／非 root Linux x64 上执行：

```sh
NODE_OPTIONS= NODE_DISABLE_COMPILE_CACHE=1 node --check services/memory-api/registry-gateway.test.mjs
NODE_OPTIONS= NODE_DISABLE_COMPILE_CACHE=1 node --check services/memory-api/verify-registry-gateway.mjs

env -i PATH=/usr/local/bin:/usr/bin:/bin NODE_OPTIONS= NODE_DISABLE_COMPILE_CACHE=1 LANG=C LC_ALL=C TZ=UTC \
  /usr/local/bin/node services/memory-api/verify-registry-gateway.mjs
```

- 初版完整套件一次：RG01–RG12 **12pass／0fail／cancelled／skipped／todo，exit0，10398.08391ms**。
- 审查后仅加强 RG06：添加匹配新 epoch 的独立状态／有效窗口反例，不改实现、不删除原断言；针对变化后的套件完整一次：**最终12pass／0fail／cancelled／skipped／todo，exit0，10205.620053ms**。不累计为24项，也不把它与旧 G／V／B 等结果相加。之后仅文档／静态核对，不再重复 runtime。
- 两次实际引擎均为 **PostgreSQL17.11／170011，TCP空，fsync／synchronous_commit on**；`hook_connections=0`／`network_denials=0`、`cleanup_confirmed=true`／`timed_out=false`／`output_overflow=false`。没有 Auth／PostgREST／业务 HTTP／云访问、JWT 签发或验签；flags 始终否认 hosted admission／原 B 修复／耗时上界。
- 入口控制：launcher 额外参数 → 预期 exit1／`REGISTRY_GATEWAY_NO_ARGUMENTS`；直接测试缺专用 runner 标记 → 预期 exit1／`USE_REGISTRY_GATEWAY_RUNNER`，stdout均空、PG未启动。这两项不计作安全套件通过数。
- **失败如实保留：** 直接测试入口控制初次先遇到 `ERR_MODULE_NOT_FOUND: ajv`，未到预期 guard，组合命令在完整套件启动前停止；不是产品反例／套件红轮。按原 `contracts/memory-api` lock 补齐6包后，原 guard 断言通过；未移除 DTO／JSON Schema 校验。只读定位还曾引用不存在的 `sql-backend.test.mjs`，随后读取真实 `sql.test.mjs`，未改旧文件。
- 新 checkout 缺生成依赖，仅使用既有四包原 lock 的 `npm ci --ignore-scripts --no-audit --no-fund`，空私有 npm user/global config 与白名单环境／临时 cache，固定 registry、零 fetch retry；分别恢复 PG15包／identity1包／adapter2包／contract-validator6包。八份 manifest／lock 逐字未变，无升级或新依赖声明，临时配置／cache清理确认。固定 pg8.23.1、PG包17.11.0-beta.19、jose6.2.17、postgrest-js2.119.0、ajv8.20.0／ajv-formats3.0.1；vendor lifecycle／wrapper 不运行，原 `prepare.mjs` 只准备包内已审14链接。

launcher 使用0700随机 HOME／TMPDIR、0600所有权 marker、限定环境、独立进程组；每文件60秒／每测试15秒／外层90秒，stdout／stderr各≤64KiB，固定12发现数且不准 skipped／cancelled／todo。先确认进程组消失、目录inode／marker与仅剩自有标记，才清理；状态未知保留本次目录，不扫其他目标。原测试进程 network tripwire **不是 OS 沙箱或依赖恶意行为的全隔离证明**。

最终执行输入指纹（不含文档）：

| 文件 | bytes | SHA-256 |
|---|---:|---|
| sql/registry-gateway-fixture.sql | 14516 | `379eefe635aa0925db6529759577a693fc79535d815be8bc5e971af3df5b59de` |
| registry-gateway.test.mjs | 31291 | `c505a8e73ccc6f8e22cb31295327f949b35923bd5896a4fcd269bea38e552914` |
| verify-registry-gateway.mjs | 5876 | `e76c4a3e1599bcb305700f4239fa99973c0fc5b53090a0e2ebf9c00a155685fa` |

## 5. 未建立的门槛与下一步

**本单元只建立新保证下的本地 SQL 候选，不是真实准入。** 仍缺：

1. 真实签发／Hook 兼容性、普通登录不受影响、目标权限／自定义 role／暴露面与 PostgREST 实际事务／提交证据。`supabase_auth_admin` 测试 LOGIN 与合成事件不是平台调用证明；Hook 仍保持用户此前报告的“未配置”，本轮没有操作它。
2. 可信初次服务身份／指定 session 登记与凭据交接、严格新 profile 验签／保管接线、Secret 生命周期及可靠管理入口。平台封禁／登出不能作为该入口的替代确认；具体失效／未知结算／对账流程需先形成有界方案，不能让用户猜 SQL 或找 token。
3. 独立当前头／旧执行者排除／恢复防复活、密钥与恢复权限域等依据。登记／AEAD／本地version无法单独证明这些，也不证明物理磁盘复制、全损坏或恶意管理员安全。
4. 共享项目签发根仍不等于原独立根 P01；本单元没有修改 P01、放宽原业务或验收整个 PI-1／PI-2、十一操作或伙伴世界。

下一项低风险工作应先只读收敛可信登记停用／初次交接的具体协议和验收；若涉及真实账号／Hook／ACL／Secret／部署或新的实质保证取舍，集中提出准确影响与失败停点，再取得相应明确许可。**本说明不赋予任何这些权限，也不预先创建管理／恢复 API。**

公开问询继续保持 [`MANUAL_HANDOFF_PAUSED_UNCONFIRMED`](MANAGED_GATEWAY_CAPABILITY_QUESTION.md#manual-capability-question-paused)，原 PUBLIC 题文与公开复制稿逐字不动；不推断是否发布、不要求用户继续核对，无搜索／轮询／补发／换渠道。目录／Auth-health／两次CI／原自动发帖许可均不续用；无新增公共源抓取、连接器或真实项目／数据／凭据读取、真实 Auth、云资源／费用／部署／CI动作。

本单元同一固定分支 `arena/07d7ea5f-alaxee-personal-intelligence` 独立提交／推送，只在原 [Draft PR7](https://github.com/alaxeecc/Alaxee-Personal-Intelligence/pull/7) 评论交付并保留6977bytes原正文；无新分支、Ready／合并／部署。实际提交 SHA／评论以 GitHub 回读为准。旧实现／测试／B／native模型／strict witness／custody／适配器／SQL源／PI-1.4–1.6／依赖lock／工作流／冻结报告均不改，不重跑旧 G／V／H／D／R／N／P01–P12／恢复或 CI。

## 6. 后续收口：停用／初次交接协议与独立密码学 primitive

以上§1–5及12／0／10205.620053ms保持`1069dd7`本地 SQL 单元的实际范围。后续新增[可信停用与初次交接协议](REGISTRY_GATEWAY_HANDOFF.md)，明确COMMIT确认、未知结算不自动重试／重开、同事务操作回执尚无、初次普通身份→新proof所需durable pending尚未实现，测试host seed不能填这个窗口；不是生产管理／交接API。

本轮另加[新profile的独立密码学primitive](REGISTRY_GATEWAY_HANDOFF.md#registry-credential-primitive)与专用纯内存RP01–16：**16／0／exit0／292.443393ms、cleanup_confirmed=true**，仅合成签名／AEAD，明确允许私人历史检查／合法旧版本可重放，不能当当前授权或恢复。旧policy／DO／storage／fixtures／adapter／本SQL及RG套件逐字不动，新模块没有被它们接线；没有真实签发／刷新／持久交接或控制操作，RG／V旧结果不重跑不累计。新保证／B／strict witness与exit2／P01／用户权限、公开问询暂停及真实准入门槛均不变。

用户最新说明整个项目（含main）未部署，保留误点合并后的基线继续开发；合并不是验收／发布授权，不整批回滚。交接相关[缺陷→回归→具体修复提交／main或分支归属索引](REGISTRY_GATEWAY_HANDOFF.md#registry-defect-lineage)保留V13–17真实红绿与未解决依赖，不保证没有未知bug。

## 7. 后续本地首次材料日志：pending已验证，生产交接与登记回执仍未建立

§6是c652的前置检查点。新[首次交接材料日志](REGISTRY_BOOTSTRAP_LOCAL.md)独立实现初始refresh密封stage、外发前pending／实际整行事务与sync、仅一次合成exchange，未知跨真正workerd终止／重建保持，成功只到sealed-unreleased。RB01–15最终**15／0／exit0／23773.698074ms**；保留[隔离ACK未知时误用内存读的RB15红绿回归](REGISTRY_BOOTSTRAP_LOCAL.md#bootstrap-isolation-ack-regression)，不是本SQL缺陷或已部署事故。

初始材料的真实来源／普通session登录认证、控制面／同事务登记回执与COMMIT未知对账、唯一holder／旧入口排除、Secret生命周期、发布与独立当前性／恢复均未建立；新内部原语和仅本地fixture不接本SQL／Hook／RPC或旧DO，没有生产交接／token入口，也不把status／isolated当可靠登记停用。原SQL／RG12／RP16／V17及B／native／strict等源与历史结果不改不重跑、不混加；真实账号／Hook／ACL／Secrets／资源／费用／部署／CI及公开问询暂停边界不变。下一本地优先收敛可信登记操作回执／未知结算，仍不是开放真实服务。

## 8. 后续本地停用回执／未知COMMIT观察：原子结算依据已验证，真实管理与当前性仍开放

§7保留983434c的已交付检查点。新[登记停用本地单元](REGISTRY_STOP_LOCAL.md)在全新自有PG、原registry fixture上单独安装扩展：stop先取原排他事务锁／核完整十一字段前像，disabled＋revoked／epoch+1与原op／前后像／xid回执同事务；双表deferred约束核最终提交像。默认关闭的内部observer只做原op的READ ONLY观察，完整精确核验且自己的COMMIT已确认才返回本地事实；缺回执不证明回滚／不重放写，原回执存在而当前登记不同不能当当前停用。

RS01–17最终**17／0／exit0／4136.117551ms、cleanup_confirmed=true**；[RS16真实deferred中间态缺陷](REGISTRY_STOP_LOCAL.md#registry-stop-commit-regression)的16／1→只修SQL／四MJS不变17／0，再保留原反例加强晚序触发器17／0，完整证据单列。不是旧SQL／custody缺陷或已部署事故。原SQL源／RG12／RP16／RB15／V17、B／native／strict／旧adapter和业务权限、依赖lock／工作流不改不重跑；只在本次新临时库追加本地表／函数／约束，不是托管migration或生产接线。

**没有真实控制认证／管理API、先行持久控制意图／生产writer、可信当前主库或独立恢复**；target UUID／回执同库自洽不等当前性。`registryStopConfirmed/authorizationGranted/credentialsPublished/hostedAdmission`恒false，本地当前行匹配也不准发布凭据或宣称可靠停用服务。下一本地优先是原控制意图持久化／单次派发／未知跨实际重建保持；真实账号／Hook／ACL／Secrets／新数据资源费用／部署仍须具体决定，公开问询暂停与原一次性许可边界不变。

## 9. 后续本地控制意图：先持久记录才单次派发，未知不靠重建续发

§8保留219a8be的已交付检查点。[新本地意图日志](REGISTRY_STOP_INTENT_LOCAL.md)在实际workerd／SQLite记录固定profile／object／target、同一原op与完整十一字段前后像，真实整行事务／sync确认后才stage；单次lease先消耗，完整pending／sync确认后才经合成私有桥接调用未改stop SQL。没有真实管理／发布入口，普通HTTP404。结果未知／超时／丢ACK／完整transport成功均保留原pending，不重发／换元组／重开。另行observer的原历史精确COMMIT与当前行相同或不同，只是观察事实，不修改journal／授予权限。

最终RGI01–17 **17／0／exit0／25483.517142ms、cleanup_confirmed=true**。保留RGI05实际prepare失败仅内存halt／丢原记录的15／1→只修新原语16／0；再追加RGI17实际失败标记也不可写、重建旧empty仍分配新op的16／1→只修原语17／0。最终仅本构造新建表才有一次prepare资格，所有已有表／实际重建均不恢复分配／派发lease；不冒称写不进去的记录已持久。详细回归、四轮计数与六源指纹见[说明](REGISTRY_STOP_INTENT_LOCAL.md#registry-stop-intent-regressions)。不是旧SQL／bootstrap缺陷或已部署事故，不与旧suite累计。

这是本地日志和新临时PG的合成桥接，不是生产控制writer、控制身份认证或托管当前来源。原SQL／observer／RS17、RB15／RP16／RG12／V17、用户业务权限、B／native／strict及exit2、依赖／工作流不改不重跑，本轮无安装／云操作／CI。全部生产停用／授权／发布flags恒false；ban／logout仍不等于登记撤销，JWT≤300秒不是全系统固定停止上界。

下一先有界收敛原持久意图→只读原op精确观察→仅私有原结算事实持久化，不清未知pending／不重试stop／不发布；真实控制认证／最小ACL、初始session来源／唯一holder／旧入口与发布接线、Secret生命周期、独立当前性／恢复仍缺。真实账号／Hook／ACL／Secrets／新数据资源费用／部署或实质保证取舍继续先给具体方案再取得决定，公开问询暂停与原一次性许可边界不变。

## 10. 原op只读观察与私有事实保存：不清意图、不把旧快照当当前授权

§9保留c78的当时下一步；[本轮私有观察日志](REGISTRY_STOP_SETTLEMENT_LOCAL.md)已接通原持久pending→同一原op／完整十一字段前后像→未改observer自己的实际READ ONLY COMMIT／关闭→另表保存。观察前先在真实SQLite事务／sync记录本次序号及完整原意图，gate外一次受信观察，返回须严格绑定原profile／object／target／op／全像和序号，再事务内核整份旧历史／原行、仅本次转recorded／真实sync。原意图无UPDATE／DELETE，无stop sender／任意settle输入／clear／release。

保存的历史精确COMMIT与`currentRowMatchedWhenObserved`只是当次快照；独立当前性／生产停用／授权／发布仍false。无回执、另op／相同revoked／高epoch、timeout／观察自己COMMIT未知／实际ROLLBACK tag不证明原COMMIT或回滚；observing跨实际workerd重建仍不重观／覆盖，迟到旧结果不复活。status／重建不补认旧write ACK，已有精确历史不因后来缺receipt而抹除。固定可信seam／echo／同库材料不是控制认证或独立当前主库；恶意宿主／一致假历史与整体旧快照仍不防。

最终RGS01–20 **20／0／0cancelled／exit0／41509.008913ms、cleanup_confirmed=true**，与RGI／RS等分开。[RGS14反例及未成功尝试](REGISTRY_STOP_SETTLEMENT_LOCAL.md#registry-stop-settlement-regression)保留：有界观察RPC唯一19／1，仅移总race仍19／1，最终只修新原语将timer严格限gate外得20／0，五份见证第三至五轮逐字不变。gate内sync须真正返回后再核期限，不承诺强制结束不合作存储或全系统固定停用上界。旧SQL／observer／intent、原用户权限、B／native／strict／exit2、依赖／工作流不改不重跑，无安装／云操作／CI或生产入口。

下一先只读收敛可信控制入口／最小权限、当前登记与凭据发布接线的缺口和具体准入方案，不以本地20项替代真实控制身份／初始session来源／唯一holder／Secret生命周期／旧执行者排除／独立当前头与恢复。sealed-unreleased不发布；真实账号／Hook／ACL／Secrets／部署、新数据资源费用或实质保证取舍继续具体方案后集中决定，公开问询暂停与已消费许可边界不变。

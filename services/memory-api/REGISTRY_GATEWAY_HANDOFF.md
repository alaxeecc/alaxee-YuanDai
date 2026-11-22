# 可信登记网关：停用、初次交接与失败停点

> **最新本地进展：** [停用控制意图日志／单次派发／未知跨真实重建保持](REGISTRY_STOP_INTENT_LOCAL.md)最终RGI01–17 **17／0／exit0／25483.517142ms**；原op／目标／完整前后像在实际SQLite事务／sync先落盘，pending确认后才一次合成桥接调用原stop SQL，所有结果均不清pending／重发。保留RGI05及RGI17两组红→仅修原语→绿；已有表包括empty在重建后都不恢复分配／派发资格。仅本地日志，不是生产控制认证／可信当前主库或可靠停用服务，全部生产停用／授权／发布flags仍false；当前边界以§10及新说明为准。
>
> **前置219本地进展：** [登记停用同事务精确回执／未知COMMIT只读观察](REGISTRY_STOP_LOCAL.md)最终RS01–17 **17／0／exit0／4136.117551ms**；保留[RS16延迟提交中间态缺陷](REGISTRY_STOP_LOCAL.md#registry-stop-commit-regression)的16／1→只修SQL／四MJS不变17／0，再加强晚序反例17／0。只在新临时PG实现，没有生产控制认证／先行持久控制意图／可信当前主库或可靠停用服务，生产停用／授权／发布flags恒false。当前边界以§7–9及新说明为准。
>
> **前置bootstrap进展：** [首次交接材料日志](REGISTRY_BOOTSTRAP_LOCAL.md)已实现加密stage→durable pending／真实sync→单次合成exchange→sealed-unreleased，RB01–15最终**15pass／0fail／exit0／23773.698074ms**；另保留RB15隔离ACK缺陷的14／1红轮与修复。没有host seed、真实登录／来源认证、生产管理／交接或凭据发布。下文§1–6保留前置c652协议／RP历史，不把密码学／bootstrap／新PG结果混计。
>
> **`LOCAL_SYNTHETIC_ONLY`／`REGISTRY_AUTHORITY_LOCAL_ONLY`／`HOSTED_ADMISSION_NOT_ESTABLISHED`。** 前置c652收敛协议要求，未实现生产控制面、初次交接、恢复或新的DO；其实际新增的是[独立密码学 primitive](#registry-credential-primitive)及纯内存合成验证，不是把旧 custody 接到新 profile。
>
> 用户最新明确：**整个项目（包括 main）尚未部署，仍是初始调试；保留已合并基线，继续正常开发。** PR6 的误点合并不是技术验收／发布授权；不整批回滚、不改写历史，也不因已合并就忽略缺陷。已修复项、回归测试、所在提交与尚未实现的门槛分开列于[§7](#registry-defect-lineage)，不能保证不存在未知 bug。

<a id="registry-handoff-boundary"></a>

## 1. 有界 Plan、权限与真实状态

基线为固定分支 `arena/07d7ea5f-alaxee-personal-intelligence` 的 `1069dd7e344cf267c28cab9c5c84484c7e726faf`；[PR7](https://github.com/alaxeecc/Alaxee-Personal-Intelligence/pull/7) OPEN／Draft／base main，main 核对值为 `d9e86795448bd8e58a1a87043acf71703ef8dd9a`。在既定低风险持续委托及[registry-authority 的明确决定](REGISTRY_GATEWAY_CANDIDATE.md#registry-authority-decision)内，先只读复核登记 SQL、RG06–12、旧 policy／storage／custody／fixtures、V13–17 和 adapter，再把工作限定为本协议、新 profile 的独立验签／整套密封 primitive、专用测试／launcher及三个现有文档的前向集成，共七路径。最初 primitive 草稿不作已验证结果；下列完成范围以实际测试与交付为准。

**不做：** 不改旧 policy／DO 状态机／schema／fixture／launcher、SQL／Hook／RPC／adapter／B／native／strict witness、旧测试／依赖声明或 lock／工作流／冻结报告；不创建控制／enrol／reset／恢复 API。不读真实配置、账号／用户 session、业务／记忆、JWT／JWKS／key／Secrets、日志或账单，不执行真实登录／签发／刷新、启用 Hook、资源／binding／ACL／部署／费用或 CI。新模块只接受调用方显式传入的配置和密钥材料，本次全由合成测试在内存生成。

- **控制面：** 将来由项目拥有者本人授权、认证且限定目标／动作的可信入口负责；不是另找一个管理员，也不把 SQL／安全参数交给用户猜。网关 bearer 不能授权自己登记、停用后重开或恢复。
- **网关 holder：** 只应持有服务端凭据，不具备登记 DML；本地停发不等于数据库撤销。
- **权威：** 新网关 bearer 的本项目访问以登记为准。平台服务账号 ban／logout 不是登记停用；用户 Owner／Actor／Client／session／Grant 等原业务授权仍逐请求验证，不适用较弱的网关语义。
- **c652基线缺口：** 当时SQL没有控制操作回执／对账表或管理函数；旧DO没有初次交接入口；旧adapter固定旧schema／profile。后续仅新增[本地bootstrap](REGISTRY_BOOTSTRAP_LOCAL.md)、[独立停用SQL fixture／只读observer](REGISTRY_STOP_LOCAL.md)及[本地控制意图日志](REGISTRY_STOP_INTENT_LOCAL.md)，未改旧SQL源／DO／adapter、没有生产管理或恢复状态机；本文协议术语不自动成为公共响应。

<a id="registry-stop-protocol"></a>

## 2. 可信停用：必须确认的是登记事务，而非按钮或本地状态

### 2.1 将来控制面的最小顺序（尚未生产实现）

1. **先认证并限定目标。** 核准唯一项目／登记、预期 issuer／subject／session／generation／epoch、动作与发起依据；不从数据面请求、metadata、旧 bearer 自报内容或普通用户身份推导控制权限。没有可靠目标与控制权限就不执行。
2. **先持久记录非秘密操作意图。** 为这一次动作分配 op ID，记录预期旧元组／epoch及目标停用后像；不得记录 access／refresh／签名私钥／wrapping key，也不以 JWT 全文或其摘要充当授权凭证。意图写入未知时不继续外发。op ID 本身不是数据库已提交、Auth 幂等键或 exactly-once 证明。后续[RGI01–17本地日志](REGISTRY_STOP_INTENT_LOCAL.md)已验证原op／完整像、pending／sync先于单次派发、未知与真正重建不续发；**生产控制认证／受保护调用来源／当前性与生产持久结算仍无**，不能把本地内部seam当管理授权。
3. **在登记事务内取既有排他锁，再重读／比对。** 使用已验证的 `(1446972231,2)` 排他事务锁；取得后读当前行、核预期，条件不符则不盲覆盖。单次转换将 `enabled=false`、`state=revoked`，并严格推进 `credential_epoch`。不删除／清表、不倒退／绕回、不借换 generation 重置 epoch。必须先核数值可推进；耗尽时保持关闭，不转浮点近似或从1重来。
4. **精确后像与操作结算依据须同事务绑定。** 将来生产路径需把op／预期前像／实际后像的最小非秘密回执与登记变更置于同一事务；c652没有此实现，后续[本地扩展](REGISTRY_STOP_LOCAL.md)已验证同事务及提交期最终像，但**生产控制认证／ACL／writer仍无**。本地意图记录或UPDATE RETURNING不是它；任一断言失败须回滚，不能先报告成功再补回执。
5. **观察真正 COMMIT 才报告登记停用。** 能确认目标事务提交及精确结果，才可报告 `STOP_COMMIT_CONFIRMED`。成功范围仅为同一登记 gate 覆盖的网关入口；未排除的旧入口、并行持有者、整库旧快照或其他服务不能顺带认证。

本地 holder 的停发／隔离可以作为附加保护，但不能代替第3–5步；其写入也必须有自己的确认，不能把一个未知写说成持久隔离。平台服务账号撤销／清理若将来需要，另依真实 Auth 准入办理，不能反过来作为登记 COMMIT 证据。

### 2.2 并发与未知结果

- **读先持共享锁：** 停用 writer 等读事务结算。函数已返回但尚未 COMMIT 的读仍可先提交；只有停用真正 COMMIT 后才成立上述确认。没有固定等待／全系统停止上界，不把 JWT≤300秒当成这种上界。
- **停用先 COMMIT：** 等待 reader／匹配 Hook 必须锁后读到新登记，旧 claims 拒绝／不再提升。原 [RG07／08](REGISTRY_GATEWAY_CANDIDATE.md#registry-stop-order)已在实际本地 PG 观察两种排序，本轮不重复跑。
- **断连、超时、COMMIT 回复丢失：** 记 `STOP_SETTLEMENT_UNKNOWN`，不能报成功，也不能据此说未提交。停止本次流程；**不自动重试 UPDATE、重开、换 session／generation、再次登录或清 pending**。取消等待不是回滚确认。
- **对账不是重试或恢复。** 仅在另行明确范围、能证明目标／当前读取来源、排除陈旧副本及相关旧执行者后，由可信控制面对原op做有界只读核验。精确同事务回执与登记后像才可能收敛原结算；只见“当前行恰好revoked／更大epoch”不能证明是哪一次操作提交。c652没有回执；后续[本地只读观察](REGISTRY_STOP_LOCAL.md)已区分缺回执未知、精确原提交与当前登记差异，但**未建立生产可信当前来源／权威通道**，真实未知仍是停点，不把同库target UUID当当前性证明。
- **重启／旧快照：** 不能靠新进程、合法旧密文、本地递增版本或恢复旧配置推定“现在允许”。缺独立当前头／连续性／先行隔离／旧执行者排除仍不恢复服务，见既有[恢复准入要求](../../contracts/governance/recovery-admission/README.md)。

<a id="registry-bootstrap-protocol"></a>

## 3. 初次交接：不能把测试 seed 当协议

### 3.1 必须分开的四件事

| 阶段 | 必要事实／失败停点 |
|---|---|
| 初次服务身份／指定 session 取得 | 必须是另行获准且可信绑定的服务身份与**唯一指定** session、非 OAuth client 的支持路径；普通登录得到的 token 不是 registry 网关 token。不得取用户 token／service_role／项目签名私钥代替。普通签名 token 也不独自证明完整 native 当前性；本候选不恢复原 B 的 native 保证。实际创建／登录／身份核对通道尚未准入 |
| 交接前的安全 holder | 服务凭据不能经过聊天、Git、浏览器 token 返回、日志或公开 HTTP。目标对象／binding、可信配置、静态公钥、Secret 配置与权限／处置路径须先明确。来源、存储写入或唯一持有者排除不能确认就不激活登记 |
| 本项目登记激活 | 新 profile 的 Hook 只对 active／enabled 精确登记提升；激活必须是可信控制事务并确认 COMMIT，保留操作意图／精确后像要求。缺真实 ACL／旧入口排除／当前性依据就不执行，不从本地 SQL 安装推定已具备 |
| 第一份提升凭据与发布 | 若需 refresh 才取得新 proof，必须**先持久 pending，再且仅再一次外发**；完整结果／EOF／验签／元组／时间／整套密文和实际整行事务后置条件／sync都确认后，才可能发布。未知不清 pending、不用旧 access fallback、不自动登录或重试；发布前仍需状态／时限／30秒余量与当前登记 gate，而非只看验签成功 |

这里的顺序是将来实现必须满足的约束，**不是已获准执行账号／Secret／登记动作的运行手册**。跨 Auth／holder／PG 没有原子提交；登记 active 时，数据库已经可能接受与之匹配的 bearer，即使 holder 尚未完成发布。不能承诺“等本地状态 active 才赋予数据库能力”；排除其他持有者与所有旁路、失败后可靠停用仍是激活前门槛，不在本轮新增这种保证取舍。

### 3.2 已定位但未实现的 bootstrap 衔接点

旧 `custody.mjs` 仅能从**已经 active 且含旧 profile 合法完整集**的行转换到 refresh_pending；新空存储永远 isolated／version0。新 profile 验签器则正确拒绝普通 authenticated token。另一方面，新 Hook 在登记 disabled／isolated 时不会输出新 proof。因此：

- 不能先把普通登录集塞进 active，再假装完成过新 profile 验签；不能把配置 enabled 或生成一个 session 当作交接完成。
- 不能先手工 refresh 拿到成功结果，随后 host seed version1，隐去那次外发之前没有 durable pending 的窗口。
- 在c652基线，初次服务身份／首次提升所需凭据的**专用受保护交接阶段及 durable pending**、结果未知的跨进程保持、迟到结果排除、失败后的可信登记停用仍缺单独实现；不能借旧 active→pending 或密码学测试声称覆盖。后续[本地材料日志／RB01–15](REGISTRY_BOOTSTRAP_LOCAL.md#bootstrap-local-evidence)已验证其中stage／pending／未知与迟到处理，**但不认证初始refresh的真实来源，不登录、不作登记事务或发布**；完整可信交接及失败后的可靠停用仍开放。
- `fixtures.mjs` 的 `unsafeGetDurableObjectStorage`／seed 是可信本地测试宿主直接写新库的能力，不是生产 API、可信交接实现或部署权限。新 primitive 没有调用它，也没有另加 seed。

初次登录本身若发生结果未知，同样不得自动重复制造 session；没有被证明安全的排除／处置依据前，保留未知并关闭。这不是删除记忆、封用户或取消项目，只是该服务凭据链路不准开放。

<a id="registry-handoff-failures"></a>

## 4. 失败处置矩阵（协议要求，不是新运行测试结果）

| 发生处 | 必须保留／停止的内容 | 明确禁止 |
|---|---|---|
| 目标／身份／权限无法确认 | 未授权目标不操作；不发布凭据 | 试读完整配置／Secrets、改用更高权限或让用户找 token |
| 意图或 holder 安全存储未确认 | 不继续下一次外部动作；保留未知状态 | 仅内存记 pending、外发后才补写 |
| 登记事务已明确回滚 | 报该操作未生效；先前授权不能被称作已撤销 | 报可靠停用成功、未经新范围自动重试 |
| 登记 COMMIT 未知 | 保留 op／预期前后像；停发并等待可信对账能力 | 推定没提交、重开／改元组／重发来“探测” |
| 首次或后续 refresh 已发／回复未知 | 同一 pending／op／基础版本／完整旧密文跨重建保持，拒绝服务 | 重用旧 refresh、refresh retry、旧 access fallback、清 pending |
| 完成写入／整行／sync 未确认 | 不发布新 JWT，不能声称完成已持久；仍须可靠登记停用路径 | 把 RETURNING／AEAD／一次 SELECT 当物理复制或结算证明 |
| 结果迟到／已隔离／已停用／元组改变 | 不覆盖隔离，不自动恢复；检查当前控制状态 | 用旧成功结果覆盖新控制决定 |
| 恢复旧 snapshot／旧配置或换进程 | 缺独立当前头与旧执行者排除时继续关闭 | “密文能打开”即重开、重置 epoch／凭据版本或用新 generation 绕过恢复门槛 |

<a id="registry-credential-primitive"></a>

## 5. 前置c652实际实现：独立的新 profile 密码学 primitive

新 [registry-policy.mjs](credential-custody/registry-policy.mjs) **只在进程内执行密码学函数**，不是 DO、签发器、授权器、管理服务或交接入口。没有网络、环境变量／凭据发现、持久写、refresh、注册、发布、alarm／reset／恢复操作，也未被旧 runtime／adapter 引用。

- `createRegistryCredentialPolicy(rawConfiguration, wrappingKey, objectId)` 使用显式可信参数；缺配置／`enabled !== true` 返回 null，不读取／转换 key 输入；显式开启但无效则统一拒绝。复用**未修改** `policy.mjs` 的严格 JSON／配置形状／AEAD 工具，**不复用旧 profile 的 binding 或授权断言**。此函数不创建账号、对象或云资源；64位小写 hex object ID 只做格式／绑定检查，不证明 namespace 中真实固定名字或唯一对象。
- profile 固定 `supabase-auth-registry-read.v1-local-candidate`，authority 固定 `project_registry`，预留的独立本地 singleton 名为 `registry-gateway-credentials.v1-local-candidate`。SHA-256 binding 另加 registry domain，并覆盖 profile／authority／singleton／对象 ID、origin／routing key、subject／session／generation／epoch、validUntil、wrapKeyId 与静态 JWKS；不允许调用方把 authority 切成 native。没有 namespace／binding 被创建。
- 仅静态公钥 ES256；严格闭合 JWT 头、规范 base64url、正确签名与重复键／UTF-8 检查；核精确 issuer／服务元组／audience／role、非匿名／AAL、新 proof 的闭合四字段、任何 client_id 或旧 pi1_gateway 均拒绝。`iat`／`exp`／`nbf` 必须合规、寿命≤300秒，exp 不超配置截止。**没有查询现行登记、实际更短 TTL／valid_from、Auth 或用户权限；这些仍由可信 runtime／数据库 gate 决定。**
- `verifyAccess` 只返回冻结的 `{expiresAt,issuedAt}`，不返回允许访问回执。`seal` 先验签及精确 exp，再以 AES-256-GCM 将 access＋refresh 包在一个 envelope，AAD 绑定上述 binding／凭据集 version／JWT exp；这不是事务写入或 durable pending。key 不可导出、不从返回值暴露；普通异常统一 `GATEWAY_CREDENTIALS_UNAVAILABLE`，无原始 token／crypto 错误 cause。
- `unseal` 只接受四字段密码学记录 `{version,expires_at,nonce,envelope}`，AEAD 后仍核完整集、签名、元组与 signed exp。它允许**私人历史检查**已过期但原签名合法的集，绝不是发布／refresh 许可。完整实际存储行／state／op／binding／整套后置条件、sync／时限余量／当前登记与发布检查必须由未来 runtime 另做，不能因为该方法拒绝多余字段就略掉完整行验证。
- 对调用记录先取无 getter／额外键／自定义 prototype 的自有数据字段快照，避免调用方在 await 中换掉待加密／解密的值；不是恶意同进程／宿主隔离。版本范围1–9007199254740990；配置 epoch 沿用原严格 parser 的1–9007199254740990，SQL 上限为9007199254740991，**不宣称全 SQL 数值范围均可联调**。将来激活／换凭据应在共同可表达范围并预留撤销推进；达到上限只关闭、不绕回。`timeoutMs` 仅复用配置解析、不属于密码学身份，本模块根本不执行 transport。
- **没有反回滚／独立当前头。** RP16 故意观察 version2 后仍能打开合法 version1，并在重建纯 policy 后再次打开；这是局限的成功观察，不是恢复或防重放通过。旧、新 profile 的 envelope 即使共用测试 AES key 也不互认；纯新 token 不能满足旧 verifier，新的 verifier 拒绝混合 proof，但没有声称审计／关闭了所有旧可达入口。

<a id="registry-handoff-validation"></a>

## 6. 前置RP定向验证与可复查命令

本节16项／292.443393ms仅为c652纯内存证据，未重跑。[后续RB runtime验证](REGISTRY_BOOTSTRAP_LOCAL.md#bootstrap-local-evidence)另列，不改变本节历史flags或累加通过数。

新 [registry-policy.test.mjs](credential-custody/registry-policy.test.mjs) 使用新随机测试公私钥、wrapping key、refresh、元组和 object ID，全部只在内存。没有保存／提交签名私钥、JWT、refresh 或密文样本；纯内存重建不是 workerd／SQLite 重启测试。

| ID | 实际覆盖 |
|---|---|
| RP01–02 | 默认关闭不触 key；启用配置／公钥-only／严格形状／元组与数值范围；无效 wrapping key／object ID 拒绝 |
| RP03–04 | 有效 ES256 的仅事实返回及冻结；每项固定元组／闭合 proof、authority 与类型／缺字段拒绝 |
| RP05–06 | 纯新旧 profile 不互认，新 verifier 拒绝混合旧 proof；任何 client_id，含 historical 模式均拒绝 |
| RP07–08 | 对正确合成签名的重复／转义重复字段、坏 JSON／UTF-8 拒绝；错 key／alg／kid／typ／远程 key 头、非规范 base64url／compact 编码与长度拒绝，无 JWKS 发现 |
| RP09 | 独立的300秒边界／截止／nbf／整数类型，固定测试时钟，不以 TTL 错误遮盖截止反例 |
| RP10–11 | 完整双 token 密封／随机 nonce／最大版本；密文、nonce、AAD version／exp 任一改变拒绝；拒绝不合规 refresh／无验签 token |
| RP12 | 所有 binding 身份分量、对象与密钥分离、旧 envelope 跨 profile 拒绝；传输预算变化不是授权身份变化 |
| RP13 | 测试拥有者用合成 key 生成**AEAD 正确**但明文／签名／proof／exp 错误的 envelope，仍拒绝；不是只测密文篡改 |
| RP14 | 异步期间调用方变更不影响快照；getter／toJSON 不执行，隐藏／symbol 额外字段与自定义 prototype 拒绝 |
| RP15 | 过期只可历史检查，不可 seal／取得发布回执；不是允许发旧 bearer |
| RP16 | 明确保留合法旧版本可重放的局限及无管理／发布接口；不把密码学完整性当当前授权 |

实际执行于已核存在的 Node22.22.3，仓库根：

```sh
for p in services/memory-api/credential-custody/registry-policy.mjs \
         services/memory-api/credential-custody/registry-policy.test.mjs \
         services/memory-api/credential-custody/verify-registry-policy.mjs; do
  NODE_OPTIONS= NODE_DISABLE_COMPILE_CACHE=1 /usr/local/bin/node --check "$p"
done

env -i PATH=/usr/local/bin:/usr/bin:/bin NODE_OPTIONS= NODE_DISABLE_COMPILE_CACHE=1 LANG=C LC_ALL=C TZ=UTC \
  /usr/local/bin/node services/memory-api/credential-custody/verify-registry-policy.mjs
```

- 三份新 MJS 语法检查通过；完整新套件**仅一次：RP01–RP16，16pass／0fail／cancelled／skipped／todo，exit0，292.443393ms**。没有本轮已复现产品缺陷／红绿修复，不能把新功能测试首轮全绿说成消除了 bootstrap 或全部未知 bug。之后只作文档／静态交付检查，不重复运行未变套件。
- [专用 launcher](credential-custody/verify-registry-policy.mjs) 验证固定16发现数、TAP计数、范围 flags、stderr空和 `network_attempts=0`；`cryptographic_candidate_verified=true`，**`handoff_implemented=false`／`hosted_admission=false`**，`cleanup_confirmed=true`／`timed_out=false`／`output_overflow=false`。每测试5秒／文件20秒／外层30秒，自有进程组、0700临时 HOME／TMPDIR、0600随机所有权 marker、inode／目录／进程清理检查，输出各≤64KiB；未知清理不扫其他状态。network tripwire 在加载依赖前设置，但不是 OS 沙箱或恶意依赖全隔离。
- 额外 launcher 参数、缺专用 runner 标记两项入口控制，均预期／实际exit1、stdout空，未开始 suite／生成测试密钥；不计作另两项安全通过。
- custody 生成依赖缺失，仅按原 lock 以 `npm ci --omit=dev --ignore-scripts --no-audit --no-fund --registry=https://registry.npmjs.org --fetch-retries=0` 恢复 **jose6.2.17 一包**；使用空 user/global npm配置、自有私有 HOME／cache／TMP、限定环境，清理已确认。没有安装 Miniflare／workerd／esbuild、升级、vendor lifecycle、audit或fund；四个既有子包的八份 manifest／lock逐字不变。只读检查曾误引不存在的 `services/memory-api/identity/package.json`，随后按 tracked 路径确认实际 `contracts/identity`；不是运行缺陷或红轮。
- 交付元数据 guard 首次误把 `gh` 放进测试用 `env -i`，移除了平台已有认证环境，CLI本地exit4／未取得PR结果，后续workflow核对也未执行；不是远端权限结论／产品红轮。改为普通环境直接调用 `gh`、仅将响应交给受限Node解析后，PR7 OPEN／Draft／父HEAD、6977bytes原正文／SHA均核对通过，workflow424704588仍disabled_manually／历史runs2。原连接未改，没有显式查询／输出／另存凭据、要求用户提供token或重连，也未启用／rerun／dispatch CI。
- 旧 RG01–12 的 **12／0／10205.620053ms** 和 V01–17 的 **17／0／29406.91114ms** 保持各自原输入／历史范围，**不重跑、不累加**。新旧 suite 不混计，B／native／strict witness及exit2、G／H／D／R／N／P01–P12／恢复／CI未运行。没有 Auth／DO runtime／PostgREST／HTTP／真实签发或云访问、真实持久复制／当前性证据。

三份新增源文件的执行指纹如下；旧工具由父SHA限定、依赖由未改原lock限定，**不是完整传递依赖树指纹／审计**：

| 文件 | SHA-256 |
|---|---|
| credential-custody/registry-policy.mjs | `65bbcad8e735ca62af8b70d9f4236f1b5daa3f1a4a661d0ff7e70797ad21c51f` |
| credential-custody/registry-policy.test.mjs | `1eb4f4a88b5fe290f4860363dfd4e1fd1950ad2f1a5fc3b339301c5eabeb91ae` |
| credential-custody/verify-registry-policy.mjs | `1dc6610fc8b57baa6f6f8295360ef13cc971e8fcb8d9bed4cb02b0d901cb9c3c` |

<a id="registry-defect-lineage"></a>

## 7. 已修复缺陷与仍开放依赖：便于以后定位，不是无界全仓审计

以下来源已核到代码／保留的回归及提交；main／当前分支位置仅针对上述固定 SHA。合并保留原提交与测试，不妨碍以后做正常修复；不直接修改 main、不 force-push／改写历史，也不把分支上修复说成 main 已包含。

| 分类／问题 | 反例与回归定位 | 修复提交／当前归属 |
|---|---|---|
| 已修复：完成语句报错却留下可发布 active | [完成事务回滚](credential-custody/README.md#completion-transaction-rollback)，V13；原12／1→13／0的独立红绿保留 | [`9b6aff8`](https://github.com/alaxeecc/Alaxee-Personal-Intelligence/commit/9b6aff84ea8dfa6e9e21441b1b35b6f4e505afa0)，main d9及当前分支均含 |
| 已修复：完成写入只核元数据，未核实际 nonce／envelope | [完成整套后置条件](credential-custody/README.md#completion-stored-set-check)，V14／15；13／2→15／0保留 | [`522e862`](https://github.com/alaxeecc/Alaxee-Personal-Intelligence/commit/522e8628d94e40c3733817268d47da16c6e180e4)，当前 PR7 含；main d9未含 |
| 已修复：pending转换未核保留的旧完整密文就发 refresh | [刷新前整行保护](credential-custody/README.md#pending-stored-set-check)，V16／17；15／2→17／0保留 | [`a762307`](https://github.com/alaxeecc/Alaxee-Personal-Intelligence/commit/a7623076dcac705b7fa5875a8cf3dd4d0948607e)，当前 PR7 含；main d9未含 |
| 已有独立候选：登记锁与 COMMIT 两排序 | [registry SQL／RG07–08](REGISTRY_GATEWAY_CANDIDATE.md#registry-stop-order)，不是新的故障修复 | [`1069dd7`](https://github.com/alaxeecc/Alaxee-Personal-Intelligence/commit/1069dd7e344cf267c28cab9c5c84484c7e726faf)，当前 PR7，未部署／未接线 |
| 前置本地实现：初始材料stage／durable pending／未知保持，不是完整可信交接 | [材料日志RB01–14](REGISTRY_BOOTSTRAP_LOCAL.md#bootstrap-local-evidence)，真实本地workerd／SQLite、无host seed，成功只到sealed-unreleased | [`983434c`](https://github.com/alaxeecc/Alaxee-Personal-Intelligence/commit/983434c609e8dc73802ff067c5b59a6be1eeee07)，PR7已交付；真实来源认证／控制面／发布仍开放 |
| 前置新primitive缺陷：隔离ACK未知后第二次显式隔离仅内存读就返回 | [RB15红14／1→绿15／0](REGISTRY_BOOTSTRAP_LOCAL.md#bootstrap-isolation-ack-regression)，只补已isolated分支重新sync／整行核对，不重开 | 同上983434c独立修复；不是旧custody或已部署故障，不是登记停用确认 |
| 前置本地实现：停用同事务精确回执／原op只读观察，不是生产可靠停用服务 | [RS01–17](REGISTRY_STOP_LOCAL.md#registry-stop-local-evidence)，缺回执仍未知／不重放写，原提交与当前登记变化分开 | [`219a8be`](https://github.com/alaxeecc/Alaxee-Personal-Intelligence/commit/219a8be7eb13266043cddfa54dde9423f4f3117d)，PR7已交付；生产控制／当前性仍开放 |
| 前置新SQL缺陷：函数返回后的deferred变更可留下中间态精确回执 | [RS16红16／1→只修SQL／测试不变17／0](REGISTRY_STOP_LOCAL.md#registry-stop-commit-regression)，再保留原反例加强晚序检查17／0 | 同上219独立修复；双表COMMIT期核最终实际行，不是旧SQL／已部署事故 |
| 新本地实现：控制意图／pending先落盘、单次派发、未知跨真实workerd重建不续发 | [RGI01–17](REGISTRY_STOP_INTENT_LOCAL.md#registry-stop-intent-local-evidence)，实际SQLite与新临时PG合成桥接，观察事实不清journal | 本轮同分支独立提交；无生产管理认证／当前性／发布，实际SHA见PR7交付回读 |
| 本轮新日志缺陷：prepare事务失败只内存halt，留下无原记录的empty | [RGI05红15／1→仅修原语／五见证不变16／0](REGISTRY_STOP_INTENT_LOCAL.md#registry-stop-intent-regressions)，原op／完整像另记不可派发隔离 | 同上独立修复；不是旧SQL／bootstrap或已部署故障 |
| 本轮新日志缺陷：失败标记也不可写时，真实重建empty还能分配新op | [RGI17红16／1→仅修原语／五见证不变17／0](REGISTRY_STOP_INTENT_LOCAL.md#registry-stop-intent-regressions)，仅本构造新建表才取得一次prepare资格 | 同上独立修复；重建已有表含empty均不恢复资格，未用新op重发探测 |
| 未实现依赖：真实可信管理／生产控制结算、独立当前头／旧执行者排除 | [§2](#registry-stop-protocol)、既有恢复gate；旧witness／exit2与新本地保证分开 | 仍开放；SQL／本地日志／加密／通过数不替代权威设施 |

原 V01–V13 测试前19714bytes 在当前测试中仍为完全相同前缀，SHA-256 `e87e9c68153e06aa0fb5741e5c70a6118554c29c52aa193784cc5aa14a42d353`；V14–17全部保留。上表是当前交接相关的有界索引，不意味着全仓无遗漏，也没有新增／掩盖真实项目故障。

<a id="registry-handoff-next-gates"></a>

## 8. 后续验收与真正停点

| 必要验收 | 当前状态 |
|---|---|
| 新 profile 严格密码学识别、旧 profile 分离、整套密封与拒绝反例 | 本轮纯内存 RP01–16 已验证；不是授权或持久保管 |
| 初始材料加密stage、首次提升前durable pending／sync、跨runtime未知保持、迟到结果排除 | [本地RB01–15已验证](REGISTRY_BOOTSTRAP_LOCAL.md)，不使用host seed；无真实Auth，成功只到sealed-unreleased |
| 初次身份取得前意图／来源认证、安全真实交接与唯一holder排除 | **未实现／未验证**；`stage`信任内部调用方输入，不证明真实session来源或唯一持有者 |
| 精确登记停用／同事务回执、原op的COMMIT未知只读观察 | [RS01–17本地已验证](REGISTRY_STOP_LOCAL.md)，仅新临时PG／内部primitive，生产停用／授权flags仍false |
| 原控制意图先行持久化／pending先sync／单次派发／未知跨真正重建保持 | [RGI01–17本地已验证](REGISTRY_STOP_INTENT_LOCAL.md)，只是内部非秘密日志；观察／transport成功不清pending，不恢复资格 |
| 真实可信控制认证／最小ACL、生产writer／持久结算、权威当前读取通道 | **未实现／未验证**；本地caller LOGIN／target UUID／journal不补这些门槛 |
| 实际 Holder 整行事务／sync、发布前时限余量／当前状态、原用户鉴权与新入口完整接线 | 旧profile有原证据；新本地journal已核整行／sync／>30秒但**不发布、不查登记、未接原用户／RPC／生产holder** |
| 独立当前头／连续性／隔离及旧执行者排除／恢复防复活 | **仍无真实设施依据**，RP16明确不提供 |
| 真实 Auth／Hook／普通登录兼容、签发与 refresh、PostgREST事务／所有旧入口排除、Secret全生命周期 | **托管未准入**，不能从本文取得账号／Hook／ACL／Secret／部署或新资源费用许可 |

真实目标、动作、普通登录影响、最小权限、验证和失败停点足够具体后，才集中提出所需明确决定；目前不要求用户猜参数、开 Hook、找凭据或继续查帖。公开问询的 [`MANUAL_HANDOFF_PAUSED_UNCONFIRMED`](MANAGED_GATEWAY_CAPABILITY_QUESTION.md#manual-capability-question-paused)保持，原题文／复制稿不变，无搜索／轮询／补发／换渠道；已消费的目录／Auth-health／两次CI／单次发帖许可均不续用。

本单元只在同一固定分支独立提交／推送，原 Draft PR7 评论交付、6977bytes原正文保留；不 Ready／合并／部署，不直接修改 main。实际 SHA／交付评论以 Git／GitHub 回读为准。整个 PI-1／PI-2、十一操作、伙伴体验和壁纸式世界均未因此验收；现有有效测试与未解决门槛分开保留，后续问题继续以具体反例→回归→修复提交追踪。

## 9. 前置219本地停用单元的准确交接点

[详细实现／证据／指纹](REGISTRY_STOP_LOCAL.md)为本轮权威说明，父983434c；最终RS17／0／4136.117551ms与前置RB15／RP16／RG12分开，不重跑或累计。只有原op／完整前后像的回执在新本地PG同一事务最终结算，才能报告相应本地事实；缺回执不证明回滚，回执存在但当前登记不同也不能报告当前停用。observer自己只读COMMIT未知时halt该实例，不自动重试／清意图／重开，不处置原未知writer；输出不含凭据／receipt／UUID，`registryStopConfirmed/authorizationGranted/credentialsPublished/hostedAdmission`恒false。

下一本地优先是**控制操作先行持久意图／单次派发／未知跨实际重建保持**；不拿当前内存原期望或SQL fixture代替日志。真实控制认证／初始session来源／安全交接／唯一holder、Secret生命周期、全部入口／用户授权／当前登记与发布接线、独立当前性／连续性／旧执行者排除／恢复仍未完成；sealed-unreleased不发布，真实权限／数据资源费用／保证取舍继续在具体方案后取得明确决定。

## 10. 当前本地控制意图单元的准确交接点

§9保留219的当时下一步；[本轮意图日志](REGISTRY_STOP_INTENT_LOCAL.md)已验证其中先行完整原记录、pending／真实sync、一次派发、未知跨真正workerd终止／同SQLite重建不续发。最终RGI17／0／25483.517142ms，与RS17／RB15／RP16／RG12等历史结果分开；RGI05及RGI17两次真实红轮／只修原语的见证完整保留。stage／pending的未知ACK不能靠后来status补认，失败标记也不可写时旧empty重建仍不分配新op；不声称无法写入的材料已持久。

sender只是可信内部seam；本地fixture经Miniflare私有合成桥接调用原stop SQL，不是生产writer或管理身份。完整transport成功、另行观察原精确COMMIT／当前登记匹配或变化，都不修改本日志、不释放pending、不发凭据；`registryStopConfirmed/authorizationGranted/credentialsPublished/hostedAdmission`恒false。本地持久记录不能证明独立当前主库／连续历史或恢复，全系统固定停止上界仍无。

下一先有界收敛原持久意图→原op只读精确观察→仅私有原操作结算事实持久化的接线／验收；缺回执仍未知，不清槽／重发／发布，不把历史COMMIT当当前性或授权。真实控制认证／最小ACL、初始session来源／安全交接／唯一holder、全旧入口／用户业务／当前登记与发布、Secret生命周期、独立当前头／连续性／旧执行者排除／恢复继续开放；所有真实账号／Hook／ACL／Secrets／部署、新数据资源费用和实质保证取舍仍须具体方案后集中取得决定，不让用户猜参数／找token或继续查帖。

## 11. 本地原op观察／私有事实日志的准确交接点

§10保留c78的当时下一步；[本轮日志与证据](REGISTRY_STOP_SETTLEMENT_LOCAL.md)已验证原pending→精确原op只读观察→另表保存，仅新增私有历史，不修改／清理原意图、不重试stop或取得发布资格。默认关闭的内部status／零参数observe不接受调用方选择op／成功布尔值；完整原profile-object-target-op／十一字段前后像、本次序号均绑定，observing先事务／sync才一次观察，原observer实际READ ONLY COMMIT／关闭后再记录／sync。本次写确认只属于本次observe，status／重建不补认旧ACK；历史精确COMMIT／当时匹配／独立当前性分开，生产停用／授权／发布／当前性flags全false。

缺回执／另op回执／相同revoked／高epoch、超时／observer故障或自己COMMIT未确认，不证明原COMMIT或回滚；最后observing跨实际workerd终止／同SQLite新runtime仍不重观／覆盖，旧观察者随后COMMIT／结果迟到不复活。旧历史可追加新的显式只读快照，最多64次、不自动重试／清理；旧精确历史不被后来absence抹除。ctx／配置／桥接仍可信前提，echo／同库UUID／xid／receipt／SQLite不是生产来源认证或独立当前头；完整恶意seam与整体回退不在保护内。

最终RGS01–20 **20pass／0fail／0cancelled／exit0／41509.008913ms**，清理确认，旧suite／SQL／observer／intent／bootstrap／custody／原用户业务、B／native／strict及exit2不改不重跑。[RGS14红绿](REGISTRY_STOP_SETTLEMENT_LOCAL.md#registry-stop-settlement-regression)：有界原RPC唯一19／1→只移总race仍19／1→只修新原语为gate内sync直接await／无竞争timer、timer仅外部一次观察且最终gate前撤销→20／0；五份见证第三至五轮不变。存储不合作时不能强迫结算，毫秒期限不是全系统可靠停用上界，ban／logout也不等登记撤销。

下一先只读收敛受保护控制入口的可信来源／最小权限、当前登记与发布前置缺口及具体准入方案，不以更多局部测试替代真实准入。真实控制身份、初始session来源／安全交接／唯一holder、全旧入口／原用户业务／发布前门、Secret生命周期、独立当前头／连续性／旧执行者排除／恢复仍开放；sealed-unreleased不发布。真实账号／Hook／ACL／Secrets／部署、新数据资源费用或实质保证取舍仍须具体影响／推荐／验证／失败停点后集中决定，不让用户猜参数／找token／查帖；公开问询继续暂停，原一次性许可不续用。

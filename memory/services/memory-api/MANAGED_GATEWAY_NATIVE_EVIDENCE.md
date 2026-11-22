# B 路线的 native 必要依据与默认拒绝规则（仅本地研究）

> 研究标签 **`managed-native-evidence.v1-local-study`**，从属于已明确批准的 **`managed-native-final-check.v1-local-study`**。不是新运行 profile、Auth 校验器、权威证明签发器或真实准入。
>
> 用户已要求普通技术判断由 Agent 负责、无须逐项停下。这里的“拒绝”指不让本次云端记忆访问继续，不是删除记忆、封禁账号或停止项目；本文件与模型本身不执行任何记忆访问或账号动作。

## 1. 本单元的决定与不变项

检查时已知无效就拒绝，缺失／无法确认同样不能放行。入口检查的旧结果不能替代业务等待后的末尾检查。B 只允许**最后检查通过后**出现的 native／时间失效仍可能先于在途 RPC 的 COMMIT；不允许跳过末尾检查、接受检查前已知失效，或把“下次会拒绝”说成原严格保证已修复。

[六时序本地 PG 研究](MANAGED_GATEWAY_CHECKPOINT_STUDY.md)已单独观察这一窗口，本单元不重跑它。登记／generation／epoch 的原提交锁、原业务身份／权限／有效窗口、client_id 拒绝、网关 JWT≤300秒、custody pending／未知隔离、原 P01 与恢复要求全部保留。登记有效窗口和原业务时限仍没有新增“直到 COMMIT”的证明；不借 B 声称全系统满足严格当前性。

**有界 Plan → Act：** 以 `dbb7eb2045d270720ddd4d2578bbf35a4c5445f9` 为父，先只读治理／当前 Git与Draft／既有原生源码结论／原 SQL gate，再在持续低风险委托内新增本说明、[纯合成检查器](managed-native-evidence-study.mjs)及[14组针对性测试](managed-native-evidence-study.test.mjs)，前向补候选与 PROJECT_STATE，共五路径。复用既有纯 raw-JSON decoder，不重新实现 Auth 失效算法，不安装依赖、不启动 PG／Auth／HTTP，不取真实配置或数据，不接线生产入口。

## 2. 已核参考中的必要依据，不是完整性证明

下表复用[候选§6.2](MANAGED_GATEWAY_CANDIDATE.md#native-admission-review)与[§6.9](MANAGED_GATEWAY_CANDIDATE.md#native-commit-coordination-review)已有固定公开源码审读及指纹：Auth参考 `387e91f37e00b64b9060352988066bbb685f6e45`。**本轮零新增公开源抓取，既有审读是定向而非全程序审计；下面是已知必要依赖，不宣称已证明最小／穷尽所有 native 资格。** 版本号、Git commit、回执标签都不是目标构建身份或实时权威来源。

真实实现应从已有可信组件内得到窄化结论与必要版本依据，不能把原始 Auth 用户／session／factor／refresh-token 行开放给网关。表中的事实类别是后续取证需求，不是当前读取许可，也不是建议授予 `SELECT auth.*`。

| 必要义务／本地标识 | 可信来源至少需要判定什么；不需要的敏感内容 | 缺失／失败规则 |
|---|---|---|
| `user_usable` | 当前指定 subject 对应用户仍存在、非匿名／未删除，专用服务身份与可信登记对应；不是从 metadata、email、role 自报收编。无需密码、邮箱、用户资料。 | 缺用户／身份不符拒绝；来源不明则不可确认。 |
| `user_unbanned` | 当前用户的封禁资格与检查时刻。已核 Ban 模型只 UPDATE 用户 banned_until，不能假设 session 必已删除。 | 当前封禁拒绝；无可靠时钟／封禁依据则不可确认。 |
| `session_bound_current` | 指定 session 存在且 user_id 对应指定 subject，当前关联／状态符合所采用的已审版本；与登记元组／generation／epoch 精确绑定。 | 删除、替换或错主体拒绝；仅有 UUID／JWT 中的 session_id 不足。 |
| `session_non_oauth` | native 会话真正不绑定 OAuth client。当前候选不做 OAuth client 认证。无需 OAuth secret。 | native 绑定非空即不在候选内；JWT 顶层 client_id 缺失不能证明此项，不能删字段伪装。 |
| `session_not_after` | native 行特定的 NotAfter 及检查时刻；空值的含义须来自已核版本／schema，不靠缺字段推断无限期。 | 到期拒绝；时间或空值语义不明则不可确认。 |
| `timebox` | 已生效的 Timebox／Tags 适用规则和其所需起算事实，按确切版本计算；不得将控制台 never 机械当不适用。 | 适用且越界拒绝；策略／起算／版本不明则不可确认。 |
| `inactivity` | 当前有效 InactivityTimeout／适用范围及版本规定的活动时间／fallback；没有刷新活动不自动证明未超时。 | 已越界拒绝；有效策略或活动事实不明则不可确认。 |
| `low_aal` | 会话 AAL、用户已验证 factors 导出的可达 AAL、AllowLowAAL／Tags 等实际适用策略及其期限。 | 不满足拒绝；旧 claims 中 aal1／aal2 本身不能作当前依据。 |
| `mfa_consistency` | 当前 factor／关联 session／AMR-AAL 关系是否满足已采用资格规则；需覆盖集合缺失／新增／降级。只需窄化状态／关系，不需 TOTP seed、验证代码或恢复码。 | 相关资格失效拒绝；集合完整性／关系或规则未知则不可确认。 |
| `single_session` | 实际 SinglePerUser／tag 适用规则与同 subject 的相关有效 peer session 比较；尽可能返回“是否有应淘汰当前会话的更新会话”等窄结论，不导出其他会话内容。 | 当前会话已不合格拒绝；相关集合／时序比较／有效策略不明则不可确认。 |
| `revocation_mapping` | 明确哪些 native 撤销状态按当前规则否定已发 access 的资格，以及哪些只影响后续刷新；必须有版本与非秘密语义依据。 | 不能把 refresh family revoked、session存在、已发JWT授权当成同义；映射未知不能凭active=true放行。无需读取 refresh token／HMAC key。 |

上表不复制 `CheckValidity` 数学公式，也不自造所有刷新失败→access撤销的规则。模型中的 `satisfied` 只是**假设正确的上游判定**；其正确性与来源尚未实现。`revocation_mapping` 不是新建一个 refresh-token 有效性查询，更不是在未知刷新后重试的许可：custody 对未知结算仍独立保留 pending／停止发布、不使用旧 access 回退，可信处置须另确认登记 COMMIT 与原生处置。

### 策略“不适用”必须有依据

合成模型允许五项条件义务用显式、同版本的策略依据表达 `disabled → not_applicable`。这**不是声称平台有五个对应开关，也不是本轮改变真实 MFA／会话策略**，只是研究“可证明不适用时不读取多余事实”的逻辑。用户已报告的六项显示值及 Hook「未配置」全部不变，不能直接填入模型成为运行依据。

没有不适用依据就保留 required／unknown 并停止；六项无条件义务不能通过追加 disabled 字段跳过。合成全不适用示例不再索要 factors／peer_sessions 来源，但仍必须有 user／session／policy／revocation。真实何时可以裁去依赖，须由具体有效策略与适用性证据建立，不能由客户端选择“少检查”。

## 3. 末尾检查的读取与信任边界

未来真实实现必须由可信一侧在**每次检查**组装当前必要事实，入口与末尾为不同检查；业务锁等待后应取得末尾新依据，不复用签发时／入口时／缓存的旧结论。至少要能区分请求、入口／末尾阶段、业务等待后的检查点、登记元组、native 数据观察、有效策略版本和判定时刻。当前 SQL 前后 gate 仍读取合成投影，**这项真实来源接入尚未实现**。

- 对 user／session／factor／peer集合，后续适配必须证明所需已提交数据的一致性与完整性，不能拼接不同时刻的旧行。空集合不能被默认为已完整检查。
- 对 Auth 进程有效策略，数据库快照本身不覆盖 Go 进程配置。必须知道实际版本／适用范围／生效来源，明确与数据观察的关联和规则；控制台显示、health版本或任意自填 revision 不能替代。当前没有建立这个权威通道。
- **本单元不把“某个较早快照存在”擅自定义为“最后检查已经通过”。** 真实检查点的观察／判定对应关系与时钟依据还需证明；无法建立时保持拒绝。B 批准的是检查后的允许窗口，不是把检查前失效解释成检查后失效。
- 只做一次更大的 SELECT／把各条回执写成相同 observation_id，不产生跨数据／策略的原子读取。也不通过 native 全表锁、Auth触发器或改原事务级别来伪造完整性。

当前真实权威来源、策略读取通道及实际 ACL 都未建立，所以不能把本说明直接翻译成部署SQL或索要用户凭据。本地研究不取代有效事务／偏好覆盖／HTTP提交证明、可信首次交接／Secret生命周期、旧执行者排除与独立恢复。原共享签发根仍不等于原独立根 P01。

## 4. 可执行部分到底检查什么

`assessSyntheticNativeEvidence(expectedBytes, evidenceBytes)` 是**纯本地必要证据清单检查器**。两个参数仅接受 bytes，经未改的 raw-JSON decoder 有界复制／UTF8／重复键／数值／深度等检查，每参数最多262144bytes。对象结构闭合、不增删未知字段、不执行传入对象的 toJSON／getter；只接受 `synthetic_assumption`、study-标签、`.invalid` issuer。不是可接入真实请求的新接口，不接收真实JWT／credentials／业务内容。

检查器要求：

1. 合成 driver 单独给出的 expected checkpoint 与证据整体、每个来源回执的请求／阶段／业务barrier／登记元组／观察快照／策略revision／判定时间逐项相符；缺／错／入口冒充末尾均不满足。
2. 已知11项义务完整，依赖集合精确，无缺项／重复／额外／错来源。有效策略未知、不适用未说明、来源缺失／unavailable均不能得到“清单满足”。
3. 合成明确 rejected 与 unknown 分开诊断，但都不放行；只有完整且一致的假设才能返回 `synthetic_requirements_satisfied`。

输出为冻结对象，只含固定原因码及固定义务名，不回显身份、issuer、凭据或任意错误输入；不读取时钟／环境、不 I/O／网络／存储、不调用PG／HTTP，不发布／刷新／恢复任何内容。

| disposition | 模型含义；不改变原HTTP／401／403契约 |
|---|---|
| invalid | 输入格式或清单结构不符合；不能使用。 |
| blocked_unverified | 必要依据缺失、不可确认、错检查点／版本；不能使用。 |
| blocked_denied | 某条合成上游结论明确为不合格；不能使用。 |
| synthetic_requirements_satisfied | **只在给定合成假设下清单相符，仍不授权**；不是“native验证通过”。 |

所有输出恒为：`source_authority_established=false`、`reference_coverage_complete=false`、`authorization_granted=false`、`real_native_eligibility=false`、`hosted_admission=false`、`operational_profile_added=false`、`strict_currentness_through_commit=false`、`duration_bound_proven=false`。

**已明示的模型局限：** 来源回执与expected context都是测试driver提供的假设，不存在真实证明签名／可信收集器／独立时钟／持久防重放。相同标签与相同输入可再次得到同一合成结果，N12专门保留这一事实；匹配标签不证明新鲜性或来源真实性，不得把该函数放到 runtime 当授权器。数据／策略跨系统一致性、真实最终检查的线性化边界与完整native覆盖均未建立。

## 5. 实际验证（不累计旧通过数）

```sh
NODE_OPTIONS= NODE_DISABLE_COMPILE_CACHE=1 node --check services/memory-api/managed-native-evidence-study.mjs
NODE_OPTIONS= NODE_DISABLE_COMPILE_CACHE=1 node --check services/memory-api/managed-native-evidence-study.test.mjs
env -i PATH=/usr/local/bin:/usr/bin:/bin NODE_OPTIONS= NODE_DISABLE_COMPILE_CACHE=1 LANG=C LC_ALL=C TZ=UTC /usr/local/bin/node --test --test-reporter=tap --test-timeout=10000 services/memory-api/managed-native-evidence-study.test.mjs
```

两项syntax检查通过；定向Node纯合成套件**仅运行一次，N01–N14：14 pass／0 fail／cancelled／skipped／todo，exit0，218.121864ms**，Node22.22.3，无stderr。覆盖：

- N01：冻结的11义务与全部正面假设仍不产生真实权威／授权。
- N02–N03：有界bytes、畸形UTF8／JSON／重复键／不安全数／共享内存／对象入口；闭合结构及role／metadata／scopes不授予资格。
- N04–N06：完整登记元组、请求／阶段／业务barrier、逐来源快照／策略／时间关联。
- N07–N09：逐义务缺失／unknown／rejected／不当NA，逐来源不可用／冒充，依赖遗漏／重复／替换／新增不被静默过滤。
- N10–N11：不适用须明确政策依据、无条件义务不可跳过，入口旧结论不能掩盖业务等待后失效／缺依据。
- N12–N14：同标签可重放的局限持续显式否认真实当前性，active／expiry投影与无client_id不够，引用不匹配／撤销映射未知关闭，输出不可变且不回显敏感输入。

这14组是新纯模型行为测试，不是14个托管安全通过，也不与前置PG六观察或G／V／H／D／R／P01–P12累计。未启动数据库／供应商wrapper／Auth／JWT验签／PostgREST／HTTP；未改或重跑原SQL套件、原严格witness／exit2及其launcher、原B时序研究、custody／适配器／PI-1.4–1.6／恢复或CI。无依赖／lock／工作流变更，无网络sandbox声明。

| 新增脚本 | bytes | SHA-256 |
|---|---:|---|
| managed-native-evidence-study.mjs | 7290 | `e1c0b2f63d19350164dfd77bfe10c51e64e34f7b63e34ff6df07531866d3bffc` |
| managed-native-evidence-study.test.mjs | 13119 | `6ffaabf3e4bc45606cb33c712b39acb98d36415ded2303c3496798830918c3ed` |

## 6. 后续工作边界

本单元已经把“什么时候拒绝”落实成必要依据矩阵与可执行的合成清单约束，**没有让用户负责选择数据库安全参数，也没有把假设实现当权威来源已经就绪。** 后续应审查现有官方组件能否提供满足这些义务的窄化来源及关联依据，先做公开／本地设计；不能再靠更多同类正面合成清单代替真实来源。若具体接入确需新的数据权限／资源或改变保证，再一次性说明影响、必要范围与停点。

本轮无连接器／真实项目／配置值／用户session／业务或记忆／凭据／JWT／JWKS／key／Secrets／日志／账单访问，无真实登录／刷新、支持联系／工单、云资源／binding／账号／Hook创建、费用／部署或CI。既有一次目录／一次Auth-health及两次CI授权仍已消费，连接器启用不续权；Hook保持用户报告「未配置」，不修改普通登录或六项显示声明。

同一固定 Arena 分支，父提交 `dbb7eb2045d270720ddd4d2578bbf35a4c5445f9`，独立提交／推送并在原 Draft PR6 评论交付，正文不改、不Ready／合并；具体SHA以Git及交付评论为准。**`LOCAL_SYNTHETIC_ONLY`／`HOSTED_ADMISSION_NOT_ESTABLISHED`不变，十一操作、E01/E03/E04/E07及整个PI-1／PI-2均未因此验收。**

<a id="native-source-review"></a>

## 7. 后续公开来源审查：不能把 getUser 当作完整的最终 native 检查

本节为 `edbfe75b18a478f04a2a843bfb930bbc28270b3d` 之后独立的文档单元，§1–6的“零新增公开源／14组测试”保留为前单元范围。本单元按持续低风险委托连续推进，不另问用户技术参数：只读核固定官方 Auth 的用户读取路由／认证调用链，与前述11义务及RPC时序对照；Act仅追加本节、候选§6.13与PROJECT_STATE三路径。**没有调用真实 getUser／GET /user，没有使用用户token或真实项目，也没有新的运行测试。**

### 7.1 它提供一些真实服务端检查，但不满足这里的完整要求

固定参考仍为 `supabase/auth@387e91f37e00b64b9060352988066bbb685f6e45`，不是目标构建或配置证明。定向读到：

- [`api.go` 281–291](https://github.com/supabase/auth/blob/387e91f37e00b64b9060352988066bbb685f6e45/internal/api/api.go#L281-L291)把 GET /user 接到 **requireAuthenticationAllowOAuthClient → UserGet**；注释明确为了兼容现有 getUser 而暂时允许 OAuth-client token。不能把别的 `/user` 写路径所用 requireAuthentication 的非OAuth限制搬过来当 GET 的保证。
- [`auth.go` 34–64](https://github.com/supabase/auth/blob/387e91f37e00b64b9060352988066bbb685f6e45/internal/api/auth.go#L34-L64)调用 authenticateBearerToken：提取bearer、经[配置的JWT parser／key选择](https://github.com/supabase/auth/blob/387e91f37e00b64b9060352988066bbb685f6e45/internal/api/auth.go#L109-L141)解析验签，再load user/session，另拒绝已封禁用户。因此它不是仅在客户端解码JWT，也不是“什么当前状态都不看”。未审计依赖parser全部内部，不把该路径外推成本文完整claims配置或本地P01保证。
- [`maybeLoadUserOrSession` 144–189](https://github.com/supabase/auth/blob/387e91f37e00b64b9060352988066bbb685f6e45/internal/api/auth.go#L144-L189)查sub对应用户；仅当claims.session_id非空且非nil时查session，不存在则报错。所读函数没有强制所有bearer都带session，不提供登记generation／epoch或本候选的原业务授权。不能用sessionless请求的成功替代指定session当前性，也不能从这一点推断可以伪造有效签名。
- [`UserGet` 64–78](https://github.com/supabase/auth/blob/387e91f37e00b64b9060352988066bbb685f6e45/internal/api/user.go#L64-L78)核audience后返回context中的user，并不输出本请求的完整native资格／策略版本／最终检查回执。这里未审计完整user序列化字段，不声称它泄露全部秘密；但它不是本研究所需的最小非秘密布尔／版本投影，不能为本轮调查先取用户资料再过滤。

| 与§2必要义务的对应 | 从所读 GET 路径可确定的有限结论 |
|---|---|
| user存在／封禁 | 查用户与IsBanned确有路径；仍不等于专用服务登记、非匿名或全部user_usable要求。 |
| 指定session／非OAuth | 有session_id时查行，不是全资格；GET明确允许OAuth client，故成功响应不能证明session_non_oauth。 |
| NotAfter／Timebox／Inactivity／AllowLowAAL／MFA关联 | 所追GET认证与handler未调用CheckValidity／HighestPossibleAAL来建立这些完整义务；不能因“服务端已验签”就认为有效策略已全部执行。 |
| single-session／同tag peer比较 | 所追GET路径没有既有刷新分支的完整peer比较依据，不能拿它替代该义务。 |
| 撤销映射／跨数据策略当前性／登记及原业务 | 没有取得这里所需的完整回执或事务关联；refresh-family、session存在与access资格区别仍保留。 |

这是对已读调用路径的有界判断，**不是声称目标GET必然接受某个已失效token，也不是漏洞利用／全程序审计或所有官方端点都不可能满足的证明**；本轮没有发请求来试。当前性缺口不能由更多相同合成清单变成通过。

### 7.2 管理端路径与RPC前后再查也不能当捷径

[`middleware.go` 187–234](https://github.com/supabase/auth/blob/387e91f37e00b64b9060352988066bbb685f6e45/internal/api/middleware.go#L187-L234)的 requireAdminCredentials 对带session的管理者检查非OAuth、封禁和CheckValidity（Timebox／Inactivity／AllowLowAAL）；无session管理token跳过这部分，最后还须通过requireAdmin。**这段代码属于管理端，不是GET /user的校验。** 它检查的是来访管理者的认证上下文，不是向本候选提供任意目标session的完整资格回执；也未在此取得single-session完整比较。不能为了“借用更多检查”改用service_role、管理权限或扩大网关角色，原禁令不变。

现有已核PostgREST事务边界也不能忽略：

- Worker在RPC**之前**调用getUser，依据仍早于RPC内业务锁等待；native状态可在等待中失效，不能代替末尾检查。
- Worker在RPC**响应之后**调用getUser，不能据其失败倒退已可能COMMIT的游标／事务。隐藏回复不等于回滚，丢回复也不授权重试旧refresh或使用旧access。
- 即使某接口能返回更全的资格，也仍须建立它与**真实最后检查**的可信对应和失败关闭；本节未实现这种桥接，不靠请求ID／时间戳标签假装解决。原登记锁、READ COMMITTED、B检查后允许窗口与未证提交上界均不变。

**Agent技术决定：不采用“每个RPC前／后调用getUser即可补齐native gate”的实现，不提议真实GET探测、增加管理权限或让用户提供token来验证。** 它能作为某些身份状态检查的来源候选，但不足以据现有证据满足本文完整最终检查契约；不把局部有用说成完全没用，也不把局部检查升级为准入。

### 7.3 新来源、提取失败与交付范围

本单元通过固定公开树／contents，在内存核size／Git blob SHA-1／SHA-256，仅提取上述范围；**4个不同公开文件／53295bytes**。最初预选api／middleware／user三文件；在middleware中寻找requireAuthentication得到0条函数体，恢复提取脚本的selected>0断言exit1。核固定树后确认实际定义在auth.go，增加这一个文件并完整读其相关链，另取middleware管理端187–234行；未将空提取当“函数不存在”或安全通过。重复提取不增加不同来源数，该exit1是提取检查失败，不是运行安全测试失败／通过；没有隐藏它。

| 固定Auth文件 | bytes | Git blob SHA-1 | SHA-256 |
|---|---:|---|---|
| internal/api/api.go | 17572 | `79060647b4353f9ff9f9c38e0512b01bfcbbbe5f` | `eaf6d39c6e70bda2f439efe8599b4728562c14c93ef260b978ec1f35b88896d5` |
| internal/api/auth.go | 6529 | `c9840bf9a30eb8215ea3fb48ffe74e60062f7612` | `048f9b117afb019d64148d8e852d483aab8e3f2d72a4abe85cf78f43563820b4` |
| internal/api/middleware.go | 18325 | `ee9590ea32b7cadc9f93179f346736f43a90e388` | `1fe3dcaffa61e758b997d6f533b840a4e0d5f8d9ec60f45939a4d28cb202b857` |
| internal/api/user.go | 10869 | `f96b174ef7fcc1df90660aed9eb7ada6858840f8` | `bae046e8931bf9e6929f5588ad49b3007881c8e9e6d61cb77268db9491791b01` |

原§2已核model／token-service／配置／Hook／PG／PostgREST证据不重新下载；没有保存／编译／执行供应商源码。只做三份文档结构／链接／指纹总量／历史保持／凭据形状／diff／Git与Draft交付核验，**本单元运行测试0，真实Auth／JWT／PG／PostgREST／HTTP／恢复／CI均0**；前单元14组与更早六时序保持各自限定含义，不重跑不累计。

后续必要的是现有受信任组件内、能给出完整且窄化native资格与实际有效策略关联的适配依据；这个权威通道尚未建立。现在无需用户操作账号／控制台、取token、运行SQL、开Hook或联系支持；缺口不是用户不知道参数。若需真正进入新访问／变更边界，Agent应先收敛具体最小方案及失败停点，不能把这份源码报告当作访问许可。

本单元仅本说明追加节、候选§6.13与PROJECT_STATE，父提交`edbfe75b18a478f04a2a843bfb930bbc28270b3d`，同一固定Arena分支独立文档提交／推送与原Draft PR6评论交付，原正文不动；真实项目／连接器／配置值／数据／凭据／Secrets／日志／账单、真实登录／刷新／端点探测、云资源／binding／Hook／账号／支持工单／费用／部署／CI一概未触及，不Ready／合并。**`LOCAL_SYNTHETIC_ONLY`／`HOSTED_ADMISSION_NOT_ESTABLISHED`及既有全部权限限制不变。**

<a id="native-capability-gap"></a>

## 8. 当前安全取证路径收口：公开Settings与工具目录仍不能提供完整来源

这是`f7ce9949211b8b41f4aadcab6894b8200bcbf469`后的独立有界文档单元。先只读复核现状，再核尚未读过的公开Settings处理器及当前连接器工具目录，目标是寻找实际可用的窄化依据，而不是再增加同类模拟测试。Act只新增[一份不含项目资料的公开能力询问草稿](MANAGED_GATEWAY_CAPABILITY_QUESTION.md)，并前向补本说明、候选§6.14和PROJECT_STATE四路径；**草稿未发送，新的对外沟通尚未授权。**

### 8.1 一项新源码与一次工具目录发现

固定Auth `387e91f37e00b64b9060352988066bbb685f6e45` 的 [`internal/api/settings.go` 34–84](https://github.com/supabase/auth/blob/387e91f37e00b64b9060352988066bbb685f6e45/internal/api/settings.go#L34-L84)从a.config组装公开Settings响应，只列外部provider开关、signup／自动确认、SMS provider、SAML／passkeys等项目。它没有这里需要的Timebox／InactivityTimeout／AllowLowAAL／SinglePerUser／Tags全套有效会话策略、运行策略版本或指定native资格回执；`saml_private_key_next_configured`在所读代码中只是布尔值，不是私钥内容。**这不是完整Auth配置的安全字段投影，也不能补本文完整最后检查依据。** 未调用目标Settings接口，不推断目标逐字运行该提交。

| 本单元新增的固定原生源码 | bytes | Git blob SHA-1 | SHA-256 |
|---|---:|---|---|
| internal/api/settings.go | 3593 | `80c481e9bd3a92e971170417fdf4d88284f7256e` | `388779429425ef27a369479fab203927eb55aaec1cee156ce6ed437614060d01` |

固定公开树／contents的decoded size、Git blob SHA-1、SHA-256在内存核，完整读取这一个小文件，未保存／执行供应商代码。§7的四文件与此前model／token-service／配置／Hook／PG／PostgREST源不重抓，不把新旧来源或旧通过数累计。

另实际执行**一次list_connector_tools(supabase)工具目录发现**，结果enabled；这是接口schema元信息，不是项目读取。当前get_auth_config仅接受project_ref，additionalProperties=false，没有fields／select投影参数；没有调用它或任何项目工具，也不通过原始全量GET、PATCH回显、SQL、日志、密钥列表或客户端事后删字段绕过。目录／Auth-health／两次CI旧许可仍已消费。应用开启≠获得新目标权限，工具可调用≠已获准读取。

### 8.2 不是继续找用户参数能解决的缺口

已经核实的getUser、公开Settings与当前工具schema，没有给出一个**当前可执行且已证明满足完整native资格、有效策略关联及真实最后检查位置**的现成窄路径。此结论仅覆盖这些已核路径，不证明所有托管扩展／接口永远不可能。B解决的是检查后的允许窗口，不会自行产生权威来源；复制投影／自填revision／更多相同合成正面结果不能补这一门槛。

Agent因此不写一个假装已就绪的native适配器，不索取完整配置／token，不提升service_role或开启Hook碰运气，也不再把“下一步继续查同类东西”当作实现进展。当前候选的真实接入保持关闭；原业务与登记等保证不变。这不是拒绝整个产品，也不是用户漏做某个账号步骤。

**下一最小且有意义的动作是一次通用能力询问，而不是让用户判断数据库细节。** 已只读核实supabase/supabase的GitHub Discussions已启用，Questions分类可用于社区求助；supabase/auth本仓库没有启用Discussions。草稿只问受支持的只读资格判定／非秘密有效策略投影与集成边界，不附用户项目或数据、不声称发现漏洞，不要求对方操作真实项目。社区答复仅作核验线索，不自动成为维护者承诺或真实运行证明。

发布会使用已连接GitHub账号且账号／帖文公开，属于**新的对外公开沟通**，持续本地委托不代替这项决定。因此本轮只准备草稿，交付后集中询问这一次是否允许发至多一个讨论；不批准／跳过就不发，不自动跟帖／回复／改换渠道，不创建支持工单或付费。即使获准发布，也不续权目录／配置／项目／凭据／CI，不授权云端变更。

### 8.3 公开渠道检查、错误可见性与交付

渠道可用性仅来自公开仓库元信息及Questions分类的只读GraphQL结果，没有查询账号私人资料。有限的公开问题查重中，首个GitHub search缺少is:issue／is:pull-request被HTTP422拒绝；按错误显式区分后，issue只得到一个关于schema／Prisma drift的非本问题结果、PR为0，**不据搜索数量声称能力不存在或不存在重复讨论**。尝试旧固定主仓库issue-template目录得HTTP404，未重复该路径；改读公开仓库／分类确认实际公开问询位置。两项只读错误保留，不是运行安全测试失败／通过，未发布任何新问询／issue／discussion。

本单元只做四文档的结构／本地与固定外部链接／单源码指纹／草稿发布区间与不含项目资料／历史保持／凭据形状／diff及Git交付核验，**运行测试0**。原native模型14组、B六时序、strict witness及有意exit2、G／V／H／D／R／P01–P12与恢复／CI全部不跑不累计；原SQL／Hook／RPC／custody／适配器／PI-1.4–1.6／依赖lock／工作流／冻结报告均不改，无安装、真实Auth／JWT／PG／PostgREST／HTTP。

无项目工具调用、目标配置／用户session／业务或记忆／凭据／JWT／JWKS／key／Secrets／日志／账单读取、真实登录／刷新／端点探测、云资源／binding／账号／Hook创建、支持联系／工单、费用／部署／CI／Ready／合并。前置§7“连接器未触及”仅为当时范围，本轮上述一次工具目录发现单列，不冒称连接器调用0。六项显示声明与Hook「未配置」不动，固定分支以f7ce994为父独立提交／推送并补原Draft PR6评论，原正文保留。**`LOCAL_SYNTHETIC_ONLY`／`HOSTED_ADMISSION_NOT_ESTABLISHED`不变；下一边界是公开发帖同意，不是更多零散技术参数或真实项目许可。**

### 8.4 后续单次发布已获准，但当前GitHub集成拒绝创建（不冒称已发出）

§8前述为d05d05d文档交付时的草稿状态；随后用户明确选择`native_capability_public_question_once=approve_public_question_once`、skipped=false。Agent仅对原批准标题85bytes／正文3597bytes作一次createDiscussion，之前先持久记录单次发送意图；**gh exit1，原错`Resource not accessible by integration`，未返回讨论ID／URL，创建成功未证实**。未重复create、换issue／渠道、跟帖／编辑／关闭／创建支持工单。一次只读近期公开讨论元信息确认（最多10条）未见完全同标题，不能据有限结果证明不存在／未创建；未读取其他正文或发帖账号私人资料，无可用ID作逐字创建回读。

[原题文、单次授权与失败记录](MANAGED_GATEWAY_CAPABILITY_QUESTION.md#capability-question-dispatch-record)保留原批准PUBLIC区间逐字与SHA-256；当前`BLOCKED_BY_GITHUB_INTEGRATION`／`CREATION_NOT_VERIFIED`，本次发送尝试及确认已结束，批准不自动续作重试或其他渠道许可。拒绝仅说明当前Arena GitHub集成这一次跨仓库发布权限不足，不是目标Auth／配置／数据错误，不是托管能力答案或用户GitHub账号没有发帖资格的证明；也不能承诺重连必然获得第三方仓库权限。若恢复代发，需要先处理Arena GitHub连接／授权，再确认未知原帖与后续动作；不索取密码／token，不自动要求更大权限或派用户改数据库／另找管理员。

本后续仅四Markdown记录与限定交付验证；首次文档QA因候选写「无讨论ID／URL」未满足统一「未返回讨论ID／URL」精确断言而exit1，仅统一措辞、保留原断言后重核，不重发／重复确认读，不计运行安全测试。运行测试0／新源抓取0／项目或连接器调用0／新CI0；旧研究／源码／套件不重跑、不累计，原SQL／Hook／RPC／custody／strict witness与exit2／B／native模型／适配器／依赖／工作流／冻结报告不改。没有平台答复或真实接入证明；原业务／登记／≤300秒／custody隔离／P01／独立恢复等边界全部保留，**`LOCAL_SYNTHETIC_ONLY`／`HOSTED_ADMISSION_NOT_ESTABLISHED`不变，不因用户允许发帖自动启用Hook或真实服务。**

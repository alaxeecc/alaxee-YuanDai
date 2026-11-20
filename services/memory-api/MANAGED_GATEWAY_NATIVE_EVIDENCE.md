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

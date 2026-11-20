# 一次公开能力询问与发布尝试记录

**当前状态：`BLOCKED_BY_GITHUB_INTEGRATION`／`CREATION_NOT_VERIFIED`。用户已明确批准；唯一一次创建调用被GitHub集成权限拒绝，未返回讨论ID／URL，发布成功未证实。没有重试或改换渠道，不能声称已发出。**

> **手动发布已暂停：`MANUAL_HANDOFF_PAUSED_UNCONFIRMED`。** 用户反馈“无法确认”是否已有原讨论，按约定先不发布，不再要求其继续核对／处理账号权限。[公开复制稿](MANAGED_GATEWAY_CAPABILITY_QUESTION_PUBLIC.md)保留但只是材料，不构成当前发布许可；[最新反馈与停点见下方](#manual-capability-question-paused)。原手动选择／准备、自动失败及未知状态保留；Agent不查账号／搜帖／轮询／补发或换渠道。

目的不是让用户判断更多安全参数，而是确认：现有托管服务是否有受支持的、足够窄的当前资格／有效策略依据，能用于已批准B语义的最后检查。现有源码／工具目录仍不足，继续堆相同本地通过数不能解决；证据与边界见[必要依据说明§8](MANAGED_GATEWAY_NATIVE_EVIDENCE.md#native-capability-gap)。

## 原批准稿的位置与授权边界（历史条款；实际结果见文末）

- 已只读核实 `supabase/supabase` 开启 GitHub Discussions，`Questions` 分类说明为“Ask the community for help”。拟发到[该仓库公开讨论区](https://github.com/supabase/supabase/discussions)的 Questions，不在Auth仓库提交伪造bug，不创建付费支持工单。
- **这是一项新的对外公开沟通，需要单独明确同意。** 将使用当前已连接的GitHub账号，发帖账号身份、正文和时间会公开；不是匿名发帖。不会查询账号私人资料来准备它。
- 正文仅含通用技术需求与官方公开源码链接：不附本仓库／用户身份、任何目标项目ref／host／组织／用户session、配置实值、凭据／JWT／key／Secrets、日志／账单／记忆／截图；不请求对方查看或操作用户项目。
- 若获准，只按下方标题／正文创建**至多一个**新公开讨论并回读核对；没有自动跟帖、回复、编辑、关闭、持续轮询、项目操作／费用／资源许可。若不批准或跳过，保持草稿、不发。

## 拟发布标题

<!-- PUBLIC_TITLE_START -->
Supported read-only native-session validation source for a final PostgREST RPC check?
<!-- PUBLIC_TITLE_END -->

## 拟发布正文（仅这部分与标题会发送）

<!-- PUBLIC_BODY_START -->
Is there a supported, read-only source of complete native session eligibility for a narrowly exposed PostgreSQL RPC on managed Supabase?

### Intended contract

A trusted gateway would use one explicitly registered, non-anonymous, non-OAuth service-user session, with short-lived access tokens. It must not gain admin/service_role privileges, collect token secrets, or change ordinary users' login behavior just to perform this check.

The RPC needs a native-eligibility check **after its business lock waits and before returning for transaction completion**, in addition to its own registration and business-authorization checks. This is checkpoint semantics: native invalidation after a correctly established final check may still precede the in-flight transaction's COMMIT. We are **not** asking for continuous native validity through durable COMMIT or a hard transaction-completion deadline.

Calling an Auth endpoint before the RPC leaves a business-wait window; checking after the RPC response cannot roll back a transaction that may already have committed. A cached or client-supplied policy copy would not establish current native eligibility at the final check.

### What the public reference establishes, and what remains unclear

For the scoped public reference `supabase/auth@387e91f37e00b64b9060352988066bbb685f6e45`:

- [GET /user routing](https://github.com/supabase/auth/blob/387e91f37e00b64b9060352988066bbb685f6e45/internal/api/api.go#L281-L291) deliberately allows OAuth-client access tokens.
- [Bearer authentication](https://github.com/supabase/auth/blob/387e91f37e00b64b9060352988066bbb685f6e45/internal/api/auth.go#L34-L64) does verify a token, load user/session state and reject banned users. I am not treating getUser as merely local JWT decoding, nor assuming that it applies every refresh/session policy to an already-issued access token.
- The [public Settings response](https://github.com/supabase/auth/blob/387e91f37e00b64b9060352988066bbb685f6e45/internal/api/settings.go#L34-L84) does not expose the complete effective session-policy inputs needed here.

This is a capability/design question, **not a report of observed hosted behavior or a claimed vulnerability**. The reference is not asserted to identify any deployed build. No project identifiers, configuration values, credentials or user data are needed for this question.

### Questions

1. Is there a supported narrow API or SQL-callable mechanism that can evaluate a specified native session/user association, current ban/non-OAuth status and all applicable native validity rules, including NotAfter, timebox, inactivity, low-AAL/MFA and single-session/tag rules, without granting broad access to managed Auth tables?
2. If the intended solution requires policy inputs, is there a supported **server-side field-projected, non-secret view of effective Auth session policy**, and a documented way to associate it with the native-data observation and actual running policy version? A full Auth configuration response followed by client-side filtering is not suitable.
3. If that contract is not available on managed Supabase, would it require a change inside Auth or a materially different integration boundary? A pointer to the supported contract or limitations would help avoid implementing an incomplete verifier or relying on a projection that the platform does not maintain.

I am not asking to export refresh tokens/HMAC keys, use an admin token as a session checker, install triggers on managed Auth tables, or weaken native checks. Guidance about the supported capability boundary would be sufficient.
<!-- PUBLIC_BODY_END -->

## 本地发布控制说明（不发送）

- 发送批准只涵盖上面已展示的一次通用公开询问及创建后回读，不扩大现有真实项目／配置／数据／凭据／资源／费用／部署／CI／支持联系权限，不自动授权下一步联调。
- 标题／正文以此文件的两个标记区间为准；发前核字节与QA摘要，不附这份控制说明、PR链接、内部研究报告或工具输出。社区回复只是后续核验线索，不能自动视为维护者承诺、目标有效配置／全实例证明或托管准入。
- 请求结果未知、超时或回读不符时，不重复创建、不改发issue／其他渠道掩盖失败；保留未知状态，必要时仅只读确认是否已创建。GitHub认证出错须修复Arena连接，不索取密码或token。
- 即使得到正面答复，仍须独立验证实际能力／最小权限／有效策略及最后检查对应；B的局部允许窗口不放宽登记／原业务／300秒／custody／P01／独立恢复等要求。

<a id="capability-question-dispatch-record"></a>

## 本次授权与单次发送记录（本地记录，不发送）

- 用户明确选择 `native_capability_public_question_once=approve_public_question_once`，skipped=false、customResponse=null；只允许上述原批准标题／正文的一次公开讨论及创建回读。基线提交 `d05d05d57ff2a57baa990470814801bfa8a9d47f`，账号身份公开已说明。
- 原批准标题85bytes；正文3597bytes、SHA-256 `a4a0cf31e4ff1faa060917614944f08b47f3c639e99d7524d2fd407970d092c6`；title + NUL + body SHA-256 `6d341f3995eea647e9640e2a2ed6786e655eba4e841589936f8c23a3abb5ea0b`。两个PUBLIC区间原字节不改，不附本地说明。
- 单次创建意图已写入并fsync，然后才允许执行一次createDiscussion；创建尝试预算1，自动重试0。记录用于失败后不重复发送，不是GitHub外部exactly-once或本地／远端原子提交保证。未知结果不得补发／改换渠道。
- **实际创建调用1／gh exit1，原错`Resource not accessible by integration`。** 未返回讨论ID／URL，创建成功与逐字回读均未建立。没有执行第二次createDiscussion、其他mutation、换issue／渠道、跟帖／编辑／关闭或支持工单；不能说已发出或正在等平台回复。
- 此后只执行一次必要的只读结果确认：已知公开仓库的近期讨论元信息，最多10条／实际10条，只取id／number／title／url／createdAt，未见与批准标题完全一致者。**这是有界未命中，不是不存在／未创建的证明**；没有可用返回ID作成功题文回读，不继续搜索／轮询，也没有读取其他讨论正文、发帖账号私人资料或用户真实项目。
- 终态为`BLOCKED_BY_GITHUB_INTEGRATION`／`CREATION_NOT_VERIFIED`，本次发送尝试及确认已结束；授权不自动续作重试／其他渠道许可。权限拒绝说明当前Arena GitHub集成的此次跨仓库发布被拦，不证明用户GitHub账号无权、Discussions不存在或Supabase不支持所问能力，亦非目标项目Auth／配置／数据错误。

## 下一步边界（不发送）

若希望恢复代发，需要先在Arena检查／重新连接GitHub授权；**重连不保证取得对方仓库发布权限**，我不会索取密码／PAT／OAuth／2FA，也不会自行扩大权限、新建账号或换渠道。连接可用之后仍需先确认未知原帖与后续动作，不自动重复创建。当前没有需要用户修改的数据库／安全参数，不假定另有管理员，也不把可选浏览器手动发布派成已批准的用户任务。

当前仅保存本地题文／实际失败与检查记录；尚无已核平台答复，不是完成对外发布或完整native依据。真实项目／配置／用户session／业务或记忆／凭据／日志／账单／资源／费用／部署／CI权限均不扩大；B的在途窗口及原业务／登记／≤300秒／custody隔离／P01／独立恢复门槛不变，**`LOCAL_SYNTHETIC_ONLY`／`HOSTED_ADMISSION_NOT_ESTABLISHED`不变**。

<a id="manual-capability-question-handoff"></a>

## 后续已选择的浏览器手动交接（准备完成，发布仍未确认）

用户在看过账号公开、自动代发已受拒及不保证得到答复的说明后，明确选择 `native_capability_manual_handoff=manual_check_and_publish_once`，skipped=false、customResponse=null。此次是用户自愿的单次浏览器操作选择，不是Agent获得新的创建／搜索／账号读取许可，也不覆盖前次未知结果；前面的自动尝试记录逐字保留。

1. **先核对，不能因旧有界未命中就补发。** 用户只在自己的GitHub账号中核对原题名是否已有讨论：已有则交回该链接，不再新建；确认没有才在同一官方仓库讨论区 **New discussion → Questions** 手动发一次；无法确认就先不发。不派发其他支持／控制台工作，不新建账号／issue、不换渠道、不附项目资料或截图。
2. **只复制公开两块。** [复制稿](MANAGED_GATEWAY_CAPABILITY_QUESTION_PUBLIC.md)只含通用入口及分开的标题／正文代码块，没有本文件控制记录、仓库／PR链接或用户项目资料。原PUBLIC标记仍是唯一题文依据，复制稿不是另一个可独立修改的版本。标题85bytes；正文3597bytes／SHA-256 `a4a0cf31e4ff1faa060917614944f08b47f3c639e99d7524d2fd407970d092c6`，title+NUL+body SHA-256 `6d341f3995eea647e9640e2a2ed6786e655eba4e841589936f8c23a3abb5ea0b`，与原批准稿相同。
3. **交接不等于发出。** 本单元状态仅为 `MANUAL_HANDOFF_PREPARED`；尚未收到用户讨论URL，没有发布／题文回读或平台答复证据。原 `CREATION_NOT_VERIFIED` 保持，不能写成已发布／正在等回复。完成后只需用户交回讨论链接，不取账号截图、私人资料、通知、登录材料或凭据；任何社区回复仍只是后续核验线索，不自动建立完整native来源或托管准入。

本单元沿低风险持续委托，以 `a7623076dcac705b7fa5875a8cf3dd4d0948607e` 为父仅改本记录／新增复制稿／PROJECT_STATE三份Markdown；先逐字核五份已交付文件及整个索引tree，将恢复到旧基线的本地提交指针安全快进到原已交付SHA，文件字节不变、无重复实现提交／推送。复制稿3963bytes／SHA-256 `8da2d0a9b4802e4a1fb1c9da4545d5a101750ee31145dec2d194531394ab7373`。

只做题文精确提取、链接／结构／原记录与STATE历史保留、UTF-8／LF／0644、增量隐私形状和Git交付检查，不运行测试或重跑旧suite。首次提取因误包含标记前分隔LF而以86／3598bytes触发断言exit1；原文件摘要未变，改正提取边界后仍要求原85／3597bytes及原两个SHA相符，没有放宽断言或改原题文。无新公开源码／vendor讨论API／账号／Supabase项目或工具访问、真实数据／配置／Auth／凭据／资源／费用／部署／CI／自动发帖／重试／跟帖或轮询。原一次性目录／Auth-health、两次CI及自动发布尝试许可均不续用；Hook保持未配置，全部既有安全门槛和 **`LOCAL_SYNTHETIC_ONLY`／`HOSTED_ADMISSION_NOT_ESTABLISHED`不变**。

当前固定Arena分支独立提交／推送及原Draft PR7评论交付、原PR正文保留；准确新SHA和评论以实际GitHub回读为准，不Ready／合并／部署。下一步只等待用户完成上述自愿核对并给链接或报告未发；不把手动选择当已经操作，也不自动替用户执行。

<a id="manual-capability-question-paused"></a>

## 用户反馈“无法确认”：手动发布暂停（当前状态）

用户在前述交接后回复 **“无法确认”**。依原约定“无法确认就先不发”，当前状态更新为 **`MANUAL_HANDOFF_PAUSED_UNCONFIRMED`**：先不发布，不再要求用户继续查帖、提供账号截图／私人资料、处理授权／控制台或承担其他支持事项。前面的`MANUAL_HANDOFF_PREPARED`仅是已完成的材料准备历史，不是当前继续操作许可。

这条反馈不证明原帖存在／不存在，也不证明用户已经／尚未发布。仍无讨论URL、发布回读或平台答复证据，原`BLOCKED_BY_GITHUB_INTEGRATION`／`CREATION_NOT_VERIFIED`保持；Agent不新增账号／讨论读取或搜索／轮询、不补发／重试／换渠道／新建issue，也不把同一句“继续”解释成这些新权限。

原PUBLIC标题／正文、公开复制稿与既有代码全部保留、不改字节。本轮以`7873eadaa42954f5d18665d45e9883d09e3702fe`为父，只更新本记录与PROJECT_STATE两Markdown，按既有低风险委托有限核对状态／链接、原题文／复制稿／历史及Git交付；不运行测试、安装或重跑旧suite。没有新公开源／vendor讨论API／账号／连接器／项目／配置／真实Auth／数据／凭据／Secrets／端点／资源／费用／部署／CI动作，原一次性许可不续用。

仅暂停本次公开询问路线，不删记忆／封账号，也不取消既有低风险仓库工作委托。无需用户继续做事；后续若有具体可核验的能力依据或明确的新方案，再按所需范围处理，不以未知补成功／能力否定，不降低现有安全要求或堆同类模拟代替来源。原B窗口、登记／业务／≤300秒／custody／P01及独立当前性／恢复门槛不变，真实接入继续关闭，**`LOCAL_SYNTHETIC_ONLY`／`HOSTED_ADMISSION_NOT_ESTABLISHED`不变**。同一固定分支／原Draft PR7交付，原PR正文保留、不Ready／合并／部署；实际新SHA及评论以GitHub回读为准。

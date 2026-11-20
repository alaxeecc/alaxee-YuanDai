# 一次公开能力询问与发布尝试记录

**当前状态：`BLOCKED_BY_GITHUB_INTEGRATION`／`CREATION_NOT_VERIFIED`。用户已明确批准；唯一一次创建调用被GitHub集成权限拒绝，未返回讨论ID／URL，发布成功未证实。没有重试或改换渠道，不能声称已发出。**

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

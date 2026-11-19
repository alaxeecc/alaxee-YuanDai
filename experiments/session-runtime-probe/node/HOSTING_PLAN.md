# Node 免费承载收口与待批入口验证

> **最新决定（2026-11-17）：云端验证暂停，不再要求继续注册／连接Vercel。** 用户报告注册短信未收到，并明确要求长期稳定、尽可能免费，新增平台必须先解释作用／必要性并提供最优性论证。Vercel从默认推进项退回未证明候选；当前结论与证据比较见 [第9节](#long-term-hosting-decision)。下方第1–8节是先前评估／批准及本地准备记录，不是当前行动清单；原条件批准没有变成永久选型或其他平台／费用许可。

**状态：`HOSTING_CANDIDATE_REVIEW_ONLY_CLOUD_NOT_RUN`。2026-11-17 UTC；仅公开评估产出，不是部署包或新增云端许可。**

## 1. 结论与当前决定边界

已批准的 `approve_local_node` 覆盖本地 Node 入口、针对性集成和免费托管公开评估。本文件完成评估续作；[本地结果](README.md#2-本地证据与边界)仍是 **14/14、exit 0、仅本地**。应用、TLS、存储协议、SQL、依赖、原 Worker 失败及历史报告均未改变，也未重跑。

- **优先评估 Vercel Hobby，只保留一个待准入候选；不是正式选定供应商。** Node 执行方向有完整本地 TLS／PG 证据，但现有 [direct-TLS listener](listener.mjs)不能原样放进托管代理后面。不得删除 TLS 检查、信任任意 X-Forwarded-*，或把原始路径／重复关键头拒绝悄悄改成规范化后比较。
- **当前不创建资源。** 公开资料不能补齐实际生产入口的全部信任边界。建议下一独立决定仅授权**一个免费项目的无数据库、无应用秘密入口验证，最多 12 次我方请求**；具体范围见第 6 节。此建议尚未批准／实施。
- Render Free Web Service 只作备用对照，不并行创建，也不新增 Render 数据库／缓存／磁盘。当前没有已证明可直接部署本入口且零新增费用的候选；没有因此认定所有免费 Node 承载都不可行。
- 这是 PI-1 合成依赖的准入准备，不是 PI-2、真实登录或产品上线。最终产品仍是一位兼具陪伴／助手能力、跨授权设备保有经历、以壁纸式世界呈现的伙伴；本探测不是另一个聊天产品。

## 2. 两个候选的公开事实与限定判断

以下官方页面于 2026-11-17 获取，会变动；不是账号／部署／账单回读，也不是全面法律或供应链审计。

| 候选 | 已核公开依据 | 对本目标的限定判断 |
|---|---|---|
| Vercel Hobby | [Hobby](https://vercel.com/docs/plans/hobby)列免费额度、函数最长 300 秒及 Hobby 无 Spend Management；[Node 版本](https://vercel.com/docs/functions/runtimes/node-js/node-js-versions)列 22.x，但仅固定 major，minor／patch 自动更新。[2](https://vercel.com/legal/terms)第 4 节限定个人或非商业用途，允许变更／停止免费项目 | 保留为**优先评估**，不承诺用户资格、现有余量、精确 runtime、永远免费或生产可用。不得试用 Pro／加卡／升级／购买附加项；适用用途与零费用依据缺一就不创建 |
| Vercel 数据使用 | 条款第 3 节及官方更新说明 Hobby／trial Pro 默认参与可选模型训练／第三方共享，团队设置可退出；退出只对之后的共享生效，不能追回已经共享的数据。[2](https://vercel.com/legal/terms) [1](https://vercel.com/changelog/updates-to-terms-of-service-march-2026) | **任何代码／构建产物上传前**，先由用户控制的团队确认退出设置及适用范围。不能用“仅合成数据”“代码已公开”或平台称会脱敏代替此门禁；不代表退出全部平台服务改进用途 |
| Render Free Web Service | [Free](https://render.com/docs/free)明确不用于生产，15 分钟无流量休眠、再启动约一分钟、每 workspace 每月 750 小时；流量／构建额度超额可追加计费，无付款方式时相应暂停。可因高外部主动流量而暂停，外部数据库也是其示例 | 不能只看免费计算实例就承诺全账单为零；目前未查账号付款方式／余量。不为保活发定时请求、不升级或绕限。不是当前优先创建的资源 |
| Render 入口与持久性 | [Web Services](https://render.com/docs/web-services#connecting-from-the-public-internet)说明负载均衡器终止 HTTPS 后向应用转 HTTP，服务端口不直接公网可达。[Free](https://render.com/docs/free)说明实例可随时重启、文件系统短暂，免费 PG 30 天到期 | 同样不能原样使用本 direct-TLS listener；进程模式不自动解决代理来源／raw headers。仍用原专用 PG 的方向不变，不迁库、不借免费 PG 规避门禁 |

Vercel 的 [Fair use](https://vercel.com/docs/limits/fair-use-guidelines)仍适用；拟议验证只包含本单元自有端点的普通合成正／反例，不是负载测试、HTTP smuggling、扫描或对平台／其他租户的渗透测试。若适用规则不允许所需验证就停，不把用户同意理解成供应商授权。

## 3. 请求来源与原始输入：已查明与未证明

### 3.1 官方接口没有自动授予的保证

[Functions API](https://vercel.com/docs/functions/functions-api-reference#read-the-raw-request-body)明确 Web `Request` 的 body 在调用读取方法前未被应用解析，可读 bytes。这支持不用 parsed JSON helper，**不证明**原始 wire URL、关键头出现次数、客户端到边缘的上传耗时或流经全部中间层时都未变化。未来即使用此接口，仍须流式有界读取 **32 bytes／handler 观察起整体 1 秒**、fatal UTF-8／规范命令检查；不能先无界 `arrayBuffer()`／`text()` 再判断，不把该秒数当客户端起算的端到端时限。

[Request headers](https://vercel.com/docs/headers/request-headers)说明 Host 是客户端访问域，X-Forwarded-Host 与其相同，X-Forwarded-Proto 描述转发协议；其中只明确描述特定 IP 头的覆盖规则，不能据此替所有转发头建立抗伪造保证。`x-vercel-id`、deployment URL 或 `https:` 字符串不是单独的身份认证。该页的 `x-vercel-signature` 面向 Webhook／Drain 等服务事件，**不是每个普通公网请求都带有的入口证明**，不借它发明新的网关协议。

标准 Web `Request` 不暴露 Node 的原始 `rawHeaders` 或原始 request-target；已合并／丢弃的信息不能在下游恢复。入口若先规范化后只交付 `Request.url`／`Headers`，仅检查这些值无法重做本地对重复 Host／Cookie／控制 MAC、绝对 URL／归一化路径的原始拒绝。PG 的真实证书和通道绑定是**另一条出站 TLS 链**，本次没有修改；平台托管浏览器侧 TLS 也不能替代 PG 校验。

### 3.2 固定公开源码的有界复核

通过 GitHub API 截取 `vercel/vercel` 在 2026-11-17 当日结束前的最新提交 **`155eacfa16840e68ae54bc50ee72fc8e16733857`**（committer date 2026-11-12T22:18:18Z）。下列 **9 文件／46,490 bytes** contents 均已 base64 解码，核对 size 并重算 Git blob SHA-1；未安装或执行源码。

| 固定文件 | bytes／Git blob | 本次读取的关联 |
|---|---|---|
| [dev-server.mts](https://github.com/vercel/vercel/blob/155eacfa16840e68ae54bc50ee72fc8e16733857/packages/node/src/dev-server.mts#L91-L100) | 7246／`054fe33bdcc7db0129188f2d7865f0b5ee098847` | 所核本地 dev 调用进入 createServerlessEventHandler，不能把该实现冒充生产 bridge |
| [serverless-handler.mts](https://github.com/vercel/vercel/blob/155eacfa16840e68ae54bc50ee72fc8e16733857/packages/node/src/serverless-functions/serverless-handler.mts#L197-L208) | 6921／`6cc76957dbc583acae3c6a2ccd464cde78181fb6` | 此实现有回环 HTTP、序列化 body、从 x-forwarded-host 设置 Host 的转换；不是用户原始 TLS socket 的逐字转交 |
| [helpers-web.ts](https://github.com/vercel/vercel/blob/155eacfa16840e68ae54bc50ee72fc8e16733857/packages/node/src/serverless-functions/helpers-web.ts#L6-L24) | 2212／`3665c42bcf09ba9a88dd11e81cf1e5ab6b1170e1` | 委托 node-utils 构造 Request，defaultOrigin 固定 https://vercel.com；URL scheme 不是独立 TLS 证据 |
| [package.json](https://github.com/vercel/vercel/blob/155eacfa16840e68ae54bc50ee72fc8e16733857/packages/node/package.json#L23-L25) | 2383／`705964b615a79f8bb230aa3b8b4c479eb7a46bd3` | 固定引用 @edge-runtime/node-utils 2.3.0；不是本仓库已安装依赖或托管版本观察 |
| [build.ts](https://github.com/vercel/vercel/blob/155eacfa16840e68ae54bc50ee72fc8e16733857/packages/node/src/build.ts#L805-L816) | 24412／`861257f0b7651e23a1b0d1e176e8c395372ca1cd` | 生产输出交给 NodejsLambda；本次未获得完整生产 bridge／上游路由的实现与部署对应 |
| [awaiter.ts](https://github.com/vercel/vercel/blob/155eacfa16840e68ae54bc50ee72fc8e16733857/packages/node/src/awaiter.ts#L17-L28) | 1026／`edb652c05a65751f433248100a802d2b1c001a88` | Promise 跟踪不是不可杀死的执行；默认错误处理也不能代替本单元的闭合无秘密错误输出 |
| [get-context.ts](https://github.com/vercel/vercel/blob/155eacfa16840e68ae54bc50ee72fc8e16733857/packages/functions/src/get-context.ts#L27-L34) | 1075／`0463ec8d8bc78d6dca3efd82b687dae0f4d96789` | 从运行时 context 取能力，不是来自客户端的认证事实 |
| [wait-until.ts](https://github.com/vercel/vercel/blob/155eacfa16840e68ae54bc50ee72fc8e16733857/packages/functions/src/wait-until.ts#L19-L31) | 803／`db66c3e5a5205326449bd14ebb32d6f3371ad374` | context 无该方法时可不注册；不能只因调用函数就宣称托管保活成功 |
| [deadline.ts](https://github.com/vercel/vercel/blob/155eacfa16840e68ae54bc50ee72fc8e16733857/packages/functions/src/deadline.ts#L7-L16) | 412／`323ab3bc5bd9dfa89a936c99d4fe2f4fb4640437` | 缺失／无效 deadline 可返回 undefined；缺证据不能当无限时间 |

另只读获取该固定依赖的 [npm 元信息](https://registry.npmjs.org/@edge-runtime%2fnode-utils/2.3.0)与 [tarball](https://registry.npmjs.org/@edge-runtime/node-utils/-/node-utils-2.3.0.tgz)，未安装、执行或落盘。tarball **314067 bytes**、解压 tar **1463808 bytes**；压缩包核对 registry SRI：

`sha512-uUtx8BFoO1hNxtHjp3eqVPC/mWImGb2exOfGjMLUoipuWgjej+f4o/VP4bUI8U40gu7Teogd5VTeZUkGvJSPOQ==`

仅精读 `package/dist/index.js` 的转换片段，文件 **717099 bytes／SHA-256 `15c1afde5ea7ae9da7ef93dfde1b9cd001379b7e6fc815b8f9408958c2cafbc9`**：1002–1016 行从 `request.headers` append 成 Headers，不读取 rawHeaders；1038–1065 行使用 `new URL`，依据 Host／端口推导 origin，不核 TLS socket；1140–1174 行转交 webHandler／Response。**这足以否定“开发转换器等同原始 HTTPS”这一推论，不足以断言生产入口必定相同或平台不安全。** 没有把包作为项目依赖、改 lock、运行 CLI 或扩成完整包审计。

获取过程中，首次递归 Git tree 请求未完成，改用 3 个精确目录和具名文件读取；首次 tarball 超过自设 256 KiB 内存上限即停止，后按实际大小以 2 MiB 压缩／8 MiB 解压硬上限完成 SRI 核对，再只读取限定片段。没有用截断输出作全部源码已审计的依据。

## 4. 生命周期：不能把清理写成平台保证

- [取消语义](https://vercel.com/docs/functions/functions-api-reference#cancel-requests)：Node 的 supportsCancellation 为 opt-in；启用后即使不监听 signal，断连仍可终止匹配调用。拟议入口不启用此选项，不把 AbortSignal 接到 SQL 取消／重试；但“不 opt-in”也不是对任意故障永不终止的承诺。
- [waitUntil](https://vercel.com/docs/functions/functions-api-reference/vercel-functions-package#waituntil)与函数共享 timeout；[duration](https://vercel.com/docs/functions/configuring-functions/duration)说明超时平台会终止。它不能成为 COMMIT／ROLLBACK／close 必达保证，也不能让未知提交变已知。拟议验证不加后台任务、不新增该包。
- [SIGTERM](https://vercel.com/docs/functions/functions-api-reference#sigterm-signal)说明普通函数收到信号后最多 500 ms；不能在此时补做长事务、开第二连接或宣布全局静止。相同实例可处理多个请求，不使用进程级可变会话／SQL Client／故障状态；本地同进程集成不证明托管跨实例。
- Render 的[部署／关闭说明](https://render.com/docs/deploys#graceful-shutdown)提供 SIGTERM、默认 30 秒后 SIGKILL，且新旧实例可交叠；更长关闭窗不证明没有实例／请求存活。不能用重启、睡眠、响应结束、日志安静或等待固定时间作 PG 安全删除证明。

将来若另批 PG 实测，仍必须每 handler 一条新受限 Client、正常返回前等原 finally／close，不跨请求缓存。自然中断／ACK 未知只能停用并保留未决，不重试／补开连接／恢复旧句柄。即使应用报告 drained，也须独立的部署实例／请求与数据库侧证据；缺失时**只停用、保留对象**，不运行精确删除。当前无云资源／数据库动作，所以没有需要清理的云残留。

## 5. 不可略过的准入门槛

| 门槛 | 放行要求 | 当前状态／失败停点 |
|---|---|---|
| 用途／隐私／费用 | 用户控制账号，实际为适用 Hobby；无试用／付费附加项，余量与超额停用依据足够；上传前退出模型训练／第三方训练共享。只确认必要非秘密事实，不读取账单／其他项目／混合配置 | **未确认，不创建、不上传**；不接受供应商条款替用户作法律决定 |
| 部署与保护通道 | 用户控制的账号／部署认证；仅最小新单元产物，不连接整仓自动部署、不导入个人数据。保护功能须在实际计划可用；没有安全调用通道就不创建。秘密／认证材料不经聊天、Git、命令参数或普通报告 | **未建立**；不读取现有秘密，也不从连接器可用推导权限 |
| 入口 TCB | 仅平台受控入口可达；精确 immutable HTTPS origin／deployment 绑定，别名／其他入口关闭；原始 path／重复关键头需在信息丢失前拒绝，或取得等价上游强制保证与可核证据 | **生产对应未证明**；不直接信任 forwarded headers，不从规范化 Request 反推原始输入。无法等价保留就失败，不靠用户点击批准降低断言 |
| 输入／输出 | 原 bytes 32／1 秒、有界响应、无缓存／反射／原始错误；不启用自动重试、redirect-follow、后台任务／cron、敏感日志或真实 Cookie | **未实现／未运行托管适配**；本地14/14只复用，不冒充平台证据 |
| PG／后续权限 | 维持原证书／主机／channel-binding 与受限角色、PUBLIC 权限门禁、原协议及未知保留；目标配置、池、CPU 和免费预算要有独立依据 | **不属于下一无数据库验证**；不动旧资源、不索取 PG 凭据／SQL／ACL，也不借管理员或 Start |

接受“平台托管入口是 TCB 的一部分”是新增架构／安全边界决定，不等于降低上述拒绝要求；标准 Request 缺失原始信息的问题仍由 Agent 证明解决。不能用 12 次样本证明平台所有路径安全，仍需可信契约／来源与生产对应依据。做不到就报告阻塞，不再堆原生 TLS、函数或假 context 通过数。

## 6. 下一项具体待批方案：无数据库入口验证

**这一节是建议，不是已获准操作。** 不重复申请已完成的本地 Node 批准，也不将原 Worker 20 次迁给 Vercel。

### 目标与资源上限

仅验证托管入口是否能等价承载现有请求安全边界；**最多一个新的、单元专用 Vercel Hobby 项目／一个受保护测试部署**。不用自定义域名、存储、数据库、外部 API、AI／v0、Cron、监控收费项或第二服务。不自动申请账号／接受条款；若需注册／团队数据设置，由用户在自己的供应商页面完成，Agent 不接收登录凭据。第 5 节非秘密费用／隐私／保护通道未满足就不创建。

批准若给出，还须明确覆盖平台托管 TLS 作为入口 TCB、仅本单元新项目／测试部署的创建与撤回；**不授权修改原 direct-TLS 库、降低原始 path／重复头拒绝，或接 PG**。实现仅独立平台适配和最小无数据库观察器，优先保留平台交付 `req.url`／`rawHeaders` 的 Node HTTP handler，而非只剩 Web Request 的接口；这仍不证明上游 wire 输入未变化。不把原处理器在正式启用状态下放进去；拟固定 Node 22.x、单调用最长 15 秒、无第三方运行依赖。新项目初始即原应用未启用／观察器受保护，没有 PG 登录、加密／MAC key、真实 Cookie、Auth 或业务秘密。可正常访问供应商基础设施不等于可访问任何其他项目。

### 验证与发送预算

1. **先本地／静态：** 完成独立平台入口的可信引导与输入边界检查，核最小产物清单、Node major／构建身份／生产对应。未解决 raw-path／重复头保留问题，不跳到含数据库部署，也不把模拟平台标记当来源证明。
2. **再一次无数据库观察：** 用户控制通道向该唯一精确 HTTPS origin 发送，**最多 12 次我方外部请求、串行、无自动重试／重定向跟随／续跑**。包括初始未启用和最后关闭核对；不明是否到达也消耗本次发送名额。只覆盖正常 bytes、普通无害非规范输入／伪造来源声明、截断／超限及关闭语义；不是 fuzz／压力测试或跨租户请求。仅返回闭合结果代码／布尔值／计数，不反射 raw URL、头、body、IP、Cookie 或平台 context。
3. **准确计数：** 12 是我方发送上限，不是互联网总到达／平台内建探测或总调用的独立计数；平台保护、免费余量及硬停仍另行核实。没有云端执行器前不让用户手拼请求；执行器不能接受任意 URL、读现有凭据或输出认证材料。
4. **证据与终止：** 单列平台接收／拒绝／信息不可得、实际 runtime／部署绑定及可证生命周期，结果最多是“入口限定证据”；不叫完整 PG／Auth／云应用通过。出现信息丢失、自然中断、费用／用途／保护不合格立即停，不更改检查试通；不自动换 Render 或其他资源。

### 收尾与后续另行决定

结束先关闭诊断并撤回本单元测试部署；若用户批准本方案的清理范围，可删除**本次新建、确认无其他用途／依赖／数据**的项目。无法确认关闭／删除就报告残留、保留保护，不操作其他资源、不谎称全局静止。无数据库验证没有 SQL／角色／会话待清理。

只有生产入口等价要求被证实、费用／通道持续满足后，才提交**另一个**受限 PG、专用 Secrets、最多 20 次合成配方与停用／静止证据的具体批准请求；该 20 次目前**未授权**。原 Worker 的已批预算仍 **0/20**，本 Node 无数据库建议的 12 次也**尚未开始**。不增云握手探测、不重复已消费 Auth 目录 Act、不改原 Cloudflare 入口。

**现在无需填写 Secret、执行 SQL、改 ACL 或部署。所需下一决定仅是：是否允许按上述前置门槛，对一个免费新项目做一次无数据库／无应用秘密的入口验证。** 不同意或任一门槛不能满足，则保持本地结果与禁用状态，不暗换付费方案；真实 Auth／业务／记忆／恢复、PI-2、Ready／合并／产品上线均不在内。

## 7. 本轮实际验证与未做内容

已执行：Git 当前分支／HEAD／干净状态、原 PR #6 OPEN／Draft／base main 回读；官方页面相关全文／片段获取；上述 9 公开文件与 registry tarball 的有界身份核对／片段审读。首次递归 tree 未完成的确切原因未确认，不把它归为认证故障；后续具名 API 成功。收尾只做本单元 Markdown 的链接／锚点／冻结输入／历史保留／增量隐私形状及 Git diff 检查，不生成新的运行时通过报告。

**未执行：** 安装／升级／运行第三方源码、旧 suite／Node H01–H14 重跑、平台适配实现、账号／资源创建、部署、平台／目标请求、Secrets／配置／私有日志／真实数据读取、PG／Auth／SQL／ACL 操作、费用／主分支推送／Ready／合并。全部历史报告与其绑定输入保持不变；公开源码及文件摘要不是 hosted runtime 或供应链认证。实际交付锚点与精确静态结果见 [PROJECT_STATE](../../../PROJECT_STATE.md)。

<a id="ingress-pilot-approved"></a>

## 8. §6 已批准后的执行检查点（2026-11-17）

上方完整保留 `cd6dd1b` 公开评估／当时待批方案及“未执行”状态。用户随后明确回复“批准”，授权第6节的**有条件单个免费专用项目／受保护部署、无数据库／无应用秘密、最多12次我方发送及限定撤回清理**；不重复申请，不延长到PG／原Worker／真实Auth、费用或产品上线。原第6节内容逐字保留，不借新批准删去用途／隐私／免费权益／受控部署通道或原始输入等价门槛。

已完成 [独立Node HTTP观察器的本地准备](../ingress-pilot/README.md)：不读环境／连接PG／导入原应用，仅固定诊断输出，所有来源／raw-wire／服务声明恒false。L01–L10 **10/10、exit0**，最终34个真实回环请求、4个自有server、34个handler结算／socket0；报告只绑定新源码与保留输入，不改或重跑旧报告，不冒称Vercel／TLS终止器模拟、平台bootstrap、完整应用适配或全局静止。

实际 `list_connector_tools("vercel")` 返回 **disconnected**；未查询账号／项目／计划或本机凭据，未创建／上传／部署／发目标请求。当前仍缺用户控制的账号连接、个人／非商业Hobby适用与余量、上传前数据偏好退出；集中事项见上述README，无需密码／Token／Cookie／SQL。没有生产可信引导、最小上传产物或云执行器，不能直接部署本地库；入口证明无法等价保留就停止。云端 **0/12**、原Worker **0/20**，不把批准或本地通过当条件已满足，原PG／身份／业务／记忆／恢复与PI-2继续禁用。

<a id="long-term-hosting-decision"></a>

## 9. 长期稳定／尽可能免费的选型重审：当前不新增平台

> 第9.1–9.5节完整保留 `b315867` 的必要性纠正与当时“仅复用、未重抓”证据边界；**其后用户要求继续，首轮固定公开资料／实际用量算术的新增结果见第9.6节及[运行与完整成本基线](OPERATING_BASELINE.md)**。新资料不自动恢复pilot或扩大原批准。

### 9.1 最新要求与本轮决定

用户报告在此前注册过程中收不到短信验证码，并强调项目必须长期稳定运行、尽可能免费；引入新平台必须说明作用、必要性并证明为何是最优方案。**这不是让用户换号码／反复尝试注册，也不是收到验证码后自动继续部署的任务。** 注册完成状态及短信原因未核，不索要号码、验证码、登录资料或运营商／私人设置；一次短信失败也不构成平台运行不稳定的实证。

先前有依据的是“标准Node本地可行，Vercel值得作为一项托管候选验证”，**没有依据把它升级成长期最优选型**。让用户先承担新平台注册成本，必要性与长期比较交代不足。现撤回“唯一优先评估＝下一默认开通平台”的推进方式：Vercel仅保留为未证明候选；暂停其注册／连接交接和云端pilot，不自动转向Render或其他新供应商。不把用户对12次小实验的条件批准当正式生产供应商决定，也不重复索取该批准。

当前推荐是**先不增加平台、不更换数据库／安全协议，明确缺证项后再作可复核选型**。这不是宣布现有Worker已经可用，也不是“零新增平台永远最优”的证明。本轮只根据仓库中既有源码审读／本地报告作对照，没有新平台实测、供应商网页重抓、账号／计划／账单查询或可用性观测。

### 9.2 平台究竟承担什么，为什么不一定需要第三家

| 目标职责 | 当前基线／候选的作用 | 不代表什么 |
|---|---|---|
| 权威存储与身份基础 | 原专用Supabase PostgreSQL／受支持Auth是既定目标；记忆归属、治理、受限访问与恢复仍须各自完成 | 不表示真实Auth／记忆服务已实现或可直接开放数据库；本轮不读数据／改配置 |
| 服务端入口与执行 | 原Cloudflare Worker拟承载受保护入口／应用逻辑并访问受限PG；Vercel此前只为评估**这一执行层的替代宿主**，不是再建一套记忆 | 需要计算职责不等于必须增加一家供应商；当前适配器失败也不自动证明整个平台所有路径不可行 |
| 模型／语音 | 将来由经选型与授权的模型／语音能力承担；当前运行依赖验证没有调用它们 | 免费函数托管不等于免费模型推理、语音或整套伙伴服务；本轮不选择新提供商 |
| 壁纸式世界呈现 | 目标仍是同一位伙伴、云端受控记忆与轻客户端表现；场景／动画／音频和虚拟生活线须按原阶段实现 | 新增Vercel不会自动产生世界、记忆、可靠工具或常驻模拟；不为动画先建后台常驻服务 |

如果最终确需新的Node宿主，须解释它替代哪一项现有执行职责、原入口如何安全退役，以及是否真的仍需长期维护两个入口；不能默认“三家同时常驻”。反过来，少一家平台也不能凌驾证书、原始输入、权限隔离或恢复安全。不在本轮删除／改动原Worker或借用其他项目。

### 9.3 当前可比较证据：没有已满足全部门槛的长期方案

| 路线（不是并行部署清单） | 已有且有边界的证据 | 关键缺口／当前判断 |
|---|---|---|
| 原Worker＋原PG，避免新增平台 | [原主报告](../verification/local-validation.json)20 passed／1 failed／6 not run，W07在锁定workerd拒绝checkServerIdentity、callback0，未进应用SQL；[原生／源审记录](../verification/native-tls-source-review.json)已核截至11月17的指定发布源码，不能靠忽略选项或已知源码升级试通 | 当前适配器完整链失败，不得部署；普通-only共享池仍只是限定源级候选，缺支持的传输／CA与主机负例／完整认证、目标池／运行预算证据。不能为“少平台”删除断言，也不据此证明所有Worker路径永不可行 |
| 同数据库平台的Edge执行，避免新增供应商 | [Node说明§3](README.md#3-有界运行层评估公开资料不是选型部署)保留固定Edge源码的peer-certificate占位与空identity实现审读 | 所核Node兼容层不能直接替代当前pg断言，实际托管版本及其他原生等价路径未证；不是整个平台不安全／永不可行的判断，也不是已经完成可用替代 |
| 标准Node＋原PG；Vercel为一种候选宿主 | [本地Node报告](../verification/node-entry-validation.json)H01–H14 14/14，真实HTTPS→TLS PG；[无数据库观察报告](../verification/ingress-observer-validation.json)10/10。前者证明本地实现路径，后者只观察本地交付输入 | **不是Vercel通过**：生产来源／raw-path与重复头保留、生命周期、实际免费权益／保护通道仍未证。用户报告注册阻力；账号可获得／可找回性未满足。平台引入收益尚未足以覆盖新增依赖／适配成本，不能称必要或最优 |
| Render Free，保留作此前公开对照 | 仅复用本文件§2所列既有官方页审读：有休眠／重启、额度与潜在计费条件，同样代理终止TLS | 不作为长期即时可用后端的默认替换；当前没有实际服务／账户／入口证明。用户未接受具体冷启动／可用性取舍，不能因为另一家注册受阻就换过去，也不推断付费版自然合格 |

比较范围仅是上述已进入本单元的路线，**不是穷尽市场，更没有全局“最好”排名**。本地通过数衡量被测行为，不是可用性分数；本地封闭未知是安全证据，不是持续可服务、数据不丢失或恢复可用证明。没有一个候选目前满足全部准入条件，不能把未知记成通过、凭主观权重算出赢家，或以更多短时探测声称证明数年稳定。

### 9.4 引入任何新平台前必须提交的论证

1. **作用与必要性：** 一句话说明替代／承担哪个职责、解决哪个具体阻塞；以现有实现及受支持路径证据说明复用现有平台为何不满足。区分“这个库／版本／接口不适用”和“该平台不存在合格实现”，不能用前者冒充后者；若只有有限试验能排除最后一个未知，先说明试验价值、失败停点与范围，不能叫既定最优选型。
2. **安全硬门槛：** 原身份／PG证书与主机验证／channel-binding行为、存储协议、raw-path／关键头重复拒绝、平台部署来源与秘密边界不降级。任何硬门槛失败或未知，候选不得进入生产推荐；小实验批准不免除用途／隐私／免费／保护前置。
3. **长期可靠性与可运营性：** 提供适用计划的休眠／超额停用／更新与生命周期依据、账号开通／找回及受支持部署方式、故障隔离／失败停用／数据导出与恢复路径。Agent须给出有工作负载依据的可用性／延迟及RPO／RTO建议与尚未验证项；用户没有批准数字就不擅设99.9%等SLA，也不把没有承诺的免费套餐说成长期保证。备份存在不等于恢复成功、低价付费也不自动保证可靠。
4. **全链路总成本：** 分别说明验证期、个人持续日用、后续壁纸世界／语音阶段的假设与计算依据，覆盖执行／数据库／存储与备份／出站流量／模型tokens／语音及必要运维；未知单价／用量就标未知，不报伪精确月费。免费额度不是“整个伙伴免费”，不依赖限时试用、定时伪请求保活／规避限额或不断搬家。若零预算与所需可靠性不兼容，先列已核最低成本与不可兼得项，再由用户决定；“尽可能免费”不授权扣费。
5. **可迁移与长期维护：** 尽量保持标准Node／PostgreSQL边界、最小平台专有适配，说明版本更新回归、退出成本、配置／秘密迁移与权威数据可导出方案；只在后续授权后验证真实迁移／恢复，不因说明文档存在就记为通过。不为降低锁定临时复制第二份记忆权威或给客户端特权数据库凭据。
6. **最优性结论的边界：** 明示比较范围、需求／安全与可靠性硬约束、最佳可行替代、对照证据来源／日期／实测层次、长期总成本与未决项。只有有足够证据的可行候选才能比较；缺证就回答“尚未证明，暂不引入”，不能声称对所有未来需求／所有供应商绝对最优。目的不是把选择题和技术安全责任交给用户，而是给出可审查、可推翻的推荐及必要决策。

### 9.5 现在怎么继续，什么不做

本轮把此要求纳入 [Agent规则](../../../AGENTS.md)与[Master Plan](../../../docs/architecture/PERSONAL_INTELLIGENCE_MASTER_PLAN.md#2-产品边界与设计原则)，并撤下各入口文档的“下一步请先注册／连接”行动要求。下一只围绕上述缺口完成有边界的必要性／可靠性／总成本比较；不继续堆同目的离线测试，不默认改运行时／数据库／协议，也不把所有未来承载候选拉进一轮注册或云实测。

**现在用户没有平台操作任务：** 不用继续收短信、换号／使用接码渠道、找本地凭据、连接新平台、填Secret／SQL／改ACL或部署。即使之后注册成功，也不自动恢复pilot；必须先有上述角色／必要性与比较论证，再核原条件和受控通道。原12次条件批准保留为有边界的小实验许可，不是要求再批准；不转移给其他平台或未来PG20槽。Agent未创建云项目／上传部署／发探测请求／读写Secrets／连接目标数据库，云端 **0/12**、原Worker **0/20**；用户账号注册状态未核，不谎称全局无账号／平台日志或一切已删除。真实Auth／业务／记忆／恢复、整个PI-1验收与PI-2仍禁用，不推main／Ready／合并。

### 9.6 续作：固定官方运行／费用证据与三个负载场景

[长期运行与完整成本基线](OPERATING_BASELINE.md)新增9份第一方公开文件／98,459bytes的固定来源核对及实际Node标准库算术，不再只列选型规则。源码日期截点仍为2026-11-17；不是账号／计划／账单／托管版本／用户数据回读，也不是生产观察。

**关键新结果是共用数据层风险：** 所核Supabase Free政策允许7天窗口活动不足时暂停，免费项目须另行安排可用备份链；改变函数宿主不能解决这两项。Pro公开起价25美元／月、按组织订阅及首Micro项目说明已补固定来源，但不自动修复其他安全／运行问题；Spend Cap也不封顶Compute／PITR等。Workers Free的100,000请求／日与10ms CPU须同时满足，最低5美元Paid也不修复TLS接口。精确来源／范围／费用组成均在基线，不能把5＋25＝30的订阅算术当稳定系统最低总价或付费推荐。

基线以假设30天×100轮／日×4应用请求＝12,000请求、6M输入／1.5M输出tokens拆开文字日用；另分世界状态事件与语音，拒绝按渲染帧打云请求。可用率／延迟／RPO／RTO只有用于比较的候选建议，不是批准SLA、性能实测或接受数据损失。共用PG风险、路线有限矩阵、维护与退出成本均单列；无通过全部硬门槛的赢家，标准Node保留为实现方向而非选中Vercel。

当前仍不新增平台、不恢复注册／连接或pilot，也不改原平台／协议／安全断言。下一只收口受支持入口／运行等价证明与原PG不暂停／完整恢复成本两项具体阻塞，有价值小实验须另作必要性说明并满足原条件，不与长期赢家混淆。旧suite／报告只复用，无安装、目标请求／SQL／Secrets、资源／部署／费用动作；云端0/12、原Worker0/20，真实服务与PI-2未放行。实际文档核对与Draft交付见 [PROJECT_STATE](../../../PROJECT_STATE.md)。

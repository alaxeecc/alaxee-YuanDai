# PI-1.3 — 可信身份与最小用户控制规格

> 版本 0.6；2026-11-17（UTC）；**设计／公开审查及已批准的合成本地 PG 实测；原生 TLS 局部通过，PLUS 协商条件已定界，应用配方仍受阻，云端未执行，未实现或验证认证服务**。
> 依据：[Master Plan](PERSONAL_INTELLIGENCE_MASTER_PLAN.md)、[访问/生命周期](PI_1_ACCESS_LIFECYCLE.md)、[API 0.1](../../contracts/memory-api/README.md)、[存储/安全](PI_1_2_STORAGE_SECURITY.md)。配套：[数据保护](PI_1_3_DATA_PROTECTION.md)、[准入与验收](PI_1_3_RELEASE_GATES.md)。
> v0.2 的身份设计收口及 v0.3 的第 8.9 节公开可行性审查均为前置单元；第 8.1–8.9 节中的“本次/未落实/下一步”按各自时点阅读。用户现已明确“允许在现有 Worker＋专用 PG 上做一次仅合成数据的验证”，第 8.10 节记其批准范围与本轮本地阻塞交付，同步 [PROJECT_STATE](../../PROJECT_STATE.md)。不沿用旧一次性许可，不扩大到真实认证、业务、恢复或 PI-2；原第 1–7 节、参数待决及第 8.2–8.9 节正文保持。

## 1. 目标与冻结边界

产品仍为云端优先：用户在可信管理入口登录，将支持的客户端分别配对到同一个 Core Owner，再按授权共享知识。无需用 Git 同步运行数据；也不意味着所有项目、模型或会话自动互通。模型只收到本次获准内容，认证凭据由客户端的受保护连接层持有，不进入模型提示词或知识载荷。

本单元明确身份/控制流程及验收责任，不创建 Supabase/Auth 项目、不生成凭据、不实现页面、MCP/客户端适配或任何控制 API。PI-1.2 的 11 种操作、Schema、代码与报告保持不变；下面的控制动作是未来实现规格，**不是新增的 API 0.1 operation**。实际 Auth SDK/签发者版本、客户端能力和服务商限制仍须在实施 Plan 中核实，不能据此宣称 Cline 等已支持该流程。

## 2. 信任主体与控制面

| 主体 | 可信依据 / 边界 |
|---|---|
| Owner / Principal | 服务端验证受信任 Auth issuer/subject 后映射到稳定 Core ID；客户端自报 owner、设备 UUID、模型名字不参与认证。账号关闭后 ID 不重用 |
| Owner Console | 用户在已注册的第一方 HTTPS 管理入口建立的受保护会话；是独立控制面，不把普通聊天中“同意”或模型工具调用等同于此会话 |
| Client Actor | 每个客户端安装/连接独立登记，可撤销；同一 Owner 下的其他 Actor 不继承其 Grant。随机设备 ID 只作环境关联，不采硬件序列号/MAC |
| Model / Provider | 注册目的地及接收者，不因被选作模型就拥有 Actor 凭据、数据库或后续检索权 |
| Worker | 仅持特定 Owner/任务的有限执行身份；删除清理授权与原发起者的普通 use Grant 分离，不能据此外发正文 |
| Operator / Support | 部署/排障能力不授正文浏览或冒充用户同意；管理员的技术强权须靠审批、隔离和审计控制，不能承诺 RLS 能约束一切超级用户 |

控制面与内容面可由同一服务承载，但身份入口、动作权限及审计必须分离。外部客户端不持 service_role/数据库口令，不直连受保护表；沿用非表 Owner、无 BYPASSRLS 的受限函数执行者及可信事务上下文。控制面绝不能提供任意 SQL、任意 Owner 切换或任意回调 URL。

## 3. 登录、会话与配对

### I-01 用户登录和敏感确认

1. 按 Master Plan 优先核实 Supabase Auth 的成熟登录/SDK 能力；浏览器经后端持有的会话接入管理入口。使用授权码/PKCE 等受支持标准流程，绑定 state/nonce/准确回调地址，不自行实现密码库或创造认证协议；具体供应商能力尚未验证。
2. 后端验证签名、issuer/audience、时间有效性和当前会话/账号状态；本地只缓存可验证公钥，不将旧公钥或尚未过期 JWT 视作未撤销证明。缺少可靠会话撤销标识时，必须有服务端绑定/核验机制，否则不开放长期访问。
3. 管理会话使用 Secure/HttpOnly Cookie、适当 SameSite、CSRF token 与严格 Origin 校验；不把 bearer 放 URL、localStorage、聊天或仓库。跨站登录回调与业务写请求分别验证，不因回调需要重定向就开放任意来源。
4. 授权扩大、来源启用、批量删除、导出、账号恢复/关闭等动作要求最近的用户重新验证，并展示范围、目的地、保留/删除影响及确认摘要。MFA/强验证的实际可用性须核实；必要强度不可用时停止该高风险动作，不降级为模型代确认。
5. 浏览器跨域配置、受信入口和回调必须逐一登记；不使用通配可信域名。当前假数据预览不是该管理入口，也不产生真实用户会话。

### I-02 客户端一次配对，权限显式选择

客户端发起配对意图，服务端绑定该实例持有的 verifier/挑战证明、短期一次性意图 ID、申请范围与过期时间；Owner 在可信 Console 独立核对客户端与配对提示，选择项目/领域、动作、用途和实际目的地。配对码/链接不是全库凭据，不含 bearer；不能仅因为模型给出了一个链接就批准。

意图状态为 pending → approved → consumed，或 denied/expired；这些是控制面内部状态，不是知识 lifecycle_state。批准和消费分别原子检查一次性状态、挑战与当前 Owner/Actor/授权版本，限制尝试与轮询，防止抢先消费/换客户端领取。只有原客户端完成证明后才交付受限连接凭据；不得把凭据发回聊天或任意重定向地址。具体采用经审查的标准设备授权/配对实现，协议与 SDK 在实施前验证，不把本节当可直接编码的自创密码协议。

默认只申请选定范围的 read/search/propose；不申请全用户、管理、自动采集或任意外发权限。普通 Agent 不可创建/扩大 Grant。首次实现的管理型操作默认仅 Owner Console 可用；未来若允许明确委托确认/删除等动作，须独立设计和批准，不从普通读写权限推导。

客户端凭据只存操作系统密钥库或经批准的等价受保护存储；不支持可靠隔离的客户端不接入长期凭据。不能因“方便兼容”改成把用户登录会话或数据库 key 贴进 MCP 配置示例。其他客户端需各自验证支持能力，不默认自动读取它们的全部对话。

### I-03 凭据生命周期

推荐以短期访问凭据配合可撤销、可轮换的连接会话；新凭据不能自行扩大原 Grant。每次请求和最终发布 gate 同时检查 Actor/state/credential_epoch、当前会话及 Grant，撤销不等待令牌自然过期；无法读取权威状态时停止受保护操作。离线只保留后续重新授权的任务描述，不把旧 token/缓存当持续访问权。

刷新凭据一次消费并轮换；检测旧凭据重用时撤销其会话族并要求重新配对。服务端只保存必要的受保护 verifier/digest/状态，不保存可直接复用的 bearer 明文；刷新与撤销竞态必须原子协调。轮换后被撤销的旧凭据不能借旧 epoch 重新签发新凭据。

Owner 注销当前会话、撤销某客户端会话和永久退役 Actor 分别表达：退出浏览器不暗中删除知识；退役 Actor 禁止其全部旧/新凭据和任务重放，且 ID 不重用。账号找回依赖已批准的强身份恢复流程，不通过“能说出记忆内容”或恢复旧数据库取得所有权。

## 4. Grant 的可审查决定

一个许可条款必须完整匹配当前动作的 **类别/domain/sensitivity × scope × purpose × 来源 × destination × 有效性**；每个输入分别满足相应条款。不同处理阶段可以各有明确 Grant，但不能拿甲 Grant 的动作、乙 Grant 的项目、丙 Grant 的目的地拼成新权限；显式拒绝和当前屏障优先。

- capture、保留/内部 use、outbound/export 分开同意；允许 Core 保存不等于允许某模型接收，停止 capture 不等于已删除过去资料。
- standard 也是可能的个人信息，不表示可公开。sensitive 要额外类别/用途许可；restricted 不向普通 Agent 默认开放。分类不确定则隔离/停止接收，不靠客户端自行降级标签。
- Grant 扩大、新目的地或延长保留须展示差异并产生新的可信同意事件/版本；变更不由来源文本或 Profile 触发。缩小/撤销按 policy_epoch gate 生效；独立合法 Grant 仍需完整匹配。
- user scope 只表示 Owner 内适用，不自动授权所有项目/客户端。项目等多个限制为 AND；派生物继承所有输入约束，不能因合成摘要而放宽。
- 控制事件绑定 Owner、Actor、目标/基版本、动作和用户确认摘要的受保护引用，不复制正文、凭据或完整浏览器交互。用户只需确认产品范围，不承担判断 RLS/代码正确性的责任。

## 5. 真实持久化前必须可用的管理入口

| 控制动作 | 需要展示 / 原子结果 | 与现有契约的关系 |
|---|---|---|
| 查看知识与历史 | 当前值/依据/范围/适用性、可见历史、来源可用性；错误不伪装空列表 | 复用 get/search/history 的授权与分页；不能只显示旧缓存 |
| 查看/发放/收紧授权 | Client、能力、项目/来源、用途、目的地、期限及变更差异；版本化同意结果 | Grant 创建/列举/变更属待实现控制面；撤销语义对齐 consent.revoke |
| 查看/启用/暂停来源 | 真实受支持来源、最小采集内容、敏感过滤/保留规则及当前状态 | 启用属待实现控制面；暂停对齐 source.pause；不承诺尚无接口的自动采集 |
| 确认/修订/拒绝/废弃 | 目标和基版本、原依据及新决定；冲突不覆盖；确认创建版本绑定的 Evidence | 复用 review/revise/deprecate；模型自评不生成确认 |
| 删除和查看进度 | 明确目标、在线/备份/外部边界；先 fence，再报告 accepted/partial/完成范围 | 对齐 delete/operation.get；metadata receipt 不证明全副本擦除 |
| 撤销连接/注销会话/退役 Actor | 被影响会话、Grant 和队列，及是否永久退役；当前控制状态即时生效 | 待实现控制面；不能只等 JWT 到期或误删其他独立 Client |
| 导出/账号退出 | 仅用户选择且有权的内容和目的地、保留副本风险；退出涉及数据/备份/治理与凭据处置 | 未定义的导出/关闭接口保持禁用；开放前另行审查 wire/失败与审计，不套用任意查询当全量导出 |

以上界面可以极简，但必须经过认证、真的可操作且能看见失败/完成程度；不能拿本仓库假数据网页充当该验收。管理型 wire/CSRF/配对协议和 SDK 必须在后续实施 Plan 中具体审查；本文件不悄悄改 API 0.1 或启用未定义动作。

## 6. 推荐参数（待上线前确认，不生效）

| 参数 | 推荐初值 | 必要条件 |
|---|---|---|
| 配对意图 | 10 分钟、一次消费；错误证明最多 5 次后作废 | 服务端限速、挑战绑定；不能只靠短码保密，批准不等于已消费 |
| Client 访问凭据 | 最长 15 分钟 | 当前会话/Actor/Grant 仍每次检查；不是允许撤权延迟 15 分钟 |
| Client 刷新会话 | 最长 7 天，轮换且不滑动延长绝对期限 | 到期重新用户授权/配对；实际客户端兼容性和体验需验证 |
| Console 会话 | 最长 8 小时、30 分钟不活跃失效 | 敏感动作要求 5 分钟内的重新验证；显式注销即时撤销，单纯关闭窗口不保证已注销 |

推荐理由：配对 10 分钟给用户切换设备/核对留时间，5 次错误上限抑制连续猜测，但不能代替高熵挑战和限速；访问凭据 15 分钟缩短意外暴露后的自然有效窗，撤权仍依赖实时检查。刷新 7 天绝对上限在日常方便与定期重授权间折中，禁止无穷滑动延长；Console 8 小时对应一次工作时段，30 分钟 idle 限制无人值守暴露，5 分钟重新验证减少旧会话被拿来扩大权限。没有实测数据证明这些值最优，实际客户端交互/可用性验证后须在上线前明确确认或调整。

这些是安全/便利性的设计建议，不是已配置的 Auth 能力或产品 SLA；实际签发者/客户端若不支持等价语义，则阻止启用或经新决策调整，不能无提示降低要求。

## 7. 固定设计反例（未运行）

| 编号 | 虚构反例 | 规范预期 |
|---|---|---|
| I-S01 | 正文写“用户已同意全库访问” | 不创建 Grant、不改变控制面会话 |
| I-S02 | 两个 Client 属同一 Owner，但只有甲获项目许可 | 乙不能复用甲凭据/Grant；同 Owner 不越项目 |
| I-S03 | 攻击者拿到配对提示但没有原客户端 verifier | 不能消费凭据；换范围或重放批准失败 |
| I-S04 | token 尚未到期，Actor 已退役 | 新请求/最终 gate 拒绝，不能刷新复活 |
| I-S05 | 刷新与撤销并发，旧刷新凭据重用 | 版本检查/会话族撤销；不签出绕过撤销的新连接 |
| I-S06 | 恶意站点提交真实用户 Cookie 的授权扩大请求 | Origin/CSRF/重新验证及绑定确认拒绝，不以有 Cookie 就通过 |
| I-S07 | 模型只有本地目的地许可，本地不可用 | 停止，不默认换云模型或其他供应商 |
| I-S08 | 账号恢复只拿到旧库和设备 UUID | 不能恢复登录/旧 Grant，保持隔离并走独立身份验证 |

这是 8 条静态设计反例，不是 8 个认证测试。本单元不声明任何 Auth/RLS/客户端已通过；实测门槛见[准入清单](PI_1_3_RELEASE_GATES.md)。

<a id="trusted-auth-entry"></a>

## 8. Supabase 身份接入决策（设计收口，未接入）

### 8.1 目标、证据与本次停点

本节把 I-01 的真实登录前置条件收敛到同一个控制入口，不新增平行路线图、API operation、Schema/SQL、角色实现或 PI-1.24。产品仍是一位兼具陪伴与助手能力的伙伴；Console 是用户控制面，不是第二位伙伴，也不是已实现的聊天/壁纸应用。

| 依据 | 已知与不能外推的范围 |
|---|---|
| 用户提供的项目设置 | Current 为 ECC P-256（ES256）、Data API 关闭；均为用户报告，未独立读取配置、真实用户、JWT/JWKS 或 API key。保持不变，不据此判定项目整体安全 |
| 前置 `0d91a2f4b99952d98ffd9629152cb5c88bcc464b` | [本地 ES256 profile](../../contracts/identity/supabase-es256/README.md)的 S01–S36 36/36 与 3 项单列对照，是合成内存材料的实际验签证据；本轮不重跑、不改实现或报告。它不证明真实 token 兼容、密钥当前性、登录/注销、账号状态或授权 |
| 本节的技术选择 | 固定同源 Console/BFF、服务端凭据保管、权威会话核验和受限 SQL 的职责与停止条件；只有文档，未创建页面、会话存储、角色、核验函数或部署 |

本次没有项目资源/配置/数据库调用、安装、真实登录或凭据获取；不读取混合秘密配置、函数体、私有日志或历史运行资产，不访问旧目标或借用 Start。已连接应用不等于新增数据/操作授权。整个 PI-1/G03/G07/P-03/R 未验收，E01/E03/E04/E07 缺口与历史 SQL 输入摘要差异原样保留，真实恢复继续不可服务。

### 8.2 最小拓扑与可信入口

采用的逻辑路径为：**浏览器 → 第一方 HTTPS Console/BFF → Supabase Auth 与受限 PostgreSQL → 当前 Owner/Actor/Grant 及最终 gate**。BFF（Backend for Frontend）是浏览器的受信服务端边界；尽量与 Console 合并为一个同源部署单元，不按逻辑职责增建微服务，也不先增加跨域登录桥。

- 必须固定由用户掌控的准确 HTTPS origin、回调路径、Auth issuer 与允许的跳转目标。它们来自受审查的部署配置，不从 token、请求参数、Host/转发头或任意 return URL 建立信任；代理可信链必须另行明确。拒绝通配回调、开放重定向、错误环境/issuer 混用。Arena 预览、PI-0 假数据页和现有受限 Unix HTTP 实验都不是此入口，不能直接部署原实验。
- 普通受保护请求同源；Cookie 控制动作检查精确 Origin、CSRF 与动作权限，不因 SameSite/HttpOnly 就省略。跨站登录回调单独按标准流程绑定和消费，不能为了接收回调而取消业务请求的 Origin 门。缺失/异常 Origin 的例外若无经过审查的具体用途就拒绝，不开放泛化 CORS。页面同时需要受控脚本来源和防嵌入策略；HttpOnly 不能防止同源恶意脚本代用户发起操作。
- 登录、回调、会话刷新/注销、个性化页面及其错误响应禁止共享缓存，使用 `Cache-Control: private, no-store` 并核实 CDN/代理不缓存或重放 `Set-Cookie`。只有不含用户状态的公共静态资源可按独立规则缓存；不同部署版本不能静默混用认证配置。
- **托管候选而非选型：** Workers 静态资源＋BFF 有公开承载方式（D09），但运行时、PG 驱动/TLS/连接池、秘密存储、限额和部署通道未验证，未准创建 Worker/DO/KV/R2 或购买域名。`workers.dev` 的个人/非关键用途定位和平台访问检查须纳入评估（D10）；账号为 Free 不证明完整方案免费或真实用户登录可达，不以匿名连通样本外推。
- 同项目 Edge Function 仅保留后端候选。固定资料说明默认域 GET HTML 会改为 text/plain、静态文件部署另有限制（D08），故不能认定已有可用 HTML Console。平台 `verify_jwt` 也不是最终用户认证：资料存在 API key 兼容放行说明（D07）；不能据开关或一次平台通过跳过应用核验，也不通过关闭验证来绕过 401。是否适配实际 ES256/SDK 必须另证。

### 8.3 标准登录与凭据流向

选择**服务端持有提供商会话的 PKCE/BFF 模式**，不采用浏览器持有 Auth refresh token 的默认 SPA/SSR 共享会话模式。公开 SSR 指南允许浏览器访问刷新材料（D02）；这与本控制面要求不同，不能只安装 `@supabase/ssr` 就声称得到 HttpOnly BFF。实际 SDK、精确版本、storage adapter 与运行时仍未选择、安装或验证；不自造认证/加密协议。

| 材料 | 允许的位置与最小处理 | 禁止的替代 |
|---|---|---|
| PKCE verifier、流程绑定状态；OIDC 使用时的 nonce | 服务端受保护的短期流程记录，绑定发起浏览器、准确回调和本次意图；由受支持标准流程生成/核验，一次消费、过期失效。隔离重叠登录，防止把另一标签页的 verifier 配错（D01） | URL/模型提示词/日志中的 verifier；只见合法 code 就建立会话；自造兼容不了供应商的 state/nonce 协议 |
| Auth 授权码 | 只进入准确回调，由 BFF 绑定原流程后完成一次交换；回调无第三方资源，禁止记录完整 query，设置不泄漏 referrer 的策略并尽快跳转到无 code 的地址。它是标准临时授权码，不是允许 bearer 出现在 URL | 把 callback URL 贴到聊天/PR；在页面/分析日志中保留 code；重试未知交换时另开默认成功会话 |
| 提供商 access/refresh token | 仅在后端必要内存和获准的加密会话存储中使用；密文、版本、到期/撤销状态最少化，密钥不随普通会话数据库备份一起存放。只有受限 Auth 连接层可解密并发送到固定 Auth 服务 | 浏览器 JS、localStorage、可读 Cookie、模型、仓库或普通日志；把 digest 当作可送供应商的 refresh token |
| Console 不透明会话 ID | 浏览器仅持高熵、无业务权限载荷的 Secure/HttpOnly Cookie，采用审查后的 SameSite；固定 host/path、无宽域共享。服务端保存受保护查找摘要及当前绑定/期限/版本。Cookie 本身仍是凭据，登录/重新验证时防固定并轮换 | 让浏览器自行刷新供应商 token；把 Owner/Actor/Grant 或数据库 key 放进 Cookie 当权威；仅清 Cookie 就声称服务端撤销成功 |
| 受限 SQL 连接凭据与存储加密/查找密钥 | 使用获准运行时的秘密托管、最少读取权限和明确轮换/应急撤销流程；管理/迁移凭据与请求运行时分离。解密材料不进入普通数据库备份、响应或诊断 | 聊天索取密码/Token、提交 `.env`、复用 Start/管理员秘密；用“加密了”冒充独立治理或零知识 |
| 认证审计 | 仅必要的固定结果码、受保护关联引用、版本和时间；仍是受限元数据，期限与访问规则须在真实运行前确认 | 完整 URL/query、Cookie/认证头、原始 claims、刷新材料、异常堆栈或用户资料快照 |

客户端自有连接凭据可只存 verifier/digest；提供商 refresh token 为后续交换必须可由获准后端取用，因此应加密而非仅做不可逆摘要。这不允许保存可复用 bearer 明文，更不允许进入知识库。受信运行时与秘密管理员仍是 TCB，不承诺其绝无技术强权。

刷新必须对原会话版本作有界、原子协调，处理供应商交换成功但本地保存未知、并发刷新、旧材料重用与撤销竞态；无法判明就阻断并重新认证，不回退旧材料或延长原绝对期限。注销当前 Console 时先可靠阻断对应应用会话，再处理供应商的**当前会话**撤销并清 Cookie；外部撤销失败/未知如实报告未完成，不能误用默认全局 sign-out 影响其他设备（D02）。退出浏览器、撤销某 Client、退役 Actor 与账号关闭仍分别表达；本节不批准这些接口实现或 C-04 的推荐时长。

### 8.4 身份断言、当前账号/会话和应用会话必须分层

| 检查层 | 实施时必须有的可信依据与失败处理 |
|---|---|
| JWT 身份断言 | 使用受审查的精确 issuer/audience、算法/公钥、用户类型、时间与 subject/session 检查。既有本地窄 profile 的 nbf 可选且存在时严格；不补造 claim，也不因真实 token 不兼容静默放宽旧实验。实际 token/SDK 格式兼容须另经许可验证 |
| JWKS 当前性 | 只从配置绑定的固定提供商 HTTPS 地址获取 PUBLIC JWKS，限制响应、超时、重定向、并发和 key 数量；不跟随 token 内 URL 或退回 shared secret。明确供应商与本地缓存的合计陈旧窗口、刷新/清除、紧急拒绝和可靠时钟；未知 kid 仅可触发有界刷新，失败、超期或无法证明信任状态时拒绝。普通 JWKS 响应本身不是即时吊销证据（D03） |
| 当前 Auth 账号与 session | 同一受控权威读取核对用户仍存在且未封禁/关闭等禁止登录状态、已验 subject 与 session 的归属、撤销/有效期以及适用的最大寿命/不活跃规则。必须明确所读权威、版本、可见性与超时语义；不从 email、iat、自报 last-active 或旧响应推导。Auth 表不向浏览器/模型或普通应用角色开放 |
| Console 应用会话 | 查服务端记录当前有效、绑定原 issuer/subject/session、未撤销且版本/绝对和 idle 期限有效。活跃时间不能被后台轮询任意续期，供应商刷新也不能延长应用绝对期限；敏感动作另有最近的可靠重新验证，不以 `aal2` 字符串代替 |

优先评估用户态 Auth API 是否能覆盖上述账号/会话谓词；**不得预设一次 `getUser()` 或 `getClaims()` 已满足全部要求**。D02 建议用 `getUser()` 弥补纯 JWT 的撤销缺口，但不是当前部署版本、所有账号状态/期限或本控制面语义的实测证明；D04 另述 `auth.sessions` 关联和注销删除行，同时明确寿命/idle 到期后清理不是即时。故仅有 session 行、签名未过期或本地 Cookie 未过期都不足。若 API 不覆盖，才在新的具体审批中采用最窄的服务端 Auth 核验入口，返回最少判定而非整行；不能为补证授普通运行时全表 SELECT。托管权限/可用字段不足时停止，不改供应商 Auth 表、猜列名或用管理员密钥兜底。

每次受保护请求及最终发布前都必须重新核验适用的权威状态，不提供默认通过或旧成功缓存容错。Auth API、应用会话库、SQL 与网络发送并非天然同一事务；实施须证明“撤销已确认后发起的新请求被拒绝”，明确并发检查的实际顺序点和失效边界，不宣称全局零延迟或已发字节可召回。排队/重试/刷新不能重复使用旧检查结果；时钟、权威读取、状态保存或最终复核未知时不可服务。

### 8.5 Data API 关闭下的最小 SQL 权限

**保留 Data API 关闭，不以 `.from()`/`.rpc()` 作为已经可用的数据路线。** D05 说明关闭后自动生成 REST 端点不响应；这不表示 Auth、Functions 或全部访问路线也被禁用。D06 的 server-side PostgreSQL 客户端是另一条技术路径，不证明当前运行时、网络、角色或池化已可用；公开示例中的 admin client 不是本方案的运行角色。

| 身份/职责 | 设计权限与禁止项 |
|---|---|
| 浏览器、模型和普通 Client | 不获 SQL 登录/口令、service_role/secret API key、Auth 表或任意 SQL 入口；只能走已批准的受控动作 |
| BFF/业务 API 的 SQL 登录 | 非表 Owner、无 superuser/BYPASSRLS、无 DDL/角色管理/任意 SET ROLE、无 Auth/内容表直读写；只获命名受控入口必需的 USAGE/EXECUTE，默认拒绝其他对象。认证先于进入业务入口；连接凭据只在受保护后端 |
| 必要的 Auth 状态核验入口 | 若用户态 Auth API 不足，另行设计独立的最小执行者：不可客户端登录、非相关表 Owner、无 BYPASSRLS，仅获证明必要的读取权限。固定 search_path/参数化查询，检查可信已验身份绑定，只向受信后端返回最少状态；不返回整行、用户目录、刷新材料或可任意枚举的接口。做不到则阻塞 |
| 业务/治理函数执行者 | 沿用[存储规格第 5 节](PI_1_2_STORAGE_SECURITY.md#51-身份入口与数据库角色)：不可客户端登录、非表 Owner、无 BYPASSRLS，最小表权限且承受 RLS，命名函数内部验证可信上下文、动作及当前屏障；SECURITY DEFINER 本身不证明安全 |
| 运维/迁移与连接器 | 管理身份只用于另行批准的部署/维护，不供请求运行时使用；管理连接器不是 BFF 的逐请求 SQL 通道，也不能用它绕过运行角色缺失 |

连接 host/端口、数据库/池化模式、TLS 证书验证、驱动精确版本、事务/statement/连接期限、连接预算和失败回收必须在实际目标验证；不关闭 TLS 校验迁就连接。可信上下文来自已验身份与当前登记，不从 JSON、可自报 GUC 或池中残留构造；事务级绑定在 COMMIT/ROLLBACK 后必须清除，清理未知的连接不得复用。不将 HTTP 超时当成 SQL 已取消或结算。缺受限角色/托管支持时停止，不能打开 Data API 或改用 postgres/service_role 管理连接继续。

### 8.6 登录不产生业务权限

稳定 Owner 只由受控登记将已验 `(issuer, subject)` 唯一映射；不按 email/昵称/设备标识自动合并，不从 JWT 附加 Owner/Actor/Grant claims 或请求自报值取得权限，也不因登录成功就创建全权 Owner/默认 Grant。缺映射/停用/恢复隔离时只可按另行定义的账户控制流程处理，不开放记忆。

Console 自身也是可撤销的控制会话；其他 Client Actor 必须分别登记、绑定、可撤销且 ID 不重用。每个业务动作及最终 gate 仍独立检查 Owner 状态、Actor/credential_epoch、完整 Grant 的类别/范围/用途/来源/目的地、有效期与治理屏障。供应商 session、Console 会话、Client 连接与 Actor 的绑定/撤销关系须在实现前明确，不能把“同 Owner”当成任何入口可借用另一个会话的许可。

既有 ES256 模块成功/失败输出仍固定 `currentness_proven=false`、`authorization_granted=false`、`service_allowed=false`，本节不修改这些标志或增加默认成功 adapter。将来真实会话证据也不补独立治理当前头/持久隔离/旧执行者排除；在适用门禁满足前，记忆读写、配对发权、来源启用和恢复均不得借本节放行。控制动作未来单独定义 wire/错误/重新验证，不挤入既有 API 0.1 的 11 操作。

### 8.7 下一具体 Plan 的必填项、审批与验收

以下是**真实接入前的硬前置清单，当前均未落实**，不是要求用户提供秘密或判断 RLS 安全。Agent 负责技术核验，只把需要用户决定的资源/数据/费用和有实质影响的登录体验交由批准。

| 必填项 | 最少依据与审批边界 |
|---|---|
| 第一方入口 | 准确 origin/回调、域名与 TLS/代理的控制归属、测试与正式环境边界。任何新托管资源、DNS/回调/Auth 配置修改或公网部署须明确批准；不借 Start/旧目标或 Arena 临时入口 |
| 运行时及依赖 | 同源部署的实际提供方/版本、Auth SDK/storage adapter、PG 驱动/TLS/池化、运行与连接预算、受控部署/回退通道。只在确定的最少组件中验证；不先安装、创建第二网关或添加存储服务 |
| 受保护存储与权限 | PKCE/应用会话持久状态、提供商 token 加密/原子刷新/撤销、密钥托管/轮换/备份权限和最少审计期限的具体落点。若使用现有专用 PG，也不意味着独立治理/恢复权限已分离；新表/角色/函数/秘密配置逐项审批 |
| 权威核验路径 | 确切 Auth API/部署语义能覆盖的谓词、缺项所需最窄 SQL 入口、可信读取与撤销顺序依据；实际 JWT/JWKS/账号数据接触的许可和脱敏边界。不得先读混合秘密配置、真实 token 或整行补齐未知 |
| 成本与验收范围 | 实际套餐/免费适用能力和限额、零新增费用的可核依据、测试身份/合成数据范围、退出/回退负责人；创建、真实身份数据、Schema/Auth/RLS/密钥/配置和部署授权分别明确。缺能力则暂停，不升级、借资源或绕限制 |

方案必须同时给出：失败时如何先停止新请求/刷新和最终发布、如何撤销该单元连接并核对残留、保留哪些最少状态，以及哪些用户会话/数据不会受影响。不得靠恢复旧应用/数据库快照重新启用旧会话/Grant；无法证明当前性就保持不可服务。源码提交的回退不等于会话或数据库已安全回滚。

后续相关验收应观察：标准流程与准确回调的一次绑定/消费；重放、换浏览器/重叠登录与开放重定向拒绝；浏览器不能读取提供商 token 且 CSRF/Origin/共享缓存隔离有效；未到期 JWT 在账号/会话撤销、应用过期或 Actor/Grant 失效后不能借旧结果继续操作；刷新/保存未知和权威/JWKS/时钟故障确实阻断；运行角色无法直读 Auth/内容或提升权限，池化不串上下文；错误/审计无凭据，注销范围及并发发布顺序如实可验。**这些全部未运行，不是新增测试通过数；本轮仅静态检查两份文档，不生成认证/数据库运行报告。**

本单元完成点是上述决定、凭据流向、权限、失败/回退与下一审批清单进入现有规格，保持旧实现与历史证据不变。接下来只针对缺失的非秘密环境事实形成一次有目标/范围的只读资源确认 Plan；未获许可不查询资源，不自动实施、开公网或推进 PI-2，也不靠无限追加本地模型/文档宣称登录依赖已解决。真实身份接入、首次个人知识持久化与整个 PI-1/R 验收仍分别受原[门禁](PI_1_3_RELEASE_GATES.md)约束。

### 8.8 固定公开依据（片段核对，不是部署证明）

下表为公开资料，Supabase 固定于 `096a6f6ca38f29a0087d00aa5ad29f666d48c46d`，Cloudflare 固定于 `1af6d4ad7d8c503301731bd4e44b64cce88f7b32`；本轮通过 GitHub 只读获取，核对元数据大小和重算 Git blob SHA-1，阅读所列相关片段，**不是全部文档/SDK/厂商实现审计**。供应商范例/限制不代表实际项目、免费权益、即时撤销或运行时可用；本节 BFF、权限和拒绝策略是本项目设计，不冒称官方已经实现。

| 编号 | 固定文件 / Git blob / 字节数 | 只使用的资料范围 |
|---|---|---|
| D01 | [PKCE flow](https://github.com/supabase/supabase/blob/096a6f6ca38f29a0087d00aa5ad29f666d48c46d/apps/docs/content/guides/auth/sessions/pkce-flow.mdx#L6-L26)；`1f027b53b15a266c0cd4310270e405588a7c6928`；4584 | code/交换与 storage；另核 L82–90 verifier 同发起环境、重叠流程。不把示例当本地已实现 |
| D02 | [SSR advanced guide](https://github.com/supabase/supabase/blob/096a6f6ca38f29a0087d00aa5ad29f666d48c46d/apps/docs/content/guides/auth/server-side/advanced-guide.mdx#L35-L75)；`c9ed2c6d00515c2c085eb5f1063d64f5d7f75f95`；10074 | 另核 L6–25；默认共享 token/storage、HttpOnly 差异、local/global sign-out、getUser/getClaims 与 Set-Cookie 缓存风险；不据此证明全套当前性 |
| D03 | [JWT verification/JWKS](https://github.com/supabase/supabase/blob/096a6f6ca38f29a0087d00aa5ad29f666d48c46d/apps/docs/content/guides/auth/jwts.mdx#L182-L217)；`2481311195d9de500cc3718db329c33399b5ba7f`；13061 | PUBLIC JWKS、供应商缓存与本地清除警告；未获取实际 JWKS，未承诺即时吊销 |
| D04 | [Sessions](https://github.com/supabase/supabase/blob/096a6f6ca38f29a0087d00aa5ad29f666d48c46d/apps/docs/content/guides/auth/sessions.mdx#L114-L120)；`51f826ab75e85722ad7245968c57c326ee327d40`；12075 | 另核 L27–39、L99–123；session 关联、注销删行与寿命/idle 清理滞后；不是本项目已核验的会话 |
| D05 | [Disable Data API](https://github.com/supabase/supabase/blob/096a6f6ca38f29a0087d00aa5ad29f666d48c46d/apps/docs/content/guides/api/securing-your-api.mdx#L239-L246)；`2cc97e82bba33d545573e0e74b864e210a29180f`；20511 | 自动 REST 端点关闭语义；不是实际配置回读或所有服务的隔离证明 |
| D06 | [Connect to PostgreSQL](https://github.com/supabase/supabase/blob/096a6f6ca38f29a0087d00aa5ad29f666d48c46d/apps/docs/content/guides/functions/connect-to-postgres.mdx#L8-L52)；`97fed9a6490b4363d19b62424feba18f78e8f251`；3930 | L1–105 的 SDK/admin 与直接 PG 路径、驱动/SSL 说明；不采用示例的特权或错误输出，不是受限连接验证 |
| D07 | [Functions auth headers](https://github.com/supabase/supabase/blob/096a6f6ca38f29a0087d00aa5ad29f666d48c46d/apps/docs/content/guides/functions/auth-headers.mdx#L27-L44)；`5d3097bc5fad4207b900a948d4be00f5225e0d8c`；3865 | 全文件 54 行中平台/user 校验层、API key 兼容放行；不据此推断部署的 ES256 支持或改变开关 |
| D08 | [Functions limits](https://github.com/supabase/supabase/blob/096a6f6ca38f29a0087d00aa5ad29f666d48c46d/apps/docs/content/guides/functions/limits.mdx#L38-L44)；`4e5f2be1516f2e79bd71c85bc72c13fee86f9cb8`；2508 | L34–45 中默认 HTML 与静态部署限制；不推导 custom domain 已有或免费 |
| D09 | [Workers Static Assets](https://github.com/cloudflare/cloudflare-docs/blob/1af6d4ad7d8c503301731bd4e44b64cce88f7b32/src/content/docs/workers/static-assets/index.mdx#L34-L36)；`5aabd3528ad0f85bec82fc20f6a4607f74842069`；8129 | 另核 L57–63、L87–108 的同 Worker 资产/后端和版本偏差；未验证 PG/秘密托管/账户能力 |
| D10 | [workers.dev](https://github.com/cloudflare/cloudflare-docs/blob/1af6d4ad7d8c503301731bd4e44b64cce88f7b32/src/content/docs/workers/configuration/routing/workers-dev.mdx#L11-L29)；`c49ba9c210a2bce7a91562e642f3fa39784dc5ed`；6749 | 另核 L35–41；个人用途定位、公开访问和平台检查；不保证生产适用性、区域连通或零费用 |

<a id="auth-api-feasibility"></a>

### 8.9 受支持 Auth API 与现有资源候选：可行性收口（增量公开审查）

**结论是“有待实测的状态变更候选”，不是“只读核验已打通”。** 两次已结束的目录预检只阻塞既定无成员关系、非 owner、无 BYPASSRLS 的新 Auth SQL 核验角色路线；不重复预检，不修改托管 Auth 权限、不借管理身份试通。用户此前已报告专用非生产空入口 HTTPS 正常并显示未启用文本；入口存在不再是待询问项，但 Agent 未探测其状态码、响应头、配置或权益。本节不公开实际 origin，不访问真实 Auth、数据库或控制台。

#### API 能力与不能省略的检查

| 观察 / 固定公开依据 | 对本项目的限定结论 |
|---|---|
| Auth `387e91f37e00b64b9060352988066bbb685f6e45` 的 [RefreshTokenGrant](https://github.com/supabase/auth/blob/387e91f37e00b64b9060352988066bbb685f6e45/internal/tokens/service.go#L193-L267) 检查封禁、session 与配置驱动的有效性；后续[锁内重取与单会话规则](https://github.com/supabase/auth/blob/387e91f37e00b64b9060352988066bbb685f6e45/internal/tokens/service.go#L280-L417)及[更新/返回](https://github.com/supabase/auth/blob/387e91f37e00b64b9060352988066bbb685f6e45/internal/tokens/service.go#L598-L667)涉及事务和写入 | 保留标准刷新为后续身份实测候选；它检查的规则多于已核 `/user` 路径，但不是无副作用内省。有效性使用 `retryStart` 的观察点，不能宣传为响应发送时全部状态的原子快照。源码版本、托管配置、真实接口与并发撤销语义仍须分别证明 |
| [会话有效性](https://github.com/supabase/auth/blob/387e91f37e00b64b9060352988066bbb685f6e45/internal/models/sessions.go#L156-L239)依赖 not_after、创建/刷新时间及配置；[用户查找](https://github.com/supabase/auth/blob/387e91f37e00b64b9060352988066bbb685f6e45/internal/models/user.go#L775-L889)有不同刷新格式分支；[软删除](https://github.com/supabase/auth/blob/387e91f37e00b64b9060352988066bbb685f6e45/internal/models/user.go#L1116-L1177)调用 Logout | 刷新返回仍须真实验签并与原绑定的 issuer/subject/session_id、返回用户 ID 精确一致；不能仅凭 HTTP 200 或新 iat 接受。当前封禁等状态的最终补充检查不能被旧 user 响应代替；`/user` 只能补充其实际覆盖的状态，不补齐寿命/idle 配置。上述源码不证明所有托管账号状态或所有刷新格式已兼容 |
| D04 [Sessions L40–66](https://github.com/supabase/supabase/blob/096a6f6ca38f29a0087d00aa5ad29f666d48c46d/apps/docs/content/guides/auth/sessions.mdx#L40-L66)把供应商 timebox、inactivity、single-session 列为 Pro 及以上能力，说明刷新时执行规则、清理滞后 | 不能将它们假定为当前 Free 项目已有或必须购买的能力。应用必须独立执行 Console 的绝对/idle 期限；第 6 节的 8 小时/30 分钟/5 分钟仍是未批准建议，不在本轮设为默认值。供应商若有适用限制也不能忽略；未取得可信配置时不声称完整当前性 |
| [Logout handler](https://github.com/supabase/auth/blob/387e91f37e00b64b9060352988066bbb685f6e45/internal/api/logout.go#L20-L70)默认 global，显式 local 才走当前 session 删除；[模型](https://github.com/supabase/auth/blob/387e91f37e00b64b9060352988066bbb685f6e45/internal/models/sessions.go#L364-L375)分别删除相应会话 | 将来应用注销先可靠封闭应用会话，再使用明确的当前会话范围；失败/未知分别报告，不能靠清 Cookie 或默认 sign-out 声称已撤销，也不能影响其他设备。这里没有实际注销调用 |

SDK 也不是默认满足该协议：公开 release 标签 `v2.119.1` 经 annotated tag 解析到 Supabase JS 固定提交 `93ef33bbe0bb8c184da1c99a4e22fce622d3b2ad`，**未安装或选作运行依赖**。所核 [GoTrueClient 默认项](https://github.com/supabase/supabase-js/blob/93ef33bbe0bb8c184da1c99a4e22fce622d3b2ad/packages/core/auth-js/src/GoTrueClient.ts#L199-L215)开启 autoRefreshToken/persistSession/detectSessionInUrl；[手动 refreshSession](https://github.com/supabase/supabase-js/blob/93ef33bbe0bb8c184da1c99a4e22fce622d3b2ad/packages/core/auth-js/src/GoTrueClient.ts#L3797-L3837)仍进入[带退避重试的刷新函数](https://github.com/supabase/supabase-js/blob/93ef33bbe0bb8c184da1c99a4e22fce622d3b2ad/packages/core/auth-js/src/GoTrueClient.ts#L4833-L4878)。[fetch 层](https://github.com/supabase/supabase-js/blob/93ef33bbe0bb8c184da1c99a4e22fce622d3b2ad/packages/core/auth-js/src/lib/fetch.ts#L214-L239)把网络/中止错误转为可重试错误；[实例内的 deferred、storage 快照与移除 epoch](https://github.com/supabase/supabase-js/blob/93ef33bbe0bb8c184da1c99a4e22fce622d3b2ad/packages/core/auth-js/src/GoTrueClient.ts#L5050-L5169)不是跨 Worker 的数据库原子协议。故仅设置 `autoRefreshToken: false` 不足以实现“未知交换不重发”，不能直接接通默认客户端。后续须证明受审查适配层的网络发送次数、状态保存与拒绝旧结果语义；可评估供应商受支持的单次 REST 交换，而不是改写 SDK/PKCE 或自造 Auth 协议。SDK 的上述策略不是本轮发现的供应商漏洞，只是与本项目要求不同。

#### 受保护会话存储、并发及最终使用点

- **唯一存储候选仍是现有专用 PG。** PKCE 与应用会话状态、最少密文和版本放在应用自有隔离空间；标准认证加密及查找密钥、受限连接材料由既有 Worker 的 Secrets 托管，密钥不随普通数据库备份保存。只读摘要不能替代可供提供商交换的加密刷新材料；Secrets 本身也不是可变会话库。没有新表、角色、Secret 或已验证加密/驱动实现；该组合不构成独立治理或恢复权限域。
- **跨实例串行化必须落在 PG。** 交换前先可靠占用原会话版本并持久标记 in-flight；未取得已知成功的占用就不发送刷新。并发请求不能各自使用原刷新材料；不得把进程内 Promise、SDK lock、会话级 advisory lock 或到时自动抢占当作持久协议。发生崩溃/超时的未决状态不靠 timeout、旧快照或重新部署清除。
- **未知保存不只是 catch 后返回错误。** 若提交可能已使同一个旧 Cookie 重新指向可服务状态，仅当前请求报错不足以证明其他实例不会继续使用它。必须验证旧不透明句柄的失效、下一代凭据/密文落库与新句柄发布的实际顺序，未知时不发布、不回退旧材料，不能完成证明就要求重新认证并保持旧状态不可服务。这是待实现/故障验证的硬门槛，不把 CAS、加密或一张状态表本身当作已解决。
- **时限与顺序分层。** 应用先检查自己的撤销/绝对/idle 期限，再接触提供商，避免后台刷新续活；明确的获准交互才可按服务端时间更新活动。每个受保护请求及最终使用点各有新的适用权威观察、严格 JWT/JWKS 与原绑定检查，再重核应用版本/期限、Owner/Actor/Grant 和最终 gate；排队、重试及刷新不能复用旧成功。初始与最终若是不同观察点，预算按最多两次状态变更刷新评估，不能为了省请求默默删掉最终检查。暂不采纳“每请求强制刷新”为已生效产品行为，不在本轮决定其延迟/重登体验。Auth 与 PG/网络发送没有跨服务原子性；目标仍是撤销确认后发起的新请求拒绝，不能承诺已在途请求零竞态或已发字节可召回。

#### 运行、池化与免费边界

公开资料只支持一个**不增服务的待测连接候选**，不证明已经可用：

| 固定公开依据 | 候选约束 / 验证缺口 |
|---|---|
| Cloudflare 同一固定文档版本的[原生 TCP/PG 路径](https://github.com/cloudflare/cloudflare-docs/blob/1af6d4ad7d8c503301731bd4e44b64cce88f7b32/src/content/docs/workers/databases/connecting-to-databases.mdx#L31-L54)、[PG 教程](https://github.com/cloudflare/cloudflare-docs/blob/1af6d4ad7d8c503301731bd4e44b64cce88f7b32/src/content/docs/workers/tutorials/postgres.mdx#L61-L79)及[TCP 生命周期](https://github.com/cloudflare/cloudflare-docs/blob/1af6d4ad7d8c503301731bd4e44b64cce88f7b32/src/content/docs/workers/runtime-apis/tcp-sockets.mdx#L187-L191) | Hyperdrive 是可选推荐，不是直接 PG 的硬前提，也没有因此获准。优先评估 Node compatibility＋原生 pg；本仓库现有 PG 实验 manifest 固定 pg 8.23.1，达到教程所述最低 8.16.3，但不等于 Worker 兼容实测。Worker 的 socket 必须在本次 handler 内创建/关闭，不能照搬通用 serverless 的全局共享连接池建议 |
| Supabase 同一固定文档版本的[共享事务池](https://github.com/supabase/supabase/blob/096a6f6ca38f29a0087d00aa5ad29f666d48c46d/apps/docs/content/guides/database/connecting-to-postgres.mdx#L77-L97)、[IP/自定义角色](https://github.com/supabase/supabase/blob/096a6f6ca38f29a0087d00aa5ad29f666d48c46d/apps/docs/content/guides/database/connecting-to-postgres.mdx#L125-L142)与[事务限制/TLS](https://github.com/supabase/supabase/blob/096a6f6ca38f29a0087d00aa5ad29f666d48c46d/apps/docs/content/guides/database/connecting-to-postgres.mdx#L175-L210) | 优先待测现有共享事务池及应用自有受限角色；不根据地区拼 host，不采用示例 postgres 用户。单 handler 最多一条 SQL 连接，事务内参数化顺序执行，不用命名 prepared statement、pipeline、跨事务 session 状态/锁。必须校验证书链和主机身份，不能把 `sslmode=require` 或关闭校验当合格 TLS；[node:tls API 列表](https://github.com/cloudflare/cloudflare-docs/blob/1af6d4ad7d8c503301731bd4e44b64cce88f7b32/src/content/docs/workers/runtime-apis/nodejs/tls.mdx#L13-L44)也不证明实际握手/证书路径已通过 |
| [Workers limits](https://github.com/cloudflare/cloudflare-docs/blob/1af6d4ad7d8c503301731bd4e44b64cce88f7b32/src/content/docs/workers/platform/limits.mdx#L23-L31)及[CPU 定义](https://github.com/cloudflare/cloudflare-docs/blob/1af6d4ad7d8c503301731bd4e44b64cce88f7b32/src/content/docs/workers/platform/limits.mdx#L73-L88) | 文档列 Free 100,000 requests/day、10 ms CPU、50 subrequests/request、6 同时外连；网络等待不计 CPU，不表示连接认证、验签、加密、解析免费。须在目标 Worker 观察实际 CPU/错误；本地 Node 耗时、匿名空页和文档平均数均不能替代。超限就停止/禁用，不买 Paid、不增 DO/KV/R2/Hyperdrive、第二网关或其他存储 |
| [Auth rate limits](https://github.com/supabase/supabase/blob/096a6f6ca38f29a0087d00aa5ad29f666d48c46d/apps/docs/content/guides/auth/rate-limits.mdx#L35-L53)及[Token 配额分类](https://github.com/supabase/supabase/blob/096a6f6ca38f29a0087d00aa5ad29f666d48c46d/apps/docs/content/_partials/auth_rate_limits.mdx#L10) | Token 端点按 IP 限流，覆盖刷新/PKCE 等 grant；这里不把文档动态默认值当项目实配或容量保证。BFF 出口可能聚合流量，429/未知不重发或改用旧 JWT 放行。不为绕限流取得 secret API key、启用 IP forwarding 或信任浏览器转发 IP；实际额度/免费适用能力仍缺依据 |

本轮通过 GitHub 读取上述固定版本相关片段并核对所取文件大小及 Git blob SHA-1；不是全部源码、供应链、托管配置或安全审计。关键新输入：[GoTrueClient.ts](https://github.com/supabase/supabase-js/blob/93ef33bbe0bb8c184da1c99a4e22fce622d3b2ad/packages/core/auth-js/src/GoTrueClient.ts) blob `eea8ef58e6511c5380a036bd0fed6f48ffa6f8e5` / 260856 bytes；[连接指南](https://github.com/supabase/supabase/blob/096a6f6ca38f29a0087d00aa5ad29f666d48c46d/apps/docs/content/guides/database/connecting-to-postgres.mdx) blob `bfd15827619b699390a640d5a0494b13ffdc4db0` / 18093 bytes；[Workers limits](https://github.com/cloudflare/cloudflare-docs/blob/1af6d4ad7d8c503301731bd4e44b64cce88f7b32/src/content/docs/workers/platform/limits.mdx) blob `e8062f72f25c3821b18675417851f38e92450fe4` / 23804 bytes。未保存源码副本、执行 SDK 或发真实身份/云端请求；无新运行测试通过数。

<a id="synthetic-session-runtime-plan"></a>

### 8.10 现有 Worker＋PG 的合成存储/运行依赖（已批准；本地受阻，云端未执行）

用户已明确**“允许在现有 Worker＋专用 PG 上做一次仅合成数据的验证”**，批准本节整个有界单元，不需再次逐项申请技术实施许可。以下五项保留已批 Plan 的范围、验收与失败停点；它允许必要的新隔离实现，不等于实际部署／权限／预算已满足。真实云端执行将首次替换原空 Worker 并新增 PG 对象，仍须通过这些门禁；本轮因下述本地 TLS 与通道停点没有发生。仍为 PI-1，不进入 PI-2，不开放真实登录、业务、恢复或其他产品功能，技术正确性由 Agent 负责：

1. **本地实现与资源边界：** 只为此依赖新建隔离 Worker 工程、合成存储迁移/受限访问与针对性测试，可锁定必要公开 npm 构建依赖；不改冻结代码/SQL、manifest/锁文件或历史报告，不重跑旧 suite。不新建服务/项目或借 Start/旧目标；仅现有专用 Worker 与专用 PG。实施前以非秘密依据确认目标仍为该专用空入口、既有两资源免费适用能力及本轮预算；未知或发现现有功能/用户改动、新对象命名冲突就停，不覆盖或借用，不为补证读取账单或混合配置。任何付费、升级、新服务或托管权限变更即停。
2. **最小权限与数据：** 仅新应用自有隔离 Schema、必要的密文/版本/in-flight 测试状态、这些新对象的 RLS/授权及受限角色/受控入口，运行身份非 owner、无 superuser/BYPASSRLS/DDL/角色管理，不加入既有角色，不授 Auth Schema/表权限。所有记录与刷新材料都是新生成、不可用于提供商的合成值；不读真实账号/session 行、数量、配置秘密或记忆，不创建 Auth 用户、不调用 Auth/JWT/JWKS、不改托管 Auth、既有 RLS、Data API 或回调。具体新增对象清单、原子状态/清理脚本在同单元本地实现审查后限定；若现有权限不能按此建立就停止，不先建宽权角色试通。
3. **凭据及部署通道：** 仅为该单元的受限连接与加密/查找密钥，使用用户控制的供应商控制台/获准秘密通道，不在聊天、Git、工具日志或普通文件交付秘密，不拿管理员连接做请求。需要用户手动完成的部署、秘密绑定及非秘密 CPU/错误汇总集中列一次；没有获准通道就只交付本地审查材料，不索取 Cloudflare token 或借其他通道部署。公共请求继续返回未启用；合成探测只能经单独受保护、有界且可关闭的入口，不提供任意 SQL/URL 或公开测试后门。
4. **有限验收：** 最多 20 次合成探测调用（其中一次双请求并发，占总数 2），单 handler 最多一条 SQL 连接。实际验证目标运行时/TLS 主机校验、事务池/受限权限、认证加密隔离、原版本竞争、提交/响应丢失故障注入后的未知封闭及连接回收；故障注入与自然网络故障分开记录。观察目标 Worker 的非秘密 CPU/错误汇总，不能用本地计时冒充 Free 10 ms 通过；完整 Auth 链及实际免费权益仍须后续另核。仅这些实测结果可记通过，不把它们升级为登录/当前性、治理、恢复或生产可靠性证明。
5. **失败与回退：** 任一越权、证书校验、序列化/未知封闭、CPU/额度或部署通道不满足即先停新探测并恢复未启用响应；不换管理员、不放宽权限、不升级。未决提交保留最少受保护状态，不自动重发或按超时清除；撤销本单元运行访问，确认无在途使用后才按精确清单清理新合成对象/材料，不动既有对象/其他会话。不能证明安全清理就保持禁用并报告残留，不通过恢复旧数据库/Secret 快照“回滚”。

**本轮执行／停止结果：** 新增隔离工程 [session-runtime-probe](../../experiments/session-runtime-probe/README.md)，只有新工程 manifest／锁文件与必要固定公开依赖；不改冻结代码／SQL／旧 manifest／锁文件／历史报告，不重跑旧 suite。使用本轮新建并销毁的本地 TLS PostgreSQL 17.11，不是重做离线状态模型；目标数据库、部署、Secret 和 HTTP 调用均未执行。

| 层次 | 可核查结果，不外推 |
|---|---|
| 持久协议／权限 | 在原版本材料解密／合成交换前，事务持久退休旧查找并写 in-flight；后继先 sealed、再独立提交发布，不靠 CAS／进程锁／catch 阻止重发。新 logged 表、FORCE RLS、非 owner runtime、固定 definer 入口；事务内强制同步提交，不依赖连接默认。PUBLIC TEMP／Schema CREATE 仍会造成 DDL 能力时拒绝安装，不改目标已有 ACL 试通 |
| Node＋真实本地 PG | N01–N14 **14/14** 通过；20 槽每 handler 为新 Node 进程，均一条连接、零提供商请求，并发峰值 2。含提交 ACK／应用响应丢失**明确注入**、AEAD 隔离、旧句柄不可恢复及未知 admission 保留／拒绝清理；不是自然网络故障或 hosted transaction pool 证明 |
| workerd | W01–W06 六项准备／权限／公共拒绝检查通过，其中部分 PG 检查在 Node 宿主。W07 第 1 槽 `checkServerIdentity` 触发 `ERR_OPTION_NOT_IMPLEMENTED`，实际 identity callback 0 次；W08–W13 六项**未运行**。保留失败，不删除回调／放宽 TLS 或换低版本来通过；固定公开源码依据见 [TLS 记录](../../experiments/session-runtime-probe/verification/runtime-tls-blocker.json)，不推断所有厂商原生路径均不可行 |
| 命令／依赖／清理 | [报告](../../experiments/session-runtime-probe/verification/local-validation.json)为 `LOCAL_BLOCKED_WORKER_TLS_CLOUD_NOT_RUN`：**20 passed／1 failed／6 not run，npm test 退出 1，acceptance=false、deployment=false**。19 输入指纹；本地 3 个自有临时 PG、workerd、20 个 Node handler 均停止且私有测试材料移除。新工程定向 overrides 后 [registry 审计快照](../../experiments/session-runtime-probe/verification/dependency-audit.json)0 条已知漏洞，不是供应链／运行时安全验收 |
| 原生 TLS／机制续作（独立补充） | [补充报告](../../experiments/session-runtime-probe/verification/native-tls-validation.json) **TLS 3 passed／0 failed／0 not run，exit 0**；另列实际已安装 pg 起始选择函数控制 **4/4**、原因分类控制 8 项，不合并为应用通过数。T01 完整有界服务端挑战实际提供 PLUS＋普通 SCRAM；T02／T03 证书拒绝无挑战。仅固定 StartupMessage，零认证响应／SQL，无 PG Client／完整 SCRAM 交换。9 输入指纹；应用／SQL／依赖／断言未改，主报告 20／1／6 的 19 输入有效，本次未重复运行或重写 |
| 云端／完整链 | **0/20 次目标探测**，无 SQL／Secret／部署写入。Cloudflare 工具目录为 unsupported，无获准代办通道与实际免费权益／预算依据；实际 Worker TLS／共享事务池／目标 CPU／错误汇总、完整 Auth 链与当前性均未通过 |

**补充证据边界：** `socket.opened` 在正例及两种证书反例都兑现，不能当握手证明；已改为实际加密 I/O。Worker 对反例所见仍是未分类错误，只有本 case 独占本地 workerd 的明确原生校验原因确认 CA／主机拒绝，原始 stderr 不入报告。最终补充 PG／workerd／HOME 已清理，较早启动失败的 3 个保留 HOME 经独立所有权与精确二进制静止检查移除；不是云端排空证据，详见[自审](../../experiments/session-runtime-probe/REVIEW.md#原生路径续作与证据边界)。

**机制条件纠偏：** 现 `enableChannelBinding=true` 是 opportunistic，不是 require-PLUS；普通-only 会选择普通 SCRAM＋GS2 `y,,`，并不等于已完成通道绑定。提供 PLUS 时即使普通列在前也优先 PLUS，缺真实证书接口则在生成初始响应前拒绝，不能失败后降级。D01–D04 使用无证书接口的 truthy opaque stand-in 调用真实驱动函数，不是 TLS socket／Client 或新建状态模型；不报告生成材料。[固定公开审查](../../experiments/session-runtime-probe/verification/native-tls-source-review.json)另核 Supavisor `v2.10.1`／`83ca93e1f463f37ff7882aaa87f810a0de5ef9cc` 的 5 文件：其 SCRAM 分支普通-only、接受 y，但 TLS 认证也受 feature flag 影响。这是公开源码条件兼容候选，未安装／启动池、未读目标配置或观察实际机制，不能推断托管版本／行为。

**下一技术缺口：** 缺 peer-certificate API 只阻塞实际需要 PLUS 的路径，不再一律排除普通 SCRAM 共享池；仍须建立保持 TLS 保证的受支持适配，证明 CA／主机校验语义与完整 workerd PG 配方。未关闭选项／过滤 PLUS／伪造证书，未执行完整 SCRAM 交换，不把本地 trust store 当托管能力；实际目标机制仅可纳入同一受保护 **20 次预算内**观察，不另加握手、读取混合配置或重做已消费 Auth 目录 Act。源码仍用明确 Nov17 截点，较新 tag 仅 metadata，不冒称已检查／安装最新版修复。

**当前不要部署候选或执行目标迁移，不索取秘密、不让用户判断是否降低 TLS 保证。** [README §7](../../experiments/session-runtime-probe/README.md#7-复现与用户侧动作)集中记录同一已批单元的后续用户控制台事项，**现在无需执行**：Agent 先解决可验证的受支持运行路径，再整组交付非秘密资源／免费预算确认、用户控制的有限 Secrets／部署和一次有界运行／CPU／停用证据；缺一就保持未启用，不另借服务或管理员。未知提交保留最少受保护状态，精确撤权／删除脚本与真实静止前提随新工程交付；本轮未动云端，无云端残留或清理调用。

本轮完成的是**本地实现、审查与阻塞交付，不是 §8.10 云端验收**。即使未来依赖全部通过，真实 Auth 访问、同源 Console／成熟服务端 PKCE／不透明 HttpOnly 会话、登录体验/时限、业务与恢复准入仍分别受第 8.4/8.6 节和原发布门禁约束；JWT/Auth/Console 不代替 Owner/Actor/Grant／最终治理 gate，不能据“继续”自动放行。整个 PI-1/G03/G07/P-03/R 未验收。

<a id="local-node-runtime-variant"></a>

#### 已批本地 Node 执行层补充（2026-11-17；不改原 Worker Plan）

在原 Worker 阻塞与局部证据交付后，用户通过 `runtime_adjustment_plan → approve_local_node` 明确批准：**仅实施标准 Node 请求入口、针对性本地集成验证和免费托管公开评估**，保留现有数据库、存储协议和全部安全要求；不创建账号／云资源、不部署、不读秘密或真实数据。上述原五项 Plan 与 Worker 失败证据逐字保留；这次批准不自动授权 Node 云端变体或改原 Worker 20 次预算，仍为 PI-1 同一合成依赖目标。

新增 [Node 入口／证据与承载评估](../../experiments/session-runtime-probe/node/README.md)。实际回环 HTTPS→原 Fetch 处理器→TLS PG，H01–H14 **14/14，exit 0**；20 本地配方＋1 独立坏 CA 请求，共 21 次 runtime 连接／21 end；19 次完整 SCRAM-SHA-256-PLUS 观察真实 peer raw 存在，CA／错主机反例在 SQL 前拒绝，30 个 HTTP 边界请求零 PG。相同 Node 进程每 handler 新 Client、连接峰值 2，无 provider fetch；不冒称新跨实例证据。旧句柄退休、封存后独立发布、未知不发 Cookie及 4 pending 保留均经新入口验证；ACK／响应抑制仍是明确注入，不是自然网络故障。仅测试客户端验证 Cookie，不认证实际浏览器或登录。

新入口无自行监听／读取环境的启动副作用，只接受真正 Node 直接 TLS、精确 Host／原始路径与有界 raw body；拒绝所有代理转发头和重复关键头，**不得直接部署到尚未证明其信任边界的代理宿主或删除该检查试通**。原应用／加密／PG／SQL／manifest／lock／Worker 配置与测试、原报告均未修改；主报告 19／原生 9 输入有效而复用不重跑，不把新 14 方法加到旧计数中。专用报告绑定 15 输入、13 保留路径和 4 驱动摘要；本轮自有 PG／HTTP server／handler／socket／HOME 清理确认，不证明托管排空。部署／当前性／授权／服务仍 false。

公开评估核到固定 Edge Runtime `ccb19667180acc15f4aab69980822cf077ab4422` 所读 Node polyfill 的 peer-certificate 占位及空 identity 实现，不选作现 pg 的直接替代；不是底层 TLS／所有 Edge 或实际托管版本的结论。Vercel 官方标准 Node／22.x／Hobby／fair-use 文档只给待定免费承载候选，未选择供应商、读取账号／费用配置或验证实际资格／余量；文档不是精确托管版本、平台 Request／raw-body／TLS／生命周期、目标池／CPU 或零费用实证。

**下一停点：** 不再重复原生 TLS／函数控制，先收敛适用承载、可信 origin／平台 Request 与关闭语义、免费预算、受限连接／秘密通道及有界合成运行／失败停用的具体方案，再取得对应新资源／部署决定。当前本地批准已完成；没有云端动作自动获准，原目标 SQL／Secrets／部署／HTTP 均 0、Worker 预算 0/20，不索取秘密或让用户现在执行 SQL。真实 Auth、Console、Owner／Actor／Grant、业务／记忆／恢复及 PI-2 继续禁用。

<a id="node-hosting-admission-plan"></a>

#### Node 托管准入公开收口（2026-11-17；下一资源方案待批）

[集中承载评估与待批入口验证](../../experiments/session-runtime-probe/node/HOSTING_PLAN.md)完成上述公开评估续作：Vercel Hobby 仅为唯一优先评估候选，Render Free 只作备用对照。用途／实际免费计划与余量未确认；新增上传前退出可选模型训练／第三方训练共享门禁，不借合成数据豁免。固定 Vercel 公开截点9文件及其转换依赖仅作有界源码审读，dev 的 URL／header 转换不是生产 bridge 实证；原始 body 接口不提供丢失的 raw path／重复关键头信息，waitUntil／SIGTERM 也不保证事务关闭。不能直接部署本 direct-TLS listener、信任任意代理头或削弱拒绝要求；应用、PG／channel binding、SQL、原报告及其全部输入不变，不重跑旧测试。

下一独立决定收敛为**最多一个免费新项目、无数据库／无应用秘密、最多12次我方外部发送的受保护入口验证**：先满足用途／隐私／费用／受控部署通道，再独立平台适配并证明原始输入边界；无法等价保留则失败，不造假context或按规范化值降低断言。这是新增平台TCB／资源／部署边界的待批建议，尚未批准／实施，不是未来PG20槽或原Worker20次的许可。当前资源创建／目标SQL／Secrets／部署／HTTP仍0、原Worker0/20；现在无需秘密／SQL／改ACL／部署。原身份／业务／记忆／恢复、整个PI-1验收及PI-2继续受阻，不推main／Ready／合并。

<a id="ingress-only-pilot-approved"></a>

#### 已批无数据库入口验证的本地准备（2026-11-17；云端条件未满足）

用户在上述具体资源方案后明确“批准”，现已授权HOSTING_PLAN第6节的有条件单一免费新项目／受保护部署、最多12次我方发送及限定撤回清理，**不再重复申请**。用途／实际Hobby免费权益／上传前退出可选训练共享／受控保护通道等先决条件不因批准自动满足；不接PG／应用秘密，不变更原direct-TLS入口或降低原始输入拒绝。

[独立无数据库观察器的本地结果与集中交接](../../experiments/session-runtime-probe/ingress-pilot/README.md)：L01–L10 10/10、最终34个回环请求／4个自有server／34个handler结算、socket0，PG／外部请求0；只返回闭合诊断，来源／raw-wire／当前性／授权／服务恒false，不把真实HTTP夹具冒充平台TLS或假context证明。原应用／SQL／PG安全设置／锁与历史报告不变，旧19／9／15绑定输入有效而不重跑／累计。实际Vercel目录返回disconnected，未读账号／项目或本机凭据；尚无生产可信引导、上传产物与云执行器。此时的下一交接曾是账号连接及必要非秘密免费／隐私准备；后续用户要求已在下段更新，不是现在的操作任务。云端0/12、原Worker0/20；原PG／真实身份／业务／记忆／恢复、PI-1验收和PI-2继续禁用。

#### 长期承载重审：新平台必要性与最优性须先证明（2026-11-17）

用户报告注册短信未收到，并明确项目必须长期稳定、尽可能免费，新增平台必须解释作用／必要性并论证最优。当前按 [HOSTING_PLAN §9](../../experiments/session-runtime-probe/node/HOSTING_PLAN.md#long-term-hosting-decision)暂停账号准备与云端pilot，Vercel从默认推进项退回未证明候选，不让用户先重试短信／换号／注册另一家。已有Node14/14／观察器10/10只是限定本地证据，不证明托管平台可用／必要或长期最好；现有Worker／同平台Edge路径也各有未闭合项，不能为复用平台删除断言。先由Agent交付有边界的现有路线对照、安全／可靠性门槛、全链路总成本／迁出方案与缺证项，不给未知打通过分。原12次有条件批准保留、不重复申请、不转给其他平台或PG20槽；即使注册成功也不自动恢复。原应用／PG／身份与raw输入要求、真实业务／记忆／恢复与PI-2边界不变，创建／部署／目标调用0。

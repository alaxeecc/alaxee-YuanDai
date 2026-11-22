# PI-1 — Supabase ES256 本地身份断言适配验证

**这是用户明确批准的本地隔离验证，不是 Supabase 登录集成、授权服务或可部署网关。** 不新增全局阶段或 PI-1.24，不修改原 [PI-1.5 实验](../README.md)、[只读 API](../READ_API.md)或[HTTP profile](../HTTP_READ_API.md)。

上位要求：[身份与控制](../../../docs/architecture/PI_1_3_IDENTITY_CONTROL.md)、[Master Plan](../../../docs/architecture/PERSONAL_INTELLIGENCE_MASTER_PLAN.md)。实际结果见[验证说明](../../../docs/verification/PI_1_SUPABASE_ES256_VALIDATION.md)与[机器报告](../../../docs/verification/pi1-supabase-es256-validation.json)；当前授权以 [PROJECT_STATE](../../../PROJECT_STATE.md) 为准。

## 1. 本次授权与证据层次

用户在只读 Plan 后明确批准“仅本地身份适配验证 Act”：新增本目录、专用测试/报告及必要状态更新，在当前固定分支提交、推送并更新原 Draft PR。不包括安装、数据库/云端实验、真实身份/凭据读取、配置变更、新资源、费用、公共端口或部署。

| 已知事项 | 证据边界 |
| --- | --- |
| 用户报告 Current 为 ECC P-256，对应 ES256 | 来自用户查看控制台后的说明；没有读取实际签名密钥、JWKS 或用户 JWT，不是运行时算法核验 |
| 用户报告 Data API 已关闭 | 保留此设置；未独立请求 REST/Data API 或读取配置，不能据此宣称整个项目安全 |
| 固定官方资料描述 JWT 字段、JWKS 和会话语义 | 只读公开文件相关片段；不是实际项目的签发器版本、字段集合、配置或登录可用性证明 |
| 本目录的签名与字段验证 | 每次在测试进程内生成新密钥/假令牌，实际执行 JOSE 验签；通过只表示该本地窄 profile 的行为 |

不把提供商密钥或 Token 贴进示例、模型提示词或仓库，也不把旧实验放到公网，或为了兼容提供商而放宽它的断言。

## 2. 独立且故意收窄的 profile

入口是 [verifier.mjs](verifier.mjs) 的异步工厂 `createSupabaseEs256Verifier`。仅接受可信后端配置；返回的 `verifyAuthorization` 只接收一个 Authorization 字符串，没有请求级 issuer、key、Owner、Actor、时钟或授权覆盖接口。

| 边界 | 本目录规则 |
| --- | --- |
| issuer | 显式、精确的规范化 `https://<可信主机>/auth/v1`；无用户信息、非默认端口、query、fragment 或尾斜线；不能来自 token 或普通请求 |
| audience | 固定且单一的字符串 `authenticated`。官方也允许数组；本窄 profile **主动拒绝数组**，不声称覆盖全部提供商 JWT |
| 签名 | 只接受 ES256、`typ=JWT`、已配置的 `kid`；header 只能有 `alg/kid/typ`。拒绝内嵌 key、key URL、`crit/b64` 和其他 header；不进行密钥发现或算法回退 |
| PUBLIC JWKS | 显式提供 1–4 个唯一 `kid` 的 EC/P-256 公钥；允许 `kty/crv/x/y/kid` 及受限 `alg/use/key_ops/ext` 元数据。`key_ops` 如存在只能是 `['verify']`；拒绝私钥/对称字段、其他算法、外部引用、无效坐标或曲线点 |
| 配置快照 | 第一次异步导入前复制全部 key 与信任设置；后续更改原对象不能扩大该实例的信任。改变受信集合须另建实例；这不是远程轮换/吊销机制 |
| 身份字段 | 必须有类型正确的 `iss/aud/sub/iat/exp/session_id/role/is_anonymous/aal`；subject 与 session 为规范小写、非 nil UUID；`role=authenticated`、`is_anonymous=false`、`aal` 仅为 `aal1/aal2` |
| 时间 | `maxTokenLifetimeSeconds` 必须由可信配置明确给出，范围 1–3600；没有隐式提供商寿命设置。`iat/exp` 为正的安全整数、上界为公元 9999 年末；`iat <= now < exp` 且 `0 < exp-iat <= 上限`；零时间容差 |
| 可选 nbf | 缺省合法，**不补造**该 claim。存在时必须为同样有界整数，满足 `iat <= nbf <= now` 且 `nbf < exp`。不能用 `iat` 伪装成收到过的 `nbf` |
| 异步边界 | 验签前后读取可信秒级时钟；结束时已到期、时钟倒退/异常/无效就拒绝。时钟本身属于可信计算基，不是独立时间或会话证明 |
| 字节范围 | Token 最长 8192 个 ASCII 字符、编码 header 最长 1024 字符、ES256 签名为 64 字节；只接受三个规范 base64url 段。只处理已有字符串，不实现 HTTP、Cookie、原始请求/JSON wire 或任意恶意同进程对象沙箱 |
| 其他 claims | `email/phone`、profile、`app_metadata/user_metadata` 及附加 Owner/Actor/epoch/Grant claims 不参与身份映射，不返回；有合法签名也不能凭其授予权限 |

这些长度、key 数量、UUID 形状、单一 audience 与寿命上限是本目录的本地限制，**不是**声称供应商承诺的限制或已经配置的生产参数。未知/不兼容输入就拒绝，不自动放宽、不导入 legacy secret。

JWT 的解析和签名验证使用既有精确开发依赖 **`jose@6.2.17`**；没有自写密码算法。额外的严格应用字段检查不替代 JOSE 验签，也不借解码结果跳过它。

## 3. 输出不是权限

成功状态名为 `verified_identity_assertion`，只含冻结的最小 `assertion`：`issuer/subject/session_id/issued_at/expires_at`。它不是 `authenticated=true`，也不是 API 0.1 DTO；没有将本模块接入现有读写/HTTP 链路。

**成功和失败都固定返回：**

- `currentness_proven: false`
- `authorization_granted: false`
- `service_allowed: false`

失败仅为 `rejected` 和 `UNVERIFIED_IDENTITY`，不回传令牌、payload、公钥、库错误或诊断。可信配置无效时工厂只抛固定 `TypeError: INVALID_TRUSTED_PROFILE`，不附带原始错误。

模块没有用户/会话数据库、Owner/Actor 注册表、Grant、内容访问、签发/刷新、授权回调或“默认通过”的权威状态替身。`aal2` 也不意味着已经验证最近 MFA 或可以执行敏感控制动作。对签名有效令牌的重复验签仍可能成功：本模块不检测 sign-out、账号封禁/关闭、Actor 退役或授权撤销。

## 4. 专用离线验证

仅使用当前已经安装的锁定依赖；不运行 npm、Python、旧 suite 或数据库。若依赖缺失/版本不符，runner 失败停止，不自行安装。

```sh
command -v node
NODE_DISABLE_COMPILE_CACHE=1 NODE_OPTIONS= node contracts/identity/supabase-es256/verify.mjs --report docs/verification/pi1-supabase-es256-validation.json
```

不带 `--report` 可验证而不改报告。仅接受上述专用报告路径；已有文件必须是本单元 schema 的普通文件。失败不会生成新通过报告；旧报告不能替代本次退出码与输入指纹核对。

runner 固定核对 S01–S36 共 36 个 Node 方法，要求全部通过且无 fail/cancel/skip/todo；三项有意破坏仅发生在临时副本，必须看到指定断言失败，**不把对照加到产品通过数**。完整方法分组及对照见验证说明。

隔离措施：

- 只复制本目录的 verifier、test、network guard 三模块，以及已安装 JOSE 的公开 manifest 和 46 个 webapi JS 文件；不复制运行数据、备份、私有配置或 `.git`。
- 子进程使用全新空 HOME/临时目录和显式环境白名单，无云/PG/代理/Node 配置继承；只用 `.invalid` 虚构 issuer。
- 私钥为不可导出的 WebCrypto key；JWT、公钥与签名材料只在子进程内存。runner 不打印/持久化原始 TAP 或失败诊断，只保留安全方法 ID/计数与输入指纹。
- 测试进程对 fetch/WebSocket、常用 net/tls/http/https/dgram 连接/监听入口设置 tripwire。**这是测试防误用，不是 OS 网络隔离或恶意同进程代码沙箱。**
- 运行前后核对四个新程序文件、原 manifest/lock 及已安装 JOSE 公开运行文件指纹；这只证明所选文件稳定，不是独立供应链审计。
- 自建 0700 scratch 只放公开输入；删除前核对自有 inventory 的 inode/device/大小/摘要，再显式 unlink/rmdir，不递归删除未知内容。scratch 清理成功后才写通过报告。

## 5. 仍阻断真实接入的依赖

1. **真实提供商链路**：经另行批准的登录/PKCE、准确回调与可信入口、实际用户 token 格式、授权范围内的 JWKS 获取/缓存/紧急吊销与可靠时间，均未测试。静态快照不能提供 key 当前性。
2. **实时权威状态**：需要可靠检查当前账号/会话、稳定 `(issuer, subject)` → Core Owner、分别登记/可撤销的 Client Actor、epoch 与完整 Grant。`auth.sessions` 行存在也不能独自代表账号、超时及应用授权仍有效；不能只等 JWT 到期。未知/读取失败必须阻断受保护操作及最终发布，不提供默认通过替身。
3. **受保护第一方控制面**：还没有真实登录 Console、Secure/HttpOnly Cookie、CSRF/Origin 防护、受保护凭据存储、配对/刷新/注销与敏感重新验证。普通模型/客户端与 Owner 控制面不合并。
4. **受限云后端**：Data API 保持关闭；同项目 Edge Function/受限 SQL 连接只是候选，未验证运行时或实际角色/凭据托管，不以 `service_role`/postgres 管理连接代替最小权限，也不以平台 `verify_jwt` 开关充当最终用户认证。不得把现有实验直接部署。
5. **独立治理与恢复**：E01/E03/E04/E07、真实当前性/持久隔离/旧执行者覆盖仍缺；历史 SQL 摘要差异仍未知。本地断言验证不补这些证据，不接受整个 PI-1/G03/G07/P-03/R，不开放真实记忆或恢复。

这些是下一项具体 Plan 的依赖，不是本次实现、资源/费用/数据或部署许可；不访问旧目标或 Start，不新增服务。技术安全判断由 Agent 负责，不转嫁给用户。

## 6. 固定公开依据

以下均为 `supabase/supabase` 固定提交 `096a6f6ca38f29a0087d00aa5ad29f666d48c46d` 的公开文件片段；获取时核对文件大小和 Git blob SHA-1。没有据此识别实际云端构建或回读项目。

| 编号 | 固定来源 | 本次使用的范围 |
| --- | --- | --- |
| A01 | [JWT claims](https://github.com/supabase/supabase/blob/096a6f6ca38f29a0087d00aa5ad29f666d48c46d/apps/docs/content/guides/auth/jwt-fields.mdx#L19-L47)；blob `8ee9029fe6e46fb302d2580de63c87bde29f8a9f`，11222 字节 | 核心字段、`nbf` 可选；另读 L64–77 的 role/audience。窄 profile 不冒充完整 schema 兼容 |
| A02 | [JWT verification/JWKS](https://github.com/supabase/supabase/blob/096a6f6ca38f29a0087d00aa5ad29f666d48c46d/apps/docs/content/guides/auth/jwts.mdx#L182-L210)；blob `2481311195d9de500cc3718db329c33399b5ba7f`，13061 字节 | 非对称公钥、key_ops 示例和缓存/吊销注意事项；本次不获取实际 JWKS |
| A03 | [Sessions](https://github.com/supabase/supabase/blob/096a6f6ca38f29a0087d00aa5ad29f666d48c46d/apps/docs/content/guides/auth/sessions.mdx#L114-L120)；blob `51f826ab75e85722ad7245968c57c326ee327d40`，12075 字节 | 注销后 session 行检查及超时清理并非即时；另读 L27–33 的 session_id 关联。不是本次已实施的会话核验 |

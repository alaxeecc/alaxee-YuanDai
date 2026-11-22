# PI-1 — Supabase ES256 本地身份断言验证结果

> 范围：用户明确批准的“仅本地身份适配验证 Act”；仍为 PI-1 隔离证据，不新增 PI-1.24，不进入 PI-2。
> 本页记录本地实际结果，不是提供商登录、真实 JWT 兼容、授权或云端服务验收。

实现/profile/固定公开依据见[专用说明](../../contracts/identity/supabase-es256/README.md)；机器结果与输入指纹见[JSON 报告](pi1-supabase-es256-validation.json)。上位控制要求见[PI-1.3](../architecture/PI_1_3_IDENTITY_CONTROL.md)，当前交付状态见 [PROJECT_STATE](../../PROJECT_STATE.md)。

## 1. 授权与实际改动

只新增 `contracts/identity/supabase-es256/` 中的独立验签器、合成测试、网络误用 tripwire、专用 runner 和说明，以及本页/JSON 报告；必要更新 `PROJECT_STATE.md`。复用已安装的 `jose@6.2.17`，不安装、不改 manifest/lock，不复跑前置 suite。

用户报告当前为 ECC P-256/ES256、Data API 已关闭，作为方案输入记录，**不是本轮独立配置/端点核验**。本轮无项目资源/用户/Token/密钥/混合配置读取，无数据库、HTTP/公共端口、Auth/Data API/Schema/角色变更或部署；没有使用 Start、旧目标、运行数据、备份、模型或 Machine ID。

原 `boundary.mjs`、read/raw/HTTP 实验、SQL、历史报告及全局蓝图保持原样。新 verifier 没有接到旧 API，不创建 Owner/Actor/Grant 或真实会话，不签发真实凭据。

## 2. 命令与结果

在已确认可用的 Node **v22.22.3 / Linux x64** 中执行：

```sh
command -v node git gh
NODE_DISABLE_COMPILE_CACHE=1 NODE_OPTIONS= node --check contracts/identity/supabase-es256/verifier.mjs
NODE_DISABLE_COMPILE_CACHE=1 NODE_OPTIONS= node --check contracts/identity/supabase-es256/verifier.test.mjs
NODE_DISABLE_COMPILE_CACHE=1 NODE_OPTIONS= node --check contracts/identity/supabase-es256/network-guard.mjs
NODE_DISABLE_COMPILE_CACHE=1 NODE_OPTIONS= node --check contracts/identity/supabase-es256/verify.mjs
NODE_DISABLE_COMPILE_CACHE=1 NODE_OPTIONS= node contracts/identity/supabase-es256/verify.mjs --report docs/verification/pi1-supabase-es256-validation.json
```

- 四模块语法检查通过；专用验收 **S01–S36，36/36**，fail/cancel/skip/todo 均 0。
- **3 项单列负向对照**均看到指定断言失败，不与 36 相加，也不与历史方法/SQL/产品场景相加。
- 首轮专用验证已通过。复核时修正 runner 的失败阶段标签优先级，并将含 userinfo 的虚构 URL 反例改为仅在内存构造，避免源码出现完整凭据式 URL；分别重检改动模块语法并重跑专用验收。最终报告指纹对应最终源码；verifier 与测试断言均未削弱，各轮不累加计数。
- 运行前后四个新程序文件、两个原开发包元数据文件及 JOSE 公开运行文件指纹相等；47 个依赖文件是 manifest + 46 个 webapi JS，共 **125575 字节**。只证明所选安装内容稳定，不是 registry tarball 或独立供应链审计。
- 子进程未继承父进程环境；测试常用网络入口 tripwire 计数为 **0**。这不构成 OS 网络隔离或恶意代码沙箱证明。
- 测试自有 scratch 经 inventory/内容/身份核对后清理完成，再写通过报告。报告不含 Token、签名、公钥/私钥、完整 payload、原始 TAP/诊断、真实项目标识或环境变量。

复现仅运行上述专用 runner；没有已装依赖时失败停止，不依据本页自动安装。新报告仍需结合退出码及输入指纹解释，旧文件不代表新一轮执行成功。

## 3. 方法分组（36 个 Node 方法，不是 36 项云端测试）

| 方法 | 实际覆盖 | 结果与限界 |
| --- | --- | --- |
| S01–S03 | 无 `nbf`、合法可选 `nbf`、准确时间边界与有界寿命/顺序 | 合成 ES256 实际验签；不补造 `nbf`，不是生产寿命配置 |
| S04–S09 | payload/签名篡改、同 kid 异 key、未知 kid、none/HMAC/RSA、header/key URL、规范 compact 编码 | 实际签名拒绝与 profile 预检；无远程 key 发现/算法降级 |
| S10–S18 | 精确 issuer/单一 audience、用户 role/anonymous/aal、UUID、必填/数值/时序及存在的 `nbf` | 同一可信 key 签出的错误 claims 也拒绝；故意收窄，不声称支持提供商全部 JWT |
| S19–S22 | 异步结束后到期、时钟倒退/故障、显式寿命/配置、规范 HTTPS issuer | 可信时钟注入的确定性边界，不是自然故障、可靠时间或性能证明 |
| S23–S28 | 1–4 唯一公钥、拒绝私钥/对称/外部字段、曲线点及元数据、异步前完整快照、静态轮换集合 | key import 与实际签名验证；不是远程缓存更新或真实吊销实测 |
| S29–S33 | bearer/API key/大小/类型、不传播 metadata/Owner/Actor/Grant claims、冻结与固定拒绝、禁止请求覆盖、错误 JSON payload | 只接收已有字符串；不是 HTTP、原始 JSON wire 或同进程恶意对象安全证明 |
| S34–S36 | 分离 issuer/subject、统一无诊断拒绝、私钥不可导出与无网络 tripwire 调用 | 不创建稳定 Core 身份或授权，不证明跨设备/实时会话 |

## 4. 三项负向对照

只改 runner 自有临时副本的唯一匹配片段；原源码、旧实验和测试不改。对照进程必须实际退出 1，并观察到**指定方法自身的断言失败**，不能将 import/启动/超时错误冒充预期失败。

| 对照 | 临时破坏 | 必须/实际观察 |
| --- | --- | --- |
| C01 | 用解码代替 JOSE 签名验证 | S04 篡改拒绝断言失败，已观察 |
| C02 | 同时移除 JOSE 与应用层的 issuer 精确检查 | S10 issuer 固定断言失败，已观察 |
| C03 | 移除应用层对存在的 `nbf` 的顺序检查 | S18 不一致 `nbf` 拒绝断言失败，已观察 |

它们证明这些限定用例能够发现所选削弱，不是完整密码/授权审计。对照进程中被特意破坏的副本从不提供服务，输出和材料不持久化，结束后清理。

## 5. 输出与不能升级的结论

实际成功结果仅为 `verified_identity_assertion` 与最小冻结身份 tuple；成功/失败都保持：

- `currentness_proven = false`
- `authorization_granted = false`
- `service_allowed = false`

没有返回或登记 Owner/Actor/epoch/Grant，没有认证凭据存储、授权回调、“默认通过”的权威状态适配器、数据库或内容访问。JWT 尚未过期也可能已经注销/撤销，本次完全没有读取这种状态。`aal2` 只是受支持的签名字段值，不是最近 MFA 验收。

仍未验证：实际 Supabase 登录/PKCE/用户令牌兼容性、JWKS 获取/缓存/紧急吊销、账号和会话当前性、独立客户端配对/刷新/撤销、可信第一方控制面与最终发布 gate、受限云 SQL 连接/凭据托管、Edge/浏览器/TLS、真实设备或记忆。

Data API 继续保持关闭；不要为本验证启用它，不把平台 `verify_jwt`、public API key、静态公钥或验签结果当作当前授权。后续仍须具体 Plan→Act；不借本交付创建服务、费用、数据库对象或部署。

前置历史 SQL 的输入摘要差异仍未知，原 SQL/结论不重写、不重跑。E01/E03/E04/E07、独立当前头/持久隔离/旧执行者覆盖仍缺，真实恢复不可服务；整个 PI-1/G03/G07/P-03/R 未验收，M01–M10/W01–W08 未运行。

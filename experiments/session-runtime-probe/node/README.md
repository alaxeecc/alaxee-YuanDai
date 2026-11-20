# 已批准的本地 Node HTTPS 入口变体

**`LOCAL_NODE_HTTPS_PASS_CLOUD_NOT_RUN`。仅本地适配通过，不是上线包，不要部署。**

用户在 `runtime_adjustment_plan → approve_local_node` 明确批准：保留现有 PG、合成存储协议和全部安全要求，实施本地 Node 请求入口、针对性验证及免费托管公开评估；**不创建账号／资源、不部署、不访问秘密或真实数据**。仍为 PI-1 的同一合成依赖目标，不是 PI-2、登录服务或整个阶段验收。原 [§8.10 Worker Plan](../../../docs/architecture/PI_1_3_IDENTITY_CONTROL.md#synthetic-session-runtime-plan) 的云端 20 次没有执行，也不自动变成新 Node 云端方案的许可。

## 1. 实际改动

- [listener.mjs](listener.mjs) 是无启动副作用的 Node HTTP/1 入口库；不调用 `listen()`、读取 `process.env`、发现目标或加载部署配置。环境与精确 HTTPS origin 由可信宿主显式注入并快照。
- **只接受真实 Node 直接 TLS（1.2／1.3）**，精确 Host、原始 origin-form 路径及单值关键头。拒绝绝对 URL、查询／路径归一化、重复 Host／MAC／Cookie 等，以及所有 Forwarded／X-Forwarded-*；不能靠这些头把明文或另一主机伪装成可信请求。
- 正文保留原始 bytes，≤32 bytes、整体 1 秒；不调用 parsed-body helper 或重新序列化 JSON。截断、无效 UTF-8、重复 JSON 字段、超限／超时和接收中断在数据库前封闭。响应有上界、禁止缓存／嗅探，逐个转交 Cookie，连接关闭；没有原始错误日志。
- 完整复用原 [Fetch 处理器](../src/worker.mjs)、[PG／TLS 适配](../src/database.mjs)、[加密](../src/crypto.mjs)、[持久协议](../src/protocol.mjs)和四个 SQL；这些文件、manifest／lock、原 Worker 构建器／模板／测试及两份旧报告**逐字未改**。没有安装、增加运行依赖、过滤 PLUS、关闭通道绑定或替换证书。
- 每 handler 新建／关闭一条 PG Client，不缓存 socket。接收端断开不取消／重发 SQL、不补开连接、不清未知提交；返回 Response 前由原处理器执行 finally／close。返回／finish 不证明客户端收到，已发字节不可召回。

## 2. 本地证据与边界

[专用报告](../verification/node-entry-validation.json)绑定 15 个输入、13 个前置保留路径和 4 个已安装驱动文件；[runner](verify.mjs)核对原报告 19／9 个输入仍有效，复用而不重跑。新 [test.mjs](test.mjs) 执行真正的回环 HTTPS→入口→TLS PG，不是将 Request 经匿名 pipe 直接交给 Fetch 的旧测试。

| 检查 | 本次实际结果 |
|---|---|
| 新命令 | `node node/verify.mjs`，**H01–H14 14 passed／0 failed／0 not run，exit 0** |
| HTTP 边界 | 49 个本地 HTTPS 请求＋2 个明文反例；其中 20 个配方请求、1 个独立不可信 PG CA 请求，其余 30 个边界请求合计零 PG 连接。包含独立明文拒绝、伪造转发头及配置快照不可激活对照；全部仅本轮回环，不是 51 次云探测 |
| 真实认证 | 21 次 runtime 连接尝试／21 次 end 请求及 end 事件；**19 次实际完成 TLS＋SCRAM-SHA-256-PLUS**，观察真实 peer `raw` 存在，不输出证书、nonce 或认证响应。两次 CA／主机反例均在 SQL 前拒绝 |
| TLS 反例 | 无关 CA 得到明确 Node 证书原因且 identity callback 0；错误 PG 主机通过原槽 19 的真实身份 callback **恰好 1 次**拒绝，不是 `authorized` 单值或泛化 EOF |
| 正常与并发 | 8 个新合成 fixture，真实 Cookie 属性／回读、两个重叠 HTTP 请求只一方发布；PG 连接峰值 2、无 provider fetch。仅测试客户端，不认证真实浏览器／Console |
| 未知封闭 | 原 exchange／seal COMMIT 和 ROLLBACK ACK／publish ACK／应用响应抑制均穿过新 HTTPS 入口；未知不发 Cookie，旧句柄不复用，最后 4 个 pending 保留。仍是明确故障注入，不改称自然丢包 |
| 生命周期 | 所有 handler 结算、HTTP server 关闭、runtime backend 0，才对本轮自有 PG 执行原精确停用／RESTRICT 清理；PG 停止、测试 TLS socket 及 owned HOME 残留 0。不是托管实例排空或恢复证明 |

这是**同一个 Node 进程内每 handler 新 Client**的真实 HTTP 集成证据，不冒充新进程／跨实例；前次 20 个新 Node 子进程的证据仍单独保留。新 14 方法、原 20／1／6、原生 TLS 3 和函数 4 不相加。`acceptance_passed`、部署／当前性／授权／服务均 false；原 Worker W07 仍失败，W08–W13 未运行。

复现（已存在的 Node 22／OpenSSL 与锁定依赖；不安装 Python／新运行时）：

```sh
# 在 experiments/session-runtime-probe 中
node --check node/listener.mjs
node --check node/test.mjs
node --check node/verify.mjs
env -i PATH=/usr/local/bin:/usr/bin:/bin LANG=C.UTF-8 LC_ALL=C.UTF-8 TZ=UTC NODE_DISABLE_COMPILE_CACHE=1 NODE_OPTIONS= node node/verify.mjs
```

runner 的子进程不继承 PG／Node 选项／私有环境，120 秒／2 MiB 上界；HOME 有 inode／dev／UID／随机标记核对，只在 PG／server／handler／socket 全部停止后移除。合成私钥／口令只在本轮 0700／0600 私有夹具或内存，不进报告／Git；原始 child stderr 被捕获但不输出或保存。外层无自动重试。

## 3. 有界运行层评估（公开资料，不是选型／部署）

### 为什么不能简单声称“换成同项目 Edge 就好了”

只读核对截至 2026-11-17 的 Supabase Edge Runtime 固定提交 `ccb19667180acc15f4aab69980822cf077ab4422`（提交日期 11 月 13 日）。下列 GitHub contents 响应已逐一解码、重算大小与 Git blob；未安装／执行 Edge Runtime，未查询项目实际版本。源码没有保存为依赖。

| 固定公开文件 | bytes／Git blob | 限定发现 |
|---|---|---|
| [Cargo.toml](https://github.com/supabase/edge-runtime/blob/ccb19667180acc15f4aab69980822cf077ab4422/Cargo.toml) | 8164／`c701326f88d57f4b38c8e452cada1b223f0a660f` | 使用自身 ext_node／vendored TLS，不把当前通用 Deno 版本等同托管运行时 |
| [crates/base/Cargo.toml](https://github.com/supabase/edge-runtime/blob/ccb19667180acc15f4aab69980822cf077ab4422/crates/base/Cargo.toml) | 3396／`7080ffb7ef56b1510c9bb8dc12baae9419f29988` | 仅依赖身份上下文，不是完整依赖或 TLS 审计 |
| [ext/node/polyfills/_tls_wrap.ts](https://github.com/supabase/edge-runtime/blob/ccb19667180acc15f4aab69980822cf077ab4422/ext/node/polyfills/_tls_wrap.ts#L237-L243) | 14065／`510b29475ead1eaba4d03549d55b71276ec1980e` | 237–243 的 `getPeerCertificate` 仍返回 localhost 占位对象，无 raw；453–456 的 `checkServerIdentity` 为空实现。不能满足现 pg 应用断言，不采用占位证书；不据此认定底层 Deno TLS 不校验证书或所有版本均不可行 |
| [ext/node/polyfills/tls.ts](https://github.com/supabase/edge-runtime/blob/ccb19667180acc15f4aab69980822cf077ab4422/ext/node/polyfills/tls.ts#L122-L127) | 4273／`4cfe9ebd63c67bdfe8ce125e6c194d1ddea6e071` | 转出上述同一 checkServerIdentity／connect，不是另一完整 Node 实现 |
| [ext/node/ops/tls.rs](https://github.com/supabase/edge-runtime/blob/ccb19667180acc15f4aab69980822cf077ab4422/ext/node/ops/tls.rs) | 907／`86b1779601549b603dc37354396f4337e6a6cbe9` | 所读文件未提供可代替实际 peer raw 的接口；不是全仓不存在任何能力的证明 |

所取 Edge `v1.79.1` release 元信息与前次 Supavisor `v2.10.1` 的公开 assets 都为空；这不额外建立 release 与上述源码提交的逐字对应。本机未发现 Docker／Podman／Elixir 或所检查的 PgBouncer 开发依赖。没有为补本地池样本额外安装运行时、拼认证代理／网关、改变 PG 认证方式或伪造普通-only 挑战。普通 SCRAM 池仍只是前次的条件候选，不能据这些环境限制宣称普遍不可能。

### 标准 Node 免费承载候选

2026-11-17 只读获取以下**会变动、无提交固定的官方文档**，不是账号／费用／项目配置回读；不采用搜索摘要或第三方限额表代替它们。

| 官方页面 | 公开支持的候选事实 | 仍缺 |
|---|---|---|
| [Vercel Node runtime](https://vercel.com/docs/functions/runtimes/node-js) | 文档说明 Node APIs 及 Web-standard Fetch 入口可用；同时说明 Node helper 会解析 body、原始正文宜用 Web Request | 实际 TLS／socket 行为、平台 Request 的原始正文／origin／头处理、请求取消与调用实例的生存期。**本直接 TLS listener 不可直接部署到代理宿主**，不信任 X-Forwarded-* 变通 |
| [Supported Node versions](https://vercel.com/docs/functions/runtimes/node-js/node-js-versions) | 所取页面列 22.x 可选，只固定 major，minor／patch 由平台更新 | 部署时精确版本和回归；不将本地 v22.22.3 当托管版本，不依赖默认版本或 `>=22` 自动升级 |
| [Hobby plan](https://vercel.com/docs/plans/hobby) | 公开页称免费，列额度；大多超额功能须等待约 30 日，表列函数最长 300 秒 | 用户资格／完整适用条款、实际账号计划和余量、是否满足零新增费用及硬停要求、可用地区／数据库出站。无升级／试用／加卡动作，不承诺永久免费或套餐已适用 |
| [Fair use](https://vercel.com/docs/limits/fair-use-guidelines) | 仍有可接受用途与限制，列 DB/API functions；不是不限额服务 | 用途是否适用；不借“合成测试”执行未授权负载／渗透测试，不购买额外权益 |

**结论：标准 Node 是已有本地完整 TLS／PG 证据支持的执行方向；Vercel Hobby 只是待定的免费候选，没有选定供应商或创建资源。** 尚缺的是真实托管边界、资源／预算和部署通道，不再通过重复原生 TLS 或函数测试凑通过数。

## 4. 下一停点

前置公开收口形成 [Node 承载评估与入口验证记录](HOSTING_PLAN.md)，当时以Vercel Hobby为优先评估、Render为对照；这不是已完成选型。最新 [长期稳定／尽可能免费与新平台必要性重审](HOSTING_PLAN.md#long-term-hosting-decision)已撤回默认推进Vercel注册的交接，当前不新增平台。原条款／上传前隐私门槛、固定公开源码与转换依赖审读保留：raw body不等于原始path／重复头保留，waitUntil／SIGTERM不保证清理；本地14/14及原安全断言不改。

用户随后已明确批准 [HOSTING_PLAN §6 的有条件无数据库入口验证](HOSTING_PLAN.md#ingress-pilot-approved)：最多一个免费专用项目／受保护部署、12次我方外部发送和限定撤回清理，不降低原始输入要求，不接PG／应用秘密。**不再重复申请这一批准，但用途／隐私／免费计划与受控通道仍未满足就不创建。**

[独立观察器的本地准备与当前暂停说明](../ingress-pilot/README.md)已交付：L01–L10 10/10、34个回环HTTP请求，4个自有server／34个handler及socket清理确认，PG／外部请求0；不是托管平台或完整应用通过，不与本地14/14相加。原direct-TLS库／全部旧输入未改。前次Vercel目录为disconnected，当前不再要求继续注册／连接或先改隐私设置；先由Agent补齐新平台角色／必要性与长期比较，而不是让用户处理平台取舍。原条件批准保留但不自动恢复，未新建资源／部署，云端预算0/12、原Worker0/20；PG20槽及真实服务仍未授权。

原 Worker 继续禁用／保留失败候选；不推 main、不 Ready／合并、不借 Start／旧项目／管理员。真实 Auth／Console／Owner／Actor／Grant／业务记忆和恢复仍分别受原门禁约束，**现在无需用户 Secret、SQL、改权限或部署动作**。

## 5. 首轮长期运行／完整成本实证边界

[新增运行与完整成本基线](OPERATING_BASELINE.md)核对截至2026-11-17的9份官方公开文件、98,459bytes，并实际校验三个合成负载场景的算术。新的关键依据是：原数据库Free也可能因7天窗口活动不足暂停，免费可用备份／恢复需要另行安排；新Node宿主本身不能解决。公开Pro起价25美元／月及Workers Paid最低5美元只是基础价目，不能据此声称整个系统30美元即合格、免费一定够用或授权升级。

标准Node本地14/14仍是已有实现证据，不是任何托管平台或长期最优证明。基线比较原Worker／同平台Edge／Node候选，列完整费用、未批准的可靠性建议、维护和迁出路径；没有满足全部硬门槛的赢家，Vercel注册／连接与0/12云端pilot继续暂停，不自动换平台。当前仅文档／公开源审与算术、无旧suite重跑／报告改写／目标查询／创建／部署；原应用及协议安全要求保持，后续停点见 [HOSTING_PLAN §9.6](HOSTING_PLAN.md#96-续作固定官方运行费用证据与三个负载场景)。

## 6. 后续另批的服务器边界补强：无数据库

用户在 `node_ingress_local_act → approve_local_boundary_act` 另行允许限定本地修补、专项验证和同分支Draft交付；上方“仅文档”等文字保留前置时点。[方案与实际结果](SERVER_BOUNDARY.md)说明云端优先／长期稳定／尽可能免费原则、推荐与替代、成本及停止点；不把开发沙箱当最终宿主，也不要求用户设备常开。

新增 [server.mjs](server.mjs) 是不自行监听、不读环境／导入应用的Node HTTPS/HTTP1工厂，由可信宿主显式组装原listener。实际复现原服务器选项在5479 bytes／1306头中只交付1000头，靠后重复MAC／转发头不可见；因此原14/14没有覆盖这一数量完整性边界，不能外推为无条件完整。新工厂以公开maxHeadersCount设置保留8192-byte预算内完整头，仍保留接收／TLS期限、原path／关键头拒绝和32-byte／1秒正文要求，不删原断言或改PG／提交协议。

[独立报告](../verification/node-server-boundary-validation.json)为 **B01–B11 11/0/0＋1个临时副本破坏对照、exit0**；38次自有回环连接、5server／27handler均清理，8次连接调用只是测试拦截，实际数据库／SQL／外部目标均0。原4报告及77绑定／32唯一输入保持，不重跑旧suite；本结果不是新的真实PG集成／云端／恢复证明，不与旧14/14相加。云端0/12、原Worker0/20，宿主未定、真实服务与PI-2仍禁用。

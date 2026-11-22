# PI-1.12 — 受限 HTTP 只读接收与故障边界

> **后续结构说明（1e85096 之后）：** 本 profile 的实现已提取为共享核心 [restricted-http-host.mjs](restricted-http-host.mjs)，[http-read-server.mjs](http-read-server.mjs) 仅保留原 policy 校验／默认值与 raw-read 绑定，并与 RPC 宿主共用同一核心。改动后 [verify_pi112.mjs](../../scripts/verify_pi112.mjs) 重跑 H01–H40 40/40、16 项控制全部检出；下方历史报告未被覆盖，仍述原时点。

**实际运行过的合成 HTTP/身份/数据库链路，不是云端服务或长期伙伴体验。** 本单元在 [PI-1.11 raw 组合](RAW_READ_API.md)外新增不自动监听的 [HTTP factory](http-read-server.mjs)，不修改前置可执行源、SQL、API 0.1、依赖或旧报告。仍在 PI-1/G03，整个阶段未验收。

## 1. 从具体行为核对实现

目标仍是同一位兼具陪伴与助手能力、连续使用获准记忆的伙伴。本轮只补将来读取入口的一段必要安全边界，不用测试数量代替目标理解或产品体验。

| 预期 / 禁止行为 | 实际观察 | 可执行定位 |
|---|---|---|
| 正常授权能完整读回假记录、搜索与翻页，不混入他人资料 | 实际 HTTP 字节经过解码、验签、当前登记/Grant、限权 PG/RLS，返回实际保存的完整 Record | H01–H02、H06–H07、H36 |
| 格式正确的请求不是登录，正文不能自报权限 | 缺失/无效身份和篡改签名拒绝，0 gateway 租约；Owner/Actor/认证字段不能放进 JSON 冒充登记 | H03–H04 |
| 已撤销入口即使 JWT 未到期也不能继续读取 | get/search/续页拒绝；接收一半时撤销 session 或 Grant，完整接收后仍检查当前状态 | H05、H08–H09 |
| JSON 已完整也不能把它当 HTTP EOF 提前读取 | Content-Length 尚有剩余时 0 租约；截断、接收中断、坏 UTF-8/重复键/数值失真不能成功分发前缀 | H11–H17、H37 |
| 不能靠重复头、编码或模糊 framing 取得另一种解释 | 检查完整 rawHeaders；重复身份/Host/媒体头、混合长度/transfer coding、所有 content coding 拒绝 | H18–H25 |
| 慢客户端不能不断续期，超时/断开不能悄悄释放仍在执行的工作额度 | 绝对接收期限；headerless 连接也占准入；工作超时后固定失败，未结算的连接/SQL 工作仍占 in-flight，后来的请求得到 BUSY | H26–H30 |
| 定时器回调晚到时，也不能发布已经超时的成功结果 | 在真实 parser/body/SQL-release 路径故意阻塞事件循环 300 ms，单调时间检查拒绝迟到请求/结果 | H39–H40，明确为受控故障 |
| 发出部分结果后不能追加另一份错误 JSON 或谎称客户端已收到 | pipeline/parser 错误抑制迟到输出；受控 Writable 停滞被关闭，线上只有一个不完整响应；抛错后不追加 fallback | H31–H32；发送异常对照 |
| 未支持元数据或过大的结果不能删字段/截正文凑成功 | Source/Evidence/verification_at 非空时整条 UNAVAILABLE，缺元数据/超大结果为 INTEGRITY_ERROR | H34–H35 |
| 本轮不偷开写入、监听或其他操作 | 其余 9 个有效契约操作拒绝、0 租约且逻辑数据不变；factory 构造不连接 DB、不自动 listen | H10、H38 |

[测试](http-read-test.mjs)不是 mock 成功响应：使用真实 Node HTTP parser、原严格 JSON/validator、`jose@6.2.17` ES256 验签和真实 PostgreSQL 17.11。身份、密钥、登记、会话和数据全部合成；仅在自有 0700 临时目录里的 0600 Unix socket 运行，用后删除，无 TCP/公网监听。**H32 与 H39/H40 的故障部分是明确注入的，不冒充自然网络行为、性能测试或真实用户体验。**

用户现在仍不能真实登录、保存聊天、跨设备延续交流或与模型伙伴对话，没有新增产品页面。另一独立 session 不能借权，不代表设备硬件绑定、同一 Bearer 防盗或真实配对/刷新能力；陪伴与助手也不会因此拆成两个伙伴。M01–M10 仍是未运行的产品情景。

## 2. Factory 与受限 profile

```js
import { createReadHttpServer } from './http-read-server.mjs';

// 可信宿主配置，不来自请求；沿用原 issuer/audience、公钥、限权 connect 等。
const server = createReadHttpServer(trustedConfig, {
  authority: 'memory.synthetic.invalid',
});
// 返回未监听的普通 Node http.Server；此示意不调用 listen，不是部署入口。
```

仅导出 `createReadHttpServer` 和冻结的默认 `HTTP_LIMITS`。factory 不安装依赖、不创建数据库/身份/持久目录，也不自动监听。返回普通 `http.Server` **并不从技术上禁止可信宿主另行调用 TCP listen**；本单元没有那样运行，也不授予该许可。仅验证下列严格 profile，不能直接当公网/代理后或浏览器通用网关：

- HTTP/1.1，精确 `POST /memory/v0.1/dispatch`，origin-form；不接受 query、绝对 URI 或编码路径别名。
- 必须有与可信配置 `authority` 匹配的唯一 Host，比较大小写不敏感。Node `requireHostHeader:false` 只让缺 Host 也走固定拒绝 DTO，**没有取消显式 Host 门**。authority 限受控小写主机形式/可选数字端口，不是 DNS/TLS/代理身份验证。
- 唯一 `Content-Type: application/json` 或 `application/json; charset=utf-8`（比较大小写不敏感）；必须有正整数、无前导零的 `Content-Length`，至多 262144 实际正文 bytes。零/缺失/过大/重复/冲突长度失败，不流式解压。
- `rawHeaders` 中**任意重复名字**均拒绝，不信任 Node 合并/丢弃后的 map；未知单值头可在预算内忽略。Authorization 作为独立 Bearer 参数传给原链路，不从 JSON、Cookie、转发头或代理身份取值。
- 拒绝 `Transfer-Encoding`、`Content-Encoding`（包括 identity）、`Trailer`、`TE`、`Expect`、`Upgrade`、`Origin`、`Cookie`、`Proxy-Authorization`、`Proxy-Connection`。Expect/Upgrade/CONNECT 显式拦截，无自动 Continue、协议切换、隧道或 CORS/浏览器认证支持。
- 一连接仅一个请求。输入 Connection 可缺失、close 或 keep-alive，但响应始终 close，**不支持复用**。第二个请求/parser 错误不触发第二次读取或追加错误；已开始的第一次合法读取不能假称已被取消。
- 仅在真实 IncomingMessage `end`、`req.complete`、非 aborted、实际字节恰好等于声明长度、无 trailers 且未超接收期限时，才调用原 body.finish。手动 write 或“JSON 看起来结束了”不构成网络 EOF。

默认资源/期限均是**每个 factory 实例**，不是全进程、多 worker、OS 或公网限流：

| 边界 | 默认值 / 配置 |
|---|---|
| 原始 HTTP 头 | Node maxHeaderSize 16384 bytes，完整 raw 列表最多 32 对；不是静默裁剪 |
| 活跃连接 / 未结算分发 | `maxConnections=8` / `maxInFlight=8`，各可配置 1..32；未发 header 的连接也计入 |
| header / 正文接收 | `headersTimeoutMs=5000` / `receiveTimeoutMs=10000`，分别从接入 / header 接受后开始，不因每块到达重置 |
| 读取/编码前发布 gate / 发送 | `workTimeoutMs=15000` / `sendTimeoutMs=5000`；各期限仅接受 1..60000 ms |
| 原始 JSON / 输出 | 继承 262144 bytes、20000 节点、深度 0..32、每容器 128、字符串/键名 16384 code points；响应 JSON 最多 1048576 bytes，不截 Record |

header/data/end 与编码前后检查 `performance.now()` 单调期限，防止 Promise/parser 回调抢在已经逾期但尚未执行的 timer 前发布成功。timer 负责没有后续事件时的终止；finish 回调也不将过期发送标为本地成功。**这些都不能抢占正在阻塞的 JS、取消 SQL 或强制 OS 在精确毫秒关闭**：事件循环恢复后才能执行检查/清理，已排入 socket 的字节仍可能流出。字节/数量门也不是 CPU/RSS 硬沙箱或依赖/同进程恶意代码防御。

工作额度从完整 framing 后、raw finish 前计入，直到实际 finish Promise 结算才释放；即使客户端断开或先收到超时失败也不提前释放。底层工作永久挂起可能持续占满额度，后续保持 BUSY；**没有 SQL 取消或生产连接/statement timeout/优雅停机保证**。发送阶段仍占连接额度，未结算工作可以比连接活得更久。

## 3. 输出、错误和不能倒推的保证

- 先用原 validator 校验完整 response，序列化并检查字节预算，再一次性发送定长 JSON。HTTP 状态沿用冻结 manifest，不新增操作/错误枚举。
- 正常/业务错误带 `Content-Type: application/json; charset=utf-8`、Content-Length、`Cache-Control: no-store`、`Pragma: no-cache`、`X-Content-Type-Options: nosniff`、`Connection: close`；401 另有 `WWW-Authenticate: Bearer`。不发送 Date、Cookie、压缩、CORS 或 chunked response。
- framing/头/接收期限等为固定 `INVALID_REQUEST`；工作准入满为 `BUSY`，工作期限/异常为 `UNAVAILABLE`；坏内层输出为 `INTEGRITY_ERROR`。HTTP 层固定失败均 `request_id/operation=null`，不带正文、token、parser rawPacket 或任意异常文字；即使内层已经接受，也不从迟到响应借关联字段。完整 raw 请求验证后的身份/权限/游标/存储等正常业务错误仍可由原链路关联。
- 连接准入超额直接关闭；半关闭/中断/错误可能只能关闭而不能送达完整 DTO。HEAD 按 Node 语义只有 400 头、没有响应正文，不调用读取。不能宣称所有错误都一定送达 JSON。
- headers/部分正文可能发出后再出错，只关闭连接，不补写第二份 JSON。H32 客户端实际只读到一个带完整 Content-Length 声明、但正文不足的响应，必须判定不完整；服务端 `finish` / `writableFinished` **不是客户端收到、理解或保存的确认**，销毁后的属性也不能倒推发送成功。
- 当前身份/Grant、SQL gate/COMMIT 与最后一次 HTTP 发送之间不是同一个原子顺序点。撤销可以发生在 SQL gate 之后，已发字节不可召回；不承诺网络外发/撤权原子性或 delivery receipt。
- 原 PI-1.6 的非空 Source/Evidence/verification_at 仍整条 UNAVAILABLE；未接入独立 Knowledge View，不删空引用、不摘其 Record 偷渡旧 API。正确接收/验签也不等于敏感过滤、保存或模型外发许可。

## 4. 实际验证、失败修复与检错对照

审查源码/runner/harness/SQL/原 hook、确认 Node/native 可用后执行（控制台输出可仅筛选 JSON 汇总，保留 pipefail）：

```sh
NODE_DISABLE_COMPILE_CACHE=1 NODE_OPTIONS= node scripts/verify_pi112.mjs --report docs/verification/pi112-validation.json
```

[机器报告](../../docs/verification/pi112-validation.json)最终退出 **0**；运行器 UTC **2026-11-18T04:36:55.124Z–04:38:16.898Z**。Arena Linux x64 / 非 root / Node v22.22.3，PG 17.11/170011，TCP 空，fsync/synchronous_commit on。**H01–H40 正式 40/40，fail/cancel/skip/todo 全 0；16 项 runner 对照单列**，不与旧单元相加为产品分数。

[runner](../../scripts/verify_pi112.mjs)只复制 26 个命名公开输入，14 个模块语法检查，复用原三对 private 开发 package/lock 和既有 node_modules，不安装/升级或运行 vendor lifecycle。26 个源/副本、22 个 manifest、313 个依赖 JS/MJS/CJS/JSON 分发文件及 3 个 native 文件前后指纹匹配。313 含未执行测试/配置，**不是覆盖率、hermetic/OS 沙箱或依赖源码/独立安全审计**。子进程白名单环境、90 秒/4 MiB 边界及进程组检查不等于宿主级安全隔离；临时目录按本轮 inode/标记核对后清理，最终正常清理完成。

开发中的失败没有隐藏：

1. 首次完整 38 方法实际 37 通过、H32 失败；暂停 Unix peer 仍可能被内核缓冲完整接收，不能据此要求 `writableFinished=false`。不是代码已证明“慢客户端可靠送达”，也不能把删断言当修复。最终改为**测试专用 `_write/_writev` completion callback 停滞**，保留真实 Writable 队列，确认销毁前 pending、无 finish 事件、客户端收到不完整单一响应；依赖当前 Node 内部测试接口，不宣称跨平台自然背压实证。
2. 后续 38 方法通过，但 runner 因重复头破坏锚点与源码注释不匹配而 `MUTATION_ANCHOR_DRIFT`；修正精确锚点后，38/38 与当时 14 对照通过。它不是最终 40 方法报告，也不能把此前未到达的对照当成已运行。
3. 复审新增 H39/H40 调度反例，定向**实际观察到 200 而预期 503/400**；暴露仅靠 timer、没有单调时间 gate 的真实漏洞。补 header/receive/data/end 与编码前后检查，定向两方法通过，再用最终完整 40/16 运行覆盖全部可执行编辑。没有删除失败方法或接受 skip；受控阻塞不证明自然负载或性能。

16 对照中，4 项实际 Node 发现/汇总探针覆盖空集、数量错误、故意断言失败、skip；重复 literal ID 另做库存检查。8 项只在临时副本破坏源码，实际完整发现 H01–H40，且指定方法须出现 `ERR_ASSERTION`，不以启动错误充数：

| 临时破坏（已还原） | 最终运行实际失败方法数 | 必须命中的断言 |
|---|---|---|
| 首块即 dispatch，不等可信 framed EOF | 6 | H16 |
| 去掉重复 header 门 | 1 | H20 |
| 接受未实现解码的 content encoding | 1 | H21 |
| 去掉显式 Host 绑定 | 1 | H22 |
| 断开/超时后提前释放未结算工作额度 | 2 | H29、H30 |
| 同时去掉接收 timer 和单调接收门 | 3 | H27 |
| 只依赖可能迟到的工作 timer | 1 | H39 |
| 忽略单调 header/接收期限 | 1 | H40 |

另 3 项临时异常注入也经实际 Unix HTTP：工作异常固定 UNAVAILABLE/0 租约；坏内层对象固定 INTEGRITY_ERROR/0 租约；真实读取后发送头/部分字节再抛错，只关闭且不追加 fallback/1 租约。任意私有样本异常文本均不外发。故障/破坏不是新的产品能力或独立审计。

## 5. 剩余依赖与发布边界

- 没有 TCP/公网、TLS、反向代理/双 parser 兼容、HTTP/2、browser/Cookie/CORS、压缩/transfer coding、长连接或真实 MCP；当前 profile 不是一般互联网部署方案。
- 没有真实 Auth/配对/刷新、保护客户端凭据、真实来源/披露核验、写入/审核/历史、幂等 receipt/已用键与独立治理、来源/用户控制、保留删除/备份恢复/迁移。所有既有 9 工具及另外 9 个契约操作保持原状。
- trustedConfig、gateway/限权登录、驱动、时钟、Node/OS 与测试管理员仍属 TCB；binder 不验 JWT。不取消底层 SQL、不原子化最后发送/撤销、不确认客户端收货，也无多进程全局资源/硬实时保证。
- 下一依 G03 推进可靠写入/幂等与独立治理的最小依赖收口，再按适用范围补来源和用户控制，不给旧工具直接开公网；真实来源/期限、云资源/费用及整个 PI-1/R 门禁继续独立处理。

公共源码、合成测试/报告及必要检查点经范围/隐私复核后，限固定 Arena 分支与原 [Draft PR #6](https://github.com/alaxeecc/Alaxee-Personal-Intelligence/pull/6)交付，精确提交/推送状态以 Git/PR 回读为准。没有 Ready、合并、main push、部署、同步、真实记忆/私有检查点再读、模型调用或用户设备操作；PR #4/#5 不变。回退仅本单元审查提交，无持久数据库或真实数据回滚。

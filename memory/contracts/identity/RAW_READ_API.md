# PI-1.11 — 原始请求到认证只读链路

**这是实际运行过的合成安全子系统，不是已经可用的长期伙伴、云服务或真实账号登录。** 本单元把 [PI-1.10 严格 JSON 边界](../memory-api/raw-json/README.md)与既有 [PI-1.6 只读链路](READ_API.md)组合；没有重写前置模块、SQL、冻结 API 0.1 或旧报告。仍属 PI-1/G03，整个阶段未验收。

## 1. 用行为检查，而不只看测试数量

最终目标始终是一位兼具陪伴与助手能力、连续使用获准记忆的伙伴。本轮只验证它将来读取资料前不可绕过的一段边界，不用底层分数证明伙伴体验正确。

| 可观察的行为 / 禁止行为 | 本轮实际观察 | 可执行定位 |
|---|---|---|
| 正常授权的请求能读到完整记录，翻页不混进他人的资料 | 返回临时数据库实际保存的 Record；个人偏好/工程/工具假记录按当前授权返回 | Q01–Q02 |
| 只交一份格式正确的请求，不等于已经登录 | 没有独立身份凭据或凭据无效，`UNAUTHENTICATED`，未租用 gateway 数据库连接 | Q03、Q05 |
| 把 Owner/Actor/session/权限或认证头写进正文，不能冒充身份 | 非契约字段在认证前拒绝；即使签名附加权限 claim 合法，也不能改服务端登记 | Q04、Q06 |
| 入口被撤销后，旧凭据尚未到期也不能继续读 | get、搜索和续页拒绝；收完正文、调用 finish 前撤销也拒绝 | Q07、Q30 |
| 同一个人的另一个受限入口，不自动拥有全部项目权限 | 各 Actor 保持登记项目/Grant；跨 Owner、Actor、独立 session 的旧分页句柄不可借用 | Q08–Q13、Q32 |
| 权限失效不能伪装成“没搜到”，来源未支持不能悄悄删掉 | `FORBIDDEN`、`UNAVAILABLE`、`INTEGRITY_ERROR` 与合法空结果分开；不补元数据、背书或空引用 | Q14–Q17、Q31 |
| 重复键、坏 UTF-8、舍入数字、超预算或未完整读取的请求不能读到前缀 | 认证/租约前拒绝；完整 JSON 到达也须等宿主确认 EOF；块会复制 | Q18–Q20、Q22–Q26、Q36 |
| 写入请求即使契约有效也不能执行；同一 body 不能重复 finish | 其余 9 操作禁用；abort/超限/finish 均终止；并发 finish 仅一次进入受控读取 | Q21、Q26–Q29、Q34 |
| 并发/连接失败不能串身份、泄露诊断或退回旧内容 | 一连接 pool 中混用 raw/分块、A/B 请求仍隔离；错误只有固定 DTO | Q33、Q35；两项异常对照 |

**证据性质：**不是 mock 成功响应。实际字节经过实际 decoder/validator、`jose@6.2.17` ES256 验签、可信假身份登记和真实 PostgreSQL 17.11 限权函数/RLS，再校验输出。身份、密钥、会话和全部数据都是本次生成的合成输入；临时库用完删除。没有调用模型、真实 Auth、用户设备或真实记忆，没有两台真实客户端。Q 场景只为安全链路提供实证，不能将未来 M01–M10 产品情景改成已通过。

**不能过度解释“另一个入口”：**这里指使用另一组独立登记身份/session 的请求；不是设备硬件绑定或 Bearer 防盗。拿到仍有效的同一 Bearer 就是冒用同一会话，当前没有配对、设备凭据保管、刷新、失窃检测或真实 Client 管理。最终产品也不会把陪伴与助手拆成两个身份角色；权限隔离与伙伴身份连续性是不同问题。

## 2. 最小组合接口

实现：[raw-read-api.mjs](raw-read-api.mjs)；测试：[raw-read-api-test.mjs](raw-read-api-test.mjs)。

```js
import { createRawReadApi } from './raw-read-api.mjs';

// 仅可信宿主提供：固定 issuer/audience、公钥 JWKS、限权 connect 等。
const api = createRawReadApi(trustedConfig);
const response = await api.dispatch(rawBytes, authorization);

// 或逐块；此示意没有创建 HTTP 服务，不是可直接部署的路由。
const body = api.createBody();
const receiving = body.write(chunk);
// 宿主核实完整 EOF、前序 write 均成功后：
const chunkedResponse = await body.finish(authorization);
// 未完成/取消则 body.abort()；不是 finish 之后的读取取消接口。
```

- `dispatch` / `finish` 返回 **API 0.1 response envelope 的 Promise**，不是 `{valid,request}`、HTTP Response、状态发送或新 View。只开放 `knowledge.get` / `knowledge.search`；不暴露内部 parsed dispatcher，不接受请求指定的身份/回调。
- `write` / `abort` 是原 decoder 的同步本地结果。`write.valid=true` 仅表示还在收集，`authorization_granted=false`，不解析/认证/租连接；失败包含固定诊断与 `response`，宿主应停止接收。即使忽略首次失败，后续 finish 也只失败，不处理成功前缀。
- 凭据只在 `dispatch` 或 **finish 时**作为独立参数传入，不从正文取，也不在 body 创建/分块时缓存。finish 先同步终止 decoder，再进入异步认证；无凭据的失败也消耗本 body，不能补凭据重试它。新建 body 的只读重试不是本单元的幂等 receipt 或全局防重放。
- abort 只取消尚未 finish 的收集；finish 开始后返回 `BODY_STATE_INVALID`，**不会取消已开始的数据库读取或召回已经发布的对象/字节**。未实现 AbortSignal、网络断连处理、流式响应或最终发送 gate。
- 原限制原样继承：262144 实际 raw bytes、20000 值节点、深度 0..32、每容器 128、字符串/键名 16384 code points；完整 envelope 计入，更小 Schema 限制继续生效。完整输入只快照一次、分块固定容量，不用 `JSON.parse` 替代原字节边界。数值仍按最短十进制往返规则，不是任意精度。
- 格式/重复键/预算/版本失败完全沿用原 decoder 的无关联固定 envelope，`request_id/operation=null`；不返回其本地 diagnostic。通过完整请求校验后，禁用操作、身份/权限/游标/存储错误才可关联请求。未知版本仅在其余形状可识别时为 `UNSUPPORTED_VERSION`。
- 每次仍经过既有真实 verifier → 注册 Owner/Actor/session → 当前 Grant/scope/用途/目的地 → 完整 Record/epoch/事务清理/COMMIT。新外层还验证完整 exchange；内层异常为固定 `UNAVAILABLE`，损坏/错关联输出为 `INTEGRITY_ERROR`，不透传异常正文或 fallback。

正文被正确接收不代表敏感信息已过滤，更不代表获得存储、模型外发或工具权限。当前读库仍不支持非空 Source/Evidence/verification_at，**整条 `UNAVAILABLE`**；未接入独立 Knowledge View，不能摘其 Record 绕过旧协议。

## 3. 实际验证与检错证据

预先检查 node/git/gh/rg 与 native 文件存在，审查 runner、harness、SQL 与唯一非 sample commit-msg hook 后，实际运行：

```sh
NODE_DISABLE_COMPILE_CACHE=1 NODE_OPTIONS= node scripts/verify_pi111.mjs --report docs/verification/pi111-validation.json
```

- [机器报告](../../docs/verification/pi111-validation.json)：退出 0；运行器 UTC **2026-11-18T03:56:30.275Z–03:57:17.532Z**；Arena Linux x64、非 root、Node v22.22.3；PG 17.11/170011、TCP 空、fsync/synchronous_commit on。
- **Q01–Q36 正式 36/36**；fail/cancel/skip/todo 均 0；首次完整运行即通过，没有虚构先失败或删除测试。**13 项 runner 对照单列**，不与前置 J/R/I/D/P/V 套件相加，不当产品完成百分比。
- [runner](../../scripts/verify_pi111.mjs)只复制 **25 个命名公开输入**，13 个 `.mjs` 语法检查；复用原 22 个开发包，3 对 package/lock 不变，**没有安装/升级/运行 vendor lifecycle**。25 个源/副本、22 个 manifest、313 个依赖 JS/MJS/CJS/JSON 分发文件及 3 个 native 文件前后指纹相同。313 包括未执行测试/配置，不是覆盖率或供应链安全审计。
- 4 项实际 Node 发现/汇总检查覆盖空发现、错误数量、故意断言失败、skip；重复 literal ID 另做库存检查，不冒充运行时重复发现。
- 6 项临时副本破坏的结果如下；指定方法须实际 `ERR_ASSERTION`、引擎正常、完整方法发现且无取消/skip，不能以启动错误充数。

| 临时破坏（均已还原） | 实际失败方法 | 必须命中的断言 |
|---|---|---|
| 取消 raw 解码重复键门 | 1 | Q18 |
| 绕过真实签名验证 | 1 | Q05 |
| 同时取消 binder 与当前会话检查中的撤销条件 | 2 | Q07、Q30 |
| 取消 cursor 身份/完整参数绑定 | 4 | Q09、Q10、Q11、Q13 |
| 同时取消外层/既有只读操作门 | 2 | Q21；另 Q34 也失败 |
| 取消累计分块字节门 | 1 | Q26 |

另外两项异常注入分别在 raw/分块路径验证：内层抛私有样本异常得到固定 `UNAVAILABLE`（0 租约），内层读成功后返回错 request_id 得到固定 `INTEGRITY_ERROR`（共 2 租约）。都是独立检错对照，不计入 36 方法。

子进程使用白名单环境，不继承 PG/云凭据/代理/HOME/NODE_OPTIONS；临时签名材料仅在内存，DB 只经自有 0700 Unix socket，未开 TCP 或公共端口。实际临时库/进程/runner 副本已正常清理。没有重跑未修改的旧套件或改写它们的报告。

## 4. 尚不能承诺 / 后续依赖

- 用户现在仍不能登录这个模块、把真实聊天存进云端或换设备与伙伴连续交流；没有新增可交互产品页面。当前得到的是将来读取入口的可复用安全组合和实际合成行为证据，不是单一伙伴体验验收。
- 没有 HTTP/framing/Content-Length/Transfer-Encoding/content encoding/解压/媒体类型/TLS、真实 EOF 判定、慢客户端/并发/全局资源治理或 MCP wire。宿主不可对未核实 EOF 提前 finish；本库不是防恶意同进程代码/Proxy/全局原型污染的沙箱。
- trustedConfig、gateway 进程/限权登录、时钟、驱动和合成管理员仍属 TCB；DB binder 不验 JWT。库接受宿主 connect 工厂，不能把其存在当成资源隔离或真实库连接许可；runner 本身仅连接新建假库。
- 原 SQL gate/COMMIT 不能证明最终网络发送与撤销原子化。来源/派生约束、真实登录、写入/幂等/独立治理、用户控制、删除/保留、备份恢复/迁移、真实客户端/Windows、模型与伙伴体验均未补全。
- 继续按 G03 依赖补**受限传输适配与故障边界**，再推进写入/幂等/独立治理和适用来源控制，不给旧工具加公网端口；C 项真实来源/保留/资源/费用、整个 PI-1/R 门禁继续独立处理。

回退只涉及本单元源码/文档的后续审查提交，没有持久数据库变更或真实数据可回滚。仍在固定 Arena 分支、原 [Draft PR #6](https://github.com/alaxeecc/Alaxee-Personal-Intelligence/pull/6)，未转 Ready、合并、部署或同步；PR #4/#5 不变。当前检查点见 [PROJECT_STATE](../../PROJECT_STATE.md)。

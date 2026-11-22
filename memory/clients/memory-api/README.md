# Memory API 0.1 调用器（Node.js）

**已实现调用端代码；不是已经上线的记忆服务。** 用户已确认继续云端主线、通过统一 API 复用记忆，并要求减少重复方案／验证。本单元直接复用[既有 API 0.1](../../contracts/memory-api/README.md)、校验器、严格 JSON 解码与 Node 原生 `fetch`，没有新造 TLS／数据库驱动，也没有新增依赖、修改原契约或运行云实验。

外部调用保持 `POST /memory/v0.1/dispatch`，不因内部后端选 Supabase HTTPS／RPC 就把数据库接口或特权密钥交给客户端。一个稳定入口可以承载不同操作，不等于一把永久密钥授权所有设备／全部记忆；服务端仍须核实当前 Owner／Actor／Client／session、用途、作用域、目的地与撤销。

## 使用与返回值

需要 Node.js 22+，以及[契约包](../../contracts/memory-api/package.json)已有锁定依赖。初版复用已安装依赖；本次 1 MiB 兼容单元在发现依赖缺失并取得有界恢复批准后，仅恢复三份既有 lock 的九个必要包，未升级或改 manifest／lock，详见[共享解码器验证](../../contracts/memory-api/raw-json/README.md#5-复现与实际证据)。当前模块依赖仓库内公开 Schema／manifest 的读取，不是独立发布的 npm 包，也不是浏览器／手机／MCP SDK。

```js
import { createMemoryApiClient, MemoryApiClientError } from './clients/memory-api/client.mjs';

// 由可信宿主提供获准的服务 origin、当前 access token 和合法 API 0.1 请求。
// 当前没有已部署地址；不要填 Supabase 数据库 URL 或 service-role key。
const api = createMemoryApiClient({ origin: trustedMemoryServiceOrigin });
try {
  const result = await api.dispatch(request, { accessToken: currentAccessToken });
  if (result.status === 'error') {
    handleServiceError(result.error.code); // 不把错误当空结果，不自动重试。
  } else {
    handleValidatedReply(result); // delete 的 202/accepted 不是全部擦除完成。
  }
} catch (error) {
  if (!(error instanceof MemoryApiClientError)) throw error;
  showClientFailure(error.code, error.submission); // 不显示“已保存”。
}
```

工厂不自动连接；每次 `dispatch` 显式提供原始 JWT 字符串，可另传 `AbortSignal`。调用器只检查安全的 Bearer 传输形状，不验签／登录／配对／刷新，不把 token 写入知识 JSON、日志、文件或客户端常驻配置。令牌仍短暂存在调用栈和 fetch 实现内，不承诺 JS 内存安全擦除；取得和保护真实令牌是后端／宿主的独立职责。

- 请求先按原契约校验并快照，之后不因调用方修改而换掉正文或幂等键。未知控制字段／无效请求在传输前失败；不代用户补 Owner、授权、默认作用域、请求 ID 或幂等键。
- 全部十一种既有请求／响应形状都能传输校验，**不表示后端十一种操作已实现或获准启用**；也不放开原只读服务禁用的九个操作。候选创建、审核确认与删除仍遵循原业务语义。
- 每次调用最多调用一次配置的传输；不自动重定向、重试、刷新、轮询、另换 origin、换键或降级本地文件。原生 fetch 使用 `redirect:error`、`credentials:omit`、`cache:no-store`、无 referrer；不从请求或模型输出接受 endpoint／附加头。
- 只接收选定 endpoint 的完整响应、JSON 类型、无压缩且带 `Cache-Control: no-store`；按流累计原始 bytes，等 EOF 后才解码。复用原严格 UTF-8／重复键／数字精度检查，核对 Schema、HTTP 状态、request ID／operation／目标／版本。合法未关联网关错误保持未关联；不借本次请求字段伪造服务端确认。
- 返回深冻结的原 API DTO。合法服务错误保持 `status:error`；本地错误另抛 `MemoryApiClientError`，不扩展 API 0.1 的 wire 错误枚举或携带原异常／正文／令牌。

## 失败与本轮明确限制

| 内容 | 实际保证／边界 |
|---|---|
| `submission:not_sent` | 本次调用在配置／预校验或传输前已停止；不代表过去同键调用从未执行 |
| `submission:unconfirmed` | 已调用传输，断网／超时／中止／坏响应无法证明远端未提交；不宣称回滚、不清 pending、不自动重发或换键 |
| 完整有效成功 DTO | 只表示收到符合契约的服务回复；不是 SDK 独立验证了当前权限、数据库持久性／幂等或恢复完整性 |
| 字节预算 | 请求仍为 **262144 bytes**；响应已与契约对齐到 **1048576 bytes（1 MiB）**，仅使用共享核心的固定响应入口。声明长度只接受无前导零的 1–7 位十进制正整数且不得超限；缺失时仍累计实际 bytes，有声明则在 EOF 核对实际长度。超限 `RESPONSE_TOO_LARGE`、不匹配 `INVALID_RESPONSE`；不截断、删项或放宽树／字符串预算，不接受调用方指定容量 |
| 期限／取消 | 传输与接收共用默认 30 秒绝对期限，可信配置允许 1..60000 ms。使用取消信号、定时器与单调检查，迟到结果不发布并尝试取消流；不强制远端 SQL 回滚，也不抢占阻塞 JS 或保证任意自定义传输真正停止 |
| 其他边界 | 每调用的 bytes／期限约束，不是进程级并发／CPU／内存沙箱；fetch 的标准化 Headers 不是原始入口完整性证明。配置、原生 fetch／依赖、时钟和同进程代码仍属可信基础 |

客户端只调用受控 Memory API，不直接连接 Supabase Data API、创建数据库或改变认证／RLS／函数权限。官方 HTTPS／RPC 后端仍须完成真实身份／角色、入口、事务 ACK、治理与恢复的适配；此单元没有以 mock 把这些缺口记成通过。新资源、费用、真实数据、部署和 PI-2 仍分别守原门禁；Start／个人网站不变。

## 本次固定 1 MiB 响应验证

现已从共享核心选择固定 `RESPONSE_LIMITS`／`createResponseJsonDecoder()`，原请求导出仍是 256 KiB；两者都不能由配置传入任意限额。Content-Length 同时放宽到**有界七位数字**而非只修改容量常量；严格 EOF、声明／实际长度、UTF-8／重复键／数值词法、结构预算、DTO／交换检查和期限／取消／不重试逻辑不变。

Node v22.22.3；在无业务／凭据环境的白名单子进程中实际执行（完整环境和六项语法命令见[共享验证记录](../../contracts/memory-api/raw-json/README.md#5-复现与实际证据)）：

```sh
node --import ./contracts/identity/supabase-es256/network-guard.mjs \
  --test --test-concurrency=1 --test-reporter=tap --test-timeout=10000 clients/memory-api/client.test.mjs
```

**C01–C18：18 passed／0 failed／0 cancelled／0 skipped／0 todo，exit 0，780.106475 ms**；stderr 0，signal/error=null。C14 实际 get/search DTO 各超过 1,000,000 bytes，以跨旧上限分块流核对有七位长度／无长度两条路径；C15 在旧上限后放重复转义键／精度反例／坏尾部；C16 保持大 JSON 无 EOF 的不发布／超时；C17 核请求仍拒绝 >256 KiB；C18 核非规范／不匹配／超限声明。原 C09 的精确边界／一 byte 超限现在对应 1 MiB，而不是只验证小前缀；其他原方法保留。

共享请求／响应方法、RPC 方法均各自单列，不混加历史结果；本次只跑四份直接相关测试，不运行历史完整 runner、无关绿套件、PG／RCD 或 CI。仅注入合成 fetch／流，无真实服务、业务云账号／JWT、数据库或部署。容量变大最多是传输兼容，不能证明权限、持久化或远端取消。

## 初版实际验证（历史；C01–C13）

以下为初版原时点，非本次 1 MiB 单元新跑的命令／成绩。确认 Node 命令存在后，在仓库根执行：

```sh
NODE_OPTIONS= NODE_DISABLE_COMPILE_CACHE=1 node --check clients/memory-api/client.mjs
NODE_OPTIONS= NODE_DISABLE_COMPILE_CACHE=1 node --test --test-reporter=tap --test-timeout=10000 clients/memory-api/client.test.mjs
```

一次定向运行：**C01–C13，13 passed／0 failed／0 cancelled／0 skipped／0 todo，exit 0**。覆盖正常 DTO 与每次授权、快照、无效输入不发送、服务错误、关联／版本／状态、媒体／地址、严格 JSON／有界流、网络故障、超时／取消和不提前发布。

测试仅注入 `fetchImpl` 与合成 `Response`／流，复用十一组公开契约例子；没有调用原生 fetch、启动监听、数据库、真实 JWT／JWKS、账号、记忆或云目标。超时的迟到／挂起流是明确注入，不是平台故障率／TLS／云端恢复证据。不运行旧 suite、不新建 runner／机器运行报告、不累加旧成绩；原执行源／SQL／包锁／历史报告保持原状。

交付只有本目录三个文件与根 [PROJECT_STATE](../../PROJECT_STATE.md)。回退只涉及本次审查提交，没有数据库／真实记忆可回滚。下一仍沿已确认云端主线落实官方后端适配，集中处理真正需要改变权限／资源的决定，不重新选云端／本地或用另一个调用器代替后端。

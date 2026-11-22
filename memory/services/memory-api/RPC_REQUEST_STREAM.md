# RPC 读取后端：固定容量的分块请求接入

**已实现既有 RPC 后端的进程内分块入口，不是新 HTTP 服务或托管接通。** 用户已明确持续委托普通开发、技术判断、针对性验证与同分支 Draft 交付，不再为普通步骤重复索取批准。本单元沿 G03，把已有的严格请求 collector 接到同一个 RPC 读取执行路径；不改变云端主线、业务操作或认证／授权规则。

父提交为 `0135ccf25d0f5eb0b2eb0d382ff2bd5a3ae07d39`（固定响应 1 MiB 已独立交付）。本单元只改 [rpc-backend.mjs](rpc-backend.mjs)，新增 [rpc-request-stream.test.mjs](rpc-request-stream.test.mjs) 与本说明，并更新模块 README／PROJECT_STATE。原 RPC 测试文件、原 decoder／request adapter／validator、身份／SQL／registry／RCD、依赖与 lock 均不改。

## 1. 为什么做这一步

原 `dispatch(bytes, authorization, options?)` 只接收宿主已经收完整的字节。未来宿主不能先用无界 body-parser 收完，再调用这个有界接口；也不能把“JSON 已经闭合”当成 HTTP 正文结束。

新增 `backend.createBody()` 直接复用原 [createMemoryRequestDecoder](../../contracts/memory-api/raw-json/request.mjs)，让宿主能逐块限额／复制，并且**在明确 finish 前绝不验签、取得凭据或调用 SDK**。它不是另一个调用器、parsed-object 分发旁路或可注入的认证回调。既有 HTTP/1.1 factory 仍绑定旧只读实现，本次没有改它，更没有借它的历史 HTTP／PG 证据声称新 RPC 已接上网络。

## 2. 接口与状态

原 `dispatch` 的签名、完整字节语义与结果不变。工厂额外返回 `createBody()`；工厂和每个 collector 都冻结。

```js
const backend = await createReadRpcBackend(trustedConfiguration);
const body = backend.createBody();

// 宿主负责接收期限、连接／collector 数量和原始 HTTP framing；本接口不读头。
const part = body.write(chunk); // 立即限额并复制精确 Uint8Array／Buffer。
// part.valid=false 时停止接收，用 part.response 的固定错误，不继续 finish 求成功。

// 仅当宿主已经独立确认完整 EOF／未中断／实际长度等全部通过后：
const dto = await body.finish(authorization, { signal });
// 接收阶段中止则调用 body.abort()，不把合法前缀送给后端。
```

| 方法 | 精确含义 |
|---|---|
| `write(chunk)` | 固定请求 **262144 bytes**，按累计原始 bytes 限额，先验证 byte profile 再复制；成功只有 receiving／authorization_granted:false，不返回请求／响应成功 DTO |
| `finish(authorization, options?)` | **同步消费 decoder 的单次 finish 后**进入同一个私有 RPC 执行路径；authorization 到这一步才提供，不在接收时缓存。options 与原 dispatch 一样仅可有 `signal` |
| `abort()` | 丢弃已收的合法／部分前缀；继承原 BODY_ABORTED 诊断和未关联 INVALID_REQUEST 提示，不执行后端 |

- `finish`、`abort` 或坏块／超限后均终止；后续 write／abort 为 BODY_STATE_INVALID，后续 finish 只返回未关联 INVALID_REQUEST。即使第一次 finish 仍在等待 SDK，也不能重用 collector 发送第二次。
- 坏请求不借未接纳的 ID／operation 关联。`write` 的 diagnostic／http_status／authorization_granted 是原进程内结果；宿主不能把整个内部结果当成 wire envelope，只能按既有契约处理 `response`。
- UTF-8／转义／键名／数值可跨任意分块；输入块可立即复用。原 fatal UTF-8、重复键／数值精度、节点／深度／成员／字符串、冻结与清理全部继承，**没有自行重写 parser、重新序列化后掩盖坏词法或扩大请求预算**。
- 原请求／响应配置仍分别为 **256 KiB／1 MiB**，没有可由调用方指定的容量；新增方法不接收 endpoint、headers、credentials 或解析后的请求。

## 3. 执行与容量：不是两套后端

完整字节和分块入口只在严格解码的方式上不同，之后共用同一个私有 `dispatchDecoded` 和同一个 `active` 计数。静态逐字比较确认原解码后执行体只移动／缩进，没有更改其逻辑：

1. 原合法 get/search 门；另外九操作在身份／凭据／HTTP 前仍拒绝。
2. 原默认关闭、options／signal／maxInFlight 与身份检查；接收期间令牌过期，在 finish 验签时拒绝，不能沿用先前身份结论。
3. 原凭据按次取得、一次 SDK 调用、响应完整严格校验／1 MiB 容量、交换与发布前身份复查。
4. 原绝对工作期限从 dispatch／finish 开始、包含该次严格解码；取消／超时只停止本地等待／发布，不证明远端取消／rollback，也不自动重试。
5. 原本地执行 Promise 实际结算前不释放容量。流式 finish 占满时，完整 dispatch 和其他 finish 都不能另开一套额度；超时后仍挂起的本地 fetch 继续占用，迟到 body 尝试取消。

**接收阶段不在该工作期限／in-flight 计数内。** 每个 collector 自身有固定内存预算，但无限新建 collector、无限空块／慢速接收仍须由宿主的连接／collector 准入与绝对接收期限控制。库没有 timer／HTTP parser／全进程配额，不是针对同进程恶意 JavaScript 的沙箱。`body.abort()` 在 finish 后不能取消已经开始的工作；异步取消需在 finish 提供 AbortSignal，仍不代表远端回滚。

手动调用 finish 本身**不证明网络 framing／EOF**，也不验证 rawHeaders、重复头、Content-Length／Transfer-Encoding、代理／TLS／来源。本单元没有实现 listener、浏览器入口、CORS 或自动配置发现；不能把标准化 Request／Headers 或本次纯分块测试冒充原 PI-1.12 的原始 wire 验证。

## 4. 本次实际验证

使用现有九个锁定包，**没有安装／升级、manifest／lock 变化或依赖替换**。Node v22.22.3；两个白名单子进程均预载原网络 tripwire，测试 after hook 各断言网络尝试 0（不是 OS 沙箱）。真实使用官方 SDK、原严格 parser／validator／jose；仅 HTTP 与宿主凭据形状注入，用户签名／公钥为进程内合成，未访问真实账号或把私钥写入文件。

仓库根实际参数／环境如下；同环境分别对 `services/memory-api/rpc-backend.mjs` 和新测试执行 `/usr/local/bin/node --check <file>`，两项 exit 0：

```sh
for file in services/memory-api/rpc-backend.test.mjs services/memory-api/rpc-request-stream.test.mjs
do
  env -i PATH=/usr/local/bin LANG=C.UTF-8 TZ=UTC NODE_OPTIONS= NODE_DISABLE_COMPILE_CACHE=1 \
    /usr/local/bin/node --import ./contracts/identity/supabase-es256/network-guard.mjs \
    --test --test-concurrency=1 --test-reporter=tap --test-timeout=10000 "$file"
done
```

| 本次方法 | pass / fail | TAP duration_ms |
|---|---|---:|
| R01–R21：执行路径提取直接影响的原 RPC 方法 | 21 / 0 | 1124.000125 |
| RB01–RB14：新增分块组合方法 | 14 / 0 | 631.859369 |

各只一轮，**exit 0，cancelled／skipped／todo／stderr 全0，signal／error=null**；ID／数量精确核对，公开输入／依赖 manifest 前后指纹不变。不是沿用父提交的 RPC 成绩，也不与历史方法／内部输入数相加。

新方法覆盖：惰性／冻结与无 parsed 旁路；get/search 的 UTF-8／转义切点与块复用；单字节／完整 JSON 无 finish 的零外发；abort／overflow 后前缀不发布；精确256KiB／多1byte；并发重复 finish 单次消费；坏 UTF-8／重复转义键／数值精度／BOM／截断／额外文档；九操作仍关闭；disabled／身份／options／预取消／坏字节 profile；接收期间过期；与完整 dispatch 共用容量、超时后的迟到结算；AbortSignal 不重试；交错 collector 不串请求／凭据；大于1,000,000-byte DTO 完整冻结返回及旧上限后失真词法仍拒绝。

未运行未变化的 client／raw／response suite、旧完整 runner、PG／Miniflare／RCD／CI、真实 HTTP／账号／数据库或部署；没有读取／哈希 data/ 或重建历史证据。此前 RCD 的范围事件保留，不被本单元无 data 读取改写。

## 5. 交付与下一依赖

仅当前固定 Arena 分支的独立提交、普通 push 和原 Draft PR #7 新单元记录；不修改原 PR 正文／旧评论，不 Ready／merge／部署。无数据库迁移或持久业务数据，撤回本单元仅影响新增进程内分块入口；原完整字节 API 保持。

接下来继续按持续委托自主完成云端主线内有实际依赖的普通开发与复审，不再逐个步骤要批准。真实账号／凭据、费用／资源或生产发布等敏感操作仍集中说明，不把本次开发委托解释为删除保护／准入条件。完整宿主的可信 framing、接收／连接准入以及实际托管身份／当前授权／恢复仍需真实证据；本次不新增宿主平台或假称云端已可用。

[模块 README](README.md) · [当前状态](../../PROJECT_STATE.md) · [原严格请求边界](../../contracts/memory-api/raw-json/README.md)

# PI-1.10 — 原始 JSON 严格有界解码与请求预校验

**离线库，不是 HTTP 服务或新 Memory API 版本。** 为 [G03](../../../docs/architecture/PERSONAL_INTELLIGENCE_SYSTEM_ARCHITECTURE.md)补上原始字节到已解析请求之间的边界，复用冻结的 [API 0.1](../README.md) 校验器。没有路由、监听端口、认证、数据库、操作分发或真实数据入口；不把旧九工具直接暴露给网络。

前置：[PI-1.6 parsed get/search](../../identity/READ_API.md)、[保护规格](../../../docs/architecture/PI_1_3_DATA_PROTECTION.md)、[T-01/准入](../../../docs/architecture/PI_1_3_RELEASE_GATES.md)。当前工作与权限见 [PROJECT_STATE](../../../PROJECT_STATE.md)。

## 1. 文件与返回值

| 文件/入口 | 职责 |
|---|---|
| [decode.mjs](decode.mjs) — `decodeRawJson(bytes)` | 有界字节快照、fatal UTF-8、完整单文档 JSON、重复键与数值词法检查；成功返回深冻结的 `value` |
| `createRawJsonDecoder()` | 同步 `write(chunk)` / `finish()` / `abort()`，固定容量收集；只在显式 finish 解码 |
| [request.mjs](request.mjs) — `decodeMemoryRequest(bytes)` / `createMemoryRequestDecoder()` | 上述边界后复用原 `validateRequest`；成功仅返回深冻结的 `request`，失败提供固定契约错误 |
| [fixtures.mjs](fixtures.mjs)、[test.mjs](test.mjs) | 纯公开合成输入；J01–J48，不读取运行数据 |
| [verify_pi110.mjs](../../../scripts/verify_pi110.mjs) / [机器报告](../../../docs/verification/pi110-validation.json) | 固定输入副本、严格发现/汇总、实际源码破坏及异常注入、指纹/清理 |

所有结果均有 **`authorization_granted:false`**。`valid:true` 仅表示字节/JSON/请求形状通过，不表示已认证、来源可信、允许保留/读取/写入或可发布。十一种契约请求形状都能预校验，不等于启用十一种操作；没有 `dispatch` 回调或可注入业务处理器。

`http_status` 是给未来传输适配器的错误映射提示，**不是实际发送的 HTTP 状态**。`diagnostic`、`valid` 和 `authorization_granted` 是进程内开发结果，不是 API 0.1 envelope 的新增字段。未来适配器只能按审核后的映射发送 `response`，不能直接序列化整个内部结果。

## 2. 字节、JSON 与预算

只接受本 realm 的精确 `Uint8Array` 或 Node `Buffer` profile，按视图 offset/length 读取；不接受已解析对象、字符串、DataView、其他元素类型、子类/跨 realm、detached 或 SharedArrayBuffer。用内建 brand/getter 验证，不读取调用方自定义的 `.length/.buffer/iterator`；改原型不能把宽数组或共享存储伪装成字节快照。这是窄输入接口，不是同进程恶意 JavaScript/全局原型沙箱。

| 边界 | 固定上限/规则 |
|---|---|
| 原始请求 | **262144 字节（256 KiB）**，先检查再复制/UTF-8 解码；空白、转义原文全部计入，不靠重新序列化估算 |
| 值节点 | **20000**，包括完整 envelope、对象/数组和 primitive；键名不另算值节点 |
| 深度 | 根为 **0**，最大 **32**；不是仅 payload 深度 |
| 每个对象/数组 | 最多 **128** 个成员/元素；请求专用字段再受原 Schema 更小预算约束 |
| 字符串/键名 | 解码后最多 **16384 Unicode code points**；原 Schema 的 title/query 等更小上限仍有效 |
| 编码 | fatal UTF-8；不接受 overlong、代理项编码或替换字符解码；BOM 不自动移除，文档首 BOM 拒绝 |
| 字符与语法 | 拒绝 NUL/未配对 surrogate、无效转义、注释、尾逗号、非 JSON 空白、截断和多个文档 |

重复键在**每个对象内按解码后的完整名字**判断，`a` 与 `\u0061`、实际 emoji 与 surrogate pair 转义等价。无 last-wins，也不先用 JSON.parse 丢掉重复项再校验。大小写和组合/预组合 Unicode 不归一；不同对象的同名键不冲突。`__proto__`、`constructor`、`toJSON` 仅用 defineProperty 建成普通 own JSON 数据，不执行 setter、改原型或删除/改名。

上述容器/键名限制是新解码器的有界输入 profile，不改写 API 0.1 Schema 或旧已解析入口。超限拒绝，不裁剪、不补默认/null，不 trim 字符串或重写时间/作用域。

### 数值精度的确切含义

先检查 JSON 数值语法，再转为有限 Number；任何转换结果为不安全整数都拒绝。其后将原始十进制与该 Number 的 **JSON.stringify 最短往返表示**做数学十进制规范化比较：

- `0.1`、`1.2500`、`1.00e0`、`1000e-3`、安全整数可接受；末尾零与指数写法不同不算精度损失。
- `1.0000000000000001`、`0.10000000000000001`、`9007199254740990.9` 等静默舍入拒绝；溢出、非零下溢到 0、不安全整数也拒绝。大于安全整数范围的有限整数，包括 `1e20`，不因 Number 有限就放行。
- `5e-324` 是可接受的最短 subnormal 表示；被舍入到它的另一个十进制词法不会自动通过。正负零接受，JS 中保留 `-0`；未来 JSON.stringify 会将它写为 `0`。
- 这不是任意精度十进制运算，也**不要求 0.1 在 IEEE-754 中精确可表示**；不是保留所有 token 拼写的 lossless AST、RFC 8785 实现或幂等摘要。领域高精度值仍应使用有声明类型的字符串。
- 系数首尾零用线性索引扫描，不用可反复回溯的尾零正则或巨型 BigInt 幂。原始字节预算限制词法工作量；这不等于进程 CPU/RSS、运行时 Number 实现或服务吞吐的硬保证。

## 3. 分块状态与失败边界

`write` 每次先验证 byte profile 和**累计实际字节数**，再复制。首个非空块时惰性分配一个 256 KiB backing buffer，不保存随块数增长的片段列表；调用方可以立即复用/修改输入块。UTF-8、转义、数字或属性名可跨任意分块，只有 `finish()` 才解析整份内容。

- `write` 成功只返回 `{valid:true,state:"receiving",authorization_granted:false}`，不提前发布一个看似完整的 JSON 前缀。
- 完整、可信 EOF 才调用一次 finish；超限/坏块、finish 或 abort 后均终止，后续调用固定 `BODY_STATE_INVALID`，不能返回缓存的已接受请求或复活前缀。
- 截断/额外文档/无效尾部 UTF-8 失败；abort 即使已有完整合法 JSON 也不接受。终止时覆写本 collector 的 backing buffer 并释放引用；**不承诺 JS 字符串/其他副本的安全擦除**。
- 宿主仍必须验证真正的流结束/aborted/error 与 HTTP framing，限制 Content-Length/Transfer-Encoding 冲突、压缩/解压、时间、速率、并发和连接；不要先由无界 body-parser 收完整请求再调用本库。此处不读取 header，不支持/声称已验证 gzip 或网络背压，没有定时器或异步读取器。

每个 collector 的收集容量有限，不是全进程内存上限；finish 还会产生有限快照/文本/对象树。无限新建 collector、空块调用或慢客户端的全局资源控制属于未来宿主。

## 4. 固定错误与冻结契约

| 情形 | 内部 diagnostic | 对外 `response.error.code` / 状态提示 |
|---|---|---|
| 输入 profile/原始字节超限/UTF-8/语法/重复键/数值/字符串/树预算/状态/abort | 固定 `RAW_INPUT_INVALID`、`RAW_BYTES_EXCEEDED`、`UTF8_INVALID`、`JSON_SYNTAX_INVALID`、`DUPLICATE_KEY`、`NUMBER_INVALID`、`STRING_INVALID`、`LIMIT_EXCEEDED`、`BODY_STATE_INVALID`、`BODY_ABORTED` | `INVALID_REQUEST` / 400；retryable=false |
| 原 API Schema/语义拒绝 | `SCHEMA_INVALID` / `SEMANTIC_INVALID` 等固定原诊断 | `INVALID_REQUEST` / 400 |
| 字符串 api_version 不受支持，但换成 0.1 后其余完整 envelope/已知 operation 结构语义全部合法 | `UNSUPPORTED_VERSION` | `UNSUPPORTED_VERSION` / 400 |
| 解码器/validator 意外异常 | `DECODE_UNAVAILABLE` / `VALIDATION_UNAVAILABLE` | `UNAVAILABLE` / 503；retryable=true |

所有预接受失败 `request_id:null, operation:null`；不从部分、重复、坏类型或未支持版本中提取关联，不回显正文/键名/ID/字符位置/数量/栈/Ajv 错误。未知 operation、附加权限字段或不合法 envelope 仍是 INVALID_REQUEST，不因带了另一个 api_version 就优先伪装成已识别请求。合法空搜索需真实授权/执行；本库不会用空数组掩盖失败。

原 validator、Schema、operations、fixtures、package/lock 均不改；本库也不计算来源/独立确认或 Knowledge View。不能通过预校验启用 PI-1.6 非空 Source/Evidence/verification_at，不能将 [PI-1.9 View](../knowledge-view/README.md) 摘成旧 Record 绕回旧 API。

## 5. 复现与实际证据

先审阅脚本并确认 Node 22+ 存在；从仓库根运行：

```sh
command -v node
NODE_DISABLE_COMPILE_CACHE=1 NODE_OPTIONS= node scripts/verify_pi110.mjs --report docs/verification/pi110-validation.json
```

本轮复用既有 `ajv@8.20.0`、`ajv-formats@3.0.1` 与四个锁定传递包，**没有安装/升级或改锁文件**。缺依赖的新环境按原 API 包的禁用 lifecycle 安装说明准备，不执行任何历史同步/源码改写脚本。runner 不安装、不下载；只复制十个指定公开文件，显式链接原开发 node_modules，子进程白名单环境不继承 HOME/数据库/云配置/NODE_OPTIONS。六个安装 manifest 的版本及前后指纹有核对，**不是依赖源码审计、hermetic 或 OS 沙箱**。

正式结果：**2026-11-18T03:32:47.081Z–03:32:53.702Z，exit 0**，Arena Linux x64 / Node v22.22.3。**J01–J48 48/48**，fail/cancel/skip/todo 全 0；六模块语法、十个输入/副本及六个 manifest 指纹前后一致，临时副本已删除。不与 PI-1.9、PI-1.8、身份/数据库或内部变体数量相加。

13 项 runner 对照单列：

| 对照 | 实际观察 |
|---|---|
| 空发现、意外数量、实际失败、实际 skip | 独立 Node 进程被严格汇总检查检出 |
| 重复 literal 方法 ID | 库存检查检出；不是执行了一组重复测试 |
| 去重复键门 | 完整 48 方法中 5 失败，指定 J09/J10/J11 实际 ERR_ASSERTION |
| 去十进制精度比较 | 5 失败，指定 J15/J18/J19 实际 ERR_ASSERTION |
| 去原始快照字节门 | 4 失败，指定 J20/J21/J45 实际 ERR_ASSERTION |
| 替换无效 UTF-8 | 3 失败，指定 J05/J41 实际 ERR_ASSERTION |
| 跳过原请求校验 | 7 失败，指定 J28/J29/J31 实际 ERR_ASSERTION |
| 去累计收集门 | 2 失败，指定 J38 实际 ERR_ASSERTION；底层 set 越界也不能冒充正确的请求预算拒绝 |
| 解码器/validator 各注入异常 | 两项临时故障探针分别精确得到无正文的 503 UNAVAILABLE，无异常文本泄露 |

测试中单字节/每个双块切点、精确预算、固定数值表、200 个确定性 JSON 树及 256 个最短数值变体都是这些方法内部输入，不另计方法或覆盖率。

开发中首轮 48 方法通过后，静态复审发现尾零正则潜在反复回溯，改成线性扫描并补满字节预算的长系数反例；未虚构为先失败测试。随后新增 J42 的改原型伪装数组/共享 backing 反例，定向实际退出 1（观察到 JSON_SYNTAX_INVALID 而非入口 RAW_INPUT_INVALID），补内建元素/ArrayBuffer brand 门后保留反例。上述正式完整运行覆盖全部可执行修改；不删除断言、不接受 skip、不重跑未变化旧套件。

## 6. 未做与下一依赖

没有 HTTP 请求/头/状态实际发送、TLS、网络最终发送与撤权原子性、真实登录/配对/刷新、敏感过滤、Grant/来源/Evidence 当前授权、请求路由/写入/幂等 ledger/独立治理、存储/删除/备份恢复/迁移、云端/模型调用、用户电脑/Windows/Cline 验收或伙伴应用。代码不读取真实记忆/私有检查点，不执行任何 payload 文本。整个 PI-1、G03 与 R 门禁未因本单元完成。

下一在 G03 按依赖组合此预校验与受信任认证/受控只读分发，继续验证拒绝路径，再推进完整写入/幂等/独立治理；不能只把解析通过的对象直接交给旧文件工具或无认证端口。来源失效/无权和 View/API 边界保持失败关闭。真实来源、保留政策、资源/费用、服务/部署仍另需决定。

发布前静态检查通过：13 个文本路径（7 新文件/6 状态入口）格式与 0644 模式合格；7 Markdown 的 163 个本地链接（5 锚点）、59 不同目标有效。17 份历史报告、7 份冻结规格及原 contracts/scripts 的 57 个文件与父提交 179a9a6 字节相同；本单元 10 项与 PI-1.9/1.8/1.6 的 14/11/21 项输入哈希分别匹配，两份原文来源、未来 M01–M10 原行与 G01–G08 标识保留。有限公开内容与凭据形状审阅不是秘密/安全审计。

本单元回退仅限审查后的源码/文档提交；没有线上 schema 或运行数据可 downgrade/恢复。源码按固定分支独立提交并更新原 Draft PR #6，不转 Ready、不合并、不部署。

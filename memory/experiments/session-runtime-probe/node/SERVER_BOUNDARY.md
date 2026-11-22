# Node HTTPS 服务器边界补强：仅本地、无数据库

**`LOCAL_NODE_SERVER_BOUNDARY_PASS_NO_DATABASE_CLOUD_NOT_RUN`。这是云端入口候选的本地安全前提，不是部署包、宿主选定或真实服务验收。**

用户在 `node_ingress_local_act → approve_local_boundary_act` 明确允许：在开发沙箱修补限定的 Node 服务器边界、增加无数据库专项验证和必要文档，并在当前固定分支／原 Draft PR #6 交付。不连接数据库，不新增依赖／云资源／费用，不部署或合并。仍属 PI-1 的同一合成入口依赖，不进入 PI-2。

## 1. 方案与核心原则对照

| 决策面 | 本单元的实际选择与边界 |
|---|---|
| 目标与落点 | 让有限请求头在进入原入口前不被 Node 静默裁剪；只在开发沙箱验证。Node 可以是未来云端运行时，不要求用户电脑安装或常开 |
| 推荐与可行替代 | 使用 Node 公开服务器 API，新增不自行监听的工厂，再组装原入口；不复制 HTTP 解析器。仅把数量上限调小仍可能裁剪，忽略重复头会弱化原要求；先换宿主也不能修复此处已复现的 Node 行为 |
| 长期稳定／费用 | 不增加依赖、账号、资源或订阅。字节／接收时间边界继续存在；本地零新增费用不等于未来云端、模型、流量、备份都免费 |
| 可移植性 | 标准 Node HTTPS/HTTP1，无供应商绑定。若宿主先终止 TLS／转换 HTTP，仍需独立等价证明，不能直接把本工厂放到代理后面 |
| 已知与未知 | 本地复现、修补、反例与清理已验证；云端网络／入口覆盖、实际版本／权限／额度、完整 PG 集成、总成本与恢复仍未知或阻塞 |

用户重申的全项目原则继续适用：长期稳定、尽可能免费、云端优先、账号而非某台设备归属；关键模块／阶段先说明推荐、替代、成本与限制，开发后核对实际方案及偏差。已批准范围内自主完成普通开发／验证，实质架构、安全、资源、费用和数据边界另行决定，不靠局部通过数代替选型。

## 2. 复现与实际修补

### 2.1 不是只有外部代理才可能丢失头

正式 B01 使用与原 [Node 测试启动器](test.mjs)相同的服务器选项、真实自有回环 TLS 和分段写入：发送 **1306 个头／5479 bytes（含正文）**，仍低于8192-byte预算；处理器只观察到 **1000 个头**，靠后的重复控制MAC头和 `Forwarded` 不可见。这里是无应用 collector 的本地截断复现，**没有测得生产认证绕过**。

前置探索性复现的5413 bytes使用不同的合成MAC长度／正文；正式报告的5479 bytes以 B01 为准，不相加请求或结果。Node版本为实际运行的v22.22.3；不把观察到的1000推广为所有版本／配置的固定数量。

### 2.2 新增的是服务器工厂，不是另一个应用

[server.mjs](server.mjs)只导入 `node:https`，不调用 `listen()`、读取环境、发现目标、导入应用或建立客户端连接。可信宿主必须显式提供TLS材料与处理器；未来获准组装时，处理器仍为未改动的 [createNodeListener](listener.mjs)。没有新建自启动入口、部署配置或云执行器。

- 在创建解析器／监听之前，以公开 `server.maxHeadersCount = 0` 保留**字节预算内的完整列表**。这不是关闭全部限制：总头预算8192 bytes、头接收2000ms、请求接收3000ms、TLS握手2000ms、检查间隔250ms仍明确设置；原入口32-byte正文／1秒读取边界保持。
- 入口仍负责原精确path／Host／关键头次数／转发头拒绝；不改原比较、不重建规范化前的信息、不信任自报的代理标记。
- 服务器边界选项不可被后续普通属性赋值改写；每socket最多一次请求。可信宿主仍能替换处理器，因此这不是对恶意宿主的JavaScript／OS沙箱。
- 两类 `Expect`、`CONNECT`、`Upgrade` 在进入应用前封闭；无自动100 Continue。解析／TLS错误不输出原始错误。处理器同步／异步抛错时，未发送的准备Cookie被清除并固定拒绝；已经发出的字节不可撤回。
- 不把客户端断开、请求超时或本地socket关闭当作SQL取消／结算，不增加重试、补开连接或未知COMMIT清理。接收期限不是整个处理器的强杀期限。

## 3. 验证结果与证据限制

复现命令（在 `experiments/session-runtime-probe` 中；只用现有Node／OpenSSL和原锁定pg测试依赖）：

```sh
env -i PATH=/usr/local/bin:/usr/bin:/bin LANG=C.UTF-8 LC_ALL=C.UTF-8 TZ=UTC NODE_DISABLE_COMPILE_CACHE=1 NODE_OPTIONS= node node/verify-server-boundary.mjs
```

不得改用根目录 `verify.mjs` 或旧 `node/verify.mjs`：那些runner会启动PG或重写历史报告，不属本次许可。

| 检查 | 最终实际结果 |
|---|---|
| 专用验证 | [test](server-boundary-test.mjs)／[runner](verify-server-boundary.mjs)：B01–B11 **11 passed／0 failed／0 not run，exit0**；3个新源码语法检查 |
| 完整收集与正向对照 | 大量无关头仍完整交付；数量边界与分段写入对照有效。8个正常合成请求进入原入口／原Worker，**仅到测试拦截的连接调用**，不是一律拒绝得到的通过 |
| 拒绝方向 | 12个后置关键／禁用头样本；数量边界的重复MAC；两类Expect、CONNECT、Upgrade；总头超限、头停滞、未完成TLS握手；原正文超限／停滞及带query路径；流水线第二请求；处理器抛错无Cookie／原始错误泄漏 |
| TLS与显式禁用 | 实际回环TLS1.2／1.3对照；原入口显式关闭时保持关闭。不是PG出站TLS、浏览器、云宿主或代理来源证明 |
| 正向运行范围 | **38次自有回环连接、5个服务器、27个处理器启动／结算**；其中包含未完成TLS握手，不能称38个成功HTTPS请求。8次pg connect／end是测试拦截，SQL调用0、实际数据库连接0、外部目标请求0 |
| 一个有界敏感性对照 | 仅在私有临时副本将新工厂的完整收集设置恢复为默认；子进程exit1，B02／B03／B04／B06实际失败。原工作树文件／旧suite未改，该对照不加到11方法或正向请求计数 |
| 原证据冻结 | 4原运行报告的固定SHA及**77原绑定／32唯一输入**核对；连报告在内33个保留路径前后相同。旧14/14、Worker TLS失败及全部旧报告不重跑、不改写、不相加 |
| 清理与隐私 | 正向及破坏对照各自服务器／处理器／客户端和服务器socket归零；拦截器恢复；两个自有0700 HOME与0600临时TLS文件移除。无私钥、MAC、口令、原始请求／错误入报告或Git；不声称其他进程或云端全局静止 |

[独立报告](../verification/node-server-boundary-validation.json)绑定3个新源码，主结果和破坏对照分开；`acceptance_passed`、部署许可、当前性、授权、服务均false。

测试明确替换pg的connect／end／query为拦截器，并用连接守卫只允许已登记自有回环端口。**这不是PG握手、后端关闭、ROLLBACK、未知COMMIT或恢复实验。** 不把原真实PG报告与本工厂的独立测试拼接成已经完成的新全链路集成。连接守卫和源码门禁也不是OS级隔离或独立安全审计。

开发期首次runner把已有非秘密 `.local` 父目录额外要求为0700，实际0755，因而在子测试前停止；未更改父目录。修正为验证其所有者／不可被组或其他用户写入，私有新HOME仍严格0700、TLS文件仍0600。随后自审增加上述一个临时副本破坏对照，重新完成最终11/0/0＋1结果；不累计各轮运行，未降低原入口／PG断言。

## 4. 官方源码依据

固定Node v22.22.3提交 `fdfa0ff0dbaf0fbf4d7d6d89a2ab807f3177fa5c`。前置只读已读相关片段，本轮复核4文件的元信息；不是下载执行供应商源码或证明生产二进制与源码逐字对应。

| 文件／Git blob | 对本单元的意义 |
|---|---|
| [doc/api/http.md](https://github.com/nodejs/node/blob/fdfa0ff0dbaf0fbf4d7d6d89a2ab807f3177fa5c/doc/api/http.md#L1883-L1891)／`559e6e5477380568e2b3651764d6b3615b2a50f4` | 公开maxHeadersCount API及0的含义；不是超额自动整体拒绝的保证 |
| [lib/_http_common.js](https://github.com/nodejs/node/blob/fdfa0ff0dbaf0fbf4d7d6d89a2ab807f3177fa5c/lib/_http_common.js#L53-L68)／`314c298f504d4662f52f48afedd48032f39cb5b4` | 分段／较大头收集达到内部pair容量后停止记录；内部name/value槽不能和API文字里的数量混为一谈 |
| [lib/_http_incoming.js](https://github.com/nodejs/node/blob/fdfa0ff0dbaf0fbf4d7d6d89a2ab807f3177fa5c/lib/_http_incoming.js#L243-L254)／`aab36b396ecd186d307bc2441e9c4c27bacac4a2` | 交付的rawHeaders／解析计数来源 |
| [lib/_http_server.js](https://github.com/nodejs/node/blob/fdfa0ff0dbaf0fbf4d7d6d89a2ab807f3177fa5c/lib/_http_server.js#L724-L730)／`4ff976d02ca441e030c84232592be5463144d958` | 服务器公开数量设置如何传给新解析器；设置必须在监听／解析器创建前成立 |

## 5. 当前决定与下一停点

- 本地已复现缺口并完成限定补强，至此收口；不继续增加同目的局部通过数。
- **没有选定云端供应商。** DNS-only、Hyperdrive、Vercel等均未因本地结果自动采用／恢复；原12次pilot批准保留暂停，不转移到其他资源，云端0/12、原Worker0/20。
- 后续若提出云端方案，须在开发／创建前汇报实际宿主的TLS／HTTP边界、全部可达入口、原PG路径、长期暂停／额度／维护、完整费用与恢复职责，并比较最佳可行替代。缺证不计通过，不先要求用户注册或提供秘密。
- 独立治理E01／E03／E04／E07、旧执行者排除和当前删除／撤权依据仍缺；备份上传不等于可恢复服务。未知COMMIT不重试、不清pending，恢复和切换另守门禁。
- 无目标HTTP／数据库／账号／账单／Secrets／真实Auth或记忆访问，无依赖安装、资源创建／DNS修改／费用／部署；真实服务和PI-2继续禁用。本单元不合并、不Ready、不推main。

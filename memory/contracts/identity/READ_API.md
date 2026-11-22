# PI-1.6 — 受控 Memory API 只读链路隔离实验

**仅开发验证，不是可部署服务、Supabase migration 或真实记忆入口。** 在全新合成 PostgreSQL 中，将 Memory API 0.1 的 `knowledge.get` / `knowledge.search` 已解析值契约、实际 ES256 验签、可信登记与限权 SQL 串联。产品仍然云端优先；不扩展本地 JSONL 产品，不改变既有九工具。

前置：[API 0.1 契约](../memory-api/README.md)、[PI-1.4 harness](../postgres/README.md)、[PI-1.5 身份实验](README.md)。实际结果、失败修复与计量见 [PI-1.6 验证说明](../../docs/verification/PI_1_6_READ_API_VALIDATION.md) / [机器报告](../../docs/verification/pi16-validation.json)。

## 1. 入口与实现

| 文件 | 职责 |
|---|---|
| [read-api.mjs](read-api.mjs) | `createReadApi(trustedConfig).dispatch(parsedRequest, authorization)`；返回 API 0.1 response envelope；没有监听端口/路由/环境配置读取 |
| [sql/read_api_fixture.sql](sql/read_api_fixture.sql) | 新临时集群上的显式修订元数据、RLS、Owner epoch/锁、只读函数；不是生产迁移 |
| [read-api-fixtures.mjs](read-api-fixtures.mjs) | 固定假身份与记录、明确保存的日期/引用/扩展、仅本次实验的安装/重置 |
| [read-api-test.mjs](read-api-test.mjs) | R01–R48；实际签名、真实 pg 一连接 pool、限权 SQL、分页/故障/隔离断言 |
| [verify_pi16.mjs](../../scripts/verify_pi16.mjs) | 公开白名单副本、环境隔离、精确发现数、实际破坏对照、指纹和清理 |

`authorization` 是独立的认证传输参数，不在知识 JSON envelope 中。请求/响应结构复用原 Ajv 校验器，不修改 API 0.1 或其 fixture/作者源。尚未实现 `POST /memory/v0.1/dispatch`、HTTP 状态/原始 JSON 字节入口或 MCP 适配器；操作表的 HTTP 映射仍只是契约。

可信构造参数只来自测试宿主：issuer/audience/公开 JWKS、连接工厂、合成 token/cursor 时限与容量。没有任意 SQL、已有数据库地址、真实账号、远程 key、文件根或请求回调入口。连接租约必须提供 `query/release/on/removeListener`；checked-out 连接的错误被标记并丢弃，健康释放移除本次 listener，坏连接保留错误处理至 `end`，防止迟到的 socket 错误变成未处理进程异常。

## 2. 每次请求都重新过门禁

1. 原契约对已解析值做形状、JSON/预算校验；在异步验证前复制请求。拒绝自报 Owner/Actor/epoch、未知字段和未启用操作。其他 **9 项契约操作**全部禁用，不等同于修改既有 9 个 MCP 工具。
2. 用既有精确开发 pin `jose@6.2.17` 的 `jwtVerify` 验证 ES256、固定 issuer/audience/kid/typ、`sub/session_id`、iat/nbf/exp 与有界寿命。新入口采用与 PI-1.5 相同的窄 profile，并独立测试；旧 `boundary.mjs` 没有被重写或借新证据追认。
3. 同一实际 gateway 租约中 `BEGIN READ COMMITTED` → 调用 PI-1.5 binder → 从登记表得到 Owner/Actor/credential epoch/destination → 读取并锁住 Owner policy/data epoch。请求 context 只能收窄当前 Grant，不是授权。
4. SQL 按 Owner、Actor、完整 Grant、六维 scope AND、目的地、用途、状态和有效期筛选；先可见性再字面 title 查询、domain/kind 过滤、record_id 排序及 keyset 分页。只开放普通 `active` 复用；显式请求 candidate/deprecated 等管理视图为 `FORBIDDEN`，不静默裁剪成空结果。
5. 从真实保存的当前修订、scope 与元数据构造完整 Record；输出再次通过原 `validateExchange`。PostgreSQL JSONB 原文与 JS 重编码还做数据库数值等价比较，拒绝 `1.0000000000000001` 被驱动默默舍入成 `1` 等情况；这不是原始请求 JSON parser。
6. 最后再检查受信任状态/会话，清理绑定并确认 `COMMIT` 后才返回。SQL 前后的 Owner SHARE 锁与相关写触发器共同排序普通数据库变更；最终权威、回滚或连接不确定时不返回选中的正文。

成功 `policy_version` 来自数据库当前 Owner epoch，不是知识版本或请求 claim。合法空搜索是 `{items:[],next_cursor:null}`；隐藏/缺失 ID 同为 `NOT_FOUND`。失败只返回契约固定码和 retryable，无 SQL、driver 消息、token/debug/current_version 或 fallback 内容。

## 3. 元数据不能临时编造

新增 `revision_metadata` 用 Owner/record/version/revision 复合 FK 绑定原修订。创建/更新时间、引用数组和扩展必须显式保存，**没有数据库默认值**；未知 observed/validity/verification 日期明确保存 null。`payload:null` 是 JSON null，不被当成缺失。

- 可见当前记录缺少修订/scope/元数据时 `INTEGRITY_ERROR`；不补“现在”、不补来源，也不让 search 的 inner join 把缺失隐藏成空结果。
- 本实验只支持明确存储的空 `source_refs/evidence_refs`，以及前置库可表达的 unknown/inferred/user_stated/observed 依据。没有实现 Source/Evidence 可见性或 verified/user-confirmed 写入。遇到非空引用/verification_at，整体 `UNAVAILABLE`；不丢弃引用、保留背书或泄露必要引用的 ID。
- 合法性来自实际表约束和运行时契约的组合，不声称数据库已经实施所有领域 Schema。坏 JSON、单条超出完整响应预算等明确失败，绝不截断正文。

## 4. 分页是受控句柄，不是编码后的 offset

- CSPRNG 生成 **32 随机字节 / 43 个 base64url 字符**的服务器句柄；映射保留在当前 factory 的闭包 Map。客户端 token 不携带原始排序 ID/Owner/Actor/查询正文。
- 绑定契约/操作、可信 Owner/Actor/credential epoch、已验 issuer/subject/session、完整 context、query、filter（包括缺失与显式值）、limit、policy/data epoch、最后**实际返回**的 record_id 与到期时间；request_id 可以随翻页改变。对象键顺序归一，数组顺序/字符串写法不归一。
- 相关身份/授权/内容/元数据普通行变更通过触发器更新 Owner epoch；Owner 隔离再激活也失效旧序列。另一个 Owner 的变更不使本 Owner 游标失效。事务回滚不留下 epoch 变化，溢出阻止整次写入。
- **时间流逝也可能改变可见集合。** 受信任状态还绑定当前 Actor Grant 和可见记录的下一个 validity 边界；该边界过去后，即使 policy/data epoch 没有写入，也要求 `STALE_CURSOR`，防止后来生效、排序键在已读页之前的记录被漏过。每页仍重新验权，撤销后的请求可能先返回 `UNAUTHENTICATED/FORBIDDEN`，不为了统一游标错误而绕过认证。
- 未知/篡改/跨用户/跨 Actor/跨 session/参数改变/epoch 或时间边界改变/过期/实例重建的句柄为 `STALE_CURSOR`，从首页重来。不能声称频繁变更下无重启分页。
- 合成默认 TTL **60 秒**、容量 **256**；仅是实验参数，不是批准的生产会话/保留政策。Map 在请求中惰性清理过期条目，不持久化，无定时器；达到容量明确 `UNAVAILABLE`，不驱逐尚有效句柄或假装没有下一页。实例销毁即释放全部映射，没有跨进程/重启保证。
- page.limit 最多 100；SQL 最多取 limit+1 个候选判断后续。响应总字节/值节点预算不足时只缩短整项页，cursor 从最后包含项继续，不能从 lookahead 或被裁剪项继续。单项本身过大则失败，不返回空页加 cursor。

## 5. TCB 和不承诺的能力

**gateway 进程、其数据库登录、可信配置、时钟、驱动和测试管理员属于 TCB；binder 自己不验 JWT。** 不能把登录/绑定函数交给模型或客户端。无任意 SQL 请求字段不等于同进程恶意 Proxy/代码沙箱。

Owner 锁/epoch 只约束本 overlay 下遵循触发器的普通变更；超级管理员改回 epoch、禁用 RLS/触发器、TRUNCATE、旧库恢复或绕过受控进程不在此保证内。没有独立治理 high-water/used-key/pending fence 或灾难恢复协议。

最终 SQL → COMMIT → 返回对象的实验不证明网络最后发送、缓存、流式输出与撤销的原子性；无 HTTP/TLS、真实 Supabase 登录/刷新/配对、远程 JWKS 轮换、生产 pool/proxy、控制台、写入/幂等、删除/保留、备份恢复/迁移、Windows/Cline/LocModel 或完整 PI-1 验收。

## 6. 复现和回滚

仅已确认运行时的 Linux x64 / 非 root / Node ≥22。审查 runner/harness 并先确认命令存在；如果依赖尚未安装，才按固定锁文件安装，禁用 scripts：

```sh
command -v node npm
npm ci --prefix contracts/postgres --ignore-scripts --no-audit --no-fund
npm ci --prefix contracts/identity --ignore-scripts --no-audit --no-fund
npm ci --prefix contracts/memory-api --ignore-scripts --no-audit --no-fund
node scripts/verify_pi16.mjs --report docs/verification/pi16-validation.json
```

**本单元没有执行上述三个安装命令**：实际复用既有 22 个开发包的安装与原锁文件，未加包、升级或运行 lifecycle/vendor wrapper。runner 不安装、不下载；只复制 21 个命名公开输入，引用三个原 node_modules，白名单子进程环境不继承 PG/云凭据/HOME/代理/NODE_OPTIONS。临时签名材料只在内存，数据库只用自有 0700 Unix socket，无 TCP/公共端口；正常或受控失败均关闭并删除本次临时树。

R01–R48 正式 48/48，fail/cancel/skip/todo 0；10 项 runner 对照另列，其中 5 项实际破坏签名、cursor 身份/参数、data epoch、时间边界、Record 校验路径。9 模块语法、21 个输入/副本、22 个安装 manifest、313 个依赖分发 JS/MJS/CJS/JSON 文件和 3 个 native 文件做前后指纹核对。313 包含未执行的测试/配置文件，**不是执行覆盖数或独立供应链审计**；不与前置套件相加。

回滚仅涉及本单元源码/文档的后续审查提交；无需数据库 downgrade 或真实数据恢复，因为没有持久服务/迁移/数据导入。不要对现有项目运行此 SQL 或拿真实库“试回滚”。[PROJECT_STATE](../../PROJECT_STATE.md) 中的免费名额/权限门禁继续有效：Free 已确认，可用免费名额不足或未知，不借旧项目，不升级/删除/暂停/转移腾名额，不创建任何云资源。

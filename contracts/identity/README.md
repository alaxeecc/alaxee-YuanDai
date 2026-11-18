# PI-1.5 — 请求身份与数据库上下文隔离验证

**这是已批准的 Arena 合成实验，不是登录服务、可部署 API 或 Supabase migration。** 云端优先的产品方向不变；本目录只验证一条尚缺的安全边界，不把产品扩展成本地 JSONL 服务。

依据：[身份/控制设计](../../docs/architecture/PI_1_3_IDENTITY_CONTROL.md)、[存储/安全](../../docs/architecture/PI_1_2_STORAGE_SECURITY.md)、[前置 PostgreSQL 实验](../postgres/README.md)。实际命令、方法清单、失败修复和未验证项见[验证说明](../../docs/verification/PI_1_5_IDENTITY_VALIDATION.md)与[机器报告](../../docs/verification/pi15-validation.json)。

## 1. 本次实现了什么

只接收固定的进程内 `read_current` / `search_current` 探针：

1. 检查普通已解析请求形状并在异步操作前 snapshot。envelope、context、body 不接受额外 Owner/Actor/session/角色字段，没有任意 SQL、回调或写操作入口。
2. 使用精确开发依赖 **`jose@6.2.17`** 的 `jwtVerify` 实际验证 ES256 签名、固定可信 issuer、单一精确 audience、`JWT` 类型、登记的 `kid` 和 `iat/nbf/exp`。要求有类型正确的 `sub/session_id`，校验时间顺序及有界寿命；拒绝令牌自带的 key、key URL、其他算法和未知 header。不调用远程 JWKS。
3. 只有验证过的 `(issuer, subject, session_id, exp)` 进入受控绑定函数。Owner、Actor、credential epoch 与允许目的地来自**服务端登记表**，不是请求或 JWT 中同名附加 claim。请求中的 purpose、scope、destination 只能选择/收窄现有授权，不能创建 Grant。
4. 一次借出的真实 `pg` 连接内执行 `BEGIN READ COMMITTED` → 绑定 → 限权 read/search → 清理上下文 → `COMMIT`。绑定同时限定 **backend PID + `xid8` 事务号 + `session_user`**，不依赖可伪造的自定义 GUC。
5. 新 overlay 的非表 Owner、无 BYPASSRLS definer 使用固定 `search_path=pg_catalog`。实际 gateway 登录只有四个限定函数的 EXECUTE，无受保护表读写、DDL、角色成员资格或登记/撤销能力。会话、Actor、epoch、Owner 状态及原有完整 Grant/RLS 在探针内检查；会话撤销不等待 JWT 自然到期。
6. 正常完成删除本次临时绑定；SQL 拒绝先回滚再还池。`BEGIN` 或 `ROLLBACK` 无法确认成功时丢弃连接，不将潜在脏事务还给下一请求。公开错误只有实验代码，不暴露 SQL/driver 原始诊断。

成功结果仅为实验投影 `{status:'ok', rows:[...]}`；失败为 `{status:'error', error:{code}}`，代码有 `INVALID_REQUEST`、`UNAUTHENTICATED`、`FORBIDDEN`、`NOT_FOUND`、`UNAVAILABLE`。**不是 API 0.1 的 wire/DTO 实现，也没有改变其契约。** 合法空搜索可以成功，身份/请求级拒绝不冒充空结果；已获请求级访问权时，不存在与跨 Owner 的 ID 都为 `NOT_FOUND`。

## 2. 信任边界不能省略

- **gateway 进程和其数据库凭据属于 TCB。数据库绑定函数不验 JWT 签名。** 能执行 `bind_verified` 的可信后端在技术上可以传任意已登记身份；不能把它或数据库登录直接交给客户端/模型。无原始 SQL 请求入口不等于同进程恶意代码沙箱。
- 超级管理员只在自有临时集群中安装/登记合成人物、修改测试状态和验证 catalog；超级用户本身不受 RLS 约束。新的正常请求走签名验证与 gateway 绑定，**不再以管理员注入某个请求的身份作为正向身份验证证据**。单列的 raw gateway 故障/权限探针仍属于测试管理能力。
- 复用 PI-1.4 的受审查集群启动器、fixture 和基础 SQL，**不修改其源码或历史证据**。仅在全新集群上添加本目录 overlay；不接受现有数据库 URL、路径、账号、远程 key 或真实用户输入。
- 登记表复合 FK 把 issuer/subject 与 Owner、session 与该 Owner 的 Actor/目的地绑定。解析身份的 nonlogin role 仅能读会话元信息、写当前 backend/事务/login 的绑定，不能读身份表或知识正文。
- 探针前后复核与 restrictive RLS 只提供本实验 SQL 边界的证据。它们**不证明最后一次 SQL 检查后到网络发送之间的撤销原子性**，也不是生产 pool/proxy、流式输出或缓存 gate。

## 3. 仅合成的验证 profile

| 项目 | 限定值 / 说明 |
|---|---|
| 签发者与 audience | `.invalid` 虚构 HTTPS issuer、固定合成 audience；无真实提供商请求 |
| 签名材料 | 每次测试进程临时生成 P-256 密钥；私钥为不可导出的 WebCrypto key，只在内存；公开 key 也不写报告 |
| 时间参数 | 实验最长 token 寿命 300 秒，合成 session 1 小时；只是让测试有界，不替换 PI-1.3 待批准的真实会话参数 |
| 数据 | 两个虚构 Owner、同 Owner 两个 Actor 的独立会话、其他 issuer 的刻意 ID 碰撞、固定假知识 |
| 数据库 | 已 pin 的 PostgreSQL 17.11，随机临时 SCRAM 口令、0700 Unix socket、TCP 禁用；无生产/云库连接 |
| 连接复用 | 实际 `pg.Pool`，`max:1`；验证顺序/并发 A/B 请求、拒绝后复用和忘记清理后的新事务 |
| 依赖 | 新 private 开发包只新增 `jose@6.2.17`（0 个传递依赖）；复用前置 PG 包的 15 个锁定开发依赖，不增加九工具的运行依赖 |

## 4. 复现

仅适用于已确认可用的 Arena Linux x64 / 非 root / Node ≥22。先检查命令存在并审查本目录及前置 harness；安装始终禁用依赖生命周期脚本：

```sh
command -v node npm
npm ci --prefix contracts/postgres --ignore-scripts --no-audit --no-fund
npm ci --prefix contracts/identity --ignore-scripts --no-audit --no-fund
node scripts/verify_pi15.mjs --report docs/verification/pi15-validation.json
```

runner 只复制 **14 个明确公开输入**；复用已安装的锁定开发依赖，不复制 `data/` 或 `backups/`。子进程采用环境白名单，去掉 `PG*`、passfile/HOME、`NODE_OPTIONS`、代理和云凭据继承；不接受外部数据库参数，不启动 HTTP 或公共端口，不在验证中下载依赖。前置 native preparation 仅检查/建立 14 个已审查包内库链接，不运行 vendor wrapper/postinstall。

正式验收严格匹配 **I01–I44 共 44 个 Node 方法**，不允许 fail/cancel/skip/todo。JWT 拒绝方法有“不借数据库连接”的断言，不能把所有方法说成 44 个 SQL 权限测试。另列 8 项 runner 对照，其中三项确实在临时副本关闭签名验证、撤销检查、gateway 事务绑定，再运行新假集群/实际请求，必须观察到指定断言失败；对照不加到产品分数。7 模块语法、源码/副本、16 个已安装 manifest、46 个 JOSE webapi JS 文件及三个 native 文件做前后指纹核对，不构成独立供应链审计。

`node_modules/`、`.scratch/`、临时数据库、签名材料不入 Git。当前状态与云端批准边界见 [PROJECT_STATE](../../PROJECT_STATE.md)。

## 5. 尚未实现 / 不能据此宣称

- Supabase 实际登录、PKCE、配对、刷新轮换/重放检测、注销、MFA/恢复、SDK 或提供商 JWT 兼容性；本实验不是自创的登录/密码协议。
- 公网 HTTPS/HTTP/MCP、完整 11 操作、原始 JSON parser、真实客户端/模型/Windows/Cline/LocModel 接入、受保护的凭据存储。
- 实际 JWKS 获取/密钥轮换和生产签名设施，生产连接池/事务代理与重连故障全集、网络外发/缓存/游标/流式发布的最终屏障。
- 控制台/登记/Grant 管理、完整审计、来源与 Evidence、幂等/独立治理、保留/删除/备份恢复/迁移。
- 整个 PI-1、R-01..08 或 PI-2 准入通过。C-01..05 未被本实验批准；C-06 已澄清零新增费用、无硬性地域要求，但云端免费名额/权限/实际可建区域仍未确认。
- 云端创建、部署或真实记忆操作。用户确认 Free，但可用免费名额不足**或未知**，不推断“额度已耗尽”；不升级、不删除/暂停/转移旧项目腾名额，也不借用现有项目测试。

## 6. 后续独立 PI-1.6 证据

已另获批准的 [PI-1.6 只读链路](READ_API.md) 以新文件串联 API 0.1 已解析 get/search、同类验签 profile、可信登记与限权 SQL，补充显式存储元数据、完整 Record、受绑定且不暴露 ID 的分页和故障验证。结果为独立 R01–R48 / 10 项对照，见[新验证说明](../../docs/verification/PI_1_6_READ_API_VALIDATION.md)；不与本页 I01–I44 相加，不倒填旧探针能力。原 `boundary.mjs`、SQL/fixture/test、package/lock、runner 和 PI-1.5 报告均保持不变，HTTP/真实 Auth/云端/完整 API/整个 PI-1 仍未验收。

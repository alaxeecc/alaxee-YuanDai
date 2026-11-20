# PI-1.2 — 可执行契约的离线验证记录

> 2026-11-17（UTC）。仅验证契约与开发校验器，不是云端服务、安全认证、数据库或真实数据验收。
> 交付：[Memory API 0.1](../../contracts/memory-api/README.md)、[存储/安全设计](../architecture/PI_1_2_STORAGE_SECURITY.md)；机器证据：[pi12-validation.json](pi12-validation.json)。

## 1. 授权范围与实际改动

用户在 PI-1.2 Plan 及“云端优先产品 / 离线开发验证”的澄清后明确要求继续推进。本单元只新增：

- 机器可读的最小请求/响应 Schema、操作/错误映射和固定虚构用例；
- 有界 JSON + Ajv 严格校验、页内/时间/请求响应绑定检查、独立 Node 测试与 fail-closed runner；
- PostgreSQL 字段/约束/索引/事务/RLS 和服务端职责的**设计文档**，不是迁移或已建库；必要状态更新。

没有改动现有九工具、Node/Python JSONL 实现、演示及 PI-0 报告；没有读取真实记忆或私有检查结果，也没有 SQL、Auth/RLS 操作、云资源、部署、迁移、删除或同步。源代码的 Draft 发布许可不等于真实记忆同步许可。PI-1.1 的 28 条设计情景不计入本轮自动测试。

## 2. 执行环境与命令

Arena **Linux x64 / Node v22.22.3 / npm 10.9.8**；执行前通过 command -v 确认 Node/npm 存在。没有调用 Python，不认证用户 Windows PowerShell/Cline/模型环境。

已审查包定义与公开 registry 元数据，再生成并核对锁文件：

```sh
npm install --prefix contracts/memory-api --package-lock-only --ignore-scripts --no-audit --no-fund
npm ci --prefix contracts/memory-api --ignore-scripts --no-audit --no-fund
```

六个包都是开发依赖，直接版本 `ajv 8.20.0` / `ajv-formats 3.0.1`；transitive 为 fast-deep-equal 3.1.3、fast-uri 3.1.9、json-schema-traverse 1.0.0、require-from-string 2.0.2。锁文件含 registry.npmjs.org 的固定版本和 SHA-512 integrity；安装禁用 lifecycle scripts。没有添加生产工具依赖，没有运行 npm audit 或宣称依赖已独立安全审计。

最终证据命令：

```sh
node scripts/verify_pi12.mjs --report docs/verification/pi12-validation.json
```

- 退出码 **0**；窗口 **2026-11-17T22:10:43.012Z – 22:10:45.991Z**。
- runner 只复制十个列明的契约/作者源/用例/测试/包定义/自身脚本到包内 Git 忽略的独立 `.scratch/`；复用已安装的固定开发依赖，不复制 data/，不联网。测试自己的临时文件也只含合成内容，执行后清理。
- 五个模块语法检查通过；十个输入 SHA-256 在运行前后及副本中一致，详见机器报告。报告不自哈希；规范说明文档不被假称为运行测试输入。
- 已完成报告后的文档整理不影响这十个输入；提交前再对照指纹与允许路径。不为生成报告而重跑未变化的 PI-0/浏览器/Python 套件。
- 增量静态核对通过：17 个允许发布路径、51 处本地链接/锚点、10 个本轮输入指纹及 28 次继承 PI-0 公开输入比较；增量凭据形状无检出，不是独立秘密审计。发布前回读 PR #6 仍 open/draft、base main，远端 workflows 数为 0；无新增工作流或手动触发。

## 3. 实际结果（不同计数单位不相加）

| 验证层 | 结果 | 范围 |
|---|---|---|
| 固定合成契约用例 | **159 / 159**；76 个应接受、83 个应拒绝；skip 0 | request 61、response 58、exchange 40；全部 11 种操作都有正向 request/response/exchange；12 种错误都有结构示例 |
| Node 单元方法 | **21 / 21**；failure/cancel/skip/todo 均 0 | 作者源/产物一致、固定用例发现/数量/唯一性、CLI/程序化 fixture 外壳 fail-closed、无类型转换或字段删除、JSON 纯值/Unicode/预算、不可变性、条件版本与诊断裁剪等 |
| Runner 反向对照 | **8 项达到预期**；不是 8 个产品测试 | 7 个预期非零退出；1 个故意 skip 子进程退出 0 仍被判为未通过 |

21 个方法包含一次完整固定 corpus 的不变量检查，独立 CLI 也执行同一 corpus；不能把它们算作两套不同的 159 条覆盖，也不合成为云端产品测试通过数。

83 个应拒绝用例按实际拒绝层：SCHEMA_INVALID **59**、SEMANTIC_INVALID **11**、JSON_VALUE_INVALID **2**、EXCHANGE_INVALID **11**。包括 Owner/Actor/策略字段注入的**形状拒绝**、不安全整数/版本类型、缺少基版本/幂等键、范围歧义、UTC/有效期、无证据的 verified 形状、内容 tombstone、重复/乱序页、删除状态虚假完成、错误码与 request/target/version/filter/query 绑定等。

**重要区别：**“owner 字段不在请求 Schema”不等于已经通过身份伪造/越权测试。一个形状正确但伪造的 UUID 仍可能通过本包；只有未来真实认证和策略服务可以判断该身份是否获权。虚构 Evidence 引用的结构校验也不证明证据存在或命题已验证。

### Runner 对照明细

| 合成干预 | 观察到的检测 |
|---|---|
| 空 fixture 集合 | EMPTY_FIXTURE_SUITE，退出 1 |
| 重复 case ID | DUPLICATE_CASE_ID，退出 1 |
| 把有效请求故意标为应拒绝 | FIXTURE_EXPECTATION_MISMATCH，退出 1 |
| 把非法请求故意标为应接受 | FIXTURE_EXPECTATION_MISMATCH，退出 1 |
| 损坏 JSONL 行 | FIXTURE_PARSE_ERROR，退出 1 |
| fixture 外壳加未知字段 | FIXTURE_ENVELOPE_INVALID，退出 1 |
| Node 内故意失败断言 | 子进程退出 1，NODE_SUITE_FAILED 被 runner 识别 |
| Node 故意 skip | 子进程退出 0，但 skipped 非零，NODE_SUITE_FAILED 被 runner 识别 |

runner 要求检测原因匹配，不能把任意缺依赖/启动失败冒充上述对照成功；Node 方法发现数须非零、名称唯一且与报告通过数一致，skip/todo 不能凑通过数。

## 4. 未验证项和真实上线门槛

本单元**没有**：

- 实现或测试 HTTP endpoint、原始 JSON 重复键/无损数字解析、认证传输、客户端/MCP SDK 适配、真实目的地控制；
- 连接 PostgreSQL，运行字段/FK/触发器/事务/锁、RLS、数据库角色与连接池隔离测试；
- 证明真实授权、跨项目/用户隔离、源/证据可见性或敏感信息检测；
- 计算并持久化服务端幂等 digest/receipt，测试并发、撤权发布 gate、过期 cursor 或 HMAC 密钥轮换；
- 执行真实删除、停止采集、撤权、依赖清除、备份到期、治理恢复对账或旧数据迁移；
- 创建 Supabase/其他云资源、收费项目、触发 Actions、部署或完成跨设备同步；
- 重跑未变化的 PI-0 合成/浏览器证据，或重新读取任何真实记忆/私有汇总。

存储设计已给出一个保守的 Owner epoch/事务与 RLS/受限函数方案，其权限和竞态语义仍需数据库实现验证；不是“设计写了原子所以已经安全”。保留/删除窗、来源/备份加密和密钥托管、可信 Grant/用户控制入口、独立治理备份与迁移/回滚验收规格仍待后续 PI-1 单元。**整个 PI-1 未完成，未进入 PI-2；下一单元仍遵守 Plan → Act，资源/数据/合并/部署另行批准。**

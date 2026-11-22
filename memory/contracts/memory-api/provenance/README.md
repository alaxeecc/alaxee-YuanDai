# PI-1.8 — 来源与长期记忆的可执行治理约束

> 内部契约 `urn:alaxee:provenance-constraints:0.1`。**不是 Memory API 0.2、授权服务、持久化或来源 DTO。**
> 属于 PI-1 的 G02 收口；用户在单一伙伴蓝图复审后明确要求正式开始开发、非实质决策自主推进。本单元限定仓库源码与现有依赖上的离线合成验证，不沿用 PI-1.7 的八文档许可来扩大数据/资源权限。
> 依据：[统一架构](../../../docs/architecture/PERSONAL_INTELLIGENCE_SYSTEM_ARCHITECTURE.md)、[基础契约](../../../docs/architecture/PI_1_FOUNDATION_CONTRACTS.md)、[访问/生命周期](../../../docs/architecture/PI_1_ACCESS_LIFECYCLE.md)、[保护规格](../../../docs/architecture/PI_1_3_DATA_PROTECTION.md)。

## 1. 本次做成什么

新增可复用的纯函数 `evaluateConstraints(input)`：在**可信服务组装的当前元数据快照**上检查来源版本/可用性、保留与使用窗口、独立确认和派生依赖。为同一伙伴的长期记忆提供一项必要基础，不新建另一套助手/伴侣记忆库。

- 临时任务、待审内容和选定长期记忆不再靠同一隐式 TTL 表达；没有内置 7 天、30 天或永久保存默认值。
- 来源到期、删除、不可达、版本错配或用途范围不足时，不能因旧摘要还在就继续复用。
- 具备绑定当前知识版本的独立用户确认及独立保留/use 约束时，可区分“知识仍有独立依据”和“原来源已不可复验”；不复活原文、不删空引用、不升级断言依据。
- 摘要/档案的最小依赖清单绑定输入版本与 Revision、生成器与生成时间；任一必要输入失效，整项停止复用。

**即使返回 `constraints: "satisfied"`，`authorization_granted` 也永远是 `false`。** 模块只算额外约束，不验证登录、Grant、Evidence 真伪、当前快照或来源声明的独立性；不接受普通客户端 JSON 自授权。当前没有调用任何读写 API、数据库或模型。

## 2. 文件与复现

| 文件 | 职责 |
|---|---|
| [schema_source.mjs](schema_source.mjs)、[schema.json](schema.json) | 审查源与确定性 JSON Schema；只引用本地定义和已注册的 API 0.1 `$defs`，不联网加载 |
| [evaluate.mjs](evaluate.mjs) | 有界 JSON 快照、结构/绑定检查、窗口与依赖约束计算；无状态、不写入、不从环境取配置 |
| [fixtures.mjs](fixtures.mjs)、[test.mjs](test.mjs) | 独立撰写的虚构花园讨论元数据与 P01–P40 固定方法，不从运行数据采样 |
| [verify_pi18.mjs](../../../scripts/verify_pi18.mjs) | 固定白名单副本、输入指纹、方法发现数与故意破坏对照 |
| [验证说明](../../../docs/verification/PI_1_8_PROVENANCE_VALIDATION.md)、[机器报告](../../../docs/verification/pi18-validation.json) | 实际执行结果、失败修复及尚未验证边界 |

已确认 Node.js 22+ 和既有开发依赖后，从仓库根运行：

```sh
node scripts/verify_pi18.mjs --report docs/verification/pi18-validation.json
```

本轮复用原 `ajv@8.20.0` / `ajv-formats@3.0.1` 及锁定传递依赖，**没有安装包、改 package/lock 或执行生命周期脚本**。其他克隆若尚无依赖，安装仍遵循[原包说明](../README.md)和所在环境的权限，不由 runner 自动安装。无 `--report` 时不生成报告；不接受任意数据根/数据库连接/fixture 路径。副本仅在已忽略的 `contracts/memory-api/.scratch/` 中创建并清理。

## 3. 内部快照契约

入口为 `{contract_version:"0.1", at, kind:"memory"|"derived", snapshot}`。`at` 必须由未来受信任服务提供当前有效 UTC 时间；模块不访问系统时钟，也不能识别调用者伪造的时间。所有控制对象拒绝未知/缺失字段与类型转换。

### 3.1 Window：约束，不是 Grant

`{decision_ref, owner_id, target:{kind,id,version}, scope, state, starts_at, ends_at}`：

- `target.kind` 区分 knowledge/source/evidence/artifact；Owner、对象 ID、版本须与使用位置完全匹配，不能借另一对象的决定。
- `scope` 复用 API 0.1 的 user/restricted 六维 AND；限制覆盖被约束对象的完整范围，不把多个项目/设备限制作 OR。
- `state` 为 active/revoked/unknown；unknown、已撤回、尚未开始或到达截止都阻断，区间为 `[starts_at, ends_at)`。
- `ends_at:null` 仅表示**有明确有效决定的无预设时间上界**，不是未知、默认无限保留或永久访问权。临时知识/派生物的 retention 不允许 null。
- retention 与 use 是两份独立约束，业务 `valid_until` 又是另一条线；保留不推出使用，使用也不延长保留。未来权限层还须校验动作/主体/类别/用途/接收方和外发许可。
- UUID/decision_ref 只是选择器。真实决定的存在、来源、当前性、敏感类别许可及变更历史由可信控制层验证；本模块不能核实是否获准、阻止伪造决定或识别同一决定被外部改写窗口。

### 3.2 Source 与 Memory

Source 包含 `source_ref:{id,version}`、Owner、scope、`availability` 和各自 retention/use。availability 为 available/expired/deleted/unavailable；不含原文、URL、凭据或自动抓取入口。available 仍须当前窗口与范围全部满足；deleted 只是阻断状态，不证明物理副本已擦除。

Memory 包含完整原 API 0.1 Record、`retention_class`、retention/use、Source 快照及可空 `independent_confirmation`：

- class 只能显式 temporary 或 selected_long_term；`kind=task_state` 限于 temporary。重要任务经历应另经正常候选/审核形成有独立依据的经历，不能将执行缓存标签改成长久保存。
- sources 必须与原 `record.source_refs` 精确对应版本，无缺项、多项或重复；不能只保留可见来源以伪装完整。引用为空且无独立确认时为 PROVENANCE_MISSING，不生成虚构来源。
- Record 保留原断言依据、生命周期、观察时间与引用。候选/拒绝/废弃/替代不普通复用；tombstoned 不存在于原内容 Record DTO，输入即拒绝，未来须用无正文治理标记处理。
- 当前可用的全部来源路径优先；其最早截止参与下次检查时间。未满足时只允许下面的独立确认路径，绝不从 confirmed 字符串或模型信心推导保留/use。

### 3.3 独立确认的保守子集

仅支持可信控制层已经验证的 `method:user_review / outcome:confirmed` 元数据，必须：

1. Owner、知识 ID、version、revision_id 均绑定当前 Record，且 evidence_ref 确实被该 Record 引用；Record 已是 user_confirmed，不由本函数改成确认状态。
2. scope 覆盖该知识，reviewed_at 位于该知识创建与修订时间之间；Evidence 自身具有绑定 Owner/版本/范围的 retention/use。
3. Evidence 的 source_refs 为空，表示可信层已确认其**不依赖原来源继续存在**，不是普通来源摘录被改名。来源文本里的“我同意”或客户端传空数组并不能建立这种依据。
4. 知识本身也有独立有效的 retention/use；调用方仍须当前认证、授权及敏感类别检查。

原 source_refs 保留为历史出处；来源已失效时返回 `source_state:not_recheckable`、`requires_provenance_dto:true`。仅知识可满足额外约束，**不能再用它重建/读取旧来源**。tool/external verification 的独立延续路径尚未定义，不能自动降级成 user_confirmed 或以本契约替代其真实 Evidence 核验。

## 4. 派生物与失效

Derived 包含 artifact_ref、Owner/scope、retention_class 与窗口、generated_at、生成器名称/版本及 1–16 个必要输入。输入只支持 knowledge 或 source：

- knowledge 输入固定 record ID/version/revision_id，绑定由可信存储重新读取的当前 Memory；不匹配为 STALE_DEPENDENCY，不自动替换成新版。
- 生成时间不能早于所依赖的知识 Revision，也不能晚于本次检查时间。时间检查不证明生成时确实有授权，真正生成/发布 gate 仍须另验。
- source 输入必须单独通过来源当前约束，不能因另一 knowledge 输入有独立确认而复活原文。
- 派生 scope 不能宽于任一输入约束的交集；混合项目不能靠摘要变成 user/global。一个依赖阻断，整项为 DEPENDENCY_BLOCKED。
- 不支持嵌套 artifact 图、循环/无限展开、自动生成摘要或删除执行。完整输入清单由受信任生成器与存储保证；本函数不能发现恶意漏报的依赖。后续物化存储必须追踪传播、重建与副本清除。

## 5. 输出与输入边界

- `valid:false, code`：结构/JSON/时间/绑定损坏，固定开发诊断码，不回显正文、选择器、路径或异常消息。
- `valid:true, constraints:blocked, code`：结构一致但此刻不满足额外约束；不以空搜索或自动重试当作已成功使用。
- `valid:true, constraints:satisfied`：附 checked_at、当前路径所需窗口的最早 recheck_at、来源状态与 DTO 提示。recheck_at=null 仅表示没有已知时间上界，**不是缓存许可**；删除/撤权/修订随时可要求更早复核。返回不含输入正文，也不改输入。
- 所有分支固定 `authorization_granted:false`。这是内部开发接口，不将诊断码直接映射成公网错误或提供未授权对象存在性查询。

快照总预算为 1 MiB UTF-8、20000 个值节点、根深度 0 到 32；每条 Memory 最多 32 个来源，Record 的原有字段/JSON 限制仍适用。拒绝非 JSON、非有限/不安全整数、NUL/未配对 surrogate、循环、getter/toJSON、自定义原型、稀疏数组或额外数组属性。通过自有 data property 复制保留字面 `__proto__` 数据，不触发 setter。

这不是原始字节 JSON parser、同进程恶意 Proxy/全局原型污染沙箱或完整硬资源隔离。结构正确不验证秘密过滤、正文真伪、来源语义或模型能力；禁止将未经授权的真实资料交给它“顺便检查”。

## 6. 与 API 0.1、当前读原型的版本边界

| 能力 | 本单元选择 |
|---|---|
| Record/Scope/Version/UTC | 只引用已冻结 API 0.1 定义；不暗加 Record 字段或借 extensions 放控制属性 |
| 现有 11 操作、请求/响应、分页/幂等 | 全部不改；没有新 endpoint、HTTP、MCP 或 SQL |
| 来源不可复验时的输出 | 内部报告需要 provenance DTO；不能删空 source_refs、丢弃坏引用、沿用旧背书后强塞进 API 0.1 |
| [PI-1.6 只读入口](../../identity/READ_API.md) | 不接入新 evaluator，不放开当前非空 Source/Evidence 仍为 UNAVAILABLE 的路径；返回 satisfied 也不能绕过 |
| 下一有界工作 | 先收口面向客户端的来源状态/引用可见性与版本化 DTO，再按 G03 依赖实现真正入口；不把内部约束当部署服务 |
| C-01..05 / C-06 | 真实来源/期限/退出/恢复未定；零新增费用/无硬地域只部分澄清。没有配置真实保留、上传或资源许可 |

**当前可用的是可执行约束模块与合成证据，不是云端长期记忆、可信确认 UI 或整段学习闭环。** 真正接入必须核验当前权威快照与完整依赖、真实认证/授权、敏感过滤、来源/知识存储、当前治理发布 gate 与用户控制；全局仍为 PI-1，未部署、未进入 PI-2、未启用电脑控制。

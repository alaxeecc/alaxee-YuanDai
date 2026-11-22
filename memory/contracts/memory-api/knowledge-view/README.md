# PI-1.9 — Knowledge View：来源状态与引用可见性

> 独立展示契约 **`urn:alaxee:knowledge-view:0.1`**，不是 Memory API 0.2/0.1 响应、endpoint、Card 或授权凭据。
> 前置：[PI-1.8 内部约束](../provenance/README.md)；依据：[基础契约](../../../docs/architecture/PI_1_FOUNDATION_CONTRACTS.md)、[保护规格](../../../docs/architecture/PI_1_3_DATA_PROTECTION.md)、[当前状态](../../../PROJECT_STATE.md)。

## 1. 本单元的 Plan / Act 与范围

PI-1.8 已用独立提交 `a3dff709ddd6f8be97776f9ead19dd7d6761c868` 交付。随后只读核对 Source/Evidence 语义、PI-1.3 第 1 节、API 0.1 与 PI-1.6 的禁用路径，按用户“正式开启开发、无实质决策不停下来”的指令继续同一 G02 技术依赖；不请求用户判断代码或隐私安全。

选择一个最小、保守的可执行单元：**独立 DTO + 当前快照纯投影 + 固定合成验证**。保留完整 Record，把来源状态放在 wrapper 同级；必要引用无权展示就整体阻断，不定义部分裁剪、隐去数量、分页或凭空来源。范围不涉及真实数据/保留承诺/资源/费用，仍为 PI-1；不改变旧契约或放开现有 API。回退为后续受审源码提交，无持久数据或线上 schema 要恢复。

[project.mjs](project.mjs) 提供：

- `projectKnowledgeView(input)`：核对当前快照和显式披露决定的本地绑定，重新调用原 PI-1.8 evaluator，构造新 DTO 后再校验。
- `validateKnowledgeView(view)`：只检查新 DTO 的有界 JSON、形状与自洽性；**不证明它真实、当前或可授权复用**。
- 所有返回均含 `authorization_granted:false`。调用方伪造一致元数据仍可能生成 DTO；这些函数不是客户端能自授权调用的服务。

## 2. 新旧版本的硬边界

新展示形状为：

```text
{
  view_contract: "alaxee.knowledge-view", view_version: "0.1",
  assessed_at, recheck_at,
  record: 完整的 API 0.1 Record 形状,
  provenance: { retention_class, source_state, support }
}
```

- 新 URN/`view_contract` 明确区分契约命名空间；没有 `api_version`、operation/status/policy_version 或 transport response。不是默默把 API 0.1 改成 0.2，也不代表未来 API 的版本/协商已经实现。
- `record` **不加、不删、不重排数组、不改写**来源/Evidence 引用、依据、敏感性、scope、业务时间或正文；未知 observed_at 保留 null。provenance 不藏进 payload/extensions。
- 来源不可复验的结果只能使用这个明确的新 wrapper；不得摘出 Record 回送 API 0.1、删空 source_refs 或丢掉 provenance 继续展示为旧格式。
- 原 [PI-1.6](../../identity/READ_API.md) 入口完全不变，仍对非空 Source/Evidence 整体 UNAVAILABLE。没有接入本投影、HTTP/MCP 或新 API 操作，也没有提高其覆盖范围。

## 3. 来源状态不是权限或事实可信分

| source_state | support | 准确含义 |
|---|---|---|
| recheckable | `{kind:"sources"}` | 本次快照中的**全部**来源目前满足 PI-1.8 可用性/窗口/范围约束；不是事实验证、原文下载权或无限期许可 |
| not_recheckable | `{kind:"independent_user_review",evidence_ref}` | 历史 source_refs 原样保留，但至少一个来源当前不能依赖；知识有绑定当前版本/Revision 的独立用户确认及自身有效约束。不得说原来源仍可取回 |
| none | 同上 | 该知识的原始 source_refs 确实为空，以独立确认路径满足额外约束；不是为了绕过权限临时删空来源 |

这是**集合级可复验性**，不输出每个来源的删除/到期原因、原文、位置、下载 URL 或内部许可窗口，不误把 availability 字段 available 当作窗口永远有效。必要引用的数量/ID 只在整份引用元数据已获准时出现；不提供隐藏对象数量或部分授权的“安全占位”。

`retention_class` 只复制 temporary/selected_long_term；没有选择真实保留天数。support 描述这次使用的约束路径，**不提升 `assertion_basis`，不表示来源/确认真实可信或模型完成事实验证**。部分来源仍可用时也不能把不满足的其他必要来源丢掉，必须有完整独立路径或停止。

`assessed_at` 来自可信调用方当前评估时间，非系统自动补值。recheck_at 是原 evaluator 的最早已知时间边界；null 表示没有已知上界，**不代表可缓存、永久有效或无需撤权检查**。旧 View 可一直结构合法，但在时间/版本/授权改变后已不能据此发布或复用。

## 4. 服务内部输入：披露决定不是 Consent

入口为 `{view_contract,view_version,assessment,release}`，assessment 限 PI-1.8 的 memory 快照；derived/历史/任意图暂不支持。

release 必须由**同一次已认证、已授权请求的可信策略层**产生，包含：

- `owner_id,record_ref:{id,version},revision_id,assessed_at`：绑定准确 Owner、当前记录版本/Revision 和同一时间字符串；秒与毫秒写法不自动视为同一快照。
- `record_read:permitted|denied|unknown`：完整知识正文及元数据能否向当前接收方披露。
- `source_metadata` / `evidence_metadata`：每个 `{ref:{id,version},decision}`，必须与 Record 的对应引用集合精确一致，无缺项/多项/重复/错版。顺序可以不同，不改变输出的原顺序。

所有决定必须 permitted，任一 denied/unknown 就返回固定 `RELEASE_BLOCKED`，**无 view、正文、引用、数量或“成功空对象”**。源正文已删除不必然禁止最少历史出处元数据，但元数据可见性须独立核实；不能因为知识有独立确认就推导出原文或其引用可见权限。其他 Evidence 即使不是此次独立支撑，也不能无权时保留 verified 标签并泄露其 ID。

本地绑定只防错用/漏报，不验证决定的真实性、当前性、签发者或时钟；**release 不是 JWT、Grant、receipt、可复用令牌或完整授权协议**。它不自带 Actor/session/context 身份或签名。可信上游仍须针对当前认证主体、会话、完整 scope AND、purpose、实际 destination、敏感类别/外发许可和当前治理状态，分别核实知识正文及每个引用元数据；不得拿另一个请求的决定来调用本模块。未实现该上游，不能开放真实入口。

即使 release 通过，函数仍重新计算 PI-1.8 当前约束，不接受调用方附带的旧 satisfied/View 替代快照。格式完整但不满足约束为 `CONSTRAINTS_UNAVAILABLE`；损坏的约束绑定为 `CONSTRAINT_SNAPSHOT_INVALID`。这是内部固定开发诊断，不直接变公网错误：按 ID 的不存在/未授权表现及搜索先授权再筛选，仍由未来 transport/授权层处理。

## 5. 输入、输出与未证明项

- [schema_source.mjs](schema_source.mjs) / [schema.json](schema.json) 是确定性作者源和封闭 schema；只引用本地注册的两个旧 URN，不联网解析 `$ref`。
- 输入和输出均做普通 JSON 自有属性复制与 1 MiB / 20000 值节点 / 根深度 0..32 限制，原 Record 字段限制继续适用。拒绝 getter/toJSON、非普通原型/数组原型、隐藏属性、非 JSON、循环、非有限/不安全整数、NUL/坏 surrogate；不触发字面 `__proto__` setter，不改冻结输入或让返回值别名修改输入。
- 新 DTO 检查 active、有效业务/修订时间、未来 recheck_at 不晚于已知 valid_until、来源集合与 support 的自洽、独立确认引用和原 user_confirmed 依据。不凭一份 View 证明真实 Source、Evidence、决定或依赖确实当前存在。
- 这里只明确不复制**来源快照/控制结构**进 wrapper；已获准知识的 payload/extensions 仍按原样保留，其中可能含摘录、URL 或同名数据键。没有敏感过滤或防秘密泄漏承诺，不能用合法 JSON 绕过独立类别/内容审查。
- 不是原始字节/无损 JSON parser、同进程恶意 Proxy/全局原型污染沙箱或硬资源隔离；既有开发依赖复用不是供应链审计。
- 无真实 Auth/同意/Evidence 核验、来源读取/存储、最终发布/撤权/缓存原子性、物理删除/恢复、搜索/分页或派生 View。全局 PI-1 未验收，未进入 PI-2；无伙伴应用/电脑控制/用户工作站验收。

## 6. 实际验证与复现

在已确认 Node.js 22+ 及既有固定开发包可用的环境，从根目录运行：

```sh
node scripts/verify_pi19.mjs --report docs/verification/pi19-validation.json
```

[runner](../../../scripts/verify_pi19.mjs) 只复制 14 个具名公开输入到已忽略的 `.scratch`，仅复用 Ajv 8.20.0/ajv-formats 3.0.1 和原锁定传递包；不自动安装、下载或运行生命周期脚本。子进程仅继承明确白名单 PATH/LANG/TZ/Node 控制值，不继承 HOME/云/数据库/代理凭据。不是完全 hermetic 依赖隔离，六个安装 manifest 哈希不是全部依赖源码覆盖。

实际正式窗口（runner UTC）**2026-11-18T03:10:31.519Z–03:10:36.024Z**，Arena Linux x64 / Node **v22.22.3**，退出 **0**，见[机器报告](../../../docs/verification/pi19-validation.json)：

- **V01–V32：32/32 个 Node 方法**，fail/cancel/skip/todo 全 0；最初定向 32 方法亦通过，随后增强 V11 的三类 Evidence 依据及最终对照后完整重跑，不捏造缺陷/失败。
- **8 项 runner 对照单列**：空发现、重复 literal ID（仅库存检查）、意外方法数、真实断言失败、真实 skip，加 3 项临时源码破坏；不与 32 或历史套件相加。
- 去引用元数据决定门：实际失败 **2 方法**，指定 V10/V11 为 ERR_ASSERTION；去披露记录 ID/版本绑定：**1 方法**，指定 V09；改用伪造 satisfied 结果：**9 方法**，指定 V06/V17，后者在正常先投影后实际越过截止时检出，不依赖早期 recheck_at 预期不符。
- 破坏对照都要求正常完整 32 方法发现、无 cancel/skip/todo 和指定断言失败，不能以语法/启动错误充数。只改临时副本，每次还原；正式输入/副本 14 项 SHA-256 和 6 manifest 前后一致，副本已删除。
- 8 个模块语法与新 schema 的作者源一致性通过。没有重跑未变化的 PI-1.8/PI-1.6 旧套件；本单元直接调用原模块做真实组合验证，不倒填旧报告或说旧实现已有该能力。

实际静态核对：14 路径/UTF-8/LF/尾换行/行尾空白合格；7 份 Markdown 的 149 个本地链接（5 锚点）、53 个不同目标有效。16 份旧报告/7 份冻结规格、PI-1.8 的六个模块文件及 runner 与父提交字节相同；本单元 14 项、PI-1.8 的 11 项与 PI-1.6 的 21 项输入哈希分别匹配。两份原设计来源、未来 M01–M10/G01–G08 保留；有限公开内容/凭据形状审阅不是秘密或安全审计。

没有 DB/公共端口/云/模型调用、安装依赖、真实记忆/私有检查点再读或用户设备操作。源文件、合成证据及原 Draft 更新不是部署、同步或真实资料许可；具体期限/C-01..05、资源和整个阶段门禁仍保留。

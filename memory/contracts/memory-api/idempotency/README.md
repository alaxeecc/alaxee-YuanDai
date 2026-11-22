# PI-1.13 — 幂等请求指纹前置，不是写入或去重服务

> G03 的最小离线依赖；API 仍为 0.1，没有新增 wire 字段、操作或 endpoint。当前进度以 [PROJECT_STATE](../../../PROJECT_STATE.md) 为准。
> 依据：[API 0.1 第 4 节](../README.md#4-版本no-op-与幂等)、[存储安全](../../../docs/architecture/PI_1_2_STORAGE_SECURITY.md)、[独立治理与恢复设计](../../../docs/architecture/PI_1_3_DATA_PROTECTION.md)。

## 1. 先看具体行为

| 输入或情况 | 现在实际发生 | 现在不能推导的结论 |
|---|---|---|
| 同一有效 mutation，只重排对象键、调整 JSON 空白或换 request_id | request_digest 相同；同一配置/幂等键的 key_digest 相同 | 不知道是否曾执行，更不会返回“已提交” |
| 同一幂等键，修改正文、expected_version、用途、目的地或 scope | key_digest 可相同，request_digest 不同 | 不在此处裁决 IDEMPOTENCY_CONFLICT；未来可信 ledger 才能仲裁 |
| 调换数组/来源引用顺序，改变字符串、时间写法或缺失/null | 保留这些差异，不猜业务等价 | 不是业务 no-op 判断器 |
| 重复 JSON 键、坏 UTF-8、不完整/超限正文、丢精度的原始数字 | 沿用严格 decoder/validator 拒绝，无指纹/正文/关联 ID 返回 | 普通 JSON.parse 不能替代这个入口 |
| 传入形状正确但伪造的 Owner/Actor | 可算出形状正确的 tuple，但 authorization_granted 始终 false | **没有认证、Grant、登记、session 或现行授权证明** |
| 同一请求调用 20 次，或同键改正文再调用 | 每次只计算；修改后的有效请求也可产生另一摘要 | 不消耗幂等键，不防止重复执行，不检索 receipt |

这些行为有实际 Node/crypto/raw-decoder 路径，不是 mock 成功响应；输入/身份/密钥均为公开合成数据。它们不认证未来 M02/M03 的提交不确定/竞争体验，更不是同一长期伙伴已能保存聊天或跨设备记忆。既有 HTTP 仍仅 get/search，另外九操作保持拒绝。

## 2. 最小接口与信任边界

[实现](fingerprint.mjs)只导出 `FINGERPRINT_CONTRACT` 和：

```text
createWriteFingerprinter({ key_version, hmac_key })
  -> frozen { fingerprint(rawBytes, trustedIdentity) }

trustedIdentity = { owner_id, actor_id }
```

- 配置只能由可信宿主提供，必须是精确的普通 data-property 对象。key_version 是 1..32 位小写字母/数字开头的 `[a-z0-9._-]` 标识；hmac_key 必须是 32 字节 secret Node KeyObject。拒绝原始 Buffer/string、非 secret key、额外字段、accessor 等；配置错误抛固定 AssertionError，不当作客户端错误。没有默认密钥、环境取钥、密钥生成/存储、导出或轮换器。
- 构造时捕获 KeyObject 和版本，随后替换配置或修改导出副本不改变既有实例；不承诺进程退出前安全擦除、HSM/不可导出硬件保护或恶意同进程 JavaScript 沙箱。可信宿主、Node builtins、当前模块与依赖均属 TCB。
- rawBytes 只接受原 decoder 允许的实际 Buffer/Uint8Array，先按内建 brand/稳定 backing 检查并快照。字符串、已解析对象、DataView、SharedArrayBuffer、detached backing 不能旁路进入。原始字节上限 262144，深度/节点/字符串/容器与 API 更小预算不变。
- 完整 raw 文档通过原严格请求校验后，才接受 manifest 标为 mutation 的七操作：propose/revise/review/deprecate/delete/revoke/pause。其他四操作得到内部 NOT_MUTATING_OPERATION；这不启用任何操作或改变现有 dispatcher。
- trustedIdentity 的精确两个字段只做小写 UUID **形状**检查；不是认证器的品牌/签名对象。未来接入必须由独立验签、服务端当前映射与授权层产生，不能直接采用请求/payload/客户端自报身份。Client/session/context/Grant/当前权限不在此模块验证；指纹不是权限票据，重试仍须重新授权。

成功为深冻结：

```text
{ valid: true, authorization_granted: false, fingerprint: {
    fingerprint_contract: "alaxee.idempotency-fingerprint:0.1",
    api_version: "0.1", owner_id, actor_id, operation,
    key_version, key_digest, request_digest
} }
```

失败为冻结 `{valid:false, code, authorization_granted:false}`，无 arbitrary error text、body、key、request_id、operation 或伪造 receipt。code 为内部 INVALID_REQUEST / UNSUPPORTED_VERSION / NOT_MUTATING_OPERATION / IDENTITY_CONTEXT_INVALID / UNAVAILABLE / INTEGRITY_ERROR；**不是新增 API 0.1 wire 错误码或 HTTP DTO**。未知内部异常固定 UNAVAILABLE；摘要形状损坏固定 INTEGRITY_ERROR。

## 3. 摘要到底绑定什么

```text
projection = { api_version, operation, context, body }
request_digest = lower_hex(SHA-256(UTF-8(RFC8785(projection))))
key_digest     = lower_hex(HMAC-SHA-256(configured_secret, UTF-8(idempotency_key)))
```

- request_id 是本次关联 ID，idempotency_key 是另行受 HMAC 的选择器，均不在 projection。不能把二者误绑定进 request_digest，否则合法重试会漂移。七操作的完整 body/context 都在摘要中，包括来源精确版本、可选 extensions、全部 scope 选择器和业务时间；不摘取某个 payload 充当完整请求。
- 逐层按解码后的原始 **UTF-16 code units** 排序对象名字；不按语言 locale、Unicode code point 或 JavaScript 整数属性枚举顺序。直接按序把 JSON token 送入 SHA-256，不能先造“排序对象”再 JSON.stringify，让数字键再次被枚举重排。
- 数组保持原序。primitive 使用 ECMAScript JSON 序列化；数字别名如 0.10/1e-1 和正负零有相同规范表示。不做 Unicode NFC/NFD、trim、日期等价或业务 no-op 归一化。来源数组是 API 的有序输入，不能自行排序。
- 只对**已通过既有更严格数值/Unicode profile 的请求**运用 JCS。原始 decimal 与最短 Number JSON 数学不等价时拒绝；所有整数仍须安全。因此这不是接受所有 JCS JSON 的通用 canonicalizer，也不导出绕过 raw/schema 校验的对象入口。
- 逻辑查找范围必须完整包含 `(Owner, Actor, operation, HMAC(key))`，落地还须保留 fingerprint_contract/api_version 与 HMAC key_version。Owner/Actor 是独立受保护列，不塞进 request_digest 来代替授权；不同主体可有相同两个 digest，不能仅用摘要全局去重、跨身份复制 receipt 或合并主体。
- 同一 secret 只改 key_version 不是真轮换；换 secret 会改变 key_digest，但不会改变 request_digest。未来必须保留旧版本可查，或以可验证双索引/重索引完成对账；**当前只算一个明确版本，不提供跨版本查找或旧键防遗忘保证**。不得见新索引为空就重新执行旧请求。

## 4. 删除后最小标记：本轮产品决定，不是数据执行

用户已选择 `deleted_memory_replay_marker_policy=allow_minimal_protected_markers`。删除记忆正文后，允许必要的受保护最小 ID/版本/digest 比正文保留更久，**仅**用于去重、防受控旧请求复活和恢复对账：

- 不含记忆正文、原始聊天或凭据；不能用于记忆召回、画像、行为分析或模型上下文。
- 仍是个人元数据，不能称匿名、无隐私影响或免费无限存储。SHA-256 尤其不隐藏低熵正文的可猜测性；不能因无正文就公开/日志记录/向模型发送 tuple。未来需要最小权限、加密/密钥分离、用途限制和受控查询；本模块本身没有实现受保护存储。
- 清理须在相应身份永久退役、旧身份不能再认证且 ID 不复用、受控旧副本/队列/命名空间与当前治理安全对账等条件满足后进行；不能跟 receipt 的短窗口一起消失，不以超时或旧快照“查无此键”证明可复用。

这只确认 C-02 的上述子规则，不批准来源/candidate/聊天/receipt/备份的任何保留天数、真实持久化、云资源、独立治理设施或部署。[原 PI-1.3 设计](../../../docs/architecture/PI_1_3_DATA_PROTECTION.md)的推荐窗口保持历史未生效建议，当前决定以本节和 PROJECT_STATE 区分，不能把整个 C-02 标成通过。

## 5. 已执行验证与公共参考

需要现有 Node.js 22+ 与原已安装 Ajv 8.20.0 / ajv-formats 3.0.1 及四个传递开发包；本轮没有安装、改 package/lock 或增加依赖。从仓库根运行：

```sh
NODE_DISABLE_COMPILE_CACHE=1 NODE_OPTIONS= node scripts/verify_pi113.mjs --report docs/verification/pi113-validation.json
```

[runner](../../../scripts/verify_pi113.mjs)使用精确公开白名单副本、0700 临时目录/所有权标记、白名单子进程环境、进程组检查、单子进程 30 秒/4 MiB 限制；只对副本做破坏/异常对照，结束核对源/副本/依赖指纹并清理。没有 DB、端口、网络、用户数据、私有检查点、旧套件或同步脚本执行；报告写入只允许上述路径。副本与指纹不是 hermetic/OS 沙箱、代码执行覆盖率、供应链或独立安全审计。

正式[机器报告](../../../docs/verification/pi113-validation.json)：**30/30 方法，17 项单列对照，退出 0**；UTC `2026-11-18T05:05:26.382Z`–`05:05:32.719Z`，Arena Linux x64 / Node v22.22.3。fail/cancel/skip/todo 均为 0；7 模块语法、13 输入及其副本、6 安装 manifest、198 个依赖 JS/JSON 分发文件指纹前后相同，临时副本已清理。198 文件含未执行的测试/配置，不是执行覆盖数。

| 实际测试 | 行为范围 |
|---|---|
| K01–K06 | 独立 literal projection、排除关联 ID/key、递归顺序/空白、数字名/UTF-16/escape 与 UTF-8 |
| K07–K14 | 数组保持顺序、类型/缺失/null、允许数字别名/边界、字符串/时间不归一化、完整 body/context |
| K15–K18 | 七 mutation/四非 mutation、HMAC secret/version、独立身份 tuple、配置捕获 |
| K19–K26 | 严格原始 JSON/精度、全 envelope、身份/密钥配置、字节上限、原型名字惰性、引用/extensions、实际 byte brand |
| K27–K28 | 无正文/原始 key/关联回显、深冻结、明确无状态/无去重或冲突仲裁 |
| K29–K30 | 固定公开 JCS 向量的独立预期与严格 API profile 的反例 |

17 对照为 4 个实际 Node 发现/失败/skip 探针、1 个重复 literal 库存检查、10 个临时源码破坏、2 个异常注入。去排序/正文/context/错误绑定 request_id/取消 HMAC/忽略 Actor/忽略 key_version/逆序数组/普通 JSON.parse 替代/允许 decimal 舍入，分别实际失败 10/15/10/10/2/3/1/2/6/2 个方法；指定 K03+K04+K29、K13+K25、K14、K02、K16、K17、K16、K07、K19+K20+K23、K19+K30 观察到 ERR_ASSERTION，不以启动错误充数。异常与损坏摘要分别得到固定 UNAVAILABLE/INTEGRITY_ERROR，无私有错误片段。

初次 28 方法、随后加公开向量的 30 方法及最后完整 runner 均通过；复审时在正式 runner 前补数组的 literal 预期以直接检测错误逆序，未虚构先失败、删测试或接受 skip。不同内部变体/公共向量/对照不相加成产品通过数，不重跑未变的前置 suites。

### 公开参考与许可

- 只读参考 [cyberphone/json-canonicalization@32a48195b9b20fe67b1795e39e4509f14d860b45](https://github.com/cyberphone/json-canonicalization/tree/32a48195b9b20fe67b1795e39e4509f14d860b45) 的 README、JSON.canonify 提案、LICENSE 与 testdata 说明；未安装/执行其实现、numgen 或大型数值 corpus。
- [jcs-vectors.json](jcs-vectors.json)嵌入该提交 arrays/french/structures/unicode/values/weird 的六对原始 input/output UTF-8 内容，保留各自 Git blob/SHA-256；下载时按 Git blob/长度核对。包装/注释为本项目新增，向量内容未改。
- 五对满足 API profile，K29 经实际 raw 请求对比整个 projection 的 SHA-256 与独立上游 canonical payload；values 的 `333333333.33333329`/`1E30` 分别涉及词法舍入/不安全整数，K30 明确拒绝，不能为了“全绿”改松原契约。不是完整 RFC 8785 互操作或数值格式穷尽证明。
- Copyright 2018 Anders Rundgren，Apache-2.0；[JCS-LICENSE.txt](JCS-LICENSE.txt)保留上游版权/许可 notice（CRLF 仅规范为 LF）及完整 Apache License 2.0，后者来自 GitHub license API。没有转载上游可执行代码。

## 6. 下一依赖与仍关闭的能力

1. 在独立认证和**现行授权**之内接入；必要来源/Evidence/敏感过滤/删除屏障未满足不能写入或借 fingerprint 放行。现有非空 Source/Evidence/verification_at 整条 UNAVAILABLE、独立 View 不降格为旧 Record 的规则不变。
2. 用实际事务/唯一键/锁验证 ledger、request_digest 冲突、最小 receipt、失败回滚、无重复提交和竞争；不能把 K28 的串行无状态计算当此类证明，也不先接现有只读 HTTP。
3. 补完整治理 no-op/expected_version、当前重试权限、receipt 到期仍禁已用键，以及 key custody/跨版本查找与安全退役。具体窗口尚无批准或实际执行。
4. 独立记录的预留、代次、pending 解决、提交/确认、高水位当前性和隔离恢复仍按原设计实现/实测；单个 HMAC/签名/hash chain/同库 outbox 都不能证明没有更新的头，普通数据 RPO 不能允许已用键丢失后重执行。
5. 真实写入前还须适用用户控制、来源/保留/退出、密钥/备份与资源门禁；当前没有真实数据、DB/云资源创建或部署许可。发布只限本分支独立提交及原 Draft PR #6，未 Ready、合并或部署；整个 PI-1/G03/R 门禁未通过。

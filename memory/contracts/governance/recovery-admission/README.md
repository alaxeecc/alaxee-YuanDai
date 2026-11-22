# PI-1.23 — 恢复准入证据契约 / 有界离线 gate 模型

**状态：经 `pi123_plan_review=approve_act` 批准的限定实现；不是实际恢复、启动门禁或持久隔离设施。** 本单元只交付最小证据要求、内存参考模型、公开合成夹具/定向验证和文档集成。独立可信当前性设施仍未提供，真实恢复准入继续阻断；整个 PI-1/G03/G07/P-03/R 未验收，M01–M10、W01–W08 未运行。

[model.mjs](model.mjs) 的 contract 为 `alaxee.recovery-admission-model:0.1`；它不是 Memory API wire 版本，不改变已有 API/SQL/身份或 deployment generation。依据仍是[数据保护规格](../../../docs/architecture/PI_1_3_DATA_PROTECTION.md)、[发布门禁](../../../docs/architecture/PI_1_3_RELEASE_GATES.md)和[项目检查点](../../../PROJECT_STATE.md)。

## 1. 要解决的问题与没有解决的问题

- [PI-1.21](../../postgres/terminal-confirmation/README.md) 的 Q39 显式重置整套合成历史后，同键可再次预留/产生效果；Q40 特权 caller 可向私有控制函数提供 hash 合法的假 peer 结果。它们暴露的是可信当前性/桥接前提，不是安全恢复通过。
- [PI-1.22](../../postgres/settlement-observation/README.md) 只在原本地同一会话/xid/Owner 仍存活时再观测原控制事务并安全退役。S12 结束本地 backend 后，旧锁消失、维护可以推进，而监督器正确拒绝再观测。**实例 failure-closed 不等于跨实例永久不可服务；资源 retired 不等于 pending 已结算。**
- [PI-1.19 结构审计](../outcome-history/README.md) 能识别完整配对的历史，但两边一起回到同一旧版本仍可结构合法；正确哈希、旧签名仍有效、换 PID/UUID/stamp、启动成功，均不能证明其后没有删除、撤权、已执行请求或未决操作。

本契约规定未来真实恢复 gate **必须从哪里获得什么证据，缺失时如何拒绝**。本模型只假定这种依据已由可信测试控制器提供，检验其下的局部拒绝逻辑；不实现外部权威服务、认证、非回退存储、实际跨进程隔离或旧执行者 fencing。不能把 JavaScript WeakMap、同宿主第二个 PG、备份内的“最新”标记或一条审计 hash 当作该独立依据。

## 2. 真实适配器的最低证据义务（要求，均非本次已实现）

以下是同时成立的必要条件，不是任选一项，也不是新 schema/签名格式或部署方案。证据必须可由受限恢复路径验证，绑定相同 Owner、原历史、受控目标、原请求与真实结算；不能让待恢复副本自报“我就是最新”。

| 编号 | 最低义务 | 不足以替代的东西 |
|---|---|---|
| E01 权威来源与当前头 | 预先可信、经过认证且不会随待恢复副本一起回退/替换的权威；可证明当前原目标/历史/代次、治理高水位和删除/撤权屏障，明确线性化位置及并发更新规则 | 两份互相匹配的旧快照、同宿主不同 system identifier、固定 connector、一个新 nonce/stamp、仍有效的旧签名 |
| E02 连续历史 | 从此前可信锚点至当前头无截断/回退/分叉；连续 attempt 序列、全部原 key/预留/原 execution epoch、原终态与当前治理依赖可精确核对，不把 effect_count 当 attempt_seq | 只比行数、重算一条完整旧链、给旧链换 generation/history/target 标签、普通数据的 RPO |
| E03 未决与隔离连续性 | 在任何可能进入执行/发布的路径前，权威位置先持久记录 in-flight/不可服务状态；新实例启动及所有受保护入口必须查它。未知事务、缺原注册/证明、隔离历史不可用均保持不可服务；待恢复库中的 absence 不是 CLEAN | 进程内布尔值/持有中的锁、超时、driver 声称 ROLLBACK、空 pending 表、先放行后补写隔离 |
| E04 排除旧执行者 | 证明所有可能旧进程/事务/排队请求已实际结算，或被真实目标上的受保护严格后继 fence 排除；若未知，不得恢复准入。屏障须覆盖所有效果/确认/发布路径及旧凭据，不只新 binary 的合作检查 | PID 被复用、旧连接看似断开、锁现在空闲、重连、给新进程发更大数字、没有观察到旧效果 |
| E05 原请求逐项对账 | 只核对原已提交事实；未知不能删 pending 腾槽、忘记已用 key/原序号/终态或重新执行效果。取消/关闭只能在其独立契约的完整证据满足后发生，原 COMMITTED 不能改称 aborted | 空库“初始化”、补造旧注册、用新 key 重做、把资源退役当事务回滚或终态确认 |
| E06 验证到使用 | 当前头/可用性/隔离/权限在最终受保护使用点仍成立；真实原子检查/使用或有效 fencing 阻止检查后旧执行。检查过程本身的断连/结算未知也不能发布 | 一次 prepare、旧缓存/旧 ticket、返回函数成功、HTTP finish 或客户端收到的猜测 |
| E07 独立故障与恢复权限 | 给出权威与普通数据在故障/恢复/备份/管理员与密钥权限上的真实边界、连续性/密钥替换规则和可检查的证据。恢复普通数据不能重置治理头或重新授予已撤销权限 | 换库名/账号标签、同一权限可同时重置两库、带签名的旧许可、只把服务部署到另一端口 |
| E08 服务权限另核 | 即便恢复先决条件满足，仍需当前真实身份、Actor/Client/session、用途/范围/来源、删除/撤权和结果披露权限；返回的历史证据不是新的执行许可 | 相同 Owner/伙伴身份、模型自述、哈希合法、内部结构 ALIGNED 或模型 MET |

E01/E07 仍是实际基础设施阻塞。本次未选择供应商/创建权威，不承诺可用性、恢复时限或 SLA。若无法提供可信的最新头和隔离/旧执行者连续性，正确结果就是不服务，而不是继续加同宿主镜像来制造“独立”。普通数据可接受损失窗口不能容忍丢失 pending、已用键或删除/撤权屏障后恢复旧许可。

## 3. 决策、隔离与退出规则

1. **未知不是干净。** 新实例、空副本、缺记录、证据不可用或无法认证，默认 UNVERIFIED/不可服务；不存在“启动成功则 CLEAN”的规则。
2. **旧的合法性不是现在的权限。** 当前权威已推进时，旧的完整双侧历史也拒绝；回退、分叉、重新哈希、换 ID/代次不能抹去原 key/未决或绕过当前头。
3. **先建立不可服务状态，再可能产生效果。** 真实实现须使 E03 的状态跨进程/会话/普通备份回退仍有效，并让全部入口执行门禁；本次只有该顺序的内存抽象，没有真正持久写入。
4. **无法排除旧执行就保持隔离。** 原事务实际 COMMIT/ROLLBACK 的证明与资源清理分别处理；旧会话死亡可能释放锁，不证明此前未提交效果。缺完整证据不重放效果、不清 pending，也不凭 timeout 自动关闭。
5. **不提供清除捷径。** 模型没有 quarantine clear/resume/restore/settle/execute API；重建 gate、可用性恢复、timeout、free lock、absence、旧签名、新 stamp 和他称回滚都不能清除 IN_FLIGHT/QUARANTINED/LOST。真实解除隔离需要未来独立完整证据协议，不能靠管理员点“允许”、重置 authority 或换身份把未知变成已知。
6. **保留权限不扩张。** 用户 `allow_minimal_protected_markers` 仅准正文删除后为去重、防受控旧请求复活和恢复对账保留受保护最小 ID/版本/digest；不含正文/聊天/凭据，不用于召回/画像/模型。清理须安全身份退役与受控旧副本/队列对账。这里不批准其他期限、真实持久化或新数据读取。

## 4. 参考模型的语义与信任边界

### 4.1 全部是离线、同步、有界的合成状态

`createRecoveryAuthorityModel(bootstrap)` 只接受完整结构有效且无 pending 的 PI119 合成历史快照；固定配置绑定 Owner/history/两个 target/generation/初始 epochs，最多 8 次 attempt。复用冻结的 `auditOutcomeHistory`，不改它的定义、不把它升级为当前性验证器。输入为有界普通数据属性，拒绝 getter、稀疏数组、不认识的字段/错误结构；复制后冻结。它不是 hostile JavaScript/Proxy、OS 或内存/CPU 沙箱。

每个 authority 初始为 `UNVERIFIED, revision=0`，绝不因 bootstrap 完整而自动 CLEAN。**只有特权测试控制器显式调用 `establishSyntheticPremise()`，才引入 E01–E07 的恢复前提在模型内已成立的假设，进入 `CLEAN, revision=1`。该调用没有证明、验证或实现这些前提，也不提供 E08 的实际授权，不得用于生产。** reader 的 WeakMap 身份只表示同一内存对象，非认证/远程证明。

| 内存 phase | 模型含义 | 模型检查 |
|---|---|---|
| UNVERIFIED | 尚未引入可信前提；空/完整旧历史均不自动可信 | BLOCKED |
| CLEAN | 测试控制器假定全部连续性、排除旧执行者等依据成立；保留唯一精确 checkpoint | 仅允许准备/最终核对，不授予实际服务 |
| IN_FLIGHT | 在可能执行前先记录的抽象未知状态；旧执行/结算无法排除 | BLOCKED，不能重建 gate 后绕过 |
| QUARANTINED | 不可服务的粘滞隔离 | BLOCKED，无清除接口 |
| LOST | 连续性丢失 | BLOCKED，无重新 bootstrap 接口 |

控制器只能：建立一次合成前提、在 CLEAN 内推进完整 checkpoint、进入 IN_FLIGHT/QUARANTINED/LOST、改变可用性或观察明确不足的事件。推进 checkpoint 要求配置不变、epoch 不后退、既有全部 complete terminal/control attempt 和 local intent 是**精确原前缀**；不存在删除 pending、注册/关闭、效果执行或 key 回收方法。控制器的推进表示外部已发生的合成事实，不执行真实操作。

每次真实的模型状态变化递增 revision；可用性丢失再恢复也递增，不能让旧检查复活。`MAX_REVISIONS=16`，到界限后再改变状态会抛出 `MODEL_BOUND_EXCEEDED`，不绕回/重置、不做生产 rollover。只讨论该有限模型内的状态和列明调度，不推断更长运行、无限系统或故障持久化性质。

### 4.2 两次模型检查，不是可使用的恢复许可

`createRecoveryAdmissionModel(authority.reader)` 只认此模块中注册的原 reader。JSON 副本、`current:true`、调用方 nonce/签名声明或新建空 reader 均不能自授权。

- `prepare(snapshot)`：先核权威 available/CLEAN，再捕获、结构审计、拒绝 pending、与当前完整 checkpoint 精确比较。通过只返回 `PREPARED` 和私有实例绑定的内存 ticket，不是 permit/receipt。
- `finish(ticket,snapshot)`：两个参数的有效调用在认出原 ticket 后即消费它（即便后续核对失败）；再次核 available/phase/revision 和最终完整候选，不沿用 prepare 的旧决定。票据不能伪造、跨 gate 或重放。参数个数错误不属于这次最终使用，不消费原票据。
- 通过仅返回 `MODEL_PRECONDITIONS_MET`；并未执行效果、实际恢复、发布或生成 receipt。两个同步方法之间的事件由测试显式调度；**对 finish 之后没有任何原子性/排他保证**，更不等于真实适配器已满足 E06。

每个正常输出固定带：

```json
{"model_only":true,"currentness_proven":false,"authorization_granted":false,"service_allowed":false}
```

`inspect()` 只给 phase/availability/revision，拒绝结果使用有限诊断，不给历史正文、原 key/ID/digest、receipt/效果引用。真正的合成历史在测试控制器内；不接收或读取私人数据。

### 4.3 A28 是边界反例，不是恢复成功

若特权测试控制器针对旧根创建另一个 authority，并谎称 `establishSyntheticPremise()` 为真，旧历史会满足那个假根的抽象模型核对。A28 **故意保留并断言这个局限**：模型不能从两份旧历史或内存句柄认证独立权威的真实性。即使这时输出 MET，真实 currentness/authorization/service 仍全部 false。这正是 E01/E07 尚未提供、真实服务继续阻断的原因，不应删除该反例或称为抗恶意管理员/安全恢复实证。

## 5. 实际验证与计量

[fixtures.mjs](fixtures.mjs)、[test.mjs](test.mjs) 仅公开确定性合成数据。A01–A28 为 28 个 Node `test` 方法：

| 方法 | 主要断言 |
|---|---|
| A01–A03 | 新 authority 未验证、实际服务标志始终 false；显式前提只启用一次模型核对；坏 bootstrap 拒绝 |
| A04–A08 | 匹配旧根/旧前缀、改 Owner/history/target/generation/初始 epoch、坏结构及 pending 拒绝；不改原 key/序列 |
| A09–A13 | 不可用、IN_FLIGHT、粘滞隔离、LOST 与替换 reader 拒绝；重建 gate 与不足事件不清状态 |
| A14–A18 | 可用性往返/当前头推进后旧票失效，最终候选重核；票据不跨实例/伪造/重放，最终失败也消费 |
| A19–A23 | 完整前缀不回退/不接受重新哈希分叉，epoch 不后退，revision 有界不环绕；输入捕获且历史/效果计数不被 gate 改写 |
| A24–A26 | 不同合成 Owner 状态分开、普通诊断无原历史细节、错误参数/非法转换无半更新 |
| A27 | 24 种 prepare/change/finish/restart 排列 × 5 种变化，与独立小型决策 oracle 比较 |
| A28 | 谎报合成外部前提能让旧根抽象 MET，但仍不是实际当前性/服务许可 |

A27 的 5 种变化为 checkpoint 推进、IN_FLIGHT、QUARANTINED、unavailable、LOST；`restart` **仅为共享同一保留 reader 时重建 gate 对象**，不是重启 Node/操作系统或恢复数据库。120 条限定调度全部完成：prepare 60 次 PREPARED / 60 次 BLOCKED；finish 15 次模型 MET / 105 次 BLOCKED；120 次内存 gate 重建。该集合包含 finish 早于 prepare 等普通拒绝顺序，不是“120 次真实崩溃恢复”或“105 个攻击”。不与方法数/对照数/前置 PI119 调度相加，不是完备模型检查或形式证明。

### 5.1 可复现的专用 runner

```sh
NODE_DISABLE_COMPILE_CACHE=1 NODE_OPTIONS= node scripts/verify_pi123.mjs --report docs/verification/pi123-validation.json
```

[runner](../../../scripts/verify_pi123.mjs) 仅用 Node 内置模块；不安装依赖、不启动 PG、不执行任何 SQL、不发网络请求或连接现有服务。要求已存在的非 root Linux x64/Node ≥22。自有 0700 临时目录中复制输入，清理 Node 注入环境，顺序运行子进程并使用进程组、15 秒/约 2×1024²字符输出预算，最后核对输入与 Node executable 指纹及所有权后清理。这是有限测试保护，不是 hermetic/OS 沙箱、严格字节内存/CPU 限额或供应链/安全审计。

[验证报告](../../../docs/verification/pi123-validation.json) 的正式记录为 **28/28，22 项单列对照符合预期，6 模块语法检查、14 输入及副本/Node executable 前后匹配，临时目录清理完成**。报告的 `started_utc/finished_utc` 是沙箱时钟观测值，不用来证明权威新鲜度。14 输入分为 4 个新 Node 模块、2 个复用冻结 PI119 模块、8 个只哈希/复制的公开规格/SQL/源码背景；后 8 个从未执行。README/集成文档不在这些输入哈希中，另做静态检查。未重跑未变的旧 PG/HTTP 等 suite，不沿用旧结果冒充此次执行。

22 项＝5 个真实 Node 子进程发现/计数/失败/skip/拒绝报告路径不写入对照＋1 个重复 literal inventory 静态对照＋16 项仅临时**新 model JS**破坏：默认 CLEAN、误授实际服务、漏可用性/phase/当前 checkpoint、联合跳过结构与 pending、绑定重标、旧前缀/重哈希分叉、epoch 回退、旧 revision、联合省略最终候选核对、复用票据、可用性往返不推进 revision、重建/不足观察清隔离、越过 revision 界限。每个破坏完整发现 28、exit1，且报告指定的 A 方法实际 `ERR_ASSERTION`；其他方法的 bootstrap 等失败不冒充指定内容断言。联合破坏明确标识，不宣称分别独立的冗余检查都被同一破坏覆盖；失败方法明细以报告为准。

开发时首轮 A19 用真正低 epoch 的旧历史，先触发更早 epoch 拒绝而非预期前缀诊断；改成保持当前 epoch 标签的旧前缀，使它确实到达待测分支。首个 runner 正向 28/28，但“可用性往返不推进 revision”破坏让旧的按 revision 终止循环超时；保留该破坏并把测试改为固定次数、逐步断言 revision 增长，随后重新完整 runner 通过。没有删除测试、略过失败项或降低断言；超时不计作该内容对照通过。随后复审发现 runner 若先赋值错误报告路径再拒绝，finally 仍可能写入；改为校验通过才设置输出路径，新增实际 Node 子进程检查拒绝路径上的合成 sentinel 不被覆盖，最终重新完整正式28/28＋22通过。

## 6. 明确排除与下一依赖

- 无真实独立权威、持久 quarantine/启动状态、认证/远程证明、跨进程 CAS/租约/fence、真实会话丢失恢复、不同故障/恢复/权限域或密钥连续性证据；不提供清 pending、效果重执行、关闭/取消/恢复 API、业务发布或 HTTP/MCP 接入。
- 不变更旧实现/SQL/契约/报告/依赖锁；不新增依赖或重开数据库实验。不读 `data/`、私人 checkpoint、真实聊天/记忆/设备/模型；无云调用、资源创建、费用、部署、同步、Actions、Ready/合并或 main 推送。
- 世界/伙伴产品方向不变：同一身份、壁纸式世界场景优先，桌宠/独立窗口后续可选；本单元不实现应用/资产/感知/语音或选择承载技术。
- 下一步先只读确认 E01/E03/E04/E07 是否有可核实且获准的实际能力与责任边界；若没有，就保留真实恢复不可服务阻塞，不复制同宿主库、假签章或无限增加组件测试来替代。任何真实设施、数据/资源/费用或下一实现单元另立有界 Plan/审批；不由本次批准推导全部未来 Act。

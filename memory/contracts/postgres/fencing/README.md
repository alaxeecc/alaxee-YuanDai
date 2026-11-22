# PI-1.17 — 本地执行许可 epoch / Owner 锁屏障前置

> **限定合成原型，不是云端切代、取消或恢复服务。** 在启动任何请求前，为两个新自有临时 PG 中的本地侧安装新 overlay；复用 [PI-1.16](../coordination/README.md) 的固定目标无正文效果协调。旧 SQL/代码/报告/pins 不改，不对现有数据库执行，不追溯保护任意未实现此 gate 的历史 binary。

## 1. 这次具体解决什么

只比较“旧许可编号不等于新编号”不够：检查通过后到真正写入之前，旧事务仍可能迟到。本单元把检查放进**本地实际写事务的 Owner 锁**中，维护递增也遵守相同锁序。

| 实际顺序 / 行为 | 必须观察到的结果 |
|---|---|
| 维护先把 fence 从 1 改为 2，但尚未 COMMIT | 另一个 epoch=1 执行者真实等待 Owner；其他连接仍只看到已提交的 1，不因函数返回 2 就声称已完成 |
| 维护先 COMMIT，旧事务随后拿到 Owner 锁 | 锁后读到当前 2，epoch=1 拒绝；测试专用非事务 sequence 证明**连准备回滚的效果 INSERT 都没有尝试** |
| 旧语句开始时 fence 仍为 1，但 Owner 已被维护占用 | 先等待 Owner，拿锁后才读 fence；不能缓存语句开始前的旧 1。E13 单独区分这种顺序 |
| 旧事务先获锁并写入无正文效果，函数已返回但事务未结束 | 维护必须继续等待该事务真正 COMMIT/ROLLBACK，不能把函数返回、超时或 fence 操作当取消 |
| 旧事务后来 COMMIT | 效果/已用键/原 reservation 绑定保留；维护随后才递增，不谎称旧效果被撤销。新许可同键重试关联原效果并精确确认 |
| 旧事务后来 ROLLBACK，或测试管理员定点终止该 backend | PG 实际回滚/释放锁后维护才推进；原控制 pending 不自动清除，可由新许可对同键原请求继续协调 |
| 维护自身 ROLLBACK / deferred COMMIT 失败 | fence 更新回滚，旧编号仍是当前编号；不凭内存中的 2 改宿主配置或清 pending |
| 最终本地重核已经持锁，控制 live-head 检查尚未完成 | 维护仍等待本地最终事务结束。此前已准入的逻辑 gate 可以完成；**不保证网络送达与 fence 原子化或撤回已发字节** |

新增的是 **admission_epoch**：只约束这个固定本地目标上的执行许可。它不是部署 `generation`、`policy_epoch`、业务版本或换代完成证明；PI-1.15/16 的固定 generation/连续历史镜像原样保留。维护不修改知识、原 ledger、原结果引用或任何控制 pending/头。

## 2. 入口、许可和可信边界

| 文件 / 对象 | 职责 |
|---|---|
| [fence.sql](fence.sql) | `pi117_core.fences`、`admissions`，ENABLE/FORCE RLS；无登录、无 superuser/BYPASSRLS 的 gate / maintenance 函数角色 |
| `pi117_entry.apply_admitted_probe` | 只支持 READ COMMITTED / 非 read-only；独立当前 context 与参数 Owner/Actor 匹配 → Owner FOR UPDATE → 精确事务 admission → 当前 fence FOR SHARE → 两者存在且相等 → 原 PI-1.16 入口 |
| `pi117_admin.advance_fence` | 私有条件递增；当前管理员绑定 context 的同 Owner → Owner FOR UPDATE → fence FOR UPDATE → expected 必须匹配 → 加一；更新直到调用方 COMMIT 才生效 |
| [fixtures.mjs](fixtures.mjs) | 仅合成管理员为 backend PID + xid8 + session login + Owner/Actor 绑定 admission；宿主配置显式捕获旧/新 epoch，不从 JSON/GUC 或自动读取 live fence 来升级旧执行者 |
| 显式 adapter | 把原协调器发出的单个旧函数调用导向新 gate；原协调器源码不改。新 overlay 在任何请求前撤销 API 对旧 PI-1.16 入口的 EXECUTE，不能靠跳过 adapter 绕过 |
| [test.mjs](test.mjs) / [runner](../../../scripts/verify_pi117.mjs) / [报告](../../../docs/verification/pi117-validation.json) | 实际多连接 SQL/锁/结算、非事务效果尝试计数，固定发现数与临时副本破坏对照；不是 mock 成功响应 |

普通 `pi14_api` 登录不能读写 admission/fence 表、调用 binder、管理函数、DDL/TRUNCATE 或 SET ROLE 到 gate/maintenance；原 PI-1.14 无绑定效果入口和 PI-1.4 内容写入口也继续拒绝。缺许可、旧 xid、另 backend/login/Owner/Actor、未来编号、缺当前 fence 都不能执行；客户端自报 `admission_epoch` 不升级可信宿主配置，payload 同名键只是数据。新许可**仍须**经过原当前 Actor/credential epoch/Grant/scope/key/result 等检查，不能替代身份或授权。

许可通过另一个受信任管理员连接写入，本身不是 Auth/session、签名 enrollment 或生产发行协议；每个本地事务重新绑定，不能继承上个 COMMIT/ROLLBACK 的许可。测试故意构造的错误 backend/login/Owner/Actor 绑定只检查字段隔离，不意味着普通 API 有移植许可的权限。`pi117_maintenance` 是私有函数 Owner，fixture 管理员显式假扮它；该受信任角色自身的 DML 能力不是抵御恶意管理员的安全边界。没有生产维护登录、生产 admission issuer 或 online cutover 实现。

fence 的正常变更必须为同 Owner 精确 `+1`，拒绝重置、同值、跳值、换 Owner 和 DELETE；上限为 2^53−1，不能溢出重用。API 无表权限，gate 的 UPDATE 权限仅供行锁，WITH CHECK=false 阻止实际改值。管理员仍有引导/破坏权限，能够 TRUNCATE/重建所有假历史；所以这些约束**不证明外部防整体回退、独立恢复域当前性或恶意特权宿主隔离**。

## 3. 实际验证和失败记录

已确认存在的原 Node/native 开发依赖，无安装、生命周期脚本或 lock 变化。从仓库根运行：

```sh
NODE_DISABLE_COMPILE_CACHE=1 NODE_OPTIONS= node scripts/verify_pi117.mjs --report docs/verification/pi117-validation.json
```

正式 runner **退出 0**，UTC **2026-11-18T16:51:35.919Z–16:53:47.700Z**：

- Arena 非 root Linux x64 / Node v22.22.3；两个新 PG 17.11 / 170011，TCP 空、`fsync` / `synchronous_commit` on。它们在同一主机，不是独立物理、权限、故障或恢复域。
- **E01–E34：34/34**，fail/cancel/skip/todo 均为 0；与前置套件、方法内子情况和下列对照不相加。
- 15 个模块语法；27 项源/临时副本、21 个现有 manifest、266 个依赖 JS/JSON 分发文件、3 个 native 文件前后指纹匹配；本次拥有的集群/Unix socket/副本已清理。报告哈希只覆盖具名输入，不覆盖所有文档/整个仓库。
- 四个实际 Node 空发现/错误计数/失败断言/skip 进程 + 一个重复 literal 库存 + 十五项实际双 PG 临时源码破坏，**20 项单列对照**。所有指定 E 反例实际为 `ERR_ASSERTION`，不拿 SQL bootstrap 或清理超时充数。

| 反例破坏（只在本次拥有的临时副本） | 实际失败方法数 |
|---|---:|
| 忽略 epoch 不同 / 接受缺事务许可 | 10 / 5 |
| 同时移除 RLS 策略与查询中的 backend / xid / login / Owner+Actor 绑定条件 | 1 / 1 / 1 / 1 |
| 不撤销旧入口 EXECUTE / 去 gate Owner 锁 | 1 / 1 |
| Owner 锁前缓存 fence / 效果尝试之后才查 epoch | 2 / 8 |
| 去维护 Owner 锁 / 忽略 expected epoch | 1 / 2 |
| 关闭新 RLS / 去单调转移约束 | 3 / 1 |
| adapter 自动把旧宿主升级到 live epoch | 7 |

实际开发过程：首轮 4/4，扩展 16/16、34/34；正式前又加强旧入口、backend 字段和单调反例。第一次完整 runner 正式方法 34/34，但在第二项破坏中拒绝计通过：E06 的失败清理先 DROP 计数触发器，仍开着的调用事务持 relation 锁，实际 `57014` 超时覆盖了原断言。临时副本定向 E04/E06 复现为 `ERR_ASSERTION` / `57014`；修正 E06 在断言失败路径也先 ROLLBACK、再清理触发器，并补 runner 最小对照定位。随后上述完整 runner 34/34 + 20 通过。**没有降低断言、删除测试或将超时当成功，也没有把测试清理故障包装成 gate SQL 漏洞红→绿。**

方法分组：E01–E10 权限/精确绑定/旧新许可；E11–E16 真正锁顺序、双方 COMMIT/ROLLBACK 和定点 backend 终止；E17–E20 条件维护/Owner 隔离；E21–E25 预留、本地 COMMIT、确认、最终 gate 与当前撤权；E26–E34 单调/事务模式/未知状态/请求非权限/上限/过期/丢失证明/提交失败/最小存储。E28/E32 的 TRUNCATE 是显式合成元数据损失，E30 是新假边界初始化，均不是备份/恢复、重置上线 fence 或清理命令。

白名单副本/子进程环境、0700 自有目录/socket、90 秒/4 MiB 子进程边界/进程组检查不等于 hermetic/OS 沙箱或生产硬资源治理；266 文件包含未执行测试/配置，哈希不是覆盖率或 native/供应链/独立安全审计。

## 4. 仍不能做什么

- 不取消、删除、超时释放或证明已解决任何 pending；fence 之后原 pending 仍在。旧事务若已经提交，必须保留并对账原效果，不能称作成功取消；未知结算继续隔离。
- 不切换 PI-1.15/16 deployment generation 或重写历史；不把本地 epoch 当双存储协调切代、控制侧旧执行者屏障、不同目标 failover、备份恢复或完整 P-03.4。
- 不发行真实身份/admission、不证明任意历史 unfenced binary 已失效，不对旧库在线收回已在运行的旧权限；普通请求启动前完成 overlay 是本实验前提。
- 不修复双方历史一起回退的外部锚点缺口，不证明独立恢复/权限/故障域；原密钥材料/跨版本连续性问题也保留。
- 不实现真实知识/来源/Evidence、业务 expected_version/完整 no-op、用户控制、保留/删除/安全 marker 退役或模型上下文；无 HTTP/客户端集成。`coordinated` 最小引用始终 `authorization_granted=false`，不是 API 0.1 成功/wire receipt/执行授权。
- 不实现网络送达/撤权原子性、acknowledgment 或取消 SQL。SQL 函数结果仍在调用方事务中；后来的 COMMIT/ROLLBACK 与未知返回须按实际事实处理。

用户只确认删除正文后可为去重、防复活和恢复对账保留受保护最小 ID/版本/digest；不含正文/聊天/凭据，不用于召回/画像/模型，安全退役与受控旧副本/队列对账后再清理。这不是其他保留窗口、真实数据保存或资源许可；本单元没有实现该退役流程。

前置 [PI-1.13](../../memory-api/idempotency/README.md)、[PI-1.14](../idempotency/README.md)、[PI-1.15](../governance/README.md)、[PI-1.16](../coordination/README.md)证据各自保留。无真实记忆/私有检查点/用户设备读取、云/模型/安装/费用/公共端口、Ready/合并/部署/同步。整个 PI-1 / G03 / P-03 / R 门禁尚未通过，M01–M10 未运行；下一依赖是受控 pending 结算/完整代次与独立当前性，不因已有本地屏障自动开放业务写入。

# 本地“你纠正过它”（correction-local.1）：测试用本地接口，不是 API 0.1 变更

> 产品方向（用户，2026-11-17，[Companion §4.5 第 9 条](../../docs/architecture/PERSONAL_IDENTITY_AND_COMPANION.md#memory-is-experience)）：**记忆不能删除，只能被后来的记忆纠正；纠正的过程本身也是记忆。**
> 你说“忘了这件事”“不是那样的”“我有新情况了”，并不是让它忘记。被否定的那件事、你否定它的那句话、什么时候否定的，全部留在记忆里，记得清清楚楚；**不是禁忌**，之后联想到可以主动提起，你问起时可以直接说。唯一的变化是：**被否定的部分不再作为判断的依据。**
> 只在全新临时 PostgreSQL 17.11＋合成数据上运行；没有云端、真实账号／数据、费用或部署。

## 1. 怎么工作

1. **否定（`correction.record`）：** 你说过一句话（例如“忘了外卖那件事吧”），这句话本身先作为记忆保存；再记下：“这句话否定了那条记忆的第几版”。原来的记忆**一个字不改、不删、不隐藏**，照样能通过 recall 被想起。
2. **能不能当依据（`correction.of`）：** 给出一组记忆，逐条返回 `standing`：`basis`（可以作为依据）或 `negated`（你否定过），以及完整的经过：每一次纠正（哪句话、什么时候、是否已撤回、现在是否仍然生效 `applies`），和审阅中被你拒绝的 AI 推测的拒绝时间。这只是读取，不改变任何东西。
3. **又改主意（`correction.withdraw`）：** 你后来说“其实我之前说得对”，用这句话撤回那次否定。撤回也被记下，之前的否定不消失。
4. **全部经过（`correction.list`）：** 最近的纠正在前，最多 20 条。
5. **被你拒绝的推测（`correction.rejected`，correction-local.1 新增）：** 审阅中被你拒绝的推测可以完整讲出来：推测原文（和 recall 同样格式的完整记录，状态 `rejected`）、什么时候拒绝的，标成 `negated`。最近拒绝的在前，最多 20 条，也可以只问某一条。它照样不会被当作记忆想起、不作依据、不能当作你的话去否定别的记忆；读它不改变任何东西。

**什么时候算“不再是依据”：** 有一次仍然生效的否定（没撤回、针对当前版本、依据的那句话没有被你拒绝），或者这是一条在审阅中被你拒绝的 AI 推测。

## 2. 只写死的信任底线

| 底线 | 说明 | 测试 |
|---|---|---|
| 什么都不删、不藏 | 否定不改变记忆本身（版本、修订、epoch 都不变），被否定的记忆照样能被想起；角色对纠正表**没有删除权限**，也不能改写谁、何时、否定了什么 | CR01、CR08、CR10 |
| 只有你自己的话能否定 | 必须是你说的（`user_stated`；AI 推测即使已确认也不行），而且是在被否定的那一版**之后**说的：早先的话不能否定后来的记忆，一句话不能否定自己 | CR02 |
| 只能否定记得的东西，要授权 | 只对你当前能想起的记忆；需要新授权动作 `correct`（默认无人拥有）。没有授权时不能否定，也查不到经过 | CR02 |
| 否定绑定那一版 | 记忆读出后被修改过：VERSION_CONFLICT。之后你自己修改了这条记忆，新版本是新的经历，重新可以作为依据；旧的否定作为历史保留（`applies:false`） | CR04 |
| 只有你后来的话能撤回 | 撤回必须是在否定之后说的话；同一次否定换另一句话撤回：VERSION_CONFLICT；重发如实返回当前状态 | CR03 |
| 依据的话被你拒绝，否定不再生效 | “我没说过这句话”：建立在这句话上的否定不再生效，但经过仍然显示（不再指向被拒绝的话） | CR05 |
| 被拒绝的 AI 推测也是经过的一部分 | 显示为 `negated` 和拒绝时间；**内容也能完整读出**（`correction.rejected`）：和 recall 同样的记录格式、状态 `rejected`，仍然不作依据、不会被当作记忆想起、不能当作你的话；还没审阅的推测还不是记忆，查不到；拒绝记录缺失是数据损坏（INTEGRITY_ERROR），不会悄悄少一条 | CR06、CR12 |
| 不悄悄覆盖、不重复 | 同一个 id 改内容：VERSION_CONFLICT；同时到达两次只存一份 | CR01、CR07 |
| 标记随记忆一起给出 | 按意思找和合适时想起的每条结果带 `standing`；“问一句”的两边和你的回答、“你的反应”关于的记忆和你回应的话也带（tension-local.2／moment-local.1，CR13）；本地版本 recall-local.1 想起的每条记忆也带（CR14，0.1 recall 不变）；被否定的照样出现，标成 `negated`；撤回、或依据的话被你拒绝后回到 `basis`。**不需要 `correct` 授权**：藏起来会让被否定的记忆被当作依据（`correct` 仍控制否定和查看完整经过）；网关不能直接调用 | CR11、CR13、CR14 |
| 不会把伪造的回复当成功 | 把被否定的说成可以作依据（或反过来）、带“隐藏”之类的字段、顺序不对、版本不符、生效标记不符、request_id 不符；被拒绝的推测说成可以作依据或已接受、记录不合 0.1 格式、id／版本不符、不是最近在前、问一条却给零条：INTEGRITY_ERROR；默认关闭；结果未知即 UNAVAILABLE、单次发送 | CR09、CR12 |

**刻意没有的东西：** 隐藏、屏蔽、“禁止提起”、自动删除。被否定的事怎么看待、要不要提起、怎么提，是模型基于全部经过的判断。

## 3. “彻底抹掉”不是“忘了”

底层数据库有一个“墓碑化／删除”机制（尚未开放）。此前几个单元的文档把它叫作“忘记”（“忘记就真的忘记”），**这个叫法是错的，已改正**：“忘了”是纠正，什么都不删。**用户已决定不提供“彻底抹掉”**（连误存的密码也不删）：[keep-local.0](RPC_LOCAL_KEEP.md) 守护让数据库拒绝任何墓碑化和删除。本叠加层原有的“被抹掉时纠正随之删除／去掉链接”的触发器、只负责清除的独立角色和级联／置空外键已在后续单元拿掉；CR08 现在验证：就算墓碑化，纠正连同否定的话、撤回的话的链接都还在，被引用的记忆删不掉，清除角色也不存在。

## 4. 接口（本地，`correction-local.1`）

请求格式：`{ version:'correction-local.1', request_id, operation, context, body }`，context 由**未改动**的 0.1 校验器检查。correction-local.0 → .1 只新增 `correction.rejected`，其余请求与回复不变；带旧版本号的请求被拒绝（INVALID_REQUEST）。

- `correction.record` `{ correction_id, about_record_id, version, said_record_id }`：`correction_id` 由调用方选（重发安全）。返回 `{ correction, created }`。
- `correction.withdraw` `{ correction_id, said_record_id }`：返回 `{ correction, changed }`。
- `correction.of` `{ record_ids }`：1–20 个不重复的 id，按请求顺序返回 `{ records:[{ record_id, version, standing, rejected_at, corrections }] }`；任一条不可见：NOT_FOUND。
- `correction.list` `{ limit }`：1–20。返回 `{ corrections }`。
- `correction.rejected` `{ record_id|null, limit }`：limit 1–20。返回 `{ rejected:[{ record_id, version, standing:'negated', rejected_at, memory }] }`，`memory` 是未改动的 0.1 校验器接受的完整记录（`lifecycle_state:'rejected'`），最近拒绝的在前；给了 `record_id` 而那条不是你能看到的被拒绝推测：NOT_FOUND。需要 `correct` 和 `read` 授权（和查看完整经过相同）。
- 纠正：`{ correction_id, about_record_id, about_version, said_record_id, state:'on'|'withdrawn', applies, made_at, withdrawn_at, withdrawn_by_record_id }`。

## 5. 组成

| 部分 | 文件 |
|---|---|
| 数据库叠加层 | [sql/correction-fixture.sql](sql/correction-fixture.sql)：`corrections`（无删除权限）、角色 `pi1_memory_rpc_corrector_v1`（只读审阅记录；.1 起也只读 scopes，并调用未改动的 `pi16_private.document` 组装完整记录）、`apply_correction`／`run_correction`／`correction_dispatch` |
| 本地校验 | [correction-request.mjs](correction-request.mjs)：严格请求解码；回复校验逐条核对 `standing` 与 `applies`／拒绝时间是否一致；`correction.rejected` 的每条记录交给未改动的 0.1 校验器检查 |
| 宿主侧后端 | [correction-rpc-backend.mjs](correction-rpc-backend.mjs)：由 timely 后端派生，传输防护相同 |
| 测试 | [correction-rpc-sql.test.mjs](correction-rpc-sql.test.mjs)、[correction-sql-fixtures.mjs](correction-sql-fixtures.mjs)，通过 verify-sql 白名单运行 |

**未改动：** API 0.1 契约、严格 JSON 解码器、读取／写入／审阅／recall／tension／moment／meaning／timely 叠加层的代码与测试、`rpc-backend.mjs`、`run_read`、identity SQL、`fingerprint.mjs`。授权动作约束 `grants_actions_check` 在本叠加层中重新定义，仅加入 `correct`。此前文档中“忘记”的说法已改为“彻底抹掉”。

## 6. 验证

- **CR 套件：** Node v22.22.3、PostgreSQL 17.11（无 TCP，fsync on）。CR01–CR10 **10/0／7576.880314ms**，exit 0，清理确认，网络拒绝 0。
- **变异测试：** 43 个临时变异检出 43 个，覆盖“能想起”、两侧授权、版本、早先的话、覆盖、条数上限、并发锁、本人原话、撤回、生效判断（状态／版本／被拒绝的话）、拒绝的推测、可见范围、排序、彻底抹掉、无删除权限、不能改写历史、角色边界、数据库自己的 id 检查、后端回复校验、默认关闭、请求校验。第一轮有 4 个未检出，都是测试缺口（两道授权检查互相掩护、20 条上限、数据库自己的重复 id 检查），已补测试（用一条只拒绝 `correct` 的 deny 授权把两侧分开；直连数据库重放）。另有一个变异写错了（在函数里执行 GRANT，权限不足时 PostgreSQL 只给警告，等于没改），已删除，不计入。
- **“各处都带上”复验：** CR01–CR11 **11/0／8923.159773ms**，exit 0，清理确认，网络拒绝 0；变异 51/51（新增：不看是否仍生效、永远说可以作依据、要求 `correct` 授权、不以定义者权限运行、没替换掉替身、两个接口写死 `basis`、网关可直接调用）。
- **“被拒绝的推测也能读到”（correction-local.1）：** CR01–CR12 **12/0／11003.548472ms**，KP01–KP05 **5/0／2298.403947ms**，均 exit 0、清理确认、网络拒绝 0。变异 CR 71/71，新增 18 个全部检出：不查授权、不查拒绝记录、顺序反、不限条数、问一条没有却不报 NOT_FOUND、不按 id 过滤、说成 `basis`、数据库不查条数／id、客户端不查条数／id、回复不查标记／0.1 格式／状态／id／版本／顺序／“只问一条”。KP 27/28，未检出的是此前记录的等价变异。只有 CR 和 KP 两个套件加载本叠加层，其他套件未重跑。
- **其他套件：** verify-sql 白名单只增加了一项；其他套件不加载本叠加层，未重跑。此前叠加层文档只改了措辞（“忘记”→“彻底抹掉”），代码与测试未改动。

## 7. 如实说明

- **这是 API 0.1 之外的本地接口**，0.1 宿主和官方客户端都不支持；若要成为正式接口，需要单独的契约版本。
- **“你否定过”随记忆一起给出：** 按意思找、合适时想起、问一句、你的反应和想起你说过的话（本地版本，CR14）（当时为 meaning-local.1／timely-local.1／tension-local.2／moment-local.1／recall-local.1；现为 .2／.2／.3／.2／.2，另带[语气](RPC_LOCAL_TONE.md) `tone`）给出的每条记忆都带 `standing`。**API 0.1 的 recall 本身仍然不带**（严格格式不变，正式客户端照常用）；只用 0.1 recall 的调用方，取出的记忆要先用 `correction.of` 查一遍，或改用 recall-local.1。
- **没有接入模型：** 识别“忘了这件事”指的是哪条记忆、否定的是全部还是一部分，是对话层／模型的工作，尚未接入；这里只记下结果。否定以整条记忆的某一版为单位，不能只否定其中半句。
- **被拒绝的推测要专门去读：** recall 仍然只返回能想起的记忆，按意思找和合适时想起也不会给出被拒绝的推测；要讲它，调用方用 `correction.rejected`（或先用 `correction.of` 看到 `rejected_at`）。要不要提、怎么提，是将来接入的模型的判断。审阅中被拒绝的任何候选（通常是 AI 推测）都会列出。
- **单次回复上限 1 MiB：** 和其他读取一样；20 条很大的记录超出上限时如实返回 UNAVAILABLE，不会截断后报成功，可以减小 limit 或逐条问。
- **旧测试已改：** MN07／MO08／TN09／TM08／CR08 已改成“什么都不删”版本。
- **复验（清理旧的“一并清除”）：** 本叠加层的清除触发器、级联／置空外键和角色的删除权限已拿掉，旧测试改为“什么都不删”版本。TN 12/0（8829.131411ms）、MO 11/0（6037.437151ms）、MN 10/0（6539.142852ms）、TM 10/0（7151.397369ms）、CR 11/0（8040.427269ms）、KP 5/0（2264.67215ms），均 exit 0、清理确认、网络拒绝 0；变异 TN 33/33、MO 22/22、MN 37/38、TM 52/53、CR 53/53、KP 27/28（未检出的都是此前记录过的等价变异）。
- **都是合成数据：** `correct` 授权与 Client 是合成管理员数据。
- **不是托管服务：** 桥接只是测试序列化，不是 PostgREST 或网络；本地事务原子性不等于可靠的托管服务。

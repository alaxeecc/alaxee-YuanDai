# 本地“想起你说过的话”（recall）——测试用叠加层，不是 API 0.1 变更

> **“是谁的”（用户选择“猜的事情，用得小心点”）：** 本接口**不变**：给出的 0.1 记录本来就带 `assertion_basis`（`inferred` 就是它猜的，你确认过也一样）。本叠加层新增共用的只读函数 `source_now`（当前版本的 `assertion_basis`，不是 SECURITY DEFINER，按调用者自己的行规则读），供按意思找、主动想起、问一句、记事四处说明“是谁的”。见 [猜的事情，用得小心点](RPC_LOCAL_GUESS.md)。
>
> **recall-local.2（用户选择“各处都带上‘是玩笑’”）：** 想起的每条记忆在 `standing` 之外再多一个 `tone`（你怎么说的）。取值：`plain`（照字面）、`joke`（你说是玩笑）、`earnest`（你说是认真的）、`maybe_joke`（伙伴觉得可能是玩笑）；没装语气叠加层时一律 `plain`。
> 例如：你说过“明天我就把老板炒了”，又说“哈哈开玩笑的”。再想起时它照样出现、原文完整，标着 `tone:"joke"`，应该说成“那次你开玩笑说……”。0.1 的 recall 仍然一个字节都没变。见下方 §4.6。
> 只读：不改记忆、不改“能不能当依据”（玩笑不是否定）。**不需要 `tone` 授权**：藏起来会让玩笑被当成字面事实（`tone` 仍控制记语气和查看完整经过）；网关不能直接调用。回复形状变了，版本号随之升级，旧版本请求被拒绝。

> **recall-local.1（用户选择“‘想起你说过的话’也带标记”）：** 在未改动的 0.1 recall 旁边，新增本地版本 `recall-local.1`：想起的是**同样的记忆**（同样的授权、可见范围和翻页），每条多一个 `standing`：`basis`（可以当依据）或 `negated`（你否定过）。
> 例如：你说过“这家外卖味道一般”，后来说“忘了外卖那件事吧”。再想起时它照样出现、原文完整，只是标成 `negated`，不再被当作理由；撤回否定后又回到 `basis`。
> 0.1 的 recall 一个字节都没变（正式客户端照常用）。见下方 §4.5。

> 产品方向（用户，2026-11-17，见 [Companion §4.5](../../docs/architecture/PERSONAL_IDENTITY_AND_COMPANION.md#memory-is-experience)）：
> **你亲口说过的话本身就是记忆**，不需要“确认”才算数，也不会被改标成“已确认”或变成规则。
> 本单元是这个方向的第一块地基：**说过 → 记下 → 能带着日期和当时情境被想起。**
> 仅在全新临时 PostgreSQL 17.11＋合成数据上运行；无云端、真实账号／数据、费用或部署。

## 1. 做了什么

| 部分 | 文件 | 作用 |
|---|---|---|
| 数据库叠加层 | [sql/recall-fixture.sql](sql/recall-fixture.sql) | 叠加在**未改动**的读取／写入 overlay 之上：只读角色 `pi1_memory_rpc_recaller_v1`、新 Grant 动作 `recall`、`apply_recall`／`run_recall`、独立入口 `recall_dispatch` |
| 宿主侧后端 | [recall-rpc-backend.mjs](recall-rpc-backend.mjs) | 由 `rpc-backend.mjs` 派生，传输防护完全相同；只有 RPC 配置不同，并允许状态筛选为 active／candidate |
| 测试 | [recall-rpc-sql.test.mjs](recall-rpc-sql.test.mjs)、[recall-sql-fixtures.mjs](recall-sql-fixtures.mjs) | RC01–RC10，通过 verify-sql 白名单运行 |

**未改动：** API 0.1 契约、`read-fixture.sql`、`rpc-backend.mjs`、`run_read`、identity SQL、`fingerprint.mjs`、写入／审阅 overlay。普通读取路径仍然**只**返回 active 记忆（RC01 验证）。

## 2. 规则（什么能被想起）

能被想起的，是**同时满足**下列条件的当前记录：

1. 属于本人（Owner），并且当前 Grant 允许读取／搜索（只有 `recall`、没有 read／search，什么都看不到——RC05）；
2. 状态是 **active**，或者是 **candidate 且依据为 `user_stated`（你自己说的）**，并且有单独的 `recall` 授权（默认谁都没有——RC10）；
3. 在有效期内。

**看不到的：**
- AI 推测（`inferred`）、来源不明（`unknown`）、观察所得（`observed`）的候选：不会冒充成“你说过的话”，经你确认后才出现（RC03）。
- 你拒绝过的内容（RC04）。
- deprecated／superseded／rejected：要求这些状态会直接被拒绝（FORBIDDEN），而不是悄悄过滤掉。后端和数据库各自拒绝（RC05）。

**不变的：**
- 保存仍是 candidate（契约 ProposeData），想起时显示的就是 `candidate`＋`user_stated`，不会改标为 active 或 `user_confirmed`（RC01）。
- 不指定状态时，默认和契约一样只看 active（RC06）。

## 3. 前后矛盾不覆盖

“我超爱香菜”（3月）、“香菜真难吃”（5月午饭）、“我确实喜欢香菜，就是今天不太想吃”（被问到时的解释）三条**并存**，各自保留说话日期（`observed_at`）、记下日期（`created_at`）、情境与语气（RC02）。纠正会生成新版本，旧说法作为历史保留（RC06）。本单元只负责**想得起来**；“发现矛盾时自然地问一句”是下一单元。

## 4. 保证与验证

- 一次想起看到的是同一时刻的状态：在本人 Owner 行上持 SHARE 锁直到 COMMIT，所以会**等**正在进行的保存完成，再完整看到它（RC08）。
- 翻页游标绑定同一次想起（同一查询、身份、Client、`profile:'recall'`），与普通读取的游标不能互换；记忆一变化就失效（STALE_CURSOR，RC07）。
- 后端二次核对回复：如果回复把推测或其他状态当成“你说过的”，返回 INTEGRITY_ERROR，绝不报成功（RC09）。
- 默认关闭；只开放 get／search；只读角色没有任何表写入权限，网关不能直接调用内部函数（RC10）。

**准确结果：** Node v22.22.3、PostgreSQL 17.11（无 TCP，fsync on）；RC01–RC10 **10/0／6039.444208ms**，exit 0，清理确认，网络拒绝 0。

**变异测试：** 16 个临时变异检出 14 个。补测之前漏掉的两个（数据库自身拒绝其他状态、只有 recall 没有 read 时看不到任何内容），补测后均已检出。另 2 个是等价变异，测试无法区分：
- 开头的 `client_valid` 复查：`bind_caller` 已经检查过，结尾也会再查一次；
- 游标里的 `profile` 标记：普通读取游标的绑定结构本来就不同。

两处都保留为纵深防御。写入／审阅 overlay 未改动，WS／WR 未重跑；D／RS 不加载本叠加层，也未重跑。

## 4.5 recall-local.1（带“你否定过”）

- **请求：** 和 0.1 的 `knowledge.get`／`knowledge.search` 完全一样，只是把 `api_version:'0.1'` 换成 `version:'recall-local.1'`；正文由**未改动**的 0.1 校验器检查。0.1 格式的请求、旧版本号、多余字段、其他操作一律 INVALID_REQUEST（客户端和数据库各自拒绝）。
- **回复：** 同样把版本号换掉；每条记忆写成 `{ memory, standing }`，`memory` 就是 0.1 recall 给出的那条完整记录（`get` 为 `{ item:{ memory, standing } }`，`search` 为 `{ items:[…], next_cursor }`）。
- **实现：** 数据库里两个入口共用同一个 `recall_core`：0.1 入口（`recall_dispatch`）输出不变，新入口（`recall_marked_dispatch`）多给出标记。标记在同一把 Owner 锁下、和记忆一起读出；共用的 `standing` 函数现在由本叠加层定义（替身一律 basis，装上纠正叠加层后原地替换为真实判断）。翻页游标按入口分开绑定（`profile:'recall-local.1'`），两边不能混用。
- **客户端：** [recall-marked-request.mjs](recall-marked-request.mjs) 把回复还原成 0.1 的样子，交给未改动的 0.1 校验器核对，再检查每条都有、且只有两种取值的标记；[recall-marked-rpc-backend.mjs](recall-marked-rpc-backend.mjs) 由 0.1 recall 后端派生，传输防护和“只给你自己说的话”的二次核对完全相同。
- **不需要 `correct` 授权**（藏起来会让被否定的记忆被当作依据）；网关不能直接调用 `standing`。
- **验证：** RC01–RC12 **12/0／5876.379501ms**（新增 RC11：同样的记忆加标记、0.1 回复不变、没有 recall 授权照样看不到；RC12：请求格式、游标互不通用、数据库自身拒绝错误格式和配置、伪造回复一律 INTEGRITY_ERROR、权限边界）。真实否定后的标记由 CR14 验证（见 [纠正](RPC_LOCAL_CORRECTION.md)）。变异 37/38（1 个与此前相同的等价变异：客户端开头的复查）。

## 4.6 recall-local.2（再带“你怎么说的”）

- **请求：** 同 §4.5，只是版本号换成 `version:'recall-local.2'`；`recall-local.1` 和更早的版本号被拒绝（客户端和数据库各自拒绝）。
- **回复：** 每条记忆写成 `{ memory, standing, tone }`；`memory` 仍是 0.1 recall 给出的那条完整记录。
- **实现：** `apply_recall` 在同一把 Owner 锁下随每条记忆读出 `{ standing, tone }`，按位置配对（裁剪只从末尾去掉，所以不会张冠李戴）。共用的 `tone_now` 由本叠加层定义替身（一律 `plain`），装上[语气叠加层](RPC_LOCAL_TONE.md)后原地替换为真实答案，各角色的执行权不变。
- **验证：** 12/0／5636.527594ms（RC11 检查 `tone`、0.1 回复没有多余字段；RC12 新增：旧版本号被拒绝、伪造回复缺 `tone`／未知的词／`null`、权限边界）。真实语气由 TO10 跨五处验证（见[语气](RPC_LOCAL_TONE.md)）。

## 5. 如实说明

- **这是 API 0.1 之外的叠加层**，不是契约变更。若要成为正式接口，需要单独的契约版本：明确 recall 授权、可见集合与游标语义。
- `recall` 授权、Client 与 Grant 都是合成管理员数据；真实的授予／撤销流程、界面和托管部署都没有实现。
- 匹配仍是标题子串匹配（沿用读取切片），不是语义检索；“在合适时机主动想起”尚未实现，需要真实反馈后再做。
- 桥接只是测试序列化，不是 PostgREST 或网络；本地事务原子性也不等于可靠的托管服务。
- 来源引用（source_refs）授权未实现，非空即拒绝；Evidence 存储与读取同样未实现。
- 没有“彻底抹掉”（用户决定什么都不删，见 [keep-local.0](RPC_LOCAL_KEEP.md)）；“忘了”不是删除，而是纠正，见 [correction-local.0](RPC_LOCAL_CORRECTION.md)。

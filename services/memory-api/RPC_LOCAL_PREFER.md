# 本地“你明确说的喜好悄悄记牢”（prefer-local.0）——测试用本地接口，不是 API 0.1 变更

> 用户选择（2026-11-17，`quiet_preference`）：**你明确说的喜好悄悄记牢**。比如你说“我喝咖啡不加糖”，以后它就照着做，不再问，也不每次提起“我记得你不加糖哦”。
> 产品方向见 [Companion §4.6](../../docs/architecture/PERSONAL_IDENTITY_AND_COMPANION.md#character-and-judgment) 第 3、5 条：以过往为准，不事事请示；记性好的表现是“做对的事”，不是“提起记得的事”。**什么时候用、怎么用、要不要提，是将来模型的判断**；本单元不替它判断，只给它一份可信的清单：你亲口说过的喜好，最新的在前，每条写明“可以直接照做”还是“为什么不行”。
> 本单元只在全新临时 PostgreSQL 17.11＋合成数据上运行；没有云端、真实账号／数据、费用或部署，也没有接入任何大模型。

## 1. 只写死的信任底线

| 底线 | 例子 | 测试 |
|---|---|---|
| 只列**你说过的** | “我喝咖啡不加糖”列出，`settled: true`；AI 猜的“你不爱吃辣”（哪怕你确认过）不列，所以永远不会被当成你说过的话悄悄照做；“我住在仁川”是事实不是喜好，不列；别人的记忆不列 | PR01 |
| 否定过的不能照做 | 你后来说“其实我现在喝咖啡加糖了”纠正了旧的那条（[correction-local.0](RPC_LOCAL_CORRECTION.md)）→ 旧的照样列出、不隐藏，标为 `why_not: negated`；新的那条可以照做 | PR02 |
| 玩笑不能当真照做 | “我最爱加班了”被你自己说成玩笑（[tone-local.0](RPC_LOCAL_TONE.md)）→ `joke`；伙伴觉得“可能是玩笑”→ `maybe_joke`；你说过“我是认真的”→ 可以照做 | PR02 |
| 改主意就是新的经历 | 你把“我最爱加班了”改成“其实我挺喜欢加班的”→ 这条排到最前，语气从头算（玩笑说的是旧的那句），旧的那句也留着 | PR02 |
| 只在算数的时候列 | “下周开始我不喝咖啡”下周才列；“上周我想吃清淡点”那一阵过去就不列（记忆本身还在） | PR03 |
| 翻页不漏不重 | 同一毫秒里记下的几条，一页两条地翻也一条不少、一条不重 | PR03 |
| 只有你允许才行 | 需要新的授权动作 `prefer`（默认无人拥有），而且只列现在能想起的（需要 `recall`）；某个领域被拒绝就不列那个领域的 | PR03 |
| 只读、什么都不改 | 看一次清单不改任何记忆、版本或计数；角色不能插入／修改／删除任何表，也不拥有任何表；没有自己的表 | PR01、PR05 |

**刻意没有的东西：** “确认一下”“提醒你”字段、多久提一次、“用过几次”的计数。分寸留给模型（设备端连这些字段都拒收，PR04）。

## 2. 接口（本地，`prefer-local.0`）

请求格式：`{ version:'prefer-local.0', request_id, operation, context, body }`，context 由**未改动**的 0.1 校验器检查。

- `prefer.list` `{ limit, after }`：`limit` 为 1–50；`after` 为 `null` 或上一页给的 `next`（`{ updated_at, record_id }`，毫秒精度的 UTC 时间）。返回 `{ preferences:[{ record_id, version, said_at, updated_at, standing, tone, settled, why_not }], next }`。

顺序：最近说过或改过的在前（`updated_at` 降序，同一时刻按 `record_id` 降序）。只有这一页满了才给 `next`，指向这一页最后一条；翻页不漏、不重复（PR03）。`said_at` 是你第一次说的时间，`updated_at` 是现在这一版的时间。

**判断顺序（写死的只有这些）：** 你否定过 → `negated`；是玩笑 → `joke`；可能是玩笑 → `maybe_joke`；否则 `settled: true`、`why_not: null`（平常说的和“认真的”都可以照做）。设备端用 `standing` 和 `tone` 重新推一遍，并检查顺序、不重复、条数、`next` 和 `said_at` 不晚于 `updated_at`，对不上就当伪造回复。

## 3. 组成

| 部分 | 文件 |
|---|---|
| 数据库叠加层 | [sql/prefer-fixture.sql](sql/prefer-fixture.sql)：只读角色 `pi1_memory_rpc_preferer_v1`（不能改任何东西、不拥有任何表）、`may_prefer`／`prefer_why_not`／`valid_prefer_request`／`apply_prefer`／`run_prefer`／`prefer_dispatch` |
| 本地校验 | [prefer-request.mjs](prefer-request.mjs)：严格的请求解码与回复校验（多出任何字段都拒绝，包括“提醒”字段） |
| 宿主侧后端 | [prefer-rpc-backend.mjs](prefer-rpc-backend.mjs)：由语气后端派生，传输防护相同（单次发送、严格限长回复、结果未知即 UNAVAILABLE、默认关闭） |
| 测试 | [prefer-rpc-sql.test.mjs](prefer-rpc-sql.test.mjs)、[prefer-sql-fixtures.mjs](prefer-sql-fixtures.mjs)，通过 verify-sql 白名单运行 |

**未改动：** API 0.1 契约、严格 JSON 解码器、读取／写入／审阅／recall／tension／moment／meaning／timely／correction／keep／tone／banter 叠加层的代码与测试、`rpc-backend.mjs`、`run_read`、`fingerprint.mjs`。只改了 verify-sql 白名单（加入本测试）；授权动作约束 `grants_actions_check` 在本叠加层中重新定义，加入 `banter` 与 `prefer`，保留原有动作。本叠加层在语气叠加层之后加载，不需要 banter。

## 4. 验证

- **PR 套件：** Node v22.22.3、PostgreSQL 17.11（无 TCP，fsync on）。PR01–PR05 **5/0／4753.837111ms**，exit 0，清理确认，网络拒绝 0。
- **变异测试：** 51 个临时变异，检出 50 个。首轮 46/51（覆盖判断顺序、只列喜好／只列你说的／只列现在能想起的、授权动作、翻页游标与顺序、多取一条判断“还有更多”、`said_at`／版本／standing／tone 照实给出、数据库形状检查、只读角色与不拥有表、内部函数不可达、设备端逐条核对）。漏网 5 个：其中 4 个是测试没覆盖到的情况——“既被否定又可能是玩笑”时先说否定、同一毫秒保存的几条翻页不漏、`next` 时间对但指向别的记录、多给条数却不给 `next`——随即在 PR02／PR03／PR04 补上，单独复跑全部检出，PR 套件复跑即上面的结果。剩下 1 个是等价变异（`js_why_any`：设备端已要求 `why_not` 与 `standing`／`tone` 推出的结果完全相同，单独的取值检查是多余的），不追。
- **其他套件：** 其他叠加层的代码未改，不加载本叠加层，未重跑（verify-sql 只多了一个白名单项）。

## 5. 如实说明

- **这是 API 0.1 之外的本地接口**，0.1 宿主和官方客户端都不支持。若要成为正式接口，需要单独的契约版本。
- **数据库管不到“照做”那一刻：** 清单只说哪些可以照做、哪些为什么不行；真正去做、要不要提一句，由将来的模型决定，本单元管不到。
- **听出“这是个喜好”不在这里：** 从对话里听出“我喝咖啡不加糖”并记成一条喜好（`kind: preference`），要靠将来的模型；本单元只列已经记下的。从抱怨里推断“你可能不喜欢”是另一件事（推断需确认），也不在这里。
- **两条喜好互相矛盾时不替你裁决：** 没有被纠正、两条都列出；以哪条为准由模型参考新旧和语境，拿不准时可以轻轻问（[tension-local](RPC_LOCAL_TENSION.md)）。
- **都是合成数据：** `prefer` 授权与 Client 是合成管理员数据。
- **不是托管服务：** 桥接只是测试序列化，不是 PostgREST 或网络；本地事务原子性不等于可靠的托管服务。

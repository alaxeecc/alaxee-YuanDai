# 本地“从抱怨里听出不喜欢”（dislike-local.0）——测试用本地接口，不是 API 0.1 变更

> **聊天里说“不是”也算数（用户选择 `guess_from_chat`）：** 猜测还在等你确认时，你在聊天里说“没有啊，我挺喜欢重口味的”，这句话可以[纠正](RPC_LOCAL_CORRECTION.md)这个猜测（correction-local.2）：清单里它仍是 `pending`，但标 `negated`（`why_not: negated`），照样列出；之后不能再给它添依据，它换个说法也一样。你之后自己在确认页面点“对”，它才重新可用。本接口的请求和回复形状不变（DL07）。

> **换个说法再猜也不行（用户选择 `no_repeat_denied_guess`）：** 你对“你可能不喜欢重口味”说过“不是”之后，它又猜出一条新的“你可能不爱吃咸的”：伙伴标出“和那条是一回事”（[correction-local.3](RPC_LOCAL_CORRECTION.md) 的 `correction.same`）后，清单里它同样标 `negated`、照样列出，不能再给它添依据；一字不差地重提的，不用标就直接不能添（DL08）。

> 用户选择（2026-11-17，`complaint_to_dislike`）：**从抱怨里听出不喜欢**。比如你说“这家外卖味道一般”，它记下你可能不太喜欢；这是它猜的，所以不会当成你说过的话，拿不准时才轻轻问一句。
> 产品方向见 [Companion §4.6](../../docs/architecture/PERSONAL_IDENTITY_AND_COMPANION.md#character-and-judgment) 第 1、2 条和 §4.5：**存经历，不存结论**；只有当系统想把一个猜测单独存下来时，才需要你确认。
> 本单元只在全新临时 PostgreSQL 17.11＋合成数据上运行；没有云端、真实账号／数据、费用或部署，也没有接入任何大模型。

## 0. 三样东西，各是各的

| 东西 | 例子 | 存在哪里 | 算不算你说的 |
|---|---|---|---|
| 你的原话（经历） | “这家外卖味道一般” | 原有的记忆（`user_stated`） | 算 |
| 它的猜测 | “你可能不喜欢这家外卖” | 原有的写入接口，作为**推测**（`inferred`）的喜好；你确认之前一直是“待确认” | **永远不算**，确认了也只是“你认可的猜测” |
| 猜测从哪听来的（本单元新增） | “这个猜测是从‘这家外卖味道一般’听出来的” | `dislike_notes`，只增不改 | — |

所以：猜测不会出现在[“你说过的喜好”清单](RPC_LOCAL_PREFER.md)里，也不会被当成你说过的话悄悄照做。

## 1. 只写死的信任底线

| 底线 | 例子 | 测试 |
|---|---|---|
| 只能从**你说过的话**里听出来 | 依据必须是你本人现在能想起的话；别的猜测（哪怕你确认过）不能当依据；别人的记忆不行；猜测不能拿自己当依据 | DL01、DL02、DL05 |
| 只给猜测记依据 | 你的原话、推测出来的“事实”（不是喜好）都不能被记成“猜测” | DL01 |
| 玩笑、可能是玩笑、你否定过的话不算依据 | “这家火锅难吃死了”＋“哈哈开玩笑的”→ 这句标 `holds: false`；猜测所有的依据都不算数时标 `why_not: no_footing`，照样列出、不隐藏；你说过“我是认真的”就算 | DL02 |
| 你说了算 | 你确认“对，那软件真不好用”→ `confirmed`，依据保留；你否认“没有啊，我挺喜欢重口味的”→ `rejected`，标 `negated`，照样显示，之后不能再给它添依据 | DL02 |
| 改写猜测就要重新找依据 | 它把“可能不喜欢这家火锅”改成“可能不喜欢火锅”→ 原来的依据不自动带过去（`no_footing`），旧的记录和旧版本都留着；确认／否认不算改写，依据保留 | DL02 |
| 只有你允许才行 | 需要新的授权动作 `dislike`（默认无人拥有）；看不到的猜测不列；不能想起的话不当依据显示 | DL03 |
| 不悄悄覆盖 | 同一个 id 重发得到原来那条（`created:false`）；内容不同返回 VERSION_CONFLICT；同一句话对同一个猜测只记一次，同时到达也只存一条；每个猜测最多 20 条依据（存储上限，不是分寸规则） | DL01、DL04 |
| 什么都不删 | 记录只增不改；外键不级联，没有触发器；记依据、看清单都不改任何记忆 | DL01、DL06 |

**刻意没有的东西：** “提醒你”“必须几天内确认”“问过几次”这类字段。要不要按“可能不喜欢”去做、做得多轻、要不要问一句，都是模型的分寸（设备端连这些字段都拒收，DL05）。

## 2. 接口（本地，`dislike-local.0`）

请求格式：`{ version:'dislike-local.0', request_id, operation, context, body }`，context 由**未改动**的 0.1 校验器检查。

- `dislike.note` `{ note_id, guess_record_id, version, from_record_id }`：记下“这个猜测（当前版本）是从你这句话里听出来的”。返回 `{ note:{ note_id, guess_record_id, guess_version, from_record_id, made_at }, created }`。
- `dislike.list` `{ limit, after }`（1–50，翻页同 prefer-local）：列出所有记过依据的猜测，最近改过的在前。返回 `{ guesses:[{ record_id, version, guessed_at, updated_at, review, standing, from, why_not }], next }`。
  - `review`：`pending`（待确认）／`confirmed`／`rejected`。
  - `from`：现在还能想起的依据，每句一次，先说的在前：`{ record_id, said_at, standing, tone, holds }`。
  - `why_not`：你否认或否定过 → `negated`；没有一句依据还算数 → `no_footing`；否则 `null`。

设备端会用 `standing`／`tone` 重新推出 `holds` 和 `why_not`，检查“被否认的一定标 negated”、依据的顺序和不重复、猜测不拿自己当依据，以及条数、顺序、`next`；对不上就当伪造回复。

## 3. 组成

| 部分 | 文件 |
|---|---|
| 数据库叠加层 | [sql/dislike-fixture.sql](sql/dislike-fixture.sql)：只能插入的角色 `pi1_memory_rpc_disliker_v1`（对记忆只读，唯一能写的是 `dislike_notes`，且只能插入）、按猜测的事务级咨询锁、`dislike_guess`／`dislike_same_guess`／`dislike_from`／`apply_dislike`／`run_dislike`／`dislike_dispatch` |
| 本地校验 | [dislike-request.mjs](dislike-request.mjs)：严格的请求解码与回复校验 |
| 宿主侧后端 | [dislike-rpc-backend.mjs](dislike-rpc-backend.mjs)：由语气后端派生，传输防护相同（单次发送、严格限长回复、结果未知即 UNAVAILABLE、默认关闭） |
| 测试 | [dislike-rpc-sql.test.mjs](dislike-rpc-sql.test.mjs)、[dislike-sql-fixtures.mjs](dislike-sql-fixtures.mjs)，通过 verify-sql 白名单运行 |

**未改动：** API 0.1 契约、严格 JSON 解码器、读取／写入／审阅（猜测的提出和确认仍走原有接口）／recall／tension／moment／meaning／timely／correction／keep／tone／banter／prefer 叠加层的代码与测试、`rpc-backend.mjs`、`run_read`、`fingerprint.mjs`。只改了 verify-sql 白名单（加入本测试）；授权动作约束 `grants_actions_check` 在本叠加层中重新定义，加入 `banter`、`prefer`、`dislike`，保留原有动作。本叠加层在语气叠加层之后加载。

## 4. 验证

- **DL 套件：** Node v22.22.3、PostgreSQL 17.11（无 TCP，fsync on）。DL01–DL06 **6/0／9767.701455ms**，exit 0，清理确认，网络拒绝 0。
- **变异测试：** 82 个临时变异全部检出。首轮 80/82，覆盖：只认推测的喜好、只从你现在能想起的原话听出、授权／可读、待确认／确认／否认、否认的标 negated 且不再添依据、玩笑／可能是玩笑／否定过的不算依据、“我是认真的”算、改写才丢依据（确认不丢）、判断顺序、同一句只记一次、不悄悄覆盖、并发、存储上限、翻页与顺序、数据库形状检查、只能插入、外键不级联、无触发器、内部函数不可达、设备端逐条核对。漏网的 2 个是测试缺口：“你自己说的喜好被当成猜测”（只试过事实，被种类检查先挡住了）、伪造的不存在日期同时打乱了顺序（被别的检查挡住）。随即在 DL01／DL05 补上，单独复跑都检出，DL 套件复跑即上面的结果。
- **其他套件：** 其他叠加层的代码未改，不加载本叠加层，未重跑（verify-sql 只多了一个白名单项）。

## 5. 如实说明

- **这是 API 0.1 之外的本地接口**，0.1 宿主和官方客户端都不支持。若要成为正式接口，需要单独的契约版本。
- **听不出来：** 判断“这家外卖味道一般”是在抱怨、该猜成“可能不喜欢这家外卖”，要靠将来的模型；目前没有接入，测试由测试本身扮演伙伴。本单元只保存记下的结果，并守住依据必须是你的原话。
- **待确认的猜测怎么用不在这里：** 比如“先不推荐那家”这种轻轻的做法，还是开口问一句，都是模型的分寸。猜测在你确认之前不会出现在“想起你说过的话”里（原有规则，未改）。
- **“拿不准时轻轻问”** 可以用已有的[“问一句”](RPC_LOCAL_TENSION.md)；本单元不新增提问规则。
- **都是合成数据：** `dislike` 授权与 Client 是合成管理员数据。
- **不是托管服务：** 桥接只是测试序列化，不是 PostgREST 或网络；本地事务原子性不等于可靠的托管服务。

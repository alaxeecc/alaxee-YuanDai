# 本地“接得住你的玩笑”（feedback-local.0）——测试用本地接口，不是 API 0.1 变更

> 用户选择（2026-11-17，`take_your_joke`）：**接得住你的玩笑**。比如你半开玩笑说“我又胖了，都怪你提醒我吃饭”，它知道你在开玩笑，不会当真去道歉，也不会从此不提醒你吃饭。
> 产品方向见 [Companion §4.6](../../docs/architecture/PERSONAL_IDENTITY_AND_COMPANION.md#character-and-judgment) 第 4、6 条和 §4.5：会开玩笑也接得住玩笑；**存经历，不存结论**；怎么回应由模型判断。
> 本单元只在全新临时 PostgreSQL 17.11＋合成数据上运行；没有云端、真实账号／数据、费用或部署，也没有接入任何大模型。

## 0. 它回答的是哪个问题

它做过什么、你怎么回的，原本就记成了经历（[moment-local](RPC_LOCAL_MOMENT.md)：你回了一句话，或者没回）；你那句话是什么语气，也原本就有记录（[tone-local](RPC_LOCAL_TONE.md)）。
在它**打算改变做法之前**，模型需要一个可信的回答：**你回的这些话里，哪些算是要它改的意见？** 本单元只给这份清单，自己什么都不存、不改、不藏。

| 你的回复 | 清单里怎么写 | 意思 |
|---|---|---|
| “我又胖了，都怪你提醒我吃饭”＋“哈哈开玩笑的” | `counts:false`，`why_not:'joke'` | 是玩笑，不当真：不道歉、不停止提醒 |
| “别再提醒我吃饭了” | `counts:true` | 算你的意见 |
| “这次真的吃不下”（它觉得可能是玩笑） | `counts:false`，`why_not:'maybe_joke'` | 拿不准就不改做法；要不要轻轻问一句是模型的分寸 |
| “我真的不想被提醒了”＋你说“我是认真的” | `counts:true`，`tone:'earnest'` | 你说了算，压过它“可能是玩笑”的感觉 |
| “提醒得好烦”，后来你说“其实那次没烦” | `counts:false`，`why_not:'negated'` | 照样列出、不隐藏，只是不再当依据 |
| 没回（`no_reply`） | 不列 | 那是一个事实，留在 moment 清单里；不是你说的话 |

## 1. 只写死的信任底线

| 底线 | 例子 | 测试 |
|---|---|---|
| 你说是玩笑的，永远不算要改的意见 | 上表第一行 | FB01 |
| 它觉得可能是玩笑的，也不算；你说“我是认真的”就算 | 上表第三、四行 | FB01 |
| 你否定过的不算，先看否定 | 否定过又被觉得“可能是玩笑”的，标 `negated` | FB01 |
| 只算**你自己的原话** | 它自己做的事只作为“它做了什么”显示；“没回”不列；你的话后来被改成只是推测的，不再列 | FB01、FB02 |
| 只列 moment 清单本来就会显示的 | 它针对的记忆里有一条你不允许它用（`moment`），整件事都不列；你否认“这句不是我说的”，那句不列 | FB02 |
| 只有你允许才行 | 需要新的授权动作 `feedback`（默认无人拥有）；没有 `recall` 时你想不起来的话也不列 | FB02、FB05 |
| 只是你自己的 | 别人的经历，哪怕事件 id 相同，也不会出现 | FB02 |
| 只读，什么都不删 | 看清单不改任何记忆、反应或版本号；专用角色没有任何插入／修改／删除权限，也没有自己的表 | FB01、FB05 |

**刻意没有的东西：** 分数、心情、“被抱怨了几次”这类字段。听到玩笑后用玩笑接、笑一笑，还是什么都不说，都是模型的分寸。

## 2. 接口（本地，`feedback-local.0`）

请求格式：`{ version:'feedback-local.0', request_id, operation, context, body }`，context 由**未改动**的 0.1 校验器检查。

- `feedback.list` `{ kind, limit, after }`：`kind` 为 `null` 或 moment 的种类（如 `reminder`）；`limit` 1–50；`after` 为 `null` 或上一页给的 `next`。
- 返回 `{ replies:[{ moment_id, kind, text, recorded_at, record_id, noted_at, standing, tone, counts, why_not }], next }`。
  - `kind`／`text`／`recorded_at`：它做了什么、什么时候做的。
  - `record_id`／`noted_at`：你回的那句话、什么时候回的。
  - `why_not`：`negated` → `joke` → `maybe_joke`，按这个顺序判断；都不是就是 `null`，此时 `counts:true`。
  - 排序：最近回的在前（同一毫秒再按事件 id、话的 id），翻页不漏不重；整页才有 `next`，并且正好指向最后一条。

设备端会用 `standing`／`tone` 重新推出 `why_not` 和 `counts`，并检查种类、顺序、条数和 `next`；对不上就当伪造回复（INTEGRITY_ERROR）。

## 3. 组成

| 部分 | 文件 |
|---|---|
| 数据库叠加层 | [sql/feedback-fixture.sql](sql/feedback-fixture.sql)：只读角色 `pi1_memory_rpc_feedbacker_v1`（只有 SELECT，外加 principals 的共享行锁）、`may_feedback`／`feedback_why_not`／`valid_feedback_request`／`apply_feedback`／`run_feedback`／`feedback_dispatch` |
| 本地校验 | [feedback-request.mjs](feedback-request.mjs)：严格的请求解码与回复校验 |
| 宿主侧后端 | [feedback-rpc-backend.mjs](feedback-rpc-backend.mjs)：由语气后端派生，传输防护相同（单次发送、严格限长回复、结果未知即 UNAVAILABLE、默认关闭） |
| 测试 | [feedback-rpc-sql.test.mjs](feedback-rpc-sql.test.mjs)、[feedback-sql-fixtures.mjs](feedback-sql-fixtures.mjs)，通过 verify-sql 白名单运行 |

**未改动：** API 0.1 契约、严格 JSON 解码器、读取／写入／审阅／recall／tension／moment／meaning／timely／correction／keep／tone／banter／prefer／dislike 叠加层的代码与测试、`rpc-backend.mjs`、`run_read`、`fingerprint.mjs`。只改了 verify-sql 白名单（加入本测试）；授权动作约束 `grants_actions_check` 在本叠加层中重新定义，加入 `feedback`，保留原有动作。本叠加层在语气叠加层之后加载。

## 4. 验证

- **FB 套件：** Node v22.22.3、PostgreSQL 17.11（无 TCP，fsync on）。FB01–FB05 **5/0／7480.580857ms**，exit 0，清理确认，网络拒绝 0。
- **变异测试：** 64 个临时变异全部检出。首轮 60/64，覆盖：只算你的原话、授权动作、moment 可见性、种类过滤、按所有者连接、玩笑／可能是玩笑／否定过的判断及其顺序、counts、语气与 standing 字段、两个时间不混用、翻页（含同一毫秒）、排序、next、数据库形状检查、只读角色、没有自己的表、内部函数不可达、设备端逐条核对。漏网的 4 个都是测试缺口：你的话被改成推测后**又被你确认**仍不算原话（只试过待确认的，被“想不起来”先挡住）；伪造的不存在日期被时间先后检查先挡住；伪造的未知 standing；伪造“又给一遍上一页”时 next 也错了，被别的检查挡住。随即在 FB02／FB04 补上，这 4 个单独复跑都检出，FB 套件复跑即上面的结果。
- **其他套件：** 其他叠加层的代码未改，不加载本叠加层，未重跑（verify-sql 只多了一个白名单项）。

## 5. 如实说明

- **这是 API 0.1 之外的本地接口**，0.1 宿主和官方客户端都不支持。若要成为正式接口，需要单独的契约版本。
- **听不出玩笑：** 判断“我又胖了，都怪你提醒我吃饭”是玩笑，要靠你自己说“开玩笑的”，或者将来的模型觉得“可能是玩笑”；目前没有接入模型，测试由测试本身扮演伙伴。本单元只把已经记下的语气如实用上。
- **怎么接玩笑不在这里：** 回一句玩笑、笑一笑，还是照常提醒，都是模型的分寸；本单元不新增任何回应规则。
- **共享锁：** 读的时候对你的 principals 行加共享锁，和其他只读叠加层一样；本单元没有专门的并发测试。
- **都是合成数据：** `feedback` 授权与 Client 是合成管理员数据。
- **不是托管服务：** 桥接只是测试序列化，不是 PostgREST 或网络；本地事务原子性不等于可靠的托管服务。

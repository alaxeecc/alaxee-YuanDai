# 本地“按意思找经历”（meaning-local.1）：测试用本地接口，不是 API 0.1 变更

> **meaning-local.1（用户选择“各处都带上‘你否定过’”）：** 每条结果多一个 `standing`：`basis`（可以作为依据）或 `negated`（你用自己的话否定过）。被否定的记忆**照样出现**，不隐藏、不是禁忌，只是标明不再作为依据；要不要提、怎么提仍由将来的模型判断。没装纠正叠加层时不可能有否定，一律 `basis`。回复格式变了，所以版本从 .0 升为 .1。

> 产品方向（用户选择 `semantic_recall`，成本方案选 `local_model`）：说“外卖”时，也能想起你说过的“昨晚点的那家饭不太好吃”，哪怕两句话一个字都不一样。
> **内容不出设备、不花钱：** 意思由本机上的小模型计算（[services/meaning-embedder](../meaning-embedder/README.md)，CPU、离线），数据库只收到一串数字，从不收到你说的话或查询的词。
> 本单元建立在 [“想起你说过的话”](RPC_LOCAL_RECALL.md) 之上，只在全新临时 PostgreSQL 17.11＋合成数据上运行；没有云端、真实账号／数据、费用或部署。

## 1. 怎么工作

1. **记下意思：** 一条记忆保存后，本机模型把它的文字（标题＋原话里的文字，`textOfMemory`）变成 512 个数字（向量），调用 `meaning.index` 存下。这些数字是**派生数据**：记忆本身一个字都不变，随时可以重算。
2. **按意思找：** 找东西时，本机模型把查询词也变成 512 个数字，调用 `meaning.search`。数据库逐条比较（余弦相似度），按分数从高到低返回 `record_id`、`version`、`score`，**不返回存的数字，也不判断“算不算相关”**，多接近才算相关由调用方判断。
3. **再按原来的方式想起：** 拿到 id 后，通过已有的 recall 读出原话、日期与情境（MN01 验证了这条完整路径）。

## 2. 只写死的信任底线

| 底线 | 说明 | 测试 |
|---|---|---|
| 内容不出设备 | 请求里只有数字；数据库表里没有文字列。测试检查传给数据库的全部参数，不含任何查询词或记忆原文 | MN01、MN10 |
| 只找你能想起的、并且要授权 | 只有你当前能想起的记忆（与 recall 同一范围）才能被记下意思或被找到；还需新的授权动作 `meaning`（默认无人拥有）。AI 推测、别人的记忆、不存在的记忆：NOT_FOUND；没有授权：FORBIDDEN。授权被收回后立刻找不到 | MN02 |
| 别人的数字不参与比较 | 即使别人的一条数字和查询完全相同，也不会被比较或返回 | MN02 |
| 被拒绝就不再找到 | 被拒绝的记忆不再出现，也不能再记下意思 | MN03 |
| 数字属于某一个版本 | 意思必须由当前版本的文字算出（旧版本：VERSION_CONFLICT）；数字对应的版本与记忆当前版本不一致时不参与比较；不会用旧数字覆盖新数字 | MN04 |
| 不同模型的数字从不混比 | 只和同一模型的数字比较；未登记的模型、个数不对（511／513 个）、不是单位长度、格式不对（多于 6 位小数、加号、空格、科学计数法）一律 INVALID_REQUEST。数据库自己也检查，不依赖客户端 | MN05 |
| 彻底抹掉时一并清除（已决定不提供，守护下走不到） | 记忆被墓碑化或删除时，在同一事务中删除它的数字；其他记忆的数字不受影响；没提交的“忘记”不删除任何东西 | MN07 |
| 记忆本身不动 | 记下意思、查找都不改变任何记忆（数据／策略 epoch 不变）| MN01 |
| 同时到达也只有一份 | 同一条记忆同时被记两次，数据库逐个处理，只留一行，第二次返回 `created:false` | MN06、MN08 |
| 不会把伪造的回复当成功 | 回复里多出存的数字、分数越界、顺序不对、超过条数、版本不符、request_id 不符：INTEGRITY_ERROR | MN09 |

**刻意没有的东西：** 相关度阈值、“算不算相关”的判断、自动推荐。数据库只给分数；什么时候想起、想起后说不说，留给将来接入的模型。

## 3. 接口（本地，`meaning-local.1`）

请求格式：`{ version:'meaning-local.1', request_id, operation, context, body }`，context 由**未改动**的 0.1 校验器检查。

- `meaning.index` `{ record_id, version, model_id, vector }`：记下一条记忆当前版本的意思。同一版本重记会替换数字。返回 `{ indexed:{ record_id, version, model_id, indexed_at }, created }`。
- `meaning.search` `{ model_id, vector, limit }`：`limit` 为 1–20。返回 `{ matches:[{ record_id, version, score, standing:'basis'|'negated' }] }`，按分数从高到低，分数相同时按 id 排序。
- **数字的写法：** `vector` 是**一个文本**，内容是逗号分隔、每个固定 6 位小数的数字，例如 `"0.016801,-0.059112,…"`（`encodeVector`／`decodeVector`）。原因：共用的严格 JSON 解码器（固定契约，未改动）规定数组最多 128 项，放不下 512 个数字；固定小数位的文本精确、好限长。每个数字绝对值不超过 1，最多 1536 个。

## 4. 组成

| 部分 | 文件 |
|---|---|
| 本机模型 | [services/meaning-embedder](../meaning-embedder/README.md)：`bge-small-zh-v1.5` int8（24 MB，不进 git）、`onnxruntime-node` 1.31.1，强制关闭其自带遥测 |
| 数据库叠加层 | [sql/meaning-fixture.sql](sql/meaning-fixture.sql)：`meaning_models`（登记模型与数字个数）、`meaning_vectors`（只有数字，外键级联删除）、角色 `pi1_memory_rpc_meaning_v1`（唯一可写的表是 `meaning_vectors`）、墓碑触发器、`apply_meaning`／`run_meaning`／`meaning_dispatch` |
| 本地校验 | [meaning-request.mjs](meaning-request.mjs)：严格请求解码、数字文本编码／解码、回复校验（不允许回复里带数字、必须有序、不超过条数）|
| 宿主侧后端 | [meaning-rpc-backend.mjs](meaning-rpc-backend.mjs)：由 moment 后端派生，传输防护相同（单次发送、严格限长回复、结果未知即 UNAVAILABLE、默认关闭）|
| 测试 | [meaning-rpc-sql.test.mjs](meaning-rpc-sql.test.mjs)、[meaning-sql-fixtures.mjs](meaning-sql-fixtures.mjs)，通过 verify-sql 白名单运行；测试里用**真实的本机模型**计算数字 |

**未改动：** API 0.1 契约、严格 JSON 解码器、读取／写入／审阅／recall／tension／moment 叠加层与后端、`rpc-backend.mjs`、`run_read`、identity SQL、`fingerprint.mjs`。授权动作约束 `grants_actions_check` 在本叠加层中重新定义，仅加入 `meaning`，保留原有动作。

## 5. 验证

- **MN 套件：** Node v22.22.3、PostgreSQL 17.11（无 TCP，fsync on）。MN01–MN10 **10/0／6619.36714ms**，exit 0，清理确认，网络拒绝 0。
- **本机模型套件：** E01–E06 **6/0／591.325683ms**，网络尝试 0。
- **变异测试：** 33 个临时变异检出 32 个，覆盖可见性、授权、版本、模型隔离、数字检查、条数与顺序、不泄露数字、两种忘记、角色边界、后端回复校验、默认关闭、请求校验。第一轮有 3 个未检出，其中两个是**数据库自己的**个数检查和格式检查（客户端先拦住了，测试没直接打到数据库），已补直连数据库的测试后检出。剩下的 `search_ignores_owner`（去掉按人过滤）是等价变异：另外两道按（人，记忆）查找的检查已经排除了别人的数字，MN02 的跨人测试也证明了结果不变。
- **开发中发现的问题：** ①512 个数字的数组过不了共用 JSON 解码器的 128 项上限，改为文本写法；②**模型运行库自带遥测**（详见 [embedder README](../meaning-embedder/README.md#遥测)）：默认会在主目录写入设备 ID，约一分钟后尝试连接 `mobile.events.data.microsoft.com`。verify-sql 的“子进程不得留下文件”检查最先发现了这些文件。现已强制关闭，E06 防回归。
- **meaning-local.1 复验：** MN01–MN10 **10/0／7046.227187ms**，exit 0，清理确认；变异 37/38（1 个与此前相同的等价变异）（新增：替身说成“否定过”、不给 meaning 角色执行权、对所有人开放、结果不带 standing、校验接受任意 standing）。“被否定时标成 negated”在 CR11 中验证。
- **其他套件：** verify-sql 白名单只增加了一项；其他套件不加载本叠加层，未重跑。

## 6. 如实说明

- **这是 API 0.1 之外的本地接口**，0.1 宿主和官方客户端都不支持。若要成为正式接口，需要单独的契约版本。
- **小模型有局限：** “外卖”能找到两条吃饭的抱怨，“电脑配件”能找到鼠标，“旅行”能找到海边；但“身体”排在前面的是海边（.382），医院复查只有 .366，**没找到**。分词不转小写（与官方配置一致），英文大写词可能变成未知词。
- **模型来源：** 模型文件取自 npm 上第三方 MIT 包 `dsh-code-search@0.1.0` 里打包的 `bge-small-zh-v1.5` int8 ONNX（固定 sha256），只取数据文件，不运行它的代码；**没有和 Hugging Face 官方文件逐字节比对**。
- **新依赖：** `onnxruntime-node@1.31.1`（MIT，Microsoft，安装约 307 MB），独立放在 `services/meaning-embedder`，版本与哈希锁定，`--ignore-scripts` 安装。这超出了此前“只用九个锁定包”的约定，因为本机模型必须有运行库。
- **逐条比较，按一个人的量设计：** 没有向量索引（本地 PostgreSQL 没有 pgvector）。若将来托管，需要 pgvector 之类的索引。
- **“彻底抹掉”已决定不提供：** 用户决定什么都不删；装上 [keep-local.0](RPC_LOCAL_KEEP.md) 后墓碑化和删除被数据库拒绝，这里的“一并清除”再也走不到。“忘了”是纠正，见 [correction-local.0](RPC_LOCAL_CORRECTION.md)。下面的测试保留为历史验证：MN07 在管理员事务里墓碑化／删除，证明数字在同一事务中被清除，随后回滚。MN04 中“数字版本与当前版本不一致”由管理员直接改数据模拟，因为修改记忆的操作未开放。
- **何时记下意思由调用方决定：** 保存记忆后不会自动计算；由对话层调用本机模型再 `meaning.index`。
- **都是合成数据：** `meaning` 授权与 Client 是合成管理员数据。
- **不是托管服务：** 桥接只是测试序列化，不是 PostgREST 或网络；本地事务原子性不等于可靠的托管服务。

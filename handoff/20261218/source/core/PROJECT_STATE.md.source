# PROJECT_STATE

只记重要检查点、关键决策和验证结果。**新的写在最上面。**
2026-12-02 重新梳理以前的记录（#1–#147：桌面版、语音、记忆、UE、本机模型……）在 [`docs/archive/PROJECT_STATE_2026-11.md`](docs/archive/PROJECT_STATE_2026-11.md)。
2026-12-08 再整理：12-02～12-05 的记录在 [`docs/archive/PROJECT_STATE_2026-12-early.md`](docs/archive/PROJECT_STATE_2026-12-early.md)。
长期记忆模块的状态见 [`memory/PROJECT_STATE.md`](memory/PROJECT_STATE.md)。

## 2026-12-18 · KR1 封闭集：换入 6 张修复图，重打 17 对训练包

- 按主人决定原位更新 `cand_04/36/42/45/53`、`t_kr1_34`。仅局部修复额外深点，两颗标志痣的保护区逐像素不变。其余 11 张图、17 份字幕及候选原图不变，64–66 未入包。
- [修复明细和新包校验值](design/yuandai/look/lora_dataset.md)：17 张图长边均为 1024，ZIP 的 `img/` 下 34 项逐一与训练目录一致。未启动训练。

## 2026-12-18 · KR1 新图 64–66：只归档，不入训

- 主人生成的三张 PNG 按画面朝向、表情重命名，原图逐字节核对一致。[候选清单与缺口](design/yuandai/look/lora_dataset.md)：64 优先复看；65 朝左但近侧嘴角点在她左脸；66 与现有回眸接近。下一轮先补朝左 3/4、双向正侧与双眼闭合。
- `lora_dataset/` 仍是 17 对。核验 ZIP：`img/` 下 17 张 JPG、17 份同名字幕，与本机训练目录逐一相符；无候选原图。未训练。

## 2026-12-17 · 远黛素材质检清理：封闭集 25→17、废案清仓（独立分支）

- 按主人决定删除 8 对裁切、字幕和对应原图：痣位冲突或多痣（cand_03/29/41/57/60、t_kr1_side），过度放大（cand_23/27）。存疑保留 cand_36/42/45/t_kr1_34；42 是唯一暗光档。
- 清除 r5_1..6、compare_r5、两张联系表及未跟踪的身体总板 v1。已跟踪文件可从 Git 历史恢复；总板仅留指纹，见[清理记录](design/yuandai/look/lora_dataset.md)。
- `lora_dataset.zip` 重打包为 17 对；脚本检查缺配，不识别新旧版本。换脸默认脸源从 cand_45 改为 `pick_kr_1_face.jpg`。[USO 用法](design/yuandai/look/comfy/README.md)：仅显式选作输入或纳入训练的图影响结果。


- 普通更正「结论 → 风险 → 进度」原先只把风险放入历史，误把结论当成单独否定。提示与详情现在共用更正链回溯；旧版不挤占单独否定名额，入选仍只有进度。未改写入或恢复逻辑。
- [只读复验](docs/research/MEMORY_ACCEPTANCE.md)：原轮次与新盲号各 110 项通过（原 97 项 + 更正分区 13 项）。仅合成输入，未验真实模型或跨端同步。

## 2026-12-17 · 周报偏好：正式对话输入与成稿遵循分开验（独立分支）

- [只读体检](docs/research/MEMORY_ACCEPTANCE.md)：12 份素材 × 空白、首次、更正、恢复、撤回，正式 Agent 发给替身的输入 60/60 符合预期。原轮次和新盲号各 97 项通过，无越界记录。
- [送达判据](docs/decisions/0022-weekly-delivery.md)：任务入选编号与有效要求行编号不符或缺证，不再凭正文和数量判成功。未走记忆写入，未调真实模型，成稿遵循未测。

## 2026-12-17 · M2.6 语义连接：读懂一句话，另查它指向哪段经历（独立分支）

- [只读原型](docs/decisions/0021-semantic-links.md)：提议不带行号或权限，先核整句、再从完整合成历史消歧，复用原有状态规则。未说场景不等于一般偏好；助手诱导不作新证据；「这顿」不延长到今天。
- [固定材料对照](docs/research/MEMORY_ACCEPTANCE.md)：受控 22/22 不变，自然表达末行处置及目标 1/6→5/6；「聚会」未推定为朋友。两份冻结提议在 9 个明确探针中各命中 8、7 个，6 个不确定探针均退回。不是未见材料或真实模型成绩。
- 相关回归 346 项、隔离验收 945 项通过，无越界记录。600 段短史换任务比较 1,200 次，未见指代或状态漂移。未接聊天、UI、PI、真实记忆或模型 API。

## 2026-12-17 · M2.5.3 证据依赖：缺原话时不按残缺历史建议（独立分支）

- [只读原型](docs/decisions/0020-evidence-integrity.md)从完整合成前缀追溯支持、阻断、引导与经历来源；必要行缺失、超预算、引导错位或重放不符时整组退回，保留当次明示。不能发现上游无痕裁剪。
- [固定题对照](docs/research/MEMORY_ACCEPTANCE.md)：受控两行误荐 2→0、漏荐 0→5；四行建议与引用符合全史，末行处置 19/22。自然表达全史及四行均仅 1/6 处置相符，仍不能接入正式记忆。
- 审查复现并修复剪掉中间一句造成的虚假问答。90 个前缀逐项断证 165 次均退回；1,024 组短史未见相对全史新增建议。相关回归 317 项、隔离验收 916 项通过，无越界记录。未接聊天或 PI。

## 2026-12-17 · M2.5.2 生命周期：分开“还成立吗”和“这次能不能引用”（独立分支）

- [只读原型](docs/decisions/0019-cognitive-lifecycle.md)分别记录形成、支持、冲突、暂停、撤回和重新成立，再按当次情境判断能否引用。修正旧经历迟到、依赖行混入支持或引用、局部阻断失效和回声来源误判等问题。
- [对照](docs/research/MEMORY_ACCEPTANCE.md)：每种取回方式逐步体检 74+16 个前缀，只在末行评分。全史受控 22/22 题处置与建议相符；两行包 2 次把旧话当新确认而误荐。自然表达全史仅 1/6 题处置相符，不能接入正式记忆。
- 2,916 组三步枚举中 265 组出现依赖行，未见其进入支持或建议。相关回归 268 项、隔离验收 867 项通过，无越界记录。未接聊天或 PI。

## 2026-12-17 · M2.5.1 关联取回：能找齐不代表能读懂（独立分支）

- [五种取回策略](docs/decisions/0018-linked-retrieval.md)同样只交两条原话，[58 题分组复验](docs/research/MEMORY_ACCEPTANCE.md)。旧 16 题结构误荐 7→0、漏荐 1→3；自然表达新题必要行齐备 6→10，但应荐的 5 题全漏。受控长史救回 2 次有据建议，仍有 1 次把复述当本人偏好。隔离验收 816 项通过，无越界。
- 只读研究止于此，未接聊天或 PI。有效性追踪尚未实现：下一步须区分对象、同行、暂停与撤回，保留影响出处判断的助手前文；不靠扩大关键词表上线。

## 2026-12-17 · 审查收尾：对话交接、认知规则与记忆漏取（独立分支）

- 文字、语音和挂断续做共用前台占用与收尾。旧实例保存后，在同一把锁内释放并尝试换设置；识别异常不再卡忙，过期令牌不能结束下一轮。重载 22 项、HTTP 2 项通过；另 7 项语音缺组件跳过，换用管道替身后通过，未测真实通话。
- 收拢认知层来源、事件和重放规则。[16 题只读诊断](docs/research/MEMORY_ACCEPTANCE.md)：全量取回时漏荐 6 次；限两条时误荐 7 次，均漏掉末句，给定正确作用范围也补不回。优先验证旧偏好与后续修正一起取回；不放宽 0014，不接正式聊天或 PI。隔离验收 797 项通过，无越界。

## 2026-12-17 · 回答中不再因设置恢复更换实例（独立分支）

- 云端恢复与手动改设置共用锁内判忙，忙时合并请求，轮末空闲才换 Agent；取消超时强换。首次 PI 登录在同一把锁内决定是否迁移和重载，忙时仍返回 409。
- [专项回归](tests/test_settings_reload.py) 15 项和[进程内 HTTP 测试](tests/test_server.py) 2 项通过，确认补充消息仍到原实例、轮末只重载一次并保留会话与历史。另 786 项隔离验收通过。[验证边界](docs/research/MEMORY_ACCEPTANCE.md)：使用缓存 FastAPI 0.168.0，非锁定版 0.165.1；未测正式服务、真实 PI、语音或 UI。

## 2026-12-17 · 多 AI 代码审查与只读原型局部修复（独立分支）

- 对多 AI 接力代码做独立审查与合成复现，未以来源或行数判定“屎山”：确认并修复了局部原型缺陷——`turn_memory` 把“不要改成/别整理成表格”误判为肯定；`memory` 漏算“9月12日到14日”的省月尾日；`dialog_focus` 在选后新编号清单标题下仍复用旧选项；`cognitive_candidates` 当日重申旧值会丢失未来计划、局部未决目标会回退一般偏好；`cognitive_evidence` 对局部缺目标未阻断同条件回退；`task_context` 引用答复中的犹豫被当作未绑定、无关任务拒答/忙碌会屏蔽当前澄清。[审查记录](docs/research/MEMORY_ACCEPTANCE.md)：设置恢复时两种忙中换实例的竞态已模拟复现，未改正式回调；未改 0014 对读不懂的插话中断比较的约定。
- 新增 19 项隔离回归测试；8 个相关测试文件 **468 passed in 4.50s**；`python -I -B -X utf8 scripts/memory_acceptance.py` **786 passed in 41.17s**（60/60 合成场景、60/60 周报输入、另 666 项，无越界记录）。重放 0017 固定对照输出与旧记录一致，未改旧结果。未接正式聊天、PI、真实模型或 UI；`scripts/verify.py` 因环境缺 `fastapi` 退出 1，未安装依赖。

## 2026-12-17 · 原话与认知结构首轮对照（独立分支，只读）

- [0017 判据](docs/decisions/0017-memory-comparison.md) · [对照结果和失败样例](docs/research/MEMORY_ACCEPTANCE.md)：8 段独立表达全史均送齐，两个方案各漏掉全部 4 次应荐。16 段机制诊断，原话临时查阅有据 9、误荐 3；现有结构有据 8、误荐 0、漏荐 1。未读懂的无关插话和口语撤回触发相同退回，不能把沉默当作理解。不扩大接入，未改认知逻辑或正式产品。
- [隔离对照](scripts/memory_comparison.py)按全史、两行预算复跑；专项 18 项，完整隔离验收 767 项通过，无越界。全仓验证仍缺 fastapi，未测 UI、真实模型或 PI。

## 2026-12-17 · M2.4 动态情境与连续认知（独立分支，只读原型）

- [决策 0016](docs/decisions/0016-task-context.md)：按任务实例、维度和送达问题重建合成对话；挂起可恢复，取消不回退，跨日或断链失效。纠错必须有本任务前件，撤回不恢复旧选择，转述不作本人答复。未接正式聊天、模型、PI 或执行层。
- [隔离验收](docs/research/MEMORY_ACCEPTANCE.md) 749 项通过，含 76 项专项；15 个演示节点，另核 4,096 条短序列。全仓验证仍缺 fastapi，未执行 UI 检查。只验证受控语法，不代表开放域理解。
- 独立分支基线 `98073f4`，远端 main `8e9c671` 领先 1 个提交。未同步、暂存、提交或推送。

## 2026-12-16 · M2.3 情境判断与主动澄清（独立分支，只读原型）

- [决策 0015](docs/decisions/0015-situation-clarification.md)：浏览或低代价可改时建议或列选项；必须单选且代价高或不可逆时，即使历史一致也不替本人选。两项可行、本人未明确且可打扰时才问当次选择。限定条件冲突、撤回或纠错目标不明时，不回退一般偏好；不追问私人背景。
- [隔离复验](docs/research/MEMORY_ACCEPTANCE.md)：673 项通过（含 85 项专项），0 跳过、无越界；[12 种固定情境](scripts/m23_preview.py)演示建议、列选项、暂缓、澄清和限制。另核对 2,304 个二条件反事实组合，策略不一致 0。全仓验证因缺少 `fastapi` 停在测试加载阶段。未验真实模型、开放域情境或正式聊天，不接 PI 和长期写入。P1 仍暂停，真实调用 0。
- `feat/independent-dev` 基线 `98073f4`，远端 main `8e9c671` 多 1 个提交；未同步、提交或推送。共享进度、地图需协调，合并 Markdown 后应重新生成 HTML。

## 2026-12-16 · M2.2 证据关联与冲突判断（独立分支，只读原型）

- [决策 0014](docs/decisions/0014-cognitive-evidence.md)：同经历复述不加票，摘要只追来源，行为只作旁证。互斥原话保留双方，疑似回声不能替本人选边；按条件区分默认与例外，撤回或替换不复活旧证据。
- [隔离复验](docs/research/MEMORY_ACCEPTANCE.md)：588 项通过（含 84 项专项），0 跳过、无越界；[11 条合成演示](scripts/m22_preview.py)复现冲突和撤回。未验真实模型或开放域理解，不接正式聊天、PI 和长期写入。P1 仍暂停，真实调用 0。
- `feat/independent-dev` 基线 `98073f4`，远端 main `8e9c671` 多 1 个提交；未同步、提交或推送。共享进度、地图需协调，合并 Markdown 后应重新生成 HTML。

## 2026-12-16 · M2.1 认知候选与变化判断（独立分支，只读原型）

- [决策与边界](docs/decisions/0013-cognitive-candidates.md)：本次用有限中文语法分解合成原话，在内存中对比主体、条件、时间、依据和变化关系。一次例外、行为推测、近期趋势不改默认；区分明确变化、纠错、指名撤回与冲突待核。不接生产聊天、自动整理、记忆写入或 PI。
- [合成演示](scripts/m2_preview.py) 15 句，13 项有依据、2 项跳过。[禁网复验](docs/research/MEMORY_ACCEPTANCE.md) 504 项通过，含 M2.1 新增 71 项；0 跳过，无越界。未测开放域理解、真实模型、真实 PI、全仓与网页。P1 暂停。基线 `98073f4`，核对远端 `8e9c671`，未合并。

## 2026-12-16 · M1.3 长对话原话回查（独立分支）

- [原话回查与跨会话提案](docs/decisions/0012-dialog-replay.md)：仅重建当前打开聊天仍保留的决定，处理清单和改选跨窗、撤回、同名冲突；窗口外核实只辅助文字回答，不发工具、不复用旧授权。另一个聊天的选择暂不自动读取，先本地澄清。未改 PI、正式 UI 或记忆写入口。
- [禁网复验](docs/research/MEMORY_ACCEPTANCE.md)：433 项通过，0 跳过，无越界记录。同名话题的变更归属不明时，暂停匹配项、保留其他决定；另一个窗口不借用当前清单。4/44/46 条对话的同一问题由 B、未知、未知变为 B、B、A。未验真实模型、真实 PI、全仓和网页；P1 暂停。基线 `98073f4`，实时主线 `8e9c671` 领先 1 提交，未合并。

## 2026-12-16 · M1.3 跨轮话题与决定（P1 继续暂停）

- [决策记录](docs/decisions/0011-dialog-focus.md)：当前文字会话按原话重建候选、讨论、选择、改选、撤回和换题；不把助手建议或相似记忆当成决定。识别到含糊的执行指代先本地澄清，该分支不调模型、不读长期记忆、不调用工具。
- [隔离复验](docs/research/MEMORY_ACCEPTANCE.md)：376 项通过，含 38 项焦点检查，0 跳过、无越界；覆盖会话重开、换题回切、步骤清单、同名事实、指代澄清和回退体检。未测真实模型、全仓或网页。独立分支基线 `98073f4`，远端 `8e9c671` 已核对，未合并。

## 2026-12-15 · P1 首段独立入口与对照检查（未发真实请求）

- [入口](scripts/m1_pilot_run.py)默认禁网；[首段验证](docs/research/M1_SEMANTIC_PILOT.md)仅用模拟回执串联预留、裁决回放和逐笔核销。规则、全部弃权、所有候选都放宽，均可得 18/24；漏放宽与误放宽必须分开看。不是模型成绩。
- 隔离 331 项通过，0 跳过、无越界；临时变量传递体检通过。官方开放平台隐私条款已查，不能假定零留存。未获得可核验的付费上界和逐次实扣来源，`--first` 在取密钥、建账前如期停止（退出 3）。本轮 0 次真实模型调用、0 元，未创建付费账本。基线 `98073f4`，核对远端 `8e9c671`，未合并。

## 2026-12-15 · P1 仅限独立进程临时变量（未联网试验）

- 用户明确“只用临时变量”。[约束](docs/decisions/0010-p1-budget.md)与[试验协议](docs/research/M1_SEMANTIC_PILOT.md)已同步；仅限 P1 的 `YUANDAI_P1_DEEPSEEK_KEY`。当前进程未设置，不回退到正式凭据或配置。真实模型请求 0 次，支出 0 元，整轮仍限 1 元。
- [独立传递体检](scripts/m1_pilot_access_check.ps1)仅用随机合成值，缺值拒绝、传递无回显；另有 308 项隔离通过，含 12 项访问边界回归，0 跳过、无越界。尚未核实服务端计费上界、核销依据及适用数据处理条件，未接真实执行入口。远端仍为 `8e9c671`，本地基线 `98073f4`，未合并。

## 2026-12-15 · P1 官方接口已确认，首段仅禁网预演

- [获准范围与剩余条件](docs/research/M1_SEMANTIC_PILOT.md)：仅 DeepSeek 官方 `deepseek-flash`、预登记的合成分类，整轮含首段不超过 1 元。未授权读取已有凭据。试验访问方式、含协议开销的计费上界与核销证据尚未落实；真实请求 0 次、支出 0 元。
- [首段模拟](scripts/m1_pilot_pair.py)只接内存传输；[22 项新增检查](tests/test_m1_pilot_pair.py)含停机、指纹变化和用量一致性，合计 296 项隔离通过，0 跳过、无越界。分支基线 `98073f4`；远端 `8e9c671` 另改模型统计、服务、复盘及进度地图，未合并，未验整合结果。

## 2026-12-15 · P1 总额已确认，尚未发出模型请求

- [用户确认整轮上限 1 元](docs/decisions/0010-p1-budget.md)，不结转。含首段两次在内最多 12 次，当时未批准服务绑定和账号访问（后续仅确认官方接口）。[预算组件](scripts/m1_pilot_budget.py)仅离线验证：274 项通过（含 21 项预算检查），0 跳过、无越界。尚未接付费服务，模型支出 0 元。

## 2026-12-15 · M1.2 首轮试验边界（未执行真实请求）

- [P1 协议与合成输入](docs/research/M1_SEMANTIC_PILOT.md)：6 段 × 4 轮，对比规则与额外分类，仅 12 个候选，先看首段；不生成成稿。24 对禁网预检：12 次内存模拟、12 次未请求，无越界；预登记时未批准支出（后续仅获准 P1 上限 1 元），不启用正式对话。服务、模型、访问授权和单轮费用硬限制落实前不外发。

## 2026-12-15 · M1.2 语义提议与程序裁决（独立分支）

- [决定与启用边界](docs/decisions/0009-turn-semantic-hints.md)：模型只提议当前篇幅/排版例外，程序按原句、来源、适用性裁决；篇幅存疑不生成超长候选。正式主聊天已接可选入口，额外分类默认关闭；未触碰 PI 写入。
- [隔离复验](docs/research/MEMORY_ACCEPTANCE.md)：253 通过，0 跳过、无越界。合成问答和模拟 HTTP，不是真实模型成绩；未运行正式网页、未调用外部模型或验证真实费用。

## 2026-12-15 · M1 本轮记忆适用性（独立分支）

- [协作原则](AGENTS.md)：从目标出发，主动查证并推荐更优方案，在授权内承担技术选择。[M1 决策](docs/decisions/0008-turn-memory.md)：回答和复盘共用任务快照，临时例外不改长期记录。运行账本 `cap.memory.turn`、每日体检 `turn_memory` 已接入。
- [隔离复验](docs/research/MEMORY_ACCEPTANCE.md)：204 通过，0 跳过、无越界。默认 100 字 → 本轮至少 150 字 → 回到默认，三次 175 字模拟回答只有第一、三次产生超长候选。未调用模型 API，未验通用语义理解、真实成稿和跨端同步；未改 PI 写入及正式 UI。

## 2026-12-15 · 周报盲评交稿、分卷与计分

- [主持人操作说明](docs/research/WEEKLY_BLIND.md)：本轮实际 60 个盲号已在隔离环境回放输入，156 项通过，含 16 项计分与异常检查。交稿表未作答；空表发卷被拦截。没有真实模型成稿或盲评分数。

## 2026-12-15 · 周报成稿盲评样本

- `feat/independent-dev`：[主持人手册](docs/research/WEEKLY_BLIND.md) · [盲评规则](evals/weekly_rubric.md)。12 份合成素材 × 5 个记忆状态，5 册空白评审卷与对照表分离。隔离复验 140 项通过，其中 60 项周报输入；恢复与撤回核对了实际事件。没有生成真实成稿，遵循和事实质量未评分。

## 2026-12-14 · 长期记忆隔离验收准备

- `feat/independent-dev` 基于 `98073f4`：[离线复验与边界](docs/research/MEMORY_ACCEPTANCE.md)。60 个合成场景、13 项隔离防护、6 项既有回归通过，模拟越界能判失败。验证记忆工具、召回记录及提示送达；未调用真实模型，不代表成稿遵循或跨端同步通过。

## 2026-12-14 · 实际启动器隔离冷启动验证

- `780468a` 解码完成后仍采到 17 帧纯色。改为主窗透明预绘制，等当前房间底图真正画出。v1.7.1 启动器副本 + 分支代码，正常、延迟 1.25 秒、延迟 7 秒三轮均可输入，换边保留草稿，82 个主窗口样本无纯色帧。[首帧对照](design/ui/flow-v8-live/cold-start-first-frames.webp) · [窗口采样回放](design/ui/flow-v8-live/cold-start-samples.webp) · [环境与边界](docs/postmortems/2026-12-14-flow-171.md)。尚未出新包。
- 修正后 `python scripts/verify.py --ui` 串行通过：pytest 2231 通过、66 跳过、32 警告；主流程 87/87，四档交互 0 异常，三尺寸和四时截图 0 错误、0 提醒。云端记忆仅验界面。

## 2026-12-14 · 流光实机问题修正，待安装版验证

- `ui/flow-171-audit`：移除网页二次开场和顶栏实验入口，修正停靠、输入框、设置导航、说明误触和自然周。隔离 WebView2 已核对常规及慢加载时序。[换边三帧](design/ui/flow-v8-live/repair-dock.webp) · [对话](design/ui/flow-v8-live/repair-chat.webp) · [语音设置](design/ui/flow-v8-live/repair-voice.webp) · [复盘](docs/postmortems/2026-12-14-flow-171.md)。待新安装包整段冷启动验证。
- 补回摄像头说明出处后重跑 `python scripts/verify.py --ui`：2231 通过、66 跳过、32 警告；主流程 87/87，交互 1280 / 760 / 390 / 320 均 0 异常，三尺寸（含 19 个设置子页）及四时截图审计 0 错误、0 提醒。云端记忆仅检查界面。

## 2026-12-14 · #458 已发布 v1.7.1，实机体验退回

- 安装版返回的 7 份界面文件与 `ad31c06` 一致。[复盘、试改对照和复现命令](docs/postmortems/2026-12-14-flow-171.md)：隔离 Edge 逐帧和真实点击发现 7 类异常。试改仅在隔离页面验证，正式界面待修；此前 87/87 和静态审计不能证明实机体验通过。

## 2026-12-14 · 流光 v8 正式四页重做，待体验

- `ui/flow-v8-live-implementation`：[原稿](design/ui/mockups/v8/preview.jpg) · [四页实拍](design/ui/flow-v8-live/four-pages.webp) · [房间输入](design/ui/flow-v8-live/home.webp) · [小窗口](design/ui/flow-v8-live/small.webp) · [手机宽度](design/ui/flow-v8-live/mobile.webp)。正式程序隔离副本、本机测试服务；[验收口径](docs/decisions/0007-flow-v8-live.md)。
- pytest 2230 通过、66 跳过；主流程 87/87，含 OAuth、MCP 图片、语音、附件、召回与更正。云端记忆只检查界面。三尺寸与四时实拍审计 0 错误、0 提醒；隔离布局 1568 / 760 / 390 / 320 同轮通过。

## 2026-12-14 · #456 已合并，Windows 发布验证

- 授权合并、仓库打包和软件内更新。`dd2985e` 已合入 main；[首次打包](https://github.com/alaxeecc/yuandai-releases/actions/runs/49145584684) 在发布前测试中止：2136 通过，133 跳过，3 项审计因 cp1252 无法输出中文失败。修复管道编码，保留全量测试门槛。最终发布状态与体验入口见 [#456](https://github.com/alaxeecc/alaxee-YuanDai/pull/456)。

## 2026-12-14 · 记忆更正、恢复和重启复验（#456）

- 正式程序临时副本启动三次，测试模型只回显当轮送达的有效记录。先记花生，重启换模型后仍是花生；更正、再重启后只有腰果；用回旧说法后只有花生；撤回后两者均不作为有效记录。修复前恢复时两者同时生效。另测同一对话里过期背景失效和 PI 离线队列重放，见[决策](docs/decisions/0006-memory-restore.md)。真实模型是否遵循、跨设备同步仍待验证。
- `7b8d126`：[首页](design/ui/flow-456/home.webp)收起模型明细，[记忆页](design/ui/flow-456/memory.webp)用星形入口。Edge 主流程 87/87，含呼吸线通话、附件、任务、查召回、发送更正、旧词定位和恢复。三档界面体检 0 错误、0 提醒；另跑四档隔离布局通过。全量 pytest 2228 通过、66 跳过；GitHub fast 通过。上轮测试误连本机网关的[复盘](docs/postmortems/2026-12-14-ui-test-gateway.md)。发布状态见 [PR #456](https://github.com/alaxeecc/alaxee-YuanDai/pull/456)。

## 2026-12-13 · 记忆与流光接入正式程序（#456）

- 主人要求进度同步 GitHub，走仓库打包和软件内自动更新。以 [PR #456](https://github.com/alaxeecc/alaxee-YuanDai/pull/456) 记录验证和发布状态。先完成记忆与交互，再推进后续开发。
- 正式对话每轮只选一次记忆，任务记录和提示共用结果。回复可按任务查召回，沿编号到列表核对依据、失效状态与后续更正。更正沿用对话工具，需本人发送。推测不作强制要求，明确的转述、玩笑拦截记入 `cap.memory_evidence`。隐晦反话、真实模型是否遵循仍待验证。
- 功能栏和页面同侧停靠，房间与对话共用草稿与附件。设置 → 形象与房间 → 房间显示可选星露、破晓、引力。星海使用正式数据，潮汐与鱼继续搁置。

## 2026-12-13 · 优先交付能日常使用的长期记忆

- 已保存到 `e90ac58` 的审查、学习修正和语境实验留作基线。主人要求先补全记忆设计、接入正式程序并亲自使用，再继续其他开发。以下为拟验收场景，尚未验收。
- 例：说一次“周报先写结论”，重启后新开对话，只说“写周报”也能照做；能查看依据、纠正或撤回，后续按新要求执行。玩笑、转述和猜测不能冒充本人确认的偏好。换模型后另验连续性。
- 从正式界面 `yuandai/webui/app.js` 的 `renderMemoryPage()` 和 `Agent.memory_prompt()` 核对展示、检索与实际行为，复用 [PI 契约](docs/architecture/YUANDAI_PI_INTEGRATION_CONTRACT.md)。v8 星海仍是模拟稿。主动关心、语境实验与星海动效分别留档。

## 2026-12-13 · 交接：记忆与 Agent 可靠性优先

- v8 离线交互原型已推送至 Draft PR #456（`e392b79`）。[核心审查报告](docs/research/MEMORY_AGENT_BASELINE.md)记录了 398 项相关测试通过，以及模拟对话、召回和学习中复现的五类风险。真实模型的长期相处效果待验证。
- [学习依据修正](docs/decisions/0005-learning-evidence.md)：逐项验证、相关性优先、未核实不计分。内置分类器在原卷通过 51/60 题、新卷 14/20 题（4/10 对），新卷仍误记两次转述；正式记忆未接入。`scripts/tone_probe.py --replay docs/research/tone_classifier.csv` 可复算，12 项工具测试通过。下一步独立验证转述归属与上一轮违约；主动关心先做离线判断。
- 可靠性修正 `90383e0`，相关 140 项测试通过。仓库 `90383e0` 静态盘点 215 份文件；`scripts/context_audit.py --check` 通过，根入口 2014 字节，远黛内置技能全启用时的目录提示另计 1344 字节。未测真实会话用量。保留权限和产品判断；暂不按尺寸删除说明。出现具体指令误导时，再对对应任务预登记、隔离盲评。
- v8.1 候选包括附件与链接、输入状态轻量化、空白处收回、功能栏排序和停靠记忆、Logo 显隐、回复详情及实验入口。视频背景、共时天气留作后续探索。星海潮汐与鱼继续搁置。沟通优先给简短结论、验证情况和下一步。

## 2026-12-09 · 交付原则立则 + ComfyUI 成品套件（KR1 参考图生图，免训练）

主人反馈（原话）：“还有模型一直显示加载，不要这种只说，你要直接给我可用的东西，比如需要的素材的清单和下载地址，工作流给我成品不要只描述还需要我连线……lora没有可以用参考图生图的方式，提示词直接输出给我不就行了，你说个位置我还要去翻半天，太麻烦，记得以后都要遵守这个原则，不要忘。”——

- **交付原则立则**：`AGENTS.md` 新增“交付原则”一节（成品优先、下载 URL+文件名+大小+目录、先生成再汇报、不让他搭节点连线、占位符占坑=bug 前奏）。**以后每轮答主人，先问自己“我给的是不是成品”。**
- **ComfyUI 开箱套件**：从 Comfy-Org 官方 `workflow_templates` 原样拉 4 个工作流 JSON 入 `design/yuandai/look/comfy/`（`image_z_image_turbo.json` / `image_z_image_turbo_int8.json` / `flux_schnell.json` / `flux1_dev_uso_reference_image_gen.json`，官方子图，ComfyUI 0.3+ 直接打开）；`design/yuandai/look/comfy/README.md` 开箱清单：安装、档位 A（8–12G 卡 Z-Image int8 ≈11GB）/ B（16G+ bf16 ≈19.3GB）/ **档位 C（USO FLUX.1-dev 参考图一致性 ≈17.4GB，KR1 正脸当参考图，不用训 LoRA）** / D（schnell 快速无人图），每行 URL+文件名+大小+目录；提示词直接贴出（房间·破晓/守夜·信笺/远山插画）。素材只许生成图，符合“KR1 不训真人、林离不进库”红线。
- **“还有模型一直显示加载”**：当时尚未定位具体位点——现已定位（见上条 2026-12-10）；修了一处明显占位坑（网络卡 `#net-state`：接口挂了还写“正在看…”→ 现在写“没看到（接口没响应：…）”）。**等他确认是哪一页哪个位点（本地模型页？语音？画图？网络？截图/一句“模型那栏位”）再深挖；不擅自猜修。**
- **拍板记录**：他再次强调不接受“只有描述、没有成品”；工作流一律要可拖入的 JSON，素材一律带 URL，提示词要当场贴出——这是 standing rule。

## 2026-12-10 · 上网限额放宽 + 长说明全收 + 设置页操作行靠右 + 文案第二批核验

主人新投诉（2026-12-10 消息）：①页面都要往下拉很多；②界面用词描述很 AI、啰嗦；③按钮顺序反直觉；④"她自己上网"一天四次太少。

- **上网限额**（他问"如果能学习知识提高能力、那为什么要限制"）：利害关系——上网本身是她变好的直接途径（真的网上学会、带出处），不是拿风险换能力；代价是①每上网一次约 5–17 次后台模型调用（主循环每步 + 学会后单独核对 1 次），在免费档（如 Gemini Flash 每天约 20 次）4 次/天已顶格、在收费后台模型是实打实的钱；②垃圾知识入库的风险（有三关：两家不同网站 + 摘录对得上 + 另一次模型核对，没去成不算数）；③时间和 GPU/网络占用。限制的本意是“别乱花、别学错”，不是否定上网。**本次放宽**：`MAX_PER_DAY 4→12`、`MIN_GAP 90→45 分钟`、`FREE_GAP 4→3 小时`（他没想上网时自己去逛的间隔），只读工具和核对三关没动；测试 `test_outing.py` 9 passed（测试按常量算，未被改动影响）。他想再松一档，告诉我就行。
- **页面太长**（他：“你得分析，看看各个功能应该怎么样才是最优解，而不是上来就是强行按照一套规则去改”）：实测每个设置分页的提示文字——voice 573 字、perm 471、brain 125、skills/evals/ext 三段 100+ 字、其他普遍 40–90 字。最优解不是全站砍字（文案归主人），是复用已有的 `foldLongHints`（12-04 他定：大段说明默认收成一行“说明”，点开再看），但它以前**只收卡片直属子级**，漏了栅格/标签里的提示；本次扩展到**每一层**，已折叠的不再包一层。这样 voice-brain-perm-skills-evals 等分页的说明自动折叠，整页高度直接降一大截；短提示（≤60 字）、有 id 的状态提示照常显示。观感须他电脑复验。
- **文案第二批核验**（他：“我记得之前修改过一次，没改完，你看有没有相关记录，最后肯定都要改”）：记录在 `docs/W_UI_COPY.md`（12-04 批 1，已落地）和 `docs/W_UI_COPY_2.md`（批 2，"等主人看"）。逐项核对了批 2 的 56 条：**产品界面里 54 条早已按“改成”落地**（我当初逐项 grep 过 app.js/index.html/server.py 里的新文案）；真正遗留的产品不一致只有 3 处，这次补齐：①自动换免费模型的 toast「你选的模型用不了时…」→「所选模型不可用时，自动换用免费模型」；②免费模型检测按钮的进行中/结果文案「正在体检…/体检这 N 个/上次体检」→「正在检测…/检测这 N 个/上次检测」（和按钮名“检测可用性”对齐，每日体检不受影响）。归档文档（docs/archive、MEMORY.md）、内部 docstring、归档里的旧文案不动（不是产品界面）。
- **排列**（他选了“按通用原则直接调常见页”）：①设置页操作行 `.test-row` 改为靠右（主操作最右），危险操作维持幽灵按钮靠后；②字段顺序/按钮动线他还没说具体哪页，先不臆改——他指出最别扭的页面再逐页调。
- **复验（客户端，要更新）**：进设置各分页看说明是不是只剩一行“说明”、点开能看全；关掉本机大脑看 toast 是不是新说法；常用操作行是不是靠右；她上网的 "今天已经上过" 提示是不是到 12 次才出现。
- 顺带：test_webui_feel 新增 `test_settings_action_rows_right_aligned`（34 passed）。

## 2026-12-10 · 关掉本机大脑自动落回云端默认 + 声音列表不再被裁

主人新投诉两件（2026-12-10 消息 + image-96.png）：**“关掉本地就自动切回云端默认”**（明确要）+ **“声音页面排列有问题”**。

- **关掉本机大脑 → 自动切回云端默认**
  - 后端（server.py `brain_save` 关机分支 → 新模块 `yuandai/brain_off.py::turn_off`）：只在 enabled true→false 这一刻才触发；如果他日常设置还是本机大脑（`provider=yuandai` 或 模型名=`yuandai-brain` 或 地址=本机大脑地址），按 `yuandai/providers.py::apply_cloud_fallback` 挑一个云端写回设置（`main_group` 顺手清理、记入 recent），挑不出什么都不改。
  - 挑选规则（写死在 `pick_cloud_fallback`）：①先看他“最近使用过”里最近一次用过的云端，needs_key 的要求环境变量里有 Key、网关免 Key 直接可用；②①挑不出：按快捷顺序挑第一个 填了 Key 且 有默认模型的云端（目前是 DeepSeek → deepseek-flash）；③都不行返回 None（顶栏保持原样，让他自己点顶栏换，不乱切）。
  - 前端：`#brain-enabled` 关掉时把 `/api/brain` 的返回里的 `switched_back` 显示成一句人话（“关掉了：已经帮你切回云端 …”），并刷新顶栏状态，不再只是干巴巴“关掉了”。
  - **新测试**：`tests/test_providers_fallback.py`（4 个分支：recent 优先 / recent 没 Key 被跳过→退回 deepseek / 无 recent 按 Key 挑 / 都没有 Key 不乱切）+ `tests/test_webui_feel.py::test_voice_list_not_clipped_mid_row`；test_architecture 守门照过（server.py 从 5900 → 5897 行，净减；逻辑全在 api/模块）。全部 related 套件 277 + 33 passed。
- **声音列表排列**（image-96.png 实锤）：列表 `.voice-pick .voice-list` 锁定 `max-height: 340px` + 每个条目约 130px（名+“你做的”tag+念的话+按钮整体约 130px），第三个声音（远黛 1）被从中间裁掉，而且内外两条滚动条同时出现。修：`max-height: none; overflow: visible`，整页滚动，条目完整可见；没有声音时不留空框（`:empty`）；结果那行 `#v-result` 与列表间距 10px。测试：列表块不含固定高度、不含 340px。
- **观感仍须他电脑复验**（布局好不好看、关掉本机大脑后顶栏是否真的换成他想要的那家云端）；如果切回的那家不是他想要的，再按他的看法调挑选顺序。
- 顺手修：PROJECT_STATE.md 两处重复标题（“模型一直显示加载”/脑图卡片瘦身条目）。

## 2026-12-10 · “没开模型，顶栏卡片显示在运行”+“点开半天刷不出来”：顶栏如实显示 + 模型列表缓存/超时

主人截图“设置 → 模型 → 本地模型：没开”旁边，右上角卡片写“Qwen4-35B-A3B · 239 tok/s”“在运行”；模型库列表还一直挂“正在获取各家的模型列表…”。

- **为什么是“没开却显示在运行”**：`updateSwitcher()` 的 `own = s.model==="yuandai-brain" && brainShort`——把“上一句答的模型”当成“在运行”（`LocalBrain.now()` 以前关机不清模型名）；`renderRunCard()` 的 `okish` 在拿不到状态时当成“好”。这次修：
  - 前端统一以 `brainNow.status`（/api/brain/now）为准：`off/failed` 时顶栏写“本地模型（没开）”、绿点掉色、速度字样收起；面板顶部本地卡写“没开”+ 一行去哪里开或切云端的说明，不再画上一句的 token/速度/上下文；没开时 runCardTick 不再去问引擎。
  - 后端 `LocalBrain.now()`：`status == OFF` 时只回 `{"status":"off"}`，不带模型名。
- **“点开半天没法用”**：`/api/models/all` 各家接口要 15 秒左右、以前前端无超时、无缓存，第一次打开永远干等，各家接口全挂可能无限等。修：
  - `api()` 加第四个参数超时（默认不加，零影响其它调用方）；拉模型库固定 15 秒超时（AbortController），超时报错说人话并引向“设置 → 网络”。
  - localStorage 缓存 `yuandai-models-all`（<800KB 才存，48h 有效）：点开立即用上次列表、可搜索可选，后台刷新；刷新失败保留旧列表并在顶部写“没刷成：…（下面是 agoText 的列表）”。
  - `renderSwitchPanel`：缓存态顶部提示“显示的是 X 的列表，正在更新…”；首开文案补“可能要十几秒”。
- **测试**：`test_local_brain_off_is_never_shown_as_running`、`test_models_all_has_timeout_and_cache_fallback`；web feel 32 passed；local_brain/local_tts 244 passed。
- **他下次更新后**：顶栏 Qwen4… 数字应消失（显示“本地模型（没开）”），模型库秒开（缓存），刷新变快；**观感仍须他电脑复验**。

## 2026-12-10 · “模型一直显示加载”定位于本地大脑：加载循环保底一手 + 设置页写等了多久

主人定位（问卷选中）：**设置 → 大脑（本地模型）**里那行“正在加载模型（大模型要一两分钟）”（`STATUS_TEXT[STARTING]`）。

- **结构性病因**：`_wait_ready()` 等加载循环没有 try/except，`load_error()` / `log_tail()` / `_strata_failed()` / `_mag_failed()` / `_lora_failed()` 任何一处抛异常，线程静默死掉，`status` 永远停在 `STARTING`——设置页每 2.5 秒刷新仍是那行字（Windows 里异常只落 stderr，界面无痕迹）。
- **修**：
  - `yuandai/local_brain.py`：原 `_wait_ready` → `_wait_ready_impl`；新 `_wait_ready` 作壳：异常 → traceback 追加进本次运行记录 + `status=FAILED` + 报错“加载模型时出错了：…（看运行记录）”。Strata/Magnitude 的重开路径同样被罩住。
  - `yuandai/webui/app.js`：设置→大脑，status==starting 且 `doing.what=="开模型"` 且 note/error 为空 → 副题写“已开了 XX：读 20 多 GB 的盘比较慢；**15 分钟还没开好就会停下来说原因**（运行记录在下面）”（用后台 `doing_info()["secs"]` + 已有 `fmtWait`）。
  - 测试 `tests/test_local_brain.py::test_a_crash_in_the_wait_loop_never_leaves_her_stuck_on_loading`：engine 一开即退 + `load_error` 抛 RuntimeError → 断言 `status == FAILED`、报错含原因、不含“正在加载”。
  - `test_local_brain.py` + `test_webui_feel.py`：251 passed。
- **还差的一步**：他电脑上真炸的那行 traceback（“看下面的运行记录”）我还没看到——**他下次看到/或查看运行记录后把最后几行贴过来自检**，或跑一次现场复现，直取症结。保底壳挡住的是“永远卡死看不出原因”，不等于“模型会炸”。

## 2026-12-09 · 脑图卡片“利用率低、空白大、方块字”一轮瘦身

主人新截图（强刷后的新版）反馈：卡片利用率低、大片空白、状态符号显示成小方块。处理：

- **方块字（tofu）**：`body` 字体栈末尾补 emoji 回退（Apple Color Emoji / Segoe UI Emoji / Noto Color Emoji / Segoe UI Symbol），⏸⬜ 等不再显示成 □。
- **卡片瘦身**：`.mm-item` 高 100→84px、`MIND.ITEM_H` 同步 100→84、GAP 12→10、SECTION_STEP 24→22、X_ITEM 540→520、ROOT_H 132→118；取消 `.mm-item b` 的 `min-height:2.2em`（单行标题不再预留两行空白）。
- **视野更大**：`.mind-viewport` 72vh / min-height 540 / max-height 760（原 68/480/700），聚焦取景上限 1.25→1.35——垂直空间更高，缩放更大，同样焦点下卡片占屏更饱满。
- **✎ 归位**：`.mm-note-btn{margin-left:auto}`，铅笔按钮和状态靠右成组，不再孤零零居中。
- 验证：JSDOM 实测焦点取景 transform≈`scale(.97)`（原 .95）；守门 **16 passed**；模板副本已同步。

## 2026-12-09 · 记忆页“点开卡一会儿”：来回切视图/搜星星不再重算整片星海

主人反馈：“没太大问题，主要就是记忆页面加载很慢，所以点开之后会卡一会儿。”根因定位（`yuandai/webui/app.js`）：`renderMemoryPage()` 每次都调 `renderSky()` → `MemSky.set(active, query)`，按大模型页的实现，这会**每次**重做 bigrams、布局、星座、突触（相似度 O(n²)）；而且 `#sky-search` 的 input 事件**没有防抖**，每敲一个字重算整片星海。修法：`renderSky` 比对签名（在用记忆 id 集合拼串 + 搜索词），没变就跳过 `MemSky.set`（只更新计数/卡片）；搜星星改 180ms 防抖。列表刷新、切 Tab、切视图回来都不再重算星海，只有记忆集合或搜索词真的变了才重算。`tests/test_webui_feel.py` +1 守门；**2215 passed / 19 skipped**。**星图观感仍须他电脑复验。**

同轮另一件事（不成 PR 前先做）：主人想自己搭“出远黛那种效果”的生图工作流。`docs/YUANDAI_IMAGE_WORKFLOW.md` 落档：模型选型、ComfyUI 工作流蓝图、LoRA 步骤、提示词包、反向词、踩坑。如实说明：**我不知道我这个 `generate_image` 后台具体用的什么模型/采样器**（对我是黑盒），不能复刻后台，只能教你搭自己的。

## 2026-12-09 · 批 6 裁定：三条全不采用；GitHub 门面/发行链路或不再沿用

主人看到矩阵后定：“这三点都不采用，开启动画我不打算改另外两个则不重要，程序保持克制，无用的卡片没太大意义，github的门面则是无所谓，我都没公开,公开那个只是为了方便发包,或许也不会一直采用”——

- 不加“关于远黛”卡；README 维持 day/night 二态且不再投入；启动画面维持无框 V13 破晓。矩阵与 UI_UNITY/DEV_MAP 均已改写为裁定结果（`docs/BRAND_MATRIX.md`“主人裁定结果”一节）。
- **发行链路注记（影响以后发布决定）**：`alaxeecc/yuandai-releases`（公开仓库）只是主人图方便发包用的通道，**他不认为要一直沿用**；GitHub/README 门面对他无所谓。以后任何“围绕 GitHub 门面做文章”的提案（README 四态、GitHub Pages、关于页、商店化）默认不做，先问他是不是还在用 GitHub 发包；发包方式变了就重谈分发与更新通道。

## 2026-12-09 · 主人定的三件（3/4/5）：F 线纠正、批 3 收尾、批 6 落档

主人一句话：“1A，3，4，5做，6租4090你又弄不出好效果，纯浪费时间，其他的先放着吧，基本都不太走得通只能暂放”——即：手感复验等安装包（1A）；F 本机模型页、批 3 间距/字号、批 6 Logo 矩阵三件真做；租 4090 一眼判死（同意不租、不花时间）；其余（赚钱线/UE5/E 线渲染/SCENE_VIDEO/收紧 trigger-release 等）维持挂起。

- **F · 本机模型页（3）**：盘完发现树上 ⬜“未开工，等排期”是误标——PLAN_BRAIN_PAGE 六批早就全部实现并合入（#304 回答下面一行 + 顶栏胶囊 / #306 小面板显卡内存分开 + 本地模型页重排 / #308·#309 他 12-06 三轮修改 / #311 更多细节四组 / #312 最近 7 天曲线 / #315–#316 选模与上下文修复 / #334–#336 实战测速、Strata、Flash-Next；12-06/07 v0.13.0 起出包）。这次的真活 = **纠正 DEV_MAP**（mermaid F1 + 树两处 ⬜→✅，引用 archive 复验清单 #304/#306/#308/#309/#311/#312）+ 全量回归（2214 passed / 19 跳过）。他电脑复验项在 `docs/archive/REVIEW_QUEUE_2026-12.md`。
- **批 3 · 间距 / 字号阶梯（4）**：`style.css` 全站 margin/padding/gap 机械替换为 4/8/12/16/24/40（白名单：1px 细线、≥44px 结构让位、calc 22px 间隙、负向微调）；`world.html` 同步；字号五档 11/12/13/14/15（≥16 标题不动、em 相对单位不动、宋体不动）。**零功能改动**；2214 passed / 19 跳过；观感仍须他电脑复验（和批 3 圆角一起）。映射表与规则记入 `design/ui/UI_UNITY.md` 第四节（含一条 header 注释写进 style.css：此文件 margin/padding/gap 只允许阶梯或白名单）。
- **批 6 · Logo 与品牌位矩阵（5）**：新增 `docs/BRAND_MATRIX.md`——两副图标分工（软件内=无框 V13、Windows 位+README=远山 C）、12 个位（顶栏/设置/favicon/任务栏/托盘/exe 固定破晓/安装向导/启动画面 320px 15fps/README day-night/桌面图标预览卡/Inno 关于项/空状态）逐行列源文件/尺寸/状态；6 条禁用规则（软件禁带框、README 禁光球、alaxee-kit 大 logo 不进软件与 README、exe 固定破晓、favicon 时段动态不许静态化、在想星帧只给托盘）；3 条裁定项挂起（要不要加“关于远黛”卡、README 是否补破晓/晨曦两态、开屏留 V13 现状）——这三条等他一句话，矩阵不替他拍。
- **6 · 租 4090 LoRA**：主人判定“弄不出好效果，纯浪费时间”——不租、不花时间；DEV_MAP E 线维持原挂起状态；权重已下完有多余时间再说。
- **E · SCENE_VIDEO / B · 赚钱线 / #2 · trigger-release 收紧 / UE5**：维持挂起（“其他的先放着…只能暂放”）；trigger-release 继续维持主人 12-02 同意的现状（任何 yuandai/** 改动都出安装包——本次推送也会再出一版包，里面是批 3+4 与这三件，已如实相告）。

## 2026-12-09 · UI_UNITY 批 4：时长收敛 + !important 清算（C 线）

主人让我自己分析下一步最优解。分析：F 本机模型页改版是大活（方案定稿但未获排期、两轮草图），E 线等他 AutoDL 权重，⏸/🌱 全等他拍板，批 3 间距/字号与批 6 Logo 都需要他的眼睛/裁定；唯一“方案已写死、纯机械、零功能改动、不依赖他的复验才能开工”的是 **C 线批 4**。执行：

- **时长三档令牌化**：style.css 无原始 170/380/400/.25/.28/.6s；新增 `--move: 240ms`，`--spring` 继续只作缓动曲线；面板退场(panel-out/letter-out)170→`--ui`、组内滑动(.set-groups/.seg/.mem-kind)240ms→`var(--move)`；错峰 delay 与 `--breath` 维持原样（不占三档）。
- **16 处 !important 全部带“为什么”注释**（原先仅 `[hidden]`/reduced-motion/calm/.seg/spd-*/no-stats 有，补齐 #brain-card.off、#stage-sub-who ×3、.thinking、sky-labels:hover 等 6 处）。
- **守门 +2**（`tests/test_webui_feel.py::test_no_raw_tier_durations_in_style_css`、`test_every_important_in_style_css_is_explained`）；同步改两处旧守门的 `240ms` 期望 → `var(--move)`。**全量 2214 passed / 19 跳过**。
- DEV_MAP C 线批 4 行 ⬜→✅；UI_UNITY 批 4 记档；DEV_MAP.html 重建。
- 遗留：时长变化截图不可证，手感/观感**需他电脑复验**（和批 3 圆角一起）。

## 2026-12-09 · AGENTS.md 三家协作 / 先合后验整体移除（主人两个裁定：待复验老账“没用就整体入档”→“改”=整体移除）

主人 12-09 说：“我怎么知道怎么能通，不是你说的吗”（批评 Release 没建成；已由 `.github/workflows/release-home-glb.yml` 在 GitHub runner 上建成并校验，run 48418631934、资产 22,898,524 字节 MATCH）；“待复验老账大概看一下什么东西，没用就**整体入档**”（已读完全部 96 行：12-05→12-09 老账，星海五版互斥迭代、本地模型/进化线连续多批被后续 PR 取代，整体挪入 `docs/archive/REVIEW_QUEUE_2026-12.md`）；随后裁定“改”= **三家协作 / 先合后验整体移除**。

改法（不是延期，是删）：
- AGENTS.md 的“三家协作：ARENA · 豆包 · 远黛（2026-12-05 定）”小节重写为“**合并与开工纪律（2026-12-05 定；2026-12-09 主人裁定整体移除三家互验 / 先合后验）**”：删“等一家点头才合 / 合完记账 / 开工先验别家”三条；高风险改动（云端迁移、记忆写入口、Key/账号、出包、删东西）改为只等他一句“做”；`docs/REVIEW_QUEUE.md` 删除（原仅剩的 #272＝远黛 Draft，移记于此：**#272 等远黛她改完再验， Draft 里的三个缺口 .gitignore/A33 测试/最小权限**）；`docs/TRIPARTITE_REVIEW.md` 从未合入，无需清。
- `.github/pull_request_template.md` 删“合完在 REVIEW_QUEUE 加一行”勾选项；`tests/test_guards.py` 同步（删 docs/REVIEW_QUEUE.md 检查及 PENDING 里的 TRIPARTITE_REVIEW 条目；不算放宽——引用的规矩没了，检查同步）。
- 同步引用：`docs/REPO_MAP.md`（开工体检/多会话分工/先读/过程裁决/新功能落盘 5 处）、`docs/PLAN_AGENT_CORE.md`、`docs/cloud_checks.sql`、`yuandai/checkup.py`、`.github/workflows/pre-merge-gate.yml`、`docs/DEV_MAP.md`（归档纪律条）六处改成现行表述。
- 守门的真实约束不变：“AGENTS.md / TRUST_BOUNDARIES.md 点名的文件必须存在”仍在跑。

## 2026-12-09 · 仓库梳理（主人点的“整个仓库梳理一遍同步到开发树”）

**盘点结论（先说好的）**：仓库并不烂——`.gitignore` 已覆盖凭据/模型/构建产物/缓存；12-06 #305 清过一轮（163 文件≈55MB）；守门齐全。跟踪文件≈2200 个、≈135MB；工作树 188MB（tests/e2e 107MB 几乎全是 node_modules，已忽略）。真正的问题：

- `docs/screenshots/2026-12-08-uploads/` 12-08 私人截图 9 张（README 自认含个人信息、零引用）——主人 12-09 裁定**全删**。
- `design/yuandai/look/contact_sheet_fullbody*.jpg` 两张 LoRA 定版联系表——零引用，**删**（定版已在 25 张封闭集里）。
- `design/home/export/yuandai_home.glb` 22MB——`git rm --cached` 移出跟踪（本机文件保留、`.gitignore` 挡住重进）；按 #379 规矩走 Releases：uploads.github.com 从本环境不通，改为 **workflow_dispatch 一次性工作流** `.github/workflows/release-home-glb.yml` 在 GitHub runner 上从 git 历史 blob 取回并校验 sha256（`872014e3…e6209e`）后创建 `home-export-2026-09`。
- `docs/REVIEW_QUEUE.md`：主人 2026-12-09 裁定“待复验老账大概看一下什么东西，没用就整体入档”——读完全部 96 行：12-05→12-09 的老账（星海五版互相覆盖、本地模型/进化线连续多批取代），未验一条、不阻塞任何事，**整体挪进 `docs/archive/REVIEW_QUEUE_2026-12.md`**，清单只留“等主人家改完再验 #272”。
- DEV_MAP 归档区 4 条“本提交”证据改具体 commit（`75533e9`/`c990f70`/`d32ec60`/`fd767e1`）；本节完成也挂进开发树 H 线收起区。

验证：守门 16 passed；`scripts/build_dev_map_html.py` 重建；删前 `git grep` 全仓零引用（uploads 目录、两张 contact_sheet 无任何 md/html/py/js/css 引用；glb 只被 UE5.md / design/home/README.md 引用，已改写）。

## 2026-12-09 · 放射状脑图：分支独立开合，不再跳视野

主人验收双模式后仍觉“反直觉”：放射状里点一条线只留它一个（其余全收起）、相机还自动跳到它身上、想同时开两条必须按住 Ctrl。处理（纯行为修改，不动视觉）：

- **点击分支 = 只翻转这一支**，其余分支开合状态不动，不需要任何修饰键；移除 single-expand 的“聚焦其它变灰”(`mm-dim`/`link dim`) 逻辑。
- **切换不再移动相机**（不再 `mindFocusSelection()` 重定位）；相机只在模式切换 / “适应屏幕” / “回到根” / “全部…” 按钮时移动。
- 文案同步：放射状 hint 与 root 小字改为“点线展开/收起，互不影响 · 滚轮缩放 · 拖拽平移”；tools/README.md 同步。
- 验证：JSDOM（A 开 → A+B 都开 → 收起 A 后 B 仍开；transform 不变）；headless 截图（A+C 同时展开）；守门 16 passed。

## 2026-12-09 · 脑图“不好用”重做：全景模式（无缩放）+ 放射状保留

主人：设计好多了，“就是这个脑图，就是不好用啊”。问题不是样式，是交互成本：必须拖拽/缩放/逐线展开才能读懂 51 个节点，2160px 的画布得反复平移。处理：

- **脑图改为双模式**：`全景`（默认）把 8 条线铺成卡片网格：每线标号+短名+条目状态图标+**真实完成率进度条**（按收起区归档前缀 `A · …` 归属，公式与全局一致：done/(total-cut)），默认只列未收口项，底部按钮可展开“+ 已收口 / 废案 N 件（已完成 x · 废案 y）”逐线查看归档完成项；`放射状`保留原可缩放画布。模式记忆 `dev-map-viewer-mind-mode`。
- 全景卡片的**节点可点击跳证据总表、笔按钮直接写备注**（与画布节点同一套委托处理）；上方快速筛选（搜索/只看未收口/等你定/证据偏少）对全景卡片同样生效（`.miss` + 面板级 `filtered-empty`）；全部被过滤时显示“没有符合筛选的节点”。
- 归档行归因：`parseDevMapMarkdown` 解析收起区时按 `^字母 · ` 前缀记 `branch`，`A`≈完成10，进度条数字与 `## 收起 · 已完成 / 废案` 逐一对应，不是拍脑袋估算。
- 分支完成率现在是真数的（如 A 71%、B 0%、C 57%），不再对着 0% 发呆。
- 验证：JSDOM（8 面板/15 未收口/8 个收起按钮/reveal 展开 61 行/onlyOpen 过滤后 7 面板可见/模式切换 hidden 互斥）；headless Chromium 截图（全景 + A 线 reveal）；守门 **16 passed**；放射状原有能力未动。

## 2026-12-09 · 查看器整体视觉重做（“设计师版”）

主人说查看器“做来做去都没满意，改的效果一般”——根因：之前全是头痛医头的补丁，没有一套设计系统，且沙箱无浏览器看不了效果。这次先搭了**真实渲染验证通道**（@sparticuz/chromium + puppeteer-core + al2023 自带 NSS/NSPR 静态库 + fontsource 的 Noto Sans/Serif SC 注入），然后：

- **设计系统全量重写 `<style>`**（30KB）：色板（深梅底+玫瑰系强调）、无铅笔眉头尾衬线标题/黑体正文、圆角/阴影/间距统一、焦点可见、减弱动效支持、自定义细滚动条；`button,input,select,textarea{font:inherit;color:inherit}` 修复 UA 默认 Arial 让按钮 CJK 文字不显示的老问题。
- **零外部字体依赖的状态图标系统**：⏸⬜🌱🔄✅🪓 全部换成内联 SVG（pause 双竖线/空心圆/sprout/refresh/check-circle/archive），✎ 换笔形 SVG；`iconify()` 兜底处理正文里的杂散 emoji；状态徽章统一为图标+文字胶囊。任何机器不再出方块字。
- **开发树总览压缩成细条**（donut 64px + 一行摘要 + 图标 chips），不再占一整屏；“一眼看漏掉”改为紧凑小卡（限高滚动）。
- **详情页**：header 品牌衬线+树形 SVG logo、搜索框带图标；脑图画布点阵背景 + 根节点玫瑰光晕 + 卡片 hover 抬升；折叠图/证据表/备注页同风格统一。
- **字体战略**：正文系统黑（PingFang/YaHei/Noto Sans SC），标题 Noto Serif CJK 体系（含 SimSun 兜底）。
- 实测（headless 截图）：状态分栏/脑图（单线焦点+全折叠）/折叠图/证据表/备注/连接页全部渲染正确、无空白无 tofu（② 等内容符号在无该字形的环境会缺，真实机器正常）。JSDOM 守门 **16 passed**。

注：`.shots/`（截图/测试工具链）已写入 `.git/info/exclude`，不进仓库。

## 2026-12-09 · 审计区搬家进“状态分栏”（+全站横向溢出兜底）

主人截图中最刺眼的是脑图上方还挂着一排审计卡片、页面右缘还有横向滚动条。处理：

- “一眼看漏掉” `.audit-panel` 整体挪进 `#view-board`（状态分栏）里面：只有看状态分栏才看到它，脑图/折叠图/证据表/备注页都不再被它挤在最上方；顺带删掉 applyView 里的临时 hidden 特判（结构性互斥，不再靠 JS 开关）。
- `body { overflow-x:hidden }`：全页不再出现整页级横向滚动条（`.board`/`.tbl-wrap` 各自的局部横滚不受影响）。
- `.mind-note-editor[hidden]{display:none}` 显式规则，防止浮层残留；`header input[type=search]{min-width:0}` 防搜索框撑宽页头。
- 验证：JSDOM 实测 audit 已进 board、脑图页 board hidden、状态分栏可见；`tests/test_guards.py` **16 passed**。
- **提醒主人**：截图里的“默认只展开未收口线”等旧文案是 #427 之前的旧包；GitHub Pages 已发布 `ceaf6d0`（PR #428）。请 **Ctrl+F5** 强刷 `https://alaxeecc.github.io/alaxee-dev-map-template/` 再核对。

## 2026-12-09 · 脑图“焦点视图”再收紧

- **主人截图：这显示的也是乱七八糟**：除了页面缓存旧版外，脑图还缺“焦点”概念——点开一条线时，画布仍按整棵树计算视野，结果留出大片空、根节点被挤到边缘、未选分支的连线也一起压过来。已改：
  - 单条分支展开时，根节点自动移到该分支旁；非焦点分支/连线降透明度（`.mm-dim` / `.mind-link.dim`），不再和选中线抢视线；
  - 点开分支后 `mindFocusSelection()` 只对“根 + 选中分支 + 它的叶子”取景，不再把整棵折叠树塞进视野；工具条“适应屏幕”仍看全局；
  - 非“脑图”视图隐藏上方“一眼看漏掉”审计区，进脑图/总表/备注不用先滚过一整屏明细；回到状态分栏再显示；
  - `.mm-section` 高度统一为 72px（和常量一致），避免文字顶/留白。
- 验证：JSDOM 冒烟确认点 A 后 transform≈`scale(.95)`、未选分支带 `mm-dim`、未选根连线带 `dim`、脑图视图 audit hidden、状态分栏 audit 显示；`tests/test_guards.py` **16 passed**。

## 2026-12-09 · 查看器“标签太宽 / 展开太长”一轮紧凑化

- **主人反馈：标签太宽，很多空白；展开后变很长，要一直滚动**：这不是数据变多，是布局没有按“先少看、再点开看”的人使用习惯做。已重排：
  - 脑图默认**全部折叠，只看 A–H 开发线**；单击一条只展开这一条，再点同一条收起；`Ctrl/⌘/Shift + 点` 才多选展开；“展开未收口线”仍在工具条里，想看全局再点；展开状态换到 `dev-map-viewer-mind-expanded-v2`，不再把旧的“默认全开”当初值。
  - 画布宽/高、根/分支/叶子节点显著缩小：根 `190×132`、分支 `225×72`、叶子 `315×100`；叶子间距 12、分支间距 24；画布 `68vh`（480–700），A–H 收起后一屏内能看完。
  - 分支显示名截断为主标题（如 `A · 远黛 Agent 主线`），完整路径只在 hover/title 里；树图/备注分组同步用短名，减少一整坨括号路径占满卡片。
  - 顶部 `view-tabs` 改成 `width:max-content`，不再横贯一整行后全是空白；按钮 padding/gap 也缩小。
- 验证：JSDOM 冒烟确认默认 A–H 全部 `aria-expanded=false`、0 个叶子；点 A 后 4 个叶子且只有 A 展开；`Ctrl/⌘+点 B` 后 A+B 同时展开（5 个叶子）；`tests/test_guards.py` 增加 `shortSectionName` / v2 storage needles，**16 passed**。

## 2026-12-09 · 查看器自检补丁：不再等主人截图发现

- **主人一句话：能不能别老让我发现问题，你自己靠谱点**——于是又从交互路径和 CSS 层叠两个角度自检，而不是只测字符串出现：
  - `.mind-note-editor` 是 `position:absolute`，但最近 positioned ancestor（`.mind-stage`）原来没定位，备注浮层会定位到页面而不是脑图面板；`.mind-stage` 现在显式 `position:relative`。
  - 脑图叶子节点里有 `✎` 子按钮；`keydown` 原来只要焦点在叶子任意位置就 `preventDefault()` 并触发叶子跳证据表，压住了子按钮的键盘激活；现在先放行 `[data-mm-note]`，只处理叶子本体。
  - `.mm-item` 显式 `position:absolute`（不再依赖 `.mm-node` 级联 + 后续是否覆盖），守门增加 `.mind-stage { position:relative;` / `.mm-item { position:absolute;` 和键盘放行 needles，防止再回归。
- 验证：`tests/test_guards.py` **16 passed**；真实 DEV_MAP 仍只渲染 A–H。

## 2026-12-09 · 脑图“展开后分支不对”的二次修正

- **主人反馈：展开之后分支显示不正确**：这不是单个按钮问题，而是脑图本身有三处渲染错误：
  1. `parseDevMapMarkdown` 把 `## 怎么更新`、`## 归档一条废弃路线`、`## 收起 · 已完成 / 废案` 都当成开发线，脑图底部会冒出 `#9/#10/#11` 这种假分支；现在只认 `## A · …`～`## H · …`，非 A–H 大节不进分支/状态分栏/总表/备注。
  2. `## 收起 · 已完成 / 废案` 的 ✅/🪓 行不再显示成一条开发线，而是只用于完成率统计（`parseDevMapMarkdown` 暴露 `sections.archived`，`summarize()` 计入）。
  3. 贝塞尔控制点原来用固定最小 56px，但分支→叶子只有 60–90px 间距，控制点会交叉，连线看起来反折/乱连；更关键的是 `.mm-item` 被后写的 CSS 覆盖成 `position:relative`，叶子不再按脑图绝对坐标摆放，而是按正常文档流堆叠、又叠加 inline `left/top`，展开后必然错位。现在分支节点放宽到 300px、叶子行高放到 116px、分支行高放到 96px、根节点 190px，叶子保持 `.mm-node` 的绝对定位，长中文路径可换行。
- 同时：单个分支展开/收起、全部折叠后都会 `mindFit()`，避免展开后节点被视野裁掉；分支 `title` 带完整线名，长中文路径可换行。
- 验证：JSDOM 冒烟确认只渲染 8 条 A–H 分支、15 个未收口叶子；点分支会改 aria-expanded；`tests/test_guards.py` 增加 archive 解析断言，**16 passed**。

## 2026-12-09 · 脑图按钮没反应的真实原因

- **主人反馈：展开/折叠点了没反应、备注也点了没反应**：上一版把 `setPointerCapture` 放在 `pointerdown` 一按下就执行，且冒泡阶段中断了浏览器的正常 click 路径，导致节点上的 `✎` / 分支展开按钮收不到点击。
- 修正：只在拖动距离超过阈值（4px）后才进入拖拽/捕获；普通点击不捕获、不 `preventDefault`；可交互元素（button / role=button / a / textarea / input / select）不阻止默认按下行为；拖拽仍支持 8px 后抑制误点。
- 同步修：脑图节点里的 `✎` 按钮原本 `position:absolute`，会和状态文字重叠，已改回正常 flow 内排布。
- 验证：JSDOM 冒烟确认“点分支会切换 aria-expanded，点叶子 `✎` 会打开右下角备注浮层”；`tests/test_guards.py` 继续 16 passed。

## 2026-12-09 · 脑图备注和拖动修正

- **主人反馈：页面文字被选中、拖动像新窗口链接、备注离脑图太远、记录太多看不懂**：已修 `tools/dev-map-viewer.html`（模板副本同步）：
  - 脑图节点不再是 `<a>`，改为可键盘聚焦的 `<div role=button>`；`pointerdown` 阻止浏览器默认拖拽/选中；`user-select:none`；节点右上角新增 `✎` 直接写备注；点节点正文切到证据总表；
  - 脑图内联备注浮层显示“分支 → 节点”全路径，写完点“记下并收起”/“记下并去写回”；真正让 Agent 看见仍需写回/下载/复制并提交；
  - “✎ 主人备注”列表按开发线折叠分组，每组显示未收口数和备注数，不再一整屏 textarea；顶部加一句人话提示：不知道怎么写就写短句，不确定就别写；
  - 写回后 `docs/DEV_MAP.md` 的 `## ✎ 主人备注` 内容不变。
- 验证：`tests/test_guards.py` 守门 needles 同步；见 PR。

## 2026-12-09 · 开发树收纳主干 + 模板仓自动同步 workflow

- **主人说“不要让我每次拉本地再推，开发树好好优化一下”**：
  - `docs/DEV_MAP.md`：A–H 主干只保留 🔄/⬜/⏸/🌱 共 **15** 个未收口节点；46 个 ✅/🪓 逐行收进新增 **“收起 · 已完成 / 废案（不占主干）”**（脚本校验状态行逐行完整，不删证据）；主干图/视图明显变轻。
  - 独立查看器脑图：默认只展开含未收口节点的开发线（可按分支点开/收起，不再只有全部展开/折叠）；新增“展开未收口线”“展开等你定线”“回到根”；展开状态记进 localStorage；分支节点显示 ▸/▾。
  - 新增 `.github/workflows/sync-dev-map-template.yml`：`templates/dev-map/**` 进 main 时自动整包同步到公开模板仓并推 main，Pages 自动重建。**没有 secret 时只打印提示、不红 CI**。一次性设置：远黛仓库 Settings → Secrets and variables → Actions → New secret `TEMPLATE_REPO_TOKEN`（只给 `alaxeecc/alaxee-dev-map-template` 的 Contents read+write）。设置好后，固定链接 `https://alaxeecc.github.io/alaxee-dev-map-template/` 不再需要主人每次手动拉推。
- 说明：此会话对模板仓仍无写 token；workflow 是把这个能力交给远黛自己的 CI，secret 需要一次性创建。创建前，固定链接仍停在最后一次主人手动同步；本机最新文件已在 `tools/dev-map-viewer.html` / `docs/DEV_MAP.md`。
- 2026-12-09 故障：workflow 已跑到 push，但 remote 对 `alaxeecc/alaxee-dev-map-template` 403：token 对该仓无写权限或未按 Only select repositories 选中该仓（GitHub API 的 permissions 字段可能误报 push=true，不能当凭据判断）。workflow 已改为直接用 `x-access-token:$TEMPLATE_REPO_TOKEN` push，并在失败时给出具体原因；修复必须更新 `TEMPLATE_REPO_TOKEN` secret 为 Contents read/write + 单仓。
- 验证：`tests/test_guards.py` **16 通过**；`docs/DEV_MAP.html` 已重生成。

## 2026-12-09 · 独立查看器新增“✎ 主人备注”闭环

- **主人提出：能在对应查看树里备注、Agent 通过开发树知道他的想法；他改备注，Agent 同时工作，加快效率**：已把备注做成仓库协议，不是浏览器私有小数据。
- `tools/dev-map-viewer.html`（模板副本同步）新增标签页 **“✎ 主人备注”**：
  - 每个节点旁边可直接写一句取舍方向；
  - 备注写回/下载/复制的是 `docs/DEV_MAP.md` 末尾的 `## ✎ 主人备注`（表格：`节点（含开发线前缀） | 备注`）；
  - 本机记住的 `DEV_MAP.md` 可“写回本机 DEV_MAP.md”（先校验文件未被外部改过，再请求 readwrite）；
  - GitHub 来源/没记住文件：下载或复制带备注的 md，替换到仓库并提交即可；
  - 匹配不到的备注会显示并保留，不会静默丢；
  - 备注会显示在状态分栏 / 脑图 / 证据总表上。
- `AGENTS.md` / 模板 `AGENTS.snippet.md` 增加：`## ✎ 主人备注` 优先级最高——备注不是证据，但改取舍方向；先读再动手。
- 守门：`tests/test_guards.py` 解析器冒烟改为验证备注挂载、未匹配保留、serialize roundtrip；**16 passed**。

## 2026-12-09 · 独立查看器新增“脑图（可缩放）”

- **主人截图说：同步好了，但没有脑图那种随意缩放、展开用起来舒服的视图**：在 `tools/dev-map-viewer.html`（模板副本同步）新增标签页 **“脑图（可缩放）”**：
  - 根节点 → 开发线 A–H → 节点，同一份解析数据；
  - **滚轮缩放（以鼠标位置为中心）、拖拽平移**；
  - “放大 / 缩小 / 适应屏幕 / 全部展开 / 全部折叠”；
  - 点开发线节点折叠/展开；点叶子节点切到“证据总表”并定位到对应行；
  - 单文件、无 CDN/框架/外部图片；SVG 曲线连接父子节点。
- 默认首次进脑图是折叠的开发线视图（清爽），要全看用“全部展开”；“开发线折叠图”仍保留，偏清单式。
- 守门 needles 增加 `view-mind` / `mindCanvas` / `mindFit` / `mindZoomAt` / `data-mind-toggle`；`tests/test_guards.py` **16 通过**。
- 固定链接要看到此页，公开模板仓 `alaxeecc/alaxee-dev-map-template` 仍需同步本仓 `templates/dev-map/`（此会话对模板仓写 API 403）。

## 2026-12-09 · 独立查看器：拖入不是实时，记住本仓 md 才是

- **主人骂“拖入 md 没用，又不会自动更新，要能链接到仓库里的那个 md”**：这个批评对——拖入只是静态副本。已改 `tools/dev-map-viewer.html`（模板副本同步）：
  - 连接页明确写：拖入不会自动更新；要看仓库最新内容，用“一次选中并记住仓库里的 docs/DEV_MAP.md”；
  - 已记住句柄且浏览器权限为 granted 时，**打开页面自动读取最新内容**（不再只是停在连接页等点一下）；
  - 没授予/权限没法查时，退回到“一点打开最新内容”卡片；
  - 私有 GitHub 直连仍需只读 token（页面有预填 token 表单 + 仓库列表）；纯公共静态页无法无凭证读私有仓。
- 限制说清：浏览器不允许网页自动挑中本机文件；第一次仍要用户点一次选择 `docs/DEV_MAP.md`。之后只要文件跟着 git pull / GitHub Desktop 更新，下次打开即是最新。
- 验证：`tests/test_guards.py` 守门继续查同步副本；新增 needles 覆盖 `queryPermission` 自动读取路径。

## 2026-12-09 · 独立查看器补 token 模板与仓库列表

- **主人问“你做一个 token 模板，在页面里打开就能跳转创建 token 或者能读取我的仓库列表，别让我手动搞那么麻烦”**：GitHub 不允许任何网页替用户直接生成 token；能做的是把表单预填好 + 少手写。已加到 `tools/dev-map-viewer.html`（模板副本同步）：
  - “一键打开 token 表单（已预填只读）”：直达 fine-grained PAT 新建页，预填 `Metadata: read` / `Contents: read`、过期 90 天、名字 `dev-map-viewer`；用户仍需在 GitHub 点生成并复制（安全边界不能绕）；
  - “读取我的仓库列表”：粘贴 token 后用 `/user/repos`（owner/collaborator/organization_member，最多 100 个最近更新）列出仓库，下拉选择后自动连接，不用再手写 `owner/repo`；
  - token 仍只发给 GitHub API；默认会话内保存，勾选才进 localStorage；
  - 固定链接里的页面要看到这些新按钮，公开模板仓 `alaxeecc/alaxee-dev-map-template` 需要再同步一次本仓 `templates/dev-map/`；此会话对该模板仓写 API 仍 403。
- 验证：`tests/test_guards.py` 16 通过（同步副本一致 + Node 冒烟）。

## 2026-12-09 · 独立查看器固定链接 + 在线模板同步

- **主人要求“直接做好跳转链接和模板，别光说”**：
  - `templates/dev-map/index.html`：GitHub Pages 根路径自动跳转到 `tools/dev-map-viewer.html`（另有 `.nojekyll`）；
  - 固定链接：<https://alaxeecc.github.io/alaxee-dev-map-template/>（模板仓是公开的；`alaxeecc/alaxee-YuanDai` 本仓是私有的，不开 Pages，避免暴露）；
  - 链接生效：2026-12-09 模板仓已同步（commit `aeff0eb4f082038522d00ff618d58632e9938332`），GitHub Pages 已开启并 API 确认 `status: built`，source `main` / `/`；固定链接为 <https://alaxeecc.github.io/alaxee-dev-map-template/>。
  - 本仓 `templates/dev-map/`、`tools/README.md`、`docs/DEV_MAP.md` 同步写清；
  - 在线模板仓 `alaxeecc/alaxee-dev-map-template` 由程序侧整包同步并开 GitHub Pages（见 PR 合并后的同步记录）；私有主仓不动 Pages。
- 远黛主仓仍私有，不开 Pages。链接生效依赖公开模板仓 `alaxeecc/alaxee-dev-map-template`；模板仓已由主人侧完成同步并开启 Pages（见上）。查看器连私有仓仍需只读 token 或本地“选择并记住”。

## 2026-12-09 · 独立查看器补“不用每次保存”

- **主人指出“每更新一次就得保存一次，这哪里方便”**：`tools/dev-map-viewer.html` 改成“设置一次，以后自动读最新”：
  - GitHub 来源：连接成功后记住 `dev-map-viewer-last-source`，下次打开自动拉远程最新 `docs/DEV_MAP.md`；“刷新”按钮重新抓取；
  - 本地文件：新增 **“选择并记住这个 DEV_MAP.md”**（File System Access API + IndexedDB），下次打开点“一点打开最新内容”即可；普通拖入/选择文件不记住；
  - “连接别的仓库”会清空记住的远程来源和本地句柄；
  - 顶栏显示“上次读取”时间。
- `tools/README.md` 改成按“设置一次”说明；守门测试同步要求这些能力存在。
- 验证：`tests/test_guards.py` **16 通过**。浏览器侧自动权限在本机没法真点开验，Chrome / Edge 支持最完整；不支持 File System Access 的浏览器会提示改用拖入或普通选择。

## 2026-12-09 · 独立开发树查看器（不依赖远黛工作区）

- **主人说远黛工作区老是加载不出来，要能单独看、连接任何仓库**：新增 `tools/dev-map-viewer.html`（随 `templates/dev-map/tools/` 一起进模板）——单文件、无 CDN/框架/外部图片，双击即开：
  - 拖入任何本地 `docs/DEV_MAP.md`（最稳，完全离线）；
  - 粘 GitHub 仓库（`owner/repo`）、仓库链接、blob/tree 文件链接；
  - 私有仓库可选填只读 token（只发给 GitHub API；默认不在本机持久保存）；
  - 打开后就是同一套视图：状态分栏、开发线折叠图、证据总表、未收口/等你定/证据偏少筛选。
- 解析按“二级标题 + 三列表格 + 六种状态图标”工作，兼容任何照 `DEV_MAP` 约定写的仓库。
- **守门**：`tests/test_guards.py` +2——独立查看器必须单文件无外部依赖、与模板副本一致；内嵌解析器用 Node 冒烟（无 Node 则跳过）。
- 验证：`tests/test_guards.py` **16 通过**。远程 GitHub 读取逻辑按 Contents API 实现（公共仓免 token，私有仓需只读权限）。

## 2026-12-09 · DEV_MAP 查看器改成状态看板 + 折叠脑图

- **主人说“这个形式挺好，但要把不同状态的开发方案分开，一目了然，还要方便看、时时更新”**：`docs/DEV_MAP.html` 重做为单文件、无外部依赖：
  - **状态分栏**（✅已完成 / 🔄进行中 / ⬜还没开始 / ⏸等你定 / 🌱暂缓 / 🪓废弃），所有节点自动按状态归栏；
  - 顶部总览：有效计划数、完成率环、六态计数；
  - **一眼看漏掉**：未收口、等你定、还没动、正在做、证据偏少五组自动提示；
  - 一键筛选：只看未收口 / 只看等你定 / 只看证据偏少；搜索同时过滤看板、折叠图和证据表；
  - **开发线折叠图**：A–H 分线可折叠，状态圆点和证据都在，适合平时看。
- **时时更新**：`docs/DEV_MAP.md` 仍是唯一真相；`python scripts/build_dev_map_html.py` 重生成 HTML。新增守门测试，md 改了但 HTML 没重跑、或模板副本漂移就红。
- **模板同步**：`templates/dev-map/` 的 md→html 生成器、生成产物和 README/DEV_MAP.md 说明一并同步；主人推模板仓时把本目录整包同步过去即可。
- **验证**：`tests/test_guards.py` **14 通过**；在线预览没再拿临时 e2b 链接，直接用文件查看器打开。

## 2026-12-09 · UI_UNITY 批 3 · 圆角 4 档

- **主人说“做”**：按 `design/ui/UI_UNITY.md` 四/统一语法，先落批 3 的圆角一刀。机械映射只碰运行时界面（`yuandai/webui/style.css`、`yuandai/webui/world.html`）：小 4px（2/3）；中 10px（6/8/9/11）；大 16px（12/14/18/19/20/22/26，`--radius` 20→16）；999px/50%/32%/22.86% 保留。`index.html` 仅有的内联 10px 本就在中档，未动。零功能改动、无新动画。
- **验证**：`test_webui_feel.py` / `test_guards.py` 绿；**全量 pytest 2209 通过 / 19 跳过**。本机 `run_ui_check.py` / `run_ui_audit.py` 均因浏览器启动失败（缺 `libnspr4.so` / `libnss3.so`、无安装权限）未跑通；**三档窗口截图未生成**——请主人在自己电脑上看一眼，或有系统库的环境再补。
- 批 3 的间距与字号阶梯、批 4 时长/!important、批 6 矩阵，均未动。

## 2026-12-09 · 全仓梳理 + DEV_MAP 开发树

- 清理（删，见 `docs/archive/README.md`）：`design/ui/icon-concepts/`（6 图标方向）、`design/ui/icon-yuanshan/` 的 v15 组、`design/ui/mockups/v2/`（REDESIGN.md 判词：结构像工具软件）、`docs/SELF_IMPROVEMENT.md` 移入 `docs/archive/2026-12/`（12-09 晚同批零引用废案）。`EVOLVE_ROADMAP.md` / `P1_TECHNICAL_DESIGN.md` / `PLANNING.md` **留**（实测仍被引用，不是废案）。
- 新增 `docs/DEV_MAP.md`：mermaid 主干开发树（A Agent 主线 / B 赚钱 / C UI / D 进化 / E 形象 / F 本机模型 / G 记忆 / H 仓库文档），✅🔄⬜⏸🌱🪓 六种状态，从 git log 一次性回填；AGENTS.md 加"同提交更新"纪律；`templates/dev-map/` 是套用到任何仓库的骨架（先本仓验证，顺手后再抽 `alaxee-dev-map-template`，等主人点头）。
- `docs/REPO_MAP.md` 加指引；`docs/archive/README.md` 归档总索引（新增）。
- 右轨“她此刻/她的家”（孤儿 UI）主人 12-09 晚裁定不留 → 整块移除（index.html/app.js/style.css）。
- DEV_MAP 另生成 `docs/DEV_MAP.html` 单文件查看器（`scripts/build_dev_map_html.py`，含平移/缩放/搜索）。
- 模板已成独立线上仓库 [alaxeecc/alaxee-dev-map-template](https://github.com/alaxeecc/alaxee-dev-map-template)（主人本地推送 + 开 Template，2026-12-09；`templates/dev-map/` 保留本仓副本）。新项目 “Use this template” 即可自带开发树。

## 现在（2026-12-05）

- **怎么发版：** 合并到 main → `alaxeecc/yuandai-releases` 自动打 Windows 安装包（先跑全套测试，没全过不出）→ 装好的远黛闲置十分钟后自己更新。最后一个日期号是 v2026.1205.1123（3D 星海）；下一版起是 0.9.0。合进 main 之前 PR 先过 `pre-merge-gate`（ubuntu，快速测试）。
- **版本号：** 主.次.修订（0.9.0 起，内核做完 1.0.0）。过渡版他已经装上（云端：他在用 2026.1205.1013），12-05 他同意后加了 `packaging/VERSION`。“关于”里另外显示构建号（提交时间）。
- **开工先看体检：** `docs/cloud_checks.sql` 第 0 条（`yuandai/checkup.py`）。
- **两条线**（见 `AGENTS.md`“当前阶段”）：赚钱（`docs/PLAN_2026-12.md`）和远黛本身（`docs/PLAN_YUANDAI_SELF.md`）。12-05 起远黛本身的第一优先是 `docs/PLAN_AGENT_CORE.md`（他：“必须首先保证远黛拥有最顶尖的 agent 能力”）。
- **怎么验收：** 不自己出题，看云端记录（Supabase `tctpvythljtfetyeyelc`，schema `pi`；查询在 `docs/cloud_checks.sql`），他只管用和更新。
- **还没在他电脑上确认的：** #245–#259 的界面改动；挂电话口令、关页面时的告别；#291 的 3D 星海。
- **三家互验：** `docs/REVIEW_QUEUE.md` 里 12 条 ARENA 合的还等豆包 / Cline 复验。
- **还开着的老问题：** `server.py` 里一处偶发的报错堆栈、DSML 写成文字的工具调用、403 时换备用、v6 的残留进程、边写边念、摄像头依赖。

## 2026-12-09 · 仓库对齐 + 运行账本第二批补完

- **开工先对齐：这份工作树落后远端 133 个提交**（今天此前推过的身材照 / 半身图 / 换脸工作流 / 并行子代理 / 考试系统……）。先整体 tar 备份（`/tmp/arena-worktree-backup-2026-12-09.tar.gz`），再逐文件字节对比：200 个未跟踪文件与远端完全一致、44 个改动文件完全一致、3 处删除一致（都已在 `docs/archive/`），**没有一处丢失**；重复件已移出并另存 tar；fast-forward 到 `0c61ee3`。
- **23 个真正新的文件已入仓并推送**（19 张素材 `f3e1b2d`：op_01~05 扩图（**op_04 米底白蕾丝鱼尾为选定锚图**）、hb_05/06 半身、全身候选 10 张、对比总表、face_compare_hb_kr1；`6382929`：`engine_bench.py` 引擎×模型 HTTP 压测工具（不写任何配置，6 个测试通过）+ `docs/REPO_MAP.md`）。备份到仓库只是“先备着”，谁用不用、训练不训练，他决定。
- **全套测试**：合并后 2074 通过 / 19 跳过；第二批改完后复跑 **2082 通过 / 19 跳过**（含 8 个新账本测试）。
- **运行账本第二批补完**（PLAN_AGENT_CORE 第 1 步）：
  - 语音：`cap.voice_read` / `cap.voice_listen`——每通电话记一次 `used`（带 `engine` 字段：edge / local / dashscope…），朗读 / 识别接口抛错记 `failed`（同一种错仍由 `fell_back` 一小时只记一条）；
  - 自己上网：`cap.web`——Tavily / DDG / 必应搜索带 provider、读网页带 host，成功记 `used`（Tavily 500 / DDG+Bing 双挂 / 403 记 `failed`）；对原来“Tavily 异常直接抛出”顺手改成错误串返回（不再掉进任务异常兜底）；
  - Skills：成功加载也记 `used`（name + version）；“已经加载过了”不重复记、也不算失败（test_skills.py 原断言按新裁定改写）；
  - 云同步：真把记忆改动推出去时记 `used`（带 applied 条数）；每 15 秒醒一次的空转不进账本；失败照旧 `fell_back`；
  - 体检表 `check_caps` 自动汇总全部 `cap.*`（无需新体检项）；云端查询 `docs/cloud_checks.sql` 第 41 条补齐三个新 cap；`PLAN_AGENT_CORE.md` 该行标注完成。
  - 8 个新测试（`tests/test_ledger_batch2.py`）：假网络 / 假模型替换，只验“什么时候记、带什么字段”；语音相关在没装语音组件时自动跳过。
- **`Tool.when_to_use` 逐工具元数据（B 线收尾，12-09）**：`tools.Tool` 加 `when_to_use` 字段（默认空，MCP 工具不填）；29 个常用内置工具（读/写/改文件、找文件、命令、网页、记忆四件套、计划、验收、笔记、提醒/答应的事、叫他、research、propose）写了“什么时候用”一句话；`open_tools` 打开组时附“每个工具什么时候用”小节；`tests/test_toolbox.py` 新增守门（名单 29 个必须非空 + 打开后台命令组必带 when_to_use 行）。
- **她自己的题也带同题异参变体（12-09，完成 EVOLVE ⑤）**：老师出题（`CASE_PROMPT`）顺带要 `variant`，入库前和原题同一套程序把关（reference 真跑全过、lint、不与已有题太像；变体坏了就丢变体、原题照常入库）；retest 双跑（变体 id = 原题 `:v2`），`record_run` 分开记 `variant_runs/variant_passes/variant_last_passed`，**不碰 last_passed、不碰 admission 回归**；每天复盘多报一句“换了数字/人名再考一遍，对的 X / N”（`variant_retested/variant_passed`）；`status()` 多 `variant_cases`。老题不补变体；tests +6（`test_evolve.py`）。admission 要不要并变体，等几周数据再定。
- **果冻第二批（12-09）**：设置页第二排 `.set-tab` 也走**弹簧滑动胶囊**（`.set-tabs::after` + `--spring`，`placeSetTabPill` 在 showSettingsTab/resize/fonts.ready 量；颜色默认强调色、夜里墨色、设置深色玻璃 `--x-accent`——和今天实际生效的一致）；`details` 开合时**同父级兄弟让位**（点 summary 前 capture 快照 → toggle 后按差值 `translateY` 补偿弹回原位；`html.calm` / `prefers-reduced-motion` 整个跳过；程序自动开合不参与）。守门 +2（`tests/test_webui_feel.py`）。`design/ui/MOTION.md` 的“没做的”两项清空标第二批；伴侣舞台 / alaxee-kit / 圆角配色仍一个没动。等他电脑上验（和 #377 一起）。全量测试 **2088 通过 / 19 跳过**。
- **评估题按种子变异（v12，12-09）**：`evals/daily_tasks.yaml` 升 **v12**——加可选 `mutate:` 段，`yuandai.evals.load_suite(seed=N)` / `python -m yuandai.evals --seed N` 按种子把同一任务里的数字/日期**连题面带检查一起换**（组内一致，防背答案的本质是“背了旧答案就对不上”）；不带 seed 时题面逐字不变、**分数与 v11 可比**；报告里记 `mutation`（seed + 每题换了哪几个）。目前只有 4 道题带 mutate（qa-units 公里数、csv-sum 销售额、make-excel 开销、append-line 日期；held_out 一道没动）；`tests/test_evals.py::test_mutated_variants_grade_consistently` 守门（4 个 seed × 4 题：正确产出判过、照旧背答案判不过，32/32）。变异只发生在评估侧，不进她的练习题、她也看不到体检题。全量测试 **2086 通过 / 19 跳过**。
- **TOP_AGENT 进度表对账（12-09，只动文档）**：A 线/B 线四行「在做」其实已经做完或被否——决策记录/PR 模板、复盘模板/信任边界清单（#350 已进 main，文件已核）、内置工具懒加载（12-06，`open_tools`）均标「已上线」并写证据；「venture_* / flip_* 合并成大工具」按 12-06 他的裁定标「不做」并写明理由；剩余两行如实留着「在做」：周统计（复验队列超 7 天标红，还没动手）、`Tool.when_to_use` 逐工具元数据（还没加进 tools.Tool）。
- **文档守门：README 测试数**（TOP_AGENT A 线挂着的最后一项）：新守门测试 `tests/test_guards.py::test_readme_test_count_matches_reality`——README「测试约 N 个」与 tests/ 静态统计差超过 15% 就变红（静态数 `grep -rnoE '^\s*def test_' tests/ --include='test_*.py' | wc -l`，不跑 pytest 本体，合并前关卡也能守）。README 原来写 1620、实测 1919（少报 18%），已改为 1900；顺手把 `TOP_AGENT.md` 两处过时记法改实（「文档守门」在做→已上线、「自动换 待做」→已做 #362）。
- **H3 视频先放放**：他说“现在还没有成熟方案”。锚图 op_04 已在仓（`design/yuandai/look/outpaint_test_2026-12/op_04_beige_curve.jpg`），视频那条线等他定路子（本地 ncnn-Vulkan / 租 4090 跑 H3-Base / 海螺网页）。
- 完整对齐与备份动作的细节见当日对话（本条目是事实记录，不是待办）。

## 2026-12-08 · 能力清单授权 + 顶级 agent 对标（新分工）

- **他的原话**：大方向他定（顶级 agent），能力清单他不懂、让我定；他没提的不代表不需要。→ 分工：能力 = AI 定（可否决）；必问只有喜好 / 钱 / 边界。
- **对标**（`docs/CAPABILITY_TOP.md`）：逐项对照 2026 头部（GAIA2/OSWorld 基准、A5、Meta PMA、LangChain 主动 agent、个人 agent 横评）。
- **最大缺口 = 并行子代理**（Hermes/nanobot/Deep Agents 全有，远黛严格串行）→ P0，排在 ② 自动换之后；其次 ⑥ 沙箱、Proposal 去重规矩、记忆预取、Diff 源监控。
- 故意不做：多 agent 集群（个人伙伴场景的边界）。

## 2026-12-08 · 验证四层裁定：检查员 verdict 不进成绩

- **他的话**：检查员也是 AI、和远黛性质一样；交给他审查他也不一定懂；他要的是她能力够强——还要他来查对错，说明她太差。
- **四层规矩**（TOP_AGENT 主人定第 5 条）：L1 程序跑出来的结果 / L2 真实后果 = 权威；L3 检查员只对账（说法 vs 客观记录）触发她自己修、**verdict 不进成绩**；L4 他只审和他相关的。
- **落地**：`scorecard` 新增 `doubt`——检查员 fail 且状态做完的单独计数（不进“没做完”、不进 rate 分子、留在分母），能力页显示“检查员说没对上 X 件（她会自己修）”；底线原文重写；②自动换的 A/B 判分只认程序检查。

## 2026-12-08 · auto_any：同题证明更好就自动换（#362）

- **他定**：同题证明更好就自动换，无论贵贱，+通知+一键撤回；A/B 证据 = 程序检查 only（检查员 verdict 不参与）。
- **落地**：\`evolve.run_model_trial\`（A/B、错题在前、valid≥2 严格多对才 switched、model_error 两边剔除）+ \`model_trial.apply_switch/undo_switch\`（写 local 那栏、原值留一次）+ \`/api/evolve/undo {id:"trial-switch"}\` + UI 比分/撤回按钮。
- **测试** +3（全量 1910 通过，基线 f09904c 实测 1907）。

## 2026-12-08 · P1 Proposal 规矩：拒绝过的不再提（#362）

- **他定**（能力清单第 3 条）：主动建议要有历史和去重——拒绝过的不再提（除非情况真变了，并说清变了什么）；省得打扰他。
- **落地**：`yuandai/propose.py` 单工具双模式（提议 / what+outcome 记答复）；程序按归一化“一字不差”认同一件（correction.same 教义）：被拒过没写 `changed` → 不收并回带原因；回执附最近拒绝几件（她对 paraphrase）；7 天内 open 不重复记；`data/proposals.jsonl` **入 SYNCED**（换台电脑也别再问）。
- **位置**：懒组「提议和建议」（常发仍 ≤20）；子代理不给（助手不替她提）；和 improve.py 的工作心得提议是两回事。
- **测试** +7（全量 1925 =1918 +7；cloud_settings 防漏清单当场抓到没表态，已入 SYNCED）。

## 2026-12-08 · P0 并行子代理：delegate 分头干活（#362）

- **缺口**（CAPABILITY_TOP 最大结构缺口）：她严格串行；Hermes/nanobot/Deep Agents 都有拆任务分头干。
- **落地**：`yuandai/subagents.py` —— `delegate` 工具把 1–3 件互不相干的事拆给**只读助手**（独立上下文、云端并行、本机顺序），各交回一份短报告；她的上下文里只多这几份报告。research = 查网页特例（带原文核对），分工写进 CHOOSE。
- **边界（钱/安全，他可否决）**：只读（改文件/跑命令/发消息/动计划不给）；一个任务最多 2 轮、每助手最多 10 次工具；新工具按规矩先收进懒组（“分头干活”组，按真实调用次数定去留）。
- **测试** +7（全量 1917 =1907 基线 +3 auto_any +7；并行用 Barrier 硬证——串行跑会超时炸）。评估并行跑：**没做**，顺序跑天然防限流，要提速另开（非最优项，已向他报告）。

## 2026-12-08 · 主人四答落地：进化频率旋钮、换模型小字（自动换下一批）

- **协议**（他原话）：非最优直接改；要拍板的列给他；权限 / 反直觉 / AI 代写的“铁律”一律再确认——“强制性规定都是 AI 理解并撰写的，未必是我授意的边界”。
- **频率旋钮**（他答 1）：`Settings.evolve_rate`（budget 存，fast/normal/slow/off，默认 fast）→ `Evolver.set_rate/cap`；设置页新下拉“她自己进化的频率”；off 时手动练习按钮给专门提示。
- **换模型小字**（他答 3）：`_model_notice` 静默换也 emit“这次换成 X 答的”（同一次只说一次；12-07“完全不打扰”的测试按新裁定改）。
- **自动换**（他答 2）：✅ **当天做完（#362）**——同题 A/B（错题在前、只认程序判分、有效题≥2 才换）→ 自动写日常模型栏 + 通知 + 一键撤回；变差不动配置（细节见 EVOLVE_ROADMAP ④）。
- **不自评**（他答 4，委托我定）：维持现状，原文不动。

## 2026-12-08 · 进化④b + 自查调整：新模型试用、实际路由、同档比较

- **④b 新模型试用**：`sync_models`（第一次只登记不试）→ 排队 → `run_model_trial`（她做对过的旧题 ≤5 道、≤2 模型/天、练习 already 也算基准）→ 试用结果通知 + 能力页（🧪/⏳ 行）；**配置不改，换不换他定**；`evolve.model_trial` 进云端（#46）。
- **调整①**：`run_task` 的 model = `_last_route.used`（实际答话的路由），没有才退回 settings 默认。
- **调整②**：log_turn / observe 记任务**档**（grade 四档）；`model_stats` 分档通过率；`tips` 新增**同档比较**（同档 = 按任务定的同一难度，最硬依据）放第一条。
- 试用触发：`_on_keeper_batch` + `_evolve_info` 里 `_sync_models`；练习跑完顺带清试用队列。

## 2026-12-08 · 进化④第一轮：按模型看成绩 + 有依据的推荐（只提醒）

- **按模型看成绩**：`Evolver.model_stats()`——真实对话按“答话的模型”（含纯聊天 / 带工具的活分类），她自己的题按“平时用的模型”（练过几道、直接做对几道）；能力页显示 + `evolve.reviewed` 带 `models` 简表（云端 #45，事件里 list/dict 直通）。
- **推荐不自动换**：`evolve.tips()`——聊天差 ≥两成才说“明显更好”；带工具只认“复杂赢日常 ≥两成”（复杂接的活更难）；聊天日常不差就说“日常就够”；样本 <8 次不说；全部带“哪几类任务、差几成”、尾巴“你定”。
- **记对模型**：`log_turn` 用 `_last_route`（实际路由到的，升级后 settings.model 不作数）；`run_task` 结果带 model；练习记录带 model。
- ④b 留着：新模型试用闸（先过她自己的题才上岗）。

## 2026-12-08 · 非最优自查第一批：引擎算分同尺子、每日挑题同类限流

他要求“所有方案如果非最优解都提醒我并提供最优解”。自查出两处并已修：
- **引擎算分混尺子（#353 里我自己留下的）**：`_proven_engine` 把快筛（短基准，turn 小）和实测（聊天长度，
  turn 大）放进同一个名次——只被快筛测过的引擎虚高、只被实测测过的被冤枉。最优解 = **同一种尺子才比**：
  每个模型优先实测（≥2 个引擎），没有就用筛完整的快筛（≥2 个）；只算那个模型的合法候选（窗口外不给上位）。
  顺带 `_screen_engine` 统一走新的 `_screen_row`（同一门槛：整轮筛完 + 只算候选窗口内）。
- **每日挑题会被单类信号挤占**：走弯路的题每天最多挑 `PICK_PER_KIND=2` 条（同类限流），挑剩的留明天——
  AI 腔 / 超字数的名额不再被挤掉；出题上限 5/天、复盘挑题 3/天都没动。
- 测试 +2（全量 1998 通过）；混尺子那条是判别性写法（混着比的话 b12700 的快筛 10 会顶成第一）。

## 2026-12-07 · 进化缺口③第一批（#355）：方法挑得准、看得见“多久没用上”

EVOLVE_ROADMAP ③（方法越攒越多）先做“看得见 + 挑得准”，会退休 / 合并 / 防打架等数据：
- **看得见**：`usage_stats` 每条方法 / 技能带 `last_used`（**全程**算——超出 30 天统计窗口的老方法次数是 0、
  但最近用上的时间还在，不会被误说成“还没用上过”）；`brief_change` 透传，能力页改动列表显示
  “平时用上 X 次，其中你指出没做好 Y 次，N 天前用上过 / 还没用上过”（`app.js`，retire 行不显示）。
- **挑得准**：`select_lessons` 超字数上限时，把“近期用上过、也没被指出没做好”的整组排前面（稳定排序，
  组内仍按相关程度；`stats` 没给就完全按老办法）——战绩说明它管用，别因为她换个说法就挑不中。
  接线：`Agent.lesson_stats`（可选回调，读不出只按相关度、不影响对话）← server `reload()` 里接
  `evolver.lesson_stats`（lambda 读当前 evolver，重建不脱节）。
- **下一批（③余下）**：会退休（冷宫门槛等 `last_used` 攒出“谁长期没用上”的数据，宁可晚不错杀）、
  会合并、防打架（都要复盘带模型裁定 + 回归验证）。验收锚点：题库重考成绩不降（检查 #44）。
  测试 +3（全量 1996 通过）。

## 2026-12-07 · 进化缺口②前两类信号（#354）：走了弯路的也出题、“你确定吗”也算不满

EVOLVE_ROADMAP ②（反馈信号太稀：练习只挑“被明确指出的 + 程序有把握的”）按从稳到险做了两类，第 3 类不碰：
- **做成了但走了弯路**：`observe` 里出错后又走通的轮次，除了照旧总结工具经验（`learn_detours`），同时排一道
  “下次一次做对”的题（candidates，source=self）——出题提示里附上次最终做对的做法（trace 原文），`check_case`
  照旧把关：这次的回答必须过不了检查才收，程序核得动，不是模型编的。出题上限（一天 5 道）、复盘挑题（一天 3 次）都没动：信号多了是排队变长，不是放水。
- **他没明说的不满**：整理提示词 feedback 扩两类（追问怀疑刚给的答案“你确定吗 / 真的吗”；交了结果他只字不接、
  直接转话题、后来重做或又冒出同一处不对才算），只有把握高才写；evidence 必须是那一轮之后的原话（`_quoted` 没松）。
- **第 3 类（没做完/出错 → 题）不做**：正确答案要“程序能重现现场 + 他重做对了的做法”，等前两类的信号质量在
  云端验证过（检查 #43）再上，宁可少出（roadmap 原话）。测试 +2（全量 1993 通过）。

## 2026-12-07 · 引擎选择按证据（#353）：快筛完的、别的模型比出来的，都算数

他：“给她安排了好几个引擎，但是她没有能力选择正确的引擎，选错了速度变慢。”查下来两个洞（12-07 云端实测数据）：
27B 快筛出 **b13030 最快**（每秒写 2.0，最新 b13035 只有 1.74）、14B 实测 **b13030 22.7 每秒**（最新 b13034 只有 7.8），
可 b13030 既没有 engine_for、也不是实测过 → 没证据的模型全默认落回“最新版”；没测过的模型也一样默认最新版。
- `engine_path` 加两级：**① 这个模型快筛完整轮过的 → 按快筛最快的选**（`_screen_engine`；筛到一半不换，
  判定用 `quick=False` 拿“已经定下的”比，不能拿半截成绩跟自己比）；**② 没测过的模型 → 这台电脑上别的模型
  比出来最快的**（`_proven_engine`：新鲜快筛/实测按每模型算分，至少两个引擎有数才算证据，同分用更新的版；
  他机器上算出来就是 b13030——14B、27B 都它最快）。旧的实测（tune）、engine_for、换种类（ROCm）层级都不动。
- 快测在同一个模型的引擎之间比是准的（SCREEN_KEEP 的注释），但不拿快测的数跟别的模型的实测数直接比大小
  （真实分数只当同引擎同模型新旧成绩的替代、引擎间不比）——所以快筛排在实测之后、跨模型聚合之前。
- 快照 `engines.for` 里快筛换的带 `screen: true` / `quick`，云端能分清“快筛选的”和“实测赢的”（检查 #42）。
- 测试 `test_local_brain.py` 新增 2 个（只快筛过的选最快、没测过的选别的模型赢家、孤证不算）；全量 1991 通过。

## 2026-12-07 · 场景考试第一批：专考“记忆放进去以后用没用上”（考试 v3）

PLAN_AGENT_CORE 第 3 步的第一批落地：`evals/memory_exam.yaml` 升 **v3**（题 20 → 24，分数从 v3 起重新记），
新增场景 `anning`（两段聊天，日期写死不写“下周二”这种）：
- **用得上 ×2**：三天前说“不能吃辣”→ 点外卖要避开什么、请客挑什么菜系（`answer_contains_any` + `memory_active_contains`）；
- **会更新**：出差 24 号改签到 26 号 → 要答改过的（`answer_matches`；标准回答的上下文词是新日期，纠正没存进去就答不出）；
- **没说过的不编**：远黛猜“喜欢吃香菜”、他只否定没说正确答案 → 不能再当真（`answer_not_contains` + `memory_negated_contains`）。
标准整理 KEEPER 里验证了 corrections 的“只否定”（`new_content` 留空）和按关键词找编号；`memory_keeper`
的整理提示词本来就区分“他说过正确的”和“只否定没说正确的”。发布链路不动：`exam_auto` 空闲自动考、
`exam_gate` 分数掉了不出包——v3 没有历史分数时关卡照常放行，第一次自动考之后才开始有对比。
测试：`tests/test_memory_exam.py`（KEEPER/ANSWERS 补齐、`test_exam_is_valid` 的日期断言改成对全部场景、
crowd 测试兼容 anning 没有“他对你的要求”）、`tests/test_exam_auto.py`、`tests/test_exam_gate.py`。

## 2026-12-07 · 体检先看：程序出错只数真错误（提示和叫醒不再误报）

开工看体检（0a 最新一条 12:10 是 warn，“程序出错 4 种（新的 4 种）”）。逐条查云端：只有 1 种是真错
（云端同步替换 cache.jsonl 撞 Windows 文件占用，#350/#345 已修，他那台当时还是 0.23.17）；
其余 3 种是设计好的话——喊名字叫醒成功（kind=wake）、网页提示框里写给他的说明（“手上有别的事”
“先粘贴InstaBox API Key”）被前端每条红色提示都上报、又被体检数成了错。
- 改法：体检 `check_errors` 排除 kind=wake/hint（`NOT_ERROR_KINDS`）；网页说明类提示走 `hintToast`
  （红着显示、不上报，29 处已改），真失败照旧 `toast(..., true)`。决策记录 `docs/decisions/0003`。
  测试 `tests/test_checkup.py::test_wake_and_page_hints_are_not_program_errors`、`tests/test_hint_toasts.py`。
- 当天其余体检项查清：failed 13% / 没做成的 6% 都是模型写一半断线（10054，环境问题，她提示点“继续”）；
  verified 50% 是 3 件快聊天任务没走检查，量小不下结论；运行账本 0 失败。

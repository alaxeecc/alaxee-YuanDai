# 远黛开发树（DEV_MAP）

> 一层一层展示所有开发线的进度。**这棵树是索引和进度板，不是规格说明**——细节进各文档/代码/`git log`。
> 复用骨架（别的仓库照着搭）见 `templates/dev-map/`。更新规则见文末「怎么更新」。
> 主干 A–H 只留未收口节点；已完成/废案逐行收在文末「收起 · 已完成 / 废案」，不删证据。
> 2026-12-09 从 `git log` + 现有文档**一次性回填**；之后每条改动同提交更新。
> 当前主线锚点为 `main@9f8f9c4464b43a14e2867632e8303a17a67fa954`（PR #501 合入后的文档提交）；阶段一数据边界仍停在协调者审阅，不把文档冻结写成运行能力已接入。
> 想图形化看：直接打开 `docs/DEV_MAP.html`（单文件，自带状态分栏、待你处理提示、开发线折叠图、搜索/筛选；无需网络）。本文件改完务必重跑 `python scripts/build_dev_map_html.py`。
> 想连接任何仓库：双击 `tools/dev-map-viewer.html`（独立单文件查看器）。拖入只是临时副本、不会自动更新；要看最新，一次选中本仓 `docs/DEV_MAP.md`（下次打开自动读最新）或用固定跳转链接 + 只读 token 直连：<https://alaxeecc.github.io/alaxee-dev-map-template/>。查看器有“脑图（可缩放）”和“✎ 主人备注”：备注写进 `docs/DEV_MAP.md` 末尾的 `## ✎ 主人备注`，Agent 工作前先读；私有仓在查看器里有“一键打开预填只读 token 表单”和“读取仓库列表”。

图例：✅ 已完成　🔄 进行中　⬜ 未开始/排队　⏸ 搁置，等主人的决定　🌱 暂缓（等数据/时机）　🪓 废弃（日期+原因+复活方式都写在节点上）

```mermaid
flowchart TD
    Root["远黛<br/>KR 1 · 桌面版日常在用"]:::root --> A["A · 远黛 Agent 主线<br/>docs/TOP_AGENT.md"]
    Root --> B["B · 赚到真钱<br/>docs/PLAN_2026-12.md"]
    Root --> C["C · UI 统一<br/>design/ui/UI_UNITY.md"]
    Root --> D["D · 她自己进化<br/>docs/EVOLVE.md"]
    Root --> E["E · 形象与视频<br/>design/yuandai/appearance/"]
    Root --> F["F · 本机模型<br/>docs/PLAN_BRAIN_PAGE.md"]
    Root --> G["G · 记忆<br/>docs/MEMORY.md"]
    Root --> H["H · 仓库与文档<br/>本次梳理"]

    A --> A1["✅ 运行账本第二批 d49f52a"]
    A --> A2["✅ P2 记忆预取 BM25 #371"]
    A --> A3["✅ P2 源变化监控 #372"]
    A --> A4["✅ P3 浏览器真用考试 #376"]
    A --> A5["⏸ 取出层语义补题<br/>等她机器验证"]
    D --> D1["✅ 进化缺口②③④ #354/#355/#357/#358"]
    D --> D2["✅ auto_any 自动换模型 #362"]
    D --> D3["✅ ⑥ 技能沙箱+准入闸 #363-#367"]
    D --> D4["✅ ⑤⑥ 考试变体 82610f5 / 评估 v12"]
    E --> E1["✅ LoRA 封闭集定版 25 张 #399"]
    E --> E2["⏸ SCENE_VIDEO 方案<br/>等主人拍板 / H3 搁置"]
    C --> C1["✅ 批 1/2/5 + 主页面 D-1..D-6"]
    C --> C2["✅ 批 3 圆角/间距/字号 · 批 4 时长"]
    C --> C3["✅ 批 6 Logo 矩阵<br/>docs/BRAND_MATRIX.md"]
    C --> C4["🔄 流光 v8 · v1.7.2 已发布，回复三项统计已本地验收"]
    B --> B1["🌱 赚钱线<br/>12-06 venture/flip 不做，无进展"]
    A --> A6["⬜ 陪伴与办事连续性<br/>先验更正、撤回、重开与续办"]
    F --> F1["✅ 本机模型页改版已实现<br/>待他电脑复验"]
    H --> H1["✅ 12-08 第二轮梳理 66d3c0c"]
    H --> H2["🔄 结果优先的开发流程<br/>决策 0028"]
    H --> H3["🔄 主线语义整合<br/>docs/evidence/MAINLINE-INTEGRATION-1231.md"]
    H --> H4["🔄 阶段一数据边界冻结 · #501<br/>docs/architecture/PHASE1_DATA_BOUNDARIES.md"]
    H --> H5["🔄 阶段二连续开发路线<br/>PHASE2_DEVELOPMENT_ROUTE.md"]
    H --> H6["🔄 阶段二验收矩阵<br/>PHASE2_ACCEPTANCE_MATRIX.md"]

    classDef root fill:#2b1b2b,stroke:#e8a0c4,color:#f7e6ef,stroke-width:2px;
```

## A · 远黛 Agent 主线（docs/TOP_AGENT.md，主人 12-05 定：必须落实）

| 节点 | 状态 | 证据 / 去向 |
|---|---|---|
| 取出层语义补题（问法词汇重合度低的题） | ⏸ | 评估结论：唯一缺口；**需要她的机器验证**，已排队 |
| 出题/练习真机验证链路（exam_auto 接浏览器考试） | ⏸ | PLAN_AGENT_CORE；等真机数据 |
| UE5 建模/动作 pipeline | ⏸ | 12-09 裁定暂缓（`9ebbe9b`） |
| 陪伴与办事连续性 | ⬜ | [近期优先级](PRIORITIES.md)：先用合成经历核对更正、撤回、重开与续办，不等真实委派。模型页已合入，见 F。 |

## B · 赚到真钱（docs/PLAN_2026-12.md，12-02 起主线之一）

| 节点 | 状态 | 证据 / 去向 |
|---|---|---|
| 赚钱路子整体 | 🌱 | 挂账 `docs/PLAN_2026-12.md`；自 12-06 无进展记录，等主人点燃 |

## C · UI 统一（design/ui/UI_UNITY.md；主页面专项见 design/ui/MAIN_PAGES.md）

| 节点 | 状态 | 证据 / 去向 |
|---|---|---|
| 批 3 圆角 + 间距 + 字号统一 | ✅ | 12-09 主人定“做”：圆角 4 档（`--radius` 20→16）、间距 4/8/12/16/24/40（margin/padding/gap 全站机械替换，白名单 1px/≥44px 结构位/calc 22px）、字号五档 11–15；`style.css`+`world.html`；全量 2214 passed；**观感待他电脑复验** |
| 批 4 时长收敛 + !important 清算 | ✅ | UI_UNITY 批 4（12-09）：三档时长令牌化（新增 --move 240ms；--spring 仍为缓动曲线）；全站无原始 170/380/400/.25/.28s；16 处 !important 每条补 why 注释；`test_webui_feel.py` +2 守门；全量 2214 passed |
| 批 6 Logo 品牌位矩阵 | ✅ | 12-09 主人定“做”并裁定：`docs/BRAND_MATRIX.md`——软件内无框 V13 / Windows 位与 README 远山 C、12 个位逐行（源文件/尺寸/状态）、6 条禁用规则；裁定项全不采用（不加“关于远黛”卡 / README 维持二态 / 开屏不改） |
| 界面 v8 · 流光 | 🔄 | 12-14 #458 v1.7.1 实机退回：[复盘与修复](postmortems/2026-12-14-flow-171.md) · [原型](../design/ui/mockups/v8/index.html) · [换边实拍](../design/ui/flow-v8-live/repair-dock.webp) · [冷启动首帧](../design/ui/flow-v8-live/cold-start-first-frames.webp)。#459 已发 v1.7.2。12-15 `ui/flow-clarity` 顶部单行简称，回复固定显示 token、时间、tok/s，移除详情和召回入口。切页保留阅读位置，已验证挂断续答、整包计时和历史重开。[多轮截图](../design/ui/flow-v8-live/reply-clarity.webp) · [验收依据](W_UI_COPY.md) · [独立设计：星海潮汐与鱼](../design/ui/TIDE_DESIGN.md)。 |

## D · 她自己进化（docs/EVOLVE.md + EVOLVE_ROADMAP.md）

| 节点 | 状态 | 证据 / 去向 |
|---|---|---|
| 进化缺口② 第 3 类信号 | ⏸ | 等信号质量验证（PLAN 内） |
| 退休/合并/防打架（方法泛滥） | 🌱 | 等 last_used 数据攒够 |
| 方法进 PI 作为程序性记忆 | 🌱 | EVOLVE_ROADMAP ⑥末尾那个问号；未裁决 |

## E · 形象与视频（KR 1 主人锁面 → appearance 档案 → LoRA）

| 节点 | 状态 | 证据 / 去向 |
|---|---|---|
| SCENE_VIDEO 影级预渲染方案（她在房间里生活） | ⏸ | `docs/SCENE_VIDEO_PLAN.md`（12-09 方案稿，**等他拍板方向**） |
| 租 4090 训练 LoRA（AutoDL 实例 617） | 🔄 | 已训完待下权重验收（REPO_MAP §6，12-09） |

## F · 本机模型（docs/PLAN_BRAIN_PAGE.md）

| 节点 | 状态 | 证据 / 去向 |
|---|---|---|
| 本机模型页改版（方案定稿+四轮草图） | ✅ | 已实现并合入（#304–#312 系列：回答下面一行 tok/s、顶栏胶囊、小面板显卡内存分开、本地模型页重排、最近 7 天曲线、出事才提示、界面外观开关；12-06/07 PR 合并，v0.13.0+ 出包）；树上这一格之前误标“未开工”，12-09 纠正；复验项见 `docs/archive/REVIEW_QUEUE_2026-12.md` #304/#306/#308/#309/#311/#312 |

## G · 记忆（ALAXEE Personal Intelligence + 远黛侧）

| 节点 | 状态 | 证据 / 去向 |
|---|---|---|
| 记忆与 Agent 可靠性 | 🔄 | [适用范围](decisions/0023-memory-scope.md)、PI 同步、网页两入口经 12-25 本地联验后已合入 main（#461–#463，`99bcf07`、`28adc0c`、`59a1e00`）。[恢复与撤回](decisions/0006-memory-restore.md)、换模型与跨端实际表现不能由合入推定；[语境复测](research/MEMORY_AGENT_BASELINE.md) `e90ac58` 留作历史基线。 |
| 取出层评估 + 语义补题 | ⏸ | `47d99db`；补题需她机器验证，已排队 |

## H · 仓库与文档（本树所在线）

| 节点 | 状态 | 证据 / 去向 |
|---|---|---|
| 结果优先的开发流程 | 🔄 | [决策 0028](decisions/0028-outcome-delivery.md) · [决策 0029](decisions/0029-workflow-dispatch.md) · [决策 0030](decisions/0030-acceptance-loop.md) · [排期](PRIORITIES.md) · [任务卡与收尾](COORDINATION.md) · [验收闭环](VERIFICATION.md#验收闭环开发前冻结反例)；主窗口恢复及交接时用 `scripts/workflow_next.py` 核对在途卡、尾注和合入证据，先收尾再选题。[#473 已合入](tasks/WORKFLOW-FOLLOWUP.md)，[MERGED-RECOVERY](tasks/MERGED-RECOVERY.md) 在当前主线仍为 `review`；[#476](https://github.com/alaxeecc/alaxee-YuanDai/pull/476) 是旧基线冲突 Draft，其分支 `done` 不作为主线完成证据。 |
| 主线语义整合 | 🔄 | [本轮证据](evidence/MAINLINE-INTEGRATION-1231.md)；PR #482、#488、#489 的历史合入证据和 `bc6815223807e1798cbafaec13ec634365774fae` 验证树仍保留。PR #501 已合入 `main@9f8f9c4464b43a14e2867632e8303a17a67fa954`，本次为阶段一数据边界文档提交，未改变运行代码。真实模型、云端、生产服务与云同步告警脱敏字段对账仍待验证；v1.9.6 发布证据来自 `alaxeecc/yuandai-releases`，主仓 `gh release list` 不含该版本。 |
| 阶段一数据边界冻结（PR #501） | 🔄 | [`PHASE1_DATA_BOUNDARIES`](architecture/PHASE1_DATA_BOUNDARIES.md)：以 `main@9f8f9c4464b43a14e2867632e8303a17a67fa954` 为主线锚点，冻结 Identity、Turn、Task、Event、ToolCall、ToolResult、VerificationEvidence、MemoryProposal、KnowledgeView、Grant、Scope 和撤回状态的边界、权威关系与兼容迁移顺序，并补齐 Plan/Review/Lessons、Pro/Flash、工具原文保留和 Review 状态转换契约。当前停止点是协调者审阅，Pro 失败持久化、候选治理、完成硬门槛和 PI 接入仍是待实现或待验证；本阶段只做文档和本地检查，不接入运行路径。 |
| 阶段二连续开发路线 | 🔄 | [PHASE2_DEVELOPMENT_ROUTE](architecture/PHASE2_DEVELOPMENT_ROUTE.md)：以阶段一契约和 PR #502 工具结果状态提交 `671a675e` 为候选输入，拆出 P2-0 至 P2-9 的 Runtime、恢复、原始结果证据、完成硬门槛、MemoryProposal、KnowledgeView、路由连续、Review/Lessons 和六类用户结果交叉验收。已核对 `671a675e` 尚不是 `main@9f8f9c44` 的祖先，运行实现等待实际合入或重放后的主线 SHA；当前停止点是协调者确认任务卡、依赖关系、记忆边界和验收证据，不修改运行代码。逐任务证据包和状态登记见阶段二验收矩阵。 |
| 阶段二验收矩阵 | 🔄 | [PHASE2_ACCEPTANCE_MATRIX](architecture/PHASE2_ACCEPTANCE_MATRIX.md)：把 P2-0 至 P2-9 固化为责任登记、证据包、串并行门槛、六类用户结果交叉验收和停止点；明确当前已核实、候选、建议与待现场验证的边界。载体专项只消费稳定投影，不构成 Runtime、PI 或核心交付路线阻塞；当前停止点是协调者确认唯一任务卡和责任窗口，不修改运行代码。 |
| 2026-12-20 工作区整理与 GitHub 同步 | ✅ | 整理分支 `chore/organize-20261220`：组合版 56 个文件提交 `a0cda9c`；忽略 `.worker-call-baseline/`；目录分工、未纳入项与回滚见 [`docs/WORKSPACE_ORGANIZATION.md`](WORKSPACE_ORGANIZATION.md) |

---

## 怎么更新（纪律，违反=树会骗人）

1. **同提交更新**：完工 / 搁置 / 改方案 / 裁废，必须和改动在**同一个提交**里改对应节点的状态（AGENTS.md 已挂这条）。
2. **新开主线先挂节点**：分支还没开工，就先在树里占位（⬜），免得做完再打捞。
3. **废弃必须写三样**：日期 + 一句原因 + 复活方式（`git revert` 哪个提交 / 去哪翻历史）。不写就不算废弃，只是没记进来。
4. **图例只有六种**：✅ 🔄 ⬜ ⏸ 🌱 🪓；想要新图例先改本文件和 `templates/dev-map/docs/DEV_MAP.md`，两处一起改。
5. **树只放主干**：节点名 ≤ 一行、证据写 commit/PR；细节进文档。节点超过 ~60 个就把已完成的叶子收进「已完成·历史」一节或 docs/archive，不堆主干。
6. **回填（一次性）**：2026-12-09 从 git log 回填到本文件；之后只增量。

## 归档一条废弃路线（操作说明）

1. 代码：优先 `git revert`/删除；**零引用的旧原型/草图/未采纳候选直接删**（可从 git 历史找回）。
2. 文档：`git mv` 进 `docs/archive/<年月>/`，并在 `docs/archive/README.md` 加一行（原位置/原因/被谁取代）。
3. 树：该节点标 🪓 + 日期 + 复活方式；主干图挪不动就这样挂着，等总节奏收进「已完成·历史」。
4. 全仓链接：`git grep` 旧路径，改成新路径或「见 git 历史」。
5. `docs/DECISIONS_AND_OPEN_QUESTIONS.md` 里相关行顺手标注，不留幽灵待办。

## 收起 · 已完成 / 废案（不占主干）

> 2026-12-09 按“节点多就把已完成叶子收起”整理：原位置 A–H，逐行保留；主干 A–H 现在只留 🔄/⬜/⏸/🌱。要查证据，搜这里的 ✅/🪓 或节点名。
| 节点（线） | 状态 | 证据 / 去向 |
|---|---|---|
| A · agent 内核 + 防漏体系（PLAN_AGENT_CORE） | ✅ | 运行账本第二批 `d49f52a`（12-09）；when_to_use 29 个内置工具 `f1fecf3` |
| A · 场景考试 v3（anning，专考记忆用没用上） | ✅ | #352（`57c7f69`） |
| A · 引擎选择按证据（这一轮快筛完的按快筛选） | ✅ | #353；**等他电脑上验证 14B/27B + b13030** |
| A · 并行子代理（delegate，1–3 只读助手分头干） | ✅ | #362 |
| A · P1 Proposal 规矩（拒绝过的不再重复记） | ✅ | `3cb0f57`；进懒组 |
| A · P2 记忆预取 BM25 / chat 后台热向量 | ✅ | #371（`42ac7ce`） |
| A · P2 源变化监控（Diff Engine，过的网页盯变化） | ✅ | #372（`24e833f`） |
| A · P3 浏览器真用考试（离线小站 + Playwright MCP） | ✅ | #376（`9dd8b06`）；基线 9/10（`9ebbe9b`） |
| A · 记忆硬需求评估 + 取出层评估 | ✅ | `65eea34` / `47d99db`（12-08，纯评估） |
| A · 能力清单对标 CAPABILITY_TOP | ✅ | `ad5ec10`（12-08，清单，落地分批） |
| B · venture/flip 合并 | 🪓 | 12-06 主人裁定不做（`da78b1f` 对账） |
| C · 批 1+2：删暮粉 B 死代码、焦点环单一化、设置弹簧胶囊 | ✅ | `41929c4`（12-09） |
| C · 批 5：空状态 + 主页面按钮压住统一 | ✅ | `d05bf92`（12-09，主人说做） |
| C · README 顶部远山 logo（深浅色自动切换） | ✅ | `f4dc511` |
| C · 主页面 D-1…D-6（星图暗片/空态 h1 宋体/120ms 色变/D-4 记录/胶囊出入） | ✅ | `d00df89` `3b02491` `888d3c6` `df72bf2` `28f1cdd` `003bf92` |
| C · .seg 陪伴/聊天胶囊 | 🪓（隐藏，未删代码） | 12-09 D-6 主人：“这好像没必要”；入口 = 左上角陪伴大钮 / Esc / 房间照片 / 命令面板 / `?mode=her`。要放出：删 `style.css` 末尾那行 `.seg{display:none !important}` |
| C · 右轨「她此刻 / 她的家」（.chat-aside/.now-pic） | 🪓 | 12-09 主人裁定“右轨没用就不留了”，整块移除；复活 = `git show` 看上一版 index.html/app.js/style.css |
| C · mockups v2（改版诊断草图） | 🪓 | 12-09 清理：REDESIGN.md 判词=结构像工具软件；见 git 历史 `03a65f7` |
| C · icon-concepts（6 个没选上的图标方向，3.1M） | 🪓 | 12-09 清理；见 git 历史 |
| C · 桌面图标 v15（SVG 重掷版，零引用） | 🪓 | 12-09 清理；12-04 他说先放一放；复活 = `git revert` 清理提交 |
| C · 暮粉 B（schema B 配色） | 🪓 | 12-09 批 1 删死代码 |
| D · 进化频率旋钮（快/正常/慢/停）+ 静默换模型一行字 + 自动换下一批 | ✅ | #359（`5b788b3`） |
| D · 复盘和评估记录保存 | ✅ | 12-15 Windows 短暂占用时仅重试文件替换；[回归用例](../tests/test_evolve.py)验证评估只运行一次。 |
| D · 缺口②前两类信号（走弯路出题 + “你确定吗”式不满） | ✅ | #354 |
| D · 缺口③挑得准/看得见（last_used、多久没用上） | ✅ | #355 |
| D · 缺口④第一轮（按模型看成绩+推荐，只提醒不换）+ ④b（新模型先过旧题） | ✅ | #357 / #358 |
| D · auto_any：同题程序判分证明更好→自动换（通知+一键撤回） | ✅ | #362（12-08 他定） |
| D · 缺口⑥ 技能沙箱第 1 步 + 准入闸 2 层 + 多题归纳 | ✅ | #363/#364/#366/#367（12-08） |
| D · ⑥ ⑤：同题异参变体 + 评估题面按种子变异 | ✅ | `82610f5`（12-09）、`485e882` |
| E · KR 1 参考图（韩系妆锁）→ appearance 定版 | ✅ | `3e1b457` / `8a3fcbd`（12-09） |
| E · LoRA 封闭集 25 张（7 轮候选，他逐张挑）+ zip + 教学文档 | ✅ | `a8d0b02`→`58f341d`（#382–#399） |
| E · ComfyUI 换脸工作流 + 扩图锚图（op/hb/全身候选） | ✅ | `0c61ee3` `e931c8c` `a881d0d` `536ce0b` `f3e1b2d`（12-09） |
| E · 远黛 v2 全身候选（丰满但写实十组） | ✅ | `536ce0b` |
| E · H3/FL2VA 本机视频生成 | 🪓（搁置） | 12-09：单机装不下（原案 KR 1 视频线搁置） |
| E · 本地 AMD 训练 LoRA（路线 C） | 🪓 | ROADMAP 里不推荐（无 bf16/显存），弃用 |
| F · 脑内模型路由 2~4 步（TOP_AGENT 〇 第 5/6 条） | ✅ | `a27c276` 对账（#348） |
| G · 记忆考试 v3（anning 4 题） | ✅ | #352 |
| G · 记忆预取 BM25 + 热向量 #371 | ✅ | `42ac7ce` |
| G · 记忆硬需求评估（忘了昨天=承担不了陪伴） | ✅ | `65eea34`（结论：非短板，剩打磨） |
| H · 12-08 第二轮梳理（PROJECT_STATE 145→16KB；三份旧计划进 archive） | ✅ | `66d3c0c` |
| H · 双仓（青阁 v2 双仓方案） | 🪓 | 12-09 主人裁定：双仓废弃 + 角色两版并存（`fafeb30` #378/#380） |
| H · 文档守门（README 测试数 vs tests/ 实测差 >15% 变红） | ✅ | `b8e0628` |
| H · engine_bench + REPO_MAP | ✅ | `6382929` |
| H · docs/archive 索引 + 12-09 三轮清理 | ✅ | `docs/archive/README.md`（`75533e9`，12-09） |
| H · **DEV_MAP 开发树 + templates/dev-map 骨架** | ✅ | `c990f70`（12-09）；templates 独立模板 `872f6da` |
| H · DEV_MAP 查看器升级：状态分栏、等你定/未收口/证据偏少一键筛、开发线折叠图；md→html 同步守门 | ✅ | `d32ec60`（12-09） |
| H · 独立开发树查看器：`tools/dev-map-viewer.html`，双击即开，拖入任何 `docs/DEV_MAP.md` 或连 GitHub 仓库 | ✅ | `fd767e1`（12-09） |
| H · 2026-12-09 仓库梳理：删 12-08 私人截图 9 张（6.1MB）、LoRA 定版联系表 2 张；`yuandai_home.glb`（22MB）移出 git 跟踪、由 `release-home-glb.yml` 从历史 blob 传 Releases `home-export-2026-09`（已上传，run 48418631934）；REVIEW_QUEUE 待复验/已验老账整体入档；AGENTS.md 三家协作/先合后验整体移除；DEV_MAP「本提交」证据改具体 commit | ✅ | 见 PROJECT_STATE.md「2026-12-09 · 仓库梳理」 |
| H · 编码指令与 Skills 按需加载 | ✅ | `scripts/context_audit.py --census --json` 逐文件盘点；开发入口与运行时目录分计，复用技能解析，见[测量边界](decisions/0004-agent-context.md)。 |

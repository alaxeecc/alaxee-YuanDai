# 远黛开发树（DEV_MAP）

> 一层一层展示所有开发线的进度。**这棵树是索引和进度板，不是规格说明**——细节进各文档/代码/`git log`。
> 复用骨架（别的仓库照着搭）见 `templates/dev-map/`。更新规则见文末「怎么更新」。
> 主干 A–H 只留未收口节点；已完成/废案逐行收在文末「收起 · 已完成 / 废案」，不删证据。
> 2026-12-09 从 `git log` + 现有文档**一次性回填**；之后每条改动同提交更新。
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
    E --> E1["✅ 12-09 LoRA 历史素材封闭集 25 张 #399<br/>⚠ AutoDL 训练结果待核"]
    E --> E2["🔄 远黛角色素材生产<br/>清点现有图 / 逐张验收 / 按需准备 LoRA"]
    E --> E3["🔄 雨中黄昏 · 第 7 格静帧工作流<br/>07-A 灰图排查"]
    E --> E4["⏸ KR1 人脸选片/素材归档<br/>素材审完 / 按需再开"]
    C --> C1["✅ 批 1/2/5 + 主页面 D-1..D-6"]
    C --> C2["✅ 批 3 圆角/间距/字号 · 批 4 时长"]
    C --> C3["✅ 批 6 Logo 矩阵<br/>docs/BRAND_MATRIX.md"]
    C --> C4["🔄 流光 v8 · 启动器冷启动已测，待发版验收"]
    C --> C5["🔄 记忆 · 流光星脉"]
    C --> C6["🔄 四时与共时天气 · 离线联动"]
    C --> C7["🔄 雨中黄昏 · 静态分镜"]
    C --> C8["🔄 雨中黄昏 · 主镜头方案"]
    C --> C9["🌱 流光 · 待远黛设计成熟再提炼模板"]
    B --> B1["🌱 赚钱线<br/>12-06 venture/flip 不做，无进展"]
    F --> F1["✅ 本机模型页改版已实现<br/>待他电脑复验"]
    G --> G1["🔄 长期记忆 · 同版隔离复验通过<br/>未合并，浏览器、真实成稿与跨端未验"]
    H --> H1["✅ 12-08 第二轮梳理 66d3c0c"]
    H --> H2["🔄 模块分工与同版交接<br/>旧分支本地已清理，远端保全"]
    H --> H3["🔄 第一阶段逐文件接入清单"]

    classDef root fill:#2b1b2b,stroke:#e8a0c4,color:#f7e6ef,stroke-width:2px;
```

## A · 远黛 Agent 主线（docs/TOP_AGENT.md，主人 12-05 定：必须落实）

| 节点 | 状态 | 证据 / 去向 |
|---|---|---|
| 取出层语义补题（问法词汇重合度低的题） | ⏸ | 评估结论：唯一缺口；**需要她的机器验证**，已排队 |
| 出题/练习真机验证链路（exam_auto 接浏览器考试） | ⏸ | PLAN_AGENT_CORE；等真机数据 |
| UE5 建模/动作 pipeline | ⏸ | 12-09 裁定暂缓（`9ebbe9b`） |
| 本机模型页按 PLAN_BRAIN_PAGE 改版 | ⬜ | 方案+四轮草图已定稿（`docs/PLAN_BRAIN_PAGE.md`），未开工 |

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
| 界面 v8 · 流光 | 🔄 | 12-14 #458 v1.7.1 实机退回：[复盘与修复](postmortems/2026-12-14-flow-171.md) · [原型](../design/ui/mockups/v8/index.html) · [换边实拍](../design/ui/flow-v8-live/repair-dock.webp) · [冷启动首帧](../design/ui/flow-v8-live/cold-start-first-frames.webp)。实际启动器搭配分支代码，正常、慢加载和超时均已验证。待新包验收。 |
| 记忆 · 流光星脉 | 🔄 | 12-15 [01–05](../design/ui/TIDE_DESIGN.md)与[字纹](../design/ui/memory-imprint/README.md)均退回。记得体现在自然回应里，不在主画面铺陈内容。新试验[星脉](../design/ui/memory-pulse/README.md)沿用流光的入口和呼吸，星点彼此牵动，主动查找才读文字。未接正式页。 |
| 天色与共时天气 | 🔄 | 12-15 [离线联动样稿](../design/ui/shared-sky/README.md)已交付：[四时](../design/ui/shared-sky/periods.webp)、[同刻天气](../design/ui/shared-sky/weather.webp)。当前场景未完工，仅作临时对照；拆掉客厅后远山与星脉 40 组定帧抽检通过。[实况与授权边界](../design/ui/SKY_WEATHER.md)不变；未接天气服务和正式页。 |
| 雨中黄昏 · 静态分镜 | 🔄 | 12-16 [12 格整版](../design/ui/rain-story/sequence.webp)与[逐格稿](../design/ui/rain-story/index.html)已交付，源稿和单文件离线复测通过。[构图与连续性](../design/ui/rain-story/README.md)待体验；非最终场景，E 线视频及 UE 制作仍搁置。 |
| 雨中黄昏 · 主镜头方案 | 🔄 | 12-17 [离线审阅稿](../design/ui/rain-master/index.html)与[制作说明](../design/ui/rain-master/README.md)待评审。40 mm 同一底片取左右两幅，三种灯罩摆法可对照。第 01 格[出图参考](../design/ui/rain-still/README.md)与[本机验图页](../design/ui/rain-still/index.html)已备，离线复测通过。未做写实静帧、动画或正式接入。 |
| 流光 · 交互审查与跨软件样稿 | 🌱 | 12-17 [审查报告](../design/ui/flow-portable/AUDIT.md)、[折页样稿](../design/ui/flow-portable/flow-portable.html)、[接入说明](../design/ui/flow-portable/README.md)与[清单起步页](../design/ui/flow-portable/proof.html)。312 项断言通过，仅保留技术验证稿；先打磨远黛本体的视觉与动效，再提炼模板。正式流光只审查未修。 |

## D · 她自己进化（docs/EVOLVE.md + EVOLVE_ROADMAP.md）

| 节点 | 状态 | 证据 / 去向 |
|---|---|---|
| 进化缺口② 第 3 类信号 | ⏸ | 等信号质量验证（PLAN 内） |
| 退休/合并/防打架（方法泛滥） | 🌱 | 等 last_used 数据攒够 |
| 方法进 PI 作为程序性记忆 | 🌱 | EVOLVE_ROADMAP ⑥末尾那个问号；未裁决 |

## E · 形象与视频（KR 1 主人锁面 → appearance 档案 → LoRA）

| 节点 | 状态 | 证据 / 去向 |
|---|---|---|
| 雨中黄昏 · 第 7 格静帧工作流 | 🔄 | 12-16 [07-A/B/C](../design/yuandai/look/comfy/rain-07/README.md)静态检查不代表出图成功。07-A 实跑 20 步后全灰；[VAE 隔离对照](../design/yuandai/look/comfy/rain-07/vae-control.png)26 份解码未复现，含 BF16 原尺寸整图、FP32 显卡方图分块。未重跑采样，根因未定。 |
| 远黛角色素材生产（场景/视频前置） | 🔄 | 只盘点主人指定的 `lora_dataset/`、`kr1_reviewed/`。分类总表见[素材目录](../design/yuandai/look/ASSET_CATALOG_2026-12-28.md)、[逐图审查](../design/yuandai/look/ASSET_AUDIT_2026-12-28.md)、[生产登记](../design/yuandai/look/ASSET_PRODUCTION_REGISTER.md)；19 张已选脸、5 张已登记脸部角度参考、13 张来源/诊断输入（7a14 右向正侧待审批优先候选，d030 次选留档）、11 张修复生效图（新增 `head_left.png`、`b9023…png`）。3 张 `head_*` 为有效头部结构参考；两张左右 3/4 仅作角度参考，不定义身份、不入训；7a14 右向正侧候选待审批，d030 次选留档。现有 `00099` 暂作正面全身比例参考；3/4 全身生成图已撤下、不作候选。已清理 93 个重复副本文件。50 图矩阵停止；训练集未改。 |
| 4090 / 旧 Kolors LoRA | ⏸ | **不租新卡、不新训**是主人的明确裁定；历史上同时存在 “617 训完待下载” 和权重表 “未训练” 两种说法。工作区及本机未找到可验证的匹配 Kolors 权重或成功标记；当前状态记“待核”，不宣称旧训练已成功或未做。[模型清单](../design/yuandai/appearance/models/MANIFEST.md) |
| KR1 人脸选片与素材归档 | ⏸ | [本地选片册](../design/yuandai/look/kr1_index.html)；[资产总账](../design/yuandai/look/ASSET_MANIFEST_2026-12-26.md)；[现行清单](../design/yuandai/look/lora_dataset.md)；19 张后续候选已逐张审完；11 张修复版已登记；新增[正面人脸输入对照](../design/yuandai/look/KR1_FACE_CHECK_2026-12-27.png)与[逐图审查记录](../design/yuandai/look/ASSET_AUDIT_2026-12-28.md)，并记下 `00099` 使用的 face input 与身份主锚不是同一文件。基准仍为 `pick_kr_1_face`；按当前材料无需重做已有脸或替换锚点。 |

## F · 本机模型（docs/PLAN_BRAIN_PAGE.md）

| 节点 | 状态 | 证据 / 去向 |
|---|---|---|
| 本机模型页改版（方案定稿+四轮草图） | ✅ | 已实现并合入（#304–#312 系列：回答下面一行 tok/s、顶栏胶囊、小面板显卡内存分开、本地模型页重排、最近 7 天曲线、出事才提示、界面外观开关；12-06/07 PR 合并，v0.13.0+ 出包）；树上这一格之前误标“未开工”，12-09 纠正；复验项见 `docs/archive/REVIEW_QUEUE_2026-12.md` #304/#306/#308/#309/#311/#312 |

## G · 记忆（ALAXEE Personal Intelligence + 远黛侧）

| 节点 | 状态 | 证据 / 去向 |
|---|---|---|
| 第一阶段 · 长期记忆与交互可靠性 | 🔄 | 12-24 [三路二轮同版复验](../PROJECT_STATE.md#记忆二轮同版复验)：`2774f8f` + 21 份改动，原五类退回与追加的跨版本续办反例均通过本地隔离验证。旧格式边界不明时须重开；未合并，真实浏览器、成稿、PI 与跨端未验。[首轮退回](../PROJECT_STATE.md#本批同版验收结果)和 12-18 [候选隔离验证](architecture/STAGE1_MEMORY_ACCEPTANCE.md)仅供追溯。 |
| 记忆与 Agent 可靠性 | 🔄 | 12-14 单次召回、推测筛选、历史追溯、对话更正和明确转述/玩笑拦截已接入。正式程序隔离重启，复验换模型、更正、[恢复与撤回](decisions/0006-memory-restore.md)；真实模型遵循、跨端同步待验证。见 [PROJECT_STATE](../PROJECT_STATE.md)；[语境复测](research/MEMORY_AGENT_BASELINE.md) `e90ac58` 留作基线。 |
| 取出层评估 + 语义补题 | ⏸ | `47d99db`；补题需她机器验证，已排队 |

## H · 仓库与文档（本树所在线）

| 节点 | 状态 | 证据 / 去向 |
|---|---|---|
| 模块分工与同版交接 | 🔄 | 12-23 按[原模块分工](../PROJECT_STATE.md#模块分工与交接)复用现有窗口，三路本地起点 `2774f8f`；[本批职责与交接](../PROJECT_STATE.md#记忆并行开发与同版验收)。12-20 [三窗起点](../PROJECT_STATE.md#三窗同版起点)和[当时失败记录](../PROJECT_STATE.md#推送前验证)保留，不再作为当前基线。 |
| 第一阶段逐文件接入清单 | 🔄 | 12-18 [原接入基线](../PROJECT_STATE.md#第一阶段正式接入基线) `8e9c671` 和[候选差异](../PROJECT_STATE.md#第一阶段逐文件接入清单)仅供追溯；12-23 以 `2774f8f` 为起点，按行为和实际差异复核，不整批回填旧文件。 |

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
| C · 月与曦 · 标志及字标试稿 | 🪓 | 2026-12-17 退回：主人更喜欢原版视觉和动效，四时不改成同形换色与统一节拍。保留[退回记录](../design/ui/xi-mark/README.md)；复看可打开[离线对照稿](../design/ui/xi-mark/index.html)切到「试稿」，仅在主人明确重启后再议。 |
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
| D · 缺口②前两类信号（走弯路出题 + “你确定吗”式不满） | ✅ | #354 |
| D · 缺口③挑得准/看得见（last_used、多久没用上） | ✅ | #355 |
| D · 缺口④第一轮（按模型看成绩+推荐，只提醒不换）+ ④b（新模型先过旧题） | ✅ | #357 / #358 |
| D · auto_any：同题程序判分证明更好→自动换（通知+一键撤回） | ✅ | #362（12-08 他定） |
| D · 缺口⑥ 技能沙箱第 1 步 + 准入闸 2 层 + 多题归纳 | ✅ | #363/#364/#366/#367（12-08） |
| D · ⑥ ⑤：同题异参变体 + 评估题面按种子变异 | ✅ | `82610f5`（12-09）、`485e882` |
| E · KR 1 参考图（韩系妆锁）→ appearance 定版 | ✅ | `3e1b457` / `8a3fcbd`（12-09） |
| E · LoRA 训练素材封闭集 25 张（7 轮候选，他逐张挑）+ zip + 教学文档 | ✅ | `a8d0b02`→`58f341d`（#382–#399）；这只说明训练素材准备完成。旧 AutoDL 617 / Kolors 训练记录与权重清单冲突，权重无匹配验收证据；是否训练完成待核，见 [模型清单](../design/yuandai/appearance/models/MANIFEST.md) |
| E · ComfyUI 换脸工作流 + 扩图锚图（op/hb/全身候选） | ✅ | `0c61ee3` `e931c8c` `a881d0d` `536ce0b` `f3e1b2d`（12-09） |
| E · 远黛 v2 全身候选（丰满但写实十组） | ✅ | `536ce0b` |
| E · H3/FL2VA 本机视频生成 | ⏸（12-27 等人物素材就绪） | 12-26 只读核对过本机 ComfyUI 模板/保存工作流；主人 12-27 明确**现阶段不考虑视频流**，须先把完整人物素材包定稿并验收。没有下载、安装或运行视频采样；当前前置盘点详见 [SCENE_VIDEO_PLAN](SCENE_VIDEO_PLAN.md) |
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

# 远黛仓库地图（REPO_MAP）

> 2026-12-09 我（Arena 会话）从中间接手后第一次梳理的速读指南。给下一个接手的人（也给我自己）用，不是规格说明——要深入的部分按「相关文件」直奔代码。
> 全量细读没必要（~150 个 Python 模块 + 130+ 测试 + 大量设计文档）；这份地图负责：找到你要找的东西、知道这个仓库的规则和体力活不该走的路。
> 模块清单、职责、入口都直接从代码 docstring 摘出；拿不准的地方写「需查」，不乱猜。
> 2026-12-09 补：仓库已做过一轮清理（`git log --grep="清理 2026-12"`）和开发树 `docs/DEV_MAP.md`（进度主干 + 图例）；归档索引见 `docs/archive/README.md`。废案在树里标 🪓，不再留在根目录。

---

## 1. 30 秒总览

**这是什么：** 远黛（Yuandai AI）——一个 Windows 本地优先的个人 AI 智能体框架。她不是一个库，是一个长期运行的桌面产品：大脑、记忆、进化、自修复、语音、屏幕小世界、赚钱路子探索、和一个私有云端记忆/账本服务。

**仓库构成（两个项目放一个仓库，见 `AGENTS.md`）：**

| 位置 | 是谁 | 语言/栈 |
|---|---|---|
| `yuandai/`、`tests/`、`docs/`、`launch.py`、根目录配置 | 远黛 Agent 本体 | Python 3.10+（开发机 3.12），FastAPI + WebSocket，前端纯静态 `yuandai/webui/` |
| `memory/` | ALAXEE Personal Intelligence（独立项目迁入） | Node.js 22，Supabase（Postgres）云端；**只通过 API/迁移文件交互，远黛不直接读 PI 的库** |
| `skills/`、`stock/`、`world/`、`money/` | 技能包 / 炒股实验 / 屏幕小世界配置 / 投资路线 | 数据与脚本 |
| `design/` | 视觉体系（形象、LoRA 数据集、UI 图、社媒资产） | YAML/Markdown + 图片（**模型权重、大 zip、LoRA 权重不入库**） |

硬件背景：主力开发/运行机是 AMD RX 9060 XT（Vulkan 后端为主），NVIDIA 的路径也有；Kolors LoRA 训练在 AutoDL 按小时租云端 GPU。

---

## 2. 顶层目录速查

```
AGENTS.md                全仓协作规则（合并授权、三家协作、提交范围、秘密红线）——所有 AI 代理开工先读
PROJECT_STATE.md         项目日记（最新的在最上面）；长条目持续移到 docs/archive/
README.md                给人看的产品介绍（含少量技术栈说明 / 截图入口）
config.yaml              非敏感配置模板（provider 预设；真 API Key 在本机 .env，不入库）
launch.py                启动器（开发/用户都用它起：python launch.py 或打包后的入口）
engine_bench.example.yaml  引擎×模型搭配实测的样例（2026-12-09 新加；跑法见文件头）
tests/                   pytest 套件（137 个文件；test_architecture.py 守 server.py 不再变长）
evals/                   每日任务集 + 记忆考试 + 浏览器任务（yaml；评估 ≠ 判分 AI 评自己）
evals/ → yuandai/evals.py 用固定日常任务测远黛，报告存 data/evals/
skills/                  Agent Skills（开放格式，agentskills.io）；装技能用 yuandai/skills_install.py
docs/                    全部文档（索引见 §7）；archive/ 是过时归档
packaging/               出包流程（版本号规则 `packaging/version.py`）、桌面版 scaffold
memory/                  PI（Node.js 22）——见 §4
chats/ · data/           （运行期生成，不入库）对话与数据
```

---

## 3. 远黛 Python（`yuandai/`）— 按领域

每个模块的「名词」直接对应自家 docstring 首句（可全文搜索 `"""` 首行核对）。谁调用它、谁不该动它，读对应 `docs/` 方案文件。

### 3.1 核心运行时（动这里前先想想）

| 文件 | 干什么 |
|---|---|
| `server.py` | 本机 HTTP/WebSocket 服务，网页界面 `/` 。5900 行——`tests/test_architecture.py` 只许它变短不许变长（模块承载不动，逻辑向外搬进 `api/*`、`model_trial.py` 等） |
| `agent.py` | Agent 核心循环（理解 → 规划 → 行动 → 观察 → 验证/重规划）；挂工具、后训练、自省回路都在这 |
| `cli.py` / `__main__.py` | `python -m yuandai` 入口 |
| `core/` | 核心阶段（exams / stages / check） |
| `tools.py` / `toolbox.py` | 工具集定义 / 工具瘦身（按场景选、分组管理） |
| `routing.py` / `router/` | 任务→模型路由；组索引 rank/pick/order/resume/guard；日常/复杂/后台三栏 |
| `models.py` / `providers.py` | OpenAI 兼容模型适配层 / 厂商预设（内置 + 用户自定义） |
| `context.py` / `conversation.py` | 长任务上下文 / 会话上下文（近期原文 + 远期压成笔记） |
| `planning.py` | 计划与自我提醒（P2 认知层） |
| `jobs.py` | 后台任务（装依赖、编译、跑测试都挪到后台） |
| `paths.py` | 远黛自己的数据目录定义（2026-12-08 起收拢，别在别处再硬编码 `~/.yuandai` 之类路径） |
| `config.py` | 配置加载 |
| `checkup.py` | 运行账本 + 每日体检；**开工第一件事跑 `docs/cloud_checks.sql` 第 0 条**（12-05 起） |
| `diagnostics.py` | 程序自己出的错自动记账进云端 |

### 3.2 本机大脑与引擎（你最常打交道的领域；引擎 × 模型搭配是 12-09 新方向）

| 文件 | 干什么 |
|---|---|
| `local_brain.py` | 本机模型大脑：自己下载/启动 llama-server、量化评估、快筛/实测打分选引擎（`_proven_engine`、`_screen_engine`）、实时 tok/s、槽位存档不重读（6275 行，不必全读，`rank_models`、`is_alt`、`engine_knows`、`_note_live` 是热入口） |
| `magnitude_engine.py` | 第三种引擎 Magnitude（放不下显存+内存的大 MoE，GPU/RAM/SSD 分层加载 Flash-Next 等；Windows AMD 需 ≥0.3.20） |
| `strata_engine.py` | 第二种引擎 Strata（非官方 llama.cpp 的路子；装、签名、闪退逐级退回） |
| `engine_bench.py` | **12-09 新加**：引擎 × 模型配对实测——`python -m yuandai.engine_bench --file combos.yaml`，同提示同参数 N 轮取均值，出 tok/s + 首字延迟表。给「远黛不能自己选最优引擎」的补救；combos 见 `engine_bench.example.yaml` |
| `brain_exam.py` | 本机模型能力考试（18 道程序判分小题；分数误差 MARGIN=0.1；低于 0.06 不算成绩） |
| `brain_slot.py` | 本机聊天存档（CACHED：同存档多次复用，不再全量重读） |
| `brain_doctor.py` | 本机大脑出规则解决不了的问题时她自己修 |
| `model_trial.py` | 新模型试用 → 同题 A/B → 严格多对才自动换（④b auto_any），一键撤回 |
| `browser_exam.py` / `exam_auto.py` | 浏览器真用考试 / 记忆考试自动考 |
| `local_stt.py` / `local_tts.py` / `voice_pipeline.py` | 本机语音识别（SenseVoice + sherpa-onnx）/ 本机朗读（llama.cpp TTS，可换服务器）/ Pipecat 实时语音 |

### 3.3 记忆与学习

| 文件 | 干什么 |
|---|---|
| `memory.py` / `memory_core.py` | 结构化事实记忆 + 对话日志 |
| `memory_keeper.py` | 会话结束自动整理长期记忆 |
| `memory_exam.py` | 记忆考试（给她一段历史，看用没用上） |
| `meaning.py` | 按意思找记忆（embedding） |
| `memory_cues.py` / `moments.py` | 「什么时候该想起来」提示 / 做着做着该想起的记忆 |
| `recall.py` | 翻原文（防「明明存了却读不到」） |
| `memory_tools.py` | 对话里可用的记忆工具（记住/纠正） |
| `evolve.py` | 进化地基：真实成绩 + 自测题 |
| `detours.py` | 走过的弯路 |
| `honesty.py` / `humanlike.py` | 「AI 腔」检测 / 程序可判的违和说法（谎称做过、引用他没说过的话……） |
| `improve.py` | 自我改进（固定任务集对比改前改后 → 他批准才生效） |
| `skill_evals.py` / `skill_fixes.py` | 技能有没有用 / 收掉有问题的 |

### 3.4 表达与形象

| 文件 | 干什么 |
|---|---|
| `painter.py` | 她会画画（#107）：硅基流动 Kolors 免费云端 + 魔搭 Qwen-Image 兜底；**和本仓库里 `design/yuandai/look/` 的 Kolors LoRA 训练是两件事**——训练出 LoRA 之后，照片级一致性的「生成她」还要靠 LoRA，画图这条云端路不产她自己 |
| `voice.py` / `voice_clone.py` / `voice_ready.py` | 语音设置 / CosyVoice2 克隆音色 / 免加载启动 |
| `hearing.py` | 电话里先「听懂」一遍 |
| `face.py` / `expressive.py` / `gestures.py` / `mood.py` | UE 面捕 Live Link / 发表情包发语音条 / 动作 / 心情 |
| `world.py` / `ue_body.py` / `home_nav.py` / `edge_bar.py` | 屏幕小世界 / UE 项目安装 / 户型图导航 / Edge 调试提示条 |
| `desktop.py` / `native_window.py` / `window_frame.py` / `hotkey.py` / `desk_icon.py` | 桌面版窗口 / 无边框窗 / Ctrl+Alt+Space 叫她接电话 / 桌面图标 |

### 3.5 朋友与项目

| 文件 | 干什么 |
|---|---|
| `life.py` / `selfhood.py` / `address.py` | 主动生活 / 她是谁 / 叫他什么 |
| `share.py` | 主动找他说话 |
| `reminders.py` / `later.py` | 答应的事，到点真的会说 |
| `ventures.py` / `flips.py` | 她自己的项目/倒卖账本（赚钱线：`docs/PLAN_2026-12.md`） |
| `outing.py` / `research.py` / `page_digest.py` / `site_notes.py` | 自己上网 / 派出去查 / 操作网页本事 / 站点经验 |
| `logins.py` | 她存的网站账号密码本（`pi.logins`，云端） |

---

## 4. `memory/` — ALAXEE Personal Intelligence（PI）

独立 Node.js 22 项目。**规则（`AGENTS.md`，比整个 §3 更严格）：**

- 远黛和 PI **只共享信息、不合并职责**；远黛不得绕过 PI 的接口直接读写 PI 的数据库/索引/文件。
- 边界契约唯一副本：`docs/architecture/YUANDAI_PI_INTEGRATION_CONTRACT.md`，按它自己的变更流程改。
- PI 数据库角色/Schema 语义：`pi` schema（Supabase 项目 `tctpvythljtfetyeyelc`）。迁移在 `memory/supabase/migrations/`；先在本地 Postgres 测过再上云端。
- 远黛云端记忆/账本读写走 `pi_cloud.py` + `docs/cloud_checks.sql`；**"没看到体检0条出问题"才算心安**。

PI 迁入后原仓库根目录就是 `memory/`（`memory/AGENTS.md`、`memory/CLAUDE.md` 也是规则文件）。

---

## 5. 配置 / 密钥 / 生成的文件（不入库）

| 位置 | 内容 |
|---|---|
| `.env`（本机） | API Key（DeepSeek / 硅基流动 / 魔搭 / 云端 Supabase 服务角色……）。**任何文件、任何文档、任何提交，都不能出现 Key**；`docs/cloud_checks.sql` 里查询用的变量也不能填真实值。 |
| `config.yaml`（入库，安全） | 路由/Provider 预设（`deepseek-flash` 日常；ollama/lm studio/llama.cpp b13030/vllm/openrouter 写法都带注释） |
| `~/...` 远黛数据目录 | `yuandai/paths.py` 定义了远黛自己的东西放哪（现在的 Windows 机器上是 `%USERPROFILE%\.yuandai\…`；设置、记忆、聊天、`data/media/` 图、登录缓存、`keepsafe.py` 的第二份备份） |
| `data/evals/` | 每次能力评估的报告 |
| `design/` | 视觉体系（形象/prompts/LoRA 数据集/UI 截图）；**LoRA 训练权重、Kolors 大模型权重不入库**（见 `design/yuandai/look/`） |

---

## 6. 远黛的日常工作流（操作者 #000 必知）

1. **开工体检**：`docs/cloud_checks.sql` 第 0 条（`checkup.py`）+ `docs/REVIEW_QUEUE.md` 待复验（三方协作：先合后验；RED=先查）——这是 AGENTS.md 的硬性开工顺序。
2. **三方分工**：Arena（竞技场会话）/ 豆包 / Cline 三个互不依赖的 AI 编码会话并行；她们只在文档/PR/锁定的 `docs/REVIEW_QUEUE.md` 协同，**不直接推别人分支**。
3. **分支纪律**：功能/修复都走 `arena/…`（或各自会话）分支 + PR；Arena 会话绑定固定分支就不切分支、不换名；不要直接 push main（紧急 exception=用户明确授权）。
4. **测试**：`.venv\Scripts\python -m pytest tests/`；`test_architecture.py` 守 `server.py` 只能越来越短；PR 快测关卡在 ubuntu；全量测试在打包发版那一步（公共仓库 `alaxeecc/yuandai-releases`，公开仓库免费分钟）。
5. **发版**：merge 进 main → 触发 release → 出包 → 用户机器上的远黛闲置十分钟后自动装上（“检查更新”也不用他操心）。版本号规则看 `packaging/version.py`；`packaging/VERSION` 已启用；仓库内 `packaging/installer/` 有安装包 scaffold。
6. **验收口径**：只认「红字」(完整报错段)、`TRAIN_DONE`、tag/release 真实产物；"看起来跑完了"不算。
7. **成对保险**：`data/` 只写不删（除非他明说垃圾）；记忆系统只能否定/纠正不能删；`.env` 永不提交。
8. **本会话期间（2026-12-09）特有**：实例 617 跑 Kolors DreamBooth-LoRA 训练；文件下载本次判定走 IDM（或浏览器直连），不用 `curl -C -`（会因 LFS 指针烧文件头）；训练完→关机→下载 safetensors→挂/不挂各验收 4 张。

---

## 7. 文档索引（哪份管什么，先读哪几份）

**先读（任何会话开工）：** `AGENTS.md` → `README.md` → `PROJECT_STATE.md` 最新几条 → `docs/REVIEW_QUEUE.md` → `docs/cloud_checks.sql` 第 0 条

**架构与边界：** `docs/ARCHITECTURE_OVERVIEW.md`（分层：交互/运行时/认知/记忆/工具/验证）→ `docs/architecture/CORE_COGNITIVE_ARCHITECTURE.md`（深）→ `docs/architecture/AGENT_HARNESS_AND_EVOLUTION.md` → `docs/architecture/YUANDAI_PI_INTEGRATION_CONTRACT.md`（远黛↔PI 契约）

**方向盘（谁在排队干什么）：** `docs/PLAN_AGENT_CORE.md`（顶级 agent 主线）→ `docs/PLAN_YUANDAI_SELF.md`（她本身）→ `docs/PLAN_2026-12.md`（赚钱线）→ `docs/PLAN_BRAIN_PAGE.md`（本机模型页）→ `docs/TOP_AGENT.md`（主人定顶级 agent 规矩）→ `docs/CAPABILITY_TOP.md`（对标）→ `docs/EVOLVE_ROADMAP.md`

**领域专项：** `docs/DRAWING.md`（画图 #107）→ `docs/MEMORY.md`（记忆）→ `docs/EVOLVE.md` → `docs/MODELS.md`（模型线）→ `docs/DESKTOP.md` → `docs/VOICE.md` → `docs/CAMERA.md` → `docs/UE5.md` → `./docs/architecture/`… 按需读不要通读

**过程与裁决：** `docs/decisions/*.md`（规矩变更的五段理由）→ `docs/postmortems/*.md`（事故复盘、防再发）→ `docs/REVIEW_QUEUE.md`（待验单）→ 流程/根因类 `./postmortems/`

**永续记账：** `PROJECT_STATE.md`（日记本，顶新底旧）→ `docs/archive/PROJECT_STATE_2026-11.md` / `PROJECT_STATE_2026-12-early.md` → `memory/PROJECT_STATE.md`（PI 的）

**归档类：** `docs/archive/`（索引见 `docs/archive/README.md`）、`docs/decisions/0001..`；旧计划 `PLAN_*.md` 过期即移 `archive/`；项目进度主干看 `docs/DEV_MAP.md`。

---

## 8. 组件 → 文件快速反查（他问什么→给哪份）

| 他说的是 | 先看这个 |
|---|---|
| 「她怎么挑模型/引擎」 | `yuandai/routing.py`、`yuandai/router/`、`yuandai/local_brain.py`（`_proven_engine`/`_screen_engine`）、`docs/PLAN_BRAIN_PAGE.md`、`docs/EVOLVE_ROADMAP.md` |
| 「引擎×模型搭配快慢」 | `yuandai/engine_bench.py`（12-09）、`engine_bench.example.yaml`、`docs/PLAN_BRAIN_PAGE.md` |
| 「画画」 | `yuandai/painter.py`、`docs/DRAWING.md` + `./tests/test_painter.py` |
| 「画她本人（LoRA）」 | `design/yuandai/look/lora_training.md`、`train_yuandai_lora.sh`、`lora_dataset/`、实例 `617机`、12-09 训练命令（见 `PROJECT_STATE.md` 最新条目） |
| 「记忆/忘了我她记得吗」 | `yuandai/memory*.py`、`docs/MEMORY.md` |
| 「自动进化/换模型」 | `yuandai/evolve.py`、`yuandai/model_trial.py`、`docs/EVOLVE_ROADMAP.md` |
| 「她会不会胡说/做完没做真没做」 | `yuandai/verify.py`、`honesty.py`、`docs/TOP_AGENT.md`（四层裁定） |
| 「拨号语音/语音管线」 | `yuandai/voice_pipeline.py`、`local_tts.py`、`voice_clone.py`、`docs/VOICE.md` |
| 「她自己上网」 | `yuandai/outing.py`、`page_digest.py` |
| 「跑不起来/本机模型挂了」 | `docs/PLAN_BRAIN_PAGE.md`（七~八节）、`yuandai/brain_doctor.py`、`docs/cloud_checks.sql` 第 0 条 |
| 「UE 建模/动作」 | `yuandai/ue_body.py`、`docs/UE5.md`（UE 项目本身在库外的独立工程） |
| 「赚钱路子/模拟单」 | `docs/PLAN_2026-12.md`、`yuandai/ventures.py`、`flips.py` |
| 「版本/更新」 | `yuandai/updates.py`、`packaging/` |

---

## 9. 这个地图没覆盖的（刻意留给现场）

- `yuandai/server.py` 与 `yuandai/local_brain.py` 内部逻辑（各 5900/6300 行；读它们只为你改的那段功能）；
- `memory/` 完整结构（它自己的 `memory/README.md`、`memory/docs/`、`memory/supabase/migrations/` 是权威）；
- UE5 那边的资产/工程本体（仓库内仅包装/脚本/JSON，不是 UE 工程仓库）；
- `design/yuandai/look/` 素材挑选过程的裁剪争议（几轮讨论后的 25 张终版见 lora_dataset/）。

有新功能落到远黛里，按现有规律放：模块放 `yuandai/`、API 路由放 `yuandai/api/`（或 `model_trial.py` 类新模块，server.py 不变长）、测试放 `tests/`、产品文档加 `docs/<TOPIC>.md`、状态更新 `PROJECT_STATE.md` 顶部、待验单更新 `docs/REVIEW_QUEUE.md`。

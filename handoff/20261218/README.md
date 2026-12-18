# 远黛交接站 · 2026-12-18

这是独立交接分支 `handoff/20261218`，不是可发布的集成版。**不要整分支合入 main，也不要把任一来源目录整树覆盖到正式代码。** [分支台账](BRANCHES.md)核对了交接前全部 28 个远程头。机器可读的原始引用见 [refs.json](refs.json)，各来源基线和文件校验值见 [index.json](index.json)。

## 从哪里继续

| 目标 | 来源 | 用法 |
|---|---|---|
| 正式版本 | `main` · `8e9c67161a9931574df1e2205daf0903ac5f1ffb` | 保持不动。第一阶段从该固定提交开独立 `integration/stage1-memory`，不是从交接分支开。 |
| 先了解决策 | `coordination` · 4 份 | 先看 PROJECT_STATE.md 顶部第 1 组通话交接、47 个路径接入清单和 14 模块分工；再看 docs/architecture/STAGE1_MEMORY_ACCEPTANCE.md。 |
| 核心功能 | `core` · 96 份 | 记忆、语义、设置、权限、研究和测试。同名旧文件不压掉主线模型标签、用量统计与上下文。研究原型不等于上线功能。 |
| UI 与交互 | `ui-voice` · 3 份；`ui-lab` · 120 份 | 挂断保护和正式交互单独看。设计样片另存，保留原版四时动标，月与曦不采用。 |
| 三个专项 | `bench`、`stop`、`reopen` | 测速、停止、重开验证分别保留。stop 的 jobs.py 是早期版，以联合候选的停止重试保护为准。 |
| 联合候选 | `stage1-candidate` · 28 份；`stage1-tools` · 4 份 | 相对 8e9c671 的选定文件及原工具。组装工具依赖旧工作区布局，勿在现有目录盲跑。旧的 255 项仅为隔离记录。 |
| 最新通话修复 | `voice-before`、`voice-after`、`voice-proof` | 与 28 份候选不等价。初拼 182 路径，试修后 183；以 --voice-tree 从基线补齐。原记录 80 项 Python、19 项 Node，不代表真实设备或正式接入。 |
| 角色定版素材 | `kr1-approved` · 13 份 | 本地 6d4d351 对 5a7c5a7 的变化，含换入 6 张修复图的 17 对训练包。approved 仅指该次换图，绝不代表肖像定版、许可或训练授权。64–66 不入训。 |
| 历史与设计试验 | `comfy-uso`、`comfy-wip`、`rain-workflow`、`legacy-css` | d0a39ca 相对 70cabcb 的 17 份工作流、独立辅助脚本、雨景试验与旧 CSS；不是当前生产任务。 |

## 校验与取用

使用完整 Git 检出，进入仓库根目录，使用 Python 3.10+。先检查全部 SHA-256；给出分组及一个**尚不存在、在仓库外**的目录才会导出。除语音整树外，导出的是来源文件，不是完整独立项目。归档加 .source 后缀并保留原字节，避免旧测试、旧指令和业务代码自动加载。工具不运行归档程序，也不改 Git 状态。

```
python -B handoff/20261218/extract.py
python -B handoff/20261218/extract.py coordination ../yd-coordination
python -B handoff/20261218/extract.py core ../yd-core-review
python -B handoff/20261218/extract.py voice-before ../yd-voice-before --voice-tree
python -B handoff/20261218/extract.py voice-after ../yd-voice-after --voice-tree
python -B handoff/20261218/extract.py voice-proof ../yd-voice-proof
```

- **补丁只对全新导出的初拼目录生效。** 另存一份后在其根目录运行 `git -c core.autocrlf=false apply ../yd-voice-proof/handoff.patch`；不要对实际项目或修复后副本执行。结果应与 voice-after 一致，整树 SHA-256 为 `cd6cc8329559ac1bb2bfc742d8b347ccdbe094c5ecd5d26d187bda3d18444589`。旧清单中 inputs.json 的绝对路径只在本地保管，云端用 inputs.relative.json 和 26 个哈希复核。
- 需要历史上下文时：core 以 5a7c5a7 加 kr1-approved 对照，comfy-wip 以 70cabcb 加 comfy-uso 对照。各本地提交只作为取样标识，不依赖它们的 Git 对象已在云端。旧 UI 头 a332d4e 与 98073f4 同树，3063031 与 8e9c671 同树。
- 两个开发目录的 PROJECT_STATE 与开发树各自保留；只比对新增记录。叠加过时 HTML 或照搬 AGENTS 会使现有规则和进度倒退。
- 266 条有效变化中 240 份进入归档，19 个删除意图仅留本地，另保留 5 张未分类训练输入、1 张控制图、1 个机器路径脚本在本地。个人配置、生产数据、缓存、原始照片目录和绝对路径清单不在迁移范围。原有远端历史不在本次改写范围内。

## 本次核验范围

2026-12-18，在 8e9c671 + 交接资料的隔离副本运行 scripts/verify.py --ui：2234 通过、66 跳过、32 警告，界面流程 88/88，四档交互无异常。界面审计 0 错误、1 提醒：桌面「设置 → 能力 → 已安装」的「上一页」文字对比度 4.4，目标 4.5。未改正式 UI。此验证不运行 .source 中的候选程序；修复后通话树的 183 个文件通过补丁重放逐项核对。

## 下一步

通话交接 → 连续更正/撤回与重开 → 停止凭证和续办。只将相应差异逐段带进集成工作区，保留主线行为与较完整的核心测试，先做隔离检查，再在目标版走实际入口、集成验证、真机验收。云端保存源文件不是这些能力已接入的证明。备份、工作、集成、发布分开，未经验收不发版。

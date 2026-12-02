# 远黛 Agent 项目审查记录与待审查事项

> **用途：** 本文是交给后续工作 Agent 的审查输入。请先逐项核实问题、分析根因、比较解决方案并给出实施计划；**本文件本身不构成修改代码、配置、数据库或生产环境的授权**。
>
> **审查性质：** 只读审查。没有修改业务代码、数据库、Auth、RLS、密钥、运行数据或发布版本；没有执行完整 pytest / E2E 测试，也没有在 Windows 真机上重新安装验证。
>
> **审查日期：** 2026-12-02  
> **仓库：** alaxeecc/Alaxee-YuanDai  
> **本次固定审查基线：** main = a3e218cbe7049d9599a8a6615e9999120cd7ae51  
> **最新基线提交：** PR #189，语音失败诊断上报（2026-12-02 15:08:27 UTC）  
> **注意：** 初次审查时观察到的 main 为 709323684b47645201b5da1f3dc0420362fabe02。随后 main 又合并 PR #188、#189，共前进 4 个提交。本文件已按更新后的 a3e218c 基线补充核对；不要把较早 SHA 当作当前 HEAD。

---

## 1. 总结

远黛已经具备较完整的 Agent Runtime、工具与浏览器执行、Skills / MCP、多模型管理、本地与云端记忆、任务历史、程序诊断、自我修复提案、Windows 桌面启动器和独立安装包。

当前主要矛盾不是“缺少更多功能”，而是：

1. **商业结果尚未被证明：** 已有赚钱项目和大量执行事件，但云端证据不足以独立核验真实到账、项目投入、模型费用和净利润。
2. **赚钱路线配置可能与已经做出的淘汰决定冲突：** 已标注不应继续的路线仍然留在自动种子配置里，加载函数没有看到启用状态过滤。
3. **模型供应商不稳定：** 近 14 天的云端事件中有较多任务失败和超时；赚钱任务也出现大量模型切换事件。
4. **项目状态数据可信度不足：** PROJECT_STATE、README、PI 子目录状态文档和自我修复审查记录没有完全跟上真实代码与云端记录。
5. **正式安装包的交付验证不完整：** 已有 Release 和成功构建，但完整测试、Windows 真机安装/更新/卸载路径尚未形成可复核的发布验收。
6. **安全顾问有配置警告：** 当前证据没有证明存在跨用户数据泄露，但 Auth 密码保护设置和 SECURITY DEFINER 函数仍应由熟悉 Supabase 的 Agent 复核。
7. **部分可靠性边界需要加强：** 自动更新待办状态的失败恢复、依赖可复现性、main 分支保护和历史 Draft PR 管理都有待评估。

本次审查没有确认已发生的数据泄露、已丢失用户数据或已经产生真实收入。所有“未能核实”都不能直接表述成“肯定没有”。

## 2. 基线、近期提交与审查范围

### 2.1 当前 main

- 当前 SHA：a3e218cbe7049d9599a8a6615e9999120cd7ae51
- 最新提交：合并 PR #189
- [当前 main 提交](https://github.com/alaxeecc/Alaxee-YuanDai/commit/a3e218cbe7049d9599a8a6615e9999120cd7ae51)

在最初审查之后，main 又合并：

- [PR #188](https://github.com/alaxeecc/Alaxee-YuanDai/pull/188)：增加独立的 远黛.exe 启动器、启动画面、中文安装向导和新的安装目录布局。
- [PR #189](https://github.com/alaxeecc/Alaxee-YuanDai/pull/189)：增加语音通话、Pipecat、本机朗读/大脑、WebRTC 连接失败的诊断上报。

这两项已经进入当前 main，但 PROJECT_STATE 仍明确写着新启动器和语音根因尚未在 Windows 真机上完整验证。PR 已合并不等于所有真实环境验收完成。

### 2.2 本次审查使用的证据

- GitHub 当前 main、PR、提交历史、相关源文件与发布仓库。
- 根目录 AGENTS.md、PROJECT_STATE.md、README.md、docs/PLAN_2026-12.md、docs/cloud_checks.sql。
- 赚钱路线 money/routes.yaml、yuandai/ventures.py、任务同步 yuandai/pi_cloud.py。
- 安装与更新：launch.py、yuandai/paths.py、yuandai/updates.py、packaging/windows/。
- Supabase 项目只读状态、表行数、安全顾问结果、任务事件和自我修复事件。
- 没有读取或导出真实记忆正文、用户密码、API Key、Token、Cookie 或私有凭据。

### 2.3 证据等级

- **已确认：** 直接由当前源码、配置或远端状态支持。
- **风险 / 待验证：** 有明确迹象，但还需要运行时数据、目标设备或边界测试确认。
- **不能据此下结论：** 当前证据不足，后续 Agent 不得把推测写成事实。

---

## 3. P0：赚钱路线配置可能继续启动已被淘汰的项目

**涉及文件：**

- money/routes.yaml
- yuandai/ventures.py：load_routes()、seed_routes()
- docs/PLAN_2026-12.md

### 已确认的代码行为

1. money/routes.yaml 中的 r3（夸克网盘拉新 / 任推邦）和 r4（云译客翻译）仍然保留在 routes 列表中。
2. 文件开头的注释已经写明：
   - r4 云译客能力测试通道暂时下线，测试无法继续；
   - r3 任推邦流程在手机 App 内，还涉及刷脸，不符合网页操作条件。
3. 这两条路线没有明确的 enabled / disabled 字段。
4. yuandai/ventures.py 的 load_routes() 只检查 id、title、goal 是否有效，没有按 enabled、淘汰状态或注释过滤。
5. seed_routes() 对 load_routes() 返回的所有未记录 ID 创建项目；是否已经创建只由本地 seeded.json 去重。
6. 因此，**只要 r3 / r4 尚未写入 seeded.json，它们仍可能被自动创建；注释本身不会阻止执行。** 这项行为由当前代码结构直接支持，但实际用户设备中的 seeded.json 本次没有读取，故不能断言用户设备已经重新创建了它们。

### 为什么重要

- 远黛可能继续投入模型调用和浏览器时间在已知不满足条件的路线。
- 路线注释、开发者决策和运行时自动化之间没有明确、机器可执行的状态契约。
- 项目排名也会受这些路线影响：r4 priority=1，可能排在模板、Adobe、Fiverr 等路线之前。

### 当前路线顺序需要复核

routes.yaml 中当前可见的优先级：

| 路线 ID | 路线 | priority | 当前疑点 |
|---|---|---:|---|
| r6-apify-actors | Apify 爬虫工具 | 0.5 | 当前主推 |
| r4-translation-transpace | 云译客翻译 | 1 | 注释称测试通道下线，但仍有效 |
| r1-office-templates | 千图网办公模板 | 2 | 当前候选 |
| r2-adobe-stock | Adobe Stock | 4 | 长周期路线 |
| r5-fiverr-gigs | Fiverr 接单 | 4.5 | 新号获客难 |
| r7-cs2-spread | CS2 饰品价差 | 4.8 | 先模拟交易 |
| r3-quark-referral | 夸克 / 任推邦 | 5 | 注释称必须手机操作 |

文档注释给出的当前顺序是 Apify > 千图网 > Adobe > Fiverr > CS2 > 夸克；r4 云译客应停止或待平台恢复后重新评估。当前 priority 数值与注释并不完全一致。

### 请后续 Agent 只做分析并回答

1. 当前设备已创建的路线有哪些？本地 seeded.json、ventures.json 与云端 source=venture:* 任务如何对应？
2. r3、r4 是否已经被创建、启动、排队或停止？是否还有正在运行的任务？
3. 应该采用明确的 enabled / disabled / paused / retired 状态，还是将已淘汰路线从自动种子列表移出？两种做法的兼容性和迁移风险是什么？
4. 修改路线状态后，如何防止旧路线被重启、重复创建或被历史 ID 误识别？
5. 如何让 PROJECT_STATE、PLAN、routes.yaml 和运行时项目状态使用同一事实源？

**不要在本次审查任务中改 routes.yaml、seeded.json 或任何项目状态。**

---

## 4. P0：收入和成本账本尚未形成云端可审计闭环

**涉及文件：**

- yuandai/ventures.py
- yuandai/flips.py
- yuandai/pi_cloud.py
- docs/PLAN_2026-12.md
- money/routes.yaml

### 已确认

1. 赚钱项目的账本由 Ventures 管理，收入和支出保存在本地项目数据中。
2. venture_money 工具把真实收入定义为已到账收入；收入记录必须提供订单号、平台记录或截图文件名等证据。
3. totals() 汇总项目账本的收入、支出和模型费用。
4. 月模型费用从用量账本读取；当前代码还定义了单项目月预算、全项目月预算和最多同时执行项目数。
5. pi_cloud.py 的 TaskShipper 会同步任务元数据和任务过程事件，包括 source=venture:<本地项目编号>；没有看到它同时同步 ventures.json、项目 ledger、seeded.json 或完整 flips 账本。
6. 云端任务来源标识如 venture:v4 / venture:v9 是运行中的项目实例编号，不能直接等同于 routes.yaml 中的 r1、r6 等路线 ID。
7. 本次对云端事件按 venture_money 工具完成事件进行查询，没有找到匹配的收入/支出记录；但本地账本不在这次云端查询范围内，因此不能据此断言本地从未记过收入。

### 云端实际观测

只读查询得到：

- pi.owners：1 行。
- pi.memories：486 行。
- pi.memory_events：747 行。
- pi.tasks：359 行。
- pi.task_events：17,442 行。

近 14 天任务事件汇总：

| 事件 | 次数 |
|---|---:|
| task.started | 356 |
| task.completed | 297 |
| task.failed | 40 |
| task.timed_out | 4 |
| tool.finished | 5,287 |

这些是事件次数，不应简单相加后当成互斥的任务终态；一部分任务可能仍在运行或处于其他状态。

赚钱项目的任务事件中可以看到大量模型、浏览器、文件和工具调用。这证明它确实在进行操作，但不等于已经获得收入。

### 风险

- 本地账本是业务经营结果的重要事实源，却没有在云端形成对应的完整备份或审计投影。
- 更换电脑、重装、数据目录损坏或多设备运行时，可能无法只凭云端任务历史还原每个项目的账本、路线关系和模拟交易状态。
- 后续无法仅靠云端判断项目的真实收入、真实支出、模型费、用户投入时间和净利润。
- 收入证据目前以文本字段保存，证据文件本身是否存在、是否可长期读取、是否与订单记录对应，也需要审查。
- 不能用模型调用次数、task.completed 或项目日志次数替代收入指标。

### 请后续 Agent 评估

1. 哪些数据必须留在本地权威存储，哪些应同步到 PI 云端？需要怎样的版本、来源和幂等语义？
2. 如何同步账本而不让本地与云端出现双写冲突或重复记账？
3. 如何关联 route_id、venture_id、task_id、订单和收入证据？
4. 如何计算每项目净收益：现金收入 - 现金支出 - 模型费用，以及单位用户时间的收益？
5. 如何保护收入证据中的个人信息、订单号、支付账户等内容？
6. 当云端断网、本地重装或多设备写入时，如何对账和恢复？
7. 当前赚钱面板是否展示了与账本一致的数字，模型费用是否有重复计算或遗漏？

不要在本次任务中新增数据库表、RPC、迁移、文件同步或修改生产数据。

---

## 5. P1：模型服务失败、限流和上下文控制仍影响任务完成率

**涉及模块：**

- yuandai/agent.py、模型适配和模型路由相关模块
- yuandai/context.py
- yuandai/tasks.py
- yuandai/ventures.py
- 模型设置与供应商配置

### 已确认的云端现象

- 近 14 天出现 40 条 task.failed 和 4 条 task.timed_out 事件。
- 赚钱任务事件中观察到 111 条 model.fallback 事件；这表示发生了模型回退，不等于 111 次独立故障。
- 有任务出现 429 / 服务过载类错误，错误内容包含 cache-only admission rejected / cache_only_cold。
- 自我修复也有一次因模型接口 429 而失败：该任务只读取了 2 次文件，没有改代码。
- 历史诊断中出现过请求上下文长度超过供应商/模型限制的问题，导致请求失败或被迫回退。

### 风险

- 任务可能在供应商限流、冷缓存或容量不足时反复重试，浪费时间和模型预算。
- 模型 fallback 可能改变模型能力、工具调用格式或回答质量，但是否有足够的能力校验和任务续接策略，本次没有完成全面核查。
- 工具返回、网页内容、历史任务和记忆可能让上下文膨胀；如果上下文裁剪丢失关键约束，可能出现错误执行。
- 任务超时、供应商故障、额度不足、上下文溢出和模型工具调用不兼容需要有不同处理策略。

### 请后续 Agent 评估

1. 按供应商、模型、HTTP 状态、错误码统计失败率、重试次数、成功回退率和实际费用。
2. 重试是否有指数退避、抖动、最大次数和熔断？429 / 503 / 402 / 400 是否区分处理？
3. fallback 后是否重新检查工具调用能力、上下文窗口、reasoning 格式和输出协议？
4. 上下文构建是否有 token 预算、工具输出裁剪、任务摘要和证据保留策略？
5. 是否存在模型调用失败后任务状态没有及时收口、仍被误判为运行中的情况？
6. 是否有过度重试、重复执行外部副作用或费用失控的风险？

请优先提出可量化指标和验证方案，不要直接改模型路由、供应商配置或用户的 API Key。

---

## 6. P1：语音加载故障已增加诊断，但根因尚未确认

**涉及文件：**

- yuandai/voice.py
- yuandai/voice_pipeline.py
- yuandai/local_tts.py
- yuandai/local_stt.py
- yuandai/diagnostics.py
- yuandai/server.py
- tests/test_voice.py、tests/test_local_tts.py、tests/test_diagnostics.py

### 当前状态

PR #189 已增加语音故障上报：

- 通话结束异常；
- Pipecat ERROR 日志；
- 本机识别模型加载失败；
- WebRTC ICE 候选地址和连接尝试摘要；
- 本机朗读 / 本机大脑引擎加载失败；
- 语音相关 Python 和组件版本。

公网 IP 地址在诊断摘要中做了弱化处理，不应再额外采集完整公网地址。

### 已知事实与未确认项

- 用户报告安装第一版后声音模型加载不了。
- PROJECT_STATE 记录的云端现象包括 WebRTC 连接失败和本机端口拒绝连接。
- PR #189 的目标是让下一次故障有足够信息定位；它没有证明根因已经修复。
- 当前项目状态仍列出 Windows 防火墙、新 Python 启动路径、组件版本差异等候选解释；都没有验证。

### 请后续 Agent 评估

1. 诊断事件是否覆盖了初始化、运行中、断线、模型加载、播放结束和重连全部关键节点？
2. 是否可能把正常挂断、暂时断网或可恢复状态误记为程序错误？
3. 诊断日志是否包含不必要的本地用户名、文件路径、环境变量或个人网络信息？
4. 能否区分 WebRTC ICE 失败、服务未启动、端口冲突、模型文件缺失、模型版本不兼容和推理后端错误？
5. 远黛.exe 新启动器与后台服务的进程关系是否会影响 WebRTC、麦克风权限或防火墙规则？
6. 怎样用最少的真实 Windows 验证确定根因？

冻结区原则仍然有效：语音只修故障，不借此扩展语音新功能。

---

## 7. P1：正式安装与自动更新需要失败恢复和 Windows 实机验收

**涉及文件：**

- launch.py
- yuandai/updates.py
- yuandai/paths.py
- packaging/windows/build.ps1
- packaging/windows/ci.ps1
- packaging/windows/yuandai.iss
- packaging/windows/launcher/
- tests/test_release_updates.py
- tests/test_packaging.py
- tests/test_paths.py

### 当前交付成果

公开发布仓库已存在首个 Release：

- 版本：v2026.1202.1337
- 附件：YuanDai-Setup-2026.1202.1337.exe
- 大小：103,704,356 bytes（约 103.7 MB）
- SHA-256：ebd9e9c5665f4c3c1abd17558cc047dd30527e1bff4b9e111c1d4c80de2c9f6e
- 发布页：[远黛 v2026.1202.1337](https://github.com/alaxeecc/yuandai-releases/releases/tag/v2026.1202.1337)
- 发布工作流最近一次成功：[GitHub Actions run 46897640549](https://github.com/alaxeecc/yuandai-releases/actions/runs/46897640549)
- 同一 SHA 的前一次手动构建曾失败，随后构建成功。

安装包包含自带 Python、程序组件和独立数据目录机制。用户数据位于独立目录，安装、更新和卸载原则上不应删除个人数据。PR #188 又增加远黛.exe、启动画面、中文安装向导和 app 子目录布局。

### 已确认的更新恢复风险点

当前 launch.py 的 run_pending_update()：

1. 读取 data/updates/pending.json；
2. 立即删除 pending.json；
3. 再检查安装包是否存在；
4. 再尝试 Popen 启动静默安装。

因此，若安装包文件不存在或 Popen 立即失败，待办标记已经删除，无法凭原状态自动重试。即使进程成功启动，也还没有从该函数看到对安装程序最终退出码、安装完成版本或失败回滚的确认。

这是一个需要评估的失败恢复设计点，不代表已经发生过用户数据损坏。删除待办可能是为了避免无限重复执行，也需要在方案中保留这个安全考虑。

### 当前验证缺口

- Release 工作流的安装包步骤做了自带 Python 的模块加载检查，但没有执行完整 pytest 套件。
- 当前主仓库没有可用于证明最新 main SHA 全量 Python / E2E 测试通过的状态记录。
- PROJECT_STATE 明确记载：新启动器、启动画面、Py_Main、Inno Setup 新配置尚未在 Windows 真机完成验证。
- 尚未证明从旧 Git 版迁移、首次安装、覆盖更新、连续两次更新、安装失败、启动失败、卸载、重装、用户数据保留等全部场景。

### 其他风险

- 安装包尚无代码签名，Windows 会显示未知发布者提醒；这不是安装失败，但会影响信任和使用体验。
- requirements.txt 多数依赖使用版本下限而非完整锁定；不同构建时间可能解析出不同版本。
- Release 产物有 SHA-256 digest，但完整的构建供应链、依赖锁定、签名、来源证明和回滚策略还需要评估。

### 请后续 Agent 评估

1. 更新待办文件应在什么时点确认、何时清除、失败如何重试？
2. 如何防止重复启动安装程序、安装器正在运行时重复触发、旧安装包被反复使用？
3. 安装成功的判据是否应包含新版本启动成功，而不只是 Popen 返回？
4. 如何保证 app 程序目录升级时用户 data、.env、记忆、聊天、文件和本地队列不受影响？
5. 是否需要版本化数据迁移、失败回滚或升级前备份？
6. CI 应包含哪些无风险的单元测试、打包 smoke test 和发布阻断检查？
7. 哪些场景必须在 Windows 真机验证，哪些可以在 CI 合成测试？
8. 如何在不泄露密钥的前提下实现依赖锁定和可复现构建？

---

## 8. P1：项目状态文档与实际代码版本出现漂移

**涉及文档：**

- PROJECT_STATE.md
- README.md
- memory/PROJECT_STATE.md
- memory/README.md
- docs/PLAN_2026-12.md
- docs/cloud_checks.sql
- docs/SELF_REPAIR_REVIEWS.md

### 已确认问题

1. 根目录 PROJECT_STATE.md 顶部仍将最新检查点写成 2026-11-22 的仓库合并。
2. 文档后部已经追加多个 2026-12-02 的实际进展，顶部检查点和后部状态不一致。
3. PROJECT_STATE.md 出现 2026-12-03 至 2026-12-09 的日期标题，而本次审查标注日期为 2026-12-02。需要根据实际提交、时区和预先记录的计划核实，不能直接删除或自动改日期。
4. README.md 仍写着“P1 最小 Agent Runtime 已实现，7 个工具、12 项测试”，明显不足以描述当前真实产品规模和已发布安装包。
5. memory/PROJECT_STATE.md 保留了大量旧 PI 阶段、旧仓库、旧 PR 和未部署能力的历史状态。应区分历史记录和当前状态，不能让 Agent 把历史限制误当成当前产品事实。
6. docs/SELF_REPAIR_REVIEWS.md 的成绩表仍写着“还没有 selfrepair 记录”。
7. 但 Supabase 当前只读查询实际发现 1 条 selfrepair.failed 事件，时间为 2026-12-02 10:31:40 UTC，原因是模型接口 429 / cache_only_cold。该次尝试没有改动代码。
8. docs/cloud_checks.sql 的部分注释也包含 2026-12-04、2026-12-05 等未来日期，需要核对是计划说明、时间标记还是误写。

### 风险

- 后续 Agent 可能依据旧 PROJECT_STATE 判断错误的下一步，重复开发已经合并的能力。
- 用户和开发者无法快速分辨已实现、仅设计、仅合成验证、真实运行、未验证和已废弃能力。
- 自我修复提案可能漏审，违反 AGENTS.md 要求的逐条审查制度。

### 请后续 Agent 评估

1. 是否需要将 PROJECT_STATE 调整为“当前检查点 + 历史进展”结构？
2. README 应以什么粒度描述当前真正可用的能力、安装方式、限制和状态？
3. memory/PROJECT_STATE 哪些内容应保留为历史，哪些需要明确标记为已过时？
4. 如何让自我修复记录与云端事件按 task_id、patch、状态和审查结论对应？
5. 文档中的日期、SHA、PR、版本和验证结果如何追溯到 GitHub 或云端证据？
6. 是否应该增加文档状态规则，避免再次出现“代码已更新但状态顶部没有更新”的情况？

此次先记录问题，不更新这些现有文档。

---

## 9. P1：Supabase 安全顾问警告需要专业复核，但尚未发现已确认的数据越权

### 当前数据库状态

项目状态为 ACTIVE_HEALTHY。当前 Schema 中存在 PI 的 owners、memories、memory_events、ops、tasks、task_events 等表，包含真实记忆及任务数据。

### 安全顾问观察

- 6 张 pi 表开启 RLS，但没有直接 RLS policy：
  - pi.memories
  - pi.memory_events
  - pi.ops
  - pi.owners
  - pi.task_events
  - pi.tasks
- 8 个 SECURITY DEFINER 函数可由 authenticated 调用：
  - public.pi_apply
  - public.pi_claim
  - public.pi_memory_list
  - public.pi_stats
  - public.pi_task_append
  - public.pi_task_list
  - public.pi_task_timeline
  - public.pi_whoami
- Auth 的 leaked password protection 当前关闭。

### 本次只读复核结果

- anon 没有 pi Schema 使用权限、表读取权限或 RPC 执行权限。
- authenticated 也没有直接使用 pi Schema 或直接读写 pi 表的权限。
- 8 个 RPC 均设置空 search_path。
- 记忆与任务相关 RPC 使用 pi.require_owner() 验证当前账户归属；pi_task_timeline 也按当前 owner 过滤任务。
- pi_claim 使用 auth.uid()，并对 owners 表加锁后执行单一 owner claim 逻辑。
- 未发现明确的跨账户数据读取路径。

因此，安全顾问的 SECURITY DEFINER 提醒不能直接认定为漏洞。当前看起来是受控 RPC 访问私有表的设计；但仍需要进一步验证所有辅助函数、默认权限、函数所有者、未来迁移和实际 Auth 配置，确保以后不会意外开放直接访问。

### 请后续 Agent 评估

1. 无 RLS policy + 无普通角色 Schema/table 权限是否为当前有意设计？是否有明确 SQL 注释和回归测试？
2. 所有 SECURITY DEFINER 函数及其调用的辅助函数是否都正确检查 auth.uid() / owner？
3. search_path 为空是否在所有相关函数中保持一致？是否完全限定对象名？
4. 是否应收紧不必要的函数 EXECUTE 权限，或保留当前 authenticated-only RPC 设计？必须比较兼容风险。
5. Auth leaked password protection 是否应开启？是否存在用户体验、注册流程或区域依赖？
6. 当前有没有未覆盖的 RPC、视图、触发器或未来 SQL migration 会破坏上述边界？

未经用户对具体生产操作的明确授权，不得在审查任务中更改 RLS、函数权限、Schema、Auth、密钥或数据库结构。

---

## 10. P1：自我修复审查记录与真实云端事件不一致

**涉及文件：**

- yuandai/self_repair.py
- docs/SELF_REPAIR_REVIEWS.md
- AGENTS.md 中“远黛自己修的改动：开发者把关”
- Supabase pi.task_events

### 已确认

- 自我修复限制包括：在隔离工作树修改、禁止特定敏感路径、限制文件/行数、必须修改 tests、跑完整测试、只提出 patch，用户批准后才应用。
- AGENTS.md 要求开发者在每次开始开发时查看云端 selfrepair.* 事件，并逐项审查未审项目。
- 云端目前只有 1 条 selfrepair.failed；错误为模型接口 429 / cache_only_cold。
- 该事件显示只读取过 2 个文件，没有代码修改。
- docs/SELF_REPAIR_REVIEWS.md 仍写“还没有 selfrepair 记录”，因此审查记录没有跟上云端事实。

### 请后续 Agent 评估

1. 当前事件状态是否有 proposed / applied / merged / discarded / undone 的完整状态映射？
2. 如何避免云端事件存在但审查表漏记？
3. 是否需要审查记录引用 task_id、patch hash、base SHA、测试报告和最终决策？
4. 自修复失败是否应该自动退避，避免模型限流时重复烧预算？
5. 对已批准的本地 patch，如何确保开发者审查时能按原 patch 复现并避免冲突？

不要在本任务中应用或撤回任何 self-repair patch。

---

## 11. P2：GitHub 协作和分支保护需要复核

### 当前观测

- main 分支当前 API 状态为 protected=false，没有配置 required status checks。
- 当前仍有 3 个历史 Draft PR：
  - [PR #1：本地数据与密钥忽略规则](https://github.com/alaxeecc/alaxee-YuanDai/pull/1)
  - [PR #4：PI-0.1 / MCP 兼容实现](https://github.com/alaxeecc/alaxee-YuanDai/pull/4)
  - [PR #5：Personal Intelligence / Companion 架构](https://github.com/alaxeecc/alaxee-YuanDai/pull/5)
- 它们均保持 Open / Draft，基于 main，但属于较早阶段工作；本次没有修改它们。
- 根 AGENTS.md 明确要求使用功能分支和 Draft PR，不直接推 main，不转 Ready、不自行合并。
- 根目录还存在历史的一次性 memory-postgrest-once 工作流；AGENTS.md 明确要求不得重新启用或修改触发条件。
- 安装包构建在独立公开的 yuandai-releases 仓库中执行。

### 请后续 Agent 评估

1. 是否应为 main 设置基础分支保护和 required checks？如果应设置，最小必需检查是什么？
2. 如何保证不触发历史一次性工作流，同时让文档变更不误触发 Release 构建？
3. PR #1、#4、#5 是否应保持、拆分、关闭或归档？需要检查差异和历史价值，不可只按日期清理。
4. 如何让 Draft PR、主分支保护、代码审查与用户审批形成一致流程？

此处仅要求提出建议；分支保护配置、关闭 PR、删除分支或合并行为均不在当前授权范围内。

---

## 12. P2：依赖版本和安装包构建的可复现性

### 已确认

- requirements.txt 中有多个依赖使用下限约束，例如 httpx、rich、PyYAML、FastAPI、uvicorn、websockets、pypdf。
- 语音依赖中有精确固定项，也有版本范围项。
- Windows 安装构建时通过 pip 从网络安装 requirements，当前没有看到完整的跨平台锁文件用于保证同一提交构建得到完全相同的依赖集合。
- Release 构建成功不等于依赖版本永久可复现。

### 请后续 Agent 评估

1. Python 主运行时、语音、桌面、摄像头组件是否应分别锁定？
2. 锁定方案会增加多少维护成本？如何更新、回滚和审计？
3. 是否应生成 SBOM 或保留构建依赖清单？
4. 哪些依赖允许小版本升级，哪些需要严格固定？
5. 如何避免某个依赖发布新版本后导致已有发布流程不可复现？

---

## 13. 需要后续 Agent 重点核验的跨模块问题

以下不是已经确认的 bug，而是本次审查没有覆盖完全的系统性问题：

1. **任务状态与云端历史：** 是否能检测缺失事件、序号断层、事件同步失败和本地 outbox 堵塞？是否能从任务历史恢复上下文，而不重复执行外部副作用？
2. **项目调度：** 预算、止损天数、优先级、用户等待、浏览器登录、用户手动暂停、排队和重启后调度是否一致？
3. **用户时间成本：** 是否有可靠的项目级分钟数统计；用户一次性注册、验证码、审批等时间是否算入；有没有重复累计或遗漏？
4. **文件与证据：** 浏览器产生的文件、订单截图、项目产物是否有持久化位置、来源、完整性标识和权限边界？
5. **个人数据迁移：** 旧 Git 版到安装包的数据搬迁是否可以安全恢复；搬迁失败时是否可能造成数据分叉或误读旧目录？
6. **模型切换：** 切换模型是否保留原任务约束、工具协议和已完成步骤；对高风险外部操作是否有执行前确认和结果核验？
7. **诊断隐私：** diagnostics、任务事件、错误 traceback 是否可能包含用户路径、网页内容、文件名、Key 片段或网络标识？现有脱敏规则是否充分？
8. **冻结区边界：** 语音、UE、摄像头、本机模型、画画和外观优化目前冻结为“可用、坏了修”。新 PR 是否都能证明是在修故障或排除赚钱障碍，而不是重新扩展功能？

---

## 14. 后续工作 Agent 的任务要求

请先做一轮独立的只读审查和解决方案设计，不要执行修复。

### 必须交付

1. **逐条核实：** 每个问题给出当前 main SHA 下的文件、函数、配置字段、云端证据或缺失证据。
2. **判断等级：** 标注为已确认问题、潜在风险、设计取舍或证据不足；不能把推测写成事实。
3. **根因分析：** 说明发生原因、触发条件、影响对象、影响范围以及是否已经影响用户。
4. **解决方案比较：** 对关键问题至少提出一个推荐方案和必要的替代方案，写清优缺点、数据迁移、兼容性、成本、回滚和风险。
5. **实施排序：** 按业务影响、用户数据安全、可靠性、开发成本和依赖关系排序，指出哪些必须先处理。
6. **验收标准：** 每项方案说明如何证明修复有效，包括单元测试、合成故障测试、云端只读指标和 Windows 真机验证。
7. **明确阻塞：** 如果需要读取本机私有数据、真实用户文件、Secrets、生产配置或执行收费/不可逆操作，明确指出；不要自行索取密码或执行。

### 严格禁止

- 不修改 Python / JavaScript / SQL 业务代码。
- 不修改任何现有配置、路线、用户数据、依赖文件或现有文档。
- 不修改 Supabase Schema、RLS、RPC、Auth、密钥、生产数据或部署设置。
- 不触发 GitHub Actions，不新增工作流，不创建云端资源，不产生费用。
- 不合并 PR、不关闭历史 PR、不删除分支、不推 main。
- 不把“项目已运行”“任务完成”或“模型声称完成”当成收入证明。
- 不把没有云端账本记录推断成“本地肯定没有收入”。
- 不将安全顾问的 SECURITY DEFINER 提醒直接定性为漏洞；必须给出权限链和 owner 校验依据。

### 输出格式建议

| 编号 | 问题 | 当前证据 | 根因判断 | 优先级 | 推荐方案 | 替代方案 | 依赖/风险 | 验收标准 |
|---|---|---|---|---|---|---|---|---|

最后给出一个分阶段实施建议，但只提交方案，不实施。

---

## 15. 本次审查的边界声明

- 本文只记录已发现的问题、风险和需要进一步核实的事项，不代表所有问题都已定位根因。
- 云端数据有时间窗口；本次事件统计是查询时的快照，不是永久统计报表。
- 本次没有重新运行完整 Python 测试、E2E UI 检查、Windows 安装测试或安全渗透测试。
- 不能根据本文件把某项风险描述成已发生事故。
- 后续 Agent 只能在用户进一步授权后进入实现阶段。

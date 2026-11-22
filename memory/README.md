# ALAXEE Personal Intelligence

> **位置：** 2026-11-22 起，PI 是远黛 Agent 仓库中的长期记忆模块，位于 `memory/`（原 PI 仓库根目录完整迁入，历史保留）。下文路径和命令都相对于 `memory/`；整个仓库的说明见 [../README.md](../README.md)，远黛与 PI 的边界见 [契约](../docs/architecture/YUANDAI_PI_INTEGRATION_CONTRACT.md)。

**建设一位有长期记忆、生活在屏幕小世界里、兼具陪伴与助手能力的 AI 伙伴。** 她可以有连续的虚拟日常与生活线，从场景中走近屏幕边界、把脸贴在虚拟屏幕平面上、注视着你说话，而不只是转头或播放待机动作；聊天与帮你办事属于同一身份。手机、电脑等授权入口访问同一云端 Core，模型、声音和形象可替换。**首要体验是壁纸式世界场景，像屏幕里是另一个世界；桌宠或独立窗口仅为后续可选方案，不并列为首版目标。** 未来若增加入口，也不另建伙伴或权威记忆。外部工程/研究 Agent 只是可选兼容入口。

> 项目建设中。以下区分目标、已验证原型和未实现能力，不能把文档、源码推送或临时假数据演示当作云端部署。

## 产品方案与当前进度

- [Master Plan](docs/architecture/PERSONAL_INTELLIGENCE_MASTER_PLAN.md)：唯一全局目标、PI-0 至 PI-7 的阶段与审批边界
- [统一系统架构](docs/architecture/PERSONAL_INTELLIGENCE_SYSTEM_ARCHITECTURE.md)：Core / Memory API / Runtime / Card 分工、云端与客户端职责、第 16–17 节产品检查点和覆盖缺口
- [长期记忆、个人身份与 AI 伴侣](docs/architecture/PERSONAL_IDENTITY_AND_COMPANION.md)：记忆类型、Profile、文字→语音→屏幕小世界、虚拟生活与贴屏互动体验
- [PROJECT_STATE](PROJECT_STATE.md)：当前工作单元、真实进度、证据、授权、阻塞和下一步
- [Agent 共享规则](AGENTS.md)：必读顺序、Plan / Act、验证、Git 与隐私约束
- [Engineering Intelligence 子路线](docs/architecture/engineering-intelligence-roadmap.md)：工程经验细化，服从总方案，不替代整体产品

上述两份专项设计来自 PR #5 的既有公开方案，前置 PI-1.7 经批准在当前分支整合并纠正为单一伙伴；不是新建平行路线，也不是合并或修改原 PR #5。

## 目标体验与交付检查点

| 检查点（规划，不是当前功能） | 用户应能体验到的结果 |
|---|---|
| 云端记忆基础 | 一个授权入口保存，另一个授权入口读到同一条记录；版本冲突显式处理，设备/会话可撤销 |
| 长期记忆连续性 | 新会话检索相关偏好和重要经历，知道依据；纠正旧值后不再默认沿用，删除与派生物有明确处理 |
| 文字版 Companion | 同一伙伴自然衔接陪伴交流与任务协助，延续相关经历；能查看/纠正记忆并选择不记录，不另建助手/伴侣两份权威记忆 |
| 语音与有生活世界的形象 | 在稳定的记忆和文字链路上增加语音、生活日程与场景；能走近屏幕、面部贴屏并注视交流，互动后延续活动；优先壁纸式世界场景，桌宠/独立窗口后续再考虑 |

这些是原 PI 阶段的产品视角，不能越过阶段/安全门槛。**联网换设备访问是 PI-2 的基本验收之一**；PI-7 再扩展更多 Agent、离线队列与长期可靠性，不把基本跨设备能力全部拖到最后。

## 屏幕小世界与贴屏互动目标（未实现）

- **主体验优先级：** 优先壁纸式世界场景，让屏幕像通向另一个世界，她生活在其中；桌宠/独立窗口只是曾提出的备选方案，后续再评估，不要求首版三个外壳或跨壳切换。“壁纸式”是体验目标，原生系统壁纸/桌面层或其他承载技术未选定。
- **不是聊天框套皮：** 她有可追溯的虚拟场景、活动与日常事件，可以分享世界里的经历；不是每次随机编造一段过去。先验证一个小场景与少量活动，不承诺一开始就有大型开放世界或游戏级内容量。
- **不只是转头：** 从活动处走到屏幕近景、俯身或把脸贴在虚拟屏幕平面上，面向用户注视说话，协调身体、表情、嘴型与声音。用户可调近距离互动、主动程度与安静时段，并暂停、隐藏或停止。
- **同一伙伴的互动闭环：** 日常活动→响应用户→走近交流→按权限协助任务→根据真实结果报告完成/失败/未知→恢复或调整活动。不以动画演完或“我做完了”代替工具结果证据。
- **数据与真实感边界：** 真实用户事实/共同交流、虚拟世界事件与真实任务结果分开；未实际运行的离线推演不冒充真实后台执行。世界日志若含个人信息仍受同一授权、保留与删除治理，不默认永久保存。
- **注视不是监控：** 面向虚拟观察点的目光表现不表示看见了用户；摄像头、人脸/位置追踪、麦克风持续监听、读屏与电脑操作仍须单独设计、验证和授权，本次均不开启。

详见[世界/表现职责](docs/architecture/PERSONAL_INTELLIGENCE_SYSTEM_ARCHITECTURE.md#companion-world-architecture)、[贴屏体验](docs/architecture/PERSONAL_IDENTITY_AND_COMPANION.md#screen-world-experience)和[未来世界验收情景](docs/architecture/PERSONAL_INTELLIGENCE_SYSTEM_ARCHITECTURE.md#screen-world-checks)。这项体验蓝图仅为文档，当前 PI-1.23 也不实现这些应用；不选引擎/供应商，不制作角色资产、安装软件或创建资源。

## 长期记忆不是全部聊天永久保存

- 事实、偏好、事件/共同经历、决定、经验和任务状态分别表达；临时任务与明确选择长期保留的重要经历不混用同一窗口。
- 授权来源、结构化知识、派生摘要/索引分层；摘要不能替代或改写来源，也不能把模型推断变成用户确认。
- 来源/知识的保留与使用许可独立管理；纠正、拒绝、删除和撤权须影响派生档案与检索。具体期限仍待产品决定，不因本次文档整合自动生效。
- 角色人设和虚构剧情与用户真实事实分开；同一伙伴按当前任务与授权使用相关个人/工作资料。隔离的是用途与权限，不是伙伴身份，也不向任何工具或模型广播全库。

## 持续积累与可信能力扩展

- 目标是更懂用户、正确复用验证过的经验、减少重复错误；不是资料越多模型就自动变强，也不是自动训练权重。来源质量、相关召回、纠正/过时停用和基础模型能力都不可省略。
- 可靠性以代表性任务的正确完成、结果核实、纠正后表现和失败时停止/求助衡量，不看记忆条数、模型自评或相处时长。
- 未来电脑操作是同一伙伴可增加的受限工具能力：先验证可靠性，再另行明确目标和操作范围，支持撤销/停止、必要审计与适用恢复，高风险动作额外确认。**当前没有读取用户电脑、读屏、执行命令、安装连接器或后台监控许可。**

## 云端与客户端职责

目标是“同一账号访问同一云端服务”，不是在电脑间复制 JSONL 或把私人记忆推到 GitHub。

- 云端：沿用 Supabase PostgreSQL 目标方向；受控 API、身份/撤销、记忆/来源、检索、Runtime 与治理尽量在云端实现。
- 客户端：响应式网页仍是早期记忆管理/文字基线建议，不把伙伴最终体验固定为独立聊天窗口；伙伴优先壁纸式世界场景，具体承载待验证；负责显示、麦克风/播放和形象渲染，不要求每台设备安装完整服务或本地模型。
- 模型与语音能力可替换；数据库特权密钥不交给浏览器或模型。尚无真实登录、云端 Memory API、跨设备服务或已验证备份恢复。
- 目前保持零新增费用；独立云测试环境、可建权限及可用免费名额仍未落实，不借已有项目、升级或腾挪资源。

## 当前实际进度

**全局仍为 PI-1，整个阶段尚未验收。** PI-0 限定稳定化、PI-1.1–1.3 设计/契约、PI-1.4 临时数据库、PI-1.5 签名身份、PI-1.6 已解析 get/search 只读链路均有各自交付证据；不能把这些局部结果相加当作产品完成度。

PI-1.7 单一伙伴蓝图已交付；前置 [PI-1.8](contracts/memory-api/provenance/README.md) 来源/长期记忆约束（40 方法/9 单列对照）与 [PI-1.9 Knowledge View](contracts/memory-api/knowledge-view/README.md)（32 方法/8 单列对照）保留完整出处，明确来源不可复验，必要引用无权则整条阻断。它们不是实际授权/存储，未改变 API 0.1 或当前读入口。

前置 [PI-1.10 原始 JSON 边界](contracts/memory-api/raw-json/README.md) 已发布 6995288（48 方法/13 单列对照），[PI-1.11 认证只读组合](contracts/identity/RAW_READ_API.md) 已发布 0370493（36 方法/13 单列对照）。前置 **[PI-1.12 受限 HTTP 边界](contracts/identity/HTTP_READ_API.md)** 将实际 HTTP/1.1 接入同一验签/受控 get/search，只在自有临时 Unix socket 与合成数据库验证，**40 方法/16 单列对照实际通过**，见[报告](docs/verification/pi112-validation.json)。不自动 listen、不开放 TCP/公网或写入，不同单元计量不相加；原 [Draft PR #6](https://github.com/alaxeecc/Alaxee-Personal-Intelligence/pull/6) 未合并、未部署。

用行为说：正常授权读完整假记录；无身份、未到期但已撤销的会话、另一独立身份/session 借分页凭据均拒绝。JSON 完整但 HTTP 正文未收完不调度，重复头/坏 framing 拒绝；超时或断开不发迟到成功，也不提前释放仍未结算的工作额度。发送部分结果后出错只关闭，不追加第二份 JSON，不能声称客户端已收到。调度阻塞/发送停滞中的故障注入与自然网络行为明确区分，正文不产生权限、其余九操作仍禁用。

前置 **[PI-1.13 幂等请求指纹](contracts/memory-api/idempotency/README.md)** 已发布 16c888a，离线计算严格 raw mutation 的规范 SHA-256、版本化 HMAC 与独立身份 tuple，**30 方法/17 单列对照通过**，见[报告](docs/verification/pi113-validation.json)。重排对象键/换 request_id 不漂移，修改正文/用途/目标/版本会变摘要；模块自身不保存键、不判执行/冲突或授予权限，也未接写入/HTTP。公开 JCS 六对样例五对一致、一对按原 API 更严格数值规则拒绝。

前置 **[PI-1.14 本地事务前置](contracts/postgres/idempotency/README.md)** 已发布 25eb295，在新临时 PG/Unix socket 用无记忆正文效果探针验证唯一键/锁、重试/冲突/过期、两连接竞争及回滚/COMMIT 故障，**44 方法/16 单列对照通过**，见[报告](docs/verification/pi114-validation.json)。NEW_LOCAL 仍可能提交失败；同标签悄换 secret 可产生第二探针，是未解决的密钥连续性缺口，不是安全轮换。

前置 **[PI-1.15 pending/控制头存储](contracts/postgres/governance/README.md)** 已发布 b3f9803（**42 方法/17 对照**），见[报告](docs/verification/pi115-validation.json)：单 Owner 持久未决、原预留重试/单调 seq/精确确认/live-head；未决不靠超时清除。模块自身只收可信 caller 确认参数，不证明本地效果或独立当前性。

前置 **[PI-1.16 两存储无正文效果协调](contracts/postgres/coordination/README.md)** 实际连接两个新临时 PG/Unix socket：预留 COMMIT→本地效果/原预留绑定/最小结果 digest COMMIT→确认 COMMIT→确认后本地重核并持 Owner 锁检查 live-head，**34 方法/17 单列对照通过**，见[报告](docs/verification/pi116-validation.json)。不确定结果只同键续查，不拿新 key 重执行；已 confirmed 但本地证明丢失时连准备回滚的 INSERT 都不尝试。复审实际抓到“确认后本地撤权仍返回结果”的缺陷并修复，测试也观察到最终配对锁。仍非真实记忆服务：同主机不算独立恢复域，双方历史一起回退仍缺外部锚点，无切代/fencing/真实恢复、Auth/session、知识/HTTP 写入或新依赖，输出始终不授予权限。

前置 **[PI-1.17 本地执行许可屏障](contracts/postgres/fencing/README.md)** 已发布 3a5b6d4，在另一次新临时合成 PG 中验证实际锁序，**34 方法/20 单列对照通过**，见[报告](docs/verification/pi117-validation.json)：维护先提交，旧许可在效果 INSERT 尝试前拒绝；旧事务先持锁，维护必须等它真正 COMMIT/ROLLBACK，已提交效果保留，新许可同键对账而不重执行。许可绑定 backend/xid/login/Owner/Actor，JSON/GUC 不能自发或升级；不是只比较编号。它是独立的本地 admission epoch，不改旧固定 generation/历史，不清 pending，不是完整切代/取消/恢复、真实身份/写入或 online cutover；没有新增依赖/费用。

前置 **[PI-1.18 控制侧屏障 / 已提交 pending 对账](contracts/postgres/reconciliation/README.md)** 已发布 753b6d3，在新临时合成 PG 验证 **39 方法/35 单列对照**，见[报告](docs/verification/pi118-validation.json)：控制侧维护先 COMMIT 则旧许可连待回滚的预留/确认 DML 也不尝试；旧事务先持锁则等实际结算。私有对账只读完整原本地提交证明、独立重算 digest，在本地 Owner 锁内精确确认原 reservation 并等控制 COMMIT；没有效果执行/新预留路径。缺证明、实际回滚或未知都保留 pending/隔离；过期 marker 仅内部确认，不重发 receipt/效果引用。两侧 epoch 不是原子切代/独立当前性，宿主/connector/管理员仍可信，无真实 Auth/知识/HTTP/云/费用，原源/SQL/报告/pins 不改。

前置 **[PI-1.19 独立终态历史模型](contracts/governance/outcome-history/README.md)** 已发布 114070c，30 离线方法/25 单列对照及限定 9,216 条调度通过，见[报告](docs/verification/pi119-validation.json)。分开 attempt_seq 与效果数量，终态保留原 key，未知不清 pending；本单元实际 PG 方法 0，Owner/COMMIT/当前原目标与注册/关闭证明是模型前提，一致旧历史也不证明当前性或权限。

前置 **[PI-1.20 本地 terminal journal](contracts/postgres/outcome-journal/README.md)** 在一个新临时合成 PG 中补原 intent 注册/严格关闭的实际存储前提，**39 方法/32 单列对照通过**，见[报告](docs/verification/pi120-validation.json)。注册必须先 COMMIT，执行仍绑定原 epoch；维护等实际结算，只有原注册＋严格后继 live fence＋完整原证明/镜像才可关闭。原已提交效果不改成 aborted，原 key/seq 不复用；缺注册/证明、超时或未知不生成关闭证明。这里只是新本地组件，**没有控制确认、跨库清 pending、客户端取消或恢复入口**；合成 issuer/管理员仍可信，独立当前性/不同恢复域仍缺。不改旧源/SQL/generation/历史/报告/pins，没有安装或真实数据/云/费用操作。

前置 **[PI-1.21 新控制终态历史 / 精确配对确认](contracts/postgres/terminal-confirmation/README.md)** 经只读 Plan 与用户明确批准 Act，在两个新临时合成 PG/Unix socket 通过 **42 方法/37 单列对照**，见[报告](docs/verification/pi121-validation.json)。原控制预留、本地注册和本地终态各自先 COMMIT，再重取本地 Owner、核对完整原证明/当前头/独立 digest，持锁至控制实际 COMMIT/ROLLBACK；只精确登记原 COMMITTED 或 ABORTED_FENCED，不执行效果或新预留。3 个终态只有 2 效果，原键/序号保留；未知控制结算不靠 end 清理释放本地锁，而保留连接并封闭该实例。无 receipt/效果引用或业务授权；宿主/桥接仍可信，特权伪造和整体假历史重置仍有反例，不是完整取消/恢复或独立当前性。旧代码/SQL/历史/报告/pins 不改，无安装/真实数据/云/费用。

前置 **[PI-1.22 存活窗口内未知结算再观测/隔离资源安全退役](contracts/postgres/settlement-observation/README.md)** 经独立只读 Plan/明确批准 Act，首次正式 **36 方法/30 单列对照**，见[报告](docs/verification/pi122-validation.json)。新监督器只捕获自己新建的旧配对实例；原本地事务/Owner 必须存活，新控制会话核同一live目标、精确原xid8状态/保护admission、完整原预留/终态/当前头与当前许可，观测事务自身实际COMMIT后再核本地同一事务并有序退役。原事务回滚不删pending，也不抹此前确认；Owner空闲/timeout/absence不是结算证明。再观测零效果/确认/新预留/关闭DML，最多原两连接＋一条观测；未知继续本实例隔离，退役不复活。没有持久跨实例隔离或原本地会话/进程丢失恢复，live stamp不是独立当前头/不同恢复权限域；旧源/SQL/报告/pins冻结，无安装/真实数据/云/费用。

前置世界/生活线/贴屏蓝图 `5d730ca` 和壁纸优先级校正 `9807ab0` 已交付：**壁纸式世界场景优先、桌宠/独立窗口后续可选**，W01 不要求首版三外壳。不是应用、感知、原生壁纸集成或角色实现。

当前 **[PI-1.23 恢复准入证据契约 / 有界离线 gate](contracts/governance/recovery-admission/README.md)** 经只读 Plan 与明确批准，**28/28离线方法、120条限定调度、22项单列对照通过**，见[报告](docs/verification/pi123-validation.json)。规定权威当前头、历史连续性、先行隔离和旧执行者排除的最低证据；新 authority 默认 UNVERIFIED，重建 gate/timeout/换标识不能清模型隔离。CLEAN 只来自显式合成前提，A28 反例保留“谎报合成旧根仍可抽象 MET”的局限；所有实际 currentness/authorization/service 标志仍 false。**独立可信当前性设施仍未提供，真实恢复继续阻断**；内存对象重建不是真实进程重启/持久隔离/恢复，不新增 PG 实验、安装、真实数据或资源。旧代码/SQL/契约/报告/pins冻结，未重跑未变套件，整个PI-1/G03/G07/P-03/R与伙伴体验仍未验收。

既有产品决定仅确认删除正文后可为去重、防复活和恢复对账保留受保护最小 ID/版本/digest，不能含正文/聊天/凭据或用于召回/画像/模型；须安全退役与旧副本/队列对账后清理。其他保留天数、真实数据、资源和部署未批准。

**前述 SQL/HTTP 与 PI-1.20–1.22 是实际合成组件，PI-1.19/1.23 仅离线模型；都不是长期伙伴体验**：尚不能真实登录、保存聊天、跨设备延续交流，没有伙伴页面或模型调用，M01–M10、W01–W08 均未运行。下一先只读核实是否有现有且获准的独立权威当前头、隔离连续性和旧执行者排除依据；缺失就保持真实恢复不可服务，不把同宿主第二库/旧签名/更多测试数当作独立设施。后续缺注册/证明分支、完整代次/取消/恢复、真正独立治理及真实业务/来源/密钥依有界单元另行审批；不清 pending/遗忘已用 key/重执行效果，不直接给旧工具加公网端口。

## 产品知识领域

用户与个人记忆、项目、模型/Agent、设备/环境、工程、工具/API、任务连续性、知识关系共八领域，复用同一身份、来源、作用域、证据、修订和治理机制。先按阶段建设必要的个人记忆能力，不为八领域建八套库或先做满所有功能。

## 现有工具与限制

- 本地九工具/CLI 名称保留：memory_search、memory_get、memory_record、memory_update、memory_history、environment_check、model_profile、memory_sync、memory_status；见 [工具参考](mcp/TOOLS.md)。它们不是已经可用的完整云端 MCP 服务；memory_sync 仍为惰性占位，不运行历史同步脚本。
- Global Skill：alaxee-personal-intelligence；真实模型/设备档案不是本轮读取范围，不能仅因仓库含相应目录就视为已验证或已获采集许可。
- [API 0.1](contracts/memory-api/README.md) 是 11 操作契约；[PI-1.6](contracts/identity/READ_API.md) 只验证两个已解析只读操作，没有 HTTP/raw JSON、真实登录或完整写入。

## 安全边界

不提交凭据、私人运行数据或大型模型文件；不采集不必要硬件标识；不默认上传完整会话/终端历史。不擅自创建资源、修改数据库/Auth/RLS/密钥、迁移或删除真实数据。费用、数据、资源、Ready/合并与部署分别审批；不推送 main，不改原 PR #4/#5。GitHub 只存源码、设计、合成测试及运维资料，不是记忆同步通道。

## 语言

面向用户自然语言默认使用简体中文；技术标识符、命令与原始错误保留原文。

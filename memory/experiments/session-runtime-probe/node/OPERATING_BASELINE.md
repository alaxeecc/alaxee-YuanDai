# 长期运行与完整成本：首轮可复核基线

> **续作收口（2026-11-17）：** 新的[第7节](#7-续作收口入口的受支持等价路径与恢复成本)已把入口／运行阻塞与数据库恢复成本具体化：不能从`getAll`、关闭URL normalization或名为raw的字段推出原拒绝规则等价；PITR还需另计约100美元／月。下方第1–6节完整保留首轮证据边界，不是本轮重新实测。仍不新增平台／恢复pilot，没有完整可部署或长期最优结论。

**状态：公开资料／用量算术已核；没有已选定、可部署或已证明长期最优的供应商。** 2026-11-17 UTC；承接 [HOSTING_PLAN §9](HOSTING_PLAN.md#long-term-hosting-decision)。本轮不是再写选型规则，而是补入固定官方资料、具体限制、算术与可执行决定边界。账号、项目、账单、真实数据和目标运行均未查询。

## 1. 先给结论：换函数托管不能解决全部长期风险

1. **当前不引入第三家平台，不恢复Vercel注册／连接／12次pilot，也不自动换Render。** 新增执行宿主没有解决现有免费数据库的低活动暂停、备份／恢复与组织级费用风险；不能只用“Node能跑”证明平台必要或最佳。
2. **保留标准Node作为当前实现基线，不选定其宿主。** 它已有真实本地HTTPS→原处理器→TLS PG的14/14证据，改写较少；原Worker当前适配器失败，同平台Edge所核Node兼容层也不满足原断言。这里只是在现有冻结实现与安全要求下保留有证据的执行方向，不是证明所有边缘原生路径永远不可行，也不授权新适配／删除检查。
3. **免费可作有条件的验证／早期个人使用候选，不能据现有证据承诺无人值守、长期不中断与灾难恢复目标均已满足。** 本轮查明的数据库暂停和备份差异是真实选型变量，不是要求付费的结论；付费也不会修复Worker TLS接口或自动通过整个恢复gate。
4. **本轮没有合格的最终供应商推荐。** 已排除“先注册再论证”“只算请求费”“用保活规避休眠”“付基础费即可算稳定”等推进方式。下一决策依据是完整安全／可靠性门槛与全链路成本，不是不断增加候选账号或重复局部测试。

这里的“一份权威PG＋一处应用执行层”只约束当前入口／应用职责，不宣称两项服务已覆盖独立治理、备份恢复、模型／语音和整个产品。未来采用新执行宿主还须交代旧入口的安全退役，不能默认长期并行维护两套；本轮不改动原Worker、PG或其他资源。

## 2. 新核到的官方运行／费用事实

以下引用为第6节固定版本的第一方公开资料，不是用户实际计划、部署版本或合同保证。Free／Pro均指相应计划条件；对原PG的Free风险以仍采用该计划为前提，**没有核实现有项目现在的套餐、是否暂停或实际备份库存**。金额均为公开USD标价参照，未计税／汇率、超额、附加项与其他产品，不构成扣费许可。

| 已核事实 | 对长期方案的影响与边界 |
|---|---|
| **Supabase Free低活动暂停**：在7天窗口活动不足时可暂停；即使有使用，也未必足以排除暂停。文档写明付费计划不因低活动自动暂停。暂停后平台恢复窗口写为1年。[S1](https://github.com/supabase/supabase/blob/d7ead91b9fb4de21a077cc31323fe6e7f34caceb/apps/docs/content/guides/platform/free-project-pausing.mdx#L6-L44) | 不是“每7天必停”，也不能承诺个人自然使用必不暂停；旅行／暂时不互动后的可用性必须考虑。不会照文档的保活示例部署定时伪请求，不查询或恢复现有项目。该1年是平台恢复窗口，不是本项目数据保留批准或已获恢复权限；不把付费不因低活动暂停扩大为不会因故障／账单等停服。 |
| **备份权益有差异**：Pro／Team／Enterprise提供每日备份；Pro可访问近7天。官方建议免费项目定期导出并保留异地备份。[S2](https://github.com/supabase/supabase/blob/d7ead91b9fb4de21a077cc31323fe6e7f34caceb/apps/docs/content/guides/platform/backups.mdx#L6-L36) | 不据此断言免费平台内部完全没有任何备份，但不能把它当已具备用户可用的托管每日恢复链。另行安排导出／受保护存放／密钥／验证恢复有权限、运维与成本，当前均未实施。供应商近7天备份不是用户正文保留7天的批准。 |
| **恢复不是在线无损操作**：数据库备份不含Storage对象正文、不含自定义角色密码；恢复过程项目不可访问。PITR为另行启用的付费计划附加项。[S2](https://github.com/supabase/supabase/blob/d7ead91b9fb4de21a077cc31323fe6e7f34caceb/apps/docs/content/guides/platform/backups.mdx#L28-L86) | 一份PG备份不等于所有对象／Secrets／权限及独立治理可恢复；不能把旧备份恢复成已撤权／已删除内容可重新服务。PI-1既有独立当前头、隔离及旧执行者排除门槛保留，不作真实备份、恢复或迁移。 |
| **Supabase按组织订阅**：同组织不能混用Free／Pro项目，配额按组织汇总。Free公开值含每项目500MB数据库、组织5GB出站、1GB对象存储与500,000次Edge函数调用等。[S3](https://github.com/supabase/supabase/blob/d7ead91b9fb4de21a077cc31323fe6e7f34caceb/apps/docs/content/guides/platform/billing-on-supabase.mdx#L18-L76) | 不能仅因一个项目需要不休眠就直接升级整个组织；可能影响其他项目费用。本轮不读组织库存／账单、不转移项目、不操作Start。未知本项目数据增长、连接与真实流量，不能从“小用户量”推出一定在免费配额内。 |
| **Pro公开起价25美元／月**：公开计划数据与定价组件写明包含一个Micro项目；FAQ说明付费组织10美元Compute credits、更多默认项目约10美元／月起按小时计。[S5](https://github.com/supabase/supabase/blob/d7ead91b9fb4de21a077cc31323fe6e7f34caceb/apps/docs/content/guides/platform/billing-faq.mdx#L41-L51) [S6](https://github.com/supabase/supabase/blob/d7ead91b9fb4de21a077cc31323fe6e7f34caceb/apps/www/components/Pricing/PricingPlans.tsx#L124-L136) [S7](https://github.com/supabase/supabase/blob/d7ead91b9fb4de21a077cc31323fe6e7f34caceb/packages/shared-data/plans.ts#L45-L68) | 25不是所有项目／附加项／超额的总封顶。付费套餐不自动成为本项目的可用性SLA；计划数据把Uptime SLAs列在Enterprise，Team另列支持SLAs，不能自行推导本项目合同保证。[S7](https://github.com/supabase/supabase/blob/d7ead91b9fb4de21a077cc31323fe6e7f34caceb/packages/shared-data/plans.ts#L70-L105) |
| **Free不收费用，不等于不受限制**；Pro Spend Cap只覆盖部分用量，不覆盖Compute、分支／副本、IPv4、PITR等。超限／公平使用限制可影响同组织多个项目。[S4](https://github.com/supabase/supabase/blob/d7ead91b9fb4de21a077cc31323fe6e7f34caceb/apps/docs/content/guides/platform/cost-control.mdx#L6-L65) [S5](https://github.com/supabase/supabase/blob/d7ead91b9fb4de21a077cc31323fe6e7f34caceb/apps/docs/content/guides/platform/billing-faq.mdx#L95-L145) | 免费成本门槛和持续可用性不是同一个门槛；Spend Cap也不是整张账单硬封顶。不会开关Spend Cap、创建附加项或为试通接受账单风险。 |
| **Workers Free公开为100,000请求／日、每调用10ms CPU**；Paid最低5美元／账户月，含10M请求／月及30M CPU ms／月，超额另计。Worker网络等待不计CPU。[C1](https://github.com/cloudflare/cloudflare-docs/blob/70104effd4fc45829b2dbabf929eae4f9d44ea9b/src/content/docs/workers/platform/pricing.mdx#L14-L42) [C2](https://github.com/cloudflare/cloudflare-docs/blob/70104effd4fc45829b2dbabf929eae4f9d44ea9b/src/content/docs/workers/platform/limits.mdx#L73-L88) | 请求少不意味着完整TLS／SCRAM／应用链能在10ms内完成；原完整链CPU仍未观察。5美元升级不修复不支持的TLS选项，也不是可用方案或费用申请。日额度不可按月均摊规避峰值。 |
| **Workers超额与花费控制也会影响可用性**：Free日额度超限可返回1027；zone route可fail-open或fail-closed，安全关键应fail-closed。当前公开页还列Workers spending limit会阻断新调用，并排除订阅费／其他产品。[C1](https://github.com/cloudflare/cloudflare-docs/blob/70104effd4fc45829b2dbabf929eae4f9d44ea9b/src/content/docs/workers/platform/pricing.mdx#L26-L30) [C2](https://github.com/cloudflare/cloudflare-docs/blob/70104effd4fc45829b2dbabf929eae4f9d44ea9b/src/content/docs/workers/platform/limits.mdx#L183-L194) | 这是第一方资料中的限定能力，未查账号适用性，也不是全产品／整账单封顶。不能用fail-open维持表面在线而绕过权限；zone-route说明不证明原workers.dev目标的实际配置。本轮不改任何路由或支出设置。 |

**关键推论：** 即使新的Node宿主完全免费、运行时合格，原PG仍可能因低活动或限额停止服务，独立备份／恢复仍有缺口。反过来，仅升级数据库也不会解决入口／TLS／原始输入证明。不能用一个局部变更宣称整个系统已能长期稳定运行。

### 2.1 把共用数据层剥开后，执行层路线如何取舍

下表复用 [HOSTING_PLAN §9.3](HOSTING_PLAN.md#93-当前可比较证据没有已满足全部门槛的长期方案)及[Node公开评估](README.md#3-有界运行层评估公开资料不是选型部署)的有界技术证据；Vercel／Render与Edge未在本轮新实测／重抓生产资料。上述PG免费运营风险对继续使用它们的所有执行路线都存在，不重复计成某一宿主独有的劣势。

| 路线 | 当前安全／可服务资格 | 执行层费用与可运营性 | 本轮取舍 |
|---|---|---|---|
| 原Worker＋PG | W07完整链失败；源级普通SCRAM候选不补齐受支持适配、CA／主机负例、托管版本与CPU证据 | 可避免新增供应商，但Free 10ms门槛未证；Paid5美元不修复接口。原部署／Secrets通道也未建立 | **不部署，不再据不完整原生通过数强推；尚不能排除所有支持路径** |
| 同平台Edge＋PG | 所核Node TLS兼容层不能满足当前pg断言；其他原生路径／生产入口等价未证 | 少一家供应商不免安全适配与运维成本；500,000调用额度不证明适用／持续可服务 | **不宣称“直接换Edge即可”，不为省供应商改协议** |
| 标准Node＋PG，Vercel候选 | 本地14/14是实现正证据；生产来源／raw-path与关键头次数、生命周期及保护通道未知 | 既有Hobby资料有用途／训练共享／额度门槛；用户注册受阻且原因未核。免费额不能抵消新增入口与账号维护成本 | **保留Node实现，但Vercel必要性及长期最佳未证，pilot继续暂停** |
| 标准Node＋PG，Render Free对照 | 一样缺生产入口／来源证明，不能原样部署direct-TLS库 | 既有公开资料有休眠／约一分钟启动／额度与超额条件；用户未接受此体验取舍 | **不因另一家注册难就替换；付费版也未被本轮证明合格** |

没有任何一行达到全部硬门槛，因此不存在可合法比较得出的“最佳可行赢家”。可确定的是：**服务端执行职责必要；新增第三家供应商的必要性未证明。** 当前最有证据的实现方向是标准Node，不是已证明哪家托管最优；先不新增平台是避免无依据依赖的决定，不是零成本生产架构已获证明。

## 3. 按三个场景拆完整成本，而不是猜一个“免费月费”

所有下列数值是**公开、合成的敏感性假设**，不是用户真实用量或对未来流量的预测，没有读取记忆／日志／设备。只是算术，不是负载、CPU、容量或费用实测；没有为这些数字放宽原配额与安全断言。

### A. 已批准但暂停的无数据库pilot

我方最多12次串行外部发送，原应用不启用、无数据库／模型／语音。当前实际0/12。若所有前置成立，才可能在相应免费额度内完成；12不包含互联网总到达、平台探测／内部执行或其他账户用量。不能据本轮未执行就保证账单为0；也不能把“注册成功”当恢复指令。

### B. 个人文字日用：一个可复算的工作点

假设30天、每天100轮交流、每轮4个应用API调用、每轮模型输入2,000 tokens／输出500 tokens：

| 项目 | 算式 | 结果／不能推出的结论 |
|---|---|---|
| 月交流轮数 | 30 × 100 | **3,000轮**；不是实际记录或配额 |
| 应用API请求 | 3,000 × 4 | **12,000／月，400／日**；只在请求这一维低于Workers Free 100,000／日，不证明账号总请求、CPU、内存、TLS或安全门槛合格 |
| 模型输入／输出 | 3,000 × 2,000／500 | **6M输入＋1.5M输出tokens／月**。若价格单位为美元／百万token，模型费为 `6 × P_in + 1.5 × P_out`；未选择供应商／模型／价格，不填0，不假定聊天订阅包括API |
| 20ms CPU敏感性例子 | 12,000 × 20ms | **240,000 CPU ms／月**；即使月量不大，20ms单调用也已高于Free 10ms。20ms是假设，不是本地Node或目标Worker测量；不能用月平均／网络等待不计CPU替代逐调用门槛 |
| 数据／出站／备份／治理 | 取决于记录增长、索引、协议流量、备份与保留／恢复设计 | **未知，不能据12,000请求换算成PG的500MB／5GB一定够用。** 不读取真实数据去补估计，不擅定保留天数或新增备份服务 |

只有执行、数据库、流量和其他组件都符合计划与权限，才有资格讨论免费；上述表没有证明任何托管组合当前可部署。

### C. 壁纸世界／语音：不要把动画帧当云请求

在B的假设上，额外假设每天20次确有必要的世界状态事件上云：增加 **600次／月，总12,600次**。这是敏感性示例，不是批准后台同步／世界模拟、定时轮询或保存全部世界／聊天历史；跨设备与治理仍须专门设计。渲染帧由未来授权客户端承担，不能为了动画每帧打后端。

若错误地按60fps全天向后端请求，30天是 `60 × 60 × 60 × 24 × 30 = 155,520,000次`，而不是几千次；这只用于否定无必要的架构成本，不是实施或压力测试配方。虚拟生活线也不能靠伪造已运行的后台事件实现。

语音再假设每天10分钟识别＋10分钟合成，则每月分别 **300分钟输入／300分钟输出**。若对应供应商确实按分钟收费，才可用 `300 × P_STT + 300 × P_TTS`；若按字符／token计价须另算，不能把单位混用。模型输入／输出与语音会叠加成本，免费托管不抵消它们。声音／模型尚未选择或调用，本轮不新增提供商。

### 汇总公式与公开标价的正确用途

`总月成本 = 执行层 + PG／存储 + 备份／独立恢复治理 + 出站流量 + 模型输入输出 + 语音 + 其他必要运维／税费`

| 假设的订阅参照，不是可部署组合 | 可核的公开基础数值 | 仍不能省略 |
|---|---|---|
| 原Workers Free＋原PG Free | 两项公开基础订阅为0，但实际适用／账户余量未核 | 当前TLS失败、10ms门槛／低活动暂停／容量／独立恢复、模型与其他成本 |
| Workers Free＋PG Pro | PG公开起价 **25美元／月** | 组织范围及附加费、Worker仍未通过，非批准升级／非25美元全包承诺 |
| Workers Paid＋PG Pro | 基础标价算术 **5＋25＝30美元／月起** | 不支持的接口不会因付5美元而修复；超额／其他产品／税费及所有安全／恢复缺口仍在。不是推荐购买的方案或最低可用总价 |
| 未选定的标准Node宿主＋原PG | `C_Node + C_PG`，当前不能将任意项当作已适用的0 | 不能用先前Vercel／Render候选公开事实代替实际权益／生产入口／费用证明；本轮不新报价或注册它们 |

这些数字揭示成本构成，**没有证明“30美元就是稳定系统最低价”**；市场最低价、具体可用组合、模型／语音和恢复设施成本仍未确定。不查其他项目／账单，不把当前“尽可能免费”解释为任何付费许可。

## 4. 用于后续比较的可靠性建议，不是已获批准的SLA

为了避免把“长期稳定”停留在口号，建议后续正式个人日用方案按以下**设计目标候选**作证据比较。本轮不修改契约／发布门槛、不作性能承诺，也不要求用户现在决定一堆技术参数：

- **端到端时间可用率以99.9%／30天作为讨论起点**，包括应用／数据库／必要认证依赖；若采用这一时间统计口径，总不可用预算为 **43.2分钟／30天**。这不是请求成功率换算、供应商SLA或本项目已测成绩；休眠／超额停服不能偷偷排除在外。
- **文字版记忆／控制API建议p95≤2秒，冷启动首个请求≤5秒**，不混入模型生成时间；须有实际目标链路／地区／负载证据后才能接受。此前Render约一分钟启动的公开对照与这项建议冲突，但本轮未重核其资料，不能由此推出所有免费或付费服务均不合格。
- **普通重启／重新部署不得丢失已确认的持久写入或复活已退休／删除内容。** 灾难恢复则建议为重要长期记忆按**RPO≤1小时／RTO≤4小时**评估成本和设施；只是有界比较起点，不是允许丢失一小时、用户数据保留政策或已准恢复。只有每日备份不足以独立证明这一RPO，付费PITR的公开说明也不补齐本项目独立治理与恢复许可。
- **不依赖用户每天进控制台或虚假保活；不因免费超额绕过授权来保持表面可用。** 确认停用／保留未知状态仍先于安全删除，但不把安全拒绝当高可用成绩。

这些候选数值的用途是让“随时能交流、先形成重要记忆闭环”有可比较的工程边界：99.9%不假装绝不中断；2／5秒把应用等待与模型生成拆开；1小时／4小时用来检验“只有每日备份”与更短灾难窗口的成本差异。它们不是从100轮／日就能推导的容量需求，也没有用户可接受损失／停机的实证。选定前仍需核实目标与成本；不能以未批准的数值反过来宣称必须买某套餐，或把恢复设计原先的安全门槛改成性能门槛。

这些目标尚未验收。当前四个本地报告都不是上述目标的实证；没有必要设施／预算依据时，只能报告不满足或未证明，不能宣称免费方案满足。若最终需要改变可靠性目标或产生费用，再用具体比较与影响提出实质决定，不擅自做取舍。

## 5. 可复核决定与下一步

| 决定 | 依据与当前边界 |
|---|---|
| **不继续开通Vercel，不默认换另一家** | 新宿主没有解决PG运营／恢复问题；入口等价和权益也未证明。原12次条件批准保留为暂停的单个小实验许可，不是长期平台选型；不转给其他平台／PG20槽 |
| **保留标准Node为实现方向，而不是重写协议适配某一家** | 原14/14本地链是已有正证据；不关主机／证书校验、不改channel-binding行为、不降低raw-path／重复头拒绝。原Worker W07和Edge源码限定问题保留 |
| **先补可操作性与完整费用缺口，再决定有无新平台必要** | 对入口来源／原始信息，只有第一方支持契约／生产对应及有界受保护观测可以补证；当前没有这些材料，不伪造context。对PG，先在不查账号／数据的范围收口不暂停／备份／独立恢复方案成本，不能把当前官方价目当已可用套餐 |
| **不重复旧suite，不以更多候选表替代技术收口** | 没有受支持等价路径或有价值新证据时直接记录阻塞。若必须改变现有安全等价要求、存储协议或引入其他服务，应给一个具体取舍，而不是自动动云或让用户连续注册 |

### 5.1 维护和退出：当前倾向Node的可检验理由，不是已完成迁移

- **实现可携带性：** Node方向已有原处理器／PG／持久协议的本地链，预期把供应商差异限制在可信bootstrap／入口适配／构建配置；不是“任何Node宿主都能原样部署”。边缘原生路线若需要新的传输／认证适配，须先证明等价，当前没有可量化维护报价或全市场结论。不引入平台SDK作为记忆权威或默认第二套数据存储。
- **更新与账号运维：** 无论用哪家，运行时／依赖更新、免费权益变化、账号找回和权限轮换都要有受支持流程。先前Vercel资料只固定Node major、minor／patch会更新；当前不能承诺精确版本长年不变。本轮不新建更新／监控服务；未来须用版本来源和必要合成回归后再服务，不能因代码曾14/14就永久免检。
- **更换执行宿主：** 后续若获准，可先在不开放应用服务的状态核新部署来源、原始输入、秘密作用域及PG链；切换服务前必须停止旧入口并有权威隔离／旧执行者排除依据，不能为无缝切换双开旧权威。未知请求／提交保留，不把DNS切换、进程退出或观察器关闭当全局静止。目标是可替换的一处执行职责，不是长期两套入口或把未决状态搬家后假装消失；本轮不因此运行任何平台或PG验证。
- **更换／恢复数据平台：** 标准PostgreSQL有利于数据可导出，但Auth、角色密码、Storage对象、密钥和独立当前治理不是一个dump自动覆盖。须在另获授权后验证完整受保护导出／恢复与删除屏障，不能把旧备份当现行权限、把最小防复活标记送回模型，或复制第二份可独立服务的记忆来降低锁定。当前导出、迁移与恢复均0，退出成本仍包括人工、存放和验证，不能记为0。

### 5.2 下一技术收口和停止条件

下一只针对**当前入口／运行路径的受支持等价证明**与**原PG不暂停／备份恢复的完整成本**两个实际阻塞；不扩成无限供应商列表。最终部署推荐需要硬门槛通过；有价值的小实验则可在明确缺证项、现有替代对照、前置与失败停点后论证，不能冒充“实验前已证明长期赢家”。

若限定公开／代码依据能建立受支持的入口契约与生产对应，仅剩有界观察问题，才重新说明原已批pilot是否仍有必要及价值，并逐项满足原条件；不重复索取同一许可，也不凭账号成功自动恢复。若不能建立等价路径，则直接报告具体不支持／未提供证据的阻塞，不用更多本地分数或偷偷降低断言试通。任何新权限／资源／安全取舍／费用仍须相应决定，本轮没有触发。

**当前用户没有平台操作任务。** 本轮无项目／账号／账单／Secrets／真实Auth或数据查询，无部署／目标HTTP／SQL、备份／恢复、依赖安装、运行suite或费用；仅GitHub公开文件读取、标准库算术与文档核对。源审不是托管版本或供应链审计。原预算云端0/12、Worker0/20，真实Auth／业务／记忆／恢复、PI-1验收与PI-2仍未放行；产品目标仍是同一位伙伴与优先壁纸式世界。

## 6. 固定来源与实际核对

以 `2026-11-17T23:59:59Z` 为明确源码日期截点，通过GitHub commits API选取：

- Cloudflare docs：`70104effd4fc45829b2dbabf929eae4f9d44ea9b`，committer `2026-11-17T22:09:22Z`。
- Supabase：`d7ead91b9fb4de21a077cc31323fe6e7f34caceb`，committer `2026-11-17T22:58:49Z`。

截点不是“正在运行的精确版本／合同生效版本”证明。经3个精确目录发现具名文件，不递归抓仓；下列 **9文件／98,459 bytes** 全部base64解码、校验size、重算Git blob SHA-1与SHA-256，仅读关联内容。未把MDX／TSX／TS作为程序执行、安装或保存副本，不抓账单／用户数据／文档示例中的管理API。第2节的引用行范围也是本轮结论的证据范围，未审读完整供应商条款／全部产品。

| ID | 固定仓库内路径 | bytes／Git blob SHA-1 |
|---|---|---|
| C1 | `cloudflare/cloudflare-docs`：`src/content/docs/workers/platform/pricing.mdx` | 19069／`db0bd0777f56fb84a614a8c5204436490b055f56` |
| C2 | 同上：`src/content/docs/workers/platform/limits.mdx` | 23664／`6f532feebefd98cf08e7224a833212401866a567` |
| S1 | `supabase/supabase`：`apps/docs/content/guides/platform/free-project-pausing.mdx` | 2585／`a42a780cea66db80fdb7d2d35a5d7fa6307daf4e` |
| S2 | 同上：`apps/docs/content/guides/platform/backups.mdx` | 9028／`57c1b27440c845672c1a39d5fd7f1d89c0197680` |
| S3 | 同上：`apps/docs/content/guides/platform/billing-on-supabase.mdx` | 7007／`6db95a3c06bcf9f5355918a2850489459eaed737` |
| S4 | 同上：`apps/docs/content/guides/platform/cost-control.mdx` | 4271／`580e67fcb77a478e73d7672eb2ad00cfad2f47db` |
| S5 | 同上：`apps/docs/content/guides/platform/billing-faq.mdx` | 20252／`6e94422b657e38771bec84fc503e7646724e70e5` |
| S6 | 同上：`apps/www/components/Pricing/PricingPlans.tsx` | 9201／`4b9f0f923f21de8e5379b0360f8afaa13a4afe93` |
| S7 | 同上：`packages/shared-data/plans.ts` | 3382／`2430a81bc1fe986a57950380e14a1e178138070f` |

S6第7行导入S7、第124–136行消费价格及首项目说明，补齐“计划数据→定价组件”的公开来源关系；不据此保证线上网页／用户合同逐字一致。完整文件摘要只标识读到的公开字节，不是全文件每个功能已审计。

实际执行内存Node标准库断言，结果 `OPERATING_BASELINE_ARITHMETIC_PASS_NOT_A_RUNTIME_TEST`：3,000轮／12,000应用请求、6M／1.5M tokens、600世界事件／总12,600请求、输入／输出语音各300分钟、错误逐帧架构155,520,000请求、20ms假设240,000 CPU ms、99.9%时间口径43.2分钟及9源文件98,459bytes求和均匹配。没有生成新的运行时通过报告、不重跑或改写任何旧报告。完整交付与冻结核对见 [PROJECT_STATE](../../../PROJECT_STATE.md)。

## 7. 续作收口：入口的受支持等价路径与恢复成本

本节承接用户再次“继续”，只收口第5.2节两项具体阻塞：**现有入口／运行路径是否能保持原拒绝规则，以及原数据库不因低活动暂停／可恢复的具体成本**。复用相同2026-11-17源码截点，新增10份具名官方文件／185,343bytes，另复核原S2备份文件9,028bytes的关联片段，共11文件／194,371bytes；不是实测、账号回读、供应商实际生产版本或全市场最优证明。没有新增报告文件／实现工程／云端调用。

### 7.1 先核仓库真正要求什么，不额外发明“所有HTTP字节都不能变”

- [原Node入口](listener.mjs)要求直接可信TLS、精确`req.url`／Host、实际交付`rawHeaders`中的关键头不得重复；正文与响应另有上界。这里要保留的是**能执行这些拒绝的证据或等价上游强制拒绝**，不是要求所有头大小写／空格或整段TLS wire逐字不变。代理并非天然不安全；但规范化后的字符串不能自动充作之前的出现次数或原始path证明。
- [原PG适配器](../src/database.mjs)显式要求配置CA／`rejectUnauthorized`、真实主机验证callback恰好一次及真实授权状态；错主机反例也走这条校验。原生socket握手或普通SCRAM源级候选不替代这个完整链，不能伪造callback／证书或删除观察断言。本轮不改源码、协议或选项，不重跑W07／本地Node14/14。
- [已批pilot](../ingress-pilot/README.md)只提供有条件、最多12次的无数据库观察许可；它不授权忽略信息丢失。样本通过不能证明未观察路径永不规范化或不存在旧实例，故仍先要可信支持契约／生产对应，再判断有限观察是否有价值。

### 7.2 入口公开依据：有上游能力线索，但没有现有origin的等价证明

| 已核第一方资料 | 能证明什么 | 为什么仍不能直接接原应用 |
|---|---|---|
| Workers [Headers API](https://github.com/cloudflare/cloudflare-docs/blob/70104effd4fc45829b2dbabf929eae4f9d44ea9b/src/content/docs/workers/runtime-apis/headers.mdx#L13-L44)：多值头通常合并成逗号分隔字符串，`getAll`只支持`Set-Cookie`，其他名称会抛错 | `getAll('Cookie')`不是取回请求头出现次数的受支持办法；`Set-Cookie`是响应侧特殊情况 | `Headers.get`／`entries`读到的值不是原关键头次数凭据。合并值有时可保守拒绝，但不能把它当所有上游关键头都保留／被拒绝的完整证明；本轮不以新解析器取代原断言 |
| Workers [Request.url](https://github.com/cloudflare/cloudflare-docs/blob/70104effd4fc45829b2dbabf929eae4f9d44ea9b/src/content/docs/workers/runtime-apis/request.mdx#L272-L274)仅说明包含请求URL；[normalization总览](https://github.com/cloudflare/cloudflare-docs/blob/70104effd4fc45829b2dbabf929eae4f9d44ea9b/src/content/docs/rules/normalization/index.mdx#L13-L21)说明代理存在不可关闭的基础规范化（例：合并相邻斜杠） | 仅凭`url`字段或“关闭zone URL normalization”不能推出经过代理的原始path保证 | Node本地本会拒绝的非规范路径，若在应用前变成规范路径，下游相等检查不能重建原值。这里是公开契约限制／缺证，不是声称已向现有Worker发送并观察了这种请求 |
| [settings](https://github.com/cloudflare/cloudflare-docs/blob/70104effd4fc45829b2dbabf929eae4f9d44ea9b/src/content/docs/rules/normalization/settings.mdx#L23-L41)区分incoming与to-origin设置；[how-it-works](https://github.com/cloudflare/cloudflare-docs/blob/70104effd4fc45829b2dbabf929eae4f9d44ea9b/src/content/docs/rules/normalization/how-it-works.mdx#L27-L48)列解码、dot segments和slash处理 | “转到origin时不改”不等于“进入Worker前从未处理”；需要看具体阶段和前序处理 | 本轮不读zone配置／改开关／DNS，也不把某一公开默认值当用户实际配置。原始输入保证必须在丢失前成立，不靠下游再设标记补证 |
| Rules字段源 [http.request.headers](https://github.com/cloudflare/cloudflare-docs/blob/70104effd4fc45829b2dbabf929eae4f9d44ea9b/src/content/fields/index.yaml#L2127-L2165)为`Map<Array<String>>`，重复头按出现顺序保留；数量过多会截断并设置`headers.truncated` | **不能一概说Cloudflare所有上游都没有重复头信息。** Rules层确有实现上游拒绝的能力线索 | 这不是Worker Headers接口，也不是现有origin已安装且不可绕过的规则。还须证明权限／计划、完整覆盖所有入口和关键头、截断时拒绝及与部署对应；没有配置／验证任何规则 |
| 同一源的 [raw.http.request.uri.path](https://github.com/cloudflare/cloudflare-docs/blob/70104effd4fc45829b2dbabf929eae4f9d44ea9b/src/content/fields/index.yaml#L430-L438)虽不受先前规则变换，仍注明可包含HTTP server基础规范化且未来可变 | 名为raw也不保证取得网络最初的path；不是原始request-target的无条件逐字承诺 | 因而不能仅加一个raw字段比较就宣布原非规范path拒绝等价；没有足够契约覆盖丢失前的拒绝就保持阻塞，不发明自签来源头或假context |
| [workers.dev](https://github.com/cloudflare/cloudflare-docs/blob/70104effd4fc45829b2dbabf929eae4f9d44ea9b/src/content/docs/workers/configuration/routing/workers-dev.mdx#L11-L40)文档将其面向非业务关键的个人／hobby用途，并说明厂商管理zone与自有zone的区别 | 官方建议生产使用route／custom domain；自有zone操作不能无依据当作覆盖厂商zone。文档中的Access保护也不等于raw输入证明 | 这不是禁止所有个人日用，更不是现有账号／入口状态回读。所读资料没有提供把上述完整等价保证套到现有origin的证据；不自动新增域名、Access服务／规则或修改原入口，不实施文档中的绕行建议 |

**收口判断：** 仅更换Worker的TLS API、改用Web Request、设置一个转发头，或把请求再送到标准Node，都没有补齐入口证明。当前能够保留的正证据仍是本地直接TLS Node实现。现有Worker／同平台Edge未被证明全部永不可行，Vercel生产bridge的旧缺口也未因本轮而解决；没有从“未取得保证”偷换成供应商漏洞／全平台不安全。**现阶段12次pilot不能代替缺失契约，因此不恢复。**

### 7.3 数据库恢复费用补齐：不暂停、备份频率、独立治理是三件事

公开来源链已补齐： [PITR用量文档](https://github.com/supabase/supabase/blob/d7ead91b9fb4de21a077cc31323fe6e7f34caceb/apps/docs/content/guides/platform/manage-your-usage/point-in-time-recovery.mdx#L6-L52)按项目启用小时收费、部分小时按整小时、且不受Spend Cap覆盖；其第37行和原备份文档第136行都引用同一[定价partial](https://github.com/supabase/supabase/blob/d7ead91b9fb4de21a077cc31323fe6e7f34caceb/apps/docs/content/_partials/billing/pricing/pricing_pitr.mdx#L1-L11)。这不是执行其中的控制台／管理示例。

| 方案层次，仅公开条件比较 | 已核费用／能力 | 尚不能声称的结果 |
|---|---|---|
| Free＋合法导出／受保护异地备份设计 | Free无基础订阅收费；原S2建议导出／异地备份。导出执行、存放、密钥／治理和验证恢复成本仍未知 | 不承诺不会低活动暂停，也不能把未来定时导出当保证不休眠的保活手段。不依赖用户每天进控制台；本轮没有导出／备份动作 |
| Pro＋首Micro＋每日备份 | 首轮公开起价25美元／月参照；去除低活动暂停，近7天日备权益 | 付费非全故障／账单限制保证；日备不能独立证明上一轮仅建议的RPO≤1小时。独立治理／对象正文／密钥恢复仍另有缺口 |
| Pro＋首Micro＋7天窗口PITR | 最低所列PITR档为 **0.137美元／启用小时，约100美元／月**，是计划之外的附加费用，不是25美元已含 | 7天是供应商可回溯窗口，不是批准正文保留7天或启用PITR。只有满足订阅、compute／credits与实际权益条件，才有资格讨论这条费用公式，不能把它当全项目最低成本／推荐购买 |

[Compute用量文档](https://github.com/supabase/supabase/blob/d7ead91b9fb4de21a077cc31323fe6e7f34caceb/apps/docs/content/guides/platform/manage-your-usage/compute.mdx#L41-L66)列Micro为0.01344美元／小时，付费组织每月10美元credits只抵Compute；它是组织总额度，不是每项目各送10美元。**仅假设一个Micro项目、credits未被其他项目使用、PITR全程启用H个计费小时且无其他用量**：

`C_DB = 25 + max(0, 0.01344 × H − 10) + 0.137 × H` 美元。

| 假设计费小时H（不是本月实际账单） | Micro Compute／credits前 | 7天PITR附加项 | 此假设下订阅＋Compute净额＋PITR |
|---|---|---|---|
| 720 | 9.6768美元，低于10美元credits | 98.64美元 | **123.64美元** |
| 730 | 9.8112美元，低于credits | 100.01美元 | **125.01美元** |
| 744 | 9.99936美元，低于credits | 101.928美元 | **约126.93美元**（按两位小数展示） |

费用示例的计费／显示取整不能当实际发票；有其他项目、compute规格、部分小时或附加项时须重新汇总，未计超额／税／执行宿主／独立恢复治理／模型／语音。官方PITR账单示例采用Small、约730小时，按近似价列 `25＋15＋100−10＝130美元`；这是所选规格的示例，**不是至少必须Small／130美元**。原[S2备份文档](https://github.com/supabase/supabase/blob/d7ead91b9fb4de21a077cc31323fe6e7f34caceb/apps/docs/content/guides/platform/backups.mdx#L80-L105)写明所有compute规格可用PITR；本轮没有据示例暗增规格要求，也不保证实际项目立即具备相同权益。

还须分清三个恢复概念：

1. **RPO／RTO不是保留窗口。** 7天窗口不等于允许丢7天；同一S2第99行的两分钟RPO是供应商WAL归档说明，不是本项目已测或承诺值；恢复仍有停机，RTO未测。先前1小时／4小时只是成本比较建议，不能反过来制造“必须买PITR”的新批准门槛。
2. **PITR不是额外再送一条独立日备链。** S2第105行说明启用PITR后不再做原Daily Backups；不能重复计算独立冗余。离开平台可用的受保护导出、Storage对象／角色密码与密钥处理仍须设计／另获授权验证。
3. **PITR也不是独立当前治理。** 平台内旧快照不能证明今天的删除／撤权、当前头与旧执行者排除；付费恢复粒度不补齐原PI-1 gate。其他合法备份设计可能成本更低，本轮未证明或实施，所以不能宣称约125美元是全市场稳定运行最低价或唯一必要方案。

### 7.4 当前决定与真正停止点

- **不新增平台，不升级、不启用PITR／导出／规则／域名，不恢复Vercel注册或pilot。** 现有供应商可保留为受限候选，但没有当前可部署、费用全已知、通过全部门槛的赢家。
- **入口／运行阻塞已具体化：** 须有绑定实际origin／部署、覆盖所有可达入口的受支持前置拒绝或保留依据，以及未削弱原CA／主机／channel-binding的完整PG路径。请求字段名称、一般反向代理支持或小样本都不够；没有该证明就不能靠原库拼一个生产适配器。本轮不改断言或部署试通。
- **数据库侧的公开费用缺口已补到条件公式，不假装运维缺口也完成。** Pro去除低活动自动暂停、每日备份、PITR和独立恢复治理分列；实际组织／计划／余量、导出设施及可恢复性未核，完整项目成本仍未知。下一实质方案应先说明需要哪一档恢复能力及最低必要设施，而不是默认购买附加项或读其他项目／账单。
- **本轮公开核对到此收口，不扩张供应商清单或重复相同局部实验。** 后续云端执行受上述外部保证／完整受支持方案阻塞；若必须改变原入口拒绝语义、资源边界或可靠性／费用取舍，需先交付一个具体方案与影响，不能用“继续”代为决定，也不把证明责任交给用户。当前没有需要用户注册／连接／提供凭据或操作控制台的任务。

仍无账号／私有资源／账单／Secrets／真实Auth或记忆读取，无目标HTTP／SQL／上传／部署／资源／费用动作；云端0/12、原Worker0/20，原条件批准保留、不转移／重复申请。源审／算术与后续文档核对不叫运行时通过、独立安全审计或长期可用性认证；原报告和绑定输入不变，真实服务、PI-1验收与PI-2未放行。

### 7.5 本节新增来源与实际核对

以下C3–C9均固定到Cloudflare docs `70104effd4fc45829b2dbabf929eae4f9d44ea9b`，S8–S10固定到Supabase `d7ead91b9fb4de21a077cc31323fe6e7f34caceb`。**10新文件185,343bytes**均核size／Git blob SHA-1并计算SHA-256，只审读本节引用关联片段；再核原S2备份9,028bytes的同一SHA-256及80–148行，本轮共11文件194,371bytes。完整文件摘要只标识字节，不是字段库全部2,584行、SDK或合同已审计；源文件未落盘／执行／安装。

| ID | 仓库内路径 | bytes／Git blob SHA-1 |
|---|---|---|
| C3 | `src/content/docs/workers/runtime-apis/headers.mdx` | 4957／`5fd387aafea782c834f3e7909bf5079fb3722f25` |
| C4 | `src/content/docs/workers/runtime-apis/request.mdx` | 27603／`9eada6060dc77c822fcc720fbe479e83041f77b4` |
| C5 | `src/content/docs/rules/normalization/index.mdx` | 2154／`6ff9f2e4646a0e0a61221edf5657c83241b34114` |
| C6 | `src/content/docs/rules/normalization/how-it-works.mdx` | 2490／`c84d4e3094e5d82b911d2c75c681f3e1838fbe98` |
| C7 | `src/content/docs/rules/normalization/settings.mdx` | 1524／`5caa0fb2aa550f77e84cf650e2eef9af9786f9fb` |
| C8 | `src/content/docs/workers/configuration/routing/workers-dev.mdx` | 6749／`c49ba9c210a2bce7a91562e642f3fa39784dc5ed` |
| C9 | `src/content/fields/index.yaml` | 124738／`92ffe405b8e05636a7f191c29108758e7c332a58` |
| S8 | `apps/docs/content/guides/platform/manage-your-usage/point-in-time-recovery.mdx` | 4716／`08fe4cd304efd12c69227264e0ae042b2afdf901` |
| S9 | `apps/docs/content/guides/platform/manage-your-usage/compute.mdx` | 9608／`f42df41fdff2fcf218a82e6af12f7cf93244b31a` |
| S10 | `apps/docs/content/_partials/billing/pricing/pricing_pitr.mdx` | 804／`de2257a4df97c9dae259a34b1dbab1b354eca2d9` |

公开路径发现有一次猜测的reference路径404、一次本地目录筛选断言失败，随后按真实目录定位`src/content/fields/index.yaml`并核同一固定ref；没有拿404／筛选失败当平台不支持的证据，没有扫描账号／日志或使用新权限。

实际仅内存标准库算术 `ENTRY_RECOVERY_COST_ARITHMETIC_PASS_NOT_A_RUNTIME_TEST`通过：720／730／744小时条件公式分别123.64／125.01／126.928美元（末项展示126.93），官方近似Small示例130美元、10新／11含复用源文件bytes求和匹配。不生成新运行报告，不重跑任何旧suite；有限文档／冻结核对及当前分支Draft交付见 [PROJECT_STATE](../../../PROJECT_STATE.md)。

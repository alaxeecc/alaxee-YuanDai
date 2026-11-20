# 本轮实现自审与阻塞交付记录

2026-11-17 UTC。范围仅[已批准的 §8.10](../../docs/architecture/PI_1_3_IDENTITY_CONTROL.md#synthetic-session-runtime-plan)；Agent 自审，不是独立安全审计或整体 PI-1 验收。对照对象为本目录源文件、SQL、固定依赖／公开源码片段及[绑定输入的本地报告](verification/local-validation.json)，没有读取目标配置／日志／真实账号或记忆。

## 审查结果

| 检查面 | 实现／修正与本地证据 | 不能外推为 |
|---|---|---|
| 旧句柄永久退休 | `reserve` 的已确认事务先移除 active lookup，才解密／合成交换；`sealed` 再提交／`publish` 分离。SQL 检查约束禁止 retired lookup 成为 active 或 candidate；operation、phase、version 都须匹配。N07／N08／N09 | 生产登录／提供商 exactly-once 或可恢复会话 |
| 跨进程竞争与完整排空 | 固定配方的 20 个 handler 均为新 Node 子进程，仅本轮回环 PG；唯一并发对用 `allSettled`，两方都退出才继续／清理；1 方发布／1 方封闭、单 handler 1 连接、0 fetch。N07／N13 | 实际 workerd 跨实例／共享事务池通过；计时也不是 CPU 证明 |
| 未知提交 | reserve、save commit／rollback、publish 的 ACK 故意隐藏；响应丢失为应用层抑制。未决不抢占、不超时清除、不恢复旧句柄；未知 admission 不能被 catch 当成未开始，N14 验证保留 open call、无交换／complete，090 保留、091 拒绝删除 | 自然网络／断电故障已测；应用层 503 不是网络丢包 |
| 持久提交及空控制记录 | 检查 fsync／full_page_writes、logged 表；initialize／guard 及迁移事务强制 transaction-local synchronous_commit=on。修复 control 不存在／NULL run 的三值逻辑拒绝；N02 将本地新角色默认 off，验证事务内 on、事务外恢复 off，不靠连接状态 | 已验证磁盘／副本／故障域耐久性 |
| 权限及 RLS | 非 superuser 维护安装，仅新角色成员管理；runtime 非 owner／无成员／无 DDL 或直接表权；固定 search_path 的具名入口、默认 PUBLIC EXECUTE 撤销，三表 FORCE RLS。N01–N04／N10 | 目标当前权限合格，或任意既有 definer／扩展均经审计 |
| PUBLIC 继承权限 | 默认 PUBLIC TEMP 的负例先拒绝且无部分角色；正例仅修本轮自有新库。目标 PUBLIC TEMP／Schema CREATE 若存在必须停，不自动改已有 ACL，也不先试宽权登录。N01／N02 | 目标缺项已修复／获准扩大预检；目标本轮未查询 |
| 请求、加密与输出 | 规范 32-byte body／1 秒读取上界、固定 origin／run／step MAC；公共请求 503、不连接；AEAD run/case/version AAD、加密／查找／控制三 key 分离；闭合 SQL／诊断词表，不输出凭据或材料。N05／N06／N07／N09，workerd 仅 W05 的实际 HTTP 边界检查 | 产品 Cookie、成熟 PKCE、Auth 当前性或独立治理已实现 |
| 停用／删除 | 090 具名锁屏障／禁用／撤九入口／NOLOGIN，保留未决；091 必须真实外部静止、无 open call，具名 RESTRICT；标志非权威，不 CASCADE／DROP OWNED。N12–N14 | 只设置 GUC 就安全，或能自动删除已部署 Worker 的未知请求 |
| 依赖 | 新项目固定 pg／Miniflare／workerd；初次 registry 扫描 3 high 包条目，以精确 undici／sharp overrides 修复至 0；不 audit fix／降级／改旧锁。审计快照绑定新 lock SHA | 供应链、打包原生二进制或完整依赖代码均安全 |

## 保留的阻塞，不改验收标准

1. **B01：Worker TLS。** Node 的可信／不可信 CA 及主机反例通过；本地 workerd W07 第 1 槽在 `checkServerIdentity` 选项拒绝，实际 callback 0 次。固定公开源码[证据](verification/runtime-tls-blocker.json)支持该具体不兼容，不足以断言所有原生路径不安全。没有删除回调、关闭抛错标志、接受 authorized 单值、回退未验证 transport／旧 runtime、自写 TLS 或新增网关。**当前不可部署。**
2. **B02：云端执行门禁。** 无获准代办 Cloudflare／Secrets 通道、实际免费权益／预算及目标运行／池／CPU 证据。目标 SQL／Secrets／部署／HTTP 均 0，现有空入口未探测／修改；无本轮云端残留。20 次预算尚未开始，不将 SQL 账本视为独立 HTTP 到达上限，当前也不交付可绕过 B01 的云端 runner。
3. **范围外仍阻塞。** 真实 Auth／当前性／Console 参数、Owner／Actor／Grant／最终治理 gate、业务／记忆与恢复均未验收，不能借此开启；不重做已消耗的 Auth 目录预检或旧 suite。

最终 `npm test`：**20 passed／1 failed／6 not run，exit 1**，`acceptance_passed=false`。N01–N14 通过；W01–W06 是准备／权限／公共拒绝混合检查，部分在 Node 宿主；W07 真正 workerd TLS 失败，W08–W13 未运行。本地 3 个自有 PG、全部 workerd／20 个 Node handler 与私有临时材料的清理有最终报告确认。没有把已知阻塞改成成功／跳过，也没有将本地生命周期证明当成云端静止证明。

## 原生路径续作与证据边界

同一已批 §8.10 内新增默认原生 STARTTLS 的独立本地补充，不另建离线状态模型或 PI-1.24。应用源／SQL、manifest／lock、兼容日期与原失败断言未改；`test/cluster.mjs` 仅新增可选 DNS-only 证书夹具，默认行为通过主配方重跑检查。

| 检查面 | 本次结果／修正 |
|---|---|
| 真实加密 I/O | T01 可信 CA＋`localhost` 取得加密 AuthenticationSASL 挑战；仅 SSLRequest 后固定合成 StartupMessage，无认证响应、密码或 SQL。T02 无关 CA 和 T03 同一 PG 的 IP 缺 SAN 均无挑战 |
| 防止假阳性 | 最初仅观察 `opened` 不合格：它在可信和两种错误证书 case 都兑现。补上真实 I/O，仍不把一般闭流当证书拒绝。Worker 可见错误保留 `unclassified`；只有该 case 独占 workerd 的明确原生 issuer／hostname reason 可确认反例，不谎称 JS 得到这些细节 |
| 输出与分类 | stderr 仅 8192 字符内存环，不保存／打印原文；仅两个原生证书类别可入报告。8 个分类控制排除拒连、超时、未实现选项、无原生来源和混合冲突证据。失败输出也只用闭合 code／type／mentions，不保留路径／堆栈／生成秘密 |
| 启动修正 | Miniflare network allowlist 必须是 `127.0.0.1/32`，裸 IP 不是合法 CIDR；空 POST 可呈现为 body stream，改为有界读取并确认空。这两项曾阻塞夹具，均不算证书反例证据 |
| 独立报告 | [native-tls-validation.json](verification/native-tls-validation.json)：3 passed／0 failed／0 not run，exit 0；8 个 reason 分类控制另记，不累加主配方或目标 20 次。9 输入指纹、7 固定版本、3 个驱动文件大小／SHA-256 及既有 lock-bound 审计 gate；应用／云端验收仍 false |
| 应用回归（前次结果复用） | `f843f34` 交付前使用隔离 HOME、两个独立 0600 空 npm 配置和 offline／ignore-scripts 执行 `npm test`：**20 passed／1 failed／6 not run，exit 1**。本次续作核对其 19 输入均未改变，未重复运行或重写该报告；bundle 仍为原 209077 bytes／原 SHA-256。W07 connect／identity 0／`checkServerIdentity` 受阻，W08–W13 未运行 |
| 本次与早期清理分开 | 最终补充 PG／3 个 workerd／runner HOME 和主配方的 3 个 PG／20 个新 Node handler／workerd／runner HOME 均有本次退出／移除确认；npm 外层 HOME 也已移除。较早 3 次启动失败的 `cleanup=false` 不被追写成通过：另行确认当前 UID 下本新工程精确 workerd／postgres 二进制存活数 0，再核这 3 个保留 HOME 的精确名字形状、创建时间、UID／权限、inode／dev 与 0600 所有权标记，只删除该精确集合。未读其他进程命令行／环境，未 broad kill／按前缀清整个目录，也没有云端清理调用 |

[公开审查记录](verification/native-tls-source-review.json)明确以 2026-11-17 为源码审查截点，不再用会话日期推断另一个 tag 是否可选；该较新 tag 仅有 metadata、源码未检查／未安装／未执行，不声称已排除其未来修复。已核截点源码仍未建立受支持的 `checkServerIdentity`／peer-certificate 路径；驱动文件另列大小和 SHA-256。原生 Socket API 没有本次可证明的等价 peer-certificate／channel-binding 能力；pg 在提供 PLUS 时选择它并需要实际证书。**该要求限于 PLUS 分支，不能扩大为所有共享池不可行。** 本次另做下述实际起始选择函数控制，但没有运行 Client 或完整 SCRAM 交换。 未关闭现有 channel-binding 设置、降级、伪造证书或静默切换 transport。自有本地 trust store 不证明托管 CA／主机校验、共享池或 CPU／免费权益。

## 机制协商续作与结论修正

纠正把 `enableChannelBinding=true` 近似视为 require-PLUS 的过宽停点。现代码和 pg 8.23.1 从未强制 PLUS：只提供普通 SCRAM 时仍传 truthy stream，以 GS2 `y,,` 协商；这不等于已完成通道绑定。提供 PLUS 时优先选择它，没有真实 peer certificate 就拒绝，不能 catch 后重选普通机制。应用选项、TLS／权限断言、构建／SQL／lock 和主报告均未改，也没有替代协议实现或认证代理。

- **真实本地 I/O：** 原生 Worker 不再只读 9 字节头，改读完整、有界 AuthenticationSASL 帧；≤4096 bytes、整体 3 秒、只报告两种闭合机制名。本轮 T01 实际获得 `[PLUS, SCRAM]`；T02／T03 没有挑战或机制列表。将真实 T01 列表交给已安装驱动函数，得到 `peer_certificate_required`，发生在生成认证响应之前，不冒称 PG Client 认证尝试。
- **真实依赖函数而非新模型：** D01–D04 调用已核 SHA-256 的 `pg/lib/crypto/sasl.js` 的实际 `startSession`。opaque truthy stand-in 没有证书接口，不是 TLS socket；普通-only 产生 GS2 y、普通在前＋PLUS 在后仍明确拒绝、PLUS-only 拒绝、未知机制拒绝，**4/4**。未发认证响应／密码／SQL，不输出生成的 nonce／初始响应；不是完整认证、Node-to-pool 或 workerd PG 配方通过。
- **公开池源码候选：** Supavisor `v2.10.1`／`83ca93e1f463f37ff7882aaa87f810a0de5ef9cc` 的 5 文件已重算大小／Git blob。SCRAM 分支只广告普通 SCRAM，解码接受 y 并用于签名 transcript；但 TLS 路径也可由租户 feature flag 选择其他认证方式。未安装／启动／执行该服务，未观察目标版本或机制，未读目标配置。只能说明条件兼容候选，不证明实际托管配置／认证或完整安全性。
- **本轮执行：** README 所列 sanitized `node verify-native-tls.mjs` **exit 0，TLS 3 passed／0 failed／0 not run**，驱动函数 4 控制及原因分类 8 控制分开记录；9 输入指纹，应用／云端验收仍 false。补充 PG 停止、3 个 workerd 销毁、私有 HOME 移除已确认。本轮未重跑主配方、旧 suite 或先前残留清理；原主报告 20／1／6 的 19 输入保持有效。

实际目标机制只能包含在同一受保护、最多 20 次／单 handler 一条连接的已批配方里观察；不能另加握手探测、重复已消费 Auth 目录 Act 或读混合配置。当前受支持 CA／主机校验语义、完整 workerd PG 适配、通道／免费预算／池／CPU 门禁仍未通过；不能把源级普通 SCRAM 候选视为这些证据，也不关闭选项、过滤 PLUS、伪造证书或切成其他认证方式以变绿。

## 已批 Node HTTPS 变体自审

用户在 `runtime_adjustment_plan → approve_local_node` 明确批准执行层的**仅本地适配与免费托管公开评估**；不是再次申请原 §8.10，也不批准新资源／秘密访问／部署。新增 [Node 入口、测试与 runner](node/README.md)，未改原应用／SQL／manifest／lock／Worker 构建和模板、原生测试或两份历史报告，不将它们改名为 Node 成功。

| 检查面 | 本轮实际结果及限制 |
|---|---|
| 入口信任 | 无自启动／环境或目标发现；只接受 Node 真正直接 TLS 1.2／1.3、精确 Host／原始 path，拒绝 Forwarded／X-Forwarded-*、绝对 URL／归一化路径和重复关键头。明确**不兼容未经审查的代理托管入口**，没有“为了 Vercel”绕过 TLS 检查 |
| 原始正文 | 不读取 parsed-body helper，不重排 JSON；整体 1 秒／32 bytes。无效 UTF-8、重复 JSON 字段、超限、停滞和受控截断／断连在 PG 前封闭；30 个本地边界请求无 PG 连接，独立明文与伪造代理头、配置快照不可激活分别验证。原 Node/Worker Fetch 行为未改 |
| 真实 TLS／认证 | 不是函数 stand-in：真正 HTTPS→处理器→新 PG Client→TLS PG→SQL。21 连接尝试／21 end 请求及事件，19 次完整 SCRAM-SHA-256-PLUS，观察真实 peer raw 存在但不保存证书；坏 CA 与错主机均 SQL 前拒绝，后者走原真实 identity callback 一次。没有关闭选项、过滤服务端机制或伪造证书 |
| 持久流程／竞争 | 原 20 槽经实际 HTTPS 完成，并发峰值 2／一方发布／一方封闭；原未知提交和应用响应抑制注入保留，不发未知 Cookie，4 pending 保留。独立坏 CA 请求不写配方账本，所有本地请求不消耗云端预算。相同 Node 进程逐 handler 新 Client，不外推跨实例／自然故障／浏览器或托管池 |
| 生命周期／隐私 | 原处理器 finally 完成后才转交响应；没有将客户端断开视为 SQL 取消或重开连接。所有本轮 handler／HTTPS／明文反例 server 关闭、runtime backend 0 才做具名本地清理，PG 停止／socket 与 owned HOME 0；不外推托管排空。合成私钥／口令与 Cookie 仅在私有夹具／内存，无原始错误／认证材料入报告 |
| 验证与冻结 | 3 个新源码 `node --check`；sanitized `node node/verify.mjs` 首次 exit 0，自审后补独立明文拒绝／配置快照反例并重检变更 test，再运行仍 exit 0／H01–H14 **14/14**，不累计两次计数。15 输入、13 保留路径及 4 驱动 SHA；原主报告 19／原生 9 输入有效，不重跑旧 suite 或同样的原生实验，所有应用／云端验收仍 false |
| 公开替代评估 | 固定 Edge Runtime `ccb19667180acc15f4aab69980822cf077ab4422` 的 5 文件大小／Git blob 已核，所读 Node polyfill 的 getPeerCertificate 占位／checkServerIdentity 空实现不满足当前应用，未安装／启动或推断实际托管版本。Vercel 官方 Node／版本／Hobby／fair-use 页仅给免费承载候选；账号适用性／实际预算、代理 Request／TLS／生命周期与部署均未证明 |

## 后续交接

[Node 本地结果与公开评估](node/README.md)已经交付；不再重复同类 TLS／协商函数测试。原 Worker W07 及后续未运行项保持，Node 变体不回写其失败。下一停点是**真实托管边界、免费适用资格／预算、受控 Secrets／部署和有限执行／关闭证据的具体方案及相应资源决定**，不是继续堆局部通过数；未获批准不创建或部署新承载。**现在不需要秘密、SQL、改权限或部署动作**。原 Worker 预算 0/20；真实 Auth／业务／记忆／恢复和 PI-2 禁用。固定当前 Arena 分支和原 Draft PR，不推 main／Ready／合并，不借 Start／旧目标／管理员或引入费用。

## 免费承载／托管入口公开收口（本次仅文档）

[集中评估与下一待批方案](node/HOSTING_PLAN.md)保留 Vercel Hobby 为唯一优先评估候选，Render Free 仅对照，不并行创建。条款限定用途，Hobby 的可选训练／第三方训练共享须上传前退出，Render 的免费计算也不等于流量／构建超额绝不收费；都未读取实际账号／预算。没有把公开资料当免费适用或生产版本实证。

固定 `vercel/vercel` 的 2026-11-17 截点 `155eacfa16840e68ae54bc50ee72fc8e16733857`，9 文件／46490 bytes 大小和 Git blob 核对，另按 registry SRI 核对 node-utils 2.3.0 tarball，仅读转换片段、未安装／执行／落盘。所核 dev 调用会转换 origin／URL／headers，生产 build 则委托 NodejsLambda；不把本地 dev 源码或 URL scheme 充作生产 TLS／raw-path／重复头来源证明。原始 body 接口也不补回原始 request-target／头出现次数；waitUntil 共享 timeout、SIGTERM 窗口不保证 PG finally／close 必达。direct-TLS listener／应用／SQL／依赖与所有原报告不改，14/14、原20/1/6及原生证据只复用、不重跑／累计。

下一真正资源决定仅建议**一个免费新项目的无数据库／无应用秘密入口验证，最多12次我方外部发送**；用途／隐私／零费用／保护与部署通道缺失不创建，不能等价保留原始输入拒绝就停。它尚未批准／实施，不是原 Worker 20 次或未来 PG20槽的许可；既有资源、秘密／配置、PG／Auth／SQL／ACL／私有数据与部署调用仍0。技术正确性不交给用户判断，也不为托管环境删除断言。当前只交付评估及对应待批资源边界，不新增同目的离线模型／假平台证明，真实服务仍禁用。

## 已批无数据库入口验证：本地准备，通道未接通

用户随后批准固定 `cd6dd1b` 的HOSTING_PLAN第6节；上方待批措辞只描述此前时点。当前仅一个条件免费新项目／受保护部署、无数据库／应用秘密、最多12次串行发送及限定撤回清理获准，不是PG、秘密访问或产品上线许可。

[独立观察器／测试／runner](ingress-pilot/README.md)中，观察器库只导入Node内置HTTP／TLS类型，无自行监听／环境读取／目标发现／PG或原应用导入；专用测试才启动自有回环HTTP，runner仅管理该本地子进程与报告。原始交付path／Host／关键头与有界正文检查只形成诊断，不形成来源或服务证明；转发样本可被诊断但不进入原应用，所有来源／raw-wire／验收／授权／服务位恒false。保持原direct-TLS库及所有原应用／SQL／锁／报告，不用假context、占位证书或模拟Vercel补证。

实际3新源码语法检查、sanitized `node ingress-pilot/verify.mjs` 首次通过；自审补禁用配置不可被修改激活及停滞期限测量后重检新test并再次通过，最终L01–L10 **10 passed／0 failed／0 not run、exit0**。只计最后一轮34个真实回环HTTP／TCP请求、4个自有server、34个handler启动与结算、峰值1／socket0，PG与外部请求0；不相加两轮或旧14/14／20/1/6。独立报告绑定3新源码／18保留文件并复核原19／9／15输入有效；不重跑旧suite，不把Node finish／本地清理当托管关闭或客户端收到证明。

实际Vercel工具目录结果为disconnected，未查询项目／账号／计划、探测本机凭据或借其他app；无生产可信引导、上传产物或云执行器。先由用户控制账号连接／Hobby用途权益／数据偏好退出，集中交接见新README；不再申请已批资源范围，也不让用户判断代码安全／手拼请求／提供秘密。当前创建／上传／部署／SQL／Secrets／云请求0，预算0/12、原Worker0/20；任一门槛未满足不创建，原始输入边界无法等价证明就停。真实业务／记忆／恢复与PI-2不放行。

## 长期稳定／尽可能免费的新平台准入纠正（仅文档）

用户随后报告注册短信未收到，强调长期稳定、尽可能免费；新增平台须先解释作用／必要性并论证最优。前次让用户先连接／注册的清单停止推进，Vercel退回未证明候选，不从短信失败推断平台运行不稳定，也不让用户换号／改注册另一家。前述“先连接”的文字仅记录历史，当前要求已同步到入口README／Node说明／身份规格和PROJECT_STATE。

[HOSTING_PLAN §9](node/HOSTING_PLAN.md#long-term-hosting-decision)补角色说明、现有Worker／同平台Edge／标准Node候选与原Render对照的证据矩阵，并列可靠性／可运营性、全链路总成本／退出方案及最优性举证责任。已证Node本地可行不等于已证某托管平台必要／最好；未知硬门槛不能算通过，没有合格候选就不宣布排名。原条件pilot批准保留，但账号连接成功也不自动恢复，不转移12次或原20次预算。要求进入Agent规则和Master原则，未改变阶段／产品方向或变相授权费用。

本轮仅复用仓库已有公开源审／本地报告并做本次文档有限检查，不重抓供应商网页、不查工具目录／账号／项目／账单、手机号或凭据，不运行测试／安装／探测／SQL／Secrets或部署。四个原运行报告及绑定输入、原TLS失败／全部安全断言保留，不把文档比较称作新实测／长期可用性认证或最终最优证明。Agent没有创建云项目／部署，无此类新增资源待清理；用户账号注册状态未核。

## 继续后的首轮公开运行／成本基线（文档与算术）

上节“未重抓”是 `b315867` 时点；用户要求继续后，新增 [OPERATING_BASELINE](node/OPERATING_BASELINE.md)的固定官方资料核对与三个合成用量场景。9个公开文件98,459bytes均校验size／Git blob SHA-1并计算SHA-256，仅读关联片段，不执行或保存源文件／安装包。核对引用行范围时一条组合输出被工具截断，已单独按精确billing片段缩小读取并核同一摘要，不据截断内容声称读完；本轮不是全供应商／合同／供应链审计。

关键新发现：现有PG平台Free低活动暂停与可用备份／恢复缺口独立于Node宿主；Pro起价25美元／月只是一项有组织范围／Compute权益／附加费条件的公开价目。Workers Free 10ms是逐调用门槛，5美元Paid不修复原TLS接口。Spend Cap／支出限额不是全产品账单和可用性双保证。基线保留原有限路线证据，明确没有合格赢家／必要第三家平台证明，不恢复Vercel注册或已批pilot，不作升级／新资源建议。

内存标准库算术 `OPERATING_BASELINE_ARITHMETIC_PASS_NOT_A_RUNTIME_TEST` 实际通过：3,000轮／12,000应用请求、6M／1.5M模型tokens、600世界事件／总12,600请求、语音各300分钟、错误逐帧架构155,520,000请求、20ms假设240,000 CPU ms、99.9%时间口径43.2分钟。全部是假设与公式，不是用户用量／CPU实测／批准SLA或收费预测；不把每日备份、付费PITR或平台恢复窗口冒充独立治理／恢复许可。

本次仅新基线及承载计划／Node说明／自审／状态5个Markdown，有限链接／结构／冻结摘要／绑定报告和原历史保留核对见 [PROJECT_STATE](../../PROJECT_STATE.md)。四份运行报告／原绑定输入、应用／TLS／SQL／manifest／lock、观察器源码不变，不重跑旧suite／不累计通过数。账号／私有资源／账单／真实数据／工具目录查询、目标HTTP／SQL／Secrets、创建／部署／费用均0；云端0/12、原Worker0/20，真实服务与PI-2未放行。

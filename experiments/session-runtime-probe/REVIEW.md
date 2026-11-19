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
| 应用回归 | 本次使用隔离 HOME、两个独立 0600 空 npm 配置和 offline／ignore-scripts 执行 `npm test`：仍 **20 passed／1 failed／6 not run，exit 1**。19 输入指纹已刷新并对应可选夹具改动；bundle 仍为原 209077 bytes／原 SHA-256。W07 仍在 connect／identity 0／`checkServerIdentity` 受阻，W08–W13 未运行 |
| 本次与早期清理分开 | 最终补充 PG／3 个 workerd／runner HOME 和主配方的 3 个 PG／20 个新 Node handler／workerd／runner HOME 均有本次退出／移除确认；npm 外层 HOME 也已移除。较早 3 次启动失败的 `cleanup=false` 不被追写成通过：另行确认当前 UID 下本新工程精确 workerd／postgres 二进制存活数 0，再核这 3 个保留 HOME 的精确名字形状、创建时间、UID／权限、inode／dev 与 0600 所有权标记，只删除该精确集合。未读其他进程命令行／环境，未 broad kill／按前缀清整个目录，也没有云端清理调用 |

[公开审查记录](verification/native-tls-source-review.json)明确以 2026-11-17 为源码审查截点，不再用会话日期推断另一个 tag 是否可选；该较新 tag 仅有 metadata、源码未检查／未安装／未执行，不声称已排除其未来修复。已核截点源码仍未建立受支持的 `checkServerIdentity`／peer-certificate 路径；驱动文件另列大小和 SHA-256。原生 Socket API 没有本次可证明的等价 peer-certificate／channel-binding 能力；现 pg 在提供 PLUS 时选择它并需要实际证书。**这是有限源码审查结论，不是本补充已尝试 SCRAM 或已证明所有原生 PG 路径不可行。** 未关闭现有 channel-binding 设置、降级、伪造证书或静默切换 transport。自有本地 trust store 不证明托管 CA／主机校验、共享池或 CPU／免费权益。

## 后续交接

仍在同一个已批准单元。下一技术缺口缩小为：将局部原生 TLS 证据接入**不降低现候选保证**的受支持 PG 适配，并通过真实 workerd 配方；没有成立的等价路径就维持阻塞，而不是关闭验证开关。无需用户批准降低标准，也**现在不需要秘密、SQL、改权限或部署动作**。之后才按 [README §7](README.md#7-复现与用户侧动作)将必要用户控制台动作整组交付；缺任一门禁维持禁用。固定当前 Arena 分支和原 Draft PR，不推 main／Ready／合并，不新增服务／费用或挪用其他项目。

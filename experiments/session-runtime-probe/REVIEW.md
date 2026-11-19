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

## 后续交接

仍在同一个已批准单元。先由 Agent 解决并证明等价的受支持 TLS／运行路径；无需用户批准降低标准，也**现在不需要秘密、SQL、改权限或部署动作**。之后才按 [README §7](README.md#7-复现与用户侧动作)将必要用户控制台动作整组交付；缺任一门禁维持禁用。固定当前 Arena 分支和原 Draft PR，不推 main／Ready／合并，不新增服务／费用或挪用其他项目。

# PROJECT_STATE — ALAXEE Personal Intelligence

> 最后更新：2026-11-17（UTC）。重要检查点，不是操作日志。
> 代码以当前 Git/工作区为准，测试以分阶段报告及输入指纹为准；远端快照不是 CI、合并或部署证明。

## 当前唯一工作单元

- **全局阶段：** PI-0 — 现有基础稳定化与治理；整个 PI-0 尚未完成。
- **当前单元：** PI-0.2 — 更新后的版本选择、累计历史、重复更新与写入完整性。
- **前置交付：** PI-0.1 已在提交 `35a4a7a74b9c28571dc8513d63173b12e265fd33` 发布到 [Draft PR #6](https://github.com/alaxeecc/Alaxee-Personal-Intelligence/pull/6)，待复审，未合并/未宣称整体验收。
- **当前状态：** PI-0.2 实现、完整隔离回归与可操作假数据页面验证通过，已按授权独立提交并推送，同一 Draft PR #6 的标题/范围/证据已更新；保持 open/draft，待复审，未合并。演示不是正式产品界面或云端服务。
- **当前分支：** `arena/ea1d33df-alaxee-personal-intelligence`；原始 main 基线 `1ca9286275e1cb671a9501f305a8f87608c5fad9`。
- **当前 Git 发布锚点：** PI-0.2 实现、测试、演示和验证证据提交 `b34a638d836212ab50cf8f226a1a3a7a05dce896` 已推送，报告的 18 个输入 SHA-256 与其源码一致。本检查点通过后续仅文档提交归档，因此 PR 最新 HEAD 可比实现提交更后；精确 HEAD 以 Git/PR Commits 为准。Arena 分支固定，顺序单元用独立提交区分，不创建/切换分支。
- **授权：** 用户批准自主继续修稳基础，并选择“允许，只上传代码”；可以提交/推送审查后的源码、合成测试、文档并更新 Draft PR。普通编辑/测试不需反复请求批准。
- **仍禁止：** 转 Ready、合并、推送 main、修改 PR #4/#5、强推/破坏历史、收费/云资源、Actions 触发、部署、同步、采集上传真实记忆或真实对话、数据库操作，以及真实数据迁移/覆盖/删除。

## 本单元结果

1. 同文件同 ID 取最后物理版本，不按时钟/文件名猜新旧；get/search/status 返回当前视图，搜索排除 history 中旧值，事实数按递归全库唯一有效 ID 计数。
2. 汇总已有累计 history，避免累计前缀膨胀，同时保留单个数组中重复事件的次数；不虚构事件、不修复 legacy 错误内容。JSON 相同且无状态变化返回 `unchanged`，数据文件字节/inode/版本数不变。
3. 同 ID 多文件冲突读取报 `MEMORY_CONFLICT`；各文件当前记录一致可读，但**多文件更新全部拒绝**，不任意挑选一个文件写入。
4. 两语言共用 `.pi-write.lock`；实际写入保留原字节，通过同目录临时文件、短写重试、fsync、原字节复查与原子替换提交。替换前已测试的可捕获失败保留原文件。提交后清锁失败返回成功及明确 warning。扫描只排除保留的内部锁/临时路径，正常隐藏目录仍扫描；已先复现再修复内部清理与读取的竞态。
5. 保留可信初始化和九个工具名/CLI，完整扫描的致命错误不被先前命中遮蔽；不把读得出的 legacy 格式一律视为可安全追加。
6. 新增有界、隔离的中文假数据演示：记录 → 修改 → 立即读回 → 历史 → 同内容保存不重复 → 重置。调用生产工具，不是前端模拟；无自由文本、任意工具或真实存储路径入口。

具体行为、兼容性变化和限制见 [PI-0.2 验证说明](docs/verification/PI_0_2_UPDATE_INTEGRITY.md) 与 [9 工具参考](mcp/TOOLS.md)。[PI-0.1 验证说明](docs/verification/PI_0_1_STABILIZATION.md) 及 JSON 保留历史快照，**其旧哈希不证明当前源码**。

## 当前验证检查点

环境：**Arena Linux x64 / Node v22.22.3 / Python 3.11.2**，不是用户 Windows 工作站。

```sh
node scripts/verify_pi02.mjs --python /usr/bin/python3 --report docs/verification/pi02-validation.json
```

窗口：`2026-11-17T19:20:42.308Z` – `2026-11-17T19:20:49.245Z`，退出码 0。

| 验证组 | 实际结果 | 正式跳过 |
|---|---|---|
| Node reader | 86 / 86 共享 fixture 条目 | 0 |
| Node V2 | 97 / 97 断言 | 0 |
| Node 安全 | 29 / 29 测试 | 0 |
| Node 更新/写入 | 36 / 36 测试 | 0 |
| Node 演示 HTTP | 9 / 9 测试 | 0 |
| Python 自动发现 | 109 / 109 方法：reader 1 + V2 57 + 安全 30 + 更新 17 + 跨运行时 4 | 0 |

- Python reader 的 1 个方法含 86 个 subTest；18 个共享更新用例在 Python 的 1 个方法中，Node 为单独测试。16 个共享请求用例包含在安全回归。不同单位不合并成一个总分。
- 10 类故意失败和 2 项模拟 skip 的 runner 对照达到预期；对照不算产品测试。AST 唯一性/实际发现数、前后输入指纹核对通过。
- Node-only 新入口实际通过相同五个 Node 组与 6 项 runner 对照，明确没有启动 Python。
- 4 个跨运行时方法实际启动独立进程：交替读写、共用锁、12 个写入者成功结果全保留/竞争可返回 `WRITE_BUSY`、替换前退出保护；不是自动崩溃恢复或全平台并发证明。
- 可选 `HeadlessChrome/153.0.8010.0` **8 项实际页面流程检查通过**，含 390px 宽度和刷新/重置；无观察到的未捕获页面错误/外部请求。临时 npm 工具/字体未加入项目依赖或 Git。外部预览代理及用户浏览器另未验收。
- 输入指纹/计数见 [完整报告](docs/verification/pi02-validation.json)、[浏览器报告](docs/verification/pi02-browser-validation.json)。验证只复制明确白名单，不复制仓库 `data/`，真实运行时数据无 diff。

## 用户现在能看到什么

- 现有 [Draft PR #6](https://github.com/alaxeecc/Alaxee-Personal-Intelligence/pull/6)：源码、合成测试和验证说明；不是个人记忆云端同步。
- Arena 临时 LIVE PREVIEW「记忆基础 · 假数据体验」，`0.0.0.0:3000`。本地复现命令为 `node demo/server.mjs`，无需 npm install；不在用户电脑后台自动运行，也不是正式部署。
- 只有三个内置示例选项，无个人信息输入。默认最多 32 个临时会话、每会话 40 次实际更新、约 30 分钟不活跃回收；重置只影响对应假数据。

## 明确尚未解决/未验证

- 无目录 fsync、掉电/内核崩溃持久化证明；没有自动恢复崩溃遗留锁/临时文件，不自动删锁。只试验替换前退出后旧文件完整及后续拒写。
- 只协调遵循锁协议的写入者；检测外部变化不等于任意恶意并发写入的原子防御。没有跨文件事务/一致性快照，文件路径检查不是完整沙箱。
- 原子替换改变 inode；未保证 ACL/owner/扩展属性保留，未验证大规模/长期性能。
- 未在 Windows PowerShell 5.1、Windows ACL/junction、Python 3.14 或 LocModel/VSCode/Cline 实际环境运行，不能据 Arena 结果宣称工作站可用。
- 无完整 MCP 传输、云端部署、跨设备同步、数据库、真实数据迁移/删除或全量真实数据基线验收。`memory_sync` 仍是惰性占位，不执行历史脚本。
- 历史 A1–A44 和旧 PR 测试计数不作为本轮未追溯规范的完整验收证明。

## 已核对的远端和依赖

以下为 **2026-11-17、PI-0.2 实现推送和 PR 更新后的只读快照**；表中实现 SHA 不随本检查点的纯文档归档而改变：

| 对象 | 状态与精确版本 |
|---|---|
| main | `1ca9286275e1cb671a9501f305a8f87608c5fad9`，未更改 |
| PI-0.GOV / PR #3 | 已合并；治理基线生效，PR #2 路线图亦已合并 |
| [PR #6](https://github.com/alaxeecc/Alaxee-Personal-Intelligence/pull/6) | open/draft；base main；本 Arena 分支；PI-0.2 已发布实现 `b34a638d836212ab50cf8f226a1a3a7a05dce896`，包含前置 PI-0.1；标题为 `fix(memory): PI-0.1/0.2 稳定化与假数据交互验证` |
| [PR #4](https://github.com/alaxeecc/Alaxee-Personal-Intelligence/pull/4) | open/draft；HEAD `61d8fee5030213592504b1ea0fac28b40652bdfb`；未更改 |
| [PR #5](https://github.com/alaxeecc/Alaxee-Personal-Intelligence/pull/5) | open/draft；HEAD `7f07f0aa394461e34882e4b7dc3dd09ab97df693`；未更改 |

本分支独立基于 main，不依赖先合并 PR #4；PI-0.1 仅迁入审查过的五个测试/fixture 后定向修复。PR #5 架构审查已完成，修订单独安排，不并入当前实现。远端 workflows 数为 0，未添加 `.github` 工作流或手动触发 Actions。

## 阶段与产品决策

| 顺序 | 工作单元 | 状态 |
|---|---|---|
| 1 | PI-0.GOV | 已完成，PR #3 已合并 |
| 2 | PI-0.1 | 已发布 Draft PR #6，待复审，未合并 |
| 3 | **PI-0.2** | **当前：实现/限定回归/假数据演示通过，已交付 Draft PR #6，待复审** |
| 4 | PI-0 收尾 | 未开始：受控确认真实数据基线，继续保护授权边界 |
| 5 | PI-1 | 后续整体架构与云端数据契约；不提前创建资源 |

- 用户决定方向/体验；Agent 自主负责技术实现、测试、隐私文件筛选和正确性判断，不向非技术用户分派这些工作。
- 目标仍是跨会话/Agent/设备复用受控个人记忆。GitHub 只存代码/文档/测试，不作运行时记忆权威源；Supabase PostgreSQL 为规划方向，未获资源实施授权。
- 仅确认上述 Arena 运行时。历史 Windows 无 Python 与后续 PR 3.14 叙述均不是当前工作站事实；须按 `AGENTS.md` 先确认运行时，不试探 Store 别名/自行安装。
- EI 子路线服从 [全局 Master Plan](docs/architecture/PERSONAL_INTELLIGENCE_MASTER_PLAN.md)，详见 [EI 路线图](docs/architecture/engineering-intelligence-roadmap.md)；不按旧文档摘要跳阶段。

## 下一步

保留假数据预览供体验，并基于已发布实现与证据进行 PI-0.1/PI-0.2 复审；随后才是 PI-0 收尾 → PI-1。本轮没有进入真实数据基线操作，不自行合并、部署、迁移或上传真实数据；新的高风险权限另行确认。

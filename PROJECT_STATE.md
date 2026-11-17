# PROJECT_STATE — ALAXEE Personal Intelligence

> 最后更新：2026-11-17（UTC）
> 重要检查点，不是逐条操作日志。实际代码以当前工作区/Git 为准；远端状态以注明日期的 GitHub 只读核对为准。

## 当前唯一工作单元

- **全局阶段：** PI-0 — 现有基础稳定化与项目治理。
- **当前单元：** PI-0.1 — JSONL 读取兼容性定向整改与重新验收。
- **授权：** 用户明确批准“可以修改代码，先修稳记忆基础”，本单元已由 Plan 进入 Act；普通本地代码/测试/文档整改不需逐项再次审批。
- **当前状态：** PI-0.1 本地整改及限定范围验证通过，正进行已授权的代码提交、推送和 Draft PR 交付。PI-0.2 的更新/历史/写入保护目标已获用户批准，待本轮归档后在同一 Arena 分支顺序实施；整个 PI-0 尚未完成。
- **当前分支：** `arena/ea1d33df-alaxee-personal-intelligence`。
- **分支基线和本轮实施前 HEAD：** `1ca9286275e1cb671a9501f305a8f87608c5fad9`（从 main 分出）。修复是未提交工作区改动，不能将此 SHA 当成修复提交。
- **操作授权：** 用户已选择“允许，只上传代码”，准许在当前 Arena 分支提交、推送并创建/更新 Draft PR；仅上传经审查的源码、合成测试和文档。不得转 Ready、合并、修改原 PR #4/#5、创建收费/云端资源、执行同步、触发 Actions、部署或变更真实记忆。

## 本单元结果

1. 存储目录只在可信初始化 `createTools({dataDir})` / `create_tools(data_dir)` 中配置。record/update 请求拒绝目录覆盖等未知参数；测试不再依赖公开测试根目录参数或真实默认存储。
2. record/update 完成必要文件扫描、错误检查和序列化预检后才追加。致命扫描错误即使出现在目标前后，也不会写入；首个错误保留，后续候选文件实际继续被读取。
3. update 只对首个匹配记录追加一次，不随历史版本数翻倍写入；连续四次更新的记录数为 `1 → 2 → 3 → 4 → 5`。这不是完整更新语义改造。
4. 两种 reader 使用相同的 BOM/空白、UTF-8、JSON 恢复和安全数值边界；参数优先级也有共享 fixture。Python CLI 对支持的转义字符串读回不再出现编码错误。
5. 修复 Python 同名测试覆盖、Node skip 冒充通过及不验证生产行为的弱断言；新增支持的隔离验证入口和输入指纹报告。
6. 保留九个现有工具名及 CLI；`memory_sync` 仍只是惰性兼容返回，不执行历史脚本。当前实现不是完整 MCP 协议服务或云端记忆系统。

实现、具体契约、审查项映射和限制见 [PI-0.1 验证说明](docs/verification/PI_0_1_STABILIZATION.md)；工具调用约定见 [mcp/TOOLS.md](mcp/TOOLS.md)。

## 验证检查点

实际环境：**Arena Linux x64，Node v22.22.3，Python 3.11.2**；不是用户 Windows 工作站。

```sh
node scripts/verify_pi01.mjs --python /usr/bin/python3 --report docs/verification/pi01-validation.json
```

运行窗口：`2026-11-17T18:26:52.811Z` – `2026-11-17T18:26:54.529Z`，退出码 0。

| 验证组 | 当前结果 | 正式跳过 |
|---|---|---|
| Node 共享 reader fixture | 86 / 86 条目通过 | 0 |
| Node V2 回归 | 97 / 97 断言通过 | 0 |
| Node 存储安全回归 | 29 / 29 测试通过 | 0 |
| Python 自动发现 | 88 / 88 测试方法通过：reader 1 + V2 57 + 安全回归 30 | 0 |

- Python reader 的 1 个方法内运行同一份 86 个 subTest；每种语言的 16 个共享参数用例包含在安全回归内。**不同计数单位不能相加。**
- 六类 runner 故意错误对照全部按预期退出 1；两项模拟 skip 单独列出、不计入通过。对照不属于正式产品测试得分。
- Node-only 入口 `node scripts/verify_pi01.mjs` 也已通过；默认不探测或启动 Python。
- 语法检查通过；补充固定种子合成对照 1,122 条，reader 结果/错误类别零差异，不是穷尽证明。
- 验证入口只将白名单源码和合成 fixture 复制到临时目录，不复制/读取仓库 `data/`。真实运行时数据无工作区 diff。
- 完整计数、环境和 11 个验证输入的 SHA-256 见 [机器可读报告](docs/verification/pi01-validation.json)。工作区尚未提交，精确输入指纹用于区分基线 SHA 下的不同修复版本。

## 明确尚未解决/未验证

- **PI-0.2 遗留：** `memory_get` / `memory_history` 仍可能读到最早的匹配版本；追加的新值不保证成为读回结果，历史尚未聚合。当前回归明确保留并展示这一限制，不能把“没有翻倍/失败不写入”说成“更新功能全部正确”。
- 未设计或验证锁、并发/跨进程幂等、事务、崩溃恢复和磁盘写入失败回滚；文件系统路径检查不是完整沙箱。
- 没有在 Windows PowerShell 5.1、Windows ACL/junction、Python 3.14 或 LocModel/VSCode/Cline 集成上验证。
- 没有云端部署、跨设备同步或真实数据迁移，也未运行历史同步/源码重写脚本。
- 历史 A 编号和旧 PR 中的测试总数不等于当前证据；本单元不声称已完整证明未找到可追溯规范的 A1–A44 全项。

## 已核对的远端与历史依赖

以下是 **2026-11-17 最后只读核对快照**，不是本次提交/推送的产物：

| 对象 | 状态与精确版本 |
|---|---|
| main | `1ca9286275e1cb671a9501f305a8f87608c5fad9` |
| PI-0.GOV / PR #3 | 已合并，治理基线已生效；PR #2 路线图亦已合并 |
| [PR #4](https://github.com/alaxeecc/Alaxee-Personal-Intelligence/pull/4) | open/draft；`pi-0.1-jsonl-read-compat`；HEAD `61d8fee5030213592504b1ea0fac28b40652bdfb`；base main |
| [PR #5](https://github.com/alaxeecc/Alaxee-Personal-Intelligence/pull/5) | open/draft；`docs/personal-intelligence-experience-architecture`；HEAD `7f07f0aa394461e34882e4b7dc3dd09ab97df693`；base main |

本分支独立从 main 开始，不依赖先合并 PR #4；只迁入审查过的五个测试/fixture 后修复，没有整包采用其服务器或历史开发脚本。原 PR #4、PR #5 和 main 均未被本次修改。PR #5 的架构审查已完成，所需定向修订不在本工作单元中实施。

## 当前阶段与后续顺序

| 顺序 | 工作单元 | 状态 |
|---|---|---|
| 1 | PI-0.GOV | 已完成，PR #3 已合并 |
| 2 | **PI-0.1** | **当前：定向整改本地验证通过，尚未提交，待复审** |
| 3 | PI-0.2 | 待开始：更新后的版本选择、历史/重复记录及写入完整性 |
| 4 | PI-0 收尾 | 待开始：受控验证真实数据基线，需保护和授权边界 |
| 5 | PI-1 | 后续：整体架构与云端数据契约；不提前创建资源 |

Engineering Intelligence 继续按 [EI 子路线图](docs/architecture/engineering-intelligence-roadmap.md) 服从 [全局 Master Plan](docs/architecture/PERSONAL_INTELLIGENCE_MASTER_PLAN.md)；EI 编号不替代 PI 阶段门禁。旧文档末尾的历史进度摘要不代表本检查点的当前工作区状态。

## 运行时、数据与产品决策

- 只独立确认了上述 Arena Linux 运行时。历史上 Windows 曾报告未装 Python，后续 PR 文本又报告已装 3.14；未独立检查工作站，不能把任一历史叙述当作当前事实。工作站必须先按 `AGENTS.md` 确认实际可用性；未经确认不调用 Python/Store 别名或安装软件。
- 用户决定方向和功能，Agent 负责技术选型、实现、测试和缺陷判断，不把技术正确性或文件隐私分类交给非技术用户。
- 目标仍是跨会话/Agent/设备复用受控的个人记忆；先稳定本地基础。Supabase PostgreSQL 是规划中的长期权威存储方向，尚未获实施授权；GitHub 不是运行时记忆权威数据源。
- 保留来源、证据、适用范围与可信状态的区分；本单元未重新定义 legacy schema 或自动生成字段的语义。
- `scripts/sync.ps1` / `memory_sync` 未完成安全重审前不得用于同步；禁止自动上传完整聊天、凭据或真实记忆。

## 下一步

先完成 PI-0.1 的已授权 Git 交付，再实施已批准的 PI-0.2 目标：更新后读到新值、保留历史和写入失败保护；用合成数据提供可见验证示例。不跳到云端、收费资源、正式管理界面或 PR #5 架构修改。当前分支由 Arena 固定，两个顺序工作单元使用独立提交记录依赖，不新建/切换分支。

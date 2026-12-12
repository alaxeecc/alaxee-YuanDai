# PI · 叠加[全仓规则](../AGENTS.md)，安全取严

- 路径相对 `memory/`，先确认命令可用，Node.js 22。核对 Git 分支、HEAD、工作区、PR 与 `PROJECT_STATE.md` 顶部最新检查点；历史记录不是当前授权。按 [Master Plan](docs/architecture/PERSONAL_INTELLIGENCE_MASTER_PLAN.md) §8、§10–12 一次一个工作单元，PI-0 → PI-7 不跳阶段。缺依据或冲突先停下报告。
- Plan 只读（不改文件、装包、执行实现/迁移、操作数据库或外部资源）；Act 须明确批准或有界持续委托。普通验证不逐步索批；重大取舍、阶段验收、新数据/权限/凭据、真实数据操作、资源、费用及上线另批。平台先比较必要性、最佳替代、安全可靠性、总成本和迁出路径，未知不算通过。
- 同一伙伴，不合并 Owner/Actor/Client 权限。只读本目标获准数据，单次许可不复用；不扫描私有运行数据、不默认上传会话、Shell 历史或项目，不采集硬件标识。Machine ID 是随机 UUID，不读实值核对文档。变更真实记忆前核对格式、范围及备份恢复。禁用历史自动同步 `memory_sync` / `scripts/sync.ps1`。产品方向不授权电脑操作或监控。
- 仅涉及分层或身份时查 [架构](docs/architecture/PERSONAL_INTELLIGENCE_SYSTEM_ARCHITECTURE.md) 或 [伙伴](docs/architecture/PERSONAL_IDENTITY_AND_COMPANION.md) 对应章节；精确行为看对应 contracts、实现和测试。按风险验证，不弱化断言。重要变化才更新检查点。简体中文交付结果、验证、风险、SHA、分支、Draft PR 与父依赖、未做和下一步；未经独立审查授权不转 Ready、不合并、不部署。

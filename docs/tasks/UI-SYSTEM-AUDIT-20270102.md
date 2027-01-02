task: UI-SYSTEM-AUDIT-20270102
status: review
owner: 当前 UI worker
branch: alaxeecc/ui-system-audit-20270102
base_sha: 9f8f9c4464b43a14e2867632e8303a17a67fa954
next_owner: 主窗口
next_action: 复核 UI 来源盘点、页面状态矩阵、离线预检和隔离快照证据，决定是否启动下一批生产视觉迁移
stop_point: UI 方案、离线检查和隔离快照结果交接，不进入产品方向裁决、发布或合并
trigger: worker_done；或主人决定是否把 v8 组件级样式迁移到正式页面
blocked_by:
authorized: true

# UI system audit · 2027-01-02

| 项目 | 内容 |
|---|---|
| status | review |
| branch | `alaxeecc/ui-system-audit-20270102` |
| baseline | `9f8f9c4464b43a14e2867632e8303a17a67fa954` |
| owner | 当前 UI worker |
| next_owner | 主窗口 |
| stop_point | UI 方案、离线检查和隔离快照结果交接，不进入产品方向裁决、发布或合并 |
| authorized | 仅界面结构、视觉样式、响应式表现、空状态、快照与离线检查 |

## 目标

把正式生产页面、v8 设计模板、可复用样式来源、页面状态覆盖、隔离快照和离线检查收进同一条 UI 工作线。每一项改动都应能从本地源文件复现、从隔离快照观察，并能在离线预检中指出缺失来源或资源。

## 范围边界

本轮允许修改 `yuandai/webui/` 的界面文件、`design/ui/` 与 `design/alaxee-kit/` 的视觉来源、`scripts/` 的 UI 离线检查、`tests/e2e/` 的快照检查和对应文档。任务执行、记忆、模型路由、窗口启动退出、发布、数据契约、真实云端数据和生产服务不在范围内。

## 来源盘点

| 层 | 当前来源 | 用途 |
|---|---|---|
| 生产页面 | `yuandai/webui/index.html` | 五个正式页面和设置页签结构 |
| 生产视觉 | `yuandai/webui/style.css`、`flow.css`、`light.css` | 四时玻璃、布局、动效、空状态和响应式规则 |
| 生产行为 | `yuandai/webui/app.js` | 页面切换、状态渲染和交互入口，按本轮只读审计使用 |
| v8 设计模板 | `design/ui/mockups/v8/room.html`、`room.css`、`room.js`、`build.py`、生成的 `index.html` | 流光结构、四时视觉、离线单文件原型 |
| 可复用样式 | `design/alaxee-kit/tokens/`、`ui/alaxee-ui.css`、`ui/light.css`、`ui/alaxee-ui.js` | 品牌变量、通用组件和动效来源 |
| 保护性回归 | `tests/e2e/ui_layout_regression.mjs`、`ui_audit.mjs`、`run_isolated_layout.py` | 四宽度布局、交互、状态文案、对比度和快照检查 |

## 页面与状态覆盖

| 页面 | 结构入口 | 空状态 / 反馈 | 快照重点 |
|---|---|---|---|
| 对话 | `#view-chat` | `#empty`、历史搜索状态、回答错误和恢复提示 | 首屏、历史、长回答、窄屏输入、陪伴模式 |
| 记忆 | `#view-memory` | `.mem-empty`、读取失败、最近删除、整理状态 | 星图、列表、添加、否定、撤回和 320px |
| 房间 | `#view-room` | 房间卡片和上网记录空状态 | 四时、房间卡、侧边面板滚动 |
| 任务 | `#view-tasks` | `.empty-list`、任务进行中、停止和恢复状态 | 长标题、进度、空任务和面板换边 |
| 设置 | `#view-settings` | `#mg-models-empty`、读取失败和检查后恢复 | 19 个页签、表单、分页禁用态和四时对比度 |

固定覆盖宽度为 `1568/1180/760/390/320`，固定天色为 `night/day/morning/noon`。交互审计额外覆盖换边、收起、键盘、触屏命中、长文本和禁用分页按钮实际渲染对比度。

## 执行顺序

1. **来源与状态冻结** 已完成。生产页面、v8 模板、alaxee-kit、五页结构、19 个设置页签和五类空状态已登记。
2. **离线预检统一入口** 已完成。`python scripts/ui_system_audit.py` 检查文件来源、本地资源、v8 生成一致性、页面导航对应关系、设置页签、空状态标记和 v8 外部 URL。
3. **隔离快照与交互回归** 已完成。使用 `python -I -B -X utf8 tests/e2e/run_isolated_layout.py` 和 `--interaction-audit`，五个宽度均通过。
4. **生产视觉改造** 暂停在主人选择前。现有快照没有发现需要直接改变已定案的陪伴舞台、语音线、星海、动效契约或文案的差异。下一批若要重做生产样式，应先由主人决定是否把 v8 原型的组件级样式向正式页面迁移，再单独冻结反例。

## 已实现

- 新增 `scripts/ui_system_audit.py`，把来源、离线资源、生成模板和状态覆盖放入同一入口。
- 新增 `tests/test_ui_system_audit.py`，固定 UI 来源图和 v8 单文件生成一致性。
- v8 生成结果按换行归一化后与当前 `index.html` 一致，当前源文件哈希前缀为 `7b6b57318e93`。
- 补齐本地 `.venv` 与语音检查依赖后，`python -B tests/e2e/run_ui_check.py` 在桌面、小窗口和手机宽度完成 `88/88` 项检查。

## 验收清单

- [x] 基于指定 `main` `9f8f9c4464b43a14e2867632e8303a17a67fa954`。
- [x] 生产页面、v8 模板和可复用样式来源有明确路径。
- [x] 五个页面、19 个设置页签和五类空状态有覆盖记录。
- [x] 离线预检退出码为 0，`tests/test_ui_system_audit.py` 为 `2 passed`。
- [x] 五个宽度布局快照通过，五个宽度交互审计为 0 项异常。
- [x] 四时分页禁用按钮实际渲染对比度均达到 4.5 以上。
- [x] 隔离页面自检 `88/88` 通过，包含语音设置、语音通话和独立房间页面检查。
- [ ] `scripts/verify.py --ui` 首轮主体测试为 `3395 passed, 136 skipped`，首次因缺少根目录 `.venv` 在 `run_ui_check.py` 入口返回 2；补齐本地依赖后已单独重跑页面自检并通过，未重复耗时相同的全量测试集。
- [ ] `memory/supabase` 依赖未安装，本轮未验证云端记忆服务，仅验证隔离 UI 页面。
- [ ] 真实用户设备、真实模型、云端数据和生产服务未验证。
- [ ] 生产视觉下一批迁移方向等待主人选择。

## 回滚与停止点

本轮新增检查脚本、测试和任务卡均可由单次提交回滚，不改变运行时接口和数据。停止点是把离线检查与快照结果交回主窗口，等待主人决定是否启动下一批生产视觉迁移。

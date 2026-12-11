# 本轮可靠性整改盘点与验证记录

## 范围和状态

本记录描述本次交付审查时工作分支上的改动及验证，不代表已合并、发版或已在用户电脑运行。此轮冻结新增产品功能，以核对既有补丁、测试和剩余风险为目标。文件清单以 `git status --short` 为准；审查时约 52 个跟踪文件有修改，另有新增模块、测试和 74 张未跟踪模拟截图。截图是此前审查证据，暂不作为发布内容或自动纳入提交；未经逐项判断不删除。

## 已修改与证据

| 范围 | 已做 | 验证边界 |
|---|---|---|
| 网页布局与输入 | 多页面窄屏、焦点、草稿、旧响应；保留卡片直属长说明折叠；没有全局设置操作行右对齐 | Chromium 四宽度隔离模拟；不等于真实 Windows、真实字体或真实设备验证 |
| 本地设置和 Key | 同进程写入协调、单文件原子替换、待切换服务和共享 Key 保护 | 多文件更新非事务；不保护所有外部进程 |
| 模型与评估 | 模型切换/收藏/组状态、模型检测互斥、检测身份、缓存按 Key 分离 | 模拟模型服务；旧客户端或跨进程不覆盖全部保护 |
| 任务、历史、记忆 | 定向停止、运行身份、同步冲突、整理互斥、撤回与不明状态 | 未连接生产云、未处理真实项目；部分多步撤回非事务 |
| 语音与设备 | 组件与设置状态保护、远程朗读快照校验、草稿保护 | 未连接真实服务器、语音设备或 Windows Hello；同实例保护 |
| 更新、自修复、体检 | 进程内活动协调、排队和结果不明保护、重启时保留草稿、体检首次读与调度互斥 | 跨进程 Git/外部程序不受保护；体检两份报告非事务；真实安装器和重启未验证 |
| 工作心得、交接与自动看价 | 基准校验、过期运行/盯价结果保护、人工核对 | 模拟数据；外部服务和真实业务效果未验证 |

## OAuth 间歇失败的排查

发现并用确定性回归复现了一处真实竞争：登录回调线程投递 Future 后才写入 `connecting`，事件循环若先完成连接，回调线程可能把 `connected` 覆盖回 `connecting`。已将状态更改与 Future 完成放在同一事件循环，并在唤醒 Future 前设置状态；回归先在旧代码失败，再在修改后验证。随后完整 `tests memory` 复验通过，OAuth 模拟流程又连续单独运行 5 次通过；此前全量失败只观察到 `connecting`，没有捕捉线程时序，**不能断言这就是那次失败的根因**；也不能排除网络、服务或其他异步等待问题。

## 集中验证

- `git diff --check`：无空白错误；`node --check yuandai/webui/app.js`：语法检查通过。
- 四宽度界面回归：隔离数据、浏览器阻止跨源 HTTP(S)、隔离后台禁止外部 DNS 和外连，320/390/768/1280 均完成。后台已停止；结果不代表真实设备测试。
- 首次全量 `python -m pytest tests -q -ra`：2212 passed、2 skipped、11 failed。9 个失败因隔离 HOME 的 MCP 子进程无法找到 `mcp`，日志明确为 `ModuleNotFoundError`；为隔离 HOME 关联现有依赖后，这 9 项单独重跑均通过。其余 2 项是界面提示测试按旧代码的固定字符串数量断言，评估按钮已共用处理器、部分异常改为不明状态；已改成检查共用守卫和提示/错误通道，并补充浏览器行为检查，不能将其视为产品所有诊断路径都已验证。
- 全量复验（修正 HOME 依赖后）：2222 passed、1 failed、2 skipped、40 warnings，耗时 530 秒。失败为 `tests/test_extensions.py::test_mcp_remote_web_login_oauth`：模拟授权回调后 20 秒内仍为 connecting；单独重跑该项和整组 `tests/test_extensions.py`（25 项）均通过，原因尚未确定，不能将它归因于隔离依赖或宣称全量通过。跳过项为缺少 `pandas` 与 `docx`。
- 修复后的 `python -m pytest tests memory -q -ra`：2333 passed、2 skipped、134 subtests passed、40 warnings，耗时 501.74 秒。跳过项仍为 `pandas` 和 `docx`；新增第二条过期回调回归是在该次收集后加入，已随 `tests/test_extensions.py` 单独通过（27 项）。全量测试进程未施加进程级网络封锁，不能据此宣称不存在任何外网连接。
- `python -m pytest memory -q -ra`：109 passed、134 subtests passed；包括合成临时数据下 Node/Python 跨进程写入测试，不能外推到其他模块的跨进程安全。
- `node --test test_memory_safety.mjs test_memory_update.mjs test_memory_inspection.mjs`：95 passed；本地临时 PostgreSQL 模拟云测试 `memory/supabase/test.mjs`：21 项通过。未连接真实云。
- 界面回归新增普通提示不报告、错误提示报告的浏览器行为检查后再次运行，四个宽度均通过。

## 未完成与交付阻塞

1. 此前全量 OAuth 失败的确切根因尚未证实；修复可复现的竞争后全量及重复模拟测试通过，但间歇性问题不能由此证明完全消失。
2. 大补丁尚需进一步逐功能交叉审查；此前分组测试并不等于全量审计。
3. 同进程锁不保证多进程、外部 Git 或第三方客户端协调；多个文件的写入、撤回、更新也不保证共同回滚。
4. Windows 安装包、真实设备、系统字体、真实模型接口、生产云同步及长期运行尚未验证。
5. 未知结果的提示和上报语义覆盖面很大，尚未逐一验证每条诊断路径；上报内容也需避免包含密钥或私人内容。
6. 本记录不是收益或真实任务完成证明；未触发真实赚钱项目或外部平台操作。

## 下一步

重点代码审阅、可选依赖测试及界面测试安全兜底已执行；Windows / 真机验证仍待具备环境后进行。目前建议作为待审补丁，不直接发版。截图保持未跟踪，不自动纳入提交。提交、推送、发版前先向用户说明。

## 本轮交叉审阅与窗口尺寸

- 审阅范围包括设置和 Key 的原子写/锁、云设置同步冲突、任务定向停止与断流、更新与修复互斥、模型切换和工作目录的旧状态保护，以及相关错误提示；这是重点路径审阅，不等于全部代码、所有锁顺序或全部敏感信息流已经审计。已知多进程和多文件事务局限仍然成立。
- 发现云设置恢复和备份私密配置时，临时文件原来先以进程默认权限写入，再改为仅本用户可读写。现改为独占创建受限临时文件、替换失败时清理；模拟失败回归检查 POSIX 临时文件在替换前即为 0600、原文件不变。Windows ACL、文件系统异常和崩溃残留未实测，不能据此声称所有平台密钥存储均安全。
- 桌面窗口原已有 16:10 默认：初始 1280×800，首次显示按工作区缩放、居中，保留用户后来拖动的大小和位置，不锁死比例；没有强制重置用户已有窗口位置。示例：1920×1040 工作区为约 1190×744，1366×728 为约 1002×626。新增多显示器坐标及 DPI 的纯计算回归；两种尺寸的隔离 Chromium 界面回归通过。真实 Windows pywebview、系统缩放和多屏窗口放置仍需实测。测试首次点击网络检测时发生滚动定位竞争，补充等待控件可点击后重跑通过。
- 可选依赖仅安装在临时目录，不改项目依赖：原缺 `pandas` / `python-docx` 的股票和文档测试重跑 9 项通过。一次完整复验为 2344 通过、1 失败：测试期间本轮修改了受 CodeWatch 监视的 `native_window.py`，`/api/ping` 按设计返回 stale，故该轮不算完整通过；代码停止修改后的最终复验：2345 passed、134 subtests passed、40 warnings、无跳过，耗时 501.15 秒。测试进程未进行进程级外网封锁；不宣称绝无外连。

## 拟交付范围（审查时）

- 已跟踪的 `yuandai/` 运行代码、界面文件及相关 `tests/` 的改动；新增 `yuandai/api/remote_tts.py`、`task_actions.py`、`update_guard.py`，新增配置原子写和隔离界面回归及启动器、相关测试和文档。
- `screenshots/ui-review/` 共 74 张约 33 MB：保留在工作区，不默认纳入提交；临时测试依赖和测试数据不属于交付内容。
- 提交前仍须逐项确认变更清单以及敏感数据，向用户说明；未授权推送或发版。

## 隔离界面回归的安全兜底

- 新增 `tests/e2e/run_isolated_layout.py`：自动建立临时配置、工作区与 HOME，禁用后台自动行为，不继承密钥或代理；更新和修复目录指向空目录。只监听本机随机端口；启动器和页面脚本用临时随机标记校验，脚本拒绝非本机地址。
- 服务端拒绝全部非 GET/HEAD；浏览器对未匹配的非 GET/HEAD 和跨源 HTTP(S) 请求默认阻止，已模拟的交互仍直接获得假响应。禁用页面 WebSocket、绕过 Service Worker；服务进程 Python socket 限制外连和 DNS。
- 自动检查 POST/PUT/PATCH/DELETE 和跨源拦截，校验端点无标记请求被拒，外部地址在发请求前被拒；隔离环境变量测试确认不继承合成 Key、代理和真实数据路径。新启动器下 320/390/768/1280、1190×744、1002×626 界面回归通过；相关 Python 测试 39 passed。
- 使用方法与限制见 `tests/e2e/README-layout.md`。这不是操作系统级沙箱，无法证明所有子进程、原生库或网络机制无外连；Python 全量测试未施加进程级网络封锁。Windows 和真实设备仍未验证。程序运行代码未改动，不重跑上次完整 Python 测试；新增安全测试及相关组已单独运行。

## 提交前文件审查清单（审查时）

当前拟纳入 52 个已跟踪修改文件和 9 个新增文本文件，共 61 个；没有删除已跟踪文件。清单是拟议范围，不代表已经批准提交。

### 后端和桌面程序（25）

- `yuandai/api/brain.py`
- `yuandai/api/checkup.py`
- `yuandai/api/memory.py`
- `yuandai/api/model_groups.py`
- `yuandai/api/remote_tts.py`（新增）
- `yuandai/api/task_actions.py`（新增）
- `yuandai/api/update_guard.py`（新增）
- `yuandai/api/workspace.py`
- `yuandai/checkup.py`
- `yuandai/cloud_settings.py`
- `yuandai/config.py`
- `yuandai/evolve.py`
- `yuandai/exam_auto.py`
- `yuandai/flips.py`
- `yuandai/improve.py`
- `yuandai/local_tts.py`
- `yuandai/mcp_client.py`
- `yuandai/memory_keeper.py`
- `yuandai/model_trial.py`
- `yuandai/native_window.py`
- `yuandai/self_repair.py`
- `yuandai/server.py`
- `yuandai/skill_admit.py`
- `yuandai/tts_remote.py`
- `yuandai/ventures.py`

### 网页界面（6）

- `yuandai/webui/app.js`
- `yuandai/webui/index.html`
- `yuandai/webui/markdown.js`
- `yuandai/webui/starmap-webgl.js`
- `yuandai/webui/starmap.js`
- `yuandai/webui/style.css`

### 测试和路由快照（29）

- `tests/e2e/README-layout.md`（新增）
- `tests/e2e/run_isolated_layout.py`（新增）
- `tests/e2e/ui_layout_regression.mjs`（新增）
- `tests/route_snapshot.txt`
- `tests/test_checkup.py`
- `tests/test_cloud_settings.py`
- `tests/test_config_atomic.py`（新增）
- `tests/test_evolve.py`
- `tests/test_extensions.py`
- `tests/test_flips.py`
- `tests/test_hint_toasts.py`
- `tests/test_improve.py`
- `tests/test_live_answer.py`
- `tests/test_local_brain.py`
- `tests/test_memory.py`
- `tests/test_model_groups.py`
- `tests/test_model_library.py`
- `tests/test_outing.py`
- `tests/test_self_repair.py`
- `tests/test_server.py`
- `tests/test_skills.py`
- `tests/test_starmap_webgl.py`
- `tests/test_tts_remote.py`
- `tests/test_ui_audit_guard.py`（新增）
- `tests/test_updates.py`
- `tests/test_voice.py`
- `tests/test_webui_feel.py`
- `tests/test_window_frame.py`
- `tests/test_workspace.py`

### 交付文档（1）

- `docs/RELIABILITY_AUDIT.md`（新增）

### 保留但排除

- `screenshots/ui-review/`：74 张 PNG，约 33 MB，保留原状，不纳入拟提交列表；未逐张核验截图内容是否含私密信息。
- `tests/e2e/node_modules/`：已有 ignore 规则，约 107 MB，不纳入；临时依赖、测试数据和浏览器文件也不纳入。

### 安全和验证边界

- 此前对已跟踪文件新增行及当时 6 个新增文本文件进行了常见私钥、凭据和 JWT 模式扫描，并检查通用赋值命中；模式扫描不能识别所有密钥，也不覆盖截图与旧代码。后续新增的隔离启动器及安全测试只含随机生成或合成标记；提交前仍应最终复核。
- 最近完整 Python 测试为 2345 passed、134 subtests passed、40 warnings、无跳过；临时安装了可选依赖，不代表每个部署环境具备这些依赖。之后新增一个安全单测已单独通过。
- 真正的 Windows 窗口、真实设备、云、多进程及多文件事务仍未完成验证。此前 OAuth 间歇失败的确切根因没有证实。
- 本条记录形成时尚未提交、推送或发版；操作前向用户说明，最终状态以 Git 和本次交付说明为准。

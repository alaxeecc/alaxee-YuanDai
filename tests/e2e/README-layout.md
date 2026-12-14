# 隔离界面布局回归

仅用于合成数据，不要对真实远黛实例执行。此测试会模拟点击、设置草稿和断线等行为。

## 准备和运行

- 安装项目 Python 依赖；在 `tests/e2e` 运行 `npm ci` 安装该目录锁定的 Node 依赖。
- 准备可运行的本机 Chrome / Chromium，并设置 `CHROME_PATH` 为其可执行文件。Linux 上无头 Chromium 还可能需要系统共享库；如需自定义库目录可设置 `LD_LIBRARY_PATH`。
- 在仓库根目录运行：

```sh
CHROME_PATH=/path/to/chromium UI_WIDTHS=320,390,768,1280 python tests/e2e/run_isolated_layout.py
# 可选：检查桌面默认窗口近似尺寸
CHROME_PATH=/path/to/chromium UI_WIDTHS=1190 UI_HEIGHT=744 python tests/e2e/run_isolated_layout.py
CHROME_PATH=/path/to/chromium UI_WIDTHS=1002 UI_HEIGHT=626 python tests/e2e/run_isolated_layout.py
```

PowerShell 用 `$env:CHROME_PATH = '浏览器可执行文件路径'` 和 `$env:UI_WIDTHS = '320,390,768,1280'` 后运行同一 Python 脚本。Windows 未指定时会自动查找 Edge 或 Chrome。

### 复现流光交互与信息展示问题

设置好 `CHROME_PATH` 后，在仓库根目录用 PowerShell 执行：

```powershell
$env:UI_WIDTHS = '1280,760,390,320'
$env:UI_HEIGHT = '720'
python tests/e2e/run_isolated_layout.py --interaction-audit
```

该模式已纳入 `python scripts/verify.py --ui`。它复用隔离保护，逐宽度报告异常，有异常退出 1。检查网页首屏遮罩、顶栏隐藏、拖动换边及中途收起时首页输入位置、草稿换行、齿轮中心、Ctrl+K 跳转后返回子页、版本入口、自然周，以及点击四处说明是否触发下拉框。v1.7.1 的[复现记录](../../docs/postmortems/2026-12-14-flow-171.md)有已知失败；该模式不替代默认布局回归或原生窗口冷启动验收。

长模型名场景使用模拟回复事件和旧对话。两轮对话检查顶部单行简称、菜单全名和服务商、首行命中、自动切换摘要、缓存时间、两侧停靠间距，以及回复下方固定的 token、用时、tok/s。十轮对话再查末条可见性、大用量、旧记录缺值、切页返回和“回到最新”。每档在 `screenshots/clarity/` 输出 `chat`（默认）、`menu`（菜单）、`stats`（隐藏顶部型号）、`reading`（十轮）、`large`（长用时和大用量）。另用 `run_ui_check.py` 的隔离程序检查触屏单行统计、自动选入记忆、从记忆页更正、重载与恢复。人工复核[显示依据](../../docs/W_UI_COPY.md)，尤其看渐变边缘、换行和焦点。

默认布局回归还模拟备用模型查找与检测列表乱序返回、重复点击、开关读取失败和恢复。主流程用隔离程序实际点击查找，分别核对请求、空结果和开关保存。

回复统计一致性：主流程比较刷新前后、新建后从历史重开时的内容和数字，等历史层收起后截图。四档交互另外模拟挂断后任务完成、主动消息随后到达，检查原回复与重载结果一致，且主动消息没有接走统计。

启动器创建临时 HOME、配置、工作区和数据目录，以空账号环境启动只监听本地的服务，禁用自动思考、模型池和房间后台；正常结束或失败时关闭服务并清理临时数据。读取源码和静态资源使用当前仓库，但更新/修复目录指向空工作区。Node 脚本要求与启动器生成的一次性随机标记匹配，不接受非本机地址。

浏览器对未匹配的写请求（非 GET/HEAD）和跨源 HTTP(S) 请求默认拦截；服务端也拒绝所有非 GET/HEAD 请求。测试明确模拟的写请求由浏览器直接返回假结果，不会发给后台。运行时会检查 POST、PUT、PATCH、DELETE 及跨源拦截。页面 WebSocket 被禁用，服务进程 Python socket 的外部连接和 DNS 被限制。

**边界：**这些是测试保护，不是操作系统网络或进程沙箱；Python 的限制不自动约束子进程、所有原生库或所有网络机制。不要通过手动构造标记来连接其他服务。浏览器使用 `--no-sandbox` 运行，只应加载可信的隔离测试内容。此回归不能代替真实设备、Windows、真实模型或云端验证。

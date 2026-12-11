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

PowerShell 用 `$env:CHROME_PATH = '浏览器可执行文件路径'` 和 `$env:UI_WIDTHS = '320,390,768,1280'` 后运行同一 Python 脚本。实际 Windows 运行与窗口效果尚未验证。

启动器创建临时 HOME、配置、工作区和数据目录，以空账号环境启动只监听本地的服务，禁用自动思考、模型池和房间后台；正常结束或失败时关闭服务并清理临时数据。读取源码和静态资源使用当前仓库，但更新/修复目录指向空工作区。Node 脚本要求与启动器生成的一次性随机标记匹配，不接受非本机地址。

浏览器对未匹配的写请求（非 GET/HEAD）和跨源 HTTP(S) 请求默认拦截；服务端也拒绝所有非 GET/HEAD 请求。测试明确模拟的写请求由浏览器直接返回假结果，不会发给后台。运行时会检查 POST、PUT、PATCH、DELETE 及跨源拦截。页面 WebSocket 被禁用，服务进程 Python socket 的外部连接和 DNS 被限制。

**边界：**这些是测试保护，不是操作系统网络或进程沙箱；Python 的限制不自动约束子进程、所有原生库或所有网络机制。不要通过手动构造标记来连接其他服务。浏览器使用 `--no-sandbox` 运行，只应加载可信的隔离测试内容。此回归不能代替真实设备、Windows、真实模型或云端验证。

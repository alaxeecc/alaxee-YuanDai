# 远黛 安装包

这里只放远黛的 Windows 安装包，程序源码不在这里。

**下载：** 右边 Releases 里最新的那个，下载 `YuanDai-Setup-版本号.exe`，双击安装。

- 没有代码签名，Windows 会提示“未知发布者 / Windows 已保护你的电脑”：点“更多信息”→“仍要运行”。
- 装到 `%LOCALAPPDATA%\Programs\YuanDai`，不需要管理员权限；桌面和“开始”菜单里各有一个“远黛”。
- 她的东西（设置、记忆、聊天、API Key）在 `%LOCALAPPDATA%\YuanDai\data`，安装、更新、卸载都不会动它们。
- 以后有新版本，远黛顶上会提示，点“更新”就自己下载、装好、重新打开。

安装包由 `.github/workflows/build.yml` 自动做：远黛的程序有新改动时，在 GitHub 的 Windows 机器上打包并发布。

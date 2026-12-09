# tools/dev-map-viewer.html

独立单文件「开发树查看器」：不用打开远黛工作区，双击这个 HTML 就能看任何仓库里的开发树。它有“脑图（可缩放）”视图：滚轮缩放、拖拽平移、点开发线折叠/展开，适合整体扫一眼。

## 怎么用（设置一次，以后不用每次保存）

1. 可以直接收藏固定链接：<https://alaxeecc.github.io/alaxee-dev-map-template/> —— GitHub Pages 已开启，打开会自动跳到查看器。
2. 或下载本仓库后，双击 `tools/dev-map-viewer.html`。
3. 任选一种连接方式：
   - **GitHub 仓库（推荐）**：粘 `owner/repo` 或仓库网址，点“连接并打开”。下次打开时，页面会自动读取 `docs/DEV_MAP.md` 的**最新内容**；
   - **记住本地文件（推荐给私有仓/本地仓库）**：点“一次选中并记住仓库里的 docs/DEV_MAP.md”，浏览器会记住文件句柄；下次打开页面时，如果权限已授予会**自动读取最新内容**；没记住时点“一点打开最新内容”即可（Chrome / Edge 支持）；
   - **拖入**：只看一眼的静态副本，不会自动更新；
3. 私有仓库：在“GitHub token（私有仓必填）”下面点 **“一键打开 token 表单（已预填只读）”**（只读 Metadata/Contents、90 天过期），在 GitHub 页面点生成并复制；粘贴 token 后点 **“读取我的仓库列表”** 直接选仓库，不用手写 owner/repo。公共仓库不用填。

## 说明

- token 只发给 GitHub API，不会写进仓库；默认只存本次会话，勾选才记在本机浏览器。页面不能替你生成 token（GitHub 不允许）；它只把只读 token 表单预填好，并可用 token 列出你有权限的仓库供选择。
- 页面不依赖网络、框架、CDN；远程读取只访问 GitHub API。
- “刷新”按钮会重新读取当前来源：GitHub 来源拉远程最新，记住的本地文件重新读本地；普通拖入不重新读取。
- 这是 `templates/dev-map/tools/dev-map-viewer.html` 的同步副本，两份必须一起改（`tests/test_guards.py` 会查漂移）。

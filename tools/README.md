# tools/dev-map-viewer.html

独立单文件「开发树查看器」：不用打开远黛工作区，双击这个 HTML 就能看任何仓库里的开发树。

怎么用：

1. 下载本仓库后，双击 `tools/dev-map-viewer.html`。
2. 任选一种连接方式：
   - **拖入**目标仓库里的 `docs/DEV_MAP.md`（最稳，完全离线）；
   - 粘 GitHub 仓库地址，例如 `owner/repo` 或 `https://github.com/owner/repo`；
   - 粘带分支的文件链接，例如 `https://github.com/owner/repo/blob/main/docs/DEV_MAP.md`。
3. 私有仓库：在“私有仓库（可选）GitHub token”里填一个只读 Contents 权限的 token；公共仓库不用填。

说明：

- token 只发给 GitHub API，不会写进仓库；默认只存本次会话，勾选才记在本机浏览器。
- 页面不依赖网络、框架、CDN；远程读取只访问 GitHub API。
- 这是 `templates/dev-map/tools/dev-map-viewer.html` 的同步副本，两份必须一起改（`tests/test_guards.py` 会查漂移）。

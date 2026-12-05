# vendor

随安装包一起发的第三方代码。**不放 CDN 链接**：远黛装在别人的 Windows 上，不一定有网，星海也不能因为取不到库就空白。

| 文件 | 版本 | 许可 | 用在哪 |
|---|---|---|---|
| `three.min.js` | three.js r149（UMD 构建） | MIT（见 `three.LICENSE`） | `starmap-webgl.js`（记忆星海） |

升级时只换这一个文件，然后跑 `tests/test_starmap_webgl.py`。UMD 构建是故意的：网页里用的是普通 `<script>`（不是 module），app.js 也是普通脚本，换 ESM 要改整套加载顺序。

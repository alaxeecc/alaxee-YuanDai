# 流光 · 跨软件界面模板

这是一套可单独使用的网页控件，和一个用它做成的手稿批阅器「折页」。**试用只拿一个 HTML；在别的软件里复用只拿一份 CSS 和一份 JS。** 不需要远黛、服务端、账号或联网。正式界面的问题与复现方法另见[审查报告](AUDIT.md)，这里没有改动正式程序或品牌套件。

## 先试三个动作

用现代浏览器打开 [flow-portable.html](flow-portable.html)。如果内嵌预览限制脚本或下载，保存到本地再双击。

1. 点《末班渡船》正文里的 **②**，在页边查看批注，按 `Esc` 回到原来的编号。按键盘 `Tab` 走到「批注」，用 `→` 切到「修订」。
2. 采纳一句修订，观察原文同步变化。悬停在「撤销」上，等五秒后仍能撤销。让提示自行消失，再到「记录 → 撤销上一步」。每篇只保留**最近一步**，不是多级历史回滚。
3. 「写批注 → 试用选项 → 模拟下一次保存失败」，输入一句话后保存。错误与重试按钮留在编辑框里，文字不丢；再点一次即可保存。右上角可以切换明暗和减少动效。

三篇手稿都是示例。**刷新或关闭会丢失本次编辑**；「导出」生成含正文、批注和未采纳修订的 UTF-8 文本，不是可回载的项目文件。仅外观和减动偏好尝试保存在浏览器本地。

## 迁移时怎样拆

| 层 | 文件 | 带到下一个软件的内容 |
|---|---|---|
| 公共视觉 | [flow.css](flow.css) | `.fp` 内的明暗配色、字体、按钮、输入框、开关、选中胶囊、弹窗、抽屉和反馈样式 |
| 公共交互 | [flow-core.js](flow-core.js) | 标签键盘操作、焦点归还、偏好同步、可撤销提示、挂载与释放。无网络请求，没有业务数据 |
| 折页示例 | [index.html](index.html) · [reader.css](reader.css) · [reader.js](reader.js) · [ferry.webp](ferry.webp) | 版式、手稿、批注锚点、筛选、失败演练、撤销记录、导出和本地自绘的渡船插画。换产品时替换这一层 |
| 构建与复核 | [build.mjs](build.mjs) · [check.mjs](check.mjs) | 从源码生成单文件，比较两者是否一致，并分别断网操作。不是运行依赖 |

**保持一致的是用法，不是题材。** 先选一个主要工作对象，把最常用的操作放到它旁边；详情临时展开，处理完回到原位置。折页是「手稿—批注—原句」，任务软件可以是「清单—任务详情—原行」，媒体工具可以是「画面—标记—原时间点」。不用复制渡船，也不把远黛的房间、呼吸、天气、四时和星脉做成通用装饰。

## 最小接入：换成任务清单

复制 [proof.html](proof.html)、[flow.css](flow.css) 和 [flow-core.js](flow-core.js) 到同一目录，双击 `proof.html` 即可试用。也可以把下面的代码另存为 UTF-8 HTML。它没有引入 `reader.*`，不需要手稿、插画或构建工具。「完成」只改变本页状态；五秒提示消失后，仍可从「已完成」恢复任务。

```html
<!doctype html>
<html lang="zh-CN">
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>校对清单</title>
<link rel="stylesheet" href="flow.css">
<body style="margin:0">
<main class="fp" id="proof" style="padding:24px; min-height:100dvh">
  <h1>校对清单</h1>
  <div class="fp-tabs" role="tablist" aria-label="任务状态">
    <button type="button" role="tab" data-fp-tab="todo" aria-selected="true">待办</button>
    <button type="button" role="tab" data-fp-tab="done">已完成</button>
  </div>
  <section role="tabpanel" data-fp-panel="todo" tabindex="0">
    <p>核对目录页码</p><button class="fp-btn fp-primary" type="button">标为完成</button>
  </section>
  <section role="tabpanel" data-fp-panel="done" tabindex="0" hidden>
    <p>暂无已完成任务。</p><button class="fp-btn fp-outline" type="button" hidden>恢复到待办</button>
  </section>
</main>
<script src="flow-core.js"></script>
<script>
  const root = document.getElementById('proof');
  const ui = FlowPortable.mount(root);
  const [todo, done] = root.querySelectorAll('[role=tabpanel]');
  function move(finished) {
    todo.querySelector('p').textContent = finished ? '没有待办了。' : '核对目录页码';
    done.querySelector('p').textContent = finished ? '核对目录页码' : '暂无已完成任务。';
    todo.querySelector('button').hidden = finished;
    done.querySelector('button').hidden = !finished;
    ui.activate(finished ? 'done' : 'todo');
    ui.notice(finished ? '已完成校对' : '已恢复到待办', finished ? () => move(false) : undefined);
  }
  todo.querySelector('button').addEventListener('click', () => move(true), {signal: ui.signal});
  done.querySelector('button').addEventListener('click', () => move(false), {signal: ui.signal});
</script>
</body>
</html>
```

### 组件约定

- 每页加载一次普通脚本，先把结构放入 DOM，再 `FlowPortable.mount(root, {storage, key})`。根元素必须有 `.fp`，用独立的块级容器，不要直接挂在整个应用的 `body` 上。样式限于根内，但不是 Shadow DOM 隔离。可并列挂载多个根；不要嵌套不同动效策略的根。
- `storage` 和 `key` 均可省略。只在两者都有时读写 `key:theme` 和 `key:calm`；不同产品使用不同前缀。浏览器可能在获取 `localStorage` 本身时抛错，取值也要用 `try/catch`，可参考 [reader.js](reader.js)。
- 标签：每组 `role="tablist"` 要有名称，至少一个 `role="tab"`；`data-fp-tab` 与 `data-fp-panel` 在同根内按**唯一键**配对，内容区给 `role="tabpanel"`。脚本管理 ID、关联、选中、隐藏和唯一 Tab 停靠点。左右键、Home、End 直接切换，适合即时内容。若面板要慢加载，改用显式确认后请求，不把浏览标签当提交。
- 弹窗：用原生 `<dialog class="fp-dialog">`，内有 `h2` 和 `type="button" data-fp-close` 的关闭按钮；加 `.fp-drawer` 变成侧边详情。`ui.open(dialog, trigger)` 让背景不可交互，`Esc`、关闭按钮、点击外侧或 `ui.close()` 结束。列表重绘后原入口不存在时，由宿主按稳定键还焦或选定邻近入口。普通下拉选项不要套模态。
- 偏好：外观用 `select[data-fp-theme]`，值为 `auto / light / dark`；减动用 `button.fp-btn.fp-switch[data-fp-calm]`，带 `role="switch"` 和 `aria-checked`。可直接参考 [index.html](index.html) 的页头。系统减动优先，不能在应用内强行打开动画。

| 接口 | 约定 |
|---|---|
| `ui.activate(key, focus = true)` | 切换标签；代码同步但不应抢焦点时传 `false` |
| `ui.open(dialog, trigger)` / `ui.close(restore = true)` | 同一实例只打开一层模态；默认回到触发器。需要主动跳到新标题时由业务层接管焦点 |
| `ui.notice(text, undo?)` | `role="status"` 普通提示约 2.8 秒，有撤销回调时为 5 秒。新提示替换旧提示，空字符串清空。悬停、焦点在提示内、文档隐藏或本实例打开模态时暂停 |
| `ui.signal` / `ui.unmount()` | 用信号绑定业务监听；销毁时释放本实例的监听、尺寸观察、提示计时和计时环，关闭弹窗。不批量取消宿主动画 |
| `fp:tab` / `fp:preferences` | 前者从标签组冒泡，`detail` 是键；后者直接在根上发出，**不冒泡**，`detail` 为 `{theme, scheme, reduced}`。要读首次事件须在挂载前监听，也可直接读 `root.dataset.fpScheme` / `fpMotion` |

**框架接入。** 同一根重复 `mount` 返回原实例，不会更新选项。标签、面板和弹窗结构在挂载时扫描；替换这些节点时先卸载再挂载。框架只管理内容，不要同时逐帧改写核心管理的 `hidden`、`id`、`aria-selected` 和 `tabIndex`。以已加载两份公共文件的 React 客户端组件为例：

```jsx
'use client';
import {useEffect, useRef} from 'react';

export function ReviewPane({children}) {
  const ref = useRef(null);
  useEffect(() => {
    const ui = window.FlowPortable.mount(ref.current);
    return () => ui.unmount();
  }, []);
  return <section className="fp" ref={ref}>{children}</section>;
}
```

Vue 在 `onMounted` / `onBeforeUnmount` 配对；Svelte 在 `onMount` 返回清理函数；Astro 换页前清理旧根。WebView 需支持 `dialog.showModal()`、容器查询、`:has()`、`ResizeObserver`、Web Animations 与事件 `signal`。不支持内联脚本的宿主使用源码分离版，保留自己的安全策略。纯原生软件复现下表与键盘、焦点、失败恢复规则，不直接运行这段网页代码。

## 视觉与动效配方

| 语义（变量前缀 `--fp-`） | 浅色 | 深色 |
|---|---|---|
| `bg` 窗底 / `paper` 内容 / `side` 辅助区 | `#F6F0F2` / `#FFFCFA` / `#FCF6F6` | `#19131D` / `#241B26` / `#2C202D` |
| `ink` 正文 / `muted` 次要文字 | `#33232C` / `#735E69` | `#F9EDF4` / `#CEB8C6` |
| `accent` 主操作 / `on` 按钮文字 | `#A33163` / `#FFFFFF` | `#F7A8C9` / `#321728` |
| `soft` 标注底 / `strong` 主操作悬停 | `#F8E4EB` / `#89234E` | `#513043` / `#FFBDDB` |
| `danger` 错误字 / `danger-bg` 错误底 | `#9A2728` / `#FFEBE6` | `#FFB3A3` / `#4D292C` |

- **用色**：暖粉只标当前对象和主要动作。换品牌时成对替换前景和背景，在公共样式之后分别覆盖 `.fp.my-app` 和 `.fp.my-app[data-fp-scheme=dark]`。按实色相对亮度计算：主按钮字浅 / 深 **6.61:1 / 8.84:1**，次要字对辅助区 **5.56:1 / 8.36:1**。普通小字以 4.5:1 为下限；图片、渐变和半透明底要按实际字位复核。
- **排版**：操作用系统黑体，14px；说明 13px；正文默认 15px / 1.6。长文才改用宋体，17–19px，约两倍行高，行宽不超过 36em。大面 20px 圆角，输入框 12px，短按钮胶囊。焦点环 2px；小编号也留出至少 24×24px 的真实点击区域。
- **布局**：折页把主内容和页边放进同一张纸。页边宽 350–400px；按组件容器而非整屏判断，≤960px 改为上下排，≤610px 收紧工具栏，≤375px 加强封面文字区遮罩。其他软件按内容最小可读宽度确定断点，不必沿用插画或固定栏宽。
- **动效**：延续[果冻动效语法](../MOTION.md)。悬停变色 120ms；按压缩至 0.94，回弹与标签胶囊 240ms，`cubic-bezier(.34,1.56,.64,1)`。弹窗仅上移 8px、抽屉从右侧 22px 淡入，240ms，`cubic-bezier(.2,.8,.2,1)`。不要让用户等动画结束才能操作。
- **宿主映射**：公共层可继承 `--ax-font`、`--ax-serif`、`--ax-r-lg`、`--ax-r-pill`、`--ax-ui-ease`、`--ax-spring`，均有回退。明暗独立于产品时段；不推算房间光线，不改宿主全局变量。

## 换软件后也要过的检查

1. **停止与返回**：发起异步操作时记住本次编号，取消时作废。仅在编号仍有效时改界面；迟到的资源由原任务释放。停止未确认不能写成已停止。
2. **失败与空状态**：搜索无结果给「清除筛选」。输入错误就近提示和聚焦；保存失败保留草稿，`role="alert"` 与重试放在同一个可操作层。不要把恢复入口放进裁切、隐藏或 `inert` 的祖先。
3. **键盘与恢复**：全程不用鼠标试一次。`Esc` 先关模态；没有模态且焦点在当前根的非编辑区域时，才撤销当前提示。提示消失后仍能从业务入口恢复重要操作。
4. **减动与卸载**：系统或应用任一减动时，状态立即切换，焦点与选中仍可见。模板会停自己的 CSS 动画和撤销环，撤销期限照算。新增 Canvas、外链动画 SVG、视频和宿主 WAAPI 要自行响应偏好并提供静态状态；CSS 不会替它们停帧。反复进入、退出，不能重复触发或取消无关动画。

## 本地复核

仅修改示例时需要重建单文件，不要直接修改生成的 HTML。在仓库根目录执行（本次 Node 26.13.0；构建脚本需要支持 `import.meta.main` 的 Node 版本）：

```powershell
node design/ui/flow-portable/build.mjs
```

验收需要本机 Edge 与 `puppeteer-core`（从当前目录或仓库 `tests/e2e` 解析），非默认安装路径可设置 `EDGE_PATH`：

```powershell
node design/ui/flow-portable/check.mjs
```

2026-12-17，Windows / Edge 断网：折页源码、单文件与清单起步页合计 **312 项断言通过，0 失败，0 跳过**。折页检查单文件与源码一致、八档宽度（320–1280px）、主题与减动、键盘与还焦、筛选、失败重试、修订、撤销计时、导出内容、多根和重新挂载。另将本文的 HTML 与 `proof.html` 比对，在 320×680 下打开起步页，确认「撤销」中文显示正常、提示不挡恢复按钮，实点完成、恢复并分别用 Esc 和按钮撤销。未观测到页面脚本报错或 HTTP(S) 请求。

导出拦截检查文件名与 Blob，未测试系统保存对话框。未覆盖真实手机、读屏软件、旧 WebView、框架构建或真实后端；不代表正式客户端验收通过。

参考 [Lucian UX/UI 中文站](https://uxui.skyagentai.xyz/) 的 #048 标签跟随、#470 撤销、#090 原位重试、#273 行内详情。这里只借鉴操作方式，没有移入第三方代码、样式或素材。若实际移植该库组件，须另按其 MIT 许可保留版权和许可文本。

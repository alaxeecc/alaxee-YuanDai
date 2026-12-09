# 果冻动效语法（2026-12-08 落地）

> 他要 Magpie 那种“果冻、弹性、圆角、丝滑”的交互手感，但明确说：**不是舍弃现在的风格照着 Magpie 改**——我们现在的伴侣感（呼吸、光晕、暖粉）是对的，只借它的动效语法。
> 参照对象：Blinue/Magpie（WinUI 3 / Microsoft.UI.Xaml 原生应用）。它的果冻感来自四处，不是样式表：
> 1. 导航选中指示条的**弹簧滑动**（RepositionThemeTransition 系）；
> 2. 卡片/列表的**错峰让位**（`App.xaml: SettingsCardsAnimations = RepositionThemeTransition IsStaggeringEnabled="False"`）；
> 3. hover 的 **BrushTransition 83ms**（“跟手”，不是 200ms 慢速显色）；
> 4. **AnimatedIcon**（Lottie 三态：Normal / PointerOver / Pressed，按压带 overshoot 回弹）。
> 另外：WinUI 的弹簧感本质是 spring natural motion——**过冲曲线 + 短时长**，不是大位移、不是漂移。

## 远黛这边怎么落（webui 已合入的规则）

| 语法 | 落点 | 实现 |
|---|---|---|
| 果冻回弹曲线 | `--spring: cubic-bezier(.34, 1.56, .64, 1)`（`design/alaxee-kit/tokens.css` 早已有，webui 同步） | `style.css :root` |
| 按压回弹（90% 的“果冻感”） | 所有 `button:not(:disabled):active { transform: scale(.94) }`；transition 里 `transform 240ms var(--spring)` | `style.css` 两处 |
| 跟手 hover | 按钮 hover 从 200ms 压到 `--fast: 120ms` | `style.css: button{}` |
| 列表错峰入场 | `.set-pane.active > *` 第 1..8 个子项各延 40ms，`fade-up 300ms both` | `style.css` 末尾 |
| 选中指示条滑动 | `.seg`（聊天/陪伴）的 `::before` 胶囊：`--pill-x/--pill-w` 两个变量，`left/width 240ms var(--spring)` | `style.css` + `app.js: placeSegPill()`（setMode 尾、`document.fonts.ready`、`resize`） |
| 图标三态 | 发送（星爆 `star-pop`）、语音（`mic-bob`）、附件（`clip-tilt`）、设置齿轮（hover 转 60°） | `style.css` 末尾；不引 Lottie，纯 CSS/SMIL 同源 |
| 焦点环 | `button:focus-visible { outline: 2px solid var(--accent); outline-offset: 2px }` | `style.css` 末尾 |

## 明确不跟随（他说的“不舍弃我们的风格”的落实清单）

- **4–8px 小圆角**（Magpie 工具感）→ 保留 `--radius: 20px`、胶囊 999px。
- **Segoe 字体** → 保留 思源宋体/系统黑。
- **蓝色强调色**、暖米配色（Magpie 的米色侧栏是暖调，但远黛是暖粉/暮梅，更近她）——不动。
- **信息密度/设置卡片风格**：Magpie 的正确答案属于效率工具；远黛的设置页保持 20px 圆角暖面板。
- **伴侣舞台零改动**：呼吸光球、aura、ripple、starmap、房间 Canvas 2D——全是她的呼吸感，一处没动。
- **alaxee-kit 品牌套件不动**：那是独立交付物（打包进发布包），要动先走他那边的验收。

## 失效契约（无障碍）

- 系统“关闭动画效果”或设置里“少一点动效”时，`html.calm *` 与 `prefers-reduced-motion` 的 `animation: none !important; transition: none !important` 会杀掉全部上面新增的 keyframes；指示条的 transition 也随之消失（瞬时切换）。
- 新图标动画全是 :hover 一次性 `1` 次播放，不自循环、不累积状态。

## 第二批（12-09，做进程序）

- `.set-tab` 指示条改**弹簧滑动胶囊**：`.set-tabs::after`（3px、圆角胶囊、`--stab-x/--stab-w` + `--spring` 240ms），`app.js placeSetTabPill`（`showSettingsTab` / `resize` / `fonts.ready` 都量）；颜色默认强调色，夜里面板沿用今天实际生效的墨色（`--stab: var(--ink)`），设置深色玻璃用 `--x-accent`；`.set-tab.active` 不再自己画下划线（两排切换元素，`.seg` 和 `.set-tab`，现在是同一套语法）。
- `details` 开合时**兄弟让位**（`RepositionThemeTransition`）：点 summary 前（capture）快照同父级位置，`toggle` 后按差值 `translateY` 补偿、弹回原位（`cubic-bezier(.34,1.56,.64,1)`）；少一点动效 / 系统关动画时整个跳过；程序自动开合（没点 summary）不参与；`.sky-card` 是绝对定位浮层、本来就不推兄弟，不用管；`.mem-history` 等全是 details，自动被这条通用规则覆盖（没全铺，只铺“点开会推兄弟”的一种场景）。
- 守门：`tests/test_webui_feel.py` 两个测试（胶囊 + 兄弟让位）。
- **还是没做**：切换 `.set-tab` 时 tab 本身的 `font-weight 600` 会让宽度跳一下（胶囊跟随复测即可，Magpie 本身也是这样；等他电脑上看觉得跳再说）。
- AnimatedIcon 式 Lottie 图标（发送/语音/设置三个高频）：现有 SMIL/CSS 版本足够，真要 Lottie 再议（会引入运行时依赖）。

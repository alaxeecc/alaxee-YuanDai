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

## 没做的（后续批次的候选）

- 设置页 `.set-tab` 底部 2px 指示条改“滑动胶囊”（现在是颜色/边框的 120ms 切换，够丝滑，滑动版要对齐魔法线位置计算，风险收益不划算）。
- `.sky-card`、`.mem-history` 等组件的展开/收起加 `RepositionThemeTransition` 式的兄弟让位——要先量一遍哪些是“让位”场景，别全铺。
- AnimatedIcon 式 Lottie 图标（发送/语音/设置三个高频）：现有 SMIL/CSS 版本足够，真要 Lottie 再议（会引入运行时依赖）。

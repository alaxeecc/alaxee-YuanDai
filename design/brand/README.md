# 远黛 · 图标和 logo

图标来自 ALAXEE V11（阿拉曦的“曦”：晨光）——月牙守夜，晨星破晓。粉色版由 `design/ui/build_icons.py` 生成，白天“破晓”、晚上“守夜”两套。
**V12 打磨（2026-11-28）**：动效和构图不变，只是让它更好——见下面“这次改了什么”。

![打磨前后](预览-图标打磨.jpg)

| 文件 | 用途 |
|---|---|
| `icon-day-*.png` / `icon-night-*.png` | 图标静止画面，1024 / 512 / 256 / 128 / 64 像素用完整图；32 / 24 / 16 像素用小图标版 |
| `icon-day.ico` / `icon-night.ico` | Windows 图标（多尺寸；小尺寸自动用小图标版） |
| `icon-day-animated.svg` / `icon-night-animated.svg` | 会动的矢量图标（网页里用，放多大都不糊） |
| `icon-day-rise.svg` | 破晓开场版：天从梅子夜色亮起、晨星从云海后升起闪一下，2.4 秒后进入平时的呼吸。启动画面、网页首屏用 |
| `icon-day-small.svg` / `icon-night-small.svg` | 小图标矢量版（网页标签、托盘、列表里的小图标） |
| `xi-day.svg` / `xi-night.svg` | 小曦（白天 / 晚上的表情） |
| `logo-h-light.png` / `logo-h-dark.png`、`logo-v-*.png` | 横版 / 竖版 logo，light 放浅色底、dark 放深色底，透明背景 |
| `logo-h-light-animated.svg` / `logo-h-dark-animated.svg` | 会动的横版 logo：浅色版用破晓开场图标，“远黛 / YUANDAI”依次浮现。字已转成路径，放 GitHub README 不用装字体 |
| `动效-破晓开场.gif`、`动效-白天和晚上.gif` | 动效预览（发给别人看用） |
| `预览-图标和logo.jpg`、`预览-图标打磨.jpg` | 总览 |

GitHub README 里放会动的 logo，跟着系统深浅色换：

```html
<picture>
  <source media="(prefers-color-scheme: dark)" srcset="logo-h-dark-animated.svg">
  <img src="logo-h-light-animated.svg" alt="远黛" width="390">
</picture>
```

## 这次改了什么

1. **缓动**：原来除了主星，其余来回的动画都是匀速折返，到头会“咯噔”一下；现在全部是呼吸式的缓入缓出，光晕、月边、光芒和主星一起起伏；涟漪一下推开、越走越慢。
2. **小尺寸**：16–32 像素（任务栏、托盘、网页标签）原图会糊成一团，那颗代表“曦”的晨星看不见；另画了只留月牙 + 胖四角星 + 光晕的小图标，`.ico` 和托盘自动用它。
3. **破晓开场**：新的 `icon-day-rise.svg`，把“曦”的意思直接演出来——从夜色到晨光。
4. **文件变小**：原来每个图标都带着四种天色、字标和小曦（54 KB），现在只带自己用到的（白天 15 KB、晚上 11 KB），静止画面一个像素都没变。

## 还可以做的（没做，等你看）

- **四个时段**：V11 本来有守夜 / 破晓 / 晨曦 / 白昼四种天色，粉色版现在只用了两种。补上晨曦和白昼，图标就跟着一天的光慢慢变，“曦”的意思更完整。
- **跟着她的状态动**：她在想时晨星呼吸变快，说话时涟漪多一圈，睡着时变成守夜那颗打瞌睡的星（界面模板里的呼吸光球已经这样做了）。
- **夜里 6 点的“醒来”**：电脑时间到早上，图标从守夜过渡到破晓（用开场动画接上）。

- 字体：思源宋体 / Noto Serif SC SemiBold（中文），Noto Serif（英文），SIL OFL 授权，可以商用。
- 文字颜色：浅色底 `#4A3340`（英文 `#9C7E8A`），深色底 `#F3EDE7`（英文 68% 不透明）。
- 主色：粉 `#D9659C`（深色底 `#F28DB8`）。
- 一整套界面模板（按钮、表单、卡片、对话、呼吸光球……）在 `design/alaxee-ui/`。

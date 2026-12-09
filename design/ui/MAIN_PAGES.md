# 远黛主页面按钮与视觉效果盘点（对话 / 记忆 / 她的房间）

> 2026-12-09，承 `UI_UNITY.md`。主人：“还有主页面的按钮效果啊，你别总是漏……还有远黛主页面上的按钮和视觉效果，我说的不是设置里，是对话，记忆，她的房间，这个主页面，也别忘了看怎么优化，都按需求、体验、使用直觉等全方面寻找最优解，需要我决策的告诉我，这个要记住，记到仓库里就不会忘了。”
> 口径：只盘这三个页面（设置/任务另盘）。每一条给“现状 × 判定”；判定为修的已经修，判定为问的进入 `## 三、需要主人决策的`。

## 一、这次直接修的（两条，零争议）

1. **记忆星图里的“上一颗 / 下一颗 / 收起”三个按钮以前零样式**——亮暗两套天色下都是浏览器默认的方角灰按钮，和星海那张暗片完全不是一套语法。现已和 `.sky-back` / `.sky-close` 同一套（999px 暗片、细暖边、hover 提亮、`--ui` 过渡）。位置不动（卡片右下、“收起”靠右）。
2. **对话页空态标题“你好，我是远黛”基版没走宋体**（白玻璃覆盖块里有写，暗玻璃基版漏了；“她的话 + 大标题=宋体”是定稿语义）——`.empty h1` 补 `--serif`。

## 二、按页面逐个盘点（按钮 × 效果 × 判定）

### 对话 `#view-chat`

| 元素 | 现状 | 判定 |
|---|---|---|
| `.seg-btn`（聊天/陪伴） | 弹簧胶囊 | ✓ 12-09 已统一 |
| `.new-chat` / `.lh-btn`×3（历史/新对话/换边）/ `.model-status` / `.switch-btn` / `.presence` / `.chip`×3 / `.to-latest` / `.update-pill` / `.panel-close` / `winctl`×3 / `.nav`×5 | hover 边框/底色提亮；按压统一 `scale(.94)`；居中的胶囊（`.to-latest`、更新胶囊）按下保住 `translateX(-50%)`（12-09 修）；焦点环 `--focus-ring` | ✓ |
| `.send-btn` | hover `scale(1.06)` + `star-pop` ✦ 一次性回弹 | ✓ ✦ 是她的星、只播一次，不是自循环 |
| `.voice-btn` / `.image-btn` | hover 提亮；hover 时 `mic-bob` / `clip-tilt` 各播一次 | ✓ 一次性，保留 |
| `.stop-btn` | hover 提亮（12-09 补） | ✓ |
| `.empty`（空态） | 大 orb + 宋体 h1（本次补齐）+ 引导语 + chips | ✓ |
| `.letter-day` / `.letter-head` | 宋体“今天” | ✓ |
| `.history-item` | hover/current chip 底；`.h-del` 淡出，行 hover 或键盘聚焦时显形 | ✓ 触屏一直显示 |
| `.composer:focus-within` | **自循环呼吸光环**（`x-focus` / `x-focus-soft`，`infinite`）+ `.composer::after` 地平线亮线 | ▲ **D-2** |
| `.chip:hover` | 夜玻璃 `translateY(-1px)` ↔ 白玻璃 override `transform:none` | ▲ 各自成立（白玻璃不做位移），记一笔，不动 |
| 陪伴模式（`.mode-her`）顶栏按钮 | 全是玻璃暗片 + 白字，hover 亮一下 | ✓ 不动 |

### 记忆 `#view-memory`

| 元素 | 现状 | 判定 |
|---|---|---|
| `.sky-veil`（展开星图）/ `.sky-search` / `.sky-back` / `.sky-close` | 星海暗片一套（999px 暗片/圆钮、暖边、hover 提亮） | ✓ |
| `.sky-card-nav`（上一颗/下一颗/收起） | **本次补齐**（原来零样式=浏览器默认灰按钮） | ✓ 已修 |
| `.mem-listview > summary`（“列表 · 逐条修改或否定”） | CSS 画的边角箭头（border-right/bottom + rotate -45→45，200ms） | ✓ 有实现，但这是**第三种折叠箭头**（见 D-3） |
| `.mem-kind`（按类别看，8 个 + 计数，如“关于你 12”） | **选中 = 反转墨 pill**（`--ink` 底 `--bg` 字），不是胶囊、不是 120ms 色变 | ▲ **D-1** |
| `.mem-search`（列表里的搜索）↔ `.sky-search`（星图里的搜索） | 同一功能两套外观：一个系统 field，一个星海暗片 | ▲ 记一笔（分属两层语境，各自成立）；不动 |
| `.mem-more`（更早 N 条） | accent 字 + soft 底 hover | ✓ |
| `.memory` 一行 | `.m-toggle` › 旋转 ✓；`.m-acts`（否定/删除/用回…）`.ghost.small`，行 hover 或键盘 focus-within 显形（opacity .55→1）| ✓ 键盘可达 |
| `.mem-history` / `.mem-deleted` / `.mem-tools` / `#meaning-card` summary | `›` 字符 + 旋转，hover 变 accent | ✓ 字符箭头，见 D-3 |
| `.memory-form`（“让她记住…”+类别下拉+「记住」） | 系统 field + primary | ✓ |
| 空状态（她还不记得你的事 / 无生效记忆 / 搜索没找到） | 批 5 已统一（细线她的星 + 一句话） | ✓ |
| 记忆星图 canvas、星域标签（宋体 + 字距 .1em 浮在天上） | 宋体 = 标题语义，成立 | ✓ 不动 |
| 星海飞行/散布/标签不叠 | 红线 #2 | ✓ 不动 |

### 她的房间 `#view-room`

| 元素 | 现状 | 判定 |
|---|---|---|
| `.room-card`（她在的那间=可点按钮「回到她的房间」；其他间=`div` 不可点、`title` 说明） | 设计成立：房间是她的生活，不是让你指挥的遥控器——点击=进她所在的房间；键盘只到当前那间 | ✓ 记录在案，不改 |
| `.period-opt`（天色四选一，`role=radio`） | 边框 + Accent 选中（选择类语法）；hover 边框亮；focus-ring；省宋体 `b` + 细小字；34px 无框 V13 图标 | ✓ |
| `.outing-switch`（她自己上网 开关） | 定制开关，focus 环已统一 `--focus-ring`（12-09） | ✓ |
| `.outing-go`「让她现在上网」 | ghost small | ✓ |
| `.nav-link`「房间平面图 ↗」 | 链接语法 | ✓ |
| `.outing-list`（她上网看了什么） | 纯展示行 | ✓ |
| `.room-now` / `.room-sub` / `.room-label` | 排版 | ✓ |

## 三、需要主人决策的（回我就能动）

- **D-1 `.mem-kind` 的选中态**：A. 换弹簧胶囊（与 `.seg`／`.set-tab` 同一只手；8 类 + 计数，窄窗放不下要横滚或压小）｜B. 改 120ms 色变（选中 = 墨色字 + 下划线或墨底，不位移，放得下）｜C. 保持反转墨 pill（现状，最接近“选中=反白”直觉）。
  我倾向 B（横排放不下胶囊就难看，反转墨在浅色玻璃上太抢眼）。
- **D-2 输入框 `.composer:focus-within` 的自循环呼吸光环**（`x-focus(-soft)`，`infinite`）：A. 保留——算“她在听你说话”的证据链延伸｜B. 聚焦瞬间一次性播一下、之后静态亮边｜C. 纯静态亮边，不循环。
  红线 #4（界面元素不呼吸）与曦光 D 的既有设计在这里打架，只有你能定。我倾向 B。
- **D-3 折叠箭头有三种画法**（`.reasoning` 的 `▾`/`▸` 字符、`.mem-listview` 的 CSS 边角画的箭头、`.mem-history`/`.fold` 的 `›` 字符）：A. 全部换 20px 网格 SVG chevron（批 2 图标部分收尾，和图标体系统一）｜B. 保留字符/CSS 画——旋转场景下永远有字体、零维护、视觉差别可接受｜C. 只换主页面里的四处（reasoning ▾▸、m-toggle ›、m-more ›、mem-history summary ›）。
  我倾向 A（和批 2 的“content 字符→SVG”同一刀）。
- **D-4 陪伴模式右轨 `.now-pic`（150px 大图“她的家”）按下的 `scale(.94)`**：大面积缩放太明显。A. 单独给 `scale(.98)`｜B. 保持 `.94`（全站统一优先）。
  我倾向 A。
- **D-5 星图暗片里的搜索框 `focus-within` 用固定樱粉**（`rgba(242,141,184,.6)`）而全站焦点环已是 `--focus-ring`（跟天色）：星图是“永远的夜空”语境，硬色是有意的。A. 保持（星图特例，注释里写明）｜B. 也换成 `--focus-ring`。
  我倾向 A。

## 四、不动的（红线复述，防手滑）

语音线 `drawLine`／星海飞行／伴侣舞台／沉浸模式／Calm 契约（reduced-motion + `html.calm`，新 keyframes 不许自循环、calm 下死）／`overflow: clip`／界面文字（归 W_UI_COPY，改文案先过主人）／粉色只给选中·聚焦·提醒／房间 canvas／图标分工（软件内无框 V13、桌面远山 C）／hermes 式自循环装饰光晕。

## 五、和批次的挂接

- D-1 → 批 2 选中态收尾；D-2 → 批 4（时长/循环清算）；D-3 → 批 2 图标收尾；D-4/D-5 → 本文件归档后随最近一批顺手进。
- 圆角 4 档（批 3）落到这三页时：对话页 18px×N / 记忆页 6/8/10/18px / 房间页 14/16/18px → 映射表见 UI_UNITY.md 第四节。

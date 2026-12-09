# 远黛 · 品牌位用法矩阵（批 6，2026-12-09 定稿）

> 依据：12-04 主人从 A～D 里挑定“远山 C”（`design/ui/REDESIGN.md` V13 节末）；12-09 他说“5做”，本矩阵据此落档。
> 两副图标，分工固定，谁也不替谁：
> - **远山 C（带框）**：Windows 侧（任务栏 / 窗口 / 托盘 / 远黛.exe / 安装包 / 桌面快捷方式）、GitHub 门面（README）、设置里的“桌面图标”预览。
> - **无框 V13（不要框）**：软件自己用（顶栏、设置、favicon、启动画面）。主人 12-04 定的：“软件里面的图标不要框”。

## 矩阵

| # | 位 | 用哪个 | 源文件 / 生成 | 尺寸 | 状态 |
|---|---|---|---|---|---|
| 1 | 软件内品牌位（顶栏陪伴图标 `.presence-icon`） | 无框 V13，按时段（守夜/破晓/晨曦/白昼） | `yuandai/webui/icons/icon-{night,day,morning,noon}-bare.svg` | 36px（小屏 26px，`style.css:1668/1718`） | 已实现 |
| 2 | 设置 → 界面外观 → 天色四选一（`.po-ico`） | 无框 V13，按时段 | 同上 | 34px | 已实现 |
| 3 | favicon（浏览器标签页） | 无框 V13 `-small`，按时段动态切（主人 12-04 定，保留） | `icons/icon-{night,day,morning,noon}-small.svg` | 浏览器自适应 | 已实现 |
| 4 | Windows 任务栏 / Alt+Tab / 窗口图标 | 远山 C，按时段 | `webui/icons/desk/yuanshan-{night,day,morning,noon}.ico`（16–256 各尺寸） | .ico 多尺寸 | 已实现（`yuandai/desk_icon.py::ico`，`native_window` 按时段换） |
| 5 | 托盘图标 | 远山 C：平时 64px；在想事情星呼吸 12 帧；睡着 `night-sleep` | `webui/icons/desk/yuanshan-{period}-64.png`、`-think-XX.png`、`yuanshan-sleep-64.png` | 64px | 已实现（`desk_icon.py::tray`，`desktop.TrayLook`，2s 换一帧 / 0.135s 星呼吸） |
| 6 | 远黛.exe / 桌面快捷方式 / 开始菜单 / 开机自启 | 远山 C **固定破晓**（Windows 不会按钟点换快捷方式图标） | `webui/icons/app.ico`（远山 · 破晓） | .ico 多尺寸 | 已实现（`desk_icon.py::APP_ICO`；Inno `SetupIconFile` 同一份，`yuandai.iss:53`） |
| 7 | 安装向导界面（欢迎/完成左图 + 右上小图） | 品牌套件素材拼接 | `packaging/windows/art.py` 打包时生成，不进仓库 | 164/328px 大图、55/110px 小图 | 已实现 |
| 8 | 启动画面（远黛.exe 出现时的动画，320px · 15fps） | 无框 V13 破晓的帧动画（`icon-day-rise-bare.svg` 渲染） | `packaging/windows/splash/`（`make.py` 生成，帧进仓库；`frames.json`：intro 63 帧 + loop 54 帧） | 320×320 | 已实现 |
| 9 | README 顶部品牌位 | 远山 C day/night，`prefers-color-scheme` 自动切 | `design/ui/icon-yuanshan/svg/yuanshan-{day,night}.svg` | 112px | 已实现（2026-12-09 加） |
| 10 | 设置 → 桌面图标卡（预览图） | 远山 C（带框是对的：那里展示的就是桌面效果） | `webui/icons/desk/yuanshan-{period}-256.png` | 256px | 已实现 |
| 11 | 安装程序自带“关于安装程序”菜单 | Inno Setup 标准项，不自定义图标 | — | — | 现状如此（裁定项见下） |
| 12 | 空状态 / 错误页 / 更新进度等软件内各处 | 无框 V13 或干脆不放图标（24px 细线星） | `icons/` 无框件 | — | 批 5 已落（空状态统一“细线她的星） |

## 禁用规则（违反 = 回滚）

1. **软件里禁带框**——顶栏、设置、对话、favicon、启动画面一律无框 V13；`icons/desk/*`（带框 C）不准出现在 webui 的页面里（预览卡除外，那是在展示 Windows 效果）。
2. **README 禁用光球 / 伴侣光**——README 是仓库门面，只放远山 C；光球、语音线、星海不进入。
3. **alaxee-kit 横版/竖版大 logo 不进软件、不进 README**——它是独立交付物（红线 9），软件和门面只用上面矩阵里的件。
4. **`远黛.exe` 快捷方式固定破晓**——不做时段切换（Windows 缓存行为决定的）。
5. **favicon 时段动态不许静态化**（主人 12-04 定）。
6. **软件内不用“在想事情”的星帧**——那组 12 帧只给托盘动态；软件内状态用文字 + V13 时段图标。

## 主人裁定结果（2026-12-09：三条全不采用）

1. **不加“关于远黛”卡**——主人原话：“程序保持克制，无用的卡片没太大意义。”设置页现状（程序版本行 + 一键更新）维持不改，不做图标化、不做独立关于卡。
2. **README 维持 day/night 二态**——主人：“GitHub 的门面无所谓，我都没公开；公开那个[yuandai-releases]只是为了方便发包，或许也不会一直采用。”README 和 GitHub 门面一律不再追加投入；发包链路将来可能换掉（不再以 GitHub 为常驻发行通道时，README 品牌位随之失效，不需要补四态）。
3. **启动画面维持无框 V13 破晓现状**——主人：“开启动画我不打算改。”`packaging/windows/splash/` 不动，矩阵维持“开屏 = 无框 V13”记录。

三条都已关闭；除非他主动重开，不再挂裁定项。

## 怎么加新位（流程）

新位出现（比如又加了一个设置页图标位、关于页、商店页）时：先套用矩阵现有分类 → 归不到就在“主人裁定清单”里加一行 → 他拍了之后再落，并同步改 `UI_UNITY.md` 第五点五与本文件。

# Blender 全屋走查：重构前基线

## 结论

这是旧设计在 Blender 的原生材质和光照下的检查，不是重构完成图。它比网页更能区分材质/照明损失与设计本身的问题：画面虽然有更明显的材质、阴影和光线层次，主要家具和空间仍显简单，不能通过换渲染器解决。优先重新设计卧室与客厅整组空间，而非继续修改单个部件。

## 打开复核文件

1. 使用 Blender 4.3 或兼容版本打开 `design/home/export/yuandai_home_review.blend`。文件保留原生材质、粒子毛发和打包的傍晚窗景，是旧场景的复核副本，不会更改原文件。
2. 场景中有六个命名相机：`bedroom_main`、`living_main`、`kitchen_main`、`bath_main`、`hall_entry`、`closet_main`。打开后默认卧室机位；在大纲视图选择相机，将鼠标移到 3D 视图按 Ctrl+数字键盘 0 可设为当前场景相机，数字键盘 0 查看相机视角。也可以在场景属性中切换相机。
3. 复核文件保存的是**傍晚**，不具备网页式昼夜按钮。F12 使用 Cycles 渲染，复核文件默认 640×360、8 样本，属于草图。完整粒子毛发可能耗费大量内存和时间；可自行在副本中关闭粒子修改器渲染或调整设备/采样，不能把无毛草图当作最终材质。不要覆盖这个基线文件，另存自己的调整。
4. 下面的白天与夜晚图是由同一傍晚基线分别生成的独立离线渲染，不是该文件内部的昼夜切换。背景三张静态图仅为近似景观。

## 同机位草图

图片均为 Cycles CPU 640×360、6 样本、降噪、关闭粒子毛发；有低采样/降噪损失，不可用来判断最终绒毛和细部材质。昼夜其他设置见 `blender/build_home.py` 的 `VIEWS`。白天内侧部分由于原样机关闭室内灯而很暗；这是真实暴露出的样机设定问题，不应靠提高整屋曝光遮掩。

| 空间 | 白天 | 夜晚 | 主要观察 |
|---|---|---|---|
| 卧室 | [白天](../../screenshots/home-review/blender-baseline/day/bedroom_main.png) | [夜晚](../../screenshots/home-review/blender-baseline/night/bedroom_main.png) | 主视角截掉大半床；床边、窗帘、桌椅与床头/纱帐尚未形成完整层次。纱帐和床头柜占据一部分窗侧空间。 |
| 客厅 | [白天](../../screenshots/home-review/blender-baseline/day/living_main.png) | [夜晚](../../screenshots/home-review/blender-baseline/night/living_main.png) | 江景清楚，但沙发仍像多块软盒，茶几/地毯与座区较平；植物叶片和窗边物件也还偏简化。 |
| 厨房 | [白天](../../screenshots/home-review/blender-baseline/day/kitchen_main.png) | [夜晚](../../screenshots/home-review/blender-baseline/night/kitchen_main.png) | 朝内区域白天偏暗，夜晚均匀偏粉；台面与柜体连接可读，但占画面过多，和客厅的空间关系没有表现出来。 |
| 浴室 | [白天](../../screenshots/home-review/blender-baseline/day/bath_main.png) | [夜晚](../../screenshots/home-review/blender-baseline/night/bath_main.png) | 临窗浴缸位置可读；白天浴缸受亮光冲淡，体积和深度仍不清晰，窗帘、台面和湿区需要整体设计。 |
| 玄关 | [白天](../../screenshots/home-review/blender-baseline/day/hall_entry.png) | [夜晚](../../screenshots/home-review/blender-baseline/night/hall_entry.png) | 主视线被左侧衣帽物件挡住，前景墙较大；白天内侧过暗，进门后的收纳与动线不清楚。 |
| 衣帽间 | [白天](../../screenshots/home-review/blender-baseline/day/closet_main.png) | [夜晚](../../screenshots/home-review/blender-baseline/night/closet_main.png) | 白天几乎全黑：现有设定关掉室内灯、空间没有直接窗光；夜晚可见柜体，但机位贴柜、衣物简化，无法看清镜前空间。 |

## 后续实施

1. **室内照明先分区**：白天仍需合理照明的无窗衣帽间及较深处；卧室/客厅以窗光和材质层次为基础。白天、夜晚分别设计，不能仅统一加亮。截图暴露的问题不等于灯具位置和照度已确定。
2. **卧室＋客厅联合样板**：以原有户型为约束，重建墙顶地、窗帘、床和沙发主形及附近家具；同时验证床边、座区和相邻空间，不以机位裁剪或单个造型更新代替重构。
3. **扩展其他四房**：厨房与玄关先处理动线，浴室与衣帽间先处理功能分区；再统一材质和光。
4. **再回到网页与 UE**：检查 Blender 材质/照明如何导出为可用的实时方案，分别验证网页实际画面、性能，以及 UE 人物和碰撞。当前没有 UE 项目或引擎实测。

## 复现与边界

从仓库根目录，用安装了 PyYAML 的 Blender 4.3 Python：

```bash
blender -b -P design/home/blender/review_home.py -- --time day --samples 6 --draft-no-fur --render-dir screenshots/home-review/blender-baseline/day
blender -b -P design/home/blender/review_home.py -- --time night --samples 6 --draft-no-fur --render-dir screenshots/home-review/blender-baseline/night
blender -b -P design/home/blender/check_review.py -- design/home/export/yuandai_home_review.blend
```

`review_home.py` 每次重开原始傍晚基线，并检查吸顶灯功率以避免将日夜乘数反复叠加。`--draft-no-fur` 仅影响本次渲染，不影响先行保存的 `.blend`。脚本拒绝覆盖输入文件；检查程序验证六机位位置与朝向、打包窗景和粒子系统，不验证审美、人体碰撞、真实显存、网页或 UE 效果。

本环境同时进行两次完整粒子毛发渲染时，夜间进程退出 137、白天进程被停止，没有产出完整毛发结果；改为顺序运行无毛草图后两组各六张均成功。这是该沙箱的限制，不能推断用户机器的表现。

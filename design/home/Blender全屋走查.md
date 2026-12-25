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

## 卧室＋客厅原生重构候选（进行中）

`export/yuandai_home_rework_candidate.blend` 是从上面的复核场景另存的**独立候选**，不是最终版本，也没有替换原始复核文件。它保留六房、可编辑 Blender 材质、打包的傍晚窗景和粒子毛发；默认打开卧室候选机位和材质预览，如果加载慢可切回实体视图。F12 仍使用场景的傍晚灯光、低采样和完整毛发，可能很慢；默认材质预览并不等于最终 Cycles 渲染。

- **卧室**：保留床头北墙和原纱帐，重做一张有轻微褶皱、向两侧和床尾垂落的连续床品曲面与盖毯；这是参数化形体，不是布料模拟结果。候选主机位在门边附近，试图同时展示床和江景；它不同于旧机位，尚未同步网页/世界镜头。
- **客厅**：将沙发主体试作连续环抱轮廓、两块坐垫和靠垫；围绕原始沙发占地并给北墙预留墙厚。软垫和靠背仍偏规则，尚未完成精细建模。
- **共享空间/材质**：卧室和客厅窗两端增加一层暖白侧帘，保留原白纱和主要窗面；共享墙色及木地板尝试低饱和暖色。共享材质会影响其他房间，因此也输出六房图检查，不代表四房已经重构。
- **分区照明试验**：候选内新建三盏日间补光，保存在傍晚文件中时能量为零。`review_home.py --time day` 才在衣帽间、玄关和厨房分别开启；夜间不加这三盏。它们只是离线草图方案，并不是文件中已实现的交互昼夜切换或真实照度验收。日间衣帽间不再全黑，但仍较暗，玄关视线仍被衣帽物件遮挡。

对照与图像均为 640×360、Cycles CPU、6 样本、降噪、临时关闭粒子毛发：

- [卧室候选主视角（白天）](../../screenshots/home-review/blender-candidate/day/bedroom_main.png) / [夜晚](../../screenshots/home-review/blender-candidate/night/bedroom_main.png)。候选卧室机位与基线不同，不能把画面差异全部归因于设计。
- 同一原始卧室机位：[旧场景](../../screenshots/home-review/blender-baseline/day/bedroom_main.png) / [候选](../../screenshots/home-review/blender-candidate/day-detail/bedroom_main.png)。
- [客厅主视角（白天）](../../screenshots/home-review/blender-candidate/day/living_main.png) / [夜晚](../../screenshots/home-review/blender-candidate/night/living_main.png) / [沙发正面](../../screenshots/home-review/blender-candidate/day-detail/living_sofa.png)。
- 其他房间的日夜图在 `screenshots/home-review/blender-candidate/day/` 和 `night/`；低采样与无毛影响细节和质感，不能当作最终画质。

**尚未解决**：新床品仍过于规则、细节不足，玩偶、纱帐、床头和床边真实净空仍需一起检查；沙发及客厅空间仍简化，白天硬直射阴影明显；厨房与玄关仍暗、衣帽间还需重做，浴室白天有亮部损失。四房主体、完整灯光、人体/真实碰撞、真机性能、网页和 UE 同步都未完成，候选不是阶段 B 验收结果。

复现（需要 Blender 4.3 与 PyYAML，在仓库根目录；输出路径必须不存在）：

```bash
blender -b -P design/home/blender/native_study.py -- --output design/home/export/my_home_candidate.blend
blender -b -P design/home/blender/check_native_study.py -- design/home/export/my_home_candidate.blend
blender -b -P design/home/blender/review_home.py -- --source design/home/export/my_home_candidate.blend --time day --samples 6 --draft-no-fur --render-dir my_home_day
```

`native_study.py` 拒绝覆盖源文件或既有输出。检查程序确认关键候选网格的保守范围、六台相机、打包背景、材质预览和粒子系统，并不检查人体碰撞或视觉质量。要按旧卧室机位渲染候选以作对照，可给最后一条命令增加 `--baseline-bedroom-camera`；这个选项只影响本轮渲染，不改变保存文件。

## 床品物理模拟样板（未采用）

在上述候选的副本中，使用 Blender 布料模拟依次落下被子和床尾盖毯，再冻结成可编辑网格，另存 `export/yuandai_home_cloth_lab.blend`；原候选没有被覆盖。[卧室全景](../../screenshots/home-review/blender-cloth-study/day/bedroom_main.png) / [床品近景](../../screenshots/home-review/blender-cloth-study/day/bedroom_bed_close.png)为 800×450、8 样本、降噪、关闭毛发的白天草图。布面有自然的垂落与折痕，但画面中床头仍显空，靠枕和玩偶关系还需重做；不能据此判定比原候选更好。

模拟只将床垫、床架和已冻结被子设为碰撞体，**没有对玩偶、纱帐、床头和其他物件做完整碰撞测试**，也没有验证真实人体或所有角度的穿插；自碰撞未启用。该样板并非全屋最终版本，不替换网页或 UE 资产。可在 Blender 4.3 和 PyYAML 环境中复现（输出必须不存在）：

```bash
blender -b -P design/home/blender/cloth_study.py -- --output design/home/export/my_cloth_study.blend
```

## 卧室与客厅组合样板（未完成）

`export/yuandai_home_composition_study.blend` 从床品物理样板另存，不覆盖先前候选。它试着把两只床枕竖起，保留三个玩偶并将原本高出床垫约 8 厘米的玩偶主体整体下移 7.5 厘米；把客厅沙发上属于旧朝向的抱枕和块状毯移除，换成两只与现沙发朝向一致的柔软抱枕。原来的客厅心形抱枕网格实际在房间外，也从这份样板移除；正式生成器尚未修复它。

六房的白天和夜间草图分别在 `screenshots/home-review/blender-composition/day/`、`night/`，白天另有床与沙发近景；均为 640×360、6 样本、降噪、关闭毛发。目测玩偶落座关系比之前明确，但大枕头仍过于规整，玩偶与枕头/纱帐、被子与床架可能相交；沙发抱枕也仍偏几何化，白天墙上硬阴影仍明显。玄关被大件遮挡且偏暗、衣帽间仍偏暗，厨房偏暗、浴室亮部损失仍在。本轮没有重新设计这四间房，也没有解决照明或完成整体大修。

复现和有限结构检查（Blender 4.3 与 PyYAML，输出文件须不存在）：

```bash
blender -b -P design/home/blender/composition_study.py -- --output design/home/export/my_composition.blend
blender -b -P design/home/blender/check_composition_study.py -- design/home/export/my_composition.blend
blender -b -P design/home/blender/review_home.py -- --source design/home/export/my_composition.blend --time day --samples 6 --draft-no-fur --render-dir my_composition_day
```

检查只涵盖两组抱枕的平面范围、玩偶主体高度、六台相机、打包图片和可渲染粒子系统；并非网格穿插、人体净空、完整毛发或视觉质量验收。物理床品仍沿用上节实验的碰撞局限，网页和 UE 均未同步或实测。

## 内区与共享日光样板（进行中）

`export/yuandai_home_interior_study.blend` 从卧室客厅组合样板另存，不覆盖已有文件。本轮在原占地附近试作：

- 玄关原落地衣帽架改为较浅的壁挂背板、搁板、挂钩和外套，释放原衣帽架底座位置；**入口视角仍被前方冰箱大面积遮挡**，不能说玄关布局问题已解决。尚未实测门扇和人体通行。
- 衣帽间开放柜上层下方增加两段灯带及面光，改善衣物可读性；衣柜主体、开放柜角部关系及真实照度仍需设计和检查。
- 厨房两组吊柜下用连续面光替代原来的点光，增加暖瓷挡水板；未改厨房总体布局。灯带是样板模型，需复核与吊柜、墙面的接缝。
- 浴缸及窗景未替换。共享的白天太阳试验在 `review_home.py` 输出时将能量改为原来的 40%、角度从 1.5° 改为 8°；目测客厅硬影减弱，浴缸亮部略缓和但仍偏白。8° 是美术化软影而非物理太阳角度，不能当真实日照或照度计算。未修改默认昼夜参数，样板属性只在复核脚本生成白天光照时生效；直接打开文件 F12 仍是傍晚场景。衣帽间和厨房的发光材质不会随时间切换，面光在白天复核时使用各自标记值，夜间随原场景灯光系数变化，不是完整的交互昼夜系统。

同机位六房草图：[`day`](../../screenshots/home-review/blender-interior/day/) / [`night`](../../screenshots/home-review/blender-interior/night/)，640×360、Cycles 8 样本、降噪、关闭粒子毛发。可与上一节同机位图对照，但采样数不同，且共享日光会影响所有房间，不能把变化归因于单一改动。卧室、客厅主家具未在本轮重新建模；衣物、外套和空间细节仍简化。它仍是候选，不是全屋最终验收，也未同步网页或 UE。

复现及有限结构检查（Blender 4.3 和 PyYAML；输出不得已存在，脚本仅适配当前户型）：

```bash
blender -b -P design/home/blender/interior_study.py -- --output design/home/export/my_interior_study.blend
blender -b -P design/home/blender/check_interior_study.py -- design/home/export/my_interior_study.blend
blender -b -P design/home/blender/review_home.py -- --source design/home/export/my_interior_study.blend --time day --samples 8 --draft-no-fur --render-dir my_interior_day
```

结构检查只验证壁挂物大致范围、四盏局部灯、日光参数、六相机、打包背景及可渲染毛发；不验证门扇、人体净空、网格穿插、真实照度或视觉品质。

## 玄关—厨房动线样板（待进一步验证）

`export/yuandai_home_layout_study.blend` 是上节内区样板的独立副本。它将冰箱从玄关尽头的厨房西侧移到厨房北墙东端，并转为朝南；岛台长度由 2.00 米调整为 1.65 米，重建柜体、台面、两张凳子、台面物件和相应吊灯，两张凳子的中心间距试调为约 0.67 米。原六个主机位保留，另加 `kitchen_layout` 观察厨房全貌。对照[原玄关白天](../../screenshots/home-review/blender-interior/day/hall_entry.png)与[动线样板](../../screenshots/home-review/blender-layout/day/hall_entry.png)，前景冰箱不再挡住入口视线；左侧壁挂和厨房柜体仍在画面中。另见[厨房补充机位](../../screenshots/home-review/blender-layout/day/kitchen_layout.png)、[同机位厨房](../../screenshots/home-review/blender-layout/day/kitchen_main.png)和[六房昼夜草图](../../screenshots/home-review/blender-layout/)。所有图片均为 640×360、Cycles 8 样本、降噪、无毛草图。

计划矩形近似检查：候选位置的平面包围盒重叠、已有房门采样接触及房间越界均为 0；冰箱前缘与岛台端部的 **y 方向投影差约 0.92 米**，不能当作人体可通行净宽。另按冰箱左侧铰链、门向南开启的假设，对岛台台面、两个凳面、北侧台面及客厅玩偶身体的选定包围盒做 1 厘米采样，未发现接触；这不是完整模型的碰撞测试。冰箱本身目前只是带门缝的固定模型，并没有可开启的门；实际铰链方向、抽屉、开门后取物、座椅拉出、人体行走、家电散热和靠墙安装间距都未验证，特别是冰箱靠北墙很近，须按实际产品要求重新核实。不能据此认定方案已经可施工或完全可用。

此样板尚未写回 `floorplan.yaml`、正式生成器、导航、网页或 UE，不与原方案混作同一版本；其余房间没有在本轮重做。复现需要 Blender 4.3 与 PyYAML，输出不能已存在：

```bash
python design/home/kitchen_layout_audit.py
blender -b -P design/home/blender/kitchen_layout_study.py -- --output design/home/export/my_layout_study.blend
blender -b -P design/home/blender/check_kitchen_layout.py -- design/home/export/my_layout_study.blend
blender -b -P design/home/blender/review_home.py -- --source design/home/export/my_layout_study.blend --time day --samples 8 --draft-no-fur --cameras hall_entry,kitchen_main,kitchen_layout --render-dir my_layout_day
```

生成脚本只适配当前户型，改变原冰箱或岛台占地时拒绝直接套用；检查范围和上述局限相同。完整毛发、真实照度及其他房间最终品质尚未验收。

## 冰箱双门与开门范围试验（未验收）

`export/yuandai_home_fridge_study.blend` 从厨房动线样板另存，替换静态冰箱：上下门、门内衬、把手分别归到各自的铰链空物体，柜体内部有简化内衬、层架和随各自门角度变化的演示照明。模型默认关门；在 Blender 中可分别选择 `冰箱上门_铰链_试验`、`冰箱下门_铰链_试验`，绕 Z 轴由 0° 旋至 -90° 检查。**这是手动几何旋转，没有物理碰撞约束，超过范围或拖动凳子都可能穿插。**

为给背后多留空间，冰箱整体相对上个样板向南移动 5 厘米：主体背面到北墙内表面的名义差值约 8 厘米；把手前缘与岛台台面北端的 y 向投影差约 0.86 米。门旋到 90° 时，门前缘与岛台端部的 y 向投影差约 0.33 米。这些都不是人体操作净宽，也不是产品要求的散热或维修间隙；上节旧冰箱的 0.92 米数值不再适用于本样板。实际门上储物、食材、密封条、制冷部件及家电产品铰链均未建模。

[关门厨房](../../screenshots/home-review/blender-fridge/day-closed/kitchen_layout.png) / [两门各打开 90°](../../screenshots/home-review/blender-fridge/day-open/kitchen_layout.png) / [开启近景](../../screenshots/home-review/blender-fridge/day-open/kitchen_fridge.png)；[六房昼夜图](../../screenshots/home-review/blender-fridge/)为 640×360、Cycles 8 样本、降噪、无毛草图。开放柜体和灯光为视觉实验，不代表最终材质或功能。

本轮 Blender 结构检查实际旋转上下门：每 5° 采样 0°–90°，分别检查上门单开、下门单开和两门同开；门板、内衬和把手的世界轴对齐包围盒与 426 个选定静态网格包围盒及另一扇门比较，忽略小于 1 毫米的接触，未报正体积重叠；两盏演示内灯的独立开关也做了检查。该方法并非连续碰撞检测，不包括毛发、人体、活动座椅、门内储物和真实家电规格，无法保证所有位置或所有角度安全。厨房净空、动线和冰箱实用性仍需要进一步验收。

复现和渲染开门对照（Blender 4.3 与 PyYAML，输出路径必须不存在）：

```bash
blender -b -P design/home/blender/fridge_study.py -- --output design/home/export/my_fridge_study.blend
blender -b -P design/home/blender/check_fridge_study.py -- design/home/export/my_fridge_study.blend
blender -b -P design/home/blender/review_home.py -- --source design/home/export/my_fridge_study.blend --time day --samples 8 --draft-no-fur --fridge-open-degrees 90 --cameras kitchen_layout,kitchen_fridge --render-dir my_fridge_open
```

复核脚本的开门参数仅在渲染时临时摆姿势，不改变源文件；文件仍是关闭状态。正式户型、导航、网页与 UE 尚未同步，也未验证完整毛发和真实使用。

## 公共空间墙面与座区联合样板（未完成）

`export/yuandai_home_shared_space_study.blend` 从上节冰箱样板另存，在不改窗、床或冰箱位置的前提下，把客厅北墙和玄关走廊局部做成同一暖色薄面层；原客厅画的位置在北墙表面之后，图像几乎被墙遮住，本样板移除旧画，重新在墙面前方放置一幅可替换的江色水彩试验画。图像 `textures/living_river_art.png` 为本轮 AI 生成素材，已打包进 Blender 文件，并非实拍或最终选定作品。客厅茶几从原先圆形金色喇叭底座改为椭圆浅色台面与木腿，保留原有台面物件；沙发、厨房岛台和江景窗没有重新摆位。

[客厅白天](../../screenshots/home-review/blender-shared-space/day/living_main.png) / [夜间](../../screenshots/home-review/blender-shared-space/night/living_main.png) / [沙发与厨房连接](../../screenshots/home-review/blender-shared-space/day/living_sofa.png) / [玄关](../../screenshots/home-review/blender-shared-space/day/hall_entry.png)；[其余六房昼夜图](../../screenshots/home-review/blender-shared-space/)同为 640×360、Cycles 8 样本、降噪、关闭粒子毛发的草图。旧画被遮挡的问题在这份样板中修复，但这不代表正式生成器已经修复；玄关仍偏暗，沙发与床品形体仍偏规则，画作与薄墙面是否合适也尚待审美验收。

有限检查确认画布位于墙面前、画面纹理已打包、茶几台面物件的包围盒落在椭圆平面内，以及墙面与沙发包围盒分离。新茶几后缘与沙发底座前缘的 y 向投影差约 **0.64 米**，不等于人体净空。冰箱门在新场景下重复上节所述的 5° 步长、上下门单独/同时开启的包围盒检查：427 个选定静态网格包围盒中未报告大于 1 毫米的重叠；仍不是连续碰撞、活动座椅、毛发或真人检查。局部墙面、台面和客厅家具尚需全角度网格检查，完整毛发、可通行性与真实照度均未验证。

复现（Blender 4.3 与 PyYAML，输出不得已存在；脚本只适配当前床品/家具及户型）：

```bash
blender -b -P design/home/blender/shared_space_study.py -- --output design/home/export/my_shared_space.blend
blender -b -P design/home/blender/check_shared_space.py -- design/home/export/my_shared_space.blend
blender -b -P design/home/blender/check_fridge_study.py -- design/home/export/my_shared_space.blend
blender -b -P design/home/blender/review_home.py -- --source design/home/export/my_shared_space.blend --time day --samples 8 --draft-no-fur --cameras living_main,living_sofa,hall_entry,kitchen_layout --render-dir my_shared_day
```

这是基于既有候选的公共空间方向试验，不是六房整体重构完成，也未写回正式户型、网页或 UE；渲染结果不能代替网页或 UE 实测。

## 卧室床组与穿地修正样板（进行中）

`export/yuandai_home_bedroom_study.blend` 在公共空间样板基础上独立另存，保留北墙床头、原纱帐与窗边位置。重新模拟床品时为床垫、床架和卧室地板临时设置碰撞体，调整下落高度与范围；再以压力模拟生成两只独立可编辑枕头、微调三只玩偶的前后位置并移除原来重叠风险较高的小靠枕。模拟完成后移除了临时碰撞修改器、冻结布料并恢复场景帧和粒子视图设置。

在复核中发现：上一份 `yuandai_home_shared_space_study.blend` 中的 `被子_物理` **评估包围盒最低约 -0.173 米，穿过地面**；这是先前样板未发现的问题。新样板中被子与盖毯评估包围盒最低分别约 0.316 米和 0.284 米，检查不再发现它们低于地面。枕头、三个玩偶的网格包围盒两两及相互之间也未报告重叠；这里不包含粒子毛发，且仅是包围盒检查，不能证明布料、玩偶、纱帐和床架之间所有真实网格都不穿插。床头仍在床垫北侧，床垫至窗线的 x 向包围盒投影约 0.76 米，**不是**实际人行净宽；纱帐比床垫更靠近窗。

[白天卧室](../../screenshots/home-review/blender-bedroom/day/bedroom_main.png) / [夜间卧室](../../screenshots/home-review/blender-bedroom/night/bedroom_main.png) / [无毛近景](../../screenshots/home-review/blender-bedroom/day/bedroom_bed_close.png) / [完整粒子毛发近景](../../screenshots/home-review/blender-bedroom/day-fur/bedroom_bed_close.png)。六房昼夜图与无毛近景为 640×360、Cycles CPU、8 样本、降噪、关闭粒子毛发；毛发近景为相同分辨率与采样、保留粒子毛发的单张草图，本沙箱顺序渲染成功约 2 分钟，低采样仍不能当最终画质或用户设备性能。此轮没有完成六房完整毛发检查。

复现（Blender 4.3 与 PyYAML，输出路径必须不存在）：

```bash
blender -b -P design/home/blender/bedroom_study.py -- --output design/home/export/my_bedroom_study.blend
blender -b -P design/home/blender/check_bedroom_study.py -- design/home/export/my_bedroom_study.blend
blender -b -P design/home/blender/review_home.py -- --source design/home/export/my_bedroom_study.blend --time day --samples 8 --cameras bedroom_bed_close --render-dir my_bedroom_fur
```

本机另一次复现的被子、毯子及第一只枕头网格顶点哈希与交付文件一致；这不保证不同版本或硬件的模拟完全一致。检查仅覆盖床品与地面高度、枕头及玩偶网格包围盒、床头方向、纱帐和六房相机；人体、毛发、毯子自碰撞和真实可达性仍未验收。被子视觉上仍较平、枕角偏尖，玄关仍暗，四房与客厅也没有随本轮重做。正式生成器、户型、网页和 UE 尚未同步，不能把该样板视为全屋最终版。

## 衣帽间与玄关独立样板（2026-12）

`export/yuandai_home_closet_study.blend` 基于卧室床组候选，不覆盖正式生成器、网页模型或 UE 场景。保留卧室、公共空间与冰箱样板；西侧原实心衣柜改为分层柜体，四扇门及入室门增加可单独旋转的 Empty 铰链；加入少量叠衣、缩小并移动换鞋凳，添加玄关顶面及镜前辅助光。镜子原先的矩形和圆盘镜面重叠导致黑色半圆，试验版替换为单一拱形面。`closet_mirror` 是额外视角，不是人物视线或空间净宽测量。模型是概念细节，门把手与铰链配置及真实五金仍需设计。

复现（使用 Blender 4.3 与 PyYAML，输出文件不得存在）：

```sh
blender -b -P design/home/blender/closet_study.py -- --output /tmp/closet-study.blend
blender -b -P design/home/blender/check_closet_study.py -- /tmp/closet-study.blend
blender -b -P design/home/blender/review_home.py -- --source /tmp/closet-study.blend --time day --samples 8 --draft-no-fur --closet-open-degrees 75 --closet-entry-open-degrees 90 --cameras closet_main,closet_mirror --render-dir /tmp/closet-open
```

昼夜六房与镜前图在 `screenshots/home-review/blender-closet/{day,night}/`，开门在 `day-open/`；均为 640×360、8 样本、关闭毛发的草图，不代表最终毛发/性能。玄关和衣帽间夜图仍有整体偏暖、平的问题，不能认为照明设计已完成。

有限检查：衣柜门 0 至 90 度（每 5 度，四门同时）、入室门 0 至 90 度（每 5 度，衣柜关闭）分别测试门板相对选定柜体、镜、凳及另一组门的评估 AABB；四衣柜门也彼此比较，未报超过 1mm 的正体积重叠。把手、墙、全部内容物、两个门组同时打开、采样间连续角度及人体均不在此检查范围，AABB 也不是精确碰撞。原西柜与南柜外包围盒 y 范围分别约 0.70–2.74m 和 0.12–0.65m，转角表观留缝约 0.05m；南柜内靠西物品并非因柜体 AABB 相交而被判穿插，但是否可伸手取用未验证。镜前位置、凳子和开启门扇占用不构成人体净空或施工尺度验收。

## 衣帽间门扇细化样板（2026-12）

`export/yuandai_home_closet_doors_study.blend` 在上一衣帽间样板上修正门扇。新检查在旧样板上报告 31 条采样包围体重叠记录：最末衣柜门与踢脚线、入室门板与门套/墙/踢脚线，以及两组相邻衣柜门和把手的某些不同角度组合。这里是保守包围体结果，不等于 31 处独立的精确网格穿模。

本版将入室门板略缩窄、向走廊侧调整并移动铰链；最末衣柜门缩短以避开踢脚线；两只位于铰链侧的衣柜把手移至门扇另一侧。新增 `closet_entry_detail` 视角。铰链目前是控制门旋转的 Empty，不是已验证的具体合页/门框节点。四扇衣柜门仍各自以同一方向开启，审美、五金和施工细节待定。

```sh
blender -b -P design/home/blender/closet_door_study.py -- --output /tmp/closet-doors.blend
blender -b -P design/home/blender/check_closet_doors.py -- /tmp/closet-doors.blend
blender -b -P design/home/blender/review_home.py -- --source /tmp/closet-doors.blend --time day --draft-no-fur --closet-open-degrees 75 --closet-entry-open-degrees 90 --cameras closet_main,closet_entry_detail --render-dir /tmp/closet-doors-open
```

检查将四个衣柜门组（门板与把手）及入室门组（门板与两面把手）每组 0°–90°每 5°采样，与筛选的 92 个静态网格（含附近墙、门套、踢脚线、柜体及凳子）的评估包围体比较；每对门组分别检查 19×19 个独立角度组合。利用评估局部包围盒变换后的水平凸包与垂直范围作保守棱柱相交测试，穿入深度不超过 2mm 不计；本版未报重叠。零厚度镜面 `全身镜连续镜面_试验` 的水平投影退化而跳过，镜框有单独检查；其他场景集合、五金细节及隐藏真实结构不在范围。采样之间、超过 90°、人体、家具取用、动态行为及精确网格均未验证，不能当作施工或通行验收。

开关门草图见 `screenshots/home-review/blender-closet-doors/{day-open,day-closed}/`；均为 640×360、8 样本、关闭毛发的白天草图。六房昼夜对照仍参照上一衣帽间样板；本轮不声称重新完成六房夜景或照明验收。

## 衣帽间静态占位与路径实验（2026-12）

对 `yuandai_home_closet_doors_study.blend` 做不保存源文件的俯视路径实验，图与完整结果分别在 `audits/closet-access/closet-access.svg`（及 PNG）、`closet-access.json`。实验使用 z=0.05–1.80m 的竖直圆柱占位，不是人体模型；起点为走廊侧 `(1.85, 3.20)m`，镜前目标 `(2.70, 1.20)m`，另设四个假定柜前中心 `(1.50, 0.95/1.45/1.95/2.45)m`。这些点不是人体站姿、手部活动范围或取用姿势。

固定入室门 90°，分别测试四扇衣柜全关、全开 75°。半径 **0.25m** 的代理在 5cm 网格中，两种状态均找到通向镜前和四个柜前点的路径。半径 **0.30m** 时，5cm 网格未找到路径；改用 **1cm 网格**后，两种状态都找到通向镜前和第 2、3 柜前点的路径，但第 1、4 个固定柜前点仍不符合保守占位条件。粗细网格结论不同说明离散精度及附加余量会影响结果，粗网格无路径不能推断无法通过；细网格有路径也不能推断真实人体可通过或可取衣。需要结合真实人体尺度、姿态、门开启位置及现场门套复测。

方法：`衣帽间家具`、`墙和窗`、`玄关 / 走廊家具` 三个集合里，筛选区域与代理高度相交的评估网格包围盒，转成水平凸多边形，离散网格 0.05m 和 0.01m、四邻接 BFS；节点检查半径分别增加半个网格（0.025m 和 0.005m），使每个相邻线段上的点对代理半径仍保有保守间隙。固定搜索边界为 x=0.12–3.14m、y=0.12–3.60m；镜面 `全身镜连续镜面_试验` 是水平投影退化的零厚度面，被跳过，镜框/墙体仍参与。对于柜台、衣物等，取整个竖直高度内的包围投影属于保守近似，可能把可跨越或可弯身的空间当作障碍；反之其他集合、未建结构及任何真实人体尺寸和动作也没有纳入。**这不是连续门扇运动、人体通行、站镜效果、伸手取衣、建筑规范或施工验收。** 图只显示 75°/0.25m 的镜前示意线；其他路线在 JSON 中以各情景对应网格的整数坐标列出，需乘以该情景的 `grid_step_m` 得到米。

复现（输出目录里同名结果不得已存在）：

```sh
blender -b -P design/home/blender/closet_access_audit.py -- --source design/home/export/yuandai_home_closet_doors_study.blend --output-dir /tmp/closet-access-audit
```

## 浴室门与遮挡独立样板（进行中）

`export/yuandai_home_bathroom_study.blend` 从 `yuandai_home_closet_doors_study.blend` 另存，保留先前卧室、客厅、冰箱和衣帽间样板。替换原淋浴东侧完整玻璃，南端保留短固定玻璃，其余为单独门扇和把手，以 `淋浴门铰链_试验` 绕 Z 轴 0°–90°**向淋浴区内**开启；原北侧玻璃保留。关闭门扇长度约 0.82m，是模型标称尺寸而非实际有效通行宽度。实际门轴、钢化玻璃、限位、防水挡水和紧急救援等尚未设计；内开门占用淋浴空间，需验证人在里面时开关门和滑倒后救援，不应直接当成施工方案。试过门向外滑入马桶前方，发现占用如厕前区后**未采用**。

浴室入门也从静态门板调整为右侧 `浴室入门铰链_试验`，向浴室内开启；为避免门套穿插，将门板缩至约 0.68m 并移至浴室侧、把手移到门扇另一端。这改变了净开口和五金几何，必须按实际门套和人体需求重新选型。

增加平面 `浴室遮挡帘_试验`，形态键 `放下` 从收起到下缘 z=0.55m，上缘 z=2.69m；保留原有两侧纱帘。只是可视化的不透明遮挡概念，非防潮/阻燃、产品安装、完全遮光或实测隐私验证；窗边缘和窗下部仍需实际核对。为避免遮挡后草图过暗，增加与帘状态联动的概念补光；复核脚本在白天/傍晚/夜晚采用不同倍率，不是照度或电气设计。夜图仍偏暖、平。

复现（Blender 4.3 + PyYAML，输出文件不得存在）：

```sh
blender -b -P design/home/blender/bathroom_study.py -- --output /tmp/bathroom-study.blend
blender -b -P design/home/blender/check_bathroom_study.py -- /tmp/bathroom-study.blend
blender -b -P design/home/blender/review_home.py -- --source /tmp/bathroom-study.blend --time day --samples 8 --draft-no-fur --shower-open-degrees 90 --bath-entry-open-degrees 90 --bath-shade-lowered --cameras bath_main,bath_vanity --render-dir /tmp/bathroom-open
```

`review_home.py` 参数只更改渲染时的临时姿态，源文件默认关门、收帘；若同时 `--save`，保存发生在临时姿态前。开/关、收/放图与夜间图见 `screenshots/home-review/blender-bathroom/`，都是 640×360、8 样本、无毛草图。

有限检查：淋浴门组及浴室入门组各以 0°–90°、每 5°采样，与筛选的 165 个静态对象评估包围棱柱比较；两个门组每对 19×19 种独立角度也互相比较，1mm 以下穿入忽略，未报重叠。北玻璃等零厚度垂直面在平面投影人为增厚 2mm。另在浴室入门关闭、淋浴门固定 0°/90°两状态，对 z=0.05–1.80m 的半径 0.25m、0.30m 圆柱代理，以 2cm 网格从浴室内 `(5.10, 1.80)` 到淋浴内 `(4.10, 0.90)` 与马桶前假定点 `(4.30, 1.82)`：淋浴门开 90°时均找到路径，关门时未找到进入淋浴的路径。当两扇门均固定 90°，半径 0.25m 的代理也从卧室内 `(4.80, 3.10)` 找到通向两个目标点的路径；0.30m 代理在该预设起点与床侧地毯抱枕的保守占位有冲突，没有将其作为从卧室侧通过的验证。以上只是静态包围投影与固定点的概念测试，不包括门运动过程中的人体、坐姿、手或救援。形态键与补光驱动做了功能检查，不是隐私或实际照度验证。

在新候选上重跑衣帽间门、冰箱及卧室床品原有有限检查通过；其他房间、实际产品和施工信息没有因此被验证。户型、导航、网页与 UE 尚未同步。

浴室候选的选定平面投影和近似门方向已形成独立候选，并与旧导航比较；路径示意、验证范围及未同步事项见 `候选平面与导航对照.md`。它不替代正式平面或真实人体/碰撞验证。

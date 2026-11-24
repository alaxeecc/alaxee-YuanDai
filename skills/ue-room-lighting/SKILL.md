---
name: ue-room-lighting
description: 在 Unreal Engine 里把房间的灯光、曝光和材质调到能用、好看。从 Blender / glTF 导进来的场景太暗、太亮、发蓝发冷、窗帘发白有黑斑、材质发亮发粉时使用；也用于照着 Blender 原场景（.blend）的灯和摄像机在 UE 里重建。需要已经接上 Unreal MCP。
---

# 调 UE 房间的灯光

用户想要的是“调一调能用就行”，不是电影级效果。目标：房间暖、亮度合适、看得清她；离原作的展示图越近越好，但不必一模一样
（展示图是 Blender 离线渲染的，UE 是实时画面，做不到完全一样，这一点可以跟他说）。

## 节奏

- 每次只改一类东西，改完截一张视口图给他看，用平常说话的方式讲改了什么、哪里还不对，问他想往哪边调。
  截图会显示在聊天的工具记录里，他能看到；你自己看不到图片内容，别描述画面，请他看了告诉你哪里不对。
  不要一口气改十几项再交一张图，也不要写成报告。
- 他说“再暖一点”“她脸太暗”“窗外亮一点”这类话，就按这个方向小步改。
- 改之前先看一眼现状（关卡里有哪些灯、Post Process Volume、SkyLight），别重复放灯。
- 做完一轮就保存关卡。某个属性 Unreal MCP 改不了时，告诉他在哪个面板、哪个属性、填什么。

## 1. 有原来的 .blend 就先把它的灯抄过来（最省事）

做场景的人已经把灯摆好了，照着抄比从零调靠谱得多。

1. 找 Blender：通常在 `C:\Program Files\Blender Foundation\Blender *\blender.exe`（Steam 版在 `steamapps\common\Blender`）。
   找不到就问他。.blend 的路径也问他，别猜。
2. 用 run_command 在后台跑本技能的脚本（不会打开界面，也不会改 .blend）：
   `"<blender.exe>" -b "<场景.blend>" --python "<技能目录>/scripts/blender_scene_info.py" -- "<输出.json>"`
3. 读输出的 JSON：`lights`（每盏灯）、`emissive`（发光材质，比如 LED 灯带）、`world`（环境光 / HDRI）、
   `camera`（展示图的机位）、`reference`（对照坐标用的物体）、`render`（色彩管理、曝光）。
   `hidden_in_render: true` 的灯原作没用，跳过。

### 坐标怎么换

Blender 是米、Z 朝上；UE 是厘米、Z 朝上。glTF 导入后通常是 **UE = (X×100, −Y×100, Z×100)**，
但一定先验证：在 UE 关卡里找 `reference` 里两三个同名物体（Blender 的 `curtain_2.001` 在 UE 里一般叫 `curtain_2_001`），
看它们的位置能不能对上；对不上就按这两三个点算出实际的换算（可能多了偏移或旋转）。
方向向量 `direction` 用同样的规则换（不乘 100）。

### 灯怎么对应

| Blender | UE | 要设的 |
|---|---|---|
| AREA | Rect Light | Source Width / Height = `size_m` × 100；让它的正前方（+X）指向换算后的 `direction` |
| POINT | Point Light | Source Radius = `radius_m` × 100 |
| SPOT | Spot Light | Outer Cone Angle = `cone_deg` ÷ 2 |
| SUN | 关卡里已有的 Directional Light | 只改朝向和颜色，别再加一个 |

- 颜色：`color` 是 0–1 的线性 RGB，直接填 Light Color。
- 亮度换不准（两边单位不一样），只当起点：Point / Spot / Rect 先用 **Candela ≈ 瓦数 × 54**，
  保持各盏灯之间的比例，再看截图整体调。
- 名字带上来源，比如 `BL_Area_011`，以后好找。
- **所有灯的 Mobility 都设成 Movable（可移动）**。用的是 Lumen 实时光照，不需要烘焙；
  默认的 Stationary（固定）灯重叠超过 4 盏会在图标上打红叉、不投影，视口还会一直提示“光照需要重建”。

`emissive` 里的材质：在 UE 里找到对应的材质实例，把自发光强度调上来（Lumen 会让它照亮周围一点）；
灯带要真的照亮墙面，就沿着它再放一条细长的 Rect Light。

`camera`：放一个 CineCamera 在同样的位置和朝向，焦距填 `focal_length_mm`，把视口切过去，对照展示图看差在哪。

## 2. 曝光：先锁住，再调灯

亮暗忽明忽暗多半是自动曝光在跳。放一个 Post Process Volume，勾 **Infinite Extent (Unbound)**，然后：

- Exposure → Metering Mode 用 Auto Exposure Histogram，**Min EV100 和 Max EV100 设成同一个数**（室内先试 6），
  整体太亮就加大，太暗就减小，每次 ±0.5～1。
- 曝光锁住以后再调各盏灯的强弱，不然调灯的效果会被自动曝光抵消。
- 项目设置里“扩展自动曝光设置中的默认亮度范围”要是开着的（之前已经开了）。

## 3. 发蓝发冷

- 屋里只有 SkyLight / 天空时一定偏蓝。先把室内的暖光（台灯、吊灯，约 2700–3500K）补上，再看还蓝不蓝。
- SkyLight 调暗（Intensity 0.3–0.6）或者颜色稍微偏暖。
- 还冷的话，Post Process Volume → White Balance → Temp 小步调（每次 300–500），看画面往哪边变，调反了就往回。

## 4. 常见毛病

- **灯图标上有红叉、左上角“光照需要重建（N 未构建对象）”**：灯是 Stationary / Static。把关卡里所有灯
  （包括原来的 DirectionalLight、SkyLight，别漏了 SkyLight）的 Mobility 改成 Movable，不用点“构建”。
  灯都改了还提示：静态网格体也在等烘焙光照贴图。
  - World Settings（世界场景设置）→ Lightmass → 勾 **Force No Precomputed Lighting**（强制无预计算光照），保存关卡。
  - 彻底关掉：请用户在 项目设置 → 引擎 → 渲染 → 全局光照 里取消 **Allow Static Lighting**（允许静态光照），
    要重启编辑器（这一步让他自己点，你别重启他的编辑器）。用 Lumen 就不需要静态光照。
- **窗外不对：像窗户没开、没有阳光**：
  - 玻璃：glTF 导进来的玻璃常常变成不透明的白板 / 灰板。找到窗玻璃的网格体，材质改成半透明（Translucent，
    Opacity 0.1–0.2）或者干脆隐藏玻璃。窗帘挡着的话，把窗帘往两边挪开一些（只挪位置，别缩放）。
  - 阳光：让 DirectionalLight 从窗外斜着照进来（大约俯 30–45°，朝窗户朝屋里的方向），地板上要能看到窗格的光斑。
  - 窗外的景：没有东西就是一片灰或黑。用 HDRI Backdrop（插件 HDRI Backdrop）配一张天空 / 城市的 HDRI，
    或者在窗外放一块大平面贴一张风景图（自发光材质）。原作的 HDRI 在脚本输出的 `world.hdri` 里。
- **比例不对**（人像小孩 / 巨人，床像玩具）：先量，别猜。读出这些东西的包围盒高度（厘米）告诉用户：
  她（站着约 165–175）、床（长约 200、高 40–60）、门（约 205–210）、天花板（250–300）。
  房间不对就把房间的根 Actor（glTF 导入的 `Scene`）**整体等比例**缩放，角色别缩放；改完再量一遍。

- **窗帘、薄墙发白或有黑斑、墙角漏光**：太薄的模型 Lumen 算不好。
  - 材质勾 Two Sided。
  - 打开这个静态网格体 → Build Settings → 勾 **Two-Sided Distance Field Generation**，应用。
  - 窗帘如果是半透明材质，改成 Masked 或不透明 + 双面，通常更干净。
- **材质发亮、发粉、像塑料**（glTF 导入的金属度、粗糙度常常不准）：在它的材质实例里把 Metallic 调到 0
  （除非真是金属），Roughness 调高到 0.6–0.9。
- **整个房间一片白**：曝光没锁或者灯太强，回到第 2 步。
- **她的脸太暗**：在摄像机旁边、斜上方放一盏弱的暖色 Rect Light 当补光，只照她，别把整个房间打亮。

## 最后

调到他满意就停，不用追求完美。保存关卡，简单说一下现在有哪些灯、以后想再调的话动哪几个数最管用（曝光那个数、主灯强度、SkyLight）。

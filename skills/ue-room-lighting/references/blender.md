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

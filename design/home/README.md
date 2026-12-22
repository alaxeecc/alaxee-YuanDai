# 远黛的家（设计稿）

> 状态：**整套房子第一版**（2026-11）：卧室、客厅、开放式厨房、景观浴室、玄关、衣帽间都搭好了家具，下一步一起细调。

- `concept_bedroom.jpg`：用户选定的卧室**风格参考**（AI 生成）。只用来对齐感觉：粉色暖调、公主床纱帐和串灯、
  毛绒地毯和玩偶、书桌小电脑、灯泡圆镜梳妆台、落地窗外是黄浦江和陆家嘴夜景（南京东路步行街正对的那段外滩看过去，对面是陆家嘴滨江）。3D 里不追求和它一模一样。
- `floorplan.yaml`：户型的**母版数据**（米；x 朝东 = 朝江，y 朝北）。户型图和以后 Blender 里自动搭房子都读它。
- `floorplan_svg.py` → `floorplan.svg` / `floorplan.png`：户型图。改了 yaml 后运行
  `python design/home/floorplan_svg.py` 重新生成 SVG（用浏览器打开看）。

## 用户的要求（原话整理）

- 高层江景房；窗外是**外滩南京东路口这一段**，对面陆家嘴滨江步道，要能看到东方明珠等地标（用户在上海住过，熟悉这一段）。
- 少女风：粉色、暖色，温馨的小窝，毛茸茸、软乎乎；不要生硬的冷色。
- 卧室是重点：公主床、玩偶、小沙发、书桌小电脑、梳妆台、小地毯；落地窗，能推开窗吹江风、看夜景。
  床不贴着落地窗。
- 方位：站在客厅面朝江，右手边（南边）是卧室（v2 按这个南北对调）。
- 卧室里面也对调：床头靠北墙（v3）。
- 浴室要能泡在浴缸里看江景（v3：浴室搬到东南角靠落地窗，从卧室进；原浴室位置改衣帽间）。
- 客厅也是粉色调，有沙发。要厨房（生活感）。浴室。
- 客厅沙发靠北墙，和南边的电视柜面对面（v7）。
- 浴缸是**嵌入式大浴缸**，占满浴室落地窗前那一整段（南墙到北墙），不是摆在那里的独立浴缸（v7）。
- 玩偶要真的可爱（造型、比例、表情），不是“熊的形状 + 毛茸茸”就行。设计稿用户挑好了：`plush/bunny_concept.png`（樱花粉垂耳兔）、
  `plush/bear_concept.png`（奶油色小熊 + 粉围巾），3D 第二版照着做（`plush/plush_v2_studio.png`）。
- 温馨但**不能逼仄**：靠家具摆放留出走动的空间，不一定是面积问题。

## Blender 搭房子（`blender/`）

- `blender/build_home.py`：读 `floorplan.yaml`，搭**整套房子**的墙（`walls` 里每段墙一次，门洞、门头、两面踢脚线）、
  每个房间的地板、天花板、石膏线、东面整面落地窗（竖框 + 卧室和客厅各一扇推窗）、窗外江景、灯，
  然后渲染预览图或存 .blend。`--rooms living,kitchen` 只摆这几个房间的家具（默认全部）。
  `--camera a,b,c` 一次搭好、每个机位各出一张图。
- `blender/furniture.py`：卧室家具第一版（公主床 + 纱帐 + 串灯、床头柜台灯、书桌小电脑、毛绒椅、灯泡圆镜梳妆台、
  粉色小沙发、矮书架、毛绒圆地毯、小熊和兔子玩偶、白纱帘）。都是脚本拼的简单形状，靠材质和灯光出感觉。
- `blender/rooms.py`：其余房间的家具。客厅（粉色毛绒沙发、圆茶几、毛绒地毯、电视柜、落地灯、大盆栽、窗帘、挂画）、
  开放式厨房（两排橱柜 + 吊柜、灶台烟机、水槽、冰箱、带高脚凳的吧台、开放搁板、吊灯）、
  浴室（落地窗前南墙到北墙的嵌入式大浴缸：白色台面 + 深缸 + 粉色墙砖裙边，台面上龙头、浴枕、托盘、毛巾和小摆件；
  洗手台圆镜、淋浴间、马桶、墙砖）、
  玄关（鞋柜 + 圆镜、衣帽架、入户地垫）、衣帽间（挂衣区、鞋架、衣柜、穿衣凳）。
- `blender/soft.py`：软东西。被子、床尾盖毯用布料模拟从上面落下来（自然搭在床沿、起皱）；枕头充气鼓起来；
  玩偶的身体零件融成一整块再长短绒毛；长毛地毯是一根根的毛（Cycles 毛发）；心形抱枕。
  搭房子时现算几十秒，算完定住。`--no-soft` 跳过这些（快，只看摆放）。
- `view/view_{day,dusk,night}.jpg`：窗外江景，**高处俯视**（像从外滩边一栋高楼往下看）。
  - 第一版 AI 凭空生成，位置太靠北（像在黄浦江拐弯那里看）；第二版直接用用户在地面拍的照片，平视的感觉从高层看不对，不用了。
  - 现在：以用户在外滩南京东路口拍的照片（`view/ref/bund_photo_*.jpg`）为参考，让 AI 生成同一位置、同样楼序、约 100 米高往下看的夜景，
    再往左右扩宽（江保持笔直，中间贴回原图保持清晰），白天、傍晚从夜景改光线出来，三张构图一致。
    俯视的图天空占得少，图上面补了一截天空渐变（原图 `view/work/view_*_raw.jpg`）。
  - 贴在楼外 60 米的圆柱面上（上下也多延伸一截，用镜像补），水平视角按 120° 算，视平线 = 原图远处的地平线；
    东方明珠在方位约 67°（东偏北），环球 / 上海中心在约 84°~90°，楼最密的那块从卧室、客厅看都在窗的正中
    （101°、91° 两版视觉重心偏右、左边太空，按用户意见整体往左挪了 21°）。`bedroom_window` 相机往南挪了 30 厘米，
    不然东方明珠正好被窗框挡住。
  `--time day|dusk|night` 换图，光照也跟着换（`build_home.py` 的 `VIEWS` 和 `apply_time()`）：
  - 白天：屋里不开灯；落地窗内侧一排朝屋里的面光源当天光；太阳从东南偏东（方位 118°、高 38°）斜照进来，
    地板、墙、沙发上有窗框的光影；默认曝光 -0.9。
  - 傍晚：原来那套（吸顶暖光 + 床头灯、台灯、镜前灯、串灯）。
  - 夜里：窗外暗下来，屋里的暖灯整体亮 1.3 倍；玻璃反光调弱（不然玻璃上反出的屋里是一片麻点，降噪去不掉）。
    夜景图的暗处（夜空、暗江面）做过一次平滑，去掉 AI 图里的颗粒。
- `renders/`（2026-12-06 清理仓库时删了，要看去 git 历史，提交 a93ee7f 之前；要新的用 `build_home.py` 重新渲染）：每一步的预览图。`*_top_check.png` 是俯视图叠户型线框（蓝 = 房间、绿 = 家具占地），
  用来核对 3D 里的位置、大小、方向和户型图一致。
- `blender/plush.py`：玩偶第二版（垂耳兔、小熊）。大头小身子、豆豆眼放低放开、刺绣鼻子和“ω”嘴、腮红、蝴蝶结 / 围巾、
  小熊脚底肉垫。内耳、腮红、肉垫是绒毛材质里按玩偶自己的坐标算出来的色块（毛也是那个颜色），玩偶多大、朝哪都对得上。
  `furniture.teddy()` / `bunny()` 现在调用它（参数没变）。
- `blender/plush_studio.py`：玩偶近景小棚，只摆玩偶不搭房子，用来对着设计稿调造型：
  `python plush_studio.py --render out.png [--no-soft] [--angle 30] [--only bunny|bear|white]`。
- `blender/check_top.py`：生成上面那张核对图（需要 opencv）。机位 `bedroom_top` = 卧室，`house_top` = 整套
  （渲染 `house_top` 要用正方形画面，比如 `--size 900x900`）。
- 透视图默认 24mm 焦距（≈ 手机 1x 主摄）。更广的镜头（`bedroom_main_wide`，18mm）会把房间拉大、家具变形，只作参考。

在你电脑上（Windows，Blender 5.x）：

```powershell
& "C:\Program Files\Blender Foundation\Blender 5.3\blender.exe" -b -P design\home\blender\build_home.py -- --save 远黛的家.blend
```

然后用 Blender 打开 `远黛的家.blend` 就能到处看。加 `--render 图.png` 直接出图；`--no-furniture` 只要空房间。
（脚本只用到 Blender 自带的 Python 和 PyYAML；如果 Blender 的 Python 没有 yaml，先
`& "<blender目录>\5.3\python\bin\python.exe" -m pip install pyyaml`。）

## 给 UE 用（`export/`）

- `export/yuandai_home.glb`：整套房子（墙、地板、落地窗、家具、布料模拟过的被子枕头、玩偶、窗外白天江景），约 23 MB。
  **不再跟踪进 git（按 #379 裁定：超大二进制走 GitHub Releases）**；本机原文件保留在原路径、已被 `.gitignore` 忽略。
  Release `home-export-2026-09` 由 `.github/workflows/release-home-glb.yml`（workflow_dispatch，GITHUB_TOKEN 仅 contents: write）
  从删除提交的父亲提交的 git 历史里取回 blob 并上传（上传走 GitHub 自己的 runner，sha256 有校验：`872014e3…e6209e`）。
  新克隆的仓库取回：`gh release download home-export-2026-09 -R alaxeecc/alaxee-YuanDai -O design/home/export/yuandai_home.glb`。
  用 `build_home.py --time day --export export/yuandai_home.glb` 可重新导出。坐标：户型图的米（x 朝东 / 朝江，y 朝北），glTF 导进 UE 后按 UE 的轴向自动换算。坐标：户型图的米（x 朝东 / 朝江，y 朝北），glTF 导进 UE 后按 UE 的轴向自动换算。
  - 里面有 6 个镜头：`bedroom_main`、`living_main`、`kitchen_main`、`hall_entry`、`closet_main`、`bath_main`，
    就是 `world/room.yaml` 里每个房间跟拍用的镜头。
  - 空物体 `spot_<地点>`：她在那儿站 / 坐的位置，红色 X 轴指向她面朝的方向；`screen_<房间>`：她凑近你说话时站的位置。
    数据以 `world/room.yaml`（远黛发的 `hello`）为准，这些标记是方便在 UE 编辑器里看、对位置。
  - 导出时去掉 / 简化了：毛发（地毯、玩偶的绒毛，glTF 不支持，UE 里另做）、程序化纹理（木纹、混色变成平均的纯色）、
    玻璃（换成简单的半透明）、面光源（UE 里重新打光）。所以 UE 里一开始会比 Blender 渲染图“平”，靠 UE 的灯光和材质补。
- `export/spots_top.png`：户型俯视图 + 所有地点（蓝点 + 朝向）+ 每个房间镜头前的位置（绿框），核对地点不在家具里。
- 自查：把 `.glb` 导回空的 Blender，用里面自带的镜头渲染，四个房间都正常（家具、颜色、窗外江景都在）。图：`export/glb_check.jpg`（只补了几盏点光源，所以比正式渲染图平）。
  **在 UE 里的效果还没看过。**

## 导出件与世界定义核对

Release 中的 GLB 是世界定义 v5；目前 `world/room.yaml` 是 v6。卧室和客厅窗边的 GLB 标记仍在 x=7.25 m，而 v6 的位置为 x=7.00 m（离窗更远）；这些标记供编辑器查看，运行时以远黛发出的世界状态为准，标记不同本身不能证明碰撞原因。六个镜头和六个 screen 标记存在，screen 坐标与当前定义一致。尚未在 UE 中验证轴向、碰撞、镜头实际对位或视觉效果。

在仓库根目录运行 `python design/home/check_export.py design/home/export/yuandai_home.glb`，检查镜头节点、房间标记位置和朝向，以及镜头位置、目标方向和横屏视野是否与 Blender 源码相同；当前 v5 导出件会报告上述两处差异并退出 1。视野核对依据 Blender 36 mm 传感器和横屏比例，不等于 UE 中构图一致；检查不验证网格、材质、镜头滚转、碰撞和人物动作。修正标记的候选副本通过这些静态检查；`tests/test_world.py tests/test_ue_body.py` 共 87 项通过，但使用的是代码及模拟环境，不等于 UE 真机验证。

若要**只调整这两个标记**并保留原件：

```bash
python design/home/align_v5_markers.py design/home/export/yuandai_home.glb design/home/export/yuandai_home_v6_markers.glb
python design/home/check_export.py design/home/export/yuandai_home_v6_markers.glb
```

脚本只接受 SHA-256 已核对的原 v5 导出件、拒绝覆盖，并验证当前世界坐标；其他 GLB 块不变。副本只是方便对位的候选文件，不是新的 UE 关卡，也不能替代在 Blender / UE 中完整重新导出和验收；GLB 按仓库规则忽略，不会随代码自动保存或发布。

独立离线核验：Khronos `gltf-validator` npm 版 `2.0.0-dev.3.10` 对原文件和上述标记副本均报告 **0 错误、0 警告、45 条信息**：31 条未使用 UV、13 个空节点（均为原场景光源名称）、1 张非二次幂尺寸图片（1954×1088）。Trimesh 5.2.5 独立载入标记副本，读到 999 个网格实例、约 149.3 万个实例三角面；江景背景节点范围远大于室内，不能把全场景包围盒当户型尺寸。这些检查不证明灯光、画面、碰撞、UE 导入或性能达标；面数也不是 UE 实际渲染性能。

离线重导记录：PyPI `bpy==4.2.0` 在临时空壳图形库下两次打印导出完成后以 **139（段错误）退出**；换成隔离目录中的真实图形库后，4.2 的完整房屋、空房间乃至立方体导出仍在结束时崩溃，因此这些文件仍不用于交付。独立导入旧实验文件也在导入完成后退出 139。这里不能断定崩溃根因就是 glTF 插件或某个库。

随后使用 PyPI `bpy==4.3.0`、NumPy 1.26.4、PyYAML 6.0.5 和同一组真实图形库，立方体与完整房屋导出均正常退出。完整导出命令为 `python design/home/blender/build_home.py --time day --export design/home/export/yuandai_home_v6_bpy43.glb`（全房间，未关闭软装模拟）；结果 SHA-256 `7fcdeb49ff3b1459b1e94c6f33d5676fd7504b60caf9b8ca8a584631a4a1c0da`，使用了当前兔子源码。标记和镜头静态检查一致；Khronos 验证器报告 0 错误、0 警告、45 条信息。另起同版本 Blender Python 进程回导，得到 1063 个对象、999 个网格和 6 个相机，进程正常退出。导出仍提示 7 个 AREA 灯不支持和 Draco 库缺失；未启用 Draco 压缩，UE 内仍须重建灯光。

这组图形库是从第三方 `eXtern-OS/eXternOS-Base` 提交 `ec0e026a2b09225b5a85369c3627aedaf6dc2a5f` 提取到临时目录的预编译库，并非发行版包验证或正式系统安装；本次结果仅为隔离环境的离线验证。临时依赖和按规则忽略的 GLB 不保证跨环境保留；**后续环境重建后，上述新 GLB 已不在工作区，需要重新生成**。正式交付应在可信、完整的 Blender 环境复现。回导和标准检查不等于 UE 导入、碰撞、画面或性能通过。第三方 Blender AppImage 下载地址不在当前网络允许范围，未能取得。

离线渲染检查：同一临时 Blender 4.2 环境的 CPU Cycles **单独渲染**正常退出：白昼卧室草图（640×360、8 采样、`--no-soft`），以及傍晚卧室、客厅（800×450、8 采样、软装模拟开启）；分别保存在 `screenshots/home-review/bedroom-day-draft.png`、`dusk_bedroom_main.png` 和 `dusk_living_main.png`。这是低采样 Blender 母版快照，不是 UE 截图或完成效果，也不证明之前段错误的 GLB 可用；截图位于未跟踪目录。

## 网页三维家居（进行中）

整体审查、已知问题和调整后的优先级见 [网页渲染审查](网页渲染审查.md)；六房问题与设计原则见 [整体重构方向](整体重构方向.md)，详细阶段、技术路线、资源基线和验收标准见 [全屋重构实施计划](全屋重构实施计划.md)。

`design/home/web/` 是独立家居渲染工作区，覆盖卧室、客厅、厨房、景观浴室、玄关和衣帽间六个空间，提供十九个预设视角、白天/傍晚/夜晚切换、拖动环顾、滚轮/双指缩放、键盘操作及还原视角。它使用同一 Blender 母版的 GLB 和镜头，不替换正式 `world.html`，昼夜切换使用三张江景图和近似室内灯光；目前没有人物、自动时间变化或小世界状态联动。网页做了近似照明、按时段调节灯泡亮度、窗帘/镜面/金属修正、程序地板纹理和部分床品、沙发的细微织物凹凸、玩偶表面的近似绒感，以及金属的中性环境高光；玩偶导出时把内耳、腮红、肉垫等程序色块采样为顶点色。卧室、浴室、玄关和衣帽间的镜子使用 512×512 实时平面反射，每次只创建当前房间的镜面，切换或重载时释放；不匹配的自选模型保留原材质。这不是真实毛发或完整的物理反射。复杂布料、玻璃、烘焙光照及真实设备性能仍待完善，现阶段不是最终画质。

### 本地查看当前候选

源码、重构计划与审查记录随 Git 分支同步；大模型不进 Git。预览用 Release `home-web-preview-fec2e5eb` 包含两个不同用途的候选：

- `yuandai_home_blender_preview.blend`：由 Blender 4.3 母版生成，保留 Blender 程序材质及软装，傍晚江景图已打包，可直接在 Blender 4.3 或更高兼容版本打开。只预置卧室主相机；没有 GLB 里的地点标记。完整场景比较重，首次加载与渲染可能较慢。SHA-256 `436c67158f9b2953297816f11006126173625285d9bfd8922ff586430a27fabf`。
- `yuandai_home_web.glb`：网页样机使用的精简导出，可在 Blender 用“文件 → 导入 → glTF 2.0”导入，也可用于本仓库网页。程序材质、面光源和毛发受 glTF 限制，且网页额外的照明、织物、地板与镜面逻辑不随 GLB 进入 Blender；不要把导入结果当作网页或 UE 最终画质。SHA-256 `fec2e5ebeca81683448172d4e148e30ca8174afbe4b7315abefa5cc935274808`。

在已安装并登录 GitHub CLI 的本机仓库根目录运行：

```bash
gh release download home-web-preview-fec2e5eb -R alaxeecc/alaxee-YuanDai --pattern 'yuandai_home_blender_preview.blend' --dir design/home/export --clobber
gh release download home-web-preview-fec2e5eb -R alaxeecc/alaxee-YuanDai --pattern 'yuandai_home_web.glb' --dir design/home/export --clobber
```

也可在该仓库 Releases 页下载；这是当前阶段的**候选样机**，不是整体重构完工版本。Blender 和网页在不同光照与材质系统中效果不同；本机 AI 修改后应保留原文件并回传改动，以便同步母版，避免只修改本地导入副本。

在具备 Blender 4.3、glTF 导出插件和 PyYAML 的环境中，从仓库根目录生成当前模型并运行：

```bash
blender -b -P design/home/blender/build_home.py -- --time dusk --export design/home/export/yuandai_home_web.glb
python design/home/check_export.py design/home/export/yuandai_home_web.glb
python design/home/web/serve.py
```

本机打开 `http://127.0.0.1:8794/`。GLB 按仓库规则不进 Git；缺失时页面提供本地文件选择（文件仅在浏览器读取，不允许模型引用外部网络资源）。服务只提供网页目录、字体及指定模型。测试：`python -m pytest -q tests/test_home_web_server.py`；生成模型并启动服务后，在 `tests/e2e/` 安装已有依赖，再运行 `node tests/e2e/home_viewer.cjs`。

对照卧室、客厅、浴室、衣帽间的三时段网页截图后，调低环境光、方向光和曝光，夜晚关闭方向光投影以避免日照式硬影；回到白天时恢复投影。此调整并非烘焙间接光或真实日照，仍需真机与整体视觉验收。

当前隔离沙箱以 `bpy==4.3.0` 正常退出导出傍晚 GLB，SHA-256 `fec2e5ebeca81683448172d4e148e30ca8174afbe4b7315abefa5cc935274808`（约 28.8 MB）；玩偶调整兔子手脚及小熊手脚、围巾比例并同步脚底色块，正面与 60° 侧前低采样草图及网页床边图保存在 `screenshots/home-review/plush-proportions/`，仍未获用户认可；衣帽间衣物改为有肩袖轮廓的模型、分组木衣架及分层鞋底鞋面；厨房水槽有开口、斜壁、排水口和连续鹅颈龙头，增加水槽近景；浴室台上盆有内壁及排水口，墙砖和地砖纹理嵌入 GLB，并增加洗手台视角；衣帽间镜框修为上半拱；镜头及标记静态检查一致，Khronos glTF Validator 0 错误、0 警告、32 条信息。Chromium 软件渲染自动测试覆盖六个房间及十九视角、四房镜面及资源释放、小熊双脚肉垫顶点色、三种时段、拖动、键盘、双指缩放、还原、390px 布局、缺少模型、本地文件恢复及景图加载失败回退。沙箱的临时图形库与 GLB 可能在环境重建后消失，不是持久交付或实际性能测量。

## 计划

1. 户型确认（v6）。
2. Blender 里按 `floorplan.yaml` 自动搭墙、地板、落地窗、门；窗外是单独的江景全景图（白天 / 夜景可换）。
3. 家具：脚本做简单形状 + 材质；玩偶、地毯这类软东西最难，另外想办法（现成素材 / AI 生成 3D）。
   玩偶：先画（AI 出图）可爱的设计稿让用户挑（已挑好），再照着设计稿在脚本里重新做造型（第二版，`plush.py`）。
   以后要更细（缎带上的小爱心、刺绣针脚、围巾的针织纹路）再考虑图生 3D 或手工修形。
   用户看了第二版：比例“有点不协调、看着怪”（大头小身子不等于好看，要比例对）。先放着，精修时重点调：
   头和身子的比例（设计稿里头大约是身子宽的 1.3 倍）、身子太细太高像站着（设计稿是矮胖的坐姿，
   腿往前伸、脚掌大）、兔耳的粗细和长度、脸上五官的间距；最好按设计稿正面图逐项量比例再改。
   此前已试调兔子身体和脚：身体半宽 0.33→0.39、脚半宽 0.14→0.18，头身宽按构造尺寸约 1.28；保留原高度与摆放点。正面/侧面软装小棚及卧室整体低采样图已渲染，图在未跟踪的 `screenshots/home-review/`。本轮又尝试加长兔耳、加粗兔手和脚、调整小熊身体和脚，并在网页床边视角检查；仍为候选，未做用户审美确认、完整碰撞检查或 UE 导入，正侧面及多机位比较仍待完成。
4. Cycles 烘焙灯光 → 导出给网页 3D（桌面小窗口 / 动态壁纸）；同一个 Blender 母版以后也能给 UE 用。

## 在开发用的 Linux 沙箱里跑 Blender（给开发者）

优先使用正常安装的 Blender 4.3 和 glTF 插件。此前沙箱内 PyPI `bpy` 4.2 的空壳图形库方案及真实库方案在导出后均以 139 退出，不应作为可靠的构建步骤；隔离测试中改用 `bpy` 4.3 和真实系统图形库才正常退出。环境重建时应重新安装官方依赖，不依赖 `/tmp` 中的临时库。详见上面的离线重导记录。

户型图截图要中文字体：`npm install @fontsource/noto-sans-sc`，在 HTML 里用 @font-face 引用它的 woff2。

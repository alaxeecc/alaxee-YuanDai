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
- `view/view_{day,dusk,night}.jpg`：窗外江景。第一版是 AI 凭空生成的，位置太靠北（像在黄浦江拐弯那里看）；
  现在用的是用户自己在外滩（南京东路口一带）拍的夜景照片（`view/ref/bund_photo_*.jpg`，第 3 张），AI 只往左右和下方扩成全景
  （`view/work/`），白天、傍晚从夜景改光线出来，三张构图一致。贴在楼外 60 米的半圆柱面上，水平视角按 110° 算
  （东方明珠和上海中心差约 22°，跟实际距离对得上），视平线比对岸江边线高一点（家在 70~80 米高）；东方明珠在正东稍偏左。
  `--time day|dusk|night` 换图，光照也跟着换（`build_home.py` 的 `VIEWS` 和 `apply_time()`）：
  - 白天：屋里不开灯；落地窗内侧一排朝屋里的面光源当天光；太阳从东南偏东（方位 118°、高 38°）斜照进来，
    地板、墙、沙发上有窗框的光影；默认曝光 -0.9。
  - 傍晚：原来那套（吸顶暖光 + 床头灯、台灯、镜前灯、串灯）。
  - 夜里：窗外暗下来，屋里的暖灯整体亮 1.3 倍；玻璃反光调弱（不然玻璃上反出的屋里是一片麻点，降噪去不掉）。
    夜景图的暗处（夜空、暗江面）做过一次平滑，去掉 AI 图里的颗粒。
- `renders/`：每一步的预览图。`*_top_check.png` 是俯视图叠户型线框（蓝 = 房间、绿 = 家具占地），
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

## 计划

1. 户型确认（v6）。
2. Blender 里按 `floorplan.yaml` 自动搭墙、地板、落地窗、门；窗外是单独的江景全景图（白天 / 夜景可换）。
3. 家具：脚本做简单形状 + 材质；玩偶、地毯这类软东西最难，另外想办法（现成素材 / AI 生成 3D）。
   玩偶：先画（AI 出图）可爱的设计稿让用户挑（已挑好），再照着设计稿在脚本里重新做造型（第二版，`plush.py`）。
   以后要更细（缎带上的小爱心、刺绣针脚、围巾的针织纹路）再考虑图生 3D 或手工修形。
   用户看了第二版：比例“有点不协调、看着怪”（大头小身子不等于好看，要比例对）。先放着，精修时重点调：
   头和身子的比例（设计稿里头大约是身子宽的 1.3 倍，现在 1.6 倍偏大）、身子太细太高像站着（设计稿是矮胖的坐姿，
   腿往前伸、脚掌大）、兔耳的粗细和长度、脸上五官的间距；最好按设计稿正面图逐项量比例再改。
4. Cycles 烘焙灯光 → 导出给网页 3D（桌面小窗口 / 动态壁纸）；同一个 Blender 母版以后也能给 UE 用。

## 在开发用的 Linux 沙箱里跑 Blender（给开发者）

PyPI 的 `bpy` 能装，但缺几个图形库（沙箱没有 apt 源）。做法：给缺的库编空壳（后台模式用不到它们）：

```bash
python3.11 -m venv /tmp/bpyenv && /tmp/bpyenv/bin/pip install "bpy==4.2.0"
# 缺：libGL libICE libSM libXfixes libXi libXrender libXxf86vm libxkbcommon（xkb 的符号要带 V_0.5.0 版本）
# 把 bpy 及其 lib/ 里引用、但系统 libX11/libXext 没有的符号编成空函数，按这几个 soname 各编一份放 /tmp/stubs，
# libxkbcommon 用 --version-script 给 xkb_* 符号加 V_0.5.0。只编 gl*/GL*/X*/_X*/Ice*/Sm*/xkb_* 和 *ShellWidgetClass：
# 别把 Py*（解释器提供）、scalable_malloc / __TBB_* / ZSTD_trace_* 这类弱符号也编成空函数，否则 import 时 bad_alloc。然后：
LD_LIBRARY_PATH=/tmp/stubs /tmp/bpyenv/bin/python -c "import bpy"   # Cycles CPU 渲染可用
```

户型图截图要中文字体：`npm install @fontsource/noto-sans-sc`，在 HTML 里用 @font-face 引用它的 woff2。

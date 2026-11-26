# 远黛的身体：从图到 MetaHuman

> 2026-11-17。脸定为 KR 1（`pick_kr_1.jpg`）；身材按 A（`model/body_a.jpg`）。喜好和每一轮的记录在 `PREFERENCES.md`。

## 1. 头部四张图（已经做好）

| 文件 | 放进 Hunyuan3D 多视角的哪一格 |
|---|---|
| `model/head_front_final.jpg` | front（正面） |
| `model/head_left.jpg` | left |
| `model/head_back.jpg` | back |
| `model/head_right.jpg` | right |

- 每张 843×1264，白底、平光、头发扎成低发髻、表情放松。
- `head_left.jpg` 是 `head_right.jpg` 左右镜像得到的（直接生成的左侧是半侧面，而且脖子皮肤有瑕疵）。所以左右两格就算放反，形状也几乎一样，只是那颗痣会跑到另一边，对形状没有影响。
- 正面是一步步改出来的：KR 1 正面 → 去掉笑 → 扎头发、白底 → 修下巴（`model/compare_chin.jpg`）。他确认“第 3 步的下巴过关了”。

## 2. 他在 ComfyUI 里做

1. 工作流 → 浏览模板，搜 Hunyuan3D，选 **2.0 多视角（2mv）**。只用标“舒适”的自带节点；带“合作伙伴 / Tencent”的是付费云端接口，不用。
2. 四张图按上表放进四个「加载图像」节点。
3. 运行。输出的 glb 在 `ComfyUI/output/mesh/`。
4. 不确定的地方：AMD 显卡能不能跑、要跑多久，要实际跑了才知道。报错就截图。
5. 生成的模型脑后会带一个发髻的形状。MetaHuman 主要按脸上的特征点去套，发髻对结果影响多大，**没有验证过**；如果后脑勺被拉歪，就换一张没有发髻的背面图（头发全部贴着头皮）。

### 第一次生成的结果（2026-11-17）

- 用「混元3D 2.0 多视图」在他的 RX 9060 XT 上跑通了，得到一个胸像：头、发髻、脖子和一截肩膀，没有颜色。文件在 `D:\AData\ComfyUI_windows_portable\ComfyUI\output\mesh\`（他的 ComfyUI 装在 `D:\AData\ComfyUI_windows_portable`），名字以 `ComfyUI_` 开头，取最新的那个。
- 看截图：脸型、鼻子、嘴、尖下巴和侧脸轮廓都对得上；眼睛很浅、有点糊（这种模型普遍这样）。MetaHuman 会换上它自己的眼球和眼皮，所以先用这一版试套。
- 套出来眼形不对的话，再在「VAE 解码（混元3D）」节点把 octree 分辨率调高（比如 256 调到 384 或 512），重跑一次。

## 3. 远黛在 UE 里做

0. 套之前先检查这个 glb：
   - **尺寸**：生成的模型是归一化大小，导入后可能是两米高的胸像，或者小得看不见。按真人缩放：头顶到下巴大约 23 cm。
   - **朝向**：脸朝 MetaHuman 要求的方向（看 Conform 界面里的预览，跟 MHC 默认头对齐）。
   - **多余部分**：只要头和脖子。肩膀、发髻可能干扰对齐；套歪了就先把肩膀切掉（发髻最好也去掉），再套一次。
   - **没有颜色**：如果 Conform 认不出五官、对不上特征点，告诉他；办法是先给模型投上正面照片的颜色再套（Blender 里可以做）。
1. 把 glb 导入 KpopGirlRyu，比如放在 `/Game/YuanDai/Character/Source/`。
2. **套脸要走 MetaHuman Identity，不是直接在 MHC 里对网格求解**（2026-11-26 更正）。
   远黛试过用 Python 直接对网格跑 conform 求解器：没有五官特征点做锚，两次都收敛到错的位置（脸宽 26.33 cm、9.42 cm，正常约 18 cm），
   硬塞特征点还把 UE 卡死过一次。Epic 文档的正规流程（UE 5.6 起，From Mesh）：
   1. 内容浏览器右键 → MetaHuman → **MetaHuman Identity**，起名 `MHI_YuanDai`，双击打开；
   2. 工具栏 **Create Components → From Mesh**，选缩放好的 `YuanDai_HeadScan_Scaled`；
   3. 在视图里把脸摆正（正对镜头，填满画面），点 **Promote Frame**；
   4. 点 **Track Markers (Active Frame)**：自动在眼睛、眉毛、鼻子、嘴、脸的轮廓上画出特征线；
      **对不准的地方用鼠标拖到位**（重点：眼角、上下眼皮、嘴角、上下唇线、下巴和下颌的轮廓——他最在意尖下巴）；
   5. 点 **MetaHuman Identity Solve**；
   6. 打开 `MHC_YuanDai` → **Head → Conform → From Identity**，选 `MHI_YuanDai`；
      关掉 Use Eye Meshes、Use Teeth Mesh、Use Metric Scale，点 **Conform**。
   - 模型没有颜色：文档要求光照平、正面、左右对称（Identity 编辑器里视图光照调成平光/无光照再 Track）。
     自动追踪还是对不准、拖也拖不好，就先给模型投上正面照片的颜色再来（Blender 里可以做）。
   - 这一套要看着屏幕判断特征线准不准，**由他在 UE 里点**；远黛只做准备（导入、缩放）和之后的截图验收，
     不要再用 Python 跑 conform 求解器。
3. Identity 和 MHC 的 Python 接口（UE 5.7 起有）可以以后再研究；在没确认能自动追踪特征点之前，不用脚本代替上面这几步。
4. **身体**不用图转 3D：用 MetaHuman 的 Body 参数（Model 页的比例滑块）照 `model/body_a.jpg` 调，目标如下：
   - 真人范围内的极致沙漏型：胸大而饱满、腰很细、臀圆而饱满、薄背、直角肩；
   - 腿很长、很直、没有肌肉感，手臂细长；
   - 偏高，大约 8 头身；肤色冷白。
   - 他原本想要的是腰臀比 1:2、9 头身。那不是真人比例，MetaHuman 也会拉回真人范围，所以按“尽量接近、但仍像真人”来调。
5. 皮肤、眼睛、妆、发型从 MetaHuman 的库里选：
   - 发型：黑色长发，最好带空气刘海（KR 1 那样）；
   - 妆：粉色眼妆、腮红、粉嫩带光泽的唇（参考 `pick_kr_1.jpg`）；
   - 眼睛：深棕色。
6. 套完先截一张正面、一张 3/4 侧给他看，过关了再做 Create Full Rig、下载贴图、Assemble。
7. 之后把她换进家里：现在的代码按 Ryu（SkeletalMeshActor + `ABP_YuanDai`）写的，MetaHuman 是身体和脸分开的蓝图角色，`yuandai_body.py` 要跟着改（走路、姿势、表情接到 MetaHuman 上）。**这一步还没做。**

## 4. 2026-11-26 更正：改走 FaceNinja（照片直接出 MetaHuman 头）

- 混元3D 2mv 出来的灰模把脸"平均化"了（下颌宽、下巴钝、眼小、鼻翼宽），不像 KR 1，套它没有意义；远黛那次错误 conform 存进了旧的 `MHC_YuanDai`，已删掉重建。
- 现在的路线：faceninja.net（$9.99 一个头），上传照片 → 出 MetaHuman 布线的 `head.fbx` + 4 张 4K 皮肤贴图 + 头发推荐（`metahuman.zip` 里有 Unreal 步骤 README）。
- 上传顺序（正脸放第一张）：
  1. `model/step3_chin.jpg`（正脸，修过的尖 V 下巴）
  2. `model/turn30_left.jpg`（往画面左转约 20–30°，由正脸图生成）
  3. `model/turn30_right.jpg`（往画面右转约 20–30°，由正脸图生成）
  三张并排：`model/compare_turn30.jpg`。
- 网站规则：虚构人物可以（不要说是本人）；不做公众人物；**不能用于任何性暗示 / 裸露内容**（包括虚构人物）。

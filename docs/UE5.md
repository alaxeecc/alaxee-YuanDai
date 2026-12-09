# UE5 形象：让 MetaHuman 跟着远黛动（粗版）

> 2026-11。用户定的第一阶段：口型和状态表现都要，先做粗糙版，以后再细调。
> 代码：`yuandai/face.py`（表情、口型、发送）；接线在 `yuandai/server.py`、`yuandai/voice_pipeline.py`（`AudioTap`）、`yuandai/world.py`（`on_state`）。

## 现在能做到什么

远黛每秒 60 次把她的表情、口型、头和眼睛的动作发给 Unreal Engine 里的 MetaHuman：

| 她此刻 | UE 里的脸 |
|---|---|
| 平时 | 看着你，偶尔眨眼，视线和头有很小的自然晃动、呼吸 |
| 在想怎么回答 / 在做任务 | 视线往上飘、左右换，抿着嘴，眉头微皱；想得久了有时低头像在专心做事 |
| 语音通话里你在说话 | 专心听：眉毛微抬、眼睛睁大一点、头微微歪着 |
| 说话 | 语音通话：嘴型跟着**她真实播放出去的声音**（每 10 毫秒的音量，每个音节换一种嘴型，“嘶嘶”声嘴扁一些），说到重音时眉毛和头跟着动一点。打字聊天：没有声音，按字数和标点估计（每秒约 6.5 个字，标点处停顿） |
| 她给回答配了动作 | 笑（笑眯眯）、害羞（低头抿嘴笑）、嘟嘴、挥手（笑）、凑近（歪头笑）——由她自己决定，和屏幕小世界用的是同一个【动作：X】 |
| 开了摄像头（`docs/CAMERA.md`） | 视线和头跟着你坐的位置；你每次离开再回来都抬头看你、笑一下；摄像头刚打开时你本来就在，就看向你、轻轻笑一下 |
| 屏幕小世界开着、她在房间里做自己的事 | 看着别处（低头看手上的事）；睡着时闭着眼。你一叫她就转过来看着你 |

**还不能做的（这一版）**：身体动作（走路、坐、拿书、挥手的手臂动作）、房间场景、她在 UE 里自己发出声音——
声音还是从远黛网页的语音通话里出来，UE 只负责画脸。以后接 `docs/WORLD.md` 的世界协议做身体和房间。

### 为什么这样做

MetaHuman 本来就能被 iPhone 上的“Live Link Face”应用驱动（演员对着手机做表情，MetaHuman 跟着做）。
远黛直接**冒充这个应用**，用同样的格式把表情发给 UE。所以：

- UE 那边**不用写代码、不用买插件**，只要勾几个选项；也**不需要 iPhone**。
- 表情和口型都在远黛这边算，换别的 MetaHuman、以后换 UE 版本都不用改远黛。
- 不用 NVIDIA Audio2Face（它要 NVIDIA 显卡，你的是 AMD），也不用 200 美元左右的口型插件。
  代价是口型是“粗版”：按音量和简单的声音特征，不认具体的字。以后想要更准再换。

## 一、装 Unreal Engine 5.8（只做一次）

> 5.8 是现在最新的正式版（2026 年 6 月发布）；5.9 还是预览版，先不用。

1. 下载安装 **Epic Games Launcher**（epicgames.com），用 Epic 账号登录（MetaHuman 捏脸要用 Epic 的云服务，必须登录）。
2. 左边点 **Unreal Engine** → 上面 **库（Library）** → **引擎版本** 旁边的 **+** → 选 **5.8.x**。
3. 先别急着安装：点版本卡片上的 **▼ / 选项（Options）**，勾上 **MetaHuman Creator Core Data**（不勾的话之后捏脸会报错），其他保持默认 → **应用** → 安装。
   - 空间：引擎加 MetaHuman 数据再加项目，**大约**要几十到上百 GB（估计值，没有实测），装在固态硬盘上。
4. 显卡驱动：AMD Adrenalin 更新到最新。RX 9060 XT 16GB 跑一个 MetaHuman 的特写足够；UE 默认用 DirectX 12，不用改。

## 二、建项目、开插件

1. 启动 UE 5.8 → **影视与现场活动（Film / Video & Live Events）** → **空白（Blank）** → 起个名字（例如 `YuanDai`）→ 创建。
2. 菜单 **编辑（Edit）→ 插件（Plugins）**，搜索并勾上：
   - **MetaHuman Creator**（搜 “MetaHuman”）
   - **Live Link**
   - **Apple ARKit Face Support**（搜 “ARKit”；名字里有 Apple，但它就是接收 Live Link Face 数据的插件，Windows 上也能用）
   - 点右下角 **立即重启（Restart Now）**。
3. **很重要**：菜单 **编辑 → 编辑器偏好设置（Editor Preferences）→ 通用 → 性能（Performance）**，**取消** “**处于后台时占用较少 CPU（Use Less CPU when in Background）**”。
   不取消的话，你切到浏览器打语音电话时 UE 窗口会卡住、她的脸不动。

## 三、做一个 MetaHuman

1. 在 **内容浏览器（Content Browser）** 的空白处右键 → **MetaHuman → MetaHuman Character**，起名 `MHC_YuanDai`，双击打开（这就是 MetaHuman Creator）。
2. 左边 **预设（Preset）** 里挑一个最接近的脸（以后可以慢慢捏）。
3. 点 **Download Texture Sources**（下载贴图，2K 就够，快一些）。
4. 点 **Create Full Rig**（建骨骼，**要选 Full Rig**，表情更细；建好后脸型就不能改了，要改得先删掉骨骼）。
5. 打开 **Assembly（组装）** 面板 → 起名 → **Assemble**，等它做完 → 点工具栏的保存。
6. 回到关卡，在内容浏览器里找到组装出来的 **BP_…** 蓝图（在 Assembly 面板设置的目录里，默认是 `MetaHumans/名字/`），拖进场景。

## 四、接上远黛

1. 打开远黛 → **设置** → **UE5 形象** → 勾上 **发给 UE5**。下面的状态会显示“正在发给 127.0.0.1:11111……已发 N 帧”。
2. 回到 UE：菜单 **窗口（Window）→ 虚拟制片（Virtual Production）→ Live Link**。列表里应该出现 **YuanDai**，前面的点是绿的。
   - 出现了 = 远黛发的数据 UE 收到了。没出现看下面的“排查”。
3. 在场景里点选你的 MetaHuman → 右边 **细节（Details）** 面板 → 顶上搜索框输入 **ARKit** 或 **Live Link**：
   - **ARKit Face Subj**（有的版本叫 **LLink Face Subj**）选 **YuanDai**
   - 勾上 **Use ARKit Face**
   - 想要头也跟着动，再勾上 **Use ARKit Face Head**（或 **LLink Face Head**）
4. 点工具栏的 **▶ 运行** 旁边的 **⋮** → **模拟（Simulate）**（或直接按 Alt+S）。回到远黛设置页点 **让她笑着说一句**：UE 里的她应该会笑着说一句话（嘴按字数动，大约 6 秒）。
5. 之后正常聊天、打语音电话就行。

> **找不到第 3 步的选项？** 5.6 以后 MetaHuman 改成在 UE 里组装，Epic 的新文档没写清楚这些选项是否还在原来的位置（网上 5.6 的用户还在用“Use Live Link”这个勾选框）。
> 如果你的版本里搜不到 ARKit / Live Link，**把细节面板截图发给我**，我按你看到的界面写下一步（另一种接法是在脸的动画蓝图里加一个 Live Link Pose 节点，步骤比较多，确定需要再写）。

## 五、看起来顺眼一点

- **镜头**：选中她的脸，按 **F** 对准；滚轮推近到头和肩膀（这一版身体不会动，可能保持着 A 字形的站姿，特写里看不到手臂就好）。
- **隐藏编辑器图标**：在视口里按 **G**（游戏视图）；按 **F11** 让视口全屏。
- **卡的话**：组装时改用 **UE Optimized**，或者在视口左上角把 **画质（Scalability）** 调到“高”。

## 五点五、用别人做好的角色（不是 MetaHuman）

> 2026-11 用户嫌预设的 MetaHuman 不好看，换成了网上的角色工程（例如 K-POP SERIES: Ryu）。
> 第 1–4 步 2026-11 用户用 Ryu 走通了（动画蓝图预览里会眨眼）；第 5、6 步和“头不会转”还没确认。
> 注意：搜 Live Link Pose 时别点成 **Blend Poses (ELiveLinkSubjectState)**；Subject 下拉框里要远黛开着“发给 UE5”（设置 → UE5 形象 → 勾上 → 保存）才有 YuanDai。

**前提：角色的脸上要有 ARKit 的 52 个变形目标（Morph Targets）**，名字像 `jawOpen`、`eyeBlinkLeft`、`mouthSmileLeft`
（大小写无所谓）。商品页写着 “ARKit / Apple Blendshapes / Perfect Sync / 支持 Live Link Face” 的一般都有；
只有 `A I U E O`、`Joy` 这类（VRM 常见）或者没有的，远黛发的表情对不上，要先在 Blender / Maya 里加。

1. **检查变形目标**：在内容浏览器里双击角色的骨骼网格体（整身的那个，例如 `SK_RYU_PERFORMANCE`；脸也可能在单独的 `…_HEAD` 上）
   → 菜单 **窗口 → 变形目标预览器（Morph Target Previewer）**，看列表里有没有上面那些名字。拖一下 `jawOpen` 的滑条，嘴应该张开。
2. **开插件**：编辑 → 插件，勾 **Live Link**、**Apple ARKit Face Support**，重启。
   再按第二节第 3 步取消“处于后台时占用较少 CPU”。
3. **先看看工程里有没有现成的**：角色包常在 `Demo` 之类的目录里带一个用 Live Link Face 的动画蓝图（名字里常有 `ABP`、`LiveLink`、`Face`）。
   有的话直接用它，把里面的 Subject 改成 **YuanDai**，跳到第 5 步。
4. **没有就自己做一个动画蓝图**：
   - 在骨骼网格体上右键 → **创建 → 动画蓝图（Anim Blueprint）**，起名 `ABP_YuanDai`，双击打开；
   - 在 **AnimGraph** 里右键搜 **Live Link Pose**，放一个，**Live Link Subject Name** 选 **YuanDai**（远黛要开着“发给 UE5”才会出现）；
   - 把它的输出连到 **Output Pose** → 编译 → 保存。
   - 远黛只发表情，不发骨骼动作，所以身体会是默认的 T / A 字形站姿，和 MetaHuman 粗版一样。
   - 角色包里带了待机动画（例如 Ryu 的 `Demo/Animations/ThirdPersonIdle`）的话，可以把它拖进 AnimGraph、接到 Live Link Pose 的
     **输入姿势（Input Pose）**：身体做待机的呼吸小动作，脸照样跟远黛走（2026-11 用户用 Ryu 试过：动画蓝图预览里眨眼正常、待机动画正常）。
   - 2026-11 已确认：Ryu 的 `SK_RYU_PERFORMANCE` 上直接有 ARKit 名字的变形目标；`Demo` 里只有走跑跳用的 `ThirdPerson_AnimBP`，没有 Live Link 的，要自己做。
5. **给场景里的她用上**：在场景里点选她（大纲里的 `SK_RYU_…`，其他角色可以删掉，或另建一个空关卡只放一个）
   → 细节面板 **动画（Animation）** → **动画模式** 选 **使用动画蓝图（Use Animation Blueprint）** → **动画类** 选 `ABP_YuanDai`
   （角色由好几块拼起来时，选**头/脸所在的那一块**）。
6. **试**：按 Alt+S 模拟 → 远黛设置页点 **让她笑着说一句**。嘴和眼睛动 = 接好了。

**脸不动时**：
- 先在 **窗口 → 虚拟制片 → Live Link** 里确认 YuanDai 是绿点（没有就看下面的“排查”）。
- 曲线驱动变形目标还要看骨架里的曲线设置：打开她的骨架（Skeleton）→ **窗口 → 动画曲线（Anim Curves）**，
  看有没有 `JawOpen` 这些曲线、是否勾了 **变形目标（Morph Target）**；没有就添加、勾上（这条没实测，对不上截图给我）。
- **头不会转**：远黛发的头部转动是 `HeadYaw / HeadPitch / HeadRoll` 三条曲线，MetaHuman 会自己接，普通角色要在动画蓝图里
  用 **变换（修改）骨骼（Transform (Modify) Bone）** 接到头/脖子骨骼上。这一版先不做，脸能动了再说。

**授权**：这类角色多是付费资产（Ryu 在 ArtStation 标价 149 美元），要用正规渠道买来的版本；角色工程放在远黛仓库外面，别提交进来。

## 五点六、让 AI 直接操作 UE（不用一步步点）

> 2026-11 用户嫌一步步截图教太慢。UE 5.8 自带实验性的 **Unreal MCP** 插件（内部名 ModelContextProtocol），
> 在编辑器里开一个本机 MCP 服务 `http://127.0.0.1:8000/mcp`（HTTP / SSE，没有鉴权、只给本机用），
> 能放物体、打光、改材质和蓝图等。远黛的 MCP 客户端支持 Streamable HTTP，所以**远黛自己就能接上去操作 UE**。
> 2026-11 用户实测：远黛接上后能列出工程里的资产、按类型和修改时间找关卡、打开关卡。放角色、打光、导入文件还没试；能不能看到画面还不清楚。
> 跟她说要改哪个关卡时**直接说名字**（例如 `Modern_living_room_interior_scene`），别让她猜“刚迁移来的那个”——她会按修改时间去猜，可能猜错。

1. UE：编辑 → 插件，搜 **Unreal MCP** 勾上（看到 **All Toolsets** 也勾上）→ 重启。
2. UE：编辑 → 编辑器偏好设置 → 通用 → **Model Context Protocol** → 勾 **Auto Start Server**（端口默认 8000）。
3. 远黛：左边 **Skills / MCP** → MCP 的框里粘贴下面这段 → **保存并连接**：
   ```json
   {"mcpServers": {"unreal": {"url": "http://127.0.0.1:8000/mcp"}}}
   ```
   UE 要先开着；后开的话点 **重新连接**。列表里显示 unreal 和工具数 = 接上了。
4. 然后直接跟她说要做什么（例如“把 SK_RYU_PERFORMANCE 放到卧室窗边，动画类用 ABP_YuanDai，打一盏暖色的灯”）。
   复杂的事建议在设置里让她用 `deepseek-v4-pro`。

**调房间的灯光**：远黛自带技能 `ue-room-lighting`（`skills/ue-room-lighting/`）。说“帮我把卧室的灯光调一调”她会自己用上：
先锁住曝光，再补暖光、处理发蓝、窗帘发白黑斑、材质发亮。场景是从 Blender 来的话，把 .blend 的路径告诉她
（要在 设置 → 权限 里允许执行系统命令），她会用 Blender 后台读出原作的灯、发光材质和展示图的机位，在 UE 里照着重建。
2026-11 用户的卧室（Fab 上的 Modern Minimalist Bedroom，glTF 导入）就是这种情况：贴图要从 .blend 导出 .glb 才带得上，灯要重建。

**运行 Python**：2026-11 用户实测，远黛接上的 UE 自带 Unreal MCP 里**没有**运行 Python 的工具（execute_python_code 一类，
有说法是第三方扩展 VibeUE 才加的）。所以远黛自己带了一个工具 **`ue_python`**：通过身体动作的接收脚本 `yuandai_body.py`（TCP 11113，只收本机、要口令）
在编辑器里运行 Python。条件：UE5 形象打开、装过接收脚本（`python -m yuandai.ue_body install` 会同时写口令，
旧版装过的要再运行一次并重启 UE）、设置 → 权限 里允许执行命令（在 UE 里运行 Python 等于运行任意代码）。
试通道：`.venv\Scripts\python -m yuandai.ue_body py "print(unreal.SystemLibrary.get_engine_version())"`。

注意：让 AI 动工程之前先**保存、备份**整个工程文件夹（每次调用一般是一步撤销）；8000 端口别开到局域网外。
另一种：在 UE 的控制台输入 `ModelContextProtocol.GenerateClientConfig ClaudeCode`（或 `Codex`）生成配置，
在工程目录里用 Claude Code / Codex 操作。

## 五点七、身体动作（挥手、笑、说话时的手势、平时的小动作）

> 2026-11 加的。以前 UE 里的她只有一个固定的待机动作 + 远黛发过去的表情。现在远黛另开一条通道
> （UDP 11112，每秒 10 次一小段 JSON：她在想 / 说话 / 平时、配了什么动作），UE 编辑器里的一个 Python 脚本
> `yuandai_body.py` 收到后，从一个文件夹里挑对应的动画在她身上播，播完自动回到待机；脸照样是 Live Link 在动。
> **没在真机上验证过**（我这边没有 UE），第一次装好后请看设置页 UE5 形象下面那行“身体动作：……”。

**一次性的三步**

1. **装接收脚本**（在远黛目录里，路径换成你的 UE 项目文件夹，就是有 `KpopGirlRyu.uproject` 的那个）：
   ```
   .venv\Scripts\python -m yuandai.ue_body install "D:\UE\KpopGirlRyu"
   ```
   它把脚本复制到项目的 `Content\Python\`，并在 `init_unreal.py` 里加几行，以后每次打开 UE 自动运行。
   UE 里要开着 **Python Editor Script Plugin**（编辑 → 插件，搜 Python；Unreal MCP 一般已经带上了）。然后**重启 UE**，
   输出日志里会有一行 `[远黛] 身体动作：在 UDP 127.0.0.1:11112 等远黛`。
2. **动画蓝图里加一个 Slot 节点**（这一步 AI 做不了，Python 加不了动画图的节点）：
   打开 `ABP_YuanDai` → **AnimGraph** → 空白处右键搜 **Slot**，选 **Slot 'DefaultSlot'** →
   把 ThirdPersonIdle 的输出连到 Slot 左边，Slot 右边连到 **Live Link Pose** 的 Input Pose → **编译** → **保存**。
   （顺序是：待机动画 → Slot → Live Link Pose → 输出姿势。）
3. **放动画**：放进 `/Game/YuanDai/Motions`（子文件夹也行），按名字开头分类，大小写随意，可以带 `A_` / `AM_` 前缀：

   | 名字开头 | 什么时候播 |
   |---|---|
   | `wave` `laugh` `shy` `pout` `lean`（或 `lean_in`；Mixamo 的 `Waving` `Bashful` 也认） | 她配了这个动作时（挥手、笑、害羞、嘟嘴、凑近），会打断别的；“凑近”现在只有开着屏幕小世界时她才会选 |
   | `greet` | 摄像头看到你时（你回来了 / 刚打开就在） |
   | `think` | 她开始想的时候播一次 |
   | `talk` | 她说话时每隔 4–8 秒一个手势 |
   | `idle` | 平时每隔 12–25 秒一个小动作（换重心、看看四周、理头发……） |

   同一类放几个就随机挑；哪一类没有就不播（脸照样动）。动画骨架要和她一样（Ryu 是 `UE4_Mannequin_Skeleton`），
   别的骨架的动画要先**重定向**。新放进去的 10 秒内自动认出来。
   找动画、重定向可以让远黛做：她有技能 `ue-body-motions`（例如跟她说“帮我给你自己弄几个动作：挥手、笑、说话的手势、平时的小动作”）。
   常见来源：Mixamo（免费，要注册 Adobe 账号；Mixamo 的骨架要重定向）、UE 自带模板和 Epic 的免费示例里的动画（UE5 的 Manny 骨架，也要重定向）。

**测试**：远黛设置 → UE5 形象 → 点 **让她笑着说一句**，有 `laugh` 动画的话她会边笑边做。也可以不开远黛直接发一个动作：
```
.venv\Scripts\python -m yuandai.ue_body send wave
```
它会打印 UE 回的情况：找没找到 YuanDai、有哪些动画、刚播了什么、是不是少了 Slot 节点。

**要点了“模拟 / 运行”（Alt+S）才播动作**。2026-11 用户反馈 UE 跑着跑着闪退、重启后还这样，怀疑是在编辑器世界里给她播动画
（或者播了骨架不对的动画），所以现在：不点模拟只找角色、回报情况，不播；骨架和她不一样的动画一律不播，设置页写“没播 xx：骨架是……要先重定向”；
脚本的每帧回调不重入（运行的代码在导入资产、弹进度条时不会再进来）。

**UE 因为它出问题时先关掉它**：在项目的 `Content\Python\` 里新建一个空文件 `yuandai_body_off.txt`，重启 UE 就不开了（删掉这个文件再重启就恢复）。
UE 崩溃的记录在项目的 `Saved\Crashes\` 最新的文件夹里（`.log` 文件最后几十行有原因）和 `Saved\Logs\项目名.log`。

## 五点八、在家里走动、按房间切镜头（整套房子）

> 2026-11 加的。房子是 `design/home/export/yuandai_home.glb`（Blender 母版导出，见 `design/home/README.md`；2026-12-09 起不跟踪进 git：由 `.github/workflows/release-home-glb.yml`（workflow_dispatch）从历史 blob 取回并传 GitHub Release `home-export-2026-09`，sha256 8720…e6209e），
> 远黛已经把它导进 `/Game/YuanDai/Home/yuandai_home`，摆进关卡 `YuanDai_Home`，6 个房间的镜头叫 `CAM_bedroom_main`、`CAM_living_main`、
> `CAM_kitchen_main`、`CAM_hall_entry`、`CAM_closet_main`、`CAM_bath_main`。
> **没在真机上验证过**（我这边没有 UE）。

远黛每秒 10 次发给 UE 的身体动作消息里，现在还带着她在家里哪儿、正往哪走（路线经过哪些门、还要走几秒）和每个房间的范围、镜头名。
`yuandai_body.py` 收到后（**只在点了“运行”或“模拟”时**，不改编辑器里的关卡）：

- 把关卡里的 `YuanDai` 挪到她该在的位置、转到该朝的方向；走路时沿着路线匀速走、朝着前面，起步前和停下后原地转身。高度不改（摆的时候放在地板上就行）。
- 走路时播 `/Game/YuanDai/Motions` 里名字以 `walk` 开头的动画（Mixamo 的 `Walking` 也认），循环到走到为止；没有就平移过去（先跑起来，动画以后补）。
- 镜头还是每个房间一台固定的，但按**看不看得到她**来挑（视锥 + 射线检测墙）：走路时现在这台还看得到她就不切，
  看不到了切到目的地房间那台（看得到的话），再不行就她所在房间那台；停下来时用她所在房间那台。
  2026-11 用户试运行：原来按“走到哪个房间”切，卧室镜头就在卧室门边，她一出门就在镜头背后，玄关、厨房的镜头也看不到门口，
  看起来像人一闪就到了。“运行”时切玩家看的镜头；“模拟”时把视口挪到镜头的位置。
  切过去的镜头会把感光片设成和 Blender 一样（36 × 20.25 毫米），视野和 Blender 的效果图一样宽。
- 凑近你说话（屏幕前）时，她面对那个房间的镜头。
- 到了地点，她在做的事是什么姿势，就**一直循环播**对应的姿势动画（坐着写东西、窝在沙发上看电视、躺着睡觉……），见下面“姿势动画”。
  配的动作（挥手、笑）会打断它，播完自动接着循环。
- 她得是“可移动”的才挪得动：关卡里她是“静态 / 固定”时，UE 不报错、直接不动（2026-11 用户试运行时就是这样：镜头会切，她不动）。
  现在运行时会自动把她改成可移动，并在回话里说一声；关卡里最好也把她（YuanDai → 细节 → 变换 → 移动性）改成“可移动”。
  挪了还是没挪动时，回话的 `problem` 里会写“挪不动她：要到……她还在……”。

**姿势动画**（放进 `/Game/YuanDai/Motions`，骨架要和她一样，名字以 `pose_` 开头）：
先找这个姿势专门的动画，没有就用同一类的通用动画，再没有就站着待机。同一个名字后面加 `_2`、`_3` 就是多放几个随机挑。

| 名字 | 什么时候播 |
|---|---|
| `pose_sit`（通用） | 所有“坐”的事，没有专门动画时：`sit_read` 看书、`sit_write` 写画、`sit_pc` 用电脑、`sit_chin` 托腮、`sit_phone` 玩手机、`sit_hug` 抱抱枕、`sit_tv` 看电视、`sit_vanity` 化妆、`sit_eat` 吃东西、`sit_tub` 浴缸边、`sit_rest` 发呆 |
| `pose_lie`（通用） | 所有“躺”的事：`lie_rest` 躺着歇、`lie_phone` 躺着玩手机、`lie_sleep` 睡觉 |
| `pose_squat`（通用） | `squat_look` 蹲着看植物 |
| `pose_stand`（通用，可以不放） | 所有“站”的事：`stand_read`、`stand_browse`、`stand_water`、`stand_tidy`、`stand_cook`、`stand_wardrobe`、`stand_mirror`、`stand_wash`、`stand_window`、`stand_stretch`；不放就是动画蓝图里的待机 |
| `pose_<姿势>` | 这个姿势专门的，例如 `pose_sit_pc`（打字）、`pose_sit_phone`（看手机）、`pose_lie_sleep`（睡着）、`pose_stand_cook`（做饭） |
| `walk`（或 Mixamo 的 `Walking`） | 走路（要“原地走”的版本：Mixamo 下载前勾 **In Place**） |

回话里 `pose` 是她现在的姿势、`playing` 是正在循环播的动画、`missing` 写着缺哪个动画该放什么名字。
坐下、躺下的位置先就是地点本身（书桌的椅子、沙发、床的中间），对不准的以后按地点微调。

**更新**：`git pull` 后再运行一次 `.venv\Scripts\python -m yuandai.ue_body install "<UE 项目目录>"`（把新的脚本复制过去），**重启 UE**。
远黛的 屏幕小世界 要开着（设置里默认开）。然后打开关卡 `YuanDai_Home`，点 **运行**（或 Alt+S 模拟）。

**看情况**：`.venv\Scripts\python -m yuandai.ue_body send wave` 打印的回话里有 `walk`：`room`（她在哪个房间）、`camera`（用的镜头）、
`spot`、`walking`、`y_sign`（坐标方向，自动认的）、`fit`（对位：用了几个镜头、平均差几厘米、房子转了多少度）、`problem`（有问题时写原因，例如关卡里没有某个镜头、镜头的位置和房子对不上）。

**对位**（2026-11-27 起）：户型图（米）怎么换成 UE 里的位置，用关卡里 6 个房间镜头（`CAM_bedroom_main` 等）在户型图里和在 UE 里的位置算出来——
缩放、旋转、平移、镜像都算。以前只假设“1 米 = 100 厘米、y 可能反过来”；用户实测她“走是走了，但是撞到窗户上，没走到隔壁”，
多半是房子导进 UE 时被转了 90°（glTF 导入常见）或挪了位置，路线整个转错了方向。某个镜头被手动挪过（调构图）会被认出来、不用它对位。
远黛用 `ue_python` 运行 `print(yuandai_body.status())` 也能看到。

**可以调的**（让远黛用 `ue_python` 运行，改了会记住，存在 `Content/Python/yuandai_body_cfg.txt`，内容是 JSON；以前是 `.json`，UE 会弹窗要把它导入成数据表，现在自动改名）：

| 情况 | 运行 |
|---|---|
| 她走路时侧着身子、倒着走 | `yuandai_body.configure(yaw_offset=0)`（默认自动：Character 蓝图 0，直接摆的骨骼网格体 -90；也可以试 90、180） |
| 她走到了房子外面 / 镜像的位置 | 先看回话里的 `fit`；镜头少于 3 个时才可能认错镜像，用 `yuandai_body.configure(y_sign=1)`（或 -1）指定 |
| 不要切镜头 / 不要走 | `yuandai_body.configure(cameras=False)` / `yuandai_body.configure(walk=False)` |
| 走路动画脚步太快 / 太慢 | `yuandai_body.configure(walk_rate=0.8)` |

“运行”时如果画面里多出一个灰色的球（UE 默认的玩家），在 世界场景设置 → 游戏模式重载 里选一个没有默认 Pawn 的游戏模式，或者让远黛处理。

## 五点九、用 GASP（Epic 的游戏动画示例）的动画

> 2026-11-17 用户已经装好 GASP（Game Animation Sample Project，Epic 免费，Fab 上下载，UE 5.4–5.8）。Mixamo 的动作被否了（不像正常人），
> 所以走路和站着的动作从 GASP 里拿：它是真人动捕，几百个动画，骨架是 UE5 的 Manny。**下面这些步骤由远黛做**，用户只在她卡住时帮忙点一下。
> 没在真机上验证过（我这边没有 UE），GASP 里资产的具体名字和文件夹以她实际看到的为准。

### 一键做完（2026-11-17 起，先用这个）

用户说不想一步步点，所以上面的 1–5 步写成了一个脚本 `yuandai/assets/ue/gasp_import.py`，用一条命令跑完：

1. 先打开 KpopGirlRyu（`YuanDai_Home` 关卡，远黛连得上 UE 的那个状态），**GASP 项目不用开**。
2. 在远黛目录里运行（两个路径换成实际的项目文件夹，就是放 `.uproject` 的那个）：

   ```
   .venv\Scripts\python -m yuandai.ue_body gasp "C:\Users\Alaxee\Documents\Unreal Projects\游戏动画示例" "C:\Users\Alaxee\Documents\Unreal Projects\KpopGirlRyu"
   ```

   - 它先把脚本装进 KpopGirlRyu 的 `Content/Python`，然后**在后台无界面地跑 GASP 项目**（`UnrealEditor-Cmd -run=pythonscript … -nullrhi`，
     不开窗口、不编译着色器；远黛 2026-11-26 在用户电脑上试过这种跑法）：按名字挑动画（往前走的循环、站着待机、站着的小动作、蹲着待机，
     优先 `M_Relaxed_*`，比 `M_Neutral_*` 放松，像在家里），连同骨架和 Manny 网格体迁移到 KpopGirlRyu。
   - 迁移的目标必须正好是 KpopGirlRyu 的 `Content` 文件夹本身；指到子文件夹（例如 `Content/YuanDai/GASP_Source`）UE 会拒绝：
     “does not appear to be a game Content folder”。
   - 然后让开着的 KpopGirlRyu 跑第 2 步：给 Manny 和她各建一个 IK Rig（`/Game/YuanDai/Retarget/IK_YD_GASP`、`IK_YD_Her`）和重定向器
     `RTG_YD_GASP_to_Her`，批量重定向，按上面的表改名放进 `/Game/YuanDai/Motions`，打开 Force Root Lock，量走路速度设 `walk_rate`，保存。
   - 原来 Motions 里的 `walk*`、`idle*`、`pose_stand*`、`pose_squat*`（Mixamo 那些）**挪到 `/Game/YuanDai/OldMotions`，不删**；
     挥手、笑这些手势不动。再跑一次会把上次这个脚本做的删掉重做。
   - 找不到 UnrealEditor.exe 时加 `--editor "C:\Program Files\Epic Games\UE_5.8\Engine\Binaries\Win64\UnrealEditor.exe"`。
3. 最后打印每一步做了什么；GASP 那边的结果也留在 `<GASP>/Saved/yuandai_gasp_report.txt`，挑了什么在 `<KpopGirlRyu>/Saved/yuandai_gasp.json`。
   **报错原文整段发回来**，按报错改脚本（没在真机上跑过，预计要来回一两次）。
4. 跑成以后点 运行，看第 6 步。

**真机记录：**
- 2026-11-27 第 1 次：GASP 那边成功，挑中 walk = `M_Relaxed_Walk_Loop_F`、站着 3 个、小动作 4 个、蹲 1 个，源网格体 `SKM_UEFN_Mannequin`，迁移 11 个包。
  她的项目那边在批量重定向报错：UE 5.8 的 `IKRetargetBatchOperation.DuplicateAndRetarget` 多了一个 `target_path`（字符串），按位置传的最后一个 `False` 落到了它上面。
  已改成按参数名传（参数名从 UE 的说明文字里读），读不出时再按位置试几种，都不行就把这个 UE 的参数说明整段打印出来。重跑同一条命令即可。

- 原版（Manny 骨架）留在 KpopGirlRyu 里它在 GASP 里原来的路径（一般是 `/Game/Characters/...`），没有挪到 `GASP_Source`。
- 迁移时只带挑中的动画、骨架和一个 Manny 网格体，不带它们的其它依赖（GASP 的动画通知会连到一大串蓝图）。如果报告里的
  `missing_after_migrate` 不是空的，或者第 2 步说加载不了，就改成连依赖一起迁。
- 第 2 步也可以单独跑（第 1 步已经做完、KpopGirlRyu 当时没开时）：远黛用 `ue_python` 运行
  `import importlib, gasp_import; importlib.reload(gasp_import); print(gasp_import.run())`。

### 手动（脚本跑不通时）

1. **拿进 KpopGirlRyu**：GASP 是一个单独的项目，不是插件。用 UE 打开 GASP 项目，在内容浏览器里找到动画所在的文件夹，
   右键 → 资产操作 → **迁移**，目标选 KpopGirlRyu 的 `Content` 文件夹。迁移会把依赖（骨架、Manny 网格体）一起带过去。
   不要把整个 GASP 项目迁过去，只要挑中的动画。
   如果她在 KpopGirlRyu 里没法打开另一个项目，就请用户打开 GASP 项目，选中文件夹做迁移这一步（右键菜单点几下）。
2. **挑哪些**（用名字搜；有女性风格的版本，名字里带 `F_` 或 Feminine 之类的，优先用它）：

   | 放进 `/Game/YuanDai/Motions` 后叫 | 在 GASP 里找 |
   |---|---|
   | `walk` | 正常速度往前走的循环（Walk + Loop + 往前 F / Fwd），不要跑、不要慢跑、不要起步和停步 |
   | `pose_stand`、`pose_stand_2`、`pose_stand_3` | 站着待机的循环（Idle + Loop），挑自然的、不夸张的 |
   | `idle_1`、`idle_2`…… | 站着的小动作：换重心、原地转头看看、短的 idle 变化（平时每 12–25 秒播一个） |
   | `pose_squat` | 蹲着待机（Crouch + Idle） |

   GASP 基本是走、跑、蹲、翻越这些移动动作，**大概没有坐、躺、玩手机、做饭**；这些姿势现在会退回站着待机（回话的 `missing` 会列出来），以后另找来源。
3. **重定向到 Ryu**（Ryu 是 UE4 的 `UE4_Mannequin_Skeleton`，GASP 是 UE5 Manny）：在内容浏览器里选中这些动画 → 右键 → **重定向动画**，
   源用 Manny，目标用 Ryu 的网格体（`SK_RYU_LINGERIE`），UE 5.8 会自动生成两边的 IK Rig 和重定向器。导出到 `/Game/YuanDai/Motions`，再按上表改名。
   **原版（Manny 骨架的）留一份**，放 `/Game/YuanDai/GASP_Source`：以后换成 MetaHuman，它的身体骨架就是 UE5 那套，原版直接拿来用或者再重定向一次，比从 Ryu 版转更干净。
4. **锁住根骨骼**：GASP 的动画是根运动（人会真的往前走）。远黛的代码自己挪她的位置，所以每个重定向后的动画要打开 资产详情 → 根运动 →
   **Force Root Lock**（强制根锁定）并保存，不然走路时她会往前滑一段再弹回来。
5. **走路的速度对上**：远黛家里走路按每秒 1.1 米算。量一下原版 `walk` 一个循环往前走了多少厘米、多长时间，算出它的速度 v（厘米/秒），
   运行 `yuandai_body.configure(walk_rate=110/v)`（例如 v=150 就是 0.73），脚步就不会打滑。
6. **试**：点 运行，跟用户确认：她从一个房间走到另一个房间时是在迈步走（不是平移）、镜头跟着她、到了以后站着时有自然的呼吸和小动作。
   `print(yuandai_body.status())` 看 `playing` 和 `missing`。

## 六、可以调的（远黛设置 → UE5 形象 → 连接设置）

| 设置 | 默认 | 什么时候改 |
|---|---|---|
| UE 所在电脑的地址 | `127.0.0.1` | UE 装在另一台电脑上时，填那台电脑的局域网 IP（那台电脑的防火墙要允许 UDP 11111） |
| 端口 | `11111` | 一般不改（Live Link Face 的默认端口） |
| 身体动作的端口 | `11112` | 一般不改；改了的话 UE 里 `Content/Python/yuandai_body.py` 开头的 `PORT` 也要改 |
| 在 UE 里显示的名字 | `YuanDai` | 想换名字时改，UE 里第 3 步也要选新名字 |
| 嘴型往后挪多少毫秒 | `80` | 语音通话时嘴比声音快就调大，比声音慢就调小（耳机和外放的延迟不一样） |
| 头的动作幅度 | `1` | 头的方向反了、动得太多就调小；`0` = 头不动 |

## 排查

| 现象 | 检查 |
|---|---|
| 远黛设置里显示“发不出去” / “地址不对” | 地址写错了；本机就填 `127.0.0.1` |
| 远黛显示在发，但 UE 的 Live Link 窗口里没有 YuanDai | 1. 插件 **Apple ARKit Face Support** 和 **Live Link** 都开了、重启过 UE；2. 端口是 11111；3. 别的程序（例如 iPhone 的 Live Link Face 测试工具、`python -m yuandai.face listen`）没占着 11111；4. 关掉 UE 再开一次 |
| Live Link 里有 YuanDai，但脸不动 | 第 3 步的 **Use ARKit Face** 没勾，或者 Subj 没选 YuanDai；在 **模拟/运行** 状态下看；“处于后台时占用较少 CPU”没取消时，切走 UE 窗口就不动 |
| 脸在动但头往反方向转、转太多 | 把“头的动作幅度”调小或调成 0，告诉我，我改方向 |
| 嘴和声音对不上 | 调“嘴型往后挪多少毫秒”，每次 ±50 试 |
| 想确认远黛到底有没有发 | 先关掉 UE，在远黛目录里运行 `.venv\Scripts\python -m yuandai.face listen`，会每半秒打印一次收到的张嘴、眨眼、笑、头的数值 |
| 想不开远黛、只测 UE 那边 | 运行 `.venv\Scripts\python -m yuandai.face demo`，给 UE 发 8 秒“笑着说一句话” |
| 重启 UE 后又回到原来的关卡，导入的房间“不见了” | 没设启动地图：内容浏览器里双击打开房间关卡（如 `YuanDai_Bedroom`）；项目设置 → 地图和模式 → **编辑器开始地图** 和 **游戏默认地图** 都选它 |
| 打开关卡提示“使用 Nanite 资产需要 Shader Model 6（SM6）” | 项目设置 → 平台 → Windows → **默认 RHI** 选 DirectX 12，**D3D12 目标着色器格式** 勾 **SM6** → 重启 UE（第一次要编译着色器，可能要等十几分钟以上） |
| 身体动作：设置页写“UE 那边还没回话” | 没装 `yuandai_body.py` 或装完没重启 UE；UE 日志里搜“[远黛]”；Python Editor Script Plugin 没开 |
| 身体动作：“没找到叫 YuanDai 的角色” | 关卡大纲里她的名字不是 YuanDai：改名，或改 `yuandai_body.py` 开头的 `ACTOR` |
| 身体动作：显示“刚播：……”但她不动 | 动画蓝图里少了 Slot 'DefaultSlot'（五点七第 2 步），或者动画骨架不对（没重定向） |

## 技术说明

- **协议**：iPhone 应用 Live Link Face 的 UDP 格式（UE 源码 `AppleARKitLiveLinkSource.cpp`，开源实现 PyLiveLinkFace、
  Live-Link-Face-iPhone-App-Deserialization 都是同一格式）：`uint8 版本 6 | int32 长度 + 设备 id | int32 长度 + 主体名 |
  int32 帧号, float 子帧, int32 帧率分子, int32 分母 | uint8 数量 61 | 61 个 float`，网络字节序。
  61 个数 = ARKit 的 52 个表情（0–1）+ 头的 yaw/pitch/roll + 左右眼的 yaw/pitch/roll。
- **口型（语音）**：`AudioTap` 放在 Pipecat 播放端后面。播放端把一段声音真正发出去以后才往下传，所以收到时就是“刚说出这一段”；
  被打断后没播的声音不会来，嘴自然就停了。每 10 毫秒算音量（相对最近的最大音量，每秒降 6 dB，适应不同朗读服务的音量）和过零率
  （高 = 嘶嘶声）；音量从低到高时算一个新音节，随机换 a/e/i/o/u 五种嘴型之一。浏览器播放的缓冲让你听到的比发出去的晚一点，
  所以嘴型默认往后挪 80 毫秒（可调）。
- **口型（打字聊天）**：汉字、假名、韩文一个字一个音节，英文按元音数，逗号、句号处停顿；每个音节前 70% 张合、后 30% 闭着。
- **状态**：语音通话的事件（`voice_state`：hearing / listening / thinking / speaking，`done` 带动作，`call_ended`）和屏幕小世界收到的是同一份；
  打字聊天在 `/api/chat` 开始时“在想”、出回答时“说话 + 动作”；屏幕小世界的状态变化通过 `WorldHub.on_state` 传过来（关着时不跟）。
- **屏幕小世界关着、UE5 形象开着**时，系统提示里也告诉她可以配【动作：X】（没有“凑近”）；两个都关着时不提。
- **平滑**：嘴 0.045 秒、视线 0.06 秒、表情 0.22 秒、头 0.35 秒；眨眼不平滑（不然眨完眼会慢慢才睁开）。
- **测试**：`tests/test_face.py`（包格式按开源解析器独立再解析一遍；平时眨眼次数、睁眼时间、嘴闭着、头和视线微动；打字回答一张一合、说完合上；
  音节按字和标点；真实声音一张一合、声音停了 0.1 秒多就合上；嘴型延迟；嘶嘶声嘴扁；在想/专心听/挂断；想得久了会低头；5 个动作的表情和消失；
  语音里动作保持的时间；小世界里做自己的事看着别处、睡着闭眼、叫她转过来；头的幅度为 0 时头不动；数值范围；发送线程每秒约 60 个包、
  地址错误；设置接口（默认值、清理名字、截到范围、存盘重启后接着发、关掉就停）；聊天驱动脸、只开 UE5 形象时提示里有动作；
  小世界状态传给脸、关掉后不跟；设置页有这一块）。`tests/test_voice.py` 的整条语音管道测试里，合成出来的每一段声音都到了脸这边。

## 未验证

**我这边没有 Windows 和 UE，下面这些只能在你的电脑上确认：**

- 身体动作（五点七）：UE 5.8 的 Python 里这些函数是否都还在、名字没变：`register_slate_post_tick_callback`、
  `UnrealEditorSubsystem.get_game_world / get_editor_world`、`GameplayStatics.get_all_actors_of_class`、
  `SkeletalMeshComponent.set_update_animation_in_editor`、`AnimInstance.play_slot_animation_as_dynamic_montage /
  is_any_montage_playing / is_slot_active`；`init_unreal.py` 会不会在启动时自动运行。出错时设置页和 UE 日志（搜“[远黛]”）里会写原因。

- UE 5.8 里 Apple ARKit Face Support 插件是否还叫这个名字、是否自动在 11111 端口收包；组装出来的 MetaHuman 细节面板里是否还有 ARKit Face Subj / Use ARKit Face。
- 头的转动在 MetaHuman 上的方向和幅度（正负号、单位）。
- 口型看起来自不自然、和声音差多少毫秒；表情的幅度合不合适（这些数值都是按 ARKit 的含义估的，没对着真的 MetaHuman 调过）。
- RX 9060 XT 上的帧率。

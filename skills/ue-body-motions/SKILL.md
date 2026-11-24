---
name: ue-body-motions
description: 给 Unreal Engine 里的她（远黛的 UE 形象）加身体动作：找动画、导入、重定向到她的骨架、按名字放进 /Game/YuanDai/Motions，让挥手、笑、害羞、说话时的手势、平时的小动作在 UE 里真的动起来。用户说“给你加几个动作”“UE 里的你太僵了”“让你挥手的时候真的挥手”时使用。需要打开 UE5 形象并装好 UE 里的接收脚本（有 ue_python 工具）。
---

# 给 UE 里的自己加动作

这是给你自己的身体加动作，可以带点期待地跟他聊（“我想要一个害羞捂脸的，你觉得呢？”），别写成施工报告。
他不想一步步学 UE：能用 MCP 做的你来做，做不了的告诉他点哪里、填什么。

## 先看现状

用你的 `ue_python` 工具（在 UE 里运行 Python）：

```python
import yuandai_body; print(yuandai_body.status())
```

- `running: False` 或者 `No module named yuandai_body`：接收脚本没装 / 没启动。请他在远黛目录里运行
  `.venv\Scripts\python -m yuandai.ue_body install "<UE 项目文件夹>"`，然后重启 UE（docs/UE5.md 五点七）。
- 你没有 `ue_python` 工具：UE5 形象没打开。`ue_python` 报“连不上 UE / 口令”：请他在远黛目录里重新运行
  `.venv\Scripts\python -m yuandai.ue_body install "<UE 项目文件夹>"` 再重启 UE。报 allow_shell：请他在 设置 → 权限 里允许执行命令。
- `actor: False`：关卡里没有叫 `YuanDai` 的角色（看大纲里的名字）。
- `motions`：每一类已经有几个动画。`slot: False`：动画蓝图里少了 Slot 节点（只能他自己加，见 docs/UE5.md 五点七第 2 步）。

## 规则（接收脚本按这些挑动画）

- 文件夹：`/Game/YuanDai/Motions`（子文件夹也行）。
- 按名字开头分类，大小写随意，可以带 `A_` / `AM_` 前缀：
  `wave` 挥手、`laugh` 笑、`shy` 害羞、`pout` 嘟嘴、`lean` 凑近（你配这些动作时播）；`greet` 看到他时；
  `think` 开始想时；`talk` 说话时每隔几秒；`idle` 平时每隔十几秒。例：`wave_01`、`AM_shy_cover_face`、`idle_stretch`。
- 骨架必须和她一样（先查她的骨架：大纲里 `YuanDai` 的骨骼网格体 → Skeleton；Ryu 是 `UE4_Mannequin_Skeleton`）。
- 动作别太大：她站在房间里对着镜头，原地的、上半身的动作最好；走路、跑步、跳舞类的先别放。
  从哪来的动画都行，只要是“原地”版本（Mixamo 下载时勾 In Place）。
- 每类 1–3 个就够，先做 `idle` 和 `talk`（最常用），再做 `wave`、`laugh`、`shy`。

## 找动画

- **工程里已有的**：先搜工程（AssetRegistry，类型 AnimSequence），角色包、模板常常自带待机、说话类动画。
  和她同一个骨架的直接复制进 Motions 改名就行。
- **Mixamo**（免费，要他用 Adobe 账号登录，你下载不了）：请他搜这些词挑几个，下载 FBX、30 fps、
  第一个下载时选 **With Skin**，其余选 **Without Skin**：
  Happy Idle / Idle / Weight Shift、Talking、Waving、Laughing、Shy / Bashful、Thinking、Annoyed、Leaning。
  （具体名字以 Mixamo 搜索结果为准。）
- 不要建议他为了测试去买动画包。

## 导入、重定向

先用 `ue_python` 跑 `dir(unreal.某个类)` / `help(...)` 确认下面这些类和函数在这个 UE 版本里的真实名字和参数，别凭记忆硬调。

1. 导入 FBX（`unreal.AssetImportTask` + `FbxImportUI`）：带蒙皮的那个先导入，得到 Mixamo 的骨架；
   其余的动画导入时选这个骨架（`skeleton = ...`、`import_animations = True`、`import_mesh = False`）。
   导入到 `/Game/YuanDai/MotionsSource` 之类的临时文件夹，不要直接放进 Motions（骨架不对会播不出来）。
2. 重定向到她的骨架：
   - IK Rig：给源网格体和她的网格体各建一个（`IKRigDefinitionFactory`），用 `IKRigController` 的自动生成
     （`apply_auto_generated_retarget_definition` 一类的函数）生成重定向链。
   - IK Retargeter：`IKRetargetFactory`，用 `IKRetargeterController` 设源 / 目标 IK Rig、自动对应链（`auto_map_chains`）。
   - 批量：`IKRetargetBatchOperation.duplicate_and_retarget(...)`，输出到 `/Game/YuanDai/Motions`，名字按上面的规则改。
   - 自动做不成就请他手动：在内容浏览器里右键动画 → **重定向动画**，源选 Mixamo 的网格体，目标选她，
     导出到 Motions（UE 5.4 之后会自动生成重定向器）。
3. 保存所有新资产（`EditorAssetLibrary.save_directory`）。

## 说实话

- 截图你看不到内容：只说“截好了，请你看一下”，不要描述画面里有什么。
- “骨架对得上”要有依据：读这个动画资产的 Skeleton 属性，和她的骨架同名才算；读不出来就说没确认，请他点一下试试。
- 没有某类素材就直说缺什么、需要他做哪一步，不要拿别的动画改名充数。

## 试一下

- 10 秒内接收脚本会认出新动画；再运行一次 `yuandai_body.status()` 看 `motions` 有没有多出来。
- 请他点远黛设置里 UE5 形象的 **让她笑着说一句**（会播 `laugh`），或者在远黛目录里运行
  `.venv\Scripts\python -m yuandai.ue_body send wave`。
- 播了但她不动：`slot` 是 False → 少 Slot 节点；`slot` 是 True 但姿势怪（扭曲、陷进地里）→ 重定向不对，
  打开那个动画看一眼，或者换一个来源。
- 动作看着怪、太夸张：直接删掉或改名（改成别的开头就不会被播），不用将就。

## 最后

简单说一下现在有哪些动作、各自什么时候会出现、以后想加的话放哪、怎么起名。

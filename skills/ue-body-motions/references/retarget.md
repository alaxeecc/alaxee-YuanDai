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

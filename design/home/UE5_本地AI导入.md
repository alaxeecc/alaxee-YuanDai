# 给本地 AI：在独立 UE5 工程中导入远黛的家

## 用户可以直接发给本地 AI

> 请读取远黛仓库当前分支的 `design/home/UE5_本地AI导入.md`，按其中的步骤，在我电脑的**新建独立测试工程**中导入全屋 GLB、配置基础预览灯光并让我能在 UE 编辑器中查看。不要修改或覆盖我的已有工程和关卡，不要删除任何文件。完成后给我工程路径、关卡位置、截图和导入报告；若无法看到画面或某项没验证，请明确说明，不要声称已通过。

当前文件在 GitHub 分支 `arena/cd1817db-alaxee-yuandai`。如果本机现有仓库不在该分支或有未提交改动，**不要切换或覆盖它**；可在用户允许的独立目录克隆该分支。仓库是私有的，本机访问失败时请用户通过正常 GitHub 登录方式恢复访问，不要索取或记录密码、令牌、验证码。

## 目标与限制

- 输入为 `design/home/export/yuandai_home_web.glb`，SHA-256 必须为 `fec2e5ebeca81683448172d4e148e30ca8174afbe4b7315abefa5cc935274808`。这是当前六房**低保真样机**，不是重构成品；与用户的旧 UE 工程中可能存在的其他房间无关。
- 新建一个独立 UE 工程，使用 Interchange 的**场景导入**，让模型层级和变换有机会保留；不要只导入零散 Static Mesh 然后当作全屋完成。脚本加一盏基础天光和方向光用于预览，不声称重建 Blender 的照明。
- Blender 程序材质、粒子毛发、区域光、网页自有灯光与镜面不能假设随 GLB 导入；相机、景观、坐标、缩放和透明材质也必须在 UE 里检查。当前沙箱没有 UE，**脚本尚未在任何真实 UE 版本实测**；API 或插件不兼容必须如实记录。
- 不碰用户现有工程、关卡或资产；不运行来源不明的脚本，不索取账号/密钥。不要上传用户本地工程、截图或日志到网络。禁止把本机 MCP、Python 执行接口暴露到局域网或公网。安装引擎或插件前先告知用户所需空间与变更并取得许可。

## 1. 检查本机，不改已有工程

1. 确认仓库上述分支及 GLB 存在；用 `git rev-parse HEAD`、`git status --short` 记录来源，不修改用户现有工作树。如果模型不存在或哈希不一致，停止并先解决文件来源，不能绕过检查。
2. 检查用户已安装的 **UE5** 编辑器版本和路径，以及可用于运行标准 Python 3 的环境；版本按真实安装结果填写，如 `5.5`。不要假定 `docs/UE5.md` 里列出的旧硬件或版本就是用户当前环境。若引擎未安装、无法确定版本或项目关联不可用，说明情况后再问用户，不要自行下载大型引擎。
3. 在仓库之外、现有工程之外选择一个**不存在的全新目录**，例如 `D:\\Unreal Projects\\YuanDaiHomeReview_日期时间`；父目录需要事先存在。新目录名不可与任何已有文件或目录相同。本脚本会拒绝已有目录、仓库内目录以及已有 `.uproject` 的子目录。不要删除、重命名现有工程来让它通过。

## 2. 创建隔离项目

在仓库根目录，使用本机 Python（把示例路径和版本替换为实际值）：

```powershell
python design/home/ue_review/prepare_project.py `
  --project-dir 'D:\Unreal Projects\YuanDaiHomeReview_20261207_120000' `
  --glb 'D:\path\to\alaxee-YuanDai\design\home\export\yuandai_home_web.glb' `
  --engine-association 5.5
```

脚本校验 GLB 摘要、创建全新目录、`.uproject` 和标记文件；配置启用 `PythonScriptPlugin` 与 `EditorScriptingUtilities`。失败时不要手动篡改标记或哈希；请定位错误。若目录创建中途失败，保留并报告，不要自动删除；重试使用另一个全新目录。

## 3. 打开引擎并导入

1. 用第 1 步检查到的 UE 编辑器，**图形界面方式**打开刚生成的 `YuanDaiHomeReview.uproject`。这一步只对独立项目有效。首次打开允许工程生成缓存；不要以命令行模式立即退出，不要用用户已有项目打开脚本。
2. 检查 Python Editor Script、Editor Scripting Utilities、Interchange 及当前版本对应的 glTF 翻译器是否可用；若项目提示插件启用/重启，只在这个独立项目中操作。插件名称和默认状态因版本不同，不能假设旧版的 `glTF Importer` 就足够；Interchange 无法识别 GLB 时停止，记录引擎版本及 Output Log。
3. 在**编辑器内**运行仓库的 `design/home/ue_review/import_home.py`，不是普通系统 Python。优先使用本地 AI 已有的、经用户许可的 UE Python 执行工具；若使用 `ue_python`，只连接用户的本机接口，不调整鉴权或监听范围。也可通过 UE 的 Python 控制台/Execute Python Script 功能执行。对存在空格的 Windows 路径使用正确转义，例如：

   ```python
   import runpy
   runpy.run_path(r'D:\path\to\alaxee-YuanDai\design\home\ue_review\import_home.py', run_name='__main__')
   ```

   这里的路径只是例子；由 AI 换成实际仓库路径，不要让用户猜。如果本地 AI 无法运行 UE Python、也没有可靠的界面自动化，不要假装已执行，告诉用户具体阻碍。运行前再次核对编辑器打开的是生成的独立项目。脚本创建新关卡时 UE 会关闭当前关卡而不保存，因此**只能在刚创建的独立工程中运行**。
4. 脚本使用 `InterchangeManager.import_scene` 导入，随后检查至少存在 Mesh 组件和资产，添加两盏基础预览灯，保存 `/Game/YuanDaiHomeReview/ReviewLevel` 和 `/Game/YuanDaiHomeReview/Imported`，生成项目内 `Saved/YuanDaiHomeReview/import_report.json`。`imported_pending_visual_validation` 只表示自动检查和保存完成，**不是画面、层级或碰撞验收通过**。打开关卡并核对模型的实际组装后，才可说“导入成功”。
5. 脚本一次性锁定新工程；失败或中断后保留日志和部分项目，不得删除锁、覆盖已有内容或在同一工程强行重试。要重新尝试就建立另一个新的隔离项目。某些版本的 Interchange 异步行为可能与 API 文档不同；如果 API 返回但模型尚未出现，请记录并等待编辑器/导入任务确实完成后再检查，禁止将空场景报告为成功。

## 4. 在实际 UE 窗口检查并交付

- 在 **Lit** 视口中观察，先确保模型真正进入关卡、不是只存在内容浏览器。检查卧室、客厅、厨房、浴室、玄关、衣帽间；至少截图卧室、客厅及浴缸窗边，必要时加全屋俯视。若导入相机可用则检查并使用，否则手动导航，不要声称相机已正确导入。
- 对比户型：窗外朝东、卧室在客厅南侧、床头靠北墙、浴缸临窗；核查单位/比例、墙与家具位置、窗景、主要粉白材质、透明玻璃/纱帘、地板。缺失或错误要记下来，不要凭对象数声称层级正确。导入时可能耗时并编译着色器，等待完成后再截图。
- 如果场景过暗、过曝、窗景缺失或粉白材质错误，可在**测试工程**中做最小限度的预览灯光与曝光调整并记录具体值；不承诺复刻 Blender，也不要覆盖源 GLB。截图时分清导入原样与调整后。材质修复需要另行评估，不能掩盖缺失并声称完全一致。
- 给用户：引擎版本、项目和关卡路径、能否打开、UE 截图、导入报告路径、模型摘要、材质/窗景/相机问题、哪些项没验证。若 AI 不能读取 UE 视口或截图，明确说未能视觉验证；不要把进程退出码、对象计数或日志当成真实画面。
- UE 角色、导航、坐卧、物理碰撞、性能和 UE 最终画质本次均**未完成**。导入只是基线，完整检查见 `UE5_验收.md`。

## 出错时

- 引擎找不到或工程关联失败：检查安装版本与 `.uproject` 的版本关联；不自行安装/升级引擎。
- `unreal` 模块或 Python 控制台不可用：确认在 UE 编辑器内部执行、项目插件启用且重启；系统 Python 中不能直接导入 `unreal`。
- 缺 `InterchangeManager` 或没有 glTF translator：确认此版本相关插件；不要退化为导入单个 Static Mesh 并谎称场景已组装。若 Python 场景导入不支持，可在**另一个新测试项目**中让本地 AI 尝试 UE 菜单 `File → Import Into Level`，选择 GLB 和新目标目录；导入完成后仍按上面步骤检查并记录，这条 GUI 回退不经过本脚本的自动报告。
- `import_scene` 报错、资产未出现、保存失败：查看新测试项目 `Saved/Logs` 和脚本报告；不要删除锁或在已有资产上重复执行。若报错发生在项目校验或创建报告之前，报告文件可能不存在，需保留编辑器 Output Log。未经确认不要删除工程。
- 外部截图不可用或环境无 GUI：如实报告未看到画面，不能宣称完成；建议在有图形会话的本地 UE 编辑器中执行。

## 工程参考

Epic 文档：[glTF 场景导入](https://dev.epicgames.com/documentation/unreal-engine/importing-gltf-files-into-unreal-engine)、[InterchangeManager Python API](https://dev.epicgames.com/documentation/en-us/unreal-engine/python-api/class/InterchangeManager?application_version=5.7)。不同版本可用 API 和插件需以实际安装为准；自动脚本尚未通过 UE 真机验证。

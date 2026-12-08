# ComfyUI 工作流

> 这套流程他已经在自己的机器上跑通过一次（2026-11-17，`D:\AData\ComfyUI_windows_portable`），结果是个胸像（头+发髻+脖子+一截肩膀）。
> 本文件是流程说明；**工作流 JSON 不在仓库里**（他机器上有，导出后再放进来，见下）。

## 已跑通的流程（Hunyuan3D 2.0 多视角 2mv）

1. ComfyUI → 工作流 → 浏览模板 → 搜 **Hunyuan3D** → 选 **2.0 多视角（2mv）**。只用标「舒适」的自带节点；带「合作伙伴 / Tencent」的付费云端接口不用。
2. 四张图按下面放进四个「加载图像」节点：

| 节点格 | 图 |
|---|---|
| front | `../look/model/head_front_final.jpg` |
| left | `../look/model/head_left.jpg` |
| back | `../look/model/head_back.jpg` |
| right | `../look/model/head_right.jpg` |

3. 运行。输出 glb 在 `ComfyUI/output/mesh/`，取最新。
4. AMD 显卡能不能跑更细的：octree 分辨率 256 → 384 / 512（「VAE 解码（混元3D）」节点），眼睛会更好一些但更慢。实测要他机器上跑。
5. glb 交给 UE 5.8：导入 → 缩放（头顶到下巴约 23 cm）→ MetaHuman Identity（`MHI_YuanDai`）→ Track Markers（重点拖眼角/上下眼皮/嘴角/上下唇线/下巴下颌线）→ Solve → `MHC_YuanDai` Conform From Identity。**这几步他要在 UE 里点，远黛不替他点。**

## 要从他的机器导出的东西

在他的电脑上（PowerShell）：

```powershell
copy "D:\AData\ComfyUI_windows_portable\ComfyUI\user\default\workflows\*Hunyuan*.json" "<仓库>\design\yuandai\appearance\workflows\"
```

（名字不确定就先 `dir "D:\AData\ComfyUI_windows_portable\ComfyUI\user\default\workflows"` 看一眼。）

放进来以后：JSON 是纯文本，可以进 git（每文件一般几十 KB，不大）。

## 规矩

- 工作流 JSON 里**不能带 API Key / 节点凭证**（模板节点本来不带，保存前肉眼扫一眼）。
- 出的 glb、贴图、渲染图不进本仓库（进 visual-lab 的 `mesh/` / `renders/`）。

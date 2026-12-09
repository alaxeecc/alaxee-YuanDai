# 模型清单（MANIFEST）

> **权重文件不进任何 git 仓库。** GitHub 单文件 100MB 硬限制，而且仓库会永远变胖。
> 权重的去处：`alaxeecc/yuandai-visual-lab` 的 **Releases**（或本机磁盘）；这里只记清单。
> 填写格式：`| 用途 | 名称/版本 | 来源 | 许可证 | sha256 / 大小 | 备注 |`

| 用途 | 名称/版本 | 来源 | 许可证 | sha256 / 大小 | 备注 |
|---|---|---|---|---|---|
| 生图·免费云端 | Kolors（快手可图，Kwai-Kolors/Kolors） | 硅基流动 api.siliconflow.cn | 快手开源许可 | —（云端，不下发） | 走 `yuandai/painter.py`；需实名+余额非负；2026-11 起在用（画她自己的画） |
| 生图·免费云端 | Qwen-Image（通义千问画图） | 魔搭 modelscope.cn | Apache-2.0 | —（云端，不下发） | 硅基流动 401/402/403/429/5xx 时自动换；排队会慢 |
| 3D·本机 | Hunyuan3D 2.0（混元3D） | ComfyUI 自带模板（只用标「舒适」的节点） | Tencent Hunyuan 3D 开源许可 | 本机模型文件在 `D:\AData\ComfyUI_windows_portable\ComfyUI\models\`，待他提供文件名与 sha256 | 2026-11-17 跑通过一次（胸像 glb）；RX 9060 XT 16GB 能跑；带「合作伙伴/Tencent」云端节点不用 |
| 数字人·本机 | MetaHuman（UE 5.8） | Epic Games Launcher | Epic EULA（MetaHuman 产出物的使用条款以 Epic 规定为准） | —（引擎内资产） | 脸套 `MHC_YuanDai` ← `MHI_YuanDai`（From Identity）；身体靠 Body 滑块调 A 方向 |
| LoRA·角色固定脸 | （未训练） | — | — | — | **训练素材只能是生成图**；真人照片一张也不能用。要训先问他 |

## 规矩

- 任何模型进清单前，必须写清楚**许可证**；不确定的不写进来，先查再记。
- Kolors/Qwen-Image 的 ToS 有内容审核——描述被拦下不换模型（换了也一样），原话见 `docs/DRAWING.md`。
- 模型**不**进 `yuandai-visual-lab` 的 git；要不要放 Releases，由他定（形象是他私人财产，可能只定档展示、不发权重）。

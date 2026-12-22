# 远黛 KR1 素材集审计与修复报告

> 日期：2026-12-22  
> 范围：`design/yuandai/look/lora_dataset/` 当前目录、原始输入、25 张封闭集、候选图、字幕、`lora_dataset.zip` 与相关记录。  
> 结论性质：本报告是整理和修复收据，不替代主人对候选图的最终拍板。

## 结论先行

- **封闭集仍是 25 对 JPG/TXT，成员没有增删。** 其中 3 张现有根图（`cand_03`、`cand_36`、`t_kr1_side`）做了确定性的痣位修复；另外 5 张 12-09 已定稿但工作区缺失的图（`cand_27/29/41/57/60`）从旧 ZIP 恢复后做了同类修复。8 张修复前原片均保存在 `lora_dataset/_attic/retouch_originals/`。
- **8 张新 Meta WebP 的脸型/妆面/肤色生成修复没有直接进封闭集。** Qwen image edit 结果经过第二轮非生成式校色后，作为 `candidates/yd_cand_retouch_*.jpg` 待审；另有 1 张新 3/4 图和 2 张 Qwen PNG 转换图，共 **11 对候选**，均未自动升级为训练素材。
- 8 组局部脸颊/颈部手工 Lab 抽样显示：**8/8 修复稿的脸颊红度下降，脸颊与颈部的红度差全部收窄**；第二轮确定性校色后，脸颊/颈部对 KR1 锚点的平均 ΔE76 从 `6.30 / 2.78` 降到 `1.69 / 1.17`。校色只作用于皮肤几何掩膜内，掩膜外像素改动为 0，单通道最大改动 ≤9；照片仍待视觉拍板。
- 当前目录内**没有可接受的身材照/全身底图**。因为身材标准尚未确定，本轮没有沿用旧 PROFILE/PREFERENCES 中的身材数字，也没有继续生成或把旧尝试放进素材集。
- `lora_dataset.zip` **没有重打包**，SHA-256 仍为 `09f8c85fc5ab07e7359adcb7b56eab90251fca4b71ef5e15f50f86e21f5fea70`；它是 12-09 的旧快照，含完整 25 对，但含的是 8 张修复前原片，不含本轮候选。没有训练、没有 commit、没有 push。

## 1. 审计对象与最终目录

### 1.1 当前封闭集（根目录 25 对）

根目录只保留训练封闭集：同名 `.jpg` + `.txt` 共 25 对，没有把候选混入根目录。

```text
pick_kr_1_face       front_kr_1_face       t_kr1_34_face        t_kr1_side_face
cand_03_face         cand_04_face         cand_05_face         cand_23_face
cand_24_face         cand_26_face         cand_27_face         cand_29_face
cand_34_face         cand_35_face         cand_36_face         cand_37_face
cand_41_face         cand_42_face         cand_44_face         cand_45_face
cand_49_face         cand_53_face         cand_54_face         cand_57_face
cand_60_face
```

根目录的 25 个字幕内容逐行保持原封闭集/HEAD 内容；磁盘工作区按项目属性是 CRLF，而旧 ZIP 与 Git 对象是 LF，**是换行符差异，不是字幕内容被改坏**。

### 1.2 修复后的根图

| 图 | 处理 | 结果 |
|---|---|---|
| `cand_03_face.jpg` | 确定性修复痣位：去掉错误暗点，按嘴角几何规则补右脸嘴角下方痣 | 保留在根目录；原片进 `_attic/retouch_originals/` |
| `cand_36_face.jpg` | 去掉错误暗点；没有改变构图、脸型或服装 | 保留在根目录；原片进 `_attic/retouch_originals/` |
| `t_kr1_side_face.jpg` | 去掉侧脸上错误暗点 | 保留在根目录；原片进 `_attic/retouch_originals/` |
| `cand_27_face.jpg` | 从旧 ZIP 恢复，再去掉脸上游离暗点 | 保留在根目录；原片进 `_attic/retouch_originals/` |
| `cand_29_face.jpg` | 从旧 ZIP 恢复；去掉错误脸颊点，按嘴角规则补右脸嘴角下方痣 | 保留在根目录；原片进 `_attic/retouch_originals/` |
| `cand_41_face.jpg` | 从旧 ZIP 恢复，再去掉错误游离暗点；原有较浅的嘴角下方痣保留 | 保留在根目录；原片进 `_attic/retouch_originals/` |
| `cand_57_face.jpg` | 从旧 ZIP 恢复，再去掉错误游离暗点 | 保留在根目录；原片进 `_attic/retouch_originals/` |
| `cand_60_face.jpg` | 从旧 ZIP 恢复；去掉错误脸颊点，按嘴角规则补右脸嘴角下方痣 | 保留在根目录；原片进 `_attic/retouch_originals/` |

其余 17 张根图未重生成、未换脸，仅保留 12-09 已拍板的版本。根图里仍可看到部分旧图的粉色眼妆/腮红或较圆脸型，这些属于已有封闭集成员，本轮没有把“修复瑕疵”和“重新选集”混在一起。

### 1.3 根目录逐张审计清单

| 图 | 状态 | 本轮判断 |
|---|---|---|
| `pick_kr_1_face` | 锚点，未改 | KR1 主脸参考，保留 |
| `front_kr_1_face` | 锚点，未改 | 正面一致性参考，保留 |
| `t_kr1_34_face` | 锚点，未改 | 3/4 参考，保留；本轮脸颊抽样有效，但颈部框误落背景/衣物，不用该颈部值做肤色结论 |
| `t_kr1_side_face` | 已修复 | 侧脸错误暗点清除，保留 |
| `cand_03_face` | 已修复 | 痣位清理并补齐，保留 |
| `cand_04_face` | 未改 | 既有封闭集版本，保留 |
| `cand_05_face` | 未改 | 既有封闭集版本，保留 |
| `cand_23_face` | 未改 | 窗边白衬衫场景，保留 |
| `cand_24_face` | 未改 | 正脸白衬衫场景，保留 |
| `cand_26_face` | 未改 | 藏青开衫场景，保留 |
| `cand_27_face` | 恢复并已修复 | 游离暗点清除，保留 |
| `cand_29_face` | 恢复并已修复 | 错误脸颊点清除、嘴角下方痣补齐，保留 |
| `cand_34_face` | 未改 | 淡粉棚拍，保留；不把本轮候选自动替换进来 |
| `cand_35_face` | 未改 | 淡粉棚拍，保留；不把本轮候选自动替换进来 |
| `cand_36_face` | 已修复 | 错误暗点清除，保留 |
| `cand_37_face` | 未改 | 米白针织/窗光，保留 |
| `cand_41_face` | 恢复并已修复 | 错误暗点清除，原有浅痣保留，保留 |
| `cand_42_face` | 未改 | 暗光暖调独立档，保留 |
| `cand_44_face` | 未改 | 右侧脸，保留；与 KR1 侧脸对照可用 |
| `cand_45_face` | 未改 | 露齿笑，保留 |
| `cand_49_face` | 未改 | 半扎发变体，保留 |
| `cand_53_face` | 未改 | 低马尾/白 T 变体，保留 |
| `cand_54_face` | 未改 | 眨眼开怀笑，保留 |
| `cand_57_face` | 恢复并已修复 | 游离暗点清除，保留 |
| `cand_60_face` | 恢复并已修复 | 错误脸颊点清除、嘴角下方痣补齐，保留 |

## 2. 候选目录：11 对，全部待审

候选都放在 `lora_dataset/candidates/`，没有进入根目录，也没有改写封闭集名单。

| 候选 | 来源/内容 | 审计判断 |
|---|---|---|
| `yd_cand_retouch_0b662085` | Qwen 修复 + 确定性校色；左向侧脸、粉色棚拍 | 脸型/粉底红晕改善，肤色已按侧脸锚点校正；待视觉拍板 |
| `yd_cand_retouch_5ca9805a` | Qwen 修复 + 确定性校色；正面、闭唇微笑 | 脸颊/颈部色差收窄；待视觉拍板 |
| `yd_cand_retouch_7509551c` | Qwen 修复 + 确定性校色；低头、看书 | 红度明显下降，脸型较接近锚点；待视觉拍板 |
| `yd_cand_retouch_7a14d3d5` | Qwen 修复 + 确定性校色；右向侧脸 | 与 `d0300529` 同为右向侧脸用途；两张之间需择一 |
| `yd_cand_retouch_b39f0e50` | Qwen 修复 + 确定性校色；户外正面 | 与 `d34311ce` 构图相关系数 0.938，近重复；需择一 |
| `yd_cand_retouch_b8fd0196` | Qwen 修复 + 确定性校色；暖灯室内正面 | 暗黄和红脸改善；暖灯氛围保留，待视觉拍板 |
| `yd_cand_retouch_d0300529` | Qwen 修复 + 确定性校色；右向侧脸 | 与 `7a14d3d5` 用途重复；两张之间需择一 |
| `yd_cand_retouch_d34311ce` | Qwen 修复 + 确定性校色；户外正面 | 与 `b39f0e50` 近重复；需择一 |
| `yd_cand_new_3q_clean` | `c6177bfa...png` 转换；干净 3/4 | 角度补位价值较高；肤色较粉/较亮，待审 |
| `yd_cand_qwen_00004` | Qwen 原始 PNG 转换；闭眼微笑 | 可作表情补位；与封闭集 `cand_35` 构图相关系数 0.995，待审 |
| `yd_cand_qwen_00007` | Qwen 原始 PNG 转换；蓝衬衫正面 | 场景不同；与封闭集 `cand_05` 构图相关系数 0.995，待审 |

8 张 Qwen 修复稿的 SHA-256 已固定在校色收据 [`graded/results.json`](../../../tmp_dataset_audit/graded/results.json)，`candidates/yd_cand_retouch_*.jpg` 当前字节与其中的 `graded_jpeg` 逐一一致；字幕未改。构建器 `build_material_set.py` 已改从校色稿读取，并以校色前字节作为唯一允许的旧值；连续重跑为 `writes 0 moves 0`。

选片对照图（[`proof_kr1/`](../../../tmp_dataset_audit/proof_kr1/)）：`selection_a_front.jpg`、`selection_b_profiles.jpg` 将 KR1 锚点与校色候选分组并置；`selection_face_angle.jpg`、`selection_scene_expression.jpg` 按角度/场景用途列出 11 张候选，并标出近重复关系；`selection_before_after.jpg` 是 8 组校色前后逐行对照；`selection_metrics.jpg` 是固定取样收据。另有 [`proof_root_a.jpg`](../../../tmp_dataset_audit/proof_root_a.jpg) 覆盖 25 张根封闭集。所有这些图只辅助主人拍板，不代表自动入选。

## 3. 脸型、妆面与肤色修复证据

### 3.1 Qwen 局部修复

8 张 Meta WebP 原片保存在 `lora_dataset/reference/originals_meta_webp/`；Qwen 局部编辑结果只输出到候选目录。修复目标是：以 KR1 参考统一脸型、舒展眼型、韩系淡妆和肤色，同时保持原图构图、头部角度、表情、发型、衣服、背景和光向。使用的本机 ComfyUI 模型为 Qwen Image 2.1 Turbo int8、Qwen3-VL 8B int8 与 BF16 VAE；提示词原文保存在被忽略的 `tmp_dataset_audit/prompt_v2.txt`、`prompt_profile_l.txt`、`prompt_profile_r.txt`、`prompt_front_warm.txt`。

视觉复核结论：修复后普遍去掉了原图的大面积粉色眼影/下眼睑红晕和过重腮红，脸型更窄长、眼型更舒展，构图、发丝、衣服和背景基本保留；但皮肤纹理比 KR1 锚点略柔，且输出整体偏白，故只作为待审候选。

### 3.2 手工脸颊/颈部 Lab 抽样

以下数值来自固定归一化位置的小方块中位数，格式为 `L,a,b`；`a` 越高代表偏红，脸颊−颈部的 `a` 差越大代表脸颊比颈部更红。手工 patch 优先于自动肤色掩膜，因为粉色棚拍背景会污染自动连通块。

| 来源 | 脸颊原片 → 修复稿 | 脸颊−颈部 `a` 原片 → 修复稿 | 判断 |
|---|---|---|---|
| `0b662085` | `[82.7,12.8,4.2]` → `[85.3,7.7,5.0]` | `1.3 → 0.8` | 红度改善；修后较亮、少粉 |
| `5ca9805a` | `[80.9,15.9,3.1]` → `[84.0,10.5,3.9]` | `5.3 → 2.4` | 红脸明显改善；仍较亮 |
| `7509551c` | `[80.5,17.8,2.7]` → `[83.0,10.6,5.0]` | `6.8 → 1.7` | 改善明确；偏浅 |
| `7a14d3d5` | `[81.9,14.6,5.5]` → `[82.4,11.7,6.6]` | `2.4 → 2.0` | 改善但仍偏黄，需重点看 |
| `b39f0e50` | `[77.0,14.6,7.6]` → `[82.7,9.5,6.7]` | `4.0 → 1.4` | 红度改善明确；亮度上移 |
| `b8fd0196` | `[72.4,19.1,11.4]` → `[80.3,10.6,8.9]` | `4.1 → 1.1` | 暗黄/红脸改善最大；暖灯质感变淡 |
| `d0300529` | `[83.0,15.8,4.4]` → `[83.4,12.0,5.6]` | `2.5 → 1.4` | 红度改善；仍偏黄，需重点看 |
| `d34311ce` | `[80.1,14.7,5.4]` → `[83.4,9.5,5.6]` | `6.1 → 1.7` | 红度改善明确；与 `b39f0e50` 近重复 |

8/8 的 `a` 值下降，8/8 的脸颊−颈部 `a` 差收窄，这是“泛红/斑驳被压下去”的可靠证据。Qwen 修复稿脸颊大致落在 `L=82.4–85.3, a=7.7–12.0, b=5.0–8.9`，相对 KR1 锚点（`L=79.5–84.2, a=12.0–16.8, b=1.2–3.7`）**更亮、更偏黄、粉感更少**。

### 3.2.1 第二轮确定性校色（已写入候选）

`grade_kr1.py` 对 8 张 Qwen 修复稿做非生成式校色：按每张图的手工面轮廓、眉眼唇保护区和下颌线建立软掩膜；只有在轮廓内且通过肤色色度判定的像素才在 Lab 空间按脸颊/颈部不同强度修正。不是整图滤镜，也不改脸型、五官、发丝、衣服或背景。输入 PNG 的 SHA-256 与 [`results.json`](../../../tmp_dataset_audit/graded/results.json) 固定一致，输出只允许以 `xb` 新建或拒绝不同内容的覆写。

| 指标 | 校色前（Qwen 修复稿） | 校色后（当前候选） |
|---|---:|---:|
| 脸颊对 KR1 锚点平均 ΔE76 | 6.30 | 1.69 |
| 颈部对 KR1 锚点平均 ΔE76 | 2.78 | 1.17 |
| 掩膜外最大 RGB 改动 | — | 0 / 0 / 0 |
| 单通道最大 RGB 改动 | — | ≤9 |

`d0300529` 因肩颈遮挡和暖白光，脸颊只做很小修正；`0b662085` 按 KR1 侧脸、`7a14d3d5` 与 `d0300529` 按 `cand_44` 侧脸锚定，其余按正面锚点平均。逐图数值、掩膜图 [`masks.jpg`](../../../tmp_dataset_audit/graded/masks.jpg) 和放大对照 [`detail_a0.png`](../../../tmp_dataset_audit/graded/detail_a0.png)、[`detail_a1.png`](../../../tmp_dataset_audit/graded/detail_a1.png)、[`detail_others.png`](../../../tmp_dataset_audit/graded/detail_others.png) 均保留。视觉复核：痣保留，眼/眉/唇/发丝/衣服/背景没有被改色或溢出，暖灯场景仍保持暖调。数值匹配不等于身份通过，仍需主人逐张拍板。

自动 `skinstat.py` 的红度指标对 `0b662085`、`7a14d3d5`、`d0300529` 等粉色背景侧脸不可靠；`t_kr1_34` 的颈部框落在背景/衣物，不能作为参考；`qwen_00007` 的颈部框在阴影中，数值只能谨慎解读。完整抽样收据见 [`skin_patches.json`](../../../tmp_dataset_audit/skin_patches.json) 与 [`skin_patches.jpg`](../../../tmp_dataset_audit/skin_patches.jpg)。

### 3.3 确定性痣修复收据

修复规则是：痣都在她的右脸；正面时在画面左侧；右眼下方偏外侧颧骨处一颗，右侧嘴角下方偏外侧一颗；左脸不新增痣。采用局部归一化卷积补背景，再从附近皮肤平移高频颗粒，避免用纯色盖掉皮肤纹理。

| 图 | 主要坐标/操作（约，按该图像素坐标） | 重编码 PSNR |
|---|---|---:|
| `cand_03` | 去 `[527.1,547.6]`；补 `[363.6,615.0]` | 53.10 dB |
| `t_kr1_side` | 去 `[242.6,460.0]` | 54.24 dB |
| `cand_36` | 去 `[470.4,489.8]` | 54.64 dB |
| `cand_27` | 去游离点，检测中心约 `[595,588]` | 54.96 dB |
| `cand_29` | 去游离点约 `[590,536]`；补嘴角下方约 `[460,606]` | 53.79 dB |
| `cand_41` | 去游离点约 `[504,463]`；保留已有浅嘴角痣 | 54.32 dB |
| `cand_57` | 去游离点约 `[601,534]` | 54.08 dB |
| `cand_60` | 去游离点约 `[575,585]`；补嘴角下方约 `[452,643]` | 53.27 dB |

这些数值只说明修复是局部、低改动的 JPEG 重编码，不代表生成候选已经通过身份验收。原片和检测报告分别保存在 `_attic/retouch_originals/`、[`mole_fix_report.json`](../../../tmp_dataset_audit/mole_fix_report.json)、[`mole_fix_recovered_report.json`](../../../tmp_dataset_audit/mole_fix_recovered_report.json)。

## 4. 原始输入与归档层级

| 位置 | 内容 | 处理 |
|---|---|---|
| `reference/originals_meta_webp/` | 8 张用户原始 Meta WebP | 字节保留，作为 Qwen 编辑前原片 |
| `reference/originals_qwen_rgba/` | `Qwen_image_2.1_00004/00007.png` | 字节保留；另转成候选 JPG |
| `reference/originals_png/` | `c6177bfa...png` | 字节保留；另转成 `yd_cand_new_3q_clean.jpg` |
| `reference/upscales/` | 两张锚点放大 PNG | 保留为参考，不当训练样本 |
| `_attic/retouch_originals/` | 8 张确定性修复前 JPG | 从 ZIP/HEAD raw 保全，不进训练根目录 |
| `model/` | `head_front_final.jpg`、`head_right.jpg` | 已移回原位置；与 HEAD 字节一致 |

当前根目录 25 张 + 候选目录 11 张共 36 张 JPG，均已完整解码、RGB、逐一配有同名字幕；候选 JPG 使用最长边不超过 1024、JPEG q95、4:4:4（subsampling=0）输出。`model/body_b.jpg` 原有删除状态未改动。

## 5. ZIP、训练与提交边界

- 当前 `lora_dataset.zip` 有 50 个条目（25 JPG + 25 TXT，带 `img/` 前缀），`ZipFile.testzip()` 通过，SHA-256 未变。它仍是旧快照：8 张修复图在 ZIP 里是修复前版本，ZIP 不包含 11 张待审候选。
- 当前训练脚本按含 `.txt` 最多的目录选择训练目录，根目录 25 对会多于 `candidates/` 的 11 对；但真正上传训练前仍应由主人确认根集与 ZIP 是否重打包，不能把“脚本当前会选根目录”当成拍板。
- 本轮没有把候选自动替换进根目录，没有重打包 ZIP，没有开始训练，没有提交或推送。
- 训练文档 [`lora_training.md`](lora_training.md) 仍有历史残留：第 60 行写“18 张最终版”，第 63 行写 `soft makeup`，与现在的 25 张/字幕中的 `korean style makeup` 不一致；本轮只在报告中留痕，未静默改写训练说明。

## 6. 身材照缺口与旧标准冲突

当前素材集里没有可接受的全身/身材照。此前工作区外的全身尝试主要出现脸漂、肤色过白等问题，且没有形成可验收的身材标准，因此本轮没有复制、生成或纳入它们。

`PROFILE.md` 和 `PREFERENCES.md` 仍留有旧身材描述（例如约 165 cm、约 7.5 头身，以及旧身体底图引用）。这些内容与主人本轮“现在没有确定的身材标准，也不要按照以前的”直接冲突，**本轮不采用，也没有用它们指导生成**；在主人明确新标准前，不应据此制作正面/侧面/背面身材套图。后续真正补身材素材时，应先确定一套标准，再按同一标准制作至少正面、侧面、背面/3/4 的可比参考，而不是先用旧数字凑图。

## 7. 对照与复核结果

- [`proof_root_a.jpg`](../../../tmp_dataset_audit/proof_root_a.jpg)：25 张根封闭集缩略图，标签可读，全部可打开；可见根集仍有旧图差异，但没有擅自重选。
- [`proof_cand_a.jpg`](../../../tmp_dataset_audit/proof_cand_a.jpg)：锚点 + 11 张候选，全部可打开；候选修复稿整体较浅，`7a14d3d5/d0300529` 和 `b39f0e50/d34311ce` 两对近重复已标出。
- [`check_pairs.jpg`](../../../tmp_dataset_audit/check_pairs.jpg)：8 组 WebP 原片与 Qwen 修复稿对照；构图/发型/服装/背景基本保留，脸型、眼妆和泛红改善，但皮肤纹理略柔。
- [`proof_kr1/`](../../../tmp_dataset_audit/proof_kr1/)：6 张分组选片/收据图；其中 `selection_before_after.jpg` 是第二轮校色前后对照，`selection_metrics.jpg` 是固定取样数值，另外 4 张按正面/侧脸/用途分组并标出近重复。
- 图文校验：根 25 对、候选 11 对全部配对；全部图片完整解码；字幕为单行 ASCII CRLF；根字幕按行内容与 HEAD/旧 ZIP 相同。8 张 retouch 候选 JPG 的 SHA-256 与 `graded/results.json` 的 `graded_jpeg` 逐一一致；11 张候选 JPEG 哈希互不相同。构建器连续两次运行分别为 `writes 8 moves 0`、`writes 0 moves 0`，成员数保持 25 + 11 对。

## 最终交付状态

**已完成：** 全量检查、8 张生成修复稿隔离为候选并完成非生成式校色写入、8 张痣位修复、5 张封闭集图恢复、原片分层归档、根目录 25 对与候选 11 对配对校验、肤色前后证据和选片对照图。  
**待主人决定：** 是否接受 11 张候选中的某些图；重点比较校色前后，并在 `7a14d3d5`/`d0300529`、`b39f0e50`/`d34311ce` 两对近重复中各择一。  
**尚缺：** 身材标准与可用身材照。  
**尚未做：** ZIP 重打包、LoRA 训练、commit、push；相关项目记录已同步说明这些边界。

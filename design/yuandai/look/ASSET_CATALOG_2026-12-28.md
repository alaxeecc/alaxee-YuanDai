# 远黛 · 现有素材分类总表（2026-12-28/29）

> 这是**看得到的整理结果**：按用途、来源和状态把现有素材分开，不是训练入选名单，也不改变旧训练封闭集。原图不覆盖；训练集不变。已将 93 个可证明为同源重复/旧派生的历史副本文件清理，并把 3 张身体实验图归档分链；不影响当前原图与有效修复稿。
>
> 依据目录：`lora_dataset/`、`kr1_reviewed/`，以及主人明确纳入的 `body_experiment_2026-12-26/` 全身参考链。2026-12-28 复核后新增两张修复生效稿：`head_left.png`、`b9023dda-b5f8-4a28-9eda-e55fcfd85025.png`。

## 直接看三张分类页

### ① 脸部身份与角度

![脸部身份与角度](CATALOG_01_FACE_REF_2026-12-28.jpg)

### ② 已选脸部素材 19 张

![已选脸部素材](CATALOG_02_SELECTED_FACE_2026-12-28.jpg)

### ③ 身体、来源与训练边界

![身体、来源与训练边界](CATALOG_03_BODY_AND_STATUS_2026-12-28.jpg)

右向正侧两张现有输入候选另有[局部并排核对页](KR1_RIGHT_PROFILE_CANDIDATES_2026-12-29.jpg)：7a14 优先待批、d030 次选留档；此板只供主人确认，不代表已通过。

完整 39 项目录索引：[第 1 页](KR1_SELECTED_ASSETS_01_2026-12-28.jpg) · [第 2 页](KR1_SELECTED_ASSETS_02_2026-12-28.jpg)。

逐图缺陷、修复/保留/撤下结论、93 个副本文件与 32 张过期板/临时裁片清理、右向正侧候选排序和缺失视角见[逐图审查记录](ASSET_AUDIT_2026-12-28.md)。

---

## 一、身份主锚（1 张）

| 文件 | 用途 | 状态 |
|---|---|---|
| [`lora_dataset/pick_kr_1_face.jpg`](lora_dataset/pick_kr_1_face.jpg) | 脸型、五官、两颗痣的唯一身份标准 | **主锚**。不覆盖，不以其他图改写 |

## 二、脸部角度参考（5 张，不定义身份）

| 文件 | 画面方向 | 用途/状态 |
|---|---|---|
| [`lora_dataset/front_kr_1_face.jpg`](lora_dataset/front_kr_1_face.jpg) | 正面 | 既有正面衍生；不是主锚替代品 |
| [`kr1_reviewed/t_kr1_34_face.png`](kr1_reviewed/t_kr1_34_face.png) | 鼻尖朝画面右（人物左转） | 3/4 角度参考；修复生效版；脸型/眼形比主锚更风格化，不能单独定身份 |
| [`kr1_reviewed/t_kr1_side_face.png`](kr1_reviewed/t_kr1_side_face.png) | 鼻尖朝画面左（人物右转，露人物左脸） | 正侧角度参考；修复生效版；不是 3/4 |
| [`kr1_reviewed/b9023dda-b5f8-4a28-9eda-e55fcfd85025.png`](kr1_reviewed/b9023dda-b5f8-4a28-9eda-e55fcfd85025.png)（原图仍在 `lora_dataset/`） | 鼻尖朝画面左（人物右转） | **仅角度参考（主人已确认）**；生效稿清理左脸眼下和嘴角上方两处额外暗点；眼妆、发量、皮肤细节比主锚重；不定义身份、不入训 |
| [`lora_dataset/c6177bfa-b6bd-498b-8c83-29b4e3cd7aff.png`](lora_dataset/c6177bfa-b6bd-498b-8c83-29b4e3cd7aff.png) | 鼻尖朝画面右（人物左转） | **仅角度参考（主人已确认）**；眼妆较浓、眼下痣位置/尺度偏外偏大；未见可修的左脸额外暗点；不定义身份、不入训、不镜像 |

## 三、头部结构参考（3 张）

| 文件 | 内容 | 用途/状态 |
|---|---|---|
| [`lora_dataset/head_front_final.jpg`](lora_dataset/head_front_final.jpg) | 盘发正面 | 主人确认有效；看头型、发际和盘发结构，不替代 KR1 脸锚 |
| [`kr1_reviewed/head_left.png`](kr1_reviewed/head_left.png)（原图仍在 `lora_dataset/`） | 盘发朝画面左 | 生效稿清理人物左脸眼下及嘴角下方两处额外暗点；仍看侧面头型/耳后/发髻轮廓 |
| [`lora_dataset/head_right.jpg`](lora_dataset/head_right.jpg) | 盘发朝画面右 | 同上，看另一侧头型/发髻轮廓 |

三张原 JPG 与 `look/model/` 同名图逐字节一致，是旧头部设定参考的目录内副本；原图保留在 `lora_dataset/`，两张修复 PNG 是单独生效版本，不自动成为训练样本。`head_front_final`、`head_right` 两颗可见点位于人物右脸，作为身份标志痣保留，本次不改。

## 四、身体/全身参考（现有资产）

| 文件 | 当前定位 | 使用边界 |
|---|---|---|
| [`body_experiment_2026-12-26/minimax_h3_image_16gb_00099_.png`](body_experiment_2026-12-26/minimax_h3_image_16gb_00099_.png) | **暂行正面全身身体参考** | 完整头脚，可看正面身体轮廓与比例；不是侧/背标准，脸仍以 KR1 主锚为准。**现阶段已足够承担身体参考，不要求补半身图** |
| [`body_experiment_2026-12-26/MiniMax H3 Image Character Sheet Designer_00005_.webp`](<body_experiment_2026-12-26/MiniMax H3 Image Character Sheet Designer_00005_.webp>) | 旧三视图设定表 | 正面、右向正侧未通过；背面仅暂作外轮廓/发长参考；整张拼图不是合格全身包 |
| [`body_experiment_2026-12-26/yuandai_3q_fullbody_00099_bodyref_candidate_2026-12-27.png`](body_experiment_2026-12-26/yuandai_3q_fullbody_00099_bodyref_candidate_2026-12-27.png) | 撤下的 3/4 全身生成图 | 有转身形体观察价值，但脸部身份与 KR1 不够一致、脚下余量过紧、手指辨识不足；**不合格，不再称候选/可用参考**。原图仅留审查追溯，不进入当前可用索引或训练 |
| [`body_experiment_2026-12-26/Qwen_image_2.1_00040.png`](body_experiment_2026-12-26/Qwen_image_2.1_00040.png) | 皮肤统一编辑衍生 | 主人已判定质感更差；失败档案，不作当前参考 |

**回答“有全身图还不够吗”**：对当前“知道她正面全身身材/轮廓”的用途，`00099` 已经够用，不需要再生成半身图。半身图是另一种取景需求，不是身材标准的必要中间步骤。`00099` 只覆盖正面一个身体视角；如果以后明确要做侧身/背面等身体角度，那缺的是对应转身视角，而不是半身图。

## 五、已选脸部素材（19 张，按用途）

修复生效版（绿色标签）已替代对应修前 JPG 作为展示；同源只算一张，不重复计数。

| 分组 | 编号与用途 |
|---|---|
| 正面 / 中性（5） | [04 窗光浅笑](kr1_reviewed/cand_04_face.png)（修复）· [05 蓝衬衫无笑](lora_dataset/cand_05_face.jpg) · [24 正面闭唇浅笑](lora_dataset/cand_24_face.jpg) · [34 正面微笑](lora_dataset/cand_34_face.jpg) · [36 平静无笑](lora_dataset/cand_36_face.jpg) |
| 表情（4） | [03 闭眼安静](lora_dataset/cand_03_face.jpg) · [35 垂眼轻笑](lora_dataset/cand_35_face.jpg) · [45 露齿笑](kr1_reviewed/cand_45_face.png)（修复）· [54 眨眼大笑](lora_dataset/cand_54_face.jpg) |
| 侧脸与动作（4） | [23 窗边浅笑](kr1_reviewed/cand_23_face.png)（修复）· [27 低头写字](lora_dataset/cand_27_face.jpg) · [41 托腮直视](kr1_reviewed/cand_41_face.png)（修复）· [44 人物右脸近侧/非90°](lora_dataset/cand_44_face.jpg) |
| 发型与穿搭（3） | [26 藏蓝开衫/无笑](lora_dataset/cand_26_face.jpg) · [49 半扎发浅笑](lora_dataset/cand_49_face.jpg) · [53 低马尾浅笑](kr1_reviewed/cand_53_face.png)（修复） |
| 光线与场景（3） | [37 侧光浅笑](kr1_reviewed/cand_37_face.png)（修复）· [42 暖光直视](kr1_reviewed/cand_42_face.png)（修复）· [57 户外树荫直视](lora_dataset/cand_57_face.jpg) |

这些是档案用途分组，不等于 LoRA 训练批准；逐张训练准入仍由主人另定。

## 六、修复生效版（11 张）

| 生效文件 | 对应原图 | 改动 |
|---|---|---|
| [`kr1_reviewed/cand_04_face.png`](kr1_reviewed/cand_04_face.png) | `lora_dataset/cand_04_face.jpg` | 清左脸浅点 |
| [`kr1_reviewed/cand_23_face.png`](kr1_reviewed/cand_23_face.png) | `lora_dataset/cand_23_face.jpg` | 清左脸浅点，恢复嘴角轮廓 |
| [`kr1_reviewed/cand_37_face.png`](kr1_reviewed/cand_37_face.png) | `lora_dataset/cand_37_face.jpg` | 清多余点、调两颗痣深浅 |
| [`kr1_reviewed/cand_41_face.png`](kr1_reviewed/cand_41_face.png) | `lora_dataset/cand_41_face.jpg` | 调两颗痣深浅 |
| [`kr1_reviewed/cand_42_face.png`](kr1_reviewed/cand_42_face.png) | `lora_dataset/cand_42_face.jpg` | 清浅点 |
| [`kr1_reviewed/cand_45_face.png`](kr1_reviewed/cand_45_face.png) | `lora_dataset/cand_45_face.jpg` | 清左脸浅点 |
| [`kr1_reviewed/cand_53_face.png`](kr1_reviewed/cand_53_face.png) | `lora_dataset/cand_53_face.jpg` | 清浅点、调两颗痣深浅 |
| [`kr1_reviewed/t_kr1_34_face.png`](kr1_reviewed/t_kr1_34_face.png) | `lora_dataset/t_kr1_34_face.jpg` | 减淡眼下痣、清左脸浅点 |
| [`kr1_reviewed/t_kr1_side_face.png`](kr1_reviewed/t_kr1_side_face.png) | `lora_dataset/t_kr1_side_face.jpg` | 清左脸多余点 |
| [`kr1_reviewed/head_left.png`](kr1_reviewed/head_left.png) | `lora_dataset/head_left.jpg` | 清人物左脸眼下、嘴角下方两处额外暗点（133 像素） |
| [`kr1_reviewed/b9023dda-b5f8-4a28-9eda-e55fcfd85025.png`](kr1_reviewed/b9023dda-b5f8-4a28-9eda-e55fcfd85025.png) | `lora_dataset/b9023dda-b5f8-4a28-9eda-e55fcfd85025.png` | 清人物左脸眼下、嘴角上方两处额外暗点（289 像素） |

## 七、目录内其余输入与诊断图（13 张）

| 类型 | 文件 | 定位 |
|---|---|---|
| 8 张 WebP | `0b662085…`、`5ca9805a…`、`7509551c…`、`7a14d3d5…`、`b39f0e50…`、`b8fd0196…`、`d0300529…`、`d34311ce…` | 原始输入；其中 7a14 与 d030 是朝画面右的两张不同正侧向图。7a14 轮廓与右脸嘴角下标志痣可辨，列优先候选待审批；d030 嘴角下方暗线较重，次选留档。尚未升格为通过参考；其余来源按血缘核对，不当 8 个独立训练样本 |
| 3 张 PNG | `5acef352…`、`b9023dda…`、`c6177bfa…` | `b9023…` 修复生效稿另存 `kr1_reviewed/`；`c6177…` 仍仅作角度参考；`5acef…` 保留来源登记 |
| 2 张 Qwen 图 | `Qwen_image_2.1_00004.png`、`Qwen_image_2.1_00007.png` | 放大/诊断输出，非独立训练样本 |

## 八、字幕、旧封闭集与边界

- `lora_dataset/` 共 **25 份 `.txt`**；其中 `cand_29_face.txt`、`cand_60_face.txt` 没有对应 JPG，保持原样，不恢复、不删除。
- 历史 LoRA 封闭集 **25 对**保持冻结；本轮不改白名单、字幕或 ZIP，不训练。
- 原始脸部与输入图均未覆盖；3 张身体实验图移至独立归档链，93 个重复副本与 32 张过期/临时图板已清理。新生成/更新的分类页、目录索引和局部修复稿不等于训练集。
- 之前误用 `lora_candidates/`、`halfbody_refs_2026-12/` 等目录的候选建议已作废，不进入本表。

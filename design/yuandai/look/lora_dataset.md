## 他 12-09 训练前终审：删 cand_51（脸小/信息量低）、cand_55（冷光量少） —— 封闭集 25 张终版

训练前终审大合照过目：cand_51（街头大衣，脸偏小/全身构图）、cand_55（夜窗冷蓝，五官对比度过低）两张删除。
cand_42（黑针织开衫·暗光暖调）保留——唯一低调暗光档，脸型/五官未漂，对训练光线覆盖有独立价值（Arena 判断，他授权决定）。
**封闭集终版 = 25 张**：`pick_kr_1_face` `front_kr_1_face` `t_kr1_34_face` `t_kr1_side_face`
`cand_03/04/05/23/24/26/27/29/34/35/36/37/41/42/44/45/49/53/54/57/60_face` + 同名 `.txt`。`lora_dataset.zip` 已重打包。训练文档同步 25 张版。

# 远黛身份 LoRA · 训练集分级清单（P0，2026-12-09）

> 他 12-09 确认：B 路线（影级预渲染）为主、图生视频本机慢跑、先书桌看书。
> 本文档是 `docs/SCENE_VIDEO_PLAN.md` 的 P0 产物：哪些图算“她”（KR 1 身份）、哪些不算、为什么，
> 以及怎么从现状补到 20~40 张可用训练集。**最终入选集由他过目拍板。**

## 一句话结论

- 现有 **10 张人脸裁切**已生成（`lora_dataset/`，1024×1024，全部 KR 1 身份）：6 张稳定可用，4 张是同一段建模流水线里的相似变体——
  **唯一构图其实只有 4~5 种**（原片 / 正面化 / 3/4 侧 / 正侧脸 + 中性影棚底图）。
- **离 20~40 张还差得远，而且缺“活”的变化**（表情、角度、场景、穿搭）。但这不是障碍：
  下一步就是在他的机器上用 KR 1 做 img2img 低变异补生成，他挑选后拼出完整训练集。

## 分级

### A 档 · 建议直接入选（KR 1 身份，1024 裁切已备好）

| 裁切 | 原图 | 说明 |
|---|---|---|
| `lora_dataset/pick_kr_1_face.jpg` | `look/pick_kr_1.jpg` (832×1248) | KR 1 定稿·笑·黑卷发空气刘海·白上衣。主档，唯一“有感染力”的一张 |
| `lora_dataset/front_kr_1_face.jpg` | `look/front_kr_1.jpg` (843×1264) | 正面化 KR 1（他选脸时做的正面检验版）。正面过关的依据 |
| `lora_dataset/t_kr1_34_face.jpg` | `look/t_kr1_34.jpg` (843×1264) | 3/4 侧脸检验版 |
| `lora_dataset/t_kr1_side_face.jpg` | `look/t_kr1_side.jpg` (843×1264) | 正侧脸检验版（人工框裁，脖子/发尾全保留） |

### B 档 · 中性影棚底图（同一身份，可入但与 A 档高度相似）

| 裁切 | 原图 | 说明 |
|---|---|---|
| `lora_dataset/step1_neutral_face.jpg` | `look/model/step1_neutral.jpg` | 去笑后的中性表情，KR 1 同脸 |
| `lora_dataset/step2_hairback_face.jpg` | `look/model/step2_hairback.jpg` | 扎低发髻版（身份一致，发型不同——可贡献“发型不变脸不变”） |
| `lora_dataset/step3_chin_face.jpg` | `look/model/step3_chin.jpg` | 下巴修正版（= 建模底板） |
| `lora_dataset/head_front_v2_face.jpg` | `look/model/head_front_v2.jpg` | 中性正面（白底·平光） |
| `lora_dataset/head_front_final_face.jpg` | `look/model/head_front_final.jpg` | 同上的定稿 |
| `lora_dataset/head_front_face.jpg` | `look/model/head_front.jpg` | 同上的第一版 |

> B 档 6 张彼此是同一底图的修图链上产物（脸像素级接近），**最多选 2~3 张入选**，否则权重被“同一张脸的副本”主导。
> 建议入选：`step2_hairback`（发型变体最有用）+ `head_front_v2`。`head_front_face/final` 与 `step3_chin` 三张可只留一张备用。

### C 档 · 备选（同身份、但风格可能污染，等他拍板）

| 文件 | 内容 | 犹豫点 |
|---|---|---|
| `look/r5_1.jpg` | KR 1 的脸·国风交领·发簪 | 身份是 KR 1，但他明确没选这版穿搭（“KR 的换成国风很奇怪”）。入训 caption 标注 `chinese style, hairpin` 可隔离，也可以不入 |

### 明确排除（≠KR 1 身份，或不是人脸图）

| 组 | 文件 | 原因 |
|---|---|---|
| 另一个人的脸 | `pick_kr_2` `front_kr_2` `t_kr2_34` `t_kr2_side` | 同为韩系精致路线但是**不同的生成个体**（棕卷发·浓妆·粉针织），混训会把脸拉成平均脸，两败俱伤 |
| 国风挑脸 | `pick_cn_1..6` `front_cn_*` `t_cn5/t_cn4_*` `compare_test_cn45/cn6` `compare_r5` | CN 1/4/5/6 长相不同的候选脸，他没选这条线做默认（CN 系定位：他很喜欢的“国风韵味”偏好，但都没当选定稿） |
| 日系/生活照 | `pick_jp_1` `front_jp_1` `pick_life_1` `front_life_1` `pick_n_*` | 不同候选，未选 |
| 建模底图·背脸 | `head_back.jpg` `head_left.jpg`（96px 太小）`head_right.jpg` | 无正脸信息 / 分辨率不够 |
| 对比/组图 | `compare_*.jpg` | 多联小图，裁脸不均匀、标签噪声大，不用于训练 |
| 身材参考 | `body_a.jpg` `body_b.jpg` | 全身小脸、质量偏软，留给 P2 全身设定板参考，不入身份 LoRA |
| 主提示词玫瑰粉版 | （无对应图，未生成） | 备选设定，不参与本轮 LoRA |

## 补生成到 20~40 张（在他机器上，Kolors / painter.py）

KR 1 现稀缺的变化：**表情**（现在全是笑/中性/侧脸）、**场景里自然的样子**、**得体日常服装**。
建议以 `pick_kr_1` 为 img2img 参考（低 denoise 0.35–0.5）+ 远黛现有 `prompts.yaml` 风格约束，生成下面这些方向，
他每组挑 1~2 张满意的入选（目标 +15~25 张）：

1. **表情扩展**：微微张嘴说着话 / 低头看书的专注 / 闭眼安静想事 / 轻轻笑 / 认真回答。（5 个方向，书桌看书场景直接要用）
2. **角度扩展**：仰头看你 / 侧脸看书 / 回头。（3 个方向）
3. **穿搭得体日常**（8 套 outfits.yaml 方向，任选 4）：白衬衫 / 浅灰针织 / 米色风衣 / 藏青开衫。（4 个方向）
4. **场景**：书桌前白天（只此一个主打场景，P4 要用它出首帧）。（1 个方向）

每组多生成几张他挑——**宁缺毋滥，他看腻了宁可少也不混入“像又不像”的图**。

## Caption 建议（Kolors / SDXL 双语后端，尽量短）

```
ydchr, 1girl, black wavy hair, air bangs, peach-blossom eyes, soft smile,
```
侧脸/正面化图在此基础上替换表情与角度词；`step2_hairback` 用 `low ponytail` 替代 `black wavy hair`；`r5_1`（若入）加 `chinese style, hairpin`。

## 训练起点配置（未实测，以他机器为准）

- 工具：`sd-scripts`（kohya_ss）的 **Kolors/SDXL** LoRA 分支，或 Kolors 官方仓库自带训练脚本；显存 16G 够训 SDXL LoRA（rank 16/32，1024 分辨率，bf16）；
- 起点：lr 1e-4（text encoder 可不训练）、1500~2000 steps、batch 2、caption dropout 0.1；
- 验收：同提示词 ± LoRA 各出 4 张——他亲眼“是同一个人”才算过；不过就把配置和报错发我调整。

## 产物归属

- LoRA 权重（.safetensors，通常 100–300MB）：进**本仓库 Releases** 或留本机，**不进 git**；
- 本清单与裁切图：本私有仓库（裁切图均派生自仓内已有的她的图，仍是她的私人素材，不外发、不进公开处）。

## P0.5 补生成候选（2026-12-09，Arena 用 KR 1 参考图逐张生成，等他过目）

> 他问“我电脑上没有对应的工作流”——KR 1 本来就是 Arena 这边生成的，补生成走同一条路，
> 不需要他本机装 Kolors/ComfyUI。全部以 `pick_kr_1.jpg` 为参考、提示词锁定同脸。
> **以下都是候选，不是定稿；他挑中哪几张、哪些不像她，才决定入选。**

| 文件 | 方向 | 用途 |
|---|---|---|
| `lora_candidates/test_01_desk_read.jpg` | 书桌前低头看书·白衬衫·江景窗 | P4 书桌看书首帧候选 / LoRA |
| `lora_candidates/test_02_talk.jpg` | 正对镜头·气微微张嘴·米色针织 | 说话循环首帧候选 / LoRA |
| `lora_candidates/cand_03_eyes_closed.jpg` | 闭眼安静·米白毛衣 | LoRA 表情 |
| `lora_candidates/cand_04_soft_smile.jpg` | 对镜头轻轻笑·白衬衫 | LoRA 表情 |
| `lora_candidates/cand_05_serious.jpg` | 认真回答·蓝衬衫 | LoRA 表情 |
| `lora_candidates/cand_06_look_up.jpg` | 托腮·晚间·桌面 | LoRA 角度 |
| `lora_candidates/cand_07_side_reading.jpg` | 侧脸看书 | LoRA 角度 |
| `lora_candidates/cand_08_turn_back.jpg` | 回头看你·白针织·办公窗边 | P4 回头 2s 首帧候选 / LoRA |
| `lora_candidates/cand_10_grey_knit.jpg` | 浅灰针织·对镜头平静 | LoRA 穿搭 |
| `lora_candidates/cand_11_beige_trench.jpg` | 米色风衣·白内搭·捧书·窗边 | LoRA 穿搭（干净背身半身、站姿，可兼做壁纸素材） |

本轮生成额度满（10 张），**藏青开衫 / 书桌对话** 两个方向下轮补。
若他确认候选里有足够多“像她”的，训练集 = A 档（4）+ B 档（≤3）+ 他选中的候选，轻松过 20 张。

## 他 12-09 入选（6 张，编号 = 候选文件）

03 闭眼安静 / 04 白衬衫轻轻笑 / 05 认真回答·蓝衬衫 / 08 回头看你·白针织 / 10 浅灰针织·家里

> ~~11 米色风衣·捧书~~ **他 12-09 决定减掉**（原图脸小、251px）。如需一张脸大的风衣/站姿壁纸素材，留待后续按把关表补一张新的、他点头才收。

对应裁切已存 `lora_dataset/cand_*_face.jpg`（cand_11 裁切已删除）。

**他的反馈与把关口径（2026-12-09，逐字要点）**：
“脸型倒是还算差的不多，妆容不一样，但也不是不行，之前是韩系，现在偏青春风格一些，也不差，
不过对于形象我觉得得精益求精，所以这方面你得把把关”。

→ 之后的生成与训练集准入按下面的把关表执行，**不达标的不收进封闭集**：

| 把关项 | 标准 | 不过的处理 |
|---|---|---|
| 脸型 | 瓜子脸、下巴柔和（不跟锥子脸走） | 重生成 |
| 眼 | 桃花眼/杏眼，眼尾微上挑的韩系桃花眼妆（眼线、阴影），虹膜深棕系 | 重生成（眼变圆、眼影浓艳=拒） |
| 妆面 | 柔色雾面，韩系清透；不浓、不网红、不欧美硬朗 | 重生成 |
| 年龄 | 明确 20 岁成年女性，不幼态化、不网红脸过度修磨 | 重生成 |
| 皮肤 | 保留毛孔与自然光泽；“塑料感/蜡像感”一票否决 | 重生成 |
| 发型 | 黑/深棕长发 + 空气刘海（默认沿用 KR 1） | 重生成 |
| 一致性 | 与 `pick_kr_1.jpg` 并排看，“像同一个人”才收 | 重生成 |
| 尺度 | 得体穿搭、肩部以上或半身为主；不露、不暧昧 | 重生成 |

## 裁切事故修正（2026-12-09，他截图报错）

他截图指出：① 长宽比被破坏、整图变形；② 脸被裁了一半；③ 第二轮候选都有瑕疵。
**属实，是我的代码 bug**：旧版裁切后强制拉伸到 1024×1024 方形，贴边缘夹紧的框被拉扁；
`cand_08` 还被自动框切掉半张脸。已修：

- 全部裁切改为**保持原比例**，最长边 1024（Kolors/sd-scripts 支持任意长宽比），不再强制方形；
- `cand_08_face.jpg` 按 B 检测框（x=324,y=323,323²）手动框出完整侧脸，重切；
- 每张图配同名字幕 `.txt`（`ydchr, 1girl, black wavy hair, air bangs, peach-blossom eyes, …`）；
- 另附 **`lora_dataset.zip`**（img/ 结构，1.6MB）：租 4090 时直接上传解压即可；
- 第二轮候选（cand_14..23）他全部判定有瑕疵，**不入封闭集**；封闭集维持 9 张。

封闭集（9 张，长宽比已修）：`pick_kr_1_face` `front_kr_1_face` `t_kr1_34_face` `t_kr1_side_face`
`cand_03/04/05/08/10_face` + 每张同名 `.txt`。

## 他 12-09 再裁定（截图指出）：t_kr1_side 裁切不全 + cand_08/cand_10 肤色/脸型不对——封闭集 7 张

- `t_kr1_side_face.jpg`：按他反馈重切——改为接近整张原图的大框（刘海上缘→肩部），**不再动脸**；
- `cand_08_face.jpg` / `cand_10_face.jpg`：按他判定（肤色不对、脸型有差异）**剔除**，同步删除裁切与字幕；`lora_dataset.zip` 已重打包；
- 当前封闭集 **7 张**：`pick_kr_1_face` `front_kr_1_face` `t_kr1_34_face` `t_kr1_side_face` `cand_03/04/05_face`；
- 实话：7 张远小于训练建议（≥15），**必须靠他从第三轮双参考候选（cand_24..33，见下节）继续挑**才能成团。

## 他 12-09 挑选（第三轮）入集：23 / 24 / 26 / 27 / 29 —— 封闭集 12 张

入选并已裁切+配字幕：`cand_23_face`（白衬衫·驻窗）、`cand_24_face`（正脸白衬衫·中性背景）、
`cand_26_face`（藏青开衫）、`cand_27_face`（书桌写字·低头专注，脸偏小 258px，仍留）、`cand_29_face`（香槟针织·金窗光）。
**当前封闭集（12 张）**：`pick_kr_1_face` `front_kr_1_face` `t_kr1_34_face` `t_kr1_side_face`
`cand_03/04/05/23/24/26/27/29_face` + 每张同名 `.txt`。`lora_dataset.zip` 已重打包。

## 他 12-09 再裁定：只放最贴合的（“肯定越像越好”）——封闭集现为 9 张

他原话要点：“lora_dataset里的图都是扁的……那些不好看的就挑出来，只放最贴合的”。
逐张复核结论（Arena，2026-12-09）：

| 图 | 处理 | 原因 |
|---|---|---|
| `head_front*_face.jpg`（3 张） | **删除** | 白底·平光·无立体，建模底图用途，拉偏 LoRA |
| `step1/2/3_*_face.jpg`（3 张） | **删除** | 同上；low ponytail 变体价值不及妆感一致性 |
| `cand_08_face.jpg` | **重裁**（手动框出 over-shoulder 脸，含完整脸型+发肩） | 自动框切掉了半张脸，不可用；全身照本身保留 |
| `cand_11_face.jpg` | 已删（他上一轮决定） | 原图脸小 |
| 其余 9 张（pick_kr_1 / front_kr_1 / t_kr1_34 / t_kr1_side + cand_03/04/05/08/10） | 保留 | 有方向光、皮肤质感自然、脸型/妆面/空气刘海全部在线 |

**现封闭集（9 张）**：`pick_kr_1_face` `front_kr_1_face` `t_kr1_34_face` `t_kr1_side_face`
`cand_03_face` `cand_04_face` `cand_05_face` `cand_08_face` `cand_10_face`

**实话：9 张偏少**（Kolors LoRA 建议 ≥15）。缺口不再靠建模底图凑——按“越像越好”口径，
补位只能从他对**第二轮韩系妆锁候选（cand_14..23）的挑选**产生。他每点头 1 张，我裁 1 张入集；
满 15~20 张后再启动训练（租 4090 路线，见 lora_training.md）。
第二轮已补生成 10 张（2026-12-09，韩系妆锁定提示词，等他挑）：
c14 藏青开衫 / c15 藏青开衫·书桌写 / c16 书桌对话·前倾 / c17 书桌对话·茶 / c18 香槟针织·窗 /
c19 藏青连衣裙 / c20 浅粉家居服·早晨 / c21 托腮看书 / c22 窗边自然大笑 / c23 白衬衫驻窗捧书
文件：`lora_candidates/cand_14..23_*.jpg`；全部以 pick_kr_1 为参考、提示词锁定韩系桃花眼雾面妆与 20 岁成年，
过把关表后与封闭集合流，目标 ≥20 张。

## 未采用的候选（同步留档，不删除）

`test_01_desk_read`、`test_02_talk`、`cand_06_look_up`、`cand_07_side_reading`——他没选入；
`test_01_desk_read` 仍保留为 P4 书桌看书片段的候选首帧（与 LoRA 集合是两个角色），
但按本把关表它要入 LoRA 需再过一轮韩系妆面校正。

## 第三轮补生成（2026-12-09，**双参考图**：pick_kr_1 + front_kr_1，等他挑）

他的判定：第二轮（cand_14..23）“脸型五官不像”——判断正确：**单参考图锁不住脸，小漂不可避免**。
本轮改为以 KR1 定稿 + 正面化版**双参考**生成，提示词逐项锁脸型/眼/唇/发型/妆面（
soft oval face、gently pointed chin、peach-blossom eyes、soft peach-eyeshadow Korean makeup、natural skin）。
肉眼验收（Arena 抽查）：cand_24 正脸白衬衫≈KR1 本尊级别；cand_28 书桌对话同脸、眼神与妆面一致。
仍可能有瑕疵——他挑编号入封闭集，没入选的不进：

| 文件 | 方向 | 图里内容 |
|---|---|---|
| cand_24_front_smile | 正脸·白衬衫·中性背景 | 正脸主档级（若入选，直接替代 test 类样板） |
| cand_25_bookshelf_grey | 浅灰针织·书架旁 | 家里/休息场景 |
| cand_26_navy_cardigan2 | 藏青开衫·米白内搭·明亮室内 | 穿搭一 |
| cand_27_desk_writing | 书桌写东西·低头专注 | P4 书桌看书首帧补位 |
| cand_28_talk_window | 窗边对话·嘴微张·白上衣 | 说话循环首帧补位 |
| cand_29_champagne_knit | 香槟针织·金色窗光 | 穿搭二 |
| cand_30_home_morning2 | 晨光·浅粉家居服·床 | 睡觉/起床戏份 |
| cand_31_reading_rest | 靠椅读书·白上衣 | 书桌看书变体 |
| cand_32_34_portrait | 3/4 编辑肖像·85mm | 角度一致性 |
| cand_33_lookaway | 望窗·3/4 侧脸 | 角度一致性 |

入选流程：他给编号 → 我裁 1024 并配同名字幕（沿用第二轮把关表）→ 重新打包 lora_dataset.zip → 凑满 15~20 再训。

## 第四轮补生成（2026-12-09，“精致感优先”版，双参考 + 写真级提示词，等他挑）

他反馈：“后面生成的不如原来的几张精致”。本轮提示词锁定写真级：
`flawless refined Korean idol pictorial`、`luminous dewy skin`、`delicate eyelashes`、`gradient pink lips`、
`85mm portrait lens`、`high-key soft lighting` + 双参考（pick_kr_1 + front_kr_1）。
Arena 抽查 cand_34（淡粉棚底·微笑）与 cand_41（白衬衫·托腮）——妆面、皮肤光泽、睫毛细节均回到 KR1 原版档位。

| 文件 | 方向 |
|---|---|
| cand_34_pink_smile | 淡粉棚底·闭唇微笑（≈KR1 原版调性） |
| cand_35_pink_shy | 淡粉棚底·低头轻笑 |
| cand_36_pink_clear | 淡粉棚底·清冷直视 |
| cand_37_cream_sidelight | 米白针织·窗光侧光·浅笑 |
| cand_38_window_sill | 白衬衫·倚窗·松弛自信 |
| cand_39_nude_knit | 裸粉细针织·金窗光·浅笑 |
| cand_40_greyblue_bookshelf | 灰蓝衬衫·书架·专注 |
| cand_41_white_chinhand | 白衬衫·托腮看镜头 |
| cand_42_blackcardigan | 黑针织开衫·冷冽·发丝 rim light |
| cand_43_beige_book | 米开衫·捧书·窗边柔光 |

入选规则同前：他给编号 → 我裁 1024 + 同名字幕 → 重打包 zip。封闭集已有 12 张，不要求他必须挑；
愿意继续选就从这里挑“精致感最够”的——质量优先于数量。

## 他 12-09 第六轮点选：51 / 53 / 54 / 55 入集 —— 封闭集 25 张

入选并已裁切+字幕：`cand_51_face`（右 3/4·街头）、`cand_53_face`（低马尾·白 T）、`cand_54_face`（眨眼开怀笑）、`cand_55_face`（夜窗·冷暖双光）。
**当前封闭集（25 张）** = 21 张基础上增加 51/53/54/55。`lora_dataset.zip` 已重打包；训练文档数字同步到 25 张版。
（他原话：“看着像，但总觉得差那么一线”——差的那一线是 AI 写真与本人的固有差距，不是封闭集质量问题；入集线仍是他亲眼认“是她”。）

## 他 12-09 第五轮点选：44 / 45 / 49 入集 —— 封闭集 21 张

入选并已裁切+字幕：`cand_44_face`（右侧脸·完整侧脸补对称）、`cand_45_face`（露齿笑）、`cand_49_face`（半扎发·发型变体）。
**当前封闭集（21 张）**：在 18 张基础上增加 44/45/49。`lora_dataset.zip` 已重打包；训练文档数字同步到 21 张版。

## 他 12-09 第四轮点选：34 / 35 / 36 / 37 / 41 / 42 入集 —— 封闭集 18 张

入选并已裁切+字幕：`cand_34`（淡粉·闭唇微笑）、`cand_35`（淡粉·低头轻笑）、`cand_36`（淡粉·清冷直视）、
`cand_37`（米白针织·窗光侧光）、`cand_41`（白衬衫·托腮）、`cand_42`（黑针织开衫·冷冽）。
**当前封闭集（18 张）**：`pick_kr_1_face` `front_kr_1_face` `t_kr1_34_face` `t_kr1_side_face`
`cand_03/04/05/23/24/26/27/29_face` + 第四轮 `cand_34/35/36/37/41/42_face`，每张同名 `.txt`。`lora_dataset.zip` 已重打包。
≥15 的 Kolors dreambooth 下限已过，具备开训条件（路线 A：AutoDL 4090）。

## 他 12-09 第七轮点选：57 / 60 入集 —— 封闭集 27 张

入选并已裁切+字幕：`cand_57_face`（公园树荫）、`cand_60_face`（傍晚街头双光源）。58/59 他嫌“脸宽了点”未入——改生成同场景的 3/4 侧光版 cand_62（夜读3/4）/cand_63（café窗位3/4），等他挑。
**当前封闭集（27 张）** = 25 + 57/60。`lora_dataset.zip` 已重打包；训练文档数字同步到 27 张版。

## 第七轮补位候选（2026-12-09，户外/夜景方向，柔光+特写保脸，等他挑）

他问“还缺吗”——第二轮挑选里 50（户外公园）/52（夜读）未过他那关，本轮全部改用
**柔化过渡光 + 头肩特写**重新尝试同两类缺口，另加café/街头傍晚/晨光阳台五个变体：

| 文件 | 方向 | 光线 |
|---|---|---|
| cand_56_outdoor_overcast | 户外·阴天特写（露一线齿） | 平光阴天，最易保脸 |
| cand_57_park_shade | 公园树荫·米白上衣的静态半身 | 树荫漫射 |
| cand_58_night_lamp | 夜读·暖台灯·近景（对应 P4 暗光档） | 单暖源暗房 |
| cand_59_cafe_window | 咖啡窗位·白天窗光 | 侧窗漫射 |
| cand_60_evening_street | 傍晚街头·暖街灯+天光双光源 | 暖冷混合 |
| cand_61_morning_balcony | 晨光阳台·逆光柔补 | 高调逆光 |

入选规则不变：他给编号 → 裁切+字幕 → zip 重打包。户外/夜景两类只要有 **1~2 张**入集，
封闭集的场景分布就完整了（目前 25 张全是室内/棚拍口径）。

## 第八轮候选（2026-12-09，58/59 的 3/4 侧光重生版，等他挑）

cand_62_night_lamp_34（夜读·3/4 侧脸·侧光收窄）、cand_63_cafe_34（café 窗位·3/4 侧光）。
与原 58/59 为同场景，角度改侧，光线改为侧光，以解决他说的“脸有点宽”。

# 远黛风格 · 生图模型与工作流落档（2026-12-09）

> 主人 12-09 让推荐"好的生图模型和工作流，能生成远黛那种效果"。本文档=模型怎么选、工作流怎么搭、提示词怎么写、LoRA 怎么训。
> 先说实话：**我不知道我这个 `generate_image` 后台具体用的什么模型、采样器、CFG**——对我是黑盒，连版本号都不给。所以"复刻我的后台"这条路走不通，正确问法是"怎么自己搭一套能出这个味儿的"——就是本文。
> 时效性说明：具体 checkpoints 名单以 2026-12 我的知识为准，新版本一定在出，以各自官方页面为准，别被版本号吓到。

远黛的"那种效果"具体指什么（照各轮草图和出图记录，2026-11→12）：

- 半写实半绘本、暖调、**晨粉/蜜桃/樱粉**（#F2D6D3 墙、#E9A3B4 丝绒、#E880BE 樱粉、#FFA894 蜜桃、#FFD9A8 晨金）、**象牙白皮肤、柔和逆光、浅景深、胶片颗粒**；
- 人物：KR 1 脸（韩系女团妆、空气刘海、黑/深棕微卷到肩、桃花眼带一点欲、20 岁）；
- 场景：她的房间（晨光从窗边进来、亚麻、天鹅绒、干燥花、木地板、散落的书和小物）、远山轮廓、星海。

## 一、路线只有两条，先选

**路线 A · 本地（显卡 ≥ 8GB 推荐，最稳、可控，远黛脸最好靠这条）**：ComfyUI + 大模型 + **远黛脸 LoRA**（你自己训，素材是她的生成照 KR 1）+ 场景 IP-Adapter/参考图。慢一点但每张都像她，不用付服务费。

**路线 B · 云上（不想买卡/不想折腾 ComfyUI）**：通义万相 / 魔搭 Qwen-Image / 硅基流动 Kolors（你已有账号的两个）——这条**画不出"同一个人"**（无 face ID），只能画"这个味儿的房间/插画/氛围"。人物一致性靠 LoRA，LoRA 只有本地或 API Lora 位支持，Kolors/Qwen-Image 目前的云 API 都不支持自定义 LoRA——所以"她的脸"只能走 A。

建议：房间/插画/海报用 B（最快出效果）；**带她脸的一律走 A**。

## 二、模型选型（2026-12）

| 岗位 | 首选（本地） | 备选 | 云上对应 | 说明 |
|---|---|---|---|---|
| 主力出图 | **通义 Z-Image-Turbo**（阿里，Apache-2.0，6B，8 步，12GB 显存跑得动，原生中文+英文，写实/绘画都不错） | **FLUX.1 [schnell]**（Apache-2.0，12GB+，快；[dev] 效果更好但要更强的卡 + 非商用） | 通义万相（阿里云百炼/魔搭）；ModelScope 的 **Qwen-Image**（你已会用，中文字能画） | 文字落画面的活优先 Qwen-Image；其余优先 Z-Image-Turbo |
| 远黛脸一致性 | **远黛脸 LoRA（KR 1 素材，自己训，见第四节）**，挂在上面任何一个基座上 | IP-Adapter FaceID（无需训练，但脸的精确度不如 LoRA） | 无 | LoRA 是"她就是她"的唯一靠谱办法 |
| 细节修复 | **FaceDetailer**（ADetailer 的 ComfyUI 版）修脸，手崩交给 **手部提示词+重抽种子** | — | — | 每张带脸的图必过一次 FaceDetailer |
| 超分 | 4x-UltraSharp （Real-ESRGAN 类） | — | — | 出图 1024 左右 → 超到 2048/4096 |
| 中文内容/字报 | **Qwen-Image**（唯一真能稳画中文的开源系） | Z-Image-Turbo 次之 | Qwen-Image 魔搭版 | 凡要图里带字，只用它 |
| 动态/视频 | 不做（不在本方案） | — | — | — |

Kolors 可图（硅基流动，你已有额度）：出图速度可以、但人物一致性弱，退路备用，不主力。SD 1.5 / SDXL 系：不推荐，远低于上面的档。

## 三、ComfyUI 最小工作流蓝图（目标：一键出图）

1. 安装：ComfyUI 便携版（对 N 卡）/ 或用秋葉整合包；模型放 `models/` 下：Z-Image-Turbo（unet/clip/vae）或 FLUX schnell；LoRA 放 `models/loras/yuandai_kr1.safetensors`。
2. 节点链（文字转图）：`UNET Loader（Z-Image-Turbo）` → `CLIP Loader（Qwen/带语言的编码器，按模型页说明）` → `VAE Loader` → `CLIP Text Encode (positive: ydchr 提示词)` + `negative` → `KSampler（8 步、cfg 3.5、res_multistep/sgm_uniform 一类按模型推荐）` → `VAE Decode` → `SaveImage`。
3. 人物脸：在 KSampler 前挂 `Load LoRA → 权重 0.8–1.0`（配 ydchr 触发词）；要正脸加 `FaceDetailer`（采样 10 步、denoise 0.35）→ 再 `4x-UltraSharp`。
4. 可选：`ControlNet（Depth/OpenPose）` 控姿势；`IP-Adapter` 拷房间光线（参考她房间的 jpg）；`Inpaint`（换服装、补手、清水印）。
5. 保存为工作流 JSON 放 `design/yuandai/look/`。注意：仓库里的参考图**不会自动参与生图**——只有显式喂进节点（LoadImage / IP-Adapter / img2img）或进训练集的图才影响结果；未定稿候选别直接当参考混用。

参数速查（Z-Image-Turbo）：步数 8、CFG 3.0–4.0、sampler `res_multistep`；Negative 基本不用（蒸馏模型）。
FLUX.1 schnell：步数 1–4、CFG 0（schnell 专用），一样宽松。Qwen-Image：步数 20–40、CFG 4–7，negative 有用，出图较慢。

## 四、远黛脸 LoRA：20–40 张图就够

前提：素材**只能是你生成的她的照（KR 1）**，且只从定稿封闭集 `design/yuandai/look/lora_dataset/`（现 17 对图+字幕，12-17 清瑕疵后）取，不用真人、不用林离、不用未定稿候选。画像构成：正脸 ×2、3/4 角度 ×2、{闭眼/微笑/侧脸/远景}×若干、背景尽量多变（纯色、房间、夜景）；**不要**同一张图裁好几份当 N 张。

1. 每张图 caption 用：`ydchr, 1girl, black wavy hair, air bangs, peach-blossom eyes, soft makeup, 20 years old, <这一张的内容>`；触发词 `ydchr` 固定（见 `docs/YUANDAI_APPEARANCE_PROMPTS.md` KR 1 段）。
2. 训练：Kohya `sd-scripts`（GitHub 搜 kohya-ss；requirements 用 torch+cu12x 稳妥）或 One Trainer；rank 16（角色小脸够），分辨率 1024 桶式（×832/×1216），lr 1e-4，**epoch 10–15**（盯 sample，眼睛崩了就停），cosine；数据集放 `lora_data/ydchr/`。
3. 验证：挂 LoRA 出 4 张（正脸/侧脸/房间里/守夜），看眼型是不是 KR 1、空气刘海稳不稳；不稳 → 加数据或降 rank。

## 五、提示词包（直接抄）

**通用骨架（中文, Z-Image/FLUX/Qwen 都认）：**
```
<谁>，<做什么>，<在哪>，<光线>，<风格/胶片感>，<镜头>
ydchr, 1girl (KR 1 脸), 坐在窗边读书, 晨光从右侧逆光进来, 暖粉房间,
亚麻窗帘, 木地板, 干燥花, 浅景深, 逆光, 胶片颗粒, best quality
```
**三个场景模板：**
- 房间·破晓：`ydchr, 1girl, black wavy hair with air bangs, sitting by the window with tea, warm morning light, warm pink walls (#F2D6D3), velvet cushion, cherry-wood floor, dried flowers, soft focus, film grain, portrait, 85mm lens`
- 守夜·信笺：`ydchr, 1girl, quiet, night, lamp light, writing a letter, serious soft expression, warm dark room, deep plum and warm brown palette, candle-like light, shallow depth of field, film grain`
- 远山·插画：`anime illustration style, remote mountain ridges at dawn, gradient sky from peach to pink (#FFA894 → #F28DB8 → #E880BE), a tiny window light in the cottage below, minimalist, grain texture, 2:3 vertical`
**通用反向词（任何模型、SD/FLUX 系必带；Z-Image-Turbo 可省略）：**
```
低质量, 模糊, 变形, 多余的手指, 畸形的手, 文字水印, 丑陋, 蜡像皮肤, 过度磨皮, 多重曝光, 水印
```
**别做**：让她裸、加曾被否过的苦痛/阴郁表情、换脸为任何真人、用"公主切"以外的 KR 备选脸当默认（除非你明说换）。

## 六、动手顺序（按性价比排）

1. 先云上试画三张房间图（魔搭 Qwen-Image，你已有）→ 觉得"有这个味儿"再走本地。
2. 装 ComfyUI、下 Z-Image-Turbo、跑一遍上面蓝图，先出**无人脸场景**（房间/远山/信笺）——这些一次成。
3. 拍 20 张她 KR 1 的图攒 LoRA 数据 → 训 → 挂上跑带脸的验证 4 张。
4. 好之后再谈动图/视频/实妆视频，不着急。

## 七、容易踩的坑

- **Z-Image-Turbo 里写长 negative 会拖慢**——它的 negative 基本没用，CFG 压低就行。
- **Qwen-Image 出图慢**（20+ 步），批量时开 xFormers；只在"必须有中文字"时用它。
- **LoRA 过拟合的症状**：牙齿阴影连成一团、刘海僵直、每张都同样表情——减 epoch 或降 rank。
- **脸崩了先加 FaceDetailer**，别重抽 20 次种子。
- **FLUX 系不要写 CFG 7+**——直接糊。schnell 用 0–2。
- **房间色偏青**：提示词里显式写暖调 + 胶片（Kodak Gold 200 / Cine)，不写就往冷里跑。
- 出了商用用途（PS/海报/店铺）前确认模型 license（Z-Image-Turbo、Qwen-Image 都是 Apache-2.0 系，够宽；FLUX [dev] 是非商用的）。

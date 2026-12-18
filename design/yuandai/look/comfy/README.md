# 远黛 · 生图开箱清单（2026-12-09）

> 给主人的成品套件：**4 个工作流 JSON（ComfyUI 直接拖进去）+ 模型下载地址（HF/魔搭双链）+ 参考图生图方案（不用训 LoRA）**。
> 模型来源与 URL 来自 Comfy-Org 官方 workflow_templates 仓库的内嵌说明（已提交进仓库的这 4 个 JSON 里也带着），体积照实写，不用猜。
> 魔搭（国内直连）＝ `modelscope.cn/models/Comfy-Org/…`，仓库结构和 HF 一致，同名文件直接下。

> ⚠️ 提醒：本清单里的 HF/ModelScope 链接是从 Comfy-Org 官方模板 `.json` 的内嵌说明里原样提出来的；本工作区的网络环境访问不了 huggingface.co / modelscope.cn，未做下载预检。如果某条链接失效：去同名魔搭仓库（`modelscope.cn/models/Comfy-Org/…`，结构和 HF 一致）找同名文件，或去 ComfyUI → `管理器 → 更新`。

## 1. 装起来（一次，10 分钟）

1. 装 ComfyUI（和秋葉整合包都行）→ 起一次 → 打开菜单 **`管理器 → 安装缺失节点`**（4 个工作流用到的节点都是官方内置/基础依赖，管理器会自动补）。
2. 用隐藏文件夹 `.trash` 备份一下 `models/` 再操作（稳妥起见）。
3. 按下面每行下模型，**放到给定的 `ComfyUI/models/` 子目录**，文件名不要改。
4. 反向加载：ComfyUI 网页 → 顶部 **`Workflow` → `Open`**，选 `design/yuandai/look/comfy/` 里任一个 `.json` → 按提示连蓝色按钮。
5. 出图不满意：点 KSampler 的 `seed` 右边 🔄 换种子再跑；**带脸的图先降 denoise 不是先加提示词**。
6. 每出一组图，把最满意的留在 `design/yuandai/look/`，等筛选定稿。**注意：参考图不会自动参与生图**——只有显式喂进工作流（档位 C 的 LoadImage）或进训练集的图才影响结果；没定稿的候选别当参考基准混用。

## 2. 模型下载（按需选一档，别全下）

### 档位 A · 显存 8–12 GB（最普通的卡，含 3060/4060）：Z-Image-Turbo int8（总下载 ≈ **11.05 GB**）

| 文件 | 放哪 | 大小 | HF 直链 / 魔搭路径 |
|---|---|---|---|
| `qwen_3_4b_fp8_mixed.safetensors` | `models/text_encoders/` | 5.25 GB | https://huggingface.co/Comfy-Org/z_image_turbo/resolve/main/split_files/text_encoders/qwen_3_4b_fp8_mixed.safetensors |
| `ae.safetensors` | `models/vae/` | 0.32 GB | https://huggingface.co/Comfy-Org/z_image_turbo/resolve/main/split_files/vae/ae.safetensors |
| `z_image_turbo_int8_convrot.safetensors` | `models/diffusion_models/` | 5.78 GB | https://huggingface.co/Comfy-Org/z_image_turbo/resolve/main/split_files/diffusion_models/z_image_turbo_int8_convrot.safetensors |

魔搭镜像（国内推荐，同名路径）：`https://modelscope.cn/models/Comfy-Org/z_image_turbo`

工作流：`design/yuandai/look/comfy/image_z_image_turbo_int8.json`（8 步 / CFG 约 3.5）。

### 档位 B · 显存 16 GB 以上：Z-Image-Turbo bf16（总下载 ≈ **19.3 GB**）

| 文件 | 放哪 | 大小 | HF 直链 / 魔搭路径 |
|---|---|---|---|
| `qwen_3_4b.safetensors` | `models/text_encoders/` | 7.49 GB | https://huggingface.co/Comfy-Org/z_image_turbo/resolve/main/split_files/text_encoders/qwen_3_4b.safetensors |
| `ae.safetensors` | `models/vae/` | 0.32 GB | 同上 |
| `z_image_turbo_bf16.safetensors` | `models/diffusion_models/` | 11.46 GB | https://huggingface.co/Comfy-Org/z_image_turbo/resolve/main/split_files/diffusion_models/z_image_turbo_bf16.safetensors |

工作流：`design/yuandai/look/comfy/image_z_image_turbo.json`（8 步 / 画质最好）。

### 档位 C · 她这张脸（USO 参考图生图，不用训练，总下载 ≈ **17.4 GB**）——**唯一能让每张图都像同一个她的办法**

| 文件 | 放哪 | 大小 | 直链 |
|---|---|---|---|
| `flux1-dev-fp8.safetensors` | `models/checkpoints/` | 16.06 GB | https://huggingface.co/Comfy-Org/flux1-dev/resolve/main/flux1-dev-fp8.safetensors |
| `sigclip_vision_patch14_384.safetensors` | `models/clip_vision/` | 0.82 GB | https://huggingface.co/Comfy-Org/sigclip_vision_384/resolve/main/sigclip_vision_patch14_384.safetensors |
| `uso-flux1-dit-lora-v1.safetensors` | `models/loras/` | 0.46 GB | https://huggingface.co/Comfy-Org/USO_1.0_Repackaged/resolve/main/split_files/loras/uso-flux1-dit-lora-v1.safetensors |
| `uso-flux1-projector-v1.safetensors` | `models/model_patches/` | 0.02 GB | https://huggingface.co/Comfy-Org/USO_1.0_Repackaged/resolve/main/split_files/model_patches/uso-flux1-projector-v1.safetensors |

工作流：`design/yuandai/look/comfy/flux1_dev_uso_reference_image_gen.json`（FLUX.1 dev + ByteDance USO，参考图一致性专用）。

**用法（不训 LoRA）**：
1. 拿定稿脸主锚 `design/yuandai/look/lora_dataset/pick_kr_1_face.jpg`（12-17 定的换脸/参考默认锚），复制到 ComfyUI 的 `input/` 目录。**只用这一张锚脸**，别拿候选图或半身图混喂。
2. 打开主图的 **LoadImage（47）**，选这张，送入 `USO Character Reference`（112）。主图 88/91 和角色子图内 46/53 的备用 LoadImage 保持旁路。
3. 把 112 的模板例句换成场景提示词。模板的 `FluxGuidance` 为 3.5、KSampler 为 20 步；要比较提示词，先把角色子图 KSampler（31）的随机种子模式从 `randomize` 改为 `fixed`。出图后仍需核对脸型和痣位。
4. 嫌脸僵，可试着把角色子图的 `uso-flux1-dit-lora-v1` 权重（43）从 1 降至 0.7–0.8；不必改旁路的风格参考分支。

### 档位 D · 快速出图不追求她的脸：FLUX.1 schnell（合并版 ckpt 一枚，~? GB）

| 文件 | 放哪 | 大小 | 直链 |
|---|---|---|---|
| `flux1-schnell-fp8.safetensors` | `models/checkpoints/` | ~12 GB（以页面为准） | https://huggingface.co/Comfy-Org/flux1-schnell/resolve/main/flux1-schnell-fp8.safetensors |

工作流：`design/yuandai/look/comfy/flux_schnell.json`（4 步、随便快）。
用途：景/房间/桌面小物/无人图，不挂 LoRA。

## 3. 出图用什么提示词（直接抄）

**通用骨架（Z-Image / FLUX 都吃中文核心词，FLUX 建议英文）：**
```
她的角色锚（每张都带）：KR1，1girl，黑色波浪长发、空气刘海、桃花眼、精致韩系淡妆、20 岁、柔和表情
场景：坐在窗边的藤椅 / 夜里写信 / 看着星海 …
光线：晨光逆光 / 月色 / 台灯暖光
风格：写实摄影 + 浅景深 + 胶片颗粒，或者 半写实插画
```
**三件套：**
- 房间·破晓（英文，Z-Image 用它）：`KR1, 1girl, black wavy hair with air bangs, peach-blossom eyes, soft makeup, sitting by the window with warm morning light, warm pink wall, linen curtain, velvet cushion, cherry-wood floor, dried flowers, shallow depth of field, film grain, 85mm portrait`
- 房间·守夜（写信）：`KR1, 1girl, quiet night, warm desk lamp, writing a letter, serious but soft eyes, deep plum and warm brown palette, candle-like light, shallow depth of field, film grain`
- 远山·无人插画（中文字交给 Qwen-Image）：`远山如黛，晨光从山脊后升起，天空从蜜桃色渐变到樱粉到樱花粉，远处山脚下一扇亮着的窗，极简、低饱和、胶片质感，竖构图 2:3`
**负向词**：除档位 A/B（Z-Image 带的模型基本不看 negative）外所有档位都要：`低质量，模糊，变形，多余的手指，畸形的手，文字水印，丑陋，过度磨皮，蜡像皮肤`。

## 4. 什么时候哪种工作流（一眼看懂）

| 你想干什么 | 用哪个 |
|---|---|
| 房间/星空/海报/无人插画（快） | 档位 A 或 B（Z-Image）/ 档位 D（FLUX schnell） |
| 她本人出现在画里（像 KR1） | 档位 C（USO，参考 KR1 正脸） |
| 图里要有中文字 | **档位 C 或魔搭 Qwen-Image**；其他模型中文字都糊 |
| 想做她的四连图/同人图 | 档位 C，同一张锚脸 `pick_kr_1_face` 出四次（换场景提示词，seed 各次随机或固定对比）；不要多张参考混喂 |

## 5. 红线（从 KR1 定稿守到现在，全适用）

1. 素材/LoRA 只能是生成图，不能用真人照训练；林离不进库。
2. 她的脸=KR1，别换脸、别混 KR 备选。
3. 不画苦痛/阴郁到道德边界的对她的画；不裸露她的裸体图（建模底板除外，且只留库里）。
4. 成图保留在 `design/yuandai/look/`，入不入 git 按 `design/yuandai/appearance/README.md` 的红线来，别进 git LFS 之外的外链。
5. 网上找到的任何“免费 KR1 风格包”一律别用——KR1 是我们自己的，不是别人的包。

来源：Comfy-Org 官方 workflow_templates 仓库（`https://github.com/Comfy-Org/workflow_templates`）的 `templates/` 目录原样拷贝，未改动；每个 JSON 内嵌说明里有模型直链。若以后 ComfyUI 提示节点版本不匹配，首先去 `管理器 → 更新节点`，其次看 issues 里的对应模板。

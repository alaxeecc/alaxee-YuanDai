# 远黛 LoRA 训练方案（v1，2026-12-11）

> 状态：**只出方案，未开训**。等主人拍板走哪条路。
> 依据：`design/yuandai/look/lora_dataset/` 17 对图+字幕（身份封闭集，12-17 清瑕疵后）；`design/yuandai/look/PROFILE.md` 第 1 节。

---

## 0. 先说结论（三条路选一条）

| 路线 | 基座 | 训练时长（4090） | 成本估算 | 适合什么时候 | 我的倾向 |
|---|---|---|---|---|---|
| **A 轻量身份档** | SDXL 写实底模 + LoRA | 25–40 分钟 | ≈ $0.3–0.6 起（含调试约 $1） | **现在**：先验证 17 张够不够锚住脸 | ★ 先走这条 |
| B 主力档 | FLUX.1-dev LoRA | 2–4 小时 | ≈ $0.7–3.6（社区云） / $1.8–3.6（安全云） | A 结果满意但细节不够（发丝、痣、皮肤质感） | 第二步 |
| C 不训 | 只用提示词 + 图生图 / 参考图 | 0 | 0 | 只是想先有稳定的图 | 备选 |

**建议：先 A 后 B。** A 花不到一杯咖啡的钱就能知道“痣会不会漂、脸稳不稳”，B 才是长期主力，但它贵 5–10 倍，先别赌。

---

## 1. 数据集现状（已具备）

| 项 | 情况 | 备注 |
|---|---|---|
| 图片 | 17 张 × 约 1024px 脸/半身裁切（12-17 清瑕疵后） | `.jpg`，同名字幕齐 |
| 字幕 | 17 个 `.txt` | 六段身份串 17/17 全含；`peach-blossom eyes` 14/17 |
| 触发词 | `ydchr` | 字幕首位，已复用 |
| 题材分布 | 正面 / 3-4 侧 / 笑 / 专注 / 半扎 / 低马尾 | **正侧、闭眼档缺位**（12-17 删了 `t_kr1_side`、`cand_03`），待重新生成补 |

**开训前必须补的两件事**

1. **痣要补进字幕。** 现在没有任何一条字幕写痣。不写，模型就学不到，会继续随机漂。建议在每张可见痣的图上补 `two small beauty marks on right cheek`（正面/半身）、`beauty mark below right eye` 等。
2. **分辨率要统一。** kohya 侧建议统一到 1024（SDXL bucket）或 768（FLUX 用的 bucket 也行），不要混 743×1024 和 739×1024 这种参差尺寸。

---

## 2. 路线 A：SDXL 轻量身份 LoRA

### 命令（kohya-ss/sd-scripts，`sdxl_train_network.py`）

```bash
accelerate launch --num_cpu_threads_per_process 1 sdxl_train_network.py \
  --pretrained_model_name_or_path="<写实向 SDXL 底模>" \
  --dataset_config="ydchr_sdxl.toml" \
  --output_dir="out" --output_name="ydchr_sdxl_v1" \
  --save_model_as=safetensors \
  --network_module=networks.lora --network_dim=32 --network_alpha=16 \
  --learning_rate=1e-4 --text_encoder_lr=5e-5 --unet_lr=1e-4 \
  --optimizer_type="AdamW8bit" --lr_scheduler="cosine" \
  --max_train_steps=1500 --save_every_n_epochs=1 \
  --mixed_precision="fp16" --gradient_checkpointing --cache_latents --cache_text_encoder_outputs \
  --min_bucket_reso=768 --max_bucket_reso=1280 --resolution=1024,1024
```

| 参数 | 值 | 为什么 |
|---|---|---|
| `network_dim` / `alpha` | 32 / 16 | 单角色小样本起点，留意过拟合 |
| 学习率 | 1e-4（TE 5e-5） | 官方 LoRA 建议 1e-4–1e-3，取低端稳 |
| 步数 | 上限 1500 | 原方案的上限，尚未用 17 张验证；对比中间检查点，不默认最后一步最好 |
| 冷却 | cosine | 末段收敛平滑，比 constant 稳 |

### 验收（不通过就不进 B）

出图跑同一组 12 个固定提示词（正面、3/4、侧、笑、闭眼、半扎、低马尾、全身、书桌、窗边、暗调、街头），逐张对照 `PROFILE.md` 第 3 节清单：

- ✅ 脸型/下巴/鼻头三项都对
- ✅ 痣在右侧两颗（数量、带位允许 ±1cm 漂）
- ✅ 发型不变形
- ❌ 出现塑料感、锥子脸、欧美硬朗 → 直接判废

---

## 3. 路线 B：FLUX.1-dev LoRA（主力）

### 命令（`flux_train_network.py`，官方文档示例改过）

```bash
accelerate launch --num_cpu_threads_per_process 1 flux_train_network.py \
  --pretrained_model_name_or_path="flux1-dev.safetensors" \
  --clip_l="clip_l.safetensors" --t5xxl="t5xxl_fp16.safetensors" --ae="ae.safetensors" \
  --dataset_config="ydchr_flux.toml" \
  --output_dir="out" --output_name="ydchr_flux_v1" \
  --save_model_as=safetensors \
  --network_module=networks.lora_flux --network_dim=16 --network_alpha=1 \
  --learning_rate=1e-4 --optimizer_type="AdamW8bit" --lr_scheduler="constant" \
  --max_train_epochs=10 --save_every_n_epochs=1 \
  --mixed_precision="fp16" --gradient_checkpointing \
  --blocks_to_swap=18 --cache_text_encoder_outputs --cache_latents \
  --guidance_scale=1.0 --timestep_sampling="flux_shift" --model_prediction_type="raw"
```

| 参数 | 值 | 为什么 |
|---|---|---|
| `network_dim` / `alpha` | 16 / 1 | FLUX 官方示例档，别照 SDXL 开 32 |
| `network_module` | `networks.lora_flux` | FLUX 专用模块名，不是 `networks.lora` |
| `timestep_sampling` | `flux_shift` | 官方示例；也可试 `sigmoid` |
| `model_prediction_type` | `raw` | FLUX dev 用 |
| `guidance_scale` | 1.0 | FLUX dev 单步 guidance 固定的写法 |
| 学习率 | 1e-4 | 官方示例值 |

| 注意点 | 说明 |
|---|---|
| 显存 | 24G 4090 要开 `--blocks_to_swap=18`，否则 T5-XXL 塞不下 |
| `network_dim=16` | FLUX 官方示例给的档，别照着 SDXL 开 32 |
| 单图 VRAM 峰值 | 约 20–22GB，**4090 24G 是底线**，4090D 或 4080 需降 batch/bucket |
| 数据 | bucket 分辨率建议 768 或 1024，长边 1024 以内即可 |

### 成本（2026-12-11 查价）

| 平台档位 | 单价 | 3 小时估 |
|---|---|---|
| RunPod Community Cloud | ≈ $0.34/h | ≈ **$1.0** |
| RunPod Secure Cloud | ≈ $0.89/h | ≈ **$2.7** |
| 灼见 A（SDXL 轻量） | ≈ $0.34/h × 0.7h | ≈ **$0.25** |

> 还没算账号/存储费用（RunPod 网络卷 $0.07/GB/月，FLUX 那套模型文件约 30GB ≈ $2.1/月）。**首次跑要下载 30GB 底模，一次约 10–20 分钟带宽开销。**

---

## 4. 每个阶段结束后我要交的东西

1. **训练日志**：loss 曲线、显存峰值、实际耗时
2. **12 张固定提示词出图对比**（同 prompt 同 seed vs 底模）
3. **PROFILE.md 第 3 节一票否决清单过筛结果**
4. **最终 `.safetensors` 文件路径 + 在 ComfyUI 里怎么挂的说明**

---

## 5. 要主人拍板的

| # | 事项 | 我需要你给什么 |
|---|---|---|
| 1 | 走 A / B / 先 A 后 B | 一句“A”或“B”或“都行” |
| 2 | 租哪家 | 我建议 **RunPod Community Cloud**（$0.34/h） |
| 3 | SDXL 走哪个底模 | 你手里有没有认的写实底模？没有我从 Civitai 挑三个候选给你选 |
| 4 | FLUX 底模去哪拿 | black-forest-labs/FLUX.1-dev 需要 HF 账号授权页面点同意（要约 2 分钟） |
| 5 | 训练期间有没有不能碰的数据/文件夹 | 我会在独立目录里跑，不碰 `look/` |

---

## 6. 参考来源

- kohya-ss/sd-scripts `docs/train_network_README-zh.md`（LoRA 通用参数、learning_rate 1e-4–1e-3 建议）
- kohya-ss/sd-scripts `docs/flux_train_network.md`（FLUX 专用脚本、`blocks_to_swap`、`flux_shift`）
- RunPod RTX 4090 价格：$0.34/h（Community Cloud）– $0.89/h（Secure Cloud），2026-12-11 查

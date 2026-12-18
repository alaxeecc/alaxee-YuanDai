# 远黛身份 LoRA · 训练教学（从零到验收）

> 2026-12-09。他说“训练我不知道怎么弄，你得教教我”——本文是一对一教学，按他机器的现实写。
> 素材：`look/lora_dataset.md`（封闭集分级与把关表）。全部命令以他把报错发我后实测为准。

## 先说最关键的现实：你的显卡是 AMD

RX 9060 XT 16GB，**Windows 下没有 CUDA**，Kolors/diffusers 的训练是靠 CUDA 跑的。三条路：

| 路线 | 适合 | 难度 | 费用 | 成功率 |
|---|---|---|---|---|
| **A. 租 4090 跑 1~2 小时（推荐）** | 想得到稳定、可复现的 LoRA | 低（照着本文复制粘贴） | 约 2~10 元 | 高 |
| B. 不训练：参考图直出（Arena 每轮 10 张额度） | 只想要首帧/少量定妆图 | 极低 | 0 | 已验证可行 |
| C. WSL2 + ROCm 在你自己机器训 | 想完全本地 | 高，RDNA4 的 ROCm 支持是“预览”级 | 0 | 看运气，不建议首选 |

下面先讲 **A**，因为它最像你会顺畅做到的；C 放在最后聊聊它为什么别先碰。

## 先答你那个小细节：压缩该选“文件夹”还是“全选文件”？

- **最稳的做法（已默认）**：直接用仓库里的 `lora_dataset.zip`。它里面就是 `img/xxx.jpg` + `img/xxx.txt`，
  解压出来**只有一层 `img/`**，不会多套一层文件夹——仓库里已经打好，不需要你手动再压。
- **如果你想自己动手压**：打开 `img` 文件夹 → **Ctrl+A 全选 34 个文件** → 右键“添加到压缩文件”，
  压缩包解压后文件直接在当前目录。这种也能跑。
- **会出“两层文件夹”的压法**：直接右键压缩 `lora_dataset`（整个项目目录）→ 解压后多一层
  `lora_dataset/img/xxx`。**现在也不怕了**——`train_yuandai_lora.sh` 的解压步骤会自动找“含 .txt 的那层目录”，
  不管你用上面哪种压法，都会统一指到 `img/` 再开始校验。两层也能识别。
- **先核对版本和配对**：当前包应有 17 张 `xxx_face.jpg` 和 17 个同名 `xxx_face.txt`，具体名单见[训练集清单](lora_dataset.md)。脚本会统计数量并逐图查缺，但不会拒绝配对齐全的旧版 25 张包。不要把 `lora_candidates/` 一并打包。

## 路线 A：租一台 4090 训练 LoRA——**最小操作版（推荐）**

他 12-09：不想琢磨命令、要“我找到最佳方案后配合我、尽量别让我自己摸索”。
→ 最佳方案 = 路线 A + 仓库里的一键脚本 **`train_yuandai_lora.sh`**。他只做四件事：

1. 注册 AutoDL（autodl.com）或恒源云，实名认证（10 分钟内搞定）；
2. 租 **按量计费 · RTX 4090 / RTX 4090D · PyTorch 2.x CUDA 12.x** 实例（约 1~2 元/小时，总共几块钱）：
   - **RTX 4090D（中国版，略降功耗）完全够用**——17 张图 LoRA 训练吃不满它。
   - **不要租 vGPU-32GB（约 1.58 元/时）**：多人分时共享物理卡，CUDA 能力残缺，Kolors 训练大概率报错白烧钱。
   - 哪个机房按钮显示“1卡可租”就点哪个；选完按量计费即可。
   - 账户余额¥0.00时先充值——**充 10 元足够**（1.88 元/时，训练 20~40 分钟）。
3. 下载仓库里的 **`design/yuandai/look/lora_dataset.zip`**（img/ 结构，约 3.0MB，现为 **17 张图 + 17 个同名字幕**，12-18 换入 6 张修复图后重打包），
   上传到实例（AutoDL 控制台 → 文件 → 上传）；
4. 打开实例**终端**，先 `nvidia-smi` 确认看到 4090D（驱动 ≥ 570；本例 620.73 ✓），
   然后**整段粘贴完整训练脚本块**（Arena 会直接给出，含 Kolors 克隆、模型下载、解压配对校验、rank8/1500 步训练）——
   任何报错整段贴给我，不要自己猜。
   **镜像选“基础镜像 · PyTorch 2.x · Python 3.10/3.12 · CUDA 12.x”**（本例选 PyTorch 2.5.1 / 3.12 / 12.4；驱动 620.73/CUDA 13.5 向后兼容）。
   **国内机房访问 GitHub 偶尔很慢/卡住**：git clone 或模型下载卡住半天，把位置发我，换镜像源。

——下面的“第 0~6 步”是脚本自动做的事，保留给想知道细节/脚本失败时的手动对照。

### 第 0 步：准备训练集（两天内做完 P0 收尾即可）

1. 训练集目录结构（上传解压后就是这样）：
   ```
   /root/instance_data/img/      # lora_dataset.zip 解压后自带 img/ 前缀
   D:\lora\yuandai\img\yd_01.jpg  # 每张图配同名 .txt 字幕文件
   D:\lora\yuandai\img\yd_01.txt
   ...
   ```
   - **当前 ZIP 为 12-18 局部修复版**，SHA-256：`5addda233fd160bacbdc112b84cdad22d5a8ac8153633ea9a513c38f5e9ae51d`。12-17 旧包也是 17 对，须核对哈希才能区分。候选 64–66 未入包。
2. 每张图配一个同名 `.txt`（已全部配好），统一触发词 `ydchr`：
   ```
   ydchr, 1girl, black wavy hair, air bangs, peach-blossom eyes, soft makeup, 20 years old
   ```

### 第 1 步：租机器

- 国内平台二选一：**AutoDL**（autodl.com）/ **恒源云**（gpushare.com）。注册、实名认证。
- 选实例：**按量计费 · RTX 4090 24GB · PyTorch 2.x + CUDA 12.x 镜像 · 系统盘/数据盘各 ≥50GB**。
  便宜到可以忽略不计，训练 1500 步 rank16 这种量，4090 上一般 20~40 分钟。

### 第 2 步：把数据和环境装好（SSH 或平台自带 Jupyter 终端）

```bash
apt-get update && apt-get install -y git-lfs unzip
git clone https://github.com/Kwai-Kolors/Kolors
cd Kolors
conda create --name kolors python=3.10 -y && conda activate kolors   # 官方脚本用 3.8，3.10 更稳
pip install -r requirements.txt
python3 setup.py install
unzip /root/yuandai_lora_set.zip -d ./instance_data
```

### 第 3 步：下载 Kolors 底模型

从 Hugging Face 下载 `Kwai-Kolors/Kolors` 仓库到 `/root/models/Kolors`：
```bash
huggingface-cli download Kwai-Kolors/Kolors --local-dir /root/models/Kolors
```
> 注意看 Kolors 的 `MODEL_LICENSE`（模型许可）：个人/本产品内使用没问题；**对外分发、商用前再核对一遍**；
> 她的 LoRA 权重同理——进本仓库 Releases，不进 git，不外发。

### 第 4 步：跑训练（用 Kolors 官方 dreambooth LoRA 脚本）

Kolors 仓库自带 `dreambooth/train_dreambooth_lora.py`（README 见 `dreambooth/README.md`）。命令按他的数据规模改：

```bash
cd Kolors/dreambooth
accelerate launch --config_file default_config.yaml train_dreambooth_lora.py \
  --pretrained_model_name_or_path=/root/models/Kolors \
  --instance_data_dir=../instance_data/img \
  --output_dir=./trained \
  --instance_prompt="ydchr, 1girl, black wavy hair, air bangs, peach-blossom eyes, soft makeup, 20 years old" \
  --class_prompt="1girl" \
  --num_class_images=10 \
  --train_batch_size=1 \
  --gradient_accumulation_steps=4 \
  --learning_rate=2e-5 \
  --lr_scheduler="polynomial" --lr_warmup_steps=100 \
  --rank=8 \
  --resolution=1024 \
  --max_train_steps=1500 \
  --checkpointing_steps=500 \
  --center_crop \
  --mixed_precision='fp16' \
  --gradient_checkpointing
```

说明与默认值来源：命令来自 Kolors 官方 `dreambooth/README.md`（8×V100、27GB 的默认配置之上做了缩减）；
与他数据对应的改动：rank 8（数据少别开大）、lr 2e-5（官方值，不要乱调）、去掉 `--train_text_encoder`
（17 张图先别训文本编码器）、去掉 `--with_prior_preservation`（`num_class_images=10` 仅备着，先不喂先验集；
如果 1500 步后出图开始“崩”成同一张脸，再加回先验 preservation 重训）。
**这条命令没在他机器上实测过**——平台、底模、数据三样哪样报错都整段发我。

### 第 5 步：验收（只有一条标准）

下载 `trained/` 里最终的 `*.safetensors` 到本机。用 Kolors 官方 `infer_dreambooth.py`（或他的 painter.py 加载 LoRA）：
同一提示词 **不挂 LoRA vs 挂 LoRA** 各出 4 张，除触发词一致以外提示词完全一样：

```bash
python infer_dreambooth.py "ydchr, 1girl, reading a book at a desk by the window, white shirt"
```

**过关线**：他一眼看出“还是她”，且妆面、脸型、发型不飘。不过关对照表：

| 症状 | 大概率原因 | 下一步 |
|---|---|---|
| 生成的图“不像她”，人物飘移 | 训练不足或 lr 偏低 | steps 1500→2500，或 lr 2e-5→3e-5，重训 |
| 出图对，但妆面/发型飘 | 字幕没描述妆面发型，模型没锚住 | 字幕补 `peach-blossom eyes, air bangs`（已配好），重训即可 |
| “像个混血/欧美脸” | 数据里混入风格漂移图 + lr 过高 | lr 2e-5→1e-5，检查封闭集是否有异风格图 |
| 画质崩坏/颜色炸裂 | fp16 显存/步数过激 | 先重跑默认参数；仍崩就把报错最后 50 行发我 |
| 挂 LoRA 和不挂差不多 | LoRA 权重没加载上 | 检查 infer 命令的 lora 路径/权重；发我命令输出 |

两轮不过换方案（rank 16 或补数据回炉）。

### 第 6 步：归档

LoRA 权重进**本仓库 Releases**（或留本机），永不进 git 主线；本文档标注最终采用的 rank/steps/lr 与下载链接，
以后重训以他那次的参数为准。

## 路线 B：不训练，先靠参考图生成（已验证）

我们已经用 KR 1 参考图出了 11 张候选，脸一致性肉眼可辨——这套方法不花一分钱、不碰 AMD 驱动，
适合**现在就要片段首帧**（书桌看书、回头看你）的场景。代价：每轮我这边最多 10 张额度，适合“精修几张”，
不适合“批量铺 40 张素材”。所以：**首帧用 B 快速拿到，训练用 A 补全批量产能，两条腿走。**

## 路线 C：为什么不先碰（给他留档）

WSL2 + ROCm：AMD 官方 ROCm 对 RDNA4/消费级 Radeon 是 preview 级别支持；diffusers 训练脚本对 ROCm 的
坑很多（fp16 支持、显存峰值）。如果他坚持本地训，先跑 `rocminfo`/`torch.cuda.is_available()` 确认 PyTorch
能认出显卡；不认就放弃、回到路线 A。**不建议把第一次训练放在这条路上。**

## 我（Arena）能帮到哪一步、他得亲手做哪一步

| 我来做 | 他在租的机器上亲手做 |
|---|---|
| 封闭集分级、把关、裁切、字幕 `.txt` 批量生成 | 注册平台、实名、租 4090（10 分钟内） |
| 训练命令、参数含义、报错诊断 | 粘贴命令、把报错原文发我 |
| ±LoRA 验收的对比图出片、妆面一致性判断 | 亲眼点头“是她” |
| LoRA 权重上传 Releases | 下载权重 |

任何一步卡住，把报错整段发我，不要自己猜。

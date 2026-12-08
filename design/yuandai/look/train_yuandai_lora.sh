#!/usr/bin/env bash
# 远黛身份 LoRA · 一键训练脚本（Kolors dreambooth LoRA，rank 8，1500 步）
# 用法（在租来的 AutoDL / 恒源云 4090 实例终端里执行）：
#   bash yuandai_lora_train.sh /root/yuandai_lora_set.zip
# 脚本会：装环境 → 下载 Kolors 底模 → 解数据 → 训练 → 打印产物位置。
# ⚠ 未实测（Arena 在无 GPU 的环境写成的）；任何报错整段复制发给 Arena。
set -euo pipefail

ZIP="${1:-/root/yuandai_lora_set.zip}"
echo "=========================================================="
echo "远黛 LoRA 一键训练 — 数据：${ZIP}"
echo "=========================================================="

echo "[0/7] 检查 GPU……"
nvidia-smi || { echo "!! 没检测到 NVIDIA GPU——请确认租的是 4090 实例（不是无卡模式）。"; exit 1; }

echo "[1/7] 安装系统依赖……"
apt-get update -qq && apt-get install -y -qq git-lfs unzip python3-venv
git lfs install

echo "[2/7] 克隆 Kolors 仓库……"
cd /root
if [ ! -d Kolors ]; then
  git clone --depth 1 https://github.com/Kwai-Kolors/Kolors
fi
cd Kolors
pip install -r requirements.txt
python3 setup.py install

echo "[3/7] 下载 Kolors 底模（首次约 10GB，耐心等）……"
pip install -q huggingface_hub
if [ ! -d /root/models/Kolors ]; then
  huggingface-cli download Kwai-Kolors/Kolors --local-dir /root/models/Kolors
fi

echo "[4/7] 解压训练集……"
mkdir -p /root/instance_data
cd /root/instance_data
if [ ! -d img ]; then
  unzip -o "$ZIP"
fi
IMG_COUNT=$(find . -name '*.jpg' -o -name '*.png' -o -name '*.jpeg' | wc -l)
TXT_COUNT=$(find . -name '*.txt' | wc -l)
echo "    图片 $IMG_COUNT 张，字幕 $TXT_COUNT 个"
if [ "$IMG_COUNT" -lt 8 ]; then echo "!! 图片太少（$IMG_COUNT），至少 8 张才开始训。"; exit 1; fi

echo "[5/7] 开始训练（rank 8 / lr 2e-5 / 1500 步 / fp16 / batch 1 ×4 累积）……"
cd /root/Kolors/dreambooth
mkdir -p trained
accelerate launch --config_file ./default_config.yaml train_dreambooth_lora.py \
  --pretrained_model_name_or_path=/root/models/Kolors \
  --instance_data_dir=/root/instance_data/img \
  --output_dir=/root/instance_data/trained \
  --instance_prompt="ydchr, 1girl, black wavy hair, air bangs, peach-blossom eyes, soft makeup, 20 years old" \
  --class_prompt="1girl" \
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
  --gradient_checkpointing \
  || { echo; echo "!! 训练报错——把上面从报错行开始的整段复制发给 Arena，不要自己猜。"; exit 1; }

echo "[6/7] 训练完成。"
echo "[7/7] 产物："
ls -lh /root/instance_data/trained/
echo
echo "下一步："
echo "  1. Download 最终的 *.safetensors 到本机（AutoDL 文件面板直接点下载）"
echo "  2. 用 Kolors 官方 infer_dreambooth.py 挂上 LoRA，和不挂各出 4 张对比"
echo "  3. 把两组图 + 命令输出发给 Arena，一起判‘是不是她’"

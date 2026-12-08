#!/usr/bin/env bash
# 远黛身份 LoRA · 一键训练脚本（Kolors dreambooth LoRA，rank 8，1500 步）
# 用法（在租来的 AutoDL / 恒源云 4090 实例终端里执行，二选一）：
#   bash yuandai_lora_train.sh /root/lora_dataset.zip        # 用他下载的最新 zip
#   bash yuandai_lora_train.sh                               # 默认找 /root/lora_dataset.zip
# ⚠ 未实测。任何报错整段复制发给 Arena。
set -euo pipefail

ZIP="${1:-/root/lora_dataset.zip}"
echo "=========================================================="
echo "远黛 LoRA 一键训练 — 数据：${ZIP}"
echo "=========================================================="

echo "[0/8] 检查 GPU……"
nvidia-smi || { echo "!! 没检测到 NVIDIA GPU——请确认租的是 4090 实例（不是无卡模式）。"; exit 1; }

echo "[1/8] 安装系统依赖……"
apt-get update -qq && apt-get install -y -qq git-lfs unzip python3-venv gawk
git lfs install

echo "[2/8] 克隆 Kolors 仓库……"
cd /root
if [ ! -d Kolors ]; then
  git clone --depth 1 https://github.com/Kwai-Kolors/Kolors
fi
cd Kolors
pip install -r requirements.txt
python3 setup.py install

echo "[3/8] 下载 Kolors 底模（首次约 10GB，耐心等；已下过会跳过）……"
pip install -q huggingface_hub
if [ ! -d /root/models/Kolors ]; then
  huggingface-cli download Kwai-Kolors/Kolors --local-dir /root/models/Kolors
fi

echo "[4/8] 解压训练集（自动识别 zip 内目录结构，两种打包法都行）……"
rm -rf /root/instance_data
mkdir -p /root/instance_data
cd /root/instance_data
unzip -o "$ZIP" >/dev/null

# 自动找到“既有 .jpg/.png 又有同名 .txt”的那层目录：把它统一指到 /root/instance_data/img
PAIR_DIR=$(find /root/instance_data -name '*.txt' -print0 | xargs -0 -n1 dirname | sort | uniq -c | sort -rn | awk 'NR==1{print $2}')
if [ -z "${PAIR_DIR:-}" ]; then
  echo "!! 解压后没找到任何 .txt 字幕——zip 不对，确认上传的是 lora_dataset.zip。"
  exit 1
fi
mkdir -p /root/instance_data/img
cp -a "$PAIR_DIR"/. /root/instance_data/img/

echo "[5/8] 校验图↔字幕配对……"
cd /root/instance_data/img
IMG_COUNT=$(find . -maxdepth 1 \( -iname '*.jpg' -o -iname '*.jpeg' -o -iname '*.png' \) | wc -l)
TXT_COUNT=0; MISSING=0
for img in *.jpg *.jpeg *.png; do
  [ -e "$img" ] || continue
  if [ ! -f "${img%.*}.txt" ]; then echo "    缺字幕: $img"; MISSING=$((MISSING+1)); fi
done
TXT_COUNT=$(find . -maxdepth 1 -iname '*.txt' | wc -l)
echo "    图片 $IMG_COUNT 张，字幕 $TXT_COUNT 个，缺字幕 $MISSING 个"
if [ "$IMG_COUNT" -lt 8 ]; then echo "!! 图片太少（$IMG_COUNT），至少 8 张才开始训。"; exit 1; fi
if [ "$MISSING" -gt 0 ]; then echo "!! 有图没有同名字幕，先修再训（整段发给 Arena）。"; exit 1; fi

echo "[6/8] 开始训练（rank 8 / lr 2e-5 / 1500 步 / fp16 / batch 1 ×4 累积）……"
cd /root/Kolors/dreambooth
mkdir -p /root/instance_data/trained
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

echo "[7/8] 训练完成。"
echo "[8/8] 产物位置："
ls -lh /root/instance_data/trained/
echo
echo "下一步："
echo "  1. 在 AutoDL 文件面板里下载 *.safetensors 到本机"
echo "  2. 用 Kolors 官方 infer_dreambooth.py 挂上 LoRA，和不挂各出 4 张对比"
echo "  3. 把两组图发给 Arena，一起判‘是不是她’"

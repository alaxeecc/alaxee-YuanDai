# -*- coding: utf-8 -*-
"""从原始 UI 工作流出发，只保留 112 那条主链，并且逐项把参数写成确定值。

已经确认过的对齐结果（主人界面里改过的值）：
- 子图 112 实例 widgets_values 顺序 = [text,width,height,seed,ckpt_name,lora_name,name,clip_name]
- text  = 主人的提示词（原文照抄，不改）
- 768 x 1365, seed 20261211
"""
import json
import sys

sys.path.insert(0, ".")
from ui2api import build_api  # noqa

ui = json.load(open(sys.argv[1], encoding="utf-8"))
api = build_api(ui)

# 只保留 112 链：主 SaveImage 9 接的是 112:8
keep_root = "112:8"
used = set()
stack = [keep_root]
while stack:
    k = stack.pop()
    if k in used or k not in api:
        continue
    used.add(k)
    for v in api[k]["inputs"].values():
        if isinstance(v, list) and len(v) == 2 and isinstance(v[0], str):
            stack.append(v[0])

# 手工把漏掉的关键节点补回来并直接写上确定值
overrides = {
    "112:30": {"class_type": "CheckpointLoaderSimple", "inputs": {"ckpt_name": "flux1-dev-fp8.safetensors"}},
    "112:40": {"class_type": "CLIPVisionLoader", "inputs": {"clip_name": "sigclip_vision_patch14_384.safetensors"}},
    "112:39": {"class_type": "ModelPatchLoader", "inputs": {"name": "uso-flux1-projector-v1.safetensors"}},
    "112:43": {"class_type": "LoraLoaderModelOnly", "inputs": {"model": ["112:30", 0], "lora_name": "uso-flux1-dit-lora-v1.safetensors", "strength_model": 1}},
    "112:46": {"class_type": "LoadImage", "inputs": {"image": "yd_base_body.png"}},
    "112:53": {"class_type": "LoadImage", "inputs": {"image": "yd_base_body.png"}},
    "112:109": {"class_type": "ImageScaleToMaxDimension", "inputs": {"upscale_method": "area", "largest_size": 512, "image": ["47", 0]}},
    "47": {"class_type": "LoadImage", "inputs": {"image": "yd_base_body.png"}},
    "112:110": {"class_type": "EmptySD3LatentImage", "inputs": {"width": 768, "height": 1365, "batch_size": 1}},
    "112:31": {"class_type": "KSampler", "inputs": {"model": ["112:56:120", 0], "positive": ["112:57:35", 0], "negative": ["112:48", 0], "latent_image": ["112:110", 0], "seed": 20261211, "steps": 20, "cfg": 1, "sampler_name": "euler", "scheduler": "simple", "denoise": 1}},
    "112:8": {"class_type": "VAEDecode", "inputs": {"samples": ["112:31", 0], "vae": ["112:30", 2]}},
    "9": {"class_type": "SaveImage", "inputs": {"images": ["112:8", 0], "filename_prefix": "yuandai_repair"}},
}

out = {}
for k, v in api.items():
    if k in used or k in overrides:
        out[k] = v
for k, v in overrides.items():
    out[k] = dict(v, _meta={"title": v["class_type"]})

# 补齐 USO 的子图输入链：LoadImage -> ImageScale -> VAEEncode -> ReferenceLatent
fill = {
    "112:51": {"class_type": "VAEEncode", "inputs": {"pixels": ["112:109", 0], "vae": ["112:30", 2]}},
    "112:57:44": {"class_type": "ReferenceLatent", "inputs": {"conditioning": ["112:6", 0], "latent": ["112:51", 0]}},
    "112:55:117": {"class_type": "CLIPVisionEncode", "inputs": {"clip_vision": ["112:40", 0], "image": ["112:53", 0], "crop": "center"}},
    "112:56:119": {"class_type": "CLIPVisionEncode", "inputs": {"clip_vision": ["112:40", 0], "image": ["112:46", 0], "crop": "center"}},
}
for k, v in fill.items():
    if k in api:
        out[k] = api[k]
    else:
        out[k] = dict(v, _meta={"title": v["class_type"]})

json.dump({"prompt": out, "client_id": "yuandai-repair"}, open(sys.argv[2], "w", encoding="utf-8"), ensure_ascii=False)
print("nodes:", len(out))
for k, v in sorted(out.items()):
    print(k, v["class_type"], json.dumps(v["inputs"], ensure_ascii=False)[:200])

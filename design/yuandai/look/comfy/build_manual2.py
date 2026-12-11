# -*- coding: utf-8 -*-
"""按 ComfyUI 实际 object_info 修正 USO 链并提交。

USOStyleReference 的真输入：model, model_patch, clip_vision_output（不是 image）
所以 CLIPVisionEncode 必须接在 LoadImage 上，输出 CLIP_VISION_OUTPUT 再进 USO。
"""
import json
import sys


def build(seed=20261211, w=768, h=1365, prefix="yuandai_repair", text=None):
    api = {
        "1": {"class_type": "CheckpointLoaderSimple", "inputs": {"ckpt_name": "flux1-dev-fp8.safetensors"}},
        "2": {"class_type": "LoraLoaderModelOnly", "inputs": {"model": ["1", 0], "lora_name": "uso-flux1-dit-lora-v1.safetensors", "strength_model": 1}},
        "3": {"class_type": "ModelPatchLoader", "inputs": {"name": "uso-flux1-projector-v1.safetensors"}},
        "4": {"class_type": "CLIPVisionLoader", "inputs": {"clip_name": "sigclip_vision_patch14_384.safetensors"}},
        "5": {"class_type": "LoadImage", "inputs": {"image": "yd_base_body.png"}},
        "6": {"class_type": "ImageScaleToMaxDimension", "inputs": {"upscale_method": "area", "largest_size": 512, "image": ["5", 0]}},
        "7": {"class_type": "VAEEncode", "inputs": {"pixels": ["6", 0], "vae": ["1", 2]}},
        "15": {"class_type": "CLIPVisionEncode", "inputs": {"clip_vision": ["4", 0], "image": ["5", 0], "crop": "none"}},
        "32": {"class_type": "USOStyleReference", "inputs": {
            "model": ["2", 0], "model_patch": ["3", 0], "clip_vision_output": ["15", 0]}},
        "33": {"class_type": "USOStyleReference", "inputs": {
            "model": ["32", 0], "model_patch": ["3", 0], "clip_vision_output": ["15", 0]}},
        "8": {"class_type": "CLIPTextEncode", "inputs": {"clip": ["1", 1], "text": text}},
        "34": {"class_type": "FluxGuidance", "inputs": {"conditioning": ["8", 0], "guidance": 3.5}},
        "35": {"class_type": "ReferenceLatent", "inputs": {"conditioning": ["34", 0], "latent": ["7", 0]}},
        "36": {"class_type": "FluxKontextMultiReferenceLatentMethod", "inputs": {"conditioning": ["35", 0], "reference_latents_method": "uxo/uno"}},
        "9": {"class_type": "CLIPTextEncode", "inputs": {"clip": ["1", 1], "text": ""}},
        "10": {"class_type": "ConditioningZeroOut", "inputs": {"conditioning": ["9", 0]}},
        "11": {"class_type": "EmptySD3LatentImage", "inputs": {"width": w, "height": h, "batch_size": 1}},
        "12": {"class_type": "KSampler", "inputs": {
            "model": ["33", 0], "positive": ["36", 0], "negative": ["10", 0], "latent_image": ["11", 0],
            "seed": seed, "steps": 20, "cfg": 1, "sampler_name": "euler", "scheduler": "simple", "denoise": 1}},
        "13": {"class_type": "VAEDecode", "inputs": {"samples": ["12", 0], "vae": ["1", 2]}},
        "14": {"class_type": "SaveImage", "inputs": {"images": ["13", 0], "filename_prefix": prefix}},
    }
    for k, v in api.items():
        v["_meta"] = {"title": v["class_type"]}
    return api


TEXT = (
    "ydchr, 1girl, 20 years old, full body standing shot, barefoot, natural relaxed standing pose, "
    "black long wavy hair with wispy center-parted air bangs, peach-blossom eyes with slightly upturned outer corners, "
    "small round slightly upturned nose, plump glossy soft-pink lips, two small beauty marks on the right cheek "
    "(one under the right eye, one below the right mouth corner), korean style light makeup, soft pink blush, "
    "fair skin with warm pink undertone, visible natural skin texture and pores, hourglass figure, slim waist, "
    "wide hips, long straight legs, 7.5 head proportions, soft even studio lighting, plain light grey seamless "
    "background, photorealistic, 85mm lens, film grain"
)

if __name__ == "__main__":
    api = build(seed=int(sys.argv[1]), w=int(sys.argv[2]), h=int(sys.argv[3]), prefix=sys.argv[4], text=TEXT)
    json.dump({"prompt": api, "client_id": "yuandai-repair"}, open("uso_run_final.json", "w", encoding="utf-8"), ensure_ascii=False)
    print("built", len(api))

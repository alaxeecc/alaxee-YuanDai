# -*- coding: utf-8 -*-
"""手工按 UI 里核实的连线，拼出 112 主链的 API 格式并提交运行。

核实来源：uso_repair_submitted.json 里子图 db9e0685 的 nodes/links。
链路：LoadImage(47) -> ImageScaleToMaxDimension(109) -> VAEEncode(51)
      CLIPVisionLoader(40) + LoadImage(53) -> 子图 a1f45003(55)
      + LoraLoaderModelOnly(43) + ModelPatchLoader(39)
LoadImage(46) + 上面得到的 MODEL -> 子图 64e7e94b(56) -> KSampler(31)
CLIPTextEncode(6) -> FluxGuidance(FluxGuidance 子图) -> KSampler positive
"""
import json
import sys

TEXT = (
    "ydchr, 1girl, 20 years old, full body standing shot, barefoot, natural relaxed standing pose, "
    "black long wavy hair with wispy center-parted air bangs, peach-blossom eyes with slightly upturned outer corners, "
    "small round slightly upturned nose, plump glossy soft-pink lips, two small beauty marks on the right cheek "
    "(one under the right eye, one below the right mouth corner), korean style light makeup, soft pink blush, "
    "fair skin with warm pink undertone, visible natural skin texture and pores, hourglass figure, slim waist, "
    "wide hips, long straight legs, 7.5 head proportions, soft even studio lighting, plain light grey seamless "
    "background, photorealistic, 85mm lens, film grain"
)


def main():
    seed = int(sys.argv[1]) if len(sys.argv) > 1 else 20261211
    w = int(sys.argv[2]) if len(sys.argv) > 2 else 768
    h = int(sys.argv[3]) if len(sys.argv) > 3 else 1365
    prefix = sys.argv[4] if len(sys.argv) > 4 else "yuandai_repair"

    api = {
        "1": {"class_type": "CheckpointLoaderSimple", "inputs": {"ckpt_name": "flux1-dev-fp8.safetensors"}},
        "2": {"class_type": "LoraLoaderModelOnly", "inputs": {"model": ["1", 0], "lora_name": "uso-flux1-dit-lora-v1.safetensors", "strength_model": 1}},
        "3": {"class_type": "ModelPatchLoader", "inputs": {"name": "uso-flux1-projector-v1.safetensors"}},
        "4": {"class_type": "CLIPVisionLoader", "inputs": {"clip_name": "sigclip_vision_patch14_384.safetensors"}},
        "5": {"class_type": "LoadImage", "inputs": {"image": "yd_base_body.png"}},
        "6": {"class_type": "ImageScaleToMaxDimension", "inputs": {"upscale_method": "area", "largest_size": 512, "image": ["5", 0]}},
        "7": {"class_type": "VAEEncode", "inputs": {"pixels": ["6", 0], "vae": ["1", 2]}},
        # 子图 a1f45003 = 建立 USO 风格参考 32
        "32": {"class_type": "USOStyleReference", "inputs": {
            "clip_vision": ["4", 0], "image": ["5", 0], "model": ["2", 0], "model_patch": ["3", 0]}},
        # 子图 64e7e94b = 把风格参考并入模型，得到 33
        "33": {"class_type": "USOStyleReference", "inputs": {
            "clip_vision": ["4", 0], "image": ["5", 0], "model": ["32", 0], "model_patch": ["3", 0]}},
        "8": {"class_type": "CLIPTextEncode", "inputs": {"clip": ["1", 1], "text": TEXT}},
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
    json.dump({"prompt": api, "client_id": "yuandai-repair"}, open("uso_run_final.json", "w", encoding="utf-8"), ensure_ascii=False)
    print("built", len(api), "nodes;", w, "x", h, "seed", seed)


if __name__ == "__main__":
    main()

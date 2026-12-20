# -*- coding: utf-8 -*-
"""SDXL 图生图修脸实测：RealVisXL V5 + 低重绘幅度，看速度和效果。

用法: python sdxl_i2i.py [ckpt] [denoise] [seed]
"""
import json
import sys
import time
import urllib.request

HOST = "http://127.0.0.1:8188"

POS = (
    "photo of a 20 year old east asian woman, full body standing, barefoot, "
    "black long wavy hair with wispy see-through center parted air bangs, "
    "peach blossom eyes slightly upturned outer corners, small round slightly upturned nose, "
    "full pink lips, small chin, two small beauty marks on the right cheek, "
    "pale pink korean style makeup, dewy skin with visible pores and fine texture, "
    "natural window light, plain light grey background, shot on 85mm lens, "
    "real photograph, film grain, skin texture"
)
NEG = (
    "cgi, 3d render, plastic skin, airbrushed, doll, anime, illustration, "
    "oversaturated, deformed hands, extra fingers, bad anatomy, watermark, text"
)


def build(ckpt, denoise, seed):
    return {
        "1": {"class_type": "CheckpointLoaderSimple", "inputs": {"ckpt_name": ckpt}},
        "2": {"class_type": "LoadImage", "inputs": {"image": "yd_base_body.png"}},
        "3": {"class_type": "VAEEncode", "inputs": {"pixels": ["2", 0], "vae": ["1", 2]}},
        "4": {"class_type": "CLIPTextEncode", "inputs": {"text": POS, "clip": ["1", 1]}},
        "5": {"class_type": "CLIPTextEncode", "inputs": {"text": NEG, "clip": ["1", 1]}},
        "6": {"class_type": "KSampler", "inputs": {
            "model": ["1", 0], "positive": ["4", 0], "negative": ["5", 0],
            "latent_image": ["3", 0], "seed": seed, "steps": 28, "cfg": 5.0,
            "sampler_name": "dpmpp_2m", "scheduler": "karras", "denoise": denoise}},
        "7": {"class_type": "VAEDecode", "inputs": {"samples": ["6", 0], "vae": ["1", 2]}},
        "8": {"class_type": "SaveImage", "inputs": {"images": ["7", 0], "filename_prefix": "sdxl_fix"}},
    }


def main():
    ckpt = sys.argv[1] if len(sys.argv) > 1 else "RealVisXL_V5.0_fp16.safetensors"
    denoise = float(sys.argv[2]) if len(sys.argv) > 2 else 0.45
    seed = int(sys.argv[3]) if len(sys.argv) > 3 else 20261211

    body = json.dumps({"prompt": build(ckpt, denoise, seed), "client_id": "yd-sdxl"}).encode()
    req = urllib.request.Request(HOST + "/prompt", data=body, headers={"Content-Type": "application/json"})
    try:
        r = json.load(urllib.request.urlopen(req, timeout=120))
    except urllib.error.HTTPError as e:
        print("ERR", e.code, e.read().decode()[:1500])
        return
    pid = r["prompt_id"]
    print("queued", pid, ckpt, "denoise", denoise)
    t0 = time.time()
    while time.time() - t0 < 900:
        time.sleep(3)
        try:
            h = json.load(urllib.request.urlopen(HOST + "/history/" + pid, timeout=30))
        except Exception:
            continue
        if pid in h:
            st = h[pid].get("status", {})
            print("done in %.1fs status=%s" % (time.time() - t0, st.get("status_str")))
            for node, out in h[pid].get("outputs", {}).items():
                for im in out.get("images", []):
                    print("IMG", im.get("subfolder"), im.get("filename"))
            return
    print("timeout")


if __name__ == "__main__":
    main()

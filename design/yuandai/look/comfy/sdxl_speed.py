# -*- coding: utf-8 -*-
"""SDXL 图生图测速：指定分辨率 + 步数，量每步耗时。

用法: python sdxl_speed.py [width] [height] [steps] [ckpt]
"""
import json
import sys
import time
import urllib.request

HOST = "http://127.0.0.1:8188"
POS = ("photo of a 20 year old east asian woman, black long wavy hair with wispy air bangs, "
       "two small beauty marks on right cheek, dewy skin with visible pores, real photograph")
NEG = "cgi, 3d render, plastic skin, anime, deformed, watermark"


def build(w, h, steps, ckpt, denoise):
    return {
        "1": {"class_type": "CheckpointLoaderSimple", "inputs": {"ckpt_name": ckpt}},
        "2": {"class_type": "LoadImage", "inputs": {"image": "yd_base_body.png"}},
        "9": {"class_type": "ImageScale", "inputs": {"image": ["2", 0], "upscale_method": "lanczos",
                                                     "width": w, "height": h, "crop": "center"}},
        "3": {"class_type": "VAEEncode", "inputs": {"pixels": ["9", 0], "vae": ["1", 2]}},
        "4": {"class_type": "CLIPTextEncode", "inputs": {"text": POS, "clip": ["1", 1]}},
        "5": {"class_type": "CLIPTextEncode", "inputs": {"text": NEG, "clip": ["1", 1]}},
        "6": {"class_type": "KSampler", "inputs": {
            "model": ["1", 0], "positive": ["4", 0], "negative": ["5", 0],
            "latent_image": ["3", 0], "seed": 20261211, "steps": steps, "cfg": 5.0,
            "sampler_name": "dpmpp_2m", "scheduler": "karras", "denoise": denoise}},
        "7": {"class_type": "VAEDecode", "inputs": {"samples": ["6", 0], "vae": ["1", 2]}},
        "8": {"class_type": "SaveImage", "inputs": {"images": ["7", 0], "filename_prefix": "sdxl_speed"}},
    }


def main():
    w = int(sys.argv[1]) if len(sys.argv) > 1 else 512
    h = int(sys.argv[2]) if len(sys.argv) > 2 else 896
    steps = int(sys.argv[3]) if len(sys.argv) > 3 else 4
    ckpt = sys.argv[4] if len(sys.argv) > 4 else "RealVisXL_V5.0_fp16.safetensors"
    denoise = float(sys.argv[5]) if len(sys.argv) > 5 else 0.45

    body = json.dumps({"prompt": build(w, h, steps, ckpt, denoise), "client_id": "yd-speed"}).encode()
    req = urllib.request.Request(HOST + "/prompt", data=body, headers={"Content-Type": "application/json"})
    try:
        r = json.load(urllib.request.urlopen(req, timeout=120))
    except urllib.error.HTTPError as e:
        print("ERR", e.code, e.read().decode()[:1200])
        return
    pid = r["prompt_id"]
    print("queued %dx%d steps=%d %s" % (w, h, steps, ckpt), flush=True)
    t0 = time.time()
    while time.time() - t0 < 900:
        time.sleep(2)
        try:
            h2 = json.load(urllib.request.urlopen(HOST + "/history/" + pid, timeout=30))
        except Exception:
            continue
        if pid in h2:
            el = time.time() - t0
            print("done %.1fs total, %.1fs/step" % (el, el / max(steps, 1)), flush=True)
            for node, out in h2[pid].get("outputs", {}).items():
                for im in out.get("images", []):
                    print("IMG", im.get("filename"))
            return
    print("timeout")


if __name__ == "__main__":
    main()

# -*- coding: utf-8 -*-
"""局部修脸：裁出脸部 -> 放大到 512 宽 -> SDXL 重绘 -> 缩回贴回原图。

用法: python face_repair.py [denoise] [seed]
产物: output 目录 face_fixed_*.png（完整图）+ face_crop_*.png（修过的脸）
"""
import io
import json
import os
import sys
import time
import urllib.request

from PIL import Image, ImageDraw, ImageFilter

HOST = "http://127.0.0.1:8188"
SRC = r"D:\AData\ComfyUI_windows_portable\ComfyUI\input\yd_base_body.png"
OUT = r"D:\AData\ComfyUI_windows_portable\ComfyUI\output"
INP = r"D:\AData\ComfyUI_windows_portable\ComfyUI\input"

POS = (
    "close up portrait photo of a 20 year old east asian woman, "
    "black long hair with wispy see-through center parted air bangs falling over the forehead, "
    "peach blossom eyes slightly upturned at outer corners, dark brown iris, "
    "small round slightly upturned nose, full soft pink lips, small rounded chin, "
    "two tiny dark beauty marks: one below the right eye on the cheekbone, one below the right corner of the mouth, "
    "pale korean style makeup, soft pink blush, dewy realistic skin with visible pores and fine texture, "
    "natural soft window light, real photograph, 85mm lens, shallow depth of field"
)
NEG = (
    "cgi, 3d render, plastic skin, airbrushed, doll, anime, illustration, cartoon, "
    "smooth waxy skin, flat lighting, deformed face, asymmetrical eyes, watermark, text, "
    "hair covering forehead"
)


def crop_face(img):
    """按 7.5 头身估脸的位置：只框住从额头到下巴这一块，让脸占满重绘区域。"""
    w, h = img.size
    head_h = h / 7.5
    top = int(head_h * 0.22)
    bottom = int(head_h * 1.06)
    fw = int(head_h * 0.78)
    cx = w // 2
    left = max(0, cx - fw // 2)
    right = min(w, cx + fw // 2)
    return (left, top, right, bottom)


def build(denoise, seed, w, h):
    return {
        "1": {"class_type": "CheckpointLoaderSimple", "inputs": {"ckpt_name": "RealVisXL_V5.0_fp16.safetensors"}},
        "2": {"class_type": "LoadImage", "inputs": {"image": "yd_face_crop.png"}},
        "3": {"class_type": "VAEEncode", "inputs": {"pixels": ["2", 0], "vae": ["1", 2]}},
        "4": {"class_type": "CLIPTextEncode", "inputs": {"text": POS, "clip": ["1", 1]}},
        "5": {"class_type": "CLIPTextEncode", "inputs": {"text": NEG, "clip": ["1", 1]}},
        "6": {"class_type": "KSampler", "inputs": {
            "model": ["1", 0], "positive": ["4", 0], "negative": ["5", 0],
            "latent_image": ["3", 0], "seed": seed, "steps": 30, "cfg": 5.5,
            "sampler_name": "dpmpp_2m", "scheduler": "karras", "denoise": denoise}},
        "7": {"class_type": "VAEDecode", "inputs": {"samples": ["6", 0], "vae": ["1", 2]}},
        "8": {"class_type": "SaveImage", "inputs": {"images": ["7", 0], "filename_prefix": "face_crop"}},
    }


def main():
    denoise = float(sys.argv[1]) if len(sys.argv) > 1 else 0.55
    seed = int(sys.argv[2]) if len(sys.argv) > 2 else 20261211

    img = Image.open(SRC).convert("RGB")
    box = crop_face(img)
    crop = img.crop(box)
    # 放大到 512 宽，高按比例对齐到 8 的倍数
    tw = 512
    th = int(crop.size[1] * tw / crop.size[0])
    th = (th // 8) * 8
    up = crop.resize((tw, th), Image.LANCZOS)
    up.save(os.path.join(INP, "yd_face_crop.png"))
    print("crop box", box, "-> up", (tw, th), flush=True)

    body = json.dumps({"prompt": build(denoise, seed, tw, th), "client_id": "yd-face"}).encode()
    req = urllib.request.Request(HOST + "/prompt", data=body, headers={"Content-Type": "application/json"})
    try:
        r = json.load(urllib.request.urlopen(req, timeout=120))
    except urllib.error.HTTPError as e:
        print("ERR", e.code, e.read().decode()[:1500])
        return
    pid = r["prompt_id"]
    print("queued", pid, "denoise", denoise, flush=True)
    t0 = time.time()
    fname = None
    while time.time() - t0 < 900:
        time.sleep(2)
        try:
            h2 = json.load(urllib.request.urlopen(HOST + "/history/" + pid, timeout=30))
        except Exception:
            continue
        if pid in h2:
            print("done %.1fs" % (time.time() - t0), flush=True)
            for node, out in h2[pid].get("outputs", {}).items():
                for im in out.get("images", []):
                    fname = im.get("filename")
            break
    if not fname:
        print("no image")
        return

    fixed = Image.open(os.path.join(OUT, fname)).convert("RGB").resize(crop.size, Image.LANCZOS)

    # 羽化边缘再贴回，避免硬边
    mask = Image.new("L", crop.size, 0)
    d = ImageDraw.Draw(mask)
    inset = max(2, int(min(crop.size) * 0.04))
    d.rectangle([inset, inset, crop.size[0] - inset, crop.size[1] - inset], fill=255)
    mask = mask.filter(ImageFilter.GaussianBlur(radius=max(3, int(min(crop.size) * 0.06))))

    out = img.copy()
    out.paste(fixed, (box[0], box[1]), mask)
    dst = os.path.join(OUT, "face_fixed_%d.png" % seed)
    out.save(dst)
    print("SAVED", dst, flush=True)


if __name__ == "__main__":
    main()

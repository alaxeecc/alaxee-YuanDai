# -*- coding: utf-8 -*-
"""取肤色样本：KR1 定稿 vs 全身底图，输出 Lab / RGB / 明度对比。
只读，不改任何图。
"""
import sys, os, json
import numpy as np
from PIL import Image

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LOOK = os.path.join(ROOT, "design", "yuandai", "look", "lora_dataset")

TARGETS = [
    # (标签, 路径, 相对坐标列表[(x,y,r)]  x,y 是 0~1 相对位置，r 是采样半径px)
    ("KR1_pick", os.path.join(LOOK, "pick_kr_1_face.jpg"), [(0.50, 0.42, 6), (0.38, 0.55, 6), (0.62, 0.55, 6)]),
    ("KR1_front", os.path.join(LOOK, "front_kr_1_face.jpg"), [(0.50, 0.42, 6), (0.38, 0.55, 6), (0.62, 0.55, 6)]),
    ("KR1_c34", os.path.join(LOOK, "cand_34_face.jpg"), [(0.50, 0.42, 6), (0.38, 0.55, 6), (0.62, 0.55, 6)]),
    ("KR1_c24", os.path.join(LOOK, "cand_24_face.jpg"), [(0.50, 0.42, 6), (0.38, 0.55, 6)]),
    ("BODY_base", os.path.join(os.environ.get("LOCALAPPDATA", ""), "YuanDai", "data", "media", "img-20261211-155445-8f942e.png"),
     [(0.50, 0.20, 10), (0.50, 0.30, 10), (0.50, 0.42, 10)]),
]


def srgb_to_lab(rgb):
    c = np.asarray(rgb, dtype=np.float64) / 255.0
    c = np.where(c > 0.04045, ((c + 0.055) / 1.055) ** 2.4, c / 12.92)
    m = np.array([[0.4124564, 0.3575761, 0.1804375],
                  [0.2126729, 0.7151522, 0.0721750],
                  [0.0193339, 0.1191920, 0.9503041]])
    xyz = m.dot(c)
    wp = np.array([0.95047, 1.0, 1.08883])
    t = xyz / wp
    t = np.where(t > 0.008856, np.cbrt(t), (7.787 * t) + 16 / 116)
    L = 116 * t[1] - 16
    a = 500 * (t[0] - t[1])
    b = 200 * (t[1] - t[2])
    return L, a, b


def sample(path, pts):
    if not os.path.exists(path):
        return None
    im = Image.open(path).convert("RGB")
    W, H = im.size
    arr = np.asarray(im, dtype=np.float64)
    out = []
    for (fx, fy, r) in pts:
        cx, cy = int(fx * W), int(fy * H)
        patch = arr[max(0, cy - r):cy + r, max(0, cx - r):cx + r]
        if patch.size == 0:
            continue
        med = np.median(patch.reshape(-1, 3), axis=0)
        L, a, b = srgb_to_lab(med)
        out.append({"xy": [round(fx, 3), round(fy, 3)], "rgb": [int(v) for v in med],
                    "lab": [round(L, 1), round(a, 1), round(b, 1)]})
    return {"size": [W, H], "samples": out}


res = {}
for label, path, pts in TARGETS:
    r = sample(path, pts)
    res[label] = r if r else "MISSING: " + path

print(json.dumps(res, ensure_ascii=False, indent=2))

# 汇总
def avg_lab(samples):
    if not samples:
        return None
    L = np.mean([s["lab"][0] for s in samples])
    a = np.mean([s["lab"][1] for s in samples])
    b = np.mean([s["lab"][2] for s in samples])
    return [round(L, 1), round(a, 1), round(b, 1)]

print("\n=== 平均 ===")
for k, v in res.items():
    if isinstance(v, dict):
        print(k, avg_lab(v["samples"]))
    else:
        print(k, v)

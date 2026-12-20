# -*- coding: utf-8 -*-
"""按定稿位置补两颗痣（都在她的右脸 = 画面左侧），径向渐变 + 柔化边缘。

坐标以 512x552 的脸部特写为基准，换算到整图。
用法: python add_moles.py <src> <out>
"""
import sys

import numpy as np
from PIL import Image, ImageFilter

BOX = (1252, 160, 1820, 773)
CROP_W, CROP_H = 512, 552

# 在 512x552 特写上的坐标（她的右脸 = 画面左半，实测在脸中心左侧 99 / 54 像素）
MOLES = [
    (170, 350, 3.2),  # 右颧骨下方，右眼下方偏外
    (215, 525, 2.8),  # 右嘴角下方偏外
]

COLOR = np.array([88, 58, 46], dtype=np.float64)


def draw_mole(canvas, cx, cy, r):
    """在 float RGB 画布上画一颗带径向渐变的痣（中心深、边缘化开）。"""
    h, w = canvas.shape[:2]
    R = int(np.ceil(r * 2.6))
    x0, x1 = max(0, int(cx) - R), min(w, int(cx) + R + 1)
    y0, y1 = max(0, int(cy) - R), min(h, int(cy) + R + 1)
    if x0 >= x1 or y0 >= y1:
        return
    yy, xx = np.mgrid[y0:y1, x0:x1]
    d = np.sqrt((xx - cx) ** 2 + (yy - cy) ** 2)
    # 核心区 alpha 0.72，往外按高斯衰减
    alpha = 0.72 * np.exp(-(d ** 2) / (2 * (r * 0.85) ** 2))
    alpha = np.clip(alpha, 0, 0.72)[..., None]
    canvas[y0:y1, x0:x1] = canvas[y0:y1, x0:x1] * (1 - alpha) + COLOR * alpha


def main():
    src, out = sys.argv[1], sys.argv[2]
    img = Image.open(src).convert("RGB")
    W, H = img.size
    canvas = np.asarray(img).astype(np.float64)

    sx = (BOX[2] - BOX[0]) / CROP_W
    sy = (BOX[3] - BOX[1]) / CROP_H

    for cx, cy, r in MOLES:
        x = BOX[0] + cx * sx
        y = BOX[1] + cy * sy
        rr = r * max(sx, sy)
        draw_mole(canvas, x, y, rr)
        print("mole at (%.0f, %.0f) r=%.1f" % (x, y, rr))

    out_img = Image.fromarray(np.clip(canvas, 0, 255).astype(np.uint8))
    # 极轻的整体柔化，让痣融进皮肤纹理
    out_img = out_img.filter(ImageFilter.GaussianBlur(radius=0.6))
    out_img.save(out)
    print("SAVED", out, W, "x", H)


if __name__ == "__main__":
    main()

# -*- coding: utf-8 -*-
"""把图的肤色往 KR1 定稿拉：在 Lab 空间匹配肤色均值，只动肤色像素。

用法: python skin_match.py <src> <out> [--ref 参考图]
"""
import sys

import numpy as np
from PIL import Image


def lab_of(rgb):
    """sRGB uint8 -> CIE Lab (D65)。"""
    a = rgb.astype(np.float64) / 255.0
    a = np.where(a <= 0.04045, a / 12.92, ((a + 0.055) / 1.055) ** 2.4)
    m = np.array([[0.4124, 0.3576, 0.1805],
                  [0.2126, 0.7152, 0.0722],
                  [0.0193, 0.1192, 0.9505]])
    xyz = a.reshape(-1, 3) @ m.T
    xyz /= np.array([0.95047, 1.0, 1.08883])
    f = np.where(xyz > 0.008856, np.cbrt(xyz), 7.787 * xyz + 16 / 116)
    L = 116 * f[:, 1] - 16
    aa = 500 * (f[:, 0] - f[:, 1])
    bb = 200 * (f[:, 1] - f[:, 2])
    return np.stack([L, aa, bb], axis=1)


def lab_to_rgb(lab):
    L, a, b = lab[:, 0], lab[:, 1], lab[:, 2]
    fy = (L + 16) / 116
    fx = fy + a / 500
    fz = fy - b / 200
    f = np.stack([fx, fy, fz], axis=1)
    xyz = np.where(f ** 3 > 0.008856, f ** 3, (f - 16 / 116) / 7.787)
    xyz *= np.array([0.95047, 1.0, 1.08883])
    m = np.array([[3.2406, -1.5372, -0.4986],
                  [-0.9689, 1.8758, 0.0415],
                  [0.0557, -0.2040, 1.0570]])
    lin = xyz @ m.T
    lin = np.clip(lin, 0, 1)
    srgb = np.where(lin <= 0.0031308, lin * 12.92, 1.055 * lin ** (1 / 2.4) - 0.055)
    return np.clip(srgb * 255, 0, 255).astype(np.uint8)


def skin_mask(rgb):
    """粗略肤色掩膜：R>G>B、亮度不太暗也不太亮、不是纯白背景。"""
    r, g, b = rgb[:, 0].astype(int), rgb[:, 1].astype(int), rgb[:, 2].astype(int)
    mx = np.maximum(np.maximum(r, g), b)
    mn = np.minimum(np.minimum(r, g), b)
    sat = (mx - mn) / np.maximum(mx, 1)
    return (r > g) & (g >= b) & (sat > 0.10) & (sat < 0.65) & (mx > 60) & (mx < 250)


def stats(rgb):
    m = skin_mask(rgb)
    if m.sum() < 100:
        return None, 0
    return lab_of(rgb[m]).mean(axis=0), int(m.sum())


def main():
    src, out = sys.argv[1], sys.argv[2]
    ref = None
    if "--ref" in sys.argv:
        ref = sys.argv[sys.argv.index("--ref") + 1]

    img = Image.open(src).convert("RGB")
    rgb = np.asarray(img).reshape(-1, 3)
    cur, n = stats(rgb)
    if cur is None:
        print("没找到肤色像素")
        return
    print("当前肤色 Lab: L=%.1f a=%.1f b=%.1f (像素 %d)" % (cur[0], cur[1], cur[2], n))

    if ref:
        rrgb = np.asarray(Image.open(ref).convert("RGB")).reshape(-1, 3)
        tgt, rn = stats(rrgb)
        if tgt is None:
            print("参考图没找到肤色像素")
            return
        print("目标肤色 Lab: L=%.1f a=%.1f b=%.1f (像素 %d)" % (tgt[0], tgt[1], tgt[2], rn))
        delta = tgt - cur
        print("需要调整 dL=%+.1f da=%+.1f db=%+.1f" % tuple(delta))
    else:
        print("没给参考图，只报告")
        return

    lab = lab_of(rgb)
    m = skin_mask(rgb)
    # 按肤色掩膜加权平移，避免背景被一起改
    w = m.astype(np.float64)
    lab_new = lab.copy()
    lab_new[:, 0] = lab[:, 0] + delta[0] * w
    lab_new[:, 1] = lab[:, 1] + delta[1] * w
    lab_new[:, 2] = lab[:, 2] + delta[2] * w
    new_rgb = lab_to_rgb(lab_new)
    out_img = Image.fromarray(new_rgb.reshape(np.asarray(img).shape))
    out_img.save(out)
    print("SAVED", out)

    chk, _ = stats(np.asarray(out_img).reshape(-1, 3))
    print("调整后肤色 Lab: L=%.1f a=%.1f b=%.1f" % (chk[0], chk[1], chk[2]))


if __name__ == "__main__":
    main()

# -*- coding: utf-8 -*-
"""全身底图：找下巴行 + 算头身比 + 165cm 下的厘米落点。只读。"""
import os
import numpy as np
from PIL import Image

LOCAL = os.environ.get("LOCALAPPDATA", "")
P = os.path.join(LOCAL, "YuanDai", "data", "media", "img-20261211-155445-8f942e.png")
im = Image.open(P).convert("RGB")
W, H = im.size

a = np.asarray(im).astype(np.int16)
mask = (a.min(axis=2) < 235)
ys, xs = np.where(mask)
y0, y1 = int(ys.min()), int(ys.max())
BH = y1 - y0
print("全图", W, H, "主体 y", y0, "->", y1, "身高px", BH)

# 头部区域：取上半身，逐行宽度，找"下巴收窄"那一下
rows = []
for y in range(y0, y0 + int(BH * 0.20)):
    xs_row = np.where(mask[y])[0]
    if xs_row.size:
        rows.append((y, int(xs_row.max() - xs_row.min() + 1)))

prev = None
print("\n头部逐行宽度（相对身高%）")
for y, w in rows:
    pct = (y - y0) / BH * 100
    print(f"{pct:5.2f}%  w={w}")

# 找最大宽度处后第一次显著回落
maxw = max(w for _, w in rows)
print("\n头部最大宽度", maxw, "出现在", [round((y-y0)/BH*100,2) for y, w in rows if w == maxw][:3], "%")

# 下巴：最大宽度之后，宽度回落到 60% 以下的第一行
maxrow_y = next(y for y, w in rows if w == maxw)
for y, w in rows:
    if y > maxrow_y and w < maxw * 0.55:
        chin_pct = (y - y0) / BH * 100
        head_pct = chin_pct
        print(f"\n下巴约在 {chin_pct:.2f}% 处（w={w}）")
        print(f"头身比 = 100 / {head_pct:.2f} = {100/head_pct:.2f}")
        if head_pct:
            print(f"165cm 下头长 = {165*head_pct/100:.1f} cm")
        break
else:
    print("没找到回落到 55% 的行")

# 165cm 换算各关键行
print("\n165cm 下各相对高度的厘米落点（从发顶算起的下方距离）")
for pct_label, pct in [("发顶", 0), ("眼线(约)", 6.6), ("下巴", None), ("肩线(约18%)", 18.0),
                        ("乳点(约26%)", 26.0), ("腰最细(约30%)", 30.0), ("胯最宽(约50%)", 50.0),
                        ("膝盖(约73%)", 73.0), ("脚踝(约92%)", 92.0), ("足底", 100)]:
    if pct is None:
        continue
    print(f"  {pct_label:12s} {pct:5.1f}%  ->  距发顶 {165*pct/100:5.1f} cm  / 距地 {165*(100-pct)/100:5.1f} cm")

for pct_label, pct in [("腰围水平", 30.0), ("胯宽水平", 50.0)]:
    pass

# 实测宽度 → 厘米
def width_at(pct):
    y = y0 + int(BH * pct / 100)
    xs_row = np.where(mask[y])[0]
    if not xs_row.size:
        return None
    return int(xs_row.max() - xs_row.min() + 1)

print("\n宽度换算到 165cm 身材（按像素比例）")
for label, pct in [("肩线宽", 18.0), ("胸宽", 26.0), ("腰最细", 30.0), ("胯最宽", 50.0)]:
    wpx = width_at(pct)
    if wpx:
        print(f"  {label:10s} row={pct:.0f}%  px={wpx}  ->  {165*wpx/BH:.1f} cm（含手臂外缘或体侧最外缘）")

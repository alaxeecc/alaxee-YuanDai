"""俯视图 + 户型线框叠在一起，检查 3D 里家具的位置、大小、方向和户型图是否一致。

    # 先渲染俯视图（见 build_home.py 的 bedroom_top 机位）
    python design/home/blender/build_home.py --camera bedroom_top --size 900x900 --render top.png
    # 再叠线框（需要 opencv：pip install opencv-python）
    python design/home/blender/check_top.py top.png top_check.png

蓝框 = 房间，绿框 = floorplan.yaml 里每件家具的占地。3D 里的家具应该正好落在绿框里。
"""
from __future__ import annotations

import sys
from pathlib import Path

import cv2
import yaml

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))


def main(src: str, dst: str, room_id: str = "bedroom") -> None:
    plan = yaml.safe_load((HERE.parent / "floorplan.yaml").read_text(encoding="utf-8"))
    # 和 build_home.CAMERAS["bedroom_top"] 保持一致
    cx, cy, scale = 5.4, 4.8, 4.8
    im = cv2.imread(src)
    h, w = im.shape[:2]

    def p(x, y):
        return int((x - cx) / scale * w + w / 2), int(h / 2 - (y - cy) / scale * h)

    r = next(r for r in plan["rooms"] if r["id"] == room_id)["rect"]
    cv2.rectangle(im, p(r[0], r[3]), p(r[2], r[1]), (255, 80, 0), 2)
    for it in plan["furniture"][room_id]:
        if "rect" in it:
            x0, y0, x1, y1 = it["rect"]
            cv2.rectangle(im, p(x0, y1), p(x1, y0), (0, 190, 0), 2)
        else:
            x, y, rad = it["circle"]
            cv2.circle(im, p(x, y), int(rad / scale * w), (0, 190, 0), 2)
    cv2.putText(im, "N", (w // 2 - 8, 26), cv2.FONT_HERSHEY_SIMPLEX, 0.9, (0, 0, 255), 2)
    cv2.putText(im, "E", (w - 30, h // 2), cv2.FONT_HERSHEY_SIMPLEX, 0.9, (0, 0, 255), 2)
    # 比例尺 1 米
    x0, y0 = 20, h - 20
    cv2.line(im, (x0, y0), (x0 + int(w / scale), y0), (40, 40, 40), 3)
    cv2.putText(im, "1 m", (x0 + int(w / scale) + 8, y0 + 5), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (40, 40, 40), 2)
    cv2.imwrite(dst, im)
    print("wrote", dst)


if __name__ == "__main__":
    main(*sys.argv[1:3])

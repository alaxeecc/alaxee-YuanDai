# -*- coding: utf-8 -*-
"""只出 112 那条链（现在宽高和种子都对了），把另一条示例链去掉再提交。"""
import json
import sys

api = json.load(open(sys.argv[1], encoding="utf-8"))["prompt"]
# 去掉 SaveImage 9（接的是 113 示例链）
api.pop("9", None)
# 从 112:8 反向找用到的
used = set()
stack = ["112:8"]
while stack:
    k = stack.pop()
    if k in used or k not in api:
        continue
    used.add(k)
    for v in api[k]["inputs"].values():
        if isinstance(v, list) and len(v) == 2 and isinstance(v[0], str):
            stack.append(v[0])
api = {k: v for k, v in api.items() if k in used}
json.dump({"prompt": api, "client_id": "yuandai-repair"}, open(sys.argv[2], "w", encoding="utf-8"), ensure_ascii=False)
print("kept:", len(api))
for k, v in sorted(api.items()):
    print(k, v["class_type"], json.dumps(v["inputs"], ensure_ascii=False)[:260])

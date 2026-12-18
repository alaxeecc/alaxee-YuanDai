# -*- coding: utf-8 -*-
"""把 UI 工作流转成 API 格式，只保留连通到 SaveImage 的节点，去掉 MarkdownNote 之类不出图的节点。"""
import json
import sys

sys.path.insert(0, ".")
from ui2api import build_api  # noqa

SKIP = {"MarkdownNote", "Note", "PreviewAny"}


def prune(api):
    # 从没有出边的节点（SaveImage/PreviewImage）反向找用到的
    used = set()
    stack = [k for k, v in api.items() if v["class_type"] in ("SaveImage", "PreviewImage")]
    while stack:
        k = stack.pop()
        if k in used or k not in api:
            continue
        used.add(k)
        for v in api[k]["inputs"].values():
            if isinstance(v, list) and len(v) == 2 and isinstance(v[0], str):
                stack.append(v[0])
    return {k: v for k, v in api.items() if k in used and v["class_type"] not in SKIP}


def main():
    src, dst, keep = sys.argv[1], sys.argv[2], sys.argv[3]
    ui = json.load(open(src, encoding="utf-8"))
    api = build_api(ui)
    api = prune(api)
    json.dump({"prompt": api, "client_id": "yuandai-repair"}, open(dst, "w", encoding="utf-8"), ensure_ascii=False)
    print("kept:", len(api))
    for k, v in sorted(api.items()):
        print(k, v["class_type"], json.dumps(v["inputs"], ensure_ascii=False)[:220])


if __name__ == "__main__":
    main()

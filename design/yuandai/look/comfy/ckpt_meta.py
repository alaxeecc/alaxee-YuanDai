# -*- coding: utf-8 -*-
"""读 safetensors 头部 metadata，看底模的触发词/训练信息。"""
import json
import struct
import sys


def read_meta(path):
    with open(path, "rb") as f:
        n = struct.unpack("<Q", f.read(8))[0]
        if n > 200 * 1024 * 1024:
            return {}
        head = json.loads(f.read(n))
    return head.get("__metadata__", {}) or {}


for p in sys.argv[1:]:
    print("=" * 60)
    print(p)
    try:
        m = read_meta(p)
    except Exception as e:
        print("  err", e)
        continue
    if not m:
        print("  (no metadata)")
        continue
    for k, v in m.items():
        s = str(v)
        if k == "ss_tag_frequency":
            try:
                d = json.loads(s)
                for bucket, tags in d.items():
                    top = sorted(tags.items(), key=lambda x: -x[1])[:12]
                    print("  tags[%s]: %s" % (bucket, ", ".join("%s(%d)" % t for t in top)))
                continue
            except Exception:
                pass
        print("  %s: %s" % (k, s[:300]))

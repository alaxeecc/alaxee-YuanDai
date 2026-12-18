# -*- coding: utf-8 -*-
"""修 UI 工作流里子图实例的 widgets_values 与子图声明不一致的问题。

背景：主人在 ComfyUI 界面里改过子图实例上的参数（提示词、尺寸、种子、模型名等），
这些值存在实例节点的 widgets_values 里，顺序是「子图 inputs 声明的顺序」。
但官方模板里 widgets_values 是全套模型名那种错位顺序，直接按顺序取会拿到别的值。
这里改成按 inputs 的 name 逐个对齐，取不到的留原值。
"""
import json
import sys
import copy

sys.path.insert(0, ".")
from ui2api import build_api, norm_link, input_name  # noqa


def realign(ui):
    defs = {sg["id"]: sg for sg in ui.get("definitions", {}).get("subgraphs", [])}
    report = []
    for n in ui["nodes"]:
        if n["type"] in defs:
            sg = defs[n["type"]]
            names = [i.get("name") for i in sg.get("inputs", [])]
            wv = n.get("widgets_values") or []
            report.append((n["id"], sg["id"], names, wv))
    return defs, report


def apply_realign(ui):
    """按子图 inputs 顺序重排实例 widgets_values。"""
    defs = {sg["id"]: sg for sg in ui.get("definitions", {}).get("subgraphs", [])}
    changes = []
    for n in ui["nodes"]:
        if n["type"] not in defs:
            continue
        sg = defs[n["type"]]
        names = [i.get("name") for i in sg.get("inputs", [])]
        wv = n.get("widgets_values") or []
        value_by_name = {}
        # 已知按 names 顺序排列的（数字型前几个）
        # 当前实际顺序：text,width,height,seed,ckpt,lora,projector,clipvision （见 widgets_values）
        order_hint = ["text", "width", "height", "seed", "ckpt_name", "lora_name", "name", "clip_name"]
        if len(wv) == len(order_hint) and set(order_hint) >= set(names):
            for k, v in zip(order_hint, wv):
                value_by_name[k] = v
        new_wv = [value_by_name.get(nm, None) for nm in names]
        if new_wv != wv[: len(names)]:
            changes.append((n["id"], n["type"], dict(zip(names, new_wv))))
        n["widgets_values"] = new_wv
    return changes


def main():
    src, dst = sys.argv[1], sys.argv[2]
    ui = json.load(open(src, encoding="utf-8"))
    ch = apply_realign(ui)
    for c in ch:
        print("REALIGN", c[0], c[1], json.dumps(c[2], ensure_ascii=False)[:300])
    json.dump(ui, open(dst, "w", encoding="utf-8"), ensure_ascii=False, indent=1)

    api = build_api(ui)
    json.dump({"prompt": api, "client_id": "yuandai-repair"}, open(dst.replace(".json", "_api.json"), "w", encoding="utf-8"), ensure_ascii=False)
    print("nodes:", len(api))
    for k, v in sorted(api.items(), key=lambda x: x[1]["class_type"]):
        if v["class_type"] in ("KSampler", "EmptySD3LatentImage", "CheckpointLoaderSimple", "LoraLoaderModelOnly", "ModelPatchLoader", "CLIPVisionLoader", "CLIPTextEncode", "ImageScaleToMaxDimension", "FluxGuidance"):
            print(k, v["class_type"], json.dumps(v["inputs"], ensure_ascii=False)[:400])


if __name__ == "__main__":
    main()

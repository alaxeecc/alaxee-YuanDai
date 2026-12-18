# -*- coding: utf-8 -*-
"""把 UI 格式工作流（含子图）转成 /prompt 需要的 API 格式。"""
import json
import sys


def norm_link(lk):
    if isinstance(lk, dict):
        return (lk["id"], lk["origin_id"], lk["origin_slot"], lk["target_id"], lk["target_slot"], lk.get("type"))
    return tuple(lk[:6])


def input_name(node, slot):
    ins = node.get("inputs") or []
    if slot < len(ins):
        return ins[slot].get("name", "input%d" % slot)
    return "input%d" % slot


WIDGET_KEYS = {
    "KSampler": ["seed", "control_after_generate", "steps", "cfg", "sampler_name", "scheduler", "denoise"],
    "CLIPTextEncode": ["text"],
    "EmptySD3LatentImage": ["width", "height", "batch_size"],
    "EmptyLatentImage": ["width", "height", "batch_size"],
    "CheckpointLoaderSimple": ["ckpt_name"],
    "LoraLoaderModelOnly": ["lora_name", "strength_model"],
    "ModelPatchLoader": ["name"],
    "CLIPVisionLoader": ["clip_name"],
    "LoadImage": ["image", "upload"],
    "ImageScaleToMaxDimension": ["upscale_method", "largest_size"],
    "FluxGuidance": ["guidance"],
    "SaveImage": ["filename_prefix"],
    "UNETLoader": ["unet_name", "weight_dtype"],
    "CLIPLoader": ["clip_name", "type", "device"],
    "VAELoader": ["vae_name"],
    "DualCLIPLoader": ["clip_name1", "clip_name2", "type"],
}


def build_api(ui):
    defs = {sg["id"]: sg for sg in ui.get("definitions", {}).get("subgraphs", [])}
    api = {}

    def fill_widgets(nodes, prefix):
        for n in nodes:
            nid = "%s%s" % (prefix, n["id"])
            if nid not in api:
                continue
            wv = n.get("widgets_values") or []
            if not wv:
                continue
            keys = WIDGET_KEYS.get(n["type"], ["w%d" % i for i in range(len(wv))])
            ins = api[nid]["inputs"]
            for k, v in zip(keys, wv):
                if k == "control_after_generate":
                    continue
                if isinstance(ins.get(k), list):
                    continue
                ins[k] = v

    def expand(sg, inst_id, inst_node):
        """展开一个子图实例；返回 {输出槽: (源节点id, 源槽)}。"""
        prefix = inst_id + ":"
        out_map = {}
        for n in sg["nodes"]:
            if n["type"] in defs:
                continue
            api[prefix + str(n["id"])] = {"class_type": n["type"], "_meta": {"title": n["type"]}, "inputs": {}}
        # 内部连线
        for lk in sg.get("links", []):
            lid, oid, oslot, tid, tslot, typ = norm_link(lk)
            if oid == -10 or tid == -20:
                continue
            src = prefix + str(oid)
            dst = prefix + str(tid)
            if src not in api or dst not in api:
                continue
            dst_node = next(x for x in sg["nodes"] if x["id"] == tid)
            api[dst]["inputs"][input_name(dst_node, tslot)] = [src, oslot]
        # 嵌套子图
        for n in sg["nodes"]:
            if n["type"] in defs:
                sub_out = expand(defs[n["type"]], prefix + str(n["id"]), n)
                for lk in sg.get("links", []):
                    lid, oid, oslot, tid, tslot, typ = norm_link(lk)
                    if oid == n["id"] and tid >= 0 and (prefix + str(tid)) in api:
                        dst_node = next(x for x in sg["nodes"] if x["id"] == tid)
                        src = sub_out.get(oslot)
                        if src:
                            api[prefix + str(tid)]["inputs"][input_name(dst_node, tslot)] = [src[0], src[1]]
        fill_widgets(sg["nodes"], prefix)
        # 子图输入 → 内部
        in_links = {}
        for lk in sg.get("links", []):
            lid, oid, oslot, tid, tslot, typ = norm_link(lk)
            if oid == -10:
                in_links[lid] = (tid, tslot)
        for slot, inp in enumerate(sg.get("inputs", [])):
            for lid in inp.get("linkIds", []):
                if lid not in in_links:
                    continue
                tid, tslot = in_links[lid]
                dst = prefix + str(tid)
                if dst not in api:
                    continue
                dst_node = next(x for x in sg["nodes"] if x["id"] == tid)
                src = None
                for i in inst_node.get("inputs", []):
                    if i.get("name") == inp.get("name") or i.get("label") == inp.get("label"):
                        if i.get("link") is not None:
                            src = find_source(i["link"])
                        break
                if src is None:
                    wv = inst_node.get("widgets_values") or []
                    if slot < len(wv):
                        src = wv[slot]
                if src is not None:
                    api[dst]["inputs"][input_name(dst_node, tslot)] = src
        # 子图输出
        for lk in sg.get("links", []):
            lid, oid, oslot, tid, tslot, typ = norm_link(lk)
            if tid == -20:
                out_map[tslot] = (prefix + str(oid), oslot)
        return out_map

    def find_source(link_id):
        for lk in ui.get("links", []):
            lid = lk["id"] if isinstance(lk, dict) else lk[0]
            if lid == link_id:
                _, oid, oslot, _, _, _ = norm_link(lk)
                return [str(oid), oslot]
        return None

    top = ui["nodes"]
    for n in top:
        if n["type"] in defs:
            continue
        api[str(n["id"])] = {"class_type": n["type"], "_meta": {"title": n["type"]}, "inputs": {}}
    for lk in ui.get("links", []):
        lid, oid, oslot, tid, tslot, typ = norm_link(lk)
        if tid < 0 or str(tid) not in api:
            continue
        tnode = next(x for x in top if x["id"] == tid)
        api[str(tid)]["inputs"][input_name(tnode, tslot)] = [str(oid), oslot]
    fill_widgets(top, "")
    for n in top:
        if n["type"] in defs:
            out_map = expand(defs[n["type"]], str(n["id"]), n)
            for lk in ui.get("links", []):
                lid, oid, oslot, tid, tslot, typ = norm_link(lk)
                if oid != n["id"] or tid < 0 or str(tid) not in api:
                    continue
                tnode = next(x for x in top if x["id"] == tid)
                src = out_map.get(oslot)
                if src:
                    api[str(tid)]["inputs"][input_name(tnode, tslot)] = [src[0], src[1]]
    return api


def main():
    src, dst = sys.argv[1], sys.argv[2]
    ui = json.load(open(src, encoding="utf-8"))
    api = build_api(ui)
    json.dump({"prompt": api, "client_id": "yuandai-repair"}, open(dst, "w", encoding="utf-8"), ensure_ascii=False)
    print("nodes:", len(api))
    for k, v in sorted(api.items(), key=lambda x: x[1]["class_type"]):
        print(k, v["class_type"], json.dumps(v["inputs"], ensure_ascii=False)[:200])


if __name__ == "__main__":
    main()

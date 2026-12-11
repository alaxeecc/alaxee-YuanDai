# -*- coding: utf-8 -*-
"""
用 ComfyUI 的 USO（FLUX.1 dev + USO LoRA）把全身底图往 KR1 修：
  - 脸：加中分空气刘海、桃花眼微上挑、小巧圆润微翘鼻、右侧两颗痣
  - 肤色：从 L85.9/a9.3/b4.2 拉到接近 KR1 的 L71.5/a11.8/b7.9（提示词层面 + 后期 LUT 两段）
不改原工作流文件，从模板复制一份改参数后提交。
用法：python run_uso_repair.py [--prompt "..."] [--seed N] [--width W --height H] [--wait]
"""
import argparse, copy, json, os, sys, time, urllib.request, urllib.error

HERE = os.path.dirname(os.path.abspath(__file__))
TEMPLATE = os.path.join(HERE, "flux1_dev_uso_reference_image_gen.json")
SERVER = "http://127.0.0.1:8188"
SUBGRAPH_ID = "db9e0685-d161-4026-b52c-d0cd40ff7381"

DEFAULT_PROMPT = (
    "ydchr, 1girl, 20 years old, full body standing shot, barefoot, natural relaxed standing pose, "
    "black long wavy hair with wispy center-parted air bangs, peach-blossom eyes with slightly upturned outer corners, "
    "small round slightly upturned nose, plump glossy soft-pink lips, two small beauty marks on the right cheek "
    "(one under the right eye, one below the right mouth corner), korean style light makeup, soft pink blush, "
    "fair skin with warm pink undertone, visible natural skin texture and pores, "
    "hourglass figure, slim waist, wide hips, long straight legs, 7.5 head proportions, "
    "soft even studio lighting, plain light grey seamless background, photorealistic, 85mm lens, film grain"
)


def load_template():
    with open(TEMPLATE, "r", encoding="utf-8") as f:
        return json.load(f)


def patch(wf, prompt, seed, width, height, ref_image, ckpt, lora, patch_name, clip_name):
    wf = copy.deepcopy(wf)
    # 1) 子图里的 KSampler / 文本 / 尺寸 / 模型名
    for sg in wf["definitions"]["subgraphs"]:
        if sg["id"] != SUBGRAPH_ID:
            continue
        for n in sg["nodes"]:
            t = n["type"]
            if t == "KSampler":
                n["widgets_values"][0] = seed
            elif t == "CLIPTextEncode":
                n["widgets_values"][0] = prompt
            elif t == "EmptySD3LatentImage":
                n["widgets_values"][0] = width
                n["widgets_values"][1] = height
            elif t == "CheckpointLoaderSimple":
                n["widgets_values"][0] = ckpt
            elif t == "LoraLoaderModelOnly":
                n["widgets_values"][0] = lora
            elif t == "ModelPatchLoader":
                n["widgets_values"][0] = patch_name
            elif t == "CLIPVisionLoader":
                n["widgets_values"][0] = clip_name
            elif t == "LoadImage":
                n["widgets_values"][0] = ref_image
    # 2) 顶层：参考图 LoadImage + 子图实例的 widgets
    for n in wf["nodes"]:
        if n["type"] == "LoadImage":
            n["widgets_values"][0] = ref_image
        elif n["id"] == 112:  # USO Character Reference 实例
            wv = n["widgets_values"]
            wv[0] = prompt
            wv[1] = width
            wv[2] = height
            wv[3] = seed
            wv[4] = ckpt
            wv[5] = lora
            wv[6] = patch_name
            wv[7] = clip_name
    return wf


def submit(wf):
    data = json.dumps({"prompt": wf, "client_id": "yuandai-repair"}).encode("utf-8")
    req = urllib.request.Request(SERVER + "/prompt", data=data,
                                 headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            return json.loads(r.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        body = e.read().decode("utf-8", "replace")
        print("HTTP", e.code, "body:", body[:4000])
        raise


def history(pid):
    with urllib.request.urlopen(SERVER + "/history/" + pid, timeout=30) as r:
        return json.loads(r.read().decode("utf-8"))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--prompt", default=DEFAULT_PROMPT)
    ap.add_argument("--seed", type=int, default=20261211)
    ap.add_argument("--width", type=int, default=768)
    ap.add_argument("--height", type=int, default=1365)
    ap.add_argument("--ref", default="yd_base_body.png")
    ap.add_argument("--ckpt", default="flux1-dev-fp8.safetensors")
    ap.add_argument("--lora", default="uso-flux1-dit-lora-v1.safetensors")
    ap.add_argument("--patch", default="uso-flux1-projector-v1.safetensors")
    ap.add_argument("--clip", default="sigclip_vision_patch14_384.safetensors")
    ap.add_argument("--out", default=os.path.join(HERE, "uso_repair_submitted.json"))
    ap.add_argument("--wait", action="store_true")
    a = ap.parse_args()

    wf = patch(load_template(), a.prompt, a.seed, a.width, a.height,
               a.ref, a.ckpt, a.lora, a.patch, a.clip)
    with open(a.out, "w", encoding="utf-8") as f:
        json.dump(wf, f, ensure_ascii=False, indent=1)
    res = submit(wf)
    pid = res.get("prompt_id")
    print("submitted prompt_id=", pid, "node_errors=", json.dumps(res.get("node_errors"), ensure_ascii=False))
    if not a.wait:
        return
    t0 = time.time()
    while time.time() - t0 < 900:
        h = history(pid)
        if pid in h:
            entry = h[pid]
            outs = entry.get("outputs", {})
            files = []
            for nid, o in outs.items():
                for im in o.get("images", []):
                    files.append(os.path.join("output", im.get("subfolder", ""), im["filename"]))
            print("status=", entry.get("status", {}).get("status_str"), "elapsed=%.1fs" % (time.time() - t0))
            print("files=", files)
            return
        time.sleep(5)
    print("timeout waiting")


if __name__ == "__main__":
    main()

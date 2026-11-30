"""她会画画（#107、#109）：用免费的云端画图模型，画好存进 data/media 发给他。

他选的：免费云端（快、不占显卡）。两家免费的，填了哪家的 Key 就用哪家，都填了先用硅基流动、不行自动换魔搭：
- 硅基流动 Kolors（快手“可图”）：和语音识别同一个 Key。模型本身免费，但硅基流动要求账户实名、余额不能是负的，
  否则所有模型（包括免费的）都回 402“余额不足”（#109 他就遇到了）。
- 魔搭 ModelScope 的 Qwen-Image（通义千问画图，画质更好、中文字也能画）：魔搭账号绑定实名的阿里云账号后每天有免费次数。
  要排队：先提交，再隔几秒问一次画好没有。
- 工具 draw_image：她自己写画面描述（中文就行），画好的图存进 data/media（和他发来的图同一个地方），
  回答里写【图片：文件名】就发给他；她画了却忘了写，也会把最后画的那张带上（agent._send_media）。
- 图片地址过一阵就失效（硅基流动一小时），画好马上下载存下来。
- 硅基流动默认带“AI 生成”水印（他们的规矩：去掉水印要自己另加标识），不去掉。
接口文档：https://api-docs.siliconflow.cn/docs/api/images-generations-post
         https://www.modelscope.cn/docs/model-service/API-Inference/intro
"""
from __future__ import annotations

import secrets
import threading
import time
from pathlib import Path
from typing import Callable

import httpx

from .net import NET

# 两家免费的画图服务（顺序就是“都能用时先用谁”）
SERVICES: dict[str, dict] = {
    "siliconflow": {"name": "硅基流动 Kolors", "short": "硅基流动", "model": "Kwai-Kolors/Kolors",
                    "base_url": "https://api.siliconflow.cn/v1", "key_env": "SILICONFLOW_API_KEY",
                    "key_url": "https://cloud.siliconflow.cn/account/ak",
                    "note": "和语音识别同一个 Key；要实名，账户余额不能是负的"},
    "modelscope": {"name": "魔搭 Qwen-Image", "short": "魔搭", "model": "Qwen/Qwen-Image",
                   "base_url": "https://api-inference.modelscope.cn/v1", "key_env": "MODELSCOPE_API_KEY",
                   "key_url": "https://modelscope.cn/my/myaccesstoken",
                   "note": "魔搭账号绑定实名的阿里云账号后每天有免费次数；要排队，二三十秒到一分钟一张"},
}
# 以前的名字（别处还在用）
BASE_URL = SERVICES["siliconflow"]["base_url"]
MODEL = SERVICES["siliconflow"]["model"]
KEY_ENV = SERVICES["siliconflow"]["key_env"]
KEY_URL = SERVICES["siliconflow"]["key_url"]
# Kolors 推荐的尺寸（文档里只列了方的和竖的）；横的不在推荐里，被拒就退回方图。Qwen-Image 都能画
SIZES: dict[str, tuple[str, str]] = {
    "square": ("1024x1024", "方图"),
    "portrait": ("960x1280", "竖图（3:4）"),
    "phone": ("720x1280", "手机壁纸（9:16）"),
    "tall": ("720x1440", "长图（1:2）"),
    "landscape": ("1280x960", "横图（4:3）"),
}
STEPS = 25
GUIDANCE = 7.5
NEGATIVE = "低质量，模糊，变形，多余的手指，畸形的手，文字水印，丑陋"
PROMPT_MAX = 900
TIMEOUT = httpx.Timeout(120, connect=15)
IMAGE_MAX_BYTES = 15 * 1024 * 1024
POLL_EVERY = 3.0          # 魔搭：隔几秒问一次画好没有
POLL_MAX = 180.0          # 最多等多久
ACCOUNT_PAUSE = 600.0     # 账号层面不能用（402/401/403）：这么久内直接用下一家，不再先撞一次


class PaintError(Exception):
    """画不成：消息是给人看的话（原样告诉他）。account=True 表示是账号的问题（换一家也许行）。"""

    def __init__(self, msg: str, account: bool = False, busy: bool = False, status: int = 0):
        super().__init__(msg)
        self.account, self.busy, self.status = account, busy, status


def new_name(ext: str) -> str:
    """和他发来的图同样的文件名（vision.ANY_NAME），这样【图片：文件名】、看图都认。"""
    return time.strftime("img-%Y%m%d-%H%M%S-") + secrets.token_hex(3) + "." + ext


def image_ext(data: bytes, ctype: str = "") -> str:
    if data[:8] == b"\x89PNG\r\n\x1a\n":
        return "png"
    if data[:3] == b"\xff\xd8\xff":
        return "jpg"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "webp"
    if "png" in ctype:
        return "png"
    if "jpeg" in ctype or "jpg" in ctype:
        return "jpg"
    if "webp" in ctype:
        return "webp"
    return ""


def _message(r: httpx.Response) -> str:
    try:
        body = r.json()
        if isinstance(body, dict):
            err = body.get("errors") or body.get("error")
            msg = body.get("message") or body.get("Message") or (err.get("message") if isinstance(err, dict) else err) or body
        else:
            msg = body
    except ValueError:
        msg = r.text
    return str(msg)[:200]


def explain(r: httpx.Response, service: str = "siliconflow") -> PaintError:
    """服务回的错误 → 给他看的话。"""
    s = SERVICES[service]
    who, msg, code = s["short"], _message(r), r.status_code
    if code == 401:
        return PaintError(f"{who}说 Key 不对（401）：到“设置 → 能力 → 权限 → 画画”里重新填{who}的 Key", account=True, status=code)
    if code == 402 and service == "siliconflow":
        return PaintError("硅基流动说账户余额不足（402）。Kolors 本身免费，但硅基流动要求账户实名、余额不能是负的，"
                          "不然连免费模型也停用：到 cloud.siliconflow.cn 看一下“实名认证”和“余额”（欠费的话充到不欠就行），"
                          "或者在“设置 → 能力 → 权限 → 画画”里填魔搭的 Key，用魔搭画（也免费）", account=True, status=code)
    if code == 402:
        return PaintError(f"{who}说额度不够（402）：{msg}", account=True, status=code)
    if code == 403:
        extra = "魔搭要先把账号绑定实名的阿里云账号才能调用" if service == "modelscope" else "可能要先实名认证，或者账户欠费了"
        return PaintError(f"{who}不让用（403），{extra}：{msg}", account=True, status=code)
    if code == 429:
        if service == "modelscope":
            return PaintError(f"魔搭说今天的免费次数用完了或者画得太快（429），过一会儿或明天再画：{msg}", busy=True, status=code)
        return PaintError("硅基流动说画得太快了（429，免费的每分钟 2 张），等一会儿再画", busy=True, status=code)
    if code in (500, 502, 503, 504):
        return PaintError(f"{who}的画图服务现在太忙（{code}），过一会儿再试", busy=True, status=code)
    if code == 400 and any(w in msg.lower() for w in ("sensitive", "敏感", "审核", "illegal", "content", "违规")):
        return PaintError(f"描述被{who}的内容审核拦下了，换个说法再画：{msg}", status=code)
    return PaintError(f"{who}画图出错（{code}）：{msg}", status=code)


class Painter:
    """画一张图存进 data/media。env：取 Key 用（.env + 环境变量）；transport：测试时换成假的网络。"""

    def __init__(self, env: Callable[[], dict[str, str]], media_dir: Path,
                 transport: httpx.BaseTransport | None = None):
        self.env = env
        self.media_dir = Path(media_dir)
        self.transport = transport
        self.drawn: list[str] = []          # 画过的图（新的在后面）；agent 用它把忘了发的那张带上
        self.count = 0                      # 一共画了几张（agent 记下一句话开始时的数，看这句话里画了没有）
        self.last_error = ""
        self.last_service = ""
        self.paused: dict[str, tuple[float, str]] = {}   # 账号层面不能用的服务：到什么时候、为什么
        self.poll_every = POLL_EVERY
        self._lock = threading.Lock()

    def key(self, service: str = "siliconflow") -> str:
        try:
            return (self.env().get(SERVICES[service]["key_env"]) or "").strip()
        except Exception:  # noqa: BLE001
            return ""

    def services(self) -> list[str]:
        """有 Key 的服务（按先后）。"""
        return [s for s in SERVICES if self.key(s)]

    def ready(self) -> bool:
        return bool(self.services())

    def status(self) -> dict:
        now = time.time()
        items = []
        for sid, s in SERVICES.items():
            until, why = self.paused.get(sid, (0.0, ""))
            items.append({"id": sid, "name": s["name"], "model": s["model"], "key_env": s["key_env"], "key_url": s["key_url"],
                          "note": s["note"], "has_key": bool(self.key(sid)), "problem": why if until > now else ""})
        ok = [i for i in items if i["has_key"]]
        return {"ready": bool(ok), "model": MODEL, "services": items,
                "provider": (ok[0]["name"] + "（免费）") if ok else "",
                "sizes": [{"id": k, "name": v[1], "size": v[0]} for k, v in SIZES.items()],
                "drawn": len(self.drawn), "last_error": self.last_error, "last_service": self.last_service}

    def _client(self, url: str, timeout=TIMEOUT) -> httpx.Client:
        return httpx.Client(timeout=timeout, transport=self.transport, trust_env=False,
                            proxy=None if self.transport is not None else NET.route(url))

    def _order(self) -> list[str]:
        """先用没被停的，被停的放后面（都被停了也还试一下：可能已经充好了）。"""
        now = time.time()
        have = self.services()
        return [s for s in have if self.paused.get(s, (0, ""))[0] <= now] + \
               [s for s in have if self.paused.get(s, (0, ""))[0] > now]

    def draw(self, prompt: str, size: str = "square", negative: str = "", seed: int | None = None) -> dict:
        """画一张：返回 {"file", "size", "seed", "seconds", "fell_back", "service"}；画不成抛 PaintError。"""
        prompt = " ".join(str(prompt or "").split())[:PROMPT_MAX]
        if not prompt:
            raise PaintError("没写要画什么")
        order = self._order()
        if not order:
            raise PaintError("还没有画图的 Key：在“设置 → 能力 → 权限 → 画画”里填硅基流动或魔搭的 Key（都免费注册），填好就能画")
        want = size if size in SIZES else "square"
        t0 = time.time()
        errors: list[PaintError] = []
        for service in order:
            try:
                data, used, got_seed, fell_back = self._draw_with(service, prompt, want, negative, seed)
            except PaintError as e:
                errors.append(e)
                if e.account:
                    self.paused[service] = (time.time() + ACCOUNT_PAUSE, str(e))
                if e.account or e.busy:
                    continue                           # 账号不能用 / 太忙：有下一家就换下一家
                break                                  # 描述被拦、回复不对：换一家也一样，不白跑
            self.paused.pop(service, None)
            ext = image_ext(data)
            if not ext:
                errors.append(PaintError(f"{SERVICES[service]['short']}给的不是图片"))
                break
            name = new_name(ext)
            self.media_dir.mkdir(parents=True, exist_ok=True)
            (self.media_dir / name).write_bytes(data)
            with self._lock:
                self.drawn.append(name)
                del self.drawn[:-50]
                self.count += 1
            self.last_error, self.last_service = "", service
            return {"file": name, "size": used, "seed": got_seed, "seconds": round(time.time() - t0, 1),
                    "fell_back": fell_back, "service": service, "service_name": SERVICES[service]["name"],
                    "switched": len(errors) > 0}
        msg = "；".join(str(e) for e in errors) if len(errors) > 1 else str(errors[0])
        self.last_error = msg
        raise PaintError(msg, account=all(e.account for e in errors), busy=any(e.busy for e in errors))

    def _draw_with(self, service: str, prompt: str, want: str, negative: str, seed: int | None):
        key = self.key(service)
        go = self._kolors if service == "siliconflow" else self._modelscope
        try:
            data, got_seed = go(key, prompt, SIZES[want][0], negative, seed)
            return data, SIZES[want][0], got_seed, False
        except PaintError as e:
            if want == "square" or e.status != 400 or "审核" in str(e):
                raise
            data, got_seed = go(key, prompt, SIZES["square"][0], negative, seed)   # 尺寸不认：画方的
            return data, SIZES["square"][0], got_seed, True

    def _download(self, url: str) -> bytes:
        with self._client(url, timeout=httpx.Timeout(60, connect=15)) as http:
            g = http.get(url)
            if g.status_code >= 400:
                raise PaintError(f"图画好了但下载不下来（{g.status_code}）")
            if len(g.content) > IMAGE_MAX_BYTES:
                raise PaintError("画出来的图太大了")
            return g.content

    def _kolors(self, key: str, prompt: str, size: str, negative: str, seed: int | None) -> tuple[bytes, int]:
        body = {"model": SERVICES["siliconflow"]["model"], "prompt": prompt, "image_size": size,
                "num_inference_steps": STEPS, "guidance_scale": GUIDANCE,
                "negative_prompt": " ".join(str(negative or "").split())[:300] or NEGATIVE}
        if seed is not None:
            body["seed"] = int(seed)
        url = SERVICES["siliconflow"]["base_url"] + "/images/generations"
        try:
            with self._client(url) as http:
                r = http.post(url, json=body, headers={"Authorization": f"Bearer {key}"})
                if r.status_code >= 400:
                    raise explain(r, "siliconflow")
                try:
                    out = r.json()
                    img_url = out["images"][0]["url"]
                except (ValueError, KeyError, IndexError, TypeError) as e:
                    raise PaintError("硅基流动的回复里没有图") from e
            data = self._download(img_url)
        except httpx.TimeoutException as e:
            raise PaintError("硅基流动画得太久没回（超时），过一会儿再试", busy=True) from e
        except httpx.HTTPError as e:
            raise PaintError(f"连不上硅基流动（{type(e).__name__}），看看网络", busy=True) from e
        return data, int(out.get("seed") or 0) if isinstance(out, dict) else 0

    def _modelscope(self, key: str, prompt: str, size: str, negative: str, seed: int | None) -> tuple[bytes, int]:
        base = SERVICES["modelscope"]["base_url"]
        headers = {"Authorization": f"Bearer {key}"}
        body = {"model": SERVICES["modelscope"]["model"], "prompt": prompt, "size": size,
                "negative_prompt": " ".join(str(negative or "").split())[:300] or NEGATIVE}
        if seed is not None:
            body["seed"] = int(seed)
        try:
            with self._client(base) as http:
                r = http.post(base + "/images/generations", json=body,
                              headers={**headers, "X-ModelScope-Async-Mode": "true"})
                if r.status_code >= 400:
                    raise explain(r, "modelscope")
                try:
                    task = r.json()["task_id"]
                except (ValueError, KeyError, TypeError) as e:
                    raise PaintError("魔搭的回复里没有任务号") from e
                deadline = time.time() + POLL_MAX
                while True:
                    g = http.get(f"{base}/tasks/{task}", headers={**headers, "X-ModelScope-Task-Type": "image_generation"})
                    if g.status_code >= 400:
                        raise explain(g, "modelscope")
                    try:
                        st = g.json()
                    except ValueError as e:
                        raise PaintError("魔搭的回复不是 JSON") from e
                    status = str(st.get("task_status") or "").upper()
                    if status == "SUCCEED":
                        imgs = st.get("output_images") or []
                        if not imgs:
                            raise PaintError("魔搭说画好了，但没有图")
                        img_url = imgs[0]
                        break
                    if status in ("FAILED", "CANCELED", "CANCELLED"):
                        why = st.get("errors") or st.get("message") or ""
                        why = why.get("message", why) if isinstance(why, dict) else why
                        raise PaintError(f"魔搭没画成：{str(why)[:200] or '画图失败'}")
                    if time.time() > deadline:
                        raise PaintError("魔搭排队太久还没画好，过一会儿再试", busy=True)
                    time.sleep(self.poll_every)
            data = self._download(img_url)
        except httpx.TimeoutException as e:
            raise PaintError("魔搭太久没回（超时），过一会儿再试", busy=True) from e
        except httpx.HTTPError as e:
            raise PaintError(f"连不上魔搭（{type(e).__name__}），看看网络", busy=True) from e
        return data, int(seed or 0)


def draw_tool(painter_getter: Callable[[], Painter | None]):
    from .tools import Tool

    def run(prompt: str = "", size: str = "square", negative_prompt: str = "") -> str:
        p = painter_getter()
        if p is None:
            return "错误：现在不能画图"
        try:
            got = p.draw(prompt, size, negative_prompt)
        except PaintError as e:
            return f"没画成：{e}"
        note = "（这个尺寸不支持，画成了方图）" if got["fell_back"] else ""
        where = Path(p.media_dir).resolve() / got["file"]     # 完整路径：上传到网页（微店商品图）时要用
        return (f"画好了：{got['file']}（{got['service_name']}，{got['size']}，{got['seconds']} 秒）{note}，存在 {where}。"
                f"要给他看就在回答里单独写一行【图片：{got['file']}】；想看看画得怎么样可以用 look_at_image。")

    return Tool(
        name="draw_image",
        description=(
            "画一张图（免费的云端画图模型，十几秒到一分钟）。他让你画画、做头像 / 壁纸 / 插画，或者你想画点什么给他看时用。"
            "prompt 用中文写清楚：画什么（主体、动作、表情）、在哪（场景、背景）、什么风格（照片 / 水彩 / 动漫 / 油画…）、"
            "光线和色调、构图（特写 / 全身 / 远景）。一次画一张；不满意就改描述再画。画好返回文件名。"
        ),
        parameters={
            "type": "object",
            "properties": {
                "prompt": {"type": "string", "description": "画面描述，越具体越好"},
                "size": {"type": "string", "enum": list(SIZES),
                         "description": "square 方图（默认）、portrait 竖图 3:4、phone 手机壁纸 9:16、tall 长图 1:2、landscape 横图"},
                "negative_prompt": {"type": "string", "description": "不想出现的东西（可以不填）"},
            },
            "required": ["prompt"],
        },
        fn=run,
        read_only=True,
        timeout=240,
    )

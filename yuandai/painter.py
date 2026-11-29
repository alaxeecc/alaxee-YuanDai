"""她会画画（#107）：用硅基流动的免费画图模型 Kolors（快手“可图”）。

他选的：免费云端（和语音识别、语音克隆同一个硅基流动的 Key），快、不占显卡。
- 工具 draw_image：她自己写画面描述（中文就行），画好的图存进 data/media（和他发来的图同一个地方），
  回答里写【图片：文件名】就发给他；她画了却忘了写，也会把最后画的那张带上（agent._send_media）。
- 硅基流动给的图片地址一小时后就失效，画好马上下载存下来。
- 默认带硅基流动的“AI 生成”水印（他们的规矩：去掉水印要自己另加标识），不去掉。
接口文档：https://api-docs.siliconflow.cn/docs/api/images-generations-post
"""
from __future__ import annotations

import secrets
import threading
import time
from pathlib import Path
from typing import Callable

import httpx

from .net import NET

BASE_URL = "https://api.siliconflow.cn/v1"
MODEL = "Kwai-Kolors/Kolors"
KEY_ENV = "SILICONFLOW_API_KEY"
KEY_URL = "https://cloud.siliconflow.cn/account/ak"
# Kolors 推荐的尺寸（文档里只列了方的和竖的）；横的不在推荐里，被拒就退回方图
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


class PaintError(Exception):
    """画不成：消息是给人看的话（原样告诉他）。"""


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


def explain(r: httpx.Response) -> str:
    try:
        body = r.json()
        msg = body.get("message") or body.get("error") or body if isinstance(body, dict) else body
    except ValueError:
        msg = r.text
    msg = str(msg)[:200]
    if r.status_code == 401:
        return "硅基流动说 Key 不对（401）：到“设置 → 选模型”或“设置 → 语音”里重新填硅基流动的 Key"
    if r.status_code == 403:
        return f"硅基流动不让用（403），可能要先实名认证，或者账户欠费了：{msg}"
    if r.status_code == 429:
        return "硅基流动说画得太快了（429），等一会儿再画"
    if r.status_code in (503, 504):
        return f"硅基流动的画图服务现在太忙（{r.status_code}），过一会儿再试"
    if r.status_code == 400 and any(w in msg.lower() for w in ("sensitive", "敏感", "审核", "illegal", "content")):
        return f"描述被硅基流动的内容审核拦下了，换个说法再画：{msg}"
    return f"硅基流动画图出错（{r.status_code}）：{msg}"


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
        self._lock = threading.Lock()

    def key(self) -> str:
        try:
            return (self.env().get(KEY_ENV) or "").strip()
        except Exception:  # noqa: BLE001
            return ""

    def ready(self) -> bool:
        return bool(self.key())

    def status(self) -> dict:
        return {"ready": self.ready(), "model": MODEL, "provider": "硅基流动 Kolors（免费）", "key_env": KEY_ENV,
                "key_url": KEY_URL, "sizes": [{"id": k, "name": v[1], "size": v[0]} for k, v in SIZES.items()],
                "drawn": len(self.drawn), "last_error": self.last_error}

    def _client(self, url: str, timeout=TIMEOUT) -> httpx.Client:
        return httpx.Client(timeout=timeout, transport=self.transport, trust_env=False,
                            proxy=None if self.transport is not None else NET.route(url))

    def draw(self, prompt: str, size: str = "square", negative: str = "", seed: int | None = None) -> dict:
        """画一张：返回 {"file", "size", "seed", "seconds", "fell_back"}；画不成抛 PaintError。"""
        prompt = " ".join(str(prompt or "").split())[:PROMPT_MAX]
        if not prompt:
            raise PaintError("没写要画什么")
        key = self.key()
        if not key:
            raise PaintError("还没有硅基流动的 Key：在“设置 → 选模型”或“设置 → 语音”里填一下（免费注册，"
                             f"Key 在 {KEY_URL}），填好就能画")
        want = size if size in SIZES else "square"
        t0 = time.time()
        try:
            data, used, got_seed = self._generate(key, prompt, SIZES[want][0], negative, seed)
            fell_back = False
        except PaintError as e:
            if want == "square" or "400" not in str(e) or "审核" in str(e):
                self.last_error = str(e)
                raise
            data, used, got_seed = self._generate(key, prompt, SIZES["square"][0], negative, seed)   # 尺寸不认：画方的
            fell_back = True
        ext = image_ext(data)
        if not ext:
            self.last_error = "硅基流动给的不是图片"
            raise PaintError(self.last_error)
        name = new_name(ext)
        self.media_dir.mkdir(parents=True, exist_ok=True)
        (self.media_dir / name).write_bytes(data)
        with self._lock:
            self.drawn.append(name)
            del self.drawn[:-50]
            self.count += 1
        self.last_error = ""
        return {"file": name, "size": used, "seed": got_seed, "seconds": round(time.time() - t0, 1),
                "fell_back": fell_back}

    def _generate(self, key: str, prompt: str, size: str, negative: str, seed: int | None) -> tuple[bytes, str, int]:
        body = {"model": MODEL, "prompt": prompt, "image_size": size,
                "num_inference_steps": STEPS, "guidance_scale": GUIDANCE,
                "negative_prompt": " ".join(str(negative or "").split())[:300] or NEGATIVE}
        if seed is not None:
            body["seed"] = int(seed)
        url = BASE_URL + "/images/generations"
        try:
            with self._client(url) as http:
                r = http.post(url, json=body, headers={"Authorization": f"Bearer {key}"})
                if r.status_code >= 400:
                    raise PaintError(explain(r))
                try:
                    out = r.json()
                    img_url = out["images"][0]["url"]
                except (ValueError, KeyError, IndexError, TypeError) as e:
                    raise PaintError("硅基流动的回复里没有图") from e
            with self._client(img_url, timeout=httpx.Timeout(60, connect=15)) as http:
                g = http.get(img_url)
                if g.status_code >= 400:
                    raise PaintError(f"图画好了但下载不下来（{g.status_code}）")
                if len(g.content) > IMAGE_MAX_BYTES:
                    raise PaintError("画出来的图太大了")
                data = g.content
        except httpx.TimeoutException as e:
            raise PaintError("硅基流动画得太久没回（超时），过一会儿再试") from e
        except httpx.HTTPError as e:
            raise PaintError(f"连不上硅基流动（{type(e).__name__}），看看网络") from e
        return data, size, int(out.get("seed") or 0) if isinstance(out, dict) else 0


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
        note = "（横图尺寸不支持，画成了方图）" if got["fell_back"] else ""
        return (f"画好了：{got['file']}（{got['size']}，{got['seconds']} 秒）{note}。"
                f"要给他看就在回答里单独写一行【图片：{got['file']}】；想看看画得怎么样可以用 look_at_image。")

    return Tool(
        name="draw_image",
        description=(
            "画一张图（硅基流动的 Kolors 模型，免费，十几秒）。他让你画画、做头像 / 壁纸 / 插画，或者你想画点什么给他看时用。"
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
        timeout=180,
    )

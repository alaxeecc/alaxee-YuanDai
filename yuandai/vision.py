"""她能看图（2026-11-28）。

以前：他发不了图片；工具返回的截图（UE 视口、浏览器）存下来给他看了，她自己只拿到一行“[图片 xxx.png]，你看不到”。

现在：
- **他发图片**：聊天框里粘贴、拖进来、点“图片”按钮选。图片存在 data/media（img-*.png 这样的名字）。
- **回答前先看**：看图的模型（“按任务选模型”里的“看图”；没设就试日常模型）把每张图客观描述一遍——是什么、要紧的细节、
  图里的字照抄——描述跟着这句话进对话，之后几轮接着问“左边那个是什么”也接得上（描述存在对话记录里）。
  日常模型不会看图也没关系（例如 DeepSeek），看图的事交给看图的模型。
- **再仔细看一眼**：工具 look_at_image(image, question)——他发的图、工具返回的截图（[图片 mcp-…png]）、
  工作目录里的图片文件都能看，带着具体的问题看（“表格第三行写的什么”）。
- **记得看过什么**：看到的写进对话日志，自动整理时会知道“他发了一张猫的照片”。
- 看不成（没设看图模型、日常模型不支持图片、网络出错）：如实说没看成，告诉他可以在设置里选一个会看图的模型，不编图里的内容。

同一张图的描述存在 data/media/seen.json，不重复花钱。
"""
from __future__ import annotations

import base64
import json
import re
import secrets
import threading
import time
from pathlib import Path
from typing import Any, Callable

UPLOAD_NAME = re.compile(r"^img-[0-9]{8}-[0-9]{6}-[0-9a-f]{6}\.(png|jpg|webp|gif)$")
ANY_NAME = re.compile(r"^(?:img|mcp)-[0-9]{8}-[0-9]{6}-[0-9a-f]{6}\.(png|jpg|webp|gif)$")
UPLOAD_KEEP = 500                 # data/media 里最多留几张他发来的图片（旧的删掉）
UPLOAD_MAX_BYTES = 15 * 1024 * 1024
MAX_IMAGES = 6                    # 一句话最多带几张
SEEN_CHARS = 800                  # 一张图的描述最多多少字
MIME = {"png": "image/png", "jpg": "image/jpeg", "webp": "image/webp", "gif": "image/gif"}
_MAGIC = {"png": b"\x89PNG", "jpg": b"\xff\xd8\xff", "gif": b"GIF8", "webp": b"RIFF"}
_FILE_EXT = {".png": "png", ".jpg": "jpg", ".jpeg": "jpg", ".webp": "webp", ".gif": "gif"}

DESCRIBE = """这张图片是他（和远黛聊天的人）发给远黛的。远黛只能看文字，请替她把图片看清楚、写下来。
他发图时说：{said}

要求：
- 第一句说这是什么（照片 / 截图 / 文档 / 聊天记录 / 表格 / 图表 / 表情包……）、大概是什么场景。
- 如果是表情包（聊天里斗图用的、带配字的小图、梗图、动图），第一句就写“这是一个表情包”，再写它表达的情绪或意思，配字用引号原样照抄。
- 再写要紧的细节：东西、位置、颜色、数量、状态；截图写清是什么软件、什么界面、显示了什么、有没有报错。
- 图里的文字原样照抄（太多就抄和他这句话有关的、标题和要紧的）。
- 人只写外观、动作、表情，不猜是谁。看不清的直接说看不清，不要猜。
- 只描述，不要回答他的问题，不要评价，不要客套；提到发图的人就说“他”，不要说“用户”。{limit} 字以内。"""

ASK = """请看这张图片，回答：{question}

只根据图里看得到的回答；图里的文字原样照抄；看不清或没有就直说，不要猜。{limit} 字以内。"""


def sniff(data: bytes) -> str:
    for ext, magic in _MAGIC.items():
        if data.startswith(magic) and (ext != "webp" or data[8:12] == b"WEBP"):
            return ext
    return ""


def decode_upload(data: str) -> bytes | None:
    """网页传来的图片：data:image/png;base64,… 或纯 base64。"""
    s = str(data or "")
    if s.startswith("data:"):
        s = s.split(",", 1)[1] if "," in s else ""
    try:
        return base64.b64decode(re.sub(r"\s", "", s) + "=" * (-len(s.strip()) % 4), validate=False)
    except (ValueError, TypeError):
        return None


def save_upload(data: bytes, media_dir: Path) -> str | None:
    """他发来的图片存到 data/media，返回文件名；不是图片、太大时返回 None。"""
    ext = sniff(data or b"")
    if not ext or len(data) > UPLOAD_MAX_BYTES:
        return None
    media_dir.mkdir(parents=True, exist_ok=True)
    name = f"img-{time.strftime('%Y%m%d-%H%M%S')}-{secrets.token_hex(3)}.{ext}"
    (media_dir / name).write_bytes(data)
    old = sorted((f for f in media_dir.iterdir() if UPLOAD_NAME.match(f.name)), key=lambda f: f.name)
    for f in old[:-UPLOAD_KEEP]:
        try:
            f.unlink()
        except OSError:
            pass
    return name


def seen_block(images: list[dict]) -> str:
    """跟着他这句话一起给模型的：他发了几张图、每张图里有什么。"""
    if not images:
        return ""
    lines = [f"[他发来 {len(images)} 张图片；下面是看图时写下的，你可以当作自己看到的，自然地说，不用提“描述”]"
             if len(images) > 1 else "[他发来一张图片；下面是看图时写下的，你可以当作自己看到的，自然地说，不用提“描述”]"]
    for im in images:
        lines.append(f"[图片 {im.get('name')}] {im.get('seen') or '（没看成）'}")
    return "\n".join(lines)


def _unsupported(err: str) -> bool:
    return bool(re.search(r"image|vision|multimodal|多模态|图片|不支持|unsupported|invalid.*content|400", err, re.I))


LOOK_MAX_PIXELS = 2_400_000     # 送去看图的最多这么多像素（约 1900x1260）


def shrink(data: bytes, ext: str) -> tuple[bytes, str]:
    """太大的图先缩小再送去看（12-02 云端：她截了他整个桌面 3280x3040，看图的模型 135 秒没看完，工具超时）。
    只按总像素缩：窄长的小截图（比如 2560x140 的标签栏）不动，字不会糊。没装 Pillow、读不了就原样送。"""
    try:
        from PIL import Image
        import io
        img = Image.open(io.BytesIO(data))
        w, h = img.size
        if w * h <= LOOK_MAX_PIXELS or getattr(img, "is_animated", False):
            return data, ext
        k = (LOOK_MAX_PIXELS / (w * h)) ** 0.5
        img = img.convert("RGBA" if img.mode in ("RGBA", "LA", "P") else "RGB")
        img = img.resize((max(1, int(w * k)), max(1, int(h * k))), Image.LANCZOS)
        out = io.BytesIO()
        img.save(out, format="PNG", optimize=True)
        return out.getvalue(), "png"
    except Exception:  # noqa: BLE001
        return data, ext


class Looker:
    """看图。llm_getter() 返回看图用的模型（会看图的）；media_dir 是 data/media；working_dir 里的图片文件也能看。"""

    def __init__(self, llm_getter: Callable[[], Any], media_dir: Path, working_dir: Path | None = None,
                 has_vision_model: Callable[[], bool] = lambda: False, extra_dirs: list[Path] | None = None):
        self.llm_getter = llm_getter
        self.media_dir = Path(media_dir)
        self.working_dir = Path(working_dir) if working_dir else None
        # 工作目录外也能看的：浏览器等外部服务存下的（data/mcp-files）。云端 12-01：她截了图却看不了
        self.extra_dirs = [Path(d) for d in (extra_dirs or [])]
        self.has_vision_model = has_vision_model
        self._lock = threading.Lock()
        self._seen: dict | None = None

    def for_folder(self, folder: Path) -> "Looker":
        """做项目时的她用：同一个看图模型，但相对路径按项目文件夹找（云端 12-02：项目里做的预览图，
        她用文件名去看，程序却到远黛的程序文件夹里找，连着三次“找不到”）。"""
        other = Looker(self.llm_getter, self.media_dir, folder, self.has_vision_model,
                       extra_dirs=self.extra_dirs)
        other._lock, other._seen = self._lock, self._seen
        return other

    def _allowed(self, p: Path) -> bool:
        for d in [self.working_dir, *self.extra_dirs]:
            if d is None:
                continue
            try:
                p.resolve().relative_to(Path(d).resolve())
                return True
            except (ValueError, OSError):
                continue
        return False

    def _find_by_name(self, name: str) -> Path | None:
        """给的路径不对、文件名对：在工作目录和浏览器存文件的地方按文件名找，找到多个用最新的。"""
        from .tools import find_named
        hits = find_named([self.working_dir, *self.extra_dirs], name)
        return hits[0] if hits else None

    # ---------- 找图 ----------
    def resolve(self, ref: str) -> tuple[Path | None, str]:
        """图片的文件名（[图片 xxx.png] 里的）或工作目录里的路径 → (文件, 问题)。"""
        ref = str(ref or "").strip().strip("[]").replace("图片 ", "").strip()
        if not ref:
            return None, "没说看哪张图"
        if ANY_NAME.match(ref):
            p = self.media_dir / ref
            return (p, "") if p.is_file() else (None, f"没有这张图片 {ref}（可能已经被清理掉了）")
        if self.working_dir is None:
            return None, f"没有这张图片 {ref}"
        p = Path(ref).expanduser()
        if not p.is_absolute():
            p = self.working_dir / p
        if p.suffix.lower() not in _FILE_EXT:
            return None, f"{ref} 不是图片（能看 png、jpg、webp、gif）"
        if not (self._allowed(p) and p.is_file()):
            # 路径写错了（浏览器存的图实际在 .playwright-mcp/ 下、项目里的图在子文件夹里）：按文件名找一找
            hit = self._find_by_name(ref)
            if hit is not None:
                p = hit
            elif not self._allowed(p):                  # 和读文件一样：只看工作目录（和浏览器存文件的地方）里的
                return None, f"{ref} 不在工作目录里，看不了"
            else:
                return None, f"找不到 {ref}"
        if p.stat().st_size > UPLOAD_MAX_BYTES:
            return None, f"{ref} 太大了（超过 {UPLOAD_MAX_BYTES // 1024 // 1024} MB）"
        return p, ""

    # ---------- 看 ----------
    def _call(self, path: Path, prompt: str) -> str:
        from .usage import as_purpose
        data = path.read_bytes()
        ext = sniff(data) or _FILE_EXT.get(path.suffix.lower(), "png")
        data, ext = shrink(data, ext)
        url = f"data:{MIME.get(ext, 'image/png')};base64,{base64.b64encode(data).decode('ascii')}"
        msg = {"role": "user", "content": [{"type": "text", "text": prompt}, {"type": "image_url", "image_url": {"url": url}}]}
        llm = self.llm_getter()
        from .models import thinking
        # 描述图片不用想：本机模型想一遍要多等半分钟
        resp = thinking(False, lambda: as_purpose("看图", lambda: llm.chat([msg], None)))
        text = str((resp or {}).get("content") or "").strip()
        if not text:
            raise RuntimeError("看图的模型没有回答")
        return text[:SEEN_CHARS * 2]

    def _failed(self, e: Exception) -> str:
        err = f"{type(e).__name__}: {e}"
        if self.has_vision_model():
            return f"（没看成：看图的模型出错了——{err[:120]}）"
        if _unsupported(err):
            return "（没看成：现在用的模型不会看图。可以在设置的“按任务选模型”里给“看图”选一个会看图的模型）"
        return f"（没看成：{err[:120]}。如果现在用的模型不会看图，可以在设置的“按任务选模型”里给“看图”选一个）"

    def describe(self, name: str, said: str = "") -> str:
        """他发来的图：客观描述一遍（同一张图只看一次）。看不成返回“（没看成：…）”。"""
        cache = self._cache()
        if name in cache:
            return cache[name]
        path, problem = self.resolve(name)
        if path is None:
            return f"（没看成：{problem}）"
        try:
            text = self._call(path, DESCRIBE.format(said=(said or "（没说话，只发了图）")[:300], limit=SEEN_CHARS))
        except Exception as e:  # noqa: BLE001 — 看不成也要接着聊
            return self._failed(e)
        text = text[:SEEN_CHARS]
        with self._lock:
            cache[name] = text
            self._save()
        return text

    def ask(self, ref: str, question: str = "") -> str:
        """look_at_image：带着问题看一张图。"""
        path, problem = self.resolve(ref)
        if path is None:
            return f"错误：{problem}"
        q = str(question or "").strip() or "图里有什么？把要紧的细节和文字都写下来。"
        try:
            return self._call(path, ASK.format(question=q[:500], limit=SEEN_CHARS))
        except Exception as e:  # noqa: BLE001
            return "错误：" + self._failed(e).strip("（）")

    # ---------- 看过的 ----------
    def _cache(self) -> dict:
        with self._lock:
            if self._seen is None:
                try:
                    self._seen = json.loads((self.media_dir / "seen.json").read_text(encoding="utf-8"))
                except (OSError, ValueError):
                    self._seen = {}
                if not isinstance(self._seen, dict):
                    self._seen = {}
            return self._seen

    def _save(self) -> None:
        seen = self._seen or {}
        if len(seen) > UPLOAD_KEEP:
            for k in sorted(seen)[:-UPLOAD_KEEP]:
                seen.pop(k, None)
        try:
            self.media_dir.mkdir(parents=True, exist_ok=True)
            tmp = self.media_dir / "seen.json.tmp"
            tmp.write_text(json.dumps(seen, ensure_ascii=False), encoding="utf-8")
            tmp.replace(self.media_dir / "seen.json")
        except OSError:
            pass


def image_tool(looker_getter: Callable[[], "Looker | None"]):
    from .tools import Tool
    return Tool(
        name="look_at_image",
        description=(
            "看一张图片，带着具体的问题看（例如“表格第三行写的什么”“报错信息是什么”“左边那个人穿什么颜色”）。"
            "能看：他发来的图片和工具返回的截图（对话或工具结果里 [图片 xxx.png] 的那个文件名），以及工作目录里的图片文件（路径）。"
            "他发来的图回答前已经看过一遍了，有不清楚的细节再用这个仔细看。"
        ),
        parameters={
            "type": "object",
            "properties": {
                "image": {"type": "string", "description": "图片的文件名（例如 img-20261128-093000-a1b2c3.png）或图片文件的路径"},
                "question": {"type": "string", "description": "想从图里知道什么"},
            },
            "required": ["image"],
        },
        fn=lambda image="", question="": (looker_getter().ask(image, question) if looker_getter() is not None
                                          else "错误：现在不能看图"),
        read_only=True,
    )

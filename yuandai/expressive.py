"""她不只会打字：发语音条、发表情包（2026-12-15）。

他说：她现在只有语言能力，没法发表情包、图片、语音条，这本身就不像正常的真人。

做法和动作标记（gestures.py）一样，不多调用一次模型（本机模型一次要几十秒）：
- **语音条**：她想用说的（哄他、撒娇、说晚安、语气比字要紧的时候），在回答最前面单独写一行【语音】。
  程序用“设置 → 语音对话”里的声音把这段话合成出来，聊天里显示成一条能点开听的语音，下面能看文字。
  合成不了（语音组件没装、网络不通）就照常显示文字，不会丢。
- **表情包**：她在回答最后单独写一行【表情包：想表达的意思】（开心 / 无语 / 抱抱……），程序从她收藏的表情包里
  挑一个最像的发出去；可以只发表情包不说话。收藏从哪来：他发给她的表情包她自己存下来（看图时认出是表情包），
  他也可以把图片直接放进 data/stickers 文件夹（文件名写上意思最好，例如“开心.gif”）。
- 收藏里一个都没有、语音用不了的时候，提示里就不提，她也就不会写这些标记。
"""
from __future__ import annotations

import json
import random
import re
import shutil
import threading
import time
from pathlib import Path
from typing import Callable

VOICE_LINE = re.compile(r"[ \t]*[【\[［]\s*(?:发)?语音(?:条)?\s*[】\]］][ \t]*\n?")
STICKER_LINE = re.compile(r"[ \t]*[【\[［]\s*(?:发)?表情(?:包)?\s*[:：]\s*([^】\]］\n]{1,24}?)\s*[】\]］][ \t]*\n?")
IMAGE_LINE = re.compile(r"[ \t]*[【［]\s*(?:发)?(?:图片|照片)\s*[:：]\s*([^】］\n]{1,260}?)\s*[】］][ \t]*\n?")
# 她唱好的歌（singer.py）：【歌：voice-….wav】，聊天里是一条能播放的语音
SONG_LINE = re.compile(r"[ \t]*[【［]\s*(?:发)?歌(?:曲)?\s*[:：]\s*([^】］\n]{1,80}?)\s*[】］][ \t]*\n?")
VOICE_MAX = 300           # 语音条最多这么多字（再长就是一大段话，打字发更合适）
OFTEN_MAX = 150           # “经常用声音”时，这么短的闲聊直接录成语音条（不全靠她记得写【语音】）
STICKER_EXT = {".png", ".jpg", ".jpeg", ".gif", ".webp"}
STICKER_MAX_BYTES = 2 * 1024 * 1024
STICKER_KEEP = 300        # 最多收藏这么多个（旧的、她没用过的先删）
LIST_SHOW = 40            # 背景里列出几个（让她知道收藏里大概有什么）
NAME_OK = re.compile(r"^[\w\-. （）()\u4e00-\u9fff]{1,80}$")
VOICE_NAME = re.compile(r"^voice-[0-9]{8}-[0-9]{6}-[0-9a-f]{6}\.(wav|mp3)$")
VOICE_KEEP = 200


_MEDIA_HEAD = re.compile(r"[ \t]*[【\[［]\s*(?:发)?(?:语音|表情|图片|照片|歌)")


def media_at_start(s: str) -> int:
    """s 开头是【语音】【表情包：…】【图片：…】：返回它占几个字（边写边念时跳过，不念出来）；不是 = 0。"""
    for rx in (VOICE_LINE, STICKER_LINE, IMAGE_LINE, SONG_LINE):
        m = rx.match(s or "")
        if m:
            return m.end()
    return 0


def maybe_media(s: str) -> bool:
    """s 开头可能是还没写完的媒体标记（等后面的字再判断）。"""
    return bool(_MEDIA_HEAD.match(s or "")) and len(s) <= 280 and not re.search(r"[】\]］\n]", s[1:])


def split_media(text: str) -> tuple[str, dict]:
    """从回答里取出【语音】【表情包：…】【图片：…】。返回（去掉标记后的回答，{"voice": True, "sticker": 意思, "image": 文件}）。"""
    media: dict = {}
    if not text or not any(w in text for w in ("语音", "表情", "图片", "照片", "歌")):
        return text, media
    m = SONG_LINE.search(text)
    if m:
        media["song"] = m.group(1).strip().strip("`\"'")
        text = SONG_LINE.sub("", text)
    if VOICE_LINE.search(text):
        media["voice"] = True
        text = VOICE_LINE.sub("", text)
    m = STICKER_LINE.search(text)
    if m:
        media["sticker"] = m.group(1).strip()
        text = STICKER_LINE.sub("", text)
    m = IMAGE_LINE.search(text)
    if m:
        media["image"] = m.group(1).strip().strip("`\"'")
        text = IMAGE_LINE.sub("", text)
    return text.strip(), media


def _norm(s: str) -> str:
    return re.sub(r"[\s，,。.!！?？、:：；;“”\"'（）()~～…]+", "", str(s or "").lower())


def _bigrams(s: str) -> set[str]:
    return {s[i:i + 2] for i in range(len(s) - 1)} if len(s) > 1 else {s} if s else set()


# 意思差不多的说法：她写“高兴”，收藏里写的是“开心”，也算对得上
SAME = [
    ("开心", "高兴", "快乐", "哈哈", "嘻嘻", "笑", "好耶", "耶"),
    ("无语", "无奈", "翻白眼", "服了", "呵呵", "汗"),
    ("难过", "伤心", "哭", "委屈", "呜呜", "心碎"),
    ("生气", "愤怒", "哼", "气死", "不理你"),
    ("抱抱", "拥抱", "抱一下", "安慰", "摸摸"),
    ("晚安", "睡觉", "困", "睡了"),
    ("早安", "早上好", "起床"),
    ("害羞", "脸红", "不好意思", "羞"),
    ("疑惑", "问号", "不懂", "啥", "什么"),
    ("加油", "冲", "奋斗", "打气"),
    ("谢谢", "感谢", "比心", "爱你", "么么"),
    ("惊讶", "震惊", "吃惊", "啊"),
    ("得意", "骄傲", "嘚瑟", "厉害"),
    ("撒娇", "求求", "拜托", "可怜"),
]


def _expand(want: str) -> list[str]:
    w = _norm(want)
    out = [w]
    for group in SAME:
        if any(x in w for x in group):
            out += [x for x in group if x not in out and len(x) > 1]
    return out


def match_score(want: str, desc: str) -> float:
    """想表达的意思和一个表情包的说明有多像（0~1）：主要看两个字连在一起的词对不对得上，单个字只算一点点（免得“开心”配上“心累”）。"""
    d = _norm(desc)
    if not d:
        return 0.0
    best = 0.0
    for i, w in enumerate(_expand(want)):
        if not w:
            continue
        q2, q1 = _bigrams(w), set(w)
        score = 0.8 * len(q2 & _bigrams(d)) / max(len(q2), 1) + 0.2 * len(q1 & set(d)) / max(len(q1), 1)
        if w in d:
            score = 1.0
        best = max(best, score * (1.0 if i == 0 else 0.85))     # 换了说法才对上的，稍微打点折
    return best


class Stickers:
    """她收藏的表情包：data/stickers 里的图片 + index.json（每个的意思、从哪来的、用过几次）。"""

    def __init__(self, root: Path):
        self.root = Path(root)
        self.index_path = self.root / "index.json"
        self.lock = threading.Lock()
        self.recent: list[str] = []          # 最近发过的（别老发同一个）

    # ---------- 读写 ----------
    def _load(self) -> dict:
        try:
            data = json.loads(self.index_path.read_text(encoding="utf-8"))
            return data if isinstance(data, dict) else {}
        except (OSError, ValueError):
            return {}

    def _save(self, data: dict) -> None:
        try:
            self.root.mkdir(parents=True, exist_ok=True)
            tmp = self.index_path.with_suffix(".tmp")
            tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
            tmp.replace(self.index_path)
        except OSError:
            pass

    def entries(self) -> list[dict]:
        """文件夹里所有的表情包（他直接放进来、还没登记的也算：先用文件名当意思）。"""
        if not self.root.is_dir():
            return []
        with self.lock:
            data = self._load()
            changed = False
            names = set()
            for p in sorted(self.root.iterdir()):
                if p.suffix.lower() not in STICKER_EXT or not p.is_file():
                    continue
                names.add(p.name)
                if p.name not in data:
                    stem = re.sub(r"[_\-]+", " ", p.stem).strip()
                    named = bool(re.search(r"[\u4e00-\u9fff]", stem)) or not re.fullmatch(r"[\w ]*\d[\w ]*", stem)
                    data[p.name] = {"desc": stem if named else "", "by": "folder", "at": time.time(), "used": 0}
                    changed = True
            for gone in [k for k in data if k not in names]:
                del data[gone]
                changed = True
            if changed:
                self._save(data)
            return [{"file": k, **v} for k, v in data.items()]

    def add(self, src: Path, desc: str, by: str = "him") -> str | None:
        """存一个表情包（他发来的那张图）。同一张不存两遍。返回存下的文件名。"""
        src = Path(src)
        try:
            raw = src.read_bytes()
        except OSError:
            return None
        if not raw or len(raw) > STICKER_MAX_BYTES or src.suffix.lower() not in STICKER_EXT:
            return None
        import hashlib
        digest = hashlib.sha1(raw).hexdigest()[:10]
        self.entries()
        with self.lock:
            data = self._load()
            if any(v.get("sha") == digest for v in data.values()):
                return None
            self.root.mkdir(parents=True, exist_ok=True)
            name = f"s-{digest}{src.suffix.lower()}"
            try:
                shutil.copyfile(src, self.root / name)
            except OSError:
                return None
            data[name] = {"desc": str(desc or "").strip()[:80], "by": by, "at": time.time(), "used": 0, "sha": digest}
            if len(data) > STICKER_KEEP:
                for k, _ in sorted(data.items(), key=lambda kv: (kv[1].get("used", 0), kv[1].get("at", 0)))[:len(data) - STICKER_KEEP]:
                    if k != name and data[k].get("by") != "folder":
                        (self.root / k).unlink(missing_ok=True)
                        del data[k]
            self._save(data)
            return name

    def describe_missing(self, describe: Callable[[Path], str], limit: int = 5) -> int:
        """还没写意思的（文件名看不出来的）：看一眼写上。返回写了几个。"""
        todo = [e for e in self.entries() if not e.get("desc")][:limit]
        n = 0
        for e in todo:
            try:
                desc = str(describe(self.root / e["file"]) or "").strip()
            except Exception:  # noqa: BLE001 — 看不了就下次再看
                continue
            if not desc:
                continue
            with self.lock:
                data = self._load()
                if e["file"] in data:
                    data[e["file"]]["desc"] = desc[:80]
                    self._save(data)
                    n += 1
        return n

    # ---------- 挑 ----------
    def pick(self, want: str) -> dict | None:
        """按她想表达的意思挑一个：意思最像的那几个里随便一个（最近发过的往后放）。一个都不像就不发。"""
        items = [e for e in self.entries() if e.get("desc")]
        if not items:
            return None
        if not _norm(want):
            return None
        scored = []
        for e in items:
            score = match_score(want, e["desc"])
            if score >= 0.4:
                scored.append((score - (0.2 if e["file"] in self.recent else 0.0), e))
        if not scored:
            return None
        top = max(s for s, _ in scored)
        pool = [e for s, e in scored if s >= top - 0.05]
        e = random.choice(pool)
        self.recent = (self.recent + [e["file"]])[-5:]
        with self.lock:
            data = self._load()
            if e["file"] in data:
                data[e["file"]]["used"] = int(data[e["file"]].get("used", 0)) + 1
                self._save(data)
        return e

    def block(self) -> str:
        """背景里的一段：她收藏了哪些表情包（意思）。一个都没有就是空的。"""
        items = [e for e in self.entries() if e.get("desc")]
        if not items:
            return ""
        items.sort(key=lambda e: (-int(e.get("used", 0)), -float(e.get("at", 0))))
        lines = [f"- {e['desc']}" for e in items[:LIST_SHOW]]
        more = f"（共 {len(items)} 个，这里是常用的和新存的）" if len(items) > LIST_SHOW else ""
        return "## 你收藏的表情包" + more + "\n" + "\n".join(lines)


def looks_like_sticker(seen: str) -> str:
    """看图的结果说它是表情包 / 梗图：返回一句意思（存进收藏时用）；不是就是空。"""
    t = str(seen or "")
    if t.startswith("（没看成") or not re.search(r"表情包|表情图|梗图|贴纸|meme|sticker|斗图", t[:80], re.I):
        return ""
    if re.search(r"(不是|并非|不像)(一个|一张)?(表情包|表情图|梗图|贴纸)", t[:80]):
        return ""
    m = re.search(r"[“\"「]([^”\"」]{1,20})[”\"」]", t)        # 图上的配文最能说明意思
    words = m.group(1) if m else ""
    rest = re.sub(r"^(这是|这|是)?(一个|一张)?(表情包|表情图|梗图|贴纸)[，,。.：:；;\s]*", "", re.sub(r"\s+", " ", t).strip())
    return ((words + "；") if words else "") + rest[:60]


def share_image(ref: str, media_dir: Path, working_dir: Path | None) -> tuple[str, str]:
    """她要发给他的一张图 → data/media 里的文件名（聊天里显示）。返回（文件名, 出了什么问题）。
    能发：data/media 里的（他发过的、工具截的图），工作目录里的图片文件（复制一份过来，原文件不动）。"""
    import secrets
    from .vision import ANY_NAME, UPLOAD_MAX_BYTES, _FILE_EXT
    ref = str(ref or "").strip().strip("[]").replace("图片 ", "").strip()
    if not ref:
        return "", "没说发哪张图"
    media_dir = Path(media_dir)
    if ANY_NAME.match(ref):
        return (ref, "") if (media_dir / ref).is_file() else ("", f"没有这张图片 {ref}")
    if working_dir is None:
        return "", f"找不到 {ref}"
    p = Path(ref).expanduser()
    if not p.is_absolute():
        p = Path(working_dir) / p
    try:
        p.resolve().relative_to(Path(working_dir).resolve())
    except (ValueError, OSError):
        return "", f"{ref} 不在工作目录里"
    ext = _FILE_EXT.get(p.suffix.lower())
    if not ext or not p.is_file():
        return "", f"{ref} 不是图片或者找不到"
    if p.stat().st_size > UPLOAD_MAX_BYTES:
        return "", f"{ref} 太大了"
    name = time.strftime("img-%Y%m%d-%H%M%S-") + secrets.token_hex(3) + "." + ext
    try:
        media_dir.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(p, media_dir / name)
    except OSError as e:
        return "", f"复制失败：{e}"
    return name, ""


def context_marks(content: str, media: dict | None) -> str:
    """对话记录里她发过的语音条 / 表情包 / 图：给模型看的时候把标记放回去（和她当时写的一样，也让她知道自己发过什么）。"""
    if not media:
        return content
    out = content
    if media.get("voice"):
        out = "【语音】\n" + out
    if media.get("image"):
        out += "\n【图片：" + str(media["image"].get("file") if isinstance(media["image"], dict) else media["image"]) + "】"
    if media.get("song"):
        out += "\n【歌：" + str(media["song"].get("file") if isinstance(media["song"], dict) else media["song"]) + "】"
    if media.get("sticker"):
        s = media["sticker"]
        out += "\n【表情包：" + str(s.get("want") or s.get("desc") if isinstance(s, dict) else s) + "】"
    return out.strip()


def voice_ok(text: str) -> bool:
    """“每句都用声音”时这句能不能说出来：不太长、没有代码 / 网址 / 一长串清单（这种真人也是打字发）。"""
    t = (text or "").strip()
    if not t or len(t) > VOICE_MAX or "```" in t or re.search(r"https?://|www\.", t):
        return False
    items = [ln for ln in t.splitlines() if re.match(r"\s*(?:[-*•]|\d+[.、)])\s+", ln)]
    return len(items) < 3 and t.count("|") < 4


LEAD_MAX = 90              # 办事的长回答：开头录成语音条的那一两句最多这么多字
_PATH = re.compile(r"`?(?:[A-Za-z]:[\\/])?(?:[\w.\-\u4e00-\u9fff]+[\\/])+([\w.\-\u4e00-\u9fff]+)`?")


def _sayable_sentence(s: str) -> bool:
    s = s.strip()
    return bool(s) and not re.search(r"```|https?://|www\.|\||^\s*(#|[-*•]|\d+[.、)])", s) and not s.endswith(("：", ":"))


def spoken_lead(text: str) -> str:
    """办事交代结果的长回答（2026-12-01，他说“让她做工作好像不怎么用语音”）：真人也是先发一条语音说结论
    （“弄好了，三个方向写在 方案.md 里，我最推荐第一个”），细节打字。取第一段开头那一两句能念出来的话
    （路径只留文件名，去掉加粗），最多 LEAD_MAX 字；找不到合适的（开头就是清单、代码、表格）返回空，照常只打字。"""
    t = (text or "").strip()
    if not t:
        return ""
    first = t.splitlines()[0].strip()                 # 只看第一行：下面多半是清单、细节
    if re.fullmatch(r"(\*\*|__).+(\*\*|__)[：:]?", first):
        return ""                                      # 第一行就是加粗的小标题
    first = _PATH.sub(lambda m: m.group(1), first)
    first = re.sub(r"(\*\*|__|`)", "", first)
    out = ""
    for sent in re.findall(r"[^。！？!?\n]+[。！？!?…]*", first):
        if not _sayable_sentence(sent):
            break
        if len(out) + len(sent.strip()) > LEAD_MAX:
            break
        out += sent.strip()
    return out if len(re.sub(r"\W", "", out)) >= 4 else ""


def prompt(voice: bool, stickers: bool, images: bool = True, voice_mode: str = "sometimes") -> str:
    """系统提示里的一段：她能发语音条、表情包（用得了才说）。voice_mode：他想听她声音的多少（voice.CHAT_VOICES）。"""
    out = []
    if voice and voice_mode == "always":
        out.append("- 他想一直听你的声音：你的每句回答都会用你的声音发成语音条（他也能点开看文字），不用写【语音】。"
                   "所以像说话一样写：口语、几句话、不用 Markdown 标题和加粗。要给他代码、网址、长清单、一大段资料时照常写，"
                   "那种会把第一段录成语音条、其余打字——所以第一段先用一两句口语说结论（不写路径、代码）。")
    elif voice and voice_mode == "often":
        out.append("- 他喜欢听你的声音：闲聊、关心他、撒娇、开玩笑、道早安晚安时，多半发语音条——在回答最前面单独写一行【语音】，"
                   "这条就会用你的声音发出去（他能点开听，也能看文字）。语音就像真人发语音：口语、几句话就好，别念清单、网址、代码。"
                   "办正事、给资料、写长内容时打字，但第一段先用一两句口语说结论（比如“弄好了，三个方向写在 方案.md 里，我最推荐第一个”），"
                   "这一段会录成语音条，细节写在后面。")
    elif voice:
        out.append("- 想用说的时候（哄他、撒娇、道晚安、开玩笑，语气比字要紧时），可以发语音条：在回答最前面单独写一行【语音】，"
                   "这条就会用你的声音发出去（他能点开听，也能看文字）。语音就像真人发语音：口语、几句话就好，别念清单、网址、代码。"
                   "大多数时候还是打字。")
    if stickers:
        out.append("- 你会发表情包（收藏在背景里“你收藏的表情包”）：想发的时候在回答最后单独写一行【表情包：想表达的意思】，"
                   "比如【表情包：无语】【表情包：抱抱】，会挑一个最像的发出去。可以只发一个表情包、不说话（那一行就是全部回答）。"
                   "像真人那样偶尔发，别每句都发；办正事的时候不发。")
    if images:
        out.append("- 想给他看一张图（工具截的图、他之前发的图、工作目录里的图片文件），单独写一行【图片：文件名或路径】，图会直接显示在聊天里。")
    if not out:
        return ""
    return "## 不只打字\n" + "\n".join(out)


def new_voice_name() -> str:
    import secrets
    return time.strftime("voice-%Y%m%d-%H%M%S-") + secrets.token_hex(3) + ".wav"


def prune_voices(media: Path, keep: int = VOICE_KEEP) -> None:
    try:
        files = sorted((p for p in Path(media).iterdir() if VOICE_NAME.match(p.name)), key=lambda p: p.name)
    except OSError:
        return
    for p in files[:-keep] if len(files) > keep else []:
        p.unlink(missing_ok=True)


def wav_seconds(raw: bytes) -> float:
    try:
        import io
        import wave
        with wave.open(io.BytesIO(raw)) as w:
            return round(w.getnframes() / float(w.getframerate() or 1), 1)
    except Exception:  # noqa: BLE001
        return 0.0

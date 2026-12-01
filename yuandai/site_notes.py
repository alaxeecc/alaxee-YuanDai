"""站点经验（2026-12-03，“她操作网页的本事”的一部分，见 page_digest.py）。

人去过一个网站，下次就知道发布按钮在哪、哪个网址直接是后台、哪一步要先登录。她以前每次都从首页摸起：
12-01 她在什么值得买转了几十步，才看到“等级不足（限 2 级以上）不能爆料”——下次再去还会再摸一遍。

- 程序自己记（不花模型的钱）：每个网站去过哪些页面（路径 + 标题 + 去过几次），最多 MAX_PAGES 个，旧的挤掉。
- 她自己记：site_note(site, note)，一句话 NOTE_CHARS 字以内（怎么登录、按钮在哪、要什么条件、哪一步会卡）。
  每个网站最多 MAX_NOTES 条，多了挤掉最旧的；写错了用 replace 换掉或删掉。账号、密码、验证码不许记。
- 下次她打开这个网站（半小时内只给一次），浏览器结果后面附上：她记的经验 + 常去的页面（直接用网址打开，少点几下）。
"""
from __future__ import annotations

import json
import re
import threading
import time
from pathlib import Path
from urllib.parse import urlsplit

MAX_SITES = 200
MAX_PAGES = 25
SHOW_PAGES = 10
MAX_NOTES = 8
NOTE_CHARS = 150
_SECRET = re.compile(r"(密码|口令|password|passwd|验证码|token|api[_ -]?key)\s*[:：=是为]?\s*\S{4,}", re.I)


def site_of(url: str) -> str:
    """网址 → 网站（域名，去掉 www.）。不是 http(s) 的（about:blank、file://）返回空。"""
    try:
        parts = urlsplit(str(url or "").strip())
    except ValueError:
        return ""
    if parts.scheme not in ("http", "https") or not parts.hostname:
        return ""
    host = parts.hostname.lower()
    return host[4:] if host.startswith("www.") else host


def _base(url: str) -> str:
    parts = urlsplit(url)
    return f"{parts.scheme}://{parts.netloc}"


def _path(url: str) -> str:
    try:
        p = urlsplit(url).path or "/"
    except ValueError:
        return "/"
    return p[:100]


class SiteNotes:
    def __init__(self, path: Path, clock=time.time):
        self.path = Path(path)
        self.clock = clock
        self._lock = threading.Lock()

    def _read(self) -> dict:
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
            return data if isinstance(data, dict) else {}
        except (OSError, ValueError):
            return {}

    def _write(self, data: dict) -> None:
        if len(data) > MAX_SITES:              # 网站太多：最久没去的先扔
            keep = sorted(data, key=lambda k: data[k].get("t", 0), reverse=True)[:MAX_SITES]
            data = {k: data[k] for k in keep}
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
        tmp.replace(self.path)

    def seen(self, url: str, title: str = "") -> str:
        """浏览器到了这一页：记下（程序自己记的“去过的页面”）。返回网站名（认不出返回空）。"""
        site = site_of(url)
        if not site:
            return ""
        now = round(self.clock(), 1)
        path = _path(url)
        with self._lock:
            data = self._read()
            s = data.setdefault(site, {"notes": [], "pages": {}})
            s["t"] = now
            s["base"] = _base(url)
            pages = s.setdefault("pages", {})
            p = pages.setdefault(path, {"title": "", "n": 0})
            p["n"] = int(p.get("n", 0)) + 1
            p["t"] = now
            if title:
                p["title"] = str(title)[:60]
            if len(pages) > MAX_PAGES:
                for k in sorted(pages, key=lambda k: pages[k].get("t", 0))[: len(pages) - MAX_PAGES]:
                    pages.pop(k, None)
            self._write(data)
        return site

    def note(self, site: str, note: str, replace: str = "") -> str:
        """她记一条这个网站的经验。replace：要换掉的旧经验里的几个字（note 空 = 删掉那条）。"""
        name = site_of(site) or site_of("https://" + str(site or "").strip().strip("/"))
        if not name:
            return "错误：site 写网站的网址或域名（比如 58pic.com）"
        note = re.sub(r"\s+", " ", str(note or "")).strip()
        replace = str(replace or "").strip()
        if not note and not replace:
            return "错误：note 写一句经验（怎么登录、按钮在哪、要什么条件、哪一步会卡）"
        if len(note) > NOTE_CHARS:
            return f"错误：经验写短一点，{NOTE_CHARS} 字以内（现在 {len(note)} 字）"
        if _SECRET.search(note):
            return "错误：账号、密码、验证码不要记进经验（登录状态浏览器自己会留着）"
        with self._lock:
            data = self._read()
            s = data.setdefault(name, {"notes": [], "pages": {}})
            notes = s.setdefault("notes", [])
            if replace:
                hit = [n for n in notes if replace in n["text"]]
                if not hit:
                    return f"错误：{name} 的经验里没有包含“{replace}”的，现有的：" + ("；".join(n["text"] for n in notes) or "（没有）")
                notes.remove(hit[0])
            if note and any(n["text"] == note for n in notes):
                return f"{name} 已经记着这一条了。"
            if note:
                notes.append({"t": round(self.clock(), 1), "text": note})
            s["notes"] = notes[-MAX_NOTES:]
            s["t"] = round(self.clock(), 1)
            self._write(data)
        if not note:
            return f"删掉了 {name} 的那条经验。"
        return f"记下了 {name} 的经验，下次打开这个网站会先给你看。"

    def brief(self, site: str, skip_url: str = "") -> str:
        """给她看的站点经验：她记的 + 常去的页面。什么都没有（或只去过这一页）返回空。"""
        s = self._read().get(site) or {}
        notes = s.get("notes") or []
        here = _path(skip_url) if skip_url else ""
        pages = sorted(((k, v) for k, v in (s.get("pages") or {}).items() if k != here),
                       key=lambda kv: (-int(kv[1].get("n", 0)), -float(kv[1].get("t", 0))))[:SHOW_PAGES]
        if not notes and not pages:
            return ""
        lines = [f"### 站点经验：{site}（你以前来过）"]
        if notes:
            lines.append("你记下的：")
            lines += [f"- {n['text']}" for n in notes]
        if pages:
            lines.append("去过的页面（要去哪一页直接用网址打开，少点几下）：")
            base = s.get("base") or f"https://{site}"
            lines += [f"- {base}{k}" + (f"  {v['title']}" if v.get("title") else "") for k, v in pages]
        lines.append("这次摸清楚的（怎么登录、按钮在哪、要什么条件、哪一步会卡）用 site_note 记一句，下次用得上；"
                     "记的不对了用 replace 换掉。")
        return "\n".join(lines)

"""她操作网页的本事（2026-12-03，主人选的开发方向：“她操作网页的本事”）。

云端记录（11-18 到 12-02）里她用浏览器的样子：打开一页（browser_navigate），Playwright 只回一个快照文件名，
页面上有什么她看不到，于是要么再调一次 browser_snapshot（真实网站整页 2 万字，全塞进上下文，后面每一步都背着），
要么截图再 look_at_image 问看图模型“右上角是登录按钮还是昵称”（一次 10–15 秒、还另花看图的钱）。
14 天里截图 91 次、看图 92 次、整页快照 102 次。PLAN 里写的第一块毛病就是这个：“网页操作太贵、太绕”。

这里做三件事，全是程序做、不花模型的钱：
- **页面要点**（digest）：Playwright 每次动作后存下的快照文件，程序读出来摘成一小段（2500 字以内）附在结果后面：
  弹窗和提示、标题、输入框、按钮、链接（都带 ref，直接能点）、页面上要留意的字（登录、失败、余额、等级……）。
  她不用另外快照，也不用截图看。和上一步一样的页面只说一句“没变”。
- **大快照收短**：她自己调 browser_snapshot 拿到的整页快照超过 BIG_SNAPSHOT 字，全文存成文件，结果里只放要点，
  告诉她用 browser_find 找字、用 browser_snapshot(target=ref) 看某一块。
- **站点经验**（site_notes.py）：同一个网站去过哪些页面（网址 + 标题）程序自己记；怎么登录、按钮在哪、哪一步会卡，
  她用 site_note 记一句。下次打开这个网站，结果里先给她看，少绕路。

截图照样能用：要看图片、验证码、版面时才用（工具说明里写了）。
"""
from __future__ import annotations

import hashlib
import re
import time
from pathlib import Path

DIGEST_CHARS = 2500        # 动作后附的页面要点最多多少字
SNAPSHOT_DIGEST_CHARS = 4000   # 收短大快照时给的要点
BIG_SNAPSHOT = 8000        # 她自己调 browser_snapshot 拿到的快照超过这么多字：全文存文件，只给要点
MAX_HEADINGS = 8
MAX_INPUTS = 20
MAX_BUTTONS = 30
MAX_LINKS = 40
MAX_NOTICES = 8
TEXT_CHARS = 80
SITE_EVERY = 30 * 60       # 同一个网站的站点经验多久给一次

INPUT_ROLES = {"textbox", "searchbox", "combobox", "checkbox", "radio", "spinbutton", "slider", "switch", "listbox"}
DIALOG_ROLES = {"dialog", "alertdialog", "alert"}
FOOT_ROLES = {"contentinfo"}      # 页脚：里面的链接（友情链接、标签）排最后
TEXT_ROLES = {"text", "paragraph", "generic", "status", "strong", "cell", "listitem", "emphasis", "note"}
# 页面上值得她留意的字：登录状态、出错、成功、条件不够……
NOTICE = re.compile(r"登录|注册|验证|失败|错误|成功|余额|等级|权限|不足|审核|实名|已提交|未通过|请先|无法|异常|过期|"
                    r"限制|封禁|sign ?in|log ?in|sign ?up|error|fail|success|verify|denied|expired|limit|balance", re.I)

_LINE = re.compile(r'^(?P<ind>\s*)- (?P<role>[A-Za-z/][\w/-]*)(?: "(?P<name>(?:[^"\\]|\\.)*)")?'
                   r'(?P<attrs>(?: \[[^\]]*\])*)(?::\s*(?P<val>.*))?$')
_REF = re.compile(r"\[ref=([^\]]+)\]")
SNAP_LINK = re.compile(r"\[Snapshot\]\(([^)]+\.ya?ml)\)")
_YAML_BLOCK = re.compile(r"### Snapshot\n```yaml\n(.*?)\n```", re.S)
_PAGE_URL = re.compile(r"^- Page URL: (\S+)", re.M)
_PAGE_TITLE = re.compile(r"^- Page Title: (.*)$", re.M)


def _clip(s: str, n: int = TEXT_CHARS) -> str:
    s = re.sub(r"\s+", " ", str(s or "")).strip().strip('"')
    return s if len(s) <= n else s[: n - 1] + "…"


def _unq(s: str) -> str:
    return (s or "").replace('\\"', '"')


def parse(yaml_text: str) -> list[dict]:
    """Playwright 的无障碍快照（一行一个元素，缩进表示层级）→ [{role, name, ref, attrs, val, depth, url, inside}]。
    inside：在哪个弹窗里（DIALOG_ROLES 的序号，-1 = 不在）。认不出的行跳过。"""
    nodes: list[dict] = []
    stack: list[tuple[int, int]] = []          # (缩进, 节点序号)
    for line in (yaml_text or "").splitlines():
        m = _LINE.match(line)
        if not m:
            continue
        ind = len(m.group("ind"))
        while stack and stack[-1][0] >= ind:
            stack.pop()
        role, val = m.group("role"), (m.group("val") or "").strip()
        pidx = stack[-1][1] if stack else -1
        parent = nodes[pidx] if stack else None
        if role == "/url":
            if parent is not None and parent["role"] == "link":
                parent["url"] = val
            continue
        if role.startswith("/"):
            continue
        if role == "option" and "[selected" in (m.group("attrs") or "") and parent is not None \
                and parent["role"] in ("combobox", "listbox") and not parent["val"]:
            parent["val"] = _unq(m.group("name") or "")     # 下拉框现在选的是哪个
        attrs = m.group("attrs") or ""
        ref = _REF.search(attrs)
        inside, foot = -1, role in FOOT_ROLES
        if parent is not None:
            inside = pidx if parent["role"] in DIALOG_ROLES else parent["inside"]
            foot = foot or parent["foot"]
        node = {"role": role, "name": _unq(m.group("name") or ""), "ref": ref.group(1) if ref else "",
                "attrs": attrs, "val": _unq(val), "depth": ind, "url": "", "inside": inside, "foot": foot}
        nodes.append(node)
        stack.append((ind, len(nodes) - 1))
    return nodes


def _el(n: dict) -> str:
    """一个元素写成一小段：角色 “名字” [ref]（值）。"""
    bits = [n["role"]]
    if n["name"]:
        bits.append(f'"{_clip(n["name"], 60)}"')
    flags = [a for a in ("checked", "disabled", "expanded", "selected", "active") if f"[{a}" in n["attrs"]]
    if flags:
        bits.append("[" + ",".join(flags) + "]")
    if n["ref"]:
        bits.append(f"[ref={n['ref']}]")
    s = " ".join(bits)
    if n["val"] and n["role"] in INPUT_ROLES:
        s += f"：{_clip(n['val'], 40)}"
    return s


def digest(yaml_text: str, budget: int = DIGEST_CHARS) -> str:
    """快照 → 页面要点（按重要的先：弹窗、标题、输入框、要留意的字、按钮、链接），总长不超过 budget。"""
    nodes = parse(yaml_text)
    if not nodes:
        return ""
    sections: list[tuple[str, list[str], int]] = []     # (标题, 行, 没列出的个数)

    dialogs = [i for i, n in enumerate(nodes) if n["role"] in DIALOG_ROLES]
    if dialogs:
        lines = []
        for d in dialogs[:3]:
            dn = nodes[d]
            inner = [n for n in nodes if n["inside"] == d]
            words = " ".join(_clip(n["name"] or n["val"], 60) for n in inner
                             if n["role"] in TEXT_ROLES | {"heading"} and (n["name"] or n["val"]))
            acts = "、".join(_el(n) for n in inner if n["role"] in {"button", "link"} | INPUT_ROLES and n["ref"])[:400]
            lines.append(f"- {_el(dn)}：{_clip(words, 200)}" + (f"；能点：{acts}" if acts else ""))
        sections.append(("弹窗 / 提示（先处理它）", lines, max(0, len(dialogs) - 3)))

    heads = [n for n in nodes if n["role"] == "heading" and n["name"]
             and re.search(r"level=([1-3])\]", n["attrs"] or "") is not None]
    if heads:
        sections.append(("标题", [f"- {_clip(n['name'], 60)}" for n in heads[:MAX_HEADINGS]],
                         max(0, len(heads) - MAX_HEADINGS)))

    inputs = [n for n in nodes if n["role"] in INPUT_ROLES and n["ref"]]
    if inputs:
        sections.append(("输入框 / 选项", [f"- {_el(n)}" for n in inputs[:MAX_INPUTS]], max(0, len(inputs) - MAX_INPUTS)))

    seen_text: set[str] = set()
    notices = []
    for n in nodes:
        t = _clip(n["val"] if n["role"] in TEXT_ROLES else "", TEXT_CHARS) or \
            (_clip(n["name"], TEXT_CHARS) if n["role"] in TEXT_ROLES else "")
        if t and NOTICE.search(t) and t not in seen_text:
            seen_text.add(t)
            notices.append(f"- {t}")
    if notices:
        sections.append(("页面上要留意的字", notices[:MAX_NOTICES], max(0, len(notices) - MAX_NOTICES)))

    def grouped(role: str, limit: int) -> tuple[list[str], int]:
        order: list[str] = []
        by: dict[str, list[dict]] = {}
        for n in sorted(nodes, key=lambda n: n["foot"]):       # 页脚里的放最后（sorted 不打乱其余的先后）
            if n["role"] != role or not n["ref"]:
                continue
            key = _clip(n["name"], 60) or "（没有名字）"
            if key not in by:
                order.append(key)
                by[key] = []
            by[key].append(n)
        out = []
        for key in order[:limit]:
            first = by[key][0]
            s = f'- "{key}" [ref={first["ref"]}]'
            if role == "link" and first["url"]:
                s += f" → {_clip(first['url'], 80)}"
            if len(by[key]) > 1:
                s += f"（同名 {len(by[key])} 个，这是第一个）"
            out.append(s)
        return out, max(0, len(order) - limit)

    buttons, more_b = grouped("button", MAX_BUTTONS)
    if buttons:
        sections.append(("按钮", buttons, more_b))
    links, more_l = grouped("link", MAX_LINKS)
    if links:
        sections.append(("链接", links, more_l))

    out: list[str] = []
    used = 0
    skipped = 0
    for title, lines, more in sections:
        head = f"{title}："
        if used + len(head) + 1 > budget:
            skipped += len(lines) + more
            continue
        block = [head]
        used += len(head) + 1
        for i, ln in enumerate(lines):
            if used + len(ln) + 1 > budget:
                more += len(lines) - i
                break
            block.append(ln)
            used += len(ln) + 1
        if more:
            block.append(f"- ……还有 {more} 个没列")
            used += 14
        out.append("\n".join(block))
    if skipped:
        out.append(f"（还有 {skipped} 项没列出，字数到上限了）")
    return "\n".join(out)


def counts(yaml_text: str) -> str:
    nodes = parse(yaml_text)
    links = sum(1 for n in nodes if n["role"] == "link")
    buttons = sum(1 for n in nodes if n["role"] == "button")
    inputs = sum(1 for n in nodes if n["role"] in INPUT_ROLES)
    return f"整页 {len(nodes)} 个元素（链接 {links}、按钮 {buttons}、输入框 {inputs}）"


HOW_MORE = ("要找某段文字用 browser_find(text=…)；要看某一块的全部内容用 browser_snapshot(target=那块的 ref)；"
            "截图 + look_at_image 又慢又另花钱，只在要看图片、验证码、版面时用。")


class PageHelper:
    """接在 Playwright 浏览器服务后面：每个结果附页面要点、收短大快照、记网站去过的页面、给站点经验。"""

    def __init__(self, sites=None, clock=time.time):
        self.sites = sites                 # site_notes.SiteNotes；None = 不记
        self.clock = clock
        self._last: str = ""               # 上一次给的页面要点（同一页没变就不重复给）
        self._shown: dict[str, float] = {}  # 网站 → 上次给她看站点经验的时间

    def after(self, tool: str, text: str, cwd: Path | None, arguments: dict | None = None) -> str:
        if not text or text.startswith("错误"):
            return text
        try:
            text = self._shrink_snapshot(tool, text, cwd)
            text = self._attach_digest(text)
            text = self._site(text)
        except Exception:  # noqa: BLE001 — 摘要只是帮忙，出错就给原样的结果
            pass
        return text

    def _attach_digest(self, text: str) -> str:
        m = SNAP_LINK.search(text)
        if not m:
            return text
        f = Path(m.group(1))
        if not f.is_file():
            return text
        yaml_text = f.read_text(encoding="utf-8", errors="replace")
        d = digest(yaml_text)
        if not d:
            return text
        pm = _PAGE_URL.search(text)
        url = pm.group(1) if pm else ""
        key = hashlib.sha1((url + "\n" + d).encode("utf-8")).hexdigest()
        if key == self._last:
            return text + "\n### 页面要点\n和上一步一样，页面没变（要点见上一步）。"
        self._last = key
        return (text + "\n### 页面要点（程序从上面的快照文件摘的，ref 可以直接用来点、填）\n" + d
                + f"\n（{counts(yaml_text)}。{HOW_MORE}）")

    def _shrink_snapshot(self, tool: str, text: str, cwd: Path | None) -> str:
        if not tool.endswith("browser_snapshot"):
            return text
        m = _YAML_BLOCK.search(text)
        if not m or len(m.group(1)) <= BIG_SNAPSHOT:
            if m:
                self._last = ""            # 她看过整页了：下一步的要点照常给
            return text
        yaml_text = m.group(1)
        where = ""
        if cwd is not None:
            folder = Path(cwd) / ".playwright-mcp"
            folder.mkdir(parents=True, exist_ok=True)
            f = folder / f"full-{time.strftime('%Y%m%d-%H%M%S', time.localtime(self.clock()))}.yml"
            f.write_text(yaml_text, encoding="utf-8")
            where = f"全文存在 {f}（要细看可以 read_file 分段读）。"
        self._last = ""
        short = (f"### 页面要点（整页快照 {len(yaml_text)} 字太长，程序摘了要点；{where}）\n"
                 + digest(yaml_text, SNAPSHOT_DIGEST_CHARS) + f"\n（{counts(yaml_text)}。{HOW_MORE}）")
        return text[: m.start()] + short + text[m.end():]

    def _site(self, text: str) -> str:
        if self.sites is None:
            return text
        m = _PAGE_URL.search(text)
        if not m:
            return text
        url = m.group(1)
        t = _PAGE_TITLE.search(text)
        site = self.sites.seen(url, t.group(1).strip() if t else "")
        if not site:
            return text
        now = self.clock()
        if site in self._shown and now - self._shown[site] < SITE_EVERY:
            return text
        brief = self.sites.brief(site, skip_url=url)
        if not brief:
            return text
        self._shown[site] = now
        return text + "\n" + brief

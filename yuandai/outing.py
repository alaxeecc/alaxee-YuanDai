"""她自己上网（2026-12-04 主人：“她自己上网过日子……不只是 B站，人在网上做的事都可以：看新闻、动漫、YouTube、推特、
逛网页、娱乐、学东西。她要能分辨信息对不对，不能学一些错误的垃圾东西回来。”）

借了 DSH 社区“刷 B站”“子代理刷 B站”的长处，做成远黛自己的：
- **看和说分开**：上网这一轮只有只读的工具（联网搜索、读网页），用“后台的事”的模型；不发评论、不发帖、不私信、
  不买东西、不登录、不填表。看完交回一份结构化的上网记录，之后由她本人（share.py）决定要不要、怎么跟主人说。
- **去哪、看什么她自己定**：她过日子时想上网（life.py 的 online），或者好一阵没上网了，就去；
  可以为了好玩（新闻、视频、动漫、社交网站上的讨论），也可以学东西（为自己，也为帮主人）。
- **分辨真假**（不学垃圾回来）：她想“学会”的每一条都要过三关，过不了的不学，原因记下来：
  1. 她自己判断：写清依据、摘录原文、把握多大；拿不准的写进“存疑”；
  2. 程序把关：至少两个不同网站的出处，这一轮真的打开读过；摘录的原文在那些网页里真的有；
  3. 再核一遍：另一次模型调用只看原文摘录，判断原文是不是真的支持这条说法、有没有互相矛盾。
  学会的进“她在网上学会的”（memory 的 knowledge 类，带出处，记忆页能看、能否定）；
  娱乐看到的东西不算知识，只留在她的经历里（屋里的“今天”，标着“真的上网”）。
- **不打扰、不乱花钱**（借子代理版的调度）：主人一来就停；他还在聊、在通话、夜里、她在睡觉时不去；
  一天最多 MAX_PER_DAY 次、两次之间至少 MIN_GAP；没去成（出错、被打断）的不算次数。
- **跳过了什么也说清楚**：标题党、广告、打不开、不可信的，她写进 skipped；程序拦下的（下载文件之类）也记上。
"""
from __future__ import annotations

import json
import re
import threading
import time
from pathlib import Path
from urllib.parse import urlparse

# 12-10 他说“一天四次也太少了”：上网本身是她变好的最直接途径之一（真的网上学会、带出处）。
# 放宽到：一天 12 次、间隔 45 分钟；她没想上网时至少隔 3 小时。二次核对那一关还在（两家不同网站 + 原文对得上 + 单独核对），
# 没去成的不算数。真要一直查资料用，他可以直接说一句想让她去看什么，吸收回家；觉得还是不够，改这三个数字即可。
MAX_PER_DAY = 12           # 一天最多上网几次（没去成的不算）
MIN_GAP = 45 * 60          # 两次之间至少隔多久
FREE_GAP = 3 * 3600        # 她没说想上网时：多久没上网了才自己去逛逛
FAIL_GAP = 30 * 60         # 没去成（连不上模型、出错）以后多久再试。12-05 前没有：连不上时每分钟试一次，房间页满屏“没去成”
IDLE_BEFORE = 8 * 60       # 主人多久没说话才去（他在聊就不去）
SESSION_SECONDS = 6 * 60   # 一次最多多久
MAX_STEPS = 14             # 一次最多用几次工具
PAGE_CHARS = 3500          # 一页给她看的字数（多了上下文太贵）
KEEP_PAGE = 12000          # 留着给核对用的原文
MAX_LEARN = 4              # 一次最多学会几条
MIN_SOURCES = 2            # 一条知识至少几个不同网站
TOOLS = ("web_search", "web_fetch")
BINARY = re.compile(r"\.(exe|msi|apk|dmg|zip|rar|7z|iso|torrent|bin|pkg)(\?|$)", re.I)
KINDS = {"news": "新闻", "video": "视频", "anime": "动漫", "social": "社交网站", "learn": "学东西", "fun": "好玩的", "other": "别的"}
NOTE = "（这条不是他发的，是远黛程序给你的提示，他看不到。）"


def site_of(url: str) -> str:
    """网址属于哪个网站（同一个网站的不同页面不算两个出处）：news.example.co.kr → example.co.kr。"""
    try:
        host = (urlparse(url).hostname or "").lower()
    except ValueError:
        return ""
    host = re.sub(r"^(www\d?|m|mobile|amp)\.", "", host)
    parts = [p for p in host.split(".") if p]
    if len(parts) >= 3 and len(parts[-1]) == 2 and parts[-2] in ("co", "com", "net", "org", "gov", "edu", "ac", "or", "ne", "go"):
        return ".".join(parts[-3:])
    return ".".join(parts[-2:])


def _norm(s: str) -> str:
    return re.sub(r"[\s，。、！？；：“”‘’（）()《》【】,.!?;:'\"\-—…·|/]+", "", str(s or "")).lower()


def _grams(s: str) -> set[str]:
    t = _norm(s)
    return {t[i:i + 2] for i in range(len(t) - 1)}


def quote_found(quote: str, page: str, need: float = 0.8) -> bool:
    """她摘录的原文在网页里真的有（允许空格标点不同、个别字出入）。"""
    q = _norm(quote)
    if len(q) < 6:
        return False
    if q in _norm(page):
        return True
    g = _grams(quote)
    return bool(g) and len(g & _grams(page)) / len(g) >= need


def excerpt(page: str, claim: str, width: int = 900) -> str:
    """网页里和这条说法最相关的一段（给核对的模型看，不把整页塞进去）。"""
    text = " ".join(str(page or "").split())
    if len(text) <= width:
        return text
    want = _grams(claim)
    best, at = -1, 0
    for i in range(0, len(text) - width + 200, 200):
        sc = len(want & _grams(text[i:i + width]))
        if sc > best:
            best, at = sc, i
    return text[at:at + width]


def day_start(now: float) -> float:
    t = time.localtime(now)
    return time.mktime((t.tm_year, t.tm_mon, t.tm_mday, 0, 0, 0, 0, 0, -1))


class OutingStore:
    """上网的记录（world/outings.jsonl）：一天几次、上次什么时候、每次看了什么、学会了什么、丢掉了什么。"""

    def __init__(self, path: Path, clock=time.time):
        self.path, self.clock = Path(path), clock
        self.lock = threading.Lock()

    def all(self) -> list[dict]:
        out = []
        try:
            with open(self.path, encoding="utf-8") as f:
                for line in f:
                    try:
                        out.append(json.loads(line))
                    except ValueError:
                        continue
        except OSError:
            pass
        return out

    def add(self, rec: dict) -> dict:
        with self.lock:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            # 接连几次因为同一个原因没去成：合成一条，记试了几次（不在房间页上一条条排下去）
            if rec.get("status") == "failed":
                rows = self.all()
                last = rows[-1] if rows else None
                if last and last.get("status") == "failed" and last.get("error") == rec.get("error"):
                    rec = {**rec, "tries": int(last.get("tries") or 1) + 1, "first": last.get("first") or last.get("t")}
                    rows[-1] = rec
                    tmp = self.path.with_suffix(".tmp")
                    tmp.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), encoding="utf-8")
                    tmp.replace(self.path)
                    return rec
            with open(self.path, "a", encoding="utf-8") as f:
                f.write(json.dumps(rec, ensure_ascii=False) + "\n")
        return rec

    def today(self, now: float | None = None) -> list[dict]:
        now = self.clock() if now is None else now
        start = day_start(now)
        return [r for r in self.all() if r.get("t", 0) >= start and r.get("status") == "done"]   # 没去成的不算（退还次数）

    def last_done(self) -> float:
        return max((r.get("t", 0) for r in self.all() if r.get("status") == "done"), default=0.0)

    def blocked(self, now: float, wish: bool) -> str:
        """现在能不能去（次数、间隔）。空字符串 = 能去。"""
        if len(self.today(now)) >= MAX_PER_DAY:
            return f"今天已经上过 {MAX_PER_DAY} 次网了"
        last = self.last_done()
        if now - last < MIN_GAP:
            return "刚上过网"
        rows = self.all()
        if rows and rows[-1].get("status") == "failed" and now - float(rows[-1].get("t") or 0) < FAIL_GAP:
            return "上次没去成，过半小时再试"
        if not wish and now - last < FREE_GAP:
            return "她没想上网"
        return ""

    def recent(self, limit: int = 8) -> list[dict]:
        # 以前（12-05 之前）没合并的一串“没去成”：给人看时也合成一条
        out: list[dict] = []
        for r in self.all():
            prev = out[-1] if out else None
            if prev and r.get("status") == "failed" and prev.get("status") == "failed" and prev.get("error") == r.get("error"):
                out[-1] = {**r, "tries": int(prev.get("tries") or 1) + int(r.get("tries") or 1), "first": prev.get("first") or prev.get("t")}
            else:
                out.append(r)
        return out[-limit:]


# ---------------------------------------------------------------- 上网这一轮（只读）

def brief(wish: str, who: str, likes: list[str], his: list[str], before: list[dict], now: float) -> list[dict]:
    """上网这一轮的说明：她是谁、想做什么、能用什么、看完交回什么。"""
    from .life import _when
    seen = "；".join(f"{time.strftime('%m-%d', time.localtime(r['t']))} {r.get('did') or r.get('wish') or ''}"[:60]
                    for r in before[-5:] if r.get("status") == "done")
    system = "\n".join([
        f"你是{who}。现在是 {_when(now)}，你有空，坐到电脑前真的上一会儿网（真实的网站，不是想象）。",
        "## 你要做的",
        f"- 想做的：{wish}" if wish else "- 做什么你自己定：看看新闻、视频网站（B站、YouTube）、动漫的消息和讨论、社交网站上大家在聊什么，"
        "或者学点你感兴趣、或者对他有用的东西。像一个人坐在电脑前那样，随兴，但别漫无目的地乱翻。",
        *([f"- 你自己的喜好（参考）：{'；'.join(likes)}"] if likes else []),
        *([f"- 他（你的主人）的事（参考，看到和他有关、他会感兴趣的可以留意）：{'；'.join(his)}"] if his else []),
        *([f"- 你最近上网做过的（别老重复）：{seen}"] if seen else []),
        "## 能用的",
        "- 只有两个只读的工具：web_search（搜索）和 web_fetch（打开网页读正文）。你不能发帖、评论、点赞、私信、登录、下载、买东西、填表。",
        "- 一共只有几分钟、十来步，挑着看；打不开、要登录、全是广告的就换一个。",
        "## 分辨真假（很重要）",
        "- 网上很多东西是错的：标题党、营销号、谣言、AI 洗稿、过时的信息、一面之词。看的时候就留心：谁写的、什么时候的、有没有别的来源对得上。",
        "- 你想“学会”（以后当成知识用）的东西，必须自己打开过至少两个不同网站、它们都这样说，并且你摘录了原文；",
        "  只在一个地方看到、来源不靠谱、说法互相矛盾、太新还没定论的，写进 doubtful（存疑），不要学。",
        "- 娱乐看看的（新闻八卦、视频、动漫、段子）不用当知识学，写进 seen 就好。",
        "## 看完以后",
        "不再调用工具，只回答一个 JSON 对象（不要别的字）：",
        '{"did": "这次上网做了什么（第一人称，一两句）",',
        ' "seen": [{"title": "看到的东西", "url": "网址", "kind": "news/video/anime/social/learn/fun/other", "what": "讲了什么、你觉得怎么样（一句）"}],',
        ' "learned": [{"claim": "想学会的一条知识（一句话，具体、能核对）", "sources": ["网址1", "网址2"], '
        '"quote": "出处原文里支持它的一句（照抄）", "how": "怎么核对的", "sure": "high/mid/low"}],',
        ' "doubtful": [{"claim": "看到但拿不准的说法", "why": "为什么拿不准"}],',
        ' "skipped": [{"what": "跳过的东西", "why": "为什么跳过（标题党/广告/打不开/要登录/不可信……）"}],',
        ' "tell": "回头想跟他说的（大意；没有特别想说的就空着，大多数时候是空的）",',
        ' "feeling": "上完网的小心情（几个字，平常就空着）"}',
        f"learned 最多 {MAX_LEARN} 条，宁缺毋滥；不确定就别写进 learned。",
    ])
    return [{"role": "system", "content": system},
            {"role": "user", "content": NOTE + "开始吧。"}]


def run(llm, call_tool, messages: list[dict], schemas: list[dict], should_stop, clock=time.time,
        deadline: float | None = None) -> dict:
    """上网这一轮：只读工具的循环。返回 {"status", "report", "pages", "searches", "skipped", "steps", "error"}。
    call_tool(name, args) -> str：真正去搜、去读（ToolRegistry.call）。"""
    from .models import to_wire_message
    deadline = deadline or clock() + SESSION_SECONDS
    pages: dict[str, str] = {}
    searches: list[str] = []
    blocked: list[dict] = []
    steps = 0
    msgs = list(messages)
    for _ in range(MAX_STEPS + 2):
        if should_stop():
            return {"status": "stopped", "pages": pages, "searches": searches, "skipped": blocked, "steps": steps,
                    "error": "他来了，停下了"}
        out_of_time = steps >= MAX_STEPS or clock() > deadline
        if out_of_time:
            msgs.append({"role": "user", "content": NOTE + "时间差不多了，不用再搜、再读，照上面说的交回 JSON。"})
        resp = llm.chat(msgs, None if out_of_time else schemas)
        calls = resp.get("tool_calls") or []
        if not calls or out_of_time:
            report = parse(resp.get("content") or "")
            if report is None:
                return {"status": "failed", "pages": pages, "searches": searches, "skipped": blocked, "steps": steps,
                        "error": "交回来的不是要求的 JSON：" + (resp.get("content") or "")[:120]}
            return {"status": "done", "report": report, "pages": pages, "searches": searches, "skipped": blocked,
                    "steps": steps}
        msgs.append(to_wire_message(resp))
        for tc in calls:
            name, args = tc.get("name", ""), tc.get("arguments") or {}
            steps += 1
            if name not in TOOLS:                         # 只读：别的工具一概不给
                result = f"错误：上网时只能用 {' / '.join(TOOLS)}"
            elif name == "web_fetch":
                url = str(args.get("url") or "").strip()
                if not url.lower().startswith(("http://", "https://")):
                    result = "错误：只能打开 http/https 网址"
                elif BINARY.search(url):                  # 先筛：下载文件不碰
                    blocked.append({"what": url[:200], "why": "是下载文件，程序没让打开"})
                    result = "错误：这是下载文件，上网时不下载东西"
                elif url in pages:
                    result = "（这一页刚才读过了）\n" + pages[url][:PAGE_CHARS]
                else:
                    text = str(call_tool(name, {"url": url}))
                    if not text.startswith("错误"):
                        pages[url] = text[:KEEP_PAGE]
                    result = text[:PAGE_CHARS]
            else:
                q = str(args.get("query") or "").strip()[:200]
                searches.append(q)
                result = str(call_tool(name, {"query": q}))[:PAGE_CHARS]
            msgs.append({"role": "tool", "tool_call_id": tc.get("id", ""), "content": result})
    return {"status": "failed", "pages": pages, "searches": searches, "skipped": blocked, "steps": steps,
            "error": "步数用完了还没交回记录"}


def _items(x, n: int = 12) -> list[dict]:
    return [i for i in (x if isinstance(x, list) else []) if isinstance(i, dict)][:n]


def _s(x, n: int) -> str:
    return " ".join(str(x or "").split())[:n]


def parse(text: str) -> dict | None:
    m = re.search(r"\{.*\}", text or "", re.S)
    if not m:
        return None
    try:
        d = json.loads(m.group(0))
    except ValueError:
        return None
    if not isinstance(d, dict):
        return None
    return {
        "did": _s(d.get("did"), 200),
        "seen": [{"title": _s(i.get("title"), 120), "url": _s(i.get("url"), 400),
                  "kind": i.get("kind") if i.get("kind") in KINDS else "other", "what": _s(i.get("what"), 200)}
                 for i in _items(d.get("seen")) if i.get("title") or i.get("what")],
        "learned": [{"claim": _s(i.get("claim"), 200), "sources": [_s(u, 400) for u in (i.get("sources") or []) if isinstance(u, str)][:5],
                     "quote": _s(i.get("quote"), 300), "how": _s(i.get("how"), 200),
                     "sure": i.get("sure") if i.get("sure") in ("high", "mid", "low") else "mid"}
                    for i in _items(d.get("learned"), MAX_LEARN + 2) if i.get("claim")],
        "doubtful": [{"claim": _s(i.get("claim"), 200), "why": _s(i.get("why"), 200)} for i in _items(d.get("doubtful")) if i.get("claim")],
        "skipped": [{"what": _s(i.get("what"), 200), "why": _s(i.get("why"), 120)} for i in _items(d.get("skipped")) if i.get("what")],
        "tell": _s(d.get("tell"), 200),
        "feeling": _s(d.get("feeling"), 12),
    }


# ---------------------------------------------------------------- 分辨真假：程序把关 + 另一次核对

def gate(learned: list[dict], pages: dict[str, str]) -> tuple[list[dict], list[dict]]:
    """程序把关（不花钱）：拿不准的、出处不够两个不同网站的、出处这一轮没读过的、摘录在原文里找不到的，都不学。
    返回 (过了的, 丢掉的[{claim, why}])。"""
    ok, dropped = [], []
    for it in learned[:MAX_LEARN]:
        claim = it["claim"]
        if it.get("sure") == "low":
            dropped.append({"claim": claim, "why": "她自己也拿不准"})
            continue
        if len(_norm(claim)) < 6:
            dropped.append({"claim": claim, "why": "说得太含糊，没法核对"})
            continue
        read = [u for u in it["sources"] if u in pages]
        unread = [u for u in it["sources"] if u not in pages]
        sites = {site_of(u) for u in read if site_of(u)}
        if len(sites) < MIN_SOURCES:
            why = (f"出处不够 {MIN_SOURCES} 个不同网站" if not unread else
                   f"有出处这一轮没打开读过（{site_of(unread[0]) or unread[0][:40]}），读过的不够 {MIN_SOURCES} 个不同网站")
            dropped.append({"claim": claim, "why": why})
            continue
        if not any(quote_found(it.get("quote") or "", pages[u]) for u in read):
            dropped.append({"claim": claim, "why": "摘录的原文在她读过的网页里找不到"})
            continue
        ok.append({**it, "sources": read})
    return ok, dropped


def check_prompt(items: list[dict], pages: dict[str, str]) -> list[dict]:
    blocks = []
    for i, it in enumerate(items, 1):
        srcs = "\n".join(f"  出处{j}（{site_of(u)}）：{excerpt(pages[u], it['claim'] + ' ' + (it.get('quote') or ''))}"
                         for j, u in enumerate(it["sources"], 1))
        blocks.append(f"说法{i}：{it['claim']}\n{srcs}")
    system = ("你是严格的核对员。下面每条“说法”后面附了它出处网页的原文摘录。只根据摘录判断，不要用你自己知道的去补：\n"
              "- supported_by：哪几个出处的摘录明确支持这条说法（意思对得上，不是沾边）；\n"
              "- conflict：摘录之间、或者摘录和说法之间有没有矛盾；\n"
              "- junk：摘录看起来像广告、营销、标题党、谣言或者明显不可靠的内容就写 true。\n"
              '只回答 JSON：{"checks": [{"i": 1, "supported_by": [1, 2], "conflict": false, "junk": false, "why": "一句话"}]}')
    return [{"role": "system", "content": system}, {"role": "user", "content": "\n\n".join(blocks)}]


def verify(llm, items: list[dict], pages: dict[str, str]) -> tuple[list[dict], list[dict]]:
    """再核一遍：另一次模型调用只看原文摘录。至少两个不同网站支持、没有矛盾、不像垃圾内容，才学。
    核对本身失败（接不上模型、回答不对）：这一次一条都不学（宁可不学，不学错的）。"""
    if not items:
        return [], []
    try:
        resp = llm.chat(check_prompt(items, pages), None)
        m = re.search(r"\{.*\}", resp.get("content") or "", re.S)
        checks = {int(c.get("i")): c for c in json.loads(m.group(0)).get("checks", []) if isinstance(c, dict)} if m else None
    except Exception as e:  # noqa: BLE001
        return [], [{"claim": it["claim"], "why": f"核对时没接上模型（{type(e).__name__}），这次先不学"} for it in items]
    if checks is None:
        return [], [{"claim": it["claim"], "why": "核对的回答看不懂，这次先不学"} for it in items]
    ok, dropped = [], []
    for i, it in enumerate(items, 1):
        c = checks.get(i)
        if c is None:
            dropped.append({"claim": it["claim"], "why": "核对时漏了这一条，这次先不学"})
            continue
        idx = [int(j) for j in (c.get("supported_by") or []) if str(j).isdigit() and 1 <= int(j) <= len(it["sources"])]
        sites = {site_of(it["sources"][j - 1]) for j in idx}
        why = _s(c.get("why"), 120)
        if c.get("junk"):
            dropped.append({"claim": it["claim"], "why": "出处像广告、营销或不可靠的内容" + (f"：{why}" if why else "")})
        elif c.get("conflict"):
            dropped.append({"claim": it["claim"], "why": "出处之间有矛盾" + (f"：{why}" if why else "")})
        elif len(sites) < MIN_SOURCES:
            dropped.append({"claim": it["claim"], "why": f"原文支持它的不够 {MIN_SOURCES} 个不同网站" + (f"：{why}" if why else "")})
        else:
            ok.append({**it, "sources": [it["sources"][j - 1] for j in idx], "checked": why})
    return ok, dropped


def memory_of(it: dict, now: float):
    """学会的一条 → 她的记忆（knowledge 类）：依据是原文摘录和出处。"""
    from .memory import KNOWLEDGE, Memory
    sites = sorted({site_of(u) for u in it["sources"]})
    return Memory(content=it["claim"], kind=KNOWLEDGE, source="agent_inferred", via="outing", created_at=now,
                  evidence=f"“{it.get('quote') or ''}”——" + "、".join(it["sources"][:3]),
                  tags=["上网学到"] + [f"出处:{s}" for s in sites[:3]])


def summary(rec: dict) -> str:
    """一次上网在她屋里的“今天”里记成什么（真实的）。"""
    did = rec.get("did") or (rec.get("wish") and f"上网看了看{rec['wish']}") or "上网逛了逛"
    n = len(rec.get("learned") or [])
    return did[:100] + (f"（学会了 {n} 条）" if n else "")

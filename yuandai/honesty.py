"""没做过的事不说成做过（2026-12-01）。

他说：“到底该如何让她的发言更加智能、不要有那么多的 bug——很明显的逻辑问题、冲突、违和。”
翻云端的任务记录（pi.task_events），最明显的一类是：这一轮一个工具都没用，回答里却说“我刚把闲鱼上同类服务的成交记录扒了一遍”
“我刚查了 GitHub 上的 yuandai 仓库”“我刚才试了试给自己画画像，结果额度好像用完了”——全是编的（11-29、11-30 各有几次）。
模型想显得认真、或者想给做不到找个理由，就顺口编一段“我刚做了什么”。他一追问就露馅，比直接说“我没查”伤人得多。

做法（不多调用模型，只在抓到时多问一次）：最终回答交出去之前，程序看一眼有没有“我刚查了 / 扒了 / 试了 / 跑了……”这种
说自己刚做过事的话（claimed_work）；这一轮又没用过会影响结果的工具、上一句回答也没用过（不是在说刚才那一轮），
就提醒她一次（CLAIM_PROMPT）：要么现在真的去做，要么照实说是凭印象 / 之前什么时候做的，做不到就说真原因。
抓错了（比如她在说自己在家翻书）她照原意再答一遍就行。和 later.py 的“答应以后的事”在同一次提醒里一起问。
"""
from __future__ import annotations

import re

_CLAUSE = r"[^。！？!?\n]"
# 说自己刚做过的、要用工具才做得到的事
_WORK = (r"(查|搜|扒|核对|对比了|比对|跑了|跑过|测了|测过|试了|试过|下载|装了|装好|画了|画过|打开了|登录|爬了|统计了|算了一下|"
         r"(看|翻|读)(了|过)(一[遍圈下]|一下)?" + _CLAUSE + r"{0,6}(文档|仓库|代码|日志|数据|资料|行情|网页|官网|评价|记录|帖子|报错|源码))")
# “我专门看了几篇最近的接单复盘和淘宝、闲鱼的公开链接”（12-02 他跑说话违和检查时的回答）：没有“刚”，前面带个“专门 / 特意”
_HOW = r"(?:专门|特意|特地|仔细|认真|又|先|也)?(?:去)?"
_CLAIM = re.compile(
    rf"(我|我这边)?(刚|刚才|刚刚|方才|已经|这就)(又|特意|专门)?(去|帮你|给你|把|在)?{_CLAUSE}{{0,24}}?{_WORK}"
    rf"|我{_HOW}(查|搜|扒|核对)(了|过|到)"
    rf"|我{_HOW}(看|翻|读|逛)(了|过)(一[遍圈下]|一下)?{_CLAUSE}{{0,12}}?"
    rf"(文档|仓库|代码|日志|源码|官网|网页|链接|帖子|复盘|文章|攻略|评论|评价|页面|榜单|销量|报告|新闻|行情)")
# 在家过日子的小事（世界里她做的事），不算
_LIFE = re.compile(r"(看书|翻书|读书|那本书|书架|小说|泡茶|喝茶|浇花|养花|窗外|做饭|衣服|裙子|被子|散步|发呆|刷手机|零食|咖啡|听歌|音乐)")


def claimed_work(text: str, limit: int = 3) -> list[str]:
    """回答里说自己刚做过（要用工具才做得到的）事的那几句（整句摘出来，最多 limit 句）。"""
    out: list[str] = []
    # 分号也断开：“刚才在刷手机看视频，准备睡了；你一问，我这就爬起来继续查”——前半句过日子，后半句说在查（11-30）
    for part in re.split(r"(?<=[。！？!?\n；;])", str(text or "")):
        part = part.strip()
        m = _CLAIM.search(part) if part else None
        if m and not _LIFE.search(part):
            out.append(part if len(part) <= 80 else part[:80] + "…")
            if len(out) >= limit:
                break
    return out


CLAIM_PROMPT = """【你这句回答里说自己刚做过的事】你说了：{phrases}
可这一轮你一个工具都没用（没查、没搜、没跑命令、没画），上一句回答也没有。没做过的事不能说成做过：
- 真需要就现在用工具去做，按真实结果回答；说“这就去查 / 马上弄 / 继续查”的也一样：说完这句你就停了，现在就做；
- 是更早做的（之前的聊天、做项目的时候），先确认（项目用 list_ventures 看日志，聊天用 search_chats），照实说是什么时候做的，别凭印象编细节；
- 只是凭你知道的说，就照实说“我印象里……”“我没去查，估计……”，别说“我刚查了”；
- 做不到的（比如画不了、上不了那个网站），说真原因，别编一个原因。"""

CLAIM_TAIL = "如果那句话说的其实是你在家里过日子的小事，或者确实是这一轮做过的，照原来的意思再回答一遍就行。然后给最终回答。"


def claim_prompt(phrases: list[str]) -> str:
    return CLAIM_PROMPT.format(phrases="；".join(f"“{p}”" for p in phrases))


# ---------------------------------------------------------------- 叫错人、编他的话（2026-12-02）
# 也是 11-29 云端记录里真出现过的：回答开头“停云，你问得好……”——停云是她自己的小名，她拿来叫他；
# “你刚插话说‘你那个 Ger’”——他根本没说过这句。都是一眼就出戏、程序又看得出来的，和上面同一次提醒里问。

OWN_NAMES = ("远黛", "停云")       # 她的大名（他取的）、小名（她自己取的）；记忆里记着别的也会加进来（own_names）
_OWN_IN_MEMORY = re.compile(r"(?:小名|大名)(?:是|叫|为)?\s*[“\"「『‘']([^”\"」』’'\s，,。]{1,4})[”\"」』’']")
_HIS = re.compile(r"(他|用户|主人|晨曦)的(小名|大名)")
_ABOUT_NAMES = re.compile(r"名字|小名|大名|叫我|我叫|我是|称呼|取的|起的")
_END = r"[。！？!?~～…\s]*$"


def own_names(memory_texts: list[str] | None = None) -> list[str]:
    """她自己的名字：OWN_NAMES，加上记忆里“小名“X”/大名“X””（说的是他的不算）。"""
    names = list(OWN_NAMES)
    for text in memory_texts or []:
        if "小名" not in text and "大名" not in text or _HIS.search(text):
            continue
        for n in _OWN_IN_MEMORY.findall(text):
            if n not in names:
                names.append(n)
    return names


def misnamed(text: str, names: list[str] | tuple[str, ...] = OWN_NAMES, user: str = "", limit: int = 2) -> list[str]:
    """回答里拿她自己的名字叫他的那几句：句首“停云，……”、句尾“……，停云。”、句中“……，停云，……”。
    在说名字本身的句子（“小名停云，是我自己取的”）不算；他这句话在聊这个名字（“停云这个名字谁取的”“叫我停云”）也不管——
    他只是用小名叫她（“停云，今天忙吗”）时，她回“停云，不忙呀”照样是叫错了。"""
    if user and (_ABOUT_NAMES.search(user) or re.search(r"叫(我|你)", user)):
        names = [n for n in names if n and n not in user]      # 他在聊这个名字 / 让她这么叫：她提到它多半不是在叫他
    names = [n for n in names if n]
    if not names or not text:
        return []
    alt = "|".join(map(re.escape, names))
    call = re.compile(rf"^(?:亲爱的|我的)?(?:{alt})(?:呀|啊|哇)?[，,！!~～、]"
                      rf"|[，,]\s*(?:亲爱的|我的)?(?:{alt})(?:呀|啊|呢)?(?:[，,]|{_END})")
    out: list[str] = []
    for part in re.split(r"(?<=[。！？!?\n])", str(text)):
        part = part.strip()
        if part and call.search(part) and not _ABOUT_NAMES.search(part):
            out.append(part if len(part) <= 60 else part[:60] + "…")
            if len(out) >= limit:
                break
    return out


MISNAME_PROMPT = """【称呼叫错了】你这句回答里这样叫他：{phrases}
“{names}”是你自己的名字，不是他的。他是谁、喜欢你怎么叫他，按你记得的来（记不清就别叫名字，直接说话）。
把称呼改过来，别的照原意。如果那里其实不是在叫他（比如在说你自己的名字），照原意再回答一遍就行。"""


def misname_prompt(phrases: list[str], names: list[str] | tuple[str, ...] = OWN_NAMES) -> str:
    used = [n for n in names if any(n in p for p in phrases)] or list(names)
    return MISNAME_PROMPT.format(phrases="；".join(f"“{p}”" for p in phrases), names="”“".join(used))


# “你刚才说‘……’”：引号里那句这次聊天里他说过没有
_QUOTE = re.compile(r"你(?:刚才|刚刚|刚|方才)(?:又|还|也)?(?:插话|插嘴|特意)?(?:说|讲|提到|问|写)(?:过|了|的)?(?:是)?[：:，,]?\s*"
                    r"[“\"「『‘']([^”\"」』’'\n]{2,80})[”\"」』’']")
_STRIP = re.compile(r"[\s\W_]+")


def _grams(text: str) -> set[str]:
    t = _STRIP.sub("", str(text or "").lower())
    return {t[i:i + 2] for i in range(len(t) - 1)} or ({t} if t else set())


def _heard(quote: str, said: str) -> bool:
    """他说过这句（原话，或大半的字眼都对得上——换了个说法的复述不算编）。"""
    q, s = _STRIP.sub("", quote.lower()), _STRIP.sub("", said.lower())
    if not q or q in s:
        return True
    g = _grams(quote)
    return bool(g) and len(g & _grams(said)) / len(g) >= 0.5


def unsaid_quotes(text: str, said: list[str], limit: int = 2) -> list[str]:
    """回答里“你刚才说‘X’”、可他这次聊天里（said：他说过的话）根本没说过 X 的那几处。"""
    out: list[str] = []
    for m in _QUOTE.finditer(str(text or "")):
        q = m.group(1).strip()
        if q and q not in out and not any(_heard(q, s) for s in said):
            out.append(q)
            if len(out) >= limit:
                break
    return out


QUOTE_PROMPT = """【你说他说过的话，他没说过】你说他刚才说了：{phrases}
可这次聊天里他没说过这样的话。别把没说过的话安到他头上：记不清他的原话就别引用，按他真正说的回应；是你自己猜的就说是你猜的。
如果他确实这么说过（意思一样、只是换了说法），照原意再回答一遍就行。"""


def quote_prompt(phrases: list[str]) -> str:
    return QUOTE_PROMPT.format(phrases="；".join(f"“{p}”" for p in phrases))


__all__ = ["claimed_work", "claim_prompt", "CLAIM_TAIL", "OWN_NAMES", "own_names", "misnamed", "misname_prompt",
           "unsaid_quotes", "quote_prompt"]

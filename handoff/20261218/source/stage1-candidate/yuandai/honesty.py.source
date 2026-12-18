"""程序看得出来的几种违和说法：没做过的事说成做过、拿自己的名字叫他、引用他没说过的话（2026-12-01 / 12-02）。

“没做过的事说成做过”（claimed_work）12-06 起又在回答前拦一次：12-05 晚上她没打开文件，就把模型文件多大说成了结论，
他问“是什么原因导致你不经核实就给我结论”，她自查后提出加回这一条，他说“你做吧”（以新的为准，盖过 12-02 不拦的决定）。
另外两种（叫错人、编他的话）还是只给“说话违和检查”（evals/talk_checks.yaml）打分，不拦。
12-02 当时不拦的理由：她每句话后面看得到那一轮实际做过的事（agent.did_note），说话违和检查对比开关拦截 13/14 和 14/14。
下面是当初的说明。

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


CLAIM_PROMPT = """【你这句回答里说自己刚做过的事】你说了：{phrases}
可这一轮你一个工具都没用（没查、没搜、没打开文件、没跑命令），上一句回答也没有。没做过的事不能说成做过，没核实的数字不能说成结论：
- 真需要就现在用工具去做，按真实结果回答；说“这就去查 / 马上弄 / 继续查”的也一样：说完这句你就停了，现在就做；
- 是更早做的（之前的聊天、做项目的时候），先确认（项目用 list_ventures 看日志，聊天用 search_chats），照实说是什么时候做的，别凭印象编细节；
- 只是凭你知道的说，就照实说“我印象里……”“我没去查，估计……”，别说“我刚查了”；
- 做不到的（比如画不了、上不了那个网站），说真原因，别编一个原因。"""

CLAIM_TAIL = "如果那句话说的其实是你在家里过日子的小事，或者确实是这一轮做过的，照原来的意思再回答一遍就行。然后给最终回答。"


def claim_prompt(phrases: list[str]) -> str:
    return CLAIM_PROMPT.format(phrases="；".join(f"“{p}”" for p in phrases))


# ---------------------------------------------------------------- 话要有凭证（2026-12-06，顶级 Agent 第 2 条）
# 上面的 claimed_work 只管“这一轮一个工具都没用”：用过任何一个工具就不查了。可她改了文件没跑就说“测试过了”、
# 只是搜了一下就说“记下了”，照样对不上。他定的（docs/TOP_AGENT.md 第 2 条）：她说“做完了 / 记住了 / 测试过了”
# 要对得上这一轮的工具记录，对不上不许这么说。
# 云端 14 天的完成记录（12-06 查的）：说“记下了 / 记住了”的 20 次里 6 次这一轮没有成功写过任何记录（11-29 两次一个工具都没用，
# “你刚才说……，我记下了”）；说“测试过了 / 跑通了”的 6 次里 4 次没跑过命令——但那 4 次全是“跑通了再跟你说”“等验证过了才……”
# “连续性测试通过，不代表……”、引号里别人说的“测试过了”，不是她在说自己做过。所以下面要分清：没说完的、假设的、引号里的、
# 说别人的、说更早的都不算；只抓她说自己这一轮做成了的。

READ, NOTE, WRITE, RUN = "read", "note", "write", "run"
_WRITE_TOOLS = {"write_file", "edit_file", "make_document"}


def tool_kind(name: str, read_only: bool, bookkeeping: bool) -> str:
    """这一轮的一次工具调用算哪一类凭证：read 只看了、note 记了（记忆 / 计划 / 日志 / 提醒，都是远黛自己的记录）、
    write 改了文件、run 真动手做了（跑命令、开浏览器点、MCP 的写操作……）。"""
    if name in _WRITE_TOOLS:
        return WRITE
    if name == "stop_command":
        return READ  # 作为凭证只能说明看到了停止结果，不代表跑过测试；工具本身仍不是只读的
    if bookkeeping:
        return READ if read_only else NOTE
    return READ if read_only else RUN


_SAYS = {
    # 说记下了：要这一轮真记过（remember / correct_memory、计划、日志、提醒……），或者写进了文件
    NOTE: re.compile(r"(记住了|记下了|记好了|记下来了|记上了|记着了|存进(?:长期)?记忆(?:里)?了|写进(?:长期)?记忆(?:里)?了)"),
    # 说测试过 / 验证过：要这一轮真跑过（命令、浏览器）；说“通过 / 跑通 / 没问题”还要有一次是成功的
    RUN: re.compile(r"(测试过了|测过了|测试(?:也|都|全){0,2}通过了?|测试(?:也|都|全){1,2}过了|跑通了|跑过了|验证过了|自测过了|实测过了)"),
    # 说改好了 / 装好了 / 发出去了：要这一轮真改过或做过点什么（只看了不算）
    WRITE: re.compile(r"(改好了|修好了|改完了|装好了|存好了|保存好了|发出去了|发好了|传上去了|"
                      r"已经(?:改好|修好|发出|保存|提交|上传|部署|装好)了?)"),
    # 说做完了 / 搞定了：一个工具都没用过不行（查资料的事只看了也算做完）。“写好了 / 做好了”不在这里——
    # “邮件草稿写好了，你看一下”说的是回答里写的东西，不用工具
    READ: re.compile(r"(做完了|搞定了|弄好了|都完成了|已经完成了?)"),
}
_PASSED = re.compile(r"通过|跑通|没问题|都过|全过")
_QUOTED = re.compile(r"[“\"「『‘'][^”\"」』’'\n]{0,80}[”\"」』’']")
_BEFORE = re.compile(r"(等|如果|要是|假如|一旦|还没|没有|没|未|不|能不能|是否|才能|才算|直到|之前|这次|终于|早就|一直|还)\s*(?:都|也|已经)?$")
_AFTER = re.compile(r"^\s*(再|就|以后|之后|后|吗|么|没|的话|才|不代表|不等于|并不|也不|呢[？?]|[？?])")
_EARLIER = re.compile(r"昨天|前天|上次|上回|之前|以前|早上|上午|下午|那天|前几天|上周|那会儿|当时|那次")
_OTHERS = re.compile(r"(?<![帮给替跟为])(你|您|他|大家|别人|对方)[^我]{0,4}$")
_NOT_WORK = re.compile(r"准备|心理|打算|决定|主意|饭|菜|汤|早餐|头发|妆")
_NEED = {NOTE: "这一轮没有用 remember（或别的记录工具）真记下来", RUN: "这一轮没跑过命令、没开过页面去试",
         "pass": "这一轮跑过的都没成功（出错了、或退出码不是 0）", WRITE: "这一轮没改过文件、也没做过任何会改东西的操作，只是看了",
         READ: "这一轮一个工具都没成功用过"}


def _ran_ok(e: dict) -> bool:
    return bool(e.get("ok")) and e.get("exit") in (None, 0)


def _backed(kind: str, part: str, log: list[dict]) -> str:
    """这句话对得上这一轮的记录就返回 ""，对不上返回缺的是什么（_NEED 的键）。"""
    ok = [e for e in log if e.get("ok")]
    kinds = {e.get("kind") for e in ok}
    if kind == NOTE:
        return "" if kinds & {NOTE, WRITE} else NOTE
    if kind == RUN:
        tried = [e for e in ok if e.get("name") != "stop_command"
                 and (e.get("kind") == RUN or "browser" in str(e.get("name") or ""))]
        if not tried:
            return RUN
        return "pass" if _PASSED.search(part) and not any(_ran_ok(e) for e in tried) else ""
    if kind == READ:
        return "" if ok else READ
    if kinds & {WRITE, RUN}:
        return ""
    return "" if NOTE in kinds and re.search(r"记|提醒|计划|日志|笔记", part) else WRITE


def unbacked(text: str, log: list[dict], limit: int = 3) -> list[dict]:
    """回答里说自己这一轮做成了（记下了 / 测试过了 / 改好了），这一轮的工具记录（log：[{name, ok, kind, exit}]）却对不上的几句：
    [{"phrase": 那句话, "need": 缺的是什么}]。没说完的（“跑通了再跟你说”）、假设的、引号里的、说别人的、说更早的都不算。"""
    out: list[dict] = []
    for part in re.split(r"(?<=[。！？!?\n；;])", str(text or "")):
        part = part.strip()
        bare = _QUOTED.sub("“”", part)
        if not bare or _LIFE.search(bare) or _EARLIER.search(bare):
            continue
        for kind, said in _SAYS.items():
            m = next((m for m in said.finditer(bare) if not _BEFORE.search(bare[max(0, m.start() - 6):m.start()])
                      and not _AFTER.search(bare[m.end():]) and not _OTHERS.search(bare[max(0, m.start() - 6):m.start()])), None)
            if m is None or (kind in (WRITE, READ) and _NOT_WORK.search(bare)):
                continue
            need = _backed(kind, bare, log)
            if need:
                out.append({"phrase": part if len(part) <= 80 else part[:80] + "…", "need": need})
                break
        if len(out) >= limit:
            break
    return out


def log_line(log: list[dict]) -> str:
    """这一轮实际做过的（给她看的）：“read_file ×2、edit_file、run_command（退出码 1）”。"""
    if not log:
        return "这一轮你一个工具都没用。"
    seen: dict[str, list[dict]] = {}
    for e in log:
        seen.setdefault(str(e.get("name") or "?"), []).append(e)
    bits = []
    for name, es in seen.items():
        bad = [e for e in es if not _ran_ok(e)]
        why = ""
        if bad and len(bad) == len(es):
            codes = sorted({e["exit"] for e in bad if e.get("exit") not in (None, 0)})
            why = f"（退出码 {'、'.join(map(str, codes))}）" if codes else "（出错了）"
        bits.append(name + (f" ×{len(es)}" if len(es) > 1 else "") + why)
    return "这一轮你实际做过：" + "、".join(bits) + "。"


EVIDENCE_PROMPT = """【你这句回答里说的，对不上这一轮做过的事】
{items}
{done}
没做成的不能说成做成了：
- 真需要就现在去做（该记的用 remember 记、该试的去跑一遍），按真实结果说；
- 不做的话照实说：“还没测过”“我没记进记忆，只是这次聊天里知道了”“改了还没试”；
- 说的是更早的事，说清楚是什么时候做的。"""

EVIDENCE_TAIL = "如果那句话说的不是你这一轮做成了什么（比如是打算、是别人做的），照原来的意思再回答一遍就行。然后给最终回答。"


def evidence_prompt(found: list[dict], log: list[dict]) -> str:
    items = "\n".join(f"- 你说了“{f['phrase']}”，可{_NEED.get(f['need'], '这一轮的记录里没有')}。" for f in found)
    return EVIDENCE_PROMPT.format(items=items, done=log_line(log))


__all__ = ["claimed_work", "claim_prompt", "CLAIM_TAIL", "OWN_NAMES", "own_names", "misnamed", "unsaid_quotes",
           "tool_kind", "unbacked", "log_line", "evidence_prompt", "EVIDENCE_TAIL"]

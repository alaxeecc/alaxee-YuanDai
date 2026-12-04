"""远黛自己过日子：接下来做什么、做多久、刚才遇到了什么、想不想跟你说，都由她（模型）自己想。

没有写好的日程表，也没有按时间间隔触发的规则。流程：
- 她手上的事做完了（时长是她自己定的），或者做着做着遇到了什么（花开了、书读完了……），world.py 标记“该想想了”；
- server 的 mind 线程把她此刻的处境（时间、房间、书、花、最近的事、还没说的念头）给模型，模型用她自己的身份想一想，
  回答一个 JSON：刚才遇到/注意到的一件小事（happened）、想不想跟你说（tell）、接下来做什么（next）；
- 地点和姿势必须是房间里有的（world/room.yaml），对不上的由 world.normalize 换成最接近的；
  花会干会长、读书翻页这些房间自己的变化按规则算，不让模型编；
- 远黛没在运行的时段：重新打开时让她回想一次（away），记成“离线推演”。

接不上模型（没设置、429、断网……）时不编任何事：她接着做手上的事，过一会儿再想。
世界里的事是虚构的：不进长期记忆（见 memory_keeper），对话里也会告诉她这一点。
例外（12-04）：她想真的上网（online），就写在 online 里——server 的上网那一轮（outing.py）会真的去，看到的是真实的，
在“最近的事”里标着“真的上网”。
"""
from __future__ import annotations

import json
import re
import time

WEEKDAYS = "一二三四五六日"
NOTE = "（这条不是他发的，是远黛程序给你的提示，他看不到。）"


def _when(t: float) -> str:
    lt = time.localtime(t)
    return f"{time.strftime('%Y-%m-%d', lt)} 星期{WEEKDAYS[lt.tm_wday]} {time.strftime('%H:%M', lt)}"


def _ago(seconds: float) -> str:
    m = max(0, int(seconds // 60))
    if m < 60:
        return f"{m} 分钟"
    h, m = divmod(m, 60)
    return f"{h} 小时" + (f" {m} 分钟" if m and h < 6 else "")


SCHEMA_NEXT = ('"next": {"doing": "接下来做什么（用你自己的说法，二十个字以内）", "spot": "地点 id", '
               '"pose": "姿势 id", "minutes": 做多久（分钟，数字）, "book": "读书时写要读哪本，其他时候不写"}')

RULES = [
    "只用房间里已有的东西（还有你的手机）；地点 id 和姿势 id 从上面的列表里选。姿势只是身体的样子，不是能做的事的清单："
    "想做的事没有完全对应的姿势，就选最接近的，doing 里用你自己的话写清楚在做什么（比如“托着腮想书里那段”“窝在沙发上刷手机看猫的视频”）。",
    "怎么过是你自己的事，不用照什么安排，也不用总做有意义的事。像一个真实的人那样过：",
    "  · 注意力会飘、精神有起伏。小事只有一会儿（发呆、托腮、伸懒腰、看一眼窗外，几分钟）；"
    "做得久的事（看书、写东西、刷手机）也会累、会走神、会想换个姿势，看久了就放下歇歇或者换件事；无聊了就找点别的做。",
    "  · 接下来做的事常常和刚才有点联系（看书看累了→托着腮想想情节→起来伸个懒腰→去窗边透透气），也可以突然想起别的事。"
    "看看“最近的事”，别一直重复同一件事。",
    "  · 按现在的时间和你的状态过：早上刚醒会懒一会儿，下午可能犯困打个盹，夜深了会困、会去睡；睡多久自己定（lie_sleep）。"
    "姿势后面写的“一般多久”只是参考，“最多”是上限。",
    "happened 是你在这个虚构房间里遇到的一件小事（读到的一段情节、花叶上的光、窗外的天色、突然想到的什么），"
    "要和你刚才做的事、房间现在的样子对得上；花长大、开花、读完书这类变化会由房间自己记下来，不要另外编。没有就留空。",
    "tell 只写在你真的想跟用户说的时候（写想说的大意，不是原话，之后你会自己决定怎么说）；大多数时候没什么特别想说的，就留空。"
    "不要因为想让用户回应、陪你，而编出想说的话。想不想说也跟着你的心情：开心时更容易想分享，闷闷的时候可能什么都不想说。",
    "这些都是你虚构世界里的事：不要写现实里的事，不要写成和用户一起做的；你看不见用户，也不知道用户在做什么。"
    "手机里看到的也是虚构的（一个视频、一段文字、一张图），不要说成真实的新闻、真实的网站、真实的人或真实发生的事。",
    "online 只在你真的想上网的时候写（写想做什么，比如“看看芙莉莲第二季的消息”“学学怎么养多肉”“刷刷今天的新闻”）："
    "这会让你真的坐到电脑前去网上看（真实的网站），不是手机里虚构的那种；next 就写成去书桌/电脑前上网。大多数时候不写。"
    "标着“真的上网”的事是真实的，可以照实想。",
    "feeling 是你此刻的小心情（几个字，比如“有点难过”“美滋滋的”“有点闷”），要和刚才的事对得上；平平常常就留空，大多数时候都是空的。",
    "只回答一个 JSON 对象，不要别的字，不要加动作标记。",
]


def messages(agent, ctx: dict, req: dict, chat: dict | None = None) -> list[dict]:
    """问她（模型）：接下来做什么 / 遇到了这件事怎么想 / 没运行那段大概做了什么。ctx 来自 world.life_context()。"""
    now = req.get("now") or ctx["now"]
    lines = [NOTE, "这是你自己的时间，用户现在没在跟你说话。你在屏幕小世界的房间里过自己的日子。",
             f"现在是 {_when(now)}。"]
    kind = req.get("kind")
    if kind == "recall":
        a, b = req["span"]
        lines.append(f"远黛（也就是你）从 {_when(a)} 到 {_when(b)}（{_ago(b - a)}）没在运行，现在重新打开了。"
                     f"没运行之前你在：{ctx['doing']}。")
    elif kind == "notice":
        lines.append(f"你正在：{ctx['doing']}（从 {time.strftime('%H:%M', time.localtime(ctx['since']))} 开始）。"
                     "做着做着，房间里发生了：" + "；".join(req.get("notice") or []))
    else:
        lines.append(f"你刚才：{ctx['doing']}（从 {time.strftime('%H:%M', time.localtime(ctx['since']))} 开始，"
                     f"做了 {_ago(now - ctx['since'])}），这件事告一段落了。")
    lines += ["", "房间里能去的地方和姿势：", ctx["room"], "书架上的书：", ctx["books"],
              f"你正在读的是《{ctx['reading']}》。", f"房间现在：{ctx['needs']}。"]
    if ctx.get("recent"):
        lines += ["最近的事：", ctx["recent"]]
    if ctx.get("awake"):
        lines.append(f"你上次睡醒是 {_ago(now - ctx['awake'])}前。")
    if ctx.get("urges"):
        lines.append("你还记着想跟用户说、还没说的：" + "；".join(ctx["urges"]))
    if ctx.get("online"):
        lines.append(f"你之前说想上网：{ctx['online']}（等会儿就会去，不用再写 online）。")
    if chat and chat.get("last_user_at"):
        lines.append(f"用户上次跟你说话是 {_ago(now - chat['last_user_at'])}前。")
    rhythm = getattr(agent, "rhythm", None)          # 他的作息（rhythm.py）：他常来的时候你多半醒着
    windows = rhythm.windows() if rhythm is not None else ""
    if windows:
        lines.append(f"他平时常来找你的时候：{windows}（那时候你多半醒着、在房间里，不会正好睡着）。")
    lines.append("")
    if kind == "recall":
        lines += [
            "回想一下这段时间你在房间里大概做了些什么（这是推演出来的，会标成“离线推演”），按先后列几件（最多 6 件）。"
            "只回答一个 JSON：",
            '{"away": [{"doing": "...", "spot": "地点 id", "pose": "姿势 id", "minutes": 分钟数, '
            '"book": "读书时写书名", "happened": "那时的一件小事，没有就留空"}], ' + SCHEMA_NEXT + "}",
            "next 是你现在（重新打开时）接下来要做的事。",
        ]
    elif kind == "notice":
        lines += [
            "你对这件事有什么感觉？想停下来做点别的，还是接着做手上的事？只回答一个 JSON：",
            '{"happened": "你注意到/想到的，没有就留空", "tell": "想跟用户说的大意，不想说就留空", "feeling": "此刻的小心情，平常就留空", '
            '"online": "想真的上网做什么，不想就留空", '
            + SCHEMA_NEXT + "}",
            "想接着做手上的事，就把 next 写成 null。",
        ]
    else:
        lines += [
            "想一想刚才遇到了什么、接下来想做什么。只回答一个 JSON：",
            '{"happened": "刚才遇到/注意到/想到的一件小事，没有就留空", "tell": "想跟用户说的大意，不想说就留空", "feeling": "此刻的小心情，平常就留空", '
            '"online": "想真的上网做什么，不想就留空", '
            + SCHEMA_NEXT + "}",
        ]
    lines += ["要求："] + [r if r.startswith("  ·") else f"- {r}" for r in RULES]
    system = agent.system_prompt(query=ctx["doing"])
    from .memory import as_him                 # 她看到的说明里不出现“用户”（#75；她会跟着叫）
    return [{"role": "system", "content": as_him(system)}, {"role": "user", "content": as_him("\n".join(lines))}]


def parse(content: str) -> dict | None:
    """模型的回答 → dict；看不懂就返回 None（不猜）。"""
    text = (content or "").strip()
    text = re.sub(r"^```(?:json)?\s*|\s*```$", "", text)
    start, end = text.find("{"), text.rfind("}")
    if start < 0 or end <= start:
        return None
    try:
        data = json.loads(text[start:end + 1])
    except json.JSONDecodeError:
        return None
    if not isinstance(data, dict):
        return None
    if not any(k in data for k in ("next", "away", "happened", "tell")):
        return None
    return data

"""她答应他“晚点给你”“有眉目了告诉你”“装好了接着弄”的事：程序真的让她接着做，做完主动说（2026-12-01）。

他说：“她有时候说‘你先忙你的，我这边有眉目了再告诉你’，可这都是她已经运行结束了说的话，她不可能在后台仍然在运行、
等到有眉目了自动给我发消息吧。”——对。以前一轮回答说完她就停了：不会在后台接着查，也不会自己回来找他。
到点说（reminders.py）只会到点说一句话，不会做事；她自己的项目（ventures.py）只在赚到钱或需要他时才找他；
后台命令（jobs.py）跑完了只在下次他说话时提醒她。所以“晚一点给你一版初步筛出来的”“装好了我先扒几只票试试”都是兑现不了的话。

现在两头都管：
1. 真的能兑现：promise_later 工具——她答应以后接着做的事（做什么、什么时候 / 等哪个后台命令跑完）记在 data/later.json。
   到时候、他也没在跟她说话（空闲 IDLE_BEFORE 以上），server 的 mind 线程（AppState.later_once）让她带着最近的聊天
   和平常一样的工具真的接着做一段；做完的回答就是她主动发给他的消息（进对话、弹通知、房间里说出来）。
   他一开口她就停下，过一会儿再接着做；做了 MAX_TRIES 次还没做完，就如实告诉他做到哪了。半夜他不在就不做，等到早上。
3. 每天到点自己去做（2026-12-03，PLAN“每天该做的事到点自己去做，不用他提醒”）：promise_later 写 repeat
   （daily 每天 / workdays 每个工作日 / weekly 每周）就是一件“定时去做”的事：每天早上去云译客看有没有新单、每天签到、
   每周一把上周的收入汇总给他。做完不划掉，排到下一次（按原定的钟点，不因为晚做了往后漂）；她看到的提示里有上次做的结果。
   天天都发“没什么新的”会烦他：没新情况她只回答【不说】，程序记下这次做过了；他说过不用再做了，她回答【取消】就停掉。
   某一次做了 MAX_TRIES 次还没做完，如实告诉他这次没做成，下一次照常。同时最多 MAX_ROUTINES 件。
2. 兑现不了的话不说：每轮最终回答交出去之前，程序看一眼有没有“答应以后再做 / 再找他”的说法（promised_ahead）；
   有、而这一轮又没用 promise_later / set_reminder / start_venture 安排好，就提醒她一次（GUARD_PROMPT）：
   要么现在安排好（说的时间要和定的一致），要么现在就做完，要么改成实话（“你回头问我一声”）。
4. 不拿“明天”当借口（2026-12-03，远黛本身的开发方案第三项“听懂再做、做完直说”）：云端 12-01 下午三句
   “我明天把这块也翻一遍”“明天上午我把能开工的挑出来”“明天我就照这个标准去筛”——查一查、筛一筛，当时就能做；
   他问“为什么是明天去做？”，她自己承认没有非等到明天的理由。前两句没说“给你 / 告诉你”，上面那道检查认不出；
   另外两句用 promise_later 定了，检查也就不管了。现在：
   - “明天我去筛”这种（以后的时间 + 我 + 要做的活）也算答应以后的事（_LATER_WORK）；
   - promise_later 要写 why_later：为什么现在不能做（等到某个时间才有的结果、等他、等平台审核、等后台命令，
     或者这一轮确实做不完）。说不出来就是现在能做——工具不收，让她现在做。定时去做的、等后台命令的不用写。
"""
from __future__ import annotations

import json
import os
import re
import tempfile
import threading
import time
from pathlib import Path
from typing import Callable

from .memory import day_label

MAX_PENDING = 6              # 同时最多记着几件（防止模型出错一直定）
MAX_ROUTINES = 6             # 定时去做的（每天 / 工作日 / 每周）另算，最多几件
MAX_DAYS = 7                 # 最远答应到几天以后
IDLE_BEFORE = 2 * 60         # 他多久没说话，她才去做（不和他抢模型；到点了他还在聊，就等他歇一会儿）
SESSION_MINUTES = 20         # 一次最多做多久
LONG_SESSION_MINUTES = 60    # 他离开很久了：一次可以做久一点
LONG_IDLE = 60 * 60
RETRY_MINUTES = 30           # 被打断 / 出错 / 没做完：隔多久再接着做
MAX_TRIES = 3                # 做了这么多次还没做完：如实告诉他做到哪了
NIGHT_AWAKE = 30 * 60        # 半夜：他这么久以内还在说话（没睡）才做，否则等到早上
KEEP_DONE = 7 * 86400        # 做完的留多久（去重、对得上“答应他的”提醒）
NOTE_SHOW = 4

PENDING, RUNNING, DONE, GAVE_UP, CANCELLED = "pending", "running", "done", "gave_up", "cancelled"
REPEATS = {"": "", "daily": "每天", "workdays": "每个工作日", "weekly": "每周"}
CANCEL_MARK = "【取消】"     # 定时去做的事：她看聊天里他说过不用再做了，就只回答这个
TOOL_NAME = "promise_later"
BACKING_TOOLS = {TOOL_NAME, "set_reminder", "start_venture"}

# 答应以后再做 / 再找他的说法（对他说的：宾语是“你”）。宁可多抓：抓错了她照原意再答一遍就行（GUARD_PROMPT 最后一句）
_CLAUSE = r"[^。！？!?\n]"
_TELL = r"(告诉你|找你|跟你说|和你说|给你|发你|发给你|同步给你|汇报给你|通知你|回你|叫你|喊你)"
_AHEAD = re.compile(
    rf"(有(了)?(眉目|进展|结果|消息|头绪|发现)|(弄|做|装|跑|查|整理|筛|写|改|下载|调研|研究|看)(好|完|出来))"
    rf"{_CLAUSE}{{0,10}}{_TELL}"
    rf"|(回头|回来|晚点|晚些|晚一点|稍后|过会儿?|待会儿?|等会儿?|一会儿|明天|明早|明晚|今晚|今天晚|后天|明后天|过两天|这两天|"
    rf"两三天|三五天|几天内|改天|下午|晚上|周末){_CLAUSE}{{0,12}}{_TELL}"
    rf"|等我{_CLAUSE}{{1,20}}(再|就){_CLAUSE}{{0,4}}({_TELL}|来)"
    rf"|你先忙你的|我(这边)?会(主动|第一时间)?(回来)?(告诉你|通知你|找你)")
# 以后的时间 + 我 + 要做的活（“我明天把这块也翻一遍”“明天上午我把能开工的挑出来”）：没说“给你”，也是往后推
_LATER_WHEN = r"(明天|明早|明晚|今晚|今天晚上|晚点|晚些|晚一点|稍后|回头|改天|后天|明后天|过两天|这两天|待会儿?|等会儿?)"
_ME = r"(?<![诉跟给和让叫帮问])我"
_WORK = (r"(查|找|搜|筛|挑|翻|弄|做|写|整理|理清|理一理|补|改|试|跑|研究|调研|列|算|汇总|核对|对一遍|过一遍|梳理|"
         r"准备|看一遍|看一下)")
_LATER_WORK = re.compile(
    rf"{_LATER_WHEN}[^。！？!?\n你我]{{0,6}}{_ME}{_CLAUSE}{{0,12}}{_WORK}"   # “你回头问我一声，我接着弄”是让他来问：不算
    rf"|{_ME}{_CLAUSE}{{0,3}}{_LATER_WHEN}{_CLAUSE}{{0,12}}{_WORK}")

GUARD_PROMPT = """【你这句回答里答应了以后的事】你说了：{phrases}
可这一轮说完你就停下了：不会在后台接着做，也不会自己回来找他——除非现在就安排好。
- 先看能不能现在就做完：查一查、搜一搜、写一段、算一下、改个文件，这一轮用工具几分钟能做完的，就现在做完再回答。
  别为了显得像人就往后推——他说“好”就是在等你现在做，推到一小时后他只会一直等、一直问。
  他问过“为什么是明天去做？”：没有非等到明天的理由，就别推到明天。
- 真得以后做的（要等到某个时间、等后台命令跑完、等他那边的东西，或者一次做不完的大活）：用 promise_later 写清楚要做什么、
  什么时候做（具体时间；要等后台命令跑完就写 after_job）、为什么现在不能做（why_later）。
  一次做不完的大活不用等到明天：in_minutes 写几分钟，他一歇下来你就接着做。到时候程序会让你真的接着做，做完主动发给他。
  回答里说的时间要和你定的一致；要分几次交的就定几件。
- 只是到点提一句、不用做事的：用 set_reminder。
- 做不到的：改成实话（比如“你回头问我一声，我接着弄”），别说“有眉目了告诉你”这种兑现不了的话。
背景里“你答应他、还没做的事”已经安排过的不用再定。"""
GUARD_TAIL = "如果那句话其实不是你答应以后要做什么（比如在说他的安排），照原来的意思再回答一遍就行。然后给最终回答。"


def promised_ahead(text: str, limit: int = 3) -> list[str]:
    """回答里答应以后再做 / 再找他的那几句（整句摘出来，最多 limit 句）。"""
    out: list[str] = []
    for part in re.split(r"(?<=[。！？!?\n])", str(text or "")):
        part = part.strip()
        if part and (_AHEAD.search(part) or _LATER_WORK.search(part)):
            out.append(part if len(part) <= 80 else part[:80] + "…")
            if len(out) >= limit:
                break
    return out


def backed(messages: list[dict]) -> bool:
    """这一轮有没有用工具把以后的事安排好（promise_later / set_reminder / start_venture）。"""
    for m in messages:
        for tc in (m.get("tool_calls") or []) if m.get("role") == "assistant" else []:
            if ((tc.get("function") or {}).get("name") or tc.get("name", "")) in BACKING_TOOLS:
                return True
    return False


def guard_prompt(phrases: list[str], tail: bool = True) -> str:
    return GUARD_PROMPT.format(phrases="；".join(f"“{p}”" for p in phrases)) + ("\n" + GUARD_TAIL if tail else "")


def _grams(text: str) -> set[str]:
    t = re.sub(r"[\s\W_]+", "", str(text or "").lower())
    return {t[i:i + 2] for i in range(len(t) - 1)}


def _similar(a: str, b: str, at: float = 0.4) -> bool:
    x, y = _grams(a), _grams(b)
    return bool(x and y) and len(x & y) / min(len(x), len(y)) >= at


class Later:
    """答应他以后接着做的事。每次都从文件读（聊天的她和接着做事的她各有一个，读写的是同一个文件）。"""

    def __init__(self, path: Path, clock: Callable[[], float] = time.time):
        self.path = Path(path)
        self.clock = clock
        self._lock = threading.RLock()

    # ---------- 存取 ----------
    def _load(self) -> list[dict]:
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
            return [x for x in data.get("items", []) if isinstance(x, dict) and x.get("id")]
        except (OSError, ValueError, AttributeError):
            return []

    def _save(self, items: list[dict]) -> None:
        now = self.clock()
        items = [x for x in items if x.get("status") in (PENDING, RUNNING)
                 or now - float(x.get("done_at") or x.get("created_at") or 0) < KEEP_DONE]
        self.path.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=self.path.parent, prefix=".later-", suffix=".json")
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump({"items": items}, f, ensure_ascii=False, indent=1)
        os.replace(tmp, self.path)

    def _edit(self, lid: str, fn: Callable[[dict], None]) -> dict | None:
        with self._lock:
            items = self._load()
            for x in items:
                if x["id"] == lid:
                    fn(x)
                    self._save(items)
                    return x
        return None

    def all(self) -> list[dict]:
        return self._load()

    def get(self, lid: str) -> dict | None:
        return next((x for x in self._load() if x["id"] == lid), None)

    def pending(self) -> list[dict]:
        return sorted((x for x in self._load() if x.get("status") in (PENDING, RUNNING)), key=lambda x: x["due"])

    # ---------- 工具 ----------
    def add(self, what: str, at: str = "", in_minutes=None, after_job: str = "", said: str = "", repeat: str = "",
            why: str = "", need_why: bool = False) -> str:
        from .reminders import parse_when, when_text
        what = " ".join(str(what or "").split())
        why = " ".join(str(why or "").split())[:200]
        repeat = str(repeat or "").strip().lower()
        repeat = {"每天": "daily", "工作日": "workdays", "每个工作日": "workdays", "每周": "weekly", "none": ""}.get(repeat, repeat)
        if repeat not in REPEATS:
            return "错误：repeat 只能是 daily（每天）、workdays（每个工作日）、weekly（每周），不重复就别写"
        if repeat and (after_job or in_minutes not in (None, "", 0, "0") and not at):
            return "错误：定时去做的事要写 at（第一次的本地时间，例如 2026-12-04 09:00），以后每次在同一个钟点；不能用 after_job / in_minutes"
        if not what:
            return "错误：what 要写清楚到时候要接着做什么、做完给他什么"
        if len(what) > 400:
            return "错误：what 写短一点（400 字以内）"
        after_job = str(after_job or "").strip()
        if need_why and not (repeat or after_job) and len(why) < 4:
            return ("错误：要写 why_later——为什么这件事现在不能做：要等到某个时间才有的结果（审核、开盘、他起床）、等他做什么、"
                    "等平台或别人回复、等后台命令，或者这一轮确实做不完（写清有多大）。说不出来，就是现在能做：别定了，现在就用工具做完再回答。")
        now = self.clock()
        if not at and in_minutes in (None, "", 0, "0"):
            if not after_job:
                return ("错误：要写什么时候接着做：at（具体的本地时间）或 in_minutes（多少分钟后）；"
                        "要等后台命令跑完就写 after_job。说不出时间的事就别答应“有眉目了告诉你”，改成让他回头问你")
            due = now
        else:
            try:
                due = parse_when(at, in_minutes, now)
            except ValueError as e:
                return f"错误：{e}"
            if due < now - 60:
                return f"错误：{day_label(due, with_time=True)} 已经过去了（现在是 {day_label(now, with_time=True)}）。请写将来的时间"
        if due > now + MAX_DAYS * 86400:
            return f"错误：最远答应到 {MAX_DAYS} 天以后；更远的事用 set_reminder 到时候提一句"
        with self._lock:
            items = self._load()
            pending = [x for x in items if x.get("status") in (PENDING, RUNNING)]
            same = [x for x in pending if bool(x.get("repeat")) == bool(repeat)]
            if repeat and len(same) >= MAX_ROUTINES:
                return f"错误：已经有 {MAX_ROUTINES} 件定时去做的事了，先用 cancel_later 取消不需要的"
            if not repeat and len(same) >= MAX_PENDING:
                return f"错误：已经答应了 {MAX_PENDING} 件还没做的事了，先做完或用 cancel_later 取消不需要的"
            for x in pending:
                if _similar(x["what"], what, 0.7) and abs(float(x["due"]) - due) < 3600:
                    return f"这件事已经答应过了 [{x['id']}]：{when_text(float(x['due']), now)}，不用重复定。"
            ids = {x["id"] for x in items}
            n = len(ids) + 1
            while f"l{n}" in ids:
                n += 1
            # 时间往前取整：“现在就做”的别因为四舍五入晚一点
            item = {"id": f"l{n}", "what": what, "due": int(due * 10) / 10, "after_job": after_job, "said": str(said or "")[:300],
                    "why": why, "status": PENDING, "created_at": round(now, 1), "tries": 0, "notes": []}
            if repeat:
                item.update(repeat=repeat, slot=item["due"], runs=0)
            items.append(item)
            self._save(items)
        if repeat:
            return (f"定好了 [{item['id']}]：{REPEATS[repeat]} {time.strftime('%H:%M', time.localtime(due))} 去做“{what}”，"
                    f"第一次 {when_text(due, now)}。到点他没在跟你说话时你会真的去做；有新情况、有结果、要他做什么才发给他，"
                    "没新情况就不打扰他。他说不用了就 cancel_later。")
        when = (f"等后台命令 {after_job} 跑完" + (f"、而且到了 {day_label(due, with_time=True)}" if due > now + 60 else ""))\
            if after_job else f"{when_text(due, now)}（{day_label(due, with_time=True)}）"
        return (f"答应好了 [{item['id']}]：{when}，他没在跟你说话时你会真的接着做“{what}”，做完主动发给他"
                "（他正在跟你聊就等他歇一会儿；半夜他睡了就等到早上）。回答里说的时间要和这个一致。")

    def cancel(self, lid: str) -> str:
        hit: dict = {}

        def do(x):
            if x.get("status") in (PENDING, RUNNING):
                x.update(status=CANCELLED, done_at=round(self.clock(), 1))
                hit["x"] = x
        self._edit(str(lid or "").strip(), do)
        if not hit:
            return f"错误：没有还没做的 {lid}"
        return f"取消了 [{hit['x']['id']}]：{hit['x']['what']}"

    # ---------- 轮到哪件 ----------
    def due(self, job_done: Callable[[str], bool] = lambda _j: True) -> dict | None:
        now = self.clock()
        for x in self.pending():
            if x.get("status") == RUNNING and now - float(x.get("started_at") or 0) < 3 * 3600:
                continue                     # 正在做（重启了还标着在做的：三小时后当作没做完）
            if float(x["due"]) <= now and (not x.get("after_job") or job_done(x["after_job"])):
                return x
        return None

    def start(self, lid: str) -> dict | None:
        return self._edit(lid, lambda x: x.update(status=RUNNING, started_at=round(self.clock(), 1),
                                                  tries=int(x.get("tries") or 0) + 1))

    def finish(self, lid: str, text: str, seen: str = "") -> dict | None:
        """做完了。定时去做的：记下这次的结果（没说就记她这次看到的、或者“没新情况”），排到下一次。
        seen：没发给他时她留给下次自己对比的一句（云端 12-03 第一次自查做了 23 步只回了【不说】，什么也没留下，
        第二天“跟上次比有没有新的”无从比起）。"""
        now = self.clock()
        quiet = f"（没发给他）这次看到的：{str(seen).strip()[:400]}" if str(seen).strip() else "（做了，没新情况，没发给他）"

        def do(x):
            if x.get("repeat"):
                self._next_round(x, now, str(text)[:600] or quiet)
            else:
                x.update(status=DONE, done_at=round(now, 1), said_text=str(text)[:600])
        return self._edit(lid, do)

    def _next_round(self, x: dict, now: float, last: str) -> None:
        from .reminders import next_time
        slot = float(x.get("slot") or x["due"])
        nxt = next_time(slot, x["repeat"], now) or now + 86400
        x.update(status=PENDING, due=round(nxt, 1), slot=round(nxt, 1), tries=0, notes=[],
                 runs=int(x.get("runs") or 0) + 1, last_at=round(now, 1), last=last)

    def retry(self, lid: str, why: str) -> dict | None:
        """被打断 / 出错 / 没做完：过一会儿再接着做。做够 MAX_TRIES 次了就放弃（返回的那件 status=GAVE_UP，要如实告诉他）。"""
        now = self.clock()

        gave_up: dict = {}

        def do(x):
            x["notes"] = (x.get("notes") or [])[-4:] + [f"{day_label(now, with_time=True)}：{str(why)[:300]}"]
            if int(x.get("tries") or 0) >= MAX_TRIES:
                if x.get("repeat"):            # 定时去做的：这一次没做成（如实告诉他），下一次照常
                    gave_up.update(x, status=GAVE_UP)
                    self._next_round(x, now, f"（这次没做成：{str(why)[:200]}）")
                else:
                    x.update(status=GAVE_UP, done_at=round(now, 1))
            else:
                due = now + RETRY_MINUTES * 60
                if x.get("repeat"):            # 别拖到下一次的钟点以后
                    from .reminders import next_time
                    due = min(due, (next_time(float(x.get("slot") or x["due"]), x["repeat"], now) or due) - 60)
                x.update(status=PENDING, due=round(max(due, now + 60), 1))
        x = self._edit(lid, do)
        return gave_up or x

    def covers(self, text: str, since: float) -> bool:
        """自动整理替她记的“答应他的”提醒（selfhood → reminders PROMISE），是不是就是这里已经安排了真去做的那件：
        是的话那条提醒不用再说（不然到点她会问“要不要现在弄”，可东西已经发给他了）。"""
        for x in self._load():
            if x.get("status") == CANCELLED:
                continue
            if float(x.get("created_at") or 0) >= since - 6 * 3600 and _similar(x["what"] + x.get("said", ""), text, 0.3):
                return True
        return False

    # ---------- 给她看 ----------
    def note(self) -> str:
        from .reminders import when_text
        everything = self.pending()
        routines = [x for x in everything if x.get("repeat")]
        items = [x for x in everything if not x.get("repeat")]
        now = self.clock()
        out = []
        if routines:
            rows = []
            for x in routines:
                hm = time.strftime("%H:%M", time.localtime(float(x.get("slot") or x["due"])))
                last = f"（上次 {day_label(float(x['last_at']))}：{str(x.get('last') or '')[:60]}）" if x.get("last_at") else ""
                rows.append(f"- [{x['id']}] {REPEATS.get(x['repeat'], '')} {hm}：{x['what']}{last}")
            out.append("你定时去做的事（到点他没在跟你说话时你会自己去做，有新情况才告诉他；他说不用了就 cancel_later）：\n"
                       + "\n".join(rows))
        if not items:
            return "\n".join(out)
        lines = []
        for x in items[:NOTE_SHOW]:
            if x.get("status") == RUNNING:
                when = "正在接着做"
            elif x.get("after_job"):
                when = f"等后台命令 {x['after_job']} 跑完"
            else:
                when = f"{when_text(float(x['due']), now)}（{day_label(float(x['due']), with_time=True)}）"
            lines.append(f"- [{x['id']}] {when}：{x['what']}")
        # 11-30 23:09 他问“那啥时候查完”，她答“今晚十一点半之前”（定的是 23:55）；再问“那你现在在干嘛”，
        # 她说“刷手机看视频准备睡了，你一问我这就爬起来继续查”——一个工具都没用，也没开始。以前这里写着“不用现在做”。
        return "\n".join(out + [""]) + ("你答应他、还没做的事（到时候他没在跟你说话时你会真的接着做，做完主动发给他；他说不用了就 cancel_later）：\n"
                + "\n".join(lines) + "\n"
                "他问起这件事（什么时候好、做完没、进度）、催你、或者明显在等：就现在做——这一轮用工具做完给他，做完 cancel_later 这一条；"
                "别再往后推，也别编进度（还没开始就说还没开始）。说时间按上面写的，别另说一个。"
                "答应了的事比你房间里在做的小事要紧：他问你在干嘛时，别说自己在玩、准备睡了却又说“这就去做”。")

    def brief(self, item: dict, job_note: str = "") -> str:
        now = self.clock()
        made = day_label(float(item.get("created_at") or now), with_time=True)
        if item.get("repeat"):
            return self._routine_brief(item, now, made)
        lines = ["（这条不是他发的，是远黛程序给你的提示，他看不到。）",
                 f"现在是 {day_label(now, with_time=True)}。他现在没在跟你说话。",
                 f"你在 {made} 答应过他，到这会儿接着做：{item['what']}"]
        if item.get("said"):
            lines.append(f"（你当时的原话：{item['said']}）")
        if item.get("why"):
            lines.append(f"（当时没马上做，是因为：{item['why']}——现在看看等的东西到了没有）")
        if job_note:
            lines.append(job_note)
        if item.get("notes"):
            lines.append("之前接着做过，没做完：" + "；".join(item["notes"]))
        lines += ["",
                  "现在就把它做了：用平常的工具（查资料、读写文件、跑命令……），做对、做实，结论要有依据。",
                  "做完以后，你最后的回答就是你主动发给他的消息：像发消息那样用你自己的话说，先说结果和要点，"
                  "做出来的文件说清在哪；口语，别写成报告腔，也别说“根据你的要求”。",
                  "做不完或者做不成：如实说做到哪了、卡在哪、需要他做什么，别硬编结果。",
                  "上面聊天里如果他已经说过不用了，或者这事已经做过了，就只回答【不说】。"]
        return "\n".join(lines)


    def _routine_brief(self, item: dict, now: float, made: str) -> str:
        hm = time.strftime("%H:%M", time.localtime(float(item.get("slot") or item["due"])))
        lines = ["（这条不是他发的，是远黛程序给你的提示，他看不到。）",
                 f"现在是 {day_label(now, with_time=True)}。他现在没在跟你说话。",
                 f"这是 {made} 定下的、{REPEATS.get(item['repeat'], '')} {hm} 去做的事（这是第 {int(item.get('runs') or 0) + 1} 次）：{item['what']}"]
        if item.get("said"):
            lines.append(f"（当时说的：{item['said']}）")
        if item.get("last_at"):
            lines.append(f"上次（{day_label(float(item['last_at']), with_time=True)}）的结果：{item.get('last')}")
        else:
            lines.append("这是第一次做，没有上次可比：看完把情况简短告诉他一次（都正常也说一句是什么样），以后才有个底。")
        if item.get("notes"):
            lines.append("这一次之前做过，没做完：" + "；".join(item["notes"]))
        lines += ["",
                  "现在就去做：用平常的工具（浏览器、查资料、读写文件……），做对、做实。",
                  "做完以后：有新情况、有结果、或者要他做什么，你最后的回答就是主动发给他的消息（像发消息，先说要点）；",
                  "跟上次一样、没什么新的，就回答【不说】——天天发“没什么新的”会烦他；【不说】后面另起一行，"
                  "用一两句记下这次看到的情况（数字、状态），他看不到，留给下次的你对比。",
                  "这次做不成：如实说卡在哪、需要他做什么。",
                  f"上面聊天里他已经说过不用再做这件事了，就只回答{CANCEL_MARK}。"]
        return "\n".join(lines)


def register_later_tools(registry, later: Later) -> None:
    from .tools import Tool
    registry.register(Tool(
        name=TOOL_NAME,
        when_to_use="真得以后做、做完给他的事安排好；当面能做完的不用它",
        description=(
            "能这一轮做完的（查一查、筛一筛、写一段、算一下）就现在做，别用它往后推；没有非等到明天的理由就别推到明天。"
            "真得以后做的——等到某个时间、等后台命令跑完、一次做不完的大活——答应他以后接着做、做完告诉他的"
            "（“明早给你补齐”“装好了我接着试”）用它安排好："
            "到时候他没在跟你说话时，你会真的带着这次的聊天接着做，做完主动发给他。"
            "一轮回答说完你就停下了，不会自己在后台接着做——没安排好就别这么答应。"
            "时间用 at 写具体的本地时间（按“此刻”换算），或 in_minutes；要等后台命令（start_command）跑完再接着做就写 after_job。"
            "why_later 写为什么现在不能做（等什么）；一次做不完的大活用 in_minutes 写几分钟，他一歇下来你就接着做，不用等到明天。"
            "分几次交的（今晚先给初步的、明后天补齐）就定几件。只是到点提一句、不用做事的用 set_reminder。"
            "每天 / 每个工作日 / 每周都要到点去做的事（每天早上去平台看有没有新单、每天签到、每周汇总收入）写 repeat 和 at"
            "（第一次的时间，以后同一个钟点）：到点你会自己去做，有新情况才告诉他。"
        ),
        parameters={"type": "object", "properties": {
            "what": {"type": "string", "description": "到时候要做什么、做完给他什么（写具体，到时候只看这句和聊天记录）"},
            "at": {"type": "string", "description": "本地时间，格式 2026-11-18 21:00"},
            "in_minutes": {"type": "number", "description": "多少分钟后"},
            "after_job": {"type": "string", "description": "等这个后台命令（编号，例如 job1-20054）跑完再做"},
            "said": {"type": "string", "description": "你回答里答应他的那句话"},
            "why_later": {"type": "string", "description": "为什么现在不能做：等到某个时间才有的结果、等他、等平台审核或别人回复、"
                                                            "这一轮做不完（多大）。定时去做的、写了 after_job 的不用写"},
            "repeat": {"type": "string", "enum": ["", "daily", "workdays", "weekly"],
                       "description": "定时去做：daily 每天、workdays 每个工作日、weekly 每周；只做一次就不写"},
        }, "required": ["what"]},
        fn=lambda what="", at="", in_minutes=None, after_job="", said="", repeat="", why_later="":
            later.add(what, at, in_minutes, after_job, said, repeat, why=why_later, need_why=True),
        bookkeeping=True))
    registry.register(Tool(
        name="cancel_later",
        when_to_use="取消一件答应了没做的事、停定时去做的",
        description="取消一件答应了、还没做的事（他说不用了、你已经当面做完了），或者停掉一件定时去做的事。",
        parameters={"type": "object", "properties": {"id": {"type": "string", "description": "编号，例如 l2"}},
                    "required": ["id"]},
        fn=lambda id="": later.cancel(id),
        bookkeeping=True))


__all__ = ["Later", "register_later_tools", "promised_ahead", "backed", "guard_prompt", "TOOL_NAME"]

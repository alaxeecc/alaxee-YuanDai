"""对话结束后自动整理长期记忆。

远黛在对话里可以随手 remember（见 memory_tools.py），但模型常常漏记。这里在对话停下来以后，
把还没整理过的几轮对话一起交给模型看一遍：有没有以后用得上的关于用户的事、有没有说某条记忆不对。

- 对话日志 data/memory/chat_history.jsonl 是来源；整理到哪一行记在 data/memory/keeper.json。
  模型调用失败（限流、断网）不前进，下次接着整理，不会漏（对应 PI 契约里的 Outbox：没确认就不算送达）。
- 等远黛空闲一会儿再整理（默认 20 秒），连续聊天时几轮合并成一次模型调用，也不和你的提问抢接口额度。
- 写入规则和对话里记一样（memory_tools.remember / correct）：不删除、否定过的猜测不再猜、不记密码。
- 同一次调用里还会找“远黛下了结论 → 用户明确纠正”的地方，总结成“学到的做事方法”（kind=lesson，
  见 docs/MEMORY.md 第 5 节）：只在用户明确纠正时学，依据必须是用户的原话（找不到原话就不学），
  一次最多学 MAX_LESSONS 条；直接生效，学歪了用户在记忆页否定。
"""
from __future__ import annotations

import json
import re
import threading
import time
from pathlib import Path
from typing import Callable

from .memory import (ACTIVE, EPISODE, KINDS, LESSON, SELF, FileMemoryService, as_him, stated_answer, day_label, fix_relative_dates, is_denied,
                     negation_reason, week_calendar)
from .memory_tools import correct, evidence_issue, remember
from .selfhood import KEEPER_PROMPT as _SELF_PROMPT, MAX_NOTES as _MAX_SELF

SELF_RULES = _SELF_PROMPT.format(max_self=_MAX_SELF)
from .usage import as_purpose

MAX_TURNS_PER_CALL = 12        # 一次最多整理几轮对话
MAX_CHARS_PER_TURN = 1500      # 每轮对话交给模型的字数上限（长回答截短）
RETRY_AFTER = 120              # 整理失败后至少隔多久再试（秒）
MAX_LESSONS = 2                # 一次整理最多学几条做事方法（宁缺毋滥）
MAX_EPISODE_CHARS = 200        # 一条“聊过的事”最多多少字

PROMPT = """你是远黛的记忆整理员。下面是用户和远黛最近的几轮对话，以及远黛现在已有的长期记忆。
请找出**以后的对话还用得上的、关于用户本人的信息**，以及用户对已有记忆的**纠正**。

要记的：用户的喜好和习惯、对远黛说话/做事方式的要求、身份背景（职业、所在城市、在做的项目）、
身边重要的人和宠物、健康和饮食禁忌、长期计划和目标、重要的经历。
不要记的：一次性的任务内容和细节、远黛自己的回答内容、常识、闲聊客套、密码和各种 Key/Token、
已有记忆里已经有的（意思相同也算有）。
用户说已有某条记忆不对、变了、或让远黛忘掉它 → 放进 corrections（用已有记忆前面方括号里的编号）。
远黛猜的（用户没明说、你推测出来的）要把 said_by_user 设为 false；拿不准的就不要记。
“用户否定过的”那些：标了“他说过正确的”不要换个说法再提；只否定、没说正确的，这几轮对话里有新的依据才可以再猜（said_by_user=false）。
你猜的不能和他亲口说过的（已有记忆里没标“远黛猜的”）对不上——对不上就以他说的为准，不要记。
他的话很多是说出来再转成字的（标着“（电话里说的）”的是电话里语音识别的；聊天框里他也常用输入法语音输入），
同音近音的数字、名字、网站名常被认错（“奖励你一个亲亲”成了“一个千亲”，“千图网”成了“前途网”）。
听着不合常理、和前后文对不上的数量、名字、约定，他后来没再确认过的，不要记（也不要写进 self_notes 当成答应的事）；
他说是听错了、识别错了的，已有记忆里因此记错的放进 corrections；值得的话记一条
“他说的 X 语音里常被识别成 Y”（kind=other），以后好认出来。

每条记忆用第三人称写成一句完整的话，用“他”指他（不要写“用户”），例如“他对花生过敏”“他希望回答简短，先说结论”。
evidence 摘用户的原话（最关键的一句）。kind 取值：preference（喜好习惯/要求）、fact（关于用户的事实）、
event（经历）、plan（计划）、other。

**时间**：每轮对话前面方括号里是那轮的日期和星期。用户说的“明天”“下周三”“下个月”“明年 7 月”“上周”，
按那轮的日期换算成具体日期（或年月）写进记忆，日子对照最后面的“日历”查（周一算一周的开始，“下周X”是日历里下周那一行的周X，
“这周X”是这周那一行的），不要心算；不要留“下周三”这种过几天就看不懂的说法。说了具体日期的照写。

**情况变了**（搬家、换工作、戒了某样东西、改了习惯）：已有记忆里有旧的情况 → 放进 corrections，
new_content 把变化写完整，例如“用户原来在北京读研，2025 年 6 月毕业后去深圳做前端开发”，
reason 写用户的原话；旧记忆里还成立的部分（名字、别的细节）要留在 new_content 里，不要丢；
已有记忆里没有旧的情况，就照常放进 memories（同样写清楚以前和现在）。

另外看看远黛有没有**被用户纠正**：远黛下了结论、做了判断或假设、按某种理解去做了，
用户明确说不对、并说了真实情况或他的本意（例如“不是这样的，我的情况是……”“我说的意思是……”）。
有的话，替远黛总结她学到的做事方法，放进 lessons：
- lesson：一句话写清楚“什么情况下 → 以后怎么做”，要能用到以后类似的情况上（关于用户的事实本身照常放进 memories，
  这里写的是做法），可以在括号里注明这次错在哪。例如“用户说‘晚点’一般指晚上 9 点以后，约时间时按这个理解（这次当成了下午）”
  “用户问‘多少钱’时要的是含税的总价，回答价格先给总价”。
- evidence：用户纠正远黛时的原话（必须是对话里用户说过的话）。
- 只在用户**明确**纠正时才写；用户只是补充信息、换了话题、语气不满但没说哪里不对，都不算。拿不准就不写。
- 已有记忆里“学到的”已经有同样意思的，不要再写；最多写 {max_lessons} 条。

再看看**远黛有没有做好**（feedback）：用户的话说明远黛**前面某一轮的回答**错了、没做到、理解错了、漏了要求，
或者让她重做（例如“不对”“不是这个意思”“你没改那个文件”“我说的是……”“重新来”）。
还有两类**没明说、但意思明显**的，只有把握高时才写：
- 追问怀疑她刚给的答案（“你确定吗”“真的吗”“你再看看”“你想清楚了？”）——是冲着前面那一轮去的，不是问新的事情；
- 她交了结果他**只字不接、直接转了话题**，而且后来他自己动手重做了、或又冒出同一处不对（平常聊完自然转话题的不算）。
放进 feedback：
- turn：没做好的那一轮的编号（对话前面的 #编号）；
- problem：一句话说清远黛哪里没做好、用户真正要的是什么（追问 / 不接茬的，写清他怀疑或不接的是哪一点）；
- evidence：用户那句话的原话（必须是对话里用户说过的、在那一轮之后说的）。
用户只是补充新的要求、正常换了话题，或者语气不耐烦但没说哪里不对，都不算。拿不准就不写。

最后，替远黛记下**这几天聊过的事**（episodes），以后用户问“你上次推荐的那本书叫什么”“我最后选了哪个”时要靠它：
- 每个日期最多一条（date 用对话前面方括号里的日期，YYYY-MM-DD），一两句话、120 字以内，用第三人称。
- 写以后可能被问起或接着聊的：聊了什么事、远黛给的**具体**建议和推荐（书名、地点、方案、数字）、用户最后的决定。
  例如“用户想学日语，远黛推荐了《大家的日语》初级第一册，用户决定买这本”。
- 分清谁说的：用户自己的打算和决定、远黛的建议要分开写；用户没表态的建议写成“远黛还提了……（用户没表态）”，
  不要写成用户的打算。memories 里也只记用户自己的打算，不要把远黛的建议记成用户的计划。
- 只是打招呼、闲聊、一次性的小问答（问个单词、算个数）不用写；“这几天已经记下的聊过的事”里有的不要重复。

他**不得不提醒远黛已经知道的事**（reminded）：已有记忆里明明有，远黛却忘了、没用上、说反了，用户又说了一遍
（例如“我说过我对花生过敏啊”“你忘了？我女朋友叫苏晴”“上次就跟你说了我不吃香菜”，或者远黛推荐了他说过不喜欢的、
他又重复了一遍原来说过的情况）：
- memory_id：已有记忆里被他提醒的那一条的编号；evidence：用户提醒时的原话。
- 只算已有记忆里**有**的；他第一次说的新情况放进 memories，不算这里。拿不准就不写。

还有，像朋友那样**事后问问他**（follow_ups）：用户提到**对他重要、有具体时间、还没发生**的事——面试、考试、看病、手术、
重要的会、出远门、搬家、比赛、见家长、交付上线这类——但没让远黛提醒，一个真的朋友事后会问一句“怎么样了”。
- at：事情结束后合适的时候问（本地时间 YYYY-MM-DD HH:MM，按那轮的日期换算）：白天的事一般当天晚上 20:00 左右，
  晚上的事第二天中午，出远门的回来那天晚上；不要半夜、不要早于事情结束。{rhythm}
- what：到时候问什么，一句话，例如“问问他面试怎么样了”；evidence：用户提到这件事的原话。
- 不要写：日常小事（吃饭、开会、上班）、已经过去的事、远黛已经答应提醒的（对话里她用 set_reminder 定过的）、用户只是假设或随口说说的。
  最多写 1 条；拿不准就不写。

{self_rules}

最后看看**远黛自己的心情**（mood）：她是个有心情的女孩，这几轮聊下来，她心里留下了什么感觉——被他夸了开心、
被他凶了或冤枉了有点委屈、他不听她的建议有点不服气、他报了好消息替他高兴、他状态很差她有点担心……
- 远黛整理前的心情：{mood_now}
- feeling：几个字（“有点委屈”“挺开心的”“有点担心他”）；why：一句话说因为什么（第三人称，例如“他说她连这都记不住”）；
  strength：1 一点点、2 明显、3 很强烈（很少用）；evidence：引起这份心情的那句原话（他说的或她说的，必须是对话里的原话）。
- shows：只在她心里和嘴上不一样时写（嘴硬）——心里有点委屈，嘴上却说“我才没生气”“随便你”；写她嘴上表现出来的样子，几个字，
  依据同样是对话里她的原话。心口一致就不写（大多数时候都不写）；拿不准就不写。
- 原来的心情在这几轮里过去了（他道歉了、哄好了、事情解决了），又没有新的感觉 → 写 {{"settled": true, "why": "怎么过去的"}}。
- 只是平常地聊天、做事，没什么特别的感觉 → 写 null（原来的心情会随着时间自然淡掉）。大多数时候都是 null；拿不准就写 null。
- 只看他们之间真实发生的；她在房间里过的日子是虚构的，不算。

只输出一个 JSON 对象，不要输出其他文字：
{{"memories": [{{"content": "...", "kind": "preference", "said_by_user": true, "evidence": "..."}}],
 "corrections": [{{"memory_id": "m...", "reason": "用户的原话", "new_content": "正确的说法（只是让忘掉就留空）"}}],
 "lessons": [{{"lesson": "...", "evidence": "用户纠正时的原话"}}],
 "episodes": [{{"date": "2026-09-03", "summary": "..."}}],
 "feedback": [{{"turn": 2, "problem": "...", "evidence": "用户指出问题的原话"}}],
 "reminded": [{{"memory_id": "m...", "evidence": "用户提醒时的原话"}}],
 "follow_ups": [{{"at": "2026-09-05 20:00", "what": "问问他面试怎么样了", "evidence": "用户的原话"}}],
 "self_notes": [{{"kind": "taste", "content": "远黛……", "evidence": "远黛自己的原话", "replaces": "", "at": ""}}],
 "kept": [{{"memory_id": "m...", "evidence": "说明做到了 / 不用了的原话"}}],
 "mood": {{"feeling": "有点委屈", "why": "...", "strength": 1, "evidence": "原话", "shows": ""}}}}
没有要记的就输出 {{"memories": [], "corrections": [], "lessons": [], "episodes": [], "feedback": [], "reminded": [], "follow_ups": [],
 "self_notes": [], "kept": [], "mood": null}}。

## 已有的长期记忆
{active}

## 用户否定过的
{denied}

## 这几天已经记下的聊过的事
{episodes}

## 最近的对话
{turns}

## 日历（这批对话里每一天的这周、下周）
{calendar}"""
PROMPT = as_him(PROMPT)       # 记下的记忆用“他”（发给她看时她就不会叫他“用户”）


def denied_note(memories, m) -> str:
    """整理员看“用户否定过的”：他说过正确的是什么就写上（不能猜着推翻），没说的写明可以有新依据再猜。"""
    said = stated_answer(memories, m)
    if said is not None:
        return f"（他说过正确的：[{said.id}] {said.content}）"
    return "（他只否定、没说正确的）"


def _parse_json(text: str) -> dict:
    """从模型回复里取出 JSON 对象（容忍 ```json 包裹和前后多余的话）。"""
    text = (text or "").strip()
    m = re.search(r"```(?:json)?\s*(\{.*\})\s*```", text, re.S)
    if m:
        text = m.group(1)
    start, end = text.find("{"), text.rfind("}")
    if start < 0 or end <= start:
        raise ValueError("模型没有给出 JSON")
    data = json.loads(text[start:end + 1])
    if not isinstance(data, dict):
        raise ValueError("模型给出的不是 JSON 对象")
    return data


class MemoryKeeper:
    def __init__(self, memory: FileMemoryService, chat_log: Path, state_path: Path,
                 llm_getter: Callable[[], object], enabled: Callable[[], bool] = lambda: True,
                 busy: Callable[[], bool] = lambda: False, delay: float = 20.0,
                 on_batch: Callable[[list[dict], list[dict]], None] | None = None,
                 followups: Callable[[], object] | None = None,
                 on_reminded: Callable[[list[str]], object] | None = None,
                 mood: Callable[[], object] | None = None):
        """on_batch(这批对话, 远黛没做好的地方)：每整理完一批调用一次（evolve.py 用它记“真实成绩”）。
        “没做好的地方”是 [{"turn": 对话记录, "problem": ..., "evidence": 用户原话}]。
        followups：返回她的 Reminders（reminders.py）——用户提到重要的事，替她记一件“事后问问他”。"""
        self.followups = followups
        self.mood = mood                         # 返回她的 Mood（mood.py）：这几轮聊下来她心里留下了什么感觉
        self.last_moods: list[dict] = []
        # 他不得不提醒她已经知道的事：交给常记着（memory_core.CoreIndex.note_reminded），以后不管聊什么都记着
        self.on_reminded = on_reminded
        self.last_reminded: list[dict] = []
        self.last_kept: list[dict] = []          # 答应的事做到了 / 不用了，收起来的（selfhood.py）
        self._rhythm = None                      # 他的作息（rhythm.py），用到时再建
        self.last_followups: list[dict] = []
        self.on_batch = on_batch
        self._feedback: list[dict] = []
        self.memory = memory
        self.chat_log = chat_log
        self.state_path = state_path
        self.llm_getter = llm_getter
        self.enabled = enabled
        self.busy = busy
        self.delay = delay
        self._lock = threading.Lock()          # 同一时间只整理一次
        self._timer: threading.Timer | None = None
        self._timer_lock = threading.Lock()
        self.running = False
        st = self._state()
        if "offset" not in st:
            # 第一次启用：从现在开始整理；以前的聊天要用户点“把以前的聊天也整理一遍”才整理
            st["offset"] = self._log_size()
            self._save_state(st)

    def _log_size(self) -> int:
        try:
            return self.chat_log.stat().st_size
        except OSError:
            return 0

    def rewind(self) -> None:
        """从头整理全部聊天记录（已有的记忆不会重复记）。"""
        st = self._state()
        st.update(offset=0, last_error="")
        self._save_state(st)

    def skip_to_end(self) -> None:
        """关闭期间的聊天不整理：从现在开始。"""
        st = self._state()
        st["offset"] = self._log_size()
        self._save_state(st)

    # ---------- 状态 ----------
    def _state(self) -> dict:
        try:
            data = json.loads(self.state_path.read_text(encoding="utf-8"))
            return data if isinstance(data, dict) else {}
        except (OSError, json.JSONDecodeError):
            return {}

    def _save_state(self, data: dict) -> None:
        self.state_path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.state_path.with_suffix(".tmp")
        tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
        tmp.replace(self.state_path)

    def _pending(self, offset: int) -> list[tuple[int, dict]]:
        """offset 之后的对话：[(这一行结束处的字节位置, 记录)]。"""
        out = []
        if offset > self._log_size():          # 日志被清空或换了：从头开始
            offset = 0
        try:
            with open(self.chat_log, "rb") as f:
                f.seek(offset)
                pos = offset
                for raw in f:
                    pos += len(raw)
                    if not raw.endswith(b"\n"):
                        break                       # 还没写完的一行，下次再说
                    try:
                        rec = json.loads(raw.decode("utf-8"))
                    except (UnicodeDecodeError, json.JSONDecodeError):
                        rec = None
                    out.append((pos, rec if isinstance(rec, dict) else {}))
        except FileNotFoundError:
            pass
        return out

    def status(self) -> dict:
        st = self._state()
        offset = int(st.get("offset", 0))
        pending = sum(1 for _, r in self._pending(offset) if r.get("user"))
        return {
            "enabled": bool(self.enabled()),
            "pending": pending,
            "running": self.running,
            "last_run": st.get("last_run"),
            "last_error": st.get("last_error", ""),
            "last_added": st.get("last_added", []),
            "last_corrected": st.get("last_corrected", []),
            "last_merge": st.get("last_merge"),
            "merge_error": st.get("merge_error", ""),
        }

    # ---------- 触发 ----------
    def poke(self) -> None:
        """一轮对话结束后调用：等空闲 delay 秒再整理（期间再有对话就重新计时）。"""
        if not self.enabled():
            return
        with self._timer_lock:
            if self._timer is not None:
                self._timer.cancel()
            delay = self.delay() if callable(self.delay) else self.delay   # 可以是函数：本地模型时等久一点（server.keeper_wait）
            self._timer = threading.Timer(delay, self._on_timer)
            self._timer.daemon = True
            self._timer.start()

    def _on_timer(self) -> None:
        if self.busy():
            self.poke()                   # 远黛正在忙：晚点再来
            return
        st = self._state()
        if st.get("last_error") and time.time() - float(st.get("last_run") or 0) < RETRY_AFTER:
            with self._timer_lock:        # 刚失败过：隔一会儿再试
                self._timer = threading.Timer(RETRY_AFTER, self._on_timer)
                self._timer.daemon = True
                self._timer.start()
            return
        try:
            self.process_pending()
        except Exception:  # noqa: BLE001 — 后台整理出错只记录，不影响远黛
            pass

    def cancel(self) -> None:
        with self._timer_lock:
            if self._timer is not None:
                self._timer.cancel()
                self._timer = None

    # ---------- 整理 ----------
    def process_pending(self, *, include_old: bool = False) -> dict:
        """整理还没整理的对话；include_old 在取得整理锁后从头开始。"""
        if not self._lock.acquire(blocking=False):
            return {"ok": False, "error": "正在整理中", "added": [], "corrected": []}
        self.running = True
        try:
            if include_old:
                self.rewind()
            total = {"ok": True, "error": "", "added": [], "corrected": [], "turns": 0}
            while True:
                st = self._state()
                offset = int(st.get("offset", 0))
                batch = self._pending(offset)[:MAX_TURNS_PER_CALL]
                if not batch:
                    break
                turns = [r for _, r in batch if r.get("user")]
                if turns:
                    try:
                        added, corrected = self._process(turns)
                    except Exception as e:  # noqa: BLE001
                        st.update(last_run=time.time(), last_error=_explain(e))
                        self._save_state(st)
                        total.update(ok=False, error=st["last_error"])
                        break
                    total["added"] += added
                    total["corrected"] += corrected
                    total["turns"] += len(turns)
                    if self.on_batch is not None:
                        try:
                            self.on_batch(turns, self._feedback)
                        except Exception:  # noqa: BLE001 — 记成绩出错不能影响记忆
                            pass
                    st = self._state()
                    st["prev_turn"] = _brief_turn(turns[-1])
                st.update(offset=batch[-1][0], last_run=time.time(), last_error="")
                if turns:
                    st.update(last_added=total["added"][-20:], last_corrected=total["corrected"][-20:])
                self._save_state(st)
            if total["ok"] and total["turns"]:
                total["merged"] = self._auto_merge()
            return total
        finally:
            self.running = False
            self._lock.release()

    # ---------- 合并（memory_merge）----------
    def _auto_merge(self) -> list[dict]:
        """新记下的多了就顺便合并一次（见 memory_merge.due）。失败不影响记忆，下次再试。"""
        from . import memory_merge
        st = self._state()
        try:
            count = _mergeable(self.memory.list_all())
            if not memory_merge.due(count, st.get("merge_count")):
                return []
            r = memory_merge.merge(self.memory, self.llm_getter)
        except Exception as e:  # noqa: BLE001
            st = self._state()
            st["merge_error"] = _explain(e)
            self._save_state(st)
            return []
        return self._note_merge(r)["merged"]

    def _note_merge(self, r: dict) -> dict:
        st = self._state()
        st.update(merge_count=_mergeable(self.memory.list_all()),
                  last_merge=time.time(), merge_error="", last_merged=r["merged"][-20:])
        self._save_state(st)
        return r

    def merge_now(self) -> dict:
        """记忆页“现在合并”。"""
        from . import memory_merge
        if not self._lock.acquire(blocking=False):
            return {"ok": False, "error": "正在整理中，等一会儿再点", "merged": []}
        self.running = True
        try:
            try:
                r = memory_merge.merge(self.memory, self.llm_getter)
            except Exception as e:  # noqa: BLE001
                st = self._state()
                st["merge_error"] = _explain(e)
                self._save_state(st)
                return {"ok": False, "error": st["merge_error"], "merged": []}
            return {"ok": True, "error": "", **self._note_merge(r)}
        finally:
            self.running = False
            self._lock.release()

    def _process(self, turns: list[dict]) -> tuple[list[dict], list[dict]]:
        memories = self.memory.list_all()
        active = [m for m in memories if m.status == ACTIVE and m.kind != EPISODE]
        denied = [m for m in memories if is_denied(m) and m.kind not in (EPISODE, SELF)][-30:]
        # 每轮的时间：记忆按“那句话是哪天说的”记，不按整理的时间（“把以前的聊天也整理一遍”时尤其重要）
        stamps = [_turn_time(t) for t in turns]
        days = {}
        for ts in stamps:
            if ts:
                days[time.strftime("%Y-%m-%d", time.localtime(ts))] = ts     # 每天最后一轮的时间
        last = next((ts for ts in reversed(stamps) if ts), 0.0)
        episodes = [m for m in memories if m.kind == EPISODE and m.status == ACTIVE
                    and time.strftime("%Y-%m-%d", time.localtime(m.created_at)) in days]

        from .selfhood import self_type

        def line(m, why=""):
            who = "，远黛猜的" if m.source == "agent_inferred" and m.kind not in (LESSON, SELF) else ""
            kind = KINDS.get(m.kind, '其他') + (f"·{self_type(m)}" if m.kind == SELF else "")
            return f"- [{m.id}]（{kind}{who}）{m.content}" + (f"（他说：{why}）" if why else "")

        def clip(s: str) -> str:
            s = str(s or "")
            return s if len(s) <= MAX_CHARS_PER_TURN else s[:MAX_CHARS_PER_TURN] + "…（后面省略）"

        # 上一批的最后一轮（已经整理过）编号 #0：用户隔了一会儿才说“不对”时，也能对上是哪一轮没做好
        prev = self._state().get("prev_turn") if isinstance(self._state().get("prev_turn"), dict) else None
        numbered = ([(0, prev, _turn_time(prev))] if prev and prev.get("user") else []) \
            + [(i + 1, t, ts) for i, (t, ts) in enumerate(zip(turns, stamps))]
        text = "\n\n".join(f"#{n}" + (f" [{day_label(ts, with_time=True)}]" if ts else "")
                            + ("（上次整理过的，只用来判断 feedback，不要从这一轮记记忆）" if n == 0 else "")
                            + f"\n他：{clip(t.get('user'))}"
                            + (f"\n（他发来的图片里：{clip(t.get('seen'))}——这是看图写下的，不是他的原话）" if t.get("seen") else "")
                            + (f"\n（他发来了文件：{'、'.join(map(str, t['files']))}）" if t.get("files") else "")
                            + f"\n远黛：{clip(t.get('assistant'))}"
                            for n, t, ts in numbered)
        prompt = PROMPT.format(
            active="\n".join(line(m) for m in active[-150:]) or "（还没有）",
            denied="\n".join(line(m, negation_reason(m)) + denied_note(memories, m) for m in denied) or "（没有）",
            episodes="\n".join(f"- {day_label(m.created_at)}：{m.content}" for m in episodes) or "（没有）",
            turns=text, max_lessons=MAX_LESSONS, self_rules=SELF_RULES, rhythm=self._rhythm_hint(),
            mood_now=self._mood_now(),
            calendar="\n".join(f"{day_label(ts)}：{week_calendar(ts)}" for ts in days.values()) or "（没有日期）",
        )
        llm = self.llm_getter()
        resp = as_purpose("整理记忆", lambda: llm.chat([{"role": "user", "content": prompt}], None))
        data = _parse_json(resp.get("content") or "")

        def said_when(evidence: str) -> float:
            """这条依据是哪一轮说的：找得到就用那轮的时间，找不到用这批最后一轮的时间。"""
            if evidence:
                for t, ts in zip(reversed(turns), reversed(stamps)):
                    if ts and _quoted(evidence, str(t.get("user") or "")):
                        return ts
            return last

        # 远黛没做好的地方：编号要对得上，用户的原话要在那一轮之后真的说过
        by_no = {n: t for n, t, _ in numbered}
        self._feedback = []
        for f in data.get("feedback") or []:
            if not isinstance(f, dict):
                continue
            try:
                no = int(str(f.get("turn")).lstrip("#"))
            except (TypeError, ValueError):
                continue
            problem, evidence = str(f.get("problem") or "").strip(), str(f.get("evidence") or "").strip()
            later = "\n".join(str(t.get("user") or "") for n, t, _ in numbered if n > no)
            if no in by_no and problem and evidence and _quoted(evidence, later) \
                    and all(x["turn"] is not by_no[no] for x in self._feedback):
                self._feedback.append({"turn": by_no[no], "problem": problem[:300], "evidence": evidence[:300]})

        added, corrected = [], []
        messages = [str(t.get("user") or "") for t in turns]
        user_text = "\n".join(messages)

        def held(evidence: str, allow_guess: bool = False) -> bool:
            issue = evidence_issue(messages, evidence)
            if not issue or (allow_guess and issue == "缺少原话"):
                return False
            from .checkup import mark
            mark(None, "memory_evidence", "skipped", issue)
            return True

        for c in data.get("corrections") or []:
            if not isinstance(c, dict) or not c.get("memory_id"):
                continue
            if held(str(c.get("reason") or "")):
                continue
            msg, new = correct(self.memory, str(c["memory_id"]), str(c.get("reason") or ""),
                               str(c.get("new_content") or ""), via="auto",
                               created_at=said_when(str(c.get("reason") or "")))
            if not msg.startswith("错误"):
                corrected.append({"id": str(c["memory_id"]).strip("[] "), "reason": str(c.get("reason") or ""),
                                  "new": new.content if new else ""})
        for item in data.get("memories") or []:
            if not isinstance(item, dict) or not str(item.get("content") or "").strip():
                continue
            said = item.get("said_by_user", True) is not False
            evidence = str(item.get("evidence") or "")
            # 模型说“用户说的”，但给的原话在对话里找不到 → 按“远黛猜的”记，不冒充用户的话
            if held(evidence, allow_guess=True):
                continue
            if said and evidence_issue(messages, evidence):
                said = False
            kind = str(item.get("kind") or "other")
            if kind in (LESSON, EPISODE, SELF):   # 这几类有自己的栏目和规矩，不从这里混进来
                kind = "other"
            # 日期再对一遍日历：原话是“下周六”，记忆里的日期得是下周六（模型常把“下周六”算成这周六）
            content = fix_relative_dates(str(item["content"]), evidence, said_when(evidence))
            msg, m = remember(self.memory, content, kind, said,
                              evidence, via="auto", created_at=said_when(evidence))
            if m is not None:
                added.append({"id": m.id, "content": m.content, "said_by_user": said, "kind": m.kind})
        learned = 0
        for item in data.get("lessons") or []:
            if learned >= MAX_LESSONS:
                break
            if not isinstance(item, dict):
                continue
            lesson, evidence = str(item.get("lesson") or "").strip(), str(item.get("evidence") or "").strip()
            # 只从用户明确说过的纠正里学：给的原话在对话里找不到就不学（不凭空总结）
            if not lesson or held(evidence):
                continue
            msg, m = remember(self.memory, lesson, LESSON, False, evidence, via="auto", created_at=said_when(evidence))
            if m is not None:
                learned += 1
                added.append({"id": m.id, "content": m.content, "said_by_user": False, "kind": LESSON})
        # 聊过的事：每天最多一条；日期必须是这批对话里出现过的日期（模型写错日期就放到最后一天）
        written: set[str] = set()
        for item in data.get("episodes") or []:
            if not isinstance(item, dict):
                continue
            summary = " ".join(str(item.get("summary") or "").split())[:MAX_EPISODE_CHARS]
            date = str(item.get("date") or "").strip()
            if date not in days:
                date = time.strftime("%Y-%m-%d", time.localtime(last)) if last else ""
            if not summary or date in written:
                continue
            written.add(date)
            first = next((str(t.get("user") or "") for t, ts in zip(turns, stamps)
                          if ts and time.strftime("%Y-%m-%d", time.localtime(ts)) == date), "")
            summary = fix_relative_dates(summary, summary, days.get(date, last))   # 摘要里留着“下周六”的换成日期
            msg, m = remember(self.memory, summary, EPISODE, False, first[:120], via="auto",
                              created_at=days.get(date, last))
            if m is not None:
                added.append({"id": m.id, "content": m.content, "said_by_user": False, "kind": EPISODE})
        # 他不得不提醒她的：编号要是有效的记忆，原话要真的是他说的（找不到原话不算）
        live = {m.id: m for m in active}
        reminded = []
        for r in data.get("reminded") or []:
            if not isinstance(r, dict):
                continue
            mid, evidence = str(r.get("memory_id") or "").strip("[] "), str(r.get("evidence") or "").strip()
            if mid in live and evidence and _quoted(evidence, user_text) and mid not in reminded:
                reminded.append(mid)
                self.last_reminded.append({"memory_id": mid, "content": live[mid].content, "evidence": evidence[:200],
                                           "t": time.time()})
        self.last_reminded = self.last_reminded[-20:]
        if reminded and self.on_reminded is not None:
            try:
                self.on_reminded(reminded)
            except Exception:  # noqa: BLE001 — 记“常记着”出错不能影响记忆
                pass

        added += self._self_notes(data, turns, stamps, last, active, user_text)
        self._feel(data.get("mood"), turns, stamps, last)

        # 事后问问他：依据必须是用户的原话；时间、次数、重复的把关在 Reminders.add_followup
        rem = self.followups() if self.followups is not None else None
        for item in (data.get("follow_ups") or [])[:1] if rem is not None else []:
            if not isinstance(item, dict):
                continue
            what = " ".join(str(item.get("what") or "").split())[:100]
            evidence = str(item.get("evidence") or "").strip()
            if not what or not _quoted(evidence, user_text):
                continue
            why = rem.add_followup(what, str(item.get("at") or ""), evidence[:200])
            self.last_followups.append({"what": what, "at": str(item.get("at") or ""), "skipped": why, "t": time.time()})
            self.last_followups = self.last_followups[-20:]
        return added, corrected


    def _mood_now(self) -> str:
        mood = self.mood() if self.mood is not None else None
        try:
            return mood.short() if mood is not None else "平平常常（没什么特别的）"
        except Exception:  # noqa: BLE001
            return "平平常常（没什么特别的）"

    def _feel(self, item, turns: list[dict], stamps: list[float], last: float) -> None:
        """她的心情（mood.py）：依据必须是对话里的原话（不替她编情绪）；时间按那句话说的时候算。"""
        mood = self.mood() if self.mood is not None else None
        if mood is None or not isinstance(item, dict):
            return
        if item.get("settled") is True and not str(item.get("feeling") or "").strip():
            if mood.settle(str(item.get("why") or ""), at=last or None):
                self.last_moods.append({"settled": True, "why": str(item.get("why") or "")[:80], "t": time.time()})
        else:
            evidence = str(item.get("evidence") or "").strip()
            when = 0.0
            for t, ts in zip(reversed(turns), reversed(stamps)):
                if evidence and (_quoted(evidence, str(t.get("user") or "")) or _quoted(evidence, str(t.get("assistant") or ""))):
                    when = ts or last
                    break
            if not when:
                return                                # 找不到原话：不记
            why = mood.feel(str(item.get("feeling") or ""), str(item.get("why") or ""), item.get("strength") or 1,
                            at=when, evidence=evidence, shows=str(item.get("shows") or ""))
            self.last_moods.append({"feeling": str(item.get("feeling") or "")[:16], "why": str(item.get("why") or "")[:80],
                                    "skipped": why, "t": time.time()})
        self.last_moods = self.last_moods[-20:]

    def _rhythm_hint(self) -> str:
        """他平时常在的钟点（rhythm.py）：定 follow_ups / 答应的事的 at 时挑他多半在的时候。看不出规律就不写。"""
        from .rhythm import Rhythm
        if self._rhythm is None:
            self._rhythm = Rhythm(self.chat_log)
        w = self._rhythm.windows()
        return f"\n  他平时常在的时候（按他来找远黛的时间算的）：{w}。at 尽量挑他多半在的时候。" if w else ""

    def _self_notes(self, data: dict, turns: list[dict], stamps: list[float], last: float,
                    active: list, user_text: str) -> list[dict]:
        """她自己说过的（selfhood.py）：依据必须是她自己的原话；改了主意的旧的那条收起来；答应的事做到了收起来。"""
        from .selfhood import CHANGED_MARK, DONE_MARK, MAX_NOTES, SELF_TYPES, is_promise
        her_text = "\n".join(str(t.get("assistant") or "") for t in turns)
        mine = {m.id: m for m in active if m.kind == SELF}
        added = []

        def her_when(evidence: str) -> float:
            for t, ts in zip(reversed(turns), reversed(stamps)):
                if ts and _quoted(evidence, str(t.get("assistant") or "")):
                    return ts
            return last

        for item in (data.get("self_notes") or [])[:MAX_NOTES]:
            if not isinstance(item, dict):
                continue
            content = " ".join(str(item.get("content") or "").split())
            evidence = str(item.get("evidence") or "").strip()
            label = SELF_TYPES.get(str(item.get("kind") or "").strip().lower(), SELF_TYPES["about"])
            # 只记她真说过的：原话在她的回答里找不到就不记（不替她编性格）
            if not content or not evidence or not _quoted(evidence, her_text):
                continue
            when = her_when(evidence)
            content = fix_relative_dates(content, evidence, when)       # “下周陪你弄”写成具体日子
            old = mine.get(str(item.get("replaces") or "").strip("[] "))
            msg, m = remember(self.memory, content, SELF, False, evidence, via="auto", created_at=when,
                              replaces=old.id if old else "", tags=[label])
            if m is None:
                continue
            if old is not None:                       # 改了主意：旧的保留，不再作数
                negate = getattr(self.memory, 'negate_for_replacement', None) or self.memory.negate
                negate(old.id, CHANGED_MARK + evidence[:120])
                mine.pop(old.id, None)
            added.append({"id": m.id, "content": m.content, "said_by_user": False, "kind": SELF})
            # 答应他、有具体时间的：到时候她主动提起（时间、次数、重复的把关在 Reminders.add_followup）
            at = str(item.get("at") or "").strip()
            rem = self.followups() if (self.followups is not None and at and label == SELF_TYPES["promise"]) else None
            if rem is not None:
                from .reminders import PROMISE
                why = rem.add_followup(m.content[:100], at, evidence[:200], by=PROMISE)
                self.last_followups.append({"what": m.content[:100], "at": at, "skipped": why, "t": time.time(),
                                            "promise": True})
                self.last_followups = self.last_followups[-20:]
        everything = user_text + "\n" + her_text
        for item in data.get("kept") or []:
            if not isinstance(item, dict):
                continue
            m = mine.get(str(item.get("memory_id") or "").strip("[] "))
            evidence = str(item.get("evidence") or "").strip()
            if m is not None and is_promise(m) and evidence and _quoted(evidence, everything):
                retire = getattr(self.memory, "retire", None) or self.memory.negate
                retire(m.id, DONE_MARK + evidence[:120])
                mine.pop(m.id, None)
                rem = self.followups() if self.followups is not None else None
                if rem is not None:                   # 定好到时候提起的，也不用提了
                    from .reminders import PROMISE
                    for x in rem.pending():
                        if x.get("by") == PROMISE and x["what"] == m.content[:100]:
                            rem.cancel(x["id"])
                self.last_kept.append({"memory_id": m.id, "content": m.content, "evidence": evidence[:200], "t": time.time()})
        self.last_kept = self.last_kept[-20:]
        return added


def _brief_turn(t: dict) -> dict:
    """记在 keeper.json 里的“上一轮”：下次整理时当作 #0 给模型看。"""
    out = {k: t[k] for k in ("t", "task_id", "status", "verdict", "model") if k in t}
    out["user"] = str(t.get("user") or "")[:MAX_CHARS_PER_TURN]
    out["assistant"] = str(t.get("assistant") or "")[:MAX_CHARS_PER_TURN]
    return out


def _turn_time(t: dict) -> float:
    try:
        return float(t.get("t") or 0)
    except (TypeError, ValueError):
        return 0.0


def _mergeable(memories) -> int:
    """会参与合并的在用记忆有几条（聊过的事不合并，不算）。"""
    return sum(1 for m in memories if m.status == ACTIVE and m.kind not in (EPISODE, SELF))


def _squash(s: str) -> str:
    return re.sub(r"[\s\W_]+", "", s.lower())


def _quoted(evidence: str, said: str) -> bool:
    """evidence 是不是用户真说过的话：原样出现，或九成以上的相邻两字都出现过（容忍标点、个别字的出入）。"""
    e, t = _squash(evidence), _squash(said)
    if not e:
        return False
    if e in t:
        return True
    grams = {e[i:i + 2] for i in range(len(e) - 1)}
    return bool(grams) and sum(g in t for g in grams) / len(grams) >= 0.9


def _explain(e: Exception) -> str:
    from .models import explain_error

    if isinstance(e, (ValueError, json.JSONDecodeError)):
        return f"模型的回复看不懂（{e}），下次再试"
    return explain_error(f"{type(e).__name__}: {e}")

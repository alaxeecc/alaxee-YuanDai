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

from .memory import ACTIVE, KINDS, LESSON, FileMemoryService, is_denied, negation_reason
from .memory_tools import correct, remember
from .usage import as_purpose

MAX_TURNS_PER_CALL = 12        # 一次最多整理几轮对话
MAX_CHARS_PER_TURN = 1500      # 每轮对话交给模型的字数上限（长回答截短）
RETRY_AFTER = 120              # 整理失败后至少隔多久再试（秒）
MAX_LESSONS = 2                # 一次整理最多学几条做事方法（宁缺毋滥）

PROMPT = """你是远黛的记忆整理员。下面是用户和远黛最近的几轮对话，以及远黛现在已有的长期记忆。
请找出**以后的对话还用得上的、关于用户本人的信息**，以及用户对已有记忆的**纠正**。

要记的：用户的喜好和习惯、对远黛说话/做事方式的要求、身份背景（职业、所在城市、在做的项目）、
身边重要的人和宠物、健康和饮食禁忌、长期计划和目标、重要的经历。
不要记的：一次性的任务内容和细节、远黛自己的回答内容、常识、闲聊客套、密码和各种 Key/Token、
已有记忆里已经有的（意思相同也算有）。
用户说已有某条记忆不对、变了、或让远黛忘掉它 → 放进 corrections（用已有记忆前面方括号里的编号）。
远黛猜的（用户没明说、你推测出来的）要把 said_by_user 设为 false；拿不准的就不要记。
“用户否定过的”那些，不要换个说法再提出来。

每条记忆用第三人称写成一句完整的话，例如“用户对花生过敏”“用户希望回答简短，先说结论”。
evidence 摘用户的原话（最关键的一句）。kind 取值：preference（喜好习惯/要求）、fact（关于用户的事实）、
event（经历）、plan（计划）、other。

另外看看远黛有没有**被用户纠正**：远黛下了结论、做了判断或假设、按某种理解去做了，
用户明确说不对、并说了真实情况或他的本意（例如“不是这样的，我的情况是……”“我说的意思是……”）。
有的话，替远黛总结她学到的做事方法，放进 lessons：
- lesson：一句话写清楚“什么情况下 → 以后怎么做”，要能用到以后类似的情况上（关于用户的事实本身照常放进 memories，
  这里写的是做法），可以在括号里注明这次错在哪。例如“用户说‘晚点’一般指晚上 9 点以后，约时间时按这个理解（这次当成了下午）”
  “用户问‘多少钱’时要的是含税的总价，回答价格先给总价”。
- evidence：用户纠正远黛时的原话（必须是对话里用户说过的话）。
- 只在用户**明确**纠正时才写；用户只是补充信息、换了话题、语气不满但没说哪里不对，都不算。拿不准就不写。
- 已有记忆里“学到的”已经有同样意思的，不要再写；最多写 {max_lessons} 条。

只输出一个 JSON 对象，不要输出其他文字：
{{"memories": [{{"content": "...", "kind": "preference", "said_by_user": true, "evidence": "..."}}],
 "corrections": [{{"memory_id": "m...", "reason": "用户的原话", "new_content": "正确的说法（只是让忘掉就留空）"}}],
 "lessons": [{{"lesson": "...", "evidence": "用户纠正时的原话"}}]}}
没有要记的就输出 {{"memories": [], "corrections": [], "lessons": []}}。

## 已有的长期记忆
{active}

## 用户否定过的（不要再提出）
{denied}

## 最近的对话
{turns}"""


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
                 busy: Callable[[], bool] = lambda: False, delay: float = 20.0):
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
            self._timer = threading.Timer(self.delay, self._on_timer)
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
    def process_pending(self) -> dict:
        """整理所有还没整理的对话（每次最多 MAX_TURNS_PER_CALL 轮一批）。返回这次的结果。"""
        if not self._lock.acquire(blocking=False):
            return {"ok": False, "error": "正在整理中", "added": [], "corrected": []}
        self.running = True
        try:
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
            count = sum(1 for m in self.memory.list_all() if m.status == ACTIVE)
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
        st.update(merge_count=sum(1 for m in self.memory.list_all() if m.status == ACTIVE),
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
        active = [m for m in memories if m.status == ACTIVE]
        denied = [m for m in memories if is_denied(m)][-30:]

        def line(m, why=""):
            who = "，远黛猜的" if m.source == "agent_inferred" else ""
            return f"- [{m.id}]（{KINDS.get(m.kind, '其他')}{who}）{m.content}" + (f"（用户说：{why}）" if why else "")

        def clip(s: str) -> str:
            s = str(s or "")
            return s if len(s) <= MAX_CHARS_PER_TURN else s[:MAX_CHARS_PER_TURN] + "…（后面省略）"

        text = "\n\n".join(f"用户：{clip(t.get('user'))}\n远黛：{clip(t.get('assistant'))}" for t in turns)
        prompt = PROMPT.format(
            active="\n".join(line(m) for m in active[-150:]) or "（还没有）",
            denied="\n".join(line(m, negation_reason(m)) for m in denied) or "（没有）",
            turns=text, max_lessons=MAX_LESSONS,
        )
        llm = self.llm_getter()
        resp = as_purpose("整理记忆", lambda: llm.chat([{"role": "user", "content": prompt}], None))
        data = _parse_json(resp.get("content") or "")

        added, corrected = [], []
        user_text = "\n".join(str(t.get("user") or "") for t in turns)
        for c in data.get("corrections") or []:
            if not isinstance(c, dict) or not c.get("memory_id"):
                continue
            msg, new = correct(self.memory, str(c["memory_id"]), str(c.get("reason") or ""),
                               str(c.get("new_content") or ""), via="auto")
            if not msg.startswith("错误"):
                corrected.append({"id": str(c["memory_id"]).strip("[] "), "reason": str(c.get("reason") or ""),
                                  "new": new.content if new else ""})
        for item in data.get("memories") or []:
            if not isinstance(item, dict) or not str(item.get("content") or "").strip():
                continue
            said = item.get("said_by_user", True) is not False
            evidence = str(item.get("evidence") or "")
            # 模型说“用户说的”，但给的原话在对话里找不到 → 按“远黛猜的”记，不冒充用户的话
            if said and not _quoted(evidence, user_text):
                said = False
            msg, m = remember(self.memory, str(item["content"]), str(item.get("kind") or "other"), said,
                              evidence, via="auto")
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
            if not lesson or not _quoted(evidence, user_text):
                continue
            msg, m = remember(self.memory, lesson, LESSON, False, evidence, via="auto")
            if m is not None:
                learned += 1
                added.append({"id": m.id, "content": m.content, "said_by_user": False, "kind": LESSON})
        return added, corrected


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

"""远黛在对话里用的记忆工具：记住一件事、纠正/否定一条记忆。

和 PI 的规则一致（docs/MEMORY.md）：不删除，纠正 = 否定旧的 + 记下新的（replaces 指向旧的）；
以新的为准；他说明过正确答案的，她猜的不能推翻（只否定、没说正确的可以再猜）；“用户说的”和“远黛猜的”分开记。
"""
from __future__ import annotations

import json
import re
import time
from pathlib import Path
from typing import Any, Callable

from . import memory_trial
from .memory import (NOT_ABOUT_HIM, as_him, in_ranges, past_ranges, strip_dates, KINDS, LESSON, EPISODE, TOOL_KINDS, ACTIVE, NEGATED, DeniedGuess, is_denied, stated_near, FileMemoryService, Memory,
                     negation_reason, rank_memories, day_label, _tokenize, warehouse_candidates, normalize)
from .tools import Tool, ToolRegistry

# 不该进长期记忆的东西：密码、各种 Key / Token（PI 契约 §2.1）
_SECRET = re.compile(
    r"(sk-[A-Za-z0-9_\-]{12,}|AKIA[0-9A-Z]{12,}|ghp_[A-Za-z0-9]{20,}|xox[abp]-[A-Za-z0-9\-]{10,}"
    r"|ibk_[A-Za-z0-9]{16,}|ibssh_[A-Za-z0-9]{12,}|github_pat_[A-Za-z0-9_]{20,}|hf_[A-Za-z0-9]{20,}|glpat-[A-Za-z0-9_\-]{16,}"
    r"|eyJ[A-Za-z0-9_\-]{20,}\.[A-Za-z0-9_\-]{10,}|-----BEGIN [A-Z ]*PRIVATE KEY"
    r"|(密码|口令|password|passwd|api[ _-]?key|token|secret)\s*(是|为|[:：=])\s*\S{4,})",
    re.I,
)


# 按整句核对模型截取的引文，避免丢掉说话人和紧随其后的撤回。
_REPORTED = re.compile(r"(?:同事|朋友|老师|老板|客户|家人|室友|他|她|别人|小[\u4e00-\u9fff])(?:刚才|刚刚|曾经|跟我|对我)?(?:说|提到|要求|原话|写道|告诉我)|代.{1,6}问|替.{1,6}问|假如|假设|举个例子|转述|台词")
_JOKE = re.compile(r"(?:^|[，,。！!；;：:\s])(?:哈哈+[，, ]*)?(?:(?:刚才|刚刚|上面|前面)(?:那句|说的)?话?)?(?:我)?(?:只是|是)?(?:逗你(?:玩)?的|开个?玩笑的?|说着玩的?|别当真)[啊呀啦呢。！!\s]*(?:$|[，,；;：:])")
_RESET = re.compile(r"(?:说真的|认真地说|我(?:是)?认真的|我不是开玩笑的|不开玩笑了|[，,](?:但|不过|可是)是?)[：:，, ]*")


def is_joke(text: str) -> bool:
    """这句是否只撤回紧邻的原话；显式转述、假设或询问含义仍按各自规则处理。"""
    return bool(_JOKE.fullmatch(text.strip())) and not _REPORTED.search(text)


def evidence_issue(messages: list[str], quote: str) -> str:
    from .memory import normalize
    key = normalize(quote)
    if not key:
        return "原话为空，待核实" if memory_trial.enabled("A2") else "缺少原话"
    for index in reversed(range(len(messages))):
        text = messages[index]
        if key not in normalize(text):
            continue
        # 仅检查引文所在的表达。明确转回本人意见后，前面的转述不再管后面。
        parts = _RESET.split(text)
        scope = next((part for part in reversed(parts) if key in normalize(part)), text)
        if _REPORTED.search(scope):
            return "转述或假设"
        if _JOKE.search(scope) or (index + 1 < len(messages) and _JOKE.fullmatch(messages[index + 1].strip())):
            return "玩笑或已撤回"
        if memory_trial.enabled("A2"):
            following = messages[index + 1] if index + 1 < len(messages) else ""
            if memory_trial.uncertain(scope, key, following):
                return "原话范围或意图待核实"
        return ""
    if memory_trial.enabled("A2") and not memory_trial.paraphrase(messages, quote):
        return "原话不符，待核实"
    return "缺少原话"


def looks_secret(text: str) -> bool:
    return bool(_SECRET.search(text or ""))


def remember(memory: FileMemoryService, content: str, kind: str = "other", said_by_user: bool = True,
             evidence: str = "", via: str = "agent", replaces: str = "",
             created_at: float = 0.0, tags: list[str] | None = None) -> tuple[str, Memory | None]:
    """记下一条。返回 (给模型/日志看的结果, 新记忆或 None)。
    created_at：这件事是什么时候说的（自动整理按那轮聊天的时间记；不给就是现在）。"""
    content = " ".join(str(content or "").split())
    if not content:
        return "错误：content 不能为空", None
    if len(content) > 300:
        return "错误：一条记忆写成一句话（300 字以内），多件事请分开记", None
    if looks_secret(content) or looks_secret(evidence):
        return "没有记：里面像是密码或密钥，这类内容不进长期记忆。网站账号密码用 save_login 存进他的云端密码本。", None
    kind = kind if kind in KINDS else "other"
    if memory_trial.enabled("A2") and via in ("auto", "agent") and kind not in NOT_ABOUT_HIM and not replaces:
        name = memory_trial.project(evidence)
        if name and memory_trial.project(content) != name:
            return memory_trial.hold("候选缺少原话中的项目限定"), None
        if memory_trial.quantity_conflict([evidence], content):
            return memory_trial.hold("数量或对应对象与原话不符"), None
        if evidence and memory_trial.conflict([evidence], content):
            return memory_trial.hold("原话与候选的条件或否定不一致"), None
    if kind == LESSON:
        said_by_user = False      # 学到的方法是她自己总结的；用户的原话放在 evidence
        if not str(evidence or "").strip():
            return "错误：学到的做事方法要附上用户纠正你时的原话（evidence）", None
    m = Memory(content=content, kind=kind,
               source="user_stated" if said_by_user else "agent_inferred",
               evidence=str(evidence or "")[:300], via=via, replaces=replaces, created_at=float(created_at or 0),
               tags=list(tags or []))
    try:
        saved = memory.add_checked(m)
    except DeniedGuess as e:
        return f"没有记：{e}。", None
    if saved is None:
        return "这条已经记着了，不用重复记。", None
    return f"已记住 [{saved.id}]：{saved.content}", saved


def remember_tool(memory: FileMemoryService, content: str, kind: str = "other", said_by_user: bool = True,
                  evidence: str = "", checked: bool = False, meaning=None) -> str:
    """对话里她调用 remember。她猜的先和他亲口说过的对一下（12-05 他：“如果我已经说明了，她肯定不能自己猜一个把我推翻”）：
    云端只认得一字不差的，换个说法的冲突要靠意思判断——找出他说过的、可能是同一件事的给她看，让她自己判断，不多花一次模型调用。"""
    if not said_by_user and kind not in NOT_ABOUT_HIM and not checked:
        try:
            near = stated_near(memory.list_all(), " ".join(str(content or "").split()), meaning)
        except Exception:  # noqa: BLE001 — 对不了就照常记（云端还会查一字不差的）
            near = []
        if near:
            lines = "\n".join(f"- [{m.id}] {m.content}" for m in near)
            return as_him("先没记：他亲口说过这些，可能和你这条说的是同一件事：\n" + lines
                          + "\n你这条和他说的对不上的话，以他说的为准，不要记。说的是另一件事、不冲突，再调用一次 remember，带上 checked=true。")
    return remember(memory, content, kind, said_by_user, evidence)[0]


def _correct_reason(value: Any) -> str:
    return " ".join(str(value or "").split())[:200] or "用户说这条不对"


def correct(memory: FileMemoryService, memory_id: str, reason: str, new_content: str = "",
            kind: str = "", evidence: str = "", via: str = "agent", created_at: float = 0.0) -> tuple[str, Memory | None]:
    """否定一条记忆（保留原文），可选地记下正确的说法。"""
    old = memory.get(str(memory_id or "").strip().strip("[]"))
    if old is None:
        return f"错误：没有编号为 {memory_id} 的记忆", None
    reason = _correct_reason(reason)
    replacement = " ".join(str(new_content or "").split())
    if looks_secret(reason) or looks_secret(evidence) or looks_secret(replacement) or len(replacement) > 300:
        return "错误：请去掉敏感信息，并把新说法控制在 300 字以内", None
    if replacement and not re.search(r"[^\W_]", replacement):
        return "错误：新说法缺少正文", None
    if memory_trial.enabled("A2") and via in ("auto", "agent"):
        name = memory_trial.project(old.content) or memory_trial.project(old.evidence)
        if name and (name not in reason or (replacement and name != memory_trial.project(replacement))):
            return memory_trial.hold("更正的项目范围待核实"), None
        if not replacement and memory_trial.unsafe_withdrawal(old.content, evidence or reason):
            return memory_trial.hold("撤回的仓区或数量待核实"), None
        if replacement and memory_trial.quantity_conflict([evidence or reason], replacement, old=old.content):
            return memory_trial.hold("更正的数量或对应对象待核实"), None
        if replacement and memory_trial.conflict([evidence or reason], replacement):
            return memory_trial.hold("更正与原话的条件或否定不一致"), None
    if replacement:
        negate = getattr(memory, 'negate_for_replacement', None) or memory.negate
    else:
        # 对话里只说“这条不对”就是用户撤回；不能把它写成无意图事件，防止被系统让位规则吞掉。
        negate = getattr(memory, 'withdraw', None) or memory.negate
    if old.status == ACTIVE and not negate(old.id, reason):
        return "错误：原记忆已变化，请先重新读取", None
    msg = f"已否定 [{old.id}]：{old.content}（原文保留，用户可以在记忆页撤回）"
    new = None
    if str(new_content or "").strip():
        # 纠正来自用户的话，所以新的说法算“用户说的”
        res, new = remember(memory, new_content, kind or old.kind or "other", True,
                            evidence or reason, via=via, replaces=old.id, created_at=created_at)
        msg += "；" + res
    return msg, new


def memory_action_snapshot(memory: FileMemoryService) -> list[Memory] | None:
    """读取本地记忆的可比较快照，不改变旧 Memory 文件形状。"""
    try:
        return memory.list_all()
    except Exception:  # noqa: BLE001 — 证据读不出时不能把动作说成已生效
        return None


def _memory_id(value: Any) -> str:
    return str(value or "").strip().strip("[]")


def _memory_text(value: Any) -> str:
    return normalize(" ".join(str(value or "").split()))


def _memory_matches(rows: list[Memory], content: Any) -> list[Memory]:
    key = _memory_text(content)
    return [m for m in rows if key and _memory_text(m.content) == key]


def _replacement(rows: list[Memory], old: Memory, content: Any) -> Memory | None:
    key = _memory_text(content)
    linked = next((m for m in rows if m.status == ACTIVE and m.replaces == old.id
                   and key and _memory_text(m.content) == key), None)
    if linked is not None:
        return linked
    if old.status != NEGATED:
        return None
    # 旧记忆已经撤回时，本地已有同样的有效新说法也足以证明动作已经落地。
    # 兼容手动写入或旧版本没有保存 replaces 的记忆，不要求新记录必须带链接。
    return next((m for m in rows if m.status == ACTIVE and key and _memory_text(m.content) == key), None)


def _reason_recorded(old: Memory, reason: Any) -> bool:
    key = _memory_text(_correct_reason(reason))
    return bool(key and any(_memory_text(e.get("reason")) == key for e in old.events if isinstance(e, dict)))


def _correct_failure_signal(text: str, old: Memory | None) -> bool:
    """只识别 correct() 的结构化失败段，避免把记忆正文里的词当失败。"""
    if text.startswith("错误："):
        return True
    if old is None:
        return False
    prefix = f"已否定 [{old.id}]：{old.content}（原文保留，用户可以在记忆页撤回）"
    if not text.startswith(prefix):
        return False
    tail = text[len(prefix):]
    return tail.startswith(("；错误：", "；没有记：", "；先没记"))


def memory_action_receipt(memory: FileMemoryService, name: str, args: dict, result: str = "",
                          before: list[Memory] | None = None, status_hint: str = "") -> dict:
    """把记忆工具结果收成短证据和状态，供 ToolResult 与恢复核对复用。

    这里只返回编号、状态和动作摘要，不复制工具原文，也不写第二份记忆。
    ``result`` 为空时表示恢复核对，只依据当前本地记忆判断。
    """
    after = memory_action_snapshot(memory)
    receipt = {"status": "unknown", "memory_ids": [], "effect": "unknown", "operation": name}
    if after is None:
        receipt["effect"] = "memory_unreadable"
        return receipt
    explicit_failure = status_hint == "failed"

    if name == "remember":
        matches = _memory_matches(after, args.get("content"))
        active = next((m for m in matches if m.status == ACTIVE), None)
        before_ids = {m.id for m in before} if before is not None else set()
        if active is not None:
            receipt["memory_ids"] = [active.id]
        text = str(result or "")
        if explicit_failure or text.startswith(("错误", "没有记", "先没记")):
            receipt["status"] = "failed"
            receipt["effect"] = "unchanged"
        elif result:
            if active is not None and text.startswith(("已记住", "这条已经记着")):
                receipt["status"] = "succeeded"
                receipt["effect"] = "already_present" if active.id in before_ids else "added"
        elif active is not None:
            receipt["status"] = "succeeded"
            receipt["effect"] = "already_present"
        return receipt

    if name == "correct_memory":
        old_id = _memory_id(args.get("memory_id"))
        old = next((m for m in after if m.id == old_id), None)
        replacement = _replacement(after, old, args.get("new_content")) if old is not None else None
        if old is not None:
            receipt["memory_ids"].append(old.id)
        if replacement is not None:
            receipt["memory_ids"].append(replacement.id)
        text = str(result or "")
        failure = explicit_failure or _correct_failure_signal(text, old)
        has_new = bool(str(args.get("new_content") or "").strip())
        if old is None:
            receipt["status"] = "failed" if not result or failure else "unknown"
            receipt["effect"] = "missing_target"
        elif old.status == NEGATED and ((not has_new and _reason_recorded(old, args.get("reason")))
                                        or (has_new and replacement is not None)):
            receipt["status"] = "succeeded"
            receipt["effect"] = "replaced" if replacement is not None else "negated"
        elif failure:
            receipt["status"] = "failed"
            receipt["effect"] = "partial" if old.status == NEGATED else "unchanged"
        return receipt

    return receipt


SEARCH_LIMIT = 8


def search(memory: FileMemoryService, query: str, meaning=None, limit: int = SEARCH_LIMIT,
           on_found: Callable[[list[str]], Any] | None = None) -> str:
    """在全部长期记忆里找和 query 相关的（关键词 + 意思）。否定过的也列出来，但写明不再成立。"""
    query = " ".join(str(query or "").split())
    if not query:
        return "错误：query 不能为空"
    try:
        all_mem = memory.list_all()
    except Exception as e:  # noqa: BLE001
        return f"错误：记忆读不出来：{type(e).__name__}"
    from .memory_cues import annotate
    if memory_trial.enabled("D2"):
        all_mem = memory_trial.scoped(all_mem, query)
    candidates = warehouse_candidates(all_mem, query)
    annotate(candidates, getattr(memory, "cues", None))      # 后台模型补的“什么时候用得上”也算进关键词
    # 有效的和否定过的一起排：否定过的只有排进前几名才列出来（提醒“这条不再成立”）
    ranked, method = rank_memories(candidates, query, meaning)
    top = [m for m, score in ranked if score > 0][:limit]
    hits = [m for m in top if m.status == ACTIVE]
    denied = [m for m in top if is_denied(m)][:3]
    if method == "keyword":
        why = ""
        if meaning is not None and getattr(meaning, "enabled", False) and getattr(meaning, "error", ""):
            why = f"（按意思找暂时不可用：{meaning.error[:80]}；这次只按关键词）"
        elif meaning is None or not getattr(meaning, "enabled", False):
            why = "（只按关键词找：没有开启按意思找，换个说法、换个词再试也可以）"
    else:
        why = "（按意思 + 关键词找，按相关程度排，不一定每条都相关）"
    if not hits and not denied:
        total = sum(m.status == ACTIVE for m in all_mem)
        return f"没有找到和“{query}”相关的记忆{why}。共 {total} 条有效记忆。"
    if on_found is not None and hits:
        try:            # 提示里没放、她得自己找的：常找的以后就常记着（memory_core）。只算最相关的前两条
            on_found([m.id for m in hits[:2] if m.kind not in NOT_ABOUT_HIM])
        except Exception:  # noqa: BLE001
            pass
    lines = [f"和“{query}”最相关的记忆{why}："]
    for m in hits:
        ts = time.strftime("%Y-%m-%d", time.localtime(m.created_at)) if m.created_at else "?"
        if m.kind == EPISODE:
            ts = day_label(m.created_at) if m.created_at else "?"
        origin = "，远黛猜的" if m.source == "agent_inferred" and m.kind not in NOT_ABOUT_HIM else ""
        lines.append(f"- [{m.id}] ({ts}，{KINDS.get(m.kind, '其他')}{origin}) {m.content}")
    if denied:
        lines.append("用户否定过的（不再成立，不要据此回答）：")
        lines += [f"- [{m.id}] {m.content}（用户说：{negation_reason(m) or '不对'}）" for m in denied]
    return as_him("\n".join(lines))          # 以前记的“用户……”：给她看时写成“他”


CHAT_HITS = 6               # search_chats 最多返回几轮
CHAT_CLIP = 400             # 每轮的用户话 / 远黛的话最多给多少字
CHAT_SCAN_MAX = 20000       # 最多看最近多少轮（聊天记录很长时也要快）


def read_chat_log(path: Path, max_turns: int = CHAT_SCAN_MAX) -> list[dict]:
    """对话日志 data/memory/chat_history.jsonl → [{t, user, assistant}]（最近 max_turns 轮，坏行跳过）。"""
    out: list[dict] = []
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            for raw in f:
                try:
                    rec = json.loads(raw)
                except json.JSONDecodeError:
                    continue
                if isinstance(rec, dict) and rec.get("user"):
                    out.append(rec)
    except OSError:
        return []
    return out[-max_turns:]


DAY_HITS = 12               # 只说了哪天（“上周三聊了什么”）：最多给那几天的几轮
DAY_CLIP = 160
# 说了哪天时，剩下的这些词不算关键词（“上周三我们聊了什么” → 只剩日子）
_FILLER = re.compile(r"我们|咱们|聊了|聊过|聊的|聊天|说了|说过|说的|讲了|讲的|提过|提到|什么|啥|那个|那天|那次|时候|一下|哪些|"
                     r"记得|还记得|吗|呢|吧|了|的|过|跟|和|在|是|都|有|没有|你|我|他|她")


def search_chats(path: Path, query: str, limit: int = CHAT_HITS, now: float | None = None) -> str:
    """在以前的聊天原文里找（关键词：中文按两个字一组）。长期记忆只记“以后用得上的”，
    她自己说过的话、给过的具体建议、哪天聊的什么，原文都在这里。
    说了哪天的（“上周三”“9月5号”“昨天”“上个月”，按 now 算）：只在那几天里找；只有日子没有别的词，就给那几天聊的。"""
    query = " ".join(str(query or "").split())
    if not query:
        return "错误：query 不能为空"
    now = time.time() if now is None else now
    ranges = past_ranges(query, now)
    turns = read_chat_log(path)
    if ranges:
        days = "、".join(w for _s, _e, w in ranges)
        turns = [r for r in turns if r.get("t") and in_ranges(float(r["t"]), ranges)]
        if not turns:
            return f"{days}没有聊天记录（看的是 " + "、".join(
                s.isoformat() if s == e else f"{s.isoformat()} 到 {e.isoformat()}" for s, e, _w in ranges) + "）。"
        words = _tokenize(_FILLER.sub(" ", strip_dates(query, now)))
        if not words or not any(any(w in (str(r.get("user") or "") + str(r.get("assistant") or "")).lower()
                                    for w in words) for r in turns):
            return _day_turns(turns, days)
    else:
        words = _tokenize(query)
    if not words:
        return f"没有找到和“{query}”有关的聊天：换几个具体的词再试（比如书名、地名、人名）。"
    scored = []
    for i, r in enumerate(turns):
        text = (str(r.get("user") or "") + " " + str(r.get("assistant") or "")).lower()
        hit = sum(1 for w in words if w in text)          # 对上的词越多越相关
        if hit:
            scored.append((hit, i))
    if not scored:
        return f"以前的聊天里没有找到和“{query}”有关的内容（共看了 {len(turns)} 轮）。"
    best = sorted(scored, key=lambda x: (-x[0], -x[1]))[:limit]

    def clip(s: str) -> str:
        s = " ".join(str(s or "").split())
        return s if len(s) <= CHAT_CLIP else s[:CHAT_CLIP] + "…"

    lines = [f"和“{query}”有关的以前的聊天（按时间排，最多 {limit} 轮）："]
    for _, i in sorted(best, key=lambda x: x[1]):
        r = turns[i]
        when = day_label(float(r["t"]), with_time=True) if r.get("t") else "?"
        lines.append(f"[{when}]\n  他：{clip(r.get('user'))}\n  远黛：{clip(r.get('assistant'))}")
    return "\n".join(lines)


def _day_turns(turns: list[dict], days: str) -> str:
    """那几天聊的（按时间）：太多时留开头和结尾，中间说一声省略了几轮。"""
    def clip(s: str) -> str:
        s = " ".join(str(s or "").split())
        return s if len(s) <= DAY_CLIP else s[:DAY_CLIP] + "…"
    shown = turns if len(turns) <= DAY_HITS else turns[:DAY_HITS // 2] + [None] + turns[-DAY_HITS // 2:]
    lines = [f"{days}的聊天（共 {len(turns)} 轮，按时间排）："]
    for r in shown:
        if r is None:
            lines.append(f"……（中间还有 {len(turns) - DAY_HITS} 轮，要找具体的事带上关键词再查）")
            continue
        lines.append(f"[{day_label(float(r['t']), with_time=True)}]\n  他：{clip(r.get('user'))}\n  远黛：{clip(r.get('assistant'))}")
    return "\n".join(lines)


def register_memory_tools(registry: ToolRegistry, memory: FileMemoryService, meaning=None,
                          chat_log: Path | None = None, on_found: Callable[[list[str]], Any] | None = None,
                          clock: Callable[[], float] = time.time) -> None:
    """meaning：向量服务（MeaningIndex），或返回它的函数（设置里换了服务时取到新的）。
    chat_log：对话日志，给了就注册 search_chats（在以前的聊天原文里找）。"""
    kinds = list(TOOL_KINDS)
    if chat_log is not None:
        registry.register(Tool(
            name="search_chats",
            when_to_use="想起以前聊过什么、核对他说过什么时",
            description=(
                "在你和用户以前的聊天原文里找（跨对话，带日期）。用户问起以前聊过的内容——你说过什么、推荐过什么、"
                "他当时怎么说、哪天聊的——而长期记忆和“以前聊过的事”里没有或不够具体时，用这个查原话再回答。"
                "按关键词找：用具体的词（书名、地名、人名、事情），不要整句话。"
                "问的是哪天聊了什么，就把日子写进去（“上周三”“9月5号”“昨天”“上个月 日语”），会只看那几天。"
            ),
            parameters={
                "type": "object",
                "properties": {"query": {"type": "string", "description": "要找的事的几个关键词，可以带日子，例如“日语 入门书”“上周三”“昨天 电影”"}},
                "required": ["query"],
            },
            fn=lambda query="": search_chats(chat_log, query, now=clock()),
            read_only=True,
            bookkeeping=True,
        ))
    registry.register(Tool(
        name="search_memory",
        when_to_use="关于他本人的事系统提示里没有时",
        description=(
            "在全部长期记忆里找（按意思和关键词）。提示里只放了和他这句话最相关的一部分，做到一半用得上的常常不在里面。"
            "该找：他问以前说过的事而提示里没有；要替他填表、注册、发出去、花钱、换平台之前，找他的资料和立过的规矩"
            "（query 写“小红书 发帖”“报销 发票抬头”这样的事和地方，不写“用户的信息”）。"
            "不用找：提示里已经有的；纯闲聊；刚找过同一件事。找不到就照实说不记得，别编。"
        ),
        parameters={
            "type": "object",
            "properties": {"query": {"type": "string", "description": "要找的事，用一句话或几个词描述，例如“用户的宠物”"}},
            "required": ["query"],
        },
        fn=lambda query="": search(memory, query, meaning() if callable(meaning) else meaning, on_found=on_found),
        read_only=True,
        bookkeeping=True,
    ))
    registry.register(Tool(
        name="remember",
        when_to_use="他说了以后用得上的事（忘掉/变更用 correct_memory）",
        description=(
            "把关于用户的一件事记进长期记忆（换了新对话、重启以后也记得）。在这些时候用："
            "用户明确让你记住；或者用户说出以后还用得上的个人信息——喜好和习惯、身份背景、"
            "身边重要的人和宠物、健康禁忌、长期计划、对你的要求。"
            "不要记：一次性的任务细节、你自己的推理过程、密码和各种 Key。"
            "用第三人称写成一句完整的话，例如“用户对花生过敏”“用户希望回答简短，先说结论”。"
            "系统提示里已经有的记忆不用重复记；要改一条已有的记忆用 correct_memory。"
            "你猜的（said_by_user=false）不能推翻他亲口说过的；他只否定过、没说正确的是什么，有了新依据可以再猜。"
            "用户纠正了你下的结论、判断或做法（“不是这样的，我的情况是……”）时，除了记下事实，"
            "也可以用 kind=lesson 记一条你学到的做事方法：写清楚“什么情况下 → 以后怎么做”，"
            "要能用到类似的情况上，不要只复述这次的事实，例如“用户说‘晚点’一般指晚上 9 点以后，约时间按这个理解”。"
        ),
        parameters={
            "type": "object",
            "properties": {
                "content": {"type": "string", "description": "要记住的事，一句完整的话"},
                "kind": {"type": "string", "enum": kinds,
                         "description": "preference=喜好习惯/对你的要求，fact=关于他的事实，event=经历，plan=计划，"
                                        "lesson=被用户纠正后学到的做事方法，other=其他"},
                "said_by_user": {"type": "boolean",
                                 "description": "true=用户亲口说的；false=你从对话里推测的（只当参考）"},
                "evidence": {"type": "string", "description": "依据：用户的原话（摘最关键的一句）"},
                "checked": {"type": "boolean",
                            "description": "只在上次 remember 回复“先没记”、你对照过他说的、确认不冲突时填 true"},
            },
            "required": ["content", "kind", "said_by_user", "evidence"],
        },
        fn=lambda content, kind="other", said_by_user=True, evidence="", checked=False: remember_tool(
            memory, content, kind, bool(said_by_user), evidence, bool(checked), meaning() if callable(meaning) else meaning),
        bookkeeping=True,
    ))
    registry.register(Tool(
        name="correct_memory",
        when_to_use="记忆不对、变了、或他说忘掉时",
        description=(
            "用户说某条记忆不对、已经变了、或者让你忘掉它时用：把那条记忆标为“已否定”"
            "（原文保留，不再作为依据，用户可以撤回），如果用户给了正确的说法，同时记下新的。"
            "memory_id 是系统提示里记忆前面方括号中的编号。"
        ),
        parameters={
            "type": "object",
            "properties": {
                "memory_id": {"type": "string", "description": "要否定的记忆编号，例如 m1731800000000"},
                "reason": {"type": "string", "description": "引用用户本轮说明变更的原话，保留条件和说话人"},
                "new_content": {"type": "string", "description": "正确的说法（一句完整的话）；用户只是让你忘掉时留空"},
                "kind": {"type": "string", "enum": kinds, "description": "新说法的类别，留空则沿用旧的"},
            },
            "required": ["memory_id", "reason"],
        },
        fn=lambda memory_id, reason="", new_content="", kind="": correct(
            memory, memory_id, reason, new_content, kind)[0],
        bookkeeping=True,
    ))

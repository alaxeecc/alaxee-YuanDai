"""长任务的上下文管理：任务不限步数，工具结果越积越多，迟早超过模型能读的长度，任务就会失败。

做法（不调用模型，不改任务记录）：
- 任务记录（检查点、检查员看的）一直是完整的；只有**发给模型的那一份**会把较早的大段工具结果剪短：
  留开头和结尾，中间写明省略了多少、需要时重新读或重新运行。较早的调用参数里很长的文字（例如 write_file 的整段内容）也剪短。
- 不剪：系统提示、用户的话、技能说明（她要照着做）、计划、最后两条；最近几条尽量不剪（剪了别的还是超才剪）。
- 剪到哪里只往后挪、不往回挪，而且一次剪到预算的六成左右：下次超了才再挪。这样发给模型的开头大部分时候和上一次一样，
  本机模型、云端服务的缓存都能接着用（每一步都重剪的话，缓存次次都对不上，反而更慢更贵）。

分段做（2026-12-03，PLAN“长任务越做越贵”）：上面只剪掉每条结果的中间，100 多步的任务光剩下的头尾就有十几万字，
每一步都要整份发一遍。云端记录：12-01 一个 130 步的任务，估算一共读了上千万字。现在：
- 发出去的超过“一段”的长度（预算的 SEGMENT_SHARE）时，**把较早的步骤收成一份摘要**：每一步一行（调了什么、结果的头一句），
  她用 task_note 记下的笔记、最近一次的计划、加载过的技能说明、中间他补充的话原文保留；最近的步骤原样留着，
  留到半段长（FOLD_KEEP，至少最近一步）。摘要接在他这次的话后面；以前的对话、系统提示不动；程序当时给她的提示不留。
- 原始结果不在发出去的那份里了：要细节就重新读、重新打开（任务记录本身还是完整的）。所以做长任务时，查到以后要用的
  （网址、数字、结论、做到哪了）先用 task_note 记下来（planning.py 里的工具）。
- 收到哪里也只往后挪；收完没收的只剩半段，要再长出半段才再收，两次收之间开头不变，缓存照样能用。
  收完还超预算（最近几步特别大），再按上面的办法剪。

原文一个字不丢（2026-12-04，recall.py）：12-04 云端，她读完 5 个 README 正要改回答，这一份刚好超了“一段”，
5 份原文被收成 5 行，她是看着 5 行摘要重写的回答——原文明明在任务记录里，她却读不到。现在：
- 每个工具结果有步号；剪短、收摘要的地方写着步号和原文多长，task_recall(step=…) 一字不差取回（不用重新上网读）。
- 最近一轮工具调用和它的结果永远不收（她正要用它们回答）；云端模型到预算的 SEGMENT_SHARE_CLOUD（75%）才收，
  本机模型读得慢，还是 40%。
"""
from __future__ import annotations

import json
import re

from .recall import RECALL_TOOL, steps as _steps
from .skills import SKILL_TAG

KEEP_RECENT = 8            # 最近这么多条消息尽量不剪（剪了别的还超才剪）
KEEP_MIN = 2               # 最后这么多条怎么都不剪
TARGET = 0.6               # 超了预算就剪到预算的这么多
TOOL_HEAD, TOOL_TAIL = 500, 300
ARG_KEEP = 300
DEFAULT_CLOUD = 160_000    # 字符；云端模型一般能读 128k token 以上，留出系统提示和回答的余量
DEFAULT_LOCAL = 48_000     # 本机模型常开 16k–32k token 的上下文，而且读长开头很慢
SEGMENT_SHARE = 0.4        # 发出去的超过预算的这么多：把较早的步骤收成摘要（分段做）——本机模型
SEGMENT_SHARE_CLOUD = 0.75 # 云端模型（读得快、有缓存）：到 75% 才收（dsh-world 也是 75%），读资料时少收几次
FOLD_KEEP = 0.5            # 收的时候最近的步骤原样留着，留到一段长度的这么多（至少最近一步）
STEP_LINES = 80            # 摘要里最多列多少步（更早的只数一下各用了几次）
STEP_CHARS = 110           # 每步结果留多少字
NOTE_TOOL = "task_note"    # 她记任务笔记的工具（planning.py）；收成摘要时笔记原文保留
PLAN_TOOL = "update_plan"
ADDED_MARK = "【他刚补充】"  # agent.ADDED_NOTE 的开头：做的过程中他补充的话，收的时候原文留着


# 远黛自己的本机大脑按实测读的速度给的上限（local_brain.context_chars；None = 按默认）
local_budget = None


def default_budget(llm) -> int:
    if not getattr(llm, "local", False):
        return DEFAULT_CLOUD
    if local_budget is not None and getattr(getattr(llm, "settings", None), "model", "") == "yuandai-brain":
        try:
            cap = local_budget()
        except Exception:  # noqa: BLE001
            cap = None
        if cap:
            return min(DEFAULT_LOCAL, int(cap))       # 读得慢的电脑：少带点，新读一遍不用好几分钟
    return DEFAULT_LOCAL


def default_share(llm) -> float:
    return SEGMENT_SHARE if getattr(llm, "local", False) else SEGMENT_SHARE_CLOUD


def ids_of(messages: list[dict]) -> dict[str, int]:
    """tool_call_id → 步号（recall.steps 的号，task_recall 用同一个号取回原文）。"""
    return {s["id"]: s["n"] for s in _steps(messages) if s["id"]}


def _size(m: dict) -> int:
    n = len(str(m.get("content") or ""))
    for tc in m.get("tool_calls") or []:
        n += len(str((tc.get("function") or {}).get("arguments") or ""))
    return n


def total_size(messages: list[dict]) -> int:
    return sum(_size(m) for m in messages)


def _shrink_tool(m: dict, ids: dict[str, int] | None = None) -> dict:
    c = str(m.get("content") or "")
    if c.startswith(SKILL_TAG) or len(c) <= TOOL_HEAD + TOOL_TAIL + 200:
        return m
    cut = len(c) - TOOL_HEAD - TOOL_TAIL
    n = (ids or {}).get(str(m.get("tool_call_id") or ""))
    how = (f"原文一个字没丢：要用这中间的内容，{RECALL_TOOL}(step={n}) 取回（共 {len(c)} 字）"
           if n else f"原文一个字没丢：用 {RECALL_TOOL}(query=要找的话) 在原文里找回")
    note = f"\n…（较早一步的结果，眼前省略了中间 {cut} 字；{how}，别凭印象说）…\n"
    return {**m, "content": c[:TOOL_HEAD] + note + c[-TOOL_TAIL:]}


def _clip_value(v):
    if isinstance(v, str) and len(v) > ARG_KEEP + 100:
        return v[:ARG_KEEP] + f"…（省略 {len(v) - ARG_KEEP} 字，当时已经照原文执行）"
    if isinstance(v, list):
        return [_clip_value(x) for x in v]
    if isinstance(v, dict):
        return {k: _clip_value(x) for k, x in v.items()}
    return v


def _shrink_calls(m: dict) -> dict:
    calls = m.get("tool_calls") or []
    if not calls:
        return m
    out, changed = [], False
    for tc in calls:
        fn = tc.get("function") or {}
        raw = fn.get("arguments")
        if isinstance(raw, str) and len(raw) > ARG_KEEP + 200:
            try:
                args = json.loads(raw)
            except ValueError:
                args = None
            if isinstance(args, dict):
                tc = {**tc, "function": {**fn, "arguments": json.dumps(_clip_value(args), ensure_ascii=False)}}
                changed = True
        out.append(tc)
    return {**m, "tool_calls": out} if changed else m


def _shrink(m: dict, ids: dict[str, int] | None = None) -> dict:
    if m.get("role") == "tool":
        return _shrink_tool(m, ids)
    if m.get("role") == "assistant":
        return _shrink_calls(m)
    return m


def _args_of(tc: dict) -> dict:
    fn = tc.get("function") or {}
    raw = fn.get("arguments") if fn else tc.get("arguments")
    if isinstance(raw, dict):
        return raw
    try:
        v = json.loads(raw or "{}")
        return v if isinstance(v, dict) else {}
    except (TypeError, ValueError):
        return {}


def _name_of(tc: dict) -> str:
    return str((tc.get("function") or {}).get("name") or tc.get("name") or "")


def _one_line(v, n: int) -> str:
    s = " ".join(str(v or "").split())
    return s if len(s) <= n else s[: n - 1] + "…"


_BORING = ("###", "```", "await ", "- [Snapshot]", "（这条不是他发的")


def _result_gist(text: str) -> str:
    """一个工具结果的头一句（跳过 Playwright 的代码块、标题这种没信息的行）。"""
    text = str(text or "")
    if text.startswith(SKILL_TAG):
        return "（技能说明）"
    keep = []
    for line in text.splitlines():
        t = line.strip()
        if not t or t.startswith(_BORING) or t.startswith("- Page URL") or t in ("```js", "```yaml"):
            continue
        keep.append(t.lstrip("- "))
        if sum(len(k) for k in keep) >= STEP_CHARS:
            break
    return _one_line(" / ".join(keep), STEP_CHARS) or "（没有内容）"


def _brief(args: dict) -> str:
    bits = []
    for k, v in list(args.items())[:3]:
        if isinstance(v, (dict, list)):
            v = json.dumps(v, ensure_ascii=False)
        bits.append(f"{k}={_one_line(v, 60)}")
    return ", ".join(bits)


WALLS_SHOW = 6             # 摘要里列几道撞过的坎


def _hit(walls: dict, name: str, result: str, step) -> None:
    """出错的一步记进“撞过的坎”：同一个工具、同一句错（数字不算）算一道。"""
    from .planning import error_line
    line = error_line(result)
    key = (name, re.sub(r"\d+", "#", line)[:80])
    w = walls.setdefault(key, {"name": name, "line": line, "steps": []})
    w["steps"].append(step)


def _note_lines(notes: list[tuple[str, str]], walls: dict) -> list[str]:
    """结构化笔记（顶级 Agent 第 5 条）：已经确认的 / 挡路的 / 接下来要做的。挡路的里加上程序从出错结果里收的
    （云端 14 天：做了 30 步以上的 133 个任务，95 个收过摘要，记过笔记的只有 21 个——更早那几十步撞过什么坎，收完就看不到了）。"""
    from .planning import NOTE_KINDS
    out: list[str] = []
    if not notes and not walls:
        return out
    if notes:
        out.append("你用 task_note 记下的（照原文）：")
    for kind, head in NOTE_KINDS.items():
        mine = [n for k, n in notes if k == kind]
        if kind == "blocker":
            seen = sorted(walls.values(), key=lambda w: -len(w["steps"]))[:WALLS_SHOW]
            mine += [f"{w['name']}：{w['line']}（{_where(w['steps'])}，程序从出错结果里收的）" for w in seen]
        if mine:
            out.append(f"{head}：")
            out += [f"- {n}" for n in mine]
    other = [n for k, n in notes if k not in NOTE_KINDS]
    if other:
        out.append("其他：")
        out += [f"- {n}" for n in other]
    return out


def _where(steps: list) -> str:
    nums = [str(x) for x in steps if x]
    head = f"第 {'、'.join(nums[:5])} 步" if nums else "前面"
    return head + (f"，共 {len(steps)} 次" if len(steps) > 1 else "")


def fold_summary(folded: list[dict], ids: dict[str, int] | None = None) -> str:
    """较早的那些步骤（assistant / tool 消息）→ 一份摘要（不调用模型）。每步带步号和原文长度，task_recall 取回。"""
    ids = ids or {}
    results = {m.get("tool_call_id"): m.get("content") for m in folded if m.get("role") == "tool"}
    notes: list[str] = []
    skills = [str(c) for c in results.values() if str(c or "").startswith(SKILL_TAG)]   # 技能说明她要照着做：原文留着
    plan = ""
    steps: list[str] = []
    walls: dict = {}
    for m in folded:
        if m.get("role") != "assistant":
            continue
        said = _one_line(m.get("content"), 120)
        if said:
            steps.append(f"（你当时想：{said}）")
        for tc in m.get("tool_calls") or []:
            name, args = _name_of(tc), _args_of(tc)
            if name == NOTE_TOOL:
                note = _one_line(args.get("text") or args.get("note"), 400)
                if note:
                    notes.append((str(args.get("kind") or "").strip().lower(), note))
                continue
            if name == PLAN_TOOL:
                items = args.get("steps") or []
                if isinstance(items, list) and items:
                    plan = "\n".join(f"- [{(x or {}).get('status', '')}] {_one_line((x or {}).get('text'), 100)}"
                                     for x in items[:20] if isinstance(x, dict))
                continue
            res = str(results.get(tc.get("id"), "") or "")
            n = ids.get(str(tc.get("id") or ""))
            tag = f"【第 {n} 步，原文 {len(res)} 字】" if n else ""
            steps.append(f"{tag}{name}({_brief(args)}) → {_result_gist(res)}")
            if res.startswith("错误"):
                _hit(walls, name, res, n)
    early = ""
    if len(steps) > STEP_LINES:
        old, steps = steps[:-STEP_LINES], steps[-STEP_LINES:]
        count: dict[str, int] = {}
        for line in old:
            if not line.startswith("（"):
                k = line.split("】")[-1].split("(")[0]
                count[k] = count.get(k, 0) + 1
        early = f"更早的 {len(old)} 条只数一下：" + "、".join(f"{k}×{v}" for k, v in count.items()) + "\n"
    lines = ["", "【程序附的：前面做过的事】为了不越做越贵，较早的步骤在你眼前收成了下面的摘要；"
             f"原文一个字没丢：要用哪一步的具体内容，{RECALL_TOOL}(step=步号) 一字不差取回，"
             f"要找某句话、某个数字就 {RECALL_TOOL}(query=…)——别凭印象说，也不用重新上网读。"]
    if skills:
        lines += ["你加载过的技能说明（照原文，接着照着做）："] + skills
    lines += _note_lines(notes, walls)
    if plan:
        lines += ["当时最新的计划：", plan]
    if steps or early:
        lines.append("做过的步骤（每条只留结果的头一句）：")
        if early:
            lines.append(early.rstrip("\n"))
        lines += [f"{i}. {x}" for i, x in enumerate(steps, 1)]
    return "\n".join(lines)


class Compactor:
    """一个任务一个。view(messages) 给出发给模型的那一份。"""

    def __init__(self, budget: int, fold: bool = True, share: float | None = None):
        self.budget = max(8000, int(budget))
        self.segment = max(6000, int(self.budget * (share or SEGMENT_SHARE))) if fold else 0
        self.upto = 0              # 下标小于它的（可剪的）消息已经剪短
        self.fold = 0              # 下标小于它的助手/工具消息已经收成摘要（分段做）
        self._folded: tuple[int, list[dict]] | None = None   # (fold, 收好的那一份)：两次收之间原样复用
        self._sub: "Compactor | None" = None               # 收过以后还超预算时剪后面的
        self.start: int | None = None                      # 这件事第一步的下标（前面的不收）
        self.events: list[dict] = []

    def _start(self, messages: list[dict]) -> int:
        """这件事第一步的下标（第一条工具结果前面那条助手消息）。前面的（系统提示、以前的对话、他这次的话）不收。"""
        if self.start is None:
            for i, m in enumerate(messages):
                if m.get("role") == "tool":
                    self.start = max(1, i - 1)
                    break
        return self.start or 0

    def _fold_point(self, messages: list[dict]) -> int:
        """能收到哪：落在一条助手消息开头（这样它的工具结果都跟着它）；后面留下的不超过半段，至少留最近一步。
        收完没收的只剩半段，要再长出半段才会再收——两次收之间发出去的开头不变，模型那边的缓存能用。"""
        low = max(self.fold, self._start(messages))
        # 最近一轮工具调用和它的结果不收：她正要用它们回答（12-04 就是刚读完 5 个 README、改回答时被收掉的）
        last_round = max((i for i, m in enumerate(messages) if m.get("role") == "assistant" and m.get("tool_calls")),
                         default=-1)
        if last_round <= low:
            return self.fold
        goal, size, cand = int(self.segment * FOLD_KEEP), 0, None
        for i in range(len(messages) - 1, low, -1):
            size += _size(messages[i])
            if messages[i].get("role") != "assistant" or i > len(messages) - KEEP_MIN:
                continue
            if size <= goal or cand is None:
                cand = i
            if size > goal:
                break
        if cand is not None and cand > last_round:
            cand = last_round
        return cand if cand is not None and low > 0 else self.fold

    def _folded_view(self, messages: list[dict], ids: dict[str, int] | None = None) -> list[dict]:
        """这件事 [start, fold) 那些步骤换成一份摘要，接在他这次的话后面；后面的原样。
        中间他补充的话原文留着；程序给她的提示（“这条不是他发的”）是当时的，过去了就不留。"""
        if self.fold <= 0:
            return messages
        if self._folded is None or self._folded[0] != self.fold:
            start = self._start(messages)
            head = list(messages[:start])
            k = max((i for i, m in enumerate(head) if m.get("role") == "user"), default=None)
            gone, added = [], []
            for m in messages[start: self.fold]:
                if m.get("role") == "user":
                    added += [b for b in str(m.get("content") or "").split("\n\n") if b.startswith(ADDED_MARK)]
                elif m.get("role") != "system":
                    gone.append(m)
            if k is not None:
                extra = "\n".join(["", fold_summary(gone, ids if ids is not None else ids_of(messages))] + added)
                head[k] = {**head[k], "content": str(head[k].get("content") or "") + "\n" + extra}
            self._folded = (self.fold, head)
        return self._folded[1] + messages[self.fold:]

    def _apply(self, messages: list[dict], upto: int, ids: dict[str, int] | None = None) -> list[dict]:
        if upto <= 0:
            return messages
        return [(_shrink(m, ids) if 0 < i < upto else m) for i, m in enumerate(messages)]

    def view(self, messages: list[dict], ids: dict[str, int] | None = None) -> list[dict]:
        ids = ids if ids is not None else ids_of(messages)   # 步号按完整的消息算（收过以后的那份里号不变）
        if self.segment and (self.fold or total_size(messages) > self.segment):
            if total_size(messages[self.fold:]) > self.segment:            # 没收的又长满一段
                hi = self._fold_point(messages)
                if hi > self.fold:
                    before = total_size(self._folded_view(messages, ids))
                    self.fold = hi
                    self._sub = None                                # 收过的那份变了：后面的剪刀从头来
                    after = total_size(self._folded_view(messages, ids))
                    self.events.append({"folded": hi, "before": before, "after": after})
            if self.fold:
                return self._shrink_rest(messages, ids)
        return self._shrink_view(messages, ids)

    def _shrink_rest(self, messages: list[dict], ids: dict[str, int] | None = None) -> list[dict]:
        """收过以后：摘要那份 + 后面的；还超预算再按老办法剪（只剪不收，两次收之间同样只往后挪）。"""
        view = self._folded_view(messages, ids)
        if getattr(self, "_sub", None) is None:
            if total_size(view) <= self.budget:
                return view
            self._sub = Compactor(self.budget, fold=False)
        out = self._sub.view(view, ids)
        self.events += self._sub.take_events()
        return out

    def _shrink_view(self, messages: list[dict], ids: dict[str, int] | None = None) -> list[dict]:
        floor = max(0, len(messages) - KEEP_MIN)          # 最后两条（最新的调用和结果）怎么都不剪
        out = self._apply(messages, min(self.upto, floor), ids)
        size = total_size(out)
        if size <= self.budget:
            return out
        # 超了：往后挪，直到降到预算的六成。先只动最近几条以前的；还不够才动最近的（最后两条除外）
        before = size
        current = list(out)
        i = min(self.upto, floor)
        for limit, goal in ((max(0, len(messages) - KEEP_RECENT), int(self.budget * TARGET)), (floor, self.budget)):
            while i < limit and size > goal:
                new = _shrink(messages[i], ids) if i > 0 else messages[i]
                size -= _size(current[i]) - _size(new)
                current[i] = new
                i += 1
        self.upto = max(self.upto, i)
        self.events.append({"upto": self.upto, "before": before, "after": size})
        return current

    def take_events(self) -> list[dict]:
        ev, self.events = self.events, []
        return ev


def _json_size(messages: list[dict]) -> int:
    return sum(len(json.dumps(m, ensure_ascii=False)) for m in messages)


def fit(messages: list[dict], limit: int) -> list[dict]:
    """硬上限（模型报过“超出上下文”以后用，models.LLM._fit）：剪到 JSON 字数不超过 limit。
    1. 较早的工具结果、长参数全部剪短（最后两条除外，技能说明不剪）；
    2. 还超：从最早的对话开始，一整段一整段（他的一句话 + 她那次的回答和工具来回）拿掉，这句话和这次做的事不动；
    3. 还超：最后两条里的大段工具结果也剪短。系统提示（人设）和他这句话不动——再放不下就只能照常报错。"""
    n = len(messages)
    ids = ids_of(messages)
    out = [(_shrink(m, ids) if 0 < i < n - KEEP_MIN else m) for i, m in enumerate(messages)]
    size = _json_size(out)
    while size > limit:
        users = [i for i, m in enumerate(out) if m.get("role") == "user"]
        if len(users) < 2:
            break
        start, end = users[0], users[1]               # 最早的一段：[这一句, 下一句)，最后一句他的话永远留着
        size -= _json_size(out[start:end])
        out = out[:start] + out[end:]
    if size > limit:
        out = [(_shrink(m, ids) if i > 0 and m.get("role") != "user" else m) for i, m in enumerate(out)]
    return out

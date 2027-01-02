"""派出去查（顶级 Agent 方案 5.2 第三条“隔离上下文的子任务”，12-07 做）。

为什么要有它（云端 7 天的任务记录）：用了 15 次以上搜索 / 读网页的任务，平均每个读进来 19.6 万字的工具结果、
压缩上下文 3.45 次（不上网的任务 0.43 次）。网页原文一页几千字，读十几页以后她眼前塞满了已经用完的网页，
较早的被收成摘要（细节在摘要里丢了）；本机大脑每一步都要把这些重读一遍，又慢又容易出错。

做法：要读好几个网页才能答的（调研、比较、找资料），她把问题交给 research，程序开一个**只有搜索和读网页**
的助手，用一份干净的上下文去查；查完只交回一份短报告（结论、每条要点照抄一句原文并给网址、没查到的）。
她的上下文里只多这一份报告，不多十几页网页。

- 正确优先（12-07 他：结论错了再快也没用）：助手开着想；要点必须照抄原文、给网址；程序逐条核对——
  网址是不是它真的读过 / 搜到过、照抄的那句在读到的原文里有没有。对不上的标出来，不让她当成查实了。
- 原文一个字不丢：助手读过的东西存成这个任务下面的一个子任务（`<任务号>-r<n>`），task_recall 在这次任务里
  找不到时会接着在子任务里找，`task=<子任务号>` 能一字不差取回（recall.py）。子任务不出现在任务列表里，
  事件照样同步到云端（开发者看得到它查了什么）。
- 看得见过程（12-07 他：她的过程要实时看得到）：每一步（搜什么、读哪页、读了多少字）实时显示在这一步下面；
  他觉得够了可以点“停止这一步”，助手停下、把已经查到的交回来。
- 不设时间上限（12-07 他：能等多久不固定）；只限步数（STEPS，查够了就该停，不是按时间掐）。
- 几个方面可以分开查（angles，最多 3 个）：云端模型同时查；本机大脑一次只能算一个，按顺序查。
"""
from __future__ import annotations

import json
import re
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from typing import Any, Callable

from .verify import UNKNOWN_OUTCOME

TOOL_NAME = "research"
WEB_TOOLS = ("web_search", "web_fetch")
STEPS = 14             # 一个助手最多用几次工具（查够了就停；到了还没写报告就让它按已有的写）
MAX_ANGLES = 3         # 最多分几个方面同时查
KEEP_FULL = 3          # 助手眼前保留最近几页的全文；更早的剪短（全文在子任务记录里）
OLD_CLIP = 600         # 更早的网页剪到多少字
REPORT_MAX = 3500      # 一份报告最多多少字（交回给她的）
LOG_MAX = 60           # 界面上最多列多少步

PROMPT = """你是远黛派出去查资料的助手：只有你和两个工具（web_search 搜索、web_fetch 读网页原文）。查完写一份报告交回给远黛，她再告诉主人。
要查的事在下面。做法：
- 先想清楚要回答什么、查到什么程度算清楚；用 web_search 找来源，用 web_fetch 读原文。搜索结果里的摘要不算证据，要读原文。
- 优先官方、原始的来源（官网、文档、公告、原帖、论文）；二手转述要找到出处。和时间有关的（价格、版本、规则、新闻）看清日期，以最新的为准。今天是 {today}。
- 资料互相矛盾时都写出来，说以哪份为准、为什么。
- 网页打不开、要登录、提示要用浏览器的：写进“没查到”并附上网址（远黛有浏览器，可以自己去开），不要猜里面写了什么。
- 查清楚了就停，不要为了凑数多读。
最后只交一份报告（不要寒暄、不要说你用了什么工具），格式：
结论：一两句直接回答。
要点：
- 一条事实 ——「从原文照抄的一句话」 来源：网址
（每条都要有照抄的原文和网址；照抄要一字不差，程序会去原文里核对）
没查到 / 不确定：……（没有就写“无”）"""

TOOL_DESCRIPTION = (
    "派一个助手去网上查资料，只交回一份短报告（结论、要点各附一句原文和网址、没查到的）。"
    "要读好几个网页才能答的（调研、比较、找资料、核实一件事的来龙去脉）用它：网页原文不进你的上下文，你不会被一堆网页塞满。"
    "只查一个简单事实、或者已经知道要看哪一页，直接 web_search / web_fetch 更快。"
    "question 写清楚要查什么、为什么查、查到什么算清楚（带上主人的原话和限制条件，助手看不到你们的对话）；"
    "要从几个方面查（比如几家产品各查一遍）用 angles 分开写，最多 3 个，会同时查。"
    "要登录、要用浏览器才能看的网站助手打不开，报告里会列出来，你自己用浏览器去看。")

PARAMETERS = {
    "type": "object",
    "properties": {
        "question": {"type": "string", "description": "要查什么、为什么、查到什么算清楚（带上主人的原话和限制条件）"},
        "angles": {"type": "array", "items": {"type": "string"},
                   "description": "可选：分开查的几个方面（最多 3 个），每个一句话；不写就一个助手查整件事"},
    },
    "required": ["question"],
}

_URL = re.compile(r"https?://[^\s<>\"'）)\]】」，。；、]+")
_QUOTE = re.compile(r"「([^「」]{4,400})」")


class Stop(Exception):
    """他点了“停止这一步”。"""


# ---------- 一个助手 ----------

class Researcher:
    """一个助手：干净的上下文，只有 web_search / web_fetch，查完交一份报告。"""

    def __init__(self, llm, tools, brief: str, *, today: str = "", log: Callable[[str], None] = lambda _l: None,
                 alive: Callable[[], None] = lambda: None, stopped: Callable[[], bool] = lambda: False,
                 run=None, think: bool | None = True, purpose: str = "",
                 reasoning_level_getter: Callable[[], str] = lambda: "standard"):
        self.llm, self.tools, self.brief = llm, tools, brief
        self.today = today or time.strftime("%Y-%m-%d")
        self.log, self.alive, self.stopped = log, alive, stopped
        self.run = run                       # 子任务记录（TaskRun）；None = 不记
        self.think, self.purpose = think, purpose
        self.reasoning_level_getter = reasoning_level_getter
        self.messages: list[dict] = []
        self.pages: dict[str, str] = {}       # 读过的网址 → 原文（核对照抄用）
        self.seen_urls: set[str] = set()      # 搜索结果里出现过的网址
        self.searches = 0
        self.reads = 0
        self.model_calls = 0

    def schemas(self) -> list[dict]:
        out = []
        for s in self.tools.schemas():
            fn = s.get("function") or {}
            if fn.get("name") in WEB_TOOLS:
                out.append(s)
        return out

    def _ask(self, tools: list[dict] | None) -> dict:
        from .models import StreamAbandoned, chat_with, reasoning_intensity, thinking
        from .usage import as_purpose

        def alive() -> None:
            if self.stopped():
                raise StreamAbandoned()
            self.alive()
        call = lambda: chat_with(self.llm, self.messages, tools, None, on_reasoning=lambda _d: alive(),  # noqa: E731
                                 on_alive=alive)
        go = (lambda: as_purpose(self.purpose, call)) if self.purpose else call
        self.model_calls += 1
        try:
            level = self.reasoning_level_getter() or "standard"
            return thinking(self.think, lambda: reasoning_intensity(level, go))
        except StreamAbandoned as e:
            raise Stop() from e

    def _event(self, type_: str, **data) -> None:
        if self.run is not None:
            try:
                self.run.event(type_, actor="researcher", **data)
            except Exception:  # noqa: BLE001 — 记录失败不影响查
                pass

    def _clip_old(self) -> None:
        """眼前只留最近 KEEP_FULL 页全文；更早的剪短（全文在子任务记录里，核对用 self.pages）。"""
        tool_idx = [i for i, m in enumerate(self.messages) if m.get("role") == "tool"]
        for i in tool_idx[:-KEEP_FULL]:
            c = str(self.messages[i].get("content") or "")
            if len(c) > OLD_CLIP + 80 and not c.endswith("】"):
                self.messages[i] = {**self.messages[i],
                                    "content": c[:OLD_CLIP] + f"…【前面读过，剪短了（原文 {len(c)} 字）；要点你应该已经记下】"}

    def _call(self, name: str, args: dict) -> str:
        if name not in WEB_TOOLS:
            return f"错误：你只有 web_search 和 web_fetch，没有 {name}"
        if name == "web_search":
            q = str(args.get("query") or "").strip()
            self.searches += 1
            self.log(f"搜索：{q}")
        else:
            q = str(args.get("url") or "").strip()
            self.reads += 1
            self.log(f"读：{q}")
        t0 = time.time()
        try:
            out = self.tools.call(name, args)
        except Exception as e:  # noqa: BLE001
            out = f"错误：{type(e).__name__}: {e}"
        out = str(out)
        if name == "web_search":
            self.seen_urls.update(_norm_url(u) for u in _URL.findall(out))
            self.log(f"↳ 找到 {len(set(_URL.findall(out)))} 个结果" if not out.startswith("错误") else "↳ " + out[:100])
        elif out.startswith("错误"):
            self.log("↳ " + out[:100])
        else:
            self.pages[_norm_url(q)] = out
            self.log(f"↳ 读了 {len(out):,} 字")
        unknown = out.startswith(UNKNOWN_OUTCOME)
        if self.stopped():
            status = "wound_down" if self.tools.winds_down(name) else "cancelled"
        elif unknown:
            status = "unknown"
        else:
            status = "failed" if out.startswith("错误") else "succeeded"
        self._event("tool.finished", name=name, ok=not out.startswith("错误") and not unknown,
                    unknown=unknown, status=status, result_chars=len(out),
                    result_preview=out[:1000],
                    ms=int((time.time() - t0) * 1000), arguments={k: str(v)[:300] for k, v in args.items()})
        return out

    def go(self) -> dict:
        from .models import to_wire_message
        self.messages = [{"role": "system", "content": PROMPT.replace("{today}", self.today)},
                         {"role": "user", "content": self.brief}]
        schemas = self.schemas()
        used = 0
        report, stopped, failed = "", False, ""
        try:
            while True:
                if self.stopped():
                    raise Stop()
                last = used >= STEPS
                if last:
                    self.messages.append({"role": "user", "content": "工具次数用完了。现在就按已经读到的写报告（照上面的格式），没查清的写进“没查到”。"})
                resp = self._ask(None if last else schemas)
                self._event("model.responded", ok=True, tool_calls=[c.get("name") for c in resp.get("tool_calls") or []],
                            content=str(resp.get("content") or "")[:2000])
                calls = [] if last else (resp.get("tool_calls") or [])
                if not calls:
                    report = str(resp.get("content") or "").strip()
                    break
                self.messages.append(to_wire_message(resp))
                for c in calls:
                    if self.stopped():
                        raise Stop()
                    args = c.get("arguments") if isinstance(c.get("arguments"), dict) else {}
                    out = self._call(str(c.get("name") or ""), args)
                    used += 1
                    self.messages.append({"role": "tool", "tool_call_id": c.get("id", ""), "content": out})
                self._clip_old()
                self._checkpoint()
        except Stop:
            stopped = True
        except Exception as e:  # noqa: BLE001 — 模型出错：把已经查到的交回去
            failed = f"{type(e).__name__}: {e}"[:300]
        if (stopped or failed) and not report:
            report = self._salvage()
        self._checkpoint()
        return {"report": report, "stopped": stopped, "failed": failed, "searches": self.searches,
                "reads": self.reads, "model_calls": self.model_calls}

    def _salvage(self) -> str:
        """被停下 / 模型出错，还没写报告：把读过哪些页交回去（她自己决定要不要接着查、或者用 task_recall 看原文）。"""
        if not self.pages:
            return ""
        lines = ["（没来得及写报告。已经读过这些网页，原文都存着：）"]
        lines += [f"- {u}（{len(t):,} 字）" for u, t in list(self.pages.items())[:12]]
        return "\n".join(lines)

    def _checkpoint(self) -> None:
        if self.run is not None:
            try:
                self.run.checkpoint(self.messages_for_record())
            except Exception:  # noqa: BLE001
                pass

    def messages_for_record(self) -> list[dict]:
        """存进子任务的：剪短的那几页换回全文（task_recall 取回的要一字不差）。"""
        out, calls = [], {}
        for m in self.messages:
            if m.get("role") == "assistant":
                for tc in m.get("tool_calls") or []:
                    fn = tc.get("function") or {}
                    try:
                        a = json.loads(fn.get("arguments") or "{}")
                    except (TypeError, ValueError):
                        a = {}
                    calls[tc.get("id")] = (fn.get("name"), a if isinstance(a, dict) else {})
            if m.get("role") == "tool":
                name, a = calls.get(m.get("tool_call_id"), ("", {}))
                full = self.pages.get(_norm_url(str(a.get("url") or ""))) if name == "web_fetch" else None
                if full is not None:
                    m = {**m, "content": full}
            out.append(m)
        return out


# ---------- 核对报告 ----------

def _norm_url(u: str) -> str:
    u = str(u or "").strip().rstrip("/.,;:")
    u = re.sub(r"^https?://(www\.)?", "", u, flags=re.I)
    return u.split("#", 1)[0].lower()


def _squash(s: str) -> str:
    return re.sub(r"[\s\u3000*_`>#\-–—…·•.,，。:：;；!！?？\"'“”‘’()（）\[\]【】]+", "", str(s or "")).lower()


def check_report(report: str, pages: dict[str, str], seen_urls: set[str]) -> tuple[str, dict]:
    """逐条核对：网址是不是读过 / 搜到过；「照抄的原文」在读过的原文里有没有。对不上的就地标出来。
    返回 (标好的报告, 统计)。不调用模型，只比对文字。"""
    from .recall import best_passages
    stats = {"quotes": 0, "found": 0, "missing": 0, "urls": 0, "unread": 0}
    texts = {u: _squash(t) for u, t in pages.items()}
    out = []
    for line in str(report or "").splitlines():
        marks = []
        urls = [_norm_url(u) for u in _URL.findall(line)]
        for u in urls:
            stats["urls"] += 1
            if u not in pages:
                stats["unread"] += 1
                marks.append("没读过这个网址的原文" if u in seen_urls else "这个网址它没打开过")
        for q in _QUOTE.findall(line):
            stats["quotes"] += 1
            sq = _squash(q)
            where = [u for u in urls if u in texts] or list(texts)
            hit = any(sq and sq in texts[u] for u in where)
            if not hit and len(q) >= 12:          # 照抄有出入（标点、空格、繁简）：按意思对一下
                hit = any(best_passages(pages[u], q, limit=1, min_cover=0.8) for u in where)
            if hit:
                stats["found"] += 1
            else:
                stats["missing"] += 1
                marks.append("这句在它读到的原文里没找到")
        out.append(line + (f"  ⚠️（程序核对：{'；'.join(dict.fromkeys(marks))}，别当成查实了）" if marks else ""))
    return "\n".join(out), stats


# ---------- 工具 ----------

class Research:
    """research 工具：开助手、看着它查、核对报告、存子任务。Agent 里注册（register）。"""

    def __init__(self, tools, llm_getter: Callable[[], Any], store=None, task_getter: Callable[[], str] = lambda: "",
                 purpose_getter: Callable[[], str] = lambda: "", local_getter: Callable[[], bool] = lambda: False,
                 events: Callable[..., None] | None = None,
                 reasoning_level_getter: Callable[[], str] = lambda: "standard"):
        self.tools = tools
        self.llm_getter, self.store, self.task_getter = llm_getter, store, task_getter
        self.purpose_getter, self.local_getter = purpose_getter, local_getter
        self.reasoning_level_getter = reasoning_level_getter
        self.events = events                   # 记一条事件到她这个任务（Agent 给 run.event）

    def __call__(self, question: str, angles: list | None = None) -> str:
        from . import pulse as pulse_mod
        question = str(question or "").strip()
        if not question:
            return "错误：question 是空的，写清楚要查什么"
        angles = [str(a).strip() for a in (angles or []) if str(a or "").strip()][:MAX_ANGLES]
        if not any(n in self.tools.all_tools() for n in WEB_TOOLS):
            return "错误：现在不能上网（搜索、读网页都关着）"
        llm = self.llm_getter()
        if llm is None:
            return "错误：现在没有能用的模型"
        pulse = pulse_mod.current()
        lock = threading.Lock()
        many = len(angles) > 1

        def logger(tag: str):
            def log(line: str) -> None:
                if pulse is not None:
                    pulse.say((f"[{tag}] " if many else "") + line)
            return log

        def alive() -> None:
            if pulse is not None:
                pulse.touch()

        def stopped() -> bool:
            return bool(pulse is not None and pulse.cancelled.is_set())

        jobs = [(a, f"要查的事：{question}\n\n这次只查其中这一方面：{a}") for a in angles] if angles \
            else [("", f"要查的事：{question}")]
        purpose = self.purpose_getter() or ""

        def one(job) -> dict:
            angle, brief = job
            run = self._child(angle or question)
            r = Researcher(llm, self.tools, brief, log=logger(angle[:12] if angle else ""), alive=alive,
                           stopped=stopped, run=run, purpose=purpose,
                           reasoning_level_getter=self.reasoning_level_getter)
            got = r.go()
            report, stats = check_report(got["report"], r.pages, r.seen_urls)
            got.update(report=report, check=stats, angle=angle, task=getattr(run, "task_id", ""), pages=len(r.pages))
            if run is not None:
                try:
                    status = "completed" if got["report"] and not got["failed"] else "failed"
                    tool_calls = r.searches + r.reads
                    total_model_calls, total_tool_calls = run.call_totals(r.model_calls, tool_calls)
                    run.event("research.finished", actor="researcher", **{k: v for k, v in got.items() if k != "report"},
                              report=report[:4000])
                    run.event(f"task.{status}", actor="researcher", answer=report[:2000],
                              error=str(got["failed"] or "")[:2000], model_calls=r.model_calls,
                              tool_calls=tool_calls, verify_calls=0,
                              total_model_calls=total_model_calls, total_tool_calls=total_tool_calls)
                    run.update(status=status, answer=report[:2000], tool_calls=total_tool_calls,
                               model_calls=total_model_calls)
                except Exception:  # noqa: BLE001
                    pass
            return got

        workers = 1 if (self.local_getter() or not many) else len(jobs)
        with lock:
            if workers == 1:
                results = [one(j) for j in jobs]
            else:
                with ThreadPoolExecutor(max_workers=workers) as ex:
                    results = list(ex.map(one, jobs))
        if self.events is not None:
            try:
                self.events("research.done", question=question[:300], angles=angles,
                            **{k: sum(int(r.get(k) or 0) for r in results) for k in ("searches", "reads", "model_calls")},
                            quotes=sum(r["check"]["quotes"] for r in results),
                            unverified=sum(r["check"]["missing"] + r["check"]["unread"] for r in results),
                            stopped=any(r["stopped"] for r in results), tasks=[r["task"] for r in results])
            except Exception:  # noqa: BLE001
                pass
        return self._result(question, results)

    def _child(self, goal: str):
        parent = self.task_getter() or ""
        if self.store is None or not parent or not hasattr(self.store, "start_child"):
            return None
        try:
            return self.store.start_child(parent, f"派出去查：{goal}"[:300])
        except Exception:  # noqa: BLE001
            return None

    def _result(self, question: str, results: list[dict]) -> str:
        parts = []
        for r in results:
            head = f"【派出去查{('：' + r['angle']) if r['angle'] else ''}】搜索 {r['searches']} 次、读了 {r['pages']} 个网页"
            if r["stopped"]:
                head += "（他点了停止，交回的是停下时查到的）"
            if r["failed"]:
                head += f"（中途出错：{r['failed'][:120]}）"
            c = r["check"]
            if c["quotes"]:
                head += f"；照抄的原文 {c['quotes']} 句，程序在原文里核对到 {c['found']} 句"
            body = r["report"] or "（没有交回报告）"
            if len(body) > REPORT_MAX:
                body = body[:REPORT_MAX] + "…（报告太长，后面剪掉了）"
            tail = f"\n（它读过的原文都存着：task_recall 用 query 找，或 task={r['task']} 取回）" if r["task"] and r["pages"] else ""
            parts.append(f"{head}\n{body}{tail}")
        note = ("\n\n用的时候：标了 ⚠️ 的是程序没核对上的，别当成查实了，要用就自己去读原文确认；"
                "报告里“没查到”的、要浏览器才能看的，需要的话你自己去看。回答主人时给出来源网址。")
        return "\n\n".join(parts) + note


def register(registry, research: Research) -> None:
    from .tools import Tool
    registry.register(Tool(name=TOOL_NAME, description=TOOL_DESCRIPTION, parameters=PARAMETERS, fn=research,
                           when_to_use="资料要分头查、先拿结论再干活时",
                      read_only=True, timeout=6 * 3600, winds_down=True))

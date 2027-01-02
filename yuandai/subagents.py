"""分头干活的子代理（P0 并行子代理，12-08 做）。

为什么：她一次只做一件事（严格串行）——要同时查/读/算好几件互不相干的事只能一件件来；
对标 Hermes、nanobot、Deep Agents 都有的“拆任务分头干”（docs/CAPABILITY_TOP.md 最大结构缺口）。
research.py 是它的特例（只读网页、按方面分开查、照抄原文程序核对）；这里做通用版：
**任何只读工具**都能用，1–3 个助手独立上下文并行跑，各交回一份短报告，她的上下文里只多这几份报告。

边界（钱 / 安全，发 PR 时向他报告、他可否决）：
- 助手**只读**：默认给 read_only 的工具（读文件、搜索、读网页、翻任务记录…）；
  改文件、跑命令、发消息、动她计划的一律不给（`update_plan`/`record_check`/`task_note` 共享主任务状态，排除）。
  并发动手不可控，动手的事留在她自己手里。
- **钱有界**：一个任务最多派 2 轮、每轮最多 3 个助手、每个助手最多 10 次工具；本机模型一次只能算一个
  （和 research 同规则），云端才同时跑。
"""
from __future__ import annotations

import threading
import time
from concurrent.futures import ThreadPoolExecutor
from typing import Any, Callable

from .verify import UNKNOWN_OUTCOME

TOOL_NAME = "delegate"
STEPS = 10            # 一个助手最多用几次工具（够干完一件小事；到了没写报告就按已有的写）
MAX_SUBTASKS = 3      # 一次最多拆几件
MAX_ROUNDS = 2        # 一个任务最多派几轮（钱）
ROUND_KEEP = 8        # 轮数计数只留最近几个任务
REPORT_MAX = 2500     # 一份报告最多多少字（交回给她的）
KEEP_FULL = 3         # 助手眼前保留最近 3 条工具结果的全文；更早的剪短（记录里是全文）
OLD_CLIP = 600

# 不给助手的只读工具：共享主任务状态的（写了会污染她的计划 / 验收单）+ 提议（“要不要我”是她对他说的话，助手不替她提）
SHARED_STATE = frozenset({"update_plan", "record_check", "task_note", "open_tools", "propose", TOOL_NAME})

PROMPT = """你是远黛派出去分头干活的助手：只有你和给你的工具，看不到她和主人的对话。
要做的事在下面。做完写一份简短的报告交回给她（不要寒暄、不要说你用了什么工具）。
要求：
- 工具结果就是你的依据；引用照抄原文，不确定的写“不确定”，不要猜。
- 你只有只读工具（看文件、搜索、读网页这类）。要改文件、跑命令、发消息的事你做不了，写进“建议”交回给她做。
- 查够了、做完了就停，不要为了凑数多调工具。
格式：
做了什么：一两句
结果：……（事实 / 数据 / 照抄的原文）
建议（可选）：……（没有就删掉这行）
没做成 / 不确定：……（没有就写“无”）"""

DESCRIPTION = (
    "把一件事拆成 1–3 件分头去干：每个助手独立上下文、互不干扰，能同时跑就同时跑，各交回一份短报告。"
    "用在：要同时查/读几件互不相干的事、长任务想拆块、几个角度想一起展开。"
    "助手只能用只读工具（读文件、搜索、读网页……）——改文件、跑命令、发消息这类动手的事不给它，留给你自己做。"
    "goal 写全（助手看不到你们的对话，主人的原话和限制条件都写进去）；tools 可选，指定允许它用的只读工具名。"
    "一个任务最多派两轮；只有一件事、或必须按顺序做的不要用它；只查网页用 research（它会核对原文）。")

PARAMETERS = {
    "type": "object",
    "properties": {
        "subtasks": {
            "type": "array",
            "minItems": 1,
            "maxItems": MAX_SUBTASKS,
            "items": {
                "type": "object",
                "properties": {
                    "goal": {"type": "string",
                             "description": "这一件要干什么、做到什么算完（助手看不到你们的对话，原话和限制条件写全）"},
                    "tools": {"type": "array", "items": {"type": "string"},
                              "description": "可选：允许它用的工具名（只能选只读工具；不写 = 全部只读工具）"},
                },
                "required": ["goal"],
            },
        },
    },
    "required": ["subtasks"],
}


class Stop(Exception):
    """他点了“停止这一步”。"""


class Worker:
    """一个助手：干净的上下文，只有允许的只读工具，做完交一份短报告。"""

    def __init__(self, llm, tools, brief: str, allow: set[str], *, log: Callable[[str], None] = lambda _l: None,
                 alive: Callable[[], None] = lambda: None, stopped: Callable[[], bool] = lambda: False,
                 run=None, think: bool | None = True, purpose: str = "",
                 reasoning_level_getter: Callable[[], str] = lambda: "standard"):
        self.llm, self.tools, self.brief, self.allow = llm, tools, brief, allow
        self.log, self.alive, self.stopped = log, alive, stopped
        self.run = run                       # 子任务记录（TaskRun）；None = 不记
        self.think, self.purpose = think, purpose
        self.reasoning_level_getter = reasoning_level_getter
        self.messages: list[dict] = []
        self.tool_calls_n = 0
        self.model_calls = 0

    def schemas(self) -> list[dict]:
        out = []
        for s in self.tools.schemas():
            fn = s.get("function") or {}
            if fn.get("name") in self.allow:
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
                self.run.event(type_, actor="subagent", **data)
            except Exception:  # noqa: BLE001 — 记录失败不影响干活
                pass

    def _clip_old(self) -> None:
        """眼前只留最近 KEEP_FULL 条工具结果全文；更早的剪短（原文在子任务记录里）。"""
        tool_idx = [i for i, m in enumerate(self.messages) if m.get("role") == "tool"]
        for i in tool_idx[:-KEEP_FULL]:
            c = str(self.messages[i].get("content") or "")
            if len(c) > OLD_CLIP + 80 and not c.endswith("】"):
                self.messages[i] = {**self.messages[i],
                                    "content": c[:OLD_CLIP] + f"…【前面的结果剪短了（原文 {len(c)} 字）；要点你应该已经记下】"}

    def _call(self, name: str, args: dict) -> str:
        if name not in self.allow:
            return f"错误：你没有 {name} 这个工具（给你的只有：{'、'.join(sorted(self.allow))}）"
        self.log(f"用：{name}")
        t0 = time.time()
        try:
            out = self.tools.call(name, args)
        except Exception as e:  # noqa: BLE001
            out = f"错误：{type(e).__name__}: {e}"
        out = str(out)
        if out.startswith("错误"):
            self.log("↳ " + out[:100])
        else:
            self.log(f"↳ {len(out):,} 字")
        self.tool_calls_n += 1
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
        self.messages = [{"role": "system", "content": PROMPT},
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
                    self.messages.append({"role": "user",
                                          "content": "工具次数用完了。现在就按已经做到的写报告（按上面的格式），没做成的写进“没做成”。"})
                resp = self._ask(None if last else schemas)
                self._event("model.responded", ok=True,
                            tool_calls=[c.get("name") for c in resp.get("tool_calls") or []],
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
                    self.messages.append({"role": "tool", "tool_call_id": c.get("id", ""), "content": out})
                self._clip_old()
                self._checkpoint()
        except Stop:
            stopped = True
        except Exception as e:  # noqa: BLE001 — 模型出错：把已经做到的交回去
            failed = f"{type(e).__name__}: {e}"[:300]
        if (stopped or failed) and not report:
            report = ""
        self._checkpoint()
        return {"report": report, "stopped": stopped, "failed": failed,
                "tool_calls": self.tool_calls_n, "model_calls": self.model_calls}

    def _checkpoint(self) -> None:
        if self.run is not None:
            try:
                self.run.checkpoint(self.messages)
            except Exception:  # noqa: BLE001
                pass


class Delegate:
    """工具（fn）：把 subtasks 分头派出去，并行跑，各交回报告。"""

    def __init__(self, tools, llm_getter: Callable[[], Any], store=None, task_getter: Callable[[], str] = lambda: "",
                 purpose_getter: Callable[[], str] = lambda: "", local_getter: Callable[[], bool] = lambda: False,
                 events: Callable[..., None] | None = None,
                 reasoning_level_getter: Callable[[], str] = lambda: "standard"):
        self.tools = tools
        self.llm_getter, self.store, self.task_getter = llm_getter, store, task_getter
        self.purpose_getter, self.local_getter = purpose_getter, local_getter
        self.reasoning_level_getter = reasoning_level_getter
        self.events = events                   # 记一条事件到她这个任务（Agent 给 run.event）
        self._rounds: dict[str, int] = {}
        self._round_lock = threading.Lock()

    def _allow(self) -> set[str]:
        out = set()
        for name, t in self.tools.all_tools().items():
            if name in SHARED_STATE:
                continue
            if getattr(t, "read_only", False):
                out.add(name)
        return out

    def __call__(self, subtasks: list | None = None) -> str:
        from . import pulse as pulse_mod
        items = [x for x in (subtasks or []) if isinstance(x, dict) and str(x.get("goal") or "").strip()]
        items = items[:MAX_SUBTASKS]
        if not items:
            return "错误：subtasks 是空的，写清楚要分头干什么（1–3 件，每件一个 goal）"
        allow = self._allow()
        if not allow:
            return "错误：现在没有能用的只读工具"
        llm = self.llm_getter()
        if llm is None:
            return "错误：现在没有能用的模型"
        key = self.task_getter() or "-"
        if self.store is not None and hasattr(self.store, "delegate_round"):
            with self.store.delegate_round(key) as round_:
                if not round_.allowed:
                    return round_.error
                results = self._dispatch(items, allow, llm)
                if self._round_succeeded(results):
                    round_.commit = True
                return self._result(results)

        with self._round_lock:
            used = self._rounds.get(key, 0)
            if used >= MAX_ROUNDS:
                return (f"错误：这件事已经派过 {MAX_ROUNDS} 轮了——先把拿到的用起来，"
                        "还需要就自己接着做（每轮最多 3 个助手，钱要花在刀刃上）。")
            results = self._dispatch(items, allow, llm)
            if self._round_succeeded(results):
                self._rounds[key] = used + 1
                if len(self._rounds) > ROUND_KEEP:
                    for old_key in list(self._rounds)[:len(self._rounds) - ROUND_KEEP]:
                        self._rounds.pop(old_key, None)
            return self._result(results)

    @staticmethod
    def _round_succeeded(results: list[dict]) -> bool:
        return any(r["report"] and not r["failed"] for r in results)

    def _dispatch(self, items: list[dict], allow: set[str], llm: Any) -> list[dict]:
        from . import pulse as pulse_mod

        pulse = pulse_mod.current()
        many = len(items) > 1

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

        purpose = self.purpose_getter() or ""

        def one(item: dict) -> dict:
            goal = str(item.get("goal") or "").strip()
            want = {str(n).strip() for n in (item.get("tools") or []) if str(n or "").strip()}
            names = (want & allow) if want else allow
            run = self._child(goal)
            w = Worker(llm, self.tools, goal, names, log=logger(goal[:12]), alive=alive, stopped=stopped,
                       run=run, purpose=purpose,
                       reasoning_level_getter=self.reasoning_level_getter)
            got = w.go()
            got.update(goal=goal, tools=sorted(names), task=getattr(run, "task_id", ""))
            if run is not None:
                try:
                    status = "completed" if got["report"] and not got["failed"] else "failed"
                    total_model_calls, total_tool_calls = run.call_totals(got["model_calls"], got["tool_calls"])
                    run.event("subagent.finished", actor="subagent",
                              **{k: v for k, v in got.items() if k != "report"}, report=got["report"][:4000])
                    run.event(f"task.{status}", actor="subagent", answer=got["report"][:2000],
                              error=str(got["failed"] or "")[:2000], model_calls=got["model_calls"],
                              tool_calls=got["tool_calls"], verify_calls=0,
                              total_model_calls=total_model_calls, total_tool_calls=total_tool_calls)
                    run.update(status=status, answer=got["report"][:2000], tool_calls=total_tool_calls,
                               model_calls=total_model_calls)
                except Exception:  # noqa: BLE001
                    pass
            return got

        workers = 1 if (self.local_getter() or len(items) == 1) else len(items)
        if workers == 1:
            results = [one(j) for j in items]
        else:
            with ThreadPoolExecutor(max_workers=workers) as ex:
                results = list(ex.map(one, items))
        if self.events is not None:
            try:
                self.events("delegate.done", subtasks=len(results), parallel=workers > 1,
                            tools=sum(int(r["tool_calls"]) for r in results),
                            model_calls=sum(int(r["model_calls"]) for r in results),
                            failed=sum(1 for r in results if r["failed"]),
                            stopped=any(r["stopped"] for r in results),
                            tasks=[r["task"] for r in results])
            except Exception:  # noqa: BLE001
                pass
        return results

    def _child(self, goal: str):
        parent = self.task_getter() or ""
        if self.store is None or not parent or not hasattr(self.store, "start_child"):
            return None
        try:
            return self.store.start_child(parent, f"派出去干：{goal}"[:300])
        except Exception:  # noqa: BLE001
            return None

    def _result(self, results: list[dict]) -> str:
        parts = []
        for r in results:
            head = f"【派出去干：{r['goal'][:60]}】用了 {r['tool_calls']} 次工具"
            if r["stopped"]:
                head += "（他点了停止，交回的是停下时做到的）"
            if r["failed"]:
                head += f"（中途出错：{r['failed'][:120]}）"
            body = r["report"] or "（没有交回报告）"
            if len(body) > REPORT_MAX:
                body = body[:REPORT_MAX] + "…（报告太长，后面剪掉了）"
            tail = f"\n（它做过的记录：task={r['task']} 可以调出来看）" if r["task"] else ""
            parts.append(f"{head}\n{body}{tail}")
        note = ("\n\n用的时候：这些助手只读不动手——要改文件、跑命令、发消息的事还在你手里，"
                "报告里的“建议”由你来落实。")
        return "\n\n".join(parts) + note


def register(registry, delegate: Delegate) -> None:
    from .tools import Tool
    registry.register(Tool(name=TOOL_NAME, description=DESCRIPTION, parameters=PARAMETERS, fn=delegate,
                           read_only=True, timeout=6 * 3600, winds_down=True))

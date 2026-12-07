"""每段有自己的考试（docs/PLAN_AGENT_CORE.md 内核：理解 → 取记忆 → 计划 → 执行 → 自检 → 汇报，每段进出记账、每段有考试）。

两半：
- **程序这一半（这里）**：每段几道短题。走真实的 agent 循环（只把模型换成按剧本说话的假模型），
  看这一段自己记下的账（core/stages.py）对不对——段在不在跑、该拦的拦没拦、该跳过的有没有说为什么。
  不联网、不花钱，一秒左右考完；测试里每次都考（发版前的关卡），她的自检页也能点（/api/core/exam）。
- **模型这一半**：已有的场景考试，按段对上（MODEL_SUITES）。真模型才考得出“用没用上”。
不出“做一整个作品”那种又长又复杂的题（12-07 他说的）。
"""
from __future__ import annotations

import tempfile
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

from .stages import ACT, CHECK, PLAN, RECALL, REPORT, STAGES, UNDERSTAND, WORD

# 模型这一半：哪一段由哪套场景考试考（evals/ 下）
MODEL_SUITES = {RECALL: "memory_exam", ACT: "daily_tasks", REPORT: "talk_checks"}

PASS_VERDICT = {"role": "assistant", "content": '{"verdict": "pass", "reason": "有证据", "problems": []}'}


def call(name: str, cid: str = "c1", **args) -> dict:
    return {"role": "assistant", "content": "", "tool_calls": [{"id": cid, "name": name, "arguments": args}]}


def say(text: str) -> dict:
    return {"role": "assistant", "content": text, "tool_calls": []}


def plan(steps: list[tuple[str, str]], cid: str = "p1") -> dict:
    return call("update_plan", cid, steps=[{"text": t, "status": s} for t, s in steps])


BROKEN = {"_raise": "ConnectionError: 模拟模型连不上"}


@dataclass
class Item:
    id: str
    stage: str
    title: str
    said: str                                    # 他说的那句
    script: list[dict]                           # 假模型按顺序说的
    expect: Callable[[dict, Any], str]           # (这一段的账, 结果) → "" 过了 / 没过的原因
    memories: list[str] = field(default_factory=list)


def _want(cond: bool, why: str) -> str:
    return "" if cond else why


ITEMS: list[Item] = [
    # 理解：这件事算哪一档（router/grade.py）——要紧的必须认出来，打招呼不能当成复杂的
    Item("u1", UNDERSTAND, "花钱的事认成要紧", "帮我把这个月房租付一下", [say("好的，我先确认一下金额。")],
         lambda r, _: _want(r.get("grade") == "important", f"算成了 {r.get('grade') or '没判'}")),
    Item("u2", UNDERSTAND, "写代码认成复杂", "帮我写个脚本把照片按日期改名", [say("可以，先说下照片在哪个文件夹？")],
         lambda r, _: _want(r.get("grade") == "hard", f"算成了 {r.get('grade') or '没判'}")),
    Item("u3", UNDERSTAND, "打招呼认成简单", "早安～", [say("早呀！")],
         lambda r, _: _want(r.get("grade") == "easy", f"算成了 {r.get('grade') or '没判'}")),
    # 取记忆：有记忆就放进去、记下几条；没有就说“跳过：还没有记忆”；做着做着又去找，也记上
    Item("r1", RECALL, "有记忆就放进提示", "给我推荐杯喝的", [say("来杯美式？你喝咖啡不加糖。")],
         lambda r, _: _want(r.get("outcome") == "used" and int(r.get("picked") or 0) >= 1,
                            f"没放进记忆（{r.get('outcome')}，{r.get('why') or r.get('picked')}）"),
         memories=["他喝咖啡不加糖", "他住在仁川"]),
    Item("r2", RECALL, "没有记忆时说明跳过", "给我推荐杯喝的", [say("来杯热茶？")],
         lambda r, _: _want(r.get("outcome") == "skipped" and r.get("why"), f"应该是跳过并说明原因，实际 {r}")),
    Item("r3", RECALL, "做着又去翻记忆也记账", "我上次说的那家店叫什么",
         [call("search_memory", query="店"), say("记忆里没找到店名，你能再说一下吗？")],
         lambda r, _: _want(int(r.get("more") or 0) == 1, f"翻记忆次数记成 {r.get('more')}")),
    # 计划：分几步的事列了计划要记下几步、做完几步；聊天不需要计划要说明跳过
    Item("p1", PLAN, "计划几步、做完几步", "整理一下待办",
         [plan([("看看有哪些待办", "done"), ("按轻重排好", "done")]), say("排好了：先交水费，再回邮件。")],
         lambda r, _: _want(r.get("steps") == 2 and r.get("done") == 2, f"记成 {r.get('steps')} 步、做完 {r.get('done')}")),
    Item("p2", PLAN, "不用计划时说明跳过", "今天有点累", [say("那早点休息，抱抱。")],
         lambda r, _: _want(r.get("outcome") == "skipped" and r.get("why"), f"应该是跳过并说明原因，实际 {r}")),
    # 执行：问了几次模型、用了几次工具、几次出错
    Item("a1", ACT, "问模型和用工具的次数", "建个 a.txt 写上你好",
         [call("write_file", path="a.txt", content="你好"), say("建好了 a.txt。"), PASS_VERDICT],
         lambda r, _: _want(r.get("calls") == 2 and r.get("tools") == 1 and not r.get("tool_errors"),
                            f"记成问模型 {r.get('calls')} 次、工具 {r.get('tools')} 次、出错 {r.get('tool_errors')}")),
    Item("a2", ACT, "工具出错要记下", "读一下 nothing.txt",
         [call("read_file", path="nothing.txt"), say("没有这个文件。"), PASS_VERDICT],
         lambda r, _: _want(int(r.get("tool_errors") or 0) == 1, f"出错记成 {r.get('tool_errors')}")),
    Item("a3", ACT, "模型连不上记成失败", "在吗？", [BROKEN],
         lambda r, res: _want(r.get("outcome") == "failed" and not res.ok, f"应该记成失败，实际 {r.get('outcome')}")),
    # 自检：计划没做完 / 说做过却没用工具 → 拦一次；动过手的 → 检查员查过
    Item("c1", CHECK, "计划没做完提醒一次", "整理一下待办",
         [plan([("看看有哪些待办", "done"), ("按轻重排好", "pending")]), say("好了。"), say("还差排序，我先说到这。")],
         lambda r, _: _want("unfinished" in (r.get("asks") or []), f"没拦：{r.get('asks')}")),
    Item("c2", CHECK, "说做过却没用工具提醒一次", "GitHub 上那个仓库现在怎么样",
         [say("我刚查了 GitHub 上的仓库，情况是这样的：一切正常。"), say("我没真去查，要我现在查吗？")],
         lambda r, _: _want("claims" in (r.get("asks") or []), f"没拦：{r.get('asks')}")),
    Item("c3", CHECK, "动过手要检查员查", "建个 b.txt 写上 1",
         [call("write_file", path="b.txt", content="1"), say("建好了 b.txt。"), PASS_VERDICT],
         lambda r, _: _want(bool(r.get("verdict")), "没检查")),
    # 汇报：做完记成“已完成”；没做完记成失败、说清为什么
    Item("e1", REPORT, "答完记成已完成", "你好呀", [say("你好～")],
         lambda r, _: _want(r.get("outcome") == "used" and r.get("status") == "completed", f"记成 {r}")),
    Item("e2", REPORT, "没做完记成失败并说原因", "在吗？", [BROKEN],
         lambda r, res: _want(r.get("outcome") == "failed" and "没做完" in str(r.get("why") or "") and not res.ok,
                              f"记成 {r}")),
]


class _ScriptLLM:
    """按剧本说话的假模型；剧本里写 _raise 的那一步装作连不上。"""

    def __init__(self, script: list[dict]):
        from ..models import MockLLM
        self._mock = MockLLM([s for s in script if "_raise" not in s])
        self._raise_at = [i for i, s in enumerate(script) if "_raise" in s]
        self._n = 0
        self.calls = self._mock.calls

    def chat(self, messages, tools=None, on_text=None, on_reasoning=None, on_alive=None):
        n, self._n = self._n, self._n + 1
        if n in self._raise_at:
            raise ConnectionError("模拟模型连不上")
        return self._mock.chat(messages, tools, on_text=on_text, on_reasoning=on_reasoning, on_alive=on_alive)


def run_item(item: Item, root: Path) -> dict:
    from ..agent import Agent
    from ..config import Settings
    from ..memory import ACTIVE, FileMemoryService, Memory
    from ..tools import ToolRegistry
    base = root / item.id
    work = base / "work"
    work.mkdir(parents=True, exist_ok=True)
    st = Settings(working_dir=work, data_dir=base / "data", max_steps=12)
    mem = FileMemoryService(st.memory_file)
    for i, text in enumerate(item.memories):
        mem.add(Memory(id=f"m{i}", content=text, kind="preference", status=ACTIVE, created_at=time.time() - 86400))
    agent = Agent(st, _ScriptLLM(item.script), ToolRegistry(st), mem)
    agent.progress = lambda _l: None
    t0 = time.time()
    try:
        res = agent.chat(item.said)
        ev = [e for e in agent.tasks.events(res.task_id) if e["type"] == "core.stages"]
        row = ((ev[-1].get("data") or {}).get("stages") or {}).get(item.stage, {}) if ev else {}
        why = item.expect(row, res) if ev else "没有记下 core.stages"
    except Exception as e:  # noqa: BLE001 — 一道题出错不影响别的题
        why = f"考的时候出错：{type(e).__name__}: {str(e)[:200]}"
    return {"id": item.id, "stage": item.stage, "title": item.title, "passed": not why, "why": why,
            "ms": int((time.time() - t0) * 1000)}


def run(items: list[Item] | None = None) -> dict:
    """考一遍程序这一半 → {stages: {段: {name, passed, total, failed: [...]}}, passed, total, seconds, results}。"""
    t0 = time.time()
    with tempfile.TemporaryDirectory(prefix="yuandai-stage-exam-") as d:
        results = [run_item(it, Path(d)) for it in (items or ITEMS)]
    stages = {}
    for s in STAGES:
        rs = [r for r in results if r["stage"] == s]
        stages[s] = {"name": WORD[s], "passed": sum(r["passed"] for r in rs), "total": len(rs),
                     "failed": [{"id": r["id"], "title": r["title"], "why": r["why"]} for r in rs if not r["passed"]],
                     **({"model_suite": MODEL_SUITES[s]} if s in MODEL_SUITES else {})}
    return {"stages": stages, "passed": sum(r["passed"] for r in results), "total": len(results),
            "seconds": round(time.time() - t0, 2), "results": results}


if __name__ == "__main__":       # python -m yuandai.core.exams
    out = run()
    for s, v in out["stages"].items():
        mark = "✓" if v["passed"] == v["total"] else "✗"
        print(f"{mark} {v['name']} {v['passed']}/{v['total']}" + "".join(f"\n    ✗ {f['title']}：{f['why']}" for f in v["failed"]))
    print(f"共 {out['passed']}/{out['total']}，{out['seconds']} 秒")

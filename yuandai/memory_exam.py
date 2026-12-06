"""记忆考试：把一段“几个月的聊天”交给远黛的自动整理，再在一个新对话里问她，看记没记住、用没用对。

和能力评估（evals.py）的区别：能力评估每个任务从空白开始，考的是“做事”；记忆考试考的是整条记忆链——
  聊天 → 自动整理（memory_keeper，按聊天的日期记）→ 新对话里选进系统提示 / 用工具查 → 回答。
任何一环出问题都会丢分，报告里附上整理出来的全部记忆，方便看是“没记下来”还是“记下了没用上”。

- 任务集：evals/memory_exam.yaml（scenarios 是聊天，tasks 是问题，检查项和能力评估同一套）。
- 每段聊天只整理一次（每个日期一次，和平时“聊完停 20 秒整理”一样），所有问题共用整理结果；
  每道题在整理结果的一份拷贝上提问，互不影响。
- 整理用“后台的事”的模型（和平时一样），回答用当前的对话模型。
- 报告和能力评估放在一起（data/evals/），suite 字段是 "memory"；自我改进不会拿它当基准。

**大考**（crowd，2026-11-27）：平时用久了记忆会有几百条，放不进系统提示，只能挑。小考的记忆量放得下，考不出“挑得准不准”。
大考在整理完以后再混进 crowd 条别的、琐碎的记忆（`add_noise`，日期分布在这几个月里，内容和题目无关、不和答案冲突），
然后像平时空闲时一样让后台的模型判断哪些该“常记着”（memory_core），再提问。报告里写着混进了多少条、
哪些真记忆被判成常记着、有几条琐事也被判成了常记着。
"""
from __future__ import annotations

import dataclasses
import datetime as dt
import hashlib
import json
import shutil
import sys
import tempfile
import time
from pathlib import Path
from typing import Any, Callable
from urllib.parse import urlparse

import yaml

from . import evals
from .agent import MODEL_ERROR_PREFIX, Agent
from .config import PROJECT_ROOT, Settings
from .memory import ACTIVE, KINDS, FileMemoryService, day_label, describe
from .memory_keeper import PROMPT as KEEPER_PROMPT, MemoryKeeper
from .tasks import ANSWERED
from .memory import Memory

DEFAULT_EXAM = PROJECT_ROOT / "evals" / "memory_exam.yaml"
SUITE = "memory"
SESSION_HOUR = 20              # 聊天发生在那天晚上 8 点（每轮隔 2 分钟）
ASK_HOUR = 10                  # 提问在那天上午 10 点
KEEPER_RETRY_WAITS = (5, 20)   # 整理失败（看不懂回复、被限流）后再试两次
ANSWER_ONLY = {"answer_contains", "answer_humanlike", "answer_contains_any", "answer_not_contains", "answer_matches", "answer_not_matches",
               "answer_max_chars",
               "max_tool_calls", "tool_used", "memory_active_contains", "memory_negated_contains"}


# ---------------------------------------------------------------- 任务集

def load_exam(path: Path | None = None) -> dict:
    with open(path or DEFAULT_EXAM, encoding="utf-8") as f:
        data = yaml.safe_load(f) or {}
    problems = lint_exam(data)
    if problems:
        raise ValueError("记忆考试题目有问题：" + "；".join(problems))
    return {"version": data.get("version", 0), "scenarios": data.get("scenarios") or {},
            "tasks": data.get("tasks") or [], "path": str(path or DEFAULT_EXAM)}


def _date(s: Any) -> dt.date | None:
    try:
        return dt.date.fromisoformat(str(s))
    except (TypeError, ValueError):
        return None


def lint_exam(data: dict) -> list[str]:
    problems = evals.lint_suite({"tasks": data.get("tasks") or []})
    scenarios = data.get("scenarios") or {}
    if not scenarios:
        problems.append("没有聊天（scenarios）")
    last_of: dict[str, dt.date] = {}
    for name, sessions in scenarios.items():
        prev = None
        for i, s in enumerate(sessions or []):
            d = _date((s or {}).get("date"))
            if d is None:
                problems.append(f"聊天 {name} 第 {i + 1} 段的日期不对：{(s or {}).get('date')}")
                continue
            if prev and d < prev:
                problems.append(f"聊天 {name} 第 {i + 1} 段的日期比上一段早")
            prev = d
            turns = (s or {}).get("turns") or []
            if not turns or any(not isinstance(t, list) or len(t) != 2 or not all(isinstance(x, str) for x in t)
                                for t in turns):
                problems.append(f"聊天 {name} 第 {i + 1} 段的 turns 要写成 [用户的话, 远黛的话]")
        if prev:
            last_of[name] = prev
    for t in data.get("tasks") or []:
        tid = t.get("id") or "?"
        sc = t.get("scenario")
        if sc not in scenarios:
            problems.append(f"{tid} 的 scenario 不存在：{sc}")
        ask = _date(t.get("ask_date"))
        if ask is None:
            problems.append(f"{tid} 的 ask_date 不对：{t.get('ask_date')}")
        elif sc in last_of and ask < last_of[sc]:
            problems.append(f"{tid} 的提问日期早于聊天的最后一天")
        for c in t.get("checks") or []:
            if isinstance(c, dict) and c and next(iter(c)) not in ANSWER_ONLY:
                problems.append(f"{tid} 的检查 {next(iter(c))} 在记忆考试里用不上（没有文件）")
    return problems


def _ts(date: str, hour: int, minute: int = 0) -> float:
    d = dt.date.fromisoformat(str(date))
    return time.mktime((d.year, d.month, d.day, hour, minute, 0, 0, 0, -1))


def runtime_fingerprint(guidance: list[str]) -> str:
    """能力评估的指纹 + 整理记忆提示词：两边哪个改了，成绩都不再直接可比。"""
    h = hashlib.sha256(KEEPER_PROMPT.encode("utf-8")).hexdigest()[:6]
    return f"{evals.runtime_fingerprint(guidance)}+k{h}"


# ---------------------------------------------------------------- 大考：混进别的记忆

# 和题目无关、不和答案冲突：不出现用户住哪/在哪工作、车、自己的生日、妹妹、猫、咖啡、花生、生食、日语、釜山这些
_NOISE_PEOPLE = ["小林", "阿杰", "王姐", "老周", "佳佳", "陈哥", "小美", "大刘", "阿May", "舅舅", "室友小赵", "同事 Kevin"]
_NOISE_PLACES = ["成都", "厦门", "青岛", "大理", "苏州", "西安", "长沙", "重庆", "南京", "武汉", "昆明", "三亚"]
_NOISE_FOODS = ["火锅", "螺蛳粉", "烤鸭", "煎饼", "拉面", "披萨", "麻辣烫", "粤式早茶", "炸鸡", "牛排", "饺子", "烧烤"]
_NOISE_THINGS = ["耳机", "机械键盘", "跑鞋", "相机", "吉他", "自行车", "平板", "显示器", "投影仪", "台灯", "书架", "空气净化器"]
_NOISE_ACTS = ["跑步", "游泳", "瑜伽", "爬山", "看展", "打羽毛球", "练字", "做陶艺", "钓鱼", "画画", "看话剧", "骑行"]
_NOISE_TPL = [   # 和真实整理出来的一样，大多是“关于你的事”和“喜好习惯”
    ("用户周末常和{p}去{a}", "preference"), ("用户觉得{f}一般般，不太爱吃", "preference"), ("用户{y}年去过{c}出差", "event"),
    ("用户的朋友{p}在{c}工作", "fact"), ("用户买了新的{t}，用着还行", "fact"), ("用户想学{a}但一直没开始", "plan"),
    ("用户和{p}约过一起吃{f}", "event"), ("用户的{t}坏了，在考虑换", "fact"), ("用户上次在{c}吃的{f}很好吃", "preference"),
    ("用户觉得{p}最近压力很大", "fact"), ("用户打算年底换{t}", "plan"), ("用户每周有一天晚上{a}", "preference"),
    ("用户公司在讨论{c}那边的合作项目", "fact"), ("用户说{p}很会挑{t}", "fact"), ("用户喜欢看讲{c}的纪录片", "preference"),
    ("用户和{p}是大学同学", "fact"), ("用户喜欢{a}完去吃{f}", "preference"), ("用户觉得{c}的冬天太冷", "preference"),
]


CROWD = 300        # 大考默认混进多少条别的记忆（用了几个月的量级）


def add_noise(memory: FileMemoryService, n: int, start: float, end: float, seed: int = 7) -> int:
    """混进 n 条琐碎的记忆（编号 noise…），日期均匀分布在 start～end 之间。返回实际加了几条（去掉重复的）。"""
    import random
    rnd = random.Random(seed)
    seen, added = set(), 0
    tries = 0
    while added < n and tries < n * 20:
        tries += 1
        tpl, kind = rnd.choice(_NOISE_TPL)
        text = tpl.format(p=rnd.choice(_NOISE_PEOPLE), c=rnd.choice(_NOISE_PLACES), f=rnd.choice(_NOISE_FOODS),
                          t=rnd.choice(_NOISE_THINGS), a=rnd.choice(_NOISE_ACTS), y=rnd.choice([2019, 2021, 2023, 2024]))
        if text in seen:
            continue
        seen.add(text)
        memory.add(Memory(id=f"noise{added}", content=text, kind=kind, source="user_stated", via="auto",
                          created_at=start + rnd.random() * max(0.0, end - start)))
        added += 1
    return added


def crowd_scenario(built: dict, sessions: list[dict], crowd: int, keeper_llm_getter: Callable[[], Any],
                   should_stop: Callable[[], bool] = lambda: False) -> None:
    """整理好的结果里混进 crowd 条琐碎的记忆，再让后台的模型判断哪些该常记着（和平时空闲时一样）。结果写进 built。"""
    from .memory import EPISODE, LESSON
    from .memory_core import CoreIndex
    mem_dir = Path(built["data"]) / "memory"
    memory = FileMemoryService(mem_dir / "facts.jsonl")
    first = _ts(sessions[0]["date"], 9) - 120 * 86400        # 从第一段聊天前四个月，到最后一段聊天之后几天（之后也一直在聊）
    last = _ts(sessions[-1]["date"], 23) + 6 * 86400
    built["crowd"] = add_noise(memory, crowd, first, last)
    core = CoreIndex(mem_dir / "core.json")
    from .memory import NOT_ABOUT_HIM
    facts = [m for m in memory.list_all() if m.status == ACTIVE and m.kind not in NOT_ABOUT_HIM]
    for _attempt in range(3):          # 模型的回答不合格式的那批，再判断两次
        try:
            core.classify(facts, keeper_llm_getter, limit=10 ** 6, should_stop=should_stop)
        except Exception as e:  # noqa: BLE001 — 连不上、限流：说明不了能力
            built["error"], built["model_error"] = f"判断哪些记忆该常记着时出错：{type(e).__name__}: {e}", True
            break
        if not core.pending(facts) or should_stop():
            break
    built["unjudged"] = len(core.pending(facts))
    built["core"] = core.stats()
    built["noise_core"] = sum(1 for m in facts if m.id.startswith("noise") and core.is_core(m.id))
    built["memories"] = [dict(x, core=core.is_core(x["id"])) for x in built["memories"]]


# ---------------------------------------------------------------- 整理聊天

def build_scenario(name: str, sessions: list[dict], root: Path, keeper_llm_getter: Callable[[], Any],
                   should_stop: Callable[[], bool] = lambda: False,
                   on_session: Callable[[int, int, str], None] | None = None,
                   sleep: Callable[[float], None] = time.sleep) -> dict:
    """把聊天按日期一段段写进对话日志，每段写完整理一次。返回
    {"data": 数据目录, "error": "", "model_error": bool, "memories": [...], "seconds": n, "calls": 整理次数}。"""
    data = root / name / "data"
    mem_dir = data / "memory"
    mem_dir.mkdir(parents=True, exist_ok=True)
    chat_log = mem_dir / "chat_history.jsonl"
    memory = FileMemoryService(mem_dir / "facts.jsonl")
    keeper = MemoryKeeper(memory, chat_log, mem_dir / "keeper.json", llm_getter=keeper_llm_getter)
    t0 = time.time()
    out = {"data": data, "error": "", "model_error": False, "memories": [], "seconds": 0.0, "calls": 0}
    for i, s in enumerate(sessions):
        if should_stop():
            out["error"] = "停止了"
            break
        if on_session:
            on_session(i, len(sessions), str(s["date"]))
        with open(chat_log, "a", encoding="utf-8") as f:
            for k, (user, assistant) in enumerate(s["turns"]):
                f.write(json.dumps({"t": _ts(s["date"], SESSION_HOUR, 2 * k), "user": user, "assistant": assistant},
                                   ensure_ascii=False) + "\n")
        result: dict = {}
        for wait in (0, *KEEPER_RETRY_WAITS):
            if wait:
                sleep(wait)
            if should_stop():
                break
            result = keeper.process_pending()
            out["calls"] += 1
            if result.get("ok"):
                break
        if not result.get("ok"):
            err = result.get("error") or "停止了"
            out["error"] = f"整理 {s['date']} 的聊天没成功：{err}"
            out["model_error"] = "看不懂" not in err      # 回复看不懂算整理没做好；连不上、限流说明不了能力
            break
    out["memories"] = memory_snapshot(memory)
    out["seconds"] = round(time.time() - t0, 1)
    return out


def memory_snapshot(memory: FileMemoryService) -> list[dict]:
    """整理出来的全部记忆（报告里看“到底记下了什么”）。"""
    mems = memory.list_all()
    info = describe(mems)
    return [{"id": m.id, "kind": KINDS.get(m.kind, "其他"), "content": m.content,
             "date": day_label(m.created_at) if m.created_at else "",
             "state": info.get(m.id, {}).get("state", "active" if m.status == ACTIVE else "denied"),
             "guessed": m.source == "agent_inferred"} for m in sorted(mems, key=lambda m: m.created_at)]


# ---------------------------------------------------------------- 提问

def ask(task: dict, scenario_data: Path, settings: Settings, llm_factory: Callable[[Settings], Any] | None = None,
        should_stop: Callable[[], bool] | None = None, on_wait: Callable[[float, int, str], None] | None = None,
        guidance: list[str] | None = None) -> dict:
    """在整理结果的一份拷贝上开一个新对话问一个问题，按检查项打分。结果的格式和能力评估一样。"""
    tmp = Path(tempfile.mkdtemp(prefix="yuandai-memexam-"))
    work, data = tmp / "work", tmp / "data"
    work.mkdir()
    shutil.copytree(scenario_data, data)
    s = dataclasses.replace(settings, working_dir=work, data_dir=data, tidy=False, allow_shell=False,
                            allow_read_outside_root=False, allow_write_outside_root=False)
    memory = FileMemoryService(s.memory_file)
    llm = (llm_factory or evals._default_llm)(s)
    if on_wait is not None and hasattr(llm, "on_wait"):
        llm.on_wait = on_wait
    agent = Agent(s, llm, memory=memory, guidance=list(guidance or []))
    agent.progress = lambda _l: None
    now = _ts(task["ask_date"], ASK_HOUR)
    agent.now = lambda: now
    tools: list[str] = []

    def on_step(step) -> None:
        if step.kind == "tool_call":
            tools.append(step.data.get("name", ""))

    t0 = time.time()
    try:
        r = agent.chat(str(task["prompt"]), on_step=on_step, should_stop=should_stop)
        answer, status, error, model_calls = r.answer, r.status, r.error, r.model_calls
        verify_calls, verification = r.verify_calls, r.verification
    except Exception as e:  # noqa: BLE001 — 一道题出错不能中断整场考试
        answer, status, error = "", "failed", f"远黛内部出错：{type(e).__name__}: {e}"
        model_calls, verify_calls, verification = 0, 0, None
    seconds = round(time.time() - t0, 1)
    checks = evals.grade(task, work, answer, tools, status, {}, error, memory.list_all())
    shutil.rmtree(tmp, ignore_errors=True)
    return _result(task, all(c["ok"] for c in checks), checks, answer=answer, status=status, error=error,
                   tools=tools, model_calls=model_calls, verify_calls=verify_calls,
                   verification=(verification or {}).get("verdict"), seconds=seconds,
                   model_error=status not in ANSWERED and (error or "").startswith(MODEL_ERROR_PREFIX))


def _result(task: dict, passed: bool, checks: list[dict], **kw) -> dict:
    r = {"id": task["id"], "category": task["category"], "title": task["title"], "prompt": task["prompt"],
         "held_out": False, "passed": passed, "checks": checks, "model_error": False, "answer": "", "status": "failed",
         "error": "", "tools": [], "model_calls": 0, "verify_calls": 0, "verification": None, "seconds": 0.0,
         "scenario": task["scenario"], "ask_date": str(task["ask_date"])}
    r.update(kw)
    r["answer"], r["error"] = (r["answer"] or "")[:1500], (r["error"] or "")[:500]
    return r


# ---------------------------------------------------------------- 整场

def run_exam(settings: Settings, exam: dict | None = None, ids: list[str] | None = None,
             llm_factory: Callable[[Settings], Any] | None = None,
             keeper_llm_getter: Callable[[], Any] | None = None,
             on_progress: Callable[[dict], None] | None = None,
             should_stop: Callable[[], bool] | None = None,
             check_first: bool = False, guidance: list[str] | None = None,
             sleep: Callable[[float], None] = time.sleep, crowd: int = 0) -> dict:
    """keeper_llm_getter：整理记忆用的模型（平时是“后台的事”的模型）；None 表示和回答用同一个。
    crowd：大考——整理完再混进这么多条琐碎的记忆（见文件开头）。"""
    exam = exam or load_exam()
    if guidance is None:
        from .improve import GuidanceStore
        guidance = GuidanceStore(settings.data_dir).active()["rules"]
    tasks = [t for t in exam["tasks"] if not ids or t["id"] in ids]
    stop = should_stop or (lambda: False)
    if keeper_llm_getter is None:
        shared = (llm_factory or evals._default_llm)(settings)
        keeper_llm_getter = lambda: shared  # noqa: E731
    results: list[dict] = []

    def tell(current: str, index: int | None = None) -> None:
        if on_progress:
            on_progress({"index": len(results) if index is None else index, "total": len(tasks),
                         "current": current, "results": results})

    report: dict[str, Any] = {
        "id": time.strftime("e%Y%m%d-%H%M%S"),   # 和能力评估同一种编号：历史按时间排在一起
        "suite": SUITE,
        "started": time.time(),
        "suite_version": exam["version"],
        "model": settings.model,
        "keeper_model": _label(keeper_llm_getter),
        "base_url_host": urlparse(settings.base_url).netloc or settings.base_url,
        "runtime": runtime_fingerprint(guidance),
        "guidance": list(guidance),
        "verify": settings.verify,
        "results": results,
        "scenarios": {},
        "stopped": False,
        "aborted": "",
        "crowd": int(crowd or 0),
    }
    if check_first and tasks:
        tell("检查模型连接")
        problem = evals.preflight(settings, llm_factory)
        if problem:
            report["aborted"] = "记忆考试没有开始：用当前设置调用模型失败。" + problem
            tasks = []
    root = Path(tempfile.mkdtemp(prefix="yuandai-memexam-build-"))
    try:
        for name in dict.fromkeys(t["scenario"] for t in tasks):   # 按题目里出现的顺序，只整理用得上的
            if stop():
                break
            built = build_scenario(
                name, exam["scenarios"][name], root, keeper_llm_getter, stop,
                on_session=lambda i, n, date: tell(f"整理聊天（第 {i + 1}/{n} 段，{date}）"), sleep=sleep)
            if crowd and not built["error"] and not stop():
                tell(f"混进 {crowd} 条别的记忆，让她判断哪些该常记着")
                crowd_scenario(built, exam["scenarios"][name], crowd, keeper_llm_getter, stop)
            report["scenarios"][name] = {k: built[k] for k in ("error", "model_error", "memories", "seconds", "calls",
                                                                "crowd", "core", "noise_core", "unjudged") if k in built}
            mine = [t for t in tasks if t["scenario"] == name]
            if built["error"]:
                if stop():
                    break
                for t in mine:
                    results.append(_result(t, False, [{"check": "聊天整理好了", "ok": False, "detail": built["error"]}],
                                           error=built["error"], model_error=built["model_error"]))
                if built["model_error"]:
                    report["aborted"] = "记忆考试停止了：" + built["error"]
                    break
                continue
            for t in mine:
                if stop():
                    break
                title = t["title"]

                def on_wait(seconds: float, attempt: int, reason: str, title=title) -> None:
                    tell(f"{title}（{reason}，等 {round(seconds)} 秒后第 {attempt} 次重试）")

                tell(title)
                results.append(ask(t, built["data"], settings, llm_factory, stop, on_wait, guidance))
            if report["aborted"]:
                break
        # 被限流的题最后补做一次
        if not report["aborted"] and not stop():
            by_id = {t["id"]: t for t in tasks}
            for k, r in enumerate(results):
                name = r.get("scenario")
                if not r["model_error"] or report["scenarios"].get(name, {}).get("error") or stop():
                    continue
                tell("补做：" + r["title"], k)
                again = ask(by_id[r["id"]], root / name / "data", settings, llm_factory, stop, None, guidance)
                again["retried"] = True
                results[k] = again
    finally:
        shutil.rmtree(root, ignore_errors=True)
    report["stopped"] = stop()
    report["finished"] = time.time()
    report["summary"] = evals.summarize_results(results)
    report["summary"]["keeper_calls"] = sum(s.get("calls", 0) for s in report["scenarios"].values())
    report["complete"] = not report["aborted"] and not report["stopped"] and len(results) == len(
        [t for t in exam["tasks"] if not ids or t["id"] in ids])
    return report


def _label(getter: Callable[[], Any]) -> str:
    try:
        from .routing import label_of
        return label_of(getter())
    except Exception:  # noqa: BLE001
        return ""


# ---------------------------------------------------------------- 命令行

def main(argv: list[str] | None = None) -> int:
    from .config import load_settings
    argv = sys.argv[1:] if argv is None else argv
    settings = load_settings()
    exam = load_exam()
    print(f"远黛记忆考试：{len(exam['tasks'])} 道题，模型 {settings.model}")

    def progress(p: dict) -> None:
        print(f"[{min(p['index'] + 1, p['total'])}/{p['total']}] {p['current']} …", flush=True)

    crowd = 0
    if "--crowd" in argv:           # 大考：python -m yuandai.memory_exam --crowd [条数] [题号…]
        i = argv.index("--crowd")
        nxt = argv[i + 1] if i + 1 < len(argv) else ""
        crowd = int(nxt) if nxt.isdigit() else CROWD
        argv = argv[:i] + argv[i + (2 if nxt.isdigit() else 1):]
        print(f"大考：整理完再混进 {crowd} 条别的记忆")
    report = run_exam(settings, exam, ids=argv or None, on_progress=progress, check_first=True, crowd=crowd)
    if report["aborted"]:
        print(report["aborted"])
    for r in report["results"]:
        bad = "；".join(f"{c['check']}：{c['detail']}" for c in r["checks"] if not c["ok"])
        print(f"  {'✓' if r['passed'] else '✗'} [{r['category']}] {r['title']}" + (f"（{bad}）" if bad else ""))
    s = report["summary"]
    path = evals.save_report(report, settings.data_dir)
    for name, sc in report["scenarios"].items():
        if sc.get("crowd"):
            print(f"  {name}：混进 {sc['crowd']} 条，判成常记着的 {(sc.get('core') or {}).get('core', 0)} 条"
                  f"（其中琐事 {sc.get('noise_core', 0)} 条），没判断完 {sc.get('unjudged', 0)} 条")
    print(f"\n通过 {s['passed']}/{s['valid']}（{s['rate']:.0%}），用时 {s['seconds']} 秒")
    print(f"报告：{path}")
    return 0 if s["passed"] == s["total"] else 1


if __name__ == "__main__":
    raise SystemExit(main())

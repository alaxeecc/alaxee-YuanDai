"""从自己走过的弯路里学（detours.py + Evolver.learn_detours）。"""
from __future__ import annotations

import json
import time

from yuandai import detours
from yuandai.agent import Agent
from yuandai.config import Settings
from yuandai.evolve import Evolver
from yuandai.memory import ACTIVE, LESSON, NEGATED, FileMemoryService, Memory
from yuandai.models import MockLLM
from yuandai.tools import ToolRegistry


def ev_(type_, **data):
    return {"type": type_, "data": data}


def trace(*steps):
    """steps: (工具名, 参数, 结果, 成功没有)。"""
    out = []
    for i, (name, args, result, ok) in enumerate(steps):
        out.append(ev_("tool.called", name=name, call_id=f"c{i}", arguments=args))
        out.append(ev_("tool.finished", name=name, call_id=f"c{i}", ok=ok, unknown=False, result_preview=result))
    return out


LS_ERR = "[exit=1]\nls : 找不到与参数名称“la”匹配的参数。所在位置 行:1 字符: 4"
WIN = trace(("run_command", {"command": "ls -la D:/"}, LS_ERR, True),
            ("run_command", {"command": "Get-ChildItem D:/"}, "[exit=0]\n目录: D:\\ ...", True),
            ("read_file", {"path": "x.txt"}, "第一行", True))


def test_find_stumbles_and_recoveries():
    slips = detours.stumbles(WIN)
    assert [(s["tool"], s["i"]) for s in slips] == [("run_command", 1)] and "ls -la" in slips[0]["args"]
    assert detours.recovered(WIN) == ["run_command"]
    text = detours.trace_text(WIN)
    assert "1. run_command" in text and "→ 出错" in text and "2. run_command" in text and "→ 成功" in text
    # 出错了但没走通、或者根本没出错：不算弯路
    stuck = trace(("read_file", {"path": "a"}, "错误：文件不存在", False))
    assert detours.stumbles(stuck) and detours.recovered(stuck) == []
    assert detours.recovered(trace(("read_file", {"path": "a"}, "内容", True))) == []
    # 结果不明的不算出错
    assert detours.stumbles([ev_("tool.finished", name="x", ok=False, unknown=True)]) == []


def turn(task_id="t1", user="看看 D 盘根目录有什么", t=None, **kw):
    return {"t": t or time.time(), "user": user, "assistant": "D 盘里有……", "task_id": task_id, "status": "completed",
            "tool_calls": 3, "verdict": "pass", **kw}


class Teacher:
    def __init__(self, *answers):
        self.answers = list(answers)
        self.prompts = []

    def chat(self, messages, tools=None):
        self.prompts.append(messages[-1]["content"])
        return {"role": "assistant", "content": json.dumps(self.answers.pop(0), ensure_ascii=False)}


def make(tmp_path, teacher, traces):
    mem = FileMemoryService(tmp_path / "memory.json")
    ev = Evolver(tmp_path, llm_getter=lambda: teacher, memory_getter=lambda: mem, trace_getter=lambda tid: traces.get(tid, []))
    return ev, mem


NOTE = "这台电脑是 Windows，run_command 要用 PowerShell 的写法（Get-ChildItem 而不是 ls -la）"


def test_learns_a_tool_note_from_a_detour_and_shows_it_in_the_tool(tmp_path):
    teacher = Teacher({"tool": "run_command", "note": NOTE})
    ev, mem = make(tmp_path, teacher, {"t1": WIN})
    rec = ev.observe([turn()], [])
    assert rec[0]["stumbles"][0]["tool"] == "run_command"
    notices = []
    out = ev.learn_detours(notify=notices.append)
    assert [c["kind"] for c in out] == ["detour"] and notices and "run_command" in notices[0]
    assert "ls -la D:/" in teacher.prompts[0] and "看看 D 盘根目录" in teacher.prompts[0]
    m = next(x for x in mem.list_all() if x.kind == LESSON)
    assert m.content == NOTE and m.tags == ["tool:run_command"] and m.via == "evolve" and "找不到与参数名称" in m.evidence
    assert detours.tool_notes(mem.list_all()) == {"run_command": [NOTE]}
    assert ev.learn_detours() == []                 # 队列清空了，不重复学
    # 写进工具说明里；不再占“学到的做事方法”那一节
    s = Settings(working_dir=tmp_path, data_dir=tmp_path / "data", allow_shell=True)
    agent = Agent(s, MockLLM([]), ToolRegistry(s), mem)
    desc = {t["function"]["name"]: t["function"]["description"] for t in agent.tools.schemas()}
    assert "你自己用它时摸索出的经验：" + NOTE in desc["run_command"] and "摸索" not in desc["read_file"]
    _, related = agent.memory_prompt("看看 E 盘")
    assert m.id not in {x.id for x in related}


def test_gates(tmp_path):
    traces = {f"t{i}": WIN for i in range(6)}
    teacher = Teacher({"tool": "read_file", "note": "读文件前先确认路径"},          # 这个工具没走弯路
                      {"tool": "run_command", "note": "要" * 120},                    # 太长
                      {"tool": "run_command", "note": "密码是 abcd1234"},              # 像密钥
                      {"tool": "", "note": ""},                                        # 不值得记
                      {"tool": "run_command", "note": NOTE},
                      {"tool": "run_command", "note": NOTE.replace("写法", "语法")})   # 和已有的几乎一样
    ev, mem = make(tmp_path, teacher, traces)
    learned = []
    for i in range(6):
        ev.observe([turn(f"t{i}", user=f"第 {i} 件事")], [])
        learned += ev.learn_detours()
    assert [c["content"] for c in learned] == [NOTE]
    # 被纠正的、没做完的那几轮不算“走通了的弯路”
    ev2, _ = make(tmp_path / "b", Teacher(), {"t1": WIN})
    ev2.observe([turn(status="partial")], [])
    bad = turn(user="再看看")
    ev2.observe([bad], [{"turn": bad, "problem": "没看全", "evidence": "不对，还有隐藏文件"}])
    assert not ev2._state().get("detours")
    ev2.observe([turn(user="第三次")], [])
    assert len(ev2._state()["detours"]) == 1


def test_daily_cap_and_tool_cap(tmp_path):
    traces = {f"t{i}": WIN for i in range(10)}
    notes = ["列目录用 Get-ChildItem", "路径里有空格要加引号", "删除文件用 Remove-Item", "环境变量写成 $env:NAME",
             "命令连写用分号不用 &&", "查进程用 Get-Process", "下载文件用 Invoke-WebRequest", "解压用 Expand-Archive",
             "看文件开头用 Get-Content -TotalCount", "中文输出乱码先 chcp 65001"]
    teacher = Teacher(*[{"tool": "run_command", "note": n} for n in notes])
    ev, mem = make(tmp_path, teacher, traces)
    day0 = time.time()
    learned = []
    for i in range(4):                                                   # 同一天 4 次弯路：只学 3 条
        ev.observe([turn(f"t{i}", user=f"事 {i}")], [])
        learned += [c for c in ev.learn_detours(now=day0 + i) if c["kind"] == "detour"]
    assert len(learned) == detours.PER_DAY
    for i in range(4, 10):                                               # 之后几天接着学
        ev.observe([turn(f"t{i}", user=f"事 {i}")], [])
        learned += [c for c in ev.learn_detours(now=day0 + (i - 2) * 86400) if c["kind"] == "detour"]
    active = detours.tool_notes(mem.list_all())["run_command"]
    assert len(learned) > detours.TOOL_NOTES_MAX and len(active) == detours.TOOL_NOTES_MAX   # 每个工具最多 5 条
    assert active[-1] == learned[-1]["content"]                          # 换掉的是最旧的
    assert any(c.get("dropped") for c in learned)


def test_note_that_did_not_help_is_retired_by_practice(tmp_path):
    teacher = Teacher({"tool": "run_command", "note": NOTE})
    same = trace(("run_command", {"command": "ls -la C:/"}, LS_ERR.replace("4", "5"), True),
                 ("run_command", {"command": "dir C:/"}, "[exit=0]\n...", True))
    other = trace(("run_command", {"command": "python x.py"}, "[exit=1]\nModuleNotFoundError: No module named 'pandas'", True),
                  ("run_command", {"command": "pip install pandas"}, "[exit=0]", True))
    ev, mem = make(tmp_path, teacher, {"t1": WIN, "t2": same, "t3": other, "t4": same})
    ev.observe([turn("t1")], [])
    ev.learn_detours()
    mid = next(x.id for x in mem.list_all() if x.kind == LESSON)
    later = time.time() + 5
    ev.observe([turn("t2", user="C 盘呢", t=later)], [])
    ev.observe([turn("t3", user="跑一下脚本", t=later + 1)], [])        # 别的错，不算
    teacher.answers = [{"tool": "", "note": ""}] * 3
    assert all(c["kind"] != "retire" for c in ev.learn_detours())
    assert mem.get(mid).status == ACTIVE
    ev.observe([turn("t4", user="再看看 C 盘", t=later + 2)], [])
    out = ev.learn_detours()
    assert [c["kind"] for c in out] == ["retire"] and "没帮上" in out[0]["notice"]
    assert mem.get(mid).status == NEGATED and detours.tool_notes(mem.list_all()) == {}
    # 改掉的，下次总结时模型看得到“以前学过、后来发现没用”
    ev.observe([turn("t1", user="又一次", t=later + 3)], [])
    teacher.answers = [{"tool": "", "note": ""}]
    ev.learn_detours()
    assert "后来发现没用，改掉了" in teacher.prompts[-1]


def test_real_task_events_are_understood(tmp_path):
    """真的任务记录（Agent 写的）也认得：读一个不存在的文件出错，换了路径读成功。"""
    (tmp_path / "notes").mkdir()
    (tmp_path / "notes" / "a.txt").write_text("周会改到周五", encoding="utf-8")
    s = Settings(working_dir=tmp_path, data_dir=tmp_path / "data")
    llm = MockLLM([{"role": "assistant", "content": None, "tool_calls": [{"id": "c1", "name": "read_file", "arguments": {"path": "a.txt"}}]},
                   {"role": "assistant", "content": None, "tool_calls": [{"id": "c2", "name": "read_file", "arguments": {"path": "notes/a.txt"}}]},
                   {"role": "assistant", "content": "周会改到周五了", "tool_calls": []}])
    agent = Agent(s, llm, ToolRegistry(s), FileMemoryService(tmp_path / "m.json"))
    agent.verify_llm = MockLLM([{"role": "assistant", "content": '{"verdict": "pass", "reason": "ok", "problems": []}'}] * 3)
    res = agent.chat("周会改到哪天了？在 a.txt 里")
    events = agent.tasks.events(res.task_id)
    assert detours.recovered(events) == ["read_file"]
    assert detours.stumbles(events)[0]["err"].startswith("错误")


UPLOAD_ERR = ("错误：### Error\nError: The tool \"browser_file_upload\" can only be used when there is related modal state present.")
STUCK = trace(("browser__browser_snapshot", {}, "- button \"上传图片\" [ref=e256]", True),
              ("browser__browser_file_upload", {"paths": ["D:/yuandai/data/media/img-1.png"]}, UPLOAD_ERR, False),
              ("browser__browser_file_upload", {"paths": ["D:/yuandai/data/media/img-1.png"]}, UPLOAD_ERR, False))
GUESS = "网页上传文件前，先 browser_click 点上传按钮，等选择文件框出来再调用 browser_file_upload"


def test_learns_a_guess_when_she_never_got_it_to_work(tmp_path):
    """12-01：微店传商品图，browser_file_upload 两次报错、后来没再试成。以前只学走通了的弯路，这次什么都留不下。
    现在一直没弄成的也猜一条（带 guess，工具说明里注明还没验证）；之后用这个工具成功了就转正。"""
    teacher = Teacher({"tool": "browser__browser_file_upload", "note": GUESS})
    ok = trace(("browser__browser_click", {"ref": "e256"}, "File chooser opened", True),
               ("browser__browser_file_upload", {"paths": ["D:/a.png"]}, "已上传", True))
    ev, mem = make(tmp_path, teacher, {"t1": STUCK, "t2": ok})
    ev.observe([turn("t1", user="把记账表上架到微店", status="partial")], [])
    notices = []
    out = ev.learn_detours(notify=notices.append)
    assert [c["kind"] for c in out] == ["detour"] and out[0]["guess"] and "一直没弄成" in notices[0]
    assert "一直没弄成" in teacher.prompts[0] and "外部原因" in teacher.prompts[0] and "modal state" in teacher.prompts[0]
    m = next(x for x in mem.list_all() if x.kind == LESSON)
    assert detours.GUESS_TAG in m.tags and m.evidence.startswith("（没弄成时猜的）")
    assert detours.tool_notes(mem.list_all())["browser__browser_file_upload"] == [GUESS + "（上次没弄成时猜的，还没验证）"]
    # 后来照着做成了：转正
    ev.observe([turn("t2", user="再传一张", t=time.time() + 5)], [])
    out = ev.learn_detours(notify=notices.append)
    assert [c.get("confirmed") for c in out] == [True] and "管用了" in notices[-1]
    assert mem.get(m.id).status == NEGATED
    assert detours.tool_notes(mem.list_all())["browser__browser_file_upload"] == [GUESS]
    assert ev.learn_detours() == []                                     # 转正的不再检验成猜测


def test_wrong_guess_is_dropped_after_the_same_error_once(tmp_path):
    teacher = Teacher({"tool": "browser__browser_file_upload", "note": GUESS})
    ev, mem = make(tmp_path, teacher, {"t1": STUCK, "t2": STUCK})
    ev.observe([turn("t1", user="上架", status="partial")], [])
    ev.learn_detours()
    mid = next(x.id for x in mem.list_all() if x.kind == LESSON)
    ev.observe([turn("t2", user="再试一次", status="partial", t=time.time() + 5)], [])
    teacher.answers = [{"tool": "", "note": ""}]
    out = ev.learn_detours()
    assert out and out[0]["kind"] == "retire" and mem.get(mid).status == NEGATED
    assert "后来发现没用，改掉了" in teacher.prompts[-1]                # 再猜时看得到猜错过的


def test_stuck_ones_are_found_and_model_errors_are_not_learned_from(tmp_path):
    assert detours.unsolved(STUCK) == ["browser__browser_file_upload"] and detours.unsolved(WIN) == []
    assert detours.succeeded(STUCK) == ["browser__browser_snapshot"]
    ev, _ = make(tmp_path, Teacher(), {"t1": STUCK})
    ev.observe([turn("t1", error="模型调用失败：超时")], [])
    assert not ev._state().get("detours")

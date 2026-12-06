"""出了错先查原因（diagnose.py + LoopWatch 的“同样的错”“不再原样重跑”）：用 12-06 NEON ASSAULT 那次真实走过的弯路做题。"""
from __future__ import annotations

import time
from pathlib import Path
from types import SimpleNamespace

import pytest

from yuandai import diagnose as dg
from yuandai.agent import Agent
from yuandai.config import Settings
from yuandai.memory import FileMemoryService
from yuandai.models import MockLLM
from yuandai.planning import LoopWatch
from yuandai.tools import Tool, ToolRegistry


def job(jid, command, running=False, stopped=True, code=None, ended=None):
    return SimpleNamespace(id=jid, command=command, name="", running=running, stopped=stopped, code=code,
                           ended=ended or time.time(), label=lambda: command)


# ---------------------------------------------------------------- JS 语法粗查

@pytest.mark.parametrize("code", [
    "async (page) => {\n  const r = await page.evaluate(() => document.querySelector('#a').textContent);\n  return r;\n}",
    "async (page) => { const s = `w=${innerWidth} h=${(1 + 2)}`; return s.replace(/[)(]/g, ''); }",
    "async (page) => {\n  // 说明里带括号 ( 和引号 ' 也没事\n  /* 块注释 { */\n  return 'a(b' + \"c]\" + (4 / 2);\n}",
    "async (page) => { return '中文（全角）也在字符串里'; }",
])
def test_js_problem_accepts_valid_code(code):
    assert dg.js_problem(code) is None


def test_js_problem_finds_the_usual_causes():
    # JSON 里写的 \n 解析成了真的换行：字符串没在这一行结束（她最常见的 Invalid or unexpected token）
    at, why = dg.js_problem("async (page) => {\n  const s = ['a', 'b'].join('\n');\n  return s;\n}")
    assert at == 2 and "没在这一行结束" in why and "\\\\n" in why
    at, why = dg.js_problem("async (page) => {\n  return 1;\n};")
    assert "分号" in why
    at, why = dg.js_problem("async (page) => {\n  if (a] { return 1; }\n}")
    assert at == 2 and "对不上" in why
    at, why = dg.js_problem("async (page) => {\n  return foo（1）;\n}")
    assert at == 2 and "中文标点" in why
    at, why = dg.js_problem("async (page) => {\n  const a = [1, 2;\n  return a;\n")
    assert "对不上" in why or "没有闭合" in why
    at, why = dg.js_problem("async (page) => { return 1; } // 结束")
    assert "注释" in why


def test_syntax_clue_points_at_the_line_only_for_code_tools():
    code = "async (page) => {\n  const s = ['a'].join('\n');\n  return s;\n}"
    text = dg.syntax_clue("browser__browser_run_code_unsafe", {"code": code}, "错误：### Error\nSyntaxError: Invalid or unexpected token")
    assert text.startswith(dg.HEAD) and "第 2 行" in text and "join(" in text
    assert dg.syntax_clue("run_command", {"code": code}, "SyntaxError") == ""
    ok = dg.syntax_clue("browser__browser_evaluate", {"function": "() => 1"}, "SyntaxError: x")
    assert "拆成几小段" in ok                         # 查不出就直说查不出，给个能找到原因的办法


# ---------------------------------------------------------------- 连不上本机网址

def test_refused_names_the_server_she_stopped_herself():
    err = "错误：### Error\npage.goto: net::ERR_CONNECTION_REFUSED at http://localhost:8766/index.html"
    stopped = job("job1-54604", "python -m http.server 8766", stopped=True)
    text, kind = dg.clue("browser__browser_navigate", {"url": "http://localhost:8766/index.html"}, err, [stopped])
    assert kind == "refused" and "job1-54604" in text and "被结束了" in text and "start_command" in text
    # 自己退出的
    died = job("job2-1", "python -m http.server 8766", stopped=False, code=1)
    assert "自己退出了，退出码 1" in dg.clue("x", {}, err, [died])[0]
    # 不写端口的 http.server 默认 8000
    err8000 = "net::ERR_CONNECTION_REFUSED at http://127.0.0.1:8000/"
    assert "job3-1" in dg.clue("x", {}, err8000, [job("job3-1", "python -m http.server")])[0]
    # 一个服务都没开：说清楚不是网络问题
    text, _ = dg.clue("x", {}, err, [])
    assert "没有程序在听" in text and "不是网络问题" in text
    # 外网连不上不归这里管
    assert dg.clue("x", {}, "net::ERR_CONNECTION_REFUSED at https://example.com/", []) == ("", "")


def test_browser_file_root_and_null_and_touch():
    text, kind = dg.clue("browser__browser_run_code_unsafe", {"filename": "_na_resize_test.js"},
                         "错误：ENOENT: no such file or directory, open '_na_resize_test.js'", [], Path("/d/mcp-files"))
    assert kind == "file_root" and str(Path("/d/mcp-files") / "browser") in text
    assert dg.clue("read_file", {"path": "a"}, "错误：文件不存在", [], Path("/d"))[1] != "file_root"   # 自己的工具不算
    text, kind = dg.clue("browser__browser_run_code_unsafe", {"code": "x"},
                         "TypeError: Cannot read properties of null (reading 'getBoundingClientRect')")
    assert kind == "null" and "getBoundingClientRect" in text and "没找到元素" in text
    assert dg.clue("b__run_code", {}, "Error: hasTouch must be enabled on the browser context")[1] == "touch"
    assert dg.clue("read_file", {}, "错误：文件太大") == ("", "")


# ---------------------------------------------------------------- 同样的错 / 不再原样重跑

def test_loop_watch_same_error_then_blocks_identical_failed_call():
    w = LoopWatch()
    err = "错误：### Error\nSyntaxError: Invalid or unexpected token"
    a, b = {"code": "A"}, {"code": "B"}
    assert w.after_tool("run_code", a, err) == ""
    hint = w.after_tool("run_code", b, err)                     # 换了代码、还是同一个错
    assert "第 2 次报同样的错" in hint and "SyntaxError: Invalid or unexpected token" in hint
    assert w.blocked("run_code", a) == ""                       # 一模一样的只失败过一次：还让跑
    w.after_tool("run_code", a, err)
    blocked = w.blocked("run_code", a)
    assert blocked.startswith("错误：这次没有执行") and "SyntaxError" in blocked
    assert w.blocked("run_code", {"code": "C"}) == ""           # 改过的照常跑
    w.after_tool("read_file", {"path": "x"}, "好")              # 有一步成功了：环境可能变了，可以再试
    assert w.blocked("run_code", a) == ""
    # 结果变了（不是同样地失败）不算
    w2 = LoopWatch()
    w2.after_tool("t", a, "错误：一")
    w2.after_tool("t", a, "错误：二")
    assert w2.blocked("t", a) == ""


def _agent(tmp_path, script):
    work = tmp_path / "work"
    work.mkdir(exist_ok=True)
    s = Settings(working_dir=work, data_dir=tmp_path / "data", verify="off", max_steps=0)
    agent = Agent(s, MockLLM(script), ToolRegistry(s), FileMemoryService(s.memory_file))
    agent.progress = lambda _l: None
    return agent


def _call(name, args, cid):
    return {"role": "assistant", "content": "", "tool_calls": [{"id": cid, "name": name, "arguments": args}]}


def test_agent_does_not_rerun_an_identical_failing_call_and_explains_the_cause(tmp_path):
    code = "async (page) => {\n  return ['a'].join('\n');\n}"
    script = [_call("run_code", {"code": code}, f"c{i}") for i in range(4)] + [
        {"role": "assistant", "content": "代码第 2 行的字符串断了，改好了。", "tool_calls": []}]
    agent = _agent(tmp_path, script)
    ran = {"n": 0}

    def run_code(code=""):
        ran["n"] += 1
        return "错误：### Error\nSyntaxError: Invalid or unexpected token"
    agent.tools.register(Tool("run_code", "跑一段浏览器代码", {"type": "object", "properties": {"code": {"type": "string"}}},
                              run_code))
    r = agent.chat("测一下")
    assert ran["n"] == 2                                       # 第 3、4 次一字不差：没再跑
    events = agent.tasks.events(r.task_id)
    types = [e["type"] for e in events]
    assert types.count("loop.blocked") == 2
    assert any(e["type"] == "diagnose.clue" and e["data"]["kind"] == "syntax" for e in events)
    seen = [m["content"] for m in agent.llm.calls[-1] if m.get("role") == "tool"]
    assert "【原因线索】" in seen[0] and "第 2 行" in seen[0]          # 第一次出错就告诉她错在哪一行
    assert seen[2].startswith("错误：这次没有执行")

def test_tools_explain_wrong_job_id_and_missing_dir(tmp_path):
    work = tmp_path / "work"
    (work / "neon").mkdir(parents=True)
    s = Settings(working_dir=work, data_dir=tmp_path / "data", allow_shell=True)
    reg = ToolRegistry(s)
    out = reg.call("check_command", {"job_id": "job1-17987"})
    assert out.startswith("错误：没有编号是 job1-17987") and ("现在有这些" in out or "一个后台命令都没有" in out)
    out = reg.call("start_command", {"command": "echo hi", "cwd": "workspace/neon-assault"})
    assert out.startswith("错误：目录不存在") and "neon" in out and str(work) in out


def test_browser_click_causes_come_from_playwrights_own_call_log():
    covered = ("错误：### Error\nTimeoutError: page.click: Timeout 30000ms exceeded.\nCall log:\n"
               "\u001b[2m  - waiting for locator('text=开始战斗')\u001b[22m\n"
               "\u001b[2m    - locator resolved to <button class=\"btn\" id=\"startBtn\" type=\"button\">开始战斗</button>\u001b[22m\n"
               "  - attempting click action\n    - <div id=\"overlay\" class=\"intro\"></div> intercepts pointer events\n  - retrying click action")
    text, kind = dg.clue("browser__browser_run_code_unsafe", {}, covered)
    assert kind == "click_timeout" and "startBtn" in text and "overlay" in text and "挡住" in text
    hidden = "TimeoutError: Timeout 5000ms exceeded.\nCall log:\n  - locator resolved to <a>x</a>\n  - element is not visible"
    assert "看不见" in dg.clue("browser__browser_click", {}, hidden)[0]
    missing = "TimeoutError: Timeout 5000ms exceeded.\nCall log:\n  - waiting for getByRole('button', { name: '下一步' })"
    assert "一直没找到" in dg.clue("browser__browser_click", {}, missing)[0]
    assert dg.clue("browser__browser_click", {}, "TimeoutError: Timeout 5000ms exceeded.")[0] == ""   # 没有 Call log 不猜
    stale = "Error: Ref f1e23 not found in the current page snapshot. Try capturing new snapshot."
    assert dg.clue("browser__browser_click", {}, stale)[1] == "stale_ref"
    strict = "Error: strict mode violation: locator('text=确定') resolved to 3 elements:"
    assert "3 个元素" in dg.clue("browser__browser_click", {}, strict)[0]

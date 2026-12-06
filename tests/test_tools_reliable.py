"""远黛的工具更可靠：精确修改、按名字找文件、搜索跳过二进制、命令输出编码 / 截断 / 超时、长任务的上下文剪短。"""
from __future__ import annotations

import json
import sys

import pytest

from yuandai.config import Settings
from yuandai.context import Compactor, total_size
from yuandai.tools import ToolRegistry, clip_middle, decode_output, read_text
from yuandai.verify import objective_checks, trace_from_messages


@pytest.fixture()
def reg(tmp_path):
    return ToolRegistry(Settings(working_dir=tmp_path, allow_shell=True, data_dir=tmp_path / "data"))


def test_edit_file_replaces_exactly_once_and_shows_result(reg, tmp_path):
    f = tmp_path / "a.py"
    f.write_text("def f():\n    return 1\n\ndef g():\n    return 2\n", encoding="utf-8")
    out = reg.call("edit_file", {"path": "a.py", "old_text": "    return 2", "new_text": "    return 3"})
    assert out.startswith("已修改") and "第 5 行" in out and "return 3" in out
    assert f.read_text(encoding="utf-8").endswith("return 3\n")


def test_edit_file_refuses_ambiguous_and_missing(reg, tmp_path):
    f = tmp_path / "a.txt"
    f.write_text("x = 1\ny = 2\nx = 1\n", encoding="utf-8")
    out = reg.call("edit_file", {"path": "a.txt", "old_text": "x = 1", "new_text": "x = 9"})
    assert out.startswith("错误") and "2 次" in out and "第 1、3 行" in out
    assert f.read_text(encoding="utf-8") == "x = 1\ny = 2\nx = 1\n"
    out = reg.call("edit_file", {"path": "a.txt", "old_text": "x = 1", "new_text": "x = 9", "replace_all": True})
    assert "替换了 2 处" in out and f.read_text(encoding="utf-8").count("x = 9") == 2
    out = reg.call("edit_file", {"path": "a.txt", "old_text": "y  =  2\nz", "new_text": "q"})
    assert out.startswith("错误") and "第 2 行" in out          # 只差空格：告诉她最像的是哪一行
    out = reg.call("edit_file", {"path": "a.txt", "old_text": "    2│ y = 2", "new_text": "q"})
    assert "行号" in out
    assert reg.call("edit_file", {"path": "nope.txt", "old_text": "a", "new_text": "b"}).startswith("错误")


def test_edit_file_keeps_crlf_and_gbk(reg, tmp_path):
    f = tmp_path / "w.txt"
    f.write_bytes("第一行\r\n第二行\r\n".encode("gb18030"))
    out = reg.call("edit_file", {"path": "w.txt", "old_text": "第二行", "new_text": "改过了\n加一行"})
    assert out.startswith("已修改")
    assert f.read_bytes() == "第一行\r\n改过了\r\n加一行\r\n".encode("gb18030")
    assert read_text(f) == ("第一行\r\n改过了\r\n加一行\r\n", "gb18030")
    assert "改过了" in reg.call("read_file", {"path": "w.txt"})


def test_read_file_refuses_binary_and_dirs(reg, tmp_path):
    (tmp_path / "b.bin").write_bytes(b"\x00\x01\x02abc")
    (tmp_path / "d").mkdir()
    assert "二进制" in reg.call("read_file", {"path": "b.bin"})
    assert "文件夹" in reg.call("read_file", {"path": "d"})


def test_find_files_by_name_skips_dependency_folders(reg, tmp_path):
    (tmp_path / "src" / "deep").mkdir(parents=True)
    (tmp_path / "src" / "deep" / "report_2026.docx").write_bytes(b"x")
    (tmp_path / "src" / "notes.md").write_text("n", encoding="utf-8")
    (tmp_path / "node_modules" / "pkg").mkdir(parents=True)
    (tmp_path / "node_modules" / "pkg" / "report_x.docx").write_bytes(b"x")
    out = reg.call("find_files", {"pattern": "report*.docx"})
    assert "src/deep/report_2026.docx" in out and "node_modules" not in out
    assert "notes.md" in reg.call("find_files", {"pattern": "**/*.MD"})
    assert "src/notes.md" in reg.call("find_files", {"pattern": "src/*.md"})
    assert reg.call("find_files", {"pattern": "*.xyz"}).startswith("没有找到")


def test_search_files_regex_and_skips_binary(reg, tmp_path):
    (tmp_path / "a.py").write_text("def walk_rate(x):\n    return x\n", encoding="utf-8")
    (tmp_path / "blob.uasset").write_bytes(b"\x00def walk_rate")
    (tmp_path / "g.txt").write_bytes("走路速度 walk_rate\n".encode("gb18030"))
    out = reg.call("search_files", {"pattern": r"def \w+_rate", "regex": True})
    assert "a.py:1:" in out and "blob" not in out
    assert "g.txt:1: 走路速度" in reg.call("search_files", {"pattern": "走路"})
    assert reg.call("search_files", {"pattern": "(", "regex": True}).startswith("错误")
    assert "a.py:1:" in reg.call("search_files", {"pattern": "walk_rate", "path": "a.py"})


def test_run_command_output_tail_kept_and_no_stdin(reg, tmp_path):
    py = sys.executable
    script = tmp_path / "loud.py"
    script.write_text("import sys\nfor i in range(3000): print('line', i)\nprint('最后的报错', file=sys.stderr)\n"
                      "sys.exit(3)\n", encoding="utf-8")
    out = reg.call("run_command", {"command": f'"{py}" loud.py'})
    assert out.startswith("[exit=3]") and "最后的报错" in out and "line 2999" in out and "中间省略" in out
    out = reg.call("run_command", {"command": f'"{py}" -c "print(input())"'})
    assert "EOFError" in out                                          # 等输入的命令不会卡到超时


def test_run_command_timeout_kills_and_reports(reg):
    py = sys.executable
    out = reg.call("run_command", {"command": f'"{py}" -c "import time; print(1, flush=True); time.sleep(30)"',
                                   "timeout": 2})
    assert out.startswith("错误：命令超时（2s）") and "1" in out


def test_run_command_cwd(reg, tmp_path):
    (tmp_path / "sub").mkdir()
    (tmp_path / "sub" / "here.txt").write_text("x", encoding="utf-8")
    out = reg.call("run_command", {"command": "ls" if sys.platform != "win32" else "dir /b", "cwd": "sub"})
    assert "here.txt" in out
    assert reg.call("run_command", {"command": "ls", "cwd": "nope"}).startswith("错误")


def test_decode_and_clip():
    assert decode_output("中文".encode("utf-8")) == "中文"
    assert clip_middle("a" * 100) == "a" * 100
    long = "H" * 5000 + "T" * 9000
    c = clip_middle(long)
    assert c.startswith("H" * 2000) and c.endswith("T" * 6000) and "中间省略了 6000 字符" in c


def test_verify_checks_edit_file(tmp_path):
    f = tmp_path / "a.txt"
    f.write_text("hello new world\n", encoding="utf-8")
    msgs = [{"role": "assistant", "tool_calls": [{"id": "1", "type": "function", "function": {
        "name": "edit_file", "arguments": json.dumps({"path": "a.txt", "old_text": "old", "new_text": "new"})}}]},
        {"role": "tool", "tool_call_id": "1", "content": "已修改 a.txt"}]
    checks = objective_checks(trace_from_messages(msgs), tmp_path)
    assert checks == [{"name": "文件 a.txt", "ok": True, "detail": "改动在文件里"}]
    f.write_text("hello old world\n", encoding="utf-8")
    assert objective_checks(trace_from_messages(msgs), tmp_path)[0]["ok"] is False


# ---------- 上下文剪短 ----------

def _task(n: int, size: int = 6000) -> list[dict]:
    msgs = [{"role": "system", "content": "规矩"}, {"role": "user", "content": "帮我整理所有报告"}]
    for i in range(n):
        args = json.dumps({"path": f"f{i}.txt", "content": "C" * 3000}, ensure_ascii=False)
        msgs.append({"role": "assistant", "content": "", "tool_calls": [
            {"id": str(i), "type": "function", "function": {"name": "write_file", "arguments": args}}]})
        msgs.append({"role": "tool", "tool_call_id": str(i), "content": f"结果{i}开头" + "R" * size + f"结果{i}结尾"})
    return msgs


def test_compactor_leaves_short_tasks_alone():
    msgs = _task(3)
    assert Compactor(100_000).view(msgs) is msgs


def test_compactor_shrinks_old_results_keeps_recent_and_record():
    msgs = _task(30)
    original = json.dumps(msgs, ensure_ascii=False)
    c = Compactor(60_000, fold=False)
    view = c.view(msgs)
    assert total_size(view) <= 60_000
    assert json.dumps(msgs, ensure_ascii=False) == original            # 任务记录没被改
    assert view[0] == msgs[0] and view[1] == msgs[1]                   # 系统提示、用户的话不剪
    assert view[-2:] == msgs[-2:]                                      # 最后两条不剪
    old = view[3]["content"]
    assert old.startswith("结果0开头") and old.endswith("结果0结尾") and "省略了中间" in old
    args = json.loads(view[2]["tool_calls"][0]["function"]["arguments"])
    assert args["path"] == "f0.txt" and "省略" in args["content"]
    assert c.take_events() and c.take_events() == []


def test_compactor_prefix_stays_stable_between_steps():
    """剪过一次以后，接下来几步发给模型的开头不变（缓存能接着用），超了才再往后剪。"""
    msgs = _task(30)
    c = Compactor(80_000, fold=False)
    v1 = c.view(msgs)
    upto = c.upto
    msgs.append({"role": "assistant", "content": "", "tool_calls": [
        {"id": "x", "type": "function", "function": {"name": "read_file", "arguments": "{}"}}]})
    msgs.append({"role": "tool", "tool_call_id": "x", "content": "短结果"})
    v2 = c.view(msgs)
    assert c.upto == upto and v2[:upto] == v1[:upto]
    for i in range(40):                                                 # 继续长：再超时才往后挪
        msgs.extend(_task(1)[2:])
        c.view(msgs)
    assert c.upto > upto


def test_compactor_keeps_recent_when_it_fits():
    msgs = _task(30, size=500)
    view = Compactor(50_000, fold=False).view(msgs)
    assert view[-8:] == msgs[-8:]


def test_compactor_keeps_skill_instructions():
    from yuandai.skills import SKILL_TAG
    msgs = _task(20)
    msgs[3] = {**msgs[3], "content": SKILL_TAG + "技能说明" + "S" * 8000}
    view = Compactor(40_000, fold=False).view(msgs)
    assert view[3] == msgs[3]
    folded = Compactor(40_000).view(msgs)                               # 收成摘要时技能说明原文也留着
    assert "技能说明" + "S" * 8000 in folded[1]["content"]


def test_compactor_folds_old_steps_into_a_summary():
    """分段做：超过一段的长度，较早的步骤收成每步一行的摘要，笔记、计划、技能说明原样留着；最近的原样。"""
    msgs = _task(30)
    note = {"role": "assistant", "content": "先记一下", "tool_calls": [
        {"id": "n", "type": "function", "function": {"name": "task_note", "arguments": json.dumps({"text": "上传入口在 /upload，要先实名"}, ensure_ascii=False)}}]}
    plan = {"role": "assistant", "content": "", "tool_calls": [{"id": "p", "type": "function", "function": {
        "name": "update_plan", "arguments": json.dumps({"steps": [{"text": "整理报告", "status": "in_progress"}]}, ensure_ascii=False)}}]}
    msgs[4:4] = [note, {"role": "tool", "tool_call_id": "n", "content": "记下了"},
                 plan, {"role": "tool", "tool_call_id": "p", "content": "计划已更新"}]
    msgs[9] = {**msgs[9], "content": "错误：文件不在"}
    msgs[12:12] = [{"role": "user", "content": "（这条不是他发的，是远黛程序给你的提示）别重复\n\n【他刚补充】你做这件事的时候，他又说：“顺便发我邮箱”"}]
    original = json.dumps(msgs, ensure_ascii=False)
    c = Compactor(100_000)
    view = c.view(msgs)
    assert json.dumps(msgs, ensure_ascii=False) == original            # 任务记录没被改
    assert c.fold > 0 and total_size(msgs[c.fold:]) <= c.segment // 2 and total_size(view) < 40_000
    assert view[0] == msgs[0] and view[-4:] == msgs[-4:]               # 系统提示、最近两步原样
    head = view[1]["content"]
    assert head.startswith("帮我整理所有报告") and "前面做过的事" in head
    assert "上传入口在 /upload，要先实名" in head and "[in_progress] 整理报告" in head
    assert "write_file(path=f0.txt" in head and "结果0开头" in head and "→ 错误：文件不在" in head
    assert "顺便发我邮箱" in head and "别重复" not in json.dumps(view, ensure_ascii=False)
    assert "（你当时想：先记一下）" in head
    assert all(m.get("role") != "tool" or any(tc["id"] == m["tool_call_id"] for a in view
               for tc in (a.get("tool_calls") or [])) for m in view)    # 留下的工具结果都有对应的调用
    assert view[2]["role"] == "assistant"
    assert [m["role"] for m in view[:3]] == ["system", "user", "assistant"]
    ev = c.take_events()
    assert ev and ev[0]["folded"] == c.fold and ev[0]["after"] < ev[0]["before"]


def test_compactor_fold_is_stable_between_folds():
    msgs = _task(30)
    c = Compactor(100_000)
    v1 = c.view(msgs)
    fold = c.fold
    msgs.extend(_task(1)[2:])
    v2 = c.view(msgs)
    assert c.fold == fold and v2[: len(v1)] == v1                      # 没超：开头不变，缓存能用
    for _ in range(30):
        msgs.extend(_task(1)[2:])
        v = c.view(msgs)
    assert c.fold > fold and total_size(v) <= c.budget
    assert v[1]["content"].count("前面做过的事") == 1                   # 再收也只有一份摘要


def test_compactor_never_folds_earlier_conversation():
    history = [{"role": "user", "content": "昨天的话"}, {"role": "assistant", "content": "昨天的回答" + "H" * 20_000}]
    msgs = _task(30)
    msgs[1:1] = history
    c = Compactor(100_000)
    view = c.view(msgs)
    assert view[:3] == msgs[:3] and view[3]["content"].startswith("帮我整理所有报告") and "前面做过的事" in view[3]["content"]
    assert view[4]["role"] == "assistant" and view[4].get("tool_calls")


def test_compactor_folds_then_shrinks_if_recent_steps_are_huge():
    msgs = _task(12, size=30_000)
    view = Compactor(60_000).view(msgs)
    assert total_size(view) <= 60_000 and "前面做过的事" in view[1]["content"]
    assert view[-2:] == msgs[-2:]


def test_agent_uses_compacted_view_for_long_tasks(tmp_path):
    """真的跑一个长任务：模型收到的消息被剪短了，任务记录（检查点）是完整的。"""
    from yuandai.agent import Agent
    from yuandai.models import MockLLM

    big = tmp_path / "big.txt"
    big.write_text("\n".join("第%d行 " % i + "x" * 60 for i in range(400)), encoding="utf-8")
    script = [{"tool_calls": [{"id": f"c{i}", "name": "read_file",
                               "arguments": {"path": "big.txt", "start_line": 1 + i, "max_lines": 400}}]}
              for i in range(12)] + [{"content": "读完了"}]
    llm = MockLLM(script)
    s = Settings(working_dir=tmp_path, data_dir=tmp_path / "data", context_chars=30_000, verify="off")
    agent = Agent(s, llm=llm)
    res = agent.chat("把 big.txt 读一遍")
    assert res.answer.startswith("读完了")
    sent = getattr(llm, "calls", None) or getattr(llm, "received", None)
    assert sent, "MockLLM 没有记录收到的消息"
    last = sent[-1]
    msgs = last if isinstance(last, list) else last.get("messages")
    assert total_size(msgs) < 40_000
    assert any("省略了中间" in str(m.get("content")) or "前面做过的事" in str(m.get("content")) for m in msgs)
    cp = agent.tasks.checkpoint(res.task_id)["messages"]
    assert total_size(cp) > 150_000                                    # 记录是完整的


def test_system_prompt_is_identical_between_turns_so_cache_works(tmp_path):
    """记忆、她此刻在做什么每句话都变：附在用户的话后面；系统提示和前面的对话两次完全一样（缓存能用上）。"""
    from yuandai.agent import Agent
    from yuandai.models import MockLLM

    s = Settings(working_dir=tmp_path, data_dir=tmp_path / "data", verify="off")
    llm = MockLLM([{"content": "好"}, {"content": "好的"}])
    agent = Agent(s, llm=llm)
    agent.remember("用户养了一只猫叫团子")
    agent.world_parts = lambda: ("## 你的屏幕小世界（虚构）\n说明", ["她在看书", "她在浇花"][min(len(llm.calls), 1)])
    agent.chat("早")
    agent.chat("猫呢")
    first, second = llm.calls
    assert first[0] == second[0]                                     # 系统提示一样
    assert "说明" in first[0]["content"] and "她在看书" not in first[0]["content"]
    # 上一轮发的样子原封不动（连当时附的背景）：发给模型的开头只往后加长，引擎接着上次读到的地方读（2026-11-17）
    assert second[1] == first[1] and "团子" in second[1]["content"]
    assert second[-1]["content"].startswith("〔程序记录：你上一句回答前没用工具〕\n猫呢\n\n【此刻的背景") and "她在浇花" in second[-1]["content"]
    assert "团子" not in second[-1]["content"]                       # 附过的记忆不再重复（还在窗口里）


def test_agent_long_task_folds_and_keeps_task_notes(tmp_path):
    """分段做（2026-12-03）：做了很多步以后，发给模型的那份里较早的步骤是摘要，她用 task_note 记的原文还在，
    每步发出去的长度不再跟着步数一直涨；任务记录是完整的。"""
    from yuandai.agent import Agent
    from yuandai.models import MockLLM

    (tmp_path / "big.txt").write_text("\n".join(f"第{i}行 " + "内容" * 40 for i in range(3000)), encoding="utf-8")
    script = [{"content": "", "tool_calls": [{"id": "n0", "name": "task_note", "arguments": {"text": "价格表在第 2500 行附近，单价 37 元"}}]}]
    script += [{"content": "", "tool_calls": [{"id": f"r{i}", "name": "read_file",
                "arguments": {"path": "big.txt", "start_line": 1 + 200 * i, "max_lines": 200}}]} for i in range(14)]
    script += [{"content": "读完了"}]
    llm = MockLLM(script)
    s = Settings(working_dir=tmp_path, data_dir=tmp_path / "data", context_chars=60_000, verify="off")
    agent = Agent(s, llm=llm)
    res = agent.chat("把 big.txt 读一遍，记下价格")
    assert res.answer.startswith("读完了")
    sizes = [total_size(m) for m in llm.calls]
    assert max(sizes) <= 60_000
    last = llm.calls[-1]
    head = next(m["content"] for m in last if m.get("role") == "user" and "前面做过的事" in str(m.get("content")))
    assert "价格表在第 2500 行附近，单价 37 元" in head and "read_file(path=big.txt" in head
    cp = agent.tasks.checkpoint(res.task_id)["messages"]
    assert total_size(cp) > 150_000


# ---------- 她自己的程序、配置、记忆：平常的工具不许直接改（2026-12-03） ----------

def test_she_cannot_edit_her_own_program_config_or_memory(tmp_path, monkeypatch):
    """12-01 她直接 edit_file 改了 data/mcp.json，设置页从此认不出浏览器那一段。工作目录是程序根目录时：
    代码、配置、data/ 里的记忆和设置都不许直接写；项目文件夹、浏览器存的、她自己的笔记照常能写。"""
    import yuandai.config as cfgmod
    root = tmp_path / "app"
    (root / "yuandai").mkdir(parents=True)
    (root / "data").mkdir()
    (root / "yuandai" / "agent.py").write_text("x = 1\n", encoding="utf-8")
    (root / "data" / "mcp.json").write_text('{"mcpServers": {}}', encoding="utf-8")
    monkeypatch.setattr(cfgmod, "PROJECT_ROOT", root)
    r = ToolRegistry(Settings(working_dir=root, allow_shell=True, data_dir=root / "data"))
    for args in ({"path": "data/mcp.json", "content": "{}"}, {"path": "yuandai/new.py", "content": "y"},
                 {"path": ".env", "content": "K=1"}, {"path": "config.yaml", "content": "a: 1"},
                 {"path": "data/memory/notes.md", "content": "m"}):
        out = r.call("write_file", args)
        assert out.startswith("错误：不能改") and "fix_myself" in out, out
    out = r.call("edit_file", {"path": "data/mcp.json", "old_text": "{}", "new_text": "{\"a\": 1}"})
    assert out.startswith("错误：不能改") and (root / "data" / "mcp.json").read_text(encoding="utf-8") == '{"mcpServers": {}}'
    assert r.call("edit_file", {"path": "yuandai/agent.py", "old_text": "x = 1", "new_text": "x = 2"}).startswith("错误：不能改")
    assert r.call("write_file", {"path": "笔记/赚钱.md", "content": "ok"}).startswith("已写入")
    assert r.call("write_file", {"path": "data/ventures/v1/plan.md", "content": "ok"}).startswith("已写入")
    assert r.call("write_file", {"path": "data/mcp-files/browser/a.txt", "content": "ok"}).startswith("已写入")
    assert "yuandai" in r.call("read_file", {"path": "yuandai/agent.py"}) or "x = 1" in r.call("read_file", {"path": "yuandai/agent.py"})
    # 命令：明显在改的拦下（拦不全，边界还是“允许执行系统命令”）
    for cmd in ("echo {} > data\\mcp.json", "echo {} > data/mcp.json", "copy nul data\\mcp.json",
                "powershell -c \"Set-Content data/mcp.json '{}'\"", "git checkout main", "git pull",
                "python -c \"open('yuandai/agent.py','w').write('')\""):
        out = r.call("run_command", {"command": cmd})
        assert out.startswith("错误：这条命令会改远黛程序自己的东西"), (cmd, out)
    assert (root / "data" / "mcp.json").read_text(encoding="utf-8") == '{"mcpServers": {}}'
    assert r.call("run_command", {"command": "echo hi > 笔记.txt"}).startswith("[exit=0]")
    assert r.call("run_command", {"command": "git status"}).startswith("[exit=")
    assert r.call("run_command", {"command": "type data\\mcp.json 2>nul"}).startswith("[exit=")


def test_project_folder_and_repair_copy_stay_writable(tmp_path, monkeypatch):
    """做项目、修程序时工作目录在 data/ 里：工作目录里面照常能写（修程序的副本里就是要改 yuandai/）。"""
    import yuandai.config as cfgmod
    root = tmp_path / "app"
    copy = root / "data" / "self_repair" / "fix001" / "code"
    (copy / "yuandai").mkdir(parents=True)
    monkeypatch.setattr(cfgmod, "PROJECT_ROOT", root)
    r = ToolRegistry(Settings(working_dir=copy, allow_shell=True, data_dir=root / "data"))
    assert r.call("write_file", {"path": "yuandai/fix.py", "content": "ok"}).startswith("已写入")
    assert r.call("run_command", {"command": "git status"}).startswith("[exit=")


def test_data_home_outside_program_stays_protected_under_a_big_working_dir(tmp_path, monkeypatch):
    """12-08 起她的东西搬到 %LOCALAPPDATA%\\YuanDai\\data（不在程序文件夹里）。工作目录设得很大
    （比如整个用户文件夹，把数据文件夹也包在里面）：数据和 .env 照样不许直接改，别的地方照常能写。"""
    import yuandai.config as cfgmod
    home = tmp_path / "user"
    data = home / "AppData" / "Local" / "YuanDai" / "data"
    (data / "memory").mkdir(parents=True)
    (data / ".env").write_text("K=1\n", encoding="utf-8")
    monkeypatch.setattr(cfgmod, "PROJECT_ROOT", tmp_path / "app")
    r = ToolRegistry(Settings(working_dir=home, allow_shell=True, data_dir=data))
    for rel in ("AppData/Local/YuanDai/data/.env", "AppData/Local/YuanDai/data/memory/notes.md"):
        out = r.call("write_file", {"path": rel, "content": "x"})
        assert out.startswith("错误：不能改"), out
    assert (data / ".env").read_text(encoding="utf-8") == "K=1\n"
    assert r.call("write_file", {"path": "Documents/a.txt", "content": "ok"}).startswith("已写入")


def test_missing_file_says_where_a_same_named_one_is(tmp_path):
    """云端 11-30：她按 .playwright-mcp/page-….yml 在工作目录里找，其实浏览器存在 data/mcp-files/browser/ 下。"""
    from yuandai.config import load_settings
    from yuandai.tools import ToolRegistry
    (tmp_path / "work").mkdir()
    cfg = tmp_path / "config.yaml"
    cfg.write_text(f"working_dir: {tmp_path / 'work'}\ndata_dir: {tmp_path / 'data'}\n", encoding="utf-8")
    s = load_settings(cfg, env_path=tmp_path / ".env", environ={}, local_path=tmp_path / "local.yaml")
    saved = tmp_path / "data" / "mcp-files" / "browser" / ".playwright-mcp" / "page-1.yml"
    saved.parent.mkdir(parents=True)
    saved.write_text("- heading: 创作中心", encoding="utf-8")
    reg = ToolRegistry(s)
    out = reg.call("read_file", {"path": ".playwright-mcp/page-1.yml"})
    assert out.startswith("错误：文件不存在") and str(saved) in out
    assert "创作中心" in reg.call("read_file", {"path": str(saved)})
    assert "同名" not in reg.call("read_file", {"path": "nope.yml"})


def test_project_sessions_can_read_what_the_shared_browser_saved(tmp_path):
    """做项目时数据目录是项目自己的，但浏览器是共用的、文件存在远黛的 data/mcp-files：也能读（云端 12-02 被拒）。"""
    from yuandai.config import load_settings
    from yuandai.tools import ToolRegistry
    project = tmp_path / "data" / "ventures" / "v4"
    (project / "files").mkdir(parents=True)
    cfg = tmp_path / "config.yaml"
    cfg.write_text(f"working_dir: {project / 'files'}\ndata_dir: {project / 'data'}\n", encoding="utf-8")
    s = load_settings(cfg, env_path=tmp_path / ".env", environ={}, local_path=tmp_path / "local.yaml")
    saved = tmp_path / "data" / "mcp-files" / "browser" / "creator_center.yml"
    saved.parent.mkdir(parents=True)
    saved.write_text("- 作品管理", encoding="utf-8")
    reg = ToolRegistry(s)
    assert "工作目录以外" in reg.call("read_file", {"path": str(saved)})
    reg.read_also = [tmp_path / "data" / "mcp-files"]
    assert "作品管理" in reg.call("read_file", {"path": str(saved)})
    assert "工作目录以外" in reg.call("read_file", {"path": str(tmp_path / "data" / "memory.jsonl")})


def test_other_projects_and_venture_files_are_not_mistaken_for_her_own(tmp_path, monkeypatch):
    """云端 12-01～12-02 拦错 9 次（她 fix002 自己记下的）：cd 到别的项目再 git commit/push、git -C 别的项目、
    从 data/ventures 拷文件去网站项目——都被当成“改远黛程序自己的东西”。git 看实际在哪干活，拷贝看真写到的路径。"""
    import yuandai.config as cfgmod
    root = tmp_path / "alaxee-YuanDai"
    (root / "yuandai").mkdir(parents=True)
    (root / "data" / "ventures" / "v4" / "files").mkdir(parents=True)
    (root / "data" / "ventures" / "v4" / "files" / "账本.xlsx").write_text("x", encoding="utf-8")
    (root / "data" / "mcp.json").write_text("{}", encoding="utf-8")
    site = tmp_path / "alaxee-Personal-Site"
    (site / "public").mkdir(parents=True)
    monkeypatch.setattr(cfgmod, "PROJECT_ROOT", root)
    r = ToolRegistry(Settings(working_dir=root, allow_shell=True, data_dir=root / "data",
                              allow_write_outside_root=True, allow_read_outside_root=True))
    v4 = root / "data" / "ventures" / "v4" / "files"
    fine = (f'cd "{site}" && git commit -m "x"',
            f'cd {site} ; git push origin --delete arena/a',
            f'git -C "{site}" commit -m "feat: 首页"',
            f'copy "{v4 / "账本.xlsx"}" "{site / "public" / "a.xlsx"}"',
            f"python -c \"import shutil; shutil.copy(r'{v4 / '账本.xlsx'}', r'{site / 'public' / 'b.xlsx'}')\"",
            f"powershell -c \"$src='{v4}'; Remove-Item (Join-Path $src 'old.zip') -Force\"")
    for cmd in fine:
        assert not r._command_touches_own(cmd, root), cmd
    blocked = ("git commit -m x", f'cd "{site}" && cd "{root}" && git reset --hard',
               f'git -C "{root}" pull', f'copy "{v4 / "账本.xlsx"}" "{root / "yuandai" / "a.py"}"',
               f'del "{root / "data" / "mcp.json"}"', "copy nul .env", f"cd {site} && copy nul {root / 'config.yaml'}")
    for cmd in blocked:
        assert r._command_touches_own(cmd, root), cmd


def test_argument_names_from_other_tool_sets_still_work(reg, tmp_path):
    """云端记录 12-03～12-06：read_file 带 offset / limit / cwd、run_command 带 name、search_files 带 max_results，
    以前整次报“参数不对”，她只好绕路（12-06 写了 6 个补丁脚本）。意思一样的换过来，没有对应的丢掉并说一声。"""
    sub = tmp_path / "sub"
    sub.mkdir()
    (sub / "a.txt").write_text("\n".join(f"line{i}" for i in range(1, 51)), encoding="utf-8")
    out = reg.call("read_file", {"path": "a.txt", "cwd": str(sub), "offset": "20", "limit": "3"})
    assert "line20" in out and "line22" in out and "line23" not in out and "参数不对" not in out, out
    out = reg.call("search_files", {"pattern": "line7", "path": str(sub), "max_results": 5, "output_mode": "x"})
    assert "a.txt" in out and "没有 max_results、output_mode 这个参数" in out, out
    out = reg.call("read_file", {"file_path": str(sub / "a.txt"), "max_lines": 1})
    assert "line1" in out and "line2" not in out


def test_fold_summary_sorts_notes_and_keeps_walls_she_hit():
    """结构化笔记（顶级 Agent 第 5 条）：收成摘要时按“已经确认的 / 挡路的 / 接下来要做的”排；
    出过错的步骤即使早到只剩“数一下”，那道坎也留在“挡路的”里（同一句错、数字不同算一道）。"""
    from yuandai.context import fold_summary

    def call(i, name, args):
        return {"role": "assistant", "content": "", "tool_calls": [{"id": f"c{i}", "name": name, "arguments": args}]}

    def res(i, text):
        return {"role": "tool", "tool_call_id": f"c{i}", "content": text}
    folded = [call(0, "task_note", {"text": "提现最低 50 美元（payouts 页原文）", "kind": "confirmed"}), res(0, "记下了"),
              call(1, "task_note", {"text": "上传页要先实名，别再点", "kind": "blocker"}), res(1, "记下了"),
              call(2, "task_note", {"text": "随手记一句"}), res(2, "记下了")]
    for i in range(3, 100):
        folded += [call(i, "browser_click", {"ref": f"e{i}"}),
                   res(i, f"错误：TimeoutError: locator.click: Timeout {i}000ms exceeded" if i in (5, 9, 40) else "ok")]
    head = fold_summary(folded, {f"c{i}": i + 1 for i in range(100)})
    assert head.index("已经确认的：") < head.index("挡路的（别再原样试）：") < head.index("其他：")
    assert "- 提现最低 50 美元（payouts 页原文）" in head and "- 上传页要先实名，别再点" in head and "- 随手记一句" in head
    assert "browser_click：TimeoutError: locator.click: Timeout 5000ms exceeded（第 6、10、41 步，共 3 次，程序从出错结果里收的）" in head
    assert head.count("程序从出错结果里收的") == 1


def test_task_note_kind_is_checked():
    from yuandai.planning import _note
    assert _note("x", "blocker").startswith("记下了") and _note("x").startswith("记下了")
    assert _note("x", "随便").startswith("错误：kind")

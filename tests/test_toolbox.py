"""她的工具箱（toolbox.py，顶级 Agent 第 3 条）：常用的二十个以内一直在手边，其余收进有“什么时候用”的组，她自己挑。不联网。"""
from __future__ import annotations

import dataclasses
import re
from pathlib import Path

import pytest

from yuandai.config import Settings
from yuandai.toolbox import CHOOSE, GROUPS, group_of
from yuandai.tools import Tool, ToolRegistry

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def full(tmp_path):
    """和他电脑上一样装齐内置工具的她（允许运行命令）。"""
    from yuandai.server import AppState
    (tmp_path / "config.yaml").write_text("", encoding="utf-8")
    st = AppState(config_path=tmp_path / "config.yaml", env_path=tmp_path / ".env", local_path=tmp_path / "local.yaml",
                  environ={"YUANDAI_DATA_DIR": str(tmp_path / "data")})
    st.agent.tools.settings = dataclasses.replace(st.agent.tools.settings, allow_shell=True)
    return st.agent.tools


@pytest.fixture
def she(tmp_path):
    from yuandai.server import AppState
    (tmp_path / "config.yaml").write_text("", encoding="utf-8")
    st = AppState(config_path=tmp_path / "config.yaml", env_path=tmp_path / ".env", local_path=tmp_path / "local.yaml",
                  environ={"YUANDAI_DATA_DIR": str(tmp_path / "data")})
    on = dataclasses.replace(st.agent.settings, allow_shell=True)
    st.agent.settings = st.agent.tools.settings = on
    return st.agent


def names(schemas):
    return [s["function"]["name"] for s in schemas]


def test_at_most_twenty_tools_are_always_sent(full):
    sent = names(full.schemas(lazy=True))
    assert len(sent) <= 20, sent
    for core in ("read_file", "edit_file", "run_command", "web_search", "web_fetch", "remember", "open_tools"):
        assert core in sent                                         # 云端 14 天用得最多的几个一直在
    assert "start_command" not in sent and "draw_image" not in sent and "connect_platform" not in sent


def test_sent_text_is_about_half_of_before(full):
    import json
    now = sum(len(json.dumps(s, ensure_ascii=False)) for s in full.schemas(lazy=True))
    before = sum(len(json.dumps(s, ensure_ascii=False)) for s in full.schemas(lazy=False))
    assert now < before * 0.6, (now, before)


def test_every_group_says_when_and_names_real_tools():
    # 注册的地方写的是 name="x"，或者 XXX_TOOL = "x"（recall.py 的 task_recall）
    registered = set(re.findall(r'(?:name=|_TOOL = |TOOL_NAME = )"([a-z_]+)"', "".join(
        p.read_text(encoding="utf-8") for p in (ROOT / "yuandai").glob("*.py") if p.name != "toolbox.py")))
    for g, (when, tools) in GROUPS.items():
        assert len(when) >= 8, g
        assert set(tools) <= registered, (g, set(tools) - registered)
    for tools, _text in CHOOSE:
        assert set(tools) <= registered


def test_prompt_lists_each_group_with_when_and_how_to_choose(full):
    text = full.lazy_prompt()
    assert "## 收起来的工具" in text and "## 拿哪个工具" in text
    assert "- 后台命令（start_command、check_command、stop_command）：要跑好几分钟" in text
    assert "- 找文件：知道文件名" in text
    assert "浏览器" not in text                                     # 没装浏览器就不提它


def test_prompt_does_not_change_when_a_group_is_opened(full):
    before = full.lazy_prompt()
    full._open_group("后台命令")
    assert full.lazy_prompt() == before                             # 同一段对话里这段字不变，本机模型接着读


def test_calling_a_put_away_tool_by_name_works_and_opens_its_group(full):
    assert "list_reminders" not in names(full.schemas(lazy=True))
    out = full.call("list_reminders", {})
    assert not out.startswith("错误")
    assert "提醒和答应的事" in full.opened and "list_reminders" in names(full.schemas(lazy=True))


def test_wrong_arguments_to_a_put_away_tool_show_its_parameters(full):
    """没看过参数就直接调用：参数名猜错了，告诉她真正的参数（下一步她也看得到了）。"""
    out = full.call("cancel_reminder", {"nope": 1})
    assert "它的参数：" in out and "必填" in out
    assert "它的参数：" not in full.call("cancel_reminder", {"nope": 1})       # 打开以后就不再啰嗦


def test_open_tools_with_a_tool_name_or_a_small_service(full):
    assert full._open_group("check_command").startswith("已打开 后台命令")
    full.add_provider(lambda: [Tool(name=f"cloudflare__{n}", description="x", parameters={"type": "object"},
                                    fn=lambda: "ok", group="cloudflare") for n in ("search", "execute")])
    out = full._open_group("cloudflare")
    assert not out.startswith("错误") and "一直在你的列表里" in out and "cloudflare__execute" in out
    assert full._open_group("read_file").startswith("read_file 一直在你的列表里")
    assert full._open_group("没有这组").startswith("错误")


def test_without_shell_the_command_group_is_not_listed(tmp_path):
    reg = ToolRegistry(Settings(working_dir=tmp_path, data_dir=tmp_path / "data"))
    assert "后台命令" not in reg.lazy_groups()
    text = reg.lazy_prompt()
    assert "start_command" not in text and "命令：" not in text


def test_worker_tools_are_never_put_away(tmp_path):
    for name in ("venture_log", "venture_ask", "venture_finish", "flip_price", "flip_scan"):
        assert group_of(name) == ""                                 # 做项目的她主要靠这些，一直在手边
    from yuandai.ventures import Ventures, register_worker_tools
    reg = ToolRegistry(Settings(working_dir=tmp_path, data_dir=tmp_path / "data"))
    register_worker_tools(reg, Ventures(tmp_path / "v"), "v1")
    assert "start_venture" in names(reg.schemas(lazy=True))          # 调研项目靠它开新项目


def test_program_text_naming_a_put_away_tool_opens_its_group(full):
    assert full.open_mentioned("命令跑了 2 分钟，转到后台接着跑，用 check_command 看") == ["后台命令"]
    assert full.open_mentioned("用 check_command 看") == []                    # 已经开着
    assert full.open_mentioned("rechecked check_commands") == []               # 名字得是整词


def test_agent_opens_groups_named_in_program_text_but_not_in_files(tmp_path):
    """工具自己说的话里点名的打开；读到的文件里写着工具名不算（她改自己的代码时会读到 tools.py）。"""
    from yuandai.agent import Agent
    from yuandai.memory import FileMemoryService
    from yuandai.models import MockLLM
    s = Settings(working_dir=tmp_path, data_dir=tmp_path / "data", allow_shell=True)
    (tmp_path / "code.py").write_text("# 用 search_chats / list_reminders\n", encoding="utf-8")
    seen = []
    llm = MockLLM([{"role": "assistant", "content": "", "tool_calls": [{"id": "r", "name": "read_file",
                                                                        "arguments": {"path": "code.py"}}]},
                   {"role": "assistant", "content": "文件里写着两个工具名。", "tool_calls": []}])
    real = llm.chat
    llm.chat = lambda messages, tools=None, **kw: (seen.append({t["function"]["name"] for t in tools or []}),
                                                   real(messages, tools, **kw))[1]
    agent = Agent(s, llm, ToolRegistry(s), FileMemoryService(s.memory_file))
    agent.progress = lambda _l: None
    agent.chat("看看 code.py")
    assert not {"search_chats", "list_reminders"} & seen[-1]
    agent.reset()
    agent.ventures_brief = None
    agent.chat("（程序：后台命令 job1-1 跑完了，用 check_command 看结果）")
    assert "check_command" in seen[-1]


def test_system_prompt_says_which_group_whenever_it_names_a_put_away_tool(she):
    """系统提示的规矩里点名要她用的工具（search_chats、start_command、start_venture……）收起来了：后面写明在哪组，
    不然她照着提示去调，列表里却没有。"""
    # 收起来的工具目录、“拿哪个工具”本身不查；可用技能那段是技能文件自己的说明（load_skill 的结果点名时会自动打开）
    skip = ("## 收起来的工具", "## 拿哪个工具", "## 可用技能")
    parts = [p for p in re.split(r"\n(?=## )", she.system_prompt(dynamic=False)) if not p.startswith(skip)]
    text = "\n".join(parts)
    assert "start_command" in text and "search_chats" in text                 # 真查到了要查的东西
    for g, (_when, tools) in GROUPS.items():
        for n in tools:
            for m in re.finditer(rf"(?<![A-Za-z_]){n}(?![A-Za-z_])", text):
                assert f"“{g}”" in text[m.end():m.end() + 40], (n, text[m.start() - 20:m.end() + 40])


# ---------- when_to_use（B 线，12-09）：常用内置工具都有“什么时候用”；打开组时列给她看 ----------

BUILTIN_WITH_WHEN = {
    "open_tools", "read_file", "write_file", "make_document", "edit_file", "find_files", "list_files",
    "search_files", "run_command", "start_command", "check_command", "stop_command", "web_search", "web_fetch",
    "search_chats", "search_memory", "remember", "correct_memory",
    "update_plan", "record_check", "task_note",
    "set_reminder", "list_reminders", "cancel_reminder", "promise_later", "cancel_later",
    "call_him", "research", "propose",
}


def test_builtin_tools_have_when_to_use(full):
    tools = full.all_tools()
    missing = [n for n in sorted(BUILTIN_WITH_WHEN) if n not in tools or not tools[n].when_to_use]
    assert not missing, f"这些常用工具还没写“什么时候用”：{missing}"


def test_open_tools_lists_when_to_use(full):
    out = full._open_group("后台命令")                  # start_command / check_command / stop_command
    assert out.startswith("已打开 后台命令")
    assert "每个工具什么时候用" in out and "start_command：" in out and "check_command：" in out

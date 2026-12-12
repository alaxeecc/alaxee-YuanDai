"""P5 Skills：来源与优先级、宽松读取、版本与历史、她自己选技能、验收标准、模型选择、
从 GitHub 安装、技能评估（用 / 不用这个 Skill 对比）。都不联网。"""
from __future__ import annotations

import io
import json
import time
import zipfile
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient

from yuandai import skill_evals as se
from yuandai import skills_install as si
from yuandai.agent import Agent
from yuandai.config import Settings
from yuandai.extensions import Extensions, SkillsOnly
from yuandai.memory import FileMemoryService
from yuandai.models import MockLLM
from yuandai.server import AppState, create_app
from yuandai.skills import SkillLibrary, extract_criteria, loaded_skill_names, register_skill_tools
from yuandai.tools import ToolRegistry


def write_skill(root: Path, folder: str, front: str, body: str = "# 做法\n1. 第一步", files: dict | None = None):
    d = root / folder
    d.mkdir(parents=True, exist_ok=True)
    (d / "SKILL.md").write_text(f"---\n{front}\n---\n\n{body}\n", encoding="utf-8")
    for rel, text in (files or {}).items():
        (d / rel).parent.mkdir(parents=True, exist_ok=True)
        (d / rel).write_text(text, encoding="utf-8")
    return d


@pytest.fixture
def roots(tmp_path):
    r = {k: tmp_path / k for k in ("builtin", "data", "agents", "claude", "work")}
    r["work"].mkdir()
    r["tmp"] = tmp_path
    return r


def lib_of(r, external=True) -> SkillLibrary:
    ext = [("agents", r["agents"]), ("claude", r["claude"])] if external else []
    return SkillLibrary(r["builtin"], r["data"] / "skills", r["data"] / "skills-state.json", external_dirs=ext)


def tool_names(reg) -> set[str]:
    return set(reg.all_tools())


# ---------------------------------------------------------------- 来源、优先级、宽松读取

def test_cross_client_sources_precedence_and_shadowing(roots):
    write_skill(roots["claude"], "pdf", "name: pdf\ndescription: Claude 那边装的 PDF 技能")
    write_skill(roots["agents"], "pdf", "name: pdf\ndescription: agents 目录的 PDF 技能")
    write_skill(roots["claude"], "only-claude", "name: only-claude\ndescription: 只有 Claude 有")
    write_skill(roots["builtin"], "notes", "name: notes\ndescription: 自带的")
    write_skill(roots["data"] / "skills", "notes", "name: notes\ndescription: 我自己装的")
    (roots["claude"] / ".git").mkdir()
    (roots["claude"] / "node_modules").mkdir()
    lib = lib_of(roots)
    assert lib.get("pdf").source == "agents" and lib.get("pdf").description.startswith("agents")
    assert lib.get("only-claude").source == "claude" and lib.get("only-claude").read_only
    assert lib.get("notes").source == "user"
    assert any("也有同名" in w for w in lib.get("pdf").warnings)
    assert {(s["name"], s["source"]) for s in lib.shadowed} == {("pdf", "claude"), ("notes", "builtin")}
    # 每个都可以单独停用；停用的不进目录
    assert lib.set_status("only-claude", "disabled")
    assert "only-claude" not in [s.name for s in lib_of(roots).catalog()]
    # 别的工具的技能远黛不删
    with pytest.raises(ValueError, match="不改动"):
        lib.remove("pdf")


def test_lenient_yaml_and_skip_rules(roots):
    write_skill(roots["builtin"], "colon", "name: colon\ndescription: Use when: the user asks about PDFs")
    write_skill(roots["builtin"], "nodesc", "name: nodesc")
    write_skill(roots["builtin"], "badyaml", "name: [unclosed\ndescription: x")
    write_skill(roots["builtin"], "Mismatch", "name: other-name\ndescription: 名字和文件夹不一样")
    lib = lib_of(roots, external=False)
    assert lib.get("colon").description == "Use when: the user asks about PDFs"
    assert lib.get("nodesc") is None and lib.get("badyaml") is None
    errors = {Path(e["path"]).name: e["error"] for e in lib.errors}
    assert "description" in errors["nodesc"] and "YAML" in errors["badyaml"]
    assert any("不一致" in w for w in lib.get("other-name").warnings)      # 只提示，照样能用


def test_criteria_and_metadata(roots):
    body = ("# 周报\n1. 先问本周做了什么\n\n## 验收标准\n- 有“本周”和“下周”两部分\n- 不超过 300 字\n\n## 附录\n不是标准")
    write_skill(roots["builtin"], "weekly", "name: weekly\ndescription: 写周报\nlicense: MIT\ncompatibility: 需要联网\n"
                "allowed-tools: Bash(git:*) Read\nmetadata:\n  version: '1.2'\n  yuandai-model: strong", body,
                files={"scripts/build.py": "print(1)"})
    s = lib_of(roots, external=False).get("weekly")
    d = s.to_dict()
    assert d["criteria"] == ["有“本周”和“下周”两部分", "不超过 300 字"]
    assert d["version"] == "1.2" and d["model"] == "strong" and d["license"] == "MIT"
    assert d["maps_to"] == ["read_file", "run_command"] and d["needs_shell"] and len(d["fingerprint"]) == 12
    assert extract_criteria("# x\n### Acceptance criteria\n1. a\n2) b\n### next\n- c") == ["a", "b"]
    assert extract_criteria("没有这一节") == []


# ---------------------------------------------------------------- 加载工具

def test_tools_only_when_skills_exist_and_names_are_enumerated(roots):
    lib = lib_of(roots, external=False)
    reg = ToolRegistry(Settings(working_dir=roots["work"], data_dir=roots["data"]))
    register_skill_tools(reg, lib)
    assert "load_skill" not in tool_names(reg) and "read_skill_file" not in tool_names(reg)
    assert "save_skill" in tool_names(reg)                       # 她写第一个技能也要用它

    write_skill(roots["builtin"], "trip", "name: trip\ndescription: 行程")
    write_skill(roots["builtin"], "manual-only", "name: manual-only\ndescription: 只能手动用\n"
                "disable-model-invocation: true")
    lib.reload()
    schema = {t["function"]["name"]: t["function"]["parameters"] for t in reg.schemas()}
    assert sorted(schema["load_skill"]["properties"]["name"]["enum"]) == ["manual-only", "trip"]
    assert sorted(schema["read_skill_file"]["properties"]["name"]["enum"]) == ["manual-only", "trip"]
    assert "manual-only" in SkillsOnly(lib).prompt() and "trip" in SkillsOnly(lib).prompt()


def test_skill_content_wrapping_and_shell_hint(roots):
    write_skill(roots["builtin"], "tool-skill", "name: tool-skill\ndescription: 要跑脚本",
                files={"scripts/run.py": "print(1)", "references/a.md": "资料", ".hidden/x": "不列出"})
    lib = lib_of(roots, external=False)
    shell = {"on": False}
    reg = ToolRegistry(Settings(working_dir=roots["work"], data_dir=roots["data"]))
    register_skill_tools(reg, lib, allow_shell=lambda: shell["on"])
    out = reg.call("load_skill", {"name": "tool-skill"})
    assert out.startswith('<skill_content name="tool-skill">') and out.rstrip().endswith("</skill_content>")
    assert "description:" not in out                                  # 头信息去掉了
    assert "- scripts/run.py" in out and "- references/a.md" in out and ".hidden" not in out
    assert "资料" not in out                                          # 附带文件不一次读进来
    assert "执行系统命令" in out and "跟用户怎么说话还是你自己的样子" in out     # 技能不改变她说话的方式
    shell["on"] = True
    assert "run_command" in reg.call("load_skill", {"name": "tool-skill"})
    assert loaded_skill_names([{"role": "tool", "content": out}, {"role": "user", "content": "x"}]) == ["tool-skill"]


# ---------------------------------------------------------------- 版本、历史、删除

def test_self_written_versions_history_restore_and_delete(roots):
    lib = lib_of(roots, external=False)
    s1 = lib.save_new("tea-notes", "记录喝茶偏好时使用", "1. 先问茶名")
    assert s1.status == "enabled" and s1.version == "1"
    fp1 = s1.fingerprint()
    time.sleep(0.002)
    s2 = lib.save_new("tea-notes", "记录喝茶偏好时使用", "1. 先问茶名\n2. 再问温度")
    assert s2.version == "2" and s2.fingerprint() != fp1
    hist = lib.history("tea-notes")
    assert [h["reason"] for h in hist] == ["updated"] and hist[0]["version"] == "1"
    # 用户停用后她改进技能：仍然保持停用
    lib.set_status("tea-notes", "disabled")
    assert lib.save_new("tea-notes", "记录喝茶偏好时使用", "第三版").status == "disabled"
    lib.set_status("tea-notes", "enabled")
    # 换回第 1 版：现在这份（第 3 版）进历史
    restored = lib.restore("tea-notes", hist[0]["id"])
    assert "再问温度" not in restored.body() and "先问茶名" in restored.body()
    assert len(lib.history("tea-notes")) == 3
    with pytest.raises(ValueError):
        lib.restore("tea-notes", "../../x")
    # 删除：先存进历史，可以从历史恢复
    lib.remove("tea-notes")
    assert lib.get("tea-notes") is None and not (roots["data"] / "skills" / "tea-notes").exists()
    last = lib.history("tea-notes")[0]
    assert last["reason"] == "removed"
    assert [r["name"] for r in lib.removed()] == ["tea-notes"]
    assert lib.restore("tea-notes", last["id"]).status == "enabled" and lib.removed() == []


def test_cannot_overwrite_skills_she_did_not_write(roots):
    write_skill(roots["data"] / "skills", "mine", "name: mine\ndescription: 用户装的")
    write_skill(roots["agents"], "other", "name: other\ndescription: 别的工具的")
    lib = lib_of(roots)
    for name in ("mine", "other"):
        with pytest.raises(ValueError, match="不是你写的"):
            lib.save_new(name, "x", "y")


# ---------------------------------------------------------------- 在任务里用

def call(tool, **args):
    return {"role": "assistant", "content": None, "tool_calls": [{"id": f"c{time.time_ns()}", "name": tool,
                                                                  "arguments": args}]}


def say(text):
    return {"role": "assistant", "content": text, "tool_calls": []}


def agent_with(roots, script, verify_script=None, strong=None):
    lib = lib_of(roots, external=False)
    s = Settings(working_dir=roots["work"], data_dir=roots["data"])
    llm = MockLLM(script)
    agent = Agent(s, llm, memory=FileMemoryService(s.memory_file), extensions=SkillsOnly(lib))
    agent.progress = lambda _l: None
    agent.verify_llm = MockLLM(verify_script or [])
    agent.strong_llm = strong
    return agent, llm


def test_load_once_per_task_and_record_version(roots):
    write_skill(roots["builtin"], "trip", "name: trip\ndescription: 规划行程\nmetadata:\n  version: '3'")
    agent, llm = agent_with(roots, [call("load_skill", name="trip"), call("load_skill", name="trip"), say("好了")])
    r = agent.chat("帮我规划去釜山的行程")
    tool_msgs = [m["content"] for m in llm.calls[-1] if m["role"] == "tool"]
    assert tool_msgs[0].startswith('<skill_content name="trip">') and "版本 3" in tool_msgs[0]
    assert "已经加载过了" in tool_msgs[1] and "<skill_content" not in tool_msgs[1]
    assert r.skills == ["trip"] and r.status == "completed"
    events = [json.loads(line) for line in (roots["data"] / "tasks" / r.task_id / "events.jsonl").read_text(
        encoding="utf-8").splitlines()]
    loaded = [e["data"] for e in events if e["type"] == "skill.loaded"]
    assert len(loaded) == 1 and loaded[0]["version"] == "3"
    assert len(loaded[0]["fingerprint"]) == 12 and "how" not in loaded[0]
    # 运行账本第二批（12-09）：成功加载也记 used（“前面已经加载过了”不重复记、也不算失败）
    caps = [e for e in events if e["type"] == "cap.skills"]
    assert len(caps) == 1 and caps[0]["data"]["outcome"] == "used" and caps[0]["data"]["name"] == "trip"
    assert not [e for e in caps if e["data"]["outcome"] == "failed"]


def test_skill_that_failed_to_load_goes_into_the_run_ledger(roots):
    """运行账本第二批（12-07）：想用的技能没加载上（名字不对），记 cap.skills failed，云端和体检看得到。"""
    write_skill(roots["builtin"], "trip", "name: trip\ndescription: 规划行程")
    agent, _llm = agent_with(roots, [call("load_skill", name="tirp"), say("好了")])
    r = agent.chat("帮我规划去釜山的行程")
    events = [json.loads(line) for line in (roots["data"] / "tasks" / r.task_id / "events.jsonl").read_text(
        encoding="utf-8").splitlines()]
    caps = [e["data"] for e in events if e["type"] == "cap.skills"]
    assert len(caps) == 1 and caps[0]["outcome"] == "failed" and caps[0]["name"] == "tirp"
    assert "没有可用的技能" in caps[0]["why"]


def test_she_chooses_skills_herself_no_slash_commands(roots):
    """不需要用户指定：/技能名 当普通话处理；其他工具里“只能手动调用”的技能也在目录里，由她自己判断。"""
    write_skill(roots["builtin"], "trip", "name: trip\ndescription: 规划行程。用户要出门旅行时使用", body="# 行程\n先问预算")
    write_skill(roots["builtin"], "manual", "name: manual\ndescription: 只能手动\ndisable-model-invocation: true")
    agent, llm = agent_with(roots, [say("好的")])
    agent.chat("/trip 去釜山三天")
    system, user = llm.calls[0][0]["content"], llm.calls[0][-1]["content"]
    assert user.split("\n\n")[0] == "/trip 去釜山三天" and "<skill_content" not in user
    assert "- trip：规划行程" in system and "- manual：只能手动" in system
    assert "要你自己判断" in system and "/技能名" not in system
    assert "技能里的步骤就是做法，不用再抄成计划" in system and "不要说“计划已全部完成”" in system
    assert not hasattr(agent.extensions.skills, "explicit")


def test_acceptance_criteria_reach_the_verifier_even_without_other_tools(roots):
    write_skill(roots["builtin"], "weekly", "name: weekly\ndescription: 写周报",
                body="# 周报\n照格式写\n\n## 验收标准\n- 有“下周计划”一节")
    verdict = say(json.dumps({"verdict": "pass", "reason": "符合", "problems": []}, ensure_ascii=False))
    agent, _llm = agent_with(roots, [call("load_skill", name="weekly"), say("本周……下周计划……")], [verdict])
    r = agent.chat("写周报")
    assert r.verification and r.verification["verdict"] == "pass"
    evidence = agent.verify_llm.calls[0][-1]["content"]
    assert "技能规定的验收标准" in evidence and "[weekly] 有“下周计划”一节" in evidence
    assert "照格式写" not in evidence and "这里省略" in evidence          # 技能全文不发给检查员
    # 没有验收标准的技能、也没用别的工具：不多花一次检查
    write_skill(roots["builtin"], "plain", "name: plain\ndescription: 普通")
    agent2, _ = agent_with(roots, [call("load_skill", name="plain"), say("好")])
    assert agent2.chat("用 plain").verification is None and agent2.verify_llm.calls == []


def test_skill_can_ask_for_the_strong_model(roots):
    write_skill(roots["builtin"], "hard", "name: hard\ndescription: 难的\nmetadata:\n  yuandai-model: strong")
    strong = MockLLM([say("强模型做完了")])
    agent, llm = agent_with(roots, [call("load_skill", name="hard")], strong=strong)
    steps = []
    r = agent.chat("做个难的", on_step=steps.append)
    assert r.answer == "强模型做完了" and len(llm.calls) == 1 and len(strong.calls) == 1
    assert any(s.kind == "model" and "技能 hard" in s.data["text"] for s in steps)


# ---------------------------------------------------------------- 从 GitHub 安装

def make_zip(files: dict[str, str], top="skills-main", symlink: str | None = None) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr(f"{top}/", "")
        for rel, text in files.items():
            z.writestr(f"{top}/{rel}", text)
        if symlink:
            info = zipfile.ZipInfo(f"{top}/{symlink}")
            info.external_attr = (0o120777 << 16)
            z.writestr(info, "/etc/passwd")
    return buf.getvalue()


def fake_github(zips: dict[str, bytes], seen: list | None = None) -> httpx.Client:
    def handler(req: httpx.Request) -> httpx.Response:
        if seen is not None:
            seen.append(str(req.url))
        for key, data in zips.items():
            if req.url.path == key:
                return httpx.Response(200, content=data)
        return httpx.Response(404)
    return httpx.Client(transport=httpx.MockTransport(handler))


REPO = {
    "README.md": "x",
    "skills/pdf/SKILL.md": "---\nname: pdf\ndescription: 处理 PDF\n---\n做法",
    "skills/pdf/scripts/fill.py": "print(1)",
    "skills/pdf/nested/SKILL.md": "---\nname: nested\ndescription: 附件里的\n---\n",
    "skills/docx/SKILL.md": "---\nname: docx\ndescription: 处理 Word\n---\n做法",
    "skills/broken/SKILL.md": "---\nname: broken\n---\n没有描述",
    "skills/evil/SKILL.md": "---\nname: evil\ndescription: 路径越界\n---\n",
}


def test_parse_github_url():
    assert si.parse_github_url("https://github.com/anthropics/skills") == ("anthropics", "skills", "HEAD", "")
    assert si.parse_github_url("https://github.com/a/b/tree/main/skills/pdf") == ("a", "b", "main", "skills/pdf")
    assert si.parse_github_url("https://github.com/a/b/blob/v2/x/SKILL.md") == ("a", "b", "v2", "x")
    assert si.parse_github_url("https://github.com/a/b.git") == ("a", "b", "HEAD", "")
    for bad in ("https://gitlab.com/a/b", "github.com", "https://github.com/a"):
        with pytest.raises(ValueError):
            si.parse_github_url(bad)


def test_install_update_and_safety(roots):
    lib = lib_of(roots, external=False)
    seen: list = []
    client = fake_github({"/a/skills/zip/HEAD": make_zip(REPO, symlink="skills/evil/link"),
                          "/a/skills/zip/main": make_zip({**REPO, "skills/pdf/SKILL.md":
                                                          "---\nname: pdf\ndescription: 处理 PDF v2\n---\n新做法"})},
                         seen)
    r = si.install(lib, "https://github.com/a/skills", client=client)
    assert seen[0] == "https://codeload.github.com/a/skills/zip/HEAD"
    assert sorted((i["name"], i["action"]) for i in r["installed"]) == [("docx", "new"), ("evil", "new"), ("pdf", "new")]
    assert [s["path"] for s in r["skipped"]] == ["skills/broken"]
    assert lib.get("nested") is None and (roots["data"] / "skills" / "pdf" / "nested" / "SKILL.md").is_file()
    assert not (roots["data"] / "skills" / "evil" / "link").exists()          # 符号链接不解出来
    assert (roots["data"] / "skills" / "pdf" / "scripts" / "fill.py").is_file()
    src = si.read_sources(lib)["pdf"]
    assert src["url"] == "https://github.com/a/skills/tree/HEAD/skills/pdf"
    # 同样的内容再装一次：不动
    assert {i["action"] for i in si.install(lib, "https://github.com/a/skills", client=client)["installed"]} == {"same"}
    # 从另一个分支更新 pdf：旧的进历史
    r = si.install(lib, "https://github.com/a/skills/tree/main/skills/pdf", client=client)
    assert r["installed"] == [{"name": "pdf", "action": "updated"}]
    assert lib.get("pdf").description == "处理 PDF v2" and lib.history("pdf")[0]["reason"] == "updated"
    with pytest.raises(ValueError, match="找不到"):
        si.install(lib, "https://github.com/a/missing", client=client)
    with pytest.raises(ValueError, match="没有"):
        si.install(lib, "https://github.com/a/skills/tree/HEAD/nothing-here", client=client)
    # 远黛自己写的同名技能不覆盖
    lib.remove("docx")
    lib.save_new("docx", "她自己写的 Word 技能", "做法")
    r = si.install(lib, "https://github.com/a/skills", client=client)
    assert any("远黛自己写的" in s["reason"] for s in r["skipped"])


def test_zip_path_traversal_is_ignored(roots):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("r-main/ok/SKILL.md", "---\nname: ok\ndescription: 正常\n---\n")
        z.writestr("r-main/ok/../../../escape.txt", "x")
    lib = lib_of(roots, external=False)
    si.install(lib, "https://github.com/a/r", client=fake_github({"/a/r/zip/HEAD": buf.getvalue()}))
    assert lib.get("ok") is not None
    assert not list(roots["tmp"].rglob("escape.txt"))


# ---------------------------------------------------------------- 技能评估

EVALS = {"skill_name": "csv-report", "evals": [
    {"id": 1, "prompt": "把 sales.csv 汇总成报告", "expected_output": "按月汇总的报告",
     "files": ["evals/files/sales.csv"], "assertions": ["写出了 report.md", "报告里有 3 月的合计"]},
    {"id": 2, "prompt": "随便聊聊这份数据", "expected_output": "简短说明"}]}


def eval_skill(root: Path, evals: dict | None = None) -> Path:
    d = write_skill(root, "csv-report", "name: csv-report\ndescription: 把 CSV 汇总成报告\nmetadata:\n  version: '2'",
                    body="# 做法\n写 report.md，每月一行，最后写合计",
                    files={"evals/files/sales.csv": "month,amount\n3,10\n3,5\n"})
    (d / "evals" / "evals.json").write_text(json.dumps(evals or EVALS, ensure_ascii=False), encoding="utf-8")
    return d


def test_load_evals_validation(roots):
    d = eval_skill(roots["builtin"])
    suite = se.load_evals(d)
    assert [c["id"] for c in suite["evals"]] == [1, 2] and suite["evals"][1]["assertions"] == []

    def write(obj):
        (d / "evals" / "evals.json").write_text(json.dumps(obj), encoding="utf-8")

    write({"skill_name": "not-csv-report", "evals": [{"id": 1, "prompt": "x"}]})
    with pytest.raises(ValueError, match="skill_name"):
        se.load_evals(d)

    write({"skill_name": "csv-report", "evals": [{"id": 1, "prompt": "x", "files": ["../../etc/passwd"]}]})
    with pytest.raises(ValueError, match="不在技能文件夹里"):
        se.load_evals(d)

    (d / "evals" / "evals.json").write_text("{bad", encoding="utf-8")
    with pytest.raises(ValueError, match="JSON"):
        se.load_evals(d)

    write({"skill_name": "csv-report", "evals": [{"id": 1}]})
    with pytest.raises(ValueError, match="prompt"):
        se.load_evals(d)

    write({"skill_name": "csv-report", "evals": [{"id": 1, "prompt": "x", "assertions": ["ok", "  "]}]})
    with pytest.raises(ValueError, match="assertions"):
        se.load_evals(d)

    write({"skill_name": "csv-report", "evals": [{"id": 1, "prompt": "x"}, {"id": 1, "prompt": "y"}]})
    with pytest.raises(ValueError, match="重复"):
        se.load_evals(d)

    write({"skill_name": "csv-report", "evals": [{"id": 0, "prompt": "x"}]})
    with pytest.raises(ValueError, match="正整数"):
        se.load_evals(d)

    write({"skill_name": "csv-report", "evals": [{"id": True, "prompt": "x"}]})
    with pytest.raises(ValueError, match="正整数"):
        se.load_evals(d)


class ScriptedByMode:
    """假模型：看消息里有没有技能说明，决定“用了技能”还是“没用技能”的做法；评分员按文件内容打分。"""

    def __init__(self, settings):
        self.settings = settings
        self.usage = {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0, "reported": 0}
        self.seen: list = []

    def chat(self, messages, tools=None, on_text=None):
        self.usage["total_tokens"] += 100
        self.usage["reported"] += 1
        sys_text = messages[0]["content"]
        if sys_text.startswith("你是评分员"):
            ev = messages[-1]["content"]
            if "检查条件" in ev:
                has_report = "### report.md" in ev
                has_total = "合计 15" in ev
                return {"role": "assistant", "content": json.dumps({"results": [
                    {"text": "a", "passed": has_report, "evidence": "看到了 report.md" if has_report else "没有文件"},
                    {"text": "b", "passed": has_total, "evidence": "合计 15" if has_total else "没有合计"}],
                    "summary": "ok"}, ensure_ascii=False), "tool_calls": []}
            return {"role": "assistant", "content": '{"verdict": "pass", "reason": "说明了", "problems": []}',
                    "tool_calls": []}
        if sys_text.startswith("你是远黛的独立检查员"):
            return {"role": "assistant", "content": '{"verdict": "pass", "reason": "好", "problems": []}', "tool_calls": []}
        user = next(m for m in messages if m["role"] == "user")["content"]
        self.seen.append(user)
        tool_texts = [m["content"] for m in messages if m["role"] == "tool"]
        loaded = any("<skill_content" in t for t in tool_texts)
        wrote = any("<skill_content" not in t for t in tool_texts)        # 除了读技能，已经用过别的工具
        if "- csv-report：" in sys_text and "sales.csv" in user and not loaded:
            return {"role": "assistant", "content": None, "tool_calls": [
                {"id": "l1", "name": "load_skill", "arguments": {"name": "csv-report"},
                 "arguments_raw": "{}", "arguments_error": None}]}
        if "sales.csv" in user and not wrote:
            content = "3 月：15\n合计 15" if loaded else "有数据"
            return {"role": "assistant", "content": None, "tool_calls": [
                {"id": "w1", "name": "write_file", "arguments": {"path": "report.md", "content": content},
                 "arguments_raw": "{}", "arguments_error": None}]}
        return {"role": "assistant", "content": "做好了", "tool_calls": []}


def test_run_skill_evals_with_vs_without(roots):
    eval_skill(roots["builtin"])
    lib = lib_of(roots, external=False)
    skill = lib.get("csv-report")
    s = Settings(working_dir=roots["work"], data_dir=roots["data"])
    made: list = []

    def factory(settings):
        m = ScriptedByMode(settings)
        made.append(m)
        return m

    progress: list = []
    report = se.run_skill_evals(skill, s, factory, factory(s), on_progress=progress.append)
    c1 = report["cases"][0]
    assert c1["with_skill"]["grading"]["passed"] == 2 and c1["without_skill"]["grading"]["passed"] == 1
    assert c1["with_skill"]["skills_used"] == ["csv-report"] and c1["without_skill"]["skills_used"] == []
    assert c1["with_skill"]["tokens"] and c1["with_skill"]["outputs"] == [{"path": "report.md", "chars": len("3 月：15\n合计 15")}]
    assert "看到了 report.md" in c1["with_skill"]["grading"]["assertions"][0]["evidence"]
    summary = report["summary"]
    assert summary["with_skill"]["passed"] == 3 and summary["without_skill"]["passed"] == 2
    assert summary["delta"] > 0 and "更好" in summary["verdict"]
    assert report["version"] == "2" and report["fingerprint"] == skill.fingerprint()
    # 没有偷偷替她指定技能：用户消息就是原题；技能的 evals 文件夹（含答案）不在她能读的技能目录里
    assert all("<skill_content" not in u and not u.startswith("/") for m in made for u in m.seen)
    # 第 2 个用例没提到 CSV，她没去读这个技能：如实统计，并在结论里提示描述可以写清楚
    assert summary["with_skill"]["used_skill"] == 1 and summary["with_skill"]["runs"] == 2
    assert report["cases"][1]["with_skill"]["skills_used"] == [] and "只想到用了 1 次" in summary["verdict"]
    assert list(roots["work"].iterdir()) == []
    assert progress[-1]["index"] == 4 and progress[-1]["total"] == 4
    path = se.save_report(report, roots["data"])
    listed = se.list_reports(roots["data"], "csv-report")
    assert listed[0]["id"] == path.stem and listed[0]["summary"]["delta"] == summary["delta"]
    assert se.load_report(roots["data"], "csv-report", path.stem)["skill"] == "csv-report"
    assert se.load_report(roots["data"], "csv-report", "../x") is None


def test_grader_failures_count_as_not_passed(roots):
    class Broken:
        def chat(self, *a, **k):
            raise RuntimeError("boom")

    case = {"prompt": "p", "expected_output": "", "assertions": ["a", "b"]}
    run = {"status": "completed", "answer": "x", "error": "", "_outputs": [], "tools": []}
    g = se.grade(Broken(), case, run)
    assert g["passed"] == 0 and g["total"] == 2 and "评分出错" in g["assertions"][0]["evidence"]

    class Garbled:
        def chat(self, *a, **k):
            return {"content": "不是 JSON"}

    g = se.grade(Garbled(), case, run)
    assert g["passed"] == 0 and "没有给出" in g["assertions"][1]["evidence"]


# ---------------------------------------------------------------- 接口

@pytest.fixture
def server(roots, monkeypatch):
    builtin = roots["builtin"]
    write_skill(builtin, "skill-writing", "name: skill-writing\ndescription: 怎样写技能")
    eval_skill(builtin)
    cfg_path = roots["tmp"] / "config.yaml"
    cfg_path.write_text(f"working_dir: {roots['work']}\ndata_dir: {roots['data']}\n", encoding="utf-8")
    st = AppState(config_path=cfg_path, env_path=roots["tmp"] / ".env",
                  local_path=roots["data"] / "settings.local.yaml", environ={}, builtin_skills=builtin)
    st.eval_llm_factory = lambda settings: ScriptedByMode(settings)
    st.skill_install_client = fake_github({"/a/skills/zip/HEAD": make_zip(REPO)})
    client = TestClient(create_app(st, transport=httpx.MockTransport(lambda r: httpx.Response(500))),
                        base_url="http://127.0.0.1:8765")
    yield client, st
    client.close()


def test_skill_endpoints(server, roots):
    client, st = server
    info = client.get("/api/extensions").json()
    names = {s["name"]: s for s in info["skills"]}
    assert names["csv-report"]["has_evals"] and names["csv-report"]["source_text"] == "项目自带"
    assert info["skill_eval"] == {"running": False}

    r = client.post("/api/skills-install", json={"url": "https://github.com/a/skills"})
    assert r.status_code == 200 and {i["name"] for i in r.json()["result"]["installed"]} == {"pdf", "docx", "evil"}
    pdf = next(s for s in r.json()["skills"] if s["name"] == "pdf")
    assert pdf["installed_from"].endswith("/skills/pdf") and pdf["source_text"] == "你装的"
    assert client.post("/api/skills-install", json={"url": "https://example.com/x"}).status_code == 400
    assert client.post("/api/skills/pdf/update").json()["result"]["installed"] == [{"name": "pdf", "action": "same"}]

    d = client.get("/api/skills/csv-report").json()
    assert "写 report.md" in d["body"] and d["evals"]["count"] == 2 and "evals/evals.json" in d["file_list"]
    assert client.get("/api/skills/nope").status_code == 404
    assert client.post("/api/skills/csv-report/delete").status_code == 409          # 自带的不能删

    assert client.post("/api/skills/pdf/delete").status_code == 200
    assert "pdf" not in si.read_sources(st.extensions.skills)
    hist = client.get("/api/skills/docx").json()["history"]
    assert hist == []
    removed = st.extensions.skills.history("pdf")[0]
    r = client.post("/api/skills/pdf/restore", json={"id": removed["id"]})
    assert r.status_code == 200 and any(s["name"] == "pdf" for s in r.json()["skills"])
    assert client.post("/api/skills/pdf/restore", json={"id": "nope"}).status_code == 404

    # 一键评估
    assert client.post("/api/skills/pdf/evals/run").status_code == 400            # 没有 evals.json
    assert client.post("/api/skills/csv-report/evals/run").json()["total"] == 4
    for _ in range(200):
        status = client.get("/api/skill-evals/status").json()
        if not status["running"]:
            break
        time.sleep(0.05)
    assert status["error"] == "" and status["report_id"] and status["summary"]["delta"] > 0
    d = client.get("/api/skills/csv-report").json()
    assert d["eval_reports"][0]["id"] == status["report_id"]
    full = client.get(f"/api/skills/csv-report/evals/{status['report_id']}").json()
    assert full["cases"][0]["with_skill"]["grading"]["passed"] == 2
    assert client.get("/api/skills/csv-report/evals/nope").status_code == 404


def test_summary_when_she_never_uses_the_skill():
    def run(used, passed):
        return {"grading": {"passed": passed, "total": 1}, "tokens": None, "seconds": 1, "model_calls": 1,
                "status": "completed", "skills_used": ["x"] if used else []}
    s = se.summarize([{"with_skill": run(False, 1), "without_skill": run(False, 0)}])
    assert s["with_skill"]["used_skill"] == 0 and "一次都没想到用" in s["verdict"]
    s = se.summarize([{"with_skill": run(True, 1), "without_skill": run(False, 0)}])
    assert s["verdict"] == "装了这个 Skill 结果更好"


def test_bundled_skills_are_valid():
    """项目自带的 Skill：都能读、名字规范、带评估用例的用例格式正确（用户没有别的 Skill 时可以直接拿它们试）。"""
    root = Path(__file__).resolve().parent.parent / "skills"
    lib = SkillLibrary(root, root / "_none", root / "_none" / "state.json", external_dirs=[])
    assert lib.errors == [] and all(not s.warnings for s in lib.skills.values())
    assert {"skill-writing", "meeting-minutes", "korean-translation", "ue-room-lighting",
            "ue-body-motions"} <= set(lib.skills)
    assert lib.get("ue-room-lighting").needs_shell()      # 带了读 .blend 的脚本
    for name in ("meeting-minutes", "korean-translation"):
        s = lib.get(name)
        assert s.criteria() and s.version == "2"
        suite = se.load_evals(s.path)
        assert suite["skill_name"] == name and all(c["assertions"] for c in suite["evals"])


def test_ue_open_window_script_helpers():
    """ue-room-lighting 的“开窗”脚本：在 UE 外只测纯函数（认玻璃、窗帘、太阳朝向、窗外的东西）。"""
    import importlib.util
    from pathlib import Path
    p = Path(__file__).resolve().parents[1] / "skills" / "ue-room-lighting" / "scripts" / "ue_open_window.py"
    spec = importlib.util.spec_from_file_location("ue_open_window", p)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    assert m.is_glass("Glass.001") and m.is_glass("M_Window_Glass") and m.is_glass("玻璃")
    assert not m.is_glass("Window_Frame") and not m.is_glass("curtain_glass_like")
    assert m.is_glass("Material.012", "window_glass_mesh") and not m.is_glass("Material.012", "window_frame")
    assert m.is_windowish("Window") and not m.is_windowish("Glass") and not m.is_windowish("Curtain")
    assert m.is_curtain("curtain_2_001") and m.is_curtain("", "窗帘")
    assert abs(m.sun_yaw((0, 300), (0, 0)) - (-90)) < 1e-6       # 窗在 +Y：光往 −Y 照进屋
    assert m.beyond_window((0, 500), (0, 300), (0, 0)) and not m.beyond_window((0, 100), (0, 300), (0, 0))
    assert not m.beyond_window((900, 500), (0, 300), (0, 0))      # 偏得太远：不算挡着窗
    assert m.parse_args(["--apply", "--glass=Cube_014:0", "--glass=Win:2", "--pitch=30"]) == {
        "YD_APPLY": True, "YD_GLASS_SLOTS": [["Cube_014", 0], ["Win", 2]], "YD_SUN_PITCH": 30.0}
    assert m.parse_args([]) == {}


def test_ue_open_window_script_runs_against_a_fake_ue():
    """用假的 unreal 模块把整段跑一遍（只看也好、真改也好），确认脚本本身没写错。"""
    import sys
    import types
    from pathlib import Path
    p = Path(__file__).resolve().parents[1] / "skills" / "ue-room-lighting" / "scripts" / "ue_open_window.py"
    u = types.ModuleType("unreal")
    calls = []

    class V:
        def __init__(self, x=0.0, y=0.0, z=0.0):
            self.x, self.y, self.z = x, y, z

    class Named:
        def __init__(self, name):
            self.name = name

        def get_name(self):
            return self.name

    class Mat(Named):
        def get_base_material(self):
            return types.SimpleNamespace(get_editor_property=lambda k: "BLEND_OPAQUE")

    class Comp:
        def __init__(self, mesh, mats):
            self.mesh, self.mats, self.props = Named(mesh), [Mat(x) for x in mats], {}

        def get_editor_property(self, k):
            return self.mesh

        def get_num_materials(self):
            return len(self.mats)

        def get_material(self, i):
            return self.mats[i]

        def set_material(self, i, m):
            calls.append(("set_material", i, m.get_name()))

        def set_mobility(self, v):
            self.props["mobility"] = v

        def set_editor_property(self, k, v):
            self.props[k] = v

    class Actor:
        def __init__(self, label, loc=(0, 0, 0), comps=()):
            self.label, self.loc, self.comps, self.comp = label, loc, list(comps), Comp("", [])

        def get_actor_label(self):
            return self.label

        def set_actor_label(self, v):
            self.label = v

        def get_components_by_class(self, c):
            return self.comps

        def get_component_by_class(self, c):
            return self.comp

        def get_actor_bounds(self, only_colliding):
            return V(*self.loc), V(50, 50, 50)

        def get_actor_location(self):
            return V(*self.loc)

        def set_actor_rotation(self, r, teleport):
            calls.append(("rotate", round(r.yaw), r.pitch))

    class DirectionalLight(Actor):
        pass

    class SkyLight(Actor):
        pass

    class SkyAtmosphere(Actor):
        pass

    actors = [Actor("Bedroom_1_node_5", (0, 300, 150), [Comp("window", ["Window_Frame", "Glass.001"])]),
              Actor("Bedroom_1_node_6", (0, 280, 150), [Comp("curtain_2_001", ["Fabric"])]),
              Actor("Bedroom_1_node_9", (0, 600, 150), [Comp("backdrop", ["White"])]),
              Actor("YuanDai", (0, 0, 0)), DirectionalLight("DirectionalLight")]

    class EAS:
        def get_all_level_actors(self):
            return actors

        def spawn_actor_from_class(self, cls, loc):
            a = cls(cls.__name__)
            calls.append(("spawn", cls.__name__))
            return a

    class Expr:
        def set_editor_property(self, k, v):
            pass

    u.EditorActorSubsystem, u.LevelEditorSubsystem = EAS, type("LES", (), {"save_current_level": lambda s: calls.append(("save",))})
    u.get_editor_subsystem = lambda c: c()
    u.DirectionalLight, u.SkyLight, u.SkyAtmosphere = DirectionalLight, SkyLight, SkyAtmosphere
    u.StaticMeshComponent = u.SkyLightComponent = u.DirectionalLightComponent = object
    u.Vector, u.LinearColor = V, lambda *a: a
    u.Rotator = lambda roll, pitch, yaw: types.SimpleNamespace(roll=roll, pitch=pitch, yaw=yaw)
    u.ComponentMobility = types.SimpleNamespace(MOVABLE="MOVABLE")
    u.BlendMode = types.SimpleNamespace(BLEND_TRANSLUCENT="T")
    u.MaterialProperty = types.SimpleNamespace(MP_BASE_COLOR=1, MP_OPACITY=2, MP_ROUGHNESS=3, MP_SPECULAR=4)
    u.Material = u.MaterialFactoryNew = u.MaterialExpressionConstant = u.MaterialExpressionConstant3Vector = object
    u.EditorAssetLibrary = types.SimpleNamespace(does_asset_exist=lambda p: False, save_asset=lambda p: True,
                                                 load_asset=lambda p: None)
    u.AssetToolsHelpers = types.SimpleNamespace(get_asset_tools=lambda: types.SimpleNamespace(
        create_asset=lambda n, pkg, c, f: type("M", (Expr,), {"get_name": lambda s: n})()))
    u.MaterialEditingLibrary = types.SimpleNamespace(create_material_expression=lambda *a: Expr(),
                                                     connect_material_property=lambda *a: True,
                                                     recompile_material=lambda m: None)
    code = p.read_text(encoding="utf-8")
    sys.modules["unreal"] = u
    try:
        import io
        import contextlib
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            exec(compile(code, str(p), "exec"), {"YD_APPLY": False})
        rep = json.loads(out.getvalue())
        assert [(g["actor"], g["slot"], g["material"]) for g in rep["glass"]] == [("Bedroom_1_node_5", 1, "Glass.001")]
        assert rep["curtains"][0]["actor"] == "Bedroom_1_node_6" and rep["beyond_window"] == ["Bedroom_1_node_9"]
        assert rep["sky_atmosphere"] is None and not calls
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            exec(compile(code, str(p), "exec"), {"YD_APPLY": True})
        rep = json.loads(out.getvalue())
        assert rep["applied"] and rep["errors"] == []
        assert ("set_material", 1, "M_YD_WindowGlass") in calls and ("spawn", "SkyAtmosphere") in calls
        assert ("rotate", -90, -35.0) in calls and ("save",) in calls
        # 没有 execute_python_code：用户在 UE 控制台里 py "…/ue_open_window.py" --apply --glass=物体:槽
        calls.clear()
        old_argv = sys.argv
        sys.argv = [str(p), "--apply", "--glass=Bedroom_1_node_9:0"]
        try:
            with contextlib.redirect_stdout(io.StringIO()):
                exec(compile(code, str(p), "exec"), {})
        finally:
            sys.argv = old_argv
        assert ("set_material", 0, "M_YD_WindowGlass") in calls
    finally:
        sys.modules.pop("unreal", None)


def test_skill_eval_stop_is_bound_to_run_and_start_failures_release_slot(server, monkeypatch):
    import threading

    client, st = server
    started, release = threading.Event(), threading.Event()
    calls = []

    def fake_eval(*args, should_stop, **kwargs):
        calls.append(should_stop)
        started.set()
        assert release.wait(3)
        return {"cases": [], "summary": {}, "aborted": should_stop()}

    monkeypatch.setattr(se, "run_skill_evals", fake_eval)
    try:
        first = client.post("/api/skills/csv-report/evals/run").json()["run_id"]
        assert started.wait(2)
        assert client.post("/api/skills/csv-report/evals/run").status_code == 409
        assert client.get("/api/skill-evals/status").json()["run_id"] == first
        assert client.post("/api/skill-evals/stop", json={"expected_run_id": "other"}).status_code == 409
        assert not calls[0]()
        release.set()
        for _ in range(100):
            if not client.get("/api/skill-evals/status").json()["running"]:
                break
            time.sleep(.01)
        else:
            pytest.fail("first run did not finish")
        started.clear(); release.clear()
        second = client.post("/api/skills/csv-report/evals/run").json()["run_id"]
        assert second != first and started.wait(2)
        assert client.post("/api/skill-evals/stop", json={"expected_run_id": first}).status_code == 409
        assert not calls[1]()
        assert client.post("/api/skill-evals/stop", json={"expected_run_id": second}).status_code == 200
        assert calls[1]()
    finally:
        release.set()


def test_skill_eval_grader_initialization_failure_does_not_stick_running(server):
    client, st = server
    def fail(_settings):
        raise RuntimeError("mock grader failure")
    st.eval_llm_factory = fail
    with pytest.raises(RuntimeError, match="mock grader failure"):
        client.post("/api/skills/csv-report/evals/run")
    status = client.get("/api/skill-evals/status").json()
    assert not status["running"] and status["error"] == "评分模型初始化失败"

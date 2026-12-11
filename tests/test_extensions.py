"""技能（skills）与外部服务（MCP）测试：不联网，MCP 用 tests/fixtures/mcp_demo_server.py 在本机启动。"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from yuandai.agent import Agent
from yuandai.config import Settings
from yuandai.extensions import Extensions
from yuandai.mcp_client import McpManager, clean_schema, parse_config
from yuandai.memory import FileMemoryService
from yuandai.models import MockLLM
from yuandai.server import AppState, create_app
from yuandai.skills import SkillLibrary
from yuandai.tools import ToolRegistry

DEMO = ROOT / "tests" / "fixtures" / "mcp_demo_server.py"


def write_skill(root: Path, folder: str, front: str, body: str = "# 做法\n1. 第一步", files: dict | None = None):
    d = root / folder
    d.mkdir(parents=True, exist_ok=True)
    (d / "SKILL.md").write_text(f"---\n{front}\n---\n\n{body}\n", encoding="utf-8")
    for rel, text in (files or {}).items():
        (d / rel).parent.mkdir(parents=True, exist_ok=True)
        (d / rel).write_text(text, encoding="utf-8")
    return d


@pytest.fixture
def dirs(tmp_path):
    builtin, data = tmp_path / "builtin", tmp_path / "data"
    write_skill(builtin, "weekly-report", "name: weekly-report\ndescription: 写周报。用户提到周报时使用。",
                files={"references/format.md": "周报格式：本周/下周", "scripts/run.py": "print(1)"})
    write_skill(builtin, "trip", "name: trip\ndescription: 旧版行程规划")
    write_skill(builtin, "broken", "name: broken")                       # 缺描述
    write_skill(data / "skills", "trip", "name: trip\ndescription: 新版行程规划（用户自己装的）")
    return {"builtin": builtin, "data": data, "tmp": tmp_path}


def library(dirs) -> SkillLibrary:
    return SkillLibrary(dirs["builtin"], dirs["data"] / "skills", dirs["data"] / "skills-state.json")


def demo_config(path: Path, extra: dict | None = None) -> Path:
    servers = {"demo": {"command": sys.executable, "args": [str(DEMO)], "env": {"DEMO_TOKEN": "${DEMO_TOKEN}"}}}
    servers.update(extra or {})
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"mcpServers": servers}), encoding="utf-8")
    return path


# ---------------------------------------------------------------- 技能

def test_skill_scan_override_and_errors(dirs):
    lib = library(dirs)
    assert set(lib.skills) == {"weekly-report", "trip"}
    assert lib.skills["trip"].description.startswith("新版") and lib.skills["trip"].source == "user"
    assert len(lib.errors) == 1 and "description" in lib.errors[0]["error"]


def test_skill_tools_progressive_loading(dirs):
    lib = library(dirs)
    reg = ToolRegistry(Settings(working_dir=dirs["tmp"], data_dir=dirs["data"]))
    from yuandai.skills import register_skill_tools, skills_prompt
    register_skill_tools(reg, lib)
    prompt = skills_prompt(lib.enabled())
    assert "weekly-report：写周报" in prompt and "第一步" not in prompt      # 平时只有名字和描述

    out = reg.call("load_skill", {"name": "weekly-report"})
    assert "第一步" in out and "references/format.md" in out and "scripts/run.py" in out
    assert "周报格式" in reg.call("read_skill_file", {"name": "weekly-report", "path": "references/format.md"})
    assert "只能读取技能目录" in reg.call("read_skill_file", {"name": "weekly-report", "path": "../trip/SKILL.md"})
    assert "没有可用的技能" in reg.call("load_skill", {"name": "nope"})

    assert lib.set_status("weekly-report", "disabled")
    assert "没有可用的技能" in reg.call("load_skill", {"name": "weekly-report"})
    assert "weekly-report" not in skills_prompt(library(dirs).enabled())      # 状态持久保存


def test_save_skill_takes_effect_immediately(dirs):
    lib = library(dirs)
    reg = ToolRegistry(Settings(working_dir=dirs["tmp"], data_dir=dirs["data"]))
    from yuandai.skills import register_skill_tools
    register_skill_tools(reg, lib)
    assert "错误" in reg.call("save_skill", {"name": "Bad Name", "description": "x", "instructions": "y"})
    assert "已经有" in reg.call("save_skill", {"name": "trip", "description": "x", "instructions": "y"})
    out = reg.call("save_skill", {"name": "tea-notes", "description": "记录用户喝茶偏好时使用",
                                  "instructions": "1. 先问茶名"})
    assert "现在就生效" in out and "待确认" not in out
    skill = lib.get("tea-notes")
    assert skill.status == "enabled" and skill.to_dict()["created_by"] == "yuandai" and skill.version == "1"
    assert "先问茶名" in reg.call("load_skill", {"name": "tea-notes"})


# ---------------------------------------------------------------- MCP 配置

def test_parse_config_variants():
    assert parse_config("") == {}
    assert parse_config('{"mcpServers": {}}') == {}
    assert "a" in parse_config('{"a": {"command": "x"}}')                    # 只粘贴了内层
    assert "a" in parse_config('{"servers": {"a": {"url": "https://x/mcp"}}}')
    with pytest.raises(ValueError, match="第 1 行"):
        parse_config('{"mcpServers": {"a": {"command": "x"},}}')
    with pytest.raises(ValueError, match="command"):
        parse_config('{"mcpServers": {"a": {"args": []}}}')
    with pytest.raises(ValueError, match="args"):
        parse_config('{"mcpServers": {"a": {"command": "x", "args": "-y"}}}')


def test_clean_schema():
    assert clean_schema(None) == {"type": "object", "properties": {}}
    assert clean_schema({"$schema": "x", "title": "T", "type": "object"}) == {"type": "object", "properties": {}}


# ---------------------------------------------------------------- MCP 连接

def test_mcp_manager_end_to_end(tmp_path):
    cfg = demo_config(tmp_path / "mcp.json", {
        "missing": {"command": "no-such-program-yuandai"},
        "paused": {"command": "x", "disabled": True},
        "我的 服务": {"command": sys.executable, "args": [str(DEMO)]},
    })
    m = McpManager(cfg, tmp_path / "logs", environ={"DEMO_TOKEN": "t"})
    try:
        m.reload()
        st = {s["name"]: s for s in m.status()["servers"]}
        assert st["demo"]["status"] == "connected" and len(st["demo"]["tools"]) == 3
        assert st["missing"]["status"] == "error" and "找不到要启动的程序" in st["missing"]["error"]
        assert st["paused"]["status"] == "disabled"

        tools = {t.name: t for t in m.tools()}
        assert {"demo__add", "demo__fail-always"} <= set(tools)
        odd = [n for n in tools if n.endswith("__add") and n != "demo__add"][0]
        assert all(ch.isascii() for ch in odd) and " " not in odd                 # 名字符合函数名规则
        assert tools["demo__add"].parameters["required"] == ["a", "b"]

        reg = ToolRegistry(Settings(working_dir=tmp_path, data_dir=tmp_path))
        reg.add_provider(m.tools)
        assert "demo__add" in [s["function"]["name"] for s in reg.schemas()]
        assert reg.call("demo__add", {"a": 2, "b": 40}) == "结果是 42"
        assert reg.call("demo__fail-always", {"reason": "x"}).startswith("错误：")
        assert (tmp_path / "logs" / "mcp-demo.log").exists()                      # 服务的报错写进日志
        # 服务自己存下的文件（相对它的启动文件夹，像浏览器的“save it as ./x.png”“.playwright-mcp\\page.yml”）→ 换成完整路径，
        # 她拿去 read_file / look_at_image 直接打得开（12-01 云端：相对路径对着工作目录找，找不到）
        home = tmp_path / "mcp-files" / "demo"
        (home / ".playwright-mcp").mkdir(parents=True, exist_ok=True)
        (home / ".playwright-mcp" / "page-1.yml").write_text("- button 上传", encoding="utf-8")
        assert m.servers["demo"].cwd == home
        import yuandai.mcp_client as mc
        real_text = mc.tool_text
        mc.tool_text = lambda r, d=None: "- [Screenshot](./shot.png)\n- [Snapshot](.playwright-mcp\\page-1.yml)"
        try:
            said = reg.call("demo__add", {"a": 1, "b": 2})
        finally:
            mc.tool_text = real_text
        full = str((home / ".playwright-mcp" / "page-1.yml").resolve())
        assert full in said and "./shot.png" in said, said                       # 没存下来的照原样
        assert "button 上传" in reg.call("read_file", {"path": full})
        shot = reg.call("demo__viewport-shot", {})                               # 像 UE：base64 夹在 JSON 里
        name = re.search(r"\[图片 (mcp-[^\]]+)\]", shot).group(1)
        assert len(shot) < 1500 and '"success": true' in shot
        assert (tmp_path / "media" / name).read_bytes().startswith(b"\x89PNG")

        m.reload()                                                                # 重新连接后照常可用
        assert reg.call("demo__add", {"a": 1, "b": 1}) == "结果是 2"
    finally:
        m.close()


def test_saved_token_beats_stale_system_env(tmp_path):
    """12-03 他：GitHub 贴了新 Token 没用、一直重连。Windows 里留着旧的同名环境变量时，
    界面保存进 .env 的新 Token 要优先，不能一直拿旧的去连。"""
    cfg = demo_config(tmp_path / "mcp.json")
    (tmp_path / ".env").write_text("DEMO_TOKEN=新的\n", encoding="utf-8")
    m = McpManager(cfg, tmp_path / "logs", env_path=tmp_path / ".env", environ={"DEMO_TOKEN": "旧的", "OTHER": "x"})
    try:
        m.reload()
        assert m._env["DEMO_TOKEN"] == "新的" and m._env["OTHER"] == "x"
    finally:
        m.close()


def test_reload_only_restarts_what_changed(tmp_path):
    """12-04 他：“她回答的时候又点不了保存，这个应该自动保存应用吧”。改 mcp.json 后只重开变了的服务：
    没变的原样连着（她正在用的不断），新加的连上、拿掉的断开、.env 里它用的变量变了也重开；force 全部重开。"""
    cfg = demo_config(tmp_path / "mcp.json", {"keep": {"command": sys.executable, "args": [str(DEMO)]}})
    env = {"DEMO_TOKEN": "t"}
    m = McpManager(cfg, tmp_path / "logs", environ=env)
    try:
        m.reload()
        keep, demo = m.servers["keep"], m.servers["demo"]
        assert keep.status == demo.status == "connected"
        demo_config(cfg, {"keep": {"command": sys.executable, "args": [str(DEMO)]},
                          "new": {"command": sys.executable, "args": [str(DEMO)]}})
        m.reload()
        assert m.servers["keep"] is keep and m.servers["demo"] is demo and keep.task and not keep.task.done()
        assert m.servers["new"].status == "connected"
        env["DEMO_TOKEN"] = "换了"                                         # 它用的 Token 换了：重开
        m.reload()
        assert m.servers["demo"] is not demo and m.servers["keep"] is keep
        demo_config(cfg)                                                  # 拿掉 keep、new
        m.reload()
        assert set(m.servers) == {"demo"} and keep.task.done()
        demo = m.servers["demo"]
        m.reload(restart=("demo",))
        assert m.servers["demo"] is not demo and m.servers["demo"].status == "connected"
        demo = m.servers["demo"]
        m.reload(force=True)
        assert m.servers["demo"] is not demo
        (tmp_path / "mcp.json").write_text("{坏的", encoding="utf-8")       # 写坏了：连着的照旧能用
        m.reload()
        assert "JSON" in m.status()["config_error"] and m.servers["demo"].status == "connected"
    finally:
        m.close()


def test_changing_services_while_she_answers_is_not_refused(dirs):
    """以前她在回答时，“保存并连接”“加上”“同意并接入”都报“远黛正在回答，等她说完再……”。现在照常保存、应用。"""
    tmp = dirs["tmp"]
    work = tmp / "work"
    work.mkdir()
    cfg = tmp / "config.yaml"
    cfg.write_text(f"working_dir: {work}\ndata_dir: {dirs['data']}\n", encoding="utf-8")
    st = AppState(config_path=cfg, env_path=tmp / ".env", local_path=dirs["data"] / "settings.local.yaml",
                  environ={}, builtin_skills=dirs["builtin"])
    c = TestClient(create_app(st, transport=httpx.MockTransport(lambda r: httpx.Response(500))),
                   base_url="http://127.0.0.1:8765")
    try:
        st.busy = True
        text = json.dumps({"mcpServers": {"demo": {"command": sys.executable, "args": [str(DEMO)]}}})
        r = c.post("/api/mcp/config", json={"text": text})
        assert r.status_code == 200 and r.json()["mcp"]["servers"][0]["status"] == "connected"
        demo = st.extensions.mcp.servers["demo"]
        assert c.post("/api/mcp/reload").status_code == 200
        assert st.extensions.mcp.servers["demo"] is demo                  # 她在回答：连着的不重开
        st.busy = False
        assert c.post("/api/mcp/reload").status_code == 200
        assert st.extensions.mcp.servers["demo"] is not demo              # 她没在回答：全部重开
    finally:
        st.extensions.close()


def test_mcp_server_that_exits_says_what_it_printed(tmp_path):
    """程序一启动就退出（比如 windows-mcp 少了 serve 子命令只打印用法）：错误里要带上它最后说的话，不能只有 Connection closed。"""
    script = tmp_path / "quits.py"
    script.write_text("import sys\nprint('Usage: windows-mcp [OPTIONS] COMMAND [ARGS]...', file=sys.stderr)\n"
                      "print(\"Error: Missing command.\", file=sys.stderr)\nsys.exit(2)\n", encoding="utf-8")
    cfg = tmp_path / "mcp.json"
    cfg.write_text(json.dumps({"mcpServers": {"quits": {"command": sys.executable, "args": [str(script)]}}}), encoding="utf-8")
    m = McpManager(cfg, tmp_path / "logs", environ={})
    try:
        m.reload()
        st = m.status()["servers"][0]
        assert st["status"] == "error"
        assert "它最后输出" in st["error"] and "Missing command" in st["error"]
        m.reload()                                   # 再连一次：只带这一次的输出，不重复上一次的
        assert m.status()["servers"][0]["error"].count("Missing command") == 1
    finally:
        m.close()


def test_mcp_servers_write_their_files_in_the_data_folder(tmp_path, monkeypatch):
    """#118：她用“自己用浏览器”逛闲鱼，Playwright 把日志、页面快照、截图写进了启动远黛的文件夹（代码仓库）。
    本机服务现在在 数据目录/mcp-files/<服务名>/ 里启动；自己写了 cwd、或参数用了当前文件夹下的相对路径的照旧。"""
    from yuandai.mcp_client import work_dir
    script = tmp_path / "where.py"
    script.write_text("import os, sys\nprint('CWD=' + os.getcwd(), file=sys.stderr)\nsys.exit(2)\n", encoding="utf-8")
    cfg = tmp_path / "data" / "mcp.json"
    cfg.parent.mkdir(parents=True)
    cfg.write_text(json.dumps({"mcpServers": {"browser": {"command": sys.executable, "args": [str(script)]}}}), encoding="utf-8")
    m = McpManager(cfg, tmp_path / "data" / "logs", environ={})
    try:
        m.reload()
        err = m.status()["servers"][0]["error"]
        assert "CWD=" + str(tmp_path / "data" / "mcp-files" / "browser") in err, err
    finally:
        m.close()
    files = tmp_path / "files"
    pw = {"command": "npx", "args": ["-y", "@playwright/mcp@latest", "--browser", "msedge"]}
    assert work_dir(pw, "browser", files) == files / "browser" and (files / "browser").is_dir()
    assert work_dir({**pw, "cwd": "D:/x"}, "browser", files) == Path("D:/x")
    monkeypatch.chdir(tmp_path)
    assert work_dir({"command": "python", "args": ["where.py"]}, "mine", files) is None     # 他自己的脚本用相对路径：照旧


def test_old_browser_records_are_moved_and_she_knows_where_to_read_them(tmp_path, monkeypatch):
    """2026-12-01：他要她还能看之前逛闲鱼时浏览器存下的东西，而且别乱放。老版本留在启动文件夹里的 .playwright-mcp/
    搬进 data/mcp-files/browser/；提示里告诉她去那里读；read_file 能读（在工作目录外也行）。"""
    from yuandai.mcp_client import files_note, move_leftovers
    repo = tmp_path / "repo"
    old = repo / ".playwright-mcp"
    (old / "sub").mkdir(parents=True)
    (old / "page-2026-11-30T10-00-00.yml").write_text("- heading \"电动车\"\n- text: ￥1200", encoding="utf-8")
    (old / "sub" / "console.log").write_text("ok", encoding="utf-8")
    files = repo / "data" / "mcp-files"
    assert move_leftovers(tmp_path / "elsewhere", files) == 0
    assert move_leftovers(repo, tmp_path / "other-data" / "mcp-files") == 0 and old.is_dir()   # data 不在这个文件夹下：不碰
    assert move_leftovers(repo, files) == 2 and not old.exists()
    snap = files / "browser" / ".playwright-mcp" / "page-2026-11-30T10-00-00.yml"
    assert snap.read_text(encoding="utf-8").startswith("- heading") and (snap.parent / "sub" / "console.log").exists()
    assert move_leftovers(repo, files) == 0                                     # 搬过了：不再动
    note = files_note(files, repo)
    assert "data/mcp-files/browser/" in note and "read_file" in note
    assert files_note(tmp_path / "nothing", repo) == ""
    (files / "empty").mkdir()
    assert "empty" not in files_note(files, repo)                               # 空的不提
    # 从启动文件夹启动时自动搬；有外部工具时提示里带着这句
    (old).mkdir()
    (old / "a.png").write_bytes(b"x")
    monkeypatch.chdir(repo)
    ext = Extensions(repo / "data", work_root=repo)
    ext.mcp.reload = lambda wait=False, **kw: None
    ext.start()
    assert (files / "browser" / ".playwright-mcp" / "a.png").exists() and not old.exists()
    assert "data/mcp-files/browser/" not in ext.prompt()                        # 没有外部工具：不说
    ext.mcp.servers["browser"] = object()
    assert "data/mcp-files/browser/" in ext.prompt()
    # 她能读到（数据目录不在工作目录里时也行）
    (tmp_path / "work").mkdir()
    reg = ToolRegistry(Settings(working_dir=tmp_path / "work", data_dir=repo / "data"))
    out = reg._read_file(str(snap))
    assert "电动车" in out, out


def test_mcp_bad_config_does_not_break(tmp_path):
    (tmp_path / "mcp.json").write_text("{坏的", encoding="utf-8")
    m = McpManager(tmp_path / "mcp.json", tmp_path / "logs", environ={})
    try:
        m.reload()
        assert "JSON" in m.status()["config_error"] and m.tools() == []
    finally:
        m.close()


def test_agent_uses_skill_and_mcp_tool(dirs):
    data = dirs["data"]
    demo_config(data / "mcp.json")
    ext = Extensions(data, env_path=dirs["tmp"] / ".env", builtin_skills=dirs["builtin"], environ={})
    try:
        ext.start(wait=True)
        settings = Settings(working_dir=dirs["tmp"], data_dir=data, max_steps=6)
        llm = MockLLM([
            {"role": "assistant", "content": "", "tool_calls": [
                {"id": "c1", "name": "load_skill", "arguments": {"name": "weekly-report"}}]},
            {"role": "assistant", "content": "", "tool_calls": [
                {"id": "c2", "name": "demo__add", "arguments": {"a": 3, "b": 4}}]},
            {"role": "assistant", "content": "算好了：7", "tool_calls": []},
            {"role": "assistant", "content": '{"verdict": "pass", "reason": "ok", "problems": []}'},
        ])
        agent = Agent(settings, llm, memory=FileMemoryService(settings.memory_file), extensions=ext)
        agent.progress = lambda _l: None
        result = agent.chat("帮我写周报，顺便算 3+4")
        assert result.ok and result.answer == "算好了：7"
        system = llm.calls[0][0]["content"]
        assert "## 可用技能" in system and "weekly-report" in system
        tool_msgs = [m["content"] for m in llm.calls[2] if m["role"] == "tool"]
        assert result.verification["verdict"] == "pass"
        assert "第一步" in tool_msgs[0] and tool_msgs[1] == "结果是 7"
    finally:
        ext.close()


# ---------------------------------------------------------------- 网页接口

def test_extension_endpoints(dirs):
    tmp = dirs["tmp"]
    work = tmp / "work"
    work.mkdir()
    cfg = tmp / "config.yaml"
    cfg.write_text(f"working_dir: {work}\ndata_dir: {dirs['data']}\n", encoding="utf-8")
    st = AppState(config_path=cfg, env_path=tmp / ".env", local_path=dirs["data"] / "settings.local.yaml",
                  environ={"DEMO_TOKEN": "t"}, builtin_skills=dirs["builtin"])
    c = TestClient(create_app(st, transport=httpx.MockTransport(lambda r: httpx.Response(500))),
                   base_url="http://127.0.0.1:8765")
    try:
        info = c.get("/api/extensions").json()
        assert {s["name"] for s in info["skills"]} == {"weekly-report", "trip"}
        assert info["mcp"]["servers"] == []

        info = c.post("/api/skills/trip", json={"enabled": False}).json()
        assert [s["status"] for s in info["skills"] if s["name"] == "trip"] == ["disabled"]
        assert c.post("/api/skills/nope", json={"enabled": True}).status_code == 404

        r = c.post("/api/mcp/config", json={"text": '{"mcpServers": {"a": {}}}'})
        assert r.status_code == 400 and "command" in r.json()["detail"]
        assert c.get("/api/mcp/config").json()["text"] == ""                     # 不合法的不保存

        text = json.dumps({"mcpServers": {"demo": {"command": sys.executable, "args": [str(DEMO)]}}})
        info = c.post("/api/mcp/config", json={"text": text}).json()
        assert info["mcp"]["servers"][0]["status"] == "connected"
        assert json.loads(c.get("/api/mcp/config").json()["text"]) == json.loads(text)
        assert "demo__add" in [s["function"]["name"] for s in st.agent.tools.schemas()]

        # 改模型设置后，外部服务的连接保留
        st.reload()
        assert "demo__add" in [s["function"]["name"] for s in st.agent.tools.schemas()]
    finally:
        st.extensions.close()


# ---------------------------------------------------------------- 工具返回的图片（UE 视口截图）


def _png(w=48, h=48) -> bytes:
    import os
    import struct
    import zlib
    raw = b"".join(b"\x00" + os.urandom(w * 3) for _ in range(h))     # 噪点：压不小，base64 够长

    def chunk(t, d):
        return struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d) & 0xFFFFFFFF)
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b""))


def test_mcp_images_are_saved_not_dumped_as_base64(tmp_path):
    """用户反馈：远黛让 UE 截视口图，返回几 MB 的 base64 文字，被截断，谁也看不到。
    现在：不管是图片块、资源，还是夹在文字（JSON）里的 base64，都存成文件，文字里只留一句说明。"""
    import base64
    from types import SimpleNamespace as NS

    from yuandai import mcp_client as mc
    png = _png()
    b64 = base64.b64encode(png).decode()
    media = tmp_path / "media"
    text_json = '{"success": true, "image_base64": "' + b64.replace("/", "\\/") + '", "width": 48}'
    result = NS(content=[NS(type="text", text=text_json),
                         NS(type="image", data=b64, mime_type="image/png"),
                         NS(type="resource", resource=NS(blob=b64, mime_type="image/png", uri="ue://shot", text=None)),
                         NS(type="text", text="data:image/png;base64," + b64)],
                structured_content=None, is_error=False)
    out = mc.tool_text(result, media)
    names = re.findall(r"\[图片 (mcp-[^\]]+)\]", out)
    assert len(names) == 4 and b64[:50] not in out and len(out) < 2000
    assert '"success": true' in out and '"width": 48' in out          # 其余文字原样保留
    for n in names:
        assert mc.MEDIA_NAME.match(n) and (media / n).read_bytes() == png
    assert "用 look_at_image 看" in out and "不要描述你没看到的东西" in out

    # 普通的长文字（不是图片）不动；不是图片的 base64 不动
    plain = "abc " * 500
    assert mc.tool_text(NS(content=[NS(type="text", text=plain)], structured_content=None, is_error=False), media) == plain


def test_media_route_serves_only_saved_images(dirs):
    from yuandai import mcp_client as mc
    tmp = dirs["tmp"]
    (tmp / "work").mkdir()
    cfg = tmp / "config.yaml"
    cfg.write_text(f"working_dir: {tmp / 'work'}\ndata_dir: {dirs['data']}\n", encoding="utf-8")
    st = AppState(config_path=cfg, env_path=tmp / ".env", local_path=dirs["data"] / "settings.local.yaml",
                  environ={}, builtin_skills=dirs["builtin"])
    with TestClient(create_app(st, transport=httpx.MockTransport(lambda r: httpx.Response(500))),
                    base_url="http://127.0.0.1:8765") as c:
        name = mc.save_media(_png(), st.settings.data_dir / "media")
        assert name and mc.MEDIA_NAME.match(name)
        r = c.get(f"/api/media/{name}")
        assert r.status_code == 200 and r.headers["content-type"] == "image/png" and r.content.startswith(b"\x89PNG")
        (dirs["data"] / "settings.local.yaml").write_text("secret: 1", encoding="utf-8")
        assert c.get("/api/media/..%2Fsettings.local.yaml").status_code == 404
        assert c.get("/api/media/mcp-20260101-000000-abcdef.png").status_code == 404


def _free_port() -> int:
    import socket
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def _wait(cond, seconds: float) -> bool:
    import time
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if cond():
            return True
        time.sleep(0.1)
    return False


def test_mcp_remote_not_running_explains_and_reconnects_by_itself(tmp_path, monkeypatch):
    """像 Unreal MCP：UE 没开时连不上——说清楚原因；之后那边起来了，远黛自己连上，不用点“重新连接”。"""
    import yuandai.mcp_client as mc
    monkeypatch.setattr(mc, "WATCH_EVERY", 0.2)
    monkeypatch.setattr(mc, "retry_after", lambda fails, remote: 0.3)
    port = _free_port()
    script = tmp_path / "later_server.py"                 # 一开始还“没打开”
    cfg = demo_config(tmp_path / "mcp.json", {
        "unreal": {"url": f"http://127.0.0.1:{port}/mcp"},
        "later": {"command": sys.executable, "args": [str(script)]},
    })
    m = McpManager(cfg, tmp_path / "logs", environ={"DEMO_TOKEN": "t"})
    try:
        m.reload()
        st = {s["name"]: s for s in m.status()["servers"]}
        assert st["unreal"]["status"] == "error"
        err = st["unreal"]["error"]
        assert "那边没有在运行" in err and "Unreal MCP" in err and "远黛会自己连上" in err, err
        assert st["later"]["status"] == "error" and st["demo"]["status"] == "connected"
        script.write_text(DEMO.read_text(encoding="utf-8"), encoding="utf-8")     # 现在“打开”了
        assert _wait(lambda: {s["name"]: s["status"] for s in m.status()["servers"]}["later"] == "connected", 30), \
            m.status()
        assert "later__add" in [t.name for t in m.tools()]
        assert m.servers["later"].fails == 0 and m.servers["later"].next_try == 0
        assert {s["name"]: s for s in m.status()["servers"]}["unreal"]["status"] == "error"   # 还是连不上的照样等着
        assert m.servers["unreal"].fails >= 1
    finally:
        m.close()


def test_mcp_retry_backoff():
    from yuandai.mcp_client import retry_after
    assert [retry_after(n, True) for n in range(5)] == [10, 20, 40, 60, 60]
    assert retry_after(0, False) == 30 and retry_after(10, False) == 600


def test_mcp_save_does_not_overwrite_changes_made_elsewhere(dirs):
    tmp = dirs["tmp"]
    (tmp / "work").mkdir()
    cfg = tmp / "config.yaml"
    cfg.write_text(f"working_dir: {tmp / 'work'}\ndata_dir: {dirs['data']}\n", encoding="utf-8")
    st = AppState(config_path=cfg, env_path=tmp / ".env", local_path=dirs["data"] / "settings.local.yaml",
                  environ={}, builtin_skills=dirs["builtin"])
    c = TestClient(create_app(st, transport=httpx.MockTransport(lambda r: httpx.Response(500))),
                   base_url="http://127.0.0.1:8765")
    cfgp = st.extensions.mcp.config_path
    cfgp.parent.mkdir(parents=True, exist_ok=True)
    cfgp.write_text('{"mcpServers": {"a": {"command": "x", "disabled": true}}}', encoding="utf-8")
    base = c.get("/api/mcp/config").json()["text"]
    newer = '{"mcpServers": {"a": {"command": "x", "disabled": true}, "b": {"command": "y", "disabled": true}}}'
    cfgp.write_text(newer, encoding="utf-8")              # 比如“给她加本事”刚加了一项
    r = c.post("/api/mcp/config", json={"text": '{"mcpServers": {"c": {"command": "z", "disabled": true}}}', "base": base})
    assert r.status_code == 409 and "别处改过" in r.json()["detail"]
    assert cfgp.read_text(encoding="utf-8") == newer
    r = c.post("/api/mcp/config", json={"text": '{"mcpServers": {"c": {"command": "z", "disabled": true}}}', "base": newer})
    assert r.status_code == 200 and [s["name"] for s in r.json()["mcp"]["servers"]] == ["c"]


def test_mcp_remote_platform_errors_are_said_plainly():
    """GitHub 这种外网的远程服务：Token 不对、权限不够、网络不通，各说各的（不说“那个程序没打开”）。"""
    import httpx
    from yuandai.mcp_client import McpManager as M, _describe
    url = "https://api.githubcopilot.com/mcp/"
    req = httpx.Request("POST", url)
    e401 = httpx.HTTPStatusError("Client error '401 Unauthorized'", request=req, response=httpx.Response(401))
    assert "不认这个 Token" in _describe(e401, url, "github") and "api.githubcopilot.com" in _describe(e401, url)
    e403 = httpx.HTTPStatusError("Client error '403 Forbidden'", request=req, response=httpx.Response(403))
    assert "权限不够" in _describe(e403, url)
    msg = _describe(httpx.ConnectError("All connection attempts failed"), url, "github")
    assert "网络不通" in msg and "代理" in msg and "没有在运行" not in msg
    assert "那边没有在运行" in _describe(httpx.ConnectError("x"), "http://127.0.0.1:8000/mcp", "unreal")   # 本机的照旧
    # 外网的走代理；头里的 Token 原样带上
    t = M._http_transport({"url": url, "headers": {"Authorization": "Bearer t"}}, "http://127.0.0.1:7890")
    assert t is not None


def test_mcp_remote_with_token_from_env_file(tmp_path):
    """平台账号那样的远程服务：Token 写在 .env，mcp.json 里写 ${变量}；对了能连上，错了说清楚是 Token 的事。"""
    import subprocess
    import time
    port = _free_port()
    proc = subprocess.Popen([sys.executable, str(Path(__file__).parent / "fixtures" / "mcp_token_server.py"),
                             str(port), "ghp_right"])
    try:
        import socket
        for _ in range(100):
            with socket.socket() as s:
                if s.connect_ex(("127.0.0.1", port)) == 0:
                    break
            time.sleep(0.1)
        cfg = tmp_path / "mcp.json"
        cfg.write_text(json.dumps({"mcpServers": {"github": {
            "url": f"http://127.0.0.1:{port}/mcp",
            "headers": {"Authorization": "Bearer ${GITHUB_PERSONAL_ACCESS_TOKEN}"}}}}), encoding="utf-8")
        env = tmp_path / ".env"
        env.write_text("GITHUB_PERSONAL_ACCESS_TOKEN=ghp_wrong\n", encoding="utf-8")
        m = McpManager(cfg, tmp_path / "logs", env_path=env, environ={})
        try:
            m.reload(wait=True)
            s = m.status()["servers"][0]
            assert s["status"] == "error" and "401" in s["error"], s
            env.write_text("GITHUB_PERSONAL_ACCESS_TOKEN=ghp_right\n", encoding="utf-8")
            m.reload(wait=True)
            assert m.status()["servers"][0]["status"] == "connected", m.status()
            assert "结果" not in m.call("github", "get_me", {}) and "alaxee" in m.call("github", "get_me", {})
        finally:
            m.close()
    finally:
        proc.terminate()
        proc.wait(10)


def test_mcp_remote_web_login_oauth(tmp_path, monkeypatch):
    """要网页登录的远程服务：先给出登录链接（状态“要登录”）→ 他在浏览器里同意 → 平台跳回 → 连上；凭证存下来，下次不用再登录。"""
    import subprocess
    import time
    from urllib.parse import parse_qs, urlsplit

    import httpx
    import yuandai.mcp_client as mc
    monkeypatch.setattr(mc, "OAUTH_PORT", 18765)
    port = _free_port()
    proc = subprocess.Popen([sys.executable, str(Path(__file__).parent / "fixtures" / "mcp_oauth_server.py"), str(port)])
    try:
        import socket
        for _ in range(100):
            with socket.socket() as s:
                if s.connect_ex(("127.0.0.1", port)) == 0:
                    break
            time.sleep(0.1)
        cfg = tmp_path / "mcp.json"
        cfg.write_text(json.dumps({"mcpServers": {"notion": {"url": f"http://127.0.0.1:{port}/mcp", "auth": "oauth"}}}),
                       encoding="utf-8")
        m = McpManager(cfg, tmp_path / "logs", environ={})
        try:
            m.reload(wait=True)
            s = m.status()["servers"][0]
            assert s["status"] == "login" and s["oauth"], s
            assert s["login_url"].startswith(f"http://127.0.0.1:{port}/authorize?")
            q = parse_qs(urlsplit(s["login_url"]).query)
            assert q["redirect_uri"] == ["http://127.0.0.1:18765/api/mcp/oauth/callback"] and q["code_challenge_method"] == ["S256"]
            assert m.oauth_callback("wrong-state", "x") == ""                  # 对不上的不理
            # “他在浏览器里点了允许”：授权页跳回 redirect_uri?code=…&state=…
            r = httpx.get(s["login_url"], follow_redirects=False)
            back = parse_qs(urlsplit(r.headers["location"]).query)
            assert m.oauth_callback(back["state"][0], back["code"][0]) == "notion"
            assert _wait(lambda: m.status()["servers"][0]["status"] == "connected", 20), m.status()
            assert "logged in as alaxee" in m.call("notion", "whoami", {})
            saved = json.loads(m.oauth_file("notion").read_text(encoding="utf-8"))
            assert saved["tokens"]["access_token"].startswith("at-") and saved["client"]["client_id"].startswith("client-")
            # 重新连接：用存着的凭证，不用再登录（假服务重启前凭证一直有效）
            m.reload(wait=True, force=True)
            assert m.status()["servers"][0]["status"] == "connected", m.status()
            # 12-02 Cloudflare：凭证一小时就过期，重启后不该要他重新登录——先用续期凭证换新的
            f = m.oauth_file("notion")
            old = json.loads(f.read_text(encoding="utf-8"))
            old["tokens"]["access_token"], old["saved"] = "at-expired", time.time() - 7200
            f.write_text(json.dumps(old), encoding="utf-8")
            m.reload(wait=True, force=True)
            assert _wait(lambda: m.status()["servers"][0]["status"] == "connected", 20), m.status()
            renewed = json.loads(f.read_text(encoding="utf-8"))
            assert renewed["tokens"]["access_token"] not in ("at-expired", old["tokens"]["access_token"]) and renewed["saved"] > old["saved"]
            assert "logged in as alaxee" in m.call("notion", "whoami", {})
            assert m.oauth_forget("notion") and not m.oauth_file("notion").exists()
            # 他取消了：说清楚，不卡在“要登录”（退出登录后重开这一个，和 /api/mcp/oauth/<名字>/logout 一样）
            m.reload(wait=True, restart=("notion",))
            s = m.status()["servers"][0]
            assert s["status"] == "login"
            assert m.oauth_callback(parse_qs(urlsplit(s["login_url"]).query)["state"][0], error="access_denied") == "notion"
            assert _wait(lambda: m.status()["servers"][0]["status"] == "error", 10), m.status()
            assert "没有登录成功" in m.status()["servers"][0]["error"]
        finally:
            m.close()
    finally:
        proc.terminate()
        proc.wait(10)


def test_local_servers_are_told_which_folders_they_may_use(tmp_path):
    """12-01：她在微店上架商品，图是 draw_image 画的（data/media），浏览器（Playwright MCP）默认只许碰它的启动文件夹，
    传不上去。现在告诉本机服务 roots：启动文件夹（排第一）、她的工作目录、data/media、data/files、data/ventures。"""
    data = tmp_path / "data"
    work = tmp_path / "work"
    work.mkdir()
    cfg = data / "mcp.json"
    cfg.parent.mkdir(parents=True)
    server = ROOT / "tests" / "fixtures" / "mcp_roots_server.py"
    cfg.write_text(json.dumps({"mcpServers": {"demo": {"command": sys.executable, "args": [str(server)]}}}), encoding="utf-8")
    m = McpManager(cfg, data / "logs", environ={}, work_root=work)
    try:
        m.reload()
        assert m.status()["servers"][0]["status"] == "connected", m.status()
        said = m.call("demo", "where-can-i", {}).split("\n")
        want = [data / "mcp-files" / "demo", work, data / "media", data / "files", data / "ventures"]
        assert said == [d.resolve().as_uri() for d in want], said
    finally:
        m.close()
    assert McpManager(cfg, data / "logs", environ={}).roots_for(None)[0] == (data / "media").resolve()   # 没有工作目录也行


def test_upload_tool_says_how_to_use_it(tmp_path):
    """Playwright 的 browser_file_upload 要先点上传按钮、出现选择文件框才能用；说明里写上，也写能传哪些文件夹。"""
    from types import SimpleNamespace
    from yuandai.mcp_client import ServerState
    data = tmp_path / "data"
    m = McpManager(data / "mcp.json", data / "logs", environ={}, work_root=tmp_path)
    tool = SimpleNamespace(name="browser_file_upload", title=None, description="Upload one or multiple files",
                           input_schema={"type": "object", "properties": {"paths": {"type": "array"}}}, annotations=None)
    m.servers["browser"] = ServerState("browser", {"command": "npx"}, status="connected", tools=[tool])
    desc = m.tools()[0].description
    assert "browser_click" in desc and "File chooser" in desc and str((data / "media").resolve()) in desc


def test_oauth_callback_cannot_overwrite_fast_connected_status(tmp_path):
    """登录完成的事件循环先跑完时，回调线程不能把 connected 改回 connecting。"""
    from yuandai.mcp_client import ServerState

    manager = McpManager(tmp_path / "mcp.json", tmp_path / "logs", environ={})
    state = ServerState(name="demo", spec={}, status="login", login_state="synthetic-state")

    class ImmediateLoop:
        def call_soon_threadsafe(self, callback):
            callback()

    class FastFuture:
        def done(self):
            return False

        def set_result(self, result):
            assert result.code == "synthetic-code"
            state.status = "connected"  # 模拟另一线程已完成连接

    state.login_wait = FastFuture()
    manager.servers = {state.name: state}
    manager._loop = ImmediateLoop()
    assert manager.oauth_callback("synthetic-state", "synthetic-code") == "demo"
    assert state.status == "connected"


def test_oauth_callback_does_not_reopen_completed_future(tmp_path):
    """过期的授权回调不能把已有结果重新改成连接中。"""
    from yuandai.mcp_client import ServerState

    manager = McpManager(tmp_path / "mcp.json", tmp_path / "logs", environ={})
    state = ServerState(name="demo", spec={}, status="connected", login_state="synthetic-state")

    class ImmediateLoop:
        def call_soon_threadsafe(self, callback):
            callback()

    class CompletedFuture:
        def done(self):
            return True

    state.login_wait = CompletedFuture()
    manager.servers = {state.name: state}
    manager._loop = ImmediateLoop()
    assert manager.oauth_callback("synthetic-state", "synthetic-code") == "demo"
    assert state.status == "connected"

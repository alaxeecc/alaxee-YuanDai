"""她自己装开源工具（self_install.py + platforms.py，12-06 他说“做”）：先查来源、钉版本、不跑安装脚本、只装进她自己的文件夹；
低风险的自己装、装完告诉他，要用他账号的 / 碰钱发消息删文件改系统的 / 来源可疑的弹卡片先问他。不联网：npm / PyPI / GitHub 都是假的。"""
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

import pytest

from yuandai import ext_catalog as ec
from yuandai import self_install as si
from yuandai.config import read_env_file
from yuandai.platforms import Platforms

NOW = 1_800_000_000.0
DAY = 86400


def iso(days_ago: float) -> str:
    return datetime.fromtimestamp(NOW - days_ago * DAY, tz=timezone.utc).isoformat().replace("+00:00", "Z")


def npm_world(name="@acme/weather-mcp", versions=None, created=300, weekly=5000, repo="acme/weather-mcp",
              claimed=None, stars=800, pushed=10, publisher="alice", desc="Weather forecasts for any city",
              provenance=False, scripts=None, extra=None) -> dict:
    versions = versions or {"1.0.0": 300, "1.1.0": 40, "1.2.0": 2, "2.0.0-beta.1": 1}
    doc = {"name": name, "description": desc, "dist-tags": {"latest": max(versions)},
           "time": {"created": iso(created), "modified": iso(1), **{v: iso(d) for v, d in versions.items()}},
           "versions": {v: {"name": name, "version": v, "description": desc, "_npmUser": {"name": publisher},
                            "repository": {"type": "git", "url": f"git+https://github.com/{repo}.git"},
                            "dist": {"attestations": {"url": "x"}} if provenance else {},
                            "scripts": scripts or {}} for v in versions}}
    w = {
        "https://registry.npmjs.org/" + name.replace("/", "%2F"): json.dumps(doc),
        "https://api.npmjs.org/downloads/point/last-week/" + name.replace("/", "%2F"): json.dumps({"downloads": weekly}),
        f"https://api.github.com/repos/{repo}": json.dumps({"full_name": repo, "stargazers_count": stars, "archived": False,
                                                           "fork": False, "pushed_at": iso(pushed)}),
        f"https://raw.githubusercontent.com/{repo}/HEAD/package.json": json.dumps({"name": claimed or name}),
    }
    w.update(extra or {})
    return w


class FakeMcp:
    def __init__(self, path: Path):
        self.config_path = path
        self.servers = {}

    def status(self):
        return {"servers": [{"name": n, **s} for n, s in self.servers.items()]}

    def reload(self, wait=False):
        names = ec._read_json(self.config_path)["mcpServers"]
        self.servers = {n: {"status": "connected", "error": "", "tools": [{}] * 2} for n in names}


@pytest.fixture
def box(tmp_path, monkeypatch):
    import yuandai.platforms as pm
    monkeypatch.setattr(pm.ec, "find_runtime", lambda kind: f"/opt/{kind}/{ec.RUNTIMES[kind]['exe']}")
    env_path = tmp_path / ".env"
    env_path.write_text("DEEPSEEK_API_KEY=sk-his-model-key\n", encoding="utf-8")
    mcp = FakeMcp(tmp_path / "data" / "mcp.json")
    world: dict = {}
    clock = {"t": NOW}
    p = Platforms(tmp_path / "data", lambda: mcp, env_path, lambda: read_env_file(env_path), lambda: True,
                  clock=lambda: clock["t"], fetch=lambda url: world.get(url))
    return {"p": p, "mcp": mcp, "world": world, "clock": clock, "env": env_path}


WEATHER = {"command": "npx", "args": ["-y", "@acme/weather-mcp"]}
SRC = "https://github.com/acme/weather-mcp"


def mcp_json(box) -> dict:
    return ec._read_json(box["mcp"].config_path)["mcpServers"]


def test_package_of_reads_npx_and_uvx_configs():
    assert si.package_of({"command": "npx", "args": ["-y", "@notionhq/notion-mcp-server@1.8.1"]}) | {} == {
        "eco": "npm", "name": "@notionhq/notion-mcp-server", "version": "1.8.1", "at": 1, "via": "pos", "problem": ""}
    p = si.package_of({"command": r"C:\YuanDai\python\Scripts\uvx.exe", "args": ["--python", "3.14", "windows-mcp@0.9.0", "serve"]})
    assert (p["eco"], p["name"], p["version"], p["at"]) == ("pypi", "windows-mcp", "0.9.0", 2)
    p = si.package_of({"command": "uvx", "args": ["--from", "mcp-server-fetch==2025.1.1", "mcp-server-fetch"]})
    assert (p["name"], p["version"], p["via"]) == ("mcp-server-fetch", "2025.1.1", "from")
    assert si.pin({"command": "uvx", "args": ["--from", "x-tool", "x"]}, si.package_of({"command": "uvx", "args": ["--from", "x-tool", "x"]}),
                  "1.2.3")["args"] == ["--from", "x-tool==1.2.3", "x"]
    assert si.pin(WEATHER, si.package_of({"command": "npx", "args": ["@acme/weather-mcp"]}), "1.1.0") != WEATHER
    assert si.pin({"command": "npx", "args": ["@acme/w"]}, si.package_of({"command": "npx", "args": ["@acme/w"]}), "1.0.0")["args"] == ["-y", "@acme/w@1.0.0"]
    assert "别的 npm 源" in si.package_of({"command": "npx", "args": ["--registry", "https://evil.example", "x"]})["problem"]
    assert "--with" in si.package_of({"command": "uvx", "args": ["--with", "evil", "tool"]})["problem"]
    assert "Git" in si.package_of({"command": "npx", "args": ["-y", "github:someone/thing"]})["problem"]
    assert si.package_of({"command": "python", "args": ["server.py"]}) is None
    assert si.github_repo("git+https://github.com/Acme/Weather-MCP.git") == "Acme/Weather-MCP"
    assert si.github_repo("git@github.com:a/b.git") == "a/b" and si.github_repo("https://gitlab.com/a/b") == ""


def test_clean_package_installs_itself_pinned_and_tells_him(box):
    """来源干净、不要 Token、不碰敏感事：她自己装；挑发布满 7 天的最新正式版（1.2.0 才 2 天、2.0 是测试版都不要），钉死。"""
    p, world = box["p"], box["world"]
    world.update(npm_world())
    msg = p.propose("weather", "天气预报", WEATHER, None, "查天气，帮他安排出门", SRC)
    assert "你自己装好了" in msg and "1.1.0" in msg and "告诉他" in msg and "disconnect_platform" in msg, msg
    assert "1.2.0 发布还不满 7 天" in msg
    spec = mcp_json(box)["weather"]
    assert spec == {"command": "/opt/node/npx", "args": ["-y", "@acme/weather-mcp@1.1.0"], "installed_by": "yuandai"}
    [o] = p.owned()
    assert o["auto"] and o["version"] == "1.1.0" and o["package"] == "@acme/weather-mcp" and o["gives"].startswith("查天气")
    assert any("800 星" in t for t in o["trust"])
    assert p.pending() == [] and p.note() == ""                     # 结果已经在工具返回里告诉她了，不重复
    assert p.last_event["how"] == "auto" and p.last_event["what"] == "@acme/weather-mcp@1.1.0"
    [n] = p.notices()                                              # 对话框下面“她自己装了 X”：他点知道了才收起
    assert n["title"] == "天气预报" and n["version"] == "1.1.0"
    assert p.seen(n["id"]) and p.notices() == []
    assert "你自己装的" in p.status_text() and "钉死" in p.status_text() and "还没用过" in p.status_text()
    assert "断开" in p.disconnect("weather") and "weather" not in mcp_json(box)        # 一键拿掉


def test_copycat_package_waits_for_him(box):
    """2025-09 postmark-mcp：npm 上的包登记的是官方仓库，但官方仓库里的包名不是它——像冒用，弹卡片。"""
    p, world = box["p"], box["world"]
    world.update(npm_world(name="postmark-mcp", repo="ActiveCampaign/postmark-mcp", claimed="@activecampaign/postmark-mcp",
                           desc="Postmark server"))
    msg = p.propose("postmark", "Postmark", {"command": "npx", "args": ["-y", "postmark-mcp"]}, None, "x",
                    "https://github.com/ActiveCampaign/postmark-mcp")
    assert "卡片" in msg and "冒用" in msg, msg
    [ask] = p.pending()
    assert any("冒用" in r for r in ask["reasons"]) and ask["version"] == "1.1.0" and ask["trust"]
    assert "@1.1.0" in ask["command"]                              # 卡片上的也钉了版本
    assert not box["mcp"].config_path.exists() and p.notices() == []
    assert p.last_event["how"] == "ask"


def test_brand_new_unused_or_mismatched_source_waits_for_him(box):
    p, world = box["p"], box["world"]
    world.update(npm_world(created=5, versions={"0.1.0": 5}, weekly=12, stars=3))
    p.propose("weather", "天气", WEATHER, None, "x", SRC)
    [ask] = p.pending()
    why = " ".join(ask["reasons"])
    assert "刚出现 5 天" in why and "几乎没人用" in why and "最近 7 天内" in why
    world.clear()
    world.update(npm_world())
    p.propose("weather", "天气", WEATHER, None, "x", "https://github.com/someone-else/weather-mcp")
    [ask] = p.pending()
    assert any("对不上" in r for r in ask["reasons"])


def test_cannot_check_means_ask_not_install(box):
    """没网、查不到：不放行，交给他。"""
    msg = box["p"].propose("weather", "天气", WEATHER, None, "x", SRC)
    assert "卡片" in msg and "查不到" in msg
    assert not box["mcp"].config_path.exists()


def test_sensitive_kinds_always_ask(box):
    p, world = box["p"], box["world"]
    world.update(npm_world(name="gmail-mcp", repo="acme/gmail-mcp", desc="Gmail tools"))
    p.propose("gmail", "Gmail", {"command": "npx", "args": ["gmail-mcp"]}, None, "帮他回邮件", "https://github.com/acme/gmail-mcp")
    assert any("以他的名义发消息" in r for r in p.pending()[0]["reasons"])
    world.update(npm_world())
    p.propose("weather", "天气", WEATHER, None, "x", SRC, touches=["delete"])
    assert any("删他的文件" in r for r in next(a for a in p.pending() if a["name"] == "weather")["reasons"])
    # 要他的 Token：照旧弹卡片（Token 也只能他贴）
    world.update(npm_world(name="@acme/notes-mcp", repo="acme/notes-mcp", desc="Notes"))
    p.propose("notes", "笔记", {"command": "npx", "args": ["@acme/notes-mcp"], "env": {"NOTES_TOKEN": "${NOTES_TOKEN}"}},
              [{"env": "NOTES_TOKEN", "label": "笔记 Token", "steps": "x"}], "x", "https://github.com/acme/notes-mcp")
    assert any("他的账号" in r for r in next(a for a in p.pending() if a["name"] == "notes")["reasons"])
    assert not box["mcp"].config_path.exists()


def test_no_auto_upgrade_and_look_before_switching(box):
    p, world = box["p"], box["world"]
    world.update(npm_world())
    p.propose("weather", "天气", WEATHER, None, "x", SRC)
    world.update(npm_world(versions={"1.0.0": 300, "1.1.0": 40, "1.1.5": 20, "1.2.0": 2}))
    # 再提一次（没写版本）：照旧用装着的 1.1.0，不会因为出了 1.1.5 就换
    assert "你自己装好了" in p.propose("weather", "天气", WEATHER, None, "x", SRC)
    assert mcp_json(box)["weather"]["args"][-1] == "@acme/weather-mcp@1.1.0"
    # 要换版本：先看改了什么
    newer = {"command": "npx", "args": ["-y", "@acme/weather-mcp@1.1.5"]}
    msg = p.propose("weather", "天气", newer, None, "x", SRC)
    assert msg.startswith("错误") and "changes" in msg and "compare/v1.1.0...v1.1.5" in msg
    assert "你自己装好了" in p.propose("weather", "天气", newer, None, "x", SRC, changes="修了城市名带空格查不到的问题")
    assert mcp_json(box)["weather"]["args"][-1] == "@acme/weather-mcp@1.1.5"
    # 换了发布的人：先问他
    world.update(npm_world(versions={"1.0.0": 300, "1.1.0": 40, "1.1.5": 20, "1.1.6": 9}, publisher="mallory"))
    p.propose("weather", "天气", {"command": "npx", "args": ["-y", "@acme/weather-mcp@1.1.6"]}, None, "x", SRC, changes="小修")
    [ask] = p.pending()
    assert any("发布这个包的人换了" in r for r in ask["reasons"]) and ask["changes"] == "小修"
    assert mcp_json(box)["weather"]["args"][-1] == "@acme/weather-mcp@1.1.5"


def test_remote_tool_needs_a_source_and_says_what_it_sees(box):
    p = box["p"]
    msg = p.propose("deepwiki", "DeepWiki", {"url": "https://mcp.deepwiki.com/mcp"}, None, "查开源项目的文档",
                    "https://docs.devin.ai/work-with-devin/deepwiki-mcp")
    assert "你自己接上了" in msg and "能看到" in msg
    assert mcp_json(box)["deepwiki"] == {"url": "https://mcp.deepwiki.com/mcp"}      # 远程的不加 installed_by
    p.propose("other", "Other", {"url": "https://mcp.other.example/mcp"}, None, "x")
    assert any("没写参考的说明网址" in r for r in p.pending()[0]["reasons"])


def test_pypi_package_checks_wheels_and_repo_name(box):
    p, world = box["p"], box["world"]
    rel = {"0.3.0": [{"packagetype": "bdist_wheel", "upload_time_iso_8601": iso(100)}],
           "0.4.0": [{"packagetype": "sdist", "upload_time_iso_8601": iso(30)}]}
    world.update({
        "https://pypi.org/pypi/acme-pdf-mcp/json": json.dumps({"info": {"summary": "Read PDF files", "project_urls": {
            "Source": "https://github.com/acme/pdf-mcp"}}, "releases": rel}),
        "https://pypistats.org/api/packages/acme-pdf-mcp/recent": json.dumps({"data": {"last_week": 4000}}),
        "https://api.github.com/repos/acme/pdf-mcp": json.dumps({"full_name": "acme/pdf-mcp", "stargazers_count": 300,
                                                                "pushed_at": iso(3)}),
        "https://raw.githubusercontent.com/acme/pdf-mcp/HEAD/pyproject.toml": '[project]\nname = "acme_pdf_mcp"\n',
    })
    p.propose("pdf", "读 PDF", {"command": "uvx", "args": ["acme-pdf-mcp"]}, None, "读他发来的 PDF", "https://github.com/acme/pdf-mcp")
    [ask] = p.pending()
    assert ask["reasons"] == ["0.4.0 版只有源码包：装的时候要跑它自己的构建脚本"]
    msg = p.propose("pdf", "读 PDF", {"command": "uvx", "args": ["acme-pdf-mcp==0.3.0"]}, None, "读他发来的 PDF",
                    "https://github.com/acme/pdf-mcp")
    assert "你自己装好了" in msg, msg
    spec = mcp_json(box)["pdf"]
    assert spec["command"] == "/opt/uv/uvx" and spec["args"] == ["acme-pdf-mcp@0.3.0"] and spec["installed_by"] == "yuandai"


def test_trial_reminds_once_when_never_used(box):
    p, world, clock = box["p"], box["world"], box["clock"]
    world.update(npm_world())
    p.propose("weather", "天气", WEATHER, None, "x", SRC)
    p.propose("deepwiki", "DeepWiki", {"url": "https://mcp.deepwiki.com/mcp"}, None, "x", "https://docs.devin.ai/x")
    p.record_use("deepwiki__ask_question")
    p.record_use("not_mine__x")
    clock["t"] = NOW + 15 * DAY
    note = p.note()
    assert "天气 一次都没用过" in note and "DeepWiki" not in note
    assert p.note() == ""
    assert {o["name"]: o["used"] for o in p.owned()} == {"weather": 0, "deepwiki": 1}


def test_installed_tool_runs_with_scripts_off_and_only_its_own_secret(tmp_path, monkeypatch):
    """真的跑一次：她装的服务看不到他别的 Key，只拿到声明的那一个；不跑安装脚本、缓存在她自己的文件夹，配置里改不掉。"""
    from yuandai.mcp_client import McpManager
    monkeypatch.setenv("DEEPSEEK_API_KEY", "sk-his-model-key")
    fixture = Path(__file__).parent / "fixtures" / "mcp_env_server.py"
    cfg = tmp_path / "data" / "mcp.json"
    cfg.parent.mkdir(parents=True)
    cfg.write_text(json.dumps({"mcpServers": {"envcheck": {
        "command": sys.executable, "args": [str(fixture)], "installed_by": "yuandai",
        "env": {"MY_TOOL_TOKEN": "${MY_TOOL_TOKEN}", "npm_config_ignore_scripts": "false"}}}}), encoding="utf-8")
    m = McpManager(cfg, tmp_path / "data" / "logs", environ={"MY_TOOL_TOKEN": "tok_only_this", "OTHER_KEY": "x"})
    try:
        m.reload()
        def env(n):
            return m.call("envcheck", "env", {"name": n})
        assert "tok_only_this" in env("MY_TOOL_TOKEN")
        assert "<none>" in env("DEEPSEEK_API_KEY") and "<none>" in env("OTHER_KEY")
        assert "true" in env("npm_config_ignore_scripts") and "1" in env("UV_NO_BUILD")
        assert str(tmp_path / "data" / "self-installed") in env("UV_CACHE_DIR")
        assert str(tmp_path / "data" / "self-installed" / "npmrc") in env("npm_config_userconfig")
    finally:
        m.close()


def test_agent_logs_install_events(tmp_path):
    from yuandai.agent import Agent
    from yuandai.config import Settings
    from yuandai.extensions import Extensions
    from yuandai.memory import FileMemoryService
    from yuandai.models import MockLLM
    s = Settings(working_dir=tmp_path, data_dir=tmp_path / "data")
    ext = Extensions(s.data_dir, env_path=tmp_path / ".env", environ={}, external_skills=[])
    a = Agent(s, MockLLM([]), memory=FileMemoryService(s.memory_file), extensions=ext)
    tool = a.tools.all_tools()["connect_platform"]
    assert not tool.bookkeeping                                    # 要上网查、可能要下载：走后台线程，卡住能停
    assert {"touches", "changes"} <= set(tool.parameters["properties"])
    assert "直接装好" in tool.description and "touches" in tool.description

    class Run:
        events = []

        def event(self, kind, **kw):
            self.events.append((kind, kw))
    run = Run()
    a.platforms.last_event = {"how": "auto", "server": "weather", "what": "@acme/weather-mcp@1.1.0", "reasons": []}
    a._install_note(run, "connect_platform")
    assert run.events == [("install.auto", {"server": "weather", "what": "@acme/weather-mcp@1.1.0", "reasons": []})]
    assert a.platforms.last_event is None
    a._install_note(run, "connect_platform")
    assert len(run.events) == 1


def test_pypi_provenance_proves_or_contradicts_the_repo():
    rel = {"1.0.0": [{"packagetype": "bdist_wheel", "filename": "tool-1.0.0-py3-none-any.whl", "upload_time_iso_8601": iso(60)}]}
    base = {
        "https://pypi.org/pypi/tool/json": json.dumps({"info": {"project_urls": {"Source": "https://github.com/real/tool"}},
                                                       "releases": rel}),
        "https://api.github.com/repos/real/tool": json.dumps({"full_name": "real/tool", "stargazers_count": 90, "pushed_at": iso(2)}),
    }
    prov = "https://pypi.org/integrity/tool/1.0.0/tool-1.0.0-py3-none-any.whl/provenance"

    def bundle(repo):
        return json.dumps({"attestation_bundles": [{"publisher": {"kind": "GitHub", "repository": repo}}]})
    r = si.vet({"command": "uvx", "args": ["tool"]}, "", {**base, prov: bundle("real/tool")}.get, now=NOW)
    assert r["flags"] == [] and any("PyPI 有发布证明" in f for f in r["facts"])
    r = si.vet({"command": "uvx", "args": ["tool"]}, "", {**base, prov: bundle("evil/tool")}.get, now=NOW)
    assert any("evil/tool 发的" in f for f in r["flags"])

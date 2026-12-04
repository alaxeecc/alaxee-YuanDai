"""她操作网页的本事：页面要点、大快照收短、站点经验（page_digest.py、site_notes.py）。"""
from __future__ import annotations

import asyncio
import threading
import time
from types import SimpleNamespace

from yuandai import page_digest as pd
from yuandai.mcp_client import McpManager, ServerState
from yuandai.site_notes import SiteNotes, site_of

# 真实的 @playwright/mcp 0.0.86 存下的快照长这样（缩进表示层级，/url 是链接地址）
SNAP = """- generic [active] [ref=e1]:
  - navigation [ref=e2]:
    - link "首页" [ref=e3] [cursor=pointer]:
      - /url: /
    - link "上传作品" [ref=e4] [cursor=pointer]:
      - /url: /upload
    - link "登录" [ref=e6] [cursor=pointer]:
      - /url: /login
  - heading "设计达人入驻" [level=1] [ref=e8]
  - heading "小字" [level=5] [ref=e9]
  - paragraph [ref=e10]: 您的账号未实名认证，请先完成实名后再上传。
  - generic [ref=e11]:
    - textbox "作品标题" [ref=e12]
    - combobox [ref=e13]:
      - option "PPT模板" [selected]
      - option "Excel模板"
    - checkbox "同意协议" [checked] [ref=e15]
    - button "提交审核" [ref=e16]
  - list [ref=e30]:
    - button "加入收藏" [ref=e31]
    - button "加入收藏" [ref=e32]
    - button "加入收藏" [ref=e33]
  - contentinfo [ref=e21]:
    - link "友情链接" [ref=e22] [cursor=pointer]:
      - /url: /friends
  - link "我的收益" [ref=e40] [cursor=pointer]:
    - /url: /income
  - dialog "登录提示" [ref=e17]:
    - paragraph [ref=e18]: 登录后才能上传作品
    - button "去登录" [ref=e19]
    - button "关闭" [ref=e20]
"""


def test_digest_puts_what_matters_first_with_refs():
    d = pd.digest(SNAP)
    lines = d.splitlines()
    assert lines[0].startswith("弹窗") and "登录后才能上传作品" in lines[1] and '"去登录" [ref=e19]' in lines[1]
    assert "设计达人入驻" in d and "小字" not in d                       # 只列 1–3 级标题
    assert 'textbox "作品标题" [ref=e12]' in d and "combobox [ref=e13]：PPT模板" in d   # 下拉框选的是哪个
    assert 'checkbox "同意协议" [checked] [ref=e15]' in d
    assert "您的账号未实名认证" in d                                      # 要留意的字
    assert '"加入收藏" [ref=e31]（同名 3 个，这是第一个）' in d           # 同名按钮只列一次
    assert '"首页" [ref=e3] → /' in d and '"上传作品" [ref=e4] → /upload' in d
    assert d.index("我的收益") < d.index("友情链接")                      # 页脚的链接排最后
    small = pd.digest(SNAP, budget=300)
    assert len(small) <= 360 and small.startswith("弹窗") and "没列出" in small
    assert pd.digest("") == "" and pd.digest("not a snapshot") == ""


def test_helper_attaches_digest_skips_unchanged_and_shrinks_big_snapshots(tmp_path):
    snap = tmp_path / ".playwright-mcp" / "page-1.yml"
    snap.parent.mkdir()
    snap.write_text(SNAP, encoding="utf-8")
    h = pd.PageHelper()
    nav = f"### Page\n- Page URL: https://www.58pic.com/c/\n- Page Title: 千图网\n### Snapshot\n- [Snapshot]({snap})"
    out = h.after("browser_navigate", nav, tmp_path)
    assert out.startswith(nav) and "### 页面要点" in out and '"提交审核" [ref=e16]' in out and "browser_find" in out
    again = h.after("browser_click", nav, tmp_path)
    assert "页面没变" in again and "提交审核" not in again              # 同一页没变：不重复给
    assert h.after("browser_click", "错误：点不到", tmp_path) == "错误：点不到"
    assert h.after("browser_click", nav.replace("page-1", "page-404"), tmp_path).endswith("page-404.yml)")  # 文件没了：原样

    small = "### Page\n- Page URL: https://a.com/\n### Snapshot\n```yaml\n" + SNAP + "```"
    assert h.after("browser_snapshot", small, tmp_path) == small        # 不长的整页快照照给
    big_yaml = SNAP + "".join(f'  - link "标签{i}" [ref=t{i}] [cursor=pointer]:\n    - /url: /tag/{i}\n' for i in range(400))
    big = "### Page\n- Page URL: https://a.com/\n### Snapshot\n```yaml\n" + big_yaml + "\n```\n### Events\n- x"
    out = h.after("browser_snapshot", big, tmp_path)
    assert len(out) < len(big) / 2 and "### 页面要点（整页快照" in out and "### Events" in out
    saved = [f for f in (tmp_path / ".playwright-mcp").glob("full-*.yml")]
    assert len(saved) == 1 and saved[0].read_text(encoding="utf-8") == big_yaml and str(saved[0]) in out


def test_site_notes_remember_pages_and_her_notes(tmp_path):
    t = [1000.0]
    s = SiteNotes(tmp_path / "sites.json", clock=lambda: t[0])
    assert site_of("https://www.58pic.com/x?a=1") == "58pic.com" and site_of("about:blank") == ""
    assert s.seen("https://www.58pic.com/", "千图网") == "58pic.com"
    assert s.brief("58pic.com", skip_url="https://www.58pic.com/") == ""     # 只去过这一页：没什么可说
    s.seen("https://www.58pic.com/upload?x=1", "上传作品")
    s.seen("https://www.58pic.com/upload", "上传作品")
    b = s.brief("58pic.com")
    assert b.index("https://www.58pic.com/upload  上传作品") < b.index("https://www.58pic.com/  千图网")   # 常去的在前
    assert "错误" in s.note("58pic.com", "登录密码是 abc12345") and "错误" in s.note("", "x")
    assert "错误" in s.note("58pic.com", "长" * 200)
    assert "记下了" in s.note("https://www.58pic.com/c", "上传入口在右上角“上传作品”，要先实名")
    assert "已经记着" in s.note("58pic.com", "上传入口在右上角“上传作品”，要先实名")
    assert "上传入口在右上角" in s.brief("58pic.com")
    assert "错误" in s.note("58pic.com", "新的", replace="没有这句")
    s.note("58pic.com", "上传入口在顶部导航", replace="右上角")
    assert "右上角" not in s.brief("58pic.com") and "顶部导航" in s.brief("58pic.com")
    assert "删掉" in s.note("58pic.com", "", replace="顶部导航")
    for i in range(12):
        s.note("58pic.com", f"经验{i}")
    b = s.brief("58pic.com")
    assert "经验11" in b and "经验3" not in b                            # 最多 8 条，挤掉旧的

    h = pd.PageHelper(s, clock=lambda: t[0])
    nav = "### Page\n- Page URL: https://www.58pic.com/income\n- Page Title: 我的收益"
    assert "站点经验：58pic.com" in h.after("browser_navigate", nav, tmp_path)
    assert "站点经验" not in h.after("browser_navigate", nav, tmp_path)   # 半小时内只给一次
    t[0] += pd.SITE_EVERY + 1
    assert "站点经验" in h.after("browser_navigate", nav, tmp_path)
    assert "站点经验" not in pd.PageHelper(s).after("browser_navigate", "### Page\n- Page URL: https://new.com/", tmp_path)


def test_mcp_manager_wires_browser_helpers(tmp_path):
    """接上真实的 McpManager：浏览器服务的结果附要点、工具说明写上“先读结构、截图最后”、多一个 site_note。别的服务不动。"""
    data = tmp_path / "data"
    m = McpManager(data / "mcp.json", data / "logs", environ={}, work_root=tmp_path)
    cwd = data / "mcp-files" / "browser"
    (cwd / ".playwright-mcp").mkdir(parents=True)
    (cwd / ".playwright-mcp" / "page-1.yml").write_text(SNAP, encoding="utf-8")

    class Client:
        async def call_tool(self, tool, args):
            text = ("### Page\n- Page URL: https://www.58pic.com/\n- Page Title: 千图网\n### Snapshot\n"
                    "- [Snapshot](.playwright-mcp/page-1.yml)")
            return SimpleNamespace(content=[SimpleNamespace(type="text", text=text)], is_error=False)

    def tool(name):
        return SimpleNamespace(name=name, title=None, description=f"{name} desc",
                               input_schema={"type": "object", "properties": {}}, annotations=None)
    m.servers["browser"] = ServerState("browser", {"command": "npx"}, status="connected", client=Client(),
                                       tools=[tool("browser_navigate"), tool("browser_snapshot"), tool("browser_take_screenshot")],
                                       cwd=cwd)
    m.servers["other"] = ServerState("other", {"command": "x"}, status="connected", client=Client(), tools=[tool("do_it")], cwd=cwd)
    loop = asyncio.new_event_loop()
    th = threading.Thread(target=loop.run_forever, daemon=True)
    th.start()
    m._loop = loop
    try:
        tools = {t.name: t for t in m.tools()}
        assert "look_at_image 又慢" in tools["browser__browser_take_screenshot"].description
        assert "页面要点" in tools["browser__browser_navigate"].description
        assert "页面要点" not in tools["other__do_it"].description and "other__site_note" not in tools
        note = tools["browser__site_note"]
        assert note.group == "browser" and note.bookkeeping
        assert "记下了" in note.fn(site="58pic.com", note="登录在右上角")
        out = m.call("browser", "browser_navigate", {"url": "https://www.58pic.com/"})
        assert "### 页面要点" in out and str(cwd / ".playwright-mcp" / "page-1.yml") in out
        assert "页面要点" not in m.call("other", "do_it", {})
        assert (data / "sites.json").is_file()
    finally:
        loop.call_soon_threadsafe(loop.stop)
        th.join(timeout=5)


def test_her_browser_shows_a_window_only_when_asked(tmp_path):
    """12-04：她自己的 Edge 平时 --headless；要他登录时同一个资料夹去掉 --headless 重开这一个服务，别的服务不动。"""
    import json
    import sys
    from pathlib import Path
    from yuandai import ext_catalog as ec
    from yuandai.mcp_client import headless, with_window
    spec = ec.get("browser")["spec"]
    assert headless(spec) and not headless(with_window(spec)) and "--headless" in spec["args"]   # 不改原来的
    assert with_window(spec)["args"][-2:] == ["--user-data-dir", "edge-profile"]
    demo = str(Path(__file__).parent / "fixtures" / "mcp_demo_server.py")
    data = tmp_path / "data"
    data.mkdir()
    hidden = {"command": sys.executable, "args": [demo, "--headless"]}
    (data / "mcp.json").write_text(json.dumps({"mcpServers": {"browser": hidden,
                                                               "other": {"command": sys.executable, "args": [demo]}}}), encoding="utf-8")
    m = McpManager(data / "mcp.json", data / "logs", environ={}, work_root=tmp_path)
    m.start()
    try:
        m.reload(wait=True)
        assert m.servers["browser"].status == "connected"
        other = m.servers["other"].task
        assert m.relaunch("browser", with_window(hidden))
        assert not headless(m.servers["browser"].spec) and m.servers["browser"].status == "connected"
        assert m.servers["other"].task is other                    # 别的服务没重开
        assert "3" in m.call("browser", "add", {"a": 1, "b": 2})
        assert m.relaunch("browser", hidden) and headless(m.servers["browser"].spec)
        assert m.relaunch("nope", hidden) is False
    finally:
        m.close()

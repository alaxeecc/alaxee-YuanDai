"""web_fetch 被网站拒绝（防爬）：说清不是网址错了，有浏览器就告诉她用浏览器打开（12-01 云端：知乎 / 有道众包 7 次 403，6 次放弃）。"""
import httpx

from yuandai.config import Settings
from yuandai.net import NET
from yuandai.tools import Tool, ToolRegistry


def blocked(monkeypatch, code=403):
    def get(url, **_):
        req = httpx.Request("GET", url)
        raise httpx.HTTPStatusError(f"Client error '{code}'", request=req, response=httpx.Response(code, request=req))
    monkeypatch.setattr(NET, "get", get)


def browser_tools(n):
    names = ["browser_navigate"] + [f"browser_x{i}" for i in range(n - 1)]
    return lambda: [Tool(name=f"browser__{x}", description="", parameters={"type": "object", "properties": {}},
                         fn=lambda **_: "", group="browser") for x in names]


def test_blocked_without_browser_says_its_the_site(tmp_path, monkeypatch):
    blocked(monkeypatch)
    reg = ToolRegistry(Settings(working_dir=tmp_path, data_dir=tmp_path))
    out = reg.call("web_fetch", {"url": "https://zhuanlan.zhihu.com/p/1"})
    assert out.startswith("错误：") and "不让程序直接读取" in out and "不是网址错了" in out
    assert "developer.mozilla.org" not in out and "浏览器" not in out


def test_blocked_with_browser_points_to_it_and_to_open_tools_when_needed(tmp_path, monkeypatch):
    blocked(monkeypatch, 403)
    reg = ToolRegistry(Settings(working_dir=tmp_path, data_dir=tmp_path))
    reg.add_provider(browser_tools(20))                      # 工具多：平时不发给模型，要先 open_tools
    out = reg.call("web_fetch", {"url": "https://www.zhihu.com/question/1"})
    assert "open_tools(name=browser)" in out and "browser__browser_navigate" in out
    reg.opened.add("browser")                                # 已经打开了：不用再说
    out = reg.call("web_fetch", {"url": "https://www.zhihu.com/question/1"})
    assert "open_tools" not in out and "browser__browser_navigate" in out
    small = ToolRegistry(Settings(working_dir=tmp_path, data_dir=tmp_path))
    small.add_provider(browser_tools(3))                     # 工具少的组一直在：也不用 open_tools
    out = small.call("web_fetch", {"url": "https://www.zhihu.com/question/1"})
    assert "open_tools" not in out and "browser__browser_navigate" in out


def test_other_errors_unchanged(tmp_path, monkeypatch):
    blocked(monkeypatch, 404)
    reg = ToolRegistry(Settings(working_dir=tmp_path, data_dir=tmp_path))
    out = reg.call("web_fetch", {"url": "https://example.com/gone"})
    assert out.startswith("错误：无法访问 https://example.com/gone：") and "不让程序" not in out


def test_browser_upload_copies_allowed_files_into_the_browser_folder(tmp_path):
    """12-01 云端：Playwright 只许启动文件夹，她传 data/media 的图被拒三次。程序先复制过去；密钥和别处的文件不碰。"""
    from yuandai.mcp_client import McpManager
    data = tmp_path / "data"
    work = tmp_path / "work"
    (data / "media").mkdir(parents=True)
    work.mkdir()
    m = McpManager(data / "mcp.json", data / "logs", work_root=work)
    home = data / "mcp-files" / "browser"
    home.mkdir(parents=True)
    img = data / "media" / "img-1.png"
    img.write_bytes(b"\x89PNG")
    (work / ".env").write_text("KEY=1", encoding="utf-8")
    already = home / "shot.png"
    already.write_bytes(b"x")
    elsewhere = tmp_path / "other.png"
    elsewhere.write_bytes(b"x")
    args = {"paths": [str(img), str(work / ".env"), str(already), str(elsewhere)]}
    out = m._uploadable(args, home)["paths"]
    assert out[0] == str((home / "uploads" / "img-1.png").resolve()) and (home / "uploads" / "img-1.png").read_bytes() == b"\x89PNG"
    assert out[1:] == [str(work / ".env"), str(already), str(elsewhere)]        # 密钥、本来就在里面的、别处的：原样
    assert not (home / "uploads" / ".env").exists()
    assert m._uploadable({"paths": None}, home) == {"paths": None}


def test_wrong_tool_name_suggests_the_closest(tmp_path):
    reg = ToolRegistry(Settings(working_dir=tmp_path, data_dir=tmp_path))
    names = ["browser_take_screenshot", "browser_snapshot", "browser_click"] + [f"browser_x{i}" for i in range(8)]
    reg.add_provider(lambda: [Tool(name=f"browser__{x}", description="", parameters={"type": "object", "properties": {}},
                                   fn=lambda **_: "", group="browser") for x in names])
    out = reg.call("browser__browser_screenshot", {})
    assert out.startswith("错误：未知工具 browser__browser_screenshot。你要的多半是 browser__browser_take_screenshot")
    assert "open_tools(name=browser)" in out
    assert "你要的多半是" not in reg.call("zzzz", {})

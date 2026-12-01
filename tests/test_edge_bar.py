"""他嫌 Edge 顶上“已开始调试此浏览器”的提示条烦：她自己改（edge_bar.py）。PowerShell 在这里跑不了，用假的代替。"""
import base64
import json

from yuandai import edge_bar as eb


def fake(result: dict, seen: list):
    def runner(text):
        seen.append(text)
        return 0, "WARNING: 无关的输出\n" + json.dumps(result, ensure_ascii=False) + "\n", ""
    return runner


def test_not_windows_says_so():
    assert "不是 Windows" in eb.run("quiet", platform="linux")
    assert eb.run("nonsense", platform="win32").startswith("错误")


def test_script_carries_flag_action_and_restart():
    s = eb.script("quiet", restart=True)
    assert eb.FLAG in s and "$action = 'quiet'" in s and "$restart = $true" in s
    assert "__" not in s.replace("__FLAG__", "")             # 占位符都换掉了
    assert "$restart = $false" in eb.script("undo")
    assert "MSEdgeHTM" in s and "MicrosoftEdgeAutoLaunch" in s and "User Pinned\\TaskBar" in s
    base64.b64encode(s.encode("utf-16-le"))                  # 中文路径原样传得过去


def test_quiet_reports_what_changed_and_asks_before_restart():
    seen = []
    r = {"changed": [r"C:\Users\A\AppData\Roaming\Microsoft\Internet Explorer\Quick Launch\User Pinned\TaskBar\Microsoft Edge.lnk",
                     "LINK", "BOOST"],
         "already": [], "missing": [], "failed": [r"C:\ProgramData\Microsoft\Windows\Start Menu\Programs\Microsoft Edge.lnk"],
         "running": "noisy", "restarted": False, "found": 2}
    out = eb.run("quiet", runner=fake(r, seen))
    assert "$action = 'quiet'" in seen[0] and "$restart = $false" in seen[0]
    assert "任务栏上的 Microsoft Edge.lnk" in out and "点链接打开 Edge" in out and "启动增强" in out
    assert "管理员权限" in out and "所有用户共用的开始菜单" in out
    assert "restart=true" in out and "直接重开" in out and "信得过" in out


def test_restart_and_check_and_undo_and_nothing_found():
    out = eb.run("quiet", True, runner=fake({"changed": [], "already": ["LINK"], "running": "noisy", "restarted": True, "after": "quiet"}, []))
    assert "关掉重开了" in out
    out = eb.run("check", runner=fake({"already": ["LINK"], "missing": ["BOOST"], "running": "quiet"}, []))
    assert "已经不出提示条的：从别的程序点链接打开 Edge" in out and "还会出提示条的：开机" in out and "已经不会出" in out
    assert "已经撤回" in eb.run("undo", runner=fake({"changed": "LINK", "running": "no"}, []))   # 只有一项时 PowerShell 可能给字符串
    assert "没找到" in eb.run("quiet", runner=fake({"changed": [], "already": [], "failed": [], "running": "no"}, []))
    assert eb.run("quiet", runner=lambda t: (1, "", "拒绝访问")).startswith("错误：没改成") 


def test_she_no_longer_has_the_tool(tmp_path):
    """12-04 起她不连他的 Edge 了：这个工具拿掉（程序换配置时自己跑一次 undo）。"""
    from yuandai.agent import Agent
    from yuandai.config import Settings
    from yuandai.models import MockLLM
    a = Agent(Settings(working_dir=tmp_path, data_dir=tmp_path / "data"), MockLLM([]))
    assert eb.TOOL_NAME not in a.tools.all_tools()


def test_edge_never_really_closed_is_explained_and_restart_keeps_his_args():
    """12-02 他说“重启过了还有”：Edge 主进程从 11-30 开机起一直开着（关窗口它在后台还在），带的是 --disable-direct-composition。"""
    r = {"already": ["LINK"], "missing": [], "running": "noisy", "since": "2026-11-30 17:56"}
    out = eb.run("check", runner=fake(r, []))
    assert "2026-11-30 17:56 打开的，一直没真正退出过" in out and "后台" in out and "restart=true" in out
    s = eb.script("quiet", restart=True)
    assert "--restore-last-session" in s and "$keep" in s and "--no-startup-window" in s     # 原来的参数照旧带上
    assert "-Recurse:$deep" in s and "RUN:" in s                                           # 开机启动的也改
    out = eb.run("quiet", True, runner=fake({"already": ["LINK"], "running": "noisy", "restarted": True, "after": "quiet"}, []))
    assert "彻底关掉重开了" in out and "不会再出" in out
    out = eb.run("quiet", True, runner=fake({"already": ["LINK"], "running": "noisy", "restarted": True, "after": "noisy"}, []))
    assert "还是没带" in out and "别说已经好了" in out
    assert "开机自动打开的 Edge（MyEdge）" in eb.describe("quiet", {"changed": ["RUN:MyEdge"], "running": "quiet"})
    startup = r"C:\Users\A\AppData\Roaming\Microsoft\Windows\Start Menu\Programs\Startup\Edge.lnk"
    assert "开机自动打开的 Edge.lnk" in eb.describe("quiet", {"changed": [startup], "running": "no"})

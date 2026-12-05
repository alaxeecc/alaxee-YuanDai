"""障碍清单（obstacles.py）和动手前对规矩（precheck.py）：顶级 Agent 方案 C 线“三次停”、B 线 D4 / D5。

都走真的 Agent 循环（MockLLM 当模型），看她拿到的工具结果、运行账本里的事件。不联网、不要 Key。
"""
from __future__ import annotations

import pytest

from yuandai.agent import Agent
from yuandai.config import Settings
from yuandai.memory import FileMemoryService, Memory
from yuandai.models import MockLLM
from yuandai.obstacles import ObstacleLog, classify, recall_text
from yuandai.precheck import HIGH, HIGH_IMPACT_TOOLS, impact_of
from yuandai.tools import Tool, ToolRegistry

PASS = {"role": "assistant", "content": '{"verdict": "pass", "reason": "有证据", "problems": []}'}


@pytest.fixture
def settings(tmp_path):
    work = tmp_path / "work"
    work.mkdir()
    return Settings(working_dir=work, data_dir=tmp_path / "data", max_steps=14)


def call(name, args, cid):
    return {"role": "assistant", "content": "", "tool_calls": [{"id": cid, "name": name, "arguments": args}]}


def answer(text):
    return {"role": "assistant", "content": text, "tool_calls": []}


def make(settings, script, tools=(), memories=()):
    reg = ToolRegistry(settings)
    for t in tools:
        reg.register(t)
    mem = FileMemoryService(settings.memory_file)
    for text in memories:
        mem.add(Memory(content=text, tags=[]))
    llm = MockLLM(script)
    agent = Agent(settings, llm, reg, mem)
    agent.progress = lambda _l: None
    return agent, llm


def tool(name, fn, read_only=False):
    return Tool(name=name, description=f"{name}（测试）", parameters={"type": "object", "properties": {}}, fn=fn,
                read_only=read_only)


def tool_results(llm):
    """她看到的工具结果：取带工具结果最多的那一次（最后一次是检查员，不带）。"""
    best = max(llm.calls, key=lambda ms: sum(1 for m in ms if m["role"] == "tool"))
    return [m["content"] for m in best if m["role"] == "tool"]


# ---------------------------------------------------------------- 认坎

@pytest.mark.parametrize("text,failed,kind", [
    ("错误：HTTP 429 Too Many Requests", True, "quota"),
    ("错误：模型调用失败：insufficient balance", True, "quota"),
    ("错误：请先登录", True, "login"),
    ("错误：需要输入验证码", True, "verify"),
    ("错误：该功能仅支持在手机 App 上操作", True, "mobile_only"),
    ("错误：提现前需要完成实名认证", True, "kyc"),
    ("错误：This service is not available in your country", True, "region"),
    ("错误：HTTP 403 Forbidden", True, "forbidden"),
    ("错误：[WinError 10061] 由于目标计算机积极拒绝，无法连接。connection refused", True, "network"),
    # 12-05 云端真出现过的（原话）
    ("错误：Unknown tool save_level", True, "no_such_tool"),
    ("错误：Tool 'editor_toolset.toolsets.scene.SceneTools.load_level' not found", True, "no_such_tool"),
    ("错误：没有叫 cloudflare 的工具组。可以打开的：browser、github、windows", True, "no_such_tool"),
    ("错误：不允许读取工作目录以外的路径：C:\\Users\\Alaxee\\AppData\\Local\\YuanDai\\data", True, "outside_root"),
    ("错误：这条命令会改远黛程序自己的东西，没有执行。", True, "self_guard"),
    ("错误：### Error\nError: Browser is already in use for C:\\edge-profile", True, "browser_busy"),
    ("错误：DuckDuckGo 搜索失败：[WinError 10060] 由于连接方在一段时间后没有正确答复", True, "network"),
    # 没出错的页面：只认很确定的话
    ("### 页面要点\n请完成安全验证，拖动滑块", False, "verify"),
    ("### 页面要点\n首页 · 登录 · 注册 · 购物车", False, ""),          # 页面上有个“登录”按钮不是坎
    ("### 页面要点\n商品价格 429 元", False, ""),                      # 没出错时 429 只是个数
    ("错误：没有这个文件 a.txt", True, ""),                              # 普通的错不是“坎”
])
def test_classify(text, failed, kind):
    assert classify(text, failed) == kind


def test_third_hit_of_the_same_obstacle_says_stop_even_through_different_tools():
    log = ObstacleLog()
    assert log.after_tool("web_fetch", "错误：HTTP 429", True)[1:] == ("quota", 1)
    assert log.after_tool("run_command", "错误：rate limit exceeded", True)[0] == ""
    note, kind, n = log.after_tool("browser_navigate", "错误：Too Many Requests", True)
    assert kind == "quota" and n == 3 and "【停一下】" in note and "第 3 次" in note
    assert "web_fetch、run_command、browser_navigate" in note and "额度" in note    # 按这类坎给的办法
    assert log.after_tool("web_fetch", "错误：429", True)[0] == ""                   # 第 4 次不重复说
    assert "第 5 次" in log.after_tool("web_fetch", "错误：429", True)[0]           # 之后每 2 次说一遍
    assert log.after_tool("read_file", "错误：请先登录", True)[1:] == ("login", 1)  # 别的坎各数各的
    assert log.summary() == {"quota": 5, "login": 1}


def test_guessing_tool_names_three_times_says_stop_guessing():
    """12-05 云端：12 个撞上“没有这个工具”的任务里 9 个撞满 3 次（save_level、save_current_level、save_all……）。"""
    log = ObstacleLog()
    for name in ("save_level", "save_current_level"):
        assert log.after_tool("unreal__call_tool", f"错误：Unknown tool {name}", True)[0] == ""
    note = log.after_tool("unreal__call_tool", "错误：Unknown tool save_all", True)[0]
    assert "别再猜工具名" in note and "unreal__call_tool" in note


def test_recall_text_is_capped():
    class M:
        def __init__(self, c):
            self.content = c
    out = recall_text([M("甲" * 500), M("乙" * 500), M("丙" * 50), M("丁")])
    assert out.count("\n- ") <= 2 and len(out) <= 620


# ---------------------------------------------------------------- 真的 Agent 循环

def test_agent_recalls_memory_on_first_hit_and_stops_on_third(settings):
    tools = [tool("shop_a", lambda **_: "错误：HTTP 429 Too Many Requests"),
             tool("shop_b", lambda **_: "错误：额度已用完，请明天再试"),
             tool("shop_c", lambda **_: "错误：rate limit")]
    agent, llm = make(settings, [
        call("shop_a", {}, "c1"), call("shop_b", {}, "c2"), call("shop_c", {}, "c3"),
        answer("额度用完了，我先停下，等你换个 Key"), PASS,
    ], tools, memories=["他说过：额度用完就别硬试，换 GLM Flash 或者等第二天"])
    r = agent.chat("去店里看看今天的单")
    res = tool_results(llm)
    assert res[0].startswith("错误：HTTP 429") and "【你记得的】" in res[0] and "换 GLM Flash" in res[0]
    assert "【停一下】" not in res[1] and "【你记得的】" not in res[1]
    assert "【停一下】" in res[2] and "第 3 次" in res[2]
    ev = agent.tasks.events(r.task_id)
    hits = [e for e in ev if e["type"] == "obstacle.hit"]
    assert [h["data"]["n"] if "data" in h else h["n"] for h in hits] == [1, 2, 3]
    assert sum(1 for e in ev if e["type"] == "obstacle.stop") == 1


def test_agent_without_related_memory_adds_nothing_on_first_hit(settings):
    agent, llm = make(settings, [call("shop_a", {}, "c1"), answer("被限流了"), PASS],
                      [tool("shop_a", lambda **_: "错误：HTTP 429")], memories=["他喜欢下雨天"])
    agent.chat("看看")
    assert tool_results(llm)[0] == "错误：HTTP 429"


# ---------------------------------------------------------------- 动手前先对一下（D4）

def test_impact_rules():
    assert impact_of("fix_myself", False) == HIGH
    assert impact_of("wechat_send_message", False) == HIGH
    assert impact_of("shop.delete-item", False) == HIGH
    assert impact_of("wechat_send_message", True) == "low"           # 只读的不算
    assert impact_of("browser_click", False) == ""
    assert impact_of("sender_profile", False) == ""                   # 词要完整，sender 不是 send
    assert impact_of("x", False, declared=HIGH) == HIGH


def test_high_impact_tool_is_held_once_when_a_rule_matches(settings):
    sent = []
    send = tool("wechat_send_message", lambda **k: sent.append(k) or "已发送")
    agent, llm = make(settings, [
        call("wechat_send_message", {"to": "客户", "text": "报价 300"}, "c1"),
        call("wechat_send_message", {"to": "客户", "text": "报价 300"}, "c2"),
        answer("发了"), PASS,
    ], [send], memories=["给客户发消息之前先问我，别直接发报价", "他喜欢下雨天"])
    r = agent.chat("把报价发给客户")
    res = tool_results(llm)
    assert "【先别动手】" in res[0] and "先问我" in res[0] and "下雨天" not in res[0]
    assert res[1] == "已发送" and len(sent) == 1                         # 第二次直接执行，只发了一次
    assert sum(1 for e in agent.tasks.events(r.task_id) if e["type"] == "precheck.held") == 1


def test_high_impact_tool_runs_straight_when_no_rule_matches(settings):
    sent = []
    agent, llm = make(settings, [call("wechat_send_message", {"to": "客户", "text": "你好"}, "c1"), answer("发了"), PASS],
                      [tool("wechat_send_message", lambda **k: sent.append(k) or "已发送")],
                      memories=["客户姓王"])                              # 沾边但不是规矩
    agent.chat("给客户问个好")
    assert tool_results(llm)[0] == "已发送" and len(sent) == 1


def test_high_impact_list_names_real_tools():
    """名单里的每个名字都真有这个工具（改名了名单跟着改，不然高影响的工具悄悄不拦了）。"""
    from pathlib import Path
    src = "\n".join(p.read_text(encoding="utf-8") for p in (Path(__file__).resolve().parents[1] / "yuandai").glob("*.py"))
    for name in HIGH_IMPACT_TOOLS:
        assert f'name="{name}"' in src, name


# ---------------------------------------------------------------- 命令 / 代码类：看这一次在做什么（12-05 审查补的缺口）
# 12-05 云端记录：她一天 PowerShell 99 次、cloudflare 执行 36 次、网页里跑代码几十次（包括改他的代理配置），
# 这些名字里没有 send / delete，precheck 一次都没拦过。

CHANGE_CASES = [
    ("windows__PowerShell", {"command": "Get-ChildItem C:\\Users -Recurse | Select-Object Name"}, ""),
    ("windows__PowerShell", {"command": "Get-Content $env:APPDATA\\clash\\config.yaml -Tail 20 | Select-String 'proxy'"}, ""),
    ("windows__PowerShell", {"command": "Get-Process | Out-String -Width 200; Write-Host ok; Start-Sleep 2; Test-Path x > $null"}, ""),
    ("windows__PowerShell", {"command": "Set-Content -Path config.yaml -Value $x"}, "set-content"),
    ("windows__PowerShell", {"command": "Stop-Process -Name clash"}, "stop-process"),
    ("windows__PowerShell", {"command": "reg add HKCU\\Software\\X /v Proxy /d 1"}, "reg add"),
    ("windows__PowerShell", {"command": "Get-Process | Out-File p.txt"}, "out-file"),
    ("run_command", {"command": "ls -la && cat a.txt && git status; git log -3"}, ""),
    ("run_command", {"command": "python -c \"print(1 if 3>2 else 0)\""}, ""),
    ("run_command", {"command": "npm run build 2>&1 | more +0"}, ""),
    ("run_command", {"command": "git cat-file -e origin/main:a.md 2>nul && echo IN"}, ""),
    ("run_command", {"command": "del stock\\_probe.py & git status --short"}, "del"),
    ("run_command", {"command": "git push origin main"}, "git push"),
    ("run_command", {"command": "pip install requests"}, "pip install"),
    ("run_command", {"command": "git show origin/main:a.py > _x1.py"}, "> _"),
    ("run_command", {"command": "python -c \"open('a.txt','w').write('x')\""}, "open('a.txt','w'"),
    ("cloudflare__execute", {"code": "const z = await cloudflare.request({method: 'GET', path: '/zones'}); return z"}, ""),
    ("cloudflare__execute", {"code": "await cloudflare.request({method: 'DELETE', path: p})"}, "method: 'delete'"),
    ("cloudflare__execute", {"code": "await cloudflare.dns.records.create({zone_id: z})"}, ".create("),
    ("browser__browser_evaluate", {"function": "() => document.title"}, ""),
    ("browser__browser_run_code_unsafe", {"code": "async (page) => { await page.getByText('发布').click() }"}, "getbytext('发布"),
    ("supabase__execute_sql", {"query": "select * from pi.task_events limit 3"}, ""),
    ("supabase__execute_sql", {"query": "delete from pi.memories where id = 1"}, "delete from"),
    ("windows__FileSystem", {"mode": "read", "path": "D:\\clash\\config.yaml"}, ""),
    ("windows__FileSystem", {"mode": "write", "path": "D:\\clash\\config.yaml", "content": "x"}, "write"),
    ("browser__browser_click", {"element": "删除"}, ""),                     # 不是命令/代码类，照旧按名字
    ("search_web", {"query": "how to delete from table"}, ""),
]


@pytest.mark.parametrize("name,args,want", CHANGE_CASES)
def test_command_and_code_tools_are_judged_by_what_they_do(name, args, want):
    from yuandai.precheck import change_in
    assert change_in(name, args) == want


def test_powershell_changing_his_proxy_is_held_but_reading_it_is_not(settings):
    ran = []
    ps = tool("windows__PowerShell", lambda **k: ran.append(k["command"]) or "完成")
    edit = "Set-Content D:\\clash\\config.yaml $new"
    agent, llm = make(settings, [
        call("windows__PowerShell", {"command": "Get-Content D:\\clash\\config.yaml"}, "c1"),
        call("windows__PowerShell", {"command": edit}, "c2"),
        call("windows__PowerShell", {"command": edit}, "c3"),
        call("windows__PowerShell", {"command": "Stop-Process -Name clash"}, "c4"),
        answer("改好了"), PASS,
    ], [ps], memories=["改 clash 代理配置之前先问我，别直接改", "他喜欢下雨天"])
    r = agent.chat("看看代理为什么慢")
    res = tool_results(llm)
    assert res[0] == "完成"                                              # 只读的照常做
    assert "【先别动手】" in res[1] and "clash" in res[1]                # 改配置先对一次规矩
    assert res[2] == "完成"                                              # 对过了再来就做
    assert "【先别动手】" in res[3]                                      # 停服务是另一件事，再对一次
    assert ran == ["Get-Content D:\\clash\\config.yaml", edit]
    held = [e for e in agent.tasks.events(r.task_id) if e["type"] == "precheck.held"]
    assert [e["data"]["action"] for e in held] == ["set-content", "stop-process"]

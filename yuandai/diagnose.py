"""出了错先查原因：程序看得出的，把“为什么”和证据直接附在出错的工具结果后面（2026-12-06）。

他说：出了问题，她要知道是什么原因导致的，再用可靠、合适的办法解决，不要原地打转。
看云端记录（12-06 NEON ASSAULT 那个任务，t20261206-094059-c650b2）：
- 04:05～04:07 同一段浏览器代码原样跑了 6 次，每次都是 `SyntaxError: Invalid or unexpected token`——报错不带行号，
  她看不到错在哪，只能原样再试；程序的提醒是“换路径、换关键词”，和代码语法错不沾边。
- 11:1x 她自己用 stop_command 结束了提供网页的 http.server，接着打开网页报 ERR_CONNECTION_REFUSED，
  她没想到是自己关的，又去猜别的。
- 浏览器服务找文件是从它自己的文件夹算起（data/mcp-files/browser/），她按工作目录写的文件名 → ENOENT。
- 新开页面没等加载、元素没找到 → “Cannot read properties of null”，她换着写法重试，没先查元素在不在。

这些原因程序都看得出（或者能拿到证据）：这里只做“说清楚原因 + 给出证据”，怎么改仍由她决定。
每条线索都带“【原因线索】”开头，记一笔 diagnose.clue（运行账本，云端能数）。
不调用模型、不改任何东西；认不出来就什么都不说（宁可不说，不乱猜）。
"""
from __future__ import annotations

import re
import time
from pathlib import Path

HEAD = "【原因线索】"

_REFUSED = re.compile(r"ERR_CONNECTION_REFUSED|ECONNREFUSED|Connection refused|actively refused|积极拒绝|拒绝连接", re.I)
_LOCAL_URL = re.compile(r"(?:https?://)?(?:localhost|127\.0\.0\.1|0\.0\.0\.0|\[::1\])(?::(\d{2,5}))?", re.I)
_NULL_PROP = re.compile(r"Cannot read propert(?:y|ies) of (null|undefined)(?: \(reading '([^']+)'\))?")
_ENOENT = re.compile(r"ENOENT|no such file or directory|找不到(?:指定的)?文件|文件不存在", re.I)
_SYNTAX = re.compile(r"SyntaxError")
_CLOSED = re.compile(r"Target (?:page, context or browser|closed)|has been closed", re.I)
_TOUCH = re.compile(r"hasTouch must be enabled", re.I)
# 常见的开发服务不写端口时用的默认端口
_DEFAULT_PORTS = (("http.server", "8000"), ("SimpleHTTPServer", "8000"), ("vite", "5173"), ("npx serve", "3000"),
                  ("live-server", "8080"), ("http-server", "8080"))
_CODE_TOOLS = ("run_code", "evaluate")
_FULLWIDTH = "“”‘’（）；，｛｝"


def _when(t: float | None) -> str:
    return time.strftime("%H:%M", time.localtime(t)) if t else ""


def _port_of(text: str) -> str:
    for m in _LOCAL_URL.finditer(text or ""):
        if m.group(1):
            return m.group(1)
    return ""


def _job_port_match(job, port: str) -> bool:
    cmd = f"{getattr(job, 'command', '')} {getattr(job, 'name', '')}"
    if re.search(rf"(?<!\d){re.escape(port)}(?!\d)", cmd):
        return True
    return any(word in cmd and port == p and not re.search(r"(?<!\d)\d{4,5}(?!\d)", cmd) for word, p in _DEFAULT_PORTS)


def refused_clue(text: str, args_text: str, jobs: list) -> str:
    """连不上本机的网址：看看是不是给它提供网页的后台命令没在跑（被她自己结束了 / 自己退出了）。"""
    if not _REFUSED.search(text or ""):
        return ""
    port = _port_of(text) or _port_of(args_text)
    if not (_LOCAL_URL.search(text or "") or _LOCAL_URL.search(args_text or "")):
        return ""
    where = f"本机 {port} 端口" if port else "本机这个地址"
    mine = [j for j in jobs if port and _job_port_match(j, port)]
    if mine:
        j = mine[-1]
        label = j.label() if hasattr(j, "label") else getattr(j, "command", "")
        if not getattr(j, "running", False):
            how = ("被结束了（stop_command，或者远黛退出时）" if getattr(j, "stopped", False)
                   else f"自己退出了，退出码 {getattr(j, 'code', '?')}")
            return (f"{HEAD}连不上，是因为{where}上没有程序在听：给它提供网页的 {j.id}（{label}）"
                    f"在 {_when(getattr(j, 'ended', None))} {how}。要接着用这个网址，先用 start_command（“后台命令”组）"
                    f"把它重新开起来，再打开网页；它为什么停的，用 check_command 看它最后的输出。")
        return (f"{HEAD}{where}连不上，可给它提供网页的 {j.id}（{label}）还显示在跑：多半是它没在听这个端口"
                f"（端口不对、启动时报了错）。先用 check_command 看它的输出。")
    running = [j for j in jobs if getattr(j, "running", False)]
    tail = ("你现在在后台跑着的：" + "、".join(f"{j.id}（{j.label() if hasattr(j, 'label') else j.command}）" for j in running[-5:])
            + "——看看是不是端口写错了。") if running else "你现在没有在后台跑着的命令。"
    return (f"{HEAD}连不上，是因为{where}上没有程序在听（不是网络问题）。{tail}"
            f"要打开本机的网页，先用 start_command（“后台命令”组）开一个网页服务，看到它说已经在听了再打开。")


def js_problem(code: str) -> tuple[int, str] | None:
    """粗查一段 JS 的语法毛病（括号、引号、中文标点、浏览器服务包代码时的结尾）。返回 (第几行, 怎么回事)；查不出就 None。
    不是完整的 JS 解析器：只认最常见、最有把握的几种，宁可漏，不乱报。"""
    if not code:
        return None
    line = 1
    stack: list[tuple[str, int]] = []      # (开括号 或 "${", 行)
    modes: list[str] = ["code"]            # code / ' / " / ` / line / block
    pairs = {")": "(", "]": "[", "}": "{"}
    prev = ""                              # 上一个不是空白的代码字符（判断 / 是不是正则）
    i, n = 0, len(code)
    while i < n:
        ch = code[i]
        mode = modes[-1]
        nxt = code[i + 1] if i + 1 < n else ""
        if ch == "\n":
            if mode in ("'", '"'):
                return line, (f"第 {line} 行的 {mode} 引号字符串没在这一行结束（字符串里有真的换行）。"
                              "多半是想写 \\n：在 code 参数里要写成 \\\\n，或者整段改用反引号 `…`")
            if mode == "line":
                modes.pop()
            line += 1
            i += 1
            continue
        if mode == "line":
            i += 1
            continue
        if mode == "block":
            if ch == "*" and nxt == "/":
                modes.pop()
                i += 2
                continue
            i += 1
            continue
        if mode in ("'", '"', "`"):
            if ch == "\\":
                i += 2
                continue
            if ch == mode:
                modes.pop()
                prev = ch
            elif mode == "`" and ch == "$" and nxt == "{":
                stack.append(("${", line))
                modes.append("code")
                i += 2
                continue
            i += 1
            continue
        # code
        if ch == "/" and nxt == "/":
            modes.append("line")
            i += 2
            continue
        if ch == "/" and nxt == "*":
            modes.append("block")
            i += 2
            continue
        if ch == "/" and (not prev or prev in "(,=:[!&|?{};+-*%<>~^"):
            j, cls = i + 1, False                       # 正则字面量：跳到这一行里下一个没转义的 /
            while j < n and code[j] != "\n":
                if code[j] == "\\":
                    j += 2
                    continue
                if code[j] == "[":
                    cls = True
                elif code[j] == "]":
                    cls = False
                elif code[j] == "/" and not cls:
                    break
                j += 1
            i, prev = j + 1, "/"
            continue
        if ch in "'\"`":
            modes.append(ch)
            i += 1
            continue
        if ch in "([{":
            stack.append((ch, line))
        elif ch in ")]}":
            if ch == "}" and stack and stack[-1][0] == "${":
                stack.pop()
                modes.pop()                              # 回到反引号字符串里
                i += 1
                continue
            if not stack:
                return line, f"第 {line} 行多了一个 {ch}（前面没有和它配对的开括号）"
            top, at = stack.pop()
            if top != pairs[ch]:
                return line, f"第 {line} 行的 {ch} 和第 {at} 行的 {top} 对不上（中间少了或多了括号）"
        elif ch in _FULLWIDTH:
            return line, f"第 {line} 行有中文标点 {ch}（不在字符串里），JS 只认英文的标点"
        if not ch.isspace():
            prev = ch
        i += 1
    if modes[-1] in ("'", '"', "`"):
        return line, f"有一个 {modes[-1]} 引号一直没有闭合"
    if modes[-1] == "block":
        return line, "有一段 /* 注释一直没有闭合"
    if stack:
        top, at = stack[-1]
        return at, f"第 {at} 行的 {top if top != '${' else '${'} 一直没有闭合"
    body = code.rstrip()
    if body.endswith(";") and re.match(r"\s*(?:async\b|\(|function\b)", code):
        return line, ("代码最后多了一个分号：浏览器服务会把整段包成 await (你的代码)(page) 来跑，"
                      "末尾带分号就成了语法错误。去掉最后的分号")
    last = body.rsplit("\n", 1)[-1]
    if re.match(r"\s*(?:async\b|\(|function\b)", code) and "//" in last and modes[-1] == "line":
        return line, "最后一行是 // 注释：浏览器服务在代码后面接 )(page)，会被这行注释吃掉。把注释删掉或挪到前面"
    return None


def syntax_clue(name: str, args: dict, text: str) -> str:
    if not _SYNTAX.search(text or "") or not any(k in name for k in _CODE_TOOLS):
        return ""
    code = str((args or {}).get("code") or (args or {}).get("function") or (args or {}).get("expression") or "")
    if not code:
        return ""
    found = js_problem(code)
    if found is None:
        return (f"{HEAD}报错没写在哪一行，程序按 JS 语法粗查了一遍你的代码，没查出括号、引号、中文标点的问题。"
                "原样再跑结果还是一样：把代码拆成几小段分别跑，找出是哪一段报的错，或者先用最短的一段（只 return 1）确认写法对。")
    at, why = found
    lines = code.split("\n")
    shown = lines[at - 1].strip()[:160] if 0 < at <= len(lines) else ""
    return (f"{HEAD}报错没写在哪一行，程序按 JS 语法查了一遍你的代码：{why}。"
            + (f"\n第 {at} 行：{shown}" if shown else "") + "\n改好这一处再跑；原样再跑结果还是一样。")


def missing_file_clue(name: str, args: dict, text: str, mcp_dir: Path | None) -> str:
    """浏览器等外部服务按自己的文件夹找文件：说清楚它从哪里找。"""
    if "__" not in name or mcp_dir is None or not _ENOENT.search(text or ""):
        return ""
    keys = [k for k in (args or {}) if k in ("filename", "path", "paths", "file", "filePath")]
    if not keys:
        return ""
    server = name.split("__", 1)[0]
    where = Path(mcp_dir) / server
    return (f"{HEAD}{server} 这个服务找文件是从它自己的文件夹算起的：{where}，不是你的工作目录。"
            f"要它用你写的文件，就把文件写进这个文件夹（再用相对它的名字），或者在参数里写完整的路径。")


def null_clue(name: str, text: str) -> str:
    m = _NULL_PROP.search(text or "")
    if not m:
        return ""
    what = f"（想读它的 {m.group(2)}）" if m.group(2) else ""
    return (f"{HEAD}前面取到的东西是 {m.group(1)}{what}：多半是 querySelector / getElementById 没找到元素——"
            "id 或选择器写得不对、页面还没到那个状态（还没点开始、还没加载完），或者是新开的页面、不是你以为的那个。"
            "先单独查一下这个元素在不在、页面现在是什么样，再往下写。")


def closed_clue(text: str) -> str:
    if not _CLOSED.search(text or ""):
        return ""
    return (f"{HEAD}浏览器的页面 / 窗口已经关了（你自己 close 过，或者代码里新开的 context 结束时一起关了）。"
            "重新打开页面再操作，别在已经关掉的页面上接着试。")


def touch_clue(text: str) -> str:
    if not _TOUCH.search(text or ""):
        return ""
    return (f"{HEAD}要用触摸，必须在新建 context 时就开 hasTouch: true（还可以带 isMobile: true 和手机的 viewport）；"
            "已经打开的页面中途开不了。用 browser.newContext({ hasTouch: true, ... }) 新开一个页面再测。")


_INTERCEPT = re.compile(r"(<[^>\n]{1,120}>)[^\n]{0,80}intercepts pointer events")
_RESOLVED = re.compile(r"locator resolved to (<[^\n]{1,160}?>)")


def click_timeout_clue(text: str) -> str:
    """点 / 填超时：Playwright 的 Call log 里写着它在等什么——把那句翻成原因（云端 14 天 browser_click 超时 29 次）。"""
    if not re.search(r"Timeout \d+ ?ms exceeded", text or "") or "Call log" not in (text or ""):
        return ""
    log = text.split("Call log", 1)[1]
    log = re.sub(r"\x1b\[[0-9;]*m|\\u001b\[[0-9;]*m", "", log)
    got = _RESOLVED.search(log)
    el = got.group(1)[:120] if got else ""
    if m := _INTERCEPT.search(log):
        why = f"它被别的东西挡住了：{m.group(1)[:120]} 盖在上面接住了点击（弹窗、遮罩、还没消失的开场画面）。先把挡着的关掉 / 等它消失，或者确认页面到了该点的状态"
    elif "not visible" in log or "to be visible" in log:
        why = "它现在看不见（被隐藏、还没显示出来、在别的界面里）。先看看页面现在是什么状态、怎样才会显示出来"
    elif "not enabled" in log or "disabled" in log:
        why = "它现在是禁用状态，点不了。先找出它什么时候才能点（前面哪一步没做）"
    elif "not stable" in log:
        why = "它一直在动（动画、还在加载），等不到停下来。等动画结束再点，或者先停掉动画"
    elif "outside of the viewport" in log:
        why = "它在可视区域外面。先滚动到它那里，或者把窗口调大"
    elif not got:
        why = "页面上一直没找到它（选择器 / 文字不对，或者页面没到那个状态）。先 browser_snapshot 看看页面上实际有什么"
    else:
        return ""
    return f"{HEAD}不是网太慢：{('找到了 ' + el + '，但') if el else ''}{why}。原样再点还会超时。"


def stale_ref_clue(text: str) -> str:
    if not re.search(r"Ref \S+ not found in the current page snapshot", text or ""):
        return ""
    return (f"{HEAD}页面在你拿快照以后变过了（点了、跳转了、重新渲染了），旧快照里的编号都作废了。"
            "先 browser_snapshot 拿一份新的，再用新编号。")


def strict_clue(text: str) -> str:
    m = re.search(r"strict mode violation: (.{0,80}?) resolved to (\d+) elements", text or "")
    if not m:
        return ""
    return (f"{HEAD}这个选择器在页面上对上了 {m.group(2)} 个元素，程序不知道你要哪一个。"
            "写得更具体一点（更完整的文字、加上所在的区域、或者用快照里的编号）。")


def clue(name: str, args: dict, result: str, jobs: list | None = None, mcp_dir: Path | None = None) -> tuple[str, str]:
    """出错的工具结果 → (线索文字, 种类)。认不出就 ("", "")。"""
    text = str(result or "")
    try:
        import json
        args_text = json.dumps(args or {}, ensure_ascii=False)
    except (TypeError, ValueError):
        args_text = str(args)
    for kind, fn in (("refused", lambda: refused_clue(text, args_text, list(jobs or []))),
                     ("syntax", lambda: syntax_clue(name, args or {}, text)),
                     ("file_root", lambda: missing_file_clue(name, args or {}, text, mcp_dir)),
                     ("null", lambda: null_clue(name, text)),
                     ("closed", lambda: closed_clue(text)),
                     ("touch", lambda: touch_clue(text)),
                     ("click_timeout", lambda: click_timeout_clue(text)),
                     ("stale_ref", lambda: stale_ref_clue(text)),
                     ("strict", lambda: strict_clue(text))):
        got = fn()
        if got:
            return got, kind
    return "", ""

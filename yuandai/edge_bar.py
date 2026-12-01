"""她用他的 Edge 时，顶上那条“Playwright Extension 已开始调试此浏览器”的提示条（2026-12-03）。

这是 Edge 自己加的防坏扩展提示，扩展关不掉；只有 Edge 启动时带上 --silent-debugger-extension-api 才不出。
他说“让她自己改，别让我改”：给她一个工具，把所有打开 Edge 的地方都带上这个参数——
  任务栏 / 开始菜单 / 桌面上的 Edge 快捷方式、从别的程序点链接打开 Edge 的注册表项（当前用户的，覆盖系统的）、
  开机时“启动增强”在后台先开好 Edge 的那一项（HKCU\\...\\Run\\MicrosoftEdgeAutoLaunch_*）。
所有用户共用的开始菜单 / 公用桌面要管理员权限，改不了就跳过（任务栏、他自己的开始菜单和桌面、点链接都已经带上）。
正开着的 Edge 是改之前启动的，要完全重开才生效：重启电脑后自然就好；他同意的话她也能关掉重开（带着上次的标签页）。
能撤回（undo）：去掉这个参数，注册表里是她新建的就删掉。
代价：以后任何扩展调试浏览器都不再提示——只装信得过的扩展。
"""
from __future__ import annotations

import base64
import json
import subprocess
import sys
from typing import Callable

FLAG = "--silent-debugger-extension-api"
TOOL_NAME = "quiet_edge_bar"
ACTIONS = ("quiet", "check", "undo")

_SCRIPT = r"""
$ErrorActionPreference = 'Continue'
[Console]::OutputEncoding = [Text.Encoding]::UTF8
$flag = '__FLAG__'
$action = '__ACTION__'
$restart = $__RESTART__
$r = [ordered]@{ changed = @(); already = @(); missing = @(); failed = @(); running = 'no'; restarted = $false; found = 0; since = ''; after = '' }

function Insert-Flag([string]$cmd) {
  if ($cmd -like "*$flag*") { return $cmd }
  $m = [regex]::Match($cmd, '(?i)msedge\.exe"?')
  if (-not $m.Success) { return $cmd }
  $at = $m.Index + $m.Length
  return $cmd.Substring(0, $at) + ' ' + $flag + $cmd.Substring($at)
}
function Remove-Flag([string]$s) { return (($s -replace [regex]::Escape($flag), '') -replace '\s{2,}', ' ').Trim() }

# 1) 快捷方式：任务栏、开始菜单、桌面（他自己的 + 所有用户共用的）
$sh = New-Object -ComObject WScript.Shell
$dirs = @(
  (Join-Path $env:APPDATA 'Microsoft\Internet Explorer\Quick Launch\User Pinned\TaskBar'),
  (Join-Path $env:APPDATA 'Microsoft\Internet Explorer\Quick Launch'),
  (Join-Path $env:APPDATA 'Microsoft\Windows\Start Menu\Programs'),
  [Environment]::GetFolderPath('Desktop'),
  (Join-Path $env:ProgramData 'Microsoft\Windows\Start Menu\Programs'),
  (Join-Path $env:PUBLIC 'Desktop'))
$exe = ''
foreach ($d in $dirs) {
  if (-not $d -or -not (Test-Path -LiteralPath $d)) { continue }
  $deep = $d -like '*\Start Menu\Programs'          # 开始菜单连子文件夹一起（“启动”文件夹里开机打开的也在这）
  foreach ($f in @(Get-ChildItem -LiteralPath $d -Filter '*.lnk' -File -Recurse:$deep -ErrorAction SilentlyContinue)) {
    try { $l = $sh.CreateShortcut($f.FullName) } catch { continue }
    if ([string]$l.TargetPath -notlike '*\msedge.exe') { continue }
    $r.found += 1
    if (-not $exe) { $exe = [string]$l.TargetPath }
    $old = [string]$l.Arguments
    $has = $old -like "*$flag*"
    if ($action -eq 'check') { if ($has) { $r.already += $f.FullName } else { $r.missing += $f.FullName }; continue }
    if ($action -eq 'quiet' -and $has) { $r.already += $f.FullName; continue }
    if ($action -eq 'undo' -and -not $has) { continue }
    try {
      if ($action -eq 'quiet') { $l.Arguments = ($old + ' ' + $flag).Trim() } else { $l.Arguments = Remove-Flag $old }
      $l.Save()
      $r.changed += $f.FullName
    } catch { $r.failed += $f.FullName }
  }
}

# 2) 从别的程序点链接打开 Edge：当前用户的 MSEdgeHTM（覆盖系统的那一份）
$cu = 'HKCU:\Software\Classes\MSEdgeHTM\shell\open\command'
$lm = 'HKLM:\SOFTWARE\Classes\MSEdgeHTM\shell\open\command'
$label = 'LINK'
try {
  $k = Get-Item -LiteralPath $cu -ErrorAction SilentlyContinue
  $cur = if ($k) { [string]$k.GetValue('') } else { '' }
  $top = if ($k) { [string]$k.GetValue('YuanDaiCreated') } else { '' }
  if ($action -eq 'check') {
    if ($cur -like "*$flag*") { $r.already += $label } else { $r.missing += $label }
  } elseif ($action -eq 'quiet') {
    if ($cur -like "*$flag*") { $r.already += $label }
    elseif ($cur) { Set-ItemProperty -LiteralPath $cu -Name '(default)' -Value (Insert-Flag $cur); $r.changed += $label }
    else {
      $lk = Get-Item -LiteralPath $lm -ErrorAction SilentlyContinue
      $base = if ($lk) { [string]$lk.GetValue('') } else { '' }
      if ($base -match '(?i)msedge\.exe') {
        $made = ''
        foreach ($p in @('HKCU:\Software\Classes\MSEdgeHTM', 'HKCU:\Software\Classes\MSEdgeHTM\shell',
                         'HKCU:\Software\Classes\MSEdgeHTM\shell\open', $cu)) {
          if (-not (Test-Path -LiteralPath $p)) { $made = $p; break }
        }
        New-Item -Path $cu -Force | Out-Null
        Set-ItemProperty -LiteralPath $cu -Name '(default)' -Value (Insert-Flag $base)
        Set-ItemProperty -LiteralPath $cu -Name 'YuanDaiCreated' -Value $made
        $r.changed += $label
      }
    }
  } elseif ($action -eq 'undo') {
    if ($top) { Remove-Item -LiteralPath $top -Recurse -Force; $r.changed += $label }
    elseif ($cur -like "*$flag*") { Set-ItemProperty -LiteralPath $cu -Name '(default)' -Value (Remove-Flag $cur); $r.changed += $label }
  }
} catch { $r.failed += $label }

# 3) 开机自动打开的 Edge：“启动增强”（MicrosoftEdgeAutoLaunch_*）和别的开机启动项里直接开 msedge.exe 的
$run = 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Run'
try {
  $rk = Get-Item -LiteralPath $run -ErrorAction SilentlyContinue
  if ($rk) {
    foreach ($n in @($rk.GetValueNames())) {
      $v = [string]$rk.GetValue($n)
      if ($v -notmatch '(?i)\\msedge\.exe') { continue }
      $tag = if ($n -like 'MicrosoftEdgeAutoLaunch*') { 'BOOST' } else { 'RUN:' + $n }
      $has = $v -like "*$flag*"
      if ($action -eq 'check') { if ($has) { $r.already += $tag } else { $r.missing += $tag }; continue }
      $nv = if ($action -eq 'quiet') { Insert-Flag $v } else { Remove-Flag $v }
      if ($nv -eq $v) { if ($has) { $r.already += $tag }; continue }
      try { Set-ItemProperty -LiteralPath $run -Name $n -Value $nv; $r.changed += $tag } catch { $r.failed += $tag }
    }
  }
} catch { $r.failed += 'BOOST' }

# 4) 正开着的 Edge 带没带这个参数；他同意了就关掉重开（带着上次的标签页）
$main = @(Get-CimInstance Win32_Process -Filter "Name='msedge.exe'" -ErrorAction SilentlyContinue |
          Where-Object { $_.CommandLine -and $_.CommandLine -notmatch '--type=' })
if ($main.Count -gt 0) {
  $quietNow = @($main | Where-Object { $_.CommandLine -like "*$flag*" }).Count -gt 0
  $r.running = if ($quietNow) { 'quiet' } else { 'noisy' }
  $first = $main | Sort-Object CreationDate | Select-Object -First 1
  try { $r.since = ([datetime]$first.CreationDate).ToString('yyyy-MM-dd HH:mm') } catch { }
  if (-not $exe) { $exe = [string]$main[0].ExecutablePath }
  $want = $action -eq 'quiet'
  if ($restart -and $action -ne 'check' -and ($want -ne $quietNow)) {
    if ($first.ExecutablePath) { $exe = [string]$first.ExecutablePath }
    # 他原来启动 Edge 带的参数照旧带上（比如修显卡毛病的 --disable-direct-composition），去掉开机后台启动那几个
    $keep = ([string]$first.CommandLine) -replace '^\s*("[^"]+"|\S+)\s*', ''
    foreach ($x in @('--no-startup-window', '--win-session-start', '--restore-last-session', $flag)) { $keep = $keep.Replace($x, '') }
    $keep = ($keep -replace '/prefetch:\d+', '' -replace '\s{2,}', ' ').Trim()
    Get-Process msedge -ErrorAction SilentlyContinue | Stop-Process -Force -ErrorAction SilentlyContinue
    for ($i = 0; $i -lt 20 -and (Get-Process msedge -ErrorAction SilentlyContinue); $i++) { Start-Sleep -Milliseconds 500 }
    $line = (($(if ($want) { $flag } else { '' })) + ' ' + $keep + ' --restore-last-session').Trim() -replace '\s{2,}', ' '
    Start-Process -FilePath $exe -ArgumentList $line
    $r.restarted = $true
    for ($i = 0; $i -lt 16; $i++) {
      Start-Sleep -Milliseconds 500
      $now = @(Get-CimInstance Win32_Process -Filter "Name='msedge.exe'" -ErrorAction SilentlyContinue |
               Where-Object { $_.CommandLine -and $_.CommandLine -notmatch '--type=' })
      if ($now.Count -gt 0) { $r.after = if (@($now | Where-Object { $_.CommandLine -like "*$flag*" }).Count -gt 0) { 'quiet' } else { 'noisy' }; break }
    }
  }
}
$r | ConvertTo-Json -Compress -Depth 4
"""


def script(action: str, restart: bool = False) -> str:
    if action not in ACTIONS:
        raise ValueError(action)
    return (_SCRIPT.replace("__FLAG__", FLAG).replace("__ACTION__", action)
            .replace("$__RESTART__", "$true" if restart else "$false"))


def _powershell(text: str) -> tuple[int, str, str]:
    encoded = base64.b64encode(text.encode("utf-16-le")).decode("ascii")
    r = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-EncodedCommand", encoded],
                       capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=90,
                       creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    return r.returncode, r.stdout or "", r.stderr or ""


def _where(item: str) -> str:
    if item == "LINK":
        return "从别的程序点链接打开 Edge"
    if item == "BOOST":
        return "开机时“启动增强”先开好的 Edge"
    if item.startswith("RUN:"):
        return f"开机自动打开的 Edge（{item[4:]}）"
    p = item.replace("/", "\\").lower()
    if "\\startup\\" in p:
        return f"开机自动打开的 {item.replace('/', chr(92)).rsplit(chr(92), 1)[-1]}"
    name = item.replace("/", "\\").rsplit("\\", 1)[-1]
    if "user pinned\\taskbar" in p:
        return f"任务栏上的 {name}"
    if "\\programdata\\" in p:
        return f"所有用户共用的开始菜单里的 {name}"
    if "\\users\\public\\" in p:
        return f"公用桌面上的 {name}"
    if "start menu" in p:
        return f"开始菜单里的 {name}"
    if "quick launch" in p:
        return f"快速启动里的 {name}"
    return f"桌面上的 {name}"


def _listing(items) -> str:
    seen: list[str] = []
    for i in items or []:
        w = _where(str(i))
        if w not in seen:
            seen.append(w)
    return "、".join(seen)


def _items(r: dict, key: str) -> list:
    v = r.get(key)
    if v is None or v == "":
        return []
    return v if isinstance(v, list) else [v]


RESTART_HINT = ("要现在就好：用 restart=true 再调一次，你会把 Edge 彻底关掉再打开（他的标签页会回来，正在填没提交的表单会丢）。"
                "他让你去掉提示条、或者说重开过了还有，就是要你弄好——直接重开，回答里告诉他你重开过 Edge 了；"
                "只有他说过别动 Edge、或者正在 Edge 里忙要紧的事，才先问他。")


def _still_open(r: dict) -> str:
    since = str(r.get("since") or "")
    who = f"他正开着的 Edge 是 {since} 打开的，一直没真正退出过" if since else "他正开着的 Edge 是改之前打开的"
    return (who + "：Edge 关掉窗口后还在后台开着（“关闭后继续运行后台扩展和应用”“启动增强”），"
            "所以他关掉再打开、提示条还在；重启电脑或者你帮他彻底重开才好。")


def describe(action: str, r: dict, restart: bool = False) -> str:
    changed, already, failed, missing = (_items(r, k) for k in ("changed", "already", "failed", "missing"))
    running = str(r.get("running") or "no")
    if not (changed or already or failed or missing) and running == "no":
        return "没找到这台电脑上的 Edge（快捷方式、点链接打开的设置都没有），没改什么。"
    lines: list[str] = []
    if action == "check":
        if already:
            lines.append(f"已经不出提示条的：{_listing(already)}。")
        if missing:
            lines.append(f"还会出提示条的：{_listing(missing)}（用 action=quiet 改掉）。")
        if running == "noisy":
            lines.append(_still_open(r) + RESTART_HINT.replace("再调一次", "、action=quiet 调一次"))
        else:
            lines.append("他正开着的 Edge 已经不会出提示条。" if running == "quiet" else "Edge 现在没开。")
        return "\n".join(lines)
    if action == "undo":
        lines.append(f"已经撤回：{_listing(changed)}。" if changed else "没有要撤回的（本来就没加）。")
        if r.get("restarted"):
            lines.append("已经把 Edge 关掉重开了（带着上次的标签页），提示条会照常出来。")
        elif running == "quiet":
            lines.append("他正开着的 Edge 还是不出提示条，要等 Edge 完全重开（比如重启电脑）。")
        if failed:
            lines.append(f"这些没改成（要管理员权限）：{_listing(failed)}。")
        return "\n".join(lines)
    if changed:
        lines.append(f"已经改好：{_listing(changed)}，以后从这些地方打开 Edge 都不再出“已开始调试此浏览器”的提示条。")
    if already:
        lines.append(f"本来就改好了的：{_listing(already)}。")
    if failed:
        lines.append(f"这些要管理员权限，没改：{_listing(failed)}（平时从任务栏、点链接打开的不受影响；"
                     "他要是从这里打开 Edge，提示条还会出来）。")
    if r.get("restarted"):
        after = str(r.get("after") or "")
        if after == "quiet":
            lines.append("已经把他的 Edge 彻底关掉重开了（带着上次的标签页），新开的 Edge 不会再出提示条。"
                         "浏览器工具要是说连不上，等几秒再试一次。")
        elif after == "noisy":
            lines.append("已经把 Edge 关掉重开了，可新开的 Edge 还是没带这个参数（可能被别的程序抢先用原来的方式打开了），"
                         "提示条还会出来：照实告诉他，别说已经好了。")
        else:
            lines.append("已经把 Edge 关掉、重新打开了，但几秒内没看到它起来：请他看一眼 Edge 开没开，没开就从任务栏点开。")
    elif running == "noisy":
        lines.append(_still_open(r) + RESTART_HINT)
    elif running == "quiet":
        lines.append("他正开着的 Edge 已经不会出提示条了。")
    lines.append("跟他说一句：这样以后任何扩展调试浏览器都不再提示，Edge 里只装信得过的扩展。想恢复让你用 action=undo。")
    return "\n".join(lines)


def run(action: str = "quiet", restart: bool = False,
        runner: Callable[[str], tuple[int, str, str]] | None = None, platform: str | None = None) -> str:
    action = (action or "quiet").strip().lower()
    if action not in ACTIONS:
        return f"错误：action 只能是 {' / '.join(ACTIONS)}"
    if (platform or sys.platform) != "win32" and runner is None:
        return "这台电脑不是 Windows，用不上（提示条的事只在他 Windows 上的 Edge 里有）。"
    try:
        code, out, err = (runner or _powershell)(script(action, bool(restart)))
    except Exception as e:  # noqa: BLE001
        return f"错误：没改成：{type(e).__name__}: {e}"
    lines = [ln.strip() for ln in (out or "").splitlines() if ln.strip().startswith("{")]
    try:
        r = json.loads(lines[-1]) if lines else None
    except ValueError:
        r = None
    if not isinstance(r, dict):
        return f"错误：没改成（PowerShell 退出代码 {code}）：{(err or out or '').strip()[:400]}"
    return describe(action, r, bool(restart))


def register_edge_bar_tool(registry) -> None:
    from .tools import Tool
    registry.register(Tool(
        name=TOOL_NAME,
        description=("他嫌 Edge 顶上那条“Playwright Extension 已开始调试此浏览器”的提示条烦时用：你自己把他电脑上打开 Edge 的地方"
                     "（任务栏、开始菜单、桌面快捷方式，点链接打开，开机启动增强）都改成不出提示条，别让他自己去改。"
                     "action=check 只看现在的情况；quiet 改掉；undo 恢复原样。"
                     "改完要 Edge 彻底重开才生效（关掉窗口 Edge 还在后台开着，他自己关了再开没用）："
                     "restart=true 会马上彻底关掉再打开他的 Edge（标签页会回来，没提交的表单会丢）。"
                     "他让你去掉提示条就是要你弄好，可以直接重开；他说过别动 Edge 才先问。"
                     "要重开 Edge 就用这个工具的 restart=true，别自己用命令关掉、再直接运行 msedge.exe——那样开的不带参数，白改了，"
                     "他的标签页也不会回来。你用完浏览器闲几分钟，程序会替你断开，提示条也会跟着没了。"),
        parameters={"type": "object", "properties": {
            "action": {"type": "string", "enum": list(ACTIONS), "description": "check 看看 / quiet 去掉提示条（默认）/ undo 恢复"},
            "restart": {"type": "boolean", "description": "改完马上彻底关掉再打开他的 Edge 让它生效（标签页会回来）"},
        }},
        fn=lambda action="quiet", restart=False: run(action, restart),
        timeout=120))


__all__ = ["FLAG", "TOOL_NAME", "script", "run", "describe", "register_edge_bar_tool"]

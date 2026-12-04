# 做远黛的 Windows 安装包（公开的安装包仓库在 GitHub 的 Windows 机器上跑，经 ci.ps1）。
#
# 1. 程序文件：只拿运行要用的（git archive，不带测试、文档、设计稿、memory/ 这些）
# 2. 自带一份 Python（官方的“嵌入版”，不装进系统、不改他电脑上的 Python），远黛要的组件打包时就装好
#    ——他电脑上不用装 Python、不用 git、第一次打开也不用等装组件
#    installed.json：版本号、从哪个仓库更新（远黛看到它就走“下载新版安装包”的更新，不用 git）
# 3. 远黛.exe（带她图标的程序，有启动画面：launcher\launcher.c，用 zig 编译）、安装界面的图（art.py）
# 4. 在自带的 Python 和 远黛.exe 里各试一次能不能加载远黛
# 5. Inno Setup 做成一个 .exe（装到 %LOCALAPPDATA%\Programs\YuanDai，不要管理员权限）
#
# 装好的样子：远黛.exe + app\（程序文件、自带的 Python、卸载程序）。这里先在 build\win\stage 摆成一样的。
#
# 她的东西（设置、记忆、聊天、API Key）不在程序文件夹里，在 %LOCALAPPDATA%\YuanDai\data（yuandai/paths.py），
# 安装、更新、卸载都碰不到。
param(
  [Parameter(Mandatory = $true)][string]$Version,      # 例如 0.9.0（过渡期以前是 2026.1209.0930）
  [string]$Build = "",                                 # 构建号（提交时间 2026.1209.0930），“关于”里显示
  [string]$Repo = "alaxeecc/yuandai-releases",         # 新版安装包发布在哪个仓库
  [string]$PyVersion = "3.12.10"
)
$ErrorActionPreference = "Stop"
$ProgressPreference = "SilentlyContinue"
# 每条外部命令的输出都另存一份（ci.ps1 出错时把最后几十行写进 GitHub 的错误提示：开发者那边看不到完整日志，只看得到提示）
if (-not $global:BuildLog) { $global:BuildLog = Join-Path ([IO.Path]::GetTempPath()) "yuandai-build.log" }

function global:Native([string]$What, [scriptblock]$Run) {
  $ErrorActionPreference = "Continue"            # 命令往 stderr 写警告（pip 常有）不算失败，只看退出码
  & $Run 2>&1 | ForEach-Object { "$_" } | Tee-Object -FilePath $global:BuildLog -Append | Out-Host
  if ($LASTEXITCODE -ne 0) { throw "$What 失败（退出码 $LASTEXITCODE）" }
}

function global:Step([string]$Text) {
  "==== $Text" | Tee-Object -FilePath $global:BuildLog -Append | Out-Host
  if ($env:GITHUB_ACTIONS) { Write-Host "::notice title=做安装包::$Text" }
}
$root = (Resolve-Path (Join-Path $PSScriptRoot "..\..")).Path
$out = Join-Path $root "build\win"
$stage = Join-Path $out "stage"                  # 安装文件夹的样子：远黛.exe + app\
$app = Join-Path $stage "app"
$art = Join-Path $out "art"
$py = Join-Path $app "python"
if (Test-Path $out) { Remove-Item $out -Recurse -Force }
New-Item -ItemType Directory -Force $app | Out-Null

# ---------- 1. 程序文件 ----------
# tests、pytest.ini、requirements-dev.txt：她在装好的程序里自己修程序要用（self_repair.py：改了要加测试、跑全部测试）。
# 以前不带，装好的远黛一个毛病都修不了，只能等开发者（2026-12-03）。AGENTS.md、PROJECT_STATE.md 里有他的邮箱、
# 电脑上的路径、云端项目，安装包是公开下载的：照旧不带（她修时看代码里的中文注释和测试）
$include = @("yuandai", "skills", "evals", "money", "world", "stock", "config.yaml", "launch.py", "远黛.pyw",
             "requirements.txt", "requirements-voice.txt", "requirements-desktop.txt", "requirements-camera.txt",
             ".env.example", "README.md", "tests", "pytest.ini", "requirements-dev.txt")
Step "1/5 拿程序文件"
Push-Location $root
Native "git archive" { git -c core.quotepath=false archive --format=tar -o (Join-Path $out "src.tar") HEAD -- @include }
$sha = (git rev-parse HEAD).Trim()
Pop-Location
# 用 Python 解包：Windows 自带的 tar 遇到中文文件名（远黛.pyw）可能变成乱码
Native "解包程序文件" { python -c "import sys, tarfile; tarfile.open(sys.argv[1]).extractall(sys.argv[2])" (Join-Path $out "src.tar") $app }
if (-not (Test-Path (Join-Path $app "远黛.pyw"))) { throw "程序文件不全：没有 远黛.pyw" }

# ---------- 2. 自带的 Python ----------
Step "2/5 自带的 Python $PyVersion 和组件"
$zip = Join-Path $out "python-embed.zip"
Invoke-WebRequest "https://www.python.org/ftp/python/$PyVersion/python-$PyVersion-embed-amd64.zip" -OutFile $zip
Expand-Archive $zip -DestinationPath $py
$pth = Get-ChildItem $py -Filter "python3*._pth" | Select-Object -First 1
$stdlib = (Get-ChildItem $py -Filter "python3*.zip" | Select-Object -First 1).Name
# 嵌入版默认只认它自己的文件夹：加上组件（Lib\site-packages）和程序文件夹（..，这样 python -m yuandai 找得到）
Set-Content -Path $pth.FullName -Encoding ascii -Value @($stdlib, ".", "Lib\site-packages", "..", "import site")
$site = Join-Path $py "Lib\site-packages"
New-Item -ItemType Directory -Force $site | Out-Null
# 用同一个版本的 Python（setup-python 装的）把组件装进去；pip 也装一份：语音、摄像头这些以后还能在设置里装；
# pytest：她自己修程序时跑测试用（self_repair.py，不用第一次修时再联网装）
# -c requirements-lock-windows.txt：版本钉死，每次打出来的都是同一套（12-04，说明见那个文件开头）
$lock = Join-Path $root "requirements-lock-windows.txt"
Native "组件安装" {
  python -m pip install --disable-pip-version-check --no-warn-script-location --prefer-binary --target $site -c $lock `
    -r (Join-Path $app "requirements.txt") -r (Join-Path $app "requirements-voice.txt") `
    -r (Join-Path $app "requirements-desktop.txt") pip "pytest>=8.0"
}
Get-ChildItem $app -Recurse -Directory -Filter "__pycache__" | Remove-Item -Recurse -Force

# ---------- 3. installed.json ----------
$info = [ordered]@{ version = $Version; tag = "v$Version"; build = $Build; sha = $sha; repo = $Repo; python = $PyVersion }
[IO.File]::WriteAllText((Join-Path $app "installed.json"), ($info | ConvertTo-Json), (New-Object Text.UTF8Encoding $false))

# ---------- 3. 远黛.exe 和安装界面的图 ----------
Step "3/5 远黛.exe（启动画面、图标、版本信息）和安装界面的图"
Native "装做图和编译用的工具" { python -m pip install --disable-pip-version-check --no-warn-script-location pillow ziglang==0.17.1 -c $lock }
Native "生成启动画面和安装界面的图" { python (Join-Path $PSScriptRoot "art.py") $art $Version }
Push-Location $art                                 # launcher.rc 里的 launcher.manifest 按这个文件夹找（启动画面的帧用的是仓库里的绝对路径）
Native "编译 远黛.exe" {
  python -m ziglang cc -target x86_64-windows-gnu -O2 -municode "-Wl,--subsystem,windows" `
    (Join-Path $PSScriptRoot "launcher\launcher.c") "launcher.rc" -o "yuandai.exe" -lshell32 -luser32 -lgdi32 -lole32
}
Pop-Location
$exe = Join-Path $stage "远黛.exe"
Copy-Item (Join-Path $art "yuandai.exe") $exe       # 中文文件名交给 PowerShell 处理，编译器那边只用英文名

# ---------- 4. 试加载 ----------
# 打包前在自带的 Python 里试一下：程序和组件都能加载（装到他电脑上就是这个样子）
Step "4/5 在自带的 Python 和 远黛.exe 里试加载远黛"
Push-Location $app
$env:YUANDAI_HOME = Join-Path $out "try-home"     # 试的时候别碰 %LOCALAPPDATA%（打包机器上也一样）
Native "自带的 Python 加载远黛" { & (Join-Path $py "python.exe") -c "import sys, yuandai.server, yuandai.desktop, yuandai.paths as p, launch; assert launch.bundled(); assert p.installed()['version']; import webview, pystray, pypdf, mcp, pipecat, aiortc, edge_tts, sherpa_onnx; print('ok', sys.version.split()[0])" }
# 远黛.exe 在自己的进程里跑 Python（任务管理器里显示“远黛”）。在这台机器上试一次同样的加载（窗口内核 clr 也试）；
# 不行就留个记号 app\spawn-python：远黛.exe 改成启动 pythonw（老办法，启动画面照样有），安装包照样做出来，只在提示里报一句
$check = Join-Path $out "host-check.py"
$marker = Join-Path $out "host-check.txt"
$errlog = Join-Path $out "host-check.err"
[IO.File]::WriteAllText($check, "import sys`nexe = sys.executable`nimport launch, yuandai.server, yuandai.desktop, webview, pystray, sherpa_onnx, clr`nassert launch.host_exe(), 'YUANDAI_EXE'`nopen(sys.argv[1], 'w', encoding='utf-8').write('ok ' + exe + ' -> ' + sys.executable + ' prefix=' + sys.prefix)`n", (New-Object Text.UTF8Encoding $false))
$proc = Start-Process -FilePath $exe -ArgumentList @("`"$check`"", "`"$marker`"") -WorkingDirectory $app -PassThru -RedirectStandardError $errlog
if (-not $proc.WaitForExit(180000)) { $proc.Kill(); "远黛.exe 试加载 3 分钟没结束，结束掉" | Out-Host }   # 卡住也不能把打包拖住
if (Test-Path $marker) {                          # 全部加载成功才会写这个文件（退出码在 Start-Process 里有时拿不到）
  "远黛.exe 里加载远黛：$(Get-Content $marker -Raw)" | Tee-Object -FilePath $global:BuildLog -Append | Out-Host
} else {
  $why = ((Get-Content $errlog -Tail 12 -ErrorAction SilentlyContinue) -join " | ")
  New-Item -ItemType File -Force (Join-Path $app "spawn-python") | Out-Null
  $msg = "远黛.exe 没法在自己的进程里跑 Python（退出码 $($proc.ExitCode)）：改用 pythonw 启动。$why"
  $msg | Tee-Object -FilePath $global:BuildLog -Append | Out-Host
  if ($env:GITHUB_ACTIONS) { Write-Host ("::warning title=远黛.exe::" + $msg.Replace("%", "%25").Replace("`r", "").Replace("`n", "%0A")) }
}
Remove-Item Env:YUANDAI_HOME
Pop-Location

# ---------- 5. 安装包 ----------
Step "5/5 Inno Setup 做安装包"
# 中文界面文件（ChineseSimplified.isl）放在仓库里，是 Inno Setup 6.5 以上用的：以前打包时去它的仓库现拿，
# 那个地址后来没了（Inno Setup 7 把它挪了位置），第一个安装包就成了英文界面
function Find-Iscc {
  @("${env:ProgramFiles(x86)}\Inno Setup 6\ISCC.exe", "$env:ProgramFiles\Inno Setup 6\ISCC.exe") |
    Where-Object { Test-Path $_ } | Select-Object -First 1
}
function Iscc-Version([string]$Path) {
  try { return [version](((Get-Item $Path).VersionInfo.ProductVersion -split "[^0-9.]")[0]) } catch { return [version]"0.0" }
}
$iscc = Find-Iscc
if (-not $iscc -or (Iscc-Version $iscc) -lt [version]"6.5") {
  # 直接从 Inno Setup 自己在 GitHub 上的发布页拿（choco 上没有 6.7.4，2026-12-02 这一步失败过），装到打包文件夹里
  $isExe = Join-Path $out "innosetup-6.7.4.exe"
  $isDir = Join-Path $out "inno"
  Invoke-WebRequest "https://github.com/jrsoftware/issrc/releases/download/is-6_7_4/innosetup-6.7.4.exe" -OutFile $isExe
  $sig = Get-AuthenticodeSignature $isExe
  if ($sig.Status -ne "Valid") { throw "下载的 Inno Setup 签名不对（$($sig.Status)）" }
  $p = Start-Process -FilePath $isExe -ArgumentList @("/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART", "/SP-", "/DIR=`"$isDir`"") -Wait -PassThru
  if ($p.ExitCode -ne 0) { throw "安装 Inno Setup 6.7.4 失败（退出码 $($p.ExitCode)）" }
  $iscc = Join-Path $isDir "ISCC.exe"
  if (-not (Test-Path $iscc)) { throw "装完了 Inno Setup 却没有 ISCC.exe：$isDir" }
}
"Inno Setup $(Iscc-Version $iscc)：$iscc" | Out-Host
$defs = @("/DMyVersion=$Version", "/DSourceDir=$stage", "/DArtDir=$art", "/DOutDir=$(Join-Path $root 'dist')")
Native "Inno Setup 做安装包" { & $iscc @defs (Join-Path $PSScriptRoot "yuandai.iss") }
Get-ChildItem (Join-Path $root "dist") -Filter "*.exe" | ForEach-Object { "{0}  {1:N1} MB" -f $_.Name, ($_.Length / 1MB) }

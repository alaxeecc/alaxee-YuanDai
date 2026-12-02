# 做远黛的 Windows 安装包（公开的安装包仓库在 GitHub 的 Windows 机器上跑，经 ci.ps1）。
#
# 1. 程序文件：只拿运行要用的（git archive，不带测试、文档、设计稿、memory/ 这些）
# 2. 自带一份 Python（官方的“嵌入版”，不装进系统、不改他电脑上的 Python），远黛要的组件打包时就装好
#    ——他电脑上不用装 Python、不用 git、第一次打开也不用等装组件
# 3. installed.json：版本号、从哪个仓库更新（远黛看到它就走“下载新版安装包”的更新，不用 git）
# 4. Inno Setup 做成一个 .exe（装到 %LOCALAPPDATA%\Programs\YuanDai，不要管理员权限）
#
# 她的东西（设置、记忆、聊天、API Key）不在程序文件夹里，在 %LOCALAPPDATA%\YuanDai\data（yuandai/paths.py），
# 安装、更新、卸载都碰不到。
param(
  [Parameter(Mandatory = $true)][string]$Version,      # 例如 2026.1209.0930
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
$app = Join-Path $out "app"
$py = Join-Path $app "python"
if (Test-Path $out) { Remove-Item $out -Recurse -Force }
New-Item -ItemType Directory -Force $app | Out-Null

# ---------- 1. 程序文件 ----------
$include = @("yuandai", "skills", "evals", "money", "world", "stock", "config.yaml", "launch.py", "远黛.pyw",
             "requirements.txt", "requirements-voice.txt", "requirements-desktop.txt", "requirements-camera.txt",
             ".env.example", "README.md")
Step "1/4 拿程序文件"
Push-Location $root
Native "git archive" { git -c core.quotepath=false archive --format=tar -o (Join-Path $out "src.tar") HEAD -- @include }
$sha = (git rev-parse HEAD).Trim()
Pop-Location
# 用 Python 解包：Windows 自带的 tar 遇到中文文件名（远黛.pyw）可能变成乱码
Native "解包程序文件" { python -c "import sys, tarfile; tarfile.open(sys.argv[1]).extractall(sys.argv[2])" (Join-Path $out "src.tar") $app }
if (-not (Test-Path (Join-Path $app "远黛.pyw"))) { throw "程序文件不全：没有 远黛.pyw" }

# ---------- 2. 自带的 Python ----------
Step "2/4 自带的 Python $PyVersion 和组件"
$zip = Join-Path $out "python-embed.zip"
Invoke-WebRequest "https://www.python.org/ftp/python/$PyVersion/python-$PyVersion-embed-amd64.zip" -OutFile $zip
Expand-Archive $zip -DestinationPath $py
$pth = Get-ChildItem $py -Filter "python3*._pth" | Select-Object -First 1
$stdlib = (Get-ChildItem $py -Filter "python3*.zip" | Select-Object -First 1).Name
# 嵌入版默认只认它自己的文件夹：加上组件（Lib\site-packages）和程序文件夹（..，这样 python -m yuandai 找得到）
Set-Content -Path $pth.FullName -Encoding ascii -Value @($stdlib, ".", "Lib\site-packages", "..", "import site")
$site = Join-Path $py "Lib\site-packages"
New-Item -ItemType Directory -Force $site | Out-Null
# 用同一个版本的 Python（setup-python 装的）把组件装进去；pip 也装一份：语音、摄像头这些以后还能在设置里装
Native "组件安装" {
  python -m pip install --disable-pip-version-check --no-warn-script-location --prefer-binary --target $site `
    -r (Join-Path $app "requirements.txt") -r (Join-Path $app "requirements-voice.txt") `
    -r (Join-Path $app "requirements-desktop.txt") pip
}
Get-ChildItem $app -Recurse -Directory -Filter "__pycache__" | Remove-Item -Recurse -Force

# ---------- 3. installed.json ----------
$info = [ordered]@{ version = $Version; tag = "v$Version"; sha = $sha; repo = $Repo; python = $PyVersion }
[IO.File]::WriteAllText((Join-Path $app "installed.json"), ($info | ConvertTo-Json), (New-Object Text.UTF8Encoding $false))

# 打包前在自带的 Python 里试一下：程序和组件都能加载（装到他电脑上就是这个样子）
Step "3/4 在自带的 Python 里试加载远黛"
Push-Location $app
$env:YUANDAI_HOME = Join-Path $out "try-home"     # 试的时候别碰 %LOCALAPPDATA%（打包机器上也一样）
Native "自带的 Python 加载远黛" { & (Join-Path $py "python.exe") -c "import sys, yuandai.server, yuandai.desktop, yuandai.paths as p, launch; assert launch.bundled(); assert p.installed()['version']; import webview, pystray, pypdf, mcp, pipecat, aiortc, edge_tts, sherpa_onnx; print('ok', sys.version.split()[0])" }
Remove-Item Env:YUANDAI_HOME
Pop-Location

# ---------- 4. 安装包 ----------
Step "4/4 Inno Setup 做安装包"
$iscc = @("${env:ProgramFiles(x86)}\Inno Setup 6\ISCC.exe", "$env:ProgramFiles\Inno Setup 6\ISCC.exe") |
  Where-Object { Test-Path $_ } | Select-Object -First 1
if (-not $iscc) {
  Native "安装 Inno Setup" { choco install innosetup --no-progress -y }
  $iscc = "${env:ProgramFiles(x86)}\Inno Setup 6\ISCC.exe"
}
$defs = @("/DMyVersion=$Version", "/DSourceDir=$app", "/DOutDir=$(Join-Path $root 'dist')")
# 中文的安装界面（Inno Setup 自带的语言里没有简体中文，从它的仓库拿；拿不到就用英文界面）
$zh = Join-Path $out "ChineseSimplified.isl"
try {
  Invoke-WebRequest "https://raw.githubusercontent.com/jrsoftware/issrc/main/Files/Languages/Unofficial/ChineseSimplified.isl" -OutFile $zh
  $defs += "/DZhIsl=$zh"
} catch { Write-Host "没拿到中文界面文件，安装界面用英文" }
Native "Inno Setup 做安装包" { & $iscc @defs (Join-Path $PSScriptRoot "yuandai.iss") }
Get-ChildItem (Join-Path $root "dist") -Filter "*.exe" | ForEach-Object { "{0}  {1:N1} MB" -f $_.Name, ($_.Length / 1MB) }

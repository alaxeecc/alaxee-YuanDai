# 公开的安装包仓库在 Windows 机器上跑（packaging/windows/release-workflow.yml 的 build）：做安装包、发 Release。
# 当前目录是公开仓库，这个仓库的代码在 src\（工作流 checkout 的）。环境变量：GH_TOKEN、RELEASE_REPO。
# 做法放在这里（不放在公开仓库的工作流里）：以后改打包只改这个仓库，公开仓库那个文件不用再动。
$ErrorActionPreference = "Stop"
$global:BuildLog = Join-Path $env:RUNNER_TEMP "build.log"
$src = (Resolve-Path "src").Path

# 跑一条外部命令，输出照样写进 build.log；退出码不是 0 就抛出去（和 build.ps1 的 Native 一样）
function global:Run-Checked([string]$What, [scriptblock]$Run) {
  $ErrorActionPreference = "Continue"            # 命令往 stderr 写警告（pip 常有）不算失败，只看退出码
  & $Run 2>&1 | ForEach-Object { "$_" } | Tee-Object -FilePath $global:BuildLog -Append | Out-Host
  if ($LASTEXITCODE -ne 0) { throw "$What 失败（退出码 $LASTEXITCODE）" }
}

try {
Push-Location $src
$t = git log -1 --format=%ct
$version = [DateTimeOffset]::FromUnixTimeSeconds([long]$t).UtcDateTime.ToString("yyyy.MMdd.HHmm")
Pop-Location
"版本 $version"

# ---------- 0. 测试不过就不许做安装包（2026-12-05） ----------
# 以前只做“能不能 import”的试加载，测试一次都没跑过：一个改坏的提交合进 main，半小时后就成了安装包、
# 装到他电脑上（updates.py 还会在她闲着时自动更新），中间没有任何拦截。
# 这里按锁文件里钉死的版本装组件，在源码目录跑一遍测试；挂了就不出安装包，红在 Actions 上，开发者马上看得到。
# 为什么装核心组件就够：没装语音 / 摄像头组件时，依赖它们的测试自己会跳过（tests/conftest.py），
# 所以这一遍覆盖的是所有不依赖本机硬件的测试。
# 紧急情况（要修的是打包脚本本身、测试连着挂）：在公开仓库的 build.yml 里设 YUANDAI_SKIP_TESTS=1，
# 并在那一次的提交说明里写清为什么——跳过会记一条 warning，不会悄悄过去。
if ($env:YUANDAI_SKIP_TESTS -eq "1") {
  $msg = "YUANDAI_SKIP_TESTS=1：这次没跑测试就做安装包"
  $msg | Tee-Object -FilePath $global:BuildLog -Append | Out-Host
  if ($env:GITHUB_ACTIONS) { Write-Host ("::warning title=跳过了测试::" + $msg) }
} else {
  "==== 0/5 跑测试" | Tee-Object -FilePath $global:BuildLog -Append | Out-Host
  if ($env:GITHUB_ACTIONS) { Write-Host "::notice title=做安装包::0/5 跑测试" }
  Push-Location $src
  # -c 锁文件：和安装包里装的是同一套版本。requirements.txt 只写了下限，按它装会拉最新的 fastapi/opentelemetry，
  # 上游一改接口就会“程序一行没改、测试先挂”（2026-12-05 在 Linux 上复现过），测试结果也就不可信了。
  Run-Checked "装测试用的组件" { python -m pip install --disable-pip-version-check --no-warn-script-location -c (Join-Path $src "requirements-lock-windows.txt") -r (Join-Path $src "requirements.txt") "pytest>=8.0" }
  Run-Checked "跑测试" { python -m pytest -q tests }
  Pop-Location
}

& (Join-Path $src "packaging\windows\build.ps1") -Version $version -Repo $env:RELEASE_REPO -PyVersion "3.12.10"

Push-Location $src
$body = (gh release view --repo $env:RELEASE_REPO --json body -q .body 2>$null) -join "`n"
$prev = ($body | python packaging/release_notes.py since -).Trim()
$notes = Join-Path $env:RUNNER_TEMP "notes.md"
python packaging/release_notes.py notes "$prev" HEAD | Out-File -Encoding utf8NoBOM $notes
Get-Content $notes
$exe = (Get-ChildItem dist -Filter "*.exe" | Select-Object -First 1).FullName
Native "发布" { gh release create "v$version" $exe --repo $env:RELEASE_REPO --title "远黛 $version" --notes-file $notes }
Pop-Location
} catch {
  # 开发者那边打不开完整日志（只能用 GitHub 的接口看“提示”）：把出错的地方和最后几十行输出写进错误提示
  $tail = (Get-Content $global:BuildLog -Tail 45 -ErrorAction SilentlyContinue) -join "`n"
  $msg = "$($_.Exception.Message)`n$($_.InvocationInfo.PositionMessage)`n---- 最后的输出 ----`n$tail"
  if ($msg.Length -gt 6000) { $msg = $msg.Substring($msg.Length - 6000) }
  Write-Host ("::error title=做安装包失败::" + $msg.Replace("%", "%25").Replace("`r", "").Replace("`n", "%0A"))
  exit 1
}

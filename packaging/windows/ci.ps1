# 公开的安装包仓库在 Windows 机器上跑（packaging/windows/release-workflow.yml 的 build）：做安装包、发 Release。
# 当前目录是公开仓库，这个仓库的代码在 src\（工作流 checkout 的）。环境变量：GH_TOKEN、RELEASE_REPO。
# 做法放在这里（不放在公开仓库的工作流里）：以后改打包只改这个仓库，公开仓库那个文件不用再动。
$ErrorActionPreference = "Stop"
# Windows runner 默认 cp1252。测试子进程及发布说明都要能写入中文和检查符号。
$env:PYTHONUTF8 = "1"
$global:BuildLog = Join-Path $env:RUNNER_TEMP "build.log"
$src = (Resolve-Path "src").Path
try {
Push-Location $src
$t = git log -1 --format=%ct
$build = [DateTimeOffset]::FromUnixTimeSeconds([long]$t).UtcDateTime.ToString("yyyy.MMdd.HHmm")
# 版本号（12-05 改成 0.9.0 这种，packaging/version.py）：看上一版的标签和这中间合进来的 PR 标题。
# 还没有 packaging/VERSION 时照旧是日期号（过渡期）。日期号同时记成“构建号”。
$body = (gh release view --repo $env:RELEASE_REPO --json body -q .body 2>$null) -join "`n"
$prevTag = ((gh release view --repo $env:RELEASE_REPO --json tagName -q .tagName 2>$null) -join "").Trim()
$prev = ($body | python packaging/release_notes.py since -).Trim()
$version = (python packaging/version.py next "$prevTag" "$prev" HEAD $build | Out-String).Trim()
if ($LASTEXITCODE -ne 0 -or -not $version) { throw "定不出版本号（packaging/version.py）" }
Pop-Location
"版本 $version（构建 $build，上一版 $prevTag）"

# 发布前先跑测试（2026-12-05 审查指出：打包前不跑任何测试，合进 main 半小时后就装到他电脑上）。
# 先只报告跑了三次：v2026.1204.1800 Windows 上 10 个失败、v1855 剩 2 个、v1919 全过（1365 passed）。从这以后没全过就不出安装包，
# 结果写进构建的提示里（开发者用 GitHub 接口看得到）。只装核心组件，语音、摄像头这类可选组件没装的测试自己跳过。
$TestsBlock = $true
# 紧急情况（要修的就是打包脚本本身、测试连着挂）：在公开仓库的 build.yml 里设 YUANDAI_SKIP_TESTS=1，提交说明里写清为什么。
# 跳过会留一条 warning，不会悄悄过去。（这一段和下面“装组件失败也算”是豆包 #264 的做法，12-05 合进来）
if ($env:YUANDAI_SKIP_TESTS -eq "1") {
  Write-Host "::warning title=这次没跑发布前测试::YUANDAI_SKIP_TESTS=1，直接做安装包"
} else {
Push-Location $src
$ErrorActionPreference = "Continue"
$pipOut = (python -m pip install -q --disable-pip-version-check -r requirements.txt "pytest>=8" -c requirements-lock-windows.txt 2>&1 | Out-String)
$pipCode = $LASTEXITCODE
# PI 本地 shim 测试需要 Node 22+ 与锁定的 npm 依赖；node_modules 不入库，也不入安装包。
$npmCode = -3
$npmOut = "找不到 npm.cmd（需要 Node 22+）"
$npm = Get-Command npm.cmd -ErrorAction SilentlyContinue
if ($npm) {
  $npmOut = (& $npm.Source ci --prefix memory/supabase --ignore-scripts --no-audit --no-fund --registry=https://registry.npmjs.org 2>&1 | Out-String)
  $npmCode = $LASTEXITCODE
}
# 最多 25 分钟：某个测试在 Windows 上卡住时，不能把出新版一起卡住
$outFile = Join-Path $env:RUNNER_TEMP "pytest.txt"
if ($pipCode -ne 0 -or $npmCode -ne 0) {
  if ($pipCode -ne 0) {
    $testCode = -2; $testOut = "测试要用的组件没装上（pip 退出码 $pipCode）：`n" + ($pipOut -split "`r?`n" | Select-Object -Last 15 | Out-String)
  } else {
    $testCode = -2; $testOut = "PI shim 依赖没装上（npm 退出码 $npmCode）：`n" + ($npmOut -split "`r?`n" | Select-Object -Last 15 | Out-String)
  }
  $ErrorActionPreference = "Stop"; Pop-Location
} else {
$p = Start-Process python -ArgumentList "-m pytest -q -p no:cacheprovider -W ignore tests" -NoNewWindow -PassThru -WorkingDirectory $src `
  -RedirectStandardOutput $outFile -RedirectStandardError (Join-Path $env:RUNNER_TEMP "pytest-err.txt")
$null = $p.Handle
if ($p.WaitForExit(25 * 60 * 1000)) { $testCode = $p.ExitCode } else { $p.Kill($true); $testCode = -1 }
$testOut = (Get-Content $outFile -ErrorAction SilentlyContinue | Out-String)
if ($testCode -eq -1) { $testOut += "`n超过 25 分钟没跑完（有测试卡住了）" }
$ErrorActionPreference = "Stop"
Pop-Location
}
$testLines = $testOut -split "`r?`n"
$summary = ($testLines | Where-Object { $_ -match "\d+ (passed|failed|error)" } | Select-Object -Last 1)
if (-not $summary) { $summary = ($testLines | Select-Object -Last 3) -join " / " }
"测试：$summary"
if ($testCode -ne 0) {
  $failed = ($testLines | Where-Object { $_ -match "^(FAILED|ERROR) " } | Select-Object -First 40) -join "%0A"
  $msg = "$summary%0A$failed"
  if ($msg.Length -gt 3500) { $msg = $msg.Substring(0, 3500) }
  Write-Host ("::warning title=发布前测试没全过::" + $msg.Replace("`r", ""))
  if ($TestsBlock) { throw "发布前测试没全过，不出安装包：$summary" }
} else {
  Write-Host "::notice title=发布前测试全过::$summary"
}
}

& (Join-Path $src "packaging\windows\build.ps1") -Version $version -Build $build -Repo $env:RELEASE_REPO -PyVersion "3.12.10"

Push-Location $src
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

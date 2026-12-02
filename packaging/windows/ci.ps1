# 公开的安装包仓库在 Windows 机器上跑（packaging/windows/release-workflow.yml 的 build）：做安装包、发 Release。
# 当前目录是公开仓库，这个仓库的代码在 src\（工作流 checkout 的）。环境变量：GH_TOKEN、RELEASE_REPO。
# 做法放在这里（不放在公开仓库的工作流里）：以后改打包只改这个仓库，公开仓库那个文件不用再动。
$ErrorActionPreference = "Stop"
$global:BuildLog = Join-Path $env:RUNNER_TEMP "build.log"
$src = (Resolve-Path "src").Path
try {
Push-Location $src
$t = git log -1 --format=%ct
$version = [DateTimeOffset]::FromUnixTimeSeconds([long]$t).UtcDateTime.ToString("yyyy.MMdd.HHmm")
Pop-Location
"版本 $version"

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

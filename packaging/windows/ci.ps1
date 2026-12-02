# 公开的安装包仓库在 Windows 机器上跑（packaging/windows/release-workflow.yml 的 build）：做安装包、发 Release。
# 当前目录是公开仓库，这个仓库的代码在 src\（工作流 checkout 的）。环境变量：GH_TOKEN、RELEASE_REPO。
# 做法放在这里（不放在公开仓库的工作流里）：以后改打包只改这个仓库，公开仓库那个文件不用再动。
$ErrorActionPreference = "Stop"
$src = (Resolve-Path "src").Path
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
gh release create "v$version" $exe --repo $env:RELEASE_REPO --title "远黛 $version" --notes-file $notes
if ($LASTEXITCODE -ne 0) { throw "发布失败" }
Pop-Location

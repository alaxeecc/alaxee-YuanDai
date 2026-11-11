# Alaxee Personal Intelligence — 同步脚本
# 本地 → GitHub 私有仓库
# 安全：同步失败保留本地数据，不自动覆盖

$ErrorActionPreference = 'Stop'
$ProjectRoot = Split-Path -Parent $PSScriptRoot
Set-Location $ProjectRoot

Write-Host "同步开始: $(Get-Date)" -ForegroundColor Cyan

try {
    git add -A
    git status --short | Write-Host
    if (-not (git status --short | Select-Object -First 1)) {
        Write-Host "无变更" -ForegroundColor Yellow
        return
    }
    git commit -m "sync: $(Get-Date -Format 'yyyy-MM-dd HH:mm:ss')" -q
    if ($null -ne (git remote)) {
        git push origin main -q
        Write-Host "同步成功" -ForegroundColor Green
    }
    else {
        Write-Host "已提交到本地（无远端仓库）" -ForegroundColor Yellow
    }
}
catch {
    Write-Host "同步失败，保留本地数据: $($_.Exception.Message)" -ForegroundColor Red
}

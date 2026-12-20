# PowerShell 7+。只用随机合成值检查跨进程传递，不询问或使用真实密钥。
#Requires -Version 7.0
$ErrorActionPreference = 'Stop'
$info = [System.Diagnostics.ProcessStartInfo]::new()
$info.FileName = (Get-Command python -CommandType Application | Select-Object -First 1).Source
$info.UseShellExecute = $false
$info.RedirectStandardOutput = $true
$info.RedirectStandardError = $true
$info.StandardOutputEncoding = $info.StandardErrorEncoding = [Text.Encoding]::UTF8
foreach ($argument in @('-I', '-S', '-B', '-X', 'utf8', (Join-Path $PSScriptRoot 'm1_pilot_access.py'))) {
    $info.ArgumentList.Add($argument)
}
$info.Environment.Clear()
$info.Environment['SystemRoot'] = $env:SystemRoot
$name = 'YUANDAI_P1_DEEPSEEK_KEY'
$probe = [Guid]::NewGuid().ToString('N')
try {
    foreach ($present in @($false, $true)) {
        if ($present) { $info.Environment[$name] = $probe }
        $child = [System.Diagnostics.Process]::Start($info)
        try {
            $null = $info.Environment.Remove($name)
            $stdout = $child.StandardOutput.ReadToEnd()
            $stderr = $child.StandardError.ReadToEnd()
            $child.WaitForExit()
            $expected = if ($present) { 0 } else { 1 }
            if ($child.ExitCode -ne $expected -or ($stdout + $stderr).Contains($probe)) {
                throw 'P1 子进程体检失败；未转发子进程输出。'
            }
        } finally { $child.Dispose() }
    }
    'P1 临时变量体检通过：缺值拒绝；合成值仅传给一个子进程，输出未含合成值。未发送模型请求。'
} finally {
    $null = $info.Environment.Remove($name)
    $probe = $null
}

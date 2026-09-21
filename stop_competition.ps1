[CmdletBinding()]
param()

Set-StrictMode -Version 2.0
$ErrorActionPreference = "Stop"

$ProjectRoot = [System.IO.Path]::GetFullPath($PSScriptRoot)
$ExpectedAppPath = Join-Path $ProjectRoot "app.py"
$HealthUrl = "http://127.0.0.1:5000/api/state"

try {
    $listeners = @(Get-NetTCPConnection -LocalPort 5000 -State Listen -ErrorAction Stop)
}
catch {
    $listeners = @()
}

if ($listeners.Count -eq 0) {
    Write-Host "[INFO] 当前没有后端监听 5000 端口。" -ForegroundColor Cyan
    exit 0
}

try {
    $state = Invoke-RestMethod -Uri $HealthUrl -TimeoutSec 2
    $reportedPath = [System.IO.Path]::GetFullPath([string]$state.server.app_path)
}
catch {
    Write-Host "[FAIL] 5000 端口存在服务，但无法通过健康接口确认身份；为避免误杀，未停止进程。" -ForegroundColor Red
    exit 1
}

if (-not [System.StringComparer]::OrdinalIgnoreCase.Equals($reportedPath, $ExpectedAppPath)) {
    Write-Host "[FAIL] 5000 端口不是当前项目，未停止进程。" -ForegroundColor Red
    Write-Host ("       实际入口：{0}" -f $reportedPath)
    exit 1
}

$processId = [int]$state.server.process_id
try {
    Stop-Process -Id $processId -Force -ErrorAction Stop
    Write-Host ("[OK] 已停止当前项目后端，PID {0}。" -f $processId) -ForegroundColor Green
}
catch {
    Write-Host ("[FAIL] 无法停止 PID {0}：{1}" -f $processId, $_.Exception.Message) -ForegroundColor Red
    exit 1
}


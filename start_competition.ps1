[CmdletBinding()]
param(
    [string]$SerialPort = $(if ($env:SERIAL_PORT) { $env:SERIAL_PORT } else { "COM3" }),
    [int]$SerialBaudrate = $(if ($env:SERIAL_BAUDRATE) { [int]$env:SERIAL_BAUDRATE } else { 115200 }),
    [switch]$CheckOnly,
    [switch]$NoBrowser
)

Set-StrictMode -Version 2.0
$ErrorActionPreference = "Stop"

$ProjectRoot = [System.IO.Path]::GetFullPath($PSScriptRoot)
$AppPath = Join-Path $ProjectRoot "app.py"
$RequirementsPath = Join-Path $ProjectRoot "requirements.txt"
$WorkPath = Join-Path $ProjectRoot "work"
$HealthUrl = "http://127.0.0.1:5000/api/health"
$AdminUrl = "http://127.0.0.1:5000/admin"

function Write-Status {
    param(
        [ValidateSet("OK", "WARN", "FAIL", "INFO")]
        [string]$Level,
        [string]$Message
    )

    $colors = @{
        OK = "Green"
        WARN = "Yellow"
        FAIL = "Red"
        INFO = "Cyan"
    }
    Write-Host ("[{0,-4}] {1}" -f $Level, $Message) -ForegroundColor $colors[$Level]
}

function Get-Listener {
    param([int]$Port)

    try {
        return @(Get-NetTCPConnection -LocalPort $Port -State Listen -ErrorAction Stop)
    }
    catch {
        return @()
    }
}

function Get-BackendState {
    try {
        return Invoke-RestMethod -Uri $HealthUrl -TimeoutSec 2
    }
    catch {
        return $null
    }
}

function Test-CurrentProjectState {
    param($State)

    if ($null -eq $State -or $null -eq $State.server -or -not $State.server.app_path) {
        return $false
    }

    try {
        $reportedPath = [System.IO.Path]::GetFullPath([string]$State.server.app_path)
        return [System.StringComparer]::OrdinalIgnoreCase.Equals($reportedPath, $AppPath)
    }
    catch {
        return $false
    }
}

function Find-Python {
    $candidates = New-Object System.Collections.Generic.List[string]
    $candidates.Add((Join-Path $ProjectRoot ".venv\Scripts\python.exe"))
    $candidates.Add("D:\tools\Python311\python.exe")

    $pathPython = Get-Command python -ErrorAction SilentlyContinue
    if ($null -ne $pathPython -and $pathPython.Source) {
        $candidates.Add([string]$pathPython.Source)
    }

    $seen = @{}
    foreach ($candidate in $candidates) {
        if (-not (Test-Path -LiteralPath $candidate -PathType Leaf)) {
            continue
        }

        $fullPath = [System.IO.Path]::GetFullPath($candidate)
        $key = $fullPath.ToLowerInvariant()
        if ($seen.ContainsKey($key)) {
            continue
        }
        $seen[$key] = $true

        try {
            $probe = @(& $fullPath -c "import json, sys; from importlib.metadata import version; import flask, serial, PIL; print(json.dumps({'executable': sys.executable, 'python': sys.version.split()[0], 'flask': version('flask'), 'pyserial': version('pyserial'), 'pillow': version('pillow')}))" 2>&1)
            if ($LASTEXITCODE -ne 0 -or $probe.Count -eq 0) {
                continue
            }
            $details = $probe[-1] | ConvertFrom-Json
            return [PSCustomObject]@{
                Path = $fullPath
                Details = $details
            }
        }
        catch {
            continue
        }
    }

    return $null
}

function Get-PrivateIPv4 {
    try {
        $addresses = @(Get-NetIPAddress -AddressFamily IPv4 -ErrorAction Stop | Where-Object {
            $_.IPAddress -ne "127.0.0.1" -and
            $_.IPAddress -notlike "169.254.*" -and
            $_.AddressState -eq "Preferred"
        })
    }
    catch {
        return $null
    }

    foreach ($address in $addresses) {
        $ip = [string]$address.IPAddress
        if ($ip -like "10.*" -or $ip -like "192.168.*") {
            return $ip
        }
        if ($ip -match '^172\.(\d+)\.') {
            $second = [int]$Matches[1]
            if ($second -ge 16 -and $second -le 31) {
                return $ip
            }
        }
    }

    return $null
}

function Show-ReadyUrls {
    param([string]$LanAddress)

    Write-Host ""
    Write-Host "可用地址" -ForegroundColor White
    Write-Host "  用户页面: http://127.0.0.1:5000/"
    Write-Host "  商家后台: $AdminUrl"
    if ($LanAddress) {
        Write-Host "  局域网:   http://${LanAddress}:5000/"
    }
}

Write-Host ""
Write-Host "Smart Item Flow Terminal - 启动与环境自检" -ForegroundColor White
Write-Host ("项目目录: {0}" -f $ProjectRoot)
Write-Host ""

if (-not (Test-Path -LiteralPath $AppPath -PathType Leaf)) {
    Write-Status FAIL "缺少 app.py：$AppPath"
    exit 1
}
Write-Status OK "启动入口存在"

if (-not (Test-Path -LiteralPath $RequirementsPath -PathType Leaf)) {
    Write-Status FAIL "缺少 requirements.txt"
    exit 1
}

$python = Find-Python
if ($null -eq $python) {
    Write-Status FAIL "未找到可运行且已安装 Flask、pyserial、Pillow 的 Python。"
    Write-Host "请安装 Python 3.11，然后执行：python -m pip install -r `"$RequirementsPath`"" -ForegroundColor Yellow
    exit 1
}
Write-Status OK ("Python {0}：{1}" -f $python.Details.python, $python.Path)
Write-Status OK ("依赖：Flask {0} / pyserial {1} / Pillow {2}" -f $python.Details.flask, $python.Details.pyserial, $python.Details.pillow)

try {
    New-Item -ItemType Directory -Path $WorkPath -Force | Out-Null
    $writeProbe = Join-Path $ProjectRoot (".startup-write-test-{0}.tmp" -f $PID)
    [System.IO.File]::WriteAllText($writeProbe, "ok")
    Remove-Item -LiteralPath $writeProbe -Force
    Write-Status OK "项目目录可写，SQLite 可正常保存"
}
catch {
    Write-Status FAIL ("项目目录不可写：{0}" -f $_.Exception.Message)
    exit 1
}

$availablePorts = @([System.IO.Ports.SerialPort]::GetPortNames() | Sort-Object)
if ($availablePorts -contains $SerialPort) {
    Write-Status OK ("检测到设备串口 {0}，波特率 {1}" -f $SerialPort, $SerialBaudrate)
}
elseif ($availablePorts.Count -gt 0) {
    Write-Status WARN ("未发现 {0}；当前串口：{1}。后端仍会启动并等待设备重连。" -f $SerialPort, ($availablePorts -join ", "))
}
else {
    Write-Status WARN ("未发现 Windows 串口；后端仍会启动，可先使用演示功能。连接 CanMV 后会自动重试 {0}。" -f $SerialPort)
}

$deepSeekKey = [Environment]::GetEnvironmentVariable("DEEPSEEK_API_KEY", "Process")
if ([string]::IsNullOrWhiteSpace($deepSeekKey)) {
    $deepSeekKey = [Environment]::GetEnvironmentVariable("DEEPSEEK_API_KEY", "User")
    if (-not [string]::IsNullOrWhiteSpace($deepSeekKey)) {
        $env:DEEPSEEK_API_KEY = $deepSeekKey
    }
}
if ([string]::IsNullOrWhiteSpace($deepSeekKey)) {
    Write-Status WARN "DeepSeek API Key 未配置，商家助手将使用本地分析。"
}
else {
    Write-Status OK "DeepSeek API Key 已配置（密钥内容未显示）"
}

$lanAddress = Get-PrivateIPv4
if ($lanAddress) {
    Write-Status OK ("局域网 IPv4：{0}" -f $lanAddress)
}
else {
    Write-Status WARN "未找到私有局域网 IPv4，小程序和 WiFi 视频可能无法连接电脑。"
}

$videoListeners = @(Get-Listener 8765)
if ($videoListeners.Count -eq 0) {
    Write-Status OK "WiFi 视频端口 8765 可用"
}
else {
    $videoPids = @($videoListeners | Select-Object -ExpandProperty OwningProcess -Unique)
    Write-Status INFO ("WiFi 视频端口 8765 已监听，进程 PID：{0}" -f ($videoPids -join ", "))
}

$flaskListeners = @(Get-Listener 5000)
if ($flaskListeners.Count -gt 0) {
    $state = Get-BackendState
    if (Test-CurrentProjectState $state) {
        Write-Status OK ("当前项目已经运行，复用后端 PID {0}" -f $state.server.process_id)
        Show-ReadyUrls $lanAddress
        if (-not $NoBrowser -and -not $CheckOnly) {
            Start-Process $AdminUrl | Out-Null
        }
        exit 0
    }

    $owners = @($flaskListeners | Select-Object -ExpandProperty OwningProcess -Unique)
    Write-Status FAIL ("端口 5000 被其他程序占用（PID：{0}），未终止该程序。" -f ($owners -join ", "))
    Write-Host "请关闭占用程序后重试。" -ForegroundColor Yellow
    exit 1
}
Write-Status OK "Flask 端口 5000 可用"

if ($CheckOnly) {
    Write-Status OK "环境自检通过；未启动后端（CheckOnly）。"
    Show-ReadyUrls $lanAddress
    exit 0
}

$env:SERIAL_PORT = $SerialPort
$env:SERIAL_BAUDRATE = [string]$SerialBaudrate
$env:PYTHONUNBUFFERED = "1"

$timestamp = Get-Date -Format "yyyyMMdd-HHmmss"
$stdoutPath = Join-Path $WorkPath ("backend-{0}.stdout.log" -f $timestamp)
$stderrPath = Join-Path $WorkPath ("backend-{0}.stderr.log" -f $timestamp)

Write-Status INFO "正在启动 Flask 后端..."
try {
    $process = Start-Process `
        -FilePath $python.Path `
        -ArgumentList @("-u", "`"$AppPath`"") `
        -WorkingDirectory $ProjectRoot `
        -WindowStyle Hidden `
        -RedirectStandardOutput $stdoutPath `
        -RedirectStandardError $stderrPath `
        -PassThru
}
catch {
    Write-Status FAIL ("启动失败：{0}" -f $_.Exception.Message)
    exit 1
}

$metadata = [PSCustomObject]@{
    process_id = $process.Id
    app_path = $AppPath
    started_at = (Get-Date).ToString("s")
    stdout_log = $stdoutPath
    stderr_log = $stderrPath
}
$metadata | ConvertTo-Json | Set-Content -LiteralPath (Join-Path $WorkPath "backend-process.json") -Encoding UTF8

$state = $null
for ($attempt = 0; $attempt -lt 40; $attempt++) {
    Start-Sleep -Milliseconds 500
    $process.Refresh()
    if ($process.HasExited) {
        break
    }
    $state = Get-BackendState
    if (Test-CurrentProjectState $state) {
        break
    }
}

if (-not (Test-CurrentProjectState $state)) {
    Write-Status FAIL "后端未能在 20 秒内通过健康检查。"
    Write-Host ("错误日志：{0}" -f $stderrPath) -ForegroundColor Yellow
    if (Test-Path -LiteralPath $stderrPath) {
        Get-Content -LiteralPath $stderrPath -Tail 12 | ForEach-Object { Write-Host "  $_" -ForegroundColor DarkYellow }
    }
    exit 1
}

Write-Status OK ("后端启动成功，PID {0}" -f $state.server.process_id)
Write-Status INFO ("运行日志：{0}" -f $stdoutPath)
Write-Status INFO ("错误日志：{0}" -f $stderrPath)
Show-ReadyUrls $lanAddress

if (-not $NoBrowser) {
    Start-Process $AdminUrl | Out-Null
    Write-Status OK "已打开商家后台"
}

param([switch]$NoBrowser, [int]$Port = 0, [switch]$Extract)
$ErrorActionPreference = 'Stop'
$projectDirectory = $PSScriptRoot
$applicationConfig = Get-Content -LiteralPath (Join-Path $projectDirectory 'config/application.json') -Raw | ConvertFrom-Json
if ($Port -eq 0) { $Port = [int]$applicationConfig.default_port }
$appDirectory = Join-Path $projectDirectory 'src'
$pageUrl = 'http://127.0.0.1:' + $Port
$dataDirectory = Join-Path $projectDirectory 'runtime'
New-Item -ItemType Directory -Force -Path $dataDirectory | Out-Null
$requiredEngineVersion = $applicationConfig.engine_version
$requiredAppBuild = $applicationConfig.app_build
$activeService = $null
$serviceConflict = $null
function Test-ServiceIdentity($Reply) {
    if ($Reply.app -ne $applicationConfig.app_id -or $Reply.project_root -ne $projectDirectory -or
        ($Reply.PSObject.Properties.Name -contains 'data_root' -and $Reply.data_root -ne $dataDirectory)) {
        $script:serviceConflict = "端口 $Port 已被其他服务或数据目录使用。为避免打开错误的批次，未更换端口，也未关闭其他程序。"
        return $false
    }
    if ($Reply.engine_version -ne $requiredEngineVersion -or
        ($Reply.app_build -ne $requiredAppBuild -and $Reply.app_build -notmatch '-v(57|58|59|60|61)$')) {
        $script:serviceConflict = '当前目录已有不兼容的后台服务；请待当前任务完成并关闭旧服务后重开。'
        return $false
    }
    return $true
}
function Test-App {
    try {
        $reply = Invoke-RestMethod -Uri ($pageUrl + '/api/bootstrap') -TimeoutSec 2
        if (Test-ServiceIdentity $reply) { $script:activeService = $reply; return $true }
        return $false
    } catch { return $false }
}
try {
    $launchLock = [System.Threading.Mutex]::new($false, "Local\SedimentBottomLauncher-$Port")
    try { $hasLock = $launchLock.WaitOne(90000) } catch [System.Threading.AbandonedMutexException] { $hasLock = $true }
    if (-not $hasLock) { throw '另一个启动窗口仍在等待服务就绪，请稍后重试。' }
    if (-not (Test-App) -and -not $serviceConflict) { $null = Test-App }
    if (-not $activeService) {
        if ($serviceConflict) { throw $serviceConflict }
        if ([Net.NetworkInformation.IPGlobalProperties]::GetIPGlobalProperties().GetActiveTcpListeners() | Where-Object {
            $_.Port -eq $Port -and $_.Address.ToString() -in @('127.0.0.1','0.0.0.0','::')
        }) { throw "端口 $Port 已有监听，但未能确认是本工具。请稍后重试，不要结束正在提取的任务。" }
        $pythonCandidates = @(
            (Join-Path $projectDirectory '.venv/Scripts/python.exe'),
            (Join-Path $env:USERPROFILE '.cache/codex-runtimes/codex-primary-runtime/dependencies/python/python.exe'),
            (Join-Path $env:LOCALAPPDATA 'Programs/Python/Python312/python.exe')
        )
        $pythonCommand = Get-Command python -ErrorAction SilentlyContinue
        if ($pythonCommand) { $pythonCandidates += $pythonCommand.Source }
        $pythonPath = $null
        foreach ($candidate in $pythonCandidates) {
            if (Test-Path -LiteralPath $candidate -PathType Leaf) {
                try {
                    & $candidate -B -c 'import numpy, PIL, pypdf, pdfplumber, pypdfium2' 2>$null
                    if ($LASTEXITCODE -eq 0) { $pythonPath = $candidate; break }
                } catch { continue }
            }
        }
        if (-not $pythonPath) { throw 'Python dependencies are missing. Run the first-time dependency setup CMD in this folder, then launch again.' }
        $arguments = @('-X', 'utf8', '-B', ('"' + (Join-Path $appDirectory 'app.py') + '"'), '--port', $Port,
            '--data-dir', ('"' + $dataDirectory + '"'))
        $stdoutLog = Join-Path $dataDirectory ('server-' + $Port + '.stdout.log')
        $stderrLog = Join-Path $dataDirectory ('server-' + $Port + '.stderr.log')
        $process = Start-Process -FilePath $pythonPath -ArgumentList $arguments -WorkingDirectory $appDirectory -WindowStyle Hidden -PassThru `
            -RedirectStandardOutput $stdoutLog -RedirectStandardError $stderrLog
        $ready = $false
        $deadline = [DateTime]::UtcNow.AddSeconds(60)
        while ([DateTime]::UtcNow -lt $deadline) {
            if ($process.HasExited) { break }
            if (Test-App) { $ready = $true; break }
            Start-Sleep -Milliseconds 300
        }
        if (-not $ready) { throw ('The local page did not start. Check ' + $stderrLog) }
        $process.Id | Set-Content -LiteralPath (Join-Path $dataDirectory 'server.pid') -Encoding ASCII
    }
    if ($activeService.app_build -ne $requiredAppBuild) {
        Write-Host '界面已更新；后端更新需当前任务完成并关闭旧服务后重开'
    }
    $openUrl = if ($Extract) { $pageUrl + '/extract' } else { $pageUrl }
    Write-Output $openUrl
    @{url=$pageUrl;app_build=$activeService.app_build;engine_version=$activeService.engine_version} | ConvertTo-Json |
        Set-Content -LiteralPath (Join-Path $dataDirectory 'current-service.json') -Encoding UTF8
    if (-not $NoBrowser) { Start-Process $openUrl | Out-Null }
} catch {
    $launchError = $_.Exception.Message
} finally {
    if ($hasLock) { $launchLock.ReleaseMutex() }
    if ($launchLock) { $launchLock.Dispose() }
}
if ($launchError) {
    Write-Host $launchError -ForegroundColor Red
    if (-not $NoBrowser) { Read-Host 'Press Enter to close' | Out-Null }
    exit 1
}

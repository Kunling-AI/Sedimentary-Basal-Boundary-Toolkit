param([switch]$NoBrowser, [int]$Port = 0)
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
# Reuse a current service. If an old version is still running, find another
# local port rather than stopping a process that may have an active job.
for ($portAttempt = 0; $portAttempt -lt 10; $portAttempt++) {
    try {
        $existingPage = Invoke-RestMethod -Uri ($pageUrl + '/api/bootstrap') -TimeoutSec 2
        if ($existingPage.app -eq $applicationConfig.app_id -and $existingPage.engine_version -eq $requiredEngineVersion -and $existingPage.app_build -eq $requiredAppBuild -and $existingPage.project_root -eq $projectDirectory) { break }
        $Port = $Port + 1
        $pageUrl = 'http://127.0.0.1:' + $Port
    } catch { break }
}
function Test-App {
    try {
        $reply = Invoke-RestMethod -Uri ($pageUrl + '/api/bootstrap') -TimeoutSec 2
        return ($reply.app -eq $applicationConfig.app_id -and $reply.engine_version -eq $requiredEngineVersion -and $reply.app_build -eq $requiredAppBuild -and $reply.project_root -eq $projectDirectory)
    } catch { return $false }
}
try {
    if (-not (Test-App)) {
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
                & $candidate -c 'import numpy, PIL, pypdf, pdfplumber, pypdfium2' 2>$null
                if ($LASTEXITCODE -eq 0) { $pythonPath = $candidate; break }
            }
        }
        if (-not $pythonPath) { throw 'Python dependencies are missing. Run the first-time dependency setup CMD in this folder, then launch again.' }
        $arguments = @('-X', 'utf8', '-B', ('"' + (Join-Path $appDirectory 'app.py') + '"'), '--port', $Port,
            '--data-dir', ('"' + $dataDirectory + '"'))
        $stdoutLog = Join-Path $dataDirectory ('server-' + $Port + '.stdout.log')
        $stderrLog = Join-Path $dataDirectory ('server-' + $Port + '.stderr.log')
        $process = Start-Process -FilePath $pythonPath -ArgumentList $arguments -WorkingDirectory $appDirectory -WindowStyle Hidden -PassThru `
            -RedirectStandardOutput $stdoutLog -RedirectStandardError $stderrLog
        $process.Id | Set-Content -LiteralPath (Join-Path $dataDirectory 'server.pid') -Encoding ASCII
        $ready = $false
        for ($attempt = 0; $attempt -lt 30; $attempt++) {
            if (Test-App) { $ready = $true; break }
            if ($process.HasExited) { break }
            Start-Sleep -Milliseconds 300
        }
        if (-not $ready) { throw ('The local page did not start. Check ' + $stderrLog) }
    }
    Write-Output $pageUrl
    @{url=$pageUrl;app_build=$requiredAppBuild;engine_version=$requiredEngineVersion} | ConvertTo-Json |
        Set-Content -LiteralPath (Join-Path $dataDirectory 'current-service.json') -Encoding UTF8
    if (-not $NoBrowser) { Start-Process $pageUrl | Out-Null }
} catch {
    Write-Host $_.Exception.Message -ForegroundColor Red
    if (-not $NoBrowser) { Read-Host 'Press Enter to close' | Out-Null }
    exit 1
}

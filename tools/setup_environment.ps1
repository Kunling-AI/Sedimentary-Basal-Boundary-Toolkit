param([string]$PythonPath = '', [switch]$NoPause)
$ErrorActionPreference = 'Stop'
$projectRoot = Split-Path -Parent $PSScriptRoot
$environmentRoot = Join-Path $projectRoot '.venv'
$environmentPython = Join-Path $environmentRoot 'Scripts/python.exe'

function Test-PythonRuntime([string]$Candidate) {
    if (-not $Candidate -or -not (Test-Path -LiteralPath $Candidate -PathType Leaf)) { return $false }
    & $Candidate -X utf8 -c 'import sys; sys.exit(0 if sys.version_info >= (3, 10) else 1)' 2>$null
    return ($LASTEXITCODE -eq 0)
}

try {
    if (-not (Test-Path -LiteralPath $environmentPython -PathType Leaf)) {
        $candidates = @()
        if ($PythonPath) {
            if (-not (Test-PythonRuntime $PythonPath)) { throw 'The selected Python must be version 3.10 or newer.' }
            $candidates += $PythonPath
        } else {
            $candidates += Join-Path $env:LOCALAPPDATA 'Programs/Python/Python312/python.exe'
            $pythonCommand = Get-Command python -ErrorAction SilentlyContinue
            if ($pythonCommand) { $candidates += $pythonCommand.Source }
            $pyCommand = Get-Command py -ErrorAction SilentlyContinue
            if ($pyCommand) {
                foreach ($version in @('-3.12', '-3')) {
                    $detected = & $pyCommand.Source $version -c 'import sys; print(sys.executable)' 2>$null
                    if ($LASTEXITCODE -eq 0 -and $detected) { $candidates += [string]($detected | Select-Object -Last 1); break }
                }
            }
        }
        $selectedPython = $candidates | Where-Object { Test-PythonRuntime $_ } | Select-Object -First 1
        if (-not $selectedPython) { throw 'Install Python 3.10 or newer (3.12 recommended) from https://www.python.org/downloads/windows/ and run setup again.' }
        Write-Host 'Creating the Python environment in this folder...'
        & $selectedPython -X utf8 -m venv $environmentRoot
        if ($LASTEXITCODE -ne 0) { throw 'Could not create .venv. Extract the ZIP to a writable local folder and retry.' }
    }
    if (-not (Test-PythonRuntime $environmentPython)) { throw 'The local .venv cannot run. If this folder was moved, recreate .venv with this setup script.' }
    Write-Host 'Installing dependencies. Internet access is required on first setup...'
    & $environmentPython -X utf8 -m pip install --disable-pip-version-check -r (Join-Path $projectRoot 'requirements.txt') -r (Join-Path $projectRoot 'requirements-test.txt')
    if ($LASTEXITCODE -ne 0) { throw 'Dependency installation failed. Check the network connection and run setup again.' }
    & $environmentPython -X utf8 -c 'import numpy, PIL, pypdf, pdfplumber, pypdfium2, reportlab'
    if ($LASTEXITCODE -ne 0) { throw 'Dependency verification failed. Run setup again.' }
    Write-Host 'Setup complete. Double-click the app launcher in this folder.' -ForegroundColor Green
    if (-not $NoPause) { Read-Host 'Press Enter to close' | Out-Null }
} catch {
    Write-Host $_.Exception.Message -ForegroundColor Red
    if (-not $NoPause) { Read-Host 'Press Enter to close' | Out-Null }
    exit 1
}

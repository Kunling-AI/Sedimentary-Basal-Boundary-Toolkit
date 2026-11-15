$ErrorActionPreference = 'Stop'
$projectRoot = Split-Path -Parent $PSScriptRoot
$checkPython = Join-Path $projectRoot '.venv/Scripts/python.exe'
if (-not (Test-Path -LiteralPath $checkPython -PathType Leaf)) { $checkPython = Join-Path $env:USERPROFILE '.cache/codex-runtimes/codex-primary-runtime/dependencies/python/python.exe' }
if (-not (Test-Path -LiteralPath $checkPython -PathType Leaf)) { $checkPython = (Get-Command python -ErrorAction Stop).Source }
& $checkPython -X utf8 -B (Join-Path $PSScriptRoot 'run_checks.py')
exit $LASTEXITCODE

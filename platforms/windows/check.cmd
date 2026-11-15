@echo off
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0../../tools/run_checks.ps1" %*
exit /b %errorlevel%

@echo off
setlocal
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0tools\setup_environment.ps1" -NoPause
set "setupExit=%ERRORLEVEL%"
pause
exit /b %setupExit%

@echo off
powershell.exe -NoLogo -NoProfile -ExecutionPolicy Bypass -File "%~dp0stop_competition.ps1" %*
set "stop_exit=%ERRORLEVEL%"
if not "%stop_exit%"=="0" pause
exit /b %stop_exit%

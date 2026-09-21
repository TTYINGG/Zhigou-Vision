@echo off
powershell.exe -NoLogo -NoProfile -ExecutionPolicy Bypass -File "%~dp0start_competition.ps1" %*
set "startup_exit=%ERRORLEVEL%"
if not "%startup_exit%"=="0" (
    echo.
    echo Startup failed. Review the [FAIL] message above.
    pause
)
exit /b %startup_exit%

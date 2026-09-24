@echo off
setlocal
pushd "%~dp0.." || exit /b 1
set "PYTHONUTF8=1"
set "PYTHONUNBUFFERED=1"

if not exist ".venv\Scripts\python.exe" (
    call "%~dp0setup.bat"
    if errorlevel 1 goto failed
)
".venv\Scripts\python.exe" -c "import zhigou, fastapi, uvicorn, serial, PIL, multipart" >nul 2>&1
if errorlevel 1 (
    call "%~dp0setup.bat"
    if errorlevel 1 goto failed
)

".venv\Scripts\python.exe" scripts\run_fullstack.py %*
set "EXIT_CODE=%ERRORLEVEL%"
popd
if not "%EXIT_CODE%"=="0" pause
exit /b %EXIT_CODE%

:failed
set "EXIT_CODE=%ERRORLEVEL%"
popd
pause
exit /b %EXIT_CODE%

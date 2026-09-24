@echo off
setlocal
pushd "%~dp0.." || exit /b 1
set "PYTHONUTF8=1"
if exist ".venv\Scripts\python.exe" (
    ".venv\Scripts\python.exe" scripts\stop_fullstack.py
) else (
    python scripts\stop_fullstack.py
)
set "EXIT_CODE=%ERRORLEVEL%"
popd
if not "%EXIT_CODE%"=="0" pause
exit /b %EXIT_CODE%

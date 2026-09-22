@echo off
cd /d "%~dp0"
set PYTHONUTF8=1
if exist ".venv\Scripts\python.exe" (
    ".venv\Scripts\python.exe" run_fullstack.py %*
) else (
    python run_fullstack.py %*
)
if errorlevel 1 pause

@echo off
setlocal
pushd "%~dp0.." || exit /b 1

if not exist ".venv\Scripts\python.exe" (
    where python >nul 2>&1
    if errorlevel 1 goto missing_python
    python -m venv .venv
    if errorlevel 1 goto failed
)

".venv\Scripts\python.exe" -m pip install -e "backend[dev]"
if errorlevel 1 goto failed
where npm.cmd >nul 2>&1
if errorlevel 1 goto missing_node
pushd frontend || goto failed
call npm.cmd ci
set "EXIT_CODE=%ERRORLEVEL%"
popd
if not "%EXIT_CODE%"=="0" goto failed

echo Setup complete.
popd
exit /b 0

:missing_python
echo Python 3.12 or newer is required.
goto failed

:missing_node
echo Node.js and npm are required.
goto failed

:failed
echo Setup failed. Check Python, Node.js and network access.
popd
exit /b 1

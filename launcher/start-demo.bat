@echo off
call "%~dp0run.bat" --demo --host 0.0.0.0 %*
exit /b %ERRORLEVEL%

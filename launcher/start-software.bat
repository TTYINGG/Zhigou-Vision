@echo off
call "%~dp0run.bat" --host 0.0.0.0 %*
exit /b %ERRORLEVEL%

@echo off
rem Keep COM5 last so extra command-line arguments cannot replace the hardware port.
call "%~dp0run.bat" --hardware --host 0.0.0.0 %* --serial-port COM5
exit /b %ERRORLEVEL%

@echo off
cd /d "%~dp0"
echo Open http://127.0.0.1:5001/demo after the server starts.
".venv\Scripts\python.exe" run_demo.py --port 5001
pause

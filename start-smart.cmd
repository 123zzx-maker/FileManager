@echo off
setlocal
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" python -m venv .venv
if errorlevel 1 goto failed
if exist ".venv\smart-ready" goto run
".venv\Scripts\python.exe" -m pip install -r requirements.txt
if errorlevel 1 goto failed
echo ready > ".venv\smart-ready"
:run
".venv\Scripts\python.exe" bin\filemanager.py
if errorlevel 1 goto failed
exit /b 0
:failed
echo Setup or startup failed. Check Python and the error above.
pause
exit /b 1

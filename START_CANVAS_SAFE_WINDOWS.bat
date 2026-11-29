@echo off
setlocal
cd /d "%~dp0"
call PY312_RUN.bat python312_setup.py ensure
if errorlevel 1 goto :fail
set "HUNGPV_CANVAS_SAFE_MODE=1"
".venv\Scripts\python.exe" -m app.main
if errorlevel 1 goto :fail
pause
exit /b 0
:fail
echo Stopped. See error above.
pause
exit /b 1

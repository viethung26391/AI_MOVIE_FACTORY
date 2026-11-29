@echo off
setlocal
cd /d "%~dp0"
call PY312_RUN.bat python312_setup.py ensure
if errorlevel 1 goto :fail
".venv\Scripts\python.exe" -m pip install pytest
if errorlevel 1 goto :fail
".venv\Scripts\python.exe" -m pytest -q tests
if errorlevel 1 goto :fail
pause
exit /b 0
:fail
echo Stopped. See error above.
pause
exit /b 1

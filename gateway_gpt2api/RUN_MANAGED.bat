@echo off
setlocal
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" goto fail
".venv\Scripts\python.exe" service.py
if errorlevel 1 goto fail
exit /b 0
:fail
echo Managed gateway stopped or failed. Check if Studio already started it.
pause
exit /b 1

@echo off
setlocal
cd /d "%~dp0"
python -I tools\export_handoff.py PROGRESS
if errorlevel 1 exit /b 1
echo Progress export complete.

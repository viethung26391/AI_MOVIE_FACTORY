@echo off
setlocal
cd /d "%~dp0"
python -I tools\export_handoff.py FULL_HANDOFF
if errorlevel 1 exit /b 1
echo Full handoff export complete.

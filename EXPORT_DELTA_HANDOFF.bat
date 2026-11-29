@echo off
setlocal
cd /d "%~dp0"
python -I tools\export_handoff.py DELTA_HANDOFF
if errorlevel 1 exit /b 1
echo Delta handoff export complete.

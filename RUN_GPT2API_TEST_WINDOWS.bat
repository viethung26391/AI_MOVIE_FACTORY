@echo off
setlocal
cd /d "%~dp0gateway_gpt2api"
if not exist ".venv\Scripts\python.exe" (echo Run SETUP_GPT2API_WINDOWS.bat first. & pause & exit /b 1)
".venv\Scripts\python.exe" -c "import sys,struct;assert sys.version_info[:2]==(3,12) and struct.calcsize('P')==8"
if errorlevel 1 (pause & exit /b 1)
".venv\Scripts\python.exe" -m unittest -v test_gateway_hf10
set "RC=%ERRORLEVEL%"
pause
exit /b %RC%

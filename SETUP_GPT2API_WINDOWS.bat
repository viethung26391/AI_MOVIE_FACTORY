@echo off
setlocal
cd /d "%~dp0"
if not exist "gateway_gpt2api\service.py" goto fail
if not exist "gateway_gpt2api\.venv\Scripts\python.exe" (
  call PY312_RUN.bat -m venv "%~dp0gateway_gpt2api\.venv"
  if errorlevel 1 goto fail
)
"gateway_gpt2api\.venv\Scripts\python.exe" -c "import sys,struct;assert sys.version_info[:2]==(3,12) and struct.calcsize('P')==8"
if errorlevel 1 goto fail
"gateway_gpt2api\.venv\Scripts\python.exe" -m pip install -r "gateway_gpt2api\requirements.txt"
if errorlevel 1 goto fail
"gateway_gpt2api\.venv\Scripts\python.exe" -c "import jwt,cryptography"
if errorlevel 1 goto fail
echo GPT2API environment ready. Start Movie Studio normally. No separate GPT2API GUI needed.
pause
exit /b 0
:fail
echo GPT2API setup failed. Check Python 3.12 x64 and internet. No account or Muse data modified.
pause
exit /b 1

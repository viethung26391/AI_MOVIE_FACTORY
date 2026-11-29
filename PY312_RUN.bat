@echo off
setlocal
cd /d "%~dp0"
py -3.12 -c "import sys,struct;raise SystemExit(0 if sys.version_info[:2]==(3,12) and struct.calcsize('P')==8 else 1)" >nul 2>nul
if not errorlevel 1 (
  py -3.12 %*
  exit /b
)
python -c "import sys,struct;raise SystemExit(0 if sys.version_info[:2]==(3,12) and struct.calcsize('P')==8 else 1)" >nul 2>nul
if not errorlevel 1 (
  python %*
  exit /b
)
echo Python 3.12 x64 not found. Install it from python.org. No changes.
exit /b 1

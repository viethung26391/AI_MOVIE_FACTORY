@echo off
setlocal
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" goto :fail
".venv\Scripts\python.exe" -c "import sys,struct; assert sys.version_info[:2]==(3,12) and struct.calcsize('P')==8; import PySide6"
if errorlevel 1 goto :fail
set "QT_QPA_PLATFORM=offscreen"
".venv\Scripts\python.exe" -m app.canvas3_smoke
if errorlevel 1 goto :fail
echo Canvas HF04 inspector test passed. Production data unchanged.
pause
exit /b 0
:fail
echo STOP: Canvas HF04 inspector GUI test failed. Send the traceback. No production data used.
pause
exit /b 1

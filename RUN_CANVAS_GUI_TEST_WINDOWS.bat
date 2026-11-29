@echo off
setlocal
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" goto :fail
".venv\Scripts\python.exe" -c "import sys,struct;assert sys.version_info[:2]==(3,12) and struct.calcsize('P')==8;import PySide6,pytest"
if errorlevel 1 goto :fail
set "QT_QPA_PLATFORM=offscreen"
set "HUNGPV_CANVAS_TEST_SCREENSHOT=%~dp0CANVAS_GUI_TEST_SAMPLE.png"
".venv\Scripts\python.exe" -m pytest -q tests/test_canvas2_gui_optional.py
if errorlevel 1 goto :fail
echo Test done. Screenshot if passed: CANVAS_GUI_TEST_SAMPLE.png
pause
exit /b 0
:fail
echo STOP: GUI test not passed or pytest/PySide6 missing. No production data changed.
echo If pytest is missing, run RUN_TESTS_WINDOWS.bat first.
pause
exit /b 1

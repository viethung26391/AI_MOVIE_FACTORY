@echo off
setlocal
cd /d "%~dp0"
call PY312_RUN.bat python312_setup.py ensure
if errorlevel 1 goto :fail
".venv\Scripts\python.exe" -m pip install "pyinstaller>=6,<7"
if errorlevel 1 goto :fail
".venv\Scripts\python.exe" -m PyInstaller --noconfirm --clean --windowed --name HungPV_Movie_Studio --collect-all PySide6 --add-data "workflows;workflows" launch.py
if errorlevel 1 goto :fail
echo EXE created at dist\HungPV_Movie_Studio\HungPV_Movie_Studio.exe
if errorlevel 1 goto :fail
pause
exit /b 0
:fail
echo Stopped. See error above.
pause
exit /b 1

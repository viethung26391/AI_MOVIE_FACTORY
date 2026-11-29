@echo off
setlocal
cd /d "%~dp0"
call PY312_RUN.bat python312_setup.py recover
set "RC=%ERRORLEVEL%"
pause
exit /b %RC%

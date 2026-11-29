@echo off
setlocal
cd /d "%~dp0"
call PY312_RUN.bat python312_setup.py restore-gateway
set "RC=%ERRORLEVEL%"
pause
exit /b %RC%

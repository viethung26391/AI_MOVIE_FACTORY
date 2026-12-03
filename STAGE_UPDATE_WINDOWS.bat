@echo off
setlocal
cd /d "%~dp0"
call PY312_RUN.bat -m tools.smart_update
exit /b %errorlevel%

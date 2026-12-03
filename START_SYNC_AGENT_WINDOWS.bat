@echo off
setlocal
cd /d "%~dp0"
call PY312_RUN.bat -m tools.sync_agent run %*
exit /b %errorlevel%

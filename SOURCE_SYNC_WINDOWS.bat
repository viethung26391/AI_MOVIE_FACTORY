@echo off
setlocal
cd /d "%~dp0"
call PY312_RUN.bat -m tools.source_sync %*
exit /b %errorlevel%

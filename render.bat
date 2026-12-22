@echo off
setlocal
cd /d "%~dp0"
set "PYTHONPATH=%~dp0"
py -m src.cli %*
pause

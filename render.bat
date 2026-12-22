@echo off
setlocal
set "PYTHONPATH=%~dp0"
py -m src.cli %*
pause

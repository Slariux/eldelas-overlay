@echo off
setlocal
cd /d "%~dp0"
set "PYTHONPATH=%~dp0programa"

if not "%~1"=="" goto consola

where pyw >nul 2>&1
if not errorlevel 1 (
    start "" pyw -m src.abrir_sin_consola
    exit /b 0
)

where pythonw >nul 2>&1
if not errorlevel 1 (
    start "" pythonw -m src.abrir_sin_consola
    exit /b 0
)

start "eldelas overlay" /min cmd /d /c "py -m src.cli & if errorlevel 1 pause"
exit /b 0

:consola
py -m src.cli %*
pause

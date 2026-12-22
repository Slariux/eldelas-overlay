@echo off
cd /d "%~dp0"
py -m pip install -r requirements.txt
if errorlevel 1 (
  echo Fallo la instalacion de paquetes.
  pause
  exit /b 1
)
py -m playwright install chromium
if errorlevel 1 (
  echo Fallo la instalacion de Chromium.
  pause
  exit /b 1
)
pause

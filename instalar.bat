@echo off
cd /d "%~dp0"
py -m pip install -r programa\requirements.txt
if errorlevel 1 (
  echo Fallo la instalacion de paquetes.
  pause
  exit /b 1
)
py -m pip install customtkinter==6.0.0 pillow==13.0.0
if errorlevel 1 (
  echo Fallo la instalacion de CustomTkinter.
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

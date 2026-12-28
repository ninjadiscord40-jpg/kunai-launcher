@echo off
chcp 65001 >nul
setlocal
cd /d "%~dp0"

rem NVAPI custom resolutions need administrator: relaunch elevated if we are not.
net session >nul 2>nul
if errorlevel 1 (
  echo Asking for administrator rights ...
  powershell -NoProfile -ExecutionPolicy Bypass -Command "Start-Process -FilePath '%~f0' -Verb RunAs"
  exit /b
)

set "PY="
py -3 -V >nul 2>nul
if not errorlevel 1 set "PY=py -3"
if not defined PY (
  python -V >nul 2>nul
  if not errorlevel 1 set "PY=python"
)
if not defined PY (
  echo Python not found.
  echo Install Python 3 from python.org and tick "Add python.exe to PATH".
  pause
  exit /b 1
)
%PY% kunai_launcher.py --debug
pause

@echo off
chcp 65001 >nul
setlocal
cd /d "%~dp0"

rem Find a real Python. On the cyber stations 'python' is the Microsoft Store stub,
rem so 'py' is tried first and 'python' only as a fallback.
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
  echo If typing python opens the Microsoft Store, use py instead.
  pause
  exit /b 1
)
echo Using Python: %PY%
echo.

%PY% -m pip install --upgrade pyinstaller
if errorlevel 1 goto failed

set ICON=
if exist assets\icon.ico set ICON=--icon assets\icon.ico

rem --uac-admin: the exe always asks for administrator, which NVAPI custom resolutions need.
rem Explicit hidden imports: a lazy import inside a function or a thread is invisible
rem to PyInstaller's analysis, and the built exe then fails at runtime with
rem FileNotFoundError on base_library.zip the first time it makes an HTTPS request.
%PY% -m PyInstaller --noconsole --onefile --clean --uac-admin --name KunaiLauncher %ICON% --add-data "assets;assets" --hidden-import ssl --hidden-import _ssl --hidden-import http.client --hidden-import email --hidden-import email.utils --hidden-import email.parser --hidden-import urllib.request --hidden-import urllib.error --hidden-import socket --collect-submodules email kunai_launcher.py
if errorlevel 1 goto failed

rem The launcher looks for assets next to the exe, so put them in dist too.
if exist "assets" (
  xcopy "assets" "dist\assets" /E /I /Y >nul
  if errorlevel 1 (
    echo Assets copy failed - copy the assets folder into dist by hand.
  ) else (
    echo Assets copied to dist\assets.
  )
) else (
  echo No assets folder - the launcher will use the plain dark theme.
)

rem adb.exe and its two DLLs live in tools; copy them next to the exe too.
if exist "tools" (
  xcopy "tools" "dist\tools" /E /I /Y >nul
  if errorlevel 1 (
    echo Tools copy failed - copy the tools folder into dist by hand.
  ) else (
    echo Tools copied to dist\tools.
  )
) else (
  echo No tools folder - adb is not shipped; the launcher will report it as missing.
)

echo.
echo Done. The exe is in the dist folder.
echo The assets folder is copied into dist automatically.
echo The tools folder is copied into dist automatically.
echo key.txt and the settings folder are created on first run.
goto end

:failed
echo.
echo Build failed. Read the messages above.

:end
pause

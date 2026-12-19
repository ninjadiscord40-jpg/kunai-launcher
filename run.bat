@echo off
REM Test from the local files (no GitHub, no updates).
cd /d "%~dp0"
py -m pip install -q -r requirements.txt
start "" pyw "%~dp0bootstrap.py"

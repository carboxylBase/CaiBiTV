@echo off
setlocal
cd /d "%~dp0"
if not exist "work\" mkdir "work"
if not exist ".venv\Scripts\pythonw.exe" (
    echo Missing .venv\Scripts\pythonw.exe. See README.md.>>"work\serve.log"
    exit /b 1
)
set PYTHONUTF8=1
start "" "%~dp0.venv\Scripts\pythonw.exe" "%~dp0serve.py" %*

@echo off
setlocal EnableExtensions DisableDelayedExpansion
set "PYLAUNCHER_ALLOW_INSTALL="
set "PYTHON_MANAGER_AUTOMATIC_INSTALL=0"
set "result=1"
pushd "%~dp0" || goto finish
echo CaiBiTV - Windows setup
if not exist "scripts\setup.py" (
    echo Missing scripts\setup.py. Extract the entire project first.
    goto done
)
py -3.12 -I -B -c "import sys; sys.exit(sys.version_info[:2] != (3,12) or sys.maxsize < 2**32)" >nul 2>&1
if not errorlevel 1 goto launcher
python -I -B -c "import sys; sys.exit(sys.version_info[:2] != (3,12) or sys.maxsize < 2**32)" >nul 2>&1
if errorlevel 1 (
    echo Install 64-bit Python 3.12 from https://www.python.org/downloads/windows/
    echo Enable the Python launcher or add Python to PATH, then rerun setup.cmd.
    goto done
)
python -I -B -X utf8 "scripts\setup.py"
set "result=%errorlevel%"
goto done
:launcher
py -3.12 -I -B -X utf8 "scripts\setup.py"
set "result=%errorlevel%"
:done
popd
:finish
if not "%result%"=="0" echo Setup did not complete. See the messages above.
if /i not "%~1"=="--no-pause" pause
exit /b %result%

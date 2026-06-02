@echo off
cd /d "%~dp0"

set "PY=%LOCALAPPDATA%\Python\pythoncore-3.14-64\python.exe"
if not exist "%PY%" set "PY=python"

REM Quick syntax check so we don't fail silently
"%PY%" -c "import py_compile; py_compile.compile('app/main.py', doraise=True)" 2>nul
if errorlevel 1 (
    echo App failed to load. Running with visible errors:
    "%PY%" app\main.py
    pause
    exit /b 1
)

start "" "%PY%" "%~dp0app\main.py"

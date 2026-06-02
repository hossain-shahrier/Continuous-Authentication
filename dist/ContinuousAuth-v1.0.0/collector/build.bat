@echo off
cd /d "%~dp0"

set "GPP=g++"
where g++ >nul 2>&1
if errorlevel 1 (
    for /d %%D in ("%LOCALAPPDATA%\Microsoft\WinGet\Packages\BrechtSanders.WinLibs*") do (
        if exist "%%D\mingw64\bin\g++.exe" set "GPP=%%D\mingw64\bin\g++.exe"
    )
)

echo Using compiler: %GPP%
"%GPP%" main.cpp -o collector.exe -luser32 -O2
if %ERRORLEVEL% neq 0 (
    echo.
    echo Build failed. Install MinGW via: winget install BrechtSanders.WinLibs.POSIX.UCRT
    echo Then open a NEW terminal and run build.bat again.
    exit /b %ERRORLEVEL%
)
echo Built collector.exe

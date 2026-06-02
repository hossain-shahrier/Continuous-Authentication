@echo off
cd /d "%~dp0"

for /d %%D in ("%LOCALAPPDATA%\Microsoft\WinGet\Packages\BrechtSanders.WinLibs*") do (
    if exist "%%D\mingw64\bin" set "PATH=%%D\mingw64\bin;%PATH%"
)

collector.exe

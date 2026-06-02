# Create Start Menu shortcut for Continuous Auth desktop app.

$ErrorActionPreference = "Stop"
$ProjectRoot = Split-Path -Parent $PSScriptRoot
$MainPy = Join-Path $ProjectRoot "app\main.py"

# Prefer Python install that has project dependencies (pip target)
$pythonw = Join-Path $env:LOCALAPPDATA "Python\pythoncore-3.14-64\pythonw.exe"
if (-not (Test-Path $pythonw)) {
    $pythonw = (Get-Command pythonw -ErrorAction SilentlyContinue).Source
}
if (-not $pythonw) {
    $py = (Get-Command python -ErrorAction Stop).Source
    $pythonw = Join-Path (Split-Path $py) "pythonw.exe"
}

$WshShell = New-Object -ComObject WScript.Shell
$StartMenu = [Environment]::GetFolderPath("Programs")
$ShortcutDir = Join-Path $StartMenu "Continuous Auth"
New-Item -ItemType Directory -Force -Path $ShortcutDir | Out-Null
$Link = $WshShell.CreateShortcut((Join-Path $ShortcutDir "Continuous Auth.lnk"))
$Link.TargetPath = $pythonw
$Link.Arguments = "`"$MainPy`""
$Link.WorkingDirectory = $ProjectRoot
$Link.Description = "Continuous Keystroke Dynamics Authenticator"
$Link.Save()

$Desktop = [Environment]::GetFolderPath("Desktop")
$DeskLink = $WshShell.CreateShortcut((Join-Path $Desktop "Continuous Auth.lnk"))
$DeskLink.TargetPath = $pythonw
$DeskLink.Arguments = "`"$MainPy`""
$DeskLink.WorkingDirectory = $ProjectRoot
$DeskLink.Save()

Write-Host "Shortcuts created (pythonw: $pythonw):"
Write-Host "  $ShortcutDir\Continuous Auth.lnk"
Write-Host "  $Desktop\Continuous Auth.lnk"
Write-Host ""
Write-Host "The app runs in the SYSTEM TRAY only (near the clock)."

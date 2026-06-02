# Start background auth now (without waiting for next logon).

$ProjectRoot = Split-Path -Parent $PSScriptRoot
$Launcher = Join-Path $ProjectRoot "engine\background_service.py"
$pythonw = (Get-Command pythonw -ErrorAction SilentlyContinue).Source
if (-not $pythonw) {
    $pythonw = (Get-Command python).Source
}

Start-Process -FilePath $pythonw -ArgumentList "`"$Launcher`"" -WorkingDirectory (Join-Path $ProjectRoot "engine") -WindowStyle Hidden
Write-Host "Background service started (no window)."
Write-Host "Log: $env:LOCALAPPDATA\ContinuousAuth\service.log"

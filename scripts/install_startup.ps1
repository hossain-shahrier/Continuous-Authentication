# Register Continuous Auth to start at Windows logon (current user).
# Run once in PowerShell:  .\scripts\install_startup.ps1

$ErrorActionPreference = "Stop"
$ProjectRoot = Split-Path -Parent $PSScriptRoot
$Launcher = Join-Path $ProjectRoot "engine\background_service.py"
$TaskName = "ContinuousKeystrokeAuth"

$pythonw = (Get-Command pythonw -ErrorAction SilentlyContinue).Source
if (-not $pythonw) {
    $pythonw = (Get-Command python -ErrorAction Stop).Source -replace "python.exe", "pythonw.exe"
    if (-not (Test-Path $pythonw)) {
        Write-Host "pythonw.exe not found. Install Python with py launcher or add to PATH."
        exit 1
    }
}

if (-not (Test-Path "$ProjectRoot\collector\collector.exe")) {
    Write-Host "Build collector first:  cd collector ; .\build.bat"
    exit 1
}

$artifacts = Join-Path $ProjectRoot "artifacts\model.pt"
if (-not (Test-Path $artifacts)) {
    Write-Warning "No enrollment found. After install, run enroll.py once (see README)."
}

$action = New-ScheduledTaskAction `
    -Execute $pythonw `
    -Argument "`"$Launcher`"" `
    -WorkingDirectory (Join-Path $ProjectRoot "engine")

$trigger = New-ScheduledTaskTrigger -AtLogOn -User $env:USERNAME

$settings = New-ScheduledTaskSettingsSet `
    -AllowStartIfOnBatteries `
    -DontStopIfGoingOnBatteries `
    -StartWhenAvailable `
    -RestartCount 3 `
    -RestartInterval (New-TimeSpan -Minutes 1)

Register-ScheduledTask `
    -TaskName $TaskName `
    -Action $action `
    -Trigger $trigger `
    -Settings $settings `
    -Description "Continuous keystroke dynamics authentication" `
    -Force | Out-Null

Write-Host "Installed scheduled task: $TaskName"
Write-Host "  Runs at logon for user: $env:USERNAME"
Write-Host "  Launcher: $Launcher"
Write-Host ""
Write-Host "Start now (optional):  Start-ScheduledTask -TaskName $TaskName"
Write-Host "Remove later:          .\scripts\uninstall_startup.ps1"
Write-Host "Logs:                  $env:LOCALAPPDATA\ContinuousAuth\service.log"

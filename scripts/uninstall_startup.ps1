# Remove logon scheduled task and stop background processes.

$TaskName = "ContinuousKeystrokeAuth"
Unregister-ScheduledTask -TaskName $TaskName -Confirm:$false -ErrorAction SilentlyContinue
Write-Host "Removed scheduled task (if it existed): $TaskName"

& "$PSScriptRoot\stop_background.ps1"

# Stop background collector, inference, and supervisor.

$state = Join-Path $env:LOCALAPPDATA "ContinuousAuth"
foreach ($name in @("collector.pid", "inference.pid", "supervisor.pid")) {
    $path = Join-Path $state $name
    if (Test-Path $path) {
        $procId = Get-Content $path -ErrorAction SilentlyContinue
        if ($procId) {
            Stop-Process -Id $procId -Force -ErrorAction SilentlyContinue
            Write-Host "Stopped pid $procId ($name)"
        }
    }
}

Get-Process -Name "collector" -ErrorAction SilentlyContinue | Stop-Process -Force
Get-CimInstance Win32_Process -Filter "Name='python.exe' OR Name='pythonw.exe'" -ErrorAction SilentlyContinue |
    Where-Object { $_.CommandLine -like "*background_service*" -or $_.CommandLine -like "*inference.py*" } |
    ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }

foreach ($lockName in @("service.lock", "app.lock")) {
    $lockPath = Join-Path $state $lockName
    if (Test-Path $lockPath) {
        Remove-Item $lockPath -Force -ErrorAction SilentlyContinue
    }
}

Write-Host "Background service stopped."

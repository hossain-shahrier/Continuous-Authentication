param(
    [string]$Version = ""
)

$ErrorActionPreference = "Stop"

$root = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
Set-Location $root

if (-not $Version) {
    $Version = Get-Date -Format "yyyy.MM.dd-HHmm"
}

$packageName = "ContinuousAuth-$Version"
$distRoot = Join-Path $root "dist"
$stageDir = Join-Path $distRoot $packageName
$zipPath = Join-Path $distRoot "$packageName.zip"

Write-Host "== Continuous Auth release build =="
Write-Host "Root: $root"
Write-Host "Version: $Version"

if (Test-Path $stageDir) {
    Remove-Item $stageDir -Recurse -Force
}
if (Test-Path $zipPath) {
    Remove-Item $zipPath -Force
}
New-Item -ItemType Directory -Force -Path $stageDir | Out-Null

Write-Host "`n[1/6] Stopping running monitor/collector (if any)..."
$stopScript = Join-Path $root "scripts\stop_background.ps1"
if (Test-Path $stopScript) {
    try {
        & powershell -NoProfile -ExecutionPolicy Bypass -File $stopScript | Out-Null
    } catch {
        Write-Host "Warning: stop_background.ps1 failed, continuing..."
    }
}
try {
    Get-Process -Name "collector" -ErrorAction SilentlyContinue | Stop-Process -Force -ErrorAction SilentlyContinue
} catch {
}
Start-Sleep -Milliseconds 600

Write-Host "`n[2/7] Building collector..."
& (Join-Path $root "collector\build.bat")
if ($LASTEXITCODE -ne 0) {
    throw "collector\build.bat failed (collector.exe may still be locked by another process)"
}

Write-Host "`n[3/7] Installing Python dependencies..."
python -m pip install -r (Join-Path $root "requirements.txt")
if ($LASTEXITCODE -ne 0) {
    throw "pip install failed"
}

Write-Host "`n[4/7] Syntax check..."
python -m py_compile `
    "app/main.py" `
    "app/main_window.py" `
    "app/wizard.py" `
    "engine/inference.py" `
    "engine/background_service.py"
if ($LASTEXITCODE -ne 0) {
    throw "py_compile failed"
}

Write-Host "`n[5/7] Copying release files..."
$foldersToCopy = @("app", "engine", "collector", "scripts")
foreach ($folder in $foldersToCopy) {
    Copy-Item -Path (Join-Path $root $folder) -Destination (Join-Path $stageDir $folder) -Recurse -Force
}

$filesToCopy = @(
    "Launch Continuous Auth.bat",
    "requirements.txt",
    "README.md"
)
foreach ($file in $filesToCopy) {
    Copy-Item -Path (Join-Path $root $file) -Destination (Join-Path $stageDir $file) -Force
}

Write-Host "`n[6/7] Cleaning non-release files..."
Get-ChildItem -Path $stageDir -Recurse -Directory -Filter "__pycache__" | Remove-Item -Recurse -Force
Get-ChildItem -Path $stageDir -Recurse -File -Include "*.pyc", "*.pyo" | Remove-Item -Force

$releaseNotes = @"
Continuous Auth release package: $packageName

Quick install:
1) Install Python 3.10+ on target machine
2) Open PowerShell in this folder
3) Run: pip install -r requirements.txt
4) Run: collector\build.bat
5) Run: Launch Continuous Auth.bat

Optional:
- scripts\create_shortcut.ps1
- scripts\install_startup.ps1
"@
Set-Content -Path (Join-Path $stageDir "RELEASE_NOTES.txt") -Value $releaseNotes -Encoding UTF8

Write-Host "`n[7/7] Creating zip artifact..."
Compress-Archive -Path (Join-Path $stageDir "*") -DestinationPath $zipPath -Force

Write-Host "`nRelease ready:"
Write-Host "  Folder: $stageDir"
Write-Host "  Zip:    $zipPath"

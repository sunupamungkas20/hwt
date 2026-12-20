param(
    [switch]$SkipInstall
)

$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot

if (-not $SkipInstall) {
    Write-Host "Installing desktop requirements..." -ForegroundColor Cyan
    python -m pip install -r requirements-desktop.txt
}

Write-Host "Building Handwrite Studio..." -ForegroundColor Cyan
python -m PyInstaller --noconfirm --clean hwt_studio.spec

$exe = Join-Path $PSScriptRoot "dist\HandwriteStudio\HandwriteStudio.exe"
if (-not (Test-Path $exe)) {
    throw "Build finished without producing $exe"
}

Write-Host ""
Write-Host "Built: $exe" -ForegroundColor Green
Write-Host "The whole dist\HandwriteStudio folder is portable - copy it anywhere."

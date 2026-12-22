# RIZSHAH Windows build script (run on Basit's laptop, PowerShell).
# What it does, step by step:
#   1. Checks Python is available.
#   2. Creates a local virtual environment (.venv-build).
#   3. Installs PySide6 + PyInstaller + Pillow into it (free).
#   4. Runs the full test suite; stops if anything fails.
#   5. Builds dist\RIZSHAH\RIZSHAH.exe with PyInstaller.
# It does NOT publish anything and needs no API key or card.
# Usage (from the project folder):  .\packaging\build_windows.ps1
$ErrorActionPreference = "Stop"
Set-Location (Join-Path $PSScriptRoot "..")

Write-Host "== RIZSHAH Windows build ==" -ForegroundColor Cyan
python --version
if ($LASTEXITCODE -ne 0) {
    throw "Python not found. Install Python 3.11+ from python.org and tick 'Add python.exe to PATH'."
}

if (-not (Test-Path ".venv-build")) {
    python -m venv .venv-build
}
$py = ".\.venv-build\Scripts\python.exe"

& $py -m pip install --upgrade pip
& $py -m pip install "PySide6>=6.6" "PyInstaller>=6.0" "Pillow>=10.0"

Write-Host "== Running tests (build stops if these fail) ==" -ForegroundColor Cyan
& $py -m unittest discover -s tests
if ($LASTEXITCODE -ne 0) { throw "Tests failed; not building." }

Write-Host "== Building RIZSHAH.exe ==" -ForegroundColor Cyan
& $py -m PyInstaller packaging\RIZSHAH.spec --noconfirm
if ($LASTEXITCODE -ne 0) { throw "PyInstaller build failed." }

Write-Host ""
Write-Host "DONE. Your app is here:" -ForegroundColor Green
Write-Host "  dist\RIZSHAH\RIZSHAH.exe"
Write-Host "Keep the whole dist\RIZSHAH folder together (the .exe needs its files)."
Write-Host "First launch may show a Windows SmartScreen warning because the"
Write-Host "build is unsigned: choose 'More info' -> 'Run anyway' only if you"
Write-Host "built it yourself from this source."

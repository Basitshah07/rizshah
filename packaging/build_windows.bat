@echo off
REM RIZSHAH Windows build (double-click friendly wrapper).
REM Runs the PowerShell build script next to this file.
cd /d "%~dp0.."
powershell -ExecutionPolicy Bypass -File "packaging\build_windows.ps1"
echo.
pause

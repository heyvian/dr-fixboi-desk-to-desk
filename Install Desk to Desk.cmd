@echo off
setlocal
if not exist "%~dp0python\python.exe" (
    echo Extract the entire Desk to Desk Windows ZIP, then run this file again.
    pause
    exit /b 1
)
"%~dp0python\python.exe" "%~dp0install_vian.py"
if errorlevel 1 pause

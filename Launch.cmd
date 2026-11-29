@echo off
setlocal
if exist "%~dp0python\pythonw.exe" (
    start "" "%~dp0python\pythonw.exe" "%~dp0drive_link.py"
    exit /b
)
where py >nul 2>nul
if errorlevel 1 (
    echo Use the complete Desk to Desk ZIP, or install Python 3.12 or newer with Tk.
    pause
    exit /b 1
)
py -3 "%~dp0drive_link.py"
if errorlevel 1 pause

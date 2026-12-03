@echo off
rem Double-click to start MLO Studio (no console window when pythonw is available).
cd /d "%~dp0"
where pythonw >nul 2>nul
if %errorlevel%==0 (
    start "" pythonw "%~dp0run.py" %*
) else (
    python "%~dp0run.py" %*
    if errorlevel 1 pause
)

@echo off
setlocal

rem ============================================================
rem  Remielle Assistant launcher
rem  Double-click to run: elevation -> env check -> main window
rem  Same entry as debug.bat option 8.
rem  Keep this file ASCII-only: cmd parses .bat by the active code
rem  page, and any non-ASCII byte can tear the line apart.
rem ============================================================

cd /d "%~dp0"

rem ---- 1. Administrator is required: window capture and input injection ----
net session >nul 2>&1
if %errorlevel% neq 0 (
    echo Requesting administrator privileges...
    powershell -NoProfile -Command "Start-Process -FilePath '%~dpnx0' -Verb RunAs"
    exit /b
)

rem ---- 2. Do not put the project under a path with non-ASCII characters ----
powershell -NoProfile -Command "if ('%~dp0' -match '[^\x00-\x7F]') { exit 1 } else { exit 0 }"
if %errorlevel% equ 1 echo [WARN] project path contains non-ASCII characters, model loading may fail

rem ---- 3. Virtual environment ----
if not exist ".venv\Scripts\python.exe" (
    echo .venv not found, installing dependencies...
    where uv >nul 2>&1
    if errorlevel 1 (
        echo [ERROR] uv is not installed: https://docs.astral.sh/uv/
        echo         or create the venv manually: python -m venv .venv
        pause
        exit /b 1
    )
    uv sync
    if errorlevel 1 (
        echo [ERROR] dependency installation failed, check your network
        pause
        exit /b 1
    )
)

rem ---- 4. Launch ----
echo Starting Remielle Assistant...
set "PYTHONPATH=%~dp0src"
".venv\Scripts\python.exe" "src\zzz_od\gui\app.py"

if errorlevel 1 (
    echo.
    echo ============================================================
    echo  Launch failed. Please copy the trace above.
    echo ============================================================
    pause
    exit /b 1
)

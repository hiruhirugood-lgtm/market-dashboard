@echo off
setlocal enabledelayedexpansion
chcp 65001 >nul
cd /d "%~dp0"

set "NO_PAUSE=0"
if /I "%~1"=="--no-pause" set "NO_PAUSE=1"

echo ========================================================
echo   MARKET DASHBOARD // DATA UPDATER
echo ========================================================

set "PY_CMD="
set "PY_ARGS="

rem 1) Try py launcher
where py >nul 2>&1
if %errorlevel%==0 (
    py -3 -c "import sys; print(sys.version)" >nul 2>&1
    if !errorlevel!==0 (
        set "PY_CMD=py"
        set "PY_ARGS=-3"
    )
)

rem 2) Try python in PATH (real check avoids Windows Store stub)
if not defined PY_CMD (
    where python >nul 2>&1
    if !errorlevel!==0 (
        python -c "import sys; print(sys.version)" >nul 2>&1
        if !errorlevel!==0 (
            set "PY_CMD=python"
            set "PY_ARGS="
        )
    )
)

rem 3) Try standard per-user Python installs
if not defined PY_CMD (
    for /d %%D in ("%LOCALAPPDATA%\Programs\Python\Python3*") do (
        if not defined PY_CMD if exist "%%~D\python.exe" (
            "%%~D\python.exe" -c "import sys; print(sys.version)" >nul 2>&1
            if !errorlevel!==0 (
                set "PY_CMD=%%~D\python.exe"
                set "PY_ARGS="
            )
        )
    )
)

if defined PY_CMD (
    echo [INFO] Python detected: "!PY_CMD!" !PY_ARGS!
    echo [INFO] Running update_data.py ...
    "!PY_CMD!" !PY_ARGS! "%~dp0update_data.py"
    set "EXIT_CODE=!errorlevel!"
) else (
    echo [INFO] Python is not installed on this PC.
    echo [TIP]  To use Python mode later, install Python 3 from https://www.python.org/downloads/
    echo        and run: pip install -r requirements.txt
    echo [INFO] Running built-in PowerShell fallback ^(update_data.ps1^) ...
    powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0update_data.ps1"
    set "EXIT_CODE=!errorlevel!"
)

echo.
if !EXIT_CODE!==0 (
    echo [DONE] market_data.js updated successfully.
    echo        Open or reload index.html in your browser to view the latest data.
) else (
    echo [ERROR] Update failed with exit code !EXIT_CODE!.
)

if "%NO_PAUSE%"=="0" pause
exit /b !EXIT_CODE!

@echo off
setlocal enabledelayedexpansion
title Local AI Coding Stack Manager

cd /d "%~dp0"

echo.
echo ============================================================================
echo   Local AI Coding Stack Manager - Easy Windows Launcher
echo ============================================================================
echo.

set "PY_CMD="

where py >nul 2>&1
if %errorlevel%==0 (
    py -3 -c "import sys; assert sys.version_info >= (3, 8)" >nul 2>&1
    if !errorlevel!==0 set "PY_CMD=py -3"
)

if not defined PY_CMD (
    where python >nul 2>&1
    if %errorlevel%==0 (
        python -c "import sys; assert sys.version_info >= (3, 8)" >nul 2>&1
        if !errorlevel!==0 set "PY_CMD=python"
    )
)

if not defined PY_CMD (
    where python3 >nul 2>&1
    if %errorlevel%==0 (
        python3 -c "import sys; assert sys.version_info >= (3, 8)" >nul 2>&1
        if !errorlevel!==0 set "PY_CMD=python3"
    )
)

if not defined PY_CMD (
    echo   Python 3.8+ is not installed on this PC yet.
    echo.
    where winget >nul 2>&1
    if %errorlevel%==0 (
        set /p "INST=  Would you like to install Python 3.12 automatically now? [Y/n]: "
        if /i "!INST!"=="" set "INST=Y"
        if /i "!INST!"=="Y" (
            echo.
            echo   Installing Python 3.12 via Windows Package Manager ^(winget^)...
            winget install --id Python.Python.3.12 -e --source winget
            echo.
            echo   Python installation finished!
            echo   Please close this window and double-click Start-AI-Stack-Manager.bat again.
            echo.
            pause
            exit /b 0
        )
    )
    echo   Please install Python 3 from: https://www.python.org/downloads/
    echo   ^(Tip: Check "Add python.exe to PATH" during installation.^)
    echo.
    pause
    exit /b 1
)

if not exist "%~dp0ai_stack_manager.py" (
    echo   [ERROR] ai_stack_manager.py was not found next to this launcher.
    echo   Please download and unzip the full Install-AI-Stack folder from GitHub:
    echo     https://github.com/weronedatabase-tech/Install-AI-Stack
    echo.
    pause
    exit /b 1
)

%PY_CMD% "%~dp0ai_stack_manager.py" %*
set "EXIT_CODE=%errorlevel%"

if not "%EXIT_CODE%"=="0" (
    echo.
    echo   The manager exited with code %EXIT_CODE%.
    pause
)
exit /b %EXIT_CODE%

@echo off
setlocal
chcp 65001 >nul
cd /d "%~dp0"

echo ========================================
echo          PixelWormLife Launcher
echo ========================================

set "PYTHON_CMD=python"
py -3.15 --version >nul 2>&1
if not errorlevel 1 (
    set "PYTHON_CMD=py -3.15"
) else (
    py -3.14 --version >nul 2>&1
    if not errorlevel 1 set "PYTHON_CMD=py -3.14"
)

if not exist ".venv\Scripts\python.exe" (
    echo [INFO] Creating project virtual environment...
    %PYTHON_CMD% -m venv .venv
    if errorlevel 1 goto :ERROR
)

set "VENV_PYTHON=%CD%\.venv\Scripts\python.exe"
"%VENV_PYTHON%" -c "import importlib.metadata as m; m.version('pygame-ce')" >nul 2>&1
if errorlevel 1 (
    echo [INFO] Installing pygame-ce dependencies...
    "%VENV_PYTHON%" -m pip uninstall -y pygame >nul 2>&1
    "%VENV_PYTHON%" -m pip install --upgrade pip
    if errorlevel 1 goto :ERROR
    "%VENV_PYTHON%" -m pip install -r requirements.txt
    if errorlevel 1 goto :ERROR
)

echo [INFO] Starting PixelWormLife...
"%VENV_PYTHON%" main.py
if errorlevel 1 goto :ERROR
exit /b 0

:ERROR
echo.
echo [ERROR] Launch failed. Check the Python installation and the messages above.
pause
exit /b 1

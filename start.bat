@echo off
rem Double-click this file to start DFT Research AI. The first start installs the packages.
setlocal
cd /d "%~dp0"

if exist ".venv\installed.txt" (
    fc /b requirements.txt ".venv\installed.txt" >nul 2>&1 && goto start
)
if not exist ".venv\Scripts\python.exe" (
    echo Creating the Python environment...
    py -3.13 -m venv .venv 2>nul || python -m venv .venv
)
if not exist ".venv\Scripts\python.exe" (
    echo.
    echo Python was not found. Install Python 3.13 from https://www.python.org/downloads/
    echo and start this file again.
    pause
    exit /b 1
)
echo Installing packages. The first time this can take 10 minutes or more. Do not close this window.
".venv\Scripts\python.exe" -m pip install --disable-pip-version-check -r requirements.txt -c constraints.txt
if errorlevel 1 (
    echo.
    echo The installation failed. Check your internet connection and the messages above.
    pause
    exit /b 1
)
copy /y requirements.txt ".venv\installed.txt" >nul

:start
echo Starting DFT Research AI. Close this window to stop it.
".venv\Scripts\python.exe" -m streamlit run app.py
if errorlevel 1 pause

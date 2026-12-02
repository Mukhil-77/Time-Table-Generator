@echo off
title Timetable Platform - setup
cd /d "%~dp0"
where python >nul 2>nul
if errorlevel 1 goto :nopython
if exist ".venv\Scripts\python.exe" goto :venvok
echo Creating virtual environment...
python -m venv .venv
if errorlevel 1 goto :fail
:venvok
call ".venv\Scripts\activate.bat"
if exist ".venv\.installed" goto :installed
echo Installing dependencies - first run only, this takes a few minutes...
python -m pip install --upgrade pip >nul
pip install -r requirements.txt
if errorlevel 1 goto :fail
echo ok> ".venv\.installed"
:installed
python scripts\setup_env.py
if exist "frontend\dist\index.html" goto :built
where npm >nul 2>nul
if errorlevel 1 goto :nonode
echo Building the web app...
pushd frontend
call npm install --no-audit --no-fund
call npm run build
popd
:built
if /i "%~1"=="quiet" exit /b 0
echo.
echo Setup complete. Next: seed.bat for sample data (optional), then run.bat.
pause
exit /b 0
:nonode
echo [WARNING] frontend\dist is missing and Node.js is not installed. Install Node 18+ from https://nodejs.org and run setup.bat again.
pause
exit /b 1
:nopython
echo [ERROR] Python 3.10 or newer is required. Get it from https://www.python.org/downloads/ and tick Add python.exe to PATH.
:fail
pause
exit /b 1

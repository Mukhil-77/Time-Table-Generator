@echo off
title Timetable Platform
cd /d "%~dp0"
call setup.bat quiet
if errorlevel 1 exit /b 1
call ".venv\Scripts\activate.bat"
python scripts\run_all.py
pause

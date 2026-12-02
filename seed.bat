@echo off
title Timetable Platform - load sample data
cd /d "%~dp0"
call setup.bat quiet
if errorlevel 1 exit /b 1
call ".venv\Scripts\activate.bat"
echo.
echo This loads sample data: 5 departments, 40 faculty, 90 subjects, 15 classes, 26 rooms and a timetable.
echo It REPLACES everything currently stored. Stop the app first if it is running.
echo   seed.bat --no-generate   insert data without generating the timetable
echo   seed.bat --clear         remove all data and start empty
echo.
choice /m "Continue"
if errorlevel 2 exit /b 0
python scripts\seed.py %*
pause

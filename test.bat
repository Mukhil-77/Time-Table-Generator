@echo off
cd /d "%~dp0"
call setup.bat quiet
call ".venv\Scripts\activate.bat"
python -m pytest tests -q
pause

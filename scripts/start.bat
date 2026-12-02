@echo off
rem Khoi dong BOKIN MV Studio (Windows)
cd /d "%~dp0..\backend"
start "" http://localhost:8000
.venv\Scripts\python.exe -m bokin.main
pause

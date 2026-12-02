@echo off
rem Khoi dong BOKIN MV Studio (Windows). Dong cua so nay de tat app.
cd /d "%~dp0..\backend"
start "" cmd /c "timeout /t 4 >nul & start http://localhost:8000"
.venv\Scripts\python.exe -m bokin.main
pause

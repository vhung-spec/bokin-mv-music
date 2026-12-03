@echo off
rem Khoi dong BOKIN MV Studio (Windows): worker (cua so rieng) + web. Dong cua so de tat.
cd /d "%~dp0..\backend"
set PYTHONUTF8=1
for /f %%e in ('.venv\Scripts\python.exe -c "from bokin.config import get_settings; print(get_settings().get(\"workers\", \"embedded\", default=True))"') do set EMB=%%e
if "%EMB%"=="False" start "BOKIN worker" .venv\Scripts\python.exe -m bokin.worker
start "" cmd /c "timeout /t 4 >nul & start http://localhost:8000"
.venv\Scripts\python.exe -m bokin.main
pause

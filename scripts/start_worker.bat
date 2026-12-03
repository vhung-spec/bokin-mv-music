@echo off
title BOKIN MV Studio - worker
rem Chi chay hang doi tac vu (tao anh/video, hat nhep, xuat MV). Khoi dong lai rieng duoc.
cd /d "%~dp0..\backend"
set PYTHONUTF8=1
.venv\Scripts\python.exe -m bokin.worker
pause

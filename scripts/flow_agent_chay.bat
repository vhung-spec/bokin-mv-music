@echo off
title BOKIN MV Studio - Trinh chay Google Flow
rem Chay nen: Chrome nam ngoai man hinh, nhan viec tu app va gui ket qua ve. Dong cua so nay de dung.
set "AG=%USERPROFILE%\BokinFlowAgent"
call "%AG%\cau_hinh.bat"
set PYTHONUTF8=1
"%AG%\venv\Scripts\python" "%~dp0..\tools\flow_agent\flow_agent.py" run --profile "%AG%\chrome-profile" --mode offscreen
pause

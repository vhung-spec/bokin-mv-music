@echo off
rem Mo Chrome (ho so rieng cua trinh chay) de dang nhap Google + mo Google Flow mot lan.
set "AG=%USERPROFILE%\BokinFlowAgent"
call "%AG%\cau_hinh.bat"
set PYTHONUTF8=1
"%AG%\venv\Scripts\python" "%~dp0..\tools\flow_agent\flow_agent.py" login --profile "%AG%\chrome-profile"
pause

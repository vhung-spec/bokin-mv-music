@echo off
rem BOKIN MV Studio - cai trinh chay Google Flow nen (mot lan). Can Python 3.10+ va Google Chrome.
setlocal
set "AG=%USERPROFILE%\BokinFlowAgent"
set "HERE=%~dp0.."
if not exist "%AG%" mkdir "%AG%"
set "PY=python"
where py >/dev/null 2>/dev/null && set "PY=py -3"
%PY% -m venv "%AG%\venv" || goto :err
"%AG%\venv\Scripts\python" -m pip install -q --upgrade pip
"%AG%\venv\Scripts\python" -m pip install -q -r "%HERE%\tools\flow_agent\requirements.txt" || goto :err
if not exist "%AG%\cau_hinh.bat" (
  > "%AG%\cau_hinh.bat" echo @rem Sua 2 dong duoi cho dung may chu BOKIN MV Studio
  >> "%AG%\cau_hinh.bat" echo set BOKIN_SERVER=http://IP-MAY-CHU:8000
  >> "%AG%\cau_hinh.bat" echo set BOKIN_FLOW_AGENT_TOKEN=DOI-THANH-MA-BI-MAT-GIONG-MAY-CHU
)
echo.
echo Da cai xong. Sua tep %AG%\cau_hinh.bat roi chay flow_agent_dang_nhap.bat
notepad "%AG%\cau_hinh.bat"
exit /b 0
:err
echo Loi khi cai dat. Kiem tra Python 3.10+ va ket noi mang.
pause
exit /b 1

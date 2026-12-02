# Cài BOKIN MV Studio trên Windows (PowerShell). Cần: Python 3.11+ và FFmpeg trong PATH.
#   winget install Python.Python.3.12
#   winget install Gyan.FFmpeg
$ErrorActionPreference = "Stop"
Set-Location (Join-Path $PSScriptRoot "..")
if (-not (Get-Command ffmpeg -ErrorAction SilentlyContinue)) { throw "Thiếu FFmpeg. Cài bằng: winget install Gyan.FFmpeg rồi mở lại PowerShell" }
if (-not (Get-Command ffprobe -ErrorAction SilentlyContinue)) { throw "Thiếu ffprobe (đi kèm FFmpeg)" }
$py = (Get-Command py -ErrorAction SilentlyContinue)
if ($py) { py -3 -m venv backend\.venv } else { python -m venv backend\.venv }
backend\.venv\Scripts\python.exe -m pip install --upgrade pip -q
backend\.venv\Scripts\python.exe -m pip install -r backend\requirements.txt -q
if (-not (Test-Path config.toml)) { Copy-Item config.example.toml config.toml }
if (-not (Test-Path frontend\dist\index.html)) {
  if (-not (Get-Command npm -ErrorAction SilentlyContinue)) { throw "Thiếu frontend\dist và không có Node.js để build giao diện" }
  Push-Location frontend; npm ci; npm run build; Pop-Location
}
Write-Host "Xong. Chạy scripts\start.bat rồi mở http://localhost:8000"

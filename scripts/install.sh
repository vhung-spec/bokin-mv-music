#!/usr/bin/env bash
# Cài BOKIN MV Studio trên Linux/macOS. Cần: Python 3.11+, FFmpeg/ffprobe. (Node chỉ cần nếu muốn build lại giao diện.)
set -euo pipefail
cd "$(dirname "$0")/.."
command -v ffmpeg >/dev/null || { echo "Thiếu FFmpeg. Ubuntu: sudo apt install ffmpeg"; exit 1; }
command -v ffprobe >/dev/null || { echo "Thiếu ffprobe (đi kèm FFmpeg)"; exit 1; }
PY=${PYTHON:-python3}
$PY -c 'import sys; assert sys.version_info >= (3, 11), "Cần Python 3.11+"'
$PY -m venv backend/.venv
backend/.venv/bin/pip install --upgrade pip -q
backend/.venv/bin/pip install -r backend/requirements.txt -q
[ -f config.toml ] || cp config.example.toml config.toml
if [ ! -f frontend/dist/index.html ]; then
  command -v npm >/dev/null || { echo "Thiếu frontend/dist và không có npm để build giao diện"; exit 1; }
  (cd frontend && npm ci && npm run build)
fi
echo "Xong. Chạy: bash scripts/start.sh  rồi mở http://<địa-chỉ-máy-chủ>:8000"

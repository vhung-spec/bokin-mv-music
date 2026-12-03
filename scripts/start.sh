#!/usr/bin/env bash
# Khởi động BOKIN MV Studio: giao diện + API (web) và hàng đợi tác vụ (worker) ở hai tiến trình riêng.
# Khởi động lại riêng web: scripts/start_web.sh — riêng worker: scripts/start_worker.sh (tác vụ đang chạy không mất).
set -euo pipefail
cd "$(dirname "$0")/../backend"
PY=.venv/bin/python
EMB=$($PY -c 'from bokin.config import get_settings; print(get_settings().get("workers", "embedded", default=True))')
if [ "$EMB" = "False" ]; then
  $PY -m bokin.worker &
  WPID=$!
  trap 'kill $WPID 2>/dev/null || true' EXIT INT TERM
  echo "Worker đang chạy (pid $WPID)"
fi
$PY -m bokin.main

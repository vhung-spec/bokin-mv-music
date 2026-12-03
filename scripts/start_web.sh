#!/usr/bin/env bash
# Chỉ chạy giao diện + API (khi worker chạy riêng, [workers] embedded = false). Khởi động lại được giữa lúc dựng.
set -euo pipefail
cd "$(dirname "$0")/../backend"
exec .venv/bin/python -m bokin.main

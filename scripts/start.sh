#!/usr/bin/env bash
# Khởi động BOKIN MV Studio (API + giao diện) theo cấu hình config.toml
set -euo pipefail
cd "$(dirname "$0")/../backend"
exec .venv/bin/python -m bokin.main

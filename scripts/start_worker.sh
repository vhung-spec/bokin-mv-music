#!/usr/bin/env bash
# Chỉ chạy hàng đợi tác vụ (tạo ảnh/video, hát nhép, xuất MV). Có thể chạy nhiều worker trên cùng thư mục dữ liệu.
set -euo pipefail
cd "$(dirname "$0")/../backend"
exec .venv/bin/python -m bokin.worker

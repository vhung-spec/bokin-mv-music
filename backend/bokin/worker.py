"""Chạy hàng đợi tác vụ ở TIẾN TRÌNH RIÊNG (tùy chọn).

Đặt [workers] embedded = false trong config.toml, rồi chạy song song:
    python -m bokin.main      # giao diện + API
    python -m bokin.worker    # tạo ảnh/video, xuất MV
Lợi ích: khởi động lại web không làm gián đoạn tác vụ dài; tác vụ nặng không làm chậm giao diện.
Chỉ chạy MỘT tiến trình worker cho mỗi thư mục dữ liệu (SQLite dùng chung).
"""
from __future__ import annotations

import logging
import signal
import threading

from .db import get_db
from .jobs import get_manager


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    get_db()
    from . import auth, flow_agent_api, library
    library.ensure_schema()
    auth.ensure_schema()
    flow_agent_api.ensure_schema()
    from .main import _register_handlers
    _register_handlers()
    m = get_manager()
    m.start()
    stop = threading.Event()
    signal.signal(signal.SIGINT, lambda *_: stop.set())
    signal.signal(signal.SIGTERM, lambda *_: stop.set())
    logging.getLogger("bokin").info("Worker BOKIN MV Studio đang chạy (Ctrl+C để dừng)")
    stop.wait()
    m.stop()


if __name__ == "__main__":
    main()

"""Chạy hàng đợi tác vụ ở TIẾN TRÌNH RIÊNG (tùy chọn).

Đặt [workers] embedded = false trong config.toml, rồi chạy song song:
    python -m bokin.main      # giao diện + API
    python -m bokin.worker    # tạo ảnh/video, xuất MV — có thể chạy NHIỀU tiến trình
Lợi ích: khởi động lại web không làm gián đoạn tác vụ dài; tác vụ nặng không làm chậm giao diện.

Nhiều worker trên cùng thư mục dữ liệu (SQLite dùng chung) là an toàn: mỗi job được nhận bằng thẻ thuê
(lease) qua một câu UPDATE có điều kiện nên chỉ MỘT worker chạy nó; worker giữ thẻ bằng cách gia hạn định kỳ.
Worker sập / bị tắt đột ngột: thẻ hết hạn (mặc định 60 s, [jobs] lease_seconds) và worker còn lại thu hồi:
job đã có mã dịch vụ được theo dõi tiếp (không gửi lại), job tính phí đang gửi dở chuyển "Chờ đối soát".

Dừng êm (Ctrl+C / SIGTERM): ngừng nhận việc, job chưa gửi trả về hàng đợi, job đã có mã dịch vụ trả về hàng
đợi để worker khác theo dõi tiếp, job tính phí đang ở bước gửi chuyển "Chờ đối soát" (không bao giờ tự gửi lại).
"""
from __future__ import annotations

import argparse
import logging
import os
import signal
import sys
import threading

from .config import get_settings
from .db import get_db
from .jobs import DEFAULT_LEASE_SECONDS, JobManager, reset_manager

log = logging.getLogger("bokin.worker")


def build_manager(worker_id: str | None = None, local: int | None = None, remote: int | None = None) -> JobManager:
    s = get_settings()
    m = JobManager(local_workers=int(local or s.get("workers", "local", default=1)),
                   remote_workers=int(remote or s.get("workers", "remote", default=4)),
                   lease_seconds=float(s.get("jobs", "lease_seconds", default=DEFAULT_LEASE_SECONDS)),
                   worker_id=worker_id or None)
    reset_manager(m)  # các handler đăng ký vào đúng manager này
    return m


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(prog="python -m bokin.worker",
                                 description="Worker hàng đợi tác vụ BOKIN MV Studio (có thể chạy nhiều tiến trình).")
    ap.add_argument("--worker-id", help="tên worker trong CSDL (mặc định: <tên máy>-<pid>)")
    ap.add_argument("--local", type=int, help="số tác vụ CPU chạy cùng lúc (mặc định [workers] local)")
    ap.add_argument("--remote", type=int, help="số yêu cầu đồng thời tới dịch vụ ngoài (mặc định [workers] remote)")
    ap.add_argument("--drain-seconds", type=float, default=20.0,
                    help="khi dừng: chờ tối đa bấy nhiêu giây cho tác vụ đang chạy dừng êm (mặc định 20)")
    args = ap.parse_args(argv)

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    get_db()
    from . import auth, flow_agent_api, library
    library.ensure_schema()
    auth.ensure_schema()
    flow_agent_api.ensure_schema()
    m = build_manager(args.worker_id, args.local, args.remote)
    from .main import _register_handlers
    _register_handlers()
    m.start()

    stop = threading.Event()

    def on_signal(signum, _frame):
        if stop.is_set():
            log.warning("Nhận tín hiệu lần hai: thoát ngay (thẻ thuê sẽ tự hết hạn, worker khác thu hồi)")
            logging.shutdown()
            os._exit(1)
        stop.set()

    signal.signal(signal.SIGINT, on_signal)
    signal.signal(signal.SIGTERM, on_signal)
    log.info("Worker %s đang chạy (thẻ thuê %ss; Ctrl+C để dừng êm)", m.worker_id, int(m.lease_seconds))
    while not stop.wait(1.0):
        pass
    log.info("Worker %s đang dừng êm: trả lại tác vụ đang giữ…", m.worker_id)
    m.stop(release=True, timeout=args.drain_seconds)
    busy = len(m.contexts)
    log.info("Worker %s đã dừng", m.worker_id)
    if busy:
        # còn luồng kẹt trong lời gọi dài: job đã được trả lại / chuyển Chờ đối soát, mọi lần ghi của chúng bị
        # từ chối -> thoát luôn thay vì chờ
        log.warning("Còn %d luồng đang kẹt, thoát không chờ (kết quả của chúng sẽ bị bỏ)", busy)
        logging.shutdown()
        sys.stdout.flush()
        os._exit(0)


if __name__ == "__main__":
    main()

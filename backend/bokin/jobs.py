"""Hàng đợi tác vụ lưu bền trong SQLite.

Đảm bảo:
- Mỗi yêu cầu có idempotency_key duy nhất: bấm hai lần / tải lại trang không
  tạo thêm lượt (trả về đúng job cũ).
- Trạng thái và ID phía dịch vụ được ghi TRƯỚC/SAU mỗi bước gửi, nên khởi động
  lại app vẫn theo dõi tiếp được.
- Job tính phí bị gián đoạn ở bước "đang gửi" (chưa rõ dịch vụ đã nhận chưa)
  chuyển sang "unknown": người dùng bấm "Kiểm tra trạng thái" trước khi gửi lại.
  Không bao giờ tự gửi lại job tính phí.
"""
from __future__ import annotations

import logging
import sqlite3
import threading
import time
import traceback
from concurrent.futures import ThreadPoolExecutor
from typing import Callable

from .db import Database, get_db, new_id, now

log = logging.getLogger("bokin.jobs")

ACTIVE = ("queued", "submitting", "submitted", "running", "downloading")
TERMINAL = ("succeeded", "failed", "cancelled")


class JobCancelled(Exception):
    pass


class JobContext:
    def __init__(self, manager: "JobManager", job_id: str):
        self.m = manager
        self.job_id = job_id

    @property
    def job(self) -> dict:
        return self.m.db.get("jobs", self.job_id)  # type: ignore[return-value]

    def progress(self, p: float, message: str | None = None) -> None:
        vals: dict = {"progress": max(0.0, min(1.0, p)), "updated_at": now()}
        if message is not None:
            vals["message"] = message
        self.m.db.update("jobs", self.job_id, vals)
        if self.m.is_cancel_requested(self.job_id):
            raise JobCancelled()

    def set_status(self, status: str, message: str | None = None) -> None:
        vals: dict = {"status": status, "updated_at": now()}
        if message is not None:
            vals["message"] = message
        self.m.db.update("jobs", self.job_id, vals)

    def mark_submitting(self) -> None:
        """Ghi lại NGAY TRƯỚC khi gọi dịch vụ ngoài."""
        self.m.db.update("jobs", self.job_id, {"status": "submitting", "attempts": self.job["attempts"] + 1,
                                               "updated_at": now(), "message": "Đang gửi yêu cầu tới dịch vụ"})

    def mark_submitted(self, provider_job_id: str) -> None:
        """Ghi lại NGAY SAU khi dịch vụ trả về ID."""
        self.m.db.update("jobs", self.job_id, {"status": "submitted", "provider_job_id": provider_job_id,
                                               "submitted_at": now(), "updated_at": now(),
                                               "message": "Dịch vụ đã nhận yêu cầu"})

    def check_cancel(self) -> None:
        if self.m.is_cancel_requested(self.job_id):
            raise JobCancelled()


Handler = Callable[[JobContext], dict]


class JobManager:
    def __init__(self, db: Database | None = None, local_workers: int = 1, remote_workers: int = 4):
        self.db = db or get_db()
        self.handlers: dict[str, Handler] = {}
        self.lanes: dict[str, Callable[[dict], str]] = {}
        self.capacity = {"local": local_workers, "remote": remote_workers, "export": 1, "fast": 2}
        self.pools: dict[str, ThreadPoolExecutor] = {
            lane: ThreadPoolExecutor(max_workers=n, thread_name_prefix=f"job-{lane}") for lane, n in self.capacity.items()}
        self.running: dict[str, str] = {}  # job_id -> lane
        self.cancel_requested: set[str] = set()
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self.lane_of: Callable[[dict], str] = lambda job: "local"

    # ------------------------------------------------------------ đăng ký
    def register(self, kind: str, handler: Handler) -> None:
        self.handlers[kind] = handler

    # ------------------------------------------------------------ tạo job
    def create(self, *, kind: str, idempotency_key: str, project_id: str | None = None, scene_id: str | None = None,
               provider: str | None = None, paid: bool = False, request: dict | None = None,
               cost_estimate: float | None = None, message: str = "Đang chờ") -> tuple[dict, bool]:
        """Trả về (job, created). Nếu key đã tồn tại -> trả job cũ, created=False."""
        existing = self.db.one("jobs", "idempotency_key=?", (idempotency_key,))
        if existing:
            return existing, False
        job = {"id": new_id("jb"), "project_id": project_id, "scene_id": scene_id, "kind": kind,
               "idempotency_key": idempotency_key, "status": "queued", "provider": provider, "paid": int(paid),
               "request": request or {}, "progress": 0.0, "cost_estimate": cost_estimate, "message": message,
               "attempts": 0, "created_at": now(), "updated_at": now()}
        try:
            return self.db.insert("jobs", job), True
        except sqlite3.IntegrityError:
            return self.db.one("jobs", "idempotency_key=?", (idempotency_key,)), False  # type: ignore[return-value]

    # ------------------------------------------------------------ vòng lặp
    def start(self) -> None:
        self.recover()
        self._thread = threading.Thread(target=self._loop, name="job-dispatcher", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()

    def recover(self) -> None:
        """Gọi khi khởi động: khôi phục job dang dở."""
        for job in self.db.all("jobs", f"status IN ({','.join('?' * len(ACTIVE))})", ACTIVE):
            if job["status"] == "queued":
                continue
            if job.get("provider_job_id"):
                # dịch vụ đã nhận -> theo dõi tiếp, không gửi lại
                self.db.update("jobs", job["id"], {"status": "queued", "message": "Khôi phục: theo dõi tiếp yêu cầu đã gửi",
                                                   "updated_at": now()})
            elif job["status"] == "submitting" and job["paid"]:
                self.db.update("jobs", job["id"], {"status": "unknown", "updated_at": now(),
                                                   "message": "Chưa rõ dịch vụ đã nhận yêu cầu hay chưa. Bấm 'Kiểm tra trạng thái' trước khi gửi lại."})
            else:
                self.db.update("jobs", job["id"], {"status": "queued", "updated_at": now(),
                                                   "message": "Khôi phục sau khi khởi động lại"})

    def _loop(self) -> None:
        while not self._stop.is_set():
            try:
                self._dispatch()
            except Exception:  # noqa: BLE001
                log.exception("dispatcher error")
            self._stop.wait(0.4)

    def _dispatch(self) -> None:
        queued = self.db.all("jobs", "status='queued'", (), order="created_at")
        for job in queued:
            lane = self.lane_of(job)
            with self._lock:
                if job["id"] in self.running:
                    continue
                used = sum(1 for l in self.running.values() if l == lane)
                if used >= self.capacity.get(lane, 1):
                    continue
                self.running[job["id"]] = lane
            status = "running"
            self.db.update("jobs", job["id"], {"status": status, "updated_at": now(),
                                               "message": job.get("message") if job.get("provider_job_id") else "Đang xử lý"})
            self.pools.get(lane, self.pools["local"]).submit(self._run, job["id"])

    def _run(self, job_id: str) -> None:
        ctx = JobContext(self, job_id)
        job = ctx.job
        handler = self.handlers.get(job["kind"])
        try:
            if handler is None:
                raise RuntimeError(f"Không có bộ xử lý cho loại tác vụ {job['kind']}")
            result = handler(ctx) or {}
            self.db.update("jobs", job_id, {"status": "succeeded", "result": result, "progress": 1.0,
                                            "finished_at": now(), "updated_at": now(),
                                            "message": result.get("message", "Hoàn tất"),
                                            "cost_actual": result.get("cost")})
        except JobCancelled:
            self.db.update("jobs", job_id, {"status": "cancelled", "finished_at": now(), "updated_at": now(),
                                            "message": "Đã hủy"})
        except Exception as e:  # noqa: BLE001
            log.warning("job %s failed: %s", job_id, e)
            cur = ctx.job
            status = "failed"
            msg = str(e)[:1500]
            if cur["status"] == "submitting" and cur["paid"] and not cur.get("provider_job_id") \
                    and not getattr(e, "definitive", False):
                status = "unknown"
                msg = f"Lỗi khi gửi, chưa rõ dịch vụ đã nhận hay chưa: {msg}"
            self.db.update("jobs", job_id, {"status": status, "error": msg, "message": msg[:300],
                                            "finished_at": now(), "updated_at": now(),
                                            "result": {"traceback": traceback.format_exc()[-3000:]}})
        finally:
            with self._lock:
                self.running.pop(job_id, None)
                self.cancel_requested.discard(job_id)

    # ------------------------------------------------------------ thao tác người dùng
    def is_cancel_requested(self, job_id: str) -> bool:
        return job_id in self.cancel_requested

    def cancel(self, job_id: str) -> dict:
        job = self.db.get("jobs", job_id)
        if not job:
            raise KeyError(job_id)
        if job["status"] in ("queued", "unknown"):
            return self.db.update("jobs", job_id, {"status": "cancelled", "finished_at": now(), "updated_at": now(),
                                                   "message": "Đã hủy"})  # type: ignore[return-value]
        if job["status"] in ACTIVE:
            self.cancel_requested.add(job_id)
            return self.db.update("jobs", job_id, {"message": "Đang hủy… (dịch vụ có thể vẫn tính phí phần đã chạy)",
                                                   "updated_at": now()})  # type: ignore[return-value]
        return job

    def requeue_for_tracking(self, job_id: str, provider_job_id: str) -> dict:
        return self.db.update("jobs", job_id, {"status": "queued", "provider_job_id": provider_job_id,
                                               "updated_at": now(), "error": None,
                                               "message": "Đã tìm thấy yêu cầu ở dịch vụ, đang theo dõi tiếp"})  # type: ignore[return-value]

    def wait(self, job_id: str, timeout: float = 600) -> dict:
        end = time.time() + timeout
        while time.time() < end:
            j = self.db.get("jobs", job_id)
            if j and j["status"] in TERMINAL + ("unknown",):
                return j
            time.sleep(0.2)
        raise TimeoutError(job_id)


_manager: JobManager | None = None


def get_manager() -> JobManager:
    global _manager
    if _manager is None:
        from .config import get_settings
        s = get_settings()
        _manager = JobManager(local_workers=int(s.get("workers", "local", default=1)),
                              remote_workers=int(s.get("workers", "remote", default=4)))
    return _manager


def reset_manager(m: JobManager | None = None) -> None:
    global _manager
    _manager = m

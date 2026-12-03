"""Hàng đợi tác vụ lưu bền trong SQLite — an toàn khi chạy NHIỀU tiến trình worker.

Đảm bảo:
- Mỗi yêu cầu có idempotency_key duy nhất: bấm hai lần / tải lại trang không
  tạo thêm lượt (trả về đúng job cũ).
- Nhận việc nguyên tử bằng "thẻ thuê" (lease): một câu UPDATE có điều kiện
  (``WHERE id=? AND status='queued'``). Hai worker (hai tiến trình, hoặc web + worker)
  không bao giờ cùng chạy một job; chỉ một lease_token thắng. Không dựa vào biến
  trong bộ nhớ của tiến trình (``running`` chỉ dùng để giới hạn số việc mỗi làn).
- Thẻ thuê có hạn (mặc định 60 s, [jobs] lease_seconds) và được gia hạn khi job còn
  chạy: luồng giữ thuê gia hạn mỗi ~lease/3 giây, và mỗi lần JobContext ghi tiến độ /
  trạng thái cũng gia hạn luôn (một câu UPDATE).
- Mọi lần ghi của JobContext kèm ``WHERE lease_token=?``: worker đã mất quyền (hết hạn
  và worker khác đã thu hồi / nhận lại) bị từ chối ghi, handler bị dừng bằng LeaseLost
  và KHÔNG ghi kết quả, không ghi đè trạng thái của chủ mới.
- Thẻ thuê hết hạn (worker sập, mất điện, web khởi động lại giữa chừng) được thu hồi
  định kỳ ở mọi worker và lúc khởi động (recover()):
    * đã có mã yêu cầu phía dịch vụ  -> 'queued' (giữ mã): chủ mới THEO DÕI TIẾP / tải lại,
      không bao giờ gửi lại;
    * đang gửi + tính phí + chưa có mã -> 'unknown' (Chờ đối soát): KHÔNG BAO GIỜ tự tạo
      lượt mới; người dùng Kiểm tra trạng thái / gắn mã tìm được / xác nhận tạo lượt mới;
    * còn lại (chưa gửi, hoặc không tính phí) -> 'queued' chạy lại;
    * người dùng đã bấm hủy (và không phải ca 'Chờ đối soát') -> 'cancelled'.
- Job tính phí lỗi giữa chừng ở bước "đang gửi" (mất kết nối...) cũng chuyển 'unknown'.

Bảng trạng thái (giá trị lưu CSDL -> nhãn giao diện): STATUS_LABELS / status_label().
"""
from __future__ import annotations

import logging
import os
import socket
import sqlite3
import threading
import time
import traceback
import uuid
from concurrent.futures import ThreadPoolExecutor
from typing import Any, Callable

from .db import Database, Result, get_db, new_id, now

log = logging.getLogger("bokin.jobs")

ACTIVE = ("queued", "submitting", "submitted", "running", "downloading")
IN_FLIGHT = ("submitting", "submitted", "running", "downloading")   # có worker đang giữ thẻ thuê
TERMINAL = ("succeeded", "failed", "cancelled")
NEEDS_REVIEW = ("unknown",)   # giá trị CSDL giữ là "unknown" để tương thích; giao diện gọi là "Chờ đối soát"

STATUS_LABELS = {
    "queued": "Đang chờ (chưa gửi)",
    "submitting": "Đang gửi tới dịch vụ",
    "submitted": "Dịch vụ đã nhận (có mã)",
    "running": "Đang chạy",
    "downloading": "Đang tải kết quả",
    "succeeded": "Đã tải xong",
    "failed": "Lỗi",
    "cancelled": "Đã hủy",
    "unknown": "Chờ đối soát",
}

UNKNOWN_MSG = ("Chờ đối soát: có thể dịch vụ đã nhận yêu cầu nhưng app chưa lưu được mã. "
               "Bấm 'Kiểm tra trạng thái', gắn kết quả tìm được, hoặc xác nhận tạo lượt mới.")

DEFAULT_LEASE_SECONDS = 60.0


def status_label(job: dict) -> str:
    """Nhãn tiếng Việt cho giao diện. Job 'queued' đã có mã dịch vụ = chờ worker theo dõi tiếp (không gửi lại)."""
    st = job.get("status") or ""
    if st == "queued" and job.get("provider_job_id"):
        return "Đã gửi, chờ theo dõi tiếp"
    return STATUS_LABELS.get(st, st)


def default_worker_id() -> str:
    return f"{socket.gethostname()}-{os.getpid()}"


class JobCancelled(Exception):
    pass


class LeaseLost(BaseException):
    """Worker không còn quyền xử lý job (thẻ thuê hết hạn và đã bị thu hồi / worker khác nhận).

    Kế thừa BaseException (không phải Exception) để các khối ``except Exception`` trong handler /
    dịch vụ không vô tình nuốt mất: handler phải dừng ngay, không ghi kết quả.
    """


class WorkerStopping(LeaseLost):
    """Worker đang dừng êm: handler dừng ở lần gọi JobContext kế tiếp, job được trả lại theo quy tắc thu hồi."""


class JobStateError(ValueError):
    """Thao tác không hợp lệ với trạng thái hiện tại của job (API nên trả 400/409 kèm thông điệp)."""


# ------------------------------------------------------------------ thu hồi thẻ thuê (một câu UPDATE, nguyên tử)
_HAS_PJ = "COALESCE(provider_job_id,'') <> ''"
_C_TRACK = f"({_HAS_PJ} AND cancel_requested=0)"                       # đã gửi, có mã -> theo dõi tiếp
_C_UNKNOWN = f"(NOT {_HAS_PJ} AND status='submitting' AND paid=1)"     # có thể đã tính phí, chưa có mã
_C_CANCEL = "(cancel_requested=1)"
_IN_FLIGHT_SQL = "status IN ('submitting','submitted','running','downloading')"


def _reclaim_sql(where: str) -> str:
    return f"""UPDATE jobs SET
  status = CASE WHEN {_C_TRACK} THEN 'queued' WHEN {_C_UNKNOWN} THEN 'unknown'
                WHEN {_C_CANCEL} THEN 'cancelled' ELSE 'queued' END,
  message = CASE WHEN {_C_TRACK} THEN :msg_track || ' (mã ' || provider_job_id || ')'
                 WHEN {_C_UNKNOWN} THEN :msg_unknown
                 WHEN {_C_CANCEL} THEN 'Đã hủy'
                 ELSE :msg_requeue END,
  error = CASE WHEN {_C_TRACK} THEN error WHEN {_C_UNKNOWN} THEN :err_unknown ELSE error END,
  finished_at = CASE WHEN {_C_TRACK} THEN finished_at WHEN {_C_UNKNOWN} THEN :t_iso
                     WHEN {_C_CANCEL} THEN :t_iso ELSE finished_at END,
  lease_token = NULL, lease_until = NULL, updated_at = :t_iso
WHERE {where}
RETURNING id, status, worker_id, provider_job_id"""


class JobContext:
    """Cầu nối handler <-> hàng đợi cho MỘT lượt nhận việc (một lease_token).

    Mọi lần ghi đều kèm điều kiện sở hữu (lease_token) và gia hạn thẻ thuê. Mất quyền -> LeaseLost.
    """

    def __init__(self, manager: "JobManager", job_id: str, lease_token: str | None = None):
        self.m = manager
        self.job_id = job_id
        self.lease_token = lease_token          # None: ngữ cảnh cũ không có thẻ thuê (ghi không điều kiện)
        # None | "stop" (worker dừng êm: dừng ở lần gọi kế tiếp, trả job) | "abandon" (mô phỏng tiến trình sập:
        # không ghi gì nữa) | "lost" (đã mất quyền: mọi lần ghi bị từ chối)
        self.halt: str | None = None
        self._renewed = time.monotonic()

    @property
    def job(self) -> dict:
        return self.m.db.get("jobs", self.job_id)  # type: ignore[return-value]

    # ------------------------------------------------------------ nội bộ
    def _lose(self, why: str) -> None:
        self.halt = "lost"
        log.warning("job %s: worker %s mất quyền xử lý (%s) — dừng, không ghi kết quả", self.job_id,
                    self.m.worker_id, why)
        raise LeaseLost(f"Worker {self.m.worker_id} không còn giữ tác vụ {self.job_id}: {why}")

    def _guard(self) -> None:
        if self.halt == "lost":
            raise LeaseLost(f"Worker {self.m.worker_id} không còn giữ tác vụ {self.job_id}")
        if self.halt:
            raise WorkerStopping(f"Worker {self.m.worker_id} đang dừng")

    def _write(self, vals: dict, raw: tuple[str, ...] = (), returning: str = "", guard: bool = True):
        """UPDATE một câu, có điều kiện sở hữu; gia hạn thẻ thuê cùng lúc. Trả về hàng RETURNING."""
        if guard:
            self._guard()
        elif self.halt in ("lost", "abandon"):
            raise LeaseLost(f"Worker {self.m.worker_id} không còn giữ tác vụ {self.job_id}")
        vals = dict(vals)
        if self.lease_token is not None:
            vals["lease_until"] = time.time() + self.m.lease_seconds
        enc = Database._encode("jobs", vals)
        sets = [f"{k}=?" for k in enc] + list(raw)
        params: list[Any] = [*enc.values(), self.job_id]
        sql = f"UPDATE jobs SET {', '.join(sets)} WHERE id=?"
        if self.lease_token is not None:
            sql += " AND lease_token=?"
            params.append(self.lease_token)
        sql += " RETURNING id" + (f", {returning}" if returning else "")
        row = self.m.db.execute(sql, params).fetchone()
        if row is None:
            self._lose("thẻ thuê đã bị thu hồi hoặc worker khác đã nhận")
        self._renewed = time.monotonic()
        return row

    def _renew(self) -> None:
        r = self.m.db.execute("UPDATE jobs SET lease_until=? WHERE id=? AND lease_token=?",
                              (time.time() + self.m.lease_seconds, self.job_id, self.lease_token))
        if r.rowcount != 1:
            self._lose("gia hạn thẻ thuê bị từ chối")
        self._renewed = time.monotonic()

    def _renew_if_due(self) -> None:
        """Gọi từ luồng giữ thuê của manager (không ném lỗi; mất quyền -> đánh dấu để handler dừng)."""
        if self.lease_token is None or self.halt in ("lost", "abandon"):
            return
        if time.monotonic() - self._renewed < self.m.renew_seconds:
            return
        try:
            self._renew()
        except LeaseLost:
            pass

    # ------------------------------------------------------------ API cho handler
    def heartbeat(self, force: bool = False) -> None:
        """Gia hạn thẻ thuê (nhẹ: tự bỏ qua nếu vừa gia hạn). Gọi trong vòng chờ dài nếu không ghi tiến độ.

        Mất quyền -> LeaseLost; worker đang dừng -> WorkerStopping. ``force=True``: luôn hỏi CSDL (dùng để
        xác nhận còn quyền ngay trước khi lưu kết quả)."""
        self._guard()
        if self.lease_token is None:
            return
        if not force and time.monotonic() - self._renewed < self.m.renew_seconds / 2:
            return
        self._renew()

    def ensure_owner(self) -> None:
        """Xác nhận (và gia hạn) quyền sở hữu NGAY TRƯỚC khi lưu kết quả (ảnh/clip...)."""
        self.heartbeat(force=True)

    def progress(self, p: float, message: str | None = None) -> None:
        vals: dict = {"progress": max(0.0, min(1.0, float(p))), "updated_at": now()}
        if message is not None:
            vals["message"] = message
        row = self._write(vals, returning="cancel_requested")
        if row["cancel_requested"] or self.job_id in self.m.cancel_requested:
            raise JobCancelled()

    def set_status(self, status: str, message: str | None = None) -> None:
        vals: dict = {"status": status, "updated_at": now()}
        if message is not None:
            vals["message"] = message
        self._write(vals)

    def mark_submitting(self) -> None:
        """Ghi lại NGAY TRƯỚC khi gọi dịch vụ ngoài.

        Đã bấm hủy / mất quyền / worker đang dừng -> dừng TRƯỚC khi gửi (chưa tốn phí)."""
        self.check_cancel()
        self._write({"status": "submitting", "updated_at": now(), "message": "Đang gửi yêu cầu tới dịch vụ"},
                    raw=("attempts=attempts+1",))

    def mark_submitted(self, provider_job_id: str) -> None:
        """Ghi lại NGAY SAU khi dịch vụ trả về ID.

        Luôn cố lưu mã (kể cả khi worker đang dừng). Nếu đã mất quyền vì thẻ thuê hết hạn trong lúc gửi
        (job đã sang 'Chờ đối soát') thì vẫn gắn mã và trả job về hàng đợi để theo dõi tiếp — không mất dấu
        lượt đã trả phí, không gửi lại — rồi dừng handler."""
        vals = {"status": "submitted", "provider_job_id": provider_job_id, "submitted_at": now(),
                "updated_at": now(), "message": "Dịch vụ đã nhận yêu cầu"}
        try:
            self._write(vals, guard=False)
        except LeaseLost:
            if self.halt != "abandon":
                self.m._rescue_provider_id(self.job_id, provider_job_id)
            raise

    def checkpoint(self, result: dict) -> None:
        """Lưu kết quả dở dang vào jobs.result (có điều kiện sở hữu) để chủ sau làm tiếp từ đó."""
        self._write({"result": result, "updated_at": now()})

    def check_cancel(self) -> None:
        self.heartbeat()
        if self.m.is_cancel_requested(self.job_id):
            raise JobCancelled()


Handler = Callable[[JobContext], dict]


class JobManager:
    """Một worker: nhận việc từ hàng đợi chung (SQLite), chạy handler, giữ/gia hạn thẻ thuê, thu hồi thẻ hết hạn.

    Có thể chạy nhiều JobManager (nhiều tiến trình ``python -m bokin.worker``, hoặc web + worker) trên cùng
    CSDL. Mỗi manager chỉ nhận loại tác vụ đã đăng ký handler.
    """

    def __init__(self, db: Database | None = None, local_workers: int = 1, remote_workers: int = 4, *,
                 lease_seconds: float = DEFAULT_LEASE_SECONDS, worker_id: str | None = None,
                 sweep_seconds: float | None = None, dispatch_seconds: float = 0.4):
        self.db = db or get_db()
        self.handlers: dict[str, Handler] = {}
        self.lanes: dict[str, Callable[[dict], str]] = {}
        self.capacity = {"local": local_workers, "remote": remote_workers, "export": 1, "fast": 2}
        self.pools: dict[str, ThreadPoolExecutor] = {}
        self._make_pools()
        self.running: dict[str, str] = {}  # job_id -> lane (CHỈ để giới hạn số việc mỗi làn trong tiến trình này)
        self.contexts: dict[str, JobContext] = {}  # job đang giữ thẻ thuê trong tiến trình này
        self.cancel_requested: set[str] = set()  # lối tắt trong tiến trình; nguồn chuẩn là cột cancel_requested
        self.lease_seconds = max(0.5, float(lease_seconds))
        self.renew_seconds = self.lease_seconds / 3
        self.sweep_seconds = float(sweep_seconds) if sweep_seconds else min(10.0, max(0.25, self.lease_seconds / 6))
        self.dispatch_seconds = dispatch_seconds  # chu kỳ quét hàng đợi
        self.worker_id = worker_id or default_worker_id()
        self._lock = threading.Lock()
        self._stop = threading.Event()          # ngừng nhận việc mới
        self._halt_mode: str | None = None      # None | "stop" | "abandon" (xem stop())
        self._keeper_stop = threading.Event()   # ngừng gia hạn / thu hồi thẻ thuê
        self._thread: threading.Thread | None = None
        self._keeper: threading.Thread | None = None
        self.lane_of: Callable[[dict], str] = lambda job: "local"
        # loại dịch vụ (image/video) của job — để biết nhà cung cấp có mã yêu cầu (is_async) hay không
        self.service_of: Callable[[dict], str | None] = lambda job: {"image": "image", "video": "video"}.get(job["kind"])

    def _make_pools(self) -> None:
        self.pools = {lane: ThreadPoolExecutor(max_workers=n, thread_name_prefix=f"job-{lane}")
                      for lane, n in self.capacity.items()}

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

    # ------------------------------------------------------------ vòng đời
    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        if self._stop.is_set():  # khởi động lại manager đã dừng
            self._halt_mode = None
            self._stop.clear()
            self._keeper_stop.clear()
            self._make_pools()
        self.recover()
        self._thread = threading.Thread(target=self._loop, name=f"job-dispatcher-{self.worker_id}", daemon=True)
        self._keeper = threading.Thread(target=self._keep_leases, name=f"job-lease-{self.worker_id}", daemon=True)
        self._thread.start()
        self._keeper.start()

    def stop(self, release: bool = True, timeout: float = 5.0) -> None:
        """Dừng worker.

        release=True (dừng êm, mặc định): ngừng nhận việc; handler đang chạy dừng ở lần gọi JobContext kế tiếp
        và job được trả lại theo quy tắc thu hồi: chưa gửi -> 'queued'; đã có mã dịch vụ -> 'queued' (giữ mã,
        worker khác theo dõi tiếp); đang gửi tác vụ tính phí -> 'unknown' (Chờ đối soát), KHÔNG về 'queued'.
        Handler còn kẹt sau ``timeout`` giây (đang trong một lời gọi dài) bị tước quyền và job được trả theo
        cùng quy tắc; mọi lần ghi sau đó của nó bị từ chối.

        release=False: như tiến trình bị tắt đột ngột — không ghi gì thêm, ngừng gia hạn; thẻ thuê tự hết hạn và
        worker khác thu hồi (dùng để kiểm thử khôi phục)."""
        self._stop.set()
        with self._lock:
            self._halt_mode = "stop" if release else "abandon"
            ctxs = list(self.contexts.values())
        if not release:
            for c in ctxs:
                c.halt = "abandon"
            self._keeper_stop.set()
            self._shutdown_pools()
            return
        for c in ctxs:
            if c.halt is None:
                c.halt = "stop"
        end = time.monotonic() + max(0.0, timeout)
        while time.monotonic() < end:
            with self._lock:
                if not self.contexts:
                    break
            time.sleep(0.05)
        with self._lock:
            left = list(self.contexts.values())
        for c in left:
            self._release(c)
        self._keeper_stop.set()
        for t in (self._thread, self._keeper):
            if t and t.is_alive() and t is not threading.current_thread():
                t.join(timeout=2)
        self._shutdown_pools()

    def _shutdown_pools(self) -> None:
        for p in self.pools.values():
            p.shutdown(wait=False, cancel_futures=True)

    def recover(self) -> list[dict]:
        """Thu hồi thẻ thuê đã hết hạn (gọi lúc khởi động và định kỳ ở mọi worker). Trả về các job đã thu hồi.

        Job đang chạy (submitting/submitted/running/downloading) có thẻ thuê hết hạn — hoặc không có thẻ (dữ liệu
        từ bản cũ) — chuyển theo quy tắc ở đầu module. Job còn thẻ hợp lệ (worker khác đang chạy) không bị đụng."""
        return self._reclaim(f"{_IN_FLIGHT_SQL} AND (lease_until IS NULL OR lease_until < :t)",
                             {"t": time.time()}, prefix="Khôi phục sau gián đoạn")

    sweep_expired = recover

    def _reclaim(self, where: str, params: dict, prefix: str) -> list[dict]:
        p = {"msg_track": f"{prefix}: theo dõi tiếp yêu cầu đã gửi, không gửi lại",
             "msg_unknown": UNKNOWN_MSG,
             "msg_requeue": f"{prefix}: chờ chạy lại (chưa gửi tới dịch vụ)",
             "err_unknown": f"{prefix} khi đang gửi yêu cầu tính phí (chưa lưu được mã dịch vụ)",
             "t_iso": now(), **params}
        with self.db.lock:
            rows = [dict(r) for r in Result(self.db.conn.execute(_reclaim_sql(where), p))]
        for r in rows:
            log.info("job %s: thu hồi thẻ thuê của %s -> %s%s", r["id"], r.get("worker_id") or "?", r["status"],
                     f" (theo dõi tiếp mã {r['provider_job_id']})" if r.get("provider_job_id") else "")
        return rows

    def _release(self, ctx: JobContext) -> list[dict]:
        """Trả job do ctx giữ (có điều kiện thẻ thuê) theo quy tắc thu hồi; từ đó mọi lần ghi của ctx bị từ chối."""
        ctx.halt = "lost"
        if ctx.lease_token is None:
            return []
        return self._reclaim(f"id=:id AND lease_token=:token AND {_IN_FLIGHT_SQL}",
                             {"id": ctx.job_id, "token": ctx.lease_token}, prefix=f"Worker {self.worker_id} dừng")

    def _rescue_provider_id(self, job_id: str, provider_job_id: str) -> None:
        """Dịch vụ trả mã SAU khi job đã bị thu hồi sang 'Chờ đối soát': gắn mã và theo dõi tiếp (không gửi lại)."""
        r = self.db.execute(
            "UPDATE jobs SET provider_job_id=?, submitted_at=?, status='queued', error=NULL, finished_at=NULL, "
            "lease_token=NULL, lease_until=NULL, updated_at=?, message=? "
            "WHERE id=? AND status='unknown' AND COALESCE(provider_job_id,'')=''",
            (provider_job_id, now(), now(), f"Dịch vụ đã nhận yêu cầu (mã {provider_job_id}) sau gián đoạn: "
                                            "theo dõi tiếp, không gửi lại", job_id))
        if r.rowcount == 1:
            log.warning("job %s: đã gắn lại mã dịch vụ %s sau khi mất thẻ thuê", job_id, provider_job_id)
        else:
            log.warning("job %s: dịch vụ trả mã %s nhưng job đã đổi trạng thái — cần đối soát thủ công",
                        job_id, provider_job_id)

    # ------------------------------------------------------------ vòng lặp
    def _loop(self) -> None:
        while not self._stop.is_set():
            try:
                self._dispatch()
            except Exception:  # noqa: BLE001
                log.exception("dispatcher error")
            self._stop.wait(self.dispatch_seconds)

    def _keep_leases(self) -> None:
        tick = max(0.05, min(self.renew_seconds, self.sweep_seconds) / 2)
        next_sweep = time.monotonic() + self.sweep_seconds
        while not self._keeper_stop.wait(tick):
            try:
                with self._lock:
                    ctxs = list(self.contexts.values())
                for c in ctxs:
                    c._renew_if_due()
                if time.monotonic() >= next_sweep and not self._stop.is_set():
                    self.recover()
                    next_sweep = time.monotonic() + self.sweep_seconds
            except Exception:  # noqa: BLE001
                log.exception("lease keeper error")

    def _claim(self, job_id: str) -> str | None:
        """Nhận job bằng MỘT câu UPDATE có điều kiện. Trả về lease_token nếu thắng, None nếu job đã bị nhận."""
        token = uuid.uuid4().hex
        r = self.db.execute(
            "UPDATE jobs SET status='running', lease_token=?, lease_until=?, worker_id=?, claimed_at=?, updated_at=?, "
            "message=CASE WHEN COALESCE(provider_job_id,'')<>'' THEN message ELSE 'Đang xử lý' END "
            "WHERE id=? AND status='queued'",
            (token, time.time() + self.lease_seconds, self.worker_id, now(), now(), job_id))
        return token if r.rowcount == 1 else None

    def _dispatch(self) -> None:
        kinds = list(self.handlers)
        if not kinds or self._stop.is_set():
            return
        queued = self.db.all("jobs", f"status='queued' AND kind IN ({','.join('?' * len(kinds))})", kinds,
                             order="created_at LIMIT 200")
        for job in queued:
            if self._stop.is_set():
                return
            lane = self.lane_of(job)
            with self._lock:
                if job["id"] in self.running:
                    continue
                used = sum(1 for l in self.running.values() if l == lane)
                if used >= self.capacity.get(lane, 1):
                    continue
                self.running[job["id"]] = lane  # giữ chỗ trong làn trước khi nhận
            token = None
            try:
                token = self._claim(job["id"])
            finally:
                if token is None:  # worker khác đã nhận trước (hoặc lỗi CSDL) -> trả chỗ trong làn
                    with self._lock:
                        self.running.pop(job["id"], None)
            if token is None:
                continue
            ctx = JobContext(self, job["id"], token)
            with self._lock:
                ctx.halt = self._halt_mode  # nhận đúng lúc đang dừng -> trả lại ngay ở _run
                self.contexts[job["id"]] = ctx
            try:
                self.pools.get(lane, self.pools["local"]).submit(self._run, ctx)
            except RuntimeError:  # luồng đã đóng (đang dừng) -> trả job lại hàng đợi
                if self._halt_mode != "abandon":
                    self._release(ctx)
                with self._lock:
                    self.contexts.pop(job["id"], None)
                    self.running.pop(job["id"], None)

    def _finish(self, ctx: JobContext, vals: dict) -> bool:
        """Ghi trạng thái cuối (có điều kiện thẻ thuê) và trả thẻ. False = đã mất quyền, không ghi gì."""
        if ctx.halt in ("lost", "abandon"):
            return False
        vals = {**vals, "lease_token": None, "lease_until": None}
        enc = Database._encode("jobs", vals)
        sql = f"UPDATE jobs SET {', '.join(f'{k}=?' for k in enc)} WHERE id=?"
        params: list[Any] = [*enc.values(), ctx.job_id]
        if ctx.lease_token is not None:
            sql += " AND lease_token=?"
            params.append(ctx.lease_token)
        ok = self.db.execute(sql, params).rowcount == 1
        if not ok:
            ctx.halt = "lost"
        return ok

    def _run(self, ctx: JobContext) -> None:
        job_id = ctx.job_id
        try:
            if ctx.halt:  # bị dừng trước khi kịp chạy
                if ctx.halt == "stop":
                    self._release(ctx)
                return
            job = self.db.get("jobs", job_id)
            if job is None:
                return
            handler = self.handlers.get(job["kind"])
            try:
                if handler is None:
                    raise RuntimeError(f"Không có bộ xử lý cho loại tác vụ {job['kind']}")
                result = handler(ctx) or {}
                if not self._finish(ctx, {"status": "succeeded", "result": result, "progress": 1.0,
                                          "finished_at": now(), "updated_at": now(),
                                          "message": result.get("message", "Hoàn tất"),
                                          "cost_actual": result.get("cost")}):
                    log.warning("job %s: worker %s mất quyền trước khi lưu kết quả — bỏ kết quả", job_id,
                                self.worker_id)
            except WorkerStopping:
                if ctx.halt == "stop":
                    self._release(ctx)
            except LeaseLost as e:
                log.warning("job %s: dừng handler: %s", job_id, e)
            except JobCancelled:
                self._finish(ctx, {"status": "cancelled", "finished_at": now(), "updated_at": now(),
                                   "message": "Đã hủy"})
            except Exception as e:  # noqa: BLE001
                log.warning("job %s failed: %s", job_id, e)
                cur = self.db.get("jobs", job_id) or {}
                msg = str(e)[:1500]
                if cur.get("status") == "submitting" and cur.get("paid") and not cur.get("provider_job_id") \
                        and not getattr(e, "definitive", False):
                    vals = {"status": "unknown", "message": UNKNOWN_MSG,
                            "error": f"Lỗi khi gửi, chưa rõ dịch vụ đã nhận hay chưa: {msg}"}
                else:
                    vals = {"status": "failed", "error": msg, "message": msg[:300]}
                vals.update({"finished_at": now(), "updated_at": now(),
                             "result": {"traceback": traceback.format_exc()[-3000:]}})
                if not self._finish(ctx, vals):
                    log.warning("job %s: worker %s mất quyền — không ghi lỗi", job_id, self.worker_id)
        except BaseException:  # noqa: BLE001 — không để luồng chết im lặng
            log.exception("job %s: lỗi ngoài dự kiến ở worker", job_id)
        finally:
            with self._lock:
                self.running.pop(job_id, None)
                if self.contexts.get(job_id) is ctx:
                    self.contexts.pop(job_id, None)
                self.cancel_requested.discard(job_id)

    # ------------------------------------------------------------ thao tác người dùng
    def is_cancel_requested(self, job_id: str) -> bool:
        if job_id in self.cancel_requested:
            return True
        row = self.db.execute("SELECT cancel_requested FROM jobs WHERE id=?", (job_id,)).fetchone()
        return bool(row and row[0])

    def cancel(self, job_id: str) -> dict:
        """Hủy: job chưa ai nhận / Chờ đối soát -> 'cancelled' ngay; job đang chạy -> đặt cờ hủy trong CSDL
        (worker ở BẤT KỲ tiến trình nào sẽ dừng ở lần kiểm tra kế tiếp)."""
        job = self.db.get("jobs", job_id)
        if not job:
            raise KeyError(job_id)
        r = self.db.execute("UPDATE jobs SET status='cancelled', finished_at=?, updated_at=?, message='Đã hủy', "
                            "lease_token=NULL, lease_until=NULL WHERE id=? AND status IN ('queued','unknown')",
                            (now(), now(), job_id))
        if r.rowcount == 1:
            return self.db.get("jobs", job_id)  # type: ignore[return-value]
        r = self.db.execute(f"UPDATE jobs SET cancel_requested=1, updated_at=?, "
                            f"message='Đang hủy… (dịch vụ có thể vẫn tính phí phần đã chạy)' "
                            f"WHERE id=? AND {_IN_FLIGHT_SQL}", (now(), job_id))
        if r.rowcount == 1:
            self.cancel_requested.add(job_id)
        return self.db.get("jobs", job_id)  # type: ignore[return-value]

    def _provider_is_async(self, job: dict) -> bool:
        service = self.service_of(job)
        if not service:
            return False
        from .providers import REGISTRY
        cls = REGISTRY.get(service, {}).get(job.get("provider") or "")
        return bool(cls is not None and getattr(cls, "is_async", False))

    def _attach(self, job_id: str, provider_job_id: str, message: str) -> bool:
        r = self.db.execute(
            "UPDATE jobs SET status='queued', provider_job_id=?, error=NULL, finished_at=NULL, cancel_requested=0, "
            "lease_token=NULL, lease_until=NULL, updated_at=?, message=? WHERE id=? AND status IN ('unknown','failed')",
            (provider_job_id, now(), message, job_id))
        return r.rowcount == 1

    def attach_provider_job(self, job_id: str, provider_job_id: str) -> dict:
        """Gắn mã yêu cầu tìm được ở dịch vụ vào job 'Chờ đối soát' (unknown) hoặc 'Lỗi' (failed) và đưa về hàng
        đợi để worker THEO DÕI TIẾP / tải kết quả về — không bao giờ gửi lại, không tạo lượt tính phí mới.

        Chỉ cho nhà cung cấp có mã yêu cầu (is_async). Mã đã gắn cho job khác cùng nhà cung cấp bị từ chối (tránh
        một lượt tạo về hai nơi). Lỗi -> KeyError (không có job) / JobStateError (trạng thái, mã không hợp lệ)."""
        pjid = (provider_job_id or "").strip()
        job = self.db.get("jobs", job_id)
        if not job:
            raise KeyError(job_id)
        if not pjid or len(pjid) > 500:
            raise JobStateError("Mã yêu cầu ở dịch vụ không hợp lệ.")
        if job["status"] not in ("unknown", "failed"):
            raise JobStateError("Chỉ gắn mã cho tác vụ đang 'Chờ đối soát' hoặc đã lỗi.")
        if not self._provider_is_async(job):
            raise JobStateError("Dịch vụ này không có mã yêu cầu để theo dõi; hãy nhập kết quả thủ công.")
        dup = self.db.one("jobs", "provider=? AND provider_job_id=? AND id<>?", (job["provider"], pjid, job_id))
        if dup:
            raise JobStateError(f"Mã {pjid} đã gắn với tác vụ {dup['id']}.")
        if not self._attach(job_id, pjid, f"Đã gắn mã yêu cầu {pjid}: đang theo dõi tiếp, không gửi lại"):
            raise JobStateError("Tác vụ vừa đổi trạng thái, hãy tải lại.")
        return self.db.get("jobs", job_id)  # type: ignore[return-value]

    def requeue_for_tracking(self, job_id: str, provider_job_id: str) -> dict:
        """(Dùng bởi 'Kiểm tra trạng thái') dịch vụ đã nhận yêu cầu -> gắn mã, theo dõi tiếp. Chỉ áp dụng cho job
        unknown/failed; trạng thái khác thì giữ nguyên và trả job hiện tại."""
        self._attach(job_id, provider_job_id, "Đã tìm thấy yêu cầu ở dịch vụ, đang theo dõi tiếp")
        return self.db.get("jobs", job_id)  # type: ignore[return-value]

    def mark_unknown_resolved(self, job_id: str, note: str = "", error: str = "resolved_by_user") -> dict:
        """Đóng một job 'Chờ đối soát' mà KHÔNG theo dõi tiếp (vd. 'Kiểm tra trạng thái' không tìm thấy yêu cầu,
        hoặc người dùng đã đối soát ngoài app): chuyển 'failed' với ghi chú. Chi phí ước tính vẫn được tính (thận
        trọng). Sau đó người dùng có thể 'Gửi lại' (lượt mới, khóa mới)."""
        r = self.db.execute("UPDATE jobs SET status='failed', error=?, message=?, finished_at=?, updated_at=?, "
                            "lease_token=NULL, lease_until=NULL WHERE id=? AND status='unknown'",
                            (error, (note or "Đã đối soát: không theo dõi tiếp")[:300], now(), now(), job_id))
        if r.rowcount != 1:
            if not self.db.get("jobs", job_id):
                raise KeyError(job_id)
            raise JobStateError("Tác vụ không ở trạng thái 'Chờ đối soát'.")
        return self.db.get("jobs", job_id)  # type: ignore[return-value]

    def retry_as_new(self, job_id: str, idempotency_key: str, confirm_new_generation: bool = False) -> tuple[dict, bool]:
        """Người dùng chủ động tạo LƯỢT MỚI (job mới, khóa idempotency MỚI) từ job lỗi/đã hủy.

        Với job 'Chờ đối soát' phải có ``confirm_new_generation=True`` (người dùng xác nhận chấp nhận có thể trả
        phí hai lần); job cũ được đóng ('failed', error=replaced_by_new_attempt). Trả về (job mới, created)."""
        old = self.db.get("jobs", job_id)
        if not old:
            raise KeyError(job_id)
        st = old["status"]
        if st == "unknown":
            if not confirm_new_generation:
                raise JobStateError("Tác vụ đang 'Chờ đối soát': có thể dịch vụ đã nhận và tính phí. Hãy 'Kiểm tra "
                                    "trạng thái' trước, hoặc xác nhận tạo lượt mới.")
        elif st not in ("failed", "cancelled"):
            raise JobStateError("Chỉ gửi lại tác vụ đã lỗi, đã hủy hoặc đang chờ đối soát.")
        if not idempotency_key or idempotency_key == old["idempotency_key"]:
            raise JobStateError("Lượt mới cần khóa chống trùng (idempotency key) mới.")
        new, created = self.create(kind=old["kind"], idempotency_key=idempotency_key, project_id=old["project_id"],
                                   scene_id=old["scene_id"], provider=old["provider"], paid=bool(old["paid"]),
                                   request=old["request"], cost_estimate=old.get("cost_estimate"),
                                   message="Đang chờ (lượt mới do người dùng xác nhận)" if st == "unknown" else "Đang chờ")
        if st == "unknown":
            self.db.execute("UPDATE jobs SET status='failed', error='replaced_by_new_attempt', message=?, "
                            "finished_at=?, updated_at=? WHERE id=? AND status='unknown'",
                            (f"Đã đối soát: người dùng xác nhận tạo lượt mới ({new['id']})", now(), now(), job_id))
        return new, created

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
                              remote_workers=int(s.get("workers", "remote", default=4)),
                              lease_seconds=float(s.get("jobs", "lease_seconds", default=DEFAULT_LEASE_SECONDS)))
    return _manager


def reset_manager(m: JobManager | None = None) -> None:
    global _manager
    _manager = m

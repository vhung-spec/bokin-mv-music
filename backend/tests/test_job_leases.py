"""Hàng đợi nhiều worker: nhận việc nguyên tử bằng thẻ thuê, gia hạn, thu hồi khi hết hạn, bảo vệ lượt tính phí.

Mỗi "worker" là một JobManager với KẾT NỐI SQLite RIÊNG trên cùng tệp CSDL của fixture `client` (như một tiến trình
khác). Loại tác vụ dùng tên riêng cho từng bài (lt_xxx) nên manager nhúng trong app không nhận chúng.
"""
import os
import signal
import subprocess
import sys
import threading
import time
import uuid
from pathlib import Path
from types import SimpleNamespace

import pytest

from bokin import providers
from bokin import service as S
from bokin.config import get_settings
from bokin.db import Database, get_db
from bokin.jobs import UNKNOWN_MSG, JobContext, JobManager, JobStateError, LeaseLost, get_manager
from bokin.providers.base import BaseProvider, MediaResult

LEASE = 1.0
BACKEND = Path(__file__).resolve().parents[1]


def key() -> str:
    return uuid.uuid4().hex


def wait_for(pred, timeout: float = 10.0, step: float = 0.02):
    end = time.time() + timeout
    while time.time() < end:
        v = pred()
        if v:
            return v
        time.sleep(step)
    raise TimeoutError("điều kiện không xảy ra kịp")


def job(jid: str) -> dict:
    return get_db().get("jobs", jid)


# ------------------------------------------------------------------ dịch vụ giả: tính phí, có mã yêu cầu
class Ledger:
    """Sổ ghi phía 'dịch vụ': đếm lượt gửi (tính phí), lượt hỏi trạng thái, lượt tải kết quả."""

    def __init__(self):
        self.lock = threading.Lock()
        self.submits: list[tuple[str, str]] = []      # (client_ref, provider_job_id)
        self.by_ref: dict[str, str] = {}
        self.drop_connection: set[str] = set()        # dịch vụ nhận xong thì rớt mạng trước khi app nhận mã
        self.block_submit: dict[str, threading.Event] = {}  # treo lúc gửi tới khi được thả
        self.submit_started: set[str] = set()
        self.polls: dict[str, int] = {}
        self.ready: set[str] = set()
        self.auto_complete = False
        self.fetches: list[str] = []
        self.results: dict[str, list[str]] = {}       # job_id -> các worker đã lưu kết quả

    def submits_for(self, ref: str) -> int:
        return sum(1 for r, _ in self.submits if r == ref)


L = Ledger()


class FakePaidAsyncVideo(BaseProvider):
    name = "fake_paid_async"
    label = "Dịch vụ giả (tính phí)"
    service = "video"
    paid = True
    is_async = True

    def submit(self, req, client_ref: str) -> str:
        with L.lock:
            L.submit_started.add(client_ref)
            ev = L.block_submit.get(client_ref)
        if ev is not None:
            ev.wait(15)
        pjid = "fk_" + uuid.uuid4().hex[:10]
        with L.lock:
            L.submits.append((client_ref, pjid))
            L.by_ref[client_ref] = pjid
        if client_ref in L.drop_connection:
            raise ConnectionError("Mất kết nối sau khi gửi (giả lập)")
        return pjid

    def poll(self, provider_job_id: str) -> dict:
        with L.lock:
            L.polls[provider_job_id] = L.polls.get(provider_job_id, 0) + 1
            done = L.auto_complete or provider_job_id in L.ready
        return {"status": "completed" if done else "running", "progress": 0.5}

    def fetch(self, provider_job_id: str, out_path: Path) -> MediaResult:
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_bytes(b"fake-clip")
        with L.lock:
            L.fetches.append(provider_job_id)
        return MediaResult(path=out_path, model="fake")

    def find(self, client_ref: str, job: dict) -> str | None:
        return L.by_ref.get(client_ref)


def media_handler(tag: str):
    """Handler dùng đúng đường chạy thật service._media_job (submit/poll/fetch qua JobContext)."""
    def h(ctx: JobContext) -> dict:
        j = ctx.job
        out = get_settings().data_dir / "lease_test" / f"{j['id']}.bin"
        _, res = S._media_job(ctx, "video", lambda r: dict(r), out, 30.0)
        ctx.ensure_owner()
        with L.lock:
            L.results.setdefault(j["id"], []).append(tag)
        return {"message": "ok", "worker": tag}
    return h


@pytest.fixture
def lt(client, monkeypatch):
    """Tạo worker (JobManager kết nối riêng) + loại tác vụ riêng cho bài kiểm thử; dọn dẹp sau đó."""
    global L
    L = Ledger()
    monkeypatch.setitem(providers.REGISTRY["video"], FakePaidAsyncVideo.name, FakePaidAsyncVideo)
    managers: list[JobManager] = []
    kind = f"lt_{uuid.uuid4().hex[:6]}"

    def make(wid: str, handler, start: bool = True, lease: float = LEASE) -> JobManager:
        m = JobManager(Database(get_settings().data_dir / "bokin.db"), local_workers=4, lease_seconds=lease,
                       worker_id=wid, sweep_seconds=0.2, dispatch_seconds=0.05)
        m.service_of = lambda j: "video"
        if handler is not None:
            m.register(kind, handler)
        managers.append(m)
        if start:
            m.start()
        return m

    def create(m: JobManager, paid: bool = True, provider: str = "fake_paid_async", request: dict | None = None) -> dict:
        j, created = m.create(kind=kind, idempotency_key=key(), provider=provider, paid=paid, request=request or {})
        assert created
        return j

    yield SimpleNamespace(kind=kind, make=make, create=create)
    for m in managers:
        if not m._stop.is_set():
            m.stop(release=True, timeout=1.0)
    get_db().execute("UPDATE jobs SET status='cancelled', lease_token=NULL, lease_until=NULL "
                     "WHERE kind=? AND status IN ('queued','submitting','submitted','running','downloading')", (kind,))


# ------------------------------------------------------------------ (a) nhận việc nguyên tử
def test_two_workers_claim_same_job_once(lt):
    m1 = lt.make("wk-a1", None, start=False)
    m2 = lt.make("wk-a2", None, start=False)
    for _ in range(25):
        j = lt.create(m1, paid=False)
        barrier = threading.Barrier(2)
        tokens: dict[str, str | None] = {}

        def claim(m):
            barrier.wait()
            tokens[m.worker_id] = m._claim(j["id"])

        th = [threading.Thread(target=claim, args=(m,)) for m in (m1, m2)]
        [x.start() for x in th]
        [x.join() for x in th]
        winners = [w for w, tok in tokens.items() if tok]
        assert len(winners) == 1, tokens
        row = job(j["id"])
        assert row["status"] == "running" and row["lease_token"] == tokens[winners[0]]
        assert row["worker_id"] == winners[0] and row["lease_until"] > time.time()
        get_db().execute("UPDATE jobs SET status='cancelled', lease_token=NULL WHERE id=?", (j["id"],))

    # chạy thật: hai worker cùng quét hàng đợi -> mỗi job chạy ĐÚNG MỘT lần
    calls: dict[str, list[str]] = {}
    lock = threading.Lock()

    def counting(tag):
        def h(ctx):
            with lock:
                calls.setdefault(ctx.job_id, []).append(tag)
            time.sleep(0.03)
            ctx.progress(0.5, "đang chạy")
            return {"message": "xong", "worker": tag}
        return h

    w1 = lt.make("wk-b1", counting("wk-b1"))
    w2 = lt.make("wk-b2", counting("wk-b2"))
    jobs = [lt.create(w1, paid=False) for _ in range(16)]
    wait_for(lambda: all(job(j["id"])["status"] == "succeeded" for j in jobs), timeout=20)
    assert sorted(calls) == sorted(j["id"] for j in jobs)
    assert all(len(v) == 1 for v in calls.values()), calls
    for j in jobs:
        row = job(j["id"])
        assert row["result"]["worker"] == row["worker_id"] == calls[j["id"]][0]
        assert row["lease_token"] is None


# ------------------------------------------------------------------ (b) rớt mạng sau khi gửi -> Chờ đối soát
def test_connection_lost_after_submit_goes_unknown_never_resubmits(lt):
    a = lt.make("wk-c1", media_handler("A"), start=False)
    j = lt.create(a)
    L.drop_connection.add(j["id"])
    a.start()
    row = wait_for(lambda: (r := job(j["id"]))["status"] == "unknown" and r)
    assert row["message"] == UNKNOWN_MSG and not row["provider_job_id"] and row["lease_token"] is None
    assert L.submits_for(j["id"]) == 1
    # app/worker khởi động lại, thẻ thuê cũ hết hạn, quét thu hồi nhiều lần -> vẫn Chờ đối soát, không gửi lại
    a.stop(release=False)
    time.sleep(LEASE + 0.3)
    b = lt.make("wk-c2", media_handler("B"))
    b.recover()
    time.sleep(0.6)
    assert job(j["id"])["status"] == "unknown"
    assert L.submits_for(j["id"]) == 1
    # không tự tạo lượt mới khi chưa xác nhận
    with pytest.raises(JobStateError):
        b.retry_as_new(j["id"], key())
    # 'Kiểm tra trạng thái': dịch vụ tìm thấy yêu cầu -> gắn mã -> worker theo dõi tiếp và tải kết quả
    found = providers.get_provider("video", "fake_paid_async").find(j["id"], job(j["id"]))
    assert found == L.by_ref[j["id"]]
    L.ready.add(found)
    row = b.attach_provider_job(j["id"], found)
    assert row["status"] == "queued" and row["provider_job_id"] == found
    row = wait_for(lambda: (r := job(j["id"]))["status"] == "succeeded" and r)
    assert row["provider_job_id"] == found and row["result"]["worker"] == "B"
    assert L.submits_for(j["id"]) == 1
    assert L.fetches.count(found) == 1 and L.results[j["id"]] == ["B"]
    # gắn lại / gắn mã trùng bị từ chối
    with pytest.raises(JobStateError):
        b.attach_provider_job(j["id"], found)
    j2 = lt.create(b)
    b.cancel(j2["id"])
    get_db().execute("UPDATE jobs SET status='unknown' WHERE id=?", (j2["id"],))
    with pytest.raises(JobStateError):
        b.attach_provider_job(j2["id"], found)


def test_worker_dies_while_submitting_then_attach(lt):
    """Tiến trình chết đúng lúc đang gửi (đã ghi 'submitting', dịch vụ đã nhận): hết hạn thuê -> Chờ đối soát."""
    a = lt.make("wk-d1", media_handler("A"), start=False)
    j = lt.create(a)
    gate = threading.Event()
    L.block_submit[j["id"]] = gate
    a.start()
    wait_for(lambda: j["id"] in L.submit_started and job(j["id"])["status"] == "submitting")
    a.stop(release=False)          # sập: không dọn dẹp, không gia hạn
    b = lt.make("wk-d2", media_handler("B"))
    row = wait_for(lambda: (r := job(j["id"]))["status"] == "unknown" and r, timeout=LEASE + 5)
    assert row["message"] == UNKNOWN_MSG and row["lease_token"] is None
    gate.set()                     # dịch vụ trả mã cho tiến trình đã chết -> không ai lưu được
    wait_for(lambda: L.submits_for(j["id"]) == 1)
    time.sleep(0.5)
    b.recover()
    assert job(j["id"])["status"] == "unknown" and not job(j["id"])["provider_job_id"]
    assert L.submits_for(j["id"]) == 1
    pjid = providers.get_provider("video", "fake_paid_async").find(j["id"], job(j["id"]))
    L.ready.add(pjid)
    b.attach_provider_job(j["id"], pjid)
    row = wait_for(lambda: (r := job(j["id"]))["status"] == "succeeded" and r)
    assert row["provider_job_id"] == pjid and L.submits_for(j["id"]) == 1 and L.results[j["id"]] == ["B"]


def test_late_provider_id_after_lease_loss_is_rescued(lt):
    """Worker còn sống nhưng bị treo quá hạn thuê khi đang gửi: job sang Chờ đối soát; khi dịch vụ trả mã muộn,
    mã vẫn được lưu và job được theo dõi tiếp (không gửi lại)."""
    a = lt.make("wk-e1", media_handler("A"), start=False)   # không start: không có luồng gia hạn
    j = lt.create(a)
    gate = threading.Event()
    L.block_submit[j["id"]] = gate
    L.auto_complete = True
    tok = a._claim(j["id"])
    ctx = JobContext(a, j["id"], tok)
    th = threading.Thread(target=a._run, args=(ctx,))
    th.start()
    wait_for(lambda: j["id"] in L.submit_started)
    time.sleep(LEASE + 0.2)
    b = lt.make("wk-e2", media_handler("B"))
    wait_for(lambda: job(j["id"])["status"] == "unknown")
    gate.set()
    th.join(5)
    row = wait_for(lambda: (r := job(j["id"]))["status"] == "succeeded" and r)
    assert row["provider_job_id"] == L.by_ref[j["id"]] and row["result"]["worker"] == "B"
    assert L.submits_for(j["id"]) == 1 and L.results[j["id"]] == ["B"]
    assert ctx.halt == "lost"


# ------------------------------------------------------------------ (c) khởi động lại khi đang chờ clip
def test_restart_while_polling_continues_without_resubmit(lt):
    a = lt.make("wk-f1", media_handler("A"))
    j = lt.create(a)
    row = wait_for(lambda: (r := job(j["id"]))["provider_job_id"] and r["status"] == "running"
                   and L.polls.get(r["provider_job_id"], 0) >= 1 and r)
    pjid = row["provider_job_id"]
    a.stop(release=False)          # sập giữa lúc đang hỏi trạng thái
    time.sleep(0.4)
    row = job(j["id"])
    assert row["status"] == "running" and row["lease_token"] and row["worker_id"] == "wk-f1"
    b = lt.make("wk-f2", media_handler("B"))
    wait_for(lambda: job(j["id"])["worker_id"] == "wk-f2", timeout=LEASE + 5)
    polls_before = L.polls[pjid]
    wait_for(lambda: L.polls[pjid] > polls_before)   # chủ mới hỏi tiếp đúng mã cũ
    L.ready.add(pjid)
    row = wait_for(lambda: (r := job(j["id"]))["status"] == "succeeded" and r)
    assert row["provider_job_id"] == pjid and row["attempts"] == 1
    assert L.submits_for(j["id"]) == 1
    assert L.fetches == [pjid] and L.results[j["id"]] == ["B"]
    assert row["result"]["worker"] == "B" and row["worker_id"] == "wk-f2"


# ------------------------------------------------------------------ (d) mất quyền thì không ghi được
def test_worker_that_lost_lease_cannot_write(lt):
    go = threading.Event()
    seen: dict = {}

    def slow_a(ctx):
        ctx.progress(0.1, "A bắt đầu")
        go.wait(10)                      # A bị treo quá hạn thuê
        try:
            ctx.progress(0.9, "A ghi tiếp")
        except LeaseLost:
            seen["progress_rejected"] = True
        return {"message": "A xong", "who": "A"}

    a = lt.make("wk-g1", slow_a, start=False)
    j = lt.create(a, paid=False, provider="sketch")
    tok_a = a._claim(j["id"])
    assert tok_a
    ctx_a = JobContext(a, j["id"], tok_a)
    th = threading.Thread(target=a._run, args=(ctx_a,))
    th.start()
    wait_for(lambda: job(j["id"])["progress"] >= 0.1)
    time.sleep(LEASE + 0.2)              # không ai gia hạn cho A
    b = lt.make("wk-g2", lambda ctx: {"message": "B xong", "who": "B"})
    row = wait_for(lambda: (r := job(j["id"]))["status"] == "succeeded" and r)
    assert row["result"]["who"] == "B" and row["worker_id"] == "wk-g2"
    go.set()
    th.join(5)
    assert seen.get("progress_rejected") is True
    row = job(j["id"])
    assert row["status"] == "succeeded" and row["result"]["who"] == "B" and row["message"] == "B xong"
    # mọi lần ghi bằng thẻ cũ đều bị CSDL từ chối
    stale = JobContext(a, j["id"], tok_a)
    with pytest.raises(LeaseLost):
        stale.set_status("failed", "ghi đè")
    with pytest.raises(LeaseLost):
        JobContext(a, j["id"], tok_a).heartbeat(force=True)
    assert a._finish(JobContext(a, j["id"], tok_a), {"status": "failed"}) is False
    assert job(j["id"])["status"] == "succeeded"


# ------------------------------------------------------------------ dừng êm
def test_graceful_stop_releases_by_rule(lt):
    block = threading.Event()
    started: set[str] = set()

    def h(ctx):
        r = ctx.job["request"]
        ctx.progress(0.1)
        if r["mode"] == "paid_submitting":
            ctx.mark_submitting()
        elif r["mode"] == "submitted":
            ctx.mark_submitting()
            ctx.mark_submitted("fk_graceful")
            ctx.set_status("running")
        started.add(ctx.job_id)
        if r["mode"] == "polling":        # vòng chờ có gọi ctx -> dừng ngay khi worker dừng
            while not block.wait(0.02):
                ctx.check_cancel()
        else:                             # kẹt trong một lời gọi dài
            block.wait(10)
        ctx.progress(0.9)
        return {"message": "không được lưu"}

    a = lt.make("wk-h1", h)
    j_paid = lt.create(a, paid=True, request={"mode": "paid_submitting"})
    j_new = lt.create(a, paid=False, request={"mode": "not_submitted"})
    j_sub = lt.create(a, paid=True, request={"mode": "submitted"})
    j_poll = lt.create(a, paid=False, request={"mode": "polling"})
    ids = [j_paid["id"], j_new["id"], j_sub["id"], j_poll["id"]]
    wait_for(lambda: started >= set(ids))
    a.stop(release=True, timeout=0.5)
    st = {i: job(i) for i in ids}
    assert st[j_paid["id"]]["status"] == "unknown" and st[j_paid["id"]]["message"] == UNKNOWN_MSG
    assert st[j_new["id"]]["status"] == "queued" and not st[j_new["id"]]["provider_job_id"]
    assert st[j_sub["id"]]["status"] == "queued" and st[j_sub["id"]]["provider_job_id"] == "fk_graceful"
    assert st[j_poll["id"]]["status"] == "queued"
    assert all(s["lease_token"] is None for s in st.values())
    block.set()
    time.sleep(0.3)                       # luồng cũ chạy tiếp nhưng không ghi được gì
    assert {i: job(i)["status"] for i in ids} == {i: s["status"] for i, s in st.items()}


def test_cancel_is_seen_by_other_process(lt):
    def h(ctx):
        while True:
            ctx.check_cancel()
            time.sleep(0.02)

    a = lt.make("wk-i1", h)
    j = lt.create(a, paid=False)
    wait_for(lambda: job(j["id"])["status"] == "running")
    other = JobManager(Database(get_settings().data_dir / "bokin.db"), worker_id="web")   # tiến trình web
    other.cancel(j["id"])
    wait_for(lambda: job(j["id"])["status"] == "cancelled")


# ------------------------------------------------------------------ tiến trình worker thật
def test_worker_process_claims_and_stops_gracefully(client, monkeypatch):
    # manager nhúng trong app tạm không nhận script_story để tiến trình worker nhận
    monkeypatch.delitem(get_manager().handlers, "script_story")
    st = client.post("/api/projects", json={"name": "Worker riêng", "brief": {"idea": "thử worker tiến trình riêng"}}).json()
    pid = st["project"]["id"]
    jb = client.post(f"/api/projects/{pid}/script/story", json={"provider": "template", "idempotency_key": key()}).json()
    jid = jb["id"]
    env = dict(os.environ, PYTHONPATH=str(BACKEND))
    log = open(get_settings().data_dir / "worker_test.log", "wb")
    proc = subprocess.Popen([sys.executable, "-m", "bokin.worker", "--worker-id", "wk-proc-1", "--drain-seconds", "3"],
                            cwd=str(BACKEND), env=env, stdout=log, stderr=subprocess.STDOUT)
    try:
        row = wait_for(lambda: (r := job(jid))["status"] in ("succeeded", "failed") and r, timeout=40, step=0.1)
        assert row["status"] == "succeeded", row
        assert row["worker_id"] == "wk-proc-1"
    finally:
        proc.send_signal(signal.SIGTERM)
        try:
            rc = proc.wait(15)
        except subprocess.TimeoutExpired:
            proc.kill()
            rc = None
        log.close()
    assert rc == 0, (get_settings().data_dir / "worker_test.log").read_text(errors="replace")[-3000:]


# ------------------------------------------------------------------ nâng cấp CSDL cũ
def test_old_database_is_migrated_and_recovered(tmp_path):
    import sqlite3
    path = tmp_path / "old.db"
    con = sqlite3.connect(path)
    con.executescript("""
    CREATE TABLE jobs (id TEXT PRIMARY KEY, project_id TEXT, scene_id TEXT, kind TEXT NOT NULL,
      idempotency_key TEXT NOT NULL UNIQUE, status TEXT NOT NULL, provider TEXT, provider_job_id TEXT,
      paid INTEGER NOT NULL DEFAULT 0, request TEXT NOT NULL DEFAULT '{}', result TEXT, error TEXT, message TEXT,
      progress REAL NOT NULL DEFAULT 0, cost_estimate REAL, cost_actual REAL, attempts INTEGER NOT NULL DEFAULT 0,
      created_at TEXT NOT NULL, updated_at TEXT NOT NULL, submitted_at TEXT, finished_at TEXT);
    INSERT INTO jobs (id, kind, idempotency_key, status, paid, provider_job_id, created_at, updated_at) VALUES
      ('j_paid', 'video', 'k1', 'submitting', 1, NULL, 'x', 'x'),
      ('j_track', 'video', 'k2', 'running', 1, 'pj_9', 'x', 'x'),
      ('j_local', 'export', 'k3', 'running', 0, NULL, 'x', 'x'),
      ('j_free', 'video', 'k4', 'submitting', 0, NULL, 'x', 'x');
    """)
    con.commit()
    con.close()
    db = Database(path)
    db2 = Database(path)  # tiến trình thứ hai khởi động cùng lúc: không lỗi "duplicate column"
    cols = {r[1] for r in db.execute("PRAGMA table_info(jobs)")}
    assert {"lease_token", "lease_until", "worker_id", "claimed_at", "cancel_requested"} <= cols
    m = JobManager(db2, worker_id="wk-mig")
    got = {r["id"]: r["status"] for r in m.recover()}
    assert got == {"j_paid": "unknown", "j_track": "queued", "j_local": "queued", "j_free": "queued"}
    assert db.get("jobs", "j_paid")["message"] == UNKNOWN_MSG
    assert db.get("jobs", "j_track")["provider_job_id"] == "pj_9"
    assert m.recover() == []

"""Hàng việc cho TRÌNH CHẠY GOOGLE FLOW NỀN (tools/flow_agent) — tạo ảnh/video bằng credit gói, không qua API.

Trình chạy là một chương trình nhỏ chạy trên máy có Chrome đã đăng nhập Google (máy chủ hoặc một PC Windows).
Nó hỏi app việc cần làm, mở Flow bằng Chrome chạy nền (không hiện giao diện), tạo, rồi gửi tệp kết quả về.

- Xác thực bằng mã bí mật dùng chung: biến môi trường BOKIN_FLOW_AGENT_TOKEN ở máy chủ và ở trình chạy.
- Mỗi việc (flow_tasks) gắn 1-1 với một tác vụ ảnh/video của app (jobs) => tiến độ, hủy, chống gửi trùng như dịch vụ khác.
- Trình chạy báo "submitting" ngay TRƯỚC khi bấm Tạo trong Flow và "submitted" ngay sau: nếu mất kết nối sau đó
  thì app báo "có thể đã trừ credit" và KHÔNG tự tạo lại.
"""
from __future__ import annotations

import hmac
import json
import os
import shutil
import time
from pathlib import Path

from fastapi import APIRouter, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse

from . import storage
from .config import get_settings
from .db import get_db, new_id, now

SCHEMA = """
CREATE TABLE IF NOT EXISTS flow_tasks (
  id TEXT PRIMARY KEY, job_id TEXT NOT NULL UNIQUE, project_id TEXT, scene_id TEXT, kind TEXT NOT NULL,
  payload TEXT NOT NULL, status TEXT NOT NULL, agent_id TEXT, progress REAL DEFAULT 0, message TEXT,
  flow_ref TEXT, result_path TEXT, error TEXT, created_at TEXT NOT NULL, claimed_at TEXT, heartbeat REAL,
  finished_at TEXT
);
CREATE INDEX IF NOT EXISTS ix_flow_tasks_status ON flow_tasks(status, created_at);
CREATE TABLE IF NOT EXISTS flow_agents (
  id TEXT PRIMARY KEY, last_seen REAL NOT NULL, info TEXT NOT NULL
);
"""
ACTIVE_JOB = ("queued", "submitting", "submitted", "running", "downloading")
STALE_SECONDS = 240

router = APIRouter(prefix="/api/flow-agent")


def ensure_schema() -> None:
    db = get_db()
    with db.lock:
        db.conn.executescript(SCHEMA)


def cfg() -> dict:
    return {"token_env": "BOKIN_FLOW_AGENT_TOKEN", "stale_seconds": STALE_SECONDS, **(get_settings().get("flow_agent") or {})}


def _token() -> str:
    return os.environ.get(cfg()["token_env"], "")


def enabled() -> bool:
    """Trình chạy nền nằm NGOÀI luồng sản xuất mặc định: chỉ nhận việc khi quản trị bật [flow_agent] enabled
    (hoặc đã chọn flow_auto làm dịch vụ mặc định cho ảnh/video)."""
    s = get_settings()
    return bool(cfg().get("enabled")) or "flow_auto" in (s.get("image", "provider"), s.get("video", "provider"))


def _check(request: Request) -> None:
    if not enabled():
        raise HTTPException(403, "Trình chạy Google Flow nền đang tắt ([flow_agent] enabled = false)")
    tok = _token()
    if not tok:
        raise HTTPException(403, f"Máy chủ chưa đặt {cfg()['token_env']} — chưa bật trình chạy Google Flow")
    got = request.headers.get("x-agent-token", "")
    if not hmac.compare_digest(got.encode(), tok.encode()):
        raise HTTPException(401, "Sai mã trình chạy (X-Agent-Token)")


def _row(tid: str) -> dict:
    with get_db().lock:
        r = get_db().conn.execute("SELECT * FROM flow_tasks WHERE id=?", (tid,)).fetchone()
    if not r:
        raise HTTPException(404, "Không có việc này")
    d = dict(r)
    d["payload"] = json.loads(d["payload"])
    return d


def _update(tid: str, **vals) -> None:
    if not vals:
        return
    sets = ",".join(f"{k}=?" for k in vals)
    with get_db().lock:
        get_db().conn.execute(f"UPDATE flow_tasks SET {sets} WHERE id=?", (*vals.values(), tid))


# ------------------------------------------------------------------ phía app (dịch vụ flow_auto gọi)

def create_task(job: dict, kind: str, payload: dict) -> str:
    ensure_schema()
    with get_db().lock:
        r = get_db().conn.execute("SELECT id FROM flow_tasks WHERE job_id=?", (job["id"],)).fetchone()
        if r:
            return r["id"]
        tid = new_id("ft")
        get_db().conn.execute(
            "INSERT INTO flow_tasks (id, job_id, project_id, scene_id, kind, payload, status, created_at) VALUES (?,?,?,?,?,?,?,?)",
            (tid, job["id"], job.get("project_id"), job.get("scene_id"), kind, json.dumps(payload, ensure_ascii=False),
             "queued", now()))
    return tid


def task_for_job(job_id: str) -> dict | None:
    ensure_schema()
    with get_db().lock:
        r = get_db().conn.execute("SELECT id FROM flow_tasks WHERE job_id=?", (job_id,)).fetchone()
    return _row(r["id"]) if r else None


def task(tid: str) -> dict:
    return _row(tid)


def is_stale(t: dict) -> bool:
    return t["status"] in ("claimed", "running", "submitting", "submitted") and \
        (time.time() - float(t.get("heartbeat") or 0)) > float(cfg()["stale_seconds"])


def agents(max_age: float = 90) -> list[dict]:
    ensure_schema()
    with get_db().lock:
        rows = get_db().conn.execute("SELECT * FROM flow_agents ORDER BY last_seen DESC").fetchall()
    out = []
    for r in rows:
        info = json.loads(r["info"])
        age = time.time() - r["last_seen"]
        out.append({"id": r["id"], "age": round(age, 1), "online": age <= max_age, **info})
    return out


def queue_stats() -> dict:
    ensure_schema()
    with get_db().lock:
        rows = get_db().conn.execute("SELECT status, COUNT(*) n FROM flow_tasks GROUP BY status").fetchall()
    return {r["status"]: r["n"] for r in rows}


# ------------------------------------------------------------------ API cho trình chạy

@router.post("/hello")
async def hello(request: Request):
    """Trình chạy báo trạng thái định kỳ (đã đăng nhập Google chưa, Flow mở được không...)."""
    _check(request)
    ensure_schema()
    body = await request.json()
    aid = str(body.get("agent_id") or "agent")[:64]
    info = {k: body.get(k) for k in ("version", "logged_in", "flow_ok", "message", "machine", "browser", "mode",
                                      "credits", "needs_attention", "busy")}
    with get_db().lock:
        get_db().conn.execute("INSERT INTO flow_agents (id, last_seen, info) VALUES (?,?,?) "
                              "ON CONFLICT(id) DO UPDATE SET last_seen=excluded.last_seen, info=excluded.info",
                              (aid, time.time(), json.dumps(info, ensure_ascii=False)))
    return {"ok": True, "server_time": time.time()}


@router.post("/claim")
async def claim(request: Request):
    """Nhận việc cũ nhất còn chờ (chỉ việc mà tác vụ app còn hiệu lực — đã hủy thì bỏ qua)."""
    _check(request)
    ensure_schema()
    body = await request.json()
    aid = str(body.get("agent_id") or "agent")[:64]
    kinds = [k for k in (body.get("kinds") or ["image", "video"]) if k in ("image", "video")]
    db = get_db()
    with db.lock:
        rows = db.conn.execute(
            f"SELECT t.id, j.status AS job_status FROM flow_tasks t JOIN jobs j ON j.id=t.job_id "
            f"WHERE t.status='queued' AND t.kind IN ({','.join('?' * len(kinds))}) ORDER BY t.created_at", kinds).fetchall()
        tid = None
        for r in rows:
            if r["job_status"] not in ACTIVE_JOB:
                db.conn.execute("UPDATE flow_tasks SET status='cancelled', finished_at=? WHERE id=?", (now(), r["id"]))
                continue
            cur = db.conn.execute("UPDATE flow_tasks SET status='claimed', agent_id=?, claimed_at=?, heartbeat=?, "
                                  "message=? WHERE id=? AND status='queued'",
                                  (aid, now(), time.time(), "Trình chạy đã nhận việc", r["id"]))
            if cur.rowcount == 1:
                tid = r["id"]
                break
    if not tid:
        return {"task": None}
    t = _row(tid)
    p = t["payload"]
    base = str(request.base_url).rstrip("/")
    inputs = [{"name": i["name"], "role": i["role"], "label": i.get("label", ""),
               "url": f"{base}/api/flow-agent/tasks/{tid}/input/{k}"} for k, i in enumerate(p.get("inputs") or [])]
    return {"task": {"id": tid, "kind": t["kind"], "prompt": p["prompt"], "aspect": p.get("aspect", "16:9"),
                     "duration": p.get("duration", 8), "model": p.get("model", ""), "count": p.get("count", 1),
                     "project_name": p.get("project_name", "BOKIN MV"), "scene_code": p.get("scene_code", ""),
                     "inputs": inputs}}


@router.get("/tasks/{tid}/input/{idx}")
def task_input(tid: str, idx: int, request: Request):
    _check(request)
    t = _row(tid)
    items = t["payload"].get("inputs") or []
    if idx < 0 or idx >= len(items):
        raise HTTPException(404, "Không có tệp đầu vào này")
    path = storage.abs_path(items[idx]["path"])
    if not path or not path.exists():
        raise HTTPException(404, "Tệp đầu vào không còn trên máy chủ")
    return FileResponse(path, filename=items[idx]["name"])


@router.post("/tasks/{tid}/state")
async def task_state(tid: str, request: Request):
    """Tiến độ: running (đang chuẩn bị) -> submitting (sắp bấm Tạo) -> submitted (Flow đã nhận) -> ... ."""
    _check(request)
    body = await request.json()
    t = _row(tid)
    if t["status"] in ("done", "failed", "cancelled"):
        return {"ok": False, "cancelled": t["status"] == "cancelled"}
    st = body.get("state")
    vals: dict = {"heartbeat": time.time()}
    if st in ("running", "submitting", "submitted"):
        vals["status"] = st
    if body.get("progress") is not None:
        vals["progress"] = float(body["progress"])
    if body.get("message"):
        vals["message"] = str(body["message"])[:300]
    if body.get("flow_ref"):
        vals["flow_ref"] = str(body["flow_ref"])[:500]
    _update(tid, **vals)
    job = get_db().get("jobs", t["job_id"])
    cancelled = bool(job and job["status"] not in ACTIVE_JOB)
    return {"ok": True, "cancelled": cancelled}


@router.post("/tasks/{tid}/result")
async def task_result(tid: str, request: Request, file: UploadFile = File(...), meta: str = Form("{}")):
    _check(request)
    t = _row(tid)
    ext = Path(file.filename or "").suffix.lower()
    allowed = {".png", ".jpg", ".jpeg", ".webp"} if t["kind"] == "image" else {".mp4", ".mov", ".webm"}
    if ext not in allowed:
        ext = ".png" if t["kind"] == "image" else ".mp4"
    out = storage.project_dir(t["project_id"]) / "cache" / f"flow_{tid}{ext}"
    out.parent.mkdir(parents=True, exist_ok=True)
    with open(out, "wb") as f:
        shutil.copyfileobj(file.file, f, 1024 * 1024)
    if out.stat().st_size < 1000:
        out.unlink(missing_ok=True)
        raise HTTPException(400, "Tệp kết quả rỗng hoặc hỏng")
    try:
        m = json.loads(meta or "{}")
    except json.JSONDecodeError:
        m = {}
    _update(tid, status="done", result_path=storage.rel(out), finished_at=now(), heartbeat=time.time(), progress=1.0,
            message="Đã nhận kết quả từ Google Flow", flow_ref=str(m.get("flow_ref") or t.get("flow_ref") or "")[:500])
    return {"ok": True}


@router.post("/tasks/{tid}/fail")
async def task_fail(tid: str, request: Request):
    _check(request)
    body = await request.json()
    t = _row(tid)
    err = str(body.get("error") or "Lỗi không rõ ở trình chạy Flow")[:1000]
    if body.get("retry") and t["status"] in ("claimed", "running"):
        # chưa bấm Tạo trong Flow (chưa tốn credit): trả việc về hàng chờ cho lần sau
        _update(tid, status="queued", agent_id=None, message=f"Thử lại sau: {err[:200]}", heartbeat=None)
        return {"ok": True, "requeued": True}
    spent = t["status"] in ("submitting", "submitted") or bool(body.get("credits_maybe_spent"))
    _update(tid, status="failed", error=err + (" (có thể đã trừ credit Flow)" if spent else ""), finished_at=now())
    return {"ok": True}


def media_path(t: dict) -> Path | None:
    return storage.abs_path(t["result_path"]) if t.get("result_path") else None

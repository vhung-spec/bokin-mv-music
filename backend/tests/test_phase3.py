"""Giai đoạn 3: đăng nhập/phân quyền, góp ý theo mốc thời gian, nhật ký, ngân sách, báo cáo chi phí, đăng YouTube."""
import subprocess
import uuid
from pathlib import Path

import httpx
from fastapi.testclient import TestClient

from conftest import SAMPLES, wait_jobs


def key():
    return uuid.uuid4().hex


def setup(client, n=3):
    st = client.post("/api/projects", json={"name": "Mẹ ơi con về", "brief": {"idea": "con về quê", "genre": "bolero"}}).json()
    pid = st["project"]["id"]
    with open(SAMPLES / "me_oi_con_ve_57s.mp3", "rb") as f:
        client.post(f"/api/projects/{pid}/audio", files={"file": ("a.mp3", f, "audio/mpeg")})
    client.put(f"/api/projects/{pid}/lyrics", json={"raw": (SAMPLES / "me_oi_con_ve_57s.lrc").read_text()})
    st = client.post(f"/api/projects/{pid}/scenes/segment", json={"count": n}).json()
    for s in st["scenes"]:
        client.post(f"/api/projects/{pid}/scenes/{s['id']}/images/generate", json={"provider": "sketch", "idempotency_key": key()})
    wait_jobs(client, pid)
    st = client.get(f"/api/projects/{pid}").json()
    for s in st["scenes"]:
        client.post(f"/api/projects/{pid}/scenes/{s['id']}/images/{s['images'][0]['id']}/approve")
    return pid, client.get(f"/api/projects/{pid}").json()


def test_auth_roles_comments_audit(client):
    from bokin.config import get_settings
    from bokin.main import app
    s = get_settings()
    s.data["auth"]["enabled"] = True
    try:
        anon = TestClient(app)
        r = anon.get("/api/projects")
        assert r.status_code == 401 and r.json()["code"] == "auth_required"
        assert anon.get("/api/health").status_code == 200
        me = anon.get("/api/auth/me").json()
        assert me["auth"] is True and me["user"] is None and me["needs_setup"] is True
        assert anon.get("/").status_code == 200  # giao diện vẫn mở để hiện màn hình đăng nhập

        admin = TestClient(app)
        r = admin.post("/api/auth/setup", json={"username": "QuanTri", "password": "matkhau123", "display_name": "Anh Quản trị"})
        assert r.status_code == 200 and r.json()["user"]["role"] == "admin"
        assert anon.post("/api/auth/setup", json={"username": "khac", "password": "matkhau123"}).status_code == 403
        assert admin.get("/api/auth/me").json()["user"]["username"] == "quantri"

        assert admin.post("/api/users", json={"username": "dung", "password": "ngan", "role": "editor"}).status_code == 400
        ed = admin.post("/api/users", json={"username": "dung", "password": "dungdung1", "role": "editor", "display_name": "Dũng"}).json()
        rv = admin.post("/api/users", json={"username": "lan", "password": "lanlan123", "role": "reviewer", "display_name": "Lan"}).json()
        assert ed["role_name"] == "Người dựng" and rv["role_name"] == "Người duyệt"
        assert admin.post("/api/users", json={"username": "dung", "password": "dungdung1", "role": "editor"}).status_code == 400
        assert admin.patch(f"/api/users/{admin.get('/api/auth/me').json()['user']['id']}", json={"role": "editor"}).status_code == 400

        editor, reviewer = TestClient(app), TestClient(app)
        assert editor.post("/api/auth/login", json={"username": "dung", "password": "sai-mat-khau"}).status_code == 401
        assert editor.post("/api/auth/login", json={"username": "dung", "password": "dungdung1"}).status_code == 200
        assert reviewer.post("/api/auth/login", json={"username": "LAN", "password": "lanlan123"}).status_code == 200
        assert editor.get("/api/users").status_code == 403

        pid = editor.post("/api/projects", json={"name": "Dự án có phân quyền"}).json()["project"]["id"]
        # người dựng không tự đặt ngân sách; quản trị thì được
        assert editor.patch(f"/api/projects/{pid}", json={"settings": {"budget": 5}}).status_code == 403
        assert admin.patch(f"/api/projects/{pid}", json={"settings": {"budget": 5}}).status_code == 200
        assert editor.patch(f"/api/projects/{pid}", json={"name": "Đổi tên", "settings": {"budget": 5}}).status_code == 200

        # người duyệt: xem được, không sửa được, góp ý theo mốc thời gian được
        assert reviewer.get(f"/api/projects/{pid}").status_code == 200
        r = reviewer.patch(f"/api/projects/{pid}", json={"name": "x"})
        assert r.status_code == 403 and "góp ý" in r.json()["detail"]
        st = reviewer.post(f"/api/projects/{pid}/comments", json={"text": "Đoạn 0:12 ánh sáng tối quá", "t": 12.5}).json()
        c = st["comments"][0]
        assert c["username"] == "Lan" and c["t"] == 12.5 and c["status"] == "open"
        st = editor.patch(f"/api/comments/{c['id']}", json={"status": "resolved"}).json()
        assert st["comments"][0]["status"] == "resolved" and st["comments"][0]["resolved_by"] == "Dũng"

        audit = admin.get(f"/api/projects/{pid}/audit").json()
        acts = [(a["username"], a["action"]) for a in audit]
        assert ("lan", "Góp ý") in acts and ("dung", "Cập nhật góp ý") in acts and ("quantri", "Sửa dự án") in acts
        assert ("dung", "Sửa dự án") in acts
        assert not any(a["action"] == "Sửa dự án" and a["username"] == "lan" for a in audit)  # bị chặn thì không ghi

        # khóa tài khoản: phiên cũ mất hiệu lực, không đăng nhập lại được
        admin.patch(f"/api/users/{rv['id']}", json={"active": False})
        assert reviewer.get(f"/api/projects/{pid}").status_code == 401
        assert reviewer.post("/api/auth/login", json={"username": "lan", "password": "lanlan123"}).status_code == 401
        # cookie giả mạo bị từ chối
        forged = TestClient(app, cookies={"bokin_session": "dXNfeHx8OTk5OTk5OTk5OXxhYmM="})
        assert forged.get("/api/projects").status_code == 401
        editor.post("/api/auth/logout")
        editor.cookies.clear()
        assert editor.get("/api/projects").status_code == 401
    finally:
        s.data["auth"]["enabled"] = False


def test_budget_and_cost_report(client):
    pid, st = setup(client)
    sid = st["scenes"][0]["id"]
    client.patch(f"/api/projects/{pid}", json={"settings": {"budget": 0.5}})
    plan = client.post(f"/api/projects/{pid}/motion/estimate", json={"scene_ids": [sid], "provider": "elevenlabs", "variants": 1}).json()
    assert plan["budget"]["budget"] == 0.5 and plan["cost_total"] > 0.5
    r = client.post(f"/api/projects/{pid}/motion/generate", json={"scene_ids": [sid], "provider": "elevenlabs", "variants": 1, "idempotency_key": key()})
    assert r.status_code == 400 and "Vượt ngân sách" in r.json()["detail"]
    assert not [j for j in client.get(f"/api/projects/{pid}/jobs").json() if j["kind"] == "video"]
    client.patch(f"/api/projects/{pid}", json={"settings": {"budget": 50}})
    r = client.post(f"/api/projects/{pid}/motion/generate", json={"scene_ids": [sid], "provider": "elevenlabs", "variants": 1, "idempotency_key": key()})
    assert r.status_code == 200
    wait_jobs(client, pid)
    b = client.get(f"/api/projects/{pid}").json()["budget"]
    assert b["spent"] == plan["cost_total"] and b["remaining"] == round(50 - plan["cost_total"], 4)
    rep = client.get("/api/reports/costs").json()
    month = rep["cac_thang"][0]
    rep = client.get("/api/reports/costs", params={"month": month}).json()
    row = next(r for r in rep["dong"] if r["project_id"] == pid and r["kind"] == "video")
    assert row["provider"] == "elevenlabs" and row["chi_phi"] == plan["cost_total"] and rep["tong"] >= row["chi_phi"]
    csv = client.get("/api/reports/costs.csv", params={"month": month})
    assert csv.status_code == 200 and "elevenlabs" in csv.text and csv.text.startswith("﻿")


def test_youtube_upload(client, mock_url, monkeypatch):
    pid, st = setup(client)
    d = client.get(f"/api/projects/{pid}/youtube/defaults").json()
    assert d["configured"] is False and "YOUTUBE_CLIENT_ID" in d["status"]
    assert d["meta"]["title"] == "Mẹ ơi con về" and "Lời bài hát:" in d["meta"]["description"] and d["meta"]["privacy"] == "private"
    j = client.post(f"/api/projects/{pid}/export", json={"kind": "final", "idempotency_key": key()}).json()
    wait_jobs(client, pid, 900)
    ex_id = client.get(f"/api/jobs/{j['id']}").json()["result"]["export_id"]
    body = {"export_id": ex_id, "title": "Mẹ ơi con về (MV)", "description": "MV thử", "tags": ["bolero"],
            "privacy": "unlisted", "captions": True}
    assert client.post(f"/api/projects/{pid}/youtube", json={**body, "idempotency_key": key()}).status_code == 400

    for k in ("YOUTUBE_CLIENT_ID", "YOUTUBE_CLIENT_SECRET", "YOUTUBE_REFRESH_TOKEN"):
        monkeypatch.setenv(k, "test-" + k.lower())
    th = client.post(f"/api/projects/{pid}/youtube/thumbnail", json={"title": "Mẹ ơi con về"}).json()
    data = Path(client.get("/api/settings").json()["data_dir"])
    out = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "stream=width,height", "-of", "csv=p=0", str(data / th["path"])],
                         capture_output=True, text=True).stdout.strip()
    assert out == "1280,720"
    t0 = max([r["t"] for r in httpx.get(f"{mock_url}/_mock/requests").json()] or [0])
    k = key()
    job = client.post(f"/api/projects/{pid}/youtube", json={**body, "thumbnail": th["path"], "idempotency_key": k}).json()
    again = client.post(f"/api/projects/{pid}/youtube", json={**body, "thumbnail": th["path"], "idempotency_key": k}).json()
    assert again["id"] == job["id"]
    wait_jobs(client, pid)
    job = client.get(f"/api/jobs/{job['id']}").json()
    assert job["status"] == "succeeded", job.get("error")
    res = job["result"]
    assert res["url"].startswith("https://youtu.be/") and res["privacy"] == "unlisted"
    assert job["provider_job_id"] == res["video_id"]
    log = [r for r in httpx.get(f"{mock_url}/_mock/requests").json() if r["t"] > t0]
    kinds = [r["kind"] for r in log]
    assert kinds.count("yt_upload") == 1 and "yt_thumbnail" in kinds and "yt_captions" in kinds
    init = next(r["body"] for r in log if r["kind"] == "yt_init")
    up = next(r["body"] for r in log if r["kind"] == "yt_upload")
    mp4 = data / next(e for e in client.get(f"/api/projects/{pid}").json()["exports"] if e["id"] == ex_id)["path"]
    assert init["privacy"] == "unlisted" and init["lang"] == "vi" and up["is_mp4"] and up["bytes"] == mp4.stat().st_size
    assert next(r["body"] for r in log if r["kind"] == "yt_thumbnail")["is_jpeg"]
    assert next(r["body"] for r in log if r["kind"] == "yt_captions")["has_vi_srt"]
    # bản nháp không đăng được
    dj = client.post(f"/api/projects/{pid}/export", json={"kind": "draft", "idempotency_key": key()}).json()
    wait_jobs(client, pid, 900)
    draft_id = client.get(f"/api/jobs/{dj['id']}").json()["result"]["export_id"]
    yj = client.post(f"/api/projects/{pid}/youtube", json={**body, "export_id": draft_id, "idempotency_key": key()}).json()
    wait_jobs(client, pid)
    yj = client.get(f"/api/jobs/{yj['id']}").json()
    assert yj["status"] == "failed" and "bản MV cuối" in yj["error"]


def test_import_rejects_non_zip(client):
    r = client.post("/api/projects/import", files={"file": ("x.bokin.zip", b"khong phai zip", "application/zip")})
    assert r.status_code == 400 and "không phải gói" in r.json()["detail"].lower()

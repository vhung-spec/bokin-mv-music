"""1.4 Đợt 1 — duyệt toàn bài: ghi chú "Cần sửa" theo mốc phát, quyết định duyệt gắn với ảnh + điểm cắt,
đánh dấu cảnh bị ảnh hưởng khi nguồn đổi, phân loại cảnh khi xuất, việc đang chờ, nâng cấp CSDL 1.3."""
import sqlite3
import uuid
from pathlib import Path

import pytest

from conftest import SAMPLES, wait_jobs


def key():
    return uuid.uuid4().hex


@pytest.fixture(scope="module")
def proj(client):
    """Bài 56 s, 4 cảnh đã duyệt ảnh (ảnh nháp miễn phí)."""
    c = client
    pid = c.post("/api/projects", json={"name": "Duyệt toàn bài", "brief": {"idea": "mẹ chờ con"}}).json()["project"]["id"]
    song = next(SAMPLES.glob("*.mp3"), None) or SAMPLES / "lipsync_test" / "mix.mp3"
    with open(song, "rb") as f:
        c.post(f"/api/projects/{pid}/audio", files={"file": (song.name, f, "audio/mpeg")})
    st = c.post(f"/api/projects/{pid}/scenes/segment", json={"count": 4}).json()
    for s in st["scenes"]:
        c.post(f"/api/projects/{pid}/scenes/{s['id']}/images/generate", json={"provider": "sketch", "idempotency_key": key()})
    wait_jobs(c, pid)
    st = c.get(f"/api/projects/{pid}").json()
    for s in st["scenes"]:
        c.post(f"/api/projects/{pid}/scenes/{s['id']}/images/{s['images'][0]['id']}/approve")
    return pid


def test_old_project_shows_not_reviewed(client, proj):
    st = client.get(f"/api/projects/{proj}").json()
    assert st["review"]["state"] == "chua_duyet"
    assert st["review"]["last"] is None and st["review"]["scenes"] == {}


def test_fix_note_at_playhead_links_scene_and_context(client, proj):
    c = client
    st = c.get(f"/api/projects/{proj}").json()
    s2 = st["scenes"][1]
    t = round(s2["start"] + 0.7, 2)
    st = c.post(f"/api/projects/{proj}/comments", json={"kind": "fix", "tag": "trang_phuc", "t": t, "area": "duyet"}).json()
    note = [x for x in st["comments"] if x["kind"] == "fix"][-1]
    assert note["scene_id"] == s2["id"], "ghi chú phải gắn đúng cảnh theo mốc phát"
    assert note["t"] == t and note["text"] == "Sai trang phục" and note["tag"] == "trang_phuc"
    assert note["context"]["image_id"] == s2["approved_image_id"] and note["context"]["image_version"] == 1
    assert note["context"]["start"] == s2["start"] and note["context"]["area"] == "duyet"
    # chưa chốt được khi còn ghi chú cần sửa
    r = c.post(f"/api/projects/{proj}/review", json={"decision": "approved"})
    assert r.status_code == 400 and "cần sửa" in r.json()["detail"]
    # lưu lượt xem "còn cần sửa" thì được
    st = c.post(f"/api/projects/{proj}/review", json={"decision": "needs_fix", "note": "sai áo cảnh 2"}).json()
    assert st["review"]["state"] == "can_sua" and st["review"]["last"]["open_fixes"] == 1
    # sửa xong -> đánh dấu đã xử lý (kèm ghi chú cách sửa)
    st = c.patch(f"/api/comments/{note['id']}", json={"status": "resolved", "resolved_note": "đổi áo bà ba nâu"}).json()
    done = next(x for x in st["comments"] if x["id"] == note["id"])
    assert done["status"] == "resolved" and done["resolved_note"] == "đổi áo bà ba nâu"


def test_approve_snapshot_then_changes_mark_affected_scenes(client, proj):
    c = client
    st = c.post(f"/api/projects/{proj}/review", json={"decision": "approved", "watched": {"from": 0, "to": 56}}).json()
    assert st["review"]["state"] == "da_duyet" and st["review"]["approved"]["scenes"] == len(st["scenes"])
    rv = c.get(f"/api/projects/{proj}/review").json()["reviews"][0]
    snap = {r["scene_id"]: r for r in rv["snapshot"]}
    for s in st["scenes"]:
        assert snap[s["id"]]["image_id"] == s["approved_image_id"]
        assert snap[s["id"]]["start"] == round(s["start"], 3) and snap[s["id"]]["end"] == round(s["end"], 3)
    assert rv["summary"]["audio"]["path"] == st["project"]["audio"]["path"]
    # đổi ảnh cảnh 1 (v2) + dời điểm cắt cảnh 3/4
    s1, s3 = st["scenes"][0], st["scenes"][2]
    c.post(f"/api/projects/{proj}/scenes/{s1['id']}/images/generate", json={"provider": "sketch", "idempotency_key": key()})
    wait_jobs(c, proj)
    st = c.get(f"/api/projects/{proj}").json()
    v2 = next(i for i in st["scenes"][0]["images"] if i["version"] == 2)
    c.post(f"/api/projects/{proj}/scenes/{s1['id']}/unlock")
    assert c.post(f"/api/projects/{proj}/scenes/{s1['id']}/images/{v2['id']}/approve").status_code == 200
    st = c.post(f"/api/projects/{proj}/scenes/{s3['id']}/cut", json={"end": round(s3["end"] - 0.5, 2)}).json()
    rvs = st["review"]
    assert rvs["state"] == "da_duyet_co_thay_doi"
    codes = {sid: {r["code"] for r in rs} for sid, rs in rvs["scenes"].items()}
    assert codes[s1["id"]] == {"anh"}
    assert "diem_cat" in codes[s3["id"]] and "diem_cat" in codes[st["scenes"][3]["id"]]
    assert st["scenes"][1]["id"] not in codes, "cảnh không đổi không bị đánh dấu"
    # khu vực xuất: cảnh đổi nằm trong nhóm "cần duyệt lại"
    chk = c.get(f"/api/projects/{proj}/export/check").json()
    assert chk["counts"]["still_temp"] == len(st["scenes"]) and chk["counts"]["clip"] == 0
    re_ids = {x["scene_id"] for x in chk["groups"]["recheck"]}
    assert {s1["id"], s3["id"]} <= re_ids
    # chốt lại -> hết đánh dấu
    st = c.post(f"/api/projects/{proj}/review", json={"decision": "approved"}).json()
    assert st["review"]["state"] == "da_duyet" and st["review"]["scenes"] == {}


def test_export_groups_intentional_still_and_temp_ack(client, proj):
    c = client
    st = c.get(f"/api/projects/{proj}").json()
    s4 = st["scenes"][3]
    c.patch(f"/api/projects/{proj}/scenes/{s4['id']}", json={"data": {"hold_still": True}})
    chk = c.get(f"/api/projects/{proj}/export/check").json()
    assert [x["scene_id"] for x in chk["groups"]["still_intent"]] == [s4["id"]]
    assert chk["counts"]["still_temp"] == len(st["scenes"]) - 1
    temp_ids = [x["scene_id"] for x in chk["groups"]["still_temp"]]
    job = c.post(f"/api/projects/{proj}/export", json={"kind": "final", "idempotency_key": key(), "temp_ack": temp_ids}).json()
    wait_jobs(c, proj)
    ex = next(e for e in c.get(f"/api/projects/{proj}").json()["exports"] if e["job_id"] == job["id"])
    assert sorted(ex["report"]["temp_stills"]) == sorted(temp_ids)
    assert ex["report"]["temp_ack"]["scenes"] == temp_ids
    assert ex["report"]["counts"] == {"clip": 0, "still": len(st["scenes"]), "temp": len(temp_ids)}


def test_inbox_lists_pending_work(client, proj):
    c = client
    st = c.get(f"/api/projects/{proj}").json()
    c.post(f"/api/projects/{proj}/comments", json={"kind": "fix", "tag": "lap_goc", "t": st["scenes"][0]["start"] + 0.2})
    items = [i for i in c.get("/api/inbox").json()["items"] if i["project_id"] == proj]
    fix = next(i for i in items if i["kind"] == "can_sua")
    assert fix["count"] == 1 and fix["href"].endswith("/duyet/ghi-chu") and fix["priority"] == 1


def test_bundle_roundtrip_keeps_review_and_notes(client, proj, tmp_path):
    c = client
    before = c.get(f"/api/projects/{proj}").json()
    z = c.get(f"/api/projects/{proj}/bundle", params={"exports": "none"}).content
    c.delete(f"/api/projects/{proj}")
    r = c.post("/api/projects/import", files={"file": ("p.bokin.zip", z, "application/zip")})
    assert r.status_code == 200, r.text
    after = c.get(f"/api/projects/{proj}").json()
    assert [s["id"] for s in after["scenes"]] == [s["id"] for s in before["scenes"]]
    assert {x["id"] for x in after["comments"]} == {x["id"] for x in before["comments"]}
    assert after["review"]["approved"]["id"] == before["review"]["approved"]["id"]
    assert after["review"]["state"] == before["review"]["state"]


def test_migrates_13_database(tmp_path):
    """CSDL 1.3 (bảng comments thiếu cột kind/tag/context, chưa có bảng reviews) mở được và giữ dữ liệu."""
    from bokin import db as dbm
    path = tmp_path / "old.db"
    con = sqlite3.connect(path)
    con.executescript("""
    CREATE TABLE comments (id TEXT PRIMARY KEY, project_id TEXT NOT NULL, scene_id TEXT, t REAL, text TEXT NOT NULL,
      user_id TEXT, username TEXT, status TEXT NOT NULL DEFAULT 'open', created_at TEXT NOT NULL,
      resolved_by TEXT, resolved_at TEXT);
    INSERT INTO comments VALUES ('cm_old','pj_x','sc_1',12.5,'áo khác cảnh trước',NULL,'duyệt',
      'open','2026-11-01T00:00:00',NULL,NULL);
    """)
    con.commit()
    con.close()
    d = dbm.Database(path)
    row = d.get("comments", "cm_old")
    assert row["kind"] == "note" and row["tag"] is None and row["context"] is None and row["text"] == "áo khác cảnh trước"
    assert d.all("reviews") == []
    d2 = dbm.Database(path)  # mở lần hai (nhiều tiến trình) không lỗi
    assert d2.get("comments", "cm_old")["t"] == 12.5

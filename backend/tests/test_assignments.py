"""1.4 Đợt 2 — giao cảnh, nhận clip, trả sửa.

Kiểm: nguồn của lượt (ảnh / mốc / khung) giữ đúng lúc giao; clip nộp muộn từ gói cũ (sau khi đổi V1 -> V2 và dời điểm
cắt) gắn đúng lượt và báo nguồn đã đổi; hai người duyệt cùng lúc thấy xung đột; trả sửa ghi lý do + mốc và tạo lượt
mới; nộp lại tạo lượt mới; tên tệp sai -> gắn lượt đang mở của cảnh đã chọn; phiếu việc + gói (manifest mở rộng);
bản dịch lỗi -> sửa tay / thử lại; clip hát thiếu đoạn; dự án cũ chưa có lượt giao hiện đúng trạng thái."""
import io
import json
import uuid
import zipfile
from pathlib import Path

import pytest

from conftest import wait_jobs
from test_flow_takes import flow_import as _flow_import, mp4, project_with_images, scene_image, upload_image


def flow_import(c, pid, path, filename, sid):
    r = _flow_import(c, pid, path, filename, sid)
    assert r.status_code == 200, r.text
    return r.json()


def key():
    return uuid.uuid4().hex


def board(c, pid):
    return c.get(f"/api/projects/{pid}/assignments").json()


def row(b, sid):
    return next(r for r in b["rows"] if r["scene_id"] == sid)


def assign(c, pid, ids, **kw):
    body = {"scene_ids": ids, "assignee": kw.pop("assignee", "Lan"), "due": kw.pop("due", "2026-12-20"),
            "tool": kw.pop("tool", "kling"), **kw}
    r = c.post(f"/api/projects/{pid}/assignments", json=body)
    assert r.status_code == 200, r.text
    return r.json()


@pytest.fixture(scope="module")
def proj(client):
    c = client
    pid, scenes, imgs = project_with_images(c, "Giao việc 1.4", n=4, seed0=40)
    # cảnh 2 hát nhép, có chỉ dẫn chuyển động tiếng Việt
    c.patch(f"/api/projects/{pid}/scenes/{scenes[1]['id']}", json={"data": {
        "lipsync": True, "section": "hat", "motion": {"subject": "mẹ khẽ ngẩng lên nhìn ra cổng", "camera": "máy đẩy chậm vào mặt"},
        "desc": {"action": "mẹ ngồi bên hiên chờ con"}}})
    return {"pid": pid, "scenes": scenes, "imgs": imgs}


def test_assign_round_source_ticket_and_pack(client, proj):
    c, pid, sc = client, proj["pid"], proj["scenes"]
    b = board(c, pid)
    assert {r["work"] for r in b["rows"]} == {"san_sang"} and all(r["round"] is None for r in b["rows"])
    res = assign(c, pid, [sc[0]["id"], sc[1]["id"]], end_frame=True)
    assert len(res["created"]) == 2 and not res["skipped"]
    r2 = row(res["board"], sc[1]["id"])
    assert r2["work"] == "da_giao" and r2["round"] == 1 and r2["assignee"] == "Lan" and r2["due"] == "2026-12-20"
    cur = r2["current"]
    code = res["board"]["project_code"]
    assert cur["code"] == f"{code}_C02_imgV01_take01"
    src = cur["source"]
    assert src["image_id"] == proj["imgs"][sc[1]["id"]]["id"] and src["image_version"] == 1
    assert src["frame_start"] == round(sc[1]["start"] * 24) and src["frame_end"] == round(sc[1]["end"] * 24)
    assert src["lipsync"] is True and src["end_frame"] == proj["imgs"][sc[2]["id"]]["id"]
    tk = cur["ticket"]
    assert "HÁT NHÉP" in tk["can_tao"] and "khung" in tk["do_dai"] and tk["giu"]
    # giao lại cảnh đang mở -> chỉ đổi người / hạn, không tạo lượt trùng
    res2 = assign(c, pid, [sc[1]["id"]], assignee="Hoa", due="2026-12-22")
    assert res2["created"] == [] and res2["updated"] == [cur["id"]]
    assert row(res2["board"], sc[1]["id"])["assignee"] == "Hoa" and row(res2["board"], sc[1]["id"])["round"] == 1
    # gói theo lượt: manifest mở rộng + phiếu việc + ảnh cuối
    z = zipfile.ZipFile(io.BytesIO(c.get(f"/api/projects/{pid}/assignments/pack",
                                         params={"ids": ",".join(res["created"])}).content))
    names = z.namelist()
    man = json.loads(z.read(next(n for n in names if n.endswith("manifest.json"))))
    items = man["scenes"]
    m2 = next(x for x in items if x["scene_id"] == sc[1]["id"])
    assert m2["take_code"] == cur["code"] and m2["frame_end"] == src["frame_end"] and m2["fps"] == 24
    assert m2["assignment"]["round"] == 1 and m2["assignment"]["source"]["image_version"] == 1
    assert any(n.endswith("_anh_cuoi.png") or "_anh_cuoi." in n for n in names)
    prompts = z.read(next(n for n in names if n.endswith("prompts.txt"))).decode()
    assert "CẦN TẠO" in prompts and "GIỮ NGUYÊN" in prompts
    csv = z.read(next(n for n in names if n.endswith(".csv"))).decode("utf-8-sig")
    assert "luot" in csv.splitlines()[0] and "nguoi_phu_trach" in csv.splitlines()[0]


def test_skips_unapproved_and_intentional_still(client, proj):
    c, pid, sc = client, proj["pid"], proj["scenes"]
    c.patch(f"/api/projects/{pid}/scenes/{sc[3]['id']}", json={"data": {"hold_still": True}})
    res = assign(c, pid, [sc[3]["id"]])
    assert res["created"] == [] and "ảnh tĩnh chủ đích" in res["skipped"][0]["reason"]
    assert row(res["board"], sc[3]["id"])["work"] == "anh_tinh"
    c.patch(f"/api/projects/{pid}/scenes/{sc[3]['id']}", json={"data": {"hold_still": False}})


def test_late_clip_from_old_pack_links_to_its_round_after_v2_and_cut_shift(client, proj):
    """Giao V1 -> đổi sang V2 + dời điểm cắt -> nhập clip từ gói cũ: gắn lượt 1, báo nguồn đổi, duyệt phải xác nhận."""
    c, pid, sc = client, proj["pid"], proj["scenes"]
    sid = sc[1]["id"]
    cur = row(board(c, pid), sid)["current"]
    upload_image(c, pid, sid, scene_image(99), name="v2.png")      # V2 được duyệt
    c.post(f"/api/projects/{pid}/scenes/{sid}/cut", json={"end": round(sc[1]["end"] - 0.5, 2)})
    r = row(board(c, pid), sid)
    assert r["work"] == "da_giao", "trạng thái công việc không bị trộn với trạng thái nguồn"
    assert r["source_state"] == "doi" and {x["code"] for x in r["source_changes"]} >= {"anh", "diem_cat"}
    st = flow_import(c, pid, mp4(c, "late.mp4"), f"{cur['code']}.mp4", sid)
    info = st["flow_import"]
    assert info["assignment"]["id"] == cur["id"] and info["assignment"]["match"] == "ma_luot"
    assert info["image_version"] == 1, "clip gắn đúng ảnh V1 của lượt"
    assert any("nguồn đã đổi" in w for w in info["warnings"])
    r = row(board(c, pid), sid)
    assert r["work"] == "da_nop" and r["current"]["clip_id"] == info["record_id"] and r["round"] == 1
    # duyệt khi nguồn đã đổi: phải xác nhận
    bad = c.post(f"/api/assignments/{cur['id']}/approve", json={"expected_rev": r["current"]["rev"]})
    assert bad.status_code == 400 and "Nguồn đã đổi" in bad.json()["detail"]
    ok = c.post(f"/api/assignments/{cur['id']}/approve", json={"expected_rev": r["current"]["rev"], "accept_source_change": True})
    assert ok.status_code == 200, ok.text
    r = row(ok.json(), sid)
    assert r["work"] == "da_duyet" and r["approved_clip_id"] == info["record_id"]
    assert r["current"]["history"][-1]["source_changes"], "lịch sử ghi lại nguồn đã đổi lúc duyệt"


def test_two_reviewers_conflict_and_return_creates_new_round(client, proj):
    c, pid, sc = client, proj["pid"], proj["scenes"]
    sid = sc[0]["id"]
    cur = row(board(c, pid), sid)["current"]
    st = flow_import(c, pid, mp4(c, "c1.mp4"), f"{cur['code']}.mp4", sid)
    r = row(board(c, pid), sid)
    rev = r["current"]["rev"]
    assert r["work"] == "da_nop"
    # người duyệt A trả sửa ở mốc 1.2 s; người duyệt B (vẫn thấy rev cũ) bấm duyệt -> xung đột, không ghi đè
    ra = c.post(f"/api/assignments/{cur['id']}/return", json={"expected_rev": rev, "reason": "khau_hinh",
                                                             "note": "môi lệch nửa nhịp ở chữ 'về'", "t": 1.2})
    assert ra.status_code == 200, ra.text
    rb = c.post(f"/api/assignments/{cur['id']}/approve", json={"expected_rev": rev})
    assert rb.status_code == 409 and "trả sửa" in rb.json()["detail"]
    b = ra.json()["board"]
    r = row(b, sid)
    assert r["work"] == "can_sua" and r["round"] == 2 and r["returns"] == 1
    first = next(x for x in r["rounds"] if x["round"] == 1)
    assert first["status"] == "tra" and first["return_reason"] == "khau_hinh" and first["return_t"] == 1.2
    nxt = r["current"]
    assert nxt["parent_id"] == cur["id"] and nxt["code"].endswith("take02") and nxt["code"] != cur["code"]
    assert nxt["ticket"]["tra_sua"]["note"].startswith("môi lệch") and nxt["ticket"]["tra_sua"]["t"] == 1.2
    live = c.get(f"/api/projects/{pid}/scenes/{sid}/ticket").json()["ticket"]  # phiếu xem trực tiếp cũng kèm trả sửa
    assert live["tra_sua"]["round"] == 1 and live["tra_sua"]["t"] == 1.2
    # việc đang chờ: cảnh bị trả sửa
    items = [i for i in c.get("/api/inbox").json()["items"] if i["project_id"] == pid]
    assert any(i["kind"] == "giao_sua" and i["href"].endswith("giao-viec/can-sua") for i in items)
    # clip bản cũ (mã lượt 1) về muộn -> vào lượt con đang mở
    st = flow_import(c, pid, mp4(c, "c1b.mp4"), f"{cur['code']}.mp4", sid)
    assert st["flow_import"]["assignment"]["id"] == nxt["id"] and st["flow_import"]["assignment"]["match"] == "luot_con"
    # nộp lại lần nữa cho lượt 2 -> lượt 3 (giữ lịch sử từng lần nộp)
    st = flow_import(c, pid, mp4(c, "c1c.mp4"), f"{nxt['code']}.mp4", sid)
    a3 = st["flow_import"]["assignment"]
    assert a3["round"] == 3 and a3["id"] != nxt["id"]
    r = row(board(c, pid), sid)
    assert [x["status"] for x in r["rounds"]] == ["tra", "nop", "nop"] and r["work"] == "da_nop"


def test_wrong_filename_goes_to_open_round_of_chosen_scene(client, proj):
    c, pid, sc = client, proj["pid"], proj["scenes"]
    sid = sc[2]["id"]
    res = assign(c, pid, [sid], assignee="Minh")
    st = flow_import(c, pid, mp4(c, "x.mp4"), "kling_download_final(3).mp4", sid)
    a = st["flow_import"]["assignment"]
    assert a["id"] == res["created"][0] and a["match"] == "canh"


def test_cancel_and_stale_rev(client, proj):
    c, pid, sc = client, proj["pid"], proj["scenes"]
    sid = sc[3]["id"]
    aid = assign(c, pid, [sid])["created"][0]
    cur = row(board(c, pid), sid)["current"]
    assert c.patch(f"/api/assignments/{aid}", json={"expected_rev": cur["rev"], "due": "2026-12-30"}).status_code == 200
    stale = c.post(f"/api/assignments/{aid}/cancel", json={"expected_rev": cur["rev"]})
    assert stale.status_code == 409 and "đổi người / hạn" in stale.json()["detail"]
    cur = row(board(c, pid), sid)["current"]
    r = c.post(f"/api/assignments/{aid}/cancel", json={"expected_rev": cur["rev"]})
    assert r.status_code == 200 and row(r.json(), sid)["work"] == "san_sang"


def test_short_sung_clip_shows_missing_portion(client):
    c = client
    pid, scenes, imgs = project_with_images(c, "Clip thiếu đoạn", n=2, seed0=70)
    sid = scenes[0]["id"]
    c.patch(f"/api/projects/{pid}/scenes/{sid}", json={"data": {"lipsync": True, "section": "hat"}})
    aid = assign(c, pid, [sid])["created"][0]
    code = row(board(c, pid), sid)["current"]["code"]
    flow_import(c, pid, mp4(c, "short2s.mp4"), f"{code}.mp4", sid)
    r = row(board(c, pid), sid)
    m = r["missing"]
    assert m and m["while_singing"] and abs(m["seconds"] - (scenes[0]["end"] - scenes[0]["start"] - 2)) < 0.1
    assert r["current"]["id"] == aid


def test_translation_error_manual_edit_and_retry(client, proj):
    c, pid, sc = client, proj["pid"], proj["scenes"]
    sid = sc[1]["id"]
    # dịch vụ mẫu offline không dịch được -> lỗi ghi vào cảnh, không mất chỉ dẫn tiếng Việt
    c.post(f"/api/projects/{pid}/translate", json={"scene_ids": [sid], "provider": "template", "idempotency_key": key()})
    wait_jobs(c, pid)
    t = c.get(f"/api/projects/{pid}/scenes/{sid}/ticket").json()
    assert t["translation"]["status"] == "loi" and "Sửa bản tiếng Anh bằng tay" in t["translation"]["error"]
    assert t["ticket"]["prompt_en"] is None and t["motion_vi"]["subject"].startswith("mẹ khẽ")
    # sửa tay
    t = c.put(f"/api/projects/{pid}/scenes/{sid}/motion-en", json={
        "subject": "the mother slowly lifts her head toward the gate", "camera": "slow push-in on her face",
        "action": "mother waits on the porch", "keep": "brown ao ba ba, grey bun"}).json()
    assert t["translation"]["status"] == "sua_tay"
    pe = t["ticket"]["prompt_en"]
    assert "slow push-in" in pe and "lip sync" in pe and "mẹ" not in pe.lower()
    assert t["ticket"]["lyrics_vi"] is not None  # lời tiếng Việt để ở trường riêng, không trộn vào prompt
    # sửa chỉ dẫn tiếng Việt -> bản dịch thành "cũ"
    c.patch(f"/api/projects/{pid}/scenes/{sid}", json={"data": {"motion": {"subject": "mẹ đứng dậy", "camera": "máy đẩy chậm vào mặt"}}})
    assert c.get(f"/api/projects/{pid}/scenes/{sid}/ticket").json()["translation"]["status"] == "cu"
    # dịch lại bằng dịch vụ thật (giả lập) -> ok
    c.post(f"/api/projects/{pid}/translate", json={"scene_ids": [sid], "provider": "openai", "idempotency_key": key()})
    wait_jobs(c, pid)
    t = c.get(f"/api/projects/{pid}/scenes/{sid}/ticket").json()
    assert t["translation"]["status"] == "ok", t["translation"]
    assert "(mock)" in t["ticket"]["prompt_en"]


def test_presets_editable_and_used_in_prompt(client, proj):
    c, pid, sc = client, proj["pid"], proj["scenes"]
    ps = c.get("/api/tool-presets").json()
    k = next(p for p in ps if p["tool"] == "kling")
    ps = c.put("/api/tool-presets", json={**k, "prompt_prefix": "[KLING 2.1 PRO]", "max_seconds": 5}).json()
    assert next(p for p in ps if p["id"] == k["id"])["prompt_prefix"] == "[KLING 2.1 PRO]"
    t = c.get(f"/api/projects/{pid}/scenes/{sc[1]['id']}/ticket", params={"tool": "kling"}).json()
    assert t["ticket"]["prompt_en"].startswith("[KLING 2.1 PRO]")


def test_legacy_clip_without_rounds_and_bundle_roundtrip(client, proj):
    c = client
    pid, scenes, imgs = project_with_images(c, "Dự án cũ có clip", n=2, seed0=80)
    sid = scenes[0]["id"]
    st = c.post(f"/api/projects/{pid}/scenes/{sid}/clips/upload",
                files={"file": ("old.mp4", mp4(c, "old.mp4").read_bytes(), "video/mp4")}).json()
    cl = next(s for s in st["scenes"] if s["id"] == sid)["clips"][0]
    c.post(f"/api/projects/{pid}/scenes/{sid}/clips/approve", json={"clip_id": cl["id"]})
    r = row(board(c, pid), sid)
    assert r["work"] == "da_co_clip" and r["legacy"] and r["assignee"] is None and r["due"] is None
    assert row(board(c, pid), scenes[1]["id"])["work"] == "san_sang"
    # đóng gói / mở lại giữ lượt giao
    pid2 = proj["pid"]
    before = board(c, pid2)
    z = c.get(f"/api/projects/{pid2}/bundle", params={"exports": "none"}).content
    c.delete(f"/api/projects/{pid2}")
    assert c.post("/api/projects/import", files={"file": ("p.bokin.zip", z, "application/zip")}).status_code == 200
    after = board(c, pid2)
    for a, b in zip(before["rows"], after["rows"]):
        assert [x["id"] for x in a["rounds"]] == [x["id"] for x in b["rounds"]]
        assert a["work"] == b["work"] and a["round"] == b["round"]


def test_reviewer_may_approve_and_return_only():
    from bokin import auth
    ok = ["/api/assignments/as_1/approve", "/api/assignments/as_1/return", "/api/projects/p/review"]
    no = ["/api/assignments/as_1/cancel", "/api/projects/p/assignments", "/api/assignments/as_1"]
    assert all(any(p.match(x) for p in auth.REVIEWER_WRITE) for x in ok)
    assert not any(any(p.match(x) for p in auth.REVIEWER_WRITE) for x in no)


def test_migrates_13_database_adds_assignment_tables(tmp_path):
    """CSDL tạo bằng đúng SCHEMA của bản 1.3 (lấy từ git) mở được bằng 1.4: thêm bảng lượt giao / preset, giữ dữ liệu."""
    import re
    import sqlite3
    import subprocess
    from bokin import db as dbm
    try:
        old = subprocess.run(["git", "show", "c571c3f:backend/bokin/db.py"], capture_output=True, text=True, check=True,
                             cwd=Path(__file__).parent).stdout
    except (subprocess.CalledProcessError, FileNotFoundError):
        pytest.skip("không có lịch sử git của bản 1.3")
    schema13 = re.search(r'SCHEMA = """(.*?)"""', old, re.S).group(1)
    assert "assignments" not in schema13
    path = tmp_path / "old13.db"
    con = sqlite3.connect(path)
    con.executescript(schema13)
    con.execute("INSERT INTO projects (id, name, created_at, updated_at) VALUES ('pj_old', 'Bài cũ', 'x', 'x')")
    con.commit()
    con.close()
    d = dbm.Database(path)
    assert d.get("projects", "pj_old")["name"] == "Bài cũ"
    assert d.all("assignments") == [] and d.all("tool_presets") == [] and d.all("reviews") == []
    d.insert("assignments", {"id": "as_x", "project_id": "pj_old", "scene_id": "sc_1", "round": 1,
                             "code": "MV001_C01_imgV01_take01", "status": "giao", "source": {"image_version": 1},
                             "history": [], "created_at": "x", "updated_at": "x"})
    a = d.get("assignments", "as_x")
    assert a["rev"] == 1 and a["source"] == {"image_version": 1}
    dbm.Database(path)  # mở lần hai không lỗi

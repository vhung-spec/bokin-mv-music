"""Chế độ "Một ca sĩ hát nhép": ca sĩ khóa cấp dự án, cảnh hát / nhạc dạo, mốc cắt khóa, hát nhép theo đúng đoạn
audio trên timeline, bản ghi lượt hát nhép, xuất 1x + dịch khung, cờ cần cập nhật, kiểm tra phiên bản khi duyệt,
ghim model, hát nhép trên clip nền, ngân sách credit Flow."""
import json
import subprocess
import uuid
from pathlib import Path

import httpx
from PIL import Image

from conftest import SAMPLES, wait_jobs


def key():
    return uuid.uuid4().hex


def data_dir(client):
    return Path(client.get("/api/settings").json()["data_dir"])


def new_project(client, name="Ca sĩ", n=4, **brief):
    st = client.post("/api/projects", json={"name": name, "brief": {"idea": "ca sĩ hát về mẹ", **brief}}).json()
    pid = st["project"]["id"]
    with open(SAMPLES / "me_oi_con_ve_57s.mp3", "rb") as f:
        client.post(f"/api/projects/{pid}/audio", files={"file": ("a.mp3", f, "audio/mpeg")})
    client.put(f"/api/projects/{pid}/lyrics", json={"raw": (SAMPLES / "me_oi_con_ve_57s.lrc").read_text()})
    st = client.post(f"/api/projects/{pid}/scenes/segment", json={"count": n}).json()
    return pid, st


def add_singer_ref(client, pid, color=(200, 160, 130), name="ca_si.png"):
    p = data_dir(client) / f"tmp_{uuid.uuid4().hex[:6]}.png"
    Image.new("RGB", (480, 600), color).save(p)
    with open(p, "rb") as f:
        r = client.post(f"/api/projects/{pid}/refs", files={"file": (name, f, "image/png")},
                        data={"entity_type": "character", "entity_key": "ca_si", "label": "Ca sĩ"})
    return r


def approve_all(client, pid, provider="sketch"):
    st = client.get(f"/api/projects/{pid}").json()
    for s in st["scenes"]:
        client.post(f"/api/projects/{pid}/scenes/{s['id']}/images/generate", json={"provider": provider, "idempotency_key": key()})
    wait_jobs(client, pid)
    st = client.get(f"/api/projects/{pid}").json()
    for s in st["scenes"]:
        client.post(f"/api/projects/{pid}/scenes/{s['id']}/images/{s['images'][0]['id']}/approve")
    return client.get(f"/api/projects/{pid}").json()


def test_mode_default_and_old_projects(client):
    st = client.post("/api/projects", json={"name": "Mới", "brief": {"idea": "x"}}).json()
    assert st["project"]["settings"]["mode"] == "singer" and st["project"]["brief"]["mv_type"] == "Một ca sĩ hát nhép"
    st = client.post("/api/projects", json={"name": "Kể chuyện", "brief": {"mv_type": "Kể chuyện"}}).json()
    assert st["project"]["settings"]["mode"] == "story"
    # dự án cũ (không có settings.mode) vẫn mở được và giữ cách làm kể chuyện
    from bokin import service as S
    from bokin.db import get_db
    pid = st["project"]["id"]
    get_db().update("projects", pid, {"settings": {"fps": 24}})
    assert S.project_mode(S.get_project(pid)) == "story"
    assert client.get(f"/api/projects/{pid}").status_code == 200


def test_singer_lock_sections_and_refs(client):
    pid, st = new_project(client, "Khóa ca sĩ")
    assert client.post(f"/api/projects/{pid}/singer", json={"locked": True}).status_code == 400  # chưa có ảnh
    add_singer_ref(client, pid)
    add_singer_ref(client, pid, (120, 90, 80), "goc_nghieng.png")
    st = client.post(f"/api/projects/{pid}/singer", json={"name": "Ngọc Lan", "locked": True}).json()
    sg = st["project"]["settings"]["singer"]
    assert sg["locked"] and sg["master_ref_id"] and st["project"]["bible"]["characters"][0]["key"] == "ca_si"
    r = add_singer_ref(client, pid)
    assert r.status_code == 400 and "khóa" in r.json()["detail"]
    rid = next(r for r in st["refs"] if r["entity_key"] == "ca_si")["id"]
    assert client.delete(f"/api/projects/{pid}/refs/{rid}").status_code == 400
    # cảnh hát / nhạc dạo theo lời; cảnh hát mặc định hát nhép
    scenes = st["scenes"]
    secs = [s["data"]["section"] for s in scenes]
    assert "hat" in secs and secs[0] == "dao"  # bài mẫu mở đầu bằng nhạc dạo
    assert all(s["data"]["lipsync"] == (s["data"]["section"] == "hat") for s in scenes)
    # ảnh mới của mọi cảnh gửi kèm ảnh ca sĩ (ảnh chủ trước)
    sid = scenes[1]["id"]
    jobs = client.post(f"/api/projects/{pid}/scenes/{sid}/images/generate", json={"provider": "comfyui", "idempotency_key": key()}).json()["jobs"]
    req = client.get(f"/api/jobs/{jobs[0]['id']}").json()["request"]
    assert len(req["ref_ids"]) == 2 and req["ref_ids"][0] == sg["master_ref_id"]
    wait_jobs(client, pid)
    # gợi ý cảnh (mẫu offline) theo chế độ ca sĩ: cảnh hát thấy rõ miệng
    client.post(f"/api/projects/{pid}/script/scenes", json={"provider": "template", "idempotency_key": key(), "n": 2})
    wait_jobs(client, pid)
    st = client.get(f"/api/projects/{pid}").json()
    hat = next(s for s in st["scenes"] if s["data"]["section"] == "hat")
    dao = next(s for s in st["scenes"] if s["data"]["section"] == "dao")
    assert all("mouth clearly visible" in o["image_prompt"] for o in hat["data"]["options"])
    assert all("singing with mouth" not in o["image_prompt"] for o in dao["data"]["options"])


def test_locked_cut_respected(client):
    pid, st = new_project(client, "Khóa điểm cắt", n=5)
    s1 = st["scenes"][1]
    t = round(s1["end"] + 0.4, 3)
    client.post(f"/api/projects/{pid}/scenes/{s1['id']}/cut", json={"end": t})
    client.patch(f"/api/projects/{pid}/scenes/{s1['id']}", json={"data": {"cut_locked": True}})
    r = client.post(f"/api/projects/{pid}/scenes/{s1['id']}/cut", json={"end": t + 0.5})
    assert r.status_code == 400 and "khóa" in r.json()["detail"]
    st = client.post(f"/api/projects/{pid}/scenes/segment", json={"count": 6}).json()
    ends = [s["end"] for s in st["scenes"]]
    assert any(abs(e - t) < 1e-3 for e in ends)  # gợi ý lại giữ đúng mốc đã khóa
    locked = [s for s in st["scenes"] if s["data"].get("cut_locked")]
    assert len(locked) == 1 and abs(locked[0]["end"] - t) < 1e-3


def test_lipsync_take_export_offset_and_short_warning(client, mock_url):
    pid, st = new_project(client, "Hát nhép", n=4)
    st = approve_all(client, pid)
    hat = next(s for s in st["scenes"] if s["data"]["section"] == "hat")
    est = client.post(f"/api/projects/{pid}/motion/estimate", json={"scene_ids": [hat["id"]], "provider": "comfyui", "variants": 1}).json()
    assert est["rows"][0]["lipsync"] is True and est["rows"][0]["generate_seconds"] <= 77 / 16 + 1e-6
    r = client.post(f"/api/projects/{pid}/motion/generate", json={"scene_ids": [hat["id"]], "provider": "comfyui", "variants": 1,
                                                                  "idempotency_key": key()}).json()
    wait_jobs(client, pid)
    job = client.get(f"/api/jobs/{r['jobs'][0]['id']}").json()
    assert job["status"] == "succeeded", job.get("error")
    assert job["request"]["audio_source"] == "mix" and abs(job["request"]["audio_start"] - hat["start"]) < 1e-6
    st = client.get(f"/api/projects/{pid}").json()
    sc = next(s for s in st["scenes"] if s["id"] == hat["id"])
    cl = sc["clips"][0]
    take = cl["params"]["lipsync_take"]
    assert take["take"] == 1 and take["tool"] == "comfyui" and take["audio"]["source"] == "mix"
    assert take["frames"]["start"] == round(hat["start"] * 24) and take["base"]["kind"] == "image"
    client.post(f"/api/projects/{pid}/scenes/{hat['id']}/clips/approve", json={"clip_id": cl["id"]})
    client.patch(f"/api/projects/{pid}/scenes/{hat['id']}", json={"data": {"lipsync_offset_frames": 2}})
    plan = client.get(f"/api/projects/{pid}/export/plan", params={"kind": "final"}).json()
    row = next(r for r in plan["snapshot"] if r["scene_id"] == hat["id"])
    assert row["lipsync"]["offset_frames"] == 2 and row["fit"] == "freeze"
    assert any("hát nhép ngắn hơn cảnh" in w for w in plan["warnings"])  # S2V tối đa ~4,8 s < cảnh
    # dựng đoạn có dịch khung: đúng số khung, khung đầu giữ nguyên 2 khung
    from bokin import render
    from bokin import service as S
    specs, snap, rows, meta = S.build_export_plan(pid, "final")
    spec = next(sp for sp in specs if sp.meta["scene_id"] == hat["id"])
    assert spec.pre_pad == 2 and spec.source_in == 0
    out = data_dir(client) / "tmp_seg.mp4"
    render.render_segment(spec, out, {**meta["cfg"], "width": 320, "height": 180, "preset": "ultrafast", "crf": 30})
    assert render.probe_media(out)["nb_frames"] == spec.frames
    # dịch âm: bỏ 3 khung đầu của clip
    client.patch(f"/api/projects/{pid}/scenes/{hat['id']}", json={"data": {"lipsync_offset_frames": -3}})
    specs, *_ = S.build_export_plan(pid, "final")
    spec = next(sp for sp in specs if sp.meta["scene_id"] == hat["id"])
    assert spec.pre_pad == 0 and abs(spec.source_in - 3 / 24) < 1e-9


def test_needs_update_and_version_conflict(client, mock_url):
    pid, st = new_project(client, "Đổi ảnh khi đang tạo", n=3)
    st = approve_all(client, pid)
    s = st["scenes"][0]
    v1 = s["images"][0]["id"]
    httpx.post(f"{mock_url}/_mock/delay", params={"seconds": 3})
    r = client.post(f"/api/projects/{pid}/motion/generate", json={"scene_ids": [s["id"]], "provider": "comfyui", "variants": 1,
                                                                  "idempotency_key": key()}).json()
    # trong lúc clip từ ảnh v1 đang tạo: tạo + duyệt ảnh v2
    client.post(f"/api/projects/{pid}/scenes/{s['id']}/unlock")
    client.post(f"/api/projects/{pid}/scenes/{s['id']}/images/generate", json={"provider": "sketch", "idempotency_key": key()})
    import time
    end = time.time() + 30
    while time.time() < end:
        imgs = next(x for x in client.get(f"/api/projects/{pid}").json()["scenes"] if x["id"] == s["id"])["images"]
        if len(imgs) == 2:
            break
        time.sleep(0.2)
    v2 = next(i["id"] for i in imgs if i["id"] != v1)
    # người khác đã duyệt v2 trước: người đang xem v1 bấm duyệt -> 409
    assert client.post(f"/api/projects/{pid}/scenes/{s['id']}/images/{v2}/approve", params={"expected": v1}).status_code == 200
    rr = client.post(f"/api/projects/{pid}/scenes/{s['id']}/images/{v1}/approve", params={"expected": v1})
    assert rr.status_code == 409 and rr.json()["code"] == "conflict"
    wait_jobs(client, pid)
    httpx.post(f"{mock_url}/_mock/delay", params={"seconds": 1.5})
    sc = next(x for x in client.get(f"/api/projects/{pid}").json()["scenes"] if x["id"] == s["id"])
    cl = sc["clips"][0]
    assert cl["image_id"] == v1 and sc["approved_image_id"] == v2  # clip nằm trong lịch sử ảnh v1
    assert sc["data"]["needs_update"] is True and sc["approved_clip_id"] is None


def test_model_pinning(client, mock_url):
    pid, st = new_project(client, "Ghim model", n=2)
    sid = st["scenes"][0]["id"]
    client.post(f"/api/projects/{pid}/scenes/{sid}/images/generate", json={"provider": "gemini", "idempotency_key": key()})
    wait_jobs(client, pid)
    pins = client.get(f"/api/projects/{pid}").json()["project"]["settings"]["pinned_models"]
    assert pins["image:gemini"] == "gemini-3-pro-image-preview"
    j = client.post(f"/api/projects/{pid}/scenes/{sid}/images/generate", json={"provider": "gemini", "idempotency_key": key()}).json()["jobs"][0]
    assert client.get(f"/api/jobs/{j['id']}").json()["request"]["model"] == "gemini-3-pro-image-preview"
    wait_jobs(client, pid)
    # model đã ghim biến mất khỏi tài khoản -> dừng, chờ người dựng chọn (không tự đổi)
    client.patch(f"/api/projects/{pid}", json={"settings": {"pinned_models": {"image:gemini": "gemini-da-ngung"}}})
    r = client.post(f"/api/projects/{pid}/scenes/{sid}/images/generate", json={"provider": "gemini", "idempotency_key": key()})
    assert r.status_code == 400 and "gemini-da-ngung" in r.json()["detail"]
    client.patch(f"/api/projects/{pid}", json={"settings": {"pinned_models": {"image:gemini": "gemini-3.1-flash-image"}}})
    j = client.post(f"/api/projects/{pid}/scenes/{sid}/images/generate", json={"provider": "gemini", "idempotency_key": key()}).json()["jobs"][0]
    assert client.get(f"/api/jobs/{j['id']}").json()["request"]["model"] == "gemini-3.1-flash-image"
    wait_jobs(client, pid)


def test_lipsync_on_base_clip(client, mock_url, tmp_path):
    from bokin.config import get_settings
    wf = tmp_path / "latentsync_api.json"
    wf.write_text(json.dumps({
        "1": {"class_type": "VHS_LoadVideo", "inputs": {"video": "{{VIDEO}}", "force_rate": "{{FPS}}"}},
        "2": {"class_type": "LoadAudio", "inputs": {"audio": "{{AUDIO}}"}},
        "3": {"class_type": "LatentSyncNode", "inputs": {"images": ["1", 0], "audio": ["2", 0], "seed": "{{SEED}}"}},
        "12": {"class_type": "SaveVideo", "inputs": {"video": ["3", 0], "filename_prefix": "bokin"}}}))
    cfg = get_settings().data["video"]["comfyui"]
    cfg["workflow_lipsync_video"] = str(wf)
    try:
        pid, st = new_project(client, "Clip nền + hát nhép", n=6)
        st = approve_all(client, pid)
        hat = next(s for s in st["scenes"] if s["data"]["section"] == "hat" and s["end"] - s["start"] < 9)
        # clip nền (không hát nhép) dài hơn cảnh
        client.patch(f"/api/projects/{pid}/scenes/{hat['id']}", json={"data": {"lipsync": False}})
        client.post(f"/api/projects/{pid}/motion/generate", json={"scene_ids": [hat["id"]], "provider": "local_motion",
                                                                  "variants": 1, "idempotency_key": key()})
        wait_jobs(client, pid)
        base = next(s for s in client.get(f"/api/projects/{pid}").json()["scenes"] if s["id"] == hat["id"])["clips"][0]
        t0 = max([r["t"] for r in httpx.get(f"{mock_url}/_mock/requests").json()] or [0])
        job = client.post(f"/api/projects/{pid}/scenes/{hat['id']}/clips/{base['id']}/lipsync",
                          json={"provider": "comfyui", "idempotency_key": key()}).json()
        wait_jobs(client, pid)
        job = client.get(f"/api/jobs/{job['id']}").json()
        assert job["status"] == "succeeded", job.get("error")
        log = [r for r in httpx.get(f"{mock_url}/_mock/requests").json() if r["t"] > t0 and r["kind"] == "comfy_prompt"]
        assert "LatentSyncNode" in log[0]["body"]["classes"]
        cl = next(c for c in next(s for s in client.get(f"/api/projects/{pid}").json()["scenes"] if s["id"] == hat["id"])["clips"]
                  if c["id"] != base["id"])
        take = cl["params"]["lipsync_take"]
        assert take["base"] == {"kind": "clip", "id": base["id"], "image_version": base["image_version"] if "image_version" in base else take["base"]["image_version"]}
        assert take["audio"]["start"] == hat["start"]
        # đoạn clip nền gửi đi dài đúng bằng cảnh
        dur = float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0",
                                    str(data_dir(client) / job["request"]["video_path"])], capture_output=True, text=True).stdout)
        assert abs(dur - (hat["end"] - hat["start"])) < 0.1
    finally:
        cfg.pop("workflow_lipsync_video", None)


def test_flow_credit_budget_separate(client):
    pid, st = new_project(client, "Credit Flow", n=2)
    client.patch(f"/api/projects/{pid}", json={"settings": {"budget": 1.0, "budget_flow_credits": 10}})
    b = client.get(f"/api/projects/{pid}").json()["budget"]
    assert b["flow"]["credits_budget"] == 10 and b["flow"]["credits_used"] == 0 and b["spent_basis"] == "uoc_tinh"
    st = approve_all(client, pid)
    r = client.post(f"/api/projects/{pid}/motion/generate", json={"scene_ids": [st["scenes"][0]["id"]], "provider": "flow_auto",
                                                                  "variants": 1, "idempotency_key": key()})
    assert r.status_code == 400 and "credit Flow" in r.json()["detail"]  # 20 credit/lượt > 10


def test_lipsync_check_job_and_drift(client, mock_url):
    pid, st = new_project(client, "Kiểm tra khẩu hình", n=4)
    st = approve_all(client, pid)
    hats = [s for s in st["scenes"] if s["data"]["section"] == "hat"]
    client.post(f"/api/projects/{pid}/motion/generate", json={"scene_ids": [s["id"] for s in hats], "provider": "comfyui",
                                                              "variants": 1, "idempotency_key": key()})
    wait_jobs(client, pid)
    st = client.get(f"/api/projects/{pid}").json()
    for s in st["scenes"]:
        if s["clips"]:
            client.post(f"/api/projects/{pid}/scenes/{s['id']}/clips/approve", json={"clip_id": s["clips"][0]["id"]})
    s = hats[0]
    j = client.post(f"/api/projects/{pid}/scenes/{s['id']}/lipsync/check", json={"idempotency_key": key()}).json()
    wait_jobs(client, pid)
    j = client.get(f"/api/jobs/{j['id']}").json()
    assert j["status"] == "succeeded", j.get("error")
    auto = next(x for x in client.get(f"/api/projects/{pid}").json()["scenes"] if x["id"] == s["id"])["data"]["lipsync_auto"]
    # clip giả lập chỉ có zoom trên ảnh phác thảo: không được coi là hát nhép đạt
    assert auto["verdict"] in ("chi_chuyen_dong_dau", "khong_thay_mat", "khong_khop") and auto["message"]
    d = client.post(f"/api/projects/{pid}/lipsync/drift", json={"idempotency_key": key()}).json()
    wait_jobs(client, pid)
    d = client.get(f"/api/jobs/{d['id']}").json()
    assert d["status"] == "succeeded", d.get("error")
    drift = client.get(f"/api/projects/{pid}").json()["project"]["settings"]["lipsync_drift"]
    assert [r["position"] for r in drift["rows"]] == ["dau", "giua", "cuoi"] and drift["export_id"] is None
    pilot = client.get(f"/api/projects/{pid}/pilot").json()
    assert pilot["luot_tao"]["hat_nhep"] == len(hats) and pilot["giay_ban_cuoi"] == 0  # chưa xuất bản cuối


def test_hidden_providers_and_timing_chain(client, monkeypatch):
    """Dịch vụ ngoài luồng mặc định bị ẩn + từ chối; bật khẩu hình kiểm tra thì chuỗi thời gian hát nhép đo lệch 0 khung."""
    from bokin.config import get_settings
    s = get_settings()
    names = [p["name"] for p in client.get("/api/settings").json()["providers"]["video"]]
    assert "lipsync_test" not in names
    pid, st = new_project(client, "Chuỗi thời gian", n=4)
    st = approve_all(client, pid)
    hats = [x for x in st["scenes"] if x["data"]["section"] == "hat"]
    r = client.post(f"/api/projects/{pid}/motion/generate", json={"scene_ids": [hats[0]["id"]], "provider": "lipsync_test",
                                                                  "variants": 1, "idempotency_key": key()})
    assert r.status_code == 400 and "tắt" in r.json()["detail"]
    # trình chạy Flow nền tắt -> API trình chạy từ chối
    monkeypatch.setitem(s.data.setdefault("flow_agent", {}), "enabled", False)
    r = client.post("/api/flow-agent/claim", headers={"x-agent-token": "x"}, json={})
    assert r.status_code == 403 and "tắt" in r.json()["detail"]
    assert "flow_auto" not in [p["name"] for p in client.get("/api/settings").json()["providers"]["video"]]
    monkeypatch.setitem(s.data["flow_agent"], "enabled", True)

    monkeypatch.setitem(s.data.setdefault("lipsync", {}), "test_provider", True)
    # bài thử có stem giọng đã khớp bản phối: môi bám giọng thật
    lt = SAMPLES / "lipsync_test"
    with open(lt / "mix.mp3", "rb") as f:
        client.post(f"/api/projects/{pid}/audio", files={"file": ("mix.mp3", f, "audio/mpeg")})
    client.put(f"/api/projects/{pid}/lyrics", json={"raw": (lt / "lyrics.lrc").read_text()})
    with open(lt / "vocal.wav", "rb") as f:
        client.post(f"/api/projects/{pid}/audio/vocal", files={"file": ("vocal.wav", f, "audio/wav")})
    assert client.post(f"/api/projects/{pid}/audio/vocal/check").json()["project"]["audio"]["vocal_check"]["ok"]
    client.post(f"/api/projects/{pid}/audio/voice")
    client.post(f"/api/projects/{pid}/lyrics/snap-voice")
    st = client.post(f"/api/projects/{pid}/scenes/segment", json={"count": 4}).json()
    st = approve_all(client, pid)
    sid = next(x for x in st["scenes"] if x["data"]["section"] == "hat" and 11.5 < x["end"])["id"]
    r = client.post(f"/api/projects/{pid}/motion/generate", json={"scene_ids": [sid], "provider": "lipsync_test",
                                                                  "variants": 1, "idempotency_key": key()})
    assert r.status_code == 200, r.text
    wait_jobs(client, pid)
    sc = next(x for x in client.get(f"/api/projects/{pid}").json()["scenes"] if x["id"] == sid)
    c = sc["clips"][0]
    assert c["params"]["lipsync"] and c["params"]["lipsync_take"]["tool"] == "lipsync_test"
    assert abs(c["duration"] - (sc["end"] - sc["start"])) < 0.05  # đúng độ dài cảnh, không làm chậm
    client.post(f"/api/projects/{pid}/scenes/{sid}/clips/approve", json={"clip_id": c["id"]})
    client.post(f"/api/projects/{pid}/scenes/{sid}/lipsync/check", json={"idempotency_key": key()})
    wait_jobs(client, pid)
    auto = next(x for x in client.get(f"/api/projects/{pid}").json()["scenes"] if x["id"] == sid)["data"]["lipsync_auto"]
    assert auto["verdict"] == "ok" and abs(auto["lag_frames"]) <= 1, json.dumps(auto, ensure_ascii=False)
    lag0 = auto["lag_frames"]
    # dịch hình chậm 2 khung -> phân tích thấy lệch đều 2 khung và gợi ý về 0
    client.patch(f"/api/projects/{pid}/scenes/{sid}", json={"data": {"lipsync_offset_frames": 2}})
    client.post(f"/api/projects/{pid}/scenes/{sid}/lipsync/check", json={"idempotency_key": key()})
    wait_jobs(client, pid)
    auto = next(x for x in client.get(f"/api/projects/{pid}").json()["scenes"] if x["id"] == sid)["data"]["lipsync_auto"]
    assert auto["verdict"] == "lech_deu" and abs(auto["lag_frames"] - (lag0 + 2)) <= 1, auto
    assert abs(auto["suggested_offset"]) <= 1, auto  # gợi ý dịch về quanh 0

    # số liệu thí điểm: clip khẩu hình kiểm tra được tính là giây hát nhép trong bản cuối, nhưng KHÔNG tính là giây AI
    client.patch(f"/api/projects/{pid}/scenes/{sid}", json={"data": {"lipsync_offset_frames": 0}})
    client.post(f"/api/projects/{pid}/export", json={"kind": "final", "idempotency_key": key()})
    wait_jobs(client, pid)
    pilot = client.get(f"/api/projects/{pid}/pilot").json()
    assert abs(pilot["giay_hat_nhep_trong_ban_cuoi"] - (sc["end"] - sc["start"])) < 0.1, pilot
    assert pilot["giay_hat_nhep_ai_trong_ban_cuoi"] == 0 and pilot["giay_ai_trong_ban_cuoi"] == 0
    assert pilot["giay_ban_cuoi"] > 0 and pilot["giay_video_tra_phi"] == 0

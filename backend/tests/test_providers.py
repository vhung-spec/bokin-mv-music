"""Kiểm thử tích hợp dịch vụ ngoài (qua máy chủ giả lập) + hàng đợi: chống gửi trùng, khôi phục, kết quả về đúng ảnh."""
import uuid

import httpx

from conftest import SAMPLES, wait_jobs


def key():
    return uuid.uuid4().hex


def make_project(client, n=3):
    st = client.post("/api/projects", json={"name": "Test dịch vụ", "brief": {"idea": "người con về thăm mẹ"}}).json()
    pid = st["project"]["id"]
    with open(SAMPLES / "me_oi_con_ve_57s.mp3", "rb") as f:
        client.post(f"/api/projects/{pid}/audio", files={"file": ("a.mp3", f, "audio/mpeg")})
    st = client.post(f"/api/projects/{pid}/scenes/segment", json={"count": n}).json()
    return pid, st["scenes"]


def approve_sketch(client, pid, sid):
    client.post(f"/api/projects/{pid}/scenes/{sid}/images/generate", json={"provider": "sketch", "idempotency_key": key()})
    wait_jobs(client, pid)
    s = next(x for x in client.get(f"/api/projects/{pid}").json()["scenes"] if x["id"] == sid)
    client.post(f"/api/projects/{pid}/scenes/{sid}/images/{s['images'][0]['id']}/approve")
    return s["images"][0]["id"]


def test_comfy_image_with_refs_and_video(client, mock_url):
    pid, scenes = make_project(client)
    sid = scenes[0]["id"]
    # ảnh tham chiếu nhân vật -> dùng workflow Qwen-Image-Edit-2509
    import tempfile
    from PIL import Image
    ref_png = tempfile.mktemp(suffix=".png")
    Image.new("RGB", (512, 512), (200, 120, 80)).save(ref_png)
    with open(ref_png, "rb") as f:
        st = client.post(f"/api/projects/{pid}/refs", files={"file": ("me.png", f, "image/png")},
                         data={"entity_type": "character", "entity_key": "me"}).json()
    rid = st["refs"][0]["id"]
    r = client.post(f"/api/projects/{pid}/scenes/{sid}/images/generate",
                    json={"provider": "comfyui", "idempotency_key": key(), "ref_ids": [rid], "prompt": "an old woman"}).json()
    wait_jobs(client, pid)
    job = client.get(f"/api/jobs/{r['jobs'][0]['id']}").json()
    assert job["status"] == "succeeded", job
    assert job["provider_job_id"]
    log = httpx.get(f"{mock_url}/_mock/requests").json()
    prompts = [x for x in log if x["kind"] == "comfy_prompt" and x["body"]["prompt_id"] == job["provider_job_id"]]
    assert len(prompts) == 1 and "TextEncodeQwenImageEditPlus" in prompts[0]["body"]["classes"]
    assert "LoadImage" in prompts[0]["body"]["classes"]
    s = next(x for x in client.get(f"/api/projects/{pid}").json()["scenes"] if x["id"] == sid)
    im = s["images"][0]
    assert im["provider"] == "comfyui" and im["refs"] == [rid]
    client.post(f"/api/projects/{pid}/scenes/{sid}/images/{im['id']}/approve")
    # video Wan2.2 từ đúng ảnh đã duyệt
    r = client.post(f"/api/projects/{pid}/motion/generate", json={"scene_ids": [sid], "provider": "comfyui", "variants": 1,
                                                                   "idempotency_key": key()}).json()
    wait_jobs(client, pid)
    job = client.get(f"/api/jobs/{r['jobs'][0]['id']}").json()
    assert job["status"] == "succeeded", job
    s = next(x for x in client.get(f"/api/projects/{pid}").json()["scenes"] if x["id"] == sid)
    clip = s["clips"][0]
    assert clip["image_id"] == im["id"] and clip["has_audio"]  # mock sinh tiếng -> phải bị loại khi xuất
    client.post(f"/api/projects/{pid}/scenes/{sid}/clips/approve", json={"clip_id": clip["id"]})
    client.post(f"/api/projects/{pid}/export", json={"kind": "final", "idempotency_key": key()})
    wait_jobs(client, pid, 600)
    ex = client.get(f"/api/projects/{pid}").json()["exports"][0]
    assert ex["report"]["ok"], ex["report"]["checks"]
    assert ex["report"]["probe"]["has_audio"]


def test_elevenlabs_video_and_cost(client, mock_url):
    pid, scenes = make_project(client)
    sid = scenes[1]["id"]
    img_id = approve_sketch(client, pid, sid)
    est = client.post(f"/api/projects/{pid}/motion/estimate", json={"scene_ids": [sid], "provider": "elevenlabs", "variants": 2}).json()
    assert est["paid"] and est["clips"] == 2 and est["unit_price"] == 0.15
    assert est["rows"][0]["generate_seconds"] in (4, 6, 8)
    assert abs(est["cost_total"] - est["seconds_total"] * 0.15) < 1e-6
    k = key()
    import time as _t
    t_before = _t.time()
    a = client.post(f"/api/projects/{pid}/motion/generate", json={"scene_ids": [sid], "provider": "elevenlabs", "variants": 2, "idempotency_key": k}).json()
    b = client.post(f"/api/projects/{pid}/motion/generate", json={"scene_ids": [sid], "provider": "elevenlabs", "variants": 2, "idempotency_key": k}).json()
    assert [j["id"] for j in a["jobs"]] == [j["id"] for j in b["jobs"]]
    wait_jobs(client, pid)
    log = [x for x in httpx.get(f"{mock_url}/_mock/requests").json() if x["kind"] == "el_video"]
    mine = [x for x in log if x["body"]["model_id"].startswith("veo") and x["t"] >= t_before]
    assert len(mine) == 2  # đúng 2 lượt tính phí, không trùng
    assert all(x["body"]["generate_audio"] is False and x["body"]["start_frame_bytes"] > 1000 for x in mine)
    s = next(x for x in client.get(f"/api/projects/{pid}").json()["scenes"] if x["id"] == sid)
    assert len(s["clips"]) == 2 and all(c["image_id"] == img_id for c in s["clips"])


def test_unknown_state_and_recovery(client, mock_url):
    from bokin.db import get_db, now
    from bokin.jobs import get_manager
    from bokin.providers.remote import _uuid_for
    pid, scenes = make_project(client)
    sid = scenes[0]["id"]
    img = approve_sketch(client, pid, sid)
    st = client.get(f"/api/projects/{pid}").json()
    im = next(x for x in st["scenes"] if x["id"] == sid)["images"][0]
    db = get_db()
    m = get_manager()
    base = {"project_id": pid, "scene_id": sid, "kind": "video", "request": {
        "scene_id": sid, "image_id": img, "image_version": 1, "image_path": im["url"].replace("/media/", ""),
        "prompt": "gió nhẹ", "motion": {"environment": "gió nhẹ"}, "duration": 2.0, "seed": 1},
        "progress": 0, "attempts": 1, "created_at": now(), "updated_at": now()}
    # (1) ElevenLabs: app sập khi đang gửi, dịch vụ không có bản ghi -> unknown -> kiểm tra -> cho phép gửi lại
    j1 = {"id": "jb_el_unknown", "idempotency_key": key(), "status": "submitting", "provider": "elevenlabs", "paid": 1, **base}
    db.insert("jobs", j1)
    # (2) ComfyUI: dịch vụ ĐÃ nhận (prompt_id tất định) nhưng app chưa kịp lưu ID -> kiểm tra phải tìm thấy, không gửi lại
    j2 = {"id": "jb_comfy_unknown", "idempotency_key": key(), "status": "submitting", "provider": "comfyui", "paid": 1, **base}
    db.insert("jobs", j2)
    from bokin.providers import get_provider
    from bokin.providers.base import VideoRequest
    from bokin import storage
    prov = get_provider("video", "comfyui")
    pjid = prov.submit(VideoRequest(image_path=storage.abs_path(base["request"]["image_path"]), prompt="x", duration=2.0, seed=1),
                       client_ref="jb_comfy_unknown")
    assert pjid == _uuid_for("jb_comfy_unknown")
    # (3) đã gửi xong, có ID -> khởi động lại phải theo dõi tiếp
    pj3 = prov.submit(VideoRequest(image_path=storage.abs_path(base["request"]["image_path"]), prompt="y", duration=2.0, seed=2),
                      client_ref="jb_resume")
    j3 = {"id": "jb_resume", "idempotency_key": key(), "status": "running", "provider": "comfyui", "paid": 0,
          "provider_job_id": pj3, **base}
    db.insert("jobs", j3)
    m.recover()  # mô phỏng khởi động lại
    assert db.get("jobs", "jb_el_unknown")["status"] == "unknown"
    assert db.get("jobs", "jb_comfy_unknown")["status"] == "unknown"
    r = client.post("/api/jobs/jb_el_unknown/check").json()
    assert r["found"] is False and r["job"]["status"] == "failed"
    r = client.post("/api/jobs/jb_comfy_unknown/check").json()
    assert r["found"] is True and r["job"]["provider_job_id"] == pjid
    wait_jobs(client, pid)
    assert db.get("jobs", "jb_comfy_unknown")["status"] == "succeeded"
    assert db.get("jobs", "jb_resume")["status"] == "succeeded"
    log = httpx.get(f"{mock_url}/_mock/requests").json()
    assert len([x for x in log if x["kind"] == "comfy_prompt" and x["body"]["prompt_id"] == pjid]) == 1
    assert len([x for x in log if x["kind"] == "comfy_prompt" and x["body"]["prompt_id"] == pj3]) == 1


def test_late_result_goes_to_old_image(client, mock_url):
    httpx.post(f"{mock_url}/_mock/delay", params={"seconds": 4})
    try:
        pid, scenes = make_project(client)
        sid = scenes[2]["id"]
        v1 = approve_sketch(client, pid, sid)
        r = client.post(f"/api/projects/{pid}/motion/generate", json={"scene_ids": [sid], "provider": "comfyui", "variants": 1,
                                                                       "idempotency_key": key()}).json()
        # trong lúc clip đang tạo, người dùng mở khóa và đổi sang ảnh v2
        client.post(f"/api/projects/{pid}/scenes/{sid}/unlock")
        v2 = approve_sketch(client, pid, sid)
        assert v2 != v1
        wait_jobs(client, pid)
        s = next(x for x in client.get(f"/api/projects/{pid}").json()["scenes"] if x["id"] == sid)
        assert s["approved_image_id"] == v2
        c = s["clips"][0]
        assert c["image_id"] == v1 and c["image_version"] == 1 and c["from_current_image"] is False
        assert s["approved_clip_id"] is None
    finally:
        httpx.post(f"{mock_url}/_mock/delay", params={"seconds": 1.5})

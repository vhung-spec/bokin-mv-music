"""Dịch vụ trả phí qua API chính thức: Gemini (ảnh), Veo (video, model của Google Flow), ChatGPT, GPT Image,
gói Google Flow thủ công. Chạy với máy chủ giả lập (tools/mock_services.py)."""
import io
import json
import subprocess
import uuid
import zipfile
from pathlib import Path

import httpx

from conftest import SAMPLES, wait_jobs


def key():
    return uuid.uuid4().hex


def log_since(mock_url, t0, kind):
    return [r["body"] for r in httpx.get(f"{mock_url}/_mock/requests").json() if r["t"] > t0 and r["kind"] == kind]


def now_t(mock_url):
    return max([r["t"] for r in httpx.get(f"{mock_url}/_mock/requests").json()] or [0])


def setup(client, n=3, name="Trả phí"):
    st = client.post("/api/projects", json={"name": name, "brief": {"idea": "con về quê thăm mẹ", "genre": "Bolero"}}).json()
    pid = st["project"]["id"]
    with open(SAMPLES / "me_oi_con_ve_57s.mp3", "rb") as f:
        client.post(f"/api/projects/{pid}/audio", files={"file": ("a.mp3", f, "audio/mpeg")})
    client.put(f"/api/projects/{pid}/lyrics", json={"raw": (SAMPLES / "me_oi_con_ve_57s.lrc").read_text()})
    st = client.post(f"/api/projects/{pid}/scenes/segment", json={"count": n}).json()
    return pid, st


def data_dir(client):
    return Path(client.get("/api/settings").json()["data_dir"])


def test_settings_list_paid_providers(client):
    s = client.get("/api/settings").json()["providers"]
    img = {p["name"]: p for p in s["image"]}
    vid = {p["name"]: p for p in s["video"]}
    scr = {p["name"]: p for p in s["script"]}
    assert img["gemini"]["available"] and img["gemini"]["paid"] and "gemini-3-pro-image-preview" in img["gemini"]["status"]
    assert img["openai"]["available"] and "gpt-image-2" in img["openai"]["status"]
    assert vid["google"]["available"] and vid["google"]["fixed_durations"] == [8] and "veo-3.1-fast-generate-preview" in vid["google"]["status"]
    assert scr["openai"]["available"] and "gpt-5.5" in scr["openai"]["status"]
    m = client.get("/api/settings/models", params={"service": "video", "provider": "google"}).json()
    assert m["selected"] == "veo-3.1-fast-generate-preview" and "veo-3.1-generate-preview" in m["models"]
    assert "gemini-3-pro" not in m["models"]  # chỉ model hỗ trợ predictLongRunning
    m = client.get("/api/settings/models", params={"service": "image", "provider": "gemini"}).json()
    assert m["selected"] == "gemini-3-pro-image-preview" and "gemini-3-pro" not in m["models"]
    m = client.get("/api/settings/models", params={"service": "script", "provider": "openai"}).json()
    assert m["selected"] == "gpt-5.5" and "tts-1" not in m["models"] and "gpt-image-2" not in m["models"]


def test_chatgpt_script_structured_output(client, mock_url):
    pid, st = setup(client, 3)
    t0 = now_t(mock_url)
    j = client.post(f"/api/projects/{pid}/script/story", json={"provider": "openai", "idempotency_key": key()}).json()
    wait_jobs(client, pid)
    j = client.get(f"/api/jobs/{j['id']}").json()
    assert j["status"] == "succeeded", j.get("error")
    calls = log_since(mock_url, t0, "o_chat")
    c = calls[0]
    assert c["model"] == "gpt-5.5" and c["rf_type"] == "json_schema" and c["strict"] is True
    assert c["max_completion_tokens"] >= 16000 and c["reasoning_effort"] == "medium" and c["system_vi"]
    opts = client.get(f"/api/projects/{pid}").json()["project"]["story"]["options"]
    assert len(opts) == 3 and opts[0]["title"]
    # gợi ý cảnh: mỗi cảnh nhận đúng phương án theo scene_id
    t0 = now_t(mock_url)
    client.post(f"/api/projects/{pid}/story/choose", json={"option_id": opts[0]["id"]})
    j = client.post(f"/api/projects/{pid}/script/scenes", json={"provider": "openai", "idempotency_key": key()}).json()
    wait_jobs(client, pid)
    j = client.get(f"/api/jobs/{j['id']}").json()
    assert j["status"] == "succeeded", j.get("error")
    st = client.get(f"/api/projects/{pid}").json()
    assert all(len(s["data"]["options"]) >= 2 for s in st["scenes"])
    assert j["cost_estimate"] > 0


def test_gemini_image_with_refs_and_safety(client, mock_url):
    pid, st = setup(client, 2, "Gemini ảnh")
    from PIL import Image
    ref = Path(data_dir(client)) / "tmp_ref.png"
    Image.new("RGB", (600, 800), (180, 120, 90)).save(ref)
    with open(ref, "rb") as f:
        rid = client.post(f"/api/projects/{pid}/refs", files={"file": ("me.png", f, "image/png")},
                          data={"entity_type": "character", "entity_key": "me", "label": "Mẹ"}).json()["refs"][0]["id"]
    sid = st["scenes"][0]["id"]
    client.patch(f"/api/projects/{pid}/scenes/{sid}", json={"data": {"desc": {"characters": "me", "action": "mẹ đứng ở hiên"},
                                                                     "image_prompt": "Medium shot of me standing on the porch at dusk"}})
    t0 = now_t(mock_url)
    r = client.post(f"/api/projects/{pid}/scenes/{sid}/images/generate", json={"provider": "gemini", "idempotency_key": key(),
                                                                                "ref_ids": [rid]}).json()
    wait_jobs(client, pid)
    job = client.get(f"/api/jobs/{r['jobs'][0]['id']}").json()
    assert job["status"] == "succeeded", job.get("error")
    call = log_since(mock_url, t0, "g_image")[0]
    assert call["aspect"] == "16:9" and call["size"] == "2K" and call["modalities"] == ["IMAGE"]
    assert call["refs"] >= 1
    s = next(x for x in client.get(f"/api/projects/{pid}").json()["scenes"] if x["id"] == sid)
    im = s["images"][0]
    assert im["provider"] == "gemini" and im["model"] == "gemini-3-pro-image-preview" and im["source"] == "ai"
    w, h = Image.open(data_dir(client) / im["url"].removeprefix("/media/")).size
    assert abs(w / h - 16 / 9) < 0.01  # 1408x768 được cắt về 16:9
    assert job["cost_estimate"] == 0.134
    # bị chặn vì an toàn -> báo lỗi tiếng Việt, không tạo ảnh
    client.patch(f"/api/projects/{pid}/scenes/{sid}", json={"data": {"image_prompt": "BLOCKME scene"}})
    r = client.post(f"/api/projects/{pid}/scenes/{sid}/images/generate", json={"provider": "gemini", "idempotency_key": key()}).json()
    wait_jobs(client, pid)
    job = client.get(f"/api/jobs/{r['jobs'][0]['id']}").json()
    assert job["status"] == "failed" and "an toàn" in job["error"]


def test_openai_image_edits_with_refs(client, mock_url):
    pid, st = setup(client, 2, "GPT Image")
    from PIL import Image
    ref = Path(data_dir(client)) / "tmp_ref2.png"
    Image.new("RGB", (512, 512), (90, 120, 180)).save(ref)
    with open(ref, "rb") as f:
        rid = client.post(f"/api/projects/{pid}/refs", files={"file": ("con.png", f, "image/png")},
                          data={"entity_type": "character", "entity_key": "con", "label": "Con"}).json()["refs"][0]["id"]
    sid = st["scenes"][0]["id"]
    client.patch(f"/api/projects/{pid}/scenes/{sid}", json={"data": {"desc": {"characters": "con"}, "image_prompt": "con walks home"}})
    httpx.post(f"{mock_url}/_mock/state", json={"openai_reject_fidelity": True})
    t0 = now_t(mock_url)
    r = client.post(f"/api/projects/{pid}/scenes/{sid}/images/generate", json={"provider": "openai", "idempotency_key": key(),
                                                                                "ref_ids": [rid]}).json()
    wait_jobs(client, pid)
    httpx.post(f"{mock_url}/_mock/state", json={"openai_reject_fidelity": False})
    job = client.get(f"/api/jobs/{r['jobs'][0]['id']}").json()
    assert job["status"] == "succeeded", job.get("error")
    calls = log_since(mock_url, t0, "o_image")
    assert calls[-1]["mode"] == "edits" and calls[-1]["refs"] >= 1 and calls[-1]["model"] == "gpt-image-2"
    assert calls[-1]["fidelity"] is None  # tham số bị từ chối đã được bỏ rồi gửi lại
    im = next(x for x in client.get(f"/api/projects/{pid}").json()["scenes"] if x["id"] == sid)["images"][0]
    w, h = Image.open(data_dir(client) / im["url"].removeprefix("/media/")).size
    assert abs(w / h - 16 / 9) < 0.01


def test_veo_video_from_approved_image(client, mock_url):
    pid, st = setup(client, 3, "Veo")
    for s in st["scenes"]:
        client.post(f"/api/projects/{pid}/scenes/{s['id']}/images/generate", json={"provider": "sketch", "idempotency_key": key()})
    wait_jobs(client, pid)
    st = client.get(f"/api/projects/{pid}").json()
    for s in st["scenes"]:
        client.post(f"/api/projects/{pid}/scenes/{s['id']}/images/{s['images'][0]['id']}/approve")
    s = st["scenes"][1]
    client.patch(f"/api/projects/{pid}/scenes/{s['id']}", json={"data": {"motion": {"environment": "gió nhẹ", "camera": "máy cố định"}}})
    est = client.post(f"/api/projects/{pid}/motion/estimate", json={"scene_ids": [s["id"]], "provider": "google", "variants": 1}).json()
    assert est["rows"][0]["generate_seconds"] == 8 and est["cost_total"] == round(8 * 0.12, 4)
    t0 = now_t(mock_url)
    k = key()
    r = client.post(f"/api/projects/{pid}/motion/generate", json={"scene_ids": [s["id"]], "provider": "google", "variants": 1, "idempotency_key": k}).json()
    again = client.post(f"/api/projects/{pid}/motion/generate", json={"scene_ids": [s["id"]], "provider": "google", "variants": 1, "idempotency_key": k}).json()
    assert [j["id"] for j in again["jobs"]] == [j["id"] for j in r["jobs"]]
    wait_jobs(client, pid)
    job = client.get(f"/api/jobs/{r['jobs'][0]['id']}").json()
    assert job["status"] == "succeeded", job.get("error")
    assert job["provider_job_id"].startswith("models/veo-3.1-fast-generate-preview/operations/")
    calls = log_since(mock_url, t0, "g_veo")
    assert len(calls) == 1  # lần đầu bị 400 vì "seed" (không tính phí) -> bỏ seed rồi gửi lại, chỉ 1 lượt được nhận
    c = calls[0]
    img = data_dir(client) / s["images"][0]["url"].removeprefix("/media/")
    assert c["image_bytes"] == img.stat().st_size  # đúng tệp ảnh đã duyệt
    assert c["params"]["durationSeconds"] == 8 and c["params"]["aspectRatio"] == "16:9" and c["params"]["resolution"] == "1080p"
    assert "seed" not in c["params"] and "gió nhẹ" in c["prompt"] and "first frame" in c["prompt"]
    sc = next(x for x in client.get(f"/api/projects/{pid}").json()["scenes"] if x["id"] == s["id"])
    cl = sc["clips"][0]
    assert cl["provider"] == "google" and cl["image_id"] == s["images"][0]["id"] and abs(cl["duration"] - 8) < 0.2
    # bị lọc an toàn -> lỗi rõ ràng
    client.patch(f"/api/projects/{pid}/scenes/{s['id']}", json={"data": {"motion": {"subject": "BLOCKME"}}})
    r = client.post(f"/api/projects/{pid}/motion/generate", json={"scene_ids": [s["id"]], "provider": "google", "variants": 1, "idempotency_key": key()}).json()
    wait_jobs(client, pid)
    job = client.get(f"/api/jobs/{r['jobs'][0]['id']}").json()
    assert job["status"] == "failed" and "lọc" in job["error"]


def test_google_flow_video_board_pack_and_import(client):
    pid, st = setup(client, 3, "Gói Flow video")
    for s in st["scenes"]:
        client.post(f"/api/projects/{pid}/scenes/{s['id']}/images/generate", json={"provider": "sketch", "idempotency_key": key()})
    wait_jobs(client, pid)
    st = client.get(f"/api/projects/{pid}").json()
    for s in st["scenes"][:2]:
        client.post(f"/api/projects/{pid}/scenes/{s['id']}/images/{s['images'][0]['id']}/approve")
    info = client.get(f"/api/projects/{pid}/scenes/{st['scenes'][1]['id']}/flow").json()
    assert info["code"] == "C02" and info["image_url"] and "first frame" in info["prompt"] and info["flow_seconds"] == 8
    b = client.get(f"/api/projects/{pid}/flow-board", params={"mode": "video"}).json()
    assert [r["code"] for r in b["rows"]] == ["C01", "C02", "C03"] and b["rows"][2]["image_url"] is None
    assert any(r["needs_extend"] for r in b["rows"]) == any(r["seconds"] > 8.05 for r in b["rows"])
    r = client.get(f"/api/projects/{pid}/flow-pack", params={"mode": "video"})
    assert r.status_code == 200
    z = zipfile.ZipFile(io.BytesIO(r.content))
    names = z.namelist()
    assert "HUONG_DAN.txt" in names and "chuyen_dong.csv" in names and "manifest.json" in names
    frames = [n for n in names if n.startswith("frames/")]
    # chỉ cảnh đã duyệt ảnh; ảnh khung đầu đặt tên theo mã take (MV###_C01_imgV01_take01)
    assert len(frames) == 2 and frames[0].startswith(f"frames/{b['project_code']}_C01_imgV01_take01.")
    assert [m["code"] for m in json.loads(z.read("manifest.json"))["scenes"]] == ["C01", "C02"]
    assert z.read("chuyen_dong.csv").decode("utf-8").startswith("\ufeff") and "Frames to Video" in z.read("HUONG_DAN.txt").decode()
    # chọn "Google Flow" làm dịch vụ video: không tạo tác vụ, báo dùng Bảng Google Flow
    sid = st["scenes"][0]["id"]
    r = client.post(f"/api/projects/{pid}/motion/generate", json={"scene_ids": [sid], "provider": "flow", "variants": 1, "idempotency_key": key()})
    assert r.status_code == 400 and "Google Flow" in r.json()["detail"]
    # nhập clip tải từ Flow: ghi là AI (nguồn Google Flow), gắn đúng ảnh đã duyệt
    mp4 = data_dir(client) / "flow_C01.mp4"
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", "testsrc=size=1280x720:rate=24", "-t", "8",
                    "-c:v", "libx264", "-pix_fmt", "yuv420p", str(mp4)], check=True)
    img_id = st["scenes"][0]["images"][0]["id"]
    with open(mp4, "rb") as f:
        st2 = client.post(f"/api/projects/{pid}/scenes/{sid}/clips/upload", files={"file": ("C01.mp4", f, "video/mp4")},
                          data={"image_id": img_id, "origin": "flow"}).json()
    cl = next(x for x in st2["scenes"] if x["id"] == sid)["clips"][0]
    assert cl["provider"] == "google_flow" and cl["source"] == "ai" and cl["image_id"] == img_id and "first frame" in cl["motion_prompt"]
    b = client.get(f"/api/projects/{pid}/flow-board", params={"mode": "video"}).json()
    assert b["rows"][0]["flow_clips"] == 1


def test_google_flow_image_board_and_import(client):
    pid, st = setup(client, 2, "Gói Flow ảnh")
    from PIL import Image
    ref = data_dir(client) / "flow_ref.png"
    Image.new("RGB", (400, 500), (200, 150, 120)).save(ref)
    with open(ref, "rb") as f:
        rid = client.post(f"/api/projects/{pid}/refs", files={"file": ("me.png", f, "image/png")},
                          data={"entity_type": "character", "entity_key": "me", "label": "Mẹ"}).json()["refs"][0]["id"]
    sid = st["scenes"][0]["id"]
    client.patch(f"/api/projects/{pid}/scenes/{sid}", json={"data": {"ref_ids": [rid], "image_prompt": "Medium shot of the mother on the porch",
                                                                     "desc": {"action": "Mẹ đứng ở hiên nhà"}}})
    r = client.post(f"/api/projects/{pid}/scenes/{sid}/images/generate", json={"provider": "flow", "idempotency_key": key()})
    assert r.status_code == 400 and "Google Flow" in r.json()["detail"]
    s = client.get("/api/settings").json()["providers"]
    assert next(p for p in s["image"] if p["name"] == "flow")["manual"] is True
    b = client.get(f"/api/projects/{pid}/flow-board", params={"mode": "image"}).json()
    row = b["rows"][0]
    assert row["code"] == "C01" and "porch" in row["prompt"] and "16:9" in row["prompt"] and row["refs"][0]["id"] == rid
    assert row["refs"][0]["filename"].startswith("nhan-vat_me_") and b["refs"]
    z = zipfile.ZipFile(io.BytesIO(client.get(f"/api/projects/{pid}/flow-pack", params={"mode": "image"}).content))
    assert any(n.startswith("refs/nhan-vat_me_") for n in z.namelist()) and "Ingredients" in z.read("HUONG_DAN.txt").decode()
    assert "refs/nhan-vat_me_" in z.read("prompts.txt").decode()
    # nhập ảnh tạo trong Flow -> phiên bản mới, nguồn AI / Google Flow, có prompt + tham chiếu đã dùng
    png = data_dir(client) / "C01_flow.png"
    Image.new("RGB", (1376, 768), (90, 110, 140)).save(png)
    with open(png, "rb") as f:
        st2 = client.post(f"/api/projects/{pid}/scenes/{sid}/images/upload", files={"file": ("C01.png", f, "image/png")},
                          data={"origin": "flow"}).json()
    im = next(x for x in st2["scenes"] if x["id"] == sid)["images"][0]
    assert im["provider"] == "google_flow" and im["source"] == "ai" and "porch" in im["prompt"] and im["refs"] == [rid]
    m = client.get(f"/api/projects/{pid}/metrics").json()
    assert m["so_anh_ai"] == 1 and m["so_anh_tai_len"] == 0


def test_paid_sync_call_not_resent_after_crash(client):
    """Ảnh trả phí chạy đồng bộ: app tắt giữa lúc gọi -> 'Chưa rõ', không tự gửi lại."""
    from bokin.db import get_db, new_id, now
    from bokin.jobs import get_manager
    pid, st = setup(client, 1, "Sập giữa chừng")
    jid = new_id("jb")
    get_db().insert("jobs", {"id": jid, "project_id": pid, "scene_id": st["scenes"][0]["id"], "kind": "image",
                             "status": "submitting", "provider": "gemini", "paid": 1, "idempotency_key": key(),
                             "request": {}, "progress": 0.1, "attempts": 1, "created_at": now(), "updated_at": now()})
    get_manager().recover()
    assert get_db().get("jobs", jid)["status"] == "unknown"

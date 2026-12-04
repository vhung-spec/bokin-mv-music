"""1.5 — app chỉ lên ý tưởng + tạo ảnh (mặc định [app] clip_workflow = false).

Kiểm: mặc định tắt; hát nhép, giao / nhận / duyệt clip, xuất MV có clip bị chặn ở máy chủ (không sinh tác vụ);
vẫn tạo / duyệt ảnh, xuất bản xem thử ảnh tĩnh và bộ Premiere; gói bàn giao không còn giọng tách / cột hát nhép /
yêu cầu khớp môi; chia đoạn không đánh dấu hát nhép; gợi ý cảnh ca sĩ không buộc thấy rõ miệng; trang chủ chỉ tới
gói bàn giao; dự án 1.4 đã có clip + hát nhép vẫn mở được, dữ liệu giữ nguyên."""
import csv
import io
import uuid
import zipfile
from pathlib import Path

import pytest

from conftest import SAMPLES, wait_jobs
from test_flow_takes import flow_import, mp4

OFF_TEXT = "chỉ dùng để lên ý tưởng và tạo ảnh"


def key():
    return uuid.uuid4().hex


@pytest.fixture
def images_only(monkeypatch):
    from bokin.config import get_settings
    monkeypatch.setitem(get_settings().data.setdefault("app", {}), "clip_workflow", False)


@pytest.fixture(scope="module")
def old14(client):
    """Dự án làm bằng luồng 1.4 (cờ đang bật trong conftest): stem giọng, cảnh hát nhép, một cảnh đã có clip duyệt."""
    from bokin import flow_routes
    from bokin.main import app
    if not any(getattr(r, "path", "").startswith("/api/projects/{pid}/flow/") for r in app.routes):
        app.include_router(flow_routes.router)
    c = client
    pid = c.post("/api/projects", json={"name": "Chỉ ý tưởng + ảnh", "brief": {"idea": "ca sĩ hát", "mv_type": "Một ca sĩ hát nhép"}}
                 ).json()["project"]["id"]
    lt = SAMPLES / "lipsync_test"
    with open(lt / "mix.mp3", "rb") as f:
        c.post(f"/api/projects/{pid}/audio", files={"file": ("mix.mp3", f, "audio/mpeg")})
    c.put(f"/api/projects/{pid}/lyrics", json={"raw": (lt / "lyrics.lrc").read_text()})
    with open(lt / "vocal.wav", "rb") as f:
        assert c.post(f"/api/projects/{pid}/audio/vocal", files={"file": ("vocal.wav", f, "audio/wav")}).status_code == 200
    assert c.post(f"/api/projects/{pid}/audio/vocal/check").json()["project"]["audio"]["vocal_check"]["ok"]
    st = c.post(f"/api/projects/{pid}/scenes/segment", json={"count": 4}).json()
    for s in st["scenes"]:
        c.post(f"/api/projects/{pid}/scenes/{s['id']}/images/generate", json={"provider": "sketch", "idempotency_key": key()})
    wait_jobs(c, pid)
    st = c.get(f"/api/projects/{pid}").json()
    for s in st["scenes"]:
        c.post(f"/api/projects/{pid}/scenes/{s['id']}/images/{s['images'][0]['id']}/approve")
        c.patch(f"/api/projects/{pid}/scenes/{s['id']}", json={"data": {
            "lipsync": s["data"].get("section") != "dao", "motion": {"subject": "ca sĩ khẽ nghiêng đầu", "camera": "đẩy chậm"}}})
    first = st["scenes"][0]["id"]
    r = flow_import(c, pid, mp4(c, "c14_clip.mp4"), "c14_clip.mp4", first)
    assert r.status_code == 200, r.text
    cl = next(s for s in r.json()["scenes"] if s["id"] == first)["clips"][-1]
    c.post(f"/api/projects/{pid}/scenes/{first}/clips/approve", json={"clip_id": cl["id"]})
    st = c.get(f"/api/projects/{pid}").json()
    assert any(s["data"].get("lipsync") for s in st["scenes"]) and st["scenes"][0]["approved_clip_id"] == cl["id"]
    return {"pid": pid, "st": st, "clip_id": cl["id"]}


def test_default_config_is_images_only():
    from bokin.config import DEFAULTS, REPO_ROOT
    assert DEFAULTS["app"]["clip_workflow"] is False
    assert "clip_workflow = false" in (REPO_ROOT / "config.example.toml").read_text(encoding="utf-8")


def test_settings_report_flag(client, images_only):
    assert client.get("/api/settings").json()["clip_workflow"] is False


def test_clip_and_lipsync_routes_blocked(client, old14, images_only):
    c, pid = client, old14["pid"]
    sid = old14["st"]["scenes"][1]["id"]
    cid = old14["clip_id"]
    jobs_before = len(c.get(f"/api/projects/{pid}/jobs").json())
    calls = [
        ("get", f"/api/projects/{pid}/assignments", {}),
        ("post", f"/api/projects/{pid}/assignments", {"json": {"scene_ids": [sid], "assignee": "Lan"}}),
        ("get", f"/api/projects/{pid}/assignments/pack", {}),
        ("get", f"/api/projects/{pid}/scenes/{sid}/ticket", {}),
        ("post", f"/api/projects/{pid}/scenes/{sid}/clips/approve", {"json": {"clip_id": cid}}),
        ("post", f"/api/projects/{pid}/audio/vocal/check", {}),
        ("post", f"/api/projects/{pid}/audio/vocal/fix", {}),
        ("post", f"/api/projects/{pid}/scenes/{sid}/lipsync/check", {"json": {"idempotency_key": key()}}),
        ("post", f"/api/projects/{pid}/lipsync/drift", {"json": {"idempotency_key": key()}}),
        ("post", f"/api/projects/{pid}/scenes/{sid}/clips/{cid}/lipsync", {"json": {"idempotency_key": key()}}),
        ("post", f"/api/projects/{pid}/scenes/{sid}/split-pause", {"json": {}}),
        ("post", f"/api/projects/{pid}/scenes/{sid}/trim-to-clip", {}),
        ("post", f"/api/projects/{pid}/cost-entries", {"json": {"tool": "kling", "credits": 10}}),
        ("post", f"/api/projects/{pid}/audio/vocal", {"files": {"file": ("v.wav", b"RIFF", "audio/wav")}}),
        ("post", f"/api/projects/{pid}/scenes/{sid}/clips/upload", {"files": {"file": ("c.mp4", b"x", "video/mp4")}}),
    ]
    for m, url, kw in calls:
        r = getattr(c, m)(url, **kw)
        assert r.status_code == 400 and OFF_TEXT in r.json()["detail"], (m, url, r.status_code, r.text[:200])
    r = flow_import(c, pid, mp4(c, "c15_clip.mp4"), "c15_clip.mp4", sid)
    assert r.status_code == 400 and OFF_TEXT in r.json()["detail"]
    assert len(c.get(f"/api/projects/{pid}/jobs").json()) == jobs_before  # không sinh tác vụ nào
    # tạo / duyệt ảnh vẫn chạy
    r = c.post(f"/api/projects/{pid}/scenes/{sid}/images/generate", json={"provider": "sketch", "idempotency_key": key()})
    assert r.status_code == 200, r.text
    wait_jobs(c, pid)


def test_export_only_preview_and_premiere(client, old14, images_only):
    c, pid = client, old14["pid"]
    r = c.post(f"/api/projects/{pid}/export", json={"kind": "final", "idempotency_key": key()})
    assert r.status_code == 400 and "không xuất MV hoàn chỉnh" in r.json()["detail"]
    for kind in ("draft", "premiere"):
        r = c.post(f"/api/projects/{pid}/export", json={"kind": kind, "idempotency_key": key()})
        assert r.status_code == 200, r.text
    wait_jobs(c, pid)
    ex = {e["kind"]: e for e in c.get(f"/api/projects/{pid}").json()["exports"]}
    assert "draft" in ex and "premiere" in ex
    from bokin import storage
    with zipfile.ZipFile(storage.abs_path(ex["premiere"]["path"])) as z:
        names = z.namelist()
        guide = z.read(next(n for n in names if n.endswith("HUONG_DAN.txt"))).decode()
        notes = z.read(next(n for n in names if n.endswith("chuyen_dong.csv"))).decode("utf-8-sig")
    assert "hát nhép" not in guide.lower() and "Replace Footage" in guide
    header = next(csv.reader(io.StringIO(notes)))
    assert "hat_nhep" not in header and "prompt_tieng_anh" in header
    assert any(n.startswith(Path(names[0]).parts[0] + "/anh_goc/") or "/anh_goc/" in n for n in names)
    # cảnh 1 của dự án 1.4 đã có clip duyệt, nhưng bộ Premiere 1.5 chỉ dựng bằng ảnh đã duyệt (không lấy clip cũ)
    assert not [n for n in names if n.endswith(".mp4")], names
    assert "ẢNH ĐÃ DUYỆT" in guide and "Clip đã bỏ tiếng" not in guide


def test_handoff_pack_has_no_lipsync(client, old14, images_only):
    c, pid = client, old14["pid"]
    r = c.get(f"/api/projects/{pid}/flow-pack", params={"mode": "video"})
    assert r.status_code == 200, r.text
    assert "_ban_giao.zip" in r.headers["content-disposition"]
    z = zipfile.ZipFile(io.BytesIO(r.content))
    names = z.namelist()
    guide = z.read("HUONG_DAN.txt").decode()
    assert "GÓI BÀN GIAO" in guide and "không nhận clip về" in guide
    assert not [n for n in names if n.endswith("_giong.wav")]
    assert [n for n in names if n.endswith("_nhac.wav")] and [n for n in names if n.startswith("frames/")]
    rows = list(csv.reader(io.StringIO(z.read("chuyen_dong.csv").decode("utf-8-sig"))))
    for col in ("hat_nhep", "audio_hat_nhep", "luot", "nguoi_phu_trach", "han"):
        assert col not in rows[0]
    assert all(len(r) == len(rows[0]) for r in rows[1:])
    txt = z.read("prompts.txt").decode()
    assert "HÁT NHÉP" not in txt and "lip sync" not in txt.lower() and "Audio hát nhép" not in txt
    import json
    assert not any(m["lipsync"] for m in json.loads(z.read("manifest.json"))["scenes"])


def test_sections_do_not_mark_lipsync(client, images_only):
    c = client
    pid = c.post("/api/projects", json={"name": "Ca sĩ 1.5", "brief": {"idea": "ca sĩ hát", "mv_type": "Một ca sĩ hát nhép"}}
                 ).json()["project"]["id"]
    lt = SAMPLES / "lipsync_test"
    with open(lt / "mix.mp3", "rb") as f:
        c.post(f"/api/projects/{pid}/audio", files={"file": ("mix.mp3", f, "audio/mpeg")})
    c.put(f"/api/projects/{pid}/lyrics", json={"raw": (lt / "lyrics.lrc").read_text()})
    c.post(f"/api/projects/{pid}/scenes/segment", json={"count": 4})
    st = c.post(f"/api/projects/{pid}/sections").json()
    assert {s["data"].get("section") for s in st["scenes"]} >= {"hat"}
    assert not any(s["data"].get("lipsync") for s in st["scenes"])


def test_template_singer_scenes_without_mouth_constraint():
    from bokin.providers.script_template import TemplateScriptProvider
    seg = [{"scene_id": "sc_1", "index": 0, "section": "hat", "start": 0, "end": 5}]
    off = TemplateScriptProvider({}).scene_options({"_mode": "singer", "_singer": "Lan", "_lipsync": False}, {}, {"_en": {}}, seg, n=2)
    on = TemplateScriptProvider({}).scene_options({"_mode": "singer", "_singer": "Lan", "_lipsync": True}, {}, {"_en": {}}, seg, n=2)
    assert all("mouth" not in o["image_prompt"] and "khẩu hình" not in o["action"] for o in off["sc_1"])
    assert all("mouth clearly visible" in o["image_prompt"] for o in on["sc_1"])
    from bokin import prompts
    seg_llm = [{**seg[0], "label": "Phiên khúc", "lyrics": "câu một"}]
    assert "THẤY RÕ MIỆNG" not in prompts.scenes_prompt({"_mode": "singer", "_lipsync": False}, {}, {}, seg_llm)
    assert "THẤY RÕ MIỆNG" in prompts.scenes_prompt({"_mode": "singer", "_lipsync": True}, {}, {}, seg_llm)


def test_inbox_points_to_handoff(client, old14, images_only):
    c, pid = client, old14["pid"]
    st = c.post(f"/api/projects/{pid}/review", json={"decision": "approved"}).json()
    assert st["review"]["state"] == "da_duyet"
    items = [i for i in c.get("/api/inbox").json()["items"] if i["project_id"] == pid]
    kinds = {i["kind"] for i in items}
    assert "ban_giao" in kinds and not any(k.startswith("giao") or k == "cho_clip" for k in kinds), kinds
    assert next(i for i in items if i["kind"] == "ban_giao")["href"].endswith("/ban-giao")


def test_old_14_project_still_opens_with_clip(client, old14, images_only):
    c, pid = client, old14["pid"]
    st = c.get(f"/api/projects/{pid}").json()
    s0 = st["scenes"][0]
    assert s0["approved_clip_id"] == old14["clip_id"] and s0["clips"]
    assert any(s["data"].get("lipsync") for s in st["scenes"])  # dữ liệu cũ giữ nguyên, chỉ không dùng nữa
    assert st["project"]["audio"].get("vocal_filename")
    plan = c.get(f"/api/projects/{pid}/export/plan").json()
    assert plan["snapshot"]


def test_singer_type_named_without_lipsync(client, images_only):
    """Dự án mới mặc định "Một ca sĩ" (không còn "hát nhép"); tên cũ vẫn là chế độ một ca sĩ; model nhận "Một ca sĩ"."""
    from bokin import prompts
    st = client.post("/api/projects", json={"name": "Mặc định 1.5"}).json()
    assert st["project"]["brief"]["mv_type"] == "Một ca sĩ" and st["project"]["settings"]["mode"] == "singer"
    st = client.post("/api/projects", json={"name": "Tên cũ", "brief": {"mv_type": "Một ca sĩ hát nhép"}}).json()
    assert st["project"]["settings"]["mode"] == "singer"
    pid = st["project"]["id"]
    assert client.patch(f"/api/projects/{pid}", json={"brief": {"mv_type": "Kể chuyện"}}).json()["project"]["settings"]["mode"] == "story"
    assert client.patch(f"/api/projects/{pid}", json={"brief": {"mv_type": "Một ca sĩ"}}).json()["project"]["settings"]["mode"] == "singer"
    txt = prompts.brief_text({"mv_type": "Một ca sĩ hát nhép"})
    assert "Loại MV: Một ca sĩ" in txt and "hát nhép" not in txt


def test_ops_report_images_only(client, old14, images_only):
    """Đo lường: chi phí ngoài app ghi rõ là không theo dõi; vẫn có giờ làm / giờ máy / lượt ảnh / tiền API."""
    pid = old14["pid"]
    o = client.get(f"/api/projects/{pid}/ops").json()
    assert any("ngoài app" in x for x in o["chi_phi"]["moi_phut_mv"]["khong_gom"])
    assert not any("chưa ghi chi phí" in x for x in o["chi_phi"]["moi_phut_mv"]["khong_gom"])
    assert o["luot"]["anh_tao"] >= 4 and "gio_may" in o["thoi_gian"]

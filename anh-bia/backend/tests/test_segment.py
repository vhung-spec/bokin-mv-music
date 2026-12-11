"""Tách nền ca sĩ (segment.py): hàng tách nền chạy nền, mặt nạ PNG, khung / lưới cho Claude, tự tách khi tạo / đổi ảnh
nền, bỏ kết quả cũ khi ảnh nền đổi giữa chừng, nhân bản, "nền mới" để ghép ca sĩ, tải model (kiểm md5), Claude nhận
vùng người. Model thật không chạy trong test (thay bằng mặt nạ giả), trừ test_real_model khi có sẵn tệp model."""
import hashlib
import io
import os
import time
from pathlib import Path

import httpx
import numpy as np
import pytest
from PIL import Image, ImageDraw
from test_ai import claude_requests
from test_thumbnails import create, data_dir, img_bytes

from anhbia import segment as S
from anhbia.config import get_settings


def fake_mask(img: Image.Image) -> Image.Image:
    """Người giả: hình elip ở nửa trái ảnh (vai chạm đáy ảnh)."""
    w, h = img.size
    m = Image.new("L", img.size, 0)
    ImageDraw.Draw(m).ellipse((w * 0.10, h * 0.15, w * 0.45, h * 1.3), fill=255)
    return m


@pytest.fixture()
def fake(monkeypatch):
    calls = []

    def predict(img):
        calls.append(img.size)
        return fake_mask(img)
    monkeypatch.setattr(S, "predict", predict)
    yield calls
    assert S.wait_idle(10)


@pytest.fixture()
def seg_cfg(monkeypatch):
    def setv(**kw):
        for k, v in kw.items():
            monkeypatch.setitem(get_settings().data["segment"], k, v)
    return setv


def done(client, tid, timeout=10):
    assert S.wait_idle(timeout)
    return client.get(f"/api/thumbnails/{tid}").json()


def test_status(client, seg_cfg):
    st = client.get("/api/thumbnails/segment-status").json()
    assert st["enabled"] is True and st["auto"] is False and st["model"] == "isnet-general-use"
    assert st["ready"] is True and st["downloaded"] is False and "tự tải" in st["status"]
    seg_cfg(download=False)
    st = client.get("/api/thumbnails/segment-status").json()
    assert st["ready"] is False and "isnet-general-use.onnx" in st["status"]
    seg_cfg(model="khong-co")
    assert "khong-co" in client.get("/api/thumbnails/segment-status").json()["status"]
    seg_cfg(enabled=False)
    st = client.get("/api/thumbnails/segment-status").json()
    assert st["enabled"] is False and st["ready"] is False


def test_pre_post_process():
    img = Image.new("RGB", (1920, 1080), (255, 128, 0))
    for name in ("isnet-general-use", "birefnet-lite"):
        spec = S.MODELS[name]
        x = S.preprocess(img, spec)
        assert x.shape == (1, 3, 1024, 1024) and x.dtype == np.float32
        r = (1.0 - spec["mean"][0]) / spec["std"][0]
        assert abs(float(x[0, 0, 5, 5]) - r) < 1e-4
    out = np.zeros((1, 1, 1024, 1024), np.float32) - 4
    out[0, 0, :, :300] = 6
    for sig in (False, True):
        m = S.postprocess(out, {"sigmoid": sig}, (1920, 1080))
        a = np.asarray(m)
        assert m.size == (1920, 1080) and a[500, 100] == 255 and a[500, 1800] == 0
    assert np.asarray(S.postprocess(np.zeros((1, 1, 8, 8)), {"sigmoid": False}, (16, 9))).max() == 0


def test_mask_stats():
    st = S.mask_stats(fake_mask(Image.new("RGB", (1280, 720))))
    b = st["bbox"]
    assert abs(b["x"] - 0.10) < 0.01 and abs(b["y"] - 0.15) < 0.01 and abs(b["x"] + b["w"] - 0.45) < 0.01
    assert abs(b["y"] + b["h"] - 1.0) < 0.01 and 0.15 < st["area"] < 0.3
    g = st["grid"]
    assert len(g) == 9 and all(len(r) == 16 and r.isdigit() for r in g)
    assert g[8][4] == "9" and g[0][4] == "0" and set(g[4][10:]) == {"0"}
    empty = S.mask_stats(Image.new("L", (64, 36), 0))
    assert empty["bbox"] is None and empty["area"] == 0


def test_cutout_on_demand(client, fake):
    t = create(client)
    tid = t["id"]
    assert t["cutout"] == {} and t["backdrop"] is None and not fake  # auto = false trong test
    r = client.post(f"/api/thumbnails/{tid}/cutout")
    assert r.status_code == 200 and r.json()["cutout"]["status"] in ("pending", "running", "done")
    assert r.json()["rev"] == t["rev"]  # tách nền không làm bản đang mở bị báo xung đột
    t = done(client, tid)
    c = t["cutout"]
    assert c["status"] == "done" and c["model"] == "isnet-general-use" and c["seconds"] >= 0 and "error" not in c
    assert c["url"].startswith(f"/media/thumbnails/{tid}/mask.png?v=") and (c["width"], c["height"]) == (1920, 1080)
    assert abs(c["bbox"]["x"] - 0.10) < 0.01 and 0.15 < c["area"] < 0.3 and "grid" not in c and "job" not in c
    assert fake == [(1920, 1080)]
    m = client.get(c["url"])
    assert m.status_code == 200
    im = Image.open(io.BytesIO(m.content))
    assert im.mode == "LA" and im.size == (1920, 1080)
    a = np.asarray(im.getchannel("A"))
    assert a[700, 500] == 255 and a[300, 1500] == 0 and np.asarray(im.getchannel("L")).max() == 0
    assert client.post("/api/thumbnails/thb_khong_co/cutout").status_code == 404


def test_auto_and_background_change(client, fake, seg_cfg):
    seg_cfg(auto=True)
    t = create(client, content=img_bytes(3840, 2160))
    tid = t["id"]
    assert t["cutout"]["status"] in ("pending", "running", "done")
    t = done(client, tid)
    assert t["cutout"]["status"] == "done" and (t["cutout"]["width"], t["cutout"]["height"]) == (2560, 1440)
    first = t["cutout"]["url"]
    # đổi ảnh nền: mặt nạ cũ bỏ ngay (không còn khớp), tách lại theo ảnh mới
    r = client.post(f"/api/thumbnails/{tid}/background", files={"file": ("b.jpg", img_bytes(1280, 720), "image/jpeg")})
    assert r.status_code == 200 and "url" not in r.json()["cutout"]
    t = done(client, tid)
    assert t["cutout"]["status"] == "done" and t["cutout"]["width"] == 1280 and t["cutout"]["url"] != first
    # tắt tự động: đổi ảnh nền thì xóa mặt nạ, chờ nhân viên bấm tách nền
    seg_cfg(auto=False)
    r = client.post(f"/api/thumbnails/{tid}/background", files={"file": ("b.jpg", img_bytes(), "image/jpeg")})
    assert r.json()["cutout"] == {} and not (data_dir(client) / f"thumbnails/{tid}/mask.png").exists()


def test_rerun_keeps_old_mask_and_stale_job(client, fake):
    from anhbia.db import get_db
    tid = create(client)["id"]
    client.post(f"/api/thumbnails/{tid}/cutout")
    t = done(client, tid)
    old_job = get_db().get("thumbnails", tid)["cutout"]["job"]
    # tách lại trên cùng ảnh nền: giữ mặt nạ cũ trong lúc chờ
    row = S.schedule(tid, keep=True)
    assert row["cutout"]["status"] in ("pending", "running", "done") and row["cutout"]["path"]
    assert row["cutout"]["job"] != old_job
    assert S.wait_idle(10)
    # công việc cũ (ảnh nền đã đổi / đã tách lại) chạy muộn: không ghi đè kết quả mới
    before = get_db().get("thumbnails", tid)["cutout"]
    S.run_job(tid, old_job)
    assert get_db().get("thumbnails", tid)["cutout"] == before and t["cutout"]["status"] == "done"


def test_error_then_recover(client, monkeypatch):
    def boom(img):
        raise RuntimeError("hỏng")
    monkeypatch.setattr(S, "predict", boom)
    tid = create(client)["id"]
    client.post(f"/api/thumbnails/{tid}/cutout")
    c = done(client, tid)["cutout"]
    assert c["status"] == "error" and "RuntimeError" in c["error"] and "url" not in c

    def missing(img):
        raise S.SegmentError("Chưa có model X")
    monkeypatch.setattr(S, "predict", missing)
    client.post(f"/api/thumbnails/{tid}/cutout")
    assert done(client, tid)["cutout"]["error"] == "Chưa có model X"
    monkeypatch.setattr(S, "predict", fake_mask)  # luồng nền vẫn sống
    client.post(f"/api/thumbnails/{tid}/cutout")
    assert done(client, tid)["cutout"]["status"] == "done"


def test_disabled(client, seg_cfg, fake):
    tid = create(client)["id"]
    seg_cfg(enabled=False)
    r = client.post(f"/api/thumbnails/{tid}/cutout")
    assert r.status_code == 400 and "tắt" in r.json()["detail"]
    seg_cfg(enabled=True, model="khong-co")
    assert client.post(f"/api/thumbnails/{tid}/cutout").status_code == 400


def test_requeue_on_start(client, fake):
    from anhbia.db import get_db, new_id
    tid = create(client)["id"]
    job = new_id("seg")
    get_db().update("thumbnails", tid, {"cutout": {"status": "running", "job": job, "model": "isnet-general-use"}})
    S.start(requeue=True)  # như khi máy chủ khởi động lại giữa chừng
    assert done(client, tid)["cutout"]["status"] == "done"


def test_backdrop(client):
    t = create(client)
    tid, rev = t["id"], t["rev"]
    r = client.post(f"/api/thumbnails/{tid}/backdrop", files={"file": ("nen-moi.png", img_bytes(2560, 1440, "PNG"), "image/png")})
    assert r.status_code == 200, r.text
    b = r.json()["backdrop"]
    assert b["url"].startswith(f"/media/thumbnails/{tid}/backdrop.jpg?v=") and (b["width"], b["height"]) == (2560, 1440)
    assert r.json()["rev"] == rev + 1
    assert client.get(b["url"]).headers["content-type"] == "image/jpeg"
    assert client.post(f"/api/thumbnails/{tid}/backdrop",
                       files={"file": ("x.jpg", img_bytes(320, 180), "image/jpeg")}).status_code == 400
    r = client.delete(f"/api/thumbnails/{tid}/backdrop")
    assert r.json()["backdrop"] is None and r.json()["rev"] == rev + 2
    assert not (data_dir(client) / f"thumbnails/{tid}/backdrop.jpg").exists()
    assert client.post("/api/thumbnails/thb_khong_co/backdrop",
                       files={"file": ("x.jpg", img_bytes(), "image/jpeg")}).status_code == 404


def test_duplicate_copies_mask_and_backdrop(client, fake, seg_cfg):
    tid = create(client)["id"]
    client.post(f"/api/thumbnails/{tid}/cutout")
    done(client, tid)
    client.post(f"/api/thumbnails/{tid}/backdrop", files={"file": ("n.jpg", img_bytes(), "image/jpeg")})
    n = len(fake)
    d = client.post(f"/api/thumbnails/{tid}/duplicate", json={}).json()
    assert d["cutout"]["status"] == "done" and f"/thumbnails/{d['id']}/mask.png" in d["cutout"]["url"]
    assert f"/thumbnails/{d['id']}/backdrop.jpg" in d["backdrop"]["url"] and len(fake) == n
    # bản gốc chưa tách nền: bản sao tự tách (nếu bật tự động)
    seg_cfg(auto=True)
    tid2 = create(client)["id"]
    assert S.wait_idle(10)
    client.post(f"/api/thumbnails/{tid2}/cutout")  # vẫn chạy được khi đang có kết quả
    d2 = client.post(f"/api/thumbnails/{tid2}/duplicate", json={}).json()
    assert done(client, d2["id"])["cutout"]["status"] == "done"


def test_download_model(client, mock_url, seg_cfg, tmp_path, monkeypatch):
    import mock_services
    good = hashlib.md5(mock_services.MODEL_BYTES).hexdigest()
    monkeypatch.setitem(S.MODELS, "thu", {**S.MODELS["isnet-general-use"], "file": "thu.onnx", "md5": good})
    monkeypatch.setitem(S.MODELS, "sai", {**S.MODELS["isnet-general-use"], "file": "sai.onnx", "md5": "0" * 32})
    monkeypatch.setitem(S.MODELS, "missing", {**S.MODELS["isnet-general-use"], "file": "missing.onnx"})
    seg_cfg(models_dir=str(tmp_path / "m"))
    p = S.ensure_model("thu")
    assert p == tmp_path / "m" / "thu.onnx" and p.read_bytes() == mock_services.MODEL_BYTES
    n = len([r for r in httpx.get(f"{mock_url}/_mock/requests").json() if r["kind"] == "model"])
    assert S.ensure_model("thu") == p  # đã có: không tải lại
    assert len([r for r in httpx.get(f"{mock_url}/_mock/requests").json() if r["kind"] == "model"]) == n
    with pytest.raises(S.SegmentError, match="md5"):
        S.ensure_model("sai")
    with pytest.raises(S.SegmentError, match="404"):
        S.ensure_model("missing")
    assert sorted(x.name for x in (tmp_path / "m").iterdir()) == ["thu.onnx"]  # không sót tệp dở
    seg_cfg(download=False)
    with pytest.raises(S.SegmentError, match="sai.onnx"):
        S.ensure_model("sai")
    seg_cfg(models_dir="", download=True)
    assert S.models_dir() == data_dir(client) / "models"


def test_claude_gets_person(client, key, mock, mock_url, fake):
    tid = create(client)["id"]
    r = client.post(f"/api/thumbnails/{tid}/suggest", json={})
    assert r.status_code == 200, r.text
    ctx = claude_requests(mock_url)[-1]["context"]
    assert "nguoi_tach_nen" not in ctx
    props = r.json()["result"]["proposals"]
    assert all(p["person_behind"] is False and p["rim_light"] == 0 and p["background_dim"] == 0 for p in props)
    # chưa tách nền: không dời / phóng / lật ca sĩ được (Claude giả lập "lỡ" đề xuất)
    assert all((p["person_x"], p["person_y"], p["person_scale"], p["person_flip"]) == (0, 0, 1, False) for p in props)

    client.post(f"/api/thumbnails/{tid}/cutout")
    done(client, tid)
    r = client.post(f"/api/thumbnails/{tid}/suggest", json={})
    req = claude_requests(mock_url)[-1]
    person = req["context"]["nguoi_tach_nen"]
    assert abs(person["khung"]["x"] - 0.10) < 0.01 and len(person["luoi_16x9"]) == 9 and person["ti_le_dien_tich"] > 0.1
    assert "nguoi_tach_nen" in req["system"] and "person_behind" in req["system"]
    props = r.json()["result"]["proposals"]
    assert props[0]["rim_light"] == 0.45 and props[0]["background_dim"] == 0.3 and props[1]["person_behind"] is True
    # đổi nền: dời / phóng ca sĩ; giữ ảnh gốc: không dời
    assert (props[2]["background_scene"], props[2]["person_x"], props[2]["person_y"], props[2]["person_scale"]) == ("hoa-dao", -0.08, 0.05, 1.15)
    assert (props[0]["person_x"], props[0]["person_scale"]) == (0, 1)
    assert "person_flip" in req["system"]


def _job(client, tid, body=None):
    j = client.post(f"/api/thumbnails/{tid}/suggest-jobs", json=body or {}).json()
    seen = {j["status"]}
    for _ in range(200):
        j = client.get(f"/api/thumbnails/{tid}/suggest-jobs/{j['id']}").json()
        seen.add(j["status"])
        if j["status"] in ("done", "error"):
            return j, seen
        time.sleep(0.05)
    raise AssertionError(j)


def test_ai_job_segments_first(client, key, mock, mock_url, fake, seg_cfg, monkeypatch):
    """Bấm "Gợi ý bố cục" khi ảnh chưa tách nền: máy chủ tự tách trước (trang thấy "segmenting") rồi mới gửi Claude."""
    seg_cfg(ai=True)
    slow = fake_mask

    def predict(img):
        time.sleep(0.4)  # đủ lâu để trang kịp thấy trạng thái "đang tách nền"
        return slow(img)
    monkeypatch.setattr(S, "predict", predict)
    tid = create(client)["id"]
    assert not client.get(f"/api/thumbnails/{tid}").json().get("cutout")
    j, seen = _job(client, tid)
    assert j["status"] == "done", j
    assert "segmenting" in seen
    assert client.get(f"/api/thumbnails/{tid}").json()["cutout"]["status"] == "done"
    assert "nguoi_tach_nen" in claude_requests(mock_url)[-1]["context"]
    assert j["result"]["result"]["proposals"][2]["person_scale"] == 1.15
    # đã có mặt nạ: không tách lại
    n = len(claude_requests(mock_url))
    j, seen = _job(client, tid)
    assert j["status"] == "done" and "segmenting" not in seen and len(claude_requests(mock_url)) == n + 1


def test_ai_job_no_segment_when_off_or_failed(client, key, mock, mock_url, seg_cfg, monkeypatch):
    calls = []
    monkeypatch.setattr(S, "predict", lambda img: calls.append(1) or fake_mask(img))
    tid = create(client)["id"]
    j, _ = _job(client, tid)  # [segment] ai = false (cấu hình test): gửi Claude luôn
    assert j["status"] == "done" and not calls and "nguoi_tach_nen" not in claude_requests(mock_url)[-1]["context"]
    # tách lỗi lần trước: không tự tách lại mỗi lần bấm (nhân viên tách lại ở thẻ Ca sĩ)
    seg_cfg(ai=True)

    def boom(img):
        raise S.SegmentError("hỏng")
    monkeypatch.setattr(S, "predict", boom)
    client.post(f"/api/thumbnails/{tid}/cutout")
    assert done(client, tid)["cutout"]["status"] == "error"
    monkeypatch.setattr(S, "predict", lambda img: calls.append(1) or fake_mask(img))
    j, seen = _job(client, tid)
    assert j["status"] == "done" and not calls and "segmenting" not in seen


@pytest.mark.skipif(not os.environ.get("ANHBIA_TEST_MODELS"), reason="đặt ANHBIA_TEST_MODELS = thư mục có isnet-general-use.onnx")
def test_real_model(client, seg_cfg):
    seg_cfg(models_dir=os.environ["ANHBIA_TEST_MODELS"], download=False)
    photo = os.environ.get("ANHBIA_TEST_PHOTO")
    img = Image.open(photo).convert("RGB") if photo else Image.open(io.BytesIO(img_bytes())).convert("RGB")
    m = S.predict(img)
    a = np.asarray(m)
    assert m.size == img.size and m.mode == "L" and a.max() > 200
    st = S.mask_stats(m)
    if photo:  # ảnh thử: ca sĩ ở nửa trái
        assert st["bbox"]["x"] + st["bbox"]["w"] / 2 < 0.5 and 0.05 < st["area"] < 0.6
    S.unload()
    assert Path(os.environ["ANHBIA_TEST_MODELS"], "isnet-general-use.onnx").is_file()


def test_old_database_gets_new_columns(tmp_path):
    """CSDL tạo từ bản trước (chưa có cột cutout / backdrop) được bổ sung cột khi mở."""
    import sqlite3

    from anhbia.db import SCHEMA, Database
    old = SCHEMA.replace("  cutout TEXT NOT NULL DEFAULT '{}',\n  backdrop TEXT,\n", "")
    assert old != SCHEMA
    p = tmp_path / "cu.db"
    con = sqlite3.connect(p)
    con.executescript(old)
    con.execute("INSERT INTO thumbnails (id, name, created_at, updated_at) VALUES ('thb_cu', 'Cũ', 'x', 'x')")
    con.commit()
    con.close()
    db = Database(p)
    row = db.get("thumbnails", "thb_cu")
    assert row["cutout"] == {} and row["backdrop"] is None
    db.close()

"""Ảnh bìa YouTube (#/anh-bia): ảnh nền, thiết kế + kiểm tra phiên bản khi lưu, các bản xuất JPG, nhân bản / xóa,
tạo từ ảnh cảnh đã duyệt, danh mục chữ, logo kênh, đặt ảnh bìa cho video YouTube có sẵn, phân quyền + nhật ký."""
import io
import json
import uuid
from pathlib import Path

import httpx
import numpy as np
import pytest
from fastapi.testclient import TestClient
from PIL import Image, ImageDraw

NAME = "Giọt Nước Mắt Ngà"


def img_bytes(w=1920, h=1080, fmt="JPEG", mode="RGB", quality=90, noise=False, exif_orientation=None) -> bytes:
    if noise:
        im = Image.fromarray(np.random.default_rng(7).integers(0, 256, (h, w, 3), dtype=np.uint8))
    else:
        im = Image.new(mode, (w, h), (70, 40, 110, 255) if mode == "RGBA" else (70, 40, 110))
        d = ImageDraw.Draw(im)
        d.ellipse((w * 0.15, h * 0.1, w * 0.4, h * 0.6), fill=(225, 185, 160) + ((255,) if mode == "RGBA" else ()))
        d.rectangle((w * 0.6, h * 0.2, w * 0.9, h * 0.8), fill=(20, 20, 60) + ((128,) if mode == "RGBA" else ()))
    buf = io.BytesIO()
    kw = {"quality": quality} if fmt == "JPEG" else {}
    if exif_orientation:
        ex = Image.Exif()
        ex[0x0112] = exif_orientation
        kw["exif"] = ex.tobytes()
    im.save(buf, fmt, **kw)
    return buf.getvalue()


def create(client, name=NAME, content=None, filename="nen.jpg", **form):
    data = {"name": name, **form} if name is not None else form
    r = client.post("/api/thumbnails", files={"file": (filename, content or img_bytes(), "image/jpeg")}, data=data)
    assert r.status_code == 200, r.text
    return r.json()


def export(client, tid, content=None, design=None):
    data = {"design": json.dumps(design, ensure_ascii=False)} if design is not None else {}
    return client.post(f"/api/thumbnails/{tid}/export", files={"file": ("bia.jpg", content or img_bytes(), "image/jpeg")},
                       data=data)


def data_dir(client) -> Path:
    return Path(client.get("/api/settings").json()["data_dir"])


def test_create_get_list(client):
    t = create(client)
    tid = t["id"]
    assert tid.startswith("thb_") and t["name"] == NAME and t["project_id"] is None and t["scene_id"] is None
    bg = t["background"]
    assert bg["url"].startswith(f"/media/thumbnails/{tid}/background.jpg?v=") and (bg["width"], bg["height"]) == (1920, 1080)
    assert isinstance(t["faces"], list) and all(set(f) == {"x", "y", "w", "h", "score"} for f in t["faces"])
    assert t["design"] is None and t["hints"] == {} and t["rev"] == 0 and t["versions"] == [] and t["youtube"] == []
    assert t["created_at"] and t["updated_at"] and "created_by" in t
    r = client.get(bg["url"])
    assert r.status_code == 200 and r.headers["content-type"] == "image/jpeg"
    assert client.get(f"/api/thumbnails/{tid}").json() == t
    items = client.get("/api/thumbnails").json()["items"]
    assert items[0]["id"] == tid  # mới nhất trước
    it = items[0]
    assert it == {"id": tid, "name": NAME, "project_id": None, "background_url": bg["url"], "latest_url": None,
                  "versions": 0, "updated_at": t["updated_at"], "created_by": t["created_by"]}
    assert not client.get("/api/thumbnails", params={"project_id": "pj_khong_co"}).json()["items"]


def test_background_normalized(client):
    # PNG trong suốt, rộng 4000 -> JPEG RGB rộng 3840 giữ tỉ lệ; tên lấy từ tên tệp
    t = create(client, name=None, content=img_bytes(4000, 2250, fmt="PNG", mode="RGBA"), filename="giot_nuoc-mat.png")
    assert t["name"] == "Giot nuoc mat" and (t["background"]["width"], t["background"]["height"]) == (3840, 2160)
    with Image.open(data_dir(client) / "thumbnails" / t["id"] / "background.jpg") as im:
        assert im.format == "JPEG" and im.mode == "RGB" and im.size == (3840, 2160)
    # ảnh chụp dọc có EXIF xoay 90° -> xoay đúng chiều trước khi lưu
    t = create(client, name=None, content=img_bytes(1080, 1920, exif_orientation=6), filename="image.jpg")
    assert t["name"] == "Ảnh bìa mới" and (t["background"]["width"], t["background"]["height"]) == (1920, 1080)
    assert create(client, name=None, filename="anh-nen.png")["name"] == "Ảnh bìa mới"


def test_create_rejects(client):
    r = client.post("/api/thumbnails", files={"file": ("nho.jpg", img_bytes(600, 400), "image/jpeg")})
    assert r.status_code == 400 and r.json()["detail"] == "Ảnh nền quá nhỏ (tối thiểu 640×360)"
    r = client.post("/api/thumbnails", files={"file": ("x.jpg", b"khong phai anh", "image/jpeg")})
    assert r.status_code == 400
    r = client.post("/api/thumbnails", files={"file": ("x.gif", img_bytes(fmt="GIF"), "image/gif")})
    assert r.status_code == 400
    r = client.post("/api/thumbnails", files={"file": ("nen.jpg", img_bytes(), "image/jpeg")}, data={"project_id": "pj_khong_co"})
    assert r.status_code == 404
    r = client.get("/api/thumbnails/thb_khongco")
    assert r.status_code == 404 and r.json()["detail"] == "Không có ảnh bìa này"


def test_put_design_and_conflict(client):
    t = create(client)
    tid = t["id"]
    design = {"template": "mv-chu-phai", "mirror": False, "tone": "tim", "fields": {"title": "Giọt nước mắt ngà"}}
    r = client.put(f"/api/thumbnails/{tid}", json={"design": design, "base_rev": 0})
    assert r.status_code == 200 and r.json()["rev"] == 1 and r.json()["design"] == design
    r = client.put(f"/api/thumbnails/{tid}", json={"design": {"x": 1}, "base_rev": 0})
    assert r.status_code == 409 and r.json()["code"] == "conflict" and "người khác sửa" in r.json()["detail"]
    assert client.get(f"/api/thumbnails/{tid}").json()["design"] == design
    r = client.put(f"/api/thumbnails/{tid}", json={"name": "  Giọt   nước mắt ngà (tím) "})
    assert r.json()["name"] == "Giọt nước mắt ngà (tím)" and r.json()["rev"] == 2 and r.json()["design"] == design
    assert client.put(f"/api/thumbnails/{tid}", json={"name": "  "}).status_code == 400
    assert client.put(f"/api/thumbnails/{tid}", json={"design": {"big": "x" * 310_000}}).status_code == 400
    r = client.put(f"/api/thumbnails/{tid}", json={"design": None, "base_rev": 2})
    assert r.status_code == 200 and r.json()["design"] is None and r.json()["rev"] == 3


def test_export_versions_and_download(client):
    t = create(client)
    tid = t["id"]
    design = {"template": "mv-chu-phai", "fields": {"title": NAME}}
    r = export(client, tid, design=design)
    assert r.status_code == 200, r.text
    v1, th = r.json()["version"], r.json()["thumbnail"]
    assert v1["n"] == 1 and v1["filename"] == "giot-nuoc-mat-nga_bia_v1.jpg" and (v1["width"], v1["height"]) == (1920, 1080)
    assert v1["url"] == f"/media/thumbnails/{tid}/v1.jpg" and v1["bytes"] > 0 and "design" not in v1
    assert th["design"] == design and th["rev"] == 1 and len(th["versions"]) == 1 and "design" not in th["versions"][0]
    v2 = export(client, tid, img_bytes(1280, 720)).json()["version"]
    assert v2["n"] == 2 and v2["filename"] == "giot-nuoc-mat-nga_bia_v2.jpg" and (v2["width"], v2["height"]) == (1280, 720)
    d = client.get(v2["download_url"])
    assert d.status_code == 200 and d.headers["content-type"] == "image/jpeg"
    assert 'filename="giot-nuoc-mat-nga_bia_v2.jpg"' in d.headers["content-disposition"]
    assert len(d.content) == v2["bytes"] and client.get(v2["url"]).content == d.content
    assert client.get(f"/api/thumbnails/{tid}/versions/9/download").status_code == 404
    it = next(i for i in client.get("/api/thumbnails").json()["items"] if i["id"] == tid)
    assert it["versions"] == 2 and it["latest_url"] == v2["url"]
    # phiên bản cũ vẫn giữ nguyên
    assert client.get(v1["url"]).status_code == 200


def test_export_rejects(client):
    tid = create(client)["id"]
    r = export(client, tid, img_bytes(1920, 1000))
    assert r.status_code == 400 and r.json()["detail"] == "Ảnh xuất phải đúng tỉ lệ 16:9"
    assert export(client, tid, img_bytes(fmt="PNG")).status_code == 400
    assert export(client, tid, img_bytes(608, 342)).status_code == 400
    assert export(client, tid, b"khong phai anh").status_code == 400
    r = client.post(f"/api/thumbnails/{tid}/export", files={"file": ("bia.jpg", img_bytes(), "image/jpeg")},
                    data={"design": "{khong phai json"})
    assert r.status_code == 400
    big = img_bytes(2560, 1440, quality=100, noise=True)
    assert len(big) > 2 * 1024 * 1024
    r = export(client, tid, big)
    assert r.status_code == 413 and r.json()["detail"] == "Ảnh xuất vượt 2 MB — YouTube không nhận"
    assert client.get(f"/api/thumbnails/{tid}").json()["versions"] == []
    assert export(client, "thb_khongco").status_code == 404


def test_replace_background(client):
    t = create(client)
    r = client.post(f"/api/thumbnails/{t['id']}/background", files={"file": ("moi.png", img_bytes(1280, 720, fmt="PNG"), "image/png")})
    assert r.status_code == 200, r.text
    n = r.json()
    assert (n["background"]["width"], n["background"]["height"]) == (1280, 720) and n["rev"] == t["rev"] + 1
    assert isinstance(n["faces"], list) and client.get(n["background"]["url"]).status_code == 200
    r = client.post(f"/api/thumbnails/{t['id']}/background", files={"file": ("nho.jpg", img_bytes(320, 180), "image/jpeg")})
    assert r.status_code == 400 and client.get(f"/api/thumbnails/{t['id']}").json()["background"]["width"] == 1280


def test_duplicate_and_delete(client):
    t = create(client)
    design = {"template": "album-2-cot", "fields": {"title": "Tình Ca Xưa"}}
    client.put(f"/api/thumbnails/{t['id']}", json={"design": design})
    export(client, t["id"])
    d = client.post(f"/api/thumbnails/{t['id']}/duplicate").json()
    assert d["id"] != t["id"] and d["name"] == f"{NAME} (bản 2)" and d["design"] == design and d["versions"] == []
    assert d["faces"] == t["faces"] and d["rev"] == 0 and client.get(d["background"]["url"]).status_code == 200
    d2 = client.post(f"/api/thumbnails/{t['id']}/duplicate", json={"name": "Bản tông xanh"}).json()
    assert d2["name"] == "Bản tông xanh"
    assert client.delete(f"/api/thumbnails/{d['id']}").json() == {"ok": True}
    assert client.get(f"/api/thumbnails/{d['id']}").status_code == 404
    assert client.put(f"/api/thumbnails/{d['id']}", json={"name": "x"}).status_code == 404
    assert d["id"] not in [i["id"] for i in client.get("/api/thumbnails").json()["items"]]
    assert client.delete(f"/api/thumbnails/{d['id']}").status_code == 404


def test_catalog(client):
    f = data_dir(client) / "thumbnail_catalog.json"
    f.unlink(missing_ok=True)
    try:
        cat = client.get("/api/thumbnails/catalog").json()
        assert {"title": "Rong Rêu", "composer": "Nguyễn Tâm"} in cat["songs"]
        assert {"title": "Giọt Nước Mắt Ngà", "composer": "Ngô Thụy Miên"} in cat["songs"]
        titles = [s["title"] for s in cat["songs"]]
        assert len(titles) == len(set(titles)) and "Mưa Hồng" in titles and "Hạ Trắng" in titles
        assert cat["singers"] == ["Thúy Lan", "Linh Anh", "Lan Anh"]
        assert "Trịnh Công Sơn" in cat["composers"] and len(cat["composers"]) == len(set(cat["composers"]))
        assert {s["composer"] for s in cat["songs"]} == set(cat["composers"])
        new = {"songs": [{"title": " Diễm  Xưa ", "composer": "Trịnh Công Sơn"}, {"title": "diễm xưa", "composer": "trịnh công sơn"},
                         {"title": "", "composer": "x"}, {"title": "Chờ Đông", "composer": "Ngân Giang"}],
               "singers": ["Thúy Lan", " thúy lan", "", "Linh Anh"], "composers": ["Trịnh Công Sơn"]}
        r = client.put("/api/thumbnails/catalog", json=new)
        assert r.status_code == 200
        want = {"songs": [{"title": "Diễm Xưa", "composer": "Trịnh Công Sơn"}, {"title": "Chờ Đông", "composer": "Ngân Giang"}],
                "singers": ["Thúy Lan", "Linh Anh"], "composers": ["Trịnh Công Sơn"]}
        assert r.json() == want and client.get("/api/thumbnails/catalog").json() == want and f.is_file()
        assert client.put("/api/thumbnails/catalog", json={"singers": [1, 2]}).status_code == 400
        assert client.put("/api/thumbnails/catalog", json={"songs": [{"title": 5}]}).status_code == 400
        assert client.get("/api/thumbnails/catalog").json() == want
    finally:
        f.unlink(missing_ok=True)


def test_brand_logo(client):
    assert client.get("/api/thumbnails/brand").json() == {"logo_url": None}
    r = client.post("/api/thumbnails/brand/logo", files={"file": ("logo.png", img_bytes(2000, 500, fmt="PNG", mode="RGBA"), "image/png")})
    assert r.status_code == 200, r.text
    url = r.json()["logo_url"]
    assert url.startswith("/media/brand/logo.png?v=") and client.get("/api/thumbnails/brand").json()["logo_url"] == url
    with Image.open(io.BytesIO(client.get(url).content)) as im:
        assert im.format == "PNG" and im.mode == "RGBA" and im.size == (1024, 256)
    assert client.post("/api/thumbnails/brand/logo", files={"file": ("x.png", b"khong phai anh", "image/png")}).status_code == 400
    assert client.delete("/api/thumbnails/brand/logo").json() == {"logo_url": None}
    assert client.get("/api/thumbnails/brand").json() == {"logo_url": None}


@pytest.mark.parametrize("text,vid", [
    ("dQw4w9WgXcQ", "dQw4w9WgXcQ"), ("https://www.youtube.com/watch?v=dQw4w9WgXcQ&t=42s", "dQw4w9WgXcQ"),
    ("https://youtu.be/dQw4w9WgXcQ?si=abc", "dQw4w9WgXcQ"), ("youtube.com/shorts/dQw4w9WgXcQ", "dQw4w9WgXcQ"),
    ("https://www.youtube.com/live/dQw4w9WgXcQ?feature=share", "dQw4w9WgXcQ"),
    ("https://m.youtube.com/watch?feature=youtu.be&v=dQw4w9WgXcQ", "dQw4w9WgXcQ"),
    ("https://studio.youtube.com/video/dQw4w9WgXcQ/edit", "dQw4w9WgXcQ"),
    ("https://www.youtube.com/embed/dQw4w9WgXcQ", "dQw4w9WgXcQ"),
    ("abc", None), ("https://example.com/watch?v=dQw4w9WgXcQ", None), ("https://www.youtube.com/@nhactrinhtanthoi", None),
    ("", None)])
def test_parse_video_id(text, vid):
    from bokin.thumbnails import parse_video_id
    assert parse_video_id(text) == vid


def test_youtube_set(client, mock_url, monkeypatch):
    for k in ("YOUTUBE_CLIENT_ID", "YOUTUBE_CLIENT_SECRET", "YOUTUBE_REFRESH_TOKEN"):
        monkeypatch.delenv(k, raising=False)
    st = client.get("/api/thumbnails/youtube-status").json()
    assert st["configured"] is False and "YOUTUBE_CLIENT_ID" in st["status"]
    tid = create(client)["id"]
    url = "https://www.youtube.com/watch?v=dQw4w9WgXcQ&t=10"
    r = client.post(f"/api/thumbnails/{tid}/youtube", json={"video": url})
    assert r.status_code == 400 and r.json()["detail"] == "Chưa xuất ảnh bìa nào"
    v1 = export(client, tid).json()["version"]
    v2 = export(client, tid, img_bytes(1280, 720)).json()["version"]
    r = client.post(f"/api/thumbnails/{tid}/youtube", json={"video": url})
    assert r.status_code == 400 and "YOUTUBE_CLIENT_ID" in r.json()["detail"]
    for k in ("YOUTUBE_CLIENT_ID", "YOUTUBE_CLIENT_SECRET", "YOUTUBE_REFRESH_TOKEN"):
        monkeypatch.setenv(k, "test-" + k.lower())
    assert client.get("/api/thumbnails/youtube-status").json()["configured"] is True
    r = client.post(f"/api/thumbnails/{tid}/youtube", json={"video": "khong-phai-link"})
    assert r.status_code == 400 and r.json()["detail"] == "Không đọc được mã video YouTube"
    assert client.post(f"/api/thumbnails/{tid}/youtube", json={"video": url, "version": 9}).status_code == 400
    t0 = max([x["t"] for x in httpx.get(f"{mock_url}/_mock/requests").json()] or [0])
    r = client.post(f"/api/thumbnails/{tid}/youtube", json={"video": url})
    assert r.status_code == 200, r.text
    res = r.json()
    assert res["ok"] is True and res["video_id"] == "dQw4w9WgXcQ" and res["message"] == "Đã đặt ảnh bìa cho video dQw4w9WgXcQ"
    r = client.post(f"/api/thumbnails/{tid}/youtube", json={"video": "https://youtu.be/AbCdEfGhIj0", "version": 1})
    assert r.status_code == 200
    log = [x["body"] for x in httpx.get(f"{mock_url}/_mock/requests").json() if x["t"] > t0 and x["kind"] == "yt_thumbnail"]
    assert [(x["video_id"], x["bytes"], x["is_jpeg"]) for x in log] == [("dQw4w9WgXcQ", v2["bytes"], True),
                                                                        ("AbCdEfGhIj0", v1["bytes"], True)]
    hist = client.get(f"/api/thumbnails/{tid}").json()["youtube"]
    assert [(h["video_id"], h["version"]) for h in hist] == [("dQw4w9WgXcQ", 2), ("AbCdEfGhIj0", 1)] and all(h["at"] for h in hist)


def test_from_scene(client):
    pid = client.post("/api/projects", json={"name": NAME, "brief": {"composer": "Ngô Thụy Miên"}}).json()["project"]["id"]
    client.patch(f"/api/projects/{pid}", json={"settings": {"singer": {"name": "Thúy Lan"}}})
    r = client.post("/api/thumbnails/from-scene", json={"project_id": pid})
    assert r.status_code == 400 and r.json()["detail"] == "Dự án chưa có ảnh cảnh nào đã duyệt"
    assert client.post("/api/thumbnails/from-scene", json={"project_id": "pj_khong_co"}).status_code == 404
    st = client.post(f"/api/projects/{pid}/scenes", json={}).json()
    st = client.post(f"/api/projects/{pid}/scenes", json={}).json()
    s1, s2 = st["scenes"][0]["id"], st["scenes"][1]["id"]
    for sid in (s1, s2):
        st = client.post(f"/api/projects/{pid}/scenes/{sid}/images/upload",
                         files={"file": ("canh.jpg", img_bytes(1920, 1080), "image/jpeg")}).json()
    im2 = next(s for s in st["scenes"] if s["id"] == s2)["images"][-1]["id"]
    assert client.post(f"/api/projects/{pid}/scenes/{s2}/images/{im2}/approve").status_code == 200
    r = client.post("/api/thumbnails/from-scene", json={"project_id": pid, "scene_id": s1})
    assert r.status_code == 400 and r.json()["detail"] == "Cảnh này chưa có ảnh đã duyệt"
    assert client.post("/api/thumbnails/from-scene", json={"project_id": pid, "scene_id": "sc_khong_co"}).status_code == 404
    r = client.post("/api/thumbnails/from-scene", json={"project_id": pid, "scene_id": None})
    assert r.status_code == 200, r.text
    t = r.json()
    assert t["name"] == NAME and t["project_id"] == pid and t["scene_id"] == s2
    assert t["hints"] == {"title": NAME, "singer": "Thúy Lan", "composer": "Ngô Thụy Miên"}
    assert (t["background"]["width"], t["background"]["height"]) == (1920, 1080) and isinstance(t["faces"], list)
    assert [i["id"] for i in client.get("/api/thumbnails", params={"project_id": pid}).json()["items"]] == [t["id"]]
    # tải ảnh nền lên kèm dự án: cũng có gợi ý chữ từ dự án
    t2 = create(client, name=None, project_id=pid)
    assert t2["project_id"] == pid and t2["hints"]["singer"] == "Thúy Lan"


def test_audit_action_names():
    from bokin.auth import action_name
    cases = {
        ("POST", "/api/thumbnails"): "Tạo ảnh bìa",
        ("POST", "/api/thumbnails/from-scene"): "Tạo ảnh bìa từ ảnh cảnh",
        ("PUT", "/api/thumbnails/thb_1a2b3c4d5e"): "Lưu ảnh bìa",
        ("DELETE", "/api/thumbnails/thb_1a2b3c4d5e"): "Xóa ảnh bìa",
        ("POST", "/api/thumbnails/thb_1a2b3c4d5e/background"): "Đổi nền ảnh bìa",
        ("POST", "/api/thumbnails/thb_1a2b3c4d5e/export"): "Xuất ảnh bìa",
        ("POST", "/api/thumbnails/thb_1a2b3c4d5e/duplicate"): "Nhân bản ảnh bìa",
        ("POST", "/api/thumbnails/thb_1a2b3c4d5e/youtube"): "Đặt ảnh bìa YouTube",
        ("PUT", "/api/thumbnails/catalog"): "Sửa danh mục ảnh bìa",
        ("POST", "/api/thumbnails/brand/logo"): "Sửa logo ảnh bìa",
        ("DELETE", "/api/thumbnails/brand/logo"): "Xóa logo ảnh bìa",
        # tên cũ của dự án không đổi
        ("POST", "/api/projects/pj_1/youtube"): "Đăng YouTube",
        ("POST", "/api/projects/pj_1/export"): "Xuất",
        ("DELETE", "/api/projects/pj_1/scenes/sc_1"): "Xóa sửa cảnh",
    }
    for (method, path), name in cases.items():
        assert action_name(method, path) == name, (method, path)


def test_roles_and_audit(client):
    from bokin import auth
    from bokin.config import get_settings
    from bokin.db import get_db
    from bokin.main import app
    sfx = uuid.uuid4().hex[:6]
    users = {r: auth.create_user(f"thb_{r}_{sfx}", "matkhau123", r) for r in ("admin", "editor", "reviewer")}
    s = get_settings()
    s.data["auth"]["enabled"] = True
    try:
        c = {}
        for r, u in users.items():
            c[r] = TestClient(app)
            assert c[r].post("/api/auth/login", json={"username": u["username"], "password": "matkhau123"}).status_code == 200
        ed, rv, ad = c["editor"], c["reviewer"], c["admin"]
        assert TestClient(app).get("/api/thumbnails").status_code == 401
        pid = ed.post("/api/projects", json={"name": "Chờ Đông"}).json()["project"]["id"]
        t = create(ed, name="Chờ Đông", project_id=pid)
        assert t["created_by"] == users["editor"]["username"]
        r = export(ed, t["id"])
        assert r.status_code == 200 and r.json()["version"]["created_by"] == users["editor"]["username"]
        # người duyệt: xem / tải về được, không sửa được
        assert rv.get(f"/api/thumbnails/{t['id']}").status_code == 200
        assert rv.get(r.json()["version"]["download_url"]).status_code == 200
        assert rv.put(f"/api/thumbnails/{t['id']}", json={"name": "x"}).status_code == 403
        assert rv.post("/api/thumbnails", files={"file": ("nen.jpg", img_bytes(), "image/jpeg")}).status_code == 403
        # danh mục chữ + logo: chỉ quản trị sửa; ai cũng đọc được
        cat = ed.get("/api/thumbnails/catalog").json()
        r = ed.put("/api/thumbnails/catalog", json=cat)
        assert r.status_code == 403 and r.json()["detail"] == "Chỉ quản trị được sửa"
        logo = {"file": ("logo.png", img_bytes(800, 200, fmt="PNG", mode="RGBA"), "image/png")}
        assert ed.post("/api/thumbnails/brand/logo", files=logo).status_code == 403
        assert ed.delete("/api/thumbnails/brand/logo").status_code == 403
        assert ad.put("/api/thumbnails/catalog", json=cat).status_code == 200
        assert ad.post("/api/thumbnails/brand/logo", files=logo).status_code == 200
        assert ad.delete("/api/thumbnails/brand/logo").json() == {"logo_url": None}
        # nhật ký: tên thao tác tiếng Việt; thao tác trên ảnh bìa gắn dự án hiện ở nhật ký dự án
        acts = {(a["username"], a["action"]) for a in ad.get(f"/api/projects/{pid}/audit").json()}
        assert (users["editor"]["username"], "Xuất ảnh bìa") in acts
        rows = get_db().all("audit", "path LIKE '/api/thumbnails%' AND username LIKE ?", (f"thb_%_{sfx}",))
        got = {(a["username"].split("_")[1], a["action"]) for a in rows}
        assert {("editor", "Tạo ảnh bìa"), ("editor", "Xuất ảnh bìa"), ("admin", "Sửa danh mục ảnh bìa"),
                ("admin", "Sửa logo ảnh bìa"), ("admin", "Xóa logo ảnh bìa")} <= got
        assert not any(u == "reviewer" or a.startswith(("PUT", "POST", "DELETE")) for u, a in got)
    finally:
        s.data["auth"]["enabled"] = False
        for u in users.values():  # xóa hẳn: test khác cần "chưa có tài khoản nào"
            get_db().delete("users", u["id"])
        (data_dir(client) / "thumbnail_catalog.json").unlink(missing_ok=True)

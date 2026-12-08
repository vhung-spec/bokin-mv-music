"""Ảnh bìa YouTube: ảnh nền, gợi ý chữ, thiết kế + kiểm tra phiên bản khi lưu, các bản xuất JPG, nhân bản / xóa,
danh mục chữ, logo kênh, đặt ảnh bìa cho video YouTube có sẵn. (Phân quyền + nhật ký: test_auth.py.)"""
import io
import json
import unicodedata
from pathlib import Path

import httpx
import numpy as np
import pytest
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
    assert tid.startswith("thb_") and t["name"] == NAME and "project_id" not in t and "scene_id" not in t
    bg = t["background"]
    assert bg["url"].startswith(f"/media/thumbnails/{tid}/background.jpg?v=") and (bg["width"], bg["height"]) == (1920, 1080)
    assert isinstance(t["faces"], list) and all(set(f) == {"x", "y", "w", "h", "score"} for f in t["faces"])
    assert t["design"] is None and t["hints"] == {"title": NAME} and t["rev"] == 0 and t["versions"] == []
    assert t["youtube"] == [] and t["ai"] == {}
    assert t["created_at"] and t["updated_at"] and "created_by" in t
    r = client.get(bg["url"])
    assert r.status_code == 200 and r.headers["content-type"] == "image/jpeg"
    assert client.get(f"/api/thumbnails/{tid}").json() == t
    items = client.get("/api/thumbnails").json()["items"]
    assert items[0]["id"] == tid  # mới nhất trước
    it = items[0]
    assert it == {"id": tid, "name": NAME, "background_url": bg["url"], "latest_url": None,
                  "versions": 0, "updated_at": t["updated_at"], "created_by": t["created_by"],
                  "title": NAME, "singer": "", "updated_by": None}


def test_hints(client):
    nfd = unicodedata.normalize("NFD", "Thúy  Lan ")
    t = create(client, name=None, filename="image.png", singer=nfd, composer="  ")
    assert t["name"] == "Ảnh bìa mới" and t["hints"] == {"singer": "Thúy Lan"}  # tên lấy từ tệp không thành gợi ý
    t = create(client, singer="Thúy Lan", composer="Ngô Thụy Miên")
    assert t["hints"] == {"title": NAME, "singer": "Thúy Lan", "composer": "Ngô Thụy Miên"}
    tid = t["id"]
    # sửa gợi ý: gộp theo khóa, "" / null = xóa, cắt 120 ký tự, không cần base_rev và không tăng rev
    r = client.put(f"/api/thumbnails/{tid}", json={"hints": {"singer": "  Linh   Anh ", "composer": ""}})
    assert r.status_code == 200 and r.json()["hints"] == {"title": NAME, "singer": "Linh Anh"} and r.json()["rev"] == 0
    r = client.put(f"/api/thumbnails/{tid}", json={"hints": {"title": None, "composer": "x" * 300}})
    assert r.json()["hints"] == {"singer": "Linh Anh", "composer": "x" * 120} and r.json()["rev"] == 0
    # thiết kế lưu với base_rev cũ vẫn được (đổi gợi ý không làm "người khác sửa")
    r = client.put(f"/api/thumbnails/{tid}", json={"design": {"template": "mv"}, "base_rev": 0})
    assert r.status_code == 200 and r.json()["rev"] == 1 and r.json()["hints"]["singer"] == "Linh Anh"
    assert client.put(f"/api/thumbnails/{tid}", json={"hints": {"singer": "A"}, "base_rev": 0}).status_code == 409
    # nhân bản giữ gợi ý
    assert client.post(f"/api/thumbnails/{tid}/duplicate").json()["hints"] == r.json()["hints"]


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
    r = client.post("/api/thumbnails", files={"file": ("rong.jpg", b"", "image/jpeg")})
    assert r.status_code == 400 and r.json()["detail"] == "Tệp rỗng"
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
    from anhbia.thumbnails import parse_video_id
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


def test_media_only_serves_images(client):
    t = create(client)
    assert client.get(t["background"]["url"]).status_code == 200
    for p in ("/media/anhbia.db", "/media/secret.key", "/media/thumbnails/../anhbia.db", "/media/%2e%2e/config.toml",
              f"/media/thumbnails/{t['id']}/khong-co.jpg", "/media/"):
        assert client.get(p).status_code == 404, p


def test_health_and_spa(client):
    assert client.get("/api/health").json() == {"ok": True, "app": "anh-bia"}
    assert client.get("/api/khong-co").status_code == 404
    r = client.get("/anh-bia/abc")  # đường dẫn của giao diện: trả index.html (hoặc 503 khi chưa build)
    assert r.status_code in (200, 503)
    if r.status_code == 200:
        assert r.headers["content-type"].startswith("text/html")

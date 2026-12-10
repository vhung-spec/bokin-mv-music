"""Quy trình sửa ảnh bìa (đợt 1–2): xuất một lần bấm không tạo phiên bản trùng, người sửa cuối + dữ liệu tìm kiếm ở
danh sách, "Mẫu của kênh", lưu phần mình sửa thành bản riêng khi xung đột, xem trước trước khi đặt ảnh bìa YouTube,
Claude đề xuất chạy nền (chờ / đang xử lý / xong / lỗi)."""
import io
import json
import time

import httpx
from fastapi.testclient import TestClient
from PIL import Image
from test_auth import PW, setup_team
from test_thumbnails import create, data_dir, img_bytes

DESIGN = {
    "v": 1, "template": "mv-credit", "side": "left", "sideMode": "auto", "theme": "vang",
    "fields": {"kicker": "MV OFFICIAL", "title": [[{"text": "Mưa", "style": "script"}], [{"text": "Chiều", "style": "serif"}]],
               "singer": "Thúy Lan", "creditLabel": "Nhạc:", "composer": "Anh Bằng", "albumLabel": "Album",
               "subtitle": "PHỐI MỚI", "tracks": ["Bài một", "Bài hai"], "columns": 2},
    "style": {"serif": "prata", "script": "allura", "caps": "lora", "textScale": 1.12, "lineGap": 1.4, "glow": 0.8,
              "shade": 0.3, "sparkle": False, "swash": True, "rules": False, "logo": "left"},
    "offset": {"x": 40, "y": -20}, "bg": {"zoom": 1.4, "x": 0.2, "y": 0},
    "person": {"keep": True, "dim": 0.3, "rim": 0.5, "behind": True, "swap": True, "scene": "upload", "x": 30, "y": 0,
               "scale": 1.2, "flip": True},
}


def jpg(w=1920, h=1080, color=(10, 20, 30)) -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (w, h), color).save(buf, "JPEG", quality=90)
    return buf.getvalue()


def post_export(c, tid, key=None, base_rev=None, design=None, content=None):
    data = {"design": json.dumps(design or DESIGN, ensure_ascii=False)}
    if key:
        data["export_key"] = key
    if base_rev is not None:
        data["base_rev"] = str(base_rev)
    return c.post(f"/api/thumbnails/{tid}/export", files={"file": ("bia.jpg", content or jpg(), "image/jpeg")}, data=data)


# ------------------------------------------------------------------ xuất: một lần bấm = một phiên bản

def test_export_key_no_duplicate(client):
    t = create(client)
    tid = t["id"]
    r1 = post_export(client, tid, key="k-abcdef-0001", base_rev=0)
    assert r1.status_code == 200, r1.text
    v1, rev1 = r1.json()["version"], r1.json()["thumbnail"]["rev"]
    # bấm đúp / mạng lỗi rồi gửi lại: cùng mã -> cùng phiên bản, kể cả base_rev đã cũ (lần đầu đã tăng rev)
    r2 = post_export(client, tid, key="k-abcdef-0001", base_rev=0)
    assert r2.status_code == 200 and r2.json()["version"]["n"] == v1["n"]
    rec = client.get(f"/api/thumbnails/{tid}").json()
    assert len(rec["versions"]) == 1 and rec["rev"] == rev1
    assert "key" not in rec["versions"][0]  # mã nội bộ, không trả ra ngoài
    # mã khác + base_rev cũ: vẫn chặn ghi đè như trước
    r3 = post_export(client, tid, key="k-abcdef-0002", base_rev=0)
    assert r3.status_code == 409 and r3.json()["code"] == "conflict"
    r4 = post_export(client, tid, key="k-abcdef-0002", base_rev=rev1)
    assert r4.status_code == 200 and r4.json()["version"]["n"] == v1["n"] + 1
    # thiết kế lưu kèm phiên bản = thiết kế gửi kèm ảnh
    t = client.get(f"/api/thumbnails/{tid}").json()
    assert t["design"]["fields"]["singer"] == "Thúy Lan"
    vd = client.get(f"/api/thumbnails/{tid}/versions/{v1['n']}").json()
    assert vd["design"]["fields"]["singer"] == "Thúy Lan" and vd["n"] == v1["n"] and "key" not in vd
    assert client.get(f"/api/thumbnails/{tid}/versions/99").status_code == 404
    assert post_export(client, tid, key="bad key!").status_code == 400


# ------------------------------------------------------------------ danh sách: người sửa cuối, tên bài / ca sĩ

def test_updated_by_and_list_fields(auth_app):
    c = setup_team(auth_app)
    ad, ed = c["admin"], c["editor"]
    t = create(ed, name="Mưa Chiều", singer="Thúy Lan")
    item = next(x for x in ad.get("/api/thumbnails").json()["items"] if x["id"] == t["id"])
    assert item["updated_by"] == "lambia" and item["title"] == "Mưa Chiều" and item["singer"] == "Thúy Lan"
    assert ad.put(f"/api/thumbnails/{t['id']}", json={"design": DESIGN, "base_rev": 0}).status_code == 200
    items = ad.get("/api/thumbnails").json()["items"]
    assert items[0]["id"] == t["id"] and items[0]["updated_by"] == "quantri" and items[0]["title"] == "Mưa Chiều"
    assert ad.get(f"/api/thumbnails/{t['id']}").json()["updated_by"] == "quantri"
    # dữ liệu cũ (trước khi có cột updated_by): để trống, KHÔNG lấy người tạo
    from anhbia.db import get_db
    get_db().execute("UPDATE thumbnails SET updated_by=NULL WHERE id=?", (t["id"],))
    item = next(x for x in ad.get("/api/thumbnails").json()["items"] if x["id"] == t["id"])
    assert item["updated_by"] is None and item["created_by"] == "lambia"
    # mới sửa trước
    t2 = create(ed, name="Chờ Đông")
    assert [x["id"] for x in ad.get("/api/thumbnails").json()["items"]][:2] == [t2["id"], t["id"]]


# ------------------------------------------------------------------ mẫu của kênh

def test_channel_templates(auth_app):
    c = setup_team(auth_app)
    ad, ed, rv = c["admin"], c["editor"], c["reviewer"]
    assert ed.get("/api/thumbnails/templates").json() == {"templates": [], "default": None}
    # chỉ quản trị thêm / sửa / xóa mẫu
    for cli in (ed, rv):
        r = cli.post("/api/thumbnails/templates", json={"name": "Vàng", "design": DESIGN})
        assert r.status_code == 403
    r = ad.post("/api/thumbnails/templates", json={"name": "  Bìa vàng  ", "design": DESIGN, "default": True})
    assert r.status_code == 200, r.text
    lst = r.json()
    tpl = lst["templates"][0]
    assert lst["default"] == tpl["id"] and tpl["name"] == "Bìa vàng" and tpl["created_by"] == "quantri"
    pre = tpl["preset"]
    # chỉ giữ phong cách: không có tên bài, danh sách bài, ca sĩ, nhạc sĩ, ảnh nguồn / mặt nạ, vị trí riêng
    dump = json.dumps(pre, ensure_ascii=False)
    for bad in ("Mưa", "Thúy Lan", "Anh Bằng", "Bài một", "upload", "scene", "swap", "offset", "zoom", "flip", "\"title\"", "singer", "composer", "tracks"):
        assert bad not in dump, bad
    assert pre["template"] == "mv-credit" and pre["side"] == "auto" and pre["theme"] == "vang"
    assert pre["style"]["serif"] == "prata" and pre["style"]["lineGap"] == 1.4 and pre["style"]["logo"] == "left"
    assert pre["fields"] == {"kicker": "MV OFFICIAL", "creditLabel": "Nhạc:", "albumLabel": "Album", "subtitle": "PHỐI MỚI",
                             "columns": 2}
    assert pre["person"] == {"keep": True, "behind": True, "dim": 0.3, "rim": 0.5}
    for cli in (ed, rv):
        assert cli.patch(f"/api/thumbnails/templates/{tpl['id']}", json={"name": "x"}).status_code == 403
        assert cli.delete(f"/api/thumbnails/templates/{tpl['id']}").status_code == 403
    # tạo ảnh bìa: không chọn mẫu = mẫu mặc định; "builtin" = mẫu chuẩn; chọn mẫu cụ thể
    a = create(ed, name="Mưa Chiều")
    assert a["preset"]["template_id"] == tpl["id"] and a["preset"]["style"]["serif"] == "prata" and a["design"] is None
    assert create(ed, name="Chờ Đông", template_id="builtin")["preset"] is None
    r2 = ad.post("/api/thumbnails/templates", json={"name": "Tím", "design": {**DESIGN, "theme": "tim", "template": "album"}})
    tpl2 = r2.json()["templates"][1]
    assert r2.json()["default"] == tpl["id"]
    b = create(ed, name="Tình Ca", template_id=tpl2["id"])
    assert b["preset"]["template"] == "album" and b["preset"]["theme"] == "tim"
    r = ed.post("/api/thumbnails", files={"file": ("nen.jpg", img_bytes(), "image/jpeg")}, data={"template_id": "tpl_khongco"})
    assert r.status_code == 400 and "mẫu" in r.json()["detail"]
    # đổi mẫu mặc định / sửa mẫu: chỉ ảnh hưởng lần tạo sau
    ad.patch(f"/api/thumbnails/templates/{tpl2['id']}", json={"default": True})
    ad.patch(f"/api/thumbnails/templates/{tpl['id']}", json={"design": {**DESIGN, "style": {"serif": "lora"}}})
    assert ed.get(f"/api/thumbnails/{a['id']}").json()["preset"]["style"]["serif"] == "prata"
    assert create(ed, name="X")["preset"]["template_id"] == tpl2["id"]
    # xóa mẫu mặc định -> về mẫu chuẩn
    lst = ad.delete(f"/api/thumbnails/templates/{tpl2['id']}").json()
    assert lst["default"] is None and [x["id"] for x in lst["templates"]] == [tpl["id"]]
    assert create(ed, name="Y")["preset"] is None


def test_mau_kenh_trang_tri_va_dong_rieng(auth_app):
    """Mẫu giữ tông Vàng kim / Hồng xuân, họa tiết, chỗ dòng nhỏ; KHÔNG giữ chỗ kéo riêng từng dòng (riêng từng ảnh bìa)."""
    c = setup_team(auth_app)
    ad = c["admin"]
    d = {**DESIGN, "theme": "kim", "moves": {"title-0": {"x": 30, "y": -12}},
         "style": {**DESIGN["style"], "ornament": "star", "kickerBelow": True}}
    pre = ad.post("/api/thumbnails/templates", json={"name": "Xuân", "design": d}).json()["templates"][0]["preset"]
    assert pre["theme"] == "kim" and pre["style"]["ornament"] == "star" and pre["style"]["kickerBelow"] is True
    assert "moves" not in json.dumps(pre)
    bad = {**DESIGN, "theme": "hong", "style": {**DESIGN["style"], "ornament": "<b>", "kickerBelow": "co"}}
    pre2 = ad.post("/api/thumbnails/templates", json={"name": "Tết", "design": bad}).json()["templates"][1]["preset"]
    assert pre2["theme"] == "hong" and "ornament" not in pre2["style"] and "kickerBelow" not in pre2["style"]
    # tông mới, bóng đổ / viền, dòng nhấn màu, khẩu hiệu: giữ trong mẫu; giá trị lạ bị bỏ
    d3 = {**DESIGN, "theme": "do", "fields": {**DESIGN["fields"], "tagline": "BOLERO XƯA"},
          "style": {**DESIGN["style"], "outline": 0.4, "dropShadow": 3, "accentLine": 1, "accentTheme": "bac"}}
    pre3 = ad.post("/api/thumbnails/templates", json={"name": "Đỏ", "design": d3}).json()["templates"][2]["preset"]
    assert pre3["theme"] == "do" and pre3["fields"]["tagline"] == "BOLERO XƯA"
    assert pre3["style"]["outline"] == 0.4 and pre3["style"]["dropShadow"] == 1
    assert pre3["style"]["accentLine"] == 1 and pre3["style"]["accentTheme"] == "bac"
    d4 = {**DESIGN, "style": {**DESIGN["style"], "accentLine": True, "accentTheme": "xyz"}}
    pre4 = ad.post("/api/thumbnails/templates", json={"name": "Lạ", "design": d4}).json()["templates"][3]["preset"]
    assert "accentLine" not in pre4["style"] and "accentTheme" not in pre4["style"]
    # thiết kế có kéo riêng từng dòng lưu nguyên vẹn
    t = create(ad, name="Một Cõi Đi Về")
    assert ad.put(f"/api/thumbnails/{t['id']}", json={"design": d, "base_rev": 0}).status_code == 200
    assert ad.get(f"/api/thumbnails/{t['id']}").json()["design"]["moves"] == {"title-0": {"x": 30, "y": -12}}


# ------------------------------------------------------------------ xung đột: lưu phần mình sửa thành bản riêng

def tag(url):
    return url.split("?v=")[1] if url and "?v=" in url else None


def test_fork_keeps_my_edits(auth_app):
    c = setup_team(auth_app)
    ad, ed = c["admin"], c["editor"]
    t = create(ed, name="Mưa Chieu", singer="Thuy Lan")
    tid = t["id"]
    seen_bg = tag(t["background"]["url"])
    # A (quản trị) lưu trước; B (người làm ảnh bìa) vẫn đang ở rev 0 -> 409, bản nháp của B giữ ở trình duyệt
    assert ad.put(f"/api/thumbnails/{tid}", json={"design": {**DESIGN, "fields": {**DESIGN["fields"], "singer": "A sửa"}},
                                                 "base_rev": 0}).status_code == 200
    mine = {**DESIGN, "fields": {**DESIGN["fields"], "singer": "Thúy Lan (B)"}}
    r = ed.put(f"/api/thumbnails/{tid}", json={"design": mine, "base_rev": 0})
    assert r.status_code == 409
    # B lưu thành bản riêng: đúng JSON của B, chép đúng ảnh nền B đang xem
    r = ed.post(f"/api/thumbnails/{tid}/fork", data={"design": json.dumps(mine, ensure_ascii=False), "bg_tag": seen_bg,
                                                      "hints": json.dumps({"title": "Mưa Chiều"})})
    assert r.status_code == 200, r.text
    f = r.json()
    assert f["id"] != tid and f["design"] == mine and f["created_by"] == "lambia" and f["updated_by"] == "lambia"
    assert f["name"] == "Mưa Chieu (bản của lambia)" and f["hints"]["title"] == "Mưa Chiều"
    dd = data_dir(ed)
    assert (dd / f"thumbnails/{f['id']}/background.jpg").read_bytes() == (dd / f"thumbnails/{tid}/background.jpg").read_bytes()
    orig = ed.get(f"/api/thumbnails/{tid}").json()
    assert orig["design"]["fields"]["singer"] == "A sửa" and orig["updated_by"] == "quantri"
    # A thay ảnh nền: ảnh B đang xem không còn trên máy chủ -> 412, phải gửi kèm ảnh từ trình duyệt (không lấy ảnh mới)
    time.sleep(0.01)
    rb = ad.post(f"/api/thumbnails/{tid}/background", files={"file": ("n.jpg", jpg(color=(200, 0, 0)), "image/jpeg")},
                 data={"base_rev": str(orig["rev"])})
    assert rb.status_code == 200
    r = ed.post(f"/api/thumbnails/{tid}/fork", data={"design": json.dumps(mine), "bg_tag": seen_bg, "mask_tag": "123"})
    assert r.status_code == 412 and set(r.json()["need"]) == {"background", "mask"}
    old_bg = jpg(color=(0, 0, 200))
    alpha = Image.new("L", (640, 360), 0)
    alpha.paste(255, (100, 50, 300, 360))
    m = Image.merge("RGBA", (Image.new("L", alpha.size, 0),) * 3 + (alpha,))
    mb = io.BytesIO()
    m.save(mb, "PNG")
    r = ed.post(f"/api/thumbnails/{tid}/fork", data={"design": json.dumps(mine), "name": "Bản riêng của B"},
                files={"background": ("bg.jpg", old_bg, "image/jpeg"), "mask": ("mask.png", mb.getvalue(), "image/png")})
    assert r.status_code == 200, r.text
    f2 = r.json()
    assert f2["name"] == "Bản riêng của B" and f2["cutout"]["status"] == "done" and f2["cutout"]["url"]
    assert 0.25 < f2["cutout"]["bbox"]["w"] < 0.4
    px = Image.open(dd / f"thumbnails/{f2['id']}/background.jpg").convert("RGB").getpixel((10, 10))
    assert px[2] > 150 and px[0] < 60  # ảnh B gửi (xanh), không phải ảnh A vừa thay (đỏ)
    # người duyệt không lưu được bản riêng
    assert c["reviewer"].post(f"/api/thumbnails/{tid}/fork", data={"design": json.dumps(mine)}).status_code == 403
    assert ed.post(f"/api/thumbnails/{tid}/fork", data={"design": "{không phải json"}).status_code == 400


# ------------------------------------------------------------------ YouTube: xem trước kênh, video, phiên bản

def test_youtube_preview(client, mock_url, monkeypatch):
    for k in ("YOUTUBE_CLIENT_ID", "YOUTUBE_CLIENT_SECRET", "YOUTUBE_REFRESH_TOKEN"):
        monkeypatch.setenv(k, "test-" + k.lower())
    tid = create(client)["id"]
    r = client.post(f"/api/thumbnails/{tid}/youtube/preview", json={"video": "dQw4w9WgXcQ"})
    assert r.status_code == 400 and r.json()["detail"] == "Chưa xuất ảnh bìa nào"
    post_export(client, tid)
    post_export(client, tid, base_rev=None, content=jpg(1280, 720))
    t0 = max([x["t"] for x in httpx.get(f"{mock_url}/_mock/requests").json()] or [0])
    r = client.post(f"/api/thumbnails/{tid}/youtube/preview", json={"video": "https://youtu.be/dQw4w9WgXcQ", "version": 1})
    assert r.status_code == 200, r.text
    p = r.json()
    assert p["video_id"] == "dQw4w9WgXcQ" and p["same_channel"] is True and p["version"]["n"] == 1
    assert p["channel"]["title"] == "Nhạc Trịnh Tân Thời (giả lập)" and p["video"]["title"] == "Video giả lập dQw4w9WgXcQ"
    # xem trước không đặt ảnh bìa
    assert not [x for x in httpx.get(f"{mock_url}/_mock/requests").json() if x["t"] > t0 and x["kind"] == "yt_thumbnail"]
    p = client.post(f"/api/thumbnails/{tid}/youtube/preview", json={"video": "OTHERCHAN01"}).json()
    assert p["same_channel"] is False and p["video"]["channel_title"] == "Kênh khác" and p["version"]["n"] == 2
    assert client.post(f"/api/thumbnails/{tid}/youtube/preview", json={"video": "PRIVATE0001"}).json()["video"] is None
    # token chỉ có quyền youtube.upload: tên video / kênh của video qua oEmbed, kênh của mình không xác nhận được
    httpx.post(f"{mock_url}/_mock/state", json={"yt_scope": "upload"})
    try:
        p = client.post(f"/api/thumbnails/{tid}/youtube/preview", json={"video": "dQw4w9WgXcQ"}).json()
        assert p["video"]["source"] == "oembed" and p["video"]["title"] == "Video giả lập dQw4w9WgXcQ"
        assert p["channel"] is None and p["same_channel"] is None
    finally:
        httpx.post(f"{mock_url}/_mock/state", json={"yt_scope": ""})
    assert client.post(f"/api/thumbnails/{tid}/youtube/preview", json={"video": "x"}).status_code == 400


def test_youtube_preview_reviewer_blocked(auth_app):
    c = setup_team(auth_app)
    t = create(c["editor"])
    assert c["reviewer"].post(f"/api/thumbnails/{t['id']}/youtube/preview", json={"video": "dQw4w9WgXcQ"}).status_code == 403
    assert c["reviewer"].post(f"/api/thumbnails/{t['id']}/youtube", json={"video": "dQw4w9WgXcQ"}).status_code == 403


# ------------------------------------------------------------------ Claude đề xuất chạy nền

def test_suggest_job(client, key, mock):
    t = create(client, name="Mưa Chiều")
    tid = t["id"]
    mock(anthropic_delay=0.6)
    r = client.post(f"/api/thumbnails/{tid}/suggest-jobs", json={"note": "tông ấm"})
    assert r.status_code == 200, r.text
    j = r.json()
    assert j["status"] in ("queued", "running") and j["basis"]["bg"] == tag(t["background"]["url"])
    assert j["basis"]["title"] == "Mưa Chiều"
    seen = {j["status"]}
    for _ in range(100):
        j = client.get(f"/api/thumbnails/{tid}/suggest-jobs/{j['id']}").json()
        seen.add(j["status"])
        if j["status"] in ("done", "error"):
            break
        time.sleep(0.1)
    assert j["status"] == "done", j
    assert "running" in seen and len(j["result"]["result"]["proposals"]) == 3
    assert j["result"]["basis"]["bg"] == j["basis"]["bg"]
    assert client.get(f"/api/thumbnails/{tid}").json()["ai"]["last"]["basis"]["title"] == "Mưa Chiều"
    # lỗi phía Claude -> status error kèm lý do tiếng Việt
    mock(anthropic_mode="refusal", anthropic_delay=0)
    j = client.post(f"/api/thumbnails/{tid}/suggest-jobs", json={}).json()
    for _ in range(100):
        j = client.get(f"/api/thumbnails/{tid}/suggest-jobs/{j['id']}").json()
        if j["status"] in ("done", "error"):
            break
        time.sleep(0.1)
    assert j["status"] == "error" and "từ chối" in j["error"]
    assert client.get(f"/api/thumbnails/{tid}/suggest-jobs/ai_khongco").status_code == 404


def test_suggest_job_not_configured(client, monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    tid = create(client)["id"]
    r = client.post(f"/api/thumbnails/{tid}/suggest-jobs", json={})
    assert r.status_code == 400


def test_old_thumbnail_still_opens(client):
    """Ảnh bìa tạo trước khi có cột mới (preset / updated_by) mở được bình thường."""
    from anhbia.db import get_db
    t = create(client)
    get_db().execute("UPDATE thumbnails SET preset=NULL, updated_by=NULL WHERE id=?", (t["id"],))
    r = client.get(f"/api/thumbnails/{t['id']}").json()
    assert r["preset"] is None and r["updated_by"] is None and r["name"] == t["name"]


def test_editor_cannot_skip_auth(auth_app):
    """Không đăng nhập: không gọi được các API mới."""
    with TestClient(auth_app) as anon:
        assert anon.post("/api/auth/setup", json={"username": "quantri", "password": PW}).status_code == 200
    with TestClient(auth_app) as anon:
        assert anon.get("/api/thumbnails/templates").status_code == 401
        assert anon.post("/api/thumbnails/thb_x/fork", data={"design": "{}"}).status_code == 401


def test_segment_threads_half():
    from anhbia import segment
    import os
    assert segment.threads({"threads": 0}) == 0
    assert segment.threads({"threads": 3}) == 3
    assert segment.threads({"threads": -1}) == max(1, (os.cpu_count() or 2) // 2)


def test_cua_so_app_vua_man_hinh(tmp_path):
    """Bản máy bàn: cửa sổ Edge không được tràn ra ngoài vùng làm việc (phần dưới app bị thanh tác vụ che)."""
    import sys
    from pathlib import Path
    sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "desktop"))
    import launcher as L
    assert L.window_flags(None) == ["--start-maximized"]
    assert L.window_flags((0, 0, 1536, 824)) == ["--start-maximized"]  # 1920×1080 phóng 125%
    assert L.window_flags((0, 0, 1366, 728)) == ["--start-maximized"]
    assert L.window_flags((0, 0, 1920, 1040)) == ["--window-size=1500,920", "--window-position=210,60"]
    (tmp_path / "Default").mkdir()
    wa = {"work_area_left": 0, "work_area_top": 0, "work_area_right": 1536, "work_area_bottom": 824}
    pref = {"browser": {"app_window_placement": {
        "tran": {"left": 10, "top": 10, "right": 1510, "bottom": 930, "maximized": False, **wa},
        "vua": {"left": 10, "top": 10, "right": 900, "bottom": 700, "maximized": False, **wa}}}, "khac": 1}
    f = tmp_path / "Default" / "Preferences"
    f.write_text(json.dumps(pref), encoding="utf-8")
    assert L.fix_saved_placement(tmp_path)
    got = json.loads(f.read_text(encoding="utf-8"))
    t, v = got["browser"]["app_window_placement"]["tran"], got["browser"]["app_window_placement"]["vua"]
    assert t["maximized"] and t["bottom"] <= 824 and t["top"] >= 0 and got["khac"] == 1
    assert v == pref["browser"]["app_window_placement"]["vua"]
    assert not L.fix_saved_placement(tmp_path)  # đã vừa thì không ghi lại
    assert not L.fix_saved_placement(tmp_path / "khong-co")

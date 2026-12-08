"""Các lỗi tìm được khi rà soát app (12/2026): mỗi test giữ cho một lỗi không quay lại."""
import base64
import io
import os

import numpy as np
import pytest
from fastapi.testclient import TestClient
from PIL import Image
from test_auth import PW, setup_team
from test_thumbnails import create, export, img_bytes

from anhbia import thumbnails as T
from anhbia.auth import COOKIE
from anhbia.config import ConfigError, Settings
from anhbia.errors import BadRequest


# ------------------------------------------------------------------ tài khoản / phiên

def test_patch_user_keeps_role(auth_app):
    """Đặt lại mật khẩu / khóa tài khoản không được hạ quyền quản trị xuống "editor"."""
    c = setup_team(auth_app)
    ad = c["admin"]
    r = ad.post("/api/users", json={"username": "quantri2", "password": PW, "role": "admin"})
    uid = r.json()["id"]
    assert ad.patch(f"/api/users/{uid}", json={"password": "matkhaumoi1"}).json()["role"] == "admin"
    assert ad.patch(f"/api/users/{uid}", json={"active": False}).json()["role"] == "admin"
    assert ad.patch(f"/api/users/{uid}", json={"display_name": "QT 2"}).json()["role"] == "admin"
    assert ad.patch(f"/api/users/{uid}", json={"role": "editor"}).json()["role"] == "editor"


def test_password_reset_revokes_sessions(auth_app):
    c = setup_team(auth_app)
    ed = c["editor"]
    assert ed.get("/api/thumbnails").status_code == 200
    users = {u["username"]: u for u in c["admin"].get("/api/users").json()}
    assert c["admin"].patch(f"/api/users/{users['lambia']['id']}", json={"password": "matkhaumoi1"}).status_code == 200
    assert ed.get("/api/thumbnails").status_code == 401  # phiên cũ hết hiệu lực
    assert ed.post("/api/auth/login", json={"username": "lambia", "password": "matkhaumoi1"}).status_code == 200
    assert ed.get("/api/thumbnails").status_code == 200


def test_self_password_change_keeps_session(auth_app):
    c = setup_team(auth_app)
    ad = c["admin"]
    me = ad.get("/api/auth/me").json()["user"]
    r = ad.patch(f"/api/users/{me['id']}", json={"password": "matkhaumoi1"})
    assert r.status_code == 200 and r.json()["role"] == "admin"
    assert ad.get("/api/users").status_code == 200  # nhận phiên mới, vẫn đăng nhập


def test_bad_cookie_is_401_not_500(auth_app):
    with TestClient(auth_app) as c:
        c.post("/api/auth/setup", json={"username": "quantri", "password": PW})
    bad = [base64.urlsafe_b64encode(raw).decode() for raw in
           ["x|1|é".encode(), b"\xff\xfe", b"a|b", b"us_1|99999999999|" + "ü".encode() * 64]] + ["%%%"]
    for tok in bad:
        with TestClient(auth_app, cookies={COOKIE: tok}) as c:
            assert c.get("/api/thumbnails").status_code == 401, tok


# ------------------------------------------------------------------ trang web lạ

def test_cross_site_writes_blocked(client):
    files = {"file": ("nen.jpg", img_bytes(), "image/jpeg")}
    r = client.post("/api/thumbnails", files=files, data={"name": "x"}, headers={"Origin": "https://evil.example"})
    assert r.status_code == 403
    r = client.post("/api/thumbnails", files=files, data={"name": "x"}, headers={"Origin": "http://testserver"})
    assert r.status_code == 200
    r = client.post("/api/thumbnails", files=files, data={"name": "x"}, headers={"Origin": "http://localhost:5173"})
    assert r.status_code == 200  # máy chủ dev Vite
    assert client.get("/api/thumbnails", headers={"Origin": "https://evil.example"}).status_code == 200  # đọc: CORS lo


def test_desktop_rejects_foreign_host(auth_app, monkeypatch):
    """Bản Windows (tắt đăng nhập, nghe 127.0.0.1): chỉ nhận Host 127.0.0.1 / localhost (chống DNS rebinding)."""
    from conftest import use_config

    from anhbia.main import create_app
    use_config('[server]\nhost = "127.0.0.1"\n[auth]\nenabled = false\n[segment]\nauto = false\n')
    with TestClient(create_app(), base_url="http://127.0.0.1:8010") as c:
        assert c.get("/api/thumbnails").status_code == 200
        assert c.get("/api/thumbnails", headers={"Host": "localhost:8010"}).status_code == 200
        assert c.get("/api/thumbnails", headers={"Host": "attacker.example"}).status_code == 403


# ------------------------------------------------------------------ xuất / đổi nền không ghi đè bản mới hơn

def test_export_checks_rev_and_keep_design(client):
    t = create(client)
    tid, rev = t["id"], t["rev"]
    d1 = {"template": "mv", "theme": "tim", "fields": {"title": "A"}}
    r = client.put(f"/api/thumbnails/{tid}", json={"design": d1, "base_rev": rev})
    rev = r.json()["rev"]
    stale = client.post(f"/api/thumbnails/{tid}/export", files={"file": ("b.jpg", img_bytes(), "image/jpeg")},
                        data={"design": '{"template": "mv", "theme": "xanh"}', "base_rev": str(rev - 1)})
    assert stale.status_code == 409
    assert client.get(f"/api/thumbnails/{tid}").json()["design"]["theme"] == "tim"
    # "Xuất 3 tông màu": thiết kế đang dùng giữ nguyên tông
    r = client.post(f"/api/thumbnails/{tid}/export", files={"file": ("b.jpg", img_bytes(), "image/jpeg")},
                    data={"design": '{"template": "mv", "theme": "vang"}', "base_rev": str(rev), "keep_design": "1"})
    assert r.status_code == 200, r.text
    t2 = client.get(f"/api/thumbnails/{tid}").json()
    assert t2["design"]["theme"] == "tim" and t2["rev"] == rev + 1
    # không gửi base_rev: như trước (tương thích)
    assert export(client, tid, design=d1).status_code == 200


def test_background_and_backdrop_check_rev(client):
    t = create(client)
    tid, rev = t["id"], t["rev"]
    f = {"file": ("n.jpg", img_bytes(), "image/jpeg")}
    assert client.post(f"/api/thumbnails/{tid}/background", files=f, data={"base_rev": str(rev + 5)}).status_code == 409
    r = client.post(f"/api/thumbnails/{tid}/background", files=f, data={"base_rev": str(rev)})
    assert r.status_code == 200
    rev = r.json()["rev"]
    assert client.post(f"/api/thumbnails/{tid}/backdrop", files=f, data={"base_rev": str(rev - 1)}).status_code == 409
    rev = client.post(f"/api/thumbnails/{tid}/backdrop", files=f, data={"base_rev": str(rev)}).json()["rev"]
    assert client.delete(f"/api/thumbnails/{tid}/backdrop?base_rev={rev - 1}").status_code == 409
    assert client.delete(f"/api/thumbnails/{tid}/backdrop?base_rev={rev}").json()["backdrop"] is None


def test_create_survives_bad_segment_model(client, monkeypatch):
    """Tách nền xếp việc lỗi (model ghi sai...) không được làm hỏng việc tạo ảnh bìa (trước: 400 + ảnh bìa mồ côi)."""
    from anhbia import segment

    def boom(tid):
        raise BadRequest("model sai")
    monkeypatch.setattr(segment, "new_thumbnail", boom)
    monkeypatch.setattr(segment, "background_changed", boom)
    n = len(client.get("/api/thumbnails").json()["items"])
    t = create(client)
    assert len(client.get("/api/thumbnails").json()["items"]) == n + 1
    r = client.post(f"/api/thumbnails/{t['id']}/background", files={"file": ("n.jpg", img_bytes(), "image/jpeg")})
    assert r.status_code == 200


# ------------------------------------------------------------------ ảnh nền khó

def _png(im):
    b = io.BytesIO()
    im.save(b, "PNG")
    return b.getvalue()


def test_huge_png_rejected_before_decoding(tmp_path):
    with pytest.raises(BadRequest, match="quá lớn"):
        T.normalize_background(_png(Image.new("RGBA", (9000, 9000))), tmp_path / "o.jpg")


def test_huge_jpeg_decoded_small(tmp_path):
    b = io.BytesIO()
    Image.new("RGB", (9000, 6000), (90, 120, 150)).save(b, "JPEG")
    assert T.normalize_background(b.getvalue(), tmp_path / "o.jpg") == (T.MAX_BG_WIDTH, 2560)


def test_extreme_aspect_is_400(tmp_path):
    with pytest.raises(BadRequest, match="dài|cao"):
        T.normalize_background(_png(Image.new("RGB", (700, 6000))), tmp_path / "o.jpg")


def test_16bit_png_not_white(tmp_path):
    a = np.tile(np.linspace(0, 65535, 1280, dtype=np.uint16), (720, 1))
    T.normalize_background(_png(Image.fromarray(a)), tmp_path / "o.jpg")
    out = np.asarray(Image.open(tmp_path / "o.jpg").convert("L"), dtype=np.float32)
    assert 100 < out.mean() < 155 and out[:, :50].mean() < 20


def test_face_cascade_loads_from_memory():
    """Đường dẫn cài app có dấu (C:\\Users\\Nguyễn\\...): nạp bộ tìm mặt từ bộ nhớ, không qua fopen của OpenCV."""
    T._CASCADES.clear()
    assert not T._cascade("haarcascade_frontalface_default.xml").empty()


# ------------------------------------------------------------------ cấu hình

def test_config_with_bom_and_bad_toml(tmp_path):
    p = tmp_path / "config.toml"
    p.write_bytes("\ufeff[server]\nport = 8123\n".encode())
    assert Settings(str(p)).get("server", "port") == 8123
    p.write_text("[server\nport = 1\n", encoding="utf-8")
    with pytest.raises(ConfigError, match="viết sai"):
        Settings(str(p))


# ------------------------------------------------------------------ font Claude chọn = font giao diện có

def test_ai_font_ids_match_frontend():
    """Claude chỉ được chọn font mà trình sửa có (frontend/src/thumbnail/engine/brand.ts)."""
    import re
    from pathlib import Path

    from anhbia import ai
    src = (Path(__file__).resolve().parents[2] / "frontend/src/thumbnail/engine/brand.ts").read_text(encoding="utf-8")

    def ids(name):
        block = src.split(f"export const {name}: FontDef[] = [", 1)[1].split("\n]", 1)[0]
        return set(re.findall(r"\{ id: '([^']+)'", block))
    assert set(ai.SERIF_FONTS) == ids("SERIF_FONTS")
    assert set(ai.SCRIPT_FONTS) == ids("SCRIPT_FONTS")

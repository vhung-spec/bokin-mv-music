"""Đăng nhập, phân quyền (Quản trị / Người làm ảnh bìa / Người duyệt), nhật ký thao tác; chế độ tắt đăng nhập."""
import base64

from fastapi.testclient import TestClient
from test_thumbnails import NAME, create, data_dir, export, img_bytes

from anhbia.auth import COOKIE, action_name

PW = "matkhau123"


def logo():
    return {"file": ("logo.png", img_bytes(800, 200, fmt="PNG", mode="RGBA"), "image/png")}


def setup_team(app):
    """Quản trị đầu tiên (màn hình tạo tài khoản) + một người làm ảnh bìa + một người duyệt, mỗi người một phiên."""
    ad = TestClient(app)
    r = ad.post("/api/auth/setup", json={"username": "quantri", "password": PW, "display_name": "Quản trị"})
    assert r.status_code == 200, r.text
    c = {"admin": ad}
    for role, name in (("editor", "lambia"), ("reviewer", "duyet")):
        assert ad.post("/api/users", json={"username": name, "password": PW, "role": role}).status_code == 200
        c[role] = TestClient(app)
        assert c[role].post("/api/auth/login", json={"username": name, "password": PW}).status_code == 200
    return c


def test_setup_login_logout(auth_app):
    with TestClient(auth_app) as c:
        assert c.get("/api/health").json() == {"ok": True, "app": "anh-bia"}  # không cần đăng nhập
        assert c.get("/api/auth/me").json() == {"auth": True, "user": None, "needs_setup": True}
        r = c.get("/api/thumbnails")
        assert r.status_code == 401 and r.json()["code"] == "auth_required"
        assert c.get("/media/brand/logo.png").status_code == 401
        assert c.post("/api/auth/setup", json={"username": "Ab", "password": PW}).status_code == 400  # tên quá ngắn
        r = c.post("/api/auth/setup", json={"username": "QuanTri", "password": PW})
        assert r.status_code == 200 and r.json()["user"]["role"] == "admin" and r.json()["user"]["role_name"] == "Quản trị"
        assert COOKIE in r.cookies
        me = c.get("/api/auth/me").json()
        assert me["user"]["username"] == "quantri" and me["needs_setup"] is False
        assert c.get("/api/thumbnails").status_code == 200
        # đã có tài khoản: không tạo quản trị thứ hai qua màn hình đầu
        assert c.post("/api/auth/setup", json={"username": "khac", "password": PW}).status_code == 403
        assert c.post("/api/auth/logout").json() == {"ok": True}
        assert c.get("/api/auth/me").json()["user"] is None and c.get("/api/thumbnails").status_code == 401
        r = c.post("/api/auth/login", json={"username": "quantri", "password": "sai-mat-khau"})
        assert r.status_code == 401 and r.json()["detail"] == "Sai tên đăng nhập hoặc mật khẩu"
        assert c.post("/api/auth/login", json={"username": "khong-co", "password": PW}).status_code == 401
        r = c.post("/api/auth/login", json={"username": " QUANTRI ", "password": PW})
        assert r.status_code == 200 and r.json()["user"]["last_login"]
        assert c.get("/api/thumbnails").status_code == 200
        # phiên giả / sửa chữ ký: không vào được
        uid = c.get("/api/auth/me").json()["user"]["id"]
        for bad in ("khong-hop-le", base64.urlsafe_b64encode(f"{uid}|9999999999|{'0' * 64}".encode()).decode()):
            c.cookies.clear()
            c.cookies.set(COOKIE, bad)
            assert c.get("/api/thumbnails").status_code == 401


def test_too_many_attempts(auth_app):
    c = TestClient(auth_app)
    c.post("/api/auth/setup", json={"username": "quantri", "password": PW})
    for _ in range(8):
        assert c.post("/api/auth/login", json={"username": "quantri", "password": "sai"}).status_code == 401
    r = c.post("/api/auth/login", json={"username": "quantri", "password": PW})
    assert r.status_code == 429 and "5 phút" in r.json()["detail"]


def test_roles(auth_app):
    c = setup_team(auth_app)
    ad, ed, rv = c["admin"], c["editor"], c["reviewer"]
    users = {u["username"]: u for u in ad.get("/api/users").json()}
    assert {u: x["role_name"] for u, x in users.items()} == {"quantri": "Quản trị", "lambia": "Người làm ảnh bìa",
                                                           "duyet": "Người duyệt"}
    # người làm ảnh bìa: tạo / sửa / xuất được; tên người tạo ghi vào bản ghi và bản xuất
    t = create(ed, singer="Thúy Lan")
    assert t["created_by"] == "lambia"
    assert ed.put(f"/api/thumbnails/{t['id']}", json={"design": {"template": "mv"}, "base_rev": 0}).status_code == 200
    v = export(ed, t["id"]).json()["version"]
    assert v["created_by"] == "lambia"
    # ... nhưng không vào được việc của quản trị
    for r in (ed.get("/api/users"), ed.post("/api/users", json={"username": "moi", "password": PW}),
              ed.patch(f"/api/users/{users['duyet']['id']}", json={"role": "admin"}), ed.get("/api/audit")):
        assert r.status_code == 403 and r.json()["detail"] == "Chỉ quản trị mới được làm việc này"
    cat = ed.get("/api/thumbnails/catalog").json()
    r = ed.put("/api/thumbnails/catalog", json=cat)
    assert r.status_code == 403 and r.json()["detail"] == "Chỉ quản trị được sửa"
    assert ed.post("/api/thumbnails/brand/logo", files=logo()).status_code == 403
    assert ed.delete("/api/thumbnails/brand/logo").status_code == 403
    # người duyệt: xem / tải về được, không sửa gì được
    assert rv.get("/api/thumbnails").json()["items"][0]["id"] == t["id"]
    assert rv.get(f"/api/thumbnails/{t['id']}").status_code == 200
    assert rv.get(v["download_url"]).status_code == 200 and rv.get(v["url"]).status_code == 200
    assert rv.get("/api/thumbnails/catalog").status_code == 200 and rv.get("/api/thumbnails/brand").status_code == 200
    for r in (rv.put(f"/api/thumbnails/{t['id']}", json={"name": "x"}),
              rv.post("/api/thumbnails", files={"file": ("nen.jpg", img_bytes(), "image/jpeg")}),
              rv.post(f"/api/thumbnails/{t['id']}/suggest", json={}), rv.delete(f"/api/thumbnails/{t['id']}"),
              rv.post(f"/api/thumbnails/{t['id']}/duplicate")):
        assert r.status_code == 403 and r.json()["detail"] == "Người duyệt chỉ được xem"
    # quản trị: sửa danh mục, logo, tài khoản
    assert ad.put("/api/thumbnails/catalog", json=cat).status_code == 200
    # khóa Claude API: chỉ quản trị nhập được
    assert ed.put("/api/thumbnails/ai-key", json={"key": "sk-ant-x"}).status_code == 403
    assert rv.put("/api/thumbnails/ai-key", json={"key": "sk-ant-x"}).status_code == 403
    assert ad.post("/api/thumbnails/brand/logo", files=logo()).status_code == 200
    assert ed.get(ad.get("/api/thumbnails/brand").json()["logo_url"]).status_code == 200
    assert ad.delete("/api/thumbnails/brand/logo").json() == {"logo_url": None}
    me = users["quantri"]["id"]
    r = ad.patch(f"/api/users/{me}", json={"role": "editor"})
    assert r.status_code == 400 and "chính mình" in r.json()["detail"]
    r = ad.patch(f"/api/users/{users['duyet']['id']}", json={"active": False})
    assert r.status_code == 200 and r.json()["active"] is False
    assert rv.get("/api/thumbnails").status_code == 401  # tài khoản bị khóa: phiên cũ hết hiệu lực
    r = ad.patch(f"/api/users/{users['lambia']['id']}", json={"role": "reviewer"})
    assert r.json()["role_name"] == "Người duyệt"
    assert ed.put(f"/api/thumbnails/{t['id']}", json={"name": "y"}).status_code == 403


def test_audit_log(auth_app):
    c = setup_team(auth_app)
    ad, ed, rv = c["admin"], c["editor"], c["reviewer"]
    t = create(ed)
    export(ed, t["id"])
    ed.put(f"/api/thumbnails/{t['id']}", json={"name": "Tên mới"})
    ed.post(f"/api/thumbnails/{t['id']}/duplicate")
    rv.put(f"/api/thumbnails/{t['id']}", json={"name": "x"})  # bị từ chối: không ghi nhật ký
    ad.put("/api/thumbnails/catalog", json=ad.get("/api/thumbnails/catalog").json())
    ad.post("/api/thumbnails/brand/logo", files=logo())
    ad.delete("/api/thumbnails/brand/logo")
    ed.delete(f"/api/thumbnails/{t['id']}")
    rows = ad.get("/api/audit").json()
    assert [r["at"] for r in rows] == sorted((r["at"] for r in rows), reverse=True)  # mới nhất trước
    assert rows[0]["action"] == "Xóa ảnh bìa" and rows[0]["thumbnail_id"] == t["id"] and rows[0]["username"] == "lambia"
    got = [(r["username"], r["action"]) for r in reversed(rows)]
    assert got == [("quantri", "Quản lý tài khoản"),  # tạo quản trị đầu tiên
                   ("quantri", "Quản lý tài khoản"), ("quantri", "Quản lý tài khoản"),  # tạo 2 tài khoản
                   ("lambia", "Tạo ảnh bìa"), ("lambia", "Xuất ảnh bìa"), ("lambia", "Lưu ảnh bìa"),
                   ("lambia", "Nhân bản ảnh bìa"), ("quantri", "Sửa danh mục ảnh bìa"), ("quantri", "Sửa logo ảnh bìa"),
                   ("quantri", "Xóa logo ảnh bìa"), ("lambia", "Xóa ảnh bìa")]
    exp = next(r for r in rows if r["action"] == "Xuất ảnh bìa")
    assert exp["method"] == "POST" and exp["path"] == f"/api/thumbnails/{t['id']}/export" and exp["status"] == 200
    assert exp["thumbnail_id"] == t["id"] and exp["detail"] == {} and exp["user_id"]
    assert rows[-1]["detail"] == {"setup": True}
    assert len(ad.get("/api/audit", params={"limit": 3}).json()) == 3


def test_action_names():
    cases = {
        ("POST", "/api/thumbnails"): "Tạo ảnh bìa",
        ("PUT", "/api/thumbnails/thb_1a2b3c4d5e"): "Lưu ảnh bìa",
        ("DELETE", "/api/thumbnails/thb_1a2b3c4d5e"): "Xóa ảnh bìa",
        ("POST", "/api/thumbnails/thb_1a2b3c4d5e/background"): "Đổi nền ảnh bìa",
        ("POST", "/api/thumbnails/thb_1a2b3c4d5e/export"): "Xuất ảnh bìa",
        ("POST", "/api/thumbnails/thb_1a2b3c4d5e/duplicate"): "Nhân bản ảnh bìa",
        ("POST", "/api/thumbnails/thb_1a2b3c4d5e/youtube"): "Đặt ảnh bìa YouTube",
        ("POST", "/api/thumbnails/thb_1a2b3c4d5e/suggest"): "Claude đề xuất ảnh bìa",
        ("PUT", "/api/thumbnails/catalog"): "Sửa danh mục ảnh bìa",
        ("POST", "/api/thumbnails/brand/logo"): "Sửa logo ảnh bìa",
        ("DELETE", "/api/thumbnails/brand/logo"): "Xóa logo ảnh bìa",
        ("POST", "/api/users"): "Quản lý tài khoản",
        ("PATCH", "/api/users/us_1"): "Quản lý tài khoản",
    }
    for (method, path), name in cases.items():
        assert action_name(method, path) == name, (method, path)


def test_auth_disabled(client):
    """[auth] enabled = false: không cần đăng nhập, mọi việc (kể cả của quản trị) đều mở; nhật ký không có tên người."""
    assert client.get("/api/auth/me").json() == {"auth": False, "user": None, "needs_setup": False}
    assert client.get("/api/settings").json()["auth"] is False
    t = create(client, name=NAME)
    assert t["created_by"] is None
    try:
        assert client.put("/api/thumbnails/catalog", json=client.get("/api/thumbnails/catalog").json()).status_code == 200
        assert client.get("/api/users").status_code == 200
        rows = client.get("/api/audit").json()
        assert rows[0]["action"] == "Sửa danh mục ảnh bìa" and rows[0]["username"] is None
        assert any(r["action"] == "Tạo ảnh bìa" and r["thumbnail_id"] is None for r in rows)
    finally:
        (data_dir(client) / "thumbnail_catalog.json").unlink(missing_ok=True)

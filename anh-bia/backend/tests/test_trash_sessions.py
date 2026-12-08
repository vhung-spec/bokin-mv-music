"""Thùng rác ảnh bìa (khôi phục, tự xóa hẳn sau N ngày) và phiên đăng nhập lưu ở máy chủ (đăng xuất thu hồi thật)."""
from datetime import datetime, timedelta, timezone

from fastapi.testclient import TestClient
from test_auth import PW, setup_team
from test_thumbnails import create, data_dir, export

from anhbia import thumbnails as T
from anhbia.auth import COOKIE
from anhbia.db import get_db


def _ids(client, path="/api/thumbnails"):
    return {t["id"] for t in client.get(path).json()["items"]}


# ------------------------------------------------------------------ thùng rác

def test_delete_goes_to_trash_and_restores(client):
    t = create(client)
    tid = t["id"]
    assert export(client, tid).status_code == 200
    folder = data_dir(client) / "thumbnails" / tid
    assert client.delete(f"/api/thumbnails/{tid}").status_code == 200
    lst = client.get("/api/thumbnails").json()
    assert tid not in {x["id"] for x in lst["items"]} and lst["trash"] >= 1 and lst["trash_days"] == 30
    assert client.get(f"/api/thumbnails/{tid}").status_code == 404
    tr = client.get("/api/thumbnails/trash").json()
    item = next(x for x in tr["items"] if x["id"] == tid)
    assert item["versions"] == 1 and item["latest_url"] and tr["days"] == 30
    assert datetime.fromisoformat(item["purge_at"]) - datetime.fromisoformat(item["deleted_at"]) == timedelta(days=30)
    assert folder.is_dir()  # còn tệp: lấy lại được
    r = client.post(f"/api/thumbnails/{tid}/restore")
    assert r.status_code == 200 and len(r.json()["versions"]) == 1
    assert tid in _ids(client) and tid not in _ids(client, "/api/thumbnails/trash")
    assert client.post(f"/api/thumbnails/{tid}/restore").status_code == 404  # không còn trong thùng rác


def test_purge_one_and_expired(client):
    a, b, c = create(client)["id"], create(client)["id"], create(client)["id"]
    for tid in (a, b, c):
        client.delete(f"/api/thumbnails/{tid}")
    root = data_dir(client) / "thumbnails"
    # xóa hẳn một ảnh bìa
    assert client.delete(f"/api/thumbnails/{a}/purge").status_code == 200
    assert not (root / a).exists() and get_db().get("thumbnails", a) is None
    assert client.delete(f"/api/thumbnails/{a}/purge").status_code == 404
    # quá hạn: b xóa 31 ngày trước -> dọn; c mới xóa -> giữ
    old = (datetime.now(timezone.utc) - timedelta(days=31)).isoformat()
    get_db().update("thumbnails", b, {"deleted_at": old})
    stray = root / "thb_mocoi00000"  # thư mục sót (xóa dở lần trước)
    stray.mkdir()
    assert T.purge_expired() >= 1
    assert not (root / b).exists() and (root / c).is_dir() and not stray.exists()
    assert c in _ids(client, "/api/thumbnails/trash")
    # dọn sạch
    assert client.delete("/api/thumbnails/trash").json()["purged"] >= 1
    assert not (root / c).exists() and client.get("/api/thumbnails").json()["trash"] == 0


def test_trash_days_zero_deletes_at_once(client, monkeypatch):
    monkeypatch.setattr(T, "trash_days", lambda: 0)
    tid = create(client)["id"]
    client.delete(f"/api/thumbnails/{tid}")
    assert get_db().get("thumbnails", tid) is None and not (data_dir(client) / "thumbnails" / tid).exists()


def test_trash_permissions(auth_app):
    c = setup_team(auth_app)
    tid = create(c["editor"])["id"]
    assert c["reviewer"].delete(f"/api/thumbnails/{tid}").status_code == 403
    assert c["editor"].delete(f"/api/thumbnails/{tid}").status_code == 200
    assert c["reviewer"].get("/api/thumbnails/trash").status_code == 200
    item = c["editor"].get("/api/thumbnails/trash").json()["items"][0]
    assert item["deleted_by"] == "lambia"
    assert c["reviewer"].post(f"/api/thumbnails/{tid}/restore").status_code == 403
    assert c["editor"].delete(f"/api/thumbnails/{tid}/purge").status_code == 403  # xóa hẳn: chỉ quản trị
    assert c["editor"].delete("/api/thumbnails/trash").status_code == 403
    assert c["editor"].post(f"/api/thumbnails/{tid}/restore").status_code == 200
    c["editor"].delete(f"/api/thumbnails/{tid}")
    assert c["admin"].delete(f"/api/thumbnails/{tid}/purge").status_code == 200
    log = [r["action"] for r in c["admin"].get("/api/audit").json()]
    assert "Khôi phục ảnh bìa từ thùng rác" in log and "Xóa hẳn ảnh bìa" in log


# ------------------------------------------------------------------ phiên đăng nhập

def test_logout_revokes_stolen_cookie(auth_app):
    c = setup_team(auth_app)
    ed = c["editor"]
    tok = ed.cookies.get(COOKIE)
    assert ed.post("/api/auth/logout").status_code == 200
    with TestClient(auth_app, cookies={COOKIE: tok}) as copy:  # cookie chép ra trước khi đăng xuất
        assert copy.get("/api/thumbnails").status_code == 401


def test_logout_only_this_device(auth_app):
    c = setup_team(auth_app)
    other = TestClient(auth_app)
    assert other.post("/api/auth/login", json={"username": "lambia", "password": PW}).status_code == 200
    c["editor"].post("/api/auth/logout")
    assert other.get("/api/thumbnails").status_code == 200


def test_logout_all_devices_and_deactivate(auth_app):
    c = setup_team(auth_app)
    second = TestClient(auth_app)
    second.post("/api/auth/login", json={"username": "lambia", "password": PW})
    users = {u["username"]: u for u in c["admin"].get("/api/users").json()}
    assert users["lambia"]["sessions"] == 2 and users["quantri"]["sessions"] == 1
    assert c["admin"].post(f"/api/users/{users['lambia']['id']}/logout-all").json() == {"revoked": 2}
    assert c["editor"].get("/api/thumbnails").status_code == 401 and second.get("/api/thumbnails").status_code == 401
    assert c["editor"].post(f"/api/users/{users['lambia']['id']}/logout-all").status_code in (401, 403)
    # tự đăng xuất mọi máy: máy đang dùng nhận phiên mới
    me = users["quantri"]["id"]
    assert c["admin"].post(f"/api/users/{me}/logout-all").status_code == 200
    assert c["admin"].get("/api/users").status_code == 200
    # khóa tài khoản: mọi phiên mất; mở lại vẫn phải đăng nhập lại
    c["reviewer"].get("/api/thumbnails")
    rid = users["duyet"]["id"]
    c["admin"].patch(f"/api/users/{rid}", json={"active": False})
    c["admin"].patch(f"/api/users/{rid}", json={"active": True})
    assert c["reviewer"].get("/api/thumbnails").status_code == 401


def test_old_style_cookie_rejected(auth_app):
    """Cookie kiểu cũ (trước khi có bảng sessions) không còn dùng được: đăng nhập lại một lần."""
    import base64
    import hashlib
    import hmac

    from anhbia.auth import _secret
    c = setup_team(auth_app)
    uid = c["admin"].get("/api/auth/me").json()["user"]["id"]
    exp = "99999999999"
    sig = hmac.new(_secret(), f"{uid}|{exp}".encode(), hashlib.sha256).hexdigest()
    tok = base64.urlsafe_b64encode(f"{uid}|{exp}|{sig}".encode()).decode()
    with TestClient(auth_app, cookies={COOKIE: tok}) as old:
        assert old.get("/api/thumbnails").status_code == 401

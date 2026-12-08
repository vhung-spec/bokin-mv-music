"""Đăng nhập, phân quyền và nhật ký thao tác.

Vai trò:
- admin    (Quản trị): mọi việc + quản lý tài khoản, sửa danh mục chữ và logo kênh, xem nhật ký
- editor   (Người làm ảnh bìa): tạo / sửa / xuất ảnh bìa, đặt ảnh bìa YouTube, Claude đề xuất
- reviewer (Người duyệt): chỉ xem và tải bản xuất

Phiên đăng nhập là cookie ký HMAC (không lưu phía máy chủ, khóa ký ở data_dir/secret.key), hết hạn sau 30 ngày.
Mỗi phiên còn được lưu ở bảng sessions: đăng xuất thu hồi phiên đó; đổi mật khẩu, khóa tài khoản, hoặc quản trị bấm
"Đăng xuất mọi máy" thu hồi mọi phiên của tài khoản.
Lần đầu chưa có tài khoản nào: màn hình đăng nhập cho tạo tài khoản quản trị.
Mọi yêu cầu thay đổi dữ liệu thành công đều ghi vào nhật ký (ai, lúc nào, làm gì).
[auth] enabled = false: không cần đăng nhập, ai cũng làm được mọi việc (máy một người dùng, test).
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import os
import re
import secrets
import tempfile
import time
from pathlib import Path
from urllib.parse import urlsplit

from fastapi import HTTPException, Request
from fastapi.responses import JSONResponse

from .config import get_settings
from .db import get_db, new_id, now

COOKIE = "anhbia_session"
TTL = 30 * 24 * 3600
ROLES = {"admin": "Quản trị", "editor": "Người làm ảnh bìa", "reviewer": "Người duyệt"}


def enabled() -> bool:
    return bool(get_settings().get("auth", "enabled", default=True))


# ---------------------------------------------------------------- mật khẩu & phiên

def hash_password(pw: str) -> str:
    salt = secrets.token_bytes(16)
    h = hashlib.scrypt(pw.encode(), salt=salt, n=2**14, r=8, p=1)
    return "scrypt$" + base64.b64encode(salt).decode() + "$" + base64.b64encode(h).decode()


def verify_password(pw: str, stored: str) -> bool:
    try:
        _, s, h = stored.split("$")
        got = hashlib.scrypt(pw.encode(), salt=base64.b64decode(s), n=2**14, r=8, p=1)
        return hmac.compare_digest(got, base64.b64decode(h))
    except (ValueError, TypeError):
        return False


_SECRET: dict[str, bytes] = {}


def _secret() -> bytes:
    p = get_settings().data_dir / "secret.key"
    k = _SECRET.get(str(p))
    if k:
        return k
    if not p.exists():
        # ghi tệp tạm rồi link: hai yêu cầu đầu tiên cùng lúc không đọc phải tệp rỗng / ghi đè khóa của nhau
        fd, tmp = tempfile.mkstemp(dir=p.parent, prefix=".secret.")
        try:
            os.write(fd, secrets.token_bytes(32))
            os.close(fd)
            try:
                Path(tmp).chmod(0o600)
            except OSError:
                pass
            try:
                os.link(tmp, p)
            except FileExistsError:
                pass
            except OSError:  # hệ tệp không hỗ trợ link
                if not p.exists():
                    os.replace(tmp, p)
        finally:
            Path(tmp).unlink(missing_ok=True)
    k = p.read_bytes()
    if len(k) < 16:
        raise RuntimeError(f"Khóa ký phiên {p} hỏng: xóa tệp này rồi khởi động lại app (mọi người phải đăng nhập lại)")
    _SECRET[str(p)] = k
    return k


def _sign(uid: str, sid: str, exp: str) -> str:
    return hmac.new(_secret(), f"{uid}|{sid}|{exp}".encode(), hashlib.sha256).hexdigest()


def make_token(user_id: str, request: Request | None = None) -> str:
    """Tạo phiên mới (lưu ở bảng sessions: đăng xuất / đổi mật khẩu / khóa tài khoản là thu hồi được ngay)."""
    db = get_db()
    exp = int(time.time()) + TTL
    db.execute("DELETE FROM sessions WHERE expires_at < ?", (int(time.time()),))
    sid = secrets.token_hex(16)
    ua = (request.headers.get("user-agent", "") if request else "")[:200]
    ip = (request.client.host if request and request.client else "") or ""
    db.insert("sessions", {"id": sid, "user_id": user_id, "created_at": now(), "expires_at": exp, "last_seen": now(),
                           "user_agent": ua, "ip": ip})
    sig = _sign(user_id, sid, str(exp))
    return base64.urlsafe_b64encode(f"{user_id}|{sid}|{exp}|{sig}".encode()).decode()


def _parse(token: str | None) -> tuple[str, str, str, str] | None:
    if not token:
        return None
    try:
        uid, sid, exp, sig = base64.urlsafe_b64decode(token.encode()).decode().split("|")
        if int(exp) < time.time():
            return None
    except (ValueError, UnicodeError, TypeError):
        return None
    if not hmac.compare_digest(_sign(uid, sid, exp).encode(), sig.encode()):
        return None
    return uid, sid, exp, sig


def read_token(token: str | None) -> dict | None:
    p = _parse(token)
    if not p:
        return None
    uid, sid, _, _ = p
    db = get_db()
    s = db.get("sessions", sid)
    if not s or s["user_id"] != uid or s["expires_at"] < time.time():
        return None
    u = db.get("users", uid)
    if not u or not u["active"]:
        return None
    if not s.get("last_seen") or s["last_seen"] < _ago(300):  # ghi "lần cuối dùng" tối đa 5 phút một lần
        db.update("sessions", sid, {"last_seen": now()})
    return u


def _ago(seconds: int) -> str:
    from datetime import datetime, timedelta, timezone
    return (datetime.now(timezone.utc) - timedelta(seconds=seconds)).isoformat(timespec="milliseconds")


def revoke_token(token: str | None) -> None:
    """Đăng xuất: xóa phiên của cookie này (máy khác vẫn đăng nhập)."""
    p = _parse(token)
    if p:
        get_db().execute("DELETE FROM sessions WHERE id=?", (p[1],))


def revoke_user(uid: str) -> int:
    """Đăng xuất tài khoản khỏi mọi máy. Trả số phiên đã thu hồi."""
    db = get_db()
    n = int(db.execute("SELECT COUNT(*) FROM sessions WHERE user_id=?", (uid,))[0][0])
    db.execute("DELETE FROM sessions WHERE user_id=?", (uid,))
    return n


def session_counts() -> dict[str, int]:
    rows = get_db().execute("SELECT user_id, COUNT(*) FROM sessions WHERE expires_at >= ? GROUP BY user_id",
                            (int(time.time()),))
    return {r[0]: int(r[1]) for r in rows}


def public_user(u: dict | None) -> dict | None:
    if not u:
        return None
    return {"id": u["id"], "username": u["username"], "display_name": u["display_name"], "role": u["role"],
            "role_name": ROLES.get(u["role"], u["role"]), "active": bool(u["active"]), "last_login": u.get("last_login")}


# ---------------------------------------------------------------- tài khoản

def count_users() -> int:
    return int(get_db().execute("SELECT COUNT(*) FROM users")[0][0])


def create_user(username: str, password: str, role: str, display_name: str = "") -> dict:
    username = username.strip().lower()
    if not re.fullmatch(r"[a-z0-9_.\-]{3,32}", username):
        raise ValueError("Tên đăng nhập 3–32 ký tự: chữ thường không dấu, số, . _ -")
    if len(password) < 8:
        raise ValueError("Mật khẩu tối thiểu 8 ký tự")
    if role not in ROLES:
        raise ValueError("Vai trò không hợp lệ")
    if get_db().one("users", "username=?", (username,)):
        raise ValueError("Tên đăng nhập đã tồn tại")
    uid = new_id("us")
    return get_db().insert("users", {"id": uid, "username": username, "display_name": display_name or username,
                                     "role": role, "password_hash": hash_password(password), "active": 1,
                                     "created_at": now()})


def update_user(uid: str, patch: dict) -> dict:
    vals = {}
    if "role" in patch:
        if patch["role"] not in ROLES:
            raise ValueError("Vai trò không hợp lệ")
        vals["role"] = patch["role"]
    if "display_name" in patch:
        vals["display_name"] = patch["display_name"]
    if "active" in patch:
        vals["active"] = int(bool(patch["active"]))
    if patch.get("password"):
        if len(patch["password"]) < 8:
            raise ValueError("Mật khẩu tối thiểu 8 ký tự")
        vals["password_hash"] = hash_password(patch["password"])
    u = get_db().update("users", uid, vals)
    if not u:
        raise KeyError(uid)
    if "password_hash" in vals or vals.get("active") == 0:  # đổi mật khẩu / khóa: đăng xuất khỏi mọi máy
        revoke_user(uid)
    return u


_FAILS: dict[str, list[float]] = {}
MAX_FAILS, FAIL_WINDOW = 8, 300


class TooManyAttempts(Exception):
    pass


def login(username: str, password: str) -> dict | None:
    """Sai quá 8 lần trong 5 phút thì tạm khóa đăng nhập tên đó 5 phút (chống dò mật khẩu)."""
    name = username.strip().lower()
    t = time.time()
    recent = [x for x in _FAILS.get(name, []) if t - x < FAIL_WINDOW]
    if len(recent) >= MAX_FAILS:
        raise TooManyAttempts("Sai mật khẩu quá nhiều lần; thử lại sau 5 phút.")
    u = get_db().one("users", "username=?", (name,))
    if not u or not u["active"] or not verify_password(password, u["password_hash"]):
        _FAILS[name] = recent + [t]
        return None
    _FAILS.pop(name, None)
    return get_db().update("users", u["id"], {"last_login": now()})


# ---------------------------------------------------------------- phân quyền & nhật ký

OPEN_PATHS = ("/api/health", "/api/ping", "/api/auth/")
ADMIN_ONLY = (re.compile(r"^/api/users(/|$)"), re.compile(r"^/api/audit$"))

# Mục thứ ba (nếu có) = chỉ áp dụng cho phương thức đó; mẫu đầu tiên khớp thắng.
ACTIONS = [
    (r"^/api/thumbnails/[^/]+/restore$", "Khôi phục ảnh bìa từ thùng rác"),
    (r"^/api/thumbnails/[^/]+/purge$", "Xóa hẳn ảnh bìa"), (r"^/api/thumbnails/trash$", "Xóa hẳn mọi ảnh bìa trong thùng rác", "DELETE"),
    (r"^/api/thumbnails/[^/]+/suggest(-jobs)?$", "Claude đề xuất ảnh bìa"),
    (r"^/api/thumbnails/[^/]+/youtube/preview$", "Xem trước đặt ảnh bìa YouTube"),
    (r"^/api/thumbnails/[^/]+/fork$", "Lưu phần mình sửa thành ảnh bìa riêng (xung đột)"),
    (r"^/api/thumbnails/templates/[^/]+$", "Sửa mẫu của kênh"), (r"^/api/thumbnails/templates$", "Thêm mẫu của kênh"),
    (r"^/api/thumbnails/[^/]+/export$", "Xuất ảnh bìa"), (r"^/api/thumbnails/[^/]+/youtube$", "Đặt ảnh bìa YouTube"),
    (r"^/api/thumbnails/ai-key$", "Đổi khóa Claude API"),
    (r"^/api/thumbnails/catalog$", "Sửa danh mục ảnh bìa"), (r"^/api/thumbnails/brand/logo$", "Xóa logo ảnh bìa", "DELETE"),
    (r"^/api/thumbnails/brand", "Sửa logo ảnh bìa"),
    (r"^/api/thumbnails/[^/]+/background$", "Đổi nền ảnh bìa"), (r"^/api/thumbnails/[^/]+/duplicate$", "Nhân bản ảnh bìa"),
    (r"^/api/thumbnails$", "Tạo ảnh bìa"), (r"^/api/thumbnails/[^/]+$", "Xóa ảnh bìa", "DELETE"),
    (r"^/api/thumbnails/[^/]+$", "Lưu ảnh bìa"),
    (r"^/api/users", "Quản lý tài khoản"),
]


def action_name(method: str, path: str) -> str:
    for pat, name, *only in ACTIONS:
        if only and only[0] != method:
            continue
        if re.search(pat, path):
            return ("Xóa " + name.lower()) if method == "DELETE" and not name.startswith("Xóa") else name
    return f"{method} {path}"


def audit(user: dict | None, method: str, path: str, status: int, detail: dict | None = None) -> None:
    m = re.match(r"^/api/thumbnails/(thb_[^/]+)", path)
    get_db().insert("audit", {"id": new_id("au"), "at": now(), "user_id": user["id"] if user else None,
                              "username": user["username"] if user else None, "action": action_name(method, path),
                              "method": method, "path": path, "thumbnail_id": m.group(1) if m else None,
                              "status": status, "detail": detail or {}})


def list_audit(limit: int = 200) -> list[dict]:
    """Mới nhất trước."""
    return get_db().all("audit", order=f"at DESC, rowid DESC LIMIT {min(max(int(limit), 1), 1000)}")


_LOOPBACK = {"127.0.0.1", "localhost", "::1", "[::1]"}


def _hostname(h: str) -> str:
    try:
        return (urlsplit("//" + h).hostname or "").lower()
    except ValueError:
        return ""


def _foreign_request(request: Request) -> str | None:
    """Chặn trang web lạ điều khiển app.
    - Mọi yêu cầu ghi (POST/PUT/PATCH/DELETE) gửi từ trang của tên miền khác (Origin khác máy chủ) -> từ chối.
    - App tắt đăng nhập và chỉ nghe ở máy này (bản Windows): chỉ nhận Host 127.0.0.1 / localhost (chống DNS rebinding).
    """
    host = _hostname(request.headers.get("host", ""))
    if request.method not in ("GET", "HEAD", "OPTIONS"):
        origin = request.headers.get("origin")
        if origin and origin != "null":
            o = _hostname(urlsplit(origin).netloc)
            if o != host and o not in _LOOPBACK:
                return "Yêu cầu từ trang web khác bị chặn"
    if not enabled() and str(get_settings().get("server", "host") or "") in _LOOPBACK and host and host not in _LOOPBACK:
        return "App chỉ mở được bằng địa chỉ 127.0.0.1 hoặc localhost"
    return None


async def middleware(request: Request, call_next):
    path = request.url.path
    method = request.method
    user = None
    bad = _foreign_request(request)
    if bad:
        return JSONResponse({"detail": bad}, status_code=403)
    if enabled() and path.startswith(("/api/", "/media/")) and not path.startswith(OPEN_PATHS):
        user = read_token(request.cookies.get(COOKIE))
        if not user:
            return JSONResponse({"detail": "Cần đăng nhập", "code": "auth_required"}, status_code=401)
        if any(p.match(path) for p in ADMIN_ONLY) and user["role"] != "admin":
            return JSONResponse({"detail": "Chỉ quản trị mới được làm việc này"}, status_code=403)
        if method not in ("GET", "HEAD", "OPTIONS") and user["role"] == "reviewer":
            return JSONResponse({"detail": "Người duyệt chỉ được xem"}, status_code=403)
    request.state.user = user
    response = await call_next(request)
    if path.startswith("/api/") and method in ("POST", "PUT", "PATCH", "DELETE") and response.status_code < 400 \
            and not path.startswith("/api/auth/"):
        try:
            audit(user, method, path, response.status_code)
        except Exception:  # noqa: BLE001
            pass
    return response


def current_user(request: Request) -> dict | None:
    return getattr(request.state, "user", None)


def username(request: Request) -> str | None:
    u = current_user(request)
    return u["username"] if u else None


def require_admin(request: Request) -> None:
    """Danh mục chữ, logo kênh: ai cũng đọc được, chỉ quản trị sửa."""
    if enabled():
        u = current_user(request)
        if not u or u["role"] != "admin":
            raise HTTPException(403, "Chỉ quản trị được sửa")

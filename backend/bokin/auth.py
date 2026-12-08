"""Đăng nhập, phân quyền và nhật ký thao tác.

Vai trò:
- admin    (Quản trị): mọi việc + quản lý tài khoản
- editor   (Người dựng): mọi thao tác trên dự án, tạo ảnh/video, xuất, đăng YouTube
- reviewer (Người duyệt): xem, nghe, góp ý theo mốc thời gian, tải bản xuất; không sửa dự án

Phiên đăng nhập là cookie ký HMAC (không lưu phía máy chủ), hết hạn sau 30 ngày.
Lần đầu chưa có tài khoản nào: màn hình đăng nhập cho tạo tài khoản quản trị.
Mọi yêu cầu thay đổi dữ liệu thành công đều ghi vào nhật ký (ai, lúc nào, làm gì).
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import re
import secrets
import time

from fastapi import Request
from fastapi.responses import JSONResponse

from .config import get_settings
from .db import get_db, new_id, now

COOKIE = "bokin_session"
TTL = 30 * 24 * 3600
ROLES = {"admin": "Quản trị", "editor": "Người dựng", "reviewer": "Người duyệt"}

SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
  id TEXT PRIMARY KEY, username TEXT NOT NULL UNIQUE, display_name TEXT NOT NULL, role TEXT NOT NULL,
  password_hash TEXT NOT NULL, active INTEGER NOT NULL DEFAULT 1, created_at TEXT NOT NULL, last_login TEXT
);
CREATE TABLE IF NOT EXISTS audit (
  id TEXT PRIMARY KEY, at TEXT NOT NULL, user_id TEXT, username TEXT, action TEXT NOT NULL,
  method TEXT, path TEXT, project_id TEXT, scene_id TEXT, status INTEGER, detail TEXT
);
CREATE INDEX IF NOT EXISTS ix_audit_project ON audit(project_id, at);
CREATE TABLE IF NOT EXISTS comments (
  id TEXT PRIMARY KEY, project_id TEXT NOT NULL, scene_id TEXT, t REAL, text TEXT NOT NULL,
  user_id TEXT, username TEXT, status TEXT NOT NULL DEFAULT 'open', created_at TEXT NOT NULL,
  resolved_by TEXT, resolved_at TEXT
);
CREATE INDEX IF NOT EXISTS ix_comments_project ON comments(project_id, created_at);
"""


def enabled() -> bool:
    return bool(get_settings().get("auth", "enabled", default=True))


def ensure_schema() -> None:
    db = get_db()
    with db.lock:
        db.conn.executescript(SCHEMA)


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


def _secret() -> bytes:
    p = get_settings().data_dir / "secret.key"
    if not p.exists():
        p.write_bytes(secrets.token_bytes(32))
        try:
            p.chmod(0o600)
        except OSError:
            pass
    return p.read_bytes()


def make_token(user_id: str) -> str:
    exp = int(time.time()) + TTL
    payload = f"{user_id}|{exp}"
    sig = hmac.new(_secret(), payload.encode(), hashlib.sha256).hexdigest()
    return base64.urlsafe_b64encode(f"{payload}|{sig}".encode()).decode()


def read_token(token: str | None) -> dict | None:
    if not token:
        return None
    try:
        uid, exp, sig = base64.urlsafe_b64decode(token.encode()).decode().split("|")
    except (ValueError, UnicodeDecodeError):
        return None
    good = hmac.new(_secret(), f"{uid}|{exp}".encode(), hashlib.sha256).hexdigest()
    if not hmac.compare_digest(good, sig) or int(exp) < time.time():
        return None
    u = get_db().get("users", uid)
    return u if u and u["active"] else None


def public_user(u: dict | None) -> dict | None:
    if not u:
        return None
    return {"id": u["id"], "username": u["username"], "display_name": u["display_name"], "role": u["role"],
            "role_name": ROLES.get(u["role"], u["role"]), "active": bool(u["active"]), "last_login": u.get("last_login")}


# ---------------------------------------------------------------- tài khoản

def count_users() -> int:
    ensure_schema()
    return int(get_db().execute("SELECT COUNT(*) FROM users").fetchone()[0])


def create_user(username: str, password: str, role: str, display_name: str = "") -> dict:
    ensure_schema()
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
    get_db().insert("users", {"id": uid, "username": username, "display_name": display_name or username, "role": role,
                              "password_hash": hash_password(password), "active": 1, "created_at": now()})
    return get_db().get("users", uid)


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
    return u


_FAILS: dict[str, list[float]] = {}
MAX_FAILS, FAIL_WINDOW = 8, 300


class TooManyAttempts(Exception):
    pass


def login(username: str, password: str) -> dict | None:
    """Sai quá 8 lần trong 5 phút thì tạm khóa đăng nhập tên đó 5 phút (chống dò mật khẩu)."""
    ensure_schema()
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
    get_db().update("users", u["id"], {"last_login": now()})
    return u


# ---------------------------------------------------------------- phân quyền & nhật ký

OPEN_PATHS = ("/api/health", "/api/auth/", "/api/flow-agent/")  # trình chạy Flow xác thực bằng mã riêng
REVIEWER_WRITE = (re.compile(r"^/api/projects/[^/]+/comments$"), re.compile(r"^/api/comments/[^/]+$"),
                  re.compile(r"^/api/projects/[^/]+/review$"),
                  re.compile(r"^/api/assignments/[^/]+/(approve|return)$"))
ADMIN_ONLY = (re.compile(r"^/api/users"),)

# Mục thứ ba (nếu có) = chỉ áp dụng cho phương thức đó. Ảnh bìa đặt đầu danh sách: "/export$", "/youtube$" ở dưới
# là của dự án.
ACTIONS = [
    (r"^/api/thumbnails/[^/]+/suggest$", "Claude đề xuất ảnh bìa"),
    (r"^/api/thumbnails/[^/]+/export$", "Xuất ảnh bìa"), (r"^/api/thumbnails/[^/]+/youtube$", "Đặt ảnh bìa YouTube"),
    (r"^/api/thumbnails/catalog$", "Sửa danh mục ảnh bìa"), (r"^/api/thumbnails/brand/logo$", "Xóa logo ảnh bìa", "DELETE"),
    (r"^/api/thumbnails/brand", "Sửa logo ảnh bìa"), (r"^/api/thumbnails/from-scene$", "Tạo ảnh bìa từ ảnh cảnh"),
    (r"^/api/thumbnails/[^/]+/background$", "Đổi nền ảnh bìa"), (r"^/api/thumbnails/[^/]+/duplicate$", "Nhân bản ảnh bìa"),
    (r"^/api/thumbnails$", "Tạo ảnh bìa"), (r"^/api/thumbnails/[^/]+$", "Xóa ảnh bìa", "DELETE"),
    (r"^/api/thumbnails/[^/]+$", "Lưu ảnh bìa"),
    (r"/images/[^/]+/approve$", "Duyệt ảnh"), (r"/unlock$", "Mở khóa ảnh"), (r"/clips/approve$", "Chọn clip"),
    (r"/images/generate$", "Tạo ảnh"), (r"/images/upload$", "Tải ảnh lên"), (r"/motion/generate$", "Tạo chuyển động"),
    (r"/clips/[^/]+/extend$", "Tạo clip nối tiếp"), (r"/clips/upload$", "Tải clip lên"), (r"/export$", "Xuất"),
    (r"/flow/import$", "Nhập tệp Google Flow"), (r"/singer$", "Cập nhật ca sĩ"), (r"/audio/vocal/check$", "Kiểm tra stem giọng"),
    (r"/audio/vocal/fix$", "Căn stem giọng"), (r"/audio/voice$", "Phân tích giọng hát"), (r"/lyrics/snap-voice$", "Khớp câu theo giọng"),
    (r"/split-pause$", "Tách cảnh ở điểm nghỉ"), (r"/lipsync/check$", "Phân tích khẩu hình"), (r"/lipsync/drift$", "Kiểm tra lệch hát nhép"),
    (r"/clips/[^/]+/lipsync$", "Hát nhép trên clip nền"), (r"^/api/jobs/[^/]+/attach$", "Gắn kết quả đối soát"),
    (r"/youtube$", "Đăng YouTube"), (r"/youtube/thumbnail$", "Tạo thumbnail YouTube"), (r"/settings/check-comfyui$", "Kiểm tra ComfyUI"),
    (r"/library/save$", "Lưu vào thư viện"), (r"/library/use$", "Dùng mục thư viện"), (r"/style$", "Áp phong cách"),
    (r"/lyrics/align$", "Căn lời từng chữ"), (r"/audio/vocal$", "Tải giọng hát tách"), (r"/script/story$", "Gợi ý cách kể"), (r"/story/choose$", "Chọn cách kể"),
    (r"/script/bible$", "Lập hồ sơ hình ảnh"), (r"/script/scenes$", "Gợi ý cảnh"), (r"/choose$", "Chọn phương án cảnh"),
    (r"/cut$", "Dời điểm cắt"), (r"/split$", "Tách cảnh"), (r"/merge-next$", "Gộp cảnh"), (r"/scenes/reorder$", "Đổi thứ tự cảnh"),
    (r"/scenes/segment$", "Chia cảnh theo nhạc"), (r"/audio$", "Tải nhạc"), (r"/lyrics", "Sửa lời"),
    (r"^/api/assignments/[^/]+/approve$", "Duyệt clip (lượt giao)"), (r"^/api/assignments/[^/]+/return$", "Trả sửa clip"),
    (r"^/api/assignments/[^/]+/cancel$", "Hủy lượt giao"), (r"^/api/assignments/[^/]+$", "Đổi người / hạn lượt giao"),
    (r"/assignments$", "Giao cảnh"), (r"/translate$", "Dịch chỉ dẫn chuyển động"), (r"/motion-en$", "Sửa bản dịch chỉ dẫn"),
    (r"^/api/tool-presets", "Sửa preset công cụ"), (r"/cost-entries$", "Ghi chi phí lô"), (r"^/api/cost-entries/", "Xóa chi phí lô"), (r"/singer/look$", "Sửa bộ ảnh chuẩn ca sĩ"),
    (r"/image-trial$", "Thử 3 cảnh đại diện"), (r"/script/arc$", "Gợi ý diễn biến cảm xúc"), (r"/arc(/template)?$", "Sửa diễn biến cảm xúc"),
    (r"/review$", "Quyết định duyệt toàn bài"), (r"/comments$", "Góp ý"), (r"^/api/comments/", "Cập nhật góp ý"), (r"/qa$", "Kiểm tra chất lượng"),
    (r"/scenes/[^/]+$", "Sửa cảnh"), (r"^/api/projects$", "Tạo dự án"), (r"^/api/projects/[^/]+$", "Sửa dự án"),
    (r"^/api/users", "Quản lý tài khoản"), (r"^/api/jobs/[^/]+/(cancel|retry|check)$", "Xử lý tác vụ"),
]


def action_name(method: str, path: str) -> str:
    for pat, name, *only in ACTIONS:
        if only and only[0] != method:
            continue
        if re.search(pat, path):
            return ("Xóa " + name.lower()) if method == "DELETE" and not name.startswith("Xóa") else name
    return f"{method} {path}"


def audit(user: dict | None, method: str, path: str, status: int, detail: dict | None = None) -> None:
    m = re.match(r"^/api/projects/([^/]+)(?:/scenes/([^/]+))?", path)
    pid, sid = (m.group(1), m.group(2)) if m else (None, None)
    ce = re.match(r"^/api/cost-entries/([^/]+)", path)
    if ce and (e := get_db().get("cost_entries", ce.group(1))):
        pid = e["project_id"]
    cm = re.match(r"^/api/comments/([^/]+)", path)
    if cm and (c := get_db().get("comments", cm.group(1))):
        pid, sid = c["project_id"], c.get("scene_id")
    am = re.match(r"^/api/assignments/([^/]+)", path)
    if am and (a := get_db().get("assignments", am.group(1))):
        pid, sid = a["project_id"], a.get("scene_id")
    tm = re.match(r"^/api/thumbnails/(thb_[^/]+)", path)
    if tm and (t := get_db().get("thumbnails", tm.group(1))):
        pid, sid = t.get("project_id"), t.get("scene_id")
    get_db().insert("audit", {"id": new_id("au"), "at": now(), "user_id": user["id"] if user else None,
                              "username": user["username"] if user else None, "action": action_name(method, path),
                              "method": method, "path": path, "project_id": pid,
                              "scene_id": sid, "status": status,
                              "detail": json.dumps(detail or {}, ensure_ascii=False)})


async def middleware(request: Request, call_next):
    path = request.url.path
    method = request.method
    protected = path.startswith(("/api/", "/media/", "/download/"))
    user = None
    if enabled() and protected and not path.startswith(OPEN_PATHS):
        user = read_token(request.cookies.get(COOKIE))
        if not user:
            return JSONResponse({"detail": "Cần đăng nhập", "code": "auth_required"}, status_code=401)
        if any(p.match(path) for p in ADMIN_ONLY) and user["role"] != "admin":
            return JSONResponse({"detail": "Chỉ quản trị mới được làm việc này"}, status_code=403)
        if method not in ("GET", "HEAD", "OPTIONS") and user["role"] == "reviewer" \
                and not any(p.match(path) for p in REVIEWER_WRITE):
            return JSONResponse({"detail": "Người duyệt chỉ được xem và góp ý"}, status_code=403)
    request.state.user = user
    response = await call_next(request)
    if path.startswith("/api/") and method in ("POST", "PUT", "PATCH", "DELETE") and response.status_code < 400 \
            and not path.startswith(("/api/auth/", "/api/flow-agent/")) and "/estimate" not in path \
            and not path.endswith(("/flow/match", "/flow/rank")):
        try:
            audit(user, method, path, response.status_code)
        except Exception:  # noqa: BLE001
            pass
    return response


def current_user(request: Request) -> dict | None:
    return getattr(request.state, "user", None)

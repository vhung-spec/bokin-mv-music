"""App Ảnh bìa — API (FastAPI) + phục vụ giao diện đã build (anh-bia/frontend/dist).

Chạy (trong anh-bia/backend):  python -m uvicorn anhbia.main:app --port 8010
"""
from __future__ import annotations

import logging
import time
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel

from . import auth, routes, segment, storage, thumbnails
from .config import APP_ROOT, get_settings
from .db import get_db
from .errors import BadRequest, Conflict, NotFound, ProviderError

log = logging.getLogger("anhbia")

DIST = APP_ROOT / "frontend" / "dist"


@asynccontextmanager
async def lifespan(app: FastAPI):
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    get_db()  # mở CSDL = tạo bảng thumbnails, users, audit nếu chưa có
    segment.start(requeue=True)  # luồng tách nền ca sĩ; chạy lại các ảnh đang chờ khi máy chủ tắt
    thumbnails.start_purger()  # thùng rác: xóa hẳn ảnh bìa quá [trash] days ngày
    log.info("Ảnh bìa sẵn sàng. Dữ liệu: %s", get_settings().data_dir)
    yield
    thumbnails.stop_purger()


class LoginIn(BaseModel):
    username: str
    password: str
    display_name: str = ""


class UserIn(BaseModel):
    username: str = ""
    password: str = ""
    role: str = "editor"
    display_name: str = ""
    active: bool | None = None


class UserPatch(BaseModel):
    """Sửa tài khoản: chỉ đổi các trường được gửi (gửi {password} thì không đụng tới quyền)."""
    password: str | None = None
    role: str | None = None
    display_name: str | None = None
    active: bool | None = None


def _session_response(u: dict, request: Request, body: dict | None = None) -> JSONResponse:
    resp = JSONResponse(body if body is not None else {"user": auth.public_user(u)})
    https = request.url.scheme == "https" or request.headers.get("x-forwarded-proto", "").lower() == "https"
    resp.set_cookie(auth.COOKIE, auth.make_token(u["id"], request), max_age=auth.TTL, httponly=True, samesite="lax", secure=https)
    return resp


def create_app() -> FastAPI:
    app = FastAPI(title="Ảnh bìa YouTube", version="1.0", lifespan=lifespan)

    @app.middleware("http")
    async def _auth_mw(request: Request, call_next):
        return await auth.middleware(request, call_next)

    @app.exception_handler(NotFound)
    async def _nf(_: Request, e: NotFound):
        return JSONResponse({"detail": str(e)}, status_code=404)

    @app.exception_handler(BadRequest)
    async def _br(_: Request, e: BadRequest):
        return JSONResponse({"detail": str(e)}, status_code=400)

    @app.exception_handler(Conflict)
    async def _cf(_: Request, e: Conflict):
        return JSONResponse({"detail": str(e), "code": "conflict"}, status_code=409)

    @app.exception_handler(ProviderError)
    async def _pe(_: Request, e: ProviderError):
        return JSONResponse({"detail": str(e)}, status_code=400)

    # -------------------------------------------------------------- chung

    @app.get("/api/ping")
    def ping():
        """Cửa sổ app còn mở: giao diện gọi mỗi phút (bản Windows: lâu không ai gọi thì tự tắt máy chủ)."""
        app.state.last_client = time.time()
        return {"ok": True}

    @app.get("/api/health")
    def health():
        return {"ok": True, "app": "anh-bia"}

    @app.get("/api/settings")
    def settings():
        s = get_settings()
        return {"data_dir": str(s.data_dir), "auth": auth.enabled()}

    # -------------------------------------------------------------- đăng nhập & tài khoản

    @app.get("/api/auth/me")
    def auth_me(request: Request):
        if not auth.enabled():
            return {"auth": False, "user": None, "needs_setup": False}
        u = auth.read_token(request.cookies.get(auth.COOKIE))
        return {"auth": True, "user": auth.public_user(u), "needs_setup": auth.count_users() == 0}

    @app.post("/api/auth/setup")
    def auth_setup(body: LoginIn, request: Request):
        """Tạo tài khoản quản trị đầu tiên (chỉ khi chưa có tài khoản nào)."""
        if auth.count_users() > 0:
            raise HTTPException(403, "Đã có tài khoản; hãy đăng nhập.")
        try:
            u = auth.create_user(body.username, body.password, "admin", body.display_name)
        except ValueError as e:
            raise HTTPException(400, str(e)) from e
        auth.audit(u, "POST", "/api/users", 200, {"setup": True})
        return _session_response(u, request)

    @app.post("/api/auth/login")
    def auth_login(body: LoginIn, request: Request):
        try:
            u = auth.login(body.username, body.password)
        except auth.TooManyAttempts as e:
            raise HTTPException(429, str(e)) from e
        if not u:
            raise HTTPException(401, "Sai tên đăng nhập hoặc mật khẩu")
        return _session_response(u, request)

    @app.post("/api/auth/logout")
    def auth_logout(request: Request):
        auth.revoke_token(request.cookies.get(auth.COOKIE))
        resp = JSONResponse({"ok": True})
        resp.delete_cookie(auth.COOKIE)
        return resp

    @app.get("/api/users")
    def users_list():
        n = auth.session_counts()
        return [{**auth.public_user(u), "sessions": n.get(u["id"], 0)} for u in get_db().all("users", order="created_at")]

    @app.post("/api/users/{uid}/logout-all")
    def users_logout_all(uid: str, request: Request):
        """Đăng xuất tài khoản khỏi mọi máy (vd. quên đăng xuất ở máy dùng chung). Tự làm với mình thì cấp phiên mới."""
        u = get_db().get("users", uid)
        if not u:
            raise HTTPException(404, "Không có tài khoản này")
        n = auth.revoke_user(uid)
        me = auth.current_user(request)
        if me and me["id"] == uid:
            return _session_response(u, request, {"revoked": n})
        return {"revoked": n}

    @app.post("/api/users")
    def users_create(body: UserIn):
        try:
            return auth.public_user(auth.create_user(body.username, body.password, body.role, body.display_name))
        except ValueError as e:
            raise HTTPException(400, str(e)) from e

    @app.patch("/api/users/{uid}")
    def users_update(uid: str, body: UserPatch, request: Request):
        patch = {k: v for k, v in body.model_dump(exclude_unset=True).items() if v not in (None, "")}
        me = auth.current_user(request)
        if me and me["id"] == uid and (patch.get("role", "admin") != "admin" or patch.get("active") is False):
            raise HTTPException(400, "Không tự hạ quyền hoặc khóa tài khoản của chính mình")
        try:
            u = auth.update_user(uid, patch)
        except (ValueError, KeyError) as e:
            raise HTTPException(400, str(e)) from e
        if me and me["id"] == uid and patch.get("password"):  # tự đổi mật khẩu: phiên cũ hết hiệu lực -> cấp phiên mới
            return _session_response(u, request, auth.public_user(u))
        return auth.public_user(u)

    @app.get("/api/audit")
    def audit_log(limit: int = 200):
        """Nhật ký thao tác (quản trị), mới nhất trước."""
        return auth.list_audit(limit)

    # -------------------------------------------------------------- ảnh bìa

    app.include_router(routes.router)

    # -------------------------------------------------------------- media & giao diện

    @app.get("/media/{path:path}")
    def media(path: str):
        p = storage.media_file(path)
        if not p:
            raise HTTPException(404, "Không có tệp")
        return FileResponse(p)

    @app.get("/{full:path}")
    def spa(full: str):
        if full.startswith(("api/", "media/")) or full in ("api", "media"):
            raise HTTPException(404, "Không có")
        base = DIST.resolve()
        f = (base / full).resolve()
        if full and base in f.parents and f.is_file():
            return FileResponse(f)
        idx = base / "index.html"
        if idx.is_file():
            return FileResponse(idx)
        return JSONResponse({"detail": "Chưa build giao diện. Chạy: cd anh-bia/frontend && npm install && npm run build"},
                            status_code=503)

    return app


app = create_app()


def main():
    import uvicorn
    s = get_settings()
    uvicorn.run("anhbia.main:app", host=s.get("server", "host"), port=int(s.get("server", "port")), log_level="info")


if __name__ == "__main__":
    main()

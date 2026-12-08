"""BOKIN MV Studio — API backend (FastAPI) + phục vụ giao diện đã build."""
from __future__ import annotations

import logging
import shutil
import tempfile
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

from fastapi import Depends, FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from . import service as S
from . import storage
from .config import REPO_ROOT, get_settings
from .db import get_db
from .jobs import JobStateError, get_manager, status_label
from .providers import ProviderError, get_provider, list_providers

log = logging.getLogger("bokin")


def _register_handlers() -> None:
    m = get_manager()
    m.register("image", S.handle_image_job)
    m.register("video", S.handle_video_job)
    m.register("export", S.handle_export_job)
    for k in ("story", "bible", "scenes", "image_prompt", "translate", "arc"):
        m.register(f"script_{k}", S.handle_script_job)
    m.register("lyrics_align", S.handle_align_job)

    def qa_job(ctx):
        from . import qa
        r = qa.check_project(ctx.job["project_id"], lambda p, m: ctx.progress(p, m))
        return {**r, "message": f"Đã kiểm tra {r['scenes']} cảnh, {r['warnings']} cảnh báo"}
    m.register("qa", qa_job)
    m.register("lipsync_check", S.handle_lipsync_check)
    m.register("lipsync_drift", S.handle_lipsync_drift)
    from . import youtube
    m.register("youtube", youtube.handle_job)

    def lane(job: dict) -> str:
        if job["kind"] == "export":
            return "export"
        prov = job.get("provider") or ""
        if prov in ("sketch", "template"):
            return "fast"
        if prov in ("comfyui", "elevenlabs", "anthropic", "youtube", "gemini", "google", "openai", "flow_auto"):
            return "remote"
        return "local"
    m.lane_of = lane


@asynccontextmanager
async def lifespan(app: FastAPI):
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    get_db()
    from . import auth, flow_agent_api, library, thumbnails
    library.ensure_schema()
    auth.ensure_schema()
    flow_agent_api.ensure_schema()
    thumbnails.ensure_schema()
    _register_handlers()
    if get_settings().get("workers", "embedded", default=True):
        get_manager().start()
    else:
        log.info("Tác vụ chạy ở tiến trình riêng (python -m bokin.worker)")
    log.info("BOKIN MV Studio sẵn sàng. Dữ liệu: %s", get_settings().data_dir)
    yield
    get_manager().stop()


app = FastAPI(title="BOKIN MV Studio", version="1.1", lifespan=lifespan)


from . import flow_agent_api as _flow_agent_api  # noqa: E402

app.include_router(_flow_agent_api.router)

from . import flow_routes as _flow_routes  # noqa: E402

app.include_router(_flow_routes.router)  # mã lượt Flow, khớp tệp nhập, xếp hạng theo hình

from . import thumbnail_routes as _thumbnail_routes  # noqa: E402

app.include_router(_thumbnail_routes.router)  # trang Ảnh bìa YouTube (#/anh-bia)


@app.get("/api/flow-agent-status")
def flow_agent_status():
    """Trạng thái trình chạy Google Flow nền (cho trang Cài đặt)."""
    import os
    c = _flow_agent_api.cfg()
    return {"token_configured": bool(os.environ.get(c["token_env"])), "token_env": c["token_env"],
            "agents": _flow_agent_api.agents(), "queue": _flow_agent_api.queue_stats()}


@app.middleware("http")
async def _auth_mw(request: Request, call_next):
    from . import auth
    return await auth.middleware(request, call_next)


@app.exception_handler(S.NotFound)
async def _nf(_: Request, e: S.NotFound):
    return JSONResponse({"detail": str(e)}, status_code=404)


def _clip_only() -> None:
    """1.5: hát nhép, giao / nhận / duyệt clip chỉ chạy khi quản trị bật [app] clip_workflow = true."""
    S.require_clip_workflow()


@app.exception_handler(S.BadRequest)
async def _br(_: Request, e: S.BadRequest):
    return JSONResponse({"detail": str(e)}, status_code=400)


@app.exception_handler(S.Conflict)
async def _cf(_: Request, e: S.Conflict):
    return JSONResponse({"detail": str(e), "code": "conflict"}, status_code=409)


@app.exception_handler(ProviderError)
async def _pe(_: Request, e: ProviderError):
    return JSONResponse({"detail": str(e)}, status_code=400)


def _tmp_upload(f: UploadFile, max_mb: int = 500) -> Path:
    tmpdir = storage.data_dir() / "tmp"
    tmpdir.mkdir(exist_ok=True)
    fd, name = tempfile.mkstemp(dir=tmpdir, suffix=Path(f.filename or "").suffix.lower())
    size = 0
    with open(fd, "wb") as out:
        while chunk := f.file.read(1024 * 1024):
            size += len(chunk)
            if size > max_mb * 1024 * 1024:
                Path(name).unlink(missing_ok=True)
                raise HTTPException(413, f"Tệp quá lớn (giới hạn {max_mb} MB)")
            out.write(chunk)
    return Path(name)


# ------------------------------------------------------------------ cấu hình / dịch vụ

@app.get("/api/health")
def health():
    return {"ok": True}


@app.get("/api/settings")
def settings():
    s = get_settings()
    return {"providers": {svc: list_providers(svc) for svc in ("script", "image", "video")},
            "pricing": s.get("pricing"), "export": s.get("export"), "config_file": str(s.path),
            "config_exists": s.path.exists(), "data_dir": str(s.data_dir),
            "video_generation": S.app_video_generation(), "clip_workflow": S.clip_workflow()}


@app.get("/api/settings/models")
def provider_models(service: str, provider: str):
    """Danh sách model mà khóa API của dịch vụ được dùng (gọi danh mục model miễn phí của nhà cung cấp)."""
    from .providers import get_provider
    from .providers.base import ProviderError
    prov = get_provider(service, provider)
    if not hasattr(prov, "available_models"):
        return {"models": [], "selected": prov.cfg.get("model"), "error": "Dịch vụ này không có danh mục model"}
    try:
        models = prov.available_models()
        sel = prov.model() if hasattr(prov, "model") else prov.cfg.get("model")
        return {"models": models, "selected": sel, "configured": prov.cfg.get("model", "auto")}
    except ProviderError as e:
        return {"models": [], "selected": None, "configured": prov.cfg.get("model", "auto"), "error": str(e)}


@app.post("/api/settings/check-comfyui")
def check_comfyui():
    """Kiểm tra máy chủ ComfyUI: kết nối, nút và file model mà từng workflow cần (trước khi chạy thật)."""
    from .providers import comfy_check
    s = get_settings()
    wfs = comfy_check.workflows_from_config(s.data, REPO_ROOT)
    by_url: dict[str, dict] = {}
    for name, w in wfs.items():
        by_url.setdefault(w["url"], {})[name] = w
    out = []
    for url, items in by_url.items():
        r = comfy_check.check_server(url, {n: w["path"] for n, w in items.items()},
                                     values={n: w["values"] for n, w in items.items()})
        out.append(r)
    return {"servers": out, "ok": all(r["ok"] for r in out)}


# ------------------------------------------------------------------ đăng nhập & tài khoản

class LoginIn(BaseModel):
    username: str
    password: str
    display_name: str = ""


def _session_response(u: dict, request: Request) -> JSONResponse:
    from . import auth
    resp = JSONResponse({"user": auth.public_user(u)})
    https = request.url.scheme == "https" or request.headers.get("x-forwarded-proto", "").lower() == "https"
    resp.set_cookie(auth.COOKIE, auth.make_token(u["id"]), max_age=auth.TTL, httponly=True, samesite="lax", secure=https)
    return resp


@app.get("/api/auth/me")
def auth_me(request: Request):
    from . import auth
    if not auth.enabled():
        return {"auth": False, "user": None, "needs_setup": False}
    u = auth.read_token(request.cookies.get(auth.COOKIE))
    return {"auth": True, "user": auth.public_user(u), "needs_setup": auth.count_users() == 0}


@app.post("/api/auth/setup")
def auth_setup(body: LoginIn, request: Request):
    """Tạo tài khoản quản trị đầu tiên (chỉ khi chưa có tài khoản nào)."""
    from . import auth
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
    from . import auth
    try:
        u = auth.login(body.username, body.password)
    except auth.TooManyAttempts as e:
        raise HTTPException(429, str(e)) from e
    if not u:
        raise HTTPException(401, "Sai tên đăng nhập hoặc mật khẩu")
    return _session_response(u, request)


@app.post("/api/auth/logout")
def auth_logout():
    from . import auth
    resp = JSONResponse({"ok": True})
    resp.delete_cookie(auth.COOKIE)
    return resp


@app.get("/api/users")
def users_list():
    from . import auth
    return [auth.public_user(u) for u in get_db().all("users", order="created_at")]


class UserIn(BaseModel):
    username: str = ""
    password: str = ""
    role: str = "editor"
    display_name: str = ""
    active: bool | None = None


@app.post("/api/users")
def users_create(body: UserIn):
    from . import auth
    try:
        return auth.public_user(auth.create_user(body.username, body.password, body.role, body.display_name))
    except ValueError as e:
        raise HTTPException(400, str(e)) from e


@app.patch("/api/users/{uid}")
def users_update(uid: str, body: UserIn, request: Request):
    from . import auth
    patch = {k: v for k, v in body.model_dump().items() if v not in (None, "") and k != "username"}
    me = auth.current_user(request)
    if me and me["id"] == uid and (patch.get("role", "admin") != "admin" or patch.get("active") is False):
        raise HTTPException(400, "Không tự hạ quyền hoặc khóa tài khoản của chính mình")
    try:
        return auth.public_user(auth.update_user(uid, patch))
    except (ValueError, KeyError) as e:
        raise HTTPException(400, str(e)) from e


# ------------------------------------------------------------------ nhật ký, góp ý, ngân sách

@app.get("/api/projects/{pid}/audit")
def project_audit(pid: str, limit: int = 200):
    S.get_project(pid)
    return get_db().all("audit", "project_id=?", (pid,), order=f"at DESC LIMIT {min(max(limit, 1), 1000)}")


class CommentIn(BaseModel):
    text: str = ""
    scene_id: str | None = None
    t: float | None = None
    kind: str = "note"   # 'fix' = "Cần sửa" bấm lúc nghe cả bài
    tag: str | None = None
    area: str | None = None


@app.post("/api/projects/{pid}/comments")
def add_comment(pid: str, body: CommentIn, request: Request):
    from . import auth, review
    review.add_note(pid, body.text, body.scene_id, body.t, body.kind, body.tag, auth.current_user(request), body.area)
    return S.project_state(pid)


class CommentPatch(BaseModel):
    status: str
    resolved_note: str | None = None


@app.patch("/api/comments/{cid}")
def update_comment(cid: str, body: CommentPatch, request: Request):
    from . import auth
    from .db import now
    c = get_db().get("comments", cid)
    if not c:
        raise HTTPException(404, "Không thấy góp ý")
    u = auth.current_user(request)
    vals = {"status": "resolved" if body.status == "resolved" else "open"}
    if vals["status"] == "resolved":
        vals.update(resolved_by=(u["display_name"] if u else None), resolved_at=now())
        if body.resolved_note is not None:
            vals["resolved_note"] = body.resolved_note.strip()[:1000]
    else:
        vals.update(resolved_by=None, resolved_at=None)
    get_db().update("comments", cid, vals)
    return S.project_state(c["project_id"])


class ReviewIn(BaseModel):
    decision: str            # 'approved' | 'needs_fix'
    note: str = ""
    watched: dict | None = None   # {from, to, seconds} — đoạn đã nghe trước khi quyết định


@app.post("/api/projects/{pid}/review")
def save_review(pid: str, body: ReviewIn, request: Request):
    from . import auth, review
    review.save_review(pid, body.decision, body.note, auth.current_user(request), body.watched)
    return S.project_state(pid)


@app.get("/api/projects/{pid}/review")
def get_review(pid: str):
    from . import review
    S.get_project(pid)
    return {"status": review.review_status(pid), "reviews": review.reviews(pid)[:20], "tags": review.FIX_TAGS}


@app.get("/api/projects/{pid}/export/check")
def export_check(pid: str):
    from . import review
    return review.export_check(pid)


@app.get("/api/inbox")
def inbox(request: Request):
    """Việc đang chờ của người đang đăng nhập (trang chủ mở thẳng vào đây)."""
    from . import auth, inbox as inbox_mod
    return inbox_mod.inbox(auth.current_user(request))


# ------------------------------------------------------------------ 1.4 Đợt 2: giao cảnh – nhận clip – trả sửa

@app.get("/api/people")
def people():
    """Danh sách người đang hoạt động để chọn người phụ trách (không cần quyền quản trị)."""
    return [{"id": u["id"], "display_name": u["display_name"], "role": u["role"]}
            for u in get_db().all("users", "active=1", order="display_name")]


@app.get("/api/projects/{pid}/assignments", dependencies=[Depends(_clip_only)])
def assignments_board(pid: str, request: Request):
    from . import assignments, auth
    return assignments.board(pid, auth.current_user(request))


class AssignIn(BaseModel):
    scene_ids: list[str]
    assignee_id: str | None = None
    assignee: str | None = None
    due: str | None = None
    tool: str | None = None
    end_frame: bool = False
    ref_clip: bool = False


@app.post("/api/projects/{pid}/assignments", dependencies=[Depends(_clip_only)])
def assignments_assign(pid: str, body: AssignIn, request: Request):
    from . import assignments, auth
    res = assignments.assign(pid, body.scene_ids, body.assignee_id, body.assignee, body.due or None, body.tool,
                             auth.current_user(request), body.end_frame, body.ref_clip)
    return {**res, "board": assignments.board(pid, auth.current_user(request))}


class AssignPatch(BaseModel):
    expected_rev: int | None = None
    assignee_id: str | None = None
    assignee: str | None = None
    due: str | None = None
    tool: str | None = None


@app.patch("/api/assignments/{aid}", dependencies=[Depends(_clip_only)])
def assignments_patch(aid: str, body: AssignPatch, request: Request):
    from . import assignments, auth
    a = assignments.update(aid, body.model_dump(exclude_unset=True), auth.current_user(request))
    return assignments.board(a["project_id"], auth.current_user(request))


class RevIn(BaseModel):
    expected_rev: int
    accept_source_change: bool = False


@app.post("/api/assignments/{aid}/approve", dependencies=[Depends(_clip_only)])
def assignments_approve(aid: str, body: RevIn, request: Request):
    from . import assignments, auth
    a = assignments.approve(aid, body.expected_rev, auth.current_user(request), body.accept_source_change)
    return assignments.board(a["project_id"], auth.current_user(request))


class ReturnIn(BaseModel):
    expected_rev: int
    reason: str
    note: str = ""
    t: float | None = None
    due: str | None = None


@app.post("/api/assignments/{aid}/return", dependencies=[Depends(_clip_only)])
def assignments_return(aid: str, body: ReturnIn, request: Request):
    from . import assignments, auth
    res = assignments.return_round(aid, body.expected_rev, body.reason, body.note, body.t, body.due or None,
                                   auth.current_user(request))
    pid = res["returned"]["project_id"]
    return {"next": res["next"], "board": assignments.board(pid, auth.current_user(request))}


class CancelIn(BaseModel):
    expected_rev: int | None = None


@app.post("/api/assignments/{aid}/cancel", dependencies=[Depends(_clip_only)])
def assignments_cancel(aid: str, body: CancelIn, request: Request):
    from . import assignments, auth
    a = assignments.cancel(aid, body.expected_rev, auth.current_user(request))
    return assignments.board(a["project_id"], auth.current_user(request))


@app.get("/api/projects/{pid}/assignments/pack", dependencies=[Depends(_clip_only)])
def assignments_pack(pid: str, ids: str = ""):
    """Gói làm chuyển động theo LƯỢT đang giao: mã lượt, ảnh + mốc đúng lúc giao, phiếu việc."""
    from . import assignments, flow_pack
    rounds = assignments.pack_overrides(pid, [x for x in ids.split(",") if x])
    out = flow_pack.build_pack(pid, None, "video", rounds=rounds)
    return FileResponse(out, filename=out.name, media_type="application/zip")


@app.get("/api/projects/{pid}/scenes/{sid}/ticket", dependencies=[Depends(_clip_only)])
def scene_ticket(pid: str, sid: str, tool: str | None = None):
    from . import assignments
    return assignments.scene_ticket(pid, sid, tool)


class TranslateIn(BaseModel):
    scene_ids: list[str] = []
    provider: str | None = None
    idempotency_key: str = Field(min_length=8)


@app.post("/api/projects/{pid}/translate")
def translate_motion(pid: str, body: TranslateIn):
    from . import assignments
    return assignments.request_translate(pid, body.scene_ids, body.provider, body.idempotency_key)


class MotionEnIn(BaseModel):
    subject: str = ""
    environment: str = ""
    camera: str = ""
    action: str = ""
    keep: str = ""


@app.put("/api/projects/{pid}/scenes/{sid}/motion-en")
def set_motion_en(pid: str, sid: str, body: MotionEnIn, request: Request):
    from . import assignments, auth
    assignments.set_translation(pid, sid, body.model_dump(), auth.current_user(request))
    return assignments.scene_ticket(pid, sid)


@app.get("/api/tool-presets")
def tool_presets():
    from . import assignments
    return assignments.presets()


@app.put("/api/tool-presets")
def tool_presets_save(body: dict[str, Any], request: Request):
    from . import assignments, auth
    return assignments.save_preset(body, auth.current_user(request))


# ------------------------------------------------------------------ 1.4 Đợt 3: đo lường sản xuất, chi phí theo lô

@app.get("/api/projects/{pid}/ops")
def project_ops(pid: str):
    from . import ops
    return ops.project_ops(pid)


class CostIn(BaseModel):
    tool: str
    takes: int | None = None
    credits: float | None = None
    amount: float | None = None
    currency: str | None = None
    unit_price: float | None = None
    invoice: str | None = None
    clip_ids: list[str] = []
    note: str = ""


@app.post("/api/projects/{pid}/cost-entries", dependencies=[Depends(_clip_only)])
def add_cost_entry(pid: str, body: CostIn, request: Request):
    from . import auth, ops
    return ops.add_cost_entry(pid, body.model_dump(), auth.current_user(request))


@app.delete("/api/cost-entries/{eid}")
def delete_cost_entry(eid: str):
    from . import ops
    pid = ops.delete_cost_entry(eid)
    return ops.project_ops(pid)


@app.get("/api/reports/costs")
def cost_report(month: str | None = None):
    from . import metrics
    return metrics.cost_report(month)


@app.get("/api/reports/costs.csv")
def cost_report_csv(month: str | None = None):
    from . import metrics
    from fastapi.responses import Response
    return Response(metrics.cost_csv(month), media_type="text/csv; charset=utf-8",
                    headers={"Content-Disposition": f'attachment; filename="chi_phi_{month or "tat_ca"}.csv"'})


# ------------------------------------------------------------------ Google Flow (thủ công)

@app.get("/api/projects/{pid}/flow-pack")
def flow_pack_download(pid: str, scenes: str = "", mode: str = "video"):
    from . import flow_pack
    out = flow_pack.build_pack(pid, [x for x in scenes.split(",") if x] or None, mode)
    return FileResponse(out, filename=out.name, media_type="application/zip")


@app.get("/api/projects/{pid}/flow-board")
def flow_board(pid: str, mode: str = "image"):
    from . import flow_pack
    return flow_pack.board(pid, mode)


@app.get("/api/projects/{pid}/scenes/{sid}/audio-slice")
def scene_audio_slice(pid: str, sid: str, source: str = "mix"):
    """Đoạn nhạc / giọng tách đúng mốc của cảnh (WAV 48 kHz) cho người tự làm chuyển động / hát nhép."""
    from . import flow_pack
    if source not in ("mix", "vocal"):
        raise HTTPException(400, "source phải là mix hoặc vocal")
    s = S.get_scene(pid, sid)
    info = flow_pack.scene_info(pid, sid)
    out = flow_pack.audio_slice(pid, s["start"], s["end"], source)
    name = f"{info.get('take_code') or info['code']}_{'giong' if source == 'vocal' else 'nhac'}.wav"
    return FileResponse(out, filename=name, media_type="audio/wav")


@app.get("/api/projects/{pid}/scenes/{sid}/flow")
def flow_scene(pid: str, sid: str):
    from . import flow_pack
    return flow_pack.scene_info(pid, sid)


# ------------------------------------------------------------------ YouTube

class ThumbIn(BaseModel):
    scene_id: str | None = None
    title: str


@app.post("/api/projects/{pid}/youtube/thumbnail")
def yt_thumbnail(pid: str, body: ThumbIn):
    from . import youtube
    scenes = S.alive_scenes(pid)
    s = next((x for x in scenes if x["id"] == body.scene_id), None) or next((x for x in scenes if x.get("approved_image_id")), None)
    if not s or not s.get("approved_image_id"):
        raise HTTPException(400, "Cần ít nhất một cảnh đã duyệt ảnh")
    im = get_db().get("images", s["approved_image_id"])
    out = storage.project_dir(pid) / "exports" / f"thumbnail_{s['id']}_{abs(hash(body.title)) % 10**8}.jpg"
    youtube.make_thumbnail(storage.abs_path(im["path"]), body.title, out)
    return {"path": storage.rel(out), "url": storage.media_url(storage.rel(out))}


@app.get("/api/projects/{pid}/youtube/defaults")
def yt_defaults(pid: str):
    from . import youtube
    ok, msg = youtube.status()
    return {"configured": ok, "status": msg, "meta": youtube.default_metadata(S.get_project(pid))}


class YoutubeIn(BaseModel):
    export_id: str
    title: str
    description: str = ""
    tags: list[str] = []
    privacy: str = "private"
    thumbnail: str | None = None
    captions: bool = True
    idempotency_key: str


@app.post("/api/projects/{pid}/youtube")
def yt_upload(pid: str, body: YoutubeIn):
    from . import youtube
    S.get_project(pid)
    ok, msg = youtube.status()
    if not ok:
        raise HTTPException(400, msg)
    if body.privacy not in ("private", "unlisted", "public"):
        raise HTTPException(400, "Chế độ hiển thị không hợp lệ")
    ex = get_db().get("exports", body.export_id)
    if not ex or ex["project_id"] != pid:
        raise HTTPException(404, "Không thấy bản xuất của dự án này")
    if body.thumbnail:
        exp_dir = (storage.project_dir(pid) / "exports").resolve()
        th = storage.abs_path(body.thumbnail).resolve()
        if th.parent != exp_dir or not th.name.startswith("thumbnail_") or th.suffix != ".jpg" or not th.exists():
            raise HTTPException(400, "Thumbnail không hợp lệ (hãy tạo lại bằng nút Tạo thumbnail)")
    job, _ = get_manager().create(kind="youtube", idempotency_key=body.idempotency_key, project_id=pid, provider="youtube",
                                  paid=True, request={"export_id": body.export_id, "thumbnail": body.thumbnail,
                                                      "captions": body.captions,
                                                      "meta": {"title": body.title, "description": body.description,
                                                               "tags": body.tags, "privacy": body.privacy}},
                                  message="Đang chờ tải lên YouTube")
    return job


# ------------------------------------------------------------------ dự án

class ProjectIn(BaseModel):
    name: str = ""
    brief: dict = Field(default_factory=dict)


@app.get("/api/projects")
def projects():
    return S.list_projects()


@app.post("/api/projects")
def create_project(body: ProjectIn):
    p = S.create_project(body.name or body.brief.get("title") or "MV mới", body.brief)
    return S.project_state(p["id"])


@app.get("/api/projects/{pid}")
def project(pid: str):
    return S.project_state(pid)


class ProjectPatch(BaseModel):
    name: str | None = None
    brief: dict | None = None
    story: dict | None = None
    bible: dict | None = None
    settings: dict | None = None


@app.patch("/api/projects/{pid}")
def patch_project(pid: str, body: ProjectPatch, request: Request):
    from . import auth
    for k in ("budget", "budget_flow_credits"):
        if body.settings and k in body.settings and auth.enabled():
            u = auth.current_user(request)
            old = (S.get_project(pid).get("settings") or {}).get(k)
            if (not u or u["role"] != "admin") and body.settings[k] != old:
                raise HTTPException(403, "Chỉ quản trị mới được đặt/sửa ngân sách dự án")
    S.update_project(pid, body.model_dump(exclude_none=True))
    return S.project_state(pid)


@app.delete("/api/projects/{pid}")
def delete_project(pid: str):
    S.delete_project(pid)
    return {"ok": True}


@app.get("/api/projects/{pid}/bundle")
def bundle(pid: str, exports: str = "latest"):
    from . import bundle as bundle_mod
    p = S.get_project(pid)
    out = storage.data_dir() / "tmp" / f"{storage.slugify(p['name'])}_{pid}.bokin.zip"
    bundle_mod.export_bundle(pid, out, exports)
    return FileResponse(out, filename=out.name, media_type="application/zip")


@app.post("/api/projects/import")
def import_project(file: UploadFile = File(...)):
    from . import bundle as bundle_mod
    tmp = _tmp_upload(file, 4000)
    try:
        pid = bundle_mod.import_bundle(tmp)
    except (ValueError, KeyError) as e:
        raise HTTPException(400, str(e)) from e
    finally:
        tmp.unlink(missing_ok=True)
    return S.project_state(pid)


# ------------------------------------------------------------------ nhạc & lời

@app.post("/api/projects/{pid}/audio")
def upload_audio(pid: str, file: UploadFile = File(...)):
    tmp = _tmp_upload(file)
    try:
        S.set_audio(pid, tmp, file.filename or "nhac.mp3")
    except S.audio_mod.AudioError as e:
        tmp.unlink(missing_ok=True)
        raise HTTPException(400, str(e)) from e
    return S.project_state(pid)


@app.get("/api/projects/{pid}/audio/peaks")
def peaks(pid: str):
    return S.audio_peaks(pid)


@app.get("/api/projects/{pid}/audio/analysis")
def analysis(pid: str):
    a = S.audio_analysis(pid)
    a.pop("energy", None)
    return a


class LyricsIn(BaseModel):
    raw: str


@app.put("/api/projects/{pid}/lyrics")
def put_lyrics(pid: str, body: LyricsIn):
    S.set_lyrics(pid, body.raw)
    return S.project_state(pid)


@app.post("/api/projects/{pid}/lyrics/file")
def lyrics_file(pid: str, file: UploadFile = File(...)):
    raw = file.file.read()
    for enc in ("utf-8-sig", "utf-16", "cp1258", "latin-1"):
        try:
            text = raw.decode(enc)
            break
        except UnicodeDecodeError:
            continue
    S.set_lyrics(pid, text)
    return S.project_state(pid)


class LinesIn(BaseModel):
    lines: list[dict]


@app.put("/api/projects/{pid}/lyrics/lines")
def put_lines(pid: str, body: LinesIn):
    S.update_lyric_lines(pid, body.lines)
    return S.project_state(pid)


class RedraftIn(BaseModel):
    vocal_start: float | None = None
    vocal_end: float | None = None


@app.post("/api/projects/{pid}/lyrics/redraft")
def redraft(pid: str, body: RedraftIn):
    S.redraft_lyrics(pid, body.vocal_start, body.vocal_end)
    return S.project_state(pid)


@app.get("/api/projects/{pid}/lyrics.lrc")
def lyrics_lrc(pid: str):
    from fastapi.responses import PlainTextResponse
    p = S.get_project(pid)
    return PlainTextResponse(S.lyr.to_lrc(p["lyrics"].get("lines") or [], p["name"]),
                             headers={"Content-Disposition": f"attachment; filename={storage.slugify(p['name'])}.lrc"})


# ------------------------------------------------------------------ kịch bản (AI / mẫu)

class ScriptIn(BaseModel):
    provider: str | None = None
    idempotency_key: str
    n: int = 3
    feedback: str = ""
    scene_ids: list[str] | None = None
    scene_id: str | None = None


@app.post("/api/projects/{pid}/script/{kind}")
def script_job(pid: str, kind: str, body: ScriptIn):
    if kind not in ("story", "bible", "scenes", "image_prompt", "arc"):
        raise HTTPException(404, "Không có tác vụ này")
    job = S.request_script(pid, kind, body.provider, body.idempotency_key, n=body.n, feedback=body.feedback,
                           scene_ids=body.scene_ids, scene_id=body.scene_id)
    return job


# ------------------------------------------------------------------ 1.4: bộ ảnh chuẩn, thử 3 cảnh, diễn biến cảm xúc

class LookIn(BaseModel):
    front_ref_id: str | None = None
    side_ref_id: str | None = None
    costumes: dict[str, dict] | None = None
    base_location: dict | None = None


@app.post("/api/projects/{pid}/singer/look")
def singer_look(pid: str, body: LookIn):
    from . import look
    return look.set_look(pid, body.model_dump(exclude_unset=True))


class TrialIn(BaseModel):
    action: str                       # pick | dat | chua_dat | bo_qua | reset
    scene_ids: list[str] | None = None
    note: str = ""


@app.post("/api/projects/{pid}/image-trial")
def image_trial(pid: str, body: TrialIn, request: Request):
    from . import auth, look
    return look.set_trial(pid, body.action, auth.current_user(request), body.scene_ids, body.note)


class ArcIn(BaseModel):
    items: list[dict]


@app.put("/api/projects/{pid}/arc")
def save_arc(pid: str, body: ArcIn, request: Request):
    from . import auth, look
    u = auth.current_user(request)
    return look.save_arc(pid, body.items, "user", (u or {}).get("display_name") or "người dựng")


@app.post("/api/projects/{pid}/arc/template")
def arc_template(pid: str):
    """Diễn biến cảm xúc dựng sẵn theo tên đoạn (không dùng AI) — điểm xuất phát để sửa tay."""
    from . import look
    return look.save_arc(pid, look.arc_template(pid), "template", "mẫu theo đoạn")


class ChooseIn(BaseModel):
    option_id: str | None = None
    custom: dict | None = None


@app.post("/api/projects/{pid}/story/choose")
def choose_story(pid: str, body: ChooseIn):
    S.choose_story(pid, body.option_id, body.custom)
    return S.project_state(pid)


@app.post("/api/projects/{pid}/refs")
def add_ref(pid: str, file: UploadFile = File(...), entity_type: str = Form("character"), entity_key: str = Form(...),
            label: str = Form("")):
    tmp = _tmp_upload(file, 50)
    S.add_ref(pid, tmp, file.filename or "ref.png", entity_type, entity_key, label)
    return S.project_state(pid)


@app.delete("/api/projects/{pid}/refs/{rid}")
def del_ref(pid: str, rid: str):
    S.delete_ref(pid, rid)
    return S.project_state(pid)


# ------------------------------------------------------------------ cảnh

class SegmentIn(BaseModel):
    count: int | None = None
    replace: bool = True


@app.post("/api/projects/{pid}/scenes/segment")
def segment(pid: str, body: SegmentIn):
    S.segment_song(pid, body.count, body.replace)
    return S.project_state(pid)


class DraftScenesIn(BaseModel):
    count: int = 6
    planned: float = 5.0


@app.post("/api/projects/{pid}/scenes/draft")
def draft_scenes(pid: str, body: DraftScenesIn):
    S.create_draft_scenes(pid, body.count, body.planned)
    return S.project_state(pid)


@app.post("/api/projects/{pid}/scenes/fit-audio")
def fit_audio(pid: str):
    S.fit_scenes_to_audio(pid)
    return S.project_state(pid)


class AddSceneIn(BaseModel):
    after_id: str | None = None


@app.post("/api/projects/{pid}/scenes")
def add_scene(pid: str, body: AddSceneIn):
    S.add_scene(pid, body.after_id)
    return S.project_state(pid)


class ScenePatch(BaseModel):
    label: str | None = None
    data: dict[str, Any] | None = None


@app.patch("/api/projects/{pid}/scenes/{sid}")
def patch_scene(pid: str, sid: str, body: ScenePatch):
    S.update_scene(pid, sid, body.model_dump(exclude_none=True))
    return S.project_state(pid)


@app.post("/api/projects/{pid}/scenes/{sid}/choose")
def choose_option(pid: str, sid: str, body: ChooseIn):
    S.choose_option(pid, sid, body.option_id, body.custom)
    return S.project_state(pid)


@app.post("/api/projects/{pid}/scenes/{sid}/compose-prompt")
def compose_prompt(pid: str, sid: str):
    S.compose_prompt_now(pid, sid)
    return S.project_state(pid)


class CutIn(BaseModel):
    end: float


@app.post("/api/projects/{pid}/scenes/{sid}/cut")
def cut(pid: str, sid: str, body: CutIn):
    S.set_cut(pid, sid, body.end)
    return S.project_state(pid)


class SplitIn(BaseModel):
    t: float | None = None


@app.post("/api/projects/{pid}/scenes/{sid}/split")
def split(pid: str, sid: str, body: SplitIn):
    S.split_scene(pid, sid, body.t)
    return S.project_state(pid)


@app.post("/api/projects/{pid}/scenes/{sid}/merge-next")
def merge(pid: str, sid: str):
    S.merge_next(pid, sid)
    return S.project_state(pid)


@app.delete("/api/projects/{pid}/scenes/{sid}")
def delete_scene(pid: str, sid: str):
    S.delete_scene(pid, sid)
    return S.project_state(pid)


class OrderIn(BaseModel):
    order: list[str]


@app.post("/api/projects/{pid}/scenes/reorder")
def reorder(pid: str, body: OrderIn):
    S.reorder_scenes(pid, body.order)
    return S.project_state(pid)


# ------------------------------------------------------------------ ảnh

class ImageGenIn(BaseModel):
    provider: str | None = None
    count: int = 1
    idempotency_key: str
    prompt: str | None = None
    seed: int | None = None
    ref_ids: list[str] | None = None


@app.post("/api/projects/{pid}/scenes/{sid}/images/generate")
def gen_images(pid: str, sid: str, body: ImageGenIn):
    jobs = S.request_images(pid, sid, body.provider, body.count, body.idempotency_key, body.prompt, body.seed, body.ref_ids)
    return {"jobs": jobs}


@app.post("/api/projects/{pid}/scenes/{sid}/images/upload")
def upload_image(pid: str, sid: str, file: UploadFile = File(...), origin: str | None = Form(None)):
    tmp = _tmp_upload(file, 50)
    S.upload_image(pid, sid, tmp, file.filename or "anh.png", origin)
    return S.project_state(pid)


@app.post("/api/projects/{pid}/scenes/{sid}/images/{iid}/approve")
def approve_image(pid: str, sid: str, iid: str, expected: str | None = None):
    """expected: ảnh duyệt mà người dùng đang thấy ('' = chưa có) — khác hiện tại thì báo 409."""
    S.approve_image(pid, sid, iid, expected)
    return S.project_state(pid)


@app.post("/api/projects/{pid}/scenes/{sid}/unlock")
def unlock(pid: str, sid: str):
    S.unlock_image(pid, sid)
    return S.project_state(pid)


# ------------------------------------------------------------------ chuyển động

class MotionIn(BaseModel):
    scene_ids: list[str]
    provider: str | None = None
    variants: int = 1
    idempotency_key: str | None = None


@app.post("/api/projects/{pid}/motion/estimate")
def motion_estimate(pid: str, body: MotionIn):
    return S.motion_plan(pid, body.scene_ids, body.provider, body.variants)


@app.post("/api/projects/{pid}/motion/generate")
def motion_generate(pid: str, body: MotionIn):
    if not body.idempotency_key:
        raise HTTPException(400, "Thiếu idempotency_key")
    jobs = S.request_motion(pid, body.scene_ids, body.provider, body.variants, body.idempotency_key)
    return {"jobs": jobs}


@app.post("/api/projects/{pid}/scenes/{sid}/clips/upload", dependencies=[Depends(_clip_only)])
def upload_clip(pid: str, sid: str, file: UploadFile = File(...), image_id: str | None = Form(None),
                origin: str | None = Form(None)):
    tmp = _tmp_upload(file, 2000)
    S.upload_clip(pid, sid, tmp, file.filename or "clip.mp4", image_id, origin)
    return S.project_state(pid)


class ApproveClipIn(BaseModel):
    clip_id: str | None = None
    expected: str | None = None   # clip đang được chọn mà người dùng thấy ('' = chưa có)


@app.post("/api/projects/{pid}/scenes/{sid}/clips/approve", dependencies=[Depends(_clip_only)])
def approve_clip(pid: str, sid: str, body: ApproveClipIn):
    S.approve_clip(pid, sid, body.clip_id, body.expected)
    return S.project_state(pid)


# ------------------------------------------------------------------ chế độ một ca sĩ hát nhép

class SingerIn(BaseModel):
    name: str | None = None
    locked: bool | None = None
    master_ref_id: str | None = None


@app.post("/api/projects/{pid}/singer")
def singer(pid: str, body: SingerIn):
    S.set_singer(pid, body.model_dump(exclude_unset=True))
    return S.project_state(pid)


@app.post("/api/projects/{pid}/audio/vocal/check", dependencies=[Depends(_clip_only)])
def vocal_check(pid: str):
    S.vocal_check(pid)
    return S.project_state(pid)


@app.post("/api/projects/{pid}/audio/vocal/fix", dependencies=[Depends(_clip_only)])
def vocal_fix(pid: str):
    S.vocal_fix(pid)
    return S.project_state(pid)


@app.post("/api/projects/{pid}/audio/voice")
def voice_analysis(pid: str):
    S.analyze_voice(pid)
    return S.project_state(pid)


@app.post("/api/projects/{pid}/lyrics/snap-voice")
def snap_voice(pid: str):
    S.snap_lyrics_to_voice(pid)
    return S.project_state(pid)


@app.post("/api/projects/{pid}/sections")
def sections(pid: str):
    S.apply_sections(pid)
    return S.project_state(pid)


class SplitPauseIn(BaseModel):
    max_len: float | None = None


class ClipLipsyncIn(BaseModel):
    provider: str | None = None
    idempotency_key: str


@app.post("/api/projects/{pid}/scenes/{sid}/clips/{cid}/lipsync", dependencies=[Depends(_clip_only)])
def clip_lipsync(pid: str, sid: str, cid: str, body: ClipLipsyncIn):
    return S.request_lipsync_on_clip(pid, sid, cid, body.provider, body.idempotency_key)


class KeyIn(BaseModel):
    idempotency_key: str


@app.post("/api/projects/{pid}/scenes/{sid}/lipsync/check", dependencies=[Depends(_clip_only)])
def lipsync_check_scene(pid: str, sid: str, body: KeyIn):
    return S.request_lipsync_check(pid, sid, body.idempotency_key)


@app.post("/api/projects/{pid}/lipsync/drift", dependencies=[Depends(_clip_only)])
def lipsync_drift(pid: str, body: KeyIn):
    return S.request_lipsync_drift(pid, body.idempotency_key)


@app.post("/api/projects/{pid}/scenes/{sid}/split-pause", dependencies=[Depends(_clip_only)])
def split_pause(pid: str, sid: str, body: SplitPauseIn):
    S.split_at_pause(pid, sid, body.max_len)
    return S.project_state(pid)


@app.post("/api/projects/{pid}/scenes/{sid}/trim-to-clip", dependencies=[Depends(_clip_only)])
def trim_to_clip(pid: str, sid: str):
    S.trim_scene_to_clip(pid, sid)
    return S.project_state(pid)


# ------------------------------------------------------------------ xuất

class ExportIn(BaseModel):
    kind: str
    idempotency_key: str
    aspect: str = "16:9"
    karaoke: bool | None = None
    temp_ack: list[str] | None = None   # cảnh ảnh tạm (thiếu clip) người dựng đã đồng ý xuất bản chính


@app.post("/api/projects/{pid}/export")
def export(pid: str, body: ExportIn, request: Request):
    from . import auth
    u = auth.current_user(request)
    return S.request_export(pid, body.kind, body.idempotency_key, body.aspect, body.karaoke, body.temp_ack,
                            u["display_name"] if u else None)


@app.get("/api/projects/{pid}/export/plan")
def export_plan(pid: str, kind: str = "final", aspect: str = "16:9"):
    _, snapshot, _, meta = S.build_export_plan(pid, kind, aspect)
    return {"snapshot": snapshot, "warnings": meta["warnings"], "duration": meta["duration"], "size": [meta["cfg"]["width"], meta["cfg"]["height"]]}


class ExtendIn(BaseModel):
    provider: str | None = None
    idempotency_key: str


@app.post("/api/projects/{pid}/scenes/{sid}/clips/{cid}/extend", dependencies=[Depends(_clip_only)])
def extend_clip(pid: str, sid: str, cid: str, body: ExtendIn):
    return S.request_extension(pid, sid, cid, body.provider, body.idempotency_key)


@app.post("/api/projects/{pid}/audio/vocal", dependencies=[Depends(_clip_only)])
def upload_vocal(pid: str, file: UploadFile = File(...)):
    tmp = _tmp_upload(file)
    try:
        S.set_vocal(pid, tmp, file.filename or "giong_hat.wav")
    finally:
        tmp.unlink(missing_ok=True)
    return S.project_state(pid)


class AlignIn(BaseModel):
    idempotency_key: str


@app.post("/api/projects/{pid}/lyrics/align")
def align_lyrics(pid: str, body: AlignIn):
    """Căn lời tự động tới từng chữ bằng ElevenLabs (tính phí, cần quyền speech/alignment)."""
    S.get_project(pid)
    job, _ = get_manager().create(kind="lyrics_align", idempotency_key=body.idempotency_key, project_id=pid,
                                  provider="elevenlabs", paid=True, request={}, message="Đang chờ căn lời")
    return job


# ------------------------------------------------------------------ tác vụ

@app.get("/api/projects/{pid}/jobs")
def project_jobs(pid: str, active: bool = False):
    if active:
        return get_db().all("jobs", "project_id=? AND status IN ('queued','submitting','submitted','running','downloading','unknown')",
                            (pid,), order="created_at")
    return get_db().all("jobs", "project_id=?", (pid,), order="created_at DESC LIMIT 100")


@app.get("/api/jobs/{jid}")
def job(jid: str):
    j = get_db().get("jobs", jid)
    if not j:
        raise HTTPException(404, "Không tìm thấy tác vụ")
    return {**j, "label": status_label(j)}


@app.post("/api/jobs/{jid}/cancel")
def cancel_job(jid: str):
    return get_manager().cancel(jid)


@app.post("/api/jobs/{jid}/check")
def check_job(jid: str):
    """Kiểm tra trạng thái ở dịch vụ trước khi gửi lại (dùng cho job 'unknown')."""
    m = get_manager()
    j = get_db().get("jobs", jid)
    if not j:
        raise HTTPException(404, "Không tìm thấy tác vụ")
    service = {"image": "image", "video": "video"}.get(j["kind"])
    if j["status"] != "unknown" or not service:
        return {"job": j, "found": None, "message": "Tác vụ không ở trạng thái chưa rõ."}
    prov = get_provider(service, j["provider"])
    found = prov.find(j["id"], j)
    if found:
        return {"job": _attach(m, jid, found), "found": True,
                "message": f"Dịch vụ đã nhận yêu cầu (mã {found}). Đang theo dõi tiếp, không gửi lại."}
    msg = "Dịch vụ không có yêu cầu này. Có thể gửi lại an toàn."
    return {"job": m.mark_unknown_resolved(jid, msg, error="not_found_at_provider"), "found": False, "message": msg}


def _attach(m, jid: str, pj: str) -> dict:
    try:
        return m.attach_provider_job(jid, pj)
    except KeyError:
        raise HTTPException(404, "Không tìm thấy tác vụ")
    except JobStateError as e:
        raise HTTPException(409, str(e))


class AttachIn(BaseModel):
    provider_job_id: str


@app.post("/api/jobs/{jid}/attach")
def attach_job(jid: str, body: AttachIn):
    """Việc 'Chờ đối soát': người dựng tìm thấy kết quả ở dịch vụ -> gắn mã đó, app theo dõi/tải về, KHÔNG tạo thêm."""
    j = get_db().get("jobs", jid)
    if not j:
        raise HTTPException(404, "Không tìm thấy tác vụ")
    if j["status"] not in ("unknown", "failed"):
        raise HTTPException(400, "Chỉ gắn kết quả cho việc đang chờ đối soát hoặc đã lỗi.")
    pj = body.provider_job_id.strip()
    if not pj:
        raise HTTPException(400, "Thiếu mã yêu cầu ở dịch vụ")
    return _attach(get_manager(), jid, pj)


class ResolveIn(BaseModel):
    note: str = ""


@app.post("/api/jobs/{jid}/resolve")
def resolve_job(jid: str, body: ResolveIn):
    """Việc 'Chờ đối soát': người dựng xác nhận dịch vụ KHÔNG có kết quả -> đóng việc (không tạo lượt mới)."""
    j = get_db().get("jobs", jid)
    if not j:
        raise HTTPException(404, "Không tìm thấy tác vụ")
    if j["status"] != "unknown":
        raise HTTPException(409, "Tác vụ không ở trạng thái chờ đối soát.")
    return get_manager().mark_unknown_resolved(jid, body.note or "Người dựng đã đối soát: dịch vụ không có kết quả")


class RetryIn(BaseModel):
    idempotency_key: str
    confirm: bool = False   # bắt buộc với việc 'Chờ đối soát': người dựng chấp nhận có thể trả phí hai lần


@app.post("/api/jobs/{jid}/retry")
def retry_job(jid: str, body: RetryIn):
    """Gửi lại một tác vụ lỗi/hủy dưới dạng tác vụ MỚI (người dùng chủ động bấm). Việc 'Chờ đối soát' cần confirm."""
    try:
        new, _ = get_manager().retry_as_new(jid, body.idempotency_key, confirm_new_generation=body.confirm)
    except KeyError:
        raise HTTPException(404, "Không tìm thấy tác vụ")
    except JobStateError as e:
        raise HTTPException(409, str(e))
    return new


# ------------------------------------------------------------------ kiểm tra chất lượng & thư viện

class QaIn(BaseModel):
    idempotency_key: str


@app.post("/api/projects/{pid}/qa")
def run_qa(pid: str, body: QaIn):
    S.get_project(pid)
    job, _ = get_manager().create(kind="qa", idempotency_key=body.idempotency_key, project_id=pid, provider="qa",
                                  request={}, message="Đang chờ kiểm tra chất lượng")
    return job


@app.get("/api/library")
def library_list():
    from . import library
    return {"items": library.list_items(), "styles": library.STYLE_PRESETS}


class LibSaveIn(BaseModel):
    kind: str
    key: str


@app.post("/api/projects/{pid}/library/save")
def library_save(pid: str, body: LibSaveIn):
    from . import library
    return library.save_entity(pid, body.kind, body.key)


class LibUseIn(BaseModel):
    item_id: str


@app.post("/api/projects/{pid}/library/use")
def library_use(pid: str, body: LibUseIn):
    from . import library
    library.use_item(pid, body.item_id)
    return S.project_state(pid)


@app.delete("/api/library/{item_id}")
def library_delete(item_id: str):
    from . import library
    library.delete_item(item_id)
    return {"ok": True}


class StyleIn(BaseModel):
    preset_id: str


@app.post("/api/projects/{pid}/style")
def apply_style(pid: str, body: StyleIn):
    from . import library
    library.apply_style(pid, body.preset_id)
    return S.project_state(pid)


# ------------------------------------------------------------------ số liệu thí điểm

@app.get("/api/projects/{pid}/metrics")
def project_metrics(pid: str):
    from . import metrics
    S.get_project(pid)
    return metrics.project_metrics(pid)


@app.get("/api/metrics")
def all_metrics():
    from . import metrics
    return metrics.all_metrics()


@app.get("/api/projects/{pid}/pilot")
def pilot(pid: str):
    from . import metrics
    S.get_project(pid)
    return metrics.pilot_report(pid)


@app.get("/api/budget/monthly")
def monthly_budget():
    from . import metrics
    return metrics.monthly_plan()


@app.get("/api/metrics.csv")
def metrics_csv():
    from fastapi.responses import Response
    from . import metrics
    return Response(metrics.metrics_csv(), media_type="text/csv; charset=utf-8",
                    headers={"Content-Disposition": "attachment; filename=bokin_so_lieu.csv"})


# ------------------------------------------------------------------ media & giao diện

@app.get("/media/{path:path}")
def media(path: str):
    base = storage.data_dir().resolve()
    p = (base / path).resolve()
    if base not in p.parents or not p.is_file():
        raise HTTPException(404, "Không có tệp")
    return FileResponse(p)


@app.get("/download/{path:path}")
def download(path: str):
    base = storage.data_dir().resolve()
    p = (base / path).resolve()
    if base not in p.parents or not p.is_file():
        raise HTTPException(404, "Không có tệp")
    return FileResponse(p, filename=p.name)


DIST = REPO_ROOT / "frontend" / "dist"
if DIST.exists():
    app.mount("/assets", StaticFiles(directory=DIST / "assets"), name="assets")


@app.get("/{full:path}")
def spa(full: str):
    if full.startswith(("api/", "media/")):
        raise HTTPException(404)
    f = DIST / full
    if full and f.is_file():
        return FileResponse(f)
    idx = DIST / "index.html"
    if idx.exists():
        return FileResponse(idx)
    return JSONResponse({"detail": "Chưa build giao diện. Chạy: cd frontend && npm install && npm run build"}, status_code=503)


def main():
    import uvicorn
    s = get_settings()
    uvicorn.run("bokin.main:app", host=s.get("server", "host"), port=int(s.get("server", "port")), log_level="info")


if __name__ == "__main__":
    main()

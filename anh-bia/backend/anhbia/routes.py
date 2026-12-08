"""API Ảnh bìa YouTube. Logic ở thumbnails.py (+ ai.py cho "Claude đề xuất").

Mọi route đi qua middleware đăng nhập (auth.py): người duyệt chỉ xem; danh mục chữ và logo kênh chỉ quản trị sửa.

- GET    /api/thumbnails                        {items (mới sửa trước), trash: số ảnh bìa trong thùng rác, trash_days}
- POST   /api/thumbnails                        multipart: file, name?, singer?, composer?          -> bản ghi
                                               (name / singer / composer thành gợi ý chữ "hints")
- GET    /api/thumbnails/catalog                {songs: [{title, composer}], singers: [], composers: []}
- PUT    /api/thumbnails/catalog                (quản trị) cùng dạng
- GET    /api/thumbnails/brand                  {logo_url}
- POST   /api/thumbnails/brand/logo             (quản trị) multipart: file
- DELETE /api/thumbnails/brand/logo             (quản trị)
- GET    /api/thumbnails/youtube-status         {configured, status}
- GET    /api/thumbnails/ai-status              {configured, status, model, key_source}   (Claude đề xuất)
- PUT    /api/thumbnails/ai-key                 (quản trị) JSON {key} -> lưu khóa Claude API ở máy chủ ("" = xóa); trả ai-status
- GET    /api/thumbnails/segment-status         {enabled, auto, model, label, downloaded, ready, status}   (tách nền)
- GET    /api/thumbnails/{id}                   bản ghi
- PUT    /api/thumbnails/{id}                   JSON {name?, design?, hints?, base_rev?}             -> bản ghi
                                               (409 nếu base_rev cũ; hints {title?, singer?, composer?} gộp vào gợi ý
                                               có sẵn, chuỗi rỗng = xóa; chỉ đổi hints thì không tăng rev)
- DELETE /api/thumbnails/{id}                   chuyển vào thùng rác (giữ [trash] days ngày, rồi tự xóa hẳn)
- GET    /api/thumbnails/trash                  {items: [{id, name, background_url, deleted_at, deleted_by, purge_at}], days}
- POST   /api/thumbnails/{id}/restore           lấy lại từ thùng rác                                 -> bản ghi
- DELETE /api/thumbnails/{id}/purge             (quản trị) xóa hẳn một ảnh bìa trong thùng rác
- DELETE /api/thumbnails/trash                  (quản trị) dọn sạch thùng rác
- POST   /api/thumbnails/{id}/background        multipart: file, base_rev? (409 nếu cũ)              -> bản ghi
- POST   /api/thumbnails/{id}/export            multipart: file (JPG trình duyệt xuất, ≤ 2 MB), design? (chuỗi JSON),
                                               base_rev? (409 nếu cũ), keep_design? ("1": chỉ lưu design vào phiên bản,
                                               không đổi thiết kế đang dùng — dùng cho "Xuất 3 tông màu")
- GET    /api/thumbnails/{id}/versions/{n}/download   tải về với tên tệp chuẩn
- POST   /api/thumbnails/{id}/duplicate         JSON {name?}
- POST   /api/thumbnails/{id}/youtube           JSON {video, version?}      -> đặt ảnh bìa cho video có sẵn
- POST   /api/thumbnails/{id}/cutout            tách nền ca sĩ lại (chạy ở luồng nền; theo dõi bằng GET bản ghi, mục cutout)
- POST   /api/thumbnails/{id}/backdrop          multipart: file, base_rev?  -> "nền mới" để ghép ca sĩ lên
- DELETE /api/thumbnails/{id}/backdrop?base_rev=  bỏ nền mới
- POST   /api/thumbnails/{id}/suggest           JSON {note?} -> Claude xem ảnh nền, trả 3 phương án bố cục chữ + lời khuyên
                                               ảnh nền (lưu ở bản ghi, mục "ai"; không đổi thiết kế)

Bản ghi: {id, name, background: {url, width, height} | null, faces: [{x, y, w, h, score}], design, hints, rev,
versions: [{n, url, download_url, filename, width, height, bytes, created_at, created_by}], youtube: [], ai: {},
cutout: {status: pending|running|done|error, url (mask.png), width, height, bbox, area, model, seconds, error, at} | {},
backdrop: {url, width, height} | null, created_at, updated_at, created_by}
"""
from __future__ import annotations

import json
from typing import Any

from fastapi import APIRouter, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from . import ai, auth, segment, youtube
from . import thumbnails as T
from .errors import BadRequest

router = APIRouter(prefix="/api/thumbnails", tags=["thumbnails"])

MAX_BACKGROUND_MB = 30
MAX_LOGO_MB = 10


def _read(f: UploadFile, max_bytes: int, too_big: str) -> bytes:
    buf = bytearray()
    while chunk := f.file.read(1024 * 1024):
        buf += chunk
        if len(buf) > max_bytes:
            raise HTTPException(413, too_big)
    if not buf:
        raise HTTPException(400, "Tệp rỗng")
    return bytes(buf)


def _read_background(f: UploadFile) -> bytes:
    return _read(f, MAX_BACKGROUND_MB * 1024 * 1024, f"Ảnh nền quá lớn (giới hạn {MAX_BACKGROUND_MB} MB)")


# ------------------------------------------------------------------ danh sách / tạo

@router.get("")
def list_thumbnails():
    return {"items": T.list_items(), "trash": T.trash_count(), "trash_days": T.trash_days()}


@router.get("/trash")
def list_trash():
    return {"items": T.list_trash(), "days": T.trash_days()}


@router.delete("/trash")
def empty_trash(request: Request):
    """(quản trị) Dọn sạch thùng rác: xóa hẳn mọi ảnh bìa trong đó."""
    auth.require_admin(request)
    return {"purged": T.purge_expired(all_items=True)}


@router.post("/{tid}/restore")
def restore_thumbnail(tid: str):
    return T.record(T.restore(tid))


@router.delete("/{tid}/purge")
def purge_thumbnail(tid: str, request: Request):
    """(quản trị) Xóa hẳn một ảnh bìa trong thùng rác."""
    auth.require_admin(request)
    T.purge(tid)
    return {"ok": True}


@router.post("")
def create_thumbnail(request: Request, file: UploadFile = File(...), name: str | None = Form(None),
                     singer: str | None = Form(None), composer: str | None = Form(None)):
    data = _read_background(file)
    return T.record(T.create(data, file.filename, name, singer, composer, auth.username(request)))


# ------------------------------------------------------------------ danh mục chữ, logo, trạng thái (đặt TRƯỚC /{tid})

@router.get("/catalog")
def get_catalog():
    return T.get_catalog()


@router.put("/catalog")
def put_catalog(body: dict[str, Any], request: Request):
    auth.require_admin(request)
    return T.save_catalog(body)


@router.get("/brand")
def get_brand():
    return T.brand()


@router.post("/brand/logo")
def post_logo(request: Request, file: UploadFile = File(...)):
    auth.require_admin(request)
    return T.save_logo(_read(file, MAX_LOGO_MB * 1024 * 1024, f"Logo quá lớn (giới hạn {MAX_LOGO_MB} MB)"))


@router.delete("/brand/logo")
def delete_logo(request: Request):
    auth.require_admin(request)
    return T.delete_logo()


@router.get("/youtube-status")
def youtube_status():
    ok, msg = youtube.status()
    return {"configured": ok, "status": msg}


@router.get("/ai-status")
def ai_status():
    return ai.status()


class AiKeyIn(BaseModel):
    key: str = Field("", max_length=400)


@router.put("/ai-key")
def put_ai_key(body: AiKeyIn, request: Request):
    auth.require_admin(request)
    return ai.save_key(body.key)


@router.get("/segment-status")
def segment_status():
    return segment.status()


# ------------------------------------------------------------------ một ảnh bìa

@router.get("/{tid}")
def get_thumbnail(tid: str):
    return T.record(T.get_row(tid))


class HintsIn(BaseModel):
    title: str | None = Field(None, max_length=1000)
    singer: str | None = Field(None, max_length=1000)
    composer: str | None = Field(None, max_length=1000)


class ThumbPatch(BaseModel):
    name: str | None = Field(None, max_length=200)
    design: dict[str, Any] | None = None
    hints: HintsIn | None = None
    base_rev: int | None = None


@router.put("/{tid}")
def put_thumbnail(tid: str, body: ThumbPatch):
    patch: dict = {"name": body.name, "base_rev": body.base_rev}
    if "design" in body.model_fields_set:  # gửi "design": null = xóa thiết kế; không gửi = giữ nguyên
        patch["design"] = body.design
    if body.hints is not None:  # chỉ các khóa đã gửi (gửi "" hoặc null = xóa khóa đó)
        patch["hints"] = body.hints.model_dump(exclude_unset=True)
    return T.record(T.update(tid, patch))


@router.delete("/{tid}")
def delete_thumbnail(tid: str, request: Request):
    T.delete(tid, auth.username(request))
    return {"ok": True}


@router.post("/{tid}/background")
def replace_background(tid: str, file: UploadFile = File(...), base_rev: int | None = Form(None)):
    T.get_row(tid)
    return T.record(T.replace_background(tid, _read_background(file), base_rev))


@router.post("/{tid}/export")
def export_version(tid: str, request: Request, file: UploadFile = File(...), design: str | None = Form(None),
                   base_rev: int | None = Form(None), keep_design: str | None = Form(None)):
    T.get_row(tid)
    data = _read(file, T.MAX_EXPORT_BYTES, "Ảnh xuất vượt 2 MB — YouTube không nhận")
    parsed = None
    has_design = bool(design and design.strip())
    if has_design:
        try:
            parsed = json.loads(design)
        except ValueError as e:
            raise BadRequest("Thiết kế gửi kèm không đọc được (JSON lỗi)") from e
    version, row = T.add_version(tid, data, parsed, auth.username(request), has_design, base_rev=base_rev,
                                 set_design=keep_design not in ("1", "true"))
    return {"version": version, "thumbnail": T.record(row)}


@router.get("/{tid}/versions/{n}/download")
def download_version(tid: str, n: int):
    path, filename = T.version_file(tid, n)
    return FileResponse(path, filename=filename, media_type="image/jpeg")


class DuplicateIn(BaseModel):
    name: str | None = Field(None, max_length=200)


@router.post("/{tid}/duplicate")
def duplicate(tid: str, request: Request, body: DuplicateIn | None = None):
    return T.record(T.duplicate(tid, body.name if body else None, auth.username(request)))


class YoutubeSetIn(BaseModel):
    video: str = Field(..., max_length=500)
    version: int | None = None


@router.post("/{tid}/youtube")
def set_youtube(tid: str, body: YoutubeSetIn, request: Request):
    return T.set_youtube_thumbnail(tid, body.video, body.version, auth.username(request))


@router.post("/{tid}/cutout")
def cutout(tid: str):
    return T.record(segment.schedule(tid, keep=True))


@router.post("/{tid}/backdrop")
def set_backdrop(tid: str, file: UploadFile = File(...), base_rev: int | None = Form(None)):
    T.get_row(tid)
    return T.record(T.set_backdrop(tid, _read_background(file), base_rev))


@router.delete("/{tid}/backdrop")
def delete_backdrop(tid: str, base_rev: int | None = None):
    return T.record(T.delete_backdrop(tid, base_rev))


class SuggestIn(BaseModel):
    note: str | None = Field(None, max_length=500)


@router.post("/{tid}/suggest")
def suggest(tid: str, request: Request, body: SuggestIn | None = None):
    return ai.suggest(tid, body.note if body else None, auth.username(request))

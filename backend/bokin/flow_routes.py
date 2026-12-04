"""API nhập tệp làm bằng Google Flow thủ công: đọc mã take, so khung hình để gợi ý cảnh, nhập + ghi mã take.

Gắn vào app: app.include_router(flow_routes.router) (đi qua middleware đăng nhập /api/* như mọi route khác).
- POST /api/projects/{pid}/flow/match   JSON {"mode": "image"|"video", "files": [{"name": "..."}]}
- POST /api/projects/{pid}/flow/rank    multipart: file (khung hình jpeg/png/webp), scene_ids (tùy chọn)
- POST /api/projects/{pid}/flow/import  multipart: file, scene_id, mode, image_id?, take_code?
"""
from __future__ import annotations

import tempfile
from pathlib import Path
from typing import Literal

from fastapi import APIRouter, File, Form, HTTPException, Request, UploadFile
from pydantic import BaseModel, Field

from . import flow_pack
from . import service as S
from . import auth as _auth
from . import storage

router = APIRouter(prefix="/api/projects/{pid}/flow", tags=["google-flow"])

MAX_MB = {"frame": 25, "image": 50, "video": 2000}


def _save_upload(f: UploadFile, max_mb: int) -> Path:
    tmpdir = storage.data_dir() / "tmp"
    tmpdir.mkdir(parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(dir=tmpdir, suffix=Path(f.filename or "").suffix.lower())
    size = 0
    with open(fd, "wb") as out:
        while chunk := f.file.read(1024 * 1024):
            size += len(chunk)
            if size > max_mb * 1024 * 1024:
                out.close()
                Path(name).unlink(missing_ok=True)
                raise HTTPException(413, f"Tệp quá lớn (giới hạn {max_mb} MB)")
            out.write(chunk)
    return Path(name)


class MatchFileIn(BaseModel):
    name: str = Field(..., max_length=500)
    size: int | None = None


class MatchIn(BaseModel):
    mode: Literal["image", "video"] = "video"
    files: list[MatchFileIn] = Field(default_factory=list, max_length=500)


@router.post("/match")
def flow_match(pid: str, body: MatchIn):
    """Đọc mã take trong tên tệp: dự án/cảnh/phiên bản ảnh/số take + trạng thái
    (ok | anh_cu | sai_du_an | khong_ro | nhieu_kha_nang | khong_khop) và các cảnh ứng viên."""
    return flow_pack.match(pid, body.mode, [f.name for f in body.files])


def _ids(raw: list[str] | None) -> list[str] | None:
    ids = [x.strip() for v in (raw or []) for x in str(v).split(",") if x.strip()]
    return ids or None


@router.post("/rank")
def flow_rank(pid: str, file: UploadFile = File(...), scene_ids: list[str] | None = Form(None)):
    """Xếp cảnh theo độ giống giữa khung hình đầu (ảnh tải lên) và ảnh của từng cảnh. Chỉ là gợi ý."""
    S.get_project(pid)
    tmp = _save_upload(file, MAX_MB["frame"])
    try:
        return flow_pack.rank(pid, tmp, _ids(scene_ids))
    finally:
        tmp.unlink(missing_ok=True)


@router.post("/import")
def flow_import(pid: str, request: Request, file: UploadFile = File(...), scene_id: str = Form(...),
                mode: Literal["image", "video"] = Form("video"), image_id: str | None = Form(None),
                take_code: str | None = Form(None), tool: str | None = Form(None), lipsync: bool | None = Form(None)):
    """Nhập tệp tải từ Flow vào cảnh (nguồn Google Flow), gắn đúng ảnh khung đầu, ghi mã take.
    Trả trạng thái dự án (như các route tải lên khác) + "flow_import" (mã take, cảnh báo)."""
    S.get_scene(pid, scene_id)
    if mode == "video":
        S.require_clip_workflow()  # 1.5: không nhận clip về app nữa
    tmp = _save_upload(file, MAX_MB[mode])
    try:
        info = flow_pack.import_take(pid, tmp, file.filename or ("clip.mp4" if mode == "video" else "anh.png"),
                                     scene_id, mode, image_id or None, take_code or None, tool or None, lipsync,
                                     user=_auth.current_user(request))
    finally:
        tmp.unlink(missing_ok=True)  # đã chuyển vào kho thì không còn ở đây; lỗi giữa chừng thì dọn
    return {**S.project_state(pid), "flow_import": info}

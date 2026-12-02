"""Đăng MV lên YouTube (YouTube Data API v3) + tạo ảnh thumbnail + phụ đề tiếng Việt.

Cần OAuth của kênh (một lần, do quản trị kênh cấp): client_id, client_secret, refresh_token với quyền
https://www.googleapis.com/auth/youtube.upload và youtube.force-ssl (để tải phụ đề). Đặt trong biến môi trường
(tên khai báo ở [youtube] trong config.toml). Mặc định đăng ở chế độ RIÊNG TƯ để người duyệt xem lại trước.
"""
from __future__ import annotations

import json
import os
import uuid
from pathlib import Path

import httpx
from PIL import Image, ImageDraw, ImageFilter

from . import storage
from .config import get_settings
from .providers.base import ProviderError, ProviderNotConfigured
from .providers.image_basic import font

DEFAULTS = {"client_id_env": "YOUTUBE_CLIENT_ID", "client_secret_env": "YOUTUBE_CLIENT_SECRET",
            "refresh_token_env": "YOUTUBE_REFRESH_TOKEN", "token_url": "https://oauth2.googleapis.com/token",
            "upload_base": "https://www.googleapis.com/upload", "api_base": "https://www.googleapis.com",
            "default_privacy": "private", "category_id": "10"}


def cfg() -> dict:
    return {**DEFAULTS, **(get_settings().get("youtube") or {})}


def status() -> tuple[bool, str]:
    c = cfg()
    missing = [c[k] for k in ("client_id_env", "client_secret_env", "refresh_token_env") if not os.environ.get(c[k])]
    if missing:
        return False, "Chưa cấu hình OAuth YouTube: thiếu biến môi trường " + ", ".join(missing)
    return True, "Đã cấu hình OAuth YouTube"


def access_token() -> str:
    c = cfg()
    ok, msg = status()
    if not ok:
        raise ProviderNotConfigured(msg)
    r = httpx.post(c["token_url"], data={"client_id": os.environ[c["client_id_env"]],
                                         "client_secret": os.environ[c["client_secret_env"]],
                                         "refresh_token": os.environ[c["refresh_token_env"]],
                                         "grant_type": "refresh_token"}, timeout=30)
    if r.status_code != 200:
        raise ProviderError(f"Không lấy được quyền YouTube ({r.status_code}): {r.text[:200]}")
    return r.json()["access_token"]


def default_metadata(p: dict) -> dict:
    b = p.get("brief") or {}
    lines = [l["text"] for l in (p.get("lyrics") or {}).get("lines") or []]
    desc = [f"{p['name']} — MV {b.get('genre', '')}".strip(), "", b.get("idea", ""), ""]
    if lines:
        desc += ["Lời bài hát:", *lines, ""]
    desc += ["Sản xuất: BOKIN Media"]
    tags = [t for t in [b.get("genre"), "nhạc Việt", "MV", b.get("region"), "BOKIN Media"] if t]
    return {"title": p["name"][:100], "description": "\n".join(desc)[:4900], "tags": tags,
            "privacy": cfg()["default_privacy"]}


def make_thumbnail(src_image: Path, title: str, out: Path) -> Path:
    """Thumbnail 1280×720: ảnh cảnh đã duyệt + tên bài viền đậm (đọc rõ trên điện thoại)."""
    with Image.open(src_image) as im:
        im = im.convert("RGB")
        w, h = im.size
        tw = min(w, int(h * 16 / 9))
        th = int(tw * 9 / 16)
        im = im.crop(((w - tw) // 2, (h - th) // 2, (w + tw) // 2, (h + th) // 2)).resize((1280, 720), Image.LANCZOS)
    shade = Image.new("L", (1280, 720), 0)
    ImageDraw.Draw(shade).rectangle([0, 430, 1280, 720], fill=170)
    im.paste(Image.new("RGB", (1280, 720), (0, 0, 0)), (0, 0), shade.filter(ImageFilter.GaussianBlur(40)))
    d = ImageDraw.Draw(im)
    size = 110 if len(title) <= 16 else 84 if len(title) <= 24 else 64
    f = font(size, True)
    tw = d.textlength(title, font=f)
    d.text(((1280 - tw) / 2, 560 - size // 2), title, font=f, fill=(255, 214, 80), stroke_width=8, stroke_fill=(20, 10, 0))
    out.parent.mkdir(parents=True, exist_ok=True)
    im.save(out, "JPEG", quality=90)
    return out


def upload(video: Path, meta: dict, thumbnail: Path | None, srt: Path | None, ctx=None) -> dict:
    c = cfg()
    tok = access_token()
    H = {"Authorization": f"Bearer {tok}"}
    body = {"snippet": {"title": meta["title"][:100], "description": meta.get("description", "")[:4900],
                        "tags": meta.get("tags", [])[:30], "categoryId": str(c["category_id"]),
                        "defaultLanguage": "vi", "defaultAudioLanguage": "vi"},
            "status": {"privacyStatus": meta.get("privacy", "private"), "selfDeclaredMadeForKids": False}}
    size = video.stat().st_size
    if ctx:
        ctx.mark_submitting()
    r = httpx.post(f"{c['upload_base']}/youtube/v3/videos", params={"uploadType": "resumable", "part": "snippet,status"},
                   headers={**H, "X-Upload-Content-Type": "video/mp4", "X-Upload-Content-Length": str(size),
                            "Content-Type": "application/json; charset=UTF-8"}, json=body, timeout=60)
    if r.status_code not in (200, 201) or "location" not in r.headers:
        raise ProviderError(f"YouTube từ chối tạo phiên tải lên ({r.status_code}): {r.text[:300]}")
    with open(video, "rb") as f:
        r = httpx.put(r.headers["location"], content=f, headers={**H, "Content-Type": "video/mp4",
                                                                  "Content-Length": str(size)}, timeout=3600)
    if r.status_code not in (200, 201):
        raise ProviderError(f"Tải video lên YouTube lỗi ({r.status_code}): {r.text[:300]}")
    vid = r.json()["id"]
    if ctx:
        ctx.mark_submitted(vid)
        ctx.progress(0.8, f"Đã tải video lên (mã {vid}); đang đặt thumbnail/phụ đề")
    out = {"video_id": vid, "url": f"https://youtu.be/{vid}", "privacy": body["status"]["privacyStatus"], "notes": []}
    if thumbnail and thumbnail.exists():
        t = httpx.post(f"{c['upload_base']}/youtube/v3/thumbnails/set", params={"videoId": vid},
                       headers={**H, "Content-Type": "image/jpeg"}, content=thumbnail.read_bytes(), timeout=120)
        out["notes"].append("Đã đặt thumbnail" if t.status_code < 300 else f"Lỗi thumbnail {t.status_code} (kênh cần xác minh để dùng thumbnail tùy chỉnh)")
    if srt and srt.exists():
        boundary = uuid.uuid4().hex
        meta_part = json.dumps({"snippet": {"videoId": vid, "language": "vi", "name": "Tiếng Việt"}}, ensure_ascii=False)
        payload = (f"--{boundary}\r\nContent-Type: application/json; charset=UTF-8\r\n\r\n{meta_part}\r\n"
                   f"--{boundary}\r\nContent-Type: application/octet-stream\r\n\r\n").encode() + srt.read_bytes() + \
            f"\r\n--{boundary}--\r\n".encode()
        cp = httpx.post(f"{c['upload_base']}/youtube/v3/captions", params={"uploadType": "multipart", "part": "snippet"},
                        headers={**H, "Content-Type": f"multipart/related; boundary={boundary}"}, content=payload, timeout=120)
        out["notes"].append("Đã tải phụ đề tiếng Việt" if cp.status_code < 300 else f"Lỗi phụ đề {cp.status_code}")
    return out


def handle_job(ctx) -> dict:
    from . import service as S
    job = ctx.job
    r = job["request"]
    if job.get("provider_job_id"):
        vid = job["provider_job_id"]
        return {"video_id": vid, "url": f"https://youtu.be/{vid}", "message": "Video đã có trên YouTube (không tải lại)"}
    ex = S.D().get("exports", r["export_id"])
    if not ex or ex["project_id"] != job.get("project_id") or ex["kind"] not in ("final",):
        raise ProviderError("Chỉ đăng được bản MV cuối.")
    video = storage.abs_path(ex["path"])
    srt = video.with_suffix(".srt") if r.get("captions") else None
    thumb = storage.abs_path(r["thumbnail"]) if r.get("thumbnail") else None
    res = upload(video, r["meta"], thumb, srt, ctx)
    return {**res, "message": f"Đã đăng YouTube ({res['privacy']}): {res['url']}"}

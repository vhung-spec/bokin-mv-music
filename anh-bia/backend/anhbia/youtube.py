"""Đặt ảnh bìa cho video YouTube có sẵn (YouTube Data API v3, thumbnails.set).

Cần OAuth của kênh (một lần, do quản trị kênh cấp): client_id, client_secret, refresh_token với quyền
https://www.googleapis.com/auth/youtube.upload. Đặt trong biến môi trường (tên khai báo ở [youtube] trong config.toml).
Kênh phải được xác minh mới dùng được ảnh bìa tùy chỉnh.
"""
from __future__ import annotations

import os

import httpx

from .config import get_settings
from .errors import BadRequest, ProviderError, ProviderNotConfigured

DEFAULTS = {"client_id_env": "YOUTUBE_CLIENT_ID", "client_secret_env": "YOUTUBE_CLIENT_SECRET",
            "refresh_token_env": "YOUTUBE_REFRESH_TOKEN", "token_url": "https://oauth2.googleapis.com/token",
            "upload_base": "https://www.googleapis.com/upload", "api_base": "https://www.googleapis.com",
            "oembed_url": "https://www.youtube.com/oembed",
            # tên / mã kênh hiện ở hộp xác nhận khi token không có quyền đọc thông tin kênh (chỉ có youtube.upload)
            "channel_name": "", "channel_id": ""}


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
    try:
        r = httpx.post(c["token_url"], data={"client_id": os.environ[c["client_id_env"]],
                                             "client_secret": os.environ[c["client_secret_env"]],
                                             "refresh_token": os.environ[c["refresh_token_env"]],
                                             "grant_type": "refresh_token"}, timeout=30)
    except httpx.HTTPError as e:
        raise ProviderError(f"Không kết nối được máy chủ đăng nhập Google: {e}") from e
    if r.status_code != 200:
        raise ProviderError(f"Không lấy được quyền YouTube ({r.status_code}): {r.text[:200]}")
    try:
        return str(r.json()["access_token"])
    except (ValueError, KeyError, TypeError) as e:
        raise ProviderError("Máy chủ đăng nhập Google trả về dữ liệu lạ (không có access_token)") from e


def set_thumbnail(video_id: str, jpeg: bytes) -> None:
    tok = access_token()
    try:
        r = httpx.post(f"{cfg()['upload_base']}/youtube/v3/thumbnails/set", params={"videoId": video_id},
                       headers={"Authorization": f"Bearer {tok}", "Content-Type": "image/jpeg"}, content=jpeg,
                       timeout=120)
    except httpx.HTTPError as e:
        raise BadRequest(f"Không kết nối được YouTube: {e}") from e
    if r.status_code >= 300:
        short = r.text[:200]
        try:
            short = (r.json().get("error") or {}).get("message") or short
        except Exception:  # noqa: BLE001
            pass
        raise BadRequest(f"YouTube từ chối ({r.status_code}): {short}")


# ------------------------------------------------------------------ xem trước trước khi đặt ảnh bìa
# Token chỉ có quyền youtube.upload thì YouTube không cho đọc thông tin kênh / video: khi đó lấy tên kênh từ config
# ([youtube] channel_name / channel_id) và tên video + kênh của video qua oEmbed (video công khai / không công khai).
# Không bao giờ ném lỗi: thiếu thông tin thì hộp xác nhận ghi "không xác nhận được".

def _get(path: str, params: dict) -> dict | None:
    try:
        r = httpx.get(f"{cfg()['api_base']}/youtube/v3/{path}", params=params,
                      headers={"Authorization": f"Bearer {access_token()}"}, timeout=20)
    except (httpx.HTTPError, ProviderError):
        return None
    if r.status_code != 200:
        return None
    try:
        return r.json()
    except ValueError:
        return None


def _thumb(snippet: dict) -> str | None:
    th = snippet.get("thumbnails") or {}
    for k in ("medium", "high", "default"):
        if (th.get(k) or {}).get("url"):
            return th[k]["url"]
    return None


def my_channel() -> dict | None:
    """Kênh đã cấp quyền OAuth: {id, title, thumbnail, source: api | config} hoặc None."""
    c = cfg()
    j = _get("channels", {"part": "snippet", "mine": "true"})
    items = (j or {}).get("items") or []
    if items:
        sn = items[0].get("snippet") or {}
        return {"id": items[0].get("id"), "title": sn.get("title"), "thumbnail": _thumb(sn), "source": "api"}
    if c.get("channel_name") or c.get("channel_id"):
        return {"id": c.get("channel_id") or None, "title": c.get("channel_name") or None, "thumbnail": None,
                "source": "config"}
    return None


def video_info(video_id: str) -> dict | None:
    """Video đích: {id, title, channel_id, channel_title, thumbnail, privacy, source: api | oembed} hoặc None."""
    j = _get("videos", {"part": "snippet,status", "id": video_id})
    items = (j or {}).get("items") or []
    if items:
        sn = items[0].get("snippet") or {}
        return {"id": video_id, "title": sn.get("title"), "channel_id": sn.get("channelId"),
                "channel_title": sn.get("channelTitle"), "thumbnail": _thumb(sn),
                "privacy": (items[0].get("status") or {}).get("privacyStatus"), "source": "api"}
    try:
        r = httpx.get(cfg()["oembed_url"], params={"url": f"https://www.youtube.com/watch?v={video_id}", "format": "json"},
                      timeout=15)
        if r.status_code == 200:
            o = r.json()
            return {"id": video_id, "title": o.get("title"), "channel_id": None, "channel_title": o.get("author_name"),
                    "thumbnail": o.get("thumbnail_url"), "privacy": None, "source": "oembed"}
    except (httpx.HTTPError, ValueError):
        pass
    return None

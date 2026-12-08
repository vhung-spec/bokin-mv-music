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
            "upload_base": "https://www.googleapis.com/upload"}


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

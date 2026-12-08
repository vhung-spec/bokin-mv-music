"""Thư mục dữ liệu. Đường dẫn lưu trong CSDL là đường dẫn tương đối so với data_dir (chuyển máy / sao lưu nguyên thư mục).

data_dir/
    anhbia.db                        SQLite
    secret.key                       khóa ký phiên đăng nhập
    thumbnails/<id>/background.jpg   ảnh nền đã chuẩn hóa
    thumbnails/<id>/v<n>.jpg         các bản xuất
    brand/logo.png                   logo kênh
    thumbnail_catalog.json           danh mục chữ do quản trị sửa

Chỉ thumbnails/ và brand/ được phục vụ qua /media/ (MEDIA_DIRS).
"""
from __future__ import annotations

import re
import unicodedata
from pathlib import Path

from .config import get_settings

MEDIA_DIRS = ("thumbnails", "brand")


def data_dir() -> Path:
    return get_settings().data_dir


def rel(path: Path) -> str:
    return path.resolve().relative_to(data_dir().resolve()).as_posix()


def abs_path(relpath: str | None) -> Path | None:
    if not relpath:
        return None
    return data_dir() / relpath


def media_url(relpath: str | None) -> str | None:
    return f"/media/{relpath}" if relpath else None


def media_file(relpath: str) -> Path | None:
    """Tệp được phép phục vụ qua /media/: nằm trong thumbnails/ hoặc brand/ của data_dir (chặn ../, CSDL, khóa)."""
    base = data_dir().resolve()
    p = (base / relpath).resolve()
    if not p.is_file() or not any((base / d) in p.parents for d in MEDIA_DIRS):
        return None
    return p


def slugify(text: str, maxlen: int = 40) -> str:
    """'Mẹ ơi con về' -> 'me-oi-con-ve' (chỉ dùng cho tên file)."""
    t = text.replace("đ", "d").replace("Đ", "D")
    t = unicodedata.normalize("NFKD", t)
    t = "".join(c for c in t if not unicodedata.combining(c))
    t = re.sub(r"[^A-Za-z0-9]+", "-", t).strip("-").lower()
    return (t or "file")[:maxlen]

"""Thư mục media của từng dự án.

data/projects/<project_id>/
    audio/      nhạc gốc (giữ nguyên file người dùng tải lên)
    refs/       ảnh tham chiếu nhân vật / bối cảnh
    images/     ảnh cảnh (mọi phiên bản)
    clips/      clip chuyển động (mọi phiên bản)
    exports/    MP4 nháp/cuối, bộ dựng Premiere
    cache/      đoạn render tạm (tái sử dụng khi xuất lại)

Đường dẫn lưu trong DB là đường dẫn tương đối so với data_dir để dự án có thể
đóng gói và mở lại ở máy khác.
"""
from __future__ import annotations

import re
import shutil
import unicodedata
from pathlib import Path

from .config import get_settings

SUBDIRS = ("audio", "refs", "images", "clips", "exports", "cache")


def data_dir() -> Path:
    return get_settings().data_dir


def project_dir(project_id: str) -> Path:
    p = data_dir() / "projects" / project_id
    for s in SUBDIRS:
        (p / s).mkdir(parents=True, exist_ok=True)
    return p


def rel(path: Path) -> str:
    return path.resolve().relative_to(data_dir().resolve()).as_posix()


def abs_path(relpath: str | None) -> Path | None:
    if not relpath:
        return None
    return data_dir() / relpath


def media_url(relpath: str | None) -> str | None:
    return f"/media/{relpath}" if relpath else None


def slugify(text: str, maxlen: int = 40) -> str:
    """'Mẹ ơi con về' -> 'me-oi-con-ve' (chỉ dùng cho tên file)."""
    t = text.replace("đ", "d").replace("Đ", "D")
    t = unicodedata.normalize("NFKD", t)
    t = "".join(c for c in t if not unicodedata.combining(c))
    t = re.sub(r"[^A-Za-z0-9]+", "-", t).strip("-").lower()
    return (t or "file")[:maxlen]


def safe_ext(filename: str, allowed: set[str], default: str) -> str:
    ext = Path(filename or "").suffix.lower()
    return ext if ext in allowed else default


def remove_project_dir(project_id: str) -> None:
    shutil.rmtree(data_dir() / "projects" / project_id, ignore_errors=True)

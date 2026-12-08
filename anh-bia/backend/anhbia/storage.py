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

import os
import re
import tempfile
import time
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


# ------------------------------------------------------------------ ghi tệp an toàn (Windows: tệp đang mở bị khóa)

def _retry(fn, *args):
    """Windows không cho đổi tên / xóa tệp đang được mở (đang gửi cho trình duyệt, đang tách nền, phần mềm diệt virus
    đang quét): thử lại vài lần trong ~1,5 giây rồi mới báo lỗi."""
    for i in range(8):
        try:
            return fn(*args)
        except PermissionError:
            if i == 7:
                raise
            time.sleep(0.05 * (i + 1))


def replace_file(src: Path | str, dst: Path | str) -> None:
    _retry(os.replace, src, dst)


def remove_file(p: Path | str, quiet: bool = False) -> None:
    """Xóa tệp (không có thì thôi). quiet: không được thì bỏ qua (dọn dẹp không quan trọng)."""
    try:
        _retry(Path(p).unlink, True)
    except OSError:
        if not quiet:
            raise


def write_atomic(p: Path, data: bytes | str, mode: int | None = None) -> None:
    """Ghi tệp tạm (tên riêng) rồi thay vào: không bao giờ để lại tệp ghi dở; hai lần ghi cùng lúc không giẫm nhau."""
    p.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=p.parent, prefix=f".{p.name}.", suffix=".tmp")
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(data.encode("utf-8") if isinstance(data, str) else data)
        if mode is not None:
            try:
                os.chmod(tmp, mode)
            except OSError:
                pass
        replace_file(tmp, p)
    finally:
        Path(tmp).unlink(missing_ok=True)

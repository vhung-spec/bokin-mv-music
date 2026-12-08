"""Lỗi nghiệp vụ (thông điệp tiếng Việt, hiển thị cho người dùng). main.py đổi thành mã HTTP."""
from __future__ import annotations


class NotFound(Exception):
    """404"""


class BadRequest(Exception):
    """400"""


class Conflict(Exception):
    """409: dữ liệu đã bị người khác đổi sau khi người dùng xem (kiểm tra phiên bản khi ghi)."""


class ProviderError(RuntimeError):
    """400: lỗi từ dịch vụ ngoài (Claude API, YouTube)."""


class ProviderNotConfigured(ProviderError):
    """400: dịch vụ ngoài chưa cấu hình (thiếu khóa / OAuth)."""

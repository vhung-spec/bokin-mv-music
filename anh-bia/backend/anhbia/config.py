"""Cấu hình app Ảnh bìa.

Đọc từ `config.toml` (đường dẫn trong biến môi trường ANHBIA_CONFIG, mặc định anh-bia/config.toml), gộp lên DEFAULTS.
Thư mục dữ liệu: biến môi trường ANHBIA_DATA_DIR, không có thì [server] data_dir (tương đối so với thư mục anh-bia/).
Khóa API KHÔNG nằm trong file cấu hình mà trong biến môi trường (tên biến khai báo bằng `api_key_env`, `*_env`) — chỉ
máy chủ đọc được, giao diện không bao giờ nhận khóa.
"""
from __future__ import annotations

import copy
import os
import tomllib
from pathlib import Path
from typing import Any

# anh-bia/ (bản exe Windows: thư mục giải nén của PyInstaller, đặt qua biến ANHBIA_ROOT — xem desktop/launcher.py)
APP_ROOT = Path(os.environ.get("ANHBIA_ROOT") or Path(__file__).resolve().parents[2])

DEFAULTS: dict[str, Any] = {
    "server": {"host": "0.0.0.0", "port": 8010, "data_dir": "data"},
    "auth": {"enabled": True},
    # Thùng rác: ảnh bìa bị xóa giữ lại `days` ngày (khôi phục được), sau đó tự xóa hẳn cả tệp. 0 = xóa hẳn ngay.
    "trash": {"days": 30},
    # "Claude đề xuất" (ai.py). Đơn giá chỉ để ghi chi phí ước tính.
    "claude": {"model": "claude-opus-5-5", "api_key_env": "ANTHROPIC_API_KEY", "base_url": "https://api.anthropic.com",
               "effort": "medium", "timeout": 180, "max_tokens": 16000, "price_in_per_mtok": 4.0,
               "price_out_per_mtok": 20.0},
    # [youtube]: xem youtube.py (DEFAULTS ở đó)
}


def _merge(base: dict, extra: dict) -> dict:
    out = copy.deepcopy(base)
    for k, v in extra.items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = _merge(out[k], v)
        else:
            out[k] = v
    return out


class ConfigError(Exception):
    pass


class Settings:
    def __init__(self, path: str | None = None):
        self.path = Path(path or os.environ.get("ANHBIA_CONFIG") or APP_ROOT / "config.toml")
        raw: dict[str, Any] = {}
        if self.path.exists():
            try:  # utf-8-sig: Notepad có thể lưu kèm BOM
                raw = tomllib.loads(self.path.read_text(encoding="utf-8-sig"))
            except tomllib.TOMLDecodeError as e:
                raise ConfigError(f"Tệp cấu hình {self.path} viết sai: {e}") from e
        self.data = _merge(DEFAULTS, raw)
        p = Path(os.environ.get("ANHBIA_DATA_DIR") or self.data["server"]["data_dir"])
        self.data_dir = p if p.is_absolute() else APP_ROOT / p
        self.data_dir.mkdir(parents=True, exist_ok=True)

    def get(self, *keys: str, default: Any = None) -> Any:
        cur: Any = self.data
        for k in keys:
            if not isinstance(cur, dict) or k not in cur:
                return default
            cur = cur[k]
        return cur


_settings: Settings | None = None


def get_settings() -> Settings:
    global _settings
    if _settings is None:
        _settings = Settings()
    return _settings


def reset_settings(path: str | None = None) -> Settings:
    """Đọc lại cấu hình (sau khi đổi biến môi trường / file cấu hình — dùng trong test)."""
    global _settings
    _settings = Settings(path)
    return _settings

"""Cấu hình BOKIN MV Studio.

Đọc từ `config.toml` (đường dẫn trong biến môi trường BOKIN_CONFIG, mặc định là
file config.toml ở thư mục gốc repo). Khóa API KHÔNG nằm trong file cấu hình mà
nằm trong biến môi trường (tên biến khai báo bằng `api_key_env`) — chỉ backend
đọc được, giao diện không bao giờ nhận khóa.
"""
from __future__ import annotations

import copy
import os
import tomllib
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[2]

DEFAULTS: dict[str, Any] = {
    "server": {"host": "0.0.0.0", "port": 8000, "data_dir": "data"},
    # 1.5: app chỉ lên ý tưởng + tạo ảnh (mặc định). true = như bản 1.4: hát nhép, giao / nhận / duyệt clip, xuất MV có clip.
    "app": {"clip_workflow": False},
    "export": {"width": 1920, "height": 1080, "fps": 24, "crf": 18, "preset": "medium", "audio_bitrate": "192k",
               "draft_width": 1280, "draft_height": 720, "draft_crf": 24, "draft_preset": "veryfast"},
    "script": {
        "provider": "template",
        "template": {},
        "openai_compat": {"base_url": "http://127.0.0.1:8081/v1", "model": "qwen3-4b", "api_key_env": "OPENAI_API_KEY",
                          "temperature": 0.8, "timeout": 900, "json_mode": "json_object", "max_tokens": 6000},
        "anthropic": {"model": "claude-opus-5-5", "api_key_env": "ANTHROPIC_API_KEY", "timeout": 600, "effort": "medium",
                      "max_tokens": 16000, "base_url": "https://api.anthropic.com"},
        "openai": {"model": "auto", "api_key_env": "OPENAI_API_KEY", "base_url": "https://api.openai.com/v1",
                   "max_tokens": 16000, "reasoning_effort": "medium", "timeout": 600},
    },
    "image": {
        "provider": "sketch",
        "sketch": {},
        "local_sd": {"url": "http://127.0.0.1:8082", "width": 1024, "height": 576, "steps": 8, "timeout": 900},
        "comfyui": {"url": "http://127.0.0.1:8188", "workflow": "workflows/comfyui/qwen_image_t2i.json",
                    "workflow_with_refs": "workflows/comfyui/qwen_image_edit_2509_refs.json",
                    "width": 1664, "height": 928, "timeout": 1800},
        "elevenlabs": {"base_url": "https://api.elevenlabs.io", "api_key_env": "ELEVENLABS_API_KEY",
                       "model": "gemini-3.1-flash-image", "resolution": "2K", "max_refs": 6, "timeout": 900},
        "gemini": {"model": "auto", "api_key_env": "GEMINI_API_KEY", "base_url": "https://generativelanguage.googleapis.com",
                   "image_size": "2K", "max_refs": 6, "timeout": 300},
        "flow_auto": {"model": "", "timeout": 7200},
        "openai": {"model": "auto", "api_key_env": "OPENAI_API_KEY", "base_url": "https://api.openai.com/v1",
                   "size": "1536x1024", "quality": "high", "input_fidelity": "high", "max_refs": 6, "timeout": 300},
    },
    "video": {
        "provider": "local_motion",
        # App KHÔNG tự tạo video (mặc định từ bản 1.3): nhân viên tự làm chuyển động bằng công cụ của mình rồi nhập clip
        # về hoặc dựng thẳng trong Premiere. true = bật lại tạo video bằng dịch vụ (API / ComfyUI / máy quay mô phỏng).
        "app_generation": False,
        "local_motion": {"max_seconds": 12},
        "comfyui": {"url": "http://127.0.0.1:8188", "workflow": "workflows/comfyui/wan22_ti2v_5b_i2v.json",
                    "width": 1280, "height": 704, "fps": 24, "max_frames": 121, "timeout": 3600,
                    "workflow_lipsync": "workflows/comfyui/wan22_s2v_lipsync.json", "lipsync_fps": 16,
                    "lipsync_max_frames": 77, "lipsync_width": 832, "lipsync_height": 480},
        "elevenlabs": {"base_url": "https://api.elevenlabs.io", "api_key_env": "ELEVENLABS_API_KEY",
                       "model": "veo-3.1-fast-generate-001", "resolution": "1080p", "timeout": 1800,
                       "lipsync_model": "creatify-aurora-2", "lipsync_resolution": "1080p"},
        "flow_auto": {"model": "", "timeout": 7200},
        "google": {"model": "auto", "api_key_env": "GEMINI_API_KEY", "base_url": "https://generativelanguage.googleapis.com",
                   "resolution": "1080p", "person_generation": "allow_adult", "timeout": 1800},
    },
    # Đơn giá ước tính. image: mỗi ảnh; video: mỗi giây clip được tạo.
    "pricing": {
        "currency": "USD",
        "image": {"sketch": 0.0, "local_sd": 0.0, "comfyui": 0.0, "elevenlabs": 0.0, "gemini": 0.134, "openai": 0.17},
        "video_per_second": {"local_motion": 0.0, "comfyui": 0.0, "elevenlabs": 0.0, "google": 0.12},
        "script_per_call": {"template": 0.0, "openai_compat": 0.0, "anthropic": 0.08, "openai": 0.05},
        # credit Flow ước tính cho mỗi lượt tạo trong Flow (sửa theo model Flow đang dùng)
        "flow_credits": {"image": 0, "video": 20},
        # 1.4: đơn giá MỘT credit của công cụ làm clip ngoài app (quy credit ra tiền trong báo cáo chi phí). 0 = chưa biết.
        "credit_unit_price": {"flow": 0, "kling": 0, "runway": 0, "hailuo": 0, "hedra": 0, "khac_ai": 0},
    },
    # "Claude đề xuất" ở trang Ảnh bìa (thumbnail_ai.py). Đơn giá chỉ để ghi chi phí ước tính.
    "thumbnail_ai": {"model": "claude-opus-5-5", "api_key_env": "ANTHROPIC_API_KEY", "base_url": "https://api.anthropic.com",
                     "effort": "medium", "timeout": 180, "max_tokens": 16000, "price_in_per_mtok": 4.0,
                     "price_out_per_mtok": 20.0, "est_cost_per_call": 0.1},
    "workers": {"local": 1, "remote": 4, "embedded": True},
    "auth": {"enabled": True},
    "flow_agent": {"enabled": False, "token_env": "BOKIN_FLOW_AGENT_TOKEN", "stale_seconds": 240},
    "lipsync": {"max_seconds": 8.0},
    # Dự toán tháng (chưa chốt thì để 0): tiền API và credit Flow tính RIÊNG
    "budget": {"monthly_usd": 0, "monthly_flow_credits": 0, "planned_mv_per_month": 0, "cloud_credits_verified": False},
    "qa": {"face_similarity_min": 0.7},
}


def _merge(base: dict, extra: dict) -> dict:
    out = copy.deepcopy(base)
    for k, v in extra.items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = _merge(out[k], v)
        else:
            out[k] = v
    return out


class Settings:
    def __init__(self, path: str | None = None):
        self.path = Path(path or os.environ.get("BOKIN_CONFIG") or REPO_ROOT / "config.toml")
        raw: dict[str, Any] = {}
        if self.path.exists():
            raw = tomllib.loads(self.path.read_text(encoding="utf-8"))
        self.data = _merge(DEFAULTS, raw)
        data_dir = os.environ.get("BOKIN_DATA_DIR") or self.data["server"]["data_dir"]
        p = Path(data_dir)
        self.data_dir = p if p.is_absolute() else (REPO_ROOT / p)
        self.data_dir.mkdir(parents=True, exist_ok=True)

    def get(self, *keys: str, default: Any = None) -> Any:
        cur: Any = self.data
        for k in keys:
            if not isinstance(cur, dict) or k not in cur:
                return default
            cur = cur[k]
        return cur

    def section(self, service: str, provider: str) -> dict:
        return dict(self.get(service, provider, default={}) or {})

    def resolve_path(self, rel: str) -> Path:
        p = Path(rel)
        return p if p.is_absolute() else REPO_ROOT / p

    def api_key(self, service: str, provider: str) -> str | None:
        env = self.section(service, provider).get("api_key_env")
        return os.environ.get(env) if env else None


_settings: Settings | None = None


def get_settings() -> Settings:
    global _settings
    if _settings is None:
        _settings = Settings()
    return _settings


def reset_settings(path: str | None = None) -> Settings:
    global _settings
    _settings = Settings(path)
    return _settings

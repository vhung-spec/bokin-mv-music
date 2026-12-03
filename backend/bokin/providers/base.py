"""Giao diện chung cho ba dịch vụ: viết kịch bản, tạo ảnh, tạo video từ ảnh."""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable


class ProviderError(RuntimeError):
    """Lỗi từ dịch vụ (thông điệp tiếng Việt, hiển thị cho người dùng)."""
    definitive = False   # True: dịch vụ đã trả lời rõ ràng (không cần "Kiểm tra trạng thái")


class ProviderRejected(ProviderError):
    """Dịch vụ đã nhận và trả lời từ chối / không tạo được (lỗi tham số, chặn an toàn, hết hạn mức...)."""
    definitive = True


class ProviderNotConfigured(ProviderError):
    definitive = True


Progress = Callable[[float, str], None]


@dataclass
class ImageRequest:
    prompt: str
    negative_prompt: str = ""
    width: int = 1920
    height: int = 1080
    seed: int | None = None
    ref_paths: list[Path] = field(default_factory=list)
    scene_text: dict = field(default_factory=dict)   # mô tả tiếng Việt (dùng cho ảnh phác thảo)
    palette: str = ""
    model: str | None = None       # model đã ghim cho dự án (None = theo cấu hình)


@dataclass
class VideoRequest:
    image_path: Path
    prompt: str
    negative_prompt: str = ""
    duration: float = 5.0
    seed: int | None = None
    motion: dict = field(default_factory=dict)
    lipsync: bool = False                 # hát nhép theo audio_path
    audio_path: Path | None = None        # đoạn nhạc/giọng hát đúng thời lượng cảnh
    model: str | None = None              # model đã ghim cho dự án (None = theo cấu hình)
    video_path: Path | None = None        # hát nhép trên CLIP NỀN có sẵn (Veo/Flow...) thay vì từ ảnh


@dataclass
class MediaResult:
    path: Path
    model: str = ""
    seed: int | None = None
    cost: float | None = None
    params: dict = field(default_factory=dict)


class BaseProvider:
    name = "base"
    label = ""
    service = ""
    is_ai = True
    paid = False
    is_async = False        # True: submit/poll/fetch (có ID phía dịch vụ)
    supports_refs = False
    supports_lipsync = False
    supports_video_lipsync = False   # nhận clip nền + audio (hát nhép bước 2 sau Veo/Flow)
    manual = False          # True: làm thủ công ngoài app (Google Flow), không tạo tác vụ
    max_refs = 0
    description = ""

    def __init__(self, cfg: dict):
        self.cfg = cfg or {}

    def status(self) -> tuple[bool, str]:
        return True, "Sẵn sàng"

    def info(self) -> dict:
        ok, msg = self.status()
        return {"name": self.name, "label": self.label, "service": self.service, "is_ai": self.is_ai,
                "paid": self.paid, "is_async": self.is_async, "supports_refs": self.supports_refs,
                "max_refs": self.max_refs, "supports_lipsync": self.supports_lipsync, "manual": self.manual,
                "supports_video_lipsync": self.supports_video_lipsync,
                "available": ok, "status": msg, "description": self.description,
                "model": self.cfg.get("model", ""), **self.extra_info()}

    def extra_info(self) -> dict:
        return {}

    # ---- đồng bộ
    def run(self, req, out_path: Path, progress: Progress) -> MediaResult:  # pragma: no cover
        raise NotImplementedError

    # ---- bất đồng bộ (dịch vụ ngoài)
    def submit(self, req, client_ref: str) -> str:  # pragma: no cover
        raise NotImplementedError

    def poll(self, provider_job_id: str) -> dict:  # pragma: no cover
        """{'status': 'pending'|'running'|'completed'|'failed', 'progress': float, 'error': str}"""
        raise NotImplementedError

    def fetch(self, provider_job_id: str, out_path: Path) -> MediaResult:  # pragma: no cover
        raise NotImplementedError

    def find(self, client_ref: str, job: dict) -> str | None:
        """Tìm lại yêu cầu đã gửi (khi chưa rõ dịch vụ đã nhận chưa). None = không tìm thấy."""
        return None

    # ---- video
    def plan_duration(self, scene_seconds: float, lipsync: bool = False) -> float:
        return scene_seconds

"""Danh mục dịch vụ: viết kịch bản (script), tạo ảnh (image), tạo video từ ảnh (video)."""
from __future__ import annotations

from ..config import get_settings
from .base import BaseProvider, ProviderError, ProviderNotConfigured  # noqa: F401
from .flow_auto import FlowAutoImageProvider, FlowAutoVideoProvider
from .flow_manual import FlowImageProvider, FlowVideoProvider
from .google import GeminiImageProvider, GoogleVideoProvider
from .image_basic import LocalSDImageProvider, SketchImageProvider
from .lipsync_test import LipsyncTestProvider
from .openai_api import OpenAIImageProvider, OpenAIScriptProvider
from .remote import ComfyImageProvider, ComfyVideoProvider, ElevenLabsImageProvider, ElevenLabsVideoProvider
from .script_llm import AnthropicScriptProvider, OpenAICompatScriptProvider
from .script_template import TemplateScriptProvider
from .video_local import LocalMotionProvider

REGISTRY: dict[str, dict[str, type[BaseProvider]]] = {
    "script": {"template": TemplateScriptProvider, "anthropic": AnthropicScriptProvider, "openai": OpenAIScriptProvider,
               "openai_compat": OpenAICompatScriptProvider},
    "image": {"sketch": SketchImageProvider, "flow_auto": FlowAutoImageProvider, "flow": FlowImageProvider, "gemini": GeminiImageProvider, "openai": OpenAIImageProvider,
              "elevenlabs": ElevenLabsImageProvider, "comfyui": ComfyImageProvider, "local_sd": LocalSDImageProvider},
    "video": {"local_motion": LocalMotionProvider, "flow_auto": FlowAutoVideoProvider, "flow": FlowVideoProvider, "google": GoogleVideoProvider, "elevenlabs": ElevenLabsVideoProvider,
              "comfyui": ComfyVideoProvider, "lipsync_test": LipsyncTestProvider},
}


def get_provider(service: str, name: str | None = None) -> BaseProvider:
    s = get_settings()
    default = s.get(service, "provider")
    name = name or default
    cls = REGISTRY.get(service, {}).get(name)
    if cls is None:
        raise ProviderNotConfigured(f"Không có dịch vụ {service}/{name}")
    if name != default and _hidden(s, name):
        raise ProviderNotConfigured(f"Dịch vụ {name} đang tắt trong cấu hình")
    return cls(s.section(service, name))


def _hidden(s, name: str) -> bool:
    """Dịch vụ nằm ngoài luồng sản xuất mặc định, chỉ bật khi quản trị cho phép trong config.toml."""
    if name == "flow_auto":
        return not s.get("flow_agent", "enabled", default=False)
    if name == "lipsync_test":
        return not s.get("lipsync", "test_provider", default=False)
    return False


def list_providers(service: str) -> list[dict]:
    s = get_settings()
    default = s.get(service, "provider")
    enabled = s.get(service, "enabled")  # danh sách tùy chọn để ẩn bớt
    out = []
    for name, cls in REGISTRY[service].items():
        if enabled and name not in enabled and name != default:
            continue
        if name != default and _hidden(s, name):
            continue  # flow_auto (trình chạy Playwright) / lipsync_test (khẩu hình kiểm tra, không AI): chỉ khi bật
        p = cls(s.section(service, name))
        info = p.info()
        info["default"] = name == default
        info["price"] = price(service, name)
        out.append(info)
    if service == "video" and not s.get("video", "app_generation", default=False):
        # app không tự tạo video: chỉ còn cách làm thủ công (nhân viên làm bằng công cụ riêng rồi nhập về)
        out = [i for i in out if i.get("manual")]
        if out and not any(i["default"] for i in out):
            out[0]["default"] = True
    return out


def price(service: str, name: str) -> float:
    s = get_settings()
    key = {"image": "image", "video": "video_per_second", "script": "script_per_call"}[service]
    return float((s.get("pricing", key) or {}).get(name, 0.0) or 0.0)

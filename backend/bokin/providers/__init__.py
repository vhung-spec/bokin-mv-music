"""Danh mục dịch vụ: viết kịch bản (script), tạo ảnh (image), tạo video từ ảnh (video)."""
from __future__ import annotations

from ..config import get_settings
from .base import BaseProvider, ProviderError, ProviderNotConfigured  # noqa: F401
from .flow_auto import FlowAutoImageProvider, FlowAutoVideoProvider
from .flow_manual import FlowImageProvider, FlowVideoProvider
from .google import GeminiImageProvider, GoogleVideoProvider
from .image_basic import LocalSDImageProvider, SketchImageProvider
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
              "comfyui": ComfyVideoProvider},
}


def get_provider(service: str, name: str | None = None) -> BaseProvider:
    s = get_settings()
    name = name or s.get(service, "provider")
    cls = REGISTRY.get(service, {}).get(name)
    if cls is None:
        raise ProviderNotConfigured(f"Không có dịch vụ {service}/{name}")
    return cls(s.section(service, name))


def list_providers(service: str) -> list[dict]:
    s = get_settings()
    default = s.get(service, "provider")
    enabled = s.get(service, "enabled")  # danh sách tùy chọn để ẩn bớt
    out = []
    for name, cls in REGISTRY[service].items():
        if enabled and name not in enabled and name != default:
            continue
        p = cls(s.section(service, name))
        info = p.info()
        info["default"] = name == default
        info["price"] = price(service, name)
        out.append(info)
    return out


def price(service: str, name: str) -> float:
    s = get_settings()
    key = {"image": "image", "video": "video_per_second", "script": "script_per_call"}[service]
    return float((s.get("pricing", key) or {}).get(name, 0.0) or 0.0)

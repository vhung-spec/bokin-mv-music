"""OpenAI API (ChatGPT): viết kịch bản + tạo ảnh GPT Image.

- Kịch bản: POST /v1/chat/completions với Structured Outputs (json_schema strict) — JSON luôn đúng cấu trúc.
  Model mới (GPT-5.x…) dùng max_completion_tokens và không nhận temperature; tham số nào bị từ chối (400,
  không tính phí) thì bỏ rồi gửi lại.
- Ảnh: có ảnh tham chiếu -> POST /v1/images/edits (gửi kèm ảnh nhân vật/bối cảnh); không có -> /v1/images/generations.
- model = "auto": chọn model có trong tài khoản theo danh sách ưu tiên (GET /v1/models, miễn phí).
Khóa đọc từ biến môi trường OPENAI_API_KEY ở backend.
"""
from __future__ import annotations

import base64
import os
import re
import time
from pathlib import Path

import httpx

from .. import prompts
from .base import BaseProvider, ImageRequest, MediaResult, ProviderError, ProviderNotConfigured, ProviderRejected
from .google import _mime, crop_to_ratio
from .script_llm import LLMScriptProvider, Truncated, parse_json

_MODELS: dict[str, tuple[float, list[str]]] = {}
_STATUS: dict[str, tuple[float, tuple[bool, str]]] = {}

TEXT_PREFER = [r"^gpt-6(\.\d+)?$", r"^gpt-5\.\d+$", r"^gpt-5$", r"^gpt-4\.1$", r"^gpt-4o$"]
IMAGE_PREFER = [r"^gpt-image-\d+(\.\d+)?(-[a-z]+)?$", r"^gpt-image-1(\.5)?$"]


class OpenAIMixin:
    cfg: dict

    def _key(self) -> str:
        env = self.cfg.get("api_key_env") or "OPENAI_API_KEY"
        key = os.environ.get(env)
        if not key and not os.environ.get("BOKIN_OPENAI_VIA_PROXY"):
            raise ProviderNotConfigured(f"Chưa đặt biến môi trường {env} (khóa OpenAI API).")
        return key or "sk-proxy-injected"

    def _base(self) -> str:
        return (self.cfg.get("base_url") or "https://api.openai.com/v1").rstrip("/")

    def _req(self, method: str, path: str, **kw) -> httpx.Response:
        try:
            r = httpx.request(method, self._base() + path, headers={"Authorization": f"Bearer {self._key()}"},
                              timeout=kw.pop("timeout", 120), **kw)
        except httpx.HTTPError as e:
            raise ProviderError(f"Không kết nối được OpenAI API: {type(e).__name__}") from e
        if r.status_code < 400:
            return r
        try:
            err = r.json().get("error") or {}
        except Exception:  # noqa: BLE001
            err = {}
        msg, code = err.get("message") or r.text[:300], err.get("code") or err.get("type") or ""
        if r.status_code in (401, 403):
            raise ProviderNotConfigured(f"OpenAI từ chối khóa ({r.status_code}): {msg[:200]}")
        if code == "insufficient_quota":
            raise ProviderRejected("OpenAI: tài khoản hết credit / chưa bật thanh toán (insufficient_quota).")
        if r.status_code == 429:
            raise ProviderRejected(f"OpenAI đang giới hạn tốc độ, thử lại sau ít phút: {msg[:200]}")
        if code == "moderation_blocked" or "safety" in msg.lower():
            raise ProviderRejected(f"OpenAI chặn yêu cầu vì chính sách an toàn: {msg[:200]}. Hãy sửa mô tả rồi thử lại.")
        # 5xx: chưa chắc dịch vụ đã bỏ yêu cầu -> không coi là trả lời dứt khoát
        e = (ProviderRejected if r.status_code < 500 else ProviderError)(f"OpenAI lỗi {r.status_code}: {msg[:400]}")
        e.status_code = r.status_code  # type: ignore[attr-defined]
        e.param = err.get("param") or ""  # type: ignore[attr-defined]
        e.api_message = msg  # type: ignore[attr-defined]
        raise e

    def list_models(self) -> list[str]:
        ck = self._base()
        if ck in _MODELS and time.time() - _MODELS[ck][0] < 600:
            return _MODELS[ck][1]
        ids = sorted(m["id"] for m in self._req("GET", "/models", timeout=15).json().get("data") or [])
        _MODELS[ck] = (time.time(), ids)
        return ids

    def _pick(self, prefer: list[str]) -> str:
        m = (self.cfg.get("model") or "auto").strip()
        if m != "auto":
            return m
        ids = self.list_models()
        for pat in self.cfg.get("prefer") or prefer:
            hits = [i for i in ids if re.search(pat, i)]
            if hits:
                def ver(s: str):
                    return [int(x) for x in re.findall(r"\d+", s)] or [0]
                return sorted(hits, key=ver, reverse=True)[0]
        raise ProviderNotConfigured("Tài khoản OpenAI không có model phù hợp; đặt model cụ thể trong config.toml.")

    def _status(self, prefer: list[str]) -> tuple[bool, str]:
        key = f"{self._base()}:{self.cfg.get('model')}:{prefer[0]}"
        if key in _STATUS and time.time() - _STATUS[key][0] < 60:
            return _STATUS[key][1]
        try:
            self._key()
            ids = self.list_models()
            m = self._pick(prefer)
            val = (True, f"Sẵn sàng — model {m}") if m in ids else (False, f"Tài khoản OpenAI không có model {m}")
        except ProviderError as e:
            val = (False, str(e))
        except Exception as e:  # noqa: BLE001
            val = (False, f"Không kiểm tra được OpenAI: {type(e).__name__}")
        _STATUS[key] = (time.time(), val)
        return val

    def available_models(self) -> list[str]:
        return self.list_models()


class OpenAIScriptProvider(OpenAIMixin, LLMScriptProvider):
    name = "openai"
    label = "ChatGPT (OpenAI API)"
    paid = True
    chunk = 8
    description = "Model GPT qua API chính thức của OpenAI, JSON đúng cấu trúc (Structured Outputs). Cần OPENAI_API_KEY."

    def status(self):
        return self._status(TEXT_PREFER)

    def model(self) -> str:
        return self._pick(TEXT_PREFER)

    def available_models(self) -> list[str]:
        return [i for i in self.list_models() if re.match(r"^(gpt|o\d|chatgpt)", i) and not re.search(
            r"(audio|realtime|transcribe|tts|image|search|embedding|moderation|instruct)", i)]

    def _call(self, user, schema, name, max_tokens=None):
        model = self.model()
        cap = int(self.cfg.get("max_tokens", 16000))
        body: dict = {"model": model,
                      "messages": [{"role": "system", "content": prompts.SYSTEM_VI}, {"role": "user", "content": user}],
                      "response_format": {"type": "json_schema", "json_schema": {"name": name, "schema": schema, "strict": True}},
                      "max_completion_tokens": max(cap, max_tokens or 0)}
        if self.cfg.get("reasoning_effort"):
            body["reasoning_effort"] = self.cfg["reasoning_effort"]
        t0 = time.time()
        data = None
        for _ in range(4):
            try:
                data = self._req("POST", "/chat/completions", json=body, timeout=float(self.cfg.get("timeout", 600))).json()
                break
            except ProviderError as e:
                p = getattr(e, "param", "") or ""
                if getattr(e, "status_code", 0) == 400 and p == "max_completion_tokens" and p in body:
                    body["max_tokens"] = body.pop("max_completion_tokens")
                    continue
                if getattr(e, "status_code", 0) == 400 and p in body and p not in ("model", "messages"):
                    body.pop(p)
                    continue
                raise
        if data is None:
            raise ProviderRejected("OpenAI không trả kết quả.")
        choice = data["choices"][0]
        msg = choice.get("message") or {}
        if msg.get("refusal"):
            raise ProviderRejected(f"ChatGPT từ chối yêu cầu: {msg['refusal'][:200]}")
        if choice.get("finish_reason") == "length":
            raise Truncated("Phản hồi của ChatGPT bị cắt vì quá dài.")
        res = parse_json(msg.get("content") or "")
        u = data.get("usage") or {}
        res["_usage"] = {"input_tokens": u.get("prompt_tokens"), "output_tokens": u.get("completion_tokens"),
                         "seconds": round(time.time() - t0, 1), "model": data.get("model")}
        return res


class OpenAIImageProvider(OpenAIMixin, BaseProvider):
    name = "openai"
    label = "OpenAI GPT Image — ảnh AI trả phí"
    service = "image"
    paid = True
    supports_refs = True
    max_refs = 6
    description = "GPT Image qua API chính thức của OpenAI; có ảnh tham chiếu thì dùng chế độ chỉnh sửa (giữ mặt/trang phục). Cần OPENAI_API_KEY."

    def status(self):
        return self._status(IMAGE_PREFER)

    def model(self) -> str:
        return self._pick(IMAGE_PREFER)

    def available_models(self) -> list[str]:
        return [i for i in self.list_models() if "image" in i or i.startswith("dall-e")]

    def run(self, req: ImageRequest, out_path: Path, progress) -> MediaResult:
        model = req.model or self.model()
        refs = req.ref_paths[: int(self.cfg.get("max_refs", 6))]
        prompt = req.prompt + " Cinematic 16:9 film still, photorealistic, no text, no captions, no watermark."
        if refs:
            prompt = ("Use the input images only as references for the same people (face, age, hair, costume) and "
                      "the same places/props; compose a NEW frame. " + prompt)
        fields = {"model": model, "prompt": prompt[:30000], "size": self.cfg.get("size", "1536x1024"), "n": "1"}
        if self.cfg.get("quality"):
            fields["quality"] = self.cfg["quality"]
        if refs and self.cfg.get("input_fidelity"):
            fields["input_fidelity"] = self.cfg["input_fidelity"]
        progress(0.15, f"Đang tạo ảnh bằng {model}")
        d = None
        for _ in range(4):
            try:
                if refs:
                    files = [("image[]", (Path(p).name, Path(p).read_bytes(), _mime(p))) for p in refs]
                    d = self._req("POST", "/images/edits", data=fields, files=files,
                                  timeout=float(self.cfg.get("timeout", 300))).json()
                else:
                    d = self._req("POST", "/images/generations", json={**fields, "n": 1},
                                  timeout=float(self.cfg.get("timeout", 300))).json()
                break
            except ProviderError as e:
                p = getattr(e, "param", "") or ""
                if getattr(e, "status_code", 0) == 400 and p in fields and p not in ("model", "prompt", "image"):
                    fields.pop(p)
                    continue
                raise
        item = ((d or {}).get("data") or [{}])[0]
        if item.get("b64_json"):
            raw = base64.b64decode(item["b64_json"])
        elif item.get("url"):
            raw = httpx.get(item["url"], timeout=120).content
        else:
            raise ProviderRejected("OpenAI không trả ảnh.")
        path, w, h = crop_to_ratio(raw, out_path)
        u = (d or {}).get("usage") or {}
        return MediaResult(path=path, model=model, params={"width": w, "height": h, "refs": len(refs),
                                                           "usage": {k: u.get(k) for k in ("input_tokens", "output_tokens")}})

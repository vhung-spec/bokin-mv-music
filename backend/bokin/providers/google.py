"""Google Gemini API: tạo ảnh (Gemini image / "Nano Banana") và tạo video (Veo — các model của Google Flow).

Google Flow (labs.google/flow) là ứng dụng web, KHÔNG có API chính thức. Cách tích hợp chính thức là gọi
chính các model của Flow qua Gemini API (khóa ở Google AI Studio, tính phí theo dự án Google Cloud).
Gói Google AI Pro/Ultra (credit Flow) KHÔNG dùng được cho API — muốn dùng credit Flow thì làm thủ công
bằng "Gói Google Flow" (xuất ảnh + prompt, rồi nhập clip về) ở bước Chuyển động.

- Ảnh: POST /v1beta/models/{model}:generateContent, trả ảnh inline (đồng bộ). Ảnh tham chiếu nhân vật/bối
  cảnh gửi kèm dạng inline_data.
- Video: POST /v1beta/models/{model}:predictLongRunning với ẢNH ĐÃ DUYỆT làm khung đầu -> tên operation
  (lưu làm mã phía dịch vụ) -> GET /v1beta/{operation} tới khi done -> tải video (cần khóa).
- model = "auto": chọn model có trong tài khoản theo danh sách ưu tiên (tên model của Google đổi thường xuyên).
- Lỗi 400 vì tham số không được hỗ trợ (không tính phí) -> bỏ tham số đó rồi gửi lại một lần.
"""
from __future__ import annotations

import base64
import io
import mimetypes
import os
import re
import time
from pathlib import Path

import httpx
from PIL import Image

from .base import BaseProvider, ImageRequest, MediaResult, ProviderError, ProviderNotConfigured, ProviderRejected, VideoRequest

_MODELS_CACHE: dict[str, tuple[float, list[dict]]] = {}
_STATUS_CACHE: dict[str, tuple[float, tuple[bool, str]]] = {}

IMAGE_PREFER = ["gemini-3-pro-image", "nano-banana-pro", "gemini-3.1-flash-image", "nano-banana", "gemini-2.5-flash-image"]
VIDEO_PREFER = ["veo-3.1-fast-generate", "veo-3.1-generate", "veo-3.1-lite-generate", "veo-3.0-fast-generate",
                "veo-3.0-generate", "veo"]


def _mime(path: Path) -> str:
    m = mimetypes.guess_type(str(path))[0] or "image/png"
    return m if m in ("image/png", "image/jpeg", "image/webp") else "image/png"


def crop_to_ratio(data: bytes, out_path: Path, ratio: float = 16 / 9) -> tuple[Path, int, int]:
    """Lưu ảnh, cắt giữa về 16:9 nếu model trả tỷ lệ khác (dải cảnh và bản dựng dùng 16:9)."""
    with Image.open(io.BytesIO(data)) as im:
        im = im.convert("RGB")
        w, h = im.size
        if abs(w / h - ratio) > 0.02:
            if w / h > ratio:
                nw = int(h * ratio)
                im = im.crop(((w - nw) // 2, 0, (w - nw) // 2 + nw, h))
            else:
                nh = int(w / ratio)
                im = im.crop((0, (h - nh) // 2, w, (h - nh) // 2 + nh))
        out_path = out_path.with_suffix(".png")
        im.save(out_path, "PNG")
        return out_path, im.size[0], im.size[1]


class GoogleBase(BaseProvider):
    paid = True
    method = "generateContent"
    prefer: list[str] = []

    # ---------------------------------------------------------------- HTTP
    def _key(self) -> str:
        env = self.cfg.get("api_key_env") or "GEMINI_API_KEY"
        key = os.environ.get(env) or os.environ.get("GOOGLE_API_KEY")
        if not key and not os.environ.get("BOKIN_GOOGLE_VIA_PROXY"):
            raise ProviderNotConfigured(f"Chưa đặt biến môi trường {env} (khóa Gemini API ở Google AI Studio).")
        return key or "proxy-injected"

    def _base(self) -> str:
        return (self.cfg.get("base_url") or "https://generativelanguage.googleapis.com").rstrip("/")

    def _req(self, method: str, path: str, **kw) -> httpx.Response:
        url = path if path.startswith("http") else f"{self._base()}{path}"
        try:
            r = httpx.request(method, url, headers={"x-goog-api-key": self._key()}, timeout=kw.pop("timeout", 120),
                              follow_redirects=True, **kw)
        except httpx.HTTPError as e:
            raise ProviderError(f"Không kết nối được Gemini API: {type(e).__name__}") from e
        if r.status_code < 400:
            return r
        try:
            err = r.json().get("error") or {}
        except Exception:  # noqa: BLE001
            err = {}
        msg, st = err.get("message") or r.text[:300], err.get("status", "")
        if r.status_code in (401, 403) or st in ("PERMISSION_DENIED", "UNAUTHENTICATED"):
            raise ProviderNotConfigured(f"Gemini API từ chối khóa ({st or r.status_code}): {msg[:200]}")
        if r.status_code == 429 or st == "RESOURCE_EXHAUSTED":
            raise ProviderRejected(f"Gemini API hết hạn mức / quá tốc độ (429): {msg[:200]}. Kiểm tra billing và quota dự án Google Cloud.")
        # 5xx: chưa chắc dịch vụ đã bỏ yêu cầu -> không coi là trả lời dứt khoát
        e = (ProviderRejected if r.status_code < 500 else ProviderError)(f"Gemini API lỗi {r.status_code}: {msg[:400]}")
        e.status_code = r.status_code  # type: ignore[attr-defined]
        e.api_message = msg  # type: ignore[attr-defined]
        raise e

    # ---------------------------------------------------------------- model
    def list_models(self) -> list[dict]:
        ck = self._base()
        if ck in _MODELS_CACHE and time.time() - _MODELS_CACHE[ck][0] < 600:
            return _MODELS_CACHE[ck][1]
        out, token = [], None
        for _ in range(10):
            params = {"pageSize": 1000, **({"pageToken": token} if token else {})}
            d = self._req("GET", "/v1beta/models", params=params, timeout=15).json()
            out += d.get("models") or []
            token = d.get("nextPageToken")
            if not token:
                break
        _MODELS_CACHE[ck] = (time.time(), out)
        return out

    def available_models(self) -> list[str]:
        return [m["name"].split("/", 1)[-1] for m in self.list_models()
                if self.method in (m.get("supportedGenerationMethods") or [])]

    def model(self) -> str:
        m = (self.cfg.get("model") or "auto").strip()
        if m != "auto":
            return m
        names = self.available_models()
        for pat in self.cfg.get("prefer") or self.prefer:
            hits = sorted(n for n in names if n.startswith(pat) or pat in n)
            if hits:
                # ưu tiên bản ổn định (không -preview/-exp), rồi bản mới nhất theo tên
                stable = [n for n in hits if not re.search(r"(preview|exp)", n)]
                return sorted(stable or hits, reverse=True)[0]
        raise ProviderNotConfigured(f"Tài khoản Gemini API không có model hỗ trợ {self.method} phù hợp "
                                    f"(có: {', '.join(names[:12]) or 'không có'}). Đặt model cụ thể trong config.toml.")

    def status(self):
        key = f"{self.service}:{self.name}:{self._base()}:{self.cfg.get('model')}"
        if key in _STATUS_CACHE and time.time() - _STATUS_CACHE[key][0] < 60:
            return _STATUS_CACHE[key][1]
        try:
            self._key()
            names = self.available_models()
            m = self.model()
            val = (True, f"Sẵn sàng — model {m}") if m in names else \
                (False, f"Khóa hợp lệ nhưng tài khoản không có model {m}. Có: {', '.join(names[:10])}")
        except ProviderError as e:
            val = (False, str(e))
        except Exception as e:  # noqa: BLE001
            val = (False, f"Không kiểm tra được Gemini API: {type(e).__name__}")
        _STATUS_CACHE[key] = (time.time(), val)
        return val

    @staticmethod
    def _drop_unsupported(err: ProviderError, params: dict, names: list[str]) -> bool:
        """Lỗi 400 nhắc tới tham số -> bỏ tham số đó (Google không tính phí yêu cầu lỗi)."""
        msg = (getattr(err, "api_message", "") or "").lower()
        if getattr(err, "status_code", 0) != 400:
            return False
        for n in names:
            if n not in params:
                continue
            for alias in {n.lower(), re.sub(r"([A-Z])", r"_\1", n).lower()}:
                a = re.escape(alias)
                # chỉ khi lỗi nói rõ CHÍNH tham số này không được hỗ trợ (không bỏ nhầm tham số khác)
                if re.search(rf"unknown (name|field|parameter)[^.]{{0,20}}{a}\b|{a}\b[^.]{{0,40}}(is not supported|not supported|"
                             rf"isn't supported|unsupported|not allowed|cannot find field)|(unsupported|unknown) (parameter|field|name|argument)s?:? *[\"']?{a}\b", msg):
                    params.pop(n)
                    return True
        return False


# =================================================================== ảnh

class GeminiImageProvider(GoogleBase):
    name = "gemini"
    label = "Google Gemini (Nano Banana) — ảnh AI trả phí"
    service = "image"
    supports_refs = True
    max_refs = 6
    prefer = IMAGE_PREFER
    description = ("Gemini API của Google: ảnh 16:9 chất lượng cao, giữ mặt/trang phục theo ảnh tham chiếu (gửi kèm tới "
                   "6 ảnh). Tính phí theo ảnh. Cần GEMINI_API_KEY.")

    def extra_info(self):
        return {"max_refs": int(self.cfg.get("max_refs", 6))}

    def available_models(self) -> list[str]:
        return [n for n in super().available_models() if re.search(r"image|banana|imagen", n)]

    def _body(self, req: ImageRequest, gen_cfg: dict) -> dict:
        refs = req.ref_paths[: int(self.cfg.get("max_refs", 6))]
        text = req.prompt
        if refs:
            text = ("Use the attached reference images ONLY to keep the same people (face, age, hair, costume) and "
                    "the same places/props. Do not copy their framing. " + text)
        text += " Cinematic 16:9 film still, photorealistic, no text, no captions, no watermark."
        if req.negative_prompt:
            text += f" Avoid: {req.negative_prompt}."
        parts: list[dict] = [{"text": text}]
        for p in refs:
            parts.append({"inline_data": {"mime_type": _mime(p), "data": base64.b64encode(Path(p).read_bytes()).decode()}})
        return {"contents": [{"role": "user", "parts": parts}], "generationConfig": gen_cfg}

    def run(self, req: ImageRequest, out_path: Path, progress) -> MediaResult:
        model = req.model or self.model()
        img_cfg = {"aspectRatio": "16:9"}
        if self.cfg.get("image_size"):
            img_cfg["imageSize"] = self.cfg["image_size"]
        gen = {"responseModalities": ["IMAGE"], "imageConfig": img_cfg}
        progress(0.15, f"Đang tạo ảnh bằng {model}")
        d = None
        for _ in range(3):
            try:
                d = self._req("POST", f"/v1beta/models/{model}:generateContent", json=self._body(req, gen),
                              timeout=float(self.cfg.get("timeout", 300))).json()
                break
            except ProviderError as e:
                if self._drop_unsupported(e, img_cfg, ["imageSize"]) or self._drop_unsupported(e, gen, ["imageConfig"]):
                    continue
                raise
        if d is None:
            raise ProviderRejected("Gemini API không trả kết quả.")
        fb = d.get("promptFeedback") or {}
        if fb.get("blockReason"):
            raise ProviderRejected(f"Google chặn yêu cầu vì lý do an toàn ({fb['blockReason']}). Hãy sửa mô tả cảnh rồi thử lại.")
        cands = d.get("candidates") or []
        texts = []
        for c in cands:
            for p in (c.get("content") or {}).get("parts") or []:
                inl = p.get("inlineData") or p.get("inline_data")
                if inl and inl.get("data"):
                    path, w, h = crop_to_ratio(base64.b64decode(inl["data"]), out_path)
                    u = d.get("usageMetadata") or {}
                    return MediaResult(path=path, model=model, params={"width": w, "height": h, "refs": len(req.ref_paths),
                                                                       "usage": {k: u.get(k) for k in ("promptTokenCount", "candidatesTokenCount", "totalTokenCount")}})
                if p.get("text"):
                    texts.append(p["text"])
        reason = (cands[0].get("finishReason") if cands else "") or ""
        if reason and reason not in ("STOP",):
            raise ProviderRejected(f"Google không trả ảnh (lý do: {reason}). {' '.join(texts)[:200]} Hãy sửa mô tả cảnh rồi thử lại.")
        raise ProviderRejected(f"Gemini không trả ảnh. {' '.join(texts)[:300]}")


# =================================================================== video

class GoogleVideoProvider(GoogleBase):
    name = "google"
    label = "Google Veo (model của Google Flow) — video AI trả phí"
    service = "video"
    is_async = True
    method = "predictLongRunning"
    prefer = VIDEO_PREFER
    description = ("Gemini API của Google (Veo — cùng model với Google Flow). Ảnh đã duyệt làm khung hình đầu; tính phí "
                   "theo giây video. Âm thanh model tự sinh bị loại khi xuất. Cần GEMINI_API_KEY.")

    def _durations(self) -> list[int]:
        d = self.cfg.get("durations")
        if d:
            return sorted(int(x) for x in d)
        # Veo: 4/6/8 giây; 1080p và 4K chỉ cho clip 8 giây
        return [8] if str(self.cfg.get("resolution", "1080p")).lower() in ("1080p", "4k") else [4, 6, 8]

    def extra_info(self):
        d = self._durations()
        return {"max_seconds": max(d), "fixed_durations": d}

    def plan_duration(self, scene_seconds: float, lipsync: bool = False) -> float:
        d = self._durations()
        return float(next((x for x in d if x >= scene_seconds - 0.05), d[-1]))

    def compose_prompt(self, req: VideoRequest) -> str:
        m = req.motion or {}
        parts = ["Animate this exact first frame as one continuous shot."]
        if m.get("subject"):
            parts.append(f"Subject motion: {m['subject']}.")
        if m.get("environment"):
            parts.append(f"Environment motion: {m['environment']}.")
        if m.get("camera"):
            parts.append(f"Camera: {m['camera']}.")
        if not (m.get("subject") or m.get("environment") or m.get("camera")) and req.prompt:
            parts.append(req.prompt + ".")
        parts.append("Keep the same people, faces, costumes, colors, lighting and composition as the first frame. "
                     "Natural, subtle, realistic movement; cinematic music video. No text, no subtitles, no dialogue.")
        return " ".join(parts)

    def submit(self, req: VideoRequest, client_ref: str) -> str:
        if req.lipsync:
            raise ProviderRejected("Google Veo không hát nhép theo audio có sẵn. Hãy dùng ElevenLabs (Creatify) hoặc ComfyUI S2V cho cảnh hát nhép.")
        model = req.model or self.model()
        img_b64 = base64.b64encode(Path(req.image_path).read_bytes()).decode()
        mime = _mime(req.image_path)
        forms = {"inlineData": {"inlineData": {"mimeType": mime, "data": img_b64}},
                 "bytesBase64Encoded": {"bytesBase64Encoded": img_b64, "mimeType": mime}}
        order = [self.cfg.get("image_format", "bytesBase64Encoded")]
        order += [k for k in forms if k not in order]
        params: dict = {"aspectRatio": "16:9", "durationSeconds": int(self.plan_duration(req.duration)),
                        "resolution": self.cfg.get("resolution", "1080p"),
                        "negativePrompt": (req.negative_prompt + ", subtitles, captions, on-screen text").strip(", "),
                        "personGeneration": self.cfg.get("person_generation", "allow_adult")}
        if req.seed is not None and self.cfg.get("send_seed", True):
            params["seed"] = int(req.seed) % 4294967295
        prompt = self.compose_prompt(req)
        last: ProviderError | None = None
        for fmt in order:
            for _ in range(5):
                body = {"instances": [{"prompt": prompt, "image": forms[fmt]}], "parameters": params}
                try:
                    d = self._req("POST", f"/v1beta/models/{model}:predictLongRunning", json=body, timeout=120).json()
                    if not d.get("name"):
                        raise ProviderRejected(f"Gemini API không trả mã operation: {str(d)[:200]}")
                    return d["name"]
                except ProviderError as e:
                    last = e
                    if self._drop_unsupported(e, params, ["seed", "negativePrompt", "personGeneration", "resolution"]):
                        continue
                    msg = (getattr(e, "api_message", "") or "").lower()
                    if getattr(e, "status_code", 0) == 400 and ("image" in msg or fmt.lower() in msg):
                        break  # thử dạng ảnh còn lại
                    raise
        raise last or ProviderError("Không gửi được yêu cầu Veo.")

    def _op(self, name: str) -> dict:
        return self._req("GET", f"/v1beta/{name}", timeout=30).json()

    @staticmethod
    def _samples(op: dict) -> tuple[list[dict], str]:
        resp = op.get("response") or {}
        gvr = resp.get("generateVideoResponse") or resp
        samples = gvr.get("generatedSamples") or gvr.get("generatedVideos") or gvr.get("videos") or []
        reasons = gvr.get("raiMediaFilteredReasons") or []
        return samples, "; ".join(reasons)

    def poll(self, provider_job_id: str) -> dict:
        op = self._op(provider_job_id)
        if not op.get("done"):
            return {"status": "running"}
        if op.get("error"):
            return {"status": "failed", "error": f"Veo báo lỗi: {op['error'].get('message', op['error'])}"}
        samples, reasons = self._samples(op)
        if not samples:
            return {"status": "failed", "error": "Google lọc video vì lý do an toàn" + (f": {reasons}" if reasons else "") +
                    ". Không tính phí lượt bị lọc; hãy sửa chỉ dẫn chuyển động rồi thử lại."}
        return {"status": "completed"}

    def fetch(self, provider_job_id: str, out_path: Path) -> MediaResult:
        op = self._op(provider_job_id)
        samples, _ = self._samples(op)
        if not samples:
            raise ProviderRejected("Kết quả Veo chưa sẵn sàng hoặc đã bị lọc.")
        v = samples[0].get("video") or samples[0]
        out_path = out_path.with_suffix(".mp4")
        if v.get("uri"):
            with httpx.stream("GET", v["uri"], headers={"x-goog-api-key": self._key()}, timeout=600,
                              follow_redirects=True) as r:
                if r.status_code >= 400:
                    raise ProviderRejected(f"Không tải được video Veo ({r.status_code}). Video trên máy chủ Google chỉ giữ 2 ngày.")
                with open(out_path, "wb") as f:
                    for chunk in r.iter_bytes():
                        f.write(chunk)
        elif v.get("bytesBase64Encoded") or v.get("encodedVideo"):
            out_path.write_bytes(base64.b64decode(v.get("bytesBase64Encoded") or v.get("encodedVideo")))
        else:
            raise ProviderRejected("Kết quả Veo không có đường dẫn video.")
        model = provider_job_id.split("/operations/")[0].split("models/")[-1]
        return MediaResult(path=out_path, model=model, params={"operation": provider_job_id})

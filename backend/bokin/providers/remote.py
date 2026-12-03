"""Dịch vụ ngoài: ComfyUI (GPU nội bộ) và ElevenLabs Flows (API chính thức).

Cả hai chạy bất đồng bộ: submit -> lưu ID phía dịch vụ -> poll -> tải kết quả.
"""
from __future__ import annotations

import base64
import copy
import json
import mimetypes
import os
import time
import uuid
from pathlib import Path

import httpx

from ..config import get_settings
from .base import BaseProvider, ImageRequest, MediaResult, ProviderError, ProviderNotConfigured, VideoRequest

_STATUS_CACHE: dict[str, tuple[float, tuple[bool, str]]] = {}


def _cached(key: str, fn, ttl: float = 30.0):
    now = time.time()
    if key in _STATUS_CACHE and now - _STATUS_CACHE[key][0] < ttl:
        return _STATUS_CACHE[key][1]
    val = fn()
    _STATUS_CACHE[key] = (now, val)
    return val


# =================================================================== ComfyUI

def fill_workflow(wf: dict, values: dict) -> dict:
    """Thay placeholder {{KEY}} trong workflow (định dạng API). Bỏ node LoadImage thiếu ảnh."""
    wf = copy.deepcopy(wf)
    wf.pop("_comment", None)
    missing_nodes = set()
    for nid, node in wf.items():
        if not isinstance(node, dict):
            continue
        for k, v in list(node.get("inputs", {}).items()):
            if isinstance(v, str) and "{{" in v:
                key = v.strip()[2:-2] if v.strip().startswith("{{") and v.strip().endswith("}}") else None
                if key is not None and key in values:
                    node["inputs"][k] = values[key]
                elif key is not None and key.startswith("IMAGE"):
                    missing_nodes.add(nid)
                else:
                    s = v
                    for kk, vv in values.items():
                        s = s.replace("{{" + kk + "}}", str(vv))
                    node["inputs"][k] = s
    for nid in missing_nodes:
        wf.pop(nid, None)
    for node in wf.values():
        if isinstance(node, dict):
            for k, v in list(node.get("inputs", {}).items()):
                if isinstance(v, list) and len(v) == 2 and str(v[0]) in missing_nodes:
                    del node["inputs"][k]
    return wf


class ComfyClient:
    def __init__(self, url: str, timeout: float = 60):
        self.url = url.rstrip("/")
        self.timeout = timeout

    def ping(self) -> tuple[bool, str]:
        try:
            r = httpx.get(f"{self.url}/system_stats", timeout=3)
            if r.status_code == 200:
                dev = (r.json().get("devices") or [{}])[0]
                return True, f"ComfyUI sẵn sàng ({dev.get('name', 'thiết bị không rõ')})"
            return False, f"ComfyUI trả lỗi {r.status_code}"
        except Exception:  # noqa: BLE001
            return False, f"Không kết nối được ComfyUI ở {self.url}"

    def upload(self, path: Path) -> str:
        name = f"bokin_{uuid.uuid4().hex[:10]}{Path(path).suffix.lower() or '.png'}"
        with open(path, "rb") as f:
            r = httpx.post(f"{self.url}/upload/image", files={"image": (name, f, mimetypes.guess_type(name)[0] or "image/png")},
                           data={"overwrite": "true", "type": "input"}, timeout=self.timeout)
        if r.status_code != 200:
            raise ProviderError(f"ComfyUI không nhận ảnh đầu vào: {r.status_code} {r.text[:200]}")
        d = r.json()
        return f"{d['subfolder']}/{d['name']}" if d.get("subfolder") else d["name"]

    def queue_prompt(self, wf: dict, prompt_id: str) -> str:
        r = httpx.post(f"{self.url}/prompt", json={"prompt": wf, "client_id": "bokin-mv-studio", "prompt_id": prompt_id},
                       timeout=self.timeout)
        if r.status_code != 200:
            raise ProviderError(f"ComfyUI từ chối workflow: {r.text[:500]}")
        d = r.json()
        if d.get("node_errors"):
            raise ProviderError(f"Workflow lỗi: {json.dumps(d['node_errors'])[:500]}")
        return d.get("prompt_id") or prompt_id

    def status(self, prompt_id: str) -> dict:
        r = httpx.get(f"{self.url}/history/{prompt_id}", timeout=self.timeout)
        h = r.json().get(prompt_id) if r.status_code == 200 else None
        if h:
            st = h.get("status", {})
            if st.get("status_str") == "error":
                msgs = [m for m in st.get("messages", []) if m and m[0] == "execution_error"]
                err = msgs[0][1].get("exception_message", "") if msgs else "lỗi thực thi"
                return {"status": "failed", "error": f"ComfyUI lỗi: {err}"}
            if st.get("completed", True):
                return {"status": "completed", "outputs": h.get("outputs", {})}
        q = httpx.get(f"{self.url}/queue", timeout=self.timeout).json()
        for item in q.get("queue_running", []):
            if item[1] == prompt_id:
                return {"status": "running"}
        for item in q.get("queue_pending", []):
            if item[1] == prompt_id:
                return {"status": "pending"}
        return {"status": "missing"}

    def download_first(self, outputs: dict, out_path: Path, kinds=(".png", ".jpg", ".jpeg", ".webp")) -> Path:
        for node in outputs.values():
            for key in ("images", "videos", "gifs", "animated", "video"):
                for item in node.get(key, []) or []:
                    if not isinstance(item, dict) or "filename" not in item:
                        continue
                    if not item["filename"].lower().endswith(kinds):
                        continue
                    r = httpx.get(f"{self.url}/view", params={"filename": item["filename"], "subfolder": item.get("subfolder", ""),
                                                              "type": item.get("type", "output")}, timeout=300)
                    if r.status_code == 200:
                        out_path = out_path.with_suffix(Path(item["filename"]).suffix.lower())
                        out_path.write_bytes(r.content)
                        return out_path
        raise ProviderError("ComfyUI chạy xong nhưng không có tệp kết quả phù hợp.")


def _uuid_for(client_ref: str) -> str:
    return str(uuid.uuid5(uuid.NAMESPACE_URL, "bokin:" + client_ref))


class ComfyBase(BaseProvider):
    is_async = True
    paid = False

    @property
    def client(self) -> ComfyClient:
        return ComfyClient(self.cfg.get("url", "http://127.0.0.1:8188"))

    def status(self):
        return _cached(f"comfy:{self.cfg.get('url')}", self.client.ping, 15)

    def _workflow(self, key: str) -> dict:
        p = get_settings().resolve_path(self.cfg.get(key) or "")
        if not p.exists():
            raise ProviderNotConfigured(f"Không thấy file workflow {p}")
        return json.loads(p.read_text(encoding="utf-8"))

    def poll(self, provider_job_id: str) -> dict:
        st = self.client.status(provider_job_id)
        if st["status"] == "missing":
            # có khe hở ngắn giữa lúc rời hàng đợi và lúc ghi lịch sử: chỉ báo lỗi khi mất liên tục
            misses = getattr(self, "_misses", {})
            misses[provider_job_id] = misses.get(provider_job_id, 0) + 1
            self._misses = misses
            if misses[provider_job_id] >= int(self.cfg.get("missing_polls", 5)):
                return {"status": "failed", "error": "ComfyUI không còn giữ yêu cầu này (có thể đã khởi động lại)."}
            return {"status": "pending"}
        return st

    def find(self, client_ref: str, job: dict) -> str | None:
        pid = _uuid_for(client_ref)
        try:
            st = self.client.status(pid)
        except Exception:  # noqa: BLE001
            return None
        return pid if st["status"] != "missing" else None


class ComfyImageProvider(ComfyBase):
    name = "comfyui"
    label = "ComfyUI trên GPU (Qwen-Image / Qwen-Image-Edit-2509)"
    service = "image"
    supports_refs = True
    max_refs = 3
    description = "Dùng workflow ComfyUI có sẵn. Khi có ảnh tham chiếu dùng Qwen-Image-Edit-2509 (tối đa 3 ảnh)."

    def submit(self, req: ImageRequest, client_ref: str) -> str:
        c = self.client
        refs = req.ref_paths[: self.max_refs]
        wf = self._workflow("workflow_with_refs" if refs else "workflow")
        values = {"PROMPT": req.prompt, "NEGATIVE": req.negative_prompt or " ", "SEED": int(req.seed or 0),
                  "WIDTH": int(self.cfg.get("width", 1664)), "HEIGHT": int(self.cfg.get("height", 928))}
        for i, p in enumerate(refs, 1):
            values[f"IMAGE_{i}"] = c.upload(p)
        return c.queue_prompt(fill_workflow(wf, values), _uuid_for(client_ref))

    def fetch(self, provider_job_id: str, out_path: Path) -> MediaResult:
        st = self.client.status(provider_job_id)
        if st["status"] != "completed":
            raise ProviderError("Kết quả ComfyUI chưa sẵn sàng.")
        p = self.client.download_first(st["outputs"], out_path)
        return MediaResult(path=p, model=Path(self.cfg.get("workflow", "")).stem)


class ComfyVideoProvider(ComfyBase):
    name = "comfyui"
    label = "ComfyUI trên GPU (Wan2.2 ảnh→video; hát nhép: Wan2.2 S2V)"
    service = "video"
    description = "Workflow Wan2.2 TI2V-5B / I2V-A14B. Ảnh đã duyệt được tải lên làm khung đầu."

    @property
    def supports_lipsync(self) -> bool:  # type: ignore[override]
        p = self.cfg.get("workflow_lipsync")
        return bool(p) and get_settings().resolve_path(p).exists()

    def extra_info(self):
        fps = int(self.cfg.get("fps", 24))
        return {"max_seconds": round(int(self.cfg.get("max_frames", 121)) / fps, 2), "fixed_durations": None,
                "lipsync_max_seconds": round(int(self.cfg.get("lipsync_max_frames", 77)) / int(self.cfg.get("lipsync_fps", 16)), 2)}

    def plan_duration(self, scene_seconds: float, lipsync: bool = False) -> float:
        if lipsync and self.supports_lipsync:
            return min(scene_seconds, int(self.cfg.get("lipsync_max_frames", 77)) / int(self.cfg.get("lipsync_fps", 16)))
        fps = int(self.cfg.get("fps", 24))
        return min(scene_seconds, int(self.cfg.get("max_frames", 121)) / fps)

    @property
    def supports_video_lipsync(self) -> bool:  # type: ignore[override]
        p = self.cfg.get("workflow_lipsync_video")
        return bool(p) and get_settings().resolve_path(p).exists()

    def submit(self, req: VideoRequest, client_ref: str) -> str:
        c = self.client
        if req.video_path and req.audio_path and req.lipsync:
            # bước 2: hát nhép trên clip nền có sẵn (Veo/Flow...) — vd workflow LatentSync trên GPU
            if not self.supports_video_lipsync:
                raise ProviderError("Chưa cấu hình workflow hát nhép trên clip (workflow_lipsync_video) cho ComfyUI.")
            values = {"PROMPT": req.prompt, "SEED": int(req.seed or 0) % (2**32), "FPS": int(self.cfg.get("fps", 24)),
                      "VIDEO": c.upload(req.video_path), "AUDIO": c.upload(req.audio_path)}
            return c.queue_prompt(fill_workflow(self._workflow("workflow_lipsync_video"), values), _uuid_for(client_ref))
        lip = bool(req.lipsync and req.audio_path and self.supports_lipsync)
        # Wan2.2 S2V căn tiếng ở 16 fps cố định; Wan2.2 TI2V chạy 24 fps
        fps = int(self.cfg.get("lipsync_fps", 16)) if lip else int(self.cfg.get("fps", 24))
        cap = int(self.cfg.get("lipsync_max_frames", 77)) if lip else int(self.cfg.get("max_frames", 121))
        frames = int(round(req.duration * fps))
        frames = min(cap, max(17, frames + (4 - (frames - 1) % 4) % 4))  # 4n+1
        w = int(self.cfg.get("lipsync_width", 832)) if lip else int(self.cfg.get("width", 1280))
        h = int(self.cfg.get("lipsync_height", 480)) if lip else int(self.cfg.get("height", 704))
        values = {"PROMPT": req.prompt, "NEGATIVE": req.negative_prompt or " ", "SEED": int(req.seed or 0),
                  "WIDTH": w, "HEIGHT": h, "FRAMES": frames, "FPS": fps, "IMAGE": c.upload(req.image_path)}
        wf_key = "workflow"
        if lip:
            values["AUDIO"] = c.upload(req.audio_path)  # ComfyUI nhận audio qua /upload/image (LoadAudio đọc thư mục input)
            wf_key = "workflow_lipsync"
        return c.queue_prompt(fill_workflow(self._workflow(wf_key), values), _uuid_for(client_ref))

    def fetch(self, provider_job_id: str, out_path: Path) -> MediaResult:
        st = self.client.status(provider_job_id)
        if st["status"] != "completed":
            raise ProviderError("Kết quả ComfyUI chưa sẵn sàng.")
        p = self.client.download_first(st["outputs"], out_path, kinds=(".mp4", ".webm", ".mov", ".mkv"))
        return MediaResult(path=p, model=Path(self.cfg.get("workflow", "")).stem)


# =================================================================== ElevenLabs Flows

class ElevenLabsBase(BaseProvider):
    is_async = True
    paid = True
    kind = "image"

    def _key(self) -> str:
        env = self.cfg.get("api_key_env") or "ELEVENLABS_API_KEY"
        key = os.environ.get(env)
        if not key and not os.environ.get("BOKIN_ELEVENLABS_VIA_PROXY"):
            raise ProviderNotConfigured(f"Chưa đặt biến môi trường {env} cho ElevenLabs.")
        return key or "proxy-injected"

    def _req(self, method: str, path: str, **kw) -> httpx.Response:
        url = self.cfg.get("base_url", "https://api.elevenlabs.io").rstrip("/") + path
        r = httpx.request(method, url, headers={"xi-api-key": self._key()}, timeout=kw.pop("timeout", 120), **kw)
        if r.status_code in (401, 403):
            try:
                det = r.json().get("detail", {})
            except Exception:  # noqa: BLE001
                det = {}
            code = det.get("code") or det.get("status")
            if code == "quota_exceeded":
                raise ProviderError(f"ElevenLabs: hết credit ({det.get('message', '')})")
            if "permission" in (det.get("message") or "") or code == "unauthorized":
                raise ProviderNotConfigured(f"ElevenLabs: khóa API thiếu quyền — {det.get('message', r.text[:200])}")
            raise ProviderError(f"ElevenLabs từ chối ({r.status_code}): {r.text[:300]}")
        if r.status_code >= 400:
            raise ProviderError(f"ElevenLabs lỗi {r.status_code}: {r.text[:400]}")
        return r

    def status(self):
        def check():
            try:
                self._req("GET", f"/v1/flows/{self.kind}", params={"page_size": 1}, timeout=8)
                return True, f"ElevenLabs sẵn sàng (model {self.cfg.get('model')})"
            except ProviderError as e:
                return False, str(e)
            except Exception as e:  # noqa: BLE001
                return False, f"Không kết nối được ElevenLabs: {type(e).__name__}"
        return _cached(f"el:{self.kind}", check, 60)

    @staticmethod
    def _inline(path: Path) -> dict:
        mime = mimetypes.guess_type(str(path))[0] or "image/png"
        if mime not in ("image/jpeg", "image/png", "image/webp"):
            mime = "image/png"
        return {"type": "inline_base64", "content_base64": base64.b64encode(Path(path).read_bytes()).decode(), "mime_type": mime}

    def poll(self, provider_job_id: str) -> dict:
        d = self._req("GET", f"/v1/flows/{self.kind}/{provider_job_id}").json()
        st = d.get("status")
        if st == "completed":
            return {"status": "completed"}
        if st == "failed":
            return {"status": "failed", "error": f"{d.get('failure_reason')}: {d.get('error_message')}"}
        return {"status": "running" if st == "generating" else "pending"}

    def fetch(self, provider_job_id: str, out_path: Path) -> MediaResult:
        d = self._req("GET", f"/v1/flows/{self.kind}/{provider_job_id}").json()
        if d.get("status") != "completed":
            raise ProviderError("Kết quả ElevenLabs chưa sẵn sàng.")
        ext = mimetypes.guess_extension(d.get("content_mime_type") or "") or (".png" if self.kind == "image" else ".mp4")
        out_path = out_path.with_suffix(".jpg" if ext == ".jpe" else ext)
        with httpx.stream("GET", d["content_url"], timeout=600) as r:
            r.raise_for_status()
            with open(out_path, "wb") as f:
                for chunk in r.iter_bytes():
                    f.write(chunk)
        return MediaResult(path=out_path, model=self.cfg.get("model", ""), params={"generation_id": provider_job_id})


class ElevenLabsImageProvider(ElevenLabsBase):
    name = "elevenlabs"
    label = "ElevenLabs Flows (Gemini / Seedream / GPT Image)"
    service = "image"
    supports_refs = True
    max_refs = 6
    description = "API chính thức, tính phí theo credit ElevenLabs. Truyền ảnh tham chiếu thật (inline)."

    def submit(self, req: ImageRequest, client_ref: str) -> str:
        model = req.model or self.cfg.get("model", "gemini-3.1-flash-image")
        body: dict = {"model_id": model, "prompt": req.prompt}
        if req.ref_paths:
            body["images"] = [self._inline(p) for p in req.ref_paths[: int(self.cfg.get("max_refs", 6))]]
        if model.startswith(("gemini", "gpt-image-2", "bytedance-seedream")):
            body["aspect_ratio"] = "16:9"
        if self.cfg.get("resolution") and model.startswith(("gemini-3", "gpt-image-2", "bytedance-seedream")):
            body["resolution"] = self.cfg["resolution"]
        if model.startswith("bytedance-seedream") and req.seed is not None:
            body["seed"] = int(req.seed)
        d = self._req("POST", "/v1/flows/image", json=body).json()
        return d["id"]


class ElevenLabsVideoProvider(ElevenLabsBase):
    name = "elevenlabs"
    label = "ElevenLabs Flows (Veo 3.1 / Seedance 2; hát nhép: Creatify Aurora)"
    service = "video"
    kind = "video"
    supports_lipsync = True
    description = "API chính thức. Ảnh đã duyệt gửi làm khung đầu (start_frame); tắt âm thanh do model tự sinh."

    def _durations(self) -> list[int] | None:
        m = self.cfg.get("model", "")
        if m.startswith("veo"):
            return [4, 6, 8]
        return None

    def extra_info(self):
        d = self._durations()
        return {"max_seconds": max(d) if d else 12, "fixed_durations": d}

    def plan_duration(self, scene_seconds: float, lipsync: bool = False) -> float:
        if lipsync:
            return float(scene_seconds)  # Creatify: clip dài đúng bằng đoạn audio
        d = self._durations()
        if d:
            return float(next((x for x in d if x >= scene_seconds - 0.05), d[-1]))
        return float(min(12, max(4, int(-(-scene_seconds // 1)))))

    @staticmethod
    def _inline_audio(path: Path) -> dict:
        mime = "audio/wav" if str(path).lower().endswith(".wav") else "audio/mpeg"
        return {"type": "inline_base64", "content_base64": base64.b64encode(Path(path).read_bytes()).decode(), "mime_type": mime}

    def submit(self, req: VideoRequest, client_ref: str) -> str:
        if req.lipsync and req.audio_path:
            # hát nhép: ảnh đã duyệt + đúng đoạn nhạc của cảnh
            body = {"model_id": self.cfg.get("lipsync_model", "creatify-aurora-2"), "image": self._inline(req.image_path),
                    "audio": self._inline_audio(req.audio_path), "resolution": self.cfg.get("lipsync_resolution", "1080p")}
            return self._req("POST", "/v1/flows/video", json=body).json()["id"]
        model = req.model or self.cfg.get("model", "veo-3.1-fast-generate-001")
        body: dict = {"model_id": model, "prompt": req.prompt, "start_frame": self._inline(req.image_path),
                      "duration_secs": int(self.plan_duration(req.duration)), "aspect_ratio": "16:9",
                      "generate_audio": False}
        if self.cfg.get("resolution"):
            body["resolution"] = self.cfg["resolution"]
        if req.seed is not None:
            body["seed"] = int(req.seed)
        if req.negative_prompt and model.startswith("veo"):
            body["negative_prompt"] = req.negative_prompt
        d = self._req("POST", "/v1/flows/video", json=body).json()
        return d["id"]

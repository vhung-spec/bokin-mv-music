"""Google Flow TỰ ĐỘNG bằng credit gói: việc được giao cho trình chạy nền (tools/flow_agent) — Chrome chạy nền,
không hiện giao diện Flow; tệp kết quả gửi thẳng về app.

Dùng chung hàng đợi tác vụ của app (bất đồng bộ): submit = tạo việc cho trình chạy (mã việc là "mã phía dịch vụ"),
poll = đọc trạng thái việc, fetch = lấy tệp trình chạy đã gửi về.
"""
from __future__ import annotations

import shutil
import time
from pathlib import Path

from .. import storage
from .base import BaseProvider, ImageRequest, MediaResult, ProviderError, ProviderRejected, VideoRequest

FLOW_URL = "https://labs.google/fx/tools/flow"


def _api():
    from .. import flow_agent_api
    return flow_agent_api


class FlowAutoBase(BaseProvider):
    is_ai = True
    is_async = True
    paid = False          # trừ credit gói Google AI, không tính tiền API
    kind = "image"

    def status(self):
        try:
            ags = [a for a in _api().agents() if a["online"]]
        except Exception as e:  # noqa: BLE001
            return False, f"Không đọc được trạng thái trình chạy: {type(e).__name__}"
        if not ags:
            import os
            env = _api().cfg()["token_env"]
            if not os.environ.get(env):
                return False, f"Máy chủ chưa đặt {env} — chưa bật trình chạy Google Flow (xem Cài đặt dịch vụ)"
            return True, ("Trình chạy Google Flow chưa bật — việc sẽ chờ trong hàng đợi và tự chạy khi trình chạy bật "
                          "(hoặc dùng 'Google Flow — làm thủ công').")
        a = ags[0]
        if a.get("needs_attention"):
            return False, f"Trình chạy cần xử lý: {a.get('message') or 'Google yêu cầu đăng nhập/xác minh'}"
        if a.get("logged_in") is False:
            return False, "Trình chạy chưa đăng nhập Google — chạy 'flow_agent login' trên máy đó"
        extra = f", credit: {a['credits']}" if a.get("credits") else ""
        return True, f"Trình chạy Flow đang chạy nền trên {a.get('machine') or a['id']}{extra}"

    def extra_info(self):
        return {"flow_url": FLOW_URL, "queue": _api().queue_stats()}

    def _payload(self, req, client_ref: str) -> dict:  # pragma: no cover
        raise NotImplementedError

    def submit(self, req, client_ref: str) -> str:
        from ..db import get_db
        job = get_db().get("jobs", client_ref)
        if not job:
            raise ProviderRejected("Không thấy tác vụ")
        return _api().create_task(job, self.kind, self._payload(req, job))

    def find(self, client_ref: str, job: dict) -> str | None:
        t = _api().task_for_job(client_ref)
        return t["id"] if t else None

    def poll(self, provider_job_id: str) -> dict:
        t = _api().task(provider_job_id)
        st = t["status"]
        if st == "done":
            return {"status": "completed"}
        if st == "failed":
            return {"status": "failed", "error": f"Google Flow: {t.get('error') or 'lỗi không rõ'}"}
        if st == "cancelled":
            return {"status": "failed", "error": "Việc Flow đã bị hủy"}
        if _api().is_stale(t):
            spent = st in ("submitting", "submitted")
            _api()._update(provider_job_id, status="failed", finished_at=time.strftime("%Y-%m-%dT%H:%M:%S"),
                           error="Trình chạy mất kết nối giữa chừng" + (" — có thể đã trừ credit; xem trong Flow trước khi tạo lại" if spent else ""))
            return {"status": "failed", "error": "Trình chạy Google Flow mất kết nối giữa chừng" +
                    (". Có thể đã trừ credit: mở dự án trong Flow để lấy kết quả (kéo vào Bảng Google Flow) trước khi tạo lại." if spent else ".")}
        msg = {"queued": "Đang chờ trình chạy Google Flow", "claimed": "Trình chạy đã nhận việc"}.get(st, t.get("message") or "")
        return {"status": "pending" if st == "queued" else "running", "progress": t.get("progress") or 0, "message": msg}

    def fetch(self, provider_job_id: str, out_path: Path) -> MediaResult:
        t = _api().task(provider_job_id)
        src = _api().media_path(t)
        if not src or not src.exists():
            raise ProviderError("Chưa có tệp kết quả từ trình chạy Flow.")
        out_path = out_path.with_suffix(src.suffix)
        shutil.copy2(src, out_path)
        return MediaResult(path=out_path, model="Google Flow (credit gói)" + (f" · {t['payload'].get('model')}" if t["payload"].get("model") else ""),
                           params={"flow_task": provider_job_id, "flow_ref": t.get("flow_ref"), "agent": t.get("agent_id")})


def _project_meta(scene_id: str | None) -> dict:
    from .. import service as S
    from ..db import get_db
    if not scene_id:
        return {}
    s = get_db().get("scenes", scene_id)
    if not s:
        return {}
    p = S.get_project(s["project_id"])
    num = next((i for i, x in enumerate(S.alive_scenes(p["id"]), 1) if x["id"] == scene_id), 0)
    return {"project_name": f"BOKIN · {p['name']}"[:80], "scene_code": f"C{num:02d}"}


class FlowAutoImageProvider(FlowAutoBase):
    name = "flow_auto"
    label = "Google Flow — tự động, Chrome chạy nền (credit gói)"
    service = "image"
    kind = "image"
    supports_refs = True
    max_refs = 3
    description = ("Trình chạy nền mở Google Flow bằng Chrome đã đăng nhập (không hiện giao diện), tạo ảnh 16:9 kèm ảnh "
                   "tham chiếu nhân vật làm Ingredients, gửi ảnh về app. Trừ credit gói Google AI, không tính tiền API.")

    def _payload(self, req: ImageRequest, job: dict) -> dict:
        prompt = req.prompt.rstrip(". ") + ". Aspect ratio 16:9, photorealistic cinematic film still, no text, no watermark."
        inputs = [{"role": "reference", "name": Path(p).name, "path": storage.rel(Path(p))} for p in req.ref_paths[: self.max_refs]]
        return {"prompt": prompt, "aspect": "16:9", "model": self.cfg.get("model", ""), "count": 1, "inputs": inputs,
                **_project_meta(job.get("scene_id"))}


class FlowAutoVideoProvider(FlowAutoBase):
    name = "flow_auto"
    label = "Google Flow — tự động, Chrome chạy nền (credit gói)"
    service = "video"
    kind = "video"
    description = ("Trình chạy nền mở Google Flow (Frames to Video) bằng Chrome đã đăng nhập, dùng ảnh đã duyệt làm khung đầu, "
                   "gửi clip về app và gắn đúng ảnh. Trừ credit gói Google AI, không tính tiền API.")

    def extra_info(self):
        return {**super().extra_info(), "max_seconds": 8, "fixed_durations": [8]}

    def plan_duration(self, scene_seconds: float, lipsync: bool = False) -> float:
        return 8.0

    def _payload(self, req: VideoRequest, job: dict) -> dict:
        if req.lipsync:
            raise ProviderRejected("Google Flow không hát nhép theo audio có sẵn; dùng ElevenLabs hoặc ComfyUI S2V cho cảnh hát nhép.")
        from .google import GoogleVideoProvider
        prompt = GoogleVideoProvider({}).compose_prompt(req)
        return {"prompt": prompt, "aspect": "16:9", "duration": 8, "model": self.cfg.get("model", ""), "count": 1,
                "inputs": [{"role": "first_frame", "name": Path(req.image_path).name, "path": storage.rel(Path(req.image_path))}],
                **_project_meta(job.get("scene_id"))}

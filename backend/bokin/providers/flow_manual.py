"""Google Flow — làm THỦ CÔNG bằng credit gói Google AI Pro/Ultra (Flow không có API).

Hai "dịch vụ" này không gọi máy chủ nào: chọn chúng thì app mở Bảng Google Flow (prompt, ảnh tham chiếu,
ảnh khung đầu, nút tải lên) để người dựng tạo trong Flow rồi nhập kết quả về. Không tốn tiền API.
"""
from __future__ import annotations

from .base import BaseProvider, ProviderRejected

FLOW_URL = "https://labs.google/fx/tools/flow"
MSG = "Google Flow làm thủ công: mở Bảng Google Flow, tạo trong Flow bằng credit gói rồi nhập kết quả về."


class FlowImageProvider(BaseProvider):
    name = "flow"
    label = "Google Flow — dùng credit gói (làm thủ công)"
    service = "image"
    is_ai = True
    manual = True
    supports_refs = True
    max_refs = 3
    description = ("Tạo ảnh trong Google Flow (Nano Banana) bằng credit gói Google AI. App chuẩn bị prompt + ảnh tham chiếu "
                   "nhân vật cho từng cảnh; tải ảnh về rồi kéo vào Bảng Google Flow, app tự gắn đúng cảnh.")

    def status(self):
        return True, "Làm trong Google Flow (không qua API, không tốn tiền API)"

    def extra_info(self):
        return {"flow_url": FLOW_URL}

    def run(self, req, out_path, progress):
        raise ProviderRejected(MSG)


class FlowVideoProvider(FlowImageProvider):
    service = "video"
    supports_refs = False
    max_refs = 0
    description = ("Tạo video trong Google Flow (Veo, Frames to Video) bằng credit gói. App đưa ảnh đã duyệt làm khung đầu + "
                   "prompt chuyển động; tải MP4 về rồi kéo vào Bảng Google Flow, app tự gắn đúng cảnh và đúng ảnh.")

    def extra_info(self):
        return {"flow_url": FLOW_URL, "max_seconds": 8, "fixed_durations": [8]}

    def plan_duration(self, scene_seconds: float, lipsync: bool = False) -> float:
        return 8.0

    def submit(self, req, client_ref):
        raise ProviderRejected(MSG)

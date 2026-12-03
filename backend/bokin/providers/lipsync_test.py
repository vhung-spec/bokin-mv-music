"""Khẩu hình KIỂM TRA ĐỒNG BỘ (không phải AI, không dùng cho bản phát hành).

Vẽ một miệng mở/khép theo đúng độ lớn giọng hát của đoạn audio (stem hoặc bản phối) lên ảnh ca sĩ đã duyệt.
Mục đích duy nhất: kiểm tra CHUỖI THỜI GIAN của chế độ hát nhép từ đầu đến cuối — cắt đúng đoạn audio theo mốc
tuyệt đối, tạo clip, ghép 1x có dịch khung, đo lệch ở đầu/giữa/cuối bài — khi chưa có dịch vụ hát nhép thật.
Mặc định ẩn; bật bằng [lipsync] test_provider = true. Clip ghi là không phải AI trong số liệu.
"""
from __future__ import annotations

import subprocess
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

from .base import BaseProvider, MediaResult, ProviderError, VideoRequest

FPS = 24


def _envelope(audio: Path, frames: int, sr: int = 16000) -> np.ndarray:
    # dải giọng 150–4000 Hz (như model hát nhép "nghe" giọng), không theo trống/bass
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(audio), "-af", "highpass=f=150,lowpass=f=4000",
                          "-ac", "1", "-ar", str(sr), "-f", "s16le", "-"],
                         capture_output=True, check=True).stdout
    x = np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0
    hop = sr / FPS
    # cửa sổ 1 khung CĂN GIỮA thời điểm khung hình (miệng ở khung i = tiếng tại i/FPS), không lệch nửa khung
    env = np.array([np.sqrt(np.mean(x[max(0, int((i - 0.5) * hop)):int((i + 0.5) * hop)] ** 2))
                    if int(i * hop) < len(x) else 0.0 for i in range(frames)])
    if env.max() > 0:
        floor = np.percentile(env, 20)
        env = np.clip((env - floor) / (np.percentile(env, 97) - floor + 1e-9), 0, 1)
    return env


def _face_box(img: Image.Image) -> tuple[int, int, int, int]:
    try:
        import cv2
        g = np.array(img.convert("L"))
        cas = cv2.CascadeClassifier(cv2.data.haarcascades + "haarcascade_frontalface_default.xml")
        faces = cas.detectMultiScale(g, 1.1, 5, minSize=(max(40, g.shape[1] // 20),) * 2)
        if len(faces):
            x, y, w, h = max(faces, key=lambda f: f[2] * f[3])
            return int(x), int(y), int(w), int(h)
    except Exception:  # noqa: BLE001
        pass
    W, H = img.size
    return int(W * 0.4), int(H * 0.25), int(W * 0.2), int(H * 0.35)


class LipsyncTestProvider(BaseProvider):
    name = "lipsync_test"
    label = "Khẩu hình kiểm tra đồng bộ (KHÔNG phải AI — chỉ để thử mốc thời gian)"
    service = "video"
    is_ai = False
    supports_lipsync = True
    description = ("Vẽ miệng mở/khép theo đúng độ lớn giọng của đoạn audio lên ảnh đã duyệt, để kiểm tra mốc thời gian "
                   "hát nhép (cắt audio, ghép 1x, dịch khung, lệch đầu/giữa/cuối). Không dùng cho bản phát hành.")

    def plan_duration(self, scene_seconds: float, lipsync: bool = False) -> float:
        return round(scene_seconds, 3)

    def extra_info(self):
        return {"max_seconds": 600, "lipsync_max_seconds": 600}

    def run(self, req: VideoRequest, out_path: Path, progress) -> MediaResult:
        if not req.audio_path or not req.image_path:
            raise ProviderError("Cần ảnh đã duyệt và đoạn audio của cảnh.")
        dur = float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0",
                                    str(req.audio_path)], capture_output=True, text=True).stdout.strip() or 0)
        frames = max(1, int(round(dur * FPS)))
        base = Image.open(req.image_path).convert("RGB")
        if base.width > 1280:
            base = base.resize((1280, int(base.height * 1280 / base.width)))
        base = base.resize((base.width // 2 * 2, base.height // 2 * 2))
        x, y, w, h = _face_box(base)
        cx, cy = x + w / 2, y + h * 0.78   # miệng ở khoảng 3/4 chiều cao mặt
        mw, mh = w * 0.34, h * 0.20
        env = _envelope(req.audio_path, frames)
        out_path = out_path.with_suffix(".mp4")
        p = subprocess.Popen(["ffmpeg", "-y", "-v", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{base.width}x{base.height}",
                              "-r", str(FPS), "-i", "-", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", "20", str(out_path)],
                             stdin=subprocess.PIPE)
        for i in range(frames):
            o = float(env[i])
            im = base.copy()
            d = ImageDraw.Draw(im)
            hh = 2 + mh * o
            # mảng da cố định quanh miệng: miệng tối luôn nổi rõ trên mọi nền (ảnh phác thảo tối, áo đen...)
            d.ellipse([cx - mw * 0.85, cy - mh * 0.95, cx + mw * 0.85, cy + mh * 0.95], fill=(222, 180, 155))
            d.ellipse([cx - mw / 2, cy - hh / 2, cx + mw / 2, cy + hh / 2], fill=(60, 18, 22), outline=(150, 60, 60), width=3)
            if o > 0.25:
                d.rectangle([cx - mw * 0.32, cy - hh / 2 + 1, cx + mw * 0.32, cy - hh / 2 + max(2, hh * 0.18)], fill=(235, 230, 220))
            p.stdin.write(im.tobytes())  # type: ignore[union-attr]
            if i % 48 == 0:
                progress(0.1 + 0.85 * i / frames, f"Đang vẽ khẩu hình kiểm tra {i}/{frames} khung")
        p.stdin.close()  # type: ignore[union-attr]
        if p.wait() != 0:
            raise ProviderError("Không tạo được clip khẩu hình kiểm tra")
        W, H = base.size
        return MediaResult(path=out_path, model="khau-hinh-kiem-tra",
                           params={"face_box": [x, y, w, h], "face_box_rel": [x / W, y / H, w / W, h / H], "frames": frames})

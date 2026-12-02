"""Chuyển động máy quay cục bộ (FFmpeg + Pillow, KHÔNG dùng AI).

Tạo clip từ đúng tệp ảnh đã duyệt bằng chuyển động máy quay mô phỏng (đẩy vào,
kéo ra, lia, nâng/hạ, rung tay, đung đưa nhẹ khi có gió). Không sinh chuyển
động của nhân vật. Dùng khi chưa có GPU/API, hoặc cho cảnh cần giữ ảnh tĩnh.
Mỗi seed cho một biến thể khác nhau (hướng, biên độ, nhịp).
"""
from __future__ import annotations

import math
import random
import re
import subprocess
from pathlib import Path

from PIL import Image

from .base import BaseProvider, MediaResult, ProviderError, VideoRequest

W, H, FPS = 1920, 1080, 24


def parse_camera(text: str) -> dict:
    t = (text or "").lower()
    plan = {"zoom": 0.0, "pan_x": 0.0, "pan_y": 0.0, "shake": 0.0, "sway": 0.0}
    if re.search(r"đẩy|zoom in|tiến (vào|lại)|dolly in|tiến gần|áp sát|push", t):
        plan["zoom"] = 1.0
    if re.search(r"kéo (ra|lùi)|zoom out|lùi ra|dolly out|rời xa|pull", t):
        plan["zoom"] = -1.0
    if re.search(r"lia (sang )?trái|sang trái|phải sang trái|pan left", t):
        plan["pan_x"] = -1.0
    elif re.search(r"lia (sang )?phải|sang phải|trái sang phải|pan right|lia", t):
        plan["pan_x"] = 1.0
    if re.search(r"nâng|ngước lên|tilt up|lên cao|cẩu lên", t):
        plan["pan_y"] = -1.0
    elif re.search(r"hạ xuống|tilt down|cúi xuống", t):
        plan["pan_y"] = 1.0
    if re.search(r"cầm tay|rung|handheld", t):
        plan["shake"] = 1.0
    if re.search(r"gió|lay|đung đưa|bay nhẹ|phất phơ", t):
        plan["sway"] = 1.0
    if re.search(r"cố định|đứng yên|tĩnh|static|locked", t) and plan["zoom"] == 0 and plan["pan_x"] == 0:
        plan["zoom"] = 0.25  # thở rất nhẹ để không đứng hình hoàn toàn
    if not any(plan.values()):
        plan["zoom"] = 0.6
    return plan


def ease(x: float) -> float:
    return 0.5 - 0.5 * math.cos(math.pi * max(0.0, min(1.0, x)))


class LocalMotionProvider(BaseProvider):
    name = "local_motion"
    label = "Chuyển động máy quay cục bộ (không AI, miễn phí)"
    service = "video"
    is_ai = False
    description = ("Mô phỏng máy quay (đẩy/kéo/lia/rung, đung đưa nhẹ khi có gió) trên đúng ảnh đã duyệt. "
                   "Không tạo chuyển động nhân vật — dùng khi chưa có GPU/API.")

    def extra_info(self):
        return {"max_seconds": float(self.cfg.get("max_seconds", 30)), "fixed_durations": None}

    def plan_duration(self, scene_seconds: float, lipsync: bool = False) -> float:
        return round(min(float(self.cfg.get("max_seconds", 30)), scene_seconds + 0.5), 3)

    def run(self, req: VideoRequest, out_path: Path, progress) -> MediaResult:
        rng = random.Random(req.seed or 0)
        cam_text = " ".join([req.motion.get("camera", ""), req.motion.get("environment", ""), req.prompt])
        plan = parse_camera(cam_text)
        # biến thể theo seed
        z_amt = 0.06 + rng.random() * 0.10
        p_amt = 0.04 + rng.random() * 0.06
        if plan["pan_x"] == 0 and plan["zoom"] != 0 and rng.random() < 0.5:
            plan["pan_x"] = rng.choice([-0.35, 0.35])
        phase = rng.random() * 6.28
        src = Image.open(req.image_path).convert("RGB")
        sw, sh = src.size
        # khung 16:9 lớn nhất trong ảnh nguồn
        if sw / sh > W / H:
            base_h, base_w = sh, sh * W / H
        else:
            base_w, base_h = sw, sw * H / W
        n = max(1, int(round(req.duration * FPS)))
        cmd = ["ffmpeg", "-y", "-v", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}", "-r", str(FPS),
               "-i", "-", "-c:v", "libx264", "-preset", "veryfast", "-crf", "17", "-pix_fmt", "yuv420p", str(out_path)]
        proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stderr=subprocess.PIPE)
        try:
            for i in range(n):
                x = ease(i / max(1, n - 1))
                tt = i / FPS
                zmax = 1.0 + z_amt * abs(plan["zoom"])
                z = 1.0 + (zmax - 1.0) * (x if plan["zoom"] >= 0 else 1 - x)
                z = max(z, 1.0 + p_amt * (abs(plan["pan_x"]) + abs(plan["pan_y"])))  # đủ chỗ để lia
                cw, ch = base_w / z, base_h / z
                cx = sw / 2 + plan["pan_x"] * (x - 0.5) * (base_w - cw)
                cy = sh / 2 + plan["pan_y"] * (x - 0.5) * (base_h - ch)
                ang = 0.0
                if plan["shake"]:
                    cx += math.sin(tt * 2.1 + phase) * cw * 0.004 + math.sin(tt * 5.3) * cw * 0.0015
                    cy += math.cos(tt * 1.7 + phase) * ch * 0.004
                if plan["sway"]:
                    ang = math.sin(tt * 1.3 + phase) * 0.35
                    cx += math.sin(tt * 0.9 + phase) * cw * 0.006
                cx = min(max(cx, cw / 2), sw - cw / 2)
                cy = min(max(cy, ch / 2), sh - ch / 2)
                s = cw / W
                a = math.radians(ang)
                ca, sa = math.cos(a) * s, math.sin(a) * s
                # ánh xạ điểm đầu ra -> điểm nguồn (quay quanh tâm khung)
                c0 = cx - ca * W / 2 + sa * H / 2
                c1 = cy - sa * W / 2 - ca * H / 2
                frame = src.transform((W, H), Image.AFFINE, (ca, -sa, c0, sa, ca, c1), resample=Image.BILINEAR)
                proc.stdin.write(frame.tobytes())  # type: ignore[union-attr]
                if i % 12 == 0:
                    progress(0.05 + 0.9 * i / n, f"Đang dựng chuyển động {i}/{n} khung")
            proc.stdin.close()  # type: ignore[union-attr]
            if proc.wait(timeout=600) != 0:
                raise ProviderError(f"FFmpeg lỗi: {proc.stderr.read().decode()[-400:]}")  # type: ignore[union-attr]
        except BrokenPipeError as e:
            raise ProviderError(f"FFmpeg dừng bất thường: {proc.stderr.read().decode()[-400:]}") from e  # type: ignore[union-attr]
        return MediaResult(path=out_path, model="local-camera-v1", seed=req.seed,
                           params={"camera_plan": plan, "zoom_amount": round(z_amt, 3), "frames": n})

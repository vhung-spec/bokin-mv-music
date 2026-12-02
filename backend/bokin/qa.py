"""Kiểm tra chất lượng tự động cho ảnh/clip đã duyệt.

- Ảnh: quá tối/quá sáng; số khuôn mặt so với số nhân vật trong mô tả (phát hiện "thừa người");
  độ giống gương mặt với ảnh tham chiếu nhân vật (ước lượng bằng CLIP) để cảnh báo "đổi mặt".
  Phần khuôn mặt cần máy chủ ảnh cục bộ (tools/local_image_server.py /analyze); không có thì bỏ qua.
- Clip: đoạn khung đen, đoạn đứng hình (FFmpeg blackdetect / freezedetect).
Kết quả lưu vào scene.data.qa để giao diện hiện cảnh báo trên dải cảnh.
"""
from __future__ import annotations

import base64
import re
import subprocess
from pathlib import Path

import httpx
from PIL import Image, ImageStat

from . import storage
from .config import get_settings
from .db import get_db, now


def _image_checks(path: Path) -> list[str]:
    with Image.open(path) as im:
        lum = ImageStat.Stat(im.convert("L")).mean[0]
    if lum < 28:
        return [f"Ảnh quá tối (độ sáng trung bình {lum:.0f}/255)"]
    if lum > 232:
        return [f"Ảnh quá sáng (độ sáng trung bình {lum:.0f}/255)"]
    return []


def _clip_checks(path: Path) -> list[str]:
    p = subprocess.run(["ffmpeg", "-v", "info", "-i", str(path), "-an", "-vf",
                        "blackdetect=d=0.3:pix_th=0.10,freezedetect=n=0.002:d=1.2", "-f", "null", "-"],
                       capture_output=True, text=True, timeout=600)
    out = []
    blacks = re.findall(r"black_start:([\d.]+) black_end:([\d.]+)", p.stderr)
    if blacks:
        out.append("Clip có khung đen: " + ", ".join(f"{float(a):.1f}–{float(b):.1f}s" for a, b in blacks[:3]))
    freezes = re.findall(r"freeze_start: ([\d.]+)", p.stderr)
    if freezes:
        out.append("Clip có đoạn đứng hình từ " + ", ".join(f"{float(a):.1f}s" for a in freezes[:3]))
    return out


def _b64(path: Path) -> str:
    return base64.b64encode(path.read_bytes()).decode()


def _n_characters(desc: dict) -> int:
    text = (desc or {}).get("characters") or ""
    return len([x for x in re.split(r"[,;/&]| và ", text) if x.strip()])


def check_project(pid: str, progress=None) -> dict:
    from . import service as S
    from .providers import get_provider
    db = get_db()
    p = S.get_project(pid)
    scenes = S.alive_scenes(pid)
    sd = get_provider("image", "local_sd")
    face_ok, face_msg = sd.status()
    url = sd.cfg.get("url", "").rstrip("/")
    # ngưỡng hiệu chỉnh trên dự án mẫu: cùng người 0,76–0,90; người khác 0,54–0,60 (CLIP ViT-H, mặt cắt rộng)
    thr = float(get_settings().get("qa", "face_similarity_min", default=0.7))
    summary = {"scenes": 0, "warnings": 0, "face_check": face_ok, "face_check_status": face_msg}
    for k, s in enumerate(scenes, 1):
        if progress:
            progress(k / max(1, len(scenes)), f"Kiểm tra cảnh {k}/{len(scenes)}")
        warns: list[str] = []
        info: dict = {}
        im = db.get("images", s["approved_image_id"]) if s.get("approved_image_id") else None
        if im:
            ipath = storage.abs_path(im["path"])
            warns += _image_checks(ipath)
            if face_ok:
                refs = [r for r in S._auto_refs(p, s) if r["entity_type"] == "character"]
                try:
                    r = httpx.post(url + "/analyze", json={"image": _b64(ipath),
                                                          "refs": [_b64(storage.abs_path(x["path"])) for x in refs[:3]]},
                                   timeout=300).json()
                    info.update(faces=r.get("faces"), similarity=r.get("similarity"))
                    n_char = _n_characters(s["data"].get("desc") or {})
                    if n_char and (r.get("faces") or 0) > n_char:
                        warns.append(f"Có thể thừa người: thấy {r['faces']} khuôn mặt, mô tả có {n_char} nhân vật")
                    sims = [x for x in r.get("similarity") or [] if x is not None]
                    if sims and not r.get("faces"):
                        info["similarity"] = None  # không thấy mặt rõ: điểm so cả khung không có nghĩa
                    elif sims and max(sims) < thr:
                        warns.append(f"Gương mặt có thể khác ảnh tham chiếu (độ giống ước tính {max(sims):.2f} < {thr})")
                except Exception as e:  # noqa: BLE001
                    info["face_error"] = str(e)[:200]
        cl = db.get("clips", s["approved_clip_id"]) if s.get("approved_clip_id") and not s["data"].get("hold_still") else None
        if cl:
            warns += _clip_checks(storage.abs_path(cl["path"]))
        data = dict(s["data"])
        data["qa"] = {"checked_at": now(), "warnings": warns, "image_id": im["id"] if im else None,
                      "clip_id": cl["id"] if cl else None, **info}
        db.update("scenes", s["id"], {"data": data})
        summary["scenes"] += 1
        summary["warnings"] += len(warns)
    S.touch(pid)
    return summary

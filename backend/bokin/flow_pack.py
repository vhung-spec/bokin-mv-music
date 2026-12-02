"""Làm video bằng Google Flow THỦ CÔNG (dùng credit gói Google AI Pro/Ultra, không qua API).

Google Flow không có API chính thức, nên app chuẩn bị sẵn cho người dựng:
- "Gói Google Flow" (.zip): ảnh đã duyệt của từng cảnh (khung hình đầu), prompt chuyển động tiếng Anh,
  thời lượng cần, hướng dẫn từng bước;
- người dựng tạo video trong Flow (Frames to Video), tải MP4 về, đặt tên bắt đầu bằng mã cảnh (C05...),
  rồi "Nhập clip từ Flow" — app gắn từng clip vào đúng cảnh và đúng ảnh đã duyệt.
"""
from __future__ import annotations

import csv
import io
import json
import zipfile
from pathlib import Path

from . import service as S
from . import storage
from .config import get_settings
from .providers.base import VideoRequest
from .providers.google import GoogleVideoProvider

FLOW_URL = "https://labs.google/fx/tools/flow"

GUIDE = """HƯỚNG DẪN LÀM VIDEO BẰNG GOOGLE FLOW — {name}

1. Mở {url} (đăng nhập tài khoản Google có gói AI Pro/Ultra).
2. Tạo dự án mới. Với MỖI cảnh trong prompts.txt:
   a) chọn chế độ "Frames to Video" (Khung hình thành video), tải ảnh frames/Cxx_....png làm KHUNG ĐẦU;
   b) dán nguyên prompt của cảnh đó; tỷ lệ 16:9; thời lượng = "Flow" trong bảng (thường 8 giây);
   c) tạo, xem, chọn bản đẹp nhất rồi tải về (MP4, 1080p nếu có).
3. ĐỔI TÊN mỗi tệp tải về để BẮT ĐẦU bằng mã cảnh, ví dụ: C05.mp4, C05_ban2.mp4.
4. Trong BOKIN MV Studio: bước 6 Chuyển động → "Nhập clip từ Google Flow…" → chọn các tệp MP4.
   App tự gắn clip vào đúng cảnh (theo mã Cxx) và đúng ảnh đã duyệt; chọn bản dùng như clip AI thường.

Lưu ý:
- Không cần cắt clip cho vừa cảnh: app tự trích đúng đoạn khi xuất. Clip ngắn hơn cảnh thì dùng
  "Nối tiếp từ khung cuối" hoặc giữ khung cuối.
- Âm thanh do Flow tạo sẽ bị loại khi xuất; nhạc gốc luôn được dùng.
- Không đổi ảnh khung đầu trong Flow: clip phải bắt đầu từ đúng ảnh đã duyệt để giữ nhân vật nhất quán.
"""


def scene_code(number: int) -> str:
    return f"C{number:02d}"


def flow_prompt(scene: dict) -> str:
    prov = GoogleVideoProvider(get_settings().section("video", "google"))
    d = scene.get("data") or {}
    return prov.compose_prompt(VideoRequest(image_path=Path("."), prompt=(d.get("desc") or {}).get("action", ""),
                                            motion=d.get("motion") or {}))


def _numbered(pid: str) -> list[dict]:
    scenes = S.alive_scenes(pid)
    for i, s in enumerate(scenes, 1):
        s["number"] = i
    return scenes


def _lyrics(pid: str, s: dict) -> str:
    lines = ((S.get_project(pid).get("lyrics") or {}).get("lines")) or []
    return " / ".join(l["text"] for l in lines if l.get("start") is not None and s["start"] - 0.05 <= l["start"] < s["end"])


def scene_info(pid: str, sid: str) -> dict:
    s = next((x for x in _numbered(pid) if x["id"] == sid), None)
    if not s:
        raise S.NotFound("Không tìm thấy cảnh")
    num = s["number"]
    dur = s["end"] - s["start"]
    flow_sec = 8 if dur > 6 else 6 if dur > 4 else 4
    im = S.D().get("images", s["approved_image_id"]) if s.get("approved_image_id") else None
    return {"scene_id": sid, "code": scene_code(num), "number": num, "seconds": round(dur, 2), "flow_seconds": flow_sec,
            "prompt": flow_prompt(s), "image_id": im["id"] if im else None, "image_version": im["version"] if im else None,
            "image_url": storage.media_url(im["path"]) if im else None, "flow_url": FLOW_URL}


def build_pack(pid: str, scene_ids: list[str] | None = None) -> Path:
    p = S.get_project(pid)
    scenes = _numbered(pid)
    if scene_ids:
        scenes = [s for s in scenes if s["id"] in scene_ids]
    scenes = [s for s in scenes if s.get("approved_image_id") and not (s.get("data") or {}).get("hold_still")]
    if not scenes:
        raise S.BadRequest("Chưa có cảnh nào đã duyệt ảnh để làm trong Google Flow.")
    out = storage.data_dir() / "tmp" / f"{storage.slugify(p['name'])}_google_flow.zip"
    out.parent.mkdir(parents=True, exist_ok=True)
    rows, txt, manifest = [], [], []
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for s in scenes:
            info = scene_info(pid, s["id"])
            im = S.D().get("images", s["approved_image_id"])
            src = storage.abs_path(im["path"])
            fname = f"frames/{info['code']}_{s['id']}{src.suffix.lower() or '.png'}"
            z.write(src, fname)
            lines = _lyrics(pid, s)
            rows.append([info["code"], s["id"], s.get("label", ""), f"{s['start']:.2f}-{s['end']:.2f}", info["seconds"],
                         info["flow_seconds"], fname, info["prompt"]])
            txt.append(f"=== {info['code']} · {s.get('label', '')} · cần {info['seconds']:.1f}s → tạo {info['flow_seconds']}s trong Flow\n"
                       f"Khung đầu: {fname}\n{('Lời: ' + lines) if lines else ''}\nPROMPT:\n{info['prompt']}\n")
            manifest.append({k: info[k] for k in ("code", "scene_id", "image_id", "image_version", "seconds", "flow_seconds")})
        buf = io.StringIO()
        w = csv.writer(buf)
        w.writerow(["ma_canh", "scene_id", "nhan", "thoi_gian_trong_bai", "can_giay", "tao_trong_flow_giay", "anh_khung_dau", "prompt"])
        w.writerows(rows)
        z.writestr("prompts.csv", "﻿" + buf.getvalue())
        z.writestr("prompts.txt", "\n".join(txt))
        z.writestr("HUONG_DAN.txt", GUIDE.format(name=p["name"], url=FLOW_URL))
        z.writestr("manifest.json", json.dumps({"project_id": pid, "scenes": manifest}, ensure_ascii=False, indent=1))
    return out

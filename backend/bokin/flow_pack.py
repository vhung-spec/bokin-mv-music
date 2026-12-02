"""Làm ảnh và video bằng Google Flow THỦ CÔNG, dùng credit gói Google AI Pro/Ultra (Flow không có API).

App chuẩn bị mọi thứ để người dựng chỉ việc dán vào Flow rồi kéo kết quả về:
- ẢNH: prompt ảnh tiếng Anh của từng cảnh + ảnh tham chiếu nhân vật/bối cảnh (làm "ingredients" trong Flow);
- VIDEO: ảnh đã duyệt làm khung đầu (Frames to Video) + prompt chuyển động;
- "Bảng Google Flow" trong app: chép prompt, tải ảnh, kéo nhiều tệp vào là tự gắn đúng cảnh theo mã C05...;
- "Gói Google Flow" (.zip) cho người làm trên máy khác.
Tệp nhập về được ghi là AI (nguồn Google Flow), clip gắn với ĐÚNG ảnh đã duyệt lúc nhập.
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
FLOW_SECONDS = 8

GUIDE_VIDEO = """HƯỚNG DẪN LÀM VIDEO BẰNG GOOGLE FLOW — {name}

1. Mở {url} (tài khoản Google có gói AI Pro/Ultra; tạo video trừ credit của gói).
2. Với MỖI cảnh trong prompts.txt:
   a) chọn "Frames to Video" (Khung hình thành video), tải ảnh frames/Cxx_....png làm KHUNG ĐẦU;
   b) dán nguyên prompt của cảnh; tỷ lệ 16:9; Veo tạo clip 8 giây;
   c) cảnh dài hơn 8 giây: dùng "Extend" trong Flow để kéo dài tới đủ thời lượng (cột "can_giay");
   d) xem, chọn bản đẹp nhất, tải về MP4 (1080p nếu có).
3. ĐỔI TÊN mỗi tệp để BẮT ĐẦU bằng mã cảnh: C05.mp4, C05_ban2.mp4...
4. BOKIN MV Studio: bước 6 Chuyển động → "Google Flow…" → kéo các tệp MP4 vào. App tự gắn đúng cảnh và đúng
   ảnh đã duyệt; chọn bản dùng như clip thường.

Lưu ý: không cần cắt clip cho vừa cảnh (app tự trích đúng đoạn khi xuất); âm thanh do Flow tạo bị loại khi xuất,
nhạc gốc luôn được dùng; KHÔNG đổi ảnh khung đầu trong Flow để giữ nhân vật nhất quán.
"""

GUIDE_IMAGE = """HƯỚNG DẪN LÀM ẢNH BẰNG GOOGLE FLOW — {name}

1. Mở {url} (tài khoản Google có gói AI Pro/Ultra).
2. Tải các ảnh trong thư mục refs/ lên Flow làm "Ingredients" (thành phần): mỗi nhân vật/bối cảnh một ảnh.
   Tên tệp cho biết ai/ở đâu (vd: refs/nhan-vat_me_Me.png).
3. Với MỖI cảnh trong prompts.txt:
   a) tạo ảnh (Create Image, model Nano Banana) tỷ lệ 16:9;
   b) gắn các ingredient được liệt kê ở dòng "Tham chiếu" của cảnh;
   c) dán nguyên PROMPT; tạo 2–4 phương án, tải về bản ưng ý (PNG/JPG).
4. ĐỔI TÊN mỗi tệp để BẮT ĐẦU bằng mã cảnh: C05.png, C05_b.png...
5. BOKIN MV Studio: bước 4 Tạo & duyệt ảnh → "Google Flow…" → kéo các ảnh vào. App tự gắn đúng cảnh (thành phiên
   bản ảnh mới); so sánh và bấm "Duyệt ảnh" như thường.

Lưu ý: giữ cùng ingredient cho cùng nhân vật ở mọi cảnh để mặt/áo không đổi; cảnh không có tham chiếu thì chỉ cần prompt.
"""


def scene_code(number: int) -> str:
    return f"C{number:02d}"


def flow_prompt(scene: dict) -> str:
    prov = GoogleVideoProvider(get_settings().section("video", "google"))
    d = scene.get("data") or {}
    return prov.compose_prompt(VideoRequest(image_path=Path("."), prompt=(d.get("desc") or {}).get("action", ""),
                                            motion=d.get("motion") or {}))


def image_prompt(p: dict, s: dict) -> str:
    return S.scene_image_prompt(p, s).rstrip(". ") + ". Aspect ratio 16:9, photorealistic cinematic film still, no text, no watermark."


def _numbered(pid: str) -> list[dict]:
    scenes = S.alive_scenes(pid)
    for i, s in enumerate(scenes, 1):
        s["number"] = i
    return scenes


def _lyrics(p: dict, s: dict) -> str:
    lines = ((p.get("lyrics") or {}).get("lines")) or []
    return " / ".join(l["text"] for l in lines if l.get("start") is not None and s["start"] - 0.05 <= l["start"] < s["end"])


def _ref_name(r: dict) -> str:
    kind = {"character": "nhan-vat", "location": "boi-canh", "prop": "dao-cu", "style": "phong-cach"}.get(r["entity_type"], "ref")
    label = storage.slugify(r.get("label") or r["entity_key"])
    return f"{kind}_{storage.slugify(r['entity_key'])}_{label}{Path(r['path']).suffix.lower() or '.png'}"


def _ref_out(r: dict) -> dict:
    return {"id": r["id"], "label": r.get("label") or r["entity_key"], "entity_type": r["entity_type"],
            "entity_key": r["entity_key"], "url": storage.media_url(r["path"]), "filename": _ref_name(r)}


def scene_info(pid: str, sid: str) -> dict:
    """Thông tin làm VIDEO cho một cảnh (ảnh khung đầu + prompt chuyển động)."""
    s = next((x for x in _numbered(pid) if x["id"] == sid), None)
    if not s:
        raise S.NotFound("Không tìm thấy cảnh")
    return _video_row(S.get_project(pid), s)


def _video_row(p: dict, s: dict) -> dict:
    im = S.D().get("images", s["approved_image_id"]) if s.get("approved_image_id") else None
    clips = S.D().all("clips", "scene_id=?", (s["id"],))
    flow_clips = [c for c in clips if c.get("provider") == "google_flow"]
    return {"scene_id": s["id"], "code": scene_code(s["number"]), "number": s["number"], "label": s.get("label", ""),
            "start": s["start"], "end": s["end"], "seconds": round(s["end"] - s["start"], 2), "flow_seconds": FLOW_SECONDS,
            "needs_extend": (s["end"] - s["start"]) > FLOW_SECONDS + 0.05, "prompt": flow_prompt(s),
            "lyrics": _lyrics(p, s), "image_id": im["id"] if im else None, "image_version": im["version"] if im else None,
            "image_url": storage.media_url(im["path"]) if im else None,
            "frame_filename": f"{scene_code(s['number'])}_{s['id']}{Path(im['path']).suffix.lower() if im else '.png'}",
            "hold_still": bool((s.get("data") or {}).get("hold_still")),
            "clips": len(clips), "flow_clips": len(flow_clips), "approved_clip_id": s.get("approved_clip_id"),
            "flow_url": FLOW_URL}


def _image_row(p: dict, s: dict) -> dict:
    imgs = S.D().all("images", "scene_id=?", (s["id"],))
    refs = S.scene_refs(p, s, (s.get("data") or {}).get("ref_ids"))
    return {"scene_id": s["id"], "code": scene_code(s["number"]), "number": s["number"], "label": s.get("label", ""),
            "start": s["start"], "end": s["end"], "seconds": round(s["end"] - s["start"], 2),
            "prompt": image_prompt(p, s), "action_vi": ((s.get("data") or {}).get("desc") or {}).get("action", ""),
            "lyrics": _lyrics(p, s), "refs": [_ref_out(r) for r in refs], "images": len(imgs),
            "flow_images": sum(1 for i in imgs if i.get("provider") == "google_flow"),
            "approved_image_id": s.get("approved_image_id"), "flow_url": FLOW_URL}


def board(pid: str, mode: str = "image") -> dict:
    p = S.get_project(pid)
    scenes = _numbered(pid)
    rows = [(_image_row if mode == "image" else _video_row)(p, s) for s in scenes]
    if mode != "image":
        rows = [r for r in rows if not r["hold_still"]]
    return {"mode": mode, "rows": rows, "flow_url": FLOW_URL,
            "refs": [_ref_out(r) for r in S.D().all("refs", "project_id=?", (pid,), order="created_at")] if mode == "image" else []}


def build_pack(pid: str, scene_ids: list[str] | None = None, mode: str = "video") -> Path:
    p = S.get_project(pid)
    scenes = _numbered(pid)
    if scene_ids:
        scenes = [s for s in scenes if s["id"] in scene_ids]
    if mode == "video":
        scenes = [s for s in scenes if s.get("approved_image_id") and not (s.get("data") or {}).get("hold_still")]
        if not scenes:
            raise S.BadRequest("Chưa có cảnh nào đã duyệt ảnh để làm video trong Google Flow.")
    elif not scenes:
        raise S.BadRequest("Chưa có cảnh nào.")
    out = storage.data_dir() / "tmp" / f"{storage.slugify(p['name'])}_google_flow_{'anh' if mode == 'image' else 'video'}.zip"
    out.parent.mkdir(parents=True, exist_ok=True)
    rows, txt, manifest = [], [], []
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        if mode == "image":
            written = set()
            for s in scenes:
                r = _image_row(p, s)
                for ref in S.scene_refs(p, s, (s.get("data") or {}).get("ref_ids")):
                    fn = "refs/" + _ref_name(ref)
                    if fn not in written:
                        z.write(storage.abs_path(ref["path"]), fn)
                        written.add(fn)
                refs_txt = ", ".join(f"refs/{x['filename']}" for x in r["refs"]) or "(không có — chỉ dùng prompt)"
                rows.append([r["code"], s["id"], r["label"], f"{s['start']:.2f}-{s['end']:.2f}", refs_txt, r["prompt"], r["action_vi"]])
                txt.append(f"=== {r['code']} · {r['label']} · {s['start']:.1f}s–{s['end']:.1f}s\n"
                           f"{('Lời: ' + r['lyrics']) if r['lyrics'] else ''}\nNội dung: {r['action_vi']}\n"
                           f"Tham chiếu: {refs_txt}\nPROMPT:\n{r['prompt']}\n")
                manifest.append({k: r[k] for k in ("code", "scene_id")})
            header = ["ma_canh", "scene_id", "nhan", "thoi_gian_trong_bai", "tham_chieu", "prompt", "noi_dung_tieng_viet"]
            z.writestr("HUONG_DAN.txt", GUIDE_IMAGE.format(name=p["name"], url=FLOW_URL))
        else:
            for s in scenes:
                r = _video_row(p, s)
                im = S.D().get("images", s["approved_image_id"])
                fname = f"frames/{r['frame_filename']}"
                z.write(storage.abs_path(im["path"]), fname)
                rows.append([r["code"], s["id"], r["label"], f"{s['start']:.2f}-{s['end']:.2f}", r["seconds"],
                             "Extend" if r["needs_extend"] else "", fname, r["prompt"]])
                txt.append(f"=== {r['code']} · {r['label']} · cần {r['seconds']:.1f}s"
                           f"{' → dùng Extend trong Flow' if r['needs_extend'] else ''}\nKhung đầu: {fname}\n"
                           f"{('Lời: ' + r['lyrics']) if r['lyrics'] else ''}\nPROMPT:\n{r['prompt']}\n")
                manifest.append({k: r[k] for k in ("code", "scene_id", "image_id", "image_version", "seconds")})
            header = ["ma_canh", "scene_id", "nhan", "thoi_gian_trong_bai", "can_giay", "keo_dai", "anh_khung_dau", "prompt"]
            z.writestr("HUONG_DAN.txt", GUIDE_VIDEO.format(name=p["name"], url=FLOW_URL))
        buf = io.StringIO()
        w = csv.writer(buf)
        w.writerow(header)
        w.writerows(rows)
        z.writestr("prompts.csv", "﻿" + buf.getvalue())
        z.writestr("prompts.txt", "\n".join(txt))
        z.writestr("manifest.json", json.dumps({"project_id": pid, "mode": mode, "scenes": manifest}, ensure_ascii=False, indent=1))
    return out

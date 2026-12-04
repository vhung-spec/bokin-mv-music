"""Làm ảnh và video bằng Google Flow THỦ CÔNG, dùng credit gói Google AI Pro/Ultra (Flow không có API).

App chuẩn bị mọi thứ để người dựng chỉ việc dán vào Flow rồi kéo kết quả về:
- ẢNH: prompt ảnh tiếng Anh của từng cảnh + ảnh tham chiếu nhân vật/bối cảnh (làm "ingredients" trong Flow);
- VIDEO: ảnh đã duyệt làm khung đầu (Frames to Video) + prompt chuyển động;
- "Bảng Google Flow" trong app: chép prompt, chép tên tệp (mã take), tải ảnh, kéo nhiều tệp vào là tự gắn đúng cảnh;
- "Gói Google Flow" (.zip) cho người làm trên máy khác.
Tệp nhập về được ghi là AI (nguồn Google Flow), clip gắn với ĐÚNG phiên bản ảnh làm khung đầu.

MÃ TAKE — mỗi lần làm trong Flow có một mã, người dựng đặt tên tệp tải về đúng mã này:
    MV023_C14_imgV03_take02
    │     │   │      └ lần làm thứ mấy cho cảnh + phiên bản ảnh này (tăng dần khi nhập)
    │     │   └ phiên bản ảnh làm khung đầu (video) / ảnh đang duyệt lúc lấy mã (ảnh; imgV00 = chưa có)
    │     └ số thứ tự cảnh lúc lấy mã (C01…; vị trí có thể đổi nên app nhớ mã nào đã phát cho cảnh nào)
    └ mã dự án (MV001, MV002… cấp lần lượt, lưu ở project.settings.code)
Khi nhập, app đọc mã để gắn đúng dự án/cảnh/phiên bản ảnh; tệp đã đổi tên thì đoán theo tên cũ (C05…) và
so khung hình đầu với ảnh các cảnh để người dựng chọn.
"""
from __future__ import annotations

import csv
import io
import json
import math
import re
import shutil
import unicodedata
import zipfile
from pathlib import Path

import numpy as np
from PIL import Image

from . import service as S
from . import storage
from .config import get_settings
from .db import now
from .providers.base import VideoRequest
from .providers.google import GoogleVideoProvider

FLOW_URL = "https://labs.google/fx/tools/flow"
FLOW_SECONDS = 8

GUIDE_VIDEO = """HƯỚNG DẪN LÀM CHUYỂN ĐỘNG — {name} (mã dự án {code})

App đã lo kịch bản, cảnh, nhân vật và ảnh. Phần chuyển động (ảnh -> video, hát nhép) bạn TỰ LÀM bằng công cụ quen dùng
(Google Flow, Kling, Runway, Hailuo, Hedra / công cụ hát nhép…) và tự điều chỉnh tới khi ưng ý.

TRONG GÓI
- frames/      ảnh ĐÃ DUYỆT của từng cảnh (làm khung đầu). Tên tệp chính là MÃ LƯỢT của cảnh.
- audio/       đoạn nhạc đúng của từng cảnh (..._nhac.wav) và, với cảnh hát nhép có giọng tách, đoạn giọng hát
               (..._giong.wav). Mỗi đoạn bắt đầu đúng ở giây đầu cảnh trong bài.
- chuyen_dong.csv (mở bằng Excel) + prompts.txt: thời lượng cần, chỉ dẫn chuyển động tiếng Việt (chủ thể / môi trường /
               máy quay), prompt tiếng Anh dán được vào mọi công cụ, lời hát, cảnh nào cần hát nhép.

LÀM TỪNG CẢNH
1. Dùng ảnh frames/... làm khung đầu (image-to-video). Không đổi ảnh để giữ nhân vật, trang phục nhất quán.
2. Làm đủ thời lượng ở cột "can_giay" (dài hơn cũng được: app / Premiere lấy đoạn trích).
3. Cảnh hát nhép (cột "hat_nhep" = co): dùng công cụ hát nhép với ĐÚNG tệp audio/..._giong.wav (không có thì ..._nhac.wav),
   tốc độ 1x, không kéo giãn; clip bắt đầu ở đầu cảnh.
4. Đặt tên tệp video ĐÚNG MÃ LƯỢT và GIỮ NGUYÊN tên khi tải về (cột "ten_tep_tai_ve"), vd: {example}.mp4
   Làm thêm bản khác cho cùng cảnh thì tăng số take: ..._take02.mp4, ..._take03.mp4.
   (Tệp lỡ đổi tên vẫn nhập được: app so khung hình đầu với ảnh các cảnh để bạn chọn.)

ĐƯA CLIP VỀ — chọn một cách
A) Nhập vào app: bước 6 "Làm chuyển động" -> "Nhập clip đã làm…" -> kéo các tệp vào (chọn công cụ đã dùng). App gắn đúng
   cảnh + đúng ảnh; xem lặp từng câu ở 1x, dịch khung nếu môi lệch, rồi xuất MP4 + bộ Premiere ở bước 7.
B) Dựng thẳng trong Premiere: xuất bộ Premiere ở bước 7 (cảnh chưa có clip dùng ảnh tĩnh, có kèm ảnh gốc + chỉ dẫn),
   rồi thay từng cảnh bằng clip của bạn (Replace Footage), đặt clip ở đúng đầu cảnh.

MẸO GOOGLE FLOW (credit gói): "Frames to Video", 16:9, mỗi lượt 8 giây; cảnh dài hơn 8 giây dùng "Extend" (cột
"keo_dai_flow"); tải MP4 1080p. Âm thanh do công cụ tạo bị loại khi xuất, nhạc gốc luôn được dùng.
"""

GUIDE_HANDOFF = """HƯỚNG DẪN GÓI BÀN GIAO — {name} (mã dự án {code})

App đã lo ý tưởng, kịch bản, cảnh, nhân vật và ẢNH ĐÃ DUYỆT. Phần chuyển động (ảnh -> video) và dựng MV bạn TỰ LÀM
bằng công cụ quen dùng (Google Flow, Kling, Runway, Hailuo…) và Premiere. App không nhận clip về, không hát nhép.

TRONG GÓI
- frames/      ảnh ĐÃ DUYỆT của từng cảnh (dùng làm khung đầu). Tên tệp là MÃ CẢNH + phiên bản ảnh.
- audio/       đoạn nhạc đúng của từng cảnh (..._nhac.wav), bắt đầu đúng ở giây đầu cảnh trong bài.
- chuyen_dong.csv (mở bằng Excel) + prompts.txt: mốc trong bài, thời lượng cần, chỉ dẫn chuyển động tiếng Việt
               (chủ thể / môi trường / máy quay), prompt tiếng Anh dán được vào mọi công cụ, lời hát.

LÀM TỪNG CẢNH
1. Dùng ảnh frames/... làm khung đầu (image-to-video). Không đổi ảnh để giữ nhân vật, trang phục nhất quán.
2. Làm đủ thời lượng ở cột "can_giay" (dài hơn cũng được, cắt bớt khi dựng).
3. Nên đặt tên clip theo cột "ten_tep_tai_ve" (vd: {example}.mp4) để dễ tìm khi dựng; bản khác thì tăng số take.

DỰNG MV
Tải "Bộ Premiere" ở khu Bàn giao của app: timeline đúng nhạc, mỗi cảnh là ảnh tĩnh đúng độ dài. Thay từng cảnh bằng
clip của bạn (Replace Footage), đặt clip ở đúng đầu cảnh. Âm thanh do công cụ tạo clip không dùng: luôn dùng nhạc gốc.

MẸO GOOGLE FLOW (credit gói): "Frames to Video", 16:9, mỗi lượt 8 giây; cảnh dài hơn 8 giây dùng "Extend" (cột
"keo_dai_flow"); tải MP4 1080p.
"""

GUIDE_IMAGE = """HƯỚNG DẪN LÀM ẢNH BẰNG GOOGLE FLOW — {name} (mã dự án {code})

1. Mở {url} (tài khoản Google có gói AI Pro/Ultra).
2. Tải các ảnh trong thư mục refs/ lên Flow làm "Ingredients" (thành phần): mỗi nhân vật/bối cảnh một ảnh.
   Tên tệp cho biết ai/ở đâu (vd: refs/nhan-vat_me_Me.png).
3. Với MỖI cảnh trong prompts.txt:
   a) tạo ảnh (Create Image, model Nano Banana) tỷ lệ 16:9;
   b) gắn các ingredient được liệt kê ở dòng "Tham chiếu" của cảnh;
   c) dán nguyên PROMPT; tạo 2–4 phương án, tải về bản ưng ý (PNG/JPG).
4. ĐẶT TÊN tệp tải về ĐÚNG MÃ TAKE của cảnh (dòng "Tên tệp khi tải về" / cột "ten_tep_tai_ve"),
   vd: {example}.png
   Tải nhiều phương án cho cùng cảnh thì tăng số take: ..._take02.png, ..._take03.png.
   GIỮ NGUYÊN mã này: app dựa vào nó để gắn đúng dự án và đúng cảnh.
5. BOKIN MV Studio: bước 4 Tạo & duyệt ảnh → "Google Flow…" → kéo các ảnh vào. App tự gắn đúng cảnh (thành phiên
   bản ảnh mới); so sánh và bấm "Duyệt ảnh" như thường.

Lưu ý: giữ cùng ingredient cho cùng nhân vật ở mọi cảnh để mặt/áo không đổi; cảnh không có tham chiếu thì chỉ cần prompt.
"""

MODES = ("image", "video")
# 1.5: cột của gói / bộ Premiere chỉ có nghĩa khi còn hát nhép và giao lượt
HANDOFF_DROP = {"hat_nhep", "audio_hat_nhep", "luot", "nguoi_phu_trach", "han", "da_co_clip"}

# công cụ nhân viên dùng để làm chuyển động: khóa -> (mã dịch vụ ghi trên clip, tên hiển thị, có phải AI không)
TOOLS: dict[str, tuple[str, str, bool]] = {
    "flow": ("google_flow", "Google Flow (credit gói)", True),
    "kling": ("kling", "Kling", True),
    "runway": ("runway", "Runway", True),
    "hailuo": ("hailuo", "Hailuo / MiniMax", True),
    "hedra": ("hedra", "Hedra (hát nhép)", True),
    "khac_ai": ("tu_lam_ai", "Công cụ AI khác", True),
    "dung_tay": ("dung_tay", "Dựng tay (After Effects / Premiere…)", False),
}


def tool_info(tool: str | None) -> tuple[str, str, bool]:
    if tool and tool not in TOOLS:
        raise S.BadRequest("Công cụ không hợp lệ: " + tool + ". Chọn một trong: " + ", ".join(TOOLS))
    return TOOLS[tool or "flow"]


def scene_code(number: int) -> str:
    return f"C{number:02d}"


def flow_prompt(scene: dict) -> str:
    """Prompt tiếng Anh cho công cụ làm clip: dựng từ bản dịch đầy đủ (1.4) nếu có; chưa dịch thì dùng khuôn cũ."""
    from . import assignments
    en = assignments.prompt_en(scene)
    if en:
        return en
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


def _mode(mode: str | None) -> str:
    if mode not in MODES:
        raise S.BadRequest("Chế độ phải là 'image' (ảnh) hoặc 'video'.")
    return mode  # type: ignore[return-value]


# =================================================================== mã dự án / mã take

PCODE_RE = re.compile(r"^MV(\d+)$", re.I)
TAKE_RE = re.compile(r"(?<![a-z0-9])mv[ _-]?(\d{1,5})[ _-]*c[ _-]?(\d{1,3})(?![0-9])"
                     r"(?:[ _-]*img[ _-]?v[ _-]?(\d{1,3})(?![0-9]))?(?:[ _-]*take[ _-]?(\d{1,3})(?![0-9]))?")
OLD_RE = re.compile(r"(?:^|[^a-z0-9])c(?:anh)?[ _-]?0*(\d{1,3})(?!\d)")
SCENE_ID_RE = re.compile(r"sc_[0-9a-f]{10}")


def fmt_project_code(n: int) -> str:
    return f"MV{n:03d}"


def take_code(pcode: str, number: int, image_version: int, take: int) -> str:
    return f"{pcode}_C{number:02d}_imgV{image_version:02d}_take{take:02d}"


def _issue_key(number: int, image_version: int) -> str:
    return f"C{number:02d}_imgV{image_version:02d}"


def _norm(name: str) -> str:
    t = (name or "").replace("đ", "d").replace("Đ", "D")
    t = unicodedata.normalize("NFKD", t)
    return "".join(c for c in t if not unicodedata.combining(c)).lower()


def parse_take_code(name: str) -> dict | None:
    """'MV023_C14_imgV03_take02 (1).mp4' -> phần mã. Thiếu imgV/take vẫn đọc được (None)."""
    m = TAKE_RE.search(_norm(Path(name or "").name))
    if not m:
        return None
    pnum, snum, ver, take = m.groups()
    return {"project_code": fmt_project_code(int(pnum)), "scene_number": int(snum),
            "image_version": int(ver) if ver is not None else None, "take": int(take) if take is not None else None,
            "text": m.group(0)}


def _code_num(code) -> int | None:
    m = PCODE_RE.match(str(code or "").strip())
    return int(m.group(1)) if m else None


def project_code(pid: str) -> str:
    """Mã dự án MV### — cấp lần lượt (lớn nhất hiện có + 1) ở lần dùng đầu, sau đó giữ nguyên."""
    code = (S.get_project(pid).get("settings") or {}).get("code")
    if code:
        return code
    db = S.D()
    with db.lock:  # đọc mã lớn nhất + ghi trong cùng khóa => hai dự án không nhận trùng mã
        code = (S.get_project(pid).get("settings") or {}).get("code")
        if code:
            return code
        mx = 0
        for row in db.execute("SELECT settings FROM projects").fetchall():
            try:
                st = json.loads(row[0] or "{}")
            except (TypeError, json.JSONDecodeError):
                continue
            n = _code_num((st or {}).get("code")) if isinstance(st, dict) else None
            mx = max(mx, n or 0)
        code = fmt_project_code(mx + 1)
        S.update_project(pid, {"settings": {"code": code}})
    return code


def _remember_issued(pid: str, pairs: list[tuple[str, str]]) -> None:
    """Nhớ mã cảnh nào đã phát cho cảnh nào (số thứ tự cảnh có thể đổi sau khi tách/gộp/đổi chỗ).
    Ghi thẳng vào settings, không tăng rev (đây chỉ là sổ ghi chép khi mở bảng)."""
    if not pairs:
        return
    db = S.D()
    with db.lock:
        p = S.get_project(pid)
        settings = dict(p.get("settings") or {})
        issued = {k: list(v) for k, v in (settings.get("flow_issued") or {}).items()}
        changed = False
        for key, sid in pairs:
            ids = issued.setdefault(key, [])
            if sid not in ids:
                ids.append(sid)
                changed = True
        if changed:
            settings["flow_issued"] = issued
            db.update("projects", pid, {"settings": settings})


def _thumb_rel(im: dict) -> str:
    return im["path"].rsplit("/", 1)[0] + "/thumbs/" + im["id"] + ".jpg"


def _scene_images(sid: str) -> list[dict]:
    return S.D().all("images", "scene_id=?", (sid,), order="version")


def _approved(s: dict, images: list[dict]) -> dict | None:
    aid = s.get("approved_image_id")
    return next((i for i in images if i["id"] == aid), None) if aid else None


def _takes(records: list[dict]) -> list[dict]:
    out = []
    for r in records:
        ft = (r.get("params") or {}).get("flow_take")
        if isinstance(ft, dict):
            out.append({**ft, "record_id": r["id"], "created_at": r.get("created_at")})
    return out


def next_take(mode: str, records: list[dict], image_version: int, image_id: str | None = None,
              exclude: str | None = None) -> int:
    """Số take tiếp theo cho cảnh + phiên bản ảnh = (số take đã ghi nhận) + 1 (lấy theo số lớn nhất để không trùng).
    Clip Flow nhập trước khi có mã take (không có flow_take) cũng được tính cho đúng ảnh của nó."""
    recs = [r for r in records if r["id"] != exclude]
    takes = [t for t in _takes(recs) if int(t.get("image_version") or 0) == image_version]
    n = max([int(t.get("take") or 0) for t in takes] + [len(takes)])
    if mode == "video" and image_id:
        legacy = [r for r in recs if r.get("provider") == "google_flow" and r.get("image_id") == image_id
                  and not (r.get("params") or {}).get("flow_take")]
        n = max(n, len(takes) + len(legacy))
    return n + 1


def _base_version(mode: str, s: dict, images: list[dict]) -> tuple[int | None, str | None]:
    """Phiên bản ảnh ghi trong mã: video = ảnh duyệt (khung đầu); ảnh = ảnh đang duyệt hoặc 0 khi chưa có."""
    im = _approved(s, images)
    if mode == "video":
        return (im["version"], im["id"]) if im else (None, None)
    return (im["version"], im["id"]) if im else (0, None)


def _take_fields(pcode: str, mode: str, s: dict, images: list[dict], records: list[dict]) -> dict:
    ver, iid = _base_version(mode, s, images)
    recorded = [{"code": t.get("code"), "take": t.get("take"), "image_version": t.get("image_version"),
                 "record_id": t["record_id"], "file_name": t.get("file_name")}
                for t in sorted(_takes(records), key=lambda t: t.get("created_at") or "")]
    out = {"project_code": pcode, "take_code": None, "take": None, "take_image_version": ver,
           "suggested_filename": None, "flow_takes": recorded}
    if ver is None:
        return out
    take = next_take(mode, records, ver, iid)
    code = take_code(pcode, s["number"], ver, take)
    return {**out, "take_code": code, "take": take, "suggested_filename": code + (".mp4" if mode == "video" else ".png")}


# =================================================================== bảng

def scene_info(pid: str, sid: str) -> dict:
    """Thông tin làm VIDEO cho một cảnh (ảnh khung đầu + prompt chuyển động + mã take)."""
    s = next((x for x in _numbered(pid) if x["id"] == sid), None)
    if not s:
        raise S.NotFound("Không tìm thấy cảnh")
    row = _video_row(S.get_project(pid), s, project_code(pid))
    if row["take_image_version"] is not None:
        _remember_issued(pid, [(_issue_key(s["number"], row["take_image_version"]), s["id"])])
    return row


def _video_row(p: dict, s: dict, pcode: str) -> dict:
    images = _scene_images(s["id"])
    im = _approved(s, images)
    clips = S.D().all("clips", "scene_id=?", (s["id"],))
    flow_clips = [c for c in clips if c.get("provider") == "google_flow"]
    tk = _take_fields(pcode, "video", s, images, clips)
    ext = Path(im["path"]).suffix.lower() if im else ".png"
    return {"scene_id": s["id"], "code": scene_code(s["number"]), "number": s["number"], "label": s.get("label", ""),
            "start": s["start"], "end": s["end"], "seconds": round(s["end"] - s["start"], 2), "flow_seconds": FLOW_SECONDS,
            "needs_extend": (s["end"] - s["start"]) > FLOW_SECONDS + 0.05, "prompt": flow_prompt(s),
            "lyrics": _lyrics(p, s), "image_id": im["id"] if im else None, "image_version": im["version"] if im else None,
            "image_url": storage.media_url(im["path"]) if im else None,
            "frame_filename": f"{tk['take_code']}{ext}" if tk["take_code"] else f"{scene_code(s['number'])}_{s['id']}{ext}",
            "hold_still": bool((s.get("data") or {}).get("hold_still")),
            "needs_update": bool((s.get("data") or {}).get("needs_update")),
            "clips": len(clips), "flow_clips": len(flow_clips), "approved_clip_id": s.get("approved_clip_id"),
            "flow_url": FLOW_URL, "motion_vi": _motion_vi(s), "lipsync": _is_lipsync(s),
            "frames": round((s["end"] - s["start"]) * _fps()), "frame_start": round(s["start"] * _fps()),
            "audio_vocal": _is_lipsync(s) and S.lipsync_audio_source(p) == "vocal", **tk}


def _fps() -> int:
    return int(get_settings().get("export", "fps", default=24) or 24)


def _is_lipsync(s: dict) -> bool:
    if not S.clip_workflow():
        return False  # 1.5: đã bỏ hát nhép -> gói / phiếu / prompt không còn yêu cầu khớp môi
    d = s.get("data") or {}
    return bool(d.get("lipsync")) and d.get("section", "hat") != "dao"


def _motion_vi(s: dict) -> dict:
    m = (s.get("data") or {}).get("motion") or {}
    return {"subject": m.get("subject", ""), "environment": m.get("environment", ""), "camera": m.get("camera", ""),
            "action": ((s.get("data") or {}).get("desc") or {}).get("action", "")}


def audio_slice(pid: str, start: float, end: float, source: str) -> Path:
    """Đoạn audio đúng mốc tuyệt đối của cảnh cho người làm chuyển động: nhạc (stereo) hoặc giọng tách (khi đã khớp)."""
    p = S.get_project(pid)
    a = p.get("audio") or {}
    if source == "vocal":
        if S.lipsync_audio_source(p) != "vocal":
            raise S.BadRequest("Chưa có stem giọng khớp bản phối — dùng đoạn nhạc.")
        src = storage.abs_path(a.get("vocal_path"))
    else:
        src = storage.abs_path(a.get("path")) if a.get("path") else None
    if not src:
        raise S.BadRequest("Dự án chưa có nhạc.")
    st = Path(src).stat()
    tag = f"{st.st_size}_{st.st_mtime_ns}"
    out = storage.project_dir(pid) / "cache" / "giao_chuyen_dong" / f"{source}_{tag}_{start:.3f}_{end:.3f}.wav"
    out.parent.mkdir(parents=True, exist_ok=True)
    if not out.exists():
        from . import render
        tmp = out.with_suffix(".tmp.wav")
        render.run(["ffmpeg", "-y", "-v", "error", "-i", str(src), "-ss", f"{start:.4f}", "-t", f"{end - start:.4f}",
                    "-ac", "1" if source == "vocal" else "2", "-ar", "48000", "-c:a", "pcm_s16le", str(tmp)])
        tmp.replace(out)
    return out


def _image_row(p: dict, s: dict, pcode: str) -> dict:
    imgs = _scene_images(s["id"])
    refs = S.scene_refs(p, s, (s.get("data") or {}).get("ref_ids"))
    tk = _take_fields(pcode, "image", s, imgs, imgs)
    return {"scene_id": s["id"], "code": scene_code(s["number"]), "number": s["number"], "label": s.get("label", ""),
            "start": s["start"], "end": s["end"], "seconds": round(s["end"] - s["start"], 2),
            "prompt": image_prompt(p, s), "action_vi": ((s.get("data") or {}).get("desc") or {}).get("action", ""),
            "lyrics": _lyrics(p, s), "refs": [_ref_out(r) for r in refs], "images": len(imgs),
            "flow_images": sum(1 for i in imgs if i.get("provider") == "google_flow"),
            "approved_image_id": s.get("approved_image_id"), "flow_url": FLOW_URL, **tk}


def board(pid: str, mode: str = "image") -> dict:
    mode = _mode(mode)
    p = S.get_project(pid)
    pcode = project_code(pid)
    scenes = _numbered(pid)
    rows = [(_image_row if mode == "image" else _video_row)(p, s, pcode) for s in scenes]
    _remember_issued(pid, [(_issue_key(r["number"], r["take_image_version"]), r["scene_id"])
                           for r in rows if r["take_image_version"] is not None])
    if mode != "image":
        rows = [r for r in rows if not r["hold_still"]]
    return {"mode": mode, "rows": rows, "flow_url": FLOW_URL, "project_code": pcode,
            "refs": [_ref_out(r) for r in S.D().all("refs", "project_id=?", (pid,), order="created_at")] if mode == "image" else []}


def build_pack(pid: str, scene_ids: list[str] | None = None, mode: str = "video", rounds: dict[str, dict] | None = None) -> Path:
    """rounds (1.4): {scene_id: lượt giao} -> dùng mã lượt, ảnh + mốc ĐÚNG như lúc giao, kèm phiếu việc."""
    mode = _mode(mode)
    p = S.get_project(pid)
    pcode = project_code(pid)
    scenes = _numbered(pid)
    if rounds:
        scene_ids = list(rounds)
    if scene_ids:
        scenes = [s for s in scenes if s["id"] in scene_ids]
    if mode == "video":
        scenes = [s for s in scenes if s.get("approved_image_id") and not (s.get("data") or {}).get("hold_still")]
        if not scenes:
            raise S.BadRequest("Chưa có cảnh nào đã duyệt ảnh để làm chuyển động.")
    elif not scenes:
        raise S.BadRequest("Chưa có cảnh nào.")
    handoff = mode == "video" and not S.clip_workflow()  # 1.5: gói bàn giao (không giao lượt, không nhận clip về)
    out = storage.data_dir() / "tmp" / (f"{pcode}_{storage.slugify(p['name'])}_google_flow_anh.zip" if mode == "image"
                                         else f"{pcode}_{storage.slugify(p['name'])}_ban_giao.zip" if handoff
                                         else f"{pcode}_{storage.slugify(p['name'])}_lam_chuyen_dong.zip")
    out.parent.mkdir(parents=True, exist_ok=True)
    rows, txt, manifest, issued = [], [], [], []
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        if mode == "image":
            written = set()
            for s in scenes:
                r = _image_row(p, s, pcode)
                issued.append((_issue_key(s["number"], r["take_image_version"]), s["id"]))
                for ref in S.scene_refs(p, s, (s.get("data") or {}).get("ref_ids")):
                    fn = "refs/" + _ref_name(ref)
                    if fn not in written:
                        z.write(storage.abs_path(ref["path"]), fn)
                        written.add(fn)
                refs_txt = ", ".join(f"refs/{x['filename']}" for x in r["refs"]) or "(không có — chỉ dùng prompt)"
                rows.append([r["code"], r["suggested_filename"], s["id"], r["label"], f"{s['start']:.2f}-{s['end']:.2f}",
                             refs_txt, r["prompt"], r["action_vi"]])
                txt.append(f"=== {r['code']} · {r['label']} · {s['start']:.1f}s–{s['end']:.1f}s\n"
                           f"Tên tệp khi tải về: {r['suggested_filename']}  (bản tiếp theo: tăng số take)\n"
                           f"{('Lời: ' + r['lyrics']) if r['lyrics'] else ''}\nNội dung: {r['action_vi']}\n"
                           f"Tham chiếu: {refs_txt}\nPROMPT:\n{r['prompt']}\n")
                manifest.append({k: r[k] for k in ("code", "scene_id", "take_code", "take", "take_image_version")})
            header = ["ma_canh", "ten_tep_tai_ve", "scene_id", "nhan", "thoi_gian_trong_bai", "tham_chieu", "prompt",
                      "noi_dung_tieng_viet"]
            example = rows[0][1].rsplit(".", 1)[0]
            z.writestr("HUONG_DAN.txt", GUIDE_IMAGE.format(name=p["name"], url=FLOW_URL, code=pcode, example=example))
        else:
            has_audio = bool((p.get("audio") or {}).get("path"))
            from . import assignments as asg
            for s in scenes:
                r = _video_row(p, s, pcode)
                a = (rounds or {}).get(s["id"])
                src = (a or {}).get("source") or {}
                im = S.D().get("images", src.get("image_id") or s["approved_image_id"])
                t0, t1 = (src["start"], src["end"]) if a else (s["start"], s["end"])
                if a:  # đúng mã lượt + ảnh khung đầu + mốc lúc giao (kể cả khi cảnh đã đổi sau đó)
                    ext = Path(im["path"]).suffix.lower()
                    r.update(take_code=a["code"], take=a["take"], suggested_filename=a["code"] + ".mp4",
                             frame_filename=a["code"] + ext, image_id=im["id"], image_version=im["version"],
                             seconds=src["seconds"], frames=src["frames"], frame_start=src["frame_start"])
                    issued.append((_issue_key(src.get("number") or s["number"], im["version"]), s["id"]))
                else:
                    issued.append((_issue_key(s["number"], r["take_image_version"]), s["id"]))
                tk = (a or {}).get("ticket") or asg.ticket(p, s, asg.source_snapshot(p, s, s["number"], im, None), None)
                # prompt: bản dịch HIỆN TẠI (sửa dịch sau khi giao vẫn tới tay nhân viên khi tải lại gói); nguồn ảnh/mốc giữ như lúc giao
                prompt = asg.prompt_en(s, asg._preset((a or {}).get("tool"))) or tk.get("prompt_en") or r["prompt"]
                fname = f"frames/{r['frame_filename']}"
                z.write(storage.abs_path(im["path"]), fname)
                base = r["take_code"] or f"{r['code']}_{s['id']}"
                a_mix = a_voc = end_img = ref_clip = ""
                if has_audio:
                    a_mix = f"audio/{base}_nhac.wav"
                    z.write(audio_slice(pid, t0, t1, "mix"), a_mix)
                    if r["audio_vocal"]:
                        a_voc = f"audio/{base}_giong.wav"
                        z.write(audio_slice(pid, t0, t1, "vocal"), a_voc)
                if src.get("end_frame") and (ei := S.D().get("images", src["end_frame"])):
                    end_img = f"frames/{base}_anh_cuoi{Path(ei['path']).suffix.lower()}"
                    z.write(storage.abs_path(ei["path"]), end_img)
                if src.get("ref_clip") and (rc := S.D().get("clips", src["ref_clip"])):
                    ref_clip = f"tham_chieu/{base}_clip_tham_chieu.mp4"
                    z.write(storage.abs_path(rc["path"]), ref_clip)
                mv = r["motion_vi"]
                rows.append([r["code"], r["suggested_filename"], s["id"], r["label"], f"{t0:.3f}", f"{t1:.3f}",
                             r["seconds"], r["frames"], "co" if r["lipsync"] else "", a_voc or a_mix, a_mix, fname,
                             mv["subject"], mv["environment"], mv["camera"], mv["action"], prompt, r["lyrics"],
                             "Extend" if r["needs_extend"] else "", (a or {}).get("round") or "",
                             (a or {}).get("assignee") or "", (a or {}).get("due") or "", tk.get("can_tao", ""),
                             tk.get("do_dai", ""), " | ".join(tk.get("giu") or []),
                             (tk.get("translation") or {}).get("text", ""), end_img, ref_clip])
                tra = tk.get("tra_sua")
                txt.append(f"=== {r['code']} · {r['label']} · {t0:.2f}s–{t1:.2f}s · cần {r['seconds']:.2f}s"
                           f" ({r['frames']} khung @{_fps()}fps){' · HÁT NHÉP' if r['lipsync'] else ''}"
                           + (f" · LƯỢT {a['round']} · {a.get('assignee') or ''}{' · hạn ' + a['due'] if a.get('due') else ''}" if a else "")
                           + "\n"
                           + (f"TRẢ SỬA lượt {tra['round']}: {tra['reason']} — {tra['note']}"
                              f"{' (mốc ' + format(tra['t'], '.2f') + 's)' if tra.get('t') is not None else ''}\n" if tra else "")
                           + f"CẦN TẠO: {tk.get('can_tao', '')}\nDÀI: {tk.get('do_dai', '')}\n"
                           + f"GIỮ NGUYÊN: {'; '.join(tk.get('giu') or [])}\n"
                           + f"Khung đầu: {fname}\n"
                           + (f"Ảnh cuối (tùy chọn, để nối động tác): {end_img}\n" if end_img else "")
                           + (f"Clip tham chiếu nhịp (tùy chọn): {ref_clip}\n" if ref_clip else "")
                           + (f"Audio hát nhép: {a_voc or a_mix}\n" if r["lipsync"] and (a_voc or a_mix) else "")
                           + f"Tên tệp khi xong: {r['suggested_filename']}  (GIỮ NGUYÊN tên này)\n"
                           f"{('Lời (tiếng Việt, KHÔNG dán vào prompt): ' + r['lyrics'] + chr(10)) if r['lyrics'] else ''}"
                           f"PROMPT (tiếng Anh, dán vào công cụ){'' if tk.get('prompt_en') else ' — CHƯA DỊCH ĐỦ, xem phiếu việc'}:\n{prompt}\n")
                manifest.append({**{k: r[k] for k in ("code", "scene_id", "image_id", "image_version", "seconds", "frames",
                                                      "frame_start", "lipsync", "take_code", "take")},
                                 "start": t0, "end": t1, "frame_end": r["frame_start"] + r["frames"], "fps": _fps(),
                                 "audio_mix": a_mix or None, "audio_vocal": a_voc or None,
                                 "audio_source": "vocal" if a_voc else ("mix" if a_mix else None),
                                 "audio_file": (p.get("audio") or {}).get("filename"),
                                 "end_frame": end_img or None, "ref_clip": ref_clip or None,
                                 "prompt_en": prompt, "lyrics_vi": r["lyrics"], "issued_at": now(),
                                 **({"assignment": {"id": a["id"], "round": a["round"], "code": a["code"],
                                                    "assignee": a.get("assignee"), "due": a.get("due"), "tool": a.get("tool"),
                                                    "source": src}} if a else {})})
            header = ["ma_canh", "ten_tep_tai_ve", "scene_id", "nhan", "bat_dau_giay", "ket_thuc_giay", "can_giay",
                      "so_khung", "hat_nhep", "audio_hat_nhep", "audio_nhac", "anh_khung_dau", "chu_the", "moi_truong",
                      "may_quay", "noi_dung_canh", "prompt_tieng_anh", "loi_hat", "keo_dai_flow", "luot",
                      "nguoi_phu_trach", "han", "can_tao", "do_dai", "giu_nguyen", "ban_dich", "anh_cuoi", "clip_tham_chieu"]
            example = rows[0][1].rsplit(".", 1)[0]
            if handoff:  # bỏ các cột chỉ dùng cho hát nhép / giao lượt
                keep = [i for i, h in enumerate(header) if h not in HANDOFF_DROP]
                header = [header[i] for i in keep]
                rows = [[r[i] for i in keep] for r in rows]
            z.writestr("HUONG_DAN.txt", (GUIDE_HANDOFF if handoff else GUIDE_VIDEO).format(
                name=p["name"], url=FLOW_URL, code=pcode, example=example))
        buf = io.StringIO()
        w = csv.writer(buf)
        w.writerow(header)
        w.writerows(rows)
        z.writestr("prompts.csv" if mode == "image" else "chuyen_dong.csv", "\ufeff" + buf.getvalue())
        z.writestr("prompts.txt", "\n".join(txt))
        z.writestr("manifest.json", json.dumps({"project_id": pid, "project_code": pcode, "mode": mode, "scenes": manifest},
                                               ensure_ascii=False, indent=1))
    _remember_issued(pid, issued)
    return out


def write_motion_notes(pid: str, out_dir: Path) -> None:
    """Cho bộ Premiere: anh_goc/<mã lượt>.png (ảnh đã duyệt mọi cảnh) + chuyen_dong.csv (chỉ dẫn, hát nhép, mốc)."""
    p = S.get_project(pid)
    pcode = project_code(pid)
    fps = _fps()
    rows, issued = [], []
    (out_dir / "anh_goc").mkdir(parents=True, exist_ok=True)
    for s in _numbered(pid):
        r = _video_row(p, s, pcode)
        img = ""
        if r["image_id"]:
            im = S.D().get("images", r["image_id"])
            img = f"anh_goc/{r['frame_filename']}"
            shutil.copy2(storage.abs_path(im["path"]), out_dir / img)
            issued.append((_issue_key(s["number"], r["take_image_version"]), s["id"]))
        mv = r["motion_vi"]
        rows.append([r["code"], s["id"], r["label"], f"{s['start']:.3f}", f"{s['end']:.3f}", _tc(s["start"], fps),
                     _tc(s["end"], fps), r["seconds"], r["frames"], "co" if r["lipsync"] else "",
                     "giu_anh_tinh" if r["hold_still"] else "", "co" if s.get("approved_clip_id") else "",
                     img, r["suggested_filename"] or "", mv["subject"], mv["environment"], mv["camera"], mv["action"],
                     r["prompt"], r["lyrics"]])
    header = ["ma_canh", "scene_id", "nhan", "bat_dau_giay", "ket_thuc_giay", "bat_dau_tc", "ket_thuc_tc", "can_giay",
              "so_khung", "hat_nhep", "ghi_chu", "da_co_clip", "anh_goc", "ten_tep_clip", "chu_the", "moi_truong",
              "may_quay", "noi_dung_canh", "prompt_tieng_anh", "loi_hat"]
    if not S.clip_workflow():
        keep = [i for i, h in enumerate(header) if h not in HANDOFF_DROP]
        header = [header[i] for i in keep]
        rows = [[r[i] for i in keep] for r in rows]
    with open(out_dir / "chuyen_dong.csv", "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(header)
        w.writerows(rows)
    _remember_issued(pid, issued)


def _tc(seconds: float, fps: int) -> str:
    f = int(round(seconds * fps))
    h, rem = divmod(f, 3600 * fps)
    m, rem = divmod(rem, 60 * fps)
    sec, fr = divmod(rem, fps)
    return f"{h:02d}:{m:02d}:{sec:02d}:{fr:02d}"


# =================================================================== nhận diện tệp nhập về

def _scene_out(s: dict, images: list[dict]) -> dict:
    im = _approved(s, images)
    return {"scene_id": s["id"], "code": scene_code(s["number"]), "number": s["number"], "label": s.get("label", ""),
            "image_id": im["id"] if im else None, "image_version": im["version"] if im else None,
            "image_url": storage.media_url(im["path"]) if im else None,
            "thumb_url": storage.media_url(_thumb_rel(im)) if im else None}


def _project_by_code(code: str) -> dict | None:
    n = _code_num(code)
    for row in S.D().execute("SELECT id, name, settings FROM projects").fetchall():
        try:
            st = json.loads(row[2] or "{}")
        except (TypeError, json.JSONDecodeError):
            continue
        if isinstance(st, dict) and _code_num(st.get("code")) == n:
            return {"id": row[0], "name": row[1]}
    return None


def _heuristic(name: str, scenes: list[dict]) -> list[dict]:
    """Cách đoán cũ (tệp không có mã take): mã cảnh sc_..., hoặc C05 / canh_05 trong tên."""
    n = _norm(Path(name or "").name)
    by_id = [s for s in scenes if s["id"].lower() in n]
    if by_id:
        return by_id
    nums = []
    for m in OLD_RE.finditer(n):
        k = int(m.group(1))
        if k not in nums:
            nums.append(k)
    by_num = {s["number"]: s for s in scenes}
    return [by_num[k] for k in nums if k in by_num]


STATUS_TEXT = {
    "ok": "Khớp mã take",
    "anh_cu": "Mã làm từ phiên bản ảnh cũ",
    "sai_du_an": "Mã thuộc dự án khác",
    "khong_ro": "Không có mã take — đoán theo tên tệp",
    "nhieu_kha_nang": "Nhiều cảnh có thể khớp",
    "khong_khop": "Không khớp cảnh nào",
}


def match(pid: str, mode: str, names: list[str]) -> dict:
    """Đọc mã take trong tên tệp -> dự án/cảnh/phiên bản ảnh/số take + trạng thái cho hàng chờ nhập."""
    mode = _mode(mode)
    p = S.get_project(pid)
    pcode = project_code(pid)
    scenes = _numbered(pid)
    by_id = {s["id"]: s for s in scenes}
    by_num = {s["number"]: s for s in scenes}
    images = {s["id"]: _scene_images(s["id"]) for s in scenes}
    table = "clips" if mode == "video" else "images"
    records = {s["id"]: (S.D().all("clips", "scene_id=?", (s["id"],)) if table == "clips" else images[s["id"]])
               for s in scenes}
    issued = (p.get("settings") or {}).get("flow_issued") or {}
    batch: dict[tuple[str, int], set[int]] = {}  # số take đã dành cho các tệp trước trong cùng lần nhập
    out = []
    for name in names:
        res: dict = {"name": name, "parts": parse_take_code(name), "status": "khong_khop", "scene_id": None,
                     "image_id": None, "image_version": None, "approved_image_version": None, "take": None,
                     "take_code": None, "duplicate": False, "other_project": None, "message": "", "candidates": []}
        parts = res["parts"]
        cands: list[dict] = []
        ver: int | None = None
        if parts and parts["project_code"] != pcode:
            res["status"] = "sai_du_an"
            other = _project_by_code(parts["project_code"])
            res["other_project"] = {"code": parts["project_code"], **(other or {})}
            res["message"] = (f"Mã {parts['project_code']} thuộc dự án "
                              f"{('“' + other['name'] + '”') if other else 'khác'}, không phải dự án này ({pcode}). "
                              "Chỉ nhập nếu chắc chắn tệp làm cho dự án này.")
            if parts["scene_number"] in by_num:
                cands = [by_num[parts["scene_number"]]]
        elif parts:
            ver = parts["image_version"]
            ids = [i for i in issued.get(_issue_key(parts["scene_number"], ver), []) if i in by_id] if ver is not None else []
            cands = [by_id[i] for i in ids] or ([by_num[parts["scene_number"]]] if parts["scene_number"] in by_num else [])
            if not cands:
                res["message"] = f"Dự án không có cảnh {scene_code(parts['scene_number'])}."
            elif len(cands) > 1:
                res["status"] = "nhieu_kha_nang"
                res["message"] = (f"Mã {scene_code(parts['scene_number'])} đã từng chỉ {len(cands)} cảnh khác nhau "
                                  "(cảnh đã đổi thứ tự). So khung hình để chọn đúng cảnh.")
        else:
            cands = _heuristic(name, scenes)
            res["status"] = "khong_ro" if len(cands) <= 1 else "nhieu_kha_nang"
            res["message"] = ("Tên tệp không có mã take. " +
                              (f"Đoán theo tên: {scene_code(cands[0]['number'])}. " if len(cands) == 1 else
                               "Tên chỉ nhiều cảnh. " if cands else "Không đoán được cảnh. ") +
                              "Hãy so khung hình và xác nhận cảnh.")
        res["candidates"] = [_scene_out(s, images[s["id"]]) for s in cands]
        if len(cands) == 1 and res["status"] != "sai_du_an":
            s = cands[0]
            res["scene_id"] = s["id"]
            ims = images[s["id"]]
            appr = _approved(s, ims)
            res["approved_image_version"] = appr["version"] if appr else None
            if mode == "video":
                im = next((i for i in ims if i["version"] == ver), None) if ver else appr
                if ver and not im:
                    res["status"], res["scene_id"] = "khong_khop", None
                    res["message"] = f"Cảnh {scene_code(s['number'])} không có ảnh phiên bản v{ver:02d}."
                elif not im:
                    res["status"] = "khong_khop" if parts else res["status"]
                    res["message"] = (res["message"] + " " if res["message"] else "") + \
                        f"Cảnh {scene_code(s['number'])} chưa có ảnh duyệt làm khung đầu."
                else:
                    res["image_id"], res["image_version"] = im["id"], im["version"]
                    if parts:
                        res["status"] = "ok" if appr and im["id"] == appr["id"] else "anh_cu"
                        if res["status"] == "anh_cu":
                            res["message"] = (f"Clip làm từ ảnh v{im['version']:02d}, ảnh duyệt hiện là "
                                              f"{('v%02d' % appr['version']) if appr else '(chưa có)'}. "
                                              "Vẫn gắn vào ảnh v%02d; cảnh sẽ được đánh dấu cần cập nhật." % im["version"])
            else:
                base = appr["version"] if appr else 0
                v = base if ver is None else ver
                res["image_version"] = v
                res["image_id"] = next((i["id"] for i in ims if i["version"] == v), None) if v else None
                if parts and ver is not None and ver and not res["image_id"]:
                    res["status"], res["scene_id"] = "khong_khop", None
                    res["message"] = f"Cảnh {scene_code(s['number'])} không có ảnh phiên bản v{ver:02d}."
                elif parts:
                    res["status"] = "ok" if v == base else "anh_cu"
                    if res["status"] == "anh_cu":
                        res["message"] = (f"Mã lấy khi ảnh duyệt là v{v:02d}, nay là "
                                          f"{('v%02d' % base) if base else '(chưa có)'}. Ảnh vẫn được nhập thành phiên bản mới.")
            if res["scene_id"] and res["image_version"] is not None:
                recs = records[s["id"]]
                wanted = parts["take"] if parts and parts["take"] else None
                taken = {int(t.get("take") or 0) for t in _takes(recs) if int(t.get("image_version") or 0) == res["image_version"]}
                mine = batch.setdefault((s["id"], res["image_version"]), set())
                if wanted and (wanted in taken or wanted in mine):
                    res["duplicate"] = True
                    res["message"] = (res["message"] + " " if res["message"] else "") + \
                        (f"Take {wanted:02d} đã được nhập trước đó" if wanted in taken else
                         f"Take {wanted:02d} trùng với tệp khác trong lần nhập này") + " — nếu nhập sẽ thành take mới."
                if wanted and wanted not in taken and wanted not in mine:
                    take = wanted
                else:
                    take = max([next_take(mode, recs, res["image_version"], res["image_id"])] + [k + 1 for k in mine])
                mine.add(take)
                num = parts["scene_number"] if parts and take == wanted else s["number"]
                res["take"] = take
                res["take_code"] = take_code(pcode, num, res["image_version"], take)
        if res["status"] == "ok" and not res["message"]:
            res["message"] = STATUS_TEXT["ok"]
        res["status_text"] = STATUS_TEXT[res["status"]]
        out.append(res)
    return {"mode": mode, "project_code": pcode, "files": out,
            "scenes": [_scene_out(s, images[s["id"]]) for s in scenes]}


# =================================================================== so khung hình (gợi ý cảnh)

SIG_W, SIG_H = 32, 18
HIST_LEVELS = 5
CROPS = (1.0, 0.85, 0.7)
_SIG_CACHE: dict[tuple[str, float, float], dict] = {}


def _shrink(im: Image.Image) -> Image.Image:
    """Thu về cỡ ~192x108 trước khi tính (cắt/thu nhỏ trên ảnh nhỏ nhanh hơn nhiều)."""
    im = im.convert("RGB")
    w, h = im.size
    k = max(w / (SIG_W * 6), h / (SIG_H * 6))
    return im.resize((max(SIG_W, round(w / k)), max(SIG_H, round(h / k))), Image.Resampling.BOX) if k > 1 else im


def _open_small(path: Path) -> Image.Image:
    with Image.open(path) as im:
        try:
            im.draft("RGB", (SIG_W * 6, SIG_H * 6))  # JPEG giải mã ở cỡ nhỏ cho nhanh
        except Exception:  # noqa: BLE001
            pass
        return _shrink(im)


def _signature(im: Image.Image, crop: float = 1.0) -> dict:
    im = _shrink(im)
    w, h = im.size
    if crop < 1.0:
        cw, ch = w * crop, h * crop
        im = im.crop((int((w - cw) / 2), int((h - ch) / 2), int((w + cw) / 2), int((h + ch) / 2)))
    a = np.asarray(im.resize((SIG_W, SIG_H), Image.Resampling.BOX), dtype=np.float32) / 255.0
    r, g, b = a[..., 0], a[..., 1], a[..., 2]
    lum = 0.299 * r + 0.587 * g + 0.114 * b
    ca, cb = r - g, 0.5 * (r + g) - b  # trục màu đối lập (gần giống a*, b* của Lab)
    sd = float(lum.std())
    ln = (lum - lum.mean()) / sd if sd > 1e-3 else np.zeros_like(lum)
    q = (np.asarray(im.resize((SIG_W * 2, SIG_H * 2), Image.Resampling.BOX), dtype=np.int32) * HIST_LEVELS) // 256
    idx = (q[..., 0] * HIST_LEVELS + q[..., 1]) * HIST_LEVELS + q[..., 2]
    hist = np.bincount(idx.ravel(), minlength=HIST_LEVELS ** 3).astype(np.float32)
    hist /= max(float(hist.sum()), 1.0)
    return {"ln": ln, "flat": sd <= 1e-3, "lum": lum, "ca": ca, "cb": cb, "hist": hist}


def similarity(a: dict, b: dict) -> float:
    """0..1: tương quan độ sáng (bố cục) + khoảng cách màu từng vùng + histogram màu."""
    corr = 0.0 if (a["flat"] or b["flat"]) else float((a["ln"] * b["ln"]).mean())
    corr = max(-1.0, min(1.0, corr))
    dist = float(np.abs(a["lum"] - b["lum"]).mean() * 0.5 + np.abs(a["ca"] - b["ca"]).mean()
                 + np.abs(a["cb"] - b["cb"]).mean())
    color = math.exp(-dist / 0.15)
    hist = float(np.sqrt(a["hist"] * b["hist"]).sum())
    return round(0.5 * (corr + 1) / 2 + 0.3 * color + 0.2 * hist, 4)


def _image_sigs(im: dict) -> list[dict] | None:
    thumb = storage.abs_path(_thumb_rel(im))
    path = thumb if thumb and thumb.exists() else storage.abs_path(im["path"])
    if not path or not path.exists():
        return None
    key = (str(path), path.stat().st_mtime, CROPS[-1])
    if key not in _SIG_CACHE:
        if len(_SIG_CACHE) > 4000:
            _SIG_CACHE.clear()
        try:
            small = _open_small(path)
        except Exception:  # noqa: BLE001
            return None
        _SIG_CACHE[key] = {"sigs": [_signature(small, c) for c in CROPS]}
    return _SIG_CACHE[key]["sigs"]


def rank(pid: str, frame: Path, scene_ids: list[str] | None = None, max_versions: int = 12) -> dict:
    """Xếp cảnh theo độ giống giữa khung hình tải lên và ảnh của cảnh (ảnh duyệt + các phiên bản gần nhất).
    Chỉ là gợi ý: người dựng luôn xác nhận."""
    try:
        with Image.open(frame) as im:
            im.load()
            fw, fh = im.size
            fsig = _signature(im.convert("RGB"))
    except Exception as e:  # noqa: BLE001
        raise S.BadRequest(f"Khung hình không phải ảnh hợp lệ: {e}") from e
    scenes = _numbered(pid)
    if scene_ids:
        scenes = [s for s in scenes if s["id"] in scene_ids]
    out = []
    for s in scenes:
        ims = _scene_images(s["id"])
        appr = _approved(s, ims)
        pool = sorted(ims, key=lambda i: -i["version"])[:max_versions]
        if appr and appr not in pool:
            pool.append(appr)
        best, best_im, appr_score = None, None, None
        for im in pool:
            sigs = _image_sigs(im)
            if not sigs:
                continue
            sc = max(similarity(fsig, g) for g in sigs)
            if appr and im["id"] == appr["id"]:
                appr_score = sc
            if best is None or sc > best + 1e-9 or (abs(sc - best) <= 1e-9 and appr and im["id"] == appr["id"]):
                best, best_im = sc, im
        if best_im is None:
            continue
        out.append({**_scene_out(s, ims), "score": best, "approved_score": appr_score,
                    "match_image_id": best_im["id"], "match_image_version": best_im["version"],
                    "match_image_url": storage.media_url(best_im["path"]),
                    "match_thumb_url": storage.media_url(_thumb_rel(best_im)),
                    "match_is_approved": bool(appr and best_im["id"] == appr["id"])})
    out.sort(key=lambda r: -r["score"])
    return {"frame": {"width": fw, "height": fh}, "ranking": out}


# =================================================================== nhập tệp

def import_take(pid: str, src: Path, filename: str, scene_id: str, mode: str, image_id: str | None = None,
                code: str | None = None, tool: str | None = None, lipsync: bool | None = None,
                user: dict | None = None) -> dict:
    """Nhập một tệp nhân viên làm (ảnh từ Flow, hoặc clip làm bằng Flow / Kling / Runway…) vào cảnh, ghi mã take vào
    params.flow_take. Clip của cảnh hát nhép (mặc định theo cảnh) được ghi lượt hát nhép: công cụ, ảnh khung đầu,
    đúng đoạn audio tuyệt đối của cảnh -> khi xuất phát 1x từ đầu cảnh, dịch khung được, kiểm tra khẩu hình được."""
    mode = _mode(mode)
    tool_code, tool_label, _ = tool_info(tool)
    pcode = project_code(pid)
    scenes = _numbered(pid)
    s = next((x for x in scenes if x["id"] == scene_id), None)
    if not s:
        raise S.NotFound("Không tìm thấy cảnh")
    ims = _scene_images(s["id"])
    appr = _approved(s, ims)
    issued = (S.get_project(pid).get("settings") or {}).get("flow_issued") or {}
    parts = parse_take_code(code or "") or parse_take_code(filename)
    # mã chỉ dùng khi thuộc dự án này và chỉ đúng cảnh được chọn (theo sổ phát mã hoặc số thứ tự hiện tại)
    if parts and parts["project_code"] == pcode:
        key_ids = issued.get(_issue_key(parts["scene_number"], parts["image_version"]), []) \
            if parts["image_version"] is not None else []
        if not (s["id"] in key_ids or (not key_ids and parts["scene_number"] == s["number"])):
            parts = None
    else:
        parts = None
    warnings: list[str] = []
    if mode == "video":
        im = None
        if image_id:
            im = next((i for i in ims if i["id"] == image_id), None)
            if not im:
                raise S.BadRequest("Ảnh khung đầu không thuộc cảnh này.")
        elif parts and parts["image_version"]:
            im = next((i for i in ims if i["version"] == parts["image_version"]), None)
        im = im or appr
        if im is None:
            warnings.append("Cảnh chưa có ảnh duyệt: clip được nhập nhưng không gắn ảnh khung đầu.")
        ver = im["version"] if im else 0
        rec = S.upload_clip(pid, s["id"], src, filename, im["id"] if im else None, tool or "flow")
        table = "clips"
    else:
        im = None
        base = appr["version"] if appr else 0
        ver = parts["image_version"] if parts and parts["image_version"] is not None else base
        if ver != base:
            warnings.append(f"Mã lấy khi ảnh duyệt là v{ver:02d}, nay là {('v%02d' % base) if base else '(chưa có)'}.")
        rec = S.upload_image(pid, s["id"], src, filename, "flow")
        table = "images"
    db = S.D()
    with db.lock:  # tính số take + ghi trong cùng khóa => hai lần nhập cùng lúc không trùng số
        records = db.all(table, "scene_id=?", (s["id"],))
        taken = {int(t.get("take") or 0) for t in _takes(records) if int(t.get("image_version") or 0) == ver}
        wanted = parts["take"] if parts and parts["take"] and parts["image_version"] in (None, ver) else None
        if not wanted and mode == "video":  # tên tệp không có mã: nhận mã của lượt đang giao cảnh này (nếu còn trống)
            from . import assignments
            rt = assignments.open_round_take(s["id"], ver)
            if rt and rt not in taken:
                take = wanted = rt
        if wanted and wanted not in taken:
            take = wanted
        else:
            take = next_take(mode, records, ver, im["id"] if im else None, exclude=rec["id"])
            if wanted:
                warnings.append(f"Take {wanted:02d} đã có; tệp này được ghi là take {take:02d}.")
        # giữ đúng mã trong tên tệp khi hợp lệ (dù cảnh đã đổi số thứ tự); số take phải đổi thì cấp mã mới
        num = parts["scene_number"] if parts and take == wanted else s["number"]
        tcode = take_code(pcode, num, ver, take)
        cur = db.get(table, rec["id"]) or rec
        params = dict(cur.get("params") or {})
        params["flow_take"] = {"code": tcode, "take": take, "image_version": ver, "file_name": filename,
                               "project_code": pcode, "scene_number": num}
        lip = _is_lipsync(s) if lipsync is None else bool(lipsync)
        if mode == "video" and lip:
            fps = _fps()
            src_kind = S.lipsync_audio_source(S.get_project(pid))
            params["lipsync"] = True
            params["lipsync_take"] = {"take": take, "tool": tool_code, "tool_label": tool_label + " — nhân viên tự làm",
                                      "model": None, "manual": True,
                                      "base": {"kind": "image", "id": im["id"] if im else None, "image_version": ver or None},
                                      "audio": {"source": src_kind, "start": s["start"], "end": s["end"]},
                                      "frames": {"start": round(s["start"] * fps), "end": round(s["end"] * fps), "fps": fps}}
        db.update(table, rec["id"], {"params": params})
    needs_update = False
    if mode == "video" and im and appr and im["id"] != appr["id"]:
        needs_update = True
        warnings.append(f"Clip làm từ ảnh v{im['version']:02d} nhưng ảnh duyệt hiện là v{appr['version']:02d}: "
                        "clip được gắn vào ảnh cũ và cảnh được đánh dấu cần cập nhật.")
        S.update_scene(pid, s["id"], {"data": {"needs_update": True}})
        sc = S.get_scene(pid, s["id"])
        if not (sc.get("data") or {}).get("needs_update"):  # bản service cũ chưa nhận khóa này
            db.update("scenes", s["id"], {"data": {**sc["data"], "needs_update": True}})
            S.touch(pid)
    round_info = None
    if mode == "video":  # 1.4: gắn clip vào đúng lượt giao (theo mã lượt; tên sai -> lượt đang mở của cảnh đã chọn)
        from . import assignments
        a = assignments.on_clip_imported(pid, s["id"], rec["id"], tcode, code or filename, user)
        if a:
            round_info = {"id": a["id"], "round": a["round"], "code": a["code"], "match": a["match"],
                          "source_changes": [c["text"] for c in a["late"]]}
            if a["late"]:
                warnings.append(f"Clip gắn vào lượt {a['round']} ({a['code']}); nguồn đã đổi sau khi giao: "
                                + "; ".join(c["text"] for c in a["late"]))
    return {"kind": "clip" if mode == "video" else "image", "record_id": rec["id"], "version": rec["version"],
            "scene_id": s["id"], "image_id": im["id"] if im else None, "image_version": ver, "take": take,
            "take_code": tcode, "file_name": filename, "needs_update": needs_update, "warnings": warnings,
            "assignment": round_info}

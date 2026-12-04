"""Giao cảnh – nhận clip – trả sửa (1.4 Đợt 2).

Mỗi lần giao một cảnh là một LƯỢT (bảng `assignments`). Lượt lưu nguyên "nguồn" tại lúc giao: ảnh khung đầu
(id + phiên bản), mốc đầu/cuối + khoảng khung, tệp nhạc và nguồn giọng, chỉ dẫn chuyển động. Clip nhân viên nộp về
(kể cả nộp muộn sau khi ảnh / điểm cắt đã đổi) được gắn vào ĐÚNG lượt theo mã lượt trong tên tệp; khi tên sai, người nhập
chọn cảnh bằng cơ chế đối chiếu khung đầu sẵn có, clip gắn vào lượt đang mở của cảnh đó.

Luồng công việc:  Sẵn sàng giao -> Đã giao -> Đã nộp -> Đã duyệt;  Đã nộp -> Trả sửa (lý do, ghi chú, mốc phát)
-> lượt mới (Đã giao, mã take mới) -> Đã nộp -> …  Trạng thái NGUỒN (ảnh / điểm cắt / nhạc / chỉ dẫn đã đổi so với
lúc giao) tính riêng, không trộn vào trạng thái công việc.

Duyệt / trả sửa dùng so-khớp phiên bản (rev): hai người cùng duyệt một cảnh, người bấm sau nhận lỗi xung đột nêu rõ
ai đã làm gì lúc nào thay vì ghi đè lựa chọn của người trước.
"""
from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone

from .db import get_db, new_id, now

STATUS_TEXT = {"giao": "Đã giao", "nop": "Đã nộp", "duyet": "Đã duyệt", "tra": "Đã trả sửa", "huy": "Đã hủy"}
WORK_TEXT = {
    "chua_san_sang": "Chưa duyệt ảnh", "anh_tinh": "Ảnh tĩnh chủ đích", "san_sang": "Sẵn sàng giao",
    "da_giao": "Đã giao", "can_sua": "Cần sửa", "da_nop": "Đã nộp — chờ duyệt", "da_duyet": "Đã duyệt",
    "da_co_clip": "Đã có clip (trước 1.4)",
}
RETURN_REASONS = {
    "khau_hinh": "Khẩu hình lệch", "thieu_doan": "Clip thiếu đoạn hát", "sai_nhan_vat": "Sai mặt / nhân vật",
    "sai_trang_phuc": "Sai trang phục", "chuyen_dong": "Chuyển động không tự nhiên", "bien_dang": "Méo / biến dạng (tay, mặt)",
    "chat_luong": "Mờ / nhiễu / chất lượng thấp", "noi_canh": "Không nối được cảnh trước / sau", "khac": "Khác",
}
OPEN = ("giao", "nop")
CUT_TOL = 0.021

# preset mặc định cho công cụ nhân viên dùng nhiều (chỉnh được trong app, lưu bảng tool_presets)
DEFAULT_PRESETS: list[dict] = [
    {"tool": "kling", "name": "Kling — hát nhép / chuyển động", "max_seconds": 10, "resolution": "1080p", "fps": 24,
     "prompt_prefix": "", "prompt_suffix": "", "end_frame": True, "ref_clip": False, "lipsync": True,
     "note": "Dùng ảnh khung đầu; cảnh hát nhép: tải đoạn giọng (…_giong.wav) vào phần Lip Sync. Xuất 1080p, không chèn chữ."},
    {"tool": "hailuo", "name": "Hailuo / MiniMax — chuyển động", "max_seconds": 10, "resolution": "1080p", "fps": 24,
     "prompt_prefix": "", "prompt_suffix": "", "end_frame": True, "ref_clip": False, "lipsync": False,
     "note": "Image-to-video từ ảnh khung đầu; giữ chuyển động nhẹ, máy quay chậm."},
    {"tool": "runway", "name": "Runway — chuyển động", "max_seconds": 10, "resolution": "1080p", "fps": 24,
     "prompt_prefix": "", "prompt_suffix": "", "end_frame": True, "ref_clip": True, "lipsync": False,
     "note": "Gen-4 image-to-video; có thể thêm ảnh cuối để nối động tác."},
    {"tool": "flow", "name": "Google Flow (Veo) — chuyển động", "max_seconds": 8, "resolution": "1080p", "fps": 24,
     "prompt_prefix": "", "prompt_suffix": "", "end_frame": False, "ref_clip": False, "lipsync": False,
     "note": "Frames to Video; cảnh dài hơn 8 s dùng Extend."},
    {"tool": "hedra", "name": "Hedra — hát nhép", "max_seconds": 60, "resolution": "1080p", "fps": 24,
     "prompt_prefix": "", "prompt_suffix": "", "end_frame": False, "ref_clip": False, "lipsync": True,
     "note": "Ảnh khung đầu + đoạn giọng đúng mốc; không đổi tốc độ audio."},
]


def D():
    return get_db()


def _S():
    from . import service
    return service


def _fp():
    from . import flow_pack
    return flow_pack


def _h(obj) -> str:
    return hashlib.sha1(json.dumps(obj, ensure_ascii=False, sort_keys=True).encode()).hexdigest()[:12]


def _who(user: dict | None) -> str:
    return (user or {}).get("display_name") or "khách"


def _event(a: dict, action: str, user: dict | None, **kw) -> list[dict]:
    hist = list(a.get("history") or [])
    hist.append({"at": now(), "action": action, "by": _who(user), **kw})
    return hist


# ------------------------------------------------------------------ preset công cụ

def presets() -> list[dict]:
    rows = D().all("tool_presets", order="name")
    if not rows:
        for p in DEFAULT_PRESETS:
            D().insert("tool_presets", {"id": f"tp_{p['tool']}", "tool": p["tool"], "name": p["name"], "data": p,
                                        "updated_at": now(), "updated_by": "mặc định"})
        rows = D().all("tool_presets", order="name")
    return [{"id": r["id"], "tool": r["tool"], "name": r["name"], **(r["data"] or {}), "updated_at": r["updated_at"],
             "updated_by": r["updated_by"]} for r in rows]


def save_preset(body: dict, user: dict | None) -> list[dict]:
    S = _S()
    fp = _fp()
    tool = body.get("tool") or ""
    fp.tool_info(tool)
    name = (body.get("name") or "").strip() or fp.TOOLS[tool][1]
    data = {k: body.get(k) for k in ("max_seconds", "resolution", "fps", "prompt_prefix", "prompt_suffix", "end_frame",
                                     "ref_clip", "lipsync", "note") if k in body}
    data.update(tool=tool, name=name)
    pid_ = body.get("id") or new_id("tp")
    if body.get("delete"):
        D().delete("tool_presets", pid_)
        return presets()
    if D().get("tool_presets", pid_):
        D().update("tool_presets", pid_, {"tool": tool, "name": name, "data": data, "updated_at": now(), "updated_by": _who(user)})
    else:
        if S.D().one("tool_presets", "name=?", (name,)):
            raise S.BadRequest("Đã có preset cùng tên")
        D().insert("tool_presets", {"id": pid_, "tool": tool, "name": name, "data": data, "updated_at": now(),
                                    "updated_by": _who(user)})
    return presets()


def _preset(tool: str | None) -> dict | None:
    if not tool:
        return None
    return next((p for p in presets() if p["id"] == tool or p["tool"] == tool), None)


# ------------------------------------------------------------------ bản dịch chỉ dẫn chuyển động

def motion_vi(s: dict) -> dict:
    d = s.get("data") or {}
    m = d.get("motion") or {}
    return {"subject": m.get("subject", ""), "environment": m.get("environment", ""), "camera": m.get("camera", ""),
            "action": (d.get("desc") or {}).get("action", ""), "keep": keep_details_text(s)}


def keep_details(s: dict, p: dict | None = None) -> list[str]:
    """Chi tiết phải giữ: khung đầu, nhân vật / trang phục / bối cảnh đã duyệt, quy tắc nhất quán, ghi chú cảnh."""
    S = _S()
    p = p or S.get_project(s["project_id"])
    d = s.get("data") or {}
    bible = p.get("bible") or {}
    out = ["Giữ nguyên khung đầu: mặt, tóc, trang phục, màu sắc, ánh sáng, bố cục"]
    cast = (d.get("cast") or {}).get("characters") or []
    for c in bible.get("characters") or []:
        if c.get("key") in cast or (not cast and c.get("name") and c["name"] in (d.get("desc") or {}).get("characters", "")):
            bits = ", ".join(x for x in (c.get("costume"), c.get("hair")) if x)
            if bits:
                out.append(f"{c.get('name')}: {bits}")
    for r in (bible.get("consistency_rules") or [])[:3]:
        out.append(r)
    if d.get("notes"):
        out.append(d["notes"])
    return out


def keep_details_text(s: dict) -> str:
    try:
        return "; ".join(keep_details(s))
    except Exception:  # noqa: BLE001
        return ""


def translation(s: dict) -> dict:
    """Bản tiếng Anh đang lưu + tình trạng so với chỉ dẫn tiếng Việt hiện tại."""
    vi = motion_vi(s)
    en = (s.get("data") or {}).get("motion_en") or {}
    if not en:
        return {"status": "chua_dich", "fields": {}, "error": None}
    st = en.get("status") or "ok"
    if st in ("ok", "sua_tay") and en.get("hash") != _h(vi):
        st = "cu"
    return {"status": st, "fields": {k: en.get(k, "") for k in ("subject", "environment", "camera", "action", "keep")},
            "error": en.get("error"), "provider": en.get("provider"), "at": en.get("at"), "by": en.get("by")}


TRANS_TEXT = {"ok": "Đã dịch", "sua_tay": "Đã sửa tay", "cu": "Bản dịch cũ (chỉ dẫn tiếng Việt đã đổi)",
              "chua_dich": "Chưa dịch", "loi": "Dịch lỗi"}


def prompt_en(s: dict, preset: dict | None = None) -> str | None:
    """Prompt tiếng Anh dựng HOÀN TOÀN từ bản dịch (không lẫn tiếng Việt). None khi chưa có bản dịch dùng được."""
    tr = translation(s)
    if tr["status"] not in ("ok", "sua_tay", "cu"):
        return None
    f = tr["fields"]
    parts = ["Animate this exact first frame as one continuous shot."]
    if f.get("subject"):
        parts.append(f"Subject motion: {f['subject'].rstrip('.')}.")
    if f.get("environment"):
        parts.append(f"Environment motion: {f['environment'].rstrip('.')}.")
    if f.get("camera"):
        parts.append(f"Camera: {f['camera'].rstrip('.')}.")
    if not (f.get("subject") or f.get("environment") or f.get("camera")) and f.get("action"):
        parts.append(f["action"].rstrip(".") + ".")
    if f.get("keep"):
        parts.append(f"Keep unchanged: {f['keep'].rstrip('.')}.")
    parts.append("Natural, subtle, realistic movement; cinematic music video. No text, no subtitles.")
    if (s.get("data") or {}).get("lipsync") and (s.get("data") or {}).get("section", "hat") != "dao":
        parts.append("The singer sings along to the provided vocal audio with accurate lip sync, real-time speed.")
    pre = (preset or {}).get("prompt_prefix") or ""
    suf = (preset or {}).get("prompt_suffix") or ""
    return " ".join(x for x in [pre.strip(), " ".join(parts), suf.strip()] if x)


def set_translation(pid: str, sid: str, fields: dict, user: dict | None) -> dict:
    S = _S()
    s = S.get_scene(pid, sid)
    vi = motion_vi(s)
    en = {k: (fields.get(k) or "").strip() for k in ("subject", "environment", "camera", "action", "keep")}
    en.update(status="sua_tay", hash=_h(vi), error=None, provider="người dùng", at=now(), by=_who(user))
    D().update("scenes", sid, {"data": {**s["data"], "motion_en": en}, "updated_at": now()})
    S.touch(pid)
    return S.get_scene(pid, sid)


def request_translate(pid: str, scene_ids: list[str] | None, provider: str | None, idem: str) -> dict:
    S = _S()
    return S.request_script(pid, "translate", provider, idem, scene_ids=scene_ids or [])


def handle_translate(ctx, prov) -> dict:
    """Tác vụ script_translate: dịch từng nhóm 6 cảnh; cảnh lỗi ghi rõ lỗi để người dùng sửa tay / thử lại."""
    S = _S()
    job = ctx.job
    pid = job["project_id"]
    ids = (job["request"].get("params") or {}).get("scene_ids") or []
    scenes = [s for s in S.alive_scenes(pid) if (not ids or s["id"] in ids)]
    todo = [s for s in scenes if any(motion_vi(s)[k] for k in ("subject", "environment", "camera", "action"))]
    ok = err = 0
    for i in range(0, len(todo), 6):
        part = todo[i:i + 6]
        ctx.progress(0.1 + 0.85 * i / max(1, len(todo)), f"Đang dịch chỉ dẫn cảnh {i + 1}-{i + len(part)}/{len(todo)}")
        items = [{"scene_id": s["id"], **motion_vi(s)} for s in part]
        try:
            res = prov.translate_motion(items)
            error = None
        except Exception as e:  # noqa: BLE001 — lưu lỗi vào từng cảnh, không bỏ cả tác vụ
            res, error = [None] * len(part), str(e)[:400]
        for s, item, r in zip(part, items, res):
            cur = S.get_scene(pid, s["id"])
            vi = motion_vi(cur)
            if r is None:
                prev = (cur["data"] or {}).get("motion_en") or {}
                en = {**prev, "status": "loi", "error": error, "provider": prov.name, "at": now()}
                err += 1
            else:
                left = [k for k, v in r.items() if v and _looks_vietnamese(v)]
                en = {**r, "hash": _h(vi), "provider": prov.name, "at": now(), "by": prov.label,
                      "status": "loi" if left else "ok",
                      "error": (f"Bản dịch còn chữ tiếng Việt ở: {', '.join(left)}" if left else None)}
                err += bool(left)
                ok += not left
            D().update("scenes", s["id"], {"data": {**cur["data"], "motion_en": en}, "updated_at": now()})
    S.touch(pid)
    if not todo:
        return {"message": "Không có chỉ dẫn chuyển động nào để dịch"}
    if ok == 0 and err:
        from .providers import ProviderError
        raise ProviderError(f"Dịch lỗi {err}/{len(todo)} cảnh: {error or 'còn chữ tiếng Việt'}")
    return {"message": f"Đã dịch {ok}/{len(todo)} cảnh" + (f", {err} cảnh lỗi — xem phiếu việc để sửa / thử lại" if err else "")}


_VI_MARKS = set("ăâđêôơưàảãáạằẳẵắặầẩẫấậèẻẽéẹềểễếệìỉĩíịòỏõóọồổỗốộờởỡớợùủũúụừửữứựỳỷỹýỵ")


def _looks_vietnamese(text: str) -> bool:
    t = text.lower()
    return sum(1 for c in t if c in _VI_MARKS) >= 2


# ------------------------------------------------------------------ nguồn tại lúc giao

def source_snapshot(p: dict, s: dict, number: int, im: dict, preset: dict | None, extra: dict | None = None) -> dict:
    S = _S()
    fp = _fp()
    fps = fp._fps()
    a = p.get("audio") or {}
    lip = fp._is_lipsync(s)
    vi = motion_vi(s)
    return {"number": number, "image_id": im["id"], "image_version": im["version"],
            "start": round(s["start"], 3), "end": round(s["end"], 3), "seconds": round(s["end"] - s["start"], 3),
            "fps": fps, "frame_start": round(s["start"] * fps), "frame_end": round(s["end"] * fps),
            "frames": round(s["end"] * fps) - round(s["start"] * fps),
            "audio": {"path": a.get("path"), "file": a.get("filename"), "duration": a.get("duration"),
                      "lipsync_source": S.lipsync_audio_source(p) if lip else None, "vocal_path": a.get("vocal_path")},
            "lipsync": lip, "motion_vi": vi, "motion_hash": _h({k: vi[k] for k in ("subject", "environment", "camera", "action")}),
            "end_frame": (extra or {}).get("end_frame"), "ref_clip": (extra or {}).get("ref_clip"),
            "tool": (preset or {}).get("tool"), "preset": (preset or {}).get("name")}


def source_changes(a: dict, s: dict | None, p: dict, images: dict[str, dict]) -> list[dict]:
    src = a.get("source") or {}
    if s is None:
        return [{"code": "xoa", "text": "Cảnh đã xóa / gộp sau khi giao"}]
    out = []
    d = s.get("data") or {}
    cur = s.get("approved_image_id")
    if cur != src.get("image_id"):
        v = images.get(cur, {}).get("version") if cur else None
        out.append({"code": "anh", "text": f"Ảnh duyệt đổi v{src.get('image_version')} → {('v%d' % v) if v else 'chưa duyệt'}"})
    if abs(s["start"] - (src.get("start") or 0)) > CUT_TOL or abs(s["end"] - (src.get("end") or 0)) > CUT_TOL:
        fps = src.get("fps") or 24
        out.append({"code": "diem_cat", "text": f"Điểm cắt đổi: khung {src.get('frame_start')}–{src.get('frame_end')} → "
                                                f"{round(s['start'] * fps)}–{round(s['end'] * fps)}"})
    if ((p.get("audio") or {}).get("path")) != (src.get("audio") or {}).get("path"):
        out.append({"code": "nhac", "text": "Tệp nhạc đã thay"})
    vi = motion_vi(s)
    if _h({k: vi[k] for k in ("subject", "environment", "camera", "action")}) != src.get("motion_hash"):
        out.append({"code": "chi_dan", "text": "Chỉ dẫn chuyển động đã sửa"})
    if d.get("hold_still"):
        out.append({"code": "anh_tinh", "text": "Cảnh đã chuyển sang ảnh tĩnh chủ đích"})
    return out


def ticket(p: dict, s: dict, src: dict, preset: dict | None) -> dict:
    """Phiếu việc ngắn: cần tạo gì, dài bao lâu, chi tiết phải giữ + prompt tiếng Anh + lời tiếng Việt riêng."""
    fp = _fp()
    sec = src["seconds"]
    lip = src["lipsync"]
    src_audio = (src.get("audio") or {}).get("lipsync_source")
    can_tao = (f"Clip HÁT NHÉP từ ảnh khung đầu v{src['image_version']}: ca sĩ hát đúng lời, khớp môi với đoạn "
               f"{'giọng tách' if src_audio == 'vocal' else 'nhạc'} của cảnh, tốc độ 1× (không kéo giãn audio)"
               if lip else f"Clip chuyển động từ ảnh khung đầu v{src['image_version']}: chuyển động nhẹ, tự nhiên theo chỉ dẫn")
    if src.get("end_frame"):
        can_tao += "; kết thúc khớp ảnh cuối (nối động tác sang cảnh sau)"
    mx = (preset or {}).get("max_seconds")
    do_dai = f"{sec:.2f} giây = {src['frames']} khung @{src['fps']} fps"
    if mx and sec > mx + 0.05:
        do_dai += f" (dài hơn giới hạn {mx} s của {preset.get('name')}: làm nhiều đoạn nối tiếp hoặc Extend)"
    else:
        do_dai += " (dài hơn được, app tự cắt; KHÔNG được ngắn hơn với cảnh hát)"
    tr = translation(s)
    return {"can_tao": can_tao, "do_dai": do_dai, "giu": keep_details(s, p), "prompt_en": prompt_en(s, preset),
            "translation": {"status": tr["status"], "text": TRANS_TEXT[tr["status"]], "error": tr.get("error")},
            "lyrics_vi": fp._lyrics(p, s), "motion_vi": motion_vi(s), "preset": preset,
            "optional": {"end_frame": bool((preset or {}).get("end_frame")), "ref_clip": bool((preset or {}).get("ref_clip"))}}


# ------------------------------------------------------------------ bảng giao việc

def _rounds(pid: str) -> list[dict]:
    return D().all("assignments", "project_id=?", (pid,), order="scene_id, round")


def work_state(s: dict, rounds: list[dict]) -> str:
    d = s.get("data") or {}
    if d.get("hold_still"):
        return "anh_tinh"
    latest = rounds[-1] if rounds else None
    if latest is None or latest["status"] == "huy":
        if not s.get("approved_image_id"):
            return "chua_san_sang"
        return "da_co_clip" if s.get("approved_clip_id") else "san_sang"
    if latest["status"] == "giao":
        parent = next((r for r in rounds if r["id"] == latest.get("parent_id")), None)
        return "can_sua" if parent and parent["status"] == "tra" else "da_giao"
    return {"nop": "da_nop", "duyet": "da_duyet", "tra": "can_sua"}[latest["status"]]


def _round_out(a: dict) -> dict:
    keep = ("id", "scene_id", "round", "code", "take", "status", "kind", "assignee_id", "assignee", "due", "tool", "clip_id",
            "parent_id", "batch_id", "return_reason", "return_note", "return_t", "rev", "created_by", "created_at",
            "updated_at", "submitted_at", "submitted_by", "reviewed_at", "reviewed_by", "source", "ticket", "history")
    return {**{k: a.get(k) for k in keep}, "status_text": STATUS_TEXT.get(a["status"], a["status"]),
            "return_reason_text": RETURN_REASONS.get(a.get("return_reason") or "", "")}


def _missing(clip: dict | None, s: dict, p: dict) -> dict | None:
    """Clip hát ngắn hơn cảnh: phần thiếu (giây) và có rơi vào lúc đang hát không."""
    if not clip:
        return None
    d = s.get("data") or {}
    off = int(d.get("lipsync_offset_frames") or 0) / 24
    have = (clip.get("duration") or 0) + max(0.0, off)
    need = s["end"] - s["start"]
    if have >= need - 0.05:
        return None
    a, b = s["start"] + have, s["end"]
    voice = ((p.get("audio") or {}).get("voice") or {}).get("regions") or []
    sung = sum(max(0.0, min(b, r["end"]) - max(a, r["start"])) for r in voice)
    return {"from": round(a, 3), "to": round(b, 3), "seconds": round(b - a, 3), "sung_seconds": round(sung, 3),
            "while_singing": sung > 0.05 or (not voice and bool(d.get("lipsync")))}


def board(pid: str, user: dict | None = None) -> dict:
    S = _S()
    fp = _fp()
    p = S.get_project(pid)
    pcode = fp.project_code(pid)
    scenes = fp._numbered(pid)
    images = {im["id"]: im for im in D().all("images", "project_id=?", (pid,))}
    clips = {c["id"]: c for c in D().all("clips", "project_id=?", (pid,))}
    by_scene: dict[str, list[dict]] = {}
    for a in _rounds(pid):
        by_scene.setdefault(a["scene_id"], []).append(a)
    rows = []
    today = datetime.now(timezone.utc).date().isoformat()
    for s in scenes:
        rs = sorted(by_scene.get(s["id"], []), key=lambda x: x["round"])
        latest = rs[-1] if rs else None
        im = images.get(s.get("approved_image_id") or "")
        ws = work_state(s, rs)
        changes = source_changes(latest, s, p, images) if latest and latest["status"] in OPEN else []
        clip = clips.get(latest["clip_id"]) if latest and latest.get("clip_id") else None
        returns = sum(1 for r in rs if r["status"] == "tra")
        rows.append({
            "scene_id": s["id"], "number": s["number"], "code": fp.scene_code(s["number"]), "label": s.get("label", ""),
            "start": s["start"], "end": s["end"], "seconds": round(s["end"] - s["start"], 2),
            "kind": "hat_nhep" if fp._is_lipsync(s) else "chuyen_dong",
            "kind_text": "Hát nhép" if fp._is_lipsync(s) else "Chuyển động",
            "thumb": S.storage.media_url(fp._thumb_rel(im)) if im else None,
            "image_version": im["version"] if im else None,
            "work": ws, "work_text": WORK_TEXT[ws],
            "assignee": latest.get("assignee") if latest else None, "assignee_id": latest.get("assignee_id") if latest else None,
            "due": latest.get("due") if latest else None,
            "overdue": bool(latest and latest["status"] == "giao" and latest.get("due") and latest["due"] < today),
            "round": latest["round"] if latest else None, "returns": returns,
            "source_changes": changes, "source_state": "doi" if changes else ("ok" if latest else None),
            "current": _round_out(latest) if latest else None,
            "rounds": [_round_out(r) for r in rs],
            "clip": ({"id": clip["id"], "version": clip["version"], "duration": clip.get("duration"),
                      "url": S.storage.media_url(clip["path"]), "image_id": clip.get("image_id"),
                      "image_version": (images.get(clip.get("image_id") or "") or {}).get("version")} if clip else None),
            "missing": _missing(clip, s, p) if latest and latest["status"] == "nop" else None,
            "approved_clip_id": s.get("approved_clip_id"),
            "legacy": not rs and bool(s.get("approved_clip_id")),
            "translation": TRANS_TEXT[translation(s)["status"]], "translation_status": translation(s)["status"],
        })
    me = (user or {}).get("id")
    return {"project_code": pcode, "rows": rows, "me": me, "statuses": WORK_TEXT, "reasons": RETURN_REASONS,
            "presets": presets(), "tools": {k: v[1] for k, v in fp.TOOLS.items()}}


def scene_ticket(pid: str, sid: str, tool: str | None = None) -> dict:
    S = _S()
    fp = _fp()
    p = S.get_project(pid)
    s = next((x for x in fp._numbered(pid) if x["id"] == sid), None)
    if not s:
        raise S.NotFound("Không tìm thấy cảnh")
    im = D().get("images", s["approved_image_id"]) if s.get("approved_image_id") else None
    if not im:
        raise S.BadRequest("Cảnh chưa duyệt ảnh — chưa giao được")
    latest = max(D().all("assignments", "scene_id=?", (sid,)), key=lambda a: a["round"], default=None)
    pre = _preset(tool or (latest or {}).get("tool"))
    src = source_snapshot(p, s, s["number"], im, pre)
    tk = ticket(p, s, src, pre)
    if latest and latest["status"] in OPEN and (latest.get("ticket") or {}).get("tra_sua"):
        tk["tra_sua"] = latest["ticket"]["tra_sua"]  # lượt đang mở là lượt sửa: phiếu luôn kèm lý do + mốc trả sửa
    return {"ticket": tk, "source": src, "translation": translation(s), "motion_vi": motion_vi(s)}


# ------------------------------------------------------------------ giao / sửa / hủy

def _reserve_take(sid: str, image_version: int, image_id: str) -> int:
    fp = _fp()
    clips = D().all("clips", "scene_id=?", (sid,))
    taken = [a["take"] or 0 for a in D().all("assignments", "scene_id=?", (sid,))
             if (a.get("source") or {}).get("image_version") == image_version]
    return max([fp.next_take("video", clips, image_version, image_id)] + [t + 1 for t in taken])


def _new_round(pid: str, p: dict, s: dict, number: int, im: dict, pcode: str, *, assignee_id, assignee, due, tool,
               user, batch_id, parent: dict | None = None, extra: dict | None = None) -> dict:
    fp = _fp()
    pre = _preset(tool)
    src = source_snapshot(p, s, number, im, pre, extra)
    take = _reserve_take(s["id"], im["version"], im["id"])
    code = fp.take_code(pcode, number, im["version"], take)
    prev_rounds = D().all("assignments", "scene_id=?", (s["id"],))
    rnd = max([r["round"] for r in prev_rounds] + [0]) + 1
    tk = ticket(p, s, src, pre)
    if parent:
        tk["tra_sua"] = {"round": parent["round"], "code": parent["code"],
                         "reason": RETURN_REASONS.get(parent.get("return_reason") or "", ""),
                         "note": parent.get("return_note") or "", "t": parent.get("return_t")}
    a = {"id": new_id("as"), "project_id": pid, "scene_id": s["id"], "round": rnd, "code": code, "take": take,
         "status": "giao", "kind": "hat_nhep" if src["lipsync"] else "chuyen_dong",
         "assignee_id": assignee_id, "assignee": assignee, "due": due, "tool": (pre or {}).get("tool") or tool,
         "source": src, "ticket": tk, "clip_id": None, "parent_id": parent["id"] if parent else None,
         "batch_id": batch_id, "rev": 1, "created_by": _who(user), "created_at": now(), "updated_at": now(),
         "history": [{"at": now(), "action": "giao", "by": _who(user), "assignee": assignee, "due": due, "code": code,
                      **({"from_round": parent["round"]} if parent else {})}]}
    D().insert("assignments", a)
    fp._remember_issued(pid, [(fp._issue_key(number, im["version"]), s["id"])])
    return a


def assign(pid: str, scene_ids: list[str], assignee_id: str | None, assignee: str | None, due: str | None,
           tool: str | None, user: dict | None, with_end_frame: bool = False, with_ref_clip: bool = False) -> dict:
    """Giao theo lô. Cảnh đang có lượt mở (Đã giao / Đã nộp) chỉ được đổi người / hạn, không tạo lượt trùng."""
    S = _S()
    fp = _fp()
    p = S.get_project(pid)
    pcode = fp.project_code(pid)
    if assignee_id and not assignee:
        u = D().get("users", assignee_id)
        assignee = u["display_name"] if u else None
    if not (assignee or "").strip():
        raise S.BadRequest("Chọn người phụ trách")
    if due:
        try:
            datetime.fromisoformat(due)
        except ValueError as e:
            raise S.BadRequest("Hạn phải theo dạng YYYY-MM-DD") from e
    ordered = fp._numbered(pid)
    scenes = {s["id"]: s for s in ordered}
    batch = new_id("lo")
    made, updated, skipped = [], [], []
    db = D()
    with db.lock:  # hai người bấm giao cùng lúc không tạo hai lượt mở cho một cảnh
        for sid in scene_ids:
            s = scenes.get(sid)
            if not s:
                skipped.append({"scene_id": sid, "reason": "Cảnh không còn"})
                continue
            if (s.get("data") or {}).get("hold_still"):
                skipped.append({"scene_id": sid, "reason": f"{fp.scene_code(s['number'])}: ảnh tĩnh chủ đích"})
                continue
            im = D().get("images", s["approved_image_id"]) if s.get("approved_image_id") else None
            if not im:
                skipped.append({"scene_id": sid, "reason": f"{fp.scene_code(s['number'])}: chưa duyệt ảnh"})
                continue
            rs = sorted(D().all("assignments", "scene_id=?", (sid,)), key=lambda a: a["round"])
            open_ = next((r for r in reversed(rs) if r["status"] in OPEN), None)
            if open_:
                db.update("assignments", open_["id"], {
                    "assignee_id": assignee_id, "assignee": assignee, "due": due or open_.get("due"),
                    "tool": tool or open_.get("tool"), "rev": open_["rev"] + 1, "updated_at": now(),
                    "history": _event(open_, "doi_nguoi", user, assignee=assignee, due=due)})
                updated.append(open_["id"])
                continue
            i = s["number"] - 1  # ảnh cuối = ảnh duyệt cảnh sau; clip tham chiếu = clip đã chọn của cảnh trước
            nxt = ordered[i + 1] if i + 1 < len(ordered) else None
            prv = ordered[i - 1] if i > 0 else None
            extra = {"end_frame": (nxt or {}).get("approved_image_id") if with_end_frame else None,
                     "ref_clip": (prv or {}).get("approved_clip_id") if with_ref_clip else None}
            made.append(_new_round(pid, p, s, s["number"], im, pcode, assignee_id=assignee_id, assignee=assignee,
                                   due=due, tool=tool, user=user, batch_id=batch, extra=extra)["id"])
    S.touch(pid)
    return {"batch_id": batch, "created": made, "updated": updated, "skipped": skipped}


def _cas(aid: str, rev: int, vals: dict) -> bool:
    """Ghi có điều kiện: chỉ khi lượt còn đúng phiên bản người dùng đã thấy."""
    enc = D()._encode("assignments", {**vals, "rev": rev + 1, "updated_at": now()})
    sets = ",".join(f"{k}=?" for k in enc)
    r = D().execute(f"UPDATE assignments SET {sets} WHERE id=? AND rev=?", (*enc.values(), aid, rev))
    return r.rowcount == 1


def _conflict(a: dict) -> Exception:
    S = _S()
    last = (a.get("history") or [{}])[-1]
    act = {"duyet": "duyệt", "tra": "trả sửa", "nop": "nộp clip", "giao": "giao", "doi_nguoi": "đổi người / hạn",
           "huy": "hủy"}.get(last.get("action"), last.get("action", "cập nhật"))
    at = (last.get("at") or "")[:19].replace("T", " ")
    return S.Conflict(f"Lượt {a['code']} vừa được {last.get('by', 'người khác')} {act} lúc {at} (UTC) — "
                      f"trạng thái hiện là “{STATUS_TEXT.get(a['status'], a['status'])}”. Đã tải lại, hãy xem lại.")


def _get(aid: str) -> dict:
    a = D().get("assignments", aid)
    if not a:
        raise _S().NotFound("Không thấy lượt giao")
    return a


def update(aid: str, body: dict, user: dict | None) -> dict:
    S = _S()
    a = _get(aid)
    exp = body.get("expected_rev")
    if exp is not None and int(exp) != a["rev"]:
        raise _conflict(a)
    vals = {k: body[k] for k in ("assignee", "assignee_id", "due", "tool") if k in body}
    if not vals:
        return a
    if not _cas(aid, a["rev"], {**vals, "history": _event(a, "doi_nguoi", user, **vals)}):
        raise _conflict(_get(aid))
    S.touch(a["project_id"])
    return _get(aid)


def cancel(aid: str, expected_rev: int | None, user: dict | None) -> dict:
    S = _S()
    a = _get(aid)
    if expected_rev is not None and int(expected_rev) != a["rev"]:
        raise _conflict(a)
    if a["status"] not in OPEN:
        raise S.BadRequest("Chỉ hủy được lượt đang giao / đang chờ duyệt")
    if not _cas(aid, a["rev"], {"status": "huy", "history": _event(a, "huy", user)}):
        raise _conflict(_get(aid))
    S.touch(a["project_id"])
    return _get(aid)


# ------------------------------------------------------------------ nộp clip (gắn với lượt)

def on_clip_imported(pid: str, scene_id: str, clip_id: str, take_code: str | None, filename: str,
                     user: dict | None = None) -> dict | None:
    """Gắn clip vừa nhập vào lượt: theo mã lượt trong tên tệp; không có mã thì vào lượt đang mở của cảnh.
    Lượt đã trả sửa -> chuyển sang lượt con đang mở; lượt đã có clip -> tạo lượt mới (nộp lại)."""
    S = _S()
    fp = _fp()
    rs = sorted(D().all("assignments", "scene_id=?", (scene_id,)), key=lambda a: a["round"])
    if not rs:
        return None
    parts = fp.parse_take_code(filename)
    wanted = None
    if parts and parts["image_version"] is not None and parts["take"] is not None:
        wanted = fp.take_code(parts["project_code"], parts["scene_number"], parts["image_version"], parts["take"])
    a = next((r for r in rs if wanted and r["code"] == wanted), None)
    how = "ma_luot" if a else "canh"
    if a is None:
        a = next((r for r in reversed(rs) if r["status"] == "giao"), None)
        if a is None:
            return None
    if a["status"] == "tra":
        child = next((r for r in rs if r.get("parent_id") == a["id"] and r["status"] == "giao"), None)
        if child:
            a, how = child, "luot_con"
    if a["status"] == "huy":
        return None
    clip = D().get("clips", clip_id) or {}
    p = S.get_project(pid)
    s = S.get_scene(pid, scene_id)
    images = {im["id"]: im for im in D().all("images", "scene_id=?", (scene_id,))}
    late = source_changes(a, s, p, images)
    info = {"clip_id": clip_id, "clip_version": clip.get("version"), "file": filename, "match": how,
            "source_changes": [c["text"] for c in late]}
    if a.get("clip_id") and a["clip_id"] != clip_id:  # lượt đã có clip -> nộp lại = lượt mới, nguồn giữ như lượt cũ
        new = {**a, "id": new_id("as"), "round": max(r["round"] for r in rs) + 1, "parent_id": a["id"],
               "code": take_code or a["code"], "take": (fp.parse_take_code(take_code or "") or {}).get("take") or a["take"],
               "status": "nop", "clip_id": clip_id, "rev": 1, "submitted_at": now(), "submitted_by": _who(user),
               "reviewed_at": None, "reviewed_by": None, "return_reason": None, "return_note": None, "return_t": None,
               "created_at": now(), "updated_at": now(), "history": [{"at": now(), "action": "nop", "by": _who(user),
                                                                      "from_round": a["round"], **info}]}
        D().insert("assignments", new)
        S.touch(pid)
        return {**new, "match": how, "late": late}
    for _ in range(3):
        cur = _get(a["id"])
        if _cas(cur["id"], cur["rev"], {"status": "nop", "clip_id": clip_id, "submitted_at": now(),
                                        "submitted_by": _who(user), "history": _event(cur, "nop", user, **info)}):
            break
    S.touch(pid)
    return {**_get(a["id"]), "match": how, "late": late}


def open_round_take(scene_id: str, image_version: int) -> int | None:
    """Số take của lượt đang giao (cùng phiên bản ảnh) — tệp nộp về không có mã thì nhận đúng mã lượt."""
    rs = [r for r in D().all("assignments", "scene_id=?", (scene_id,)) if r["status"] == "giao"
          and (r.get("source") or {}).get("image_version") == image_version]
    return max(rs, key=lambda r: r["round"])["take"] if rs else None


# ------------------------------------------------------------------ duyệt / trả sửa

def approve(aid: str, expected_rev: int, user: dict | None, accept_source_change: bool = False) -> dict:
    S = _S()
    a = _get(aid)
    if int(expected_rev) != a["rev"]:
        raise _conflict(a)
    if a["status"] != "nop" or not a.get("clip_id"):
        raise S.BadRequest("Chỉ duyệt được lượt đã nộp clip")
    p = S.get_project(a["project_id"])
    s = S.get_scene(a["project_id"], a["scene_id"])
    images = {im["id"]: im for im in D().all("images", "scene_id=?", (a["scene_id"],))}
    ch = source_changes(a, s, p, images)
    if ch and not accept_source_change:
        raise S.BadRequest("Nguồn đã đổi sau khi giao: " + "; ".join(c["text"] for c in ch) +
                           ". Xác nhận 'Vẫn duyệt' nếu clip vẫn dùng được, hoặc trả sửa.")
    if not _cas(aid, a["rev"], {"status": "duyet", "reviewed_at": now(), "reviewed_by": _who(user),
                                "history": _event(a, "duyet", user, clip_id=a["clip_id"],
                                                  source_changes=[c["text"] for c in ch])}):
        raise _conflict(_get(aid))
    S.approve_clip(a["project_id"], a["scene_id"], a["clip_id"])
    return _get(aid)


def return_round(aid: str, expected_rev: int, reason: str, note: str, t: float | None, due: str | None,
                 user: dict | None) -> dict:
    S = _S()
    fp = _fp()
    a = _get(aid)
    if int(expected_rev) != a["rev"]:
        raise _conflict(a)
    if a["status"] != "nop":
        raise S.BadRequest("Chỉ trả sửa được lượt đã nộp clip")
    if reason not in RETURN_REASONS:
        raise S.BadRequest("Chọn lý do trả sửa")
    if not _cas(aid, a["rev"], {"status": "tra", "return_reason": reason, "return_note": (note or "").strip()[:2000],
                                "return_t": t, "reviewed_at": now(), "reviewed_by": _who(user),
                                "history": _event(a, "tra", user, reason=RETURN_REASONS[reason], note=note, t=t,
                                                  clip_id=a.get("clip_id"))}):
        raise _conflict(_get(aid))
    a = _get(aid)
    pid = a["project_id"]
    p = S.get_project(pid)
    scenes = fp._numbered(pid)
    s = next((x for x in scenes if x["id"] == a["scene_id"]), None)
    child = None
    if s and s.get("approved_image_id") and not (s.get("data") or {}).get("hold_still"):
        im = D().get("images", s["approved_image_id"])
        child = _new_round(pid, p, s, s["number"], im, fp.project_code(pid), assignee_id=a.get("assignee_id"),
                           assignee=a.get("assignee"), due=due or a.get("due"), tool=a.get("tool"), user=user,
                           batch_id=a.get("batch_id"), parent=a,
                           extra={"end_frame": (a.get("source") or {}).get("end_frame")})
    S.touch(pid)
    return {"returned": a, "next": child}


# ------------------------------------------------------------------ gói theo lượt

def pack_overrides(pid: str, aids: list[str]) -> dict[str, dict]:
    out = {}
    for aid in aids:
        a = D().get("assignments", aid)
        if a and a["project_id"] == pid and a["status"] in ("giao",):
            out[a["scene_id"]] = a
    if not out:
        raise _S().BadRequest("Chưa chọn lượt đang giao nào để tải gói")
    return out


# ------------------------------------------------------------------ việc đang chờ (trang chủ)

def inbox_items(p: dict, scenes: list[dict], user: dict | None) -> list[dict]:
    from .inbox import _item
    rs = D().all("assignments", "project_id=?", (p["id"],))
    if not rs:
        return []
    alive = {s["id"] for s in scenes}
    latest: dict[str, dict] = {}
    for r in rs:
        if r["scene_id"] in alive and (r["scene_id"] not in latest or r["round"] > latest[r["scene_id"]]["round"]):
            latest[r["scene_id"]] = r
    me = (user or {}).get("id")
    role = (user or {}).get("role")
    mine = [r for r in latest.values() if r["status"] == "giao" and (me is None or r.get("assignee_id") == me)]
    fixes = [r for r in mine if r.get("parent_id")]
    out = []
    if fixes:
        out.append(_item(p, "giao_sua", f"{len(fixes)} cảnh bị trả sửa", "giao-viec/can-sua", len(fixes),
                         "; ".join(f"{r['code']}: {RETURN_REASONS.get((D().get('assignments', r['parent_id']) or {}).get('return_reason') or '', '')}"
                                   for r in fixes[:3]), prio=1, who="clip"))
    if len(mine) > len(fixes):
        out.append(_item(p, "giao_moi", f"{len(mine) - len(fixes)} cảnh được giao{' cho bạn' if me else ''}", "giao-viec/cua-toi",
                         len(mine) - len(fixes), prio=3, who="clip"))
    waiting = [r for r in latest.values() if r["status"] == "nop"]
    if waiting and role in (None, "admin", "editor", "reviewer"):
        out.append(_item(p, "giao_cho_duyet", f"{len(waiting)} clip chờ duyệt", "giao-viec/cho-duyet", len(waiting), prio=2,
                         who="duyet"))
    return out

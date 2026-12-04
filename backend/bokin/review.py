"""Duyệt toàn bài (1.4): ghi chú "Cần sửa" theo mốc phát, quyết định duyệt gắn với ảnh + điểm cắt + nhạc đã xem,
đánh dấu cảnh bị ảnh hưởng khi nguồn đổi, và phân loại cảnh trước khi xuất.

Quyết định duyệt là một bản ghi bất biến trong bảng `reviews`: mỗi lần chốt lưu lại đúng ảnh (id + phiên bản),
khoảng thời gian từng cảnh và chữ ký tệp nhạc. Trạng thái hiện tại luôn được TÍNH lại bằng cách so dự án với lần
chốt gần nhất, nên dữ liệu cũ (1.3, chưa từng duyệt toàn bài) hiện đúng là "chưa duyệt toàn bài".
"""
from __future__ import annotations

from .db import get_db, new_id, now

# nhóm lỗi hay gặp khi nghe cả bài (bấm nhanh lúc nhạc đang chạy)
FIX_TAGS: dict[str, str] = {
    "trang_phuc": "Sai trang phục",
    "lap_goc": "Lặp góc máy",
    "diem_cat": "Điểm cắt chưa đẹp",
    "khau_hinh": "Khẩu hình chưa khớp",
    "nhan_vat": "Sai mặt / nhân vật",
    "anh": "Ảnh chưa đạt",
    "khac": "Khác",
}

REASON_TEXT = {
    "moi": "Cảnh mới sau lần duyệt",
    "anh": "Ảnh đã đổi",
    "diem_cat": "Điểm cắt đã đổi",
    "nhac": "Tệp nhạc đã thay",
    "chua_duyet_anh": "Ảnh chưa duyệt",
    "can_sua": "Còn ghi chú cần sửa",
    "clip_cu": "Clip làm từ ảnh cũ",
    "clip_ngan": "Clip hát ngắn hơn cảnh",
    "khau_hinh": "Khẩu hình chưa duyệt",
}

CUT_TOL = 0.021  # giây — lệch nhỏ hơn nửa khung 24 fps coi như giữ nguyên


def D():
    return get_db()


def _svc():
    from . import service
    return service


def audio_sig(p: dict) -> dict | None:
    a = p.get("audio") or None
    if not a:
        return None
    return {"path": a.get("path"), "filename": a.get("filename"), "duration": round(float(a.get("duration") or 0), 3)}


def _images_by_id(pid: str) -> dict[str, dict]:
    return {im["id"]: im for im in D().all("images", "project_id=?", (pid,))}


def current_image(s: dict, images: dict[str, dict]) -> dict | None:
    if s.get("approved_image_id") and s["approved_image_id"] in images:
        return images[s["approved_image_id"]]
    mine = [im for im in images.values() if im["scene_id"] == s["id"]]
    return max(mine, key=lambda x: x["version"]) if mine else None


# ------------------------------------------------------------------ ghi chú "Cần sửa"

def note_context(pid: str, scene_id: str | None) -> dict:
    """Ảnh / clip / điểm cắt của cảnh tại lúc ghi chú — để biết sau đó cảnh đã được sửa chưa."""
    if not scene_id:
        return {}
    s = D().get("scenes", scene_id)
    if not s or s["project_id"] != pid:
        return {}
    images = _images_by_id(pid)
    im = current_image(s, images)
    cl = D().get("clips", s["approved_clip_id"]) if s.get("approved_clip_id") else None
    return {"image_id": im["id"] if im else None, "image_version": im["version"] if im else None,
            "image_approved": bool(im and im["id"] == s.get("approved_image_id")),
            "clip_id": cl["id"] if cl else None, "clip_version": cl["version"] if cl else None,
            "start": s["start"], "end": s["end"]}


def scene_at(pid: str, t: float) -> dict | None:
    scenes = _svc().alive_scenes(pid)
    for s in scenes:
        if s["start"] <= t < s["end"]:
            return s
    return scenes[-1] if scenes else None


def add_note(pid: str, text: str, scene_id: str | None, t: float | None, kind: str = "note",
             tag: str | None = None, user: dict | None = None, area: str | None = None) -> dict:
    svc = _svc()
    svc.get_project(pid)
    kind = "fix" if kind == "fix" else "note"
    tag = tag if tag in FIX_TAGS else None
    text = (text or "").strip()
    if not text and kind == "fix" and tag:
        text = FIX_TAGS[tag]
    if not text:
        raise svc.BadRequest("Ghi chú trống")
    if t is not None and not scene_id:
        s = scene_at(pid, t)
        scene_id = s["id"] if s else None
    if scene_id:
        s = D().get("scenes", scene_id)
        if not s or s["project_id"] != pid:
            raise svc.BadRequest("Cảnh không thuộc dự án")
    ctx = note_context(pid, scene_id)
    if area:
        ctx["area"] = area
    return D().insert("comments", {
        "id": new_id("cm"), "project_id": pid, "scene_id": scene_id, "t": t, "text": text[:2000],
        "user_id": user["id"] if user else None, "username": (user["display_name"] if user else "khách"),
        "status": "open", "created_at": now(), "kind": kind, "tag": tag, "context": ctx})


def open_fixes(pid: str) -> list[dict]:
    return D().all("comments", "project_id=? AND status='open' AND kind='fix'", (pid,), order="t")


# ------------------------------------------------------------------ quyết định duyệt toàn bài

def snapshot(pid: str) -> list[dict]:
    images = _images_by_id(pid)
    rows = []
    for i, s in enumerate(_svc().alive_scenes(pid), 1):
        im = current_image(s, images)
        rows.append({"scene_id": s["id"], "number": f"{i:02d}", "label": s["label"],
                     "start": round(s["start"], 3), "end": round(s["end"], 3),
                     "image_id": im["id"] if im else None, "image_version": im["version"] if im else None,
                     "image_approved": bool(im and im["id"] == s.get("approved_image_id")),
                     "hold_still": bool((s["data"] or {}).get("hold_still"))})
    return rows


def save_review(pid: str, decision: str, note: str = "", user: dict | None = None,
                watched: dict | None = None) -> dict:
    """decision: 'approved' (chốt duyệt toàn bài) hoặc 'needs_fix' (đã xem, còn cần sửa)."""
    svc = _svc()
    p = svc.get_project(pid)
    if decision not in ("approved", "needs_fix"):
        raise svc.BadRequest("Quyết định không hợp lệ")
    snap = snapshot(pid)
    if not snap:
        raise svc.BadRequest("Chưa có cảnh để duyệt")
    fixes = open_fixes(pid)
    if decision == "approved":
        problems = []
        no_img = [r["number"] for r in snap if not r["image_id"]]
        unapproved = [r["number"] for r in snap if r["image_id"] and not r["image_approved"]]
        if no_img:
            problems.append(f"{len(no_img)} cảnh chưa có ảnh ({', '.join(no_img[:8])})")
        if unapproved:
            problems.append(f"{len(unapproved)} cảnh chưa duyệt ảnh ({', '.join(unapproved[:8])})")
        if fixes:
            problems.append(f"còn {len(fixes)} ghi chú cần sửa")
        if problems:
            raise svc.BadRequest("Chưa chốt được duyệt toàn bài: " + "; ".join(problems))
    summary = {"scenes": len(snap), "open_fixes": len(fixes), "audio": audio_sig(p),
               "duration": round(float((p.get("audio") or {}).get("duration") or (snap[-1]["end"] if snap else 0)), 3),
               "watched": watched or None, "project_rev": p.get("rev")}
    row = D().insert("reviews", {"id": new_id("rv"), "project_id": pid, "kind": "full", "decision": decision,
                                 "user_id": user["id"] if user else None,
                                 "username": user["display_name"] if user else "khách",
                                 "note": (note or "").strip()[:2000], "snapshot": snap, "summary": summary,
                                 "created_at": now()})
    svc.touch(pid)
    return row


def reviews(pid: str) -> list[dict]:
    return D().all("reviews", "project_id=? AND kind='full'", (pid,), order="created_at DESC")


def review_status(pid: str, p: dict | None = None, scenes: list[dict] | None = None) -> dict:
    """So dự án hiện tại với lần chốt duyệt gần nhất → cảnh bị ảnh hưởng (ảnh / điểm cắt / nhạc / cảnh mới)."""
    svc = _svc()
    p = p or svc.get_project(pid)
    scenes = scenes if scenes is not None else svc.alive_scenes(pid)
    allr = reviews(pid)
    if not allr:
        return {"state": "chua_duyet", "last": None, "approved": None, "scenes": {}, "removed": [],
                "audio_changed": False, "history": []}
    last = allr[0]
    base = next((r for r in allr if r["decision"] == "approved"), None) or last
    images = _images_by_id(pid)
    before = {r["scene_id"]: r for r in (base["snapshot"] or [])}
    sig_then = (base.get("summary") or {}).get("audio")
    sig_now = audio_sig(p)
    audio_changed = bool(sig_then and sig_now and (sig_then.get("path") != sig_now.get("path")
                                                   or abs((sig_then.get("duration") or 0) - (sig_now.get("duration") or 0)) > 0.01))
    out: dict[str, list[dict]] = {}
    for s in scenes:
        reasons = []
        b = before.get(s["id"])
        im = current_image(s, images)
        if b is None:
            reasons.append({"code": "moi", "text": REASON_TEXT["moi"]})
        else:
            if (im["id"] if im else None) != b.get("image_id"):
                reasons.append({"code": "anh", "text": f"Ảnh đổi v{b.get('image_version') or '–'} → v{im['version'] if im else '–'}"})
            if abs(s["start"] - b["start"]) > CUT_TOL or abs(s["end"] - b["end"]) > CUT_TOL:
                reasons.append({"code": "diem_cat", "text": f"Điểm cắt đổi {b['start']:.2f}–{b['end']:.2f}s → {s['start']:.2f}–{s['end']:.2f}s"})
        if audio_changed:
            reasons.append({"code": "nhac", "text": REASON_TEXT["nhac"]})
        if reasons:
            out[s["id"]] = reasons
    alive = {s["id"] for s in scenes}
    removed = [{"scene_id": r["scene_id"], "number": r["number"], "label": r["label"]}
               for r in (base["snapshot"] or []) if r["scene_id"] not in alive]
    changed = bool(out or removed)
    if last["decision"] == "needs_fix":
        state = "can_sua"
    elif base["decision"] == "approved":
        state = "da_duyet_co_thay_doi" if changed else "da_duyet"
    else:
        state = "chua_duyet"
    pub = lambda r: {"id": r["id"], "decision": r["decision"], "at": r["created_at"], "by": r.get("username"),  # noqa: E731
                     "note": r.get("note") or "", "scenes": len(r["snapshot"] or []),
                     "open_fixes": (r.get("summary") or {}).get("open_fixes", 0)}
    return {"state": state, "last": pub(last), "approved": pub(base) if base["decision"] == "approved" else None,
            "scenes": out, "removed": removed, "audio_changed": audio_changed,
            "history": [pub(r) for r in allr[:10]]}


# ------------------------------------------------------------------ phân loại cảnh trước khi xuất

def export_check(pid: str) -> dict:
    """Bốn nhóm cho khu vực Kiểm tra & xuất: dùng clip / ảnh tĩnh chủ đích / ảnh tạm do thiếu clip / cần duyệt lại."""
    svc = _svc()
    p = svc.get_project(pid)
    scenes = svc.alive_scenes(pid)
    groups: dict[str, list[dict]] = {"clip": [], "still_intent": [], "still_temp": [], "black": [], "recheck": []}
    if not scenes:
        return {"groups": groups, "counts": {k: 0 for k in groups}, "review": review_status(pid, p, scenes)}
    _, snap, _, _ = svc.build_export_plan(pid, "final")
    by_scene = {r["scene_id"]: r for r in snap}
    rv = review_status(pid, p, scenes)
    fixes: dict[str, int] = {}
    for c in open_fixes(pid):
        if c.get("scene_id"):
            fixes[c["scene_id"]] = fixes.get(c["scene_id"], 0) + 1
    for i, s in enumerate(scenes, 1):
        d = s["data"] or {}
        e = by_scene.get(s["id"], {})
        item = {"scene_id": s["id"], "number": f"{i:02d}", "label": s["label"], "start": s["start"], "end": s["end"],
                "image_version": e.get("image_version"), "clip_version": e.get("clip_version"), "reasons": []}
        kind = e.get("kind")
        if kind == "clip":
            groups["clip"].append(item)
        elif kind == "image" and d.get("hold_still"):
            groups["still_intent"].append(item)
        elif kind == "image":
            groups["still_temp"].append(item)
        else:
            groups["black"].append(item)
        reasons = list(rv["scenes"].get(s["id"], []))
        if s.get("approved_image_id") is None and kind != "black":
            reasons.append({"code": "chua_duyet_anh", "text": REASON_TEXT["chua_duyet_anh"]})
        if fixes.get(s["id"]):
            reasons.append({"code": "can_sua", "text": f"{fixes[s['id']]} ghi chú cần sửa"})
        if d.get("needs_update") and kind == "clip":
            reasons.append({"code": "clip_cu", "text": REASON_TEXT["clip_cu"]})
        if kind == "clip" and e.get("lipsync") and e.get("fit_note"):
            reasons.append({"code": "clip_ngan", "text": f"Clip hát thiếu ({e['fit_note']})"})
        if kind == "clip" and d.get("section") == "hat" and d.get("lipsync") and not (d.get("lipsync_review") or {}).get("approved"):
            reasons.append({"code": "khau_hinh", "text": REASON_TEXT["khau_hinh"]})
        if reasons:
            groups["recheck"].append({**item, "reasons": reasons})
    return {"groups": groups, "counts": {k: len(v) for k, v in groups.items()}, "review": rv}

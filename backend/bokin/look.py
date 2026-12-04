"""Kịch bản & tạo ảnh (1.4): bộ ảnh chuẩn của ca sĩ, trang phục theo đoạn, bối cảnh nền, ca sĩ chỉ gắn vào cảnh
có ca sĩ, thử 3 cảnh đại diện trước khi chạy cả loạt, diễn biến cảm xúc trước các phương án cảnh.

Lưu trong project.settings.singer (front_ref_id, side_ref_id, costumes, base_location), project.settings.image_trial,
project.story.arc — chỉ là khóa JSON mới, dự án 1.3 không có thì coi như chưa đặt.
"""
from __future__ import annotations

import re

from .db import get_db, now


def _S():
    from . import service
    return service


# ------------------------------------------------------------------ đoạn nhạc (theo nhãn cảnh liền nhau)

def sections(pid: str) -> list[dict]:
    S = _S()
    out: list[dict] = []
    for s in S.alive_scenes(pid):
        label = (s.get("label") or "").strip() or "Đoạn"
        sung = (s.get("data") or {}).get("section", "hat") != "dao" and bool(_lyrics_text(pid, s))
        if out and out[-1]["label"] == label:
            out[-1]["end"] = s["end"]
            out[-1]["scene_ids"].append(s["id"])
            out[-1]["sung"] = out[-1]["sung"] or sung
        else:
            out.append({"label": label, "start": s["start"], "end": s["end"], "scene_ids": [s["id"]], "sung": sung})
    return out


def _lyrics_text(pid: str, s: dict) -> str:
    p = _S().get_project(pid)
    lines = p["lyrics"].get("lines") or []
    return " / ".join(l["text"] for l in lines if l.get("start") is not None and s["start"] - 0.05 <= l["start"] < s["end"])


def section_of(p: dict, s: dict) -> str:
    return (s.get("label") or "").strip() or "Đoạn"


# ------------------------------------------------------------------ bộ ảnh chuẩn ca sĩ

def look(p: dict) -> dict:
    sg = (p.get("settings") or {}).get("singer") or {}
    return {"front_ref_id": sg.get("front_ref_id"), "side_ref_id": sg.get("side_ref_id"),
            "costumes": sg.get("costumes") or {}, "base_location": sg.get("base_location") or {}}


def set_look(pid: str, patch: dict) -> dict:
    """front_ref_id / side_ref_id: ảnh ca sĩ chính diện / góc 3/4 (phải là ảnh ca sĩ của dự án). costumes: {nhãn đoạn:
    {text, en, ref_id}}. base_location: {text, en, ref_id}."""
    S = _S()
    p = S.get_project(pid)
    sg = dict((p.get("settings") or {}).get("singer") or {})
    refs = {r["id"]: r for r in get_db().all("refs", "project_id=?", (pid,))}
    for k in ("front_ref_id", "side_ref_id"):
        if k in patch:
            v = patch[k] or None
            if v and (v not in refs or refs[v]["entity_key"] != S.SINGER_KEY):
                raise S.BadRequest("Ảnh chuẩn phải là ảnh ca sĩ của dự án")
            if sg.get("locked") and v != sg.get(k):
                raise S.BadRequest("Ca sĩ đã khóa — mở khóa trước khi đổi bộ ảnh chuẩn")
            sg[k] = v
    if "costumes" in patch:
        cos = {}
        for label, c in (patch["costumes"] or {}).items():
            c = c or {}
            if c.get("ref_id") and c["ref_id"] not in refs:
                raise S.BadRequest("Ảnh trang phục không thuộc dự án")
            if (c.get("text") or "").strip() or c.get("ref_id"):
                cos[label] = {"text": (c.get("text") or "").strip()[:300], "en": (c.get("en") or "").strip()[:300],
                              "ref_id": c.get("ref_id") or None}
        sg["costumes"] = cos
    if "base_location" in patch:
        b = patch["base_location"] or {}
        if b.get("ref_id") and b["ref_id"] not in refs:
            raise S.BadRequest("Ảnh bối cảnh không thuộc dự án")
        sg["base_location"] = {"text": (b.get("text") or "").strip()[:300], "en": (b.get("en") or "").strip()[:300],
                               "ref_id": b.get("ref_id") or None}
    S.update_project(pid, {"settings": {"singer": sg}})
    return S.project_state(pid)


_SINGER_WORDS = ("ca sĩ", "ca si", "ca_si", "singer")


def has_singer(p: dict, s: dict) -> bool:
    """Cảnh có ca sĩ không: người dựng đặt tay (no_singer) thì theo đó; cảnh hát -> có; cảnh dạo -> chỉ khi mô tả nhắc
    tới ca sĩ (phương án 'cảnh minh họa không người' không bị gắn mặt ca sĩ)."""
    S = _S()
    if S.project_mode(p) != "singer":
        return False
    d = s.get("data") or {}
    if "no_singer" in d and d["no_singer"] is not None:
        return not d["no_singer"]
    desc = d.get("desc") or {}
    text = " ".join(str(desc.get(k) or "") for k in ("characters", "title", "action")).lower()
    name = (S.singer_info(p).get("name") or "").strip().lower()
    mentioned = any(w in text for w in _SINGER_WORDS) or (name and name in text) or \
        "singer" in (d.get("image_prompt") or "").lower()
    if d.get("section", "hat") == "dao":
        return mentioned
    if desc and not mentioned and not (desc.get("characters") or "").strip() and "no people" in (d.get("image_prompt") or "").lower():
        return False
    return True


def order_singer_refs(p: dict, singer_refs: list[dict]) -> list[dict]:
    lk = look(p)
    master = _S().singer_info(p).get("master_ref_id")
    rank = {lk["front_ref_id"]: 0, lk["side_ref_id"]: 1, master: 2}
    return sorted(singer_refs, key=lambda r: rank.get(r["id"], 3))


def extra_refs(p: dict, s: dict, refs: list[dict]) -> list[dict]:
    """Ảnh trang phục của đoạn + ảnh bối cảnh nền (khi cảnh không chọn địa điểm riêng)."""
    lk = look(p)
    by_id = {r["id"]: r for r in refs}
    out = []
    c = lk["costumes"].get(section_of(p, s)) or {}
    if c.get("ref_id") in by_id:
        out.append(by_id[c["ref_id"]])
    cast = (s.get("data") or {}).get("cast") or {}
    b = lk["base_location"]
    if b.get("ref_id") in by_id and not cast.get("location_ref_id"):
        out.append(by_id[b["ref_id"]])
    return out


def prompt_suffix(p: dict, s: dict, text: str) -> str:
    """Nối trang phục của đoạn + bối cảnh nền vào prompt ảnh (chỉ cảnh có ca sĩ; không lặp nếu prompt đã có)."""
    if not has_singer(p, s):
        return text
    lk = look(p)
    add = []
    c = lk["costumes"].get(section_of(p, s)) or {}
    wear = c.get("en") or c.get("text")
    if wear and wear.lower()[:30] not in text.lower():
        add.append(f"The lead singer wears {wear.rstrip('.')}")
    b = lk["base_location"]
    loc = b.get("en") or b.get("text")
    desc_loc = (((s.get("data") or {}).get("desc") or {}).get("location") or "").strip()
    if loc and not desc_loc and loc.lower()[:30] not in text.lower():
        add.append(f"Setting: {loc.rstrip('.')}")
    return (text.rstrip(". ") + ". " + ". ".join(add) + ".") if add else text


# ------------------------------------------------------------------ thử 3 cảnh đại diện trước cả loạt

def pick_trial(pid: str) -> list[str]:
    """Cảnh đại diện: một câu hát ở phiên khúc, một câu ở điệp khúc, một cảnh nhạc dạo / không hát.
    Thiếu loại nào thì lấy cảnh đầu / giữa / cuối còn lại."""
    S = _S()
    p = S.get_project(pid)
    scenes = [s for s in S.alive_scenes(pid) if not (s.get("data") or {}).get("hold_still")]
    if not scenes:
        raise S.BadRequest("Chưa có cảnh")
    def lab(s):
        return (s.get("label") or "").lower()
    def sung(s):
        return (s.get("data") or {}).get("section", "hat") != "dao" and bool(_lyrics_text(pid, s))
    verse = next((s for s in scenes if sung(s) and "điệp" not in lab(s) and "chorus" not in lab(s)), None)
    chorus = next((s for s in scenes if sung(s) and ("điệp" in lab(s) or "chorus" in lab(s))), None)
    if chorus is None:
        rest = [s for s in scenes if sung(s) and s is not verse]
        chorus = rest[len(rest) // 2] if rest else None
    dao = next((s for s in scenes if not sung(s) and ((s.get("data") or {}).get("section") == "dao" or not has_singer(p, s))), None) \
        or next((s for s in scenes if not sung(s)), None)
    out = [s["id"] for s in (verse, chorus, dao) if s]
    for s in (scenes[0], scenes[len(scenes) // 2], scenes[-1], *scenes):
        if len(set(out)) >= min(3, len(scenes)):
            break
        if s["id"] not in out:
            out.append(s["id"])
    return list(dict.fromkeys(out))[:3]


def trial(p: dict) -> dict:
    t = (p.get("settings") or {}).get("image_trial") or {}
    return {"status": t.get("status") or "chua_thu", "scene_ids": t.get("scene_ids") or [], "by": t.get("by"),
            "at": t.get("at"), "note": t.get("note") or ""}


TRIAL_TEXT = {"chua_thu": "Chưa thử", "dang_thu": "Đang thử 3 cảnh", "dat": "Đã đạt — chạy cả loạt",
              "chua_dat": "Chưa đạt — sửa hồ sơ / bộ ảnh chuẩn rồi thử lại", "bo_qua": "Bỏ qua bước thử"}


def set_trial(pid: str, action: str, user: dict | None, scene_ids: list[str] | None = None, note: str = "") -> dict:
    S = _S()
    p = S.get_project(pid)
    who = (user or {}).get("display_name") or "khách"
    cur = trial(p)
    if action == "pick":
        ids = scene_ids or pick_trial(pid)
        alive = {s["id"] for s in S.alive_scenes(pid)}
        ids = [i for i in ids if i in alive][:3]
        t = {"status": "dang_thu", "scene_ids": ids, "by": who, "at": now(), "note": ""}
    elif action in ("dat", "chua_dat", "bo_qua"):
        if action == "dat":
            sc = {s["id"]: s for s in S.alive_scenes(pid)}
            not_ok = [i for i in cur["scene_ids"] if i in sc and not sc[i].get("approved_image_id")]
            if not_ok:
                raise S.BadRequest(f"Còn {len(not_ok)} cảnh thử chưa duyệt ảnh — duyệt (hoặc sửa) cả 3 cảnh rồi mới chốt đạt")
        t = {**cur, "status": action, "by": who, "at": now(), "note": (note or "").strip()[:500]}
    elif action == "reset":
        t = {"status": "chua_thu", "scene_ids": [], "by": who, "at": now(), "note": ""}
    else:
        raise S.BadRequest("Thao tác thử không hợp lệ")
    S.update_project(pid, {"settings": {"image_trial": t}})
    return S.project_state(pid)


# ------------------------------------------------------------------ diễn biến cảm xúc + phương án cảnh

ARC_DEFAULT = [  # (từ khóa nhãn, cảm xúc, cường độ 1-5, hình ảnh chủ đạo)
    (("intro", "dạo đầu", "mở đầu"), "Gợi nhớ, tĩnh lặng — đặt không gian", 2, "Không gian quê / ánh sáng sớm, nhịp chậm"),
    (("phiên khúc 1", "verse 1"), "Kể chuyện, bâng khuâng", 2, "Ca sĩ hát gần máy, chi tiết đời thường"),
    (("phiên khúc 2", "verse 2"), "Day dứt, nhớ thương tăng dần", 3, "Góc máy gần hơn, ánh sáng chiều"),
    (("điệp khúc", "chorus"), "Dâng trào, nỗi nhớ bật thành lời", 4, "Cận mặt ca sĩ, ánh sáng ấm, chuyển động máy rõ"),
    (("nhạc dạo", "gian tấu", "interlude"), "Lắng xuống, hồi tưởng", 2, "Cảnh minh họa không hát, chi tiết vật kỷ niệm"),
    (("bridge", "chuyển"), "Cao trào nội tâm", 5, "Ánh sáng tương phản, khoảnh khắc quyết định"),
    (("outro", "kết", "vĩ thanh"), "Khép lại, bình yên / tiếc nuối", 2, "Kéo máy ra xa, ánh đèn tắt dần"),
]


def arc_template(pid: str) -> list[dict]:
    out = []
    seen_chorus = 0
    for sec in sections(pid):
        lab = sec["label"].lower()
        hit = next((a for a in ARC_DEFAULT if any(k in lab for k in a[0])), None)
        if hit is None:
            hit = ARC_DEFAULT[1] if sec["sung"] else ARC_DEFAULT[4]
        feel, level, img = hit[1], hit[2], hit[3]
        if "điệp" in lab or "chorus" in lab:
            seen_chorus += 1
            level = min(5, 3 + seen_chorus)
        out.append({"section": sec["label"], "start": round(sec["start"], 2), "end": round(sec["end"], 2),
                    "cam_xuc": feel, "cuong_do": level, "hinh_anh": img})
    return out


def get_arc(p: dict) -> dict:
    a = (p.get("story") or {}).get("arc") or {}
    return {"items": a.get("items") or [], "source": a.get("source"), "at": a.get("at"), "by": a.get("by")}


def save_arc(pid: str, items: list[dict], source: str, by: str | None = None) -> dict:
    S = _S()
    p = S.get_project(pid)
    clean = []

    def lvl(v) -> int:
        try:
            return max(1, min(5, int(v)))
        except (TypeError, ValueError):
            return 3
    for it in items:
        clean.append({"section": str(it.get("section") or "")[:60], "start": float(it.get("start") or 0),
                      "end": float(it.get("end") or 0), "cam_xuc": str(it.get("cam_xuc") or "")[:200],
                      "cuong_do": lvl(it.get("cuong_do")), "hinh_anh": str(it.get("hinh_anh") or "")[:200]})
    story = dict(p.get("story") or {})
    story["arc"] = {"items": clean, "source": source, "at": now(), "by": by}
    get_db().update("projects", pid, {"story": story, "updated_at": now()})
    S.touch(pid)
    return S.project_state(pid)


def arc_for(p: dict, t: float) -> dict | None:
    for a in get_arc(p)["items"]:
        if a["start"] - 0.05 <= t < a["end"] + 0.05:
            return a
    return None


def _tokens(o: dict) -> set[str]:
    text = f"{o.get('location', '')} {o.get('shot_size', '')} {o.get('action', '')}".lower()
    return {w for w in re.split(r"[\s,.;:()/\-—]+", text) if len(w) > 1}


def _jacc(a: set, b: set) -> float:
    return len(a & b) / max(1, len(a | b))


def enrich_options(p: dict, seg: dict, opts: list[dict], prev_desc: dict | None) -> list[dict]:
    """Bổ sung mục đích / quan hệ với lời khi dịch vụ không trả (mẫu offline), đánh dấu phương án gần giống nhau
    hoặc lặp cảnh liền trước — để người dựng thấy trước khi chọn."""
    arc = arc_for(p, seg.get("start", 0)) if seg else None
    lyr = (seg or {}).get("lyrics") or ""
    toks = [_tokens(o) for o in opts]
    prev = _tokens(prev_desc) if prev_desc else set()
    for i, o in enumerate(opts):
        if not (o.get("purpose") or "").strip():
            o["purpose"] = (f"{arc['cam_xuc']} (cường độ {arc['cuong_do']}/5)" if arc else
                            ("Đưa câu hát tới gần người xem" if lyr else "Chuyển nhịp, giữ không khí bài"))
        if not (o.get("lyric_link") or "").strip():
            o["lyric_link"] = ("Minh họa trực tiếp câu hát: " + lyr[:60]) if lyr else "Đoạn không lời — tạo không khí"
        warn = []
        for j in range(i):
            if _jacc(toks[i], toks[j]) >= 0.6:
                warn.append(f"Gần giống phương án {j + 1}")
        if prev and _jacc(toks[i], prev) >= 0.6:
            warn.append("Lặp góc / bối cảnh của cảnh liền trước")
        o["warnings"] = warn
    return opts

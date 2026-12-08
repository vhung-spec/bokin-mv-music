"""Nghiệp vụ chính của BOKIN MV Studio: dự án, nhạc, lời, cảnh, ảnh, clip, xuất MV.

Quy tắc quan trọng:
- Cảnh có ID ổn định (sc_xxxx). Số thứ tự "Cảnh 05" là vị trí hiện tại.
- Khi đã có nhạc, các cảnh nối liền nhau phủ kín bài từ 0 đến hết.
- Ảnh và clip có phiên bản; không bao giờ xóa phiên bản cũ.
- Clip luôn gắn với ẢNH ĐẦU VÀO lúc gửi yêu cầu (không phải ảnh hiện tại của cảnh).
- Sửa hướng chuyển động không đụng tới ảnh. Đổi ảnh duyệt thì clip cũ vẫn giữ để
  so sánh nhưng được đánh dấu "thuộc ảnh trước".
"""
from __future__ import annotations

import hashlib
import json
import random
import re
import sqlite3
import shutil
import time
import uuid
from datetime import datetime
from pathlib import Path

from PIL import Image

from . import audio as audio_mod
from . import lyrics as lyr
from . import prompts, render, segmentation, storage
from .config import get_settings
from .db import get_db, new_id, now
from .jobs import JobContext, get_manager
from .providers import ProviderError, get_provider, price
from .providers.base import ImageRequest, VideoRequest

MIN_SCENE = 0.5
DEFAULT_PLANNED = 5.0


class NotFound(Exception):
    pass


class BadRequest(Exception):
    pass


class Conflict(Exception):
    """Dữ liệu đã bị người khác đổi sau khi người dùng xem (kiểm tra phiên bản khi ghi)."""


# =================================================================== chế độ dựng

SINGER_TYPE = "Một ca sĩ hát nhép"
SINGER_TYPES = (SINGER_TYPE, "Một ca sĩ")  # 1.5: app không hát nhép -> loại MV mới tên "Một ca sĩ"; tên cũ vẫn nhận


def singer_type() -> str:
    """Tên loại MV một ca sĩ mặc định cho dự án mới (theo cấu hình [app] clip_workflow)."""
    return SINGER_TYPE if clip_workflow() else SINGER_TYPES[1]
SINGER_KEY = "ca_si"
MODES = ("singer", "story")


def project_mode(p: dict) -> str:
    """Dự án cũ chưa có chế độ -> kể chuyện (giữ nguyên cách làm cũ)."""
    m = (p.get("settings") or {}).get("mode")
    if m in MODES:
        return m
    return "singer" if (p.get("brief") or {}).get("mv_type") in SINGER_TYPES else "story"


def singer_info(p: dict) -> dict:
    return {"name": "", "locked": False, "master_ref_id": None, **((p.get("settings") or {}).get("singer") or {})}


def D():
    return get_db()


# =================================================================== dự án

def create_project(name: str, brief: dict | None = None) -> dict:
    pid = new_id("pj")
    storage.project_dir(pid)
    b = {"title": name, "idea": "", "genre": "Bolero", "mv_type": singer_type(), "setting": "", "region": "",
         "era": "", "visual_style": "Điện ảnh chân thực, màu phim ấm", "notes": ""}
    b.update({k: v for k, v in (brief or {}).items() if v is not None})
    mode = "singer" if b.get("mv_type") in SINGER_TYPES else "story"
    D().insert("projects", {"id": pid, "name": name or b.get("title") or "MV mới", "brief": b, "audio": None,
                            "lyrics": {"lines": [], "format": None, "raw": ""}, "story": {"options": [], "chosen": None},
                            "bible": {}, "settings": {"fps": 24, "mode": mode}, "created_at": now(), "updated_at": now()})
    return get_project(pid)


def get_project(pid: str) -> dict:
    p = D().get("projects", pid)
    if not p or p.get("archived"):
        raise NotFound("Không tìm thấy dự án")
    return p


def touch(pid: str) -> None:
    D().execute("UPDATE projects SET updated_at=?, rev=rev+1 WHERE id=?", (now(), pid))


def list_projects() -> list[dict]:
    out = []
    for p in D().all("projects", "archived=0", order="updated_at DESC"):
        scenes = alive_scenes(p["id"])
        thumb = None
        for s in scenes:
            if s.get("approved_image_id"):
                im = D().get("images", s["approved_image_id"])
                if im:
                    thumb = storage.media_url(_thumb_rel(im))
                    break
        out.append({"id": p["id"], "name": p["name"], "brief": p["brief"], "updated_at": p["updated_at"],
                    "created_at": p["created_at"], "duration": (p.get("audio") or {}).get("duration"),
                    "scene_count": len(scenes), "approved_images": sum(1 for s in scenes if s.get("approved_image_id")),
                    "approved_clips": sum(1 for s in scenes if s.get("approved_clip_id")), "thumb": thumb})
    return out


def update_project(pid: str, patch: dict) -> dict:
    p = get_project(pid)
    vals: dict = {}
    if "name" in patch and patch["name"]:
        vals["name"] = patch["name"]
    if "brief" in patch:
        vals["brief"] = {**p["brief"], **(patch["brief"] or {})}
        if patch["brief"].get("title") and "name" not in patch:
            vals["name"] = patch["brief"]["title"]
    if "story" in patch:
        vals["story"] = {**p["story"], **(patch["story"] or {})}
    if "bible" in patch:
        vals["bible"] = patch["bible"] or {}
    if "settings" in patch:
        vals["settings"] = {**p["settings"], **(patch["settings"] or {})}
    if (patch.get("brief") or {}).get("mv_type") and not (patch.get("settings") or {}).get("mode"):
        vals["settings"] = {**vals.get("settings", p["settings"]),
                            "mode": "singer" if patch["brief"]["mv_type"] in SINGER_TYPES else "story"}
    if vals:
        vals["updated_at"] = now()
        D().update("projects", pid, vals)
        touch(pid)
    return get_project(pid)


def set_singer(pid: str, patch: dict) -> dict:
    """Danh tính ca sĩ chính (ảnh tham chiếu mã 'ca_si'). Khóa: mọi cảnh dùng đúng các ảnh này, không thêm/xóa."""
    p = get_project(pid)
    cur = singer_info(p)
    refs = [r for r in D().all("refs", "project_id=?", (pid,), order="created_at") if r["entity_key"] == SINGER_KEY]
    if "name" in patch:
        cur["name"] = (patch.get("name") or "").strip()[:80]
    if "master_ref_id" in patch:
        if patch["master_ref_id"] and patch["master_ref_id"] not in [r["id"] for r in refs]:
            raise BadRequest("Ảnh chủ phải là một ảnh tham chiếu của ca sĩ")
        cur["master_ref_id"] = patch["master_ref_id"]
    if "locked" in patch:
        if patch["locked"] and not refs:
            raise BadRequest("Cần ít nhất một ảnh ca sĩ trước khi khóa")
        cur["locked"] = bool(patch["locked"])
        if cur["locked"] and not cur.get("master_ref_id"):
            cur["master_ref_id"] = refs[0]["id"]
    bible = dict(p.get("bible") or {})
    chars = [c for c in bible.get("characters", []) if c.get("key") != SINGER_KEY]
    bible["characters"] = [{"key": SINGER_KEY, "name": cur["name"] or "Ca sĩ", "role": "ca sĩ chính",
                            "notes": "Cùng một người ở mọi cảnh (theo ảnh tham chiếu đã khóa)"}] + chars
    update_project(pid, {"settings": {"singer": cur}, "bible": bible})
    return get_project(pid)


def _singer_guard(pid: str, entity_key: str) -> None:
    if entity_key == SINGER_KEY and singer_info(get_project(pid)).get("locked"):
        raise BadRequest("Ảnh ca sĩ đang khóa ở cấp dự án. Mở khóa ca sĩ trước khi thêm/xóa ảnh.")


def delete_project(pid: str) -> None:
    get_project(pid)
    D().update("projects", pid, {"archived": 1, "updated_at": now()})


# =================================================================== nhạc

def set_audio(pid: str, src: Path, filename: str) -> dict:
    p = get_project(pid)
    pdir = storage.project_dir(pid)
    ext = storage.safe_ext(filename, {".mp3", ".wav", ".m4a", ".flac", ".aac", ".ogg"}, ".mp3")
    info = audio_mod.probe(src)
    dest = pdir / "audio" / f"{storage.slugify(Path(filename).stem)}_{int(time.time())}{ext}"
    shutil.move(str(src), dest)
    peaks, analysis = audio_mod.analyze_file(dest)
    # Thời lượng chuẩn = số mẫu thực sự giải mã được (MP3 có độ trễ/đệm của bộ mã hóa,
    # thời lượng ghi trong container có thể dài hơn vài chục ms).
    if analysis.get("duration"):
        info["container_duration"] = info["duration"]
        info["duration"] = round(float(analysis["duration"]), 3)
    (pdir / "audio" / "peaks.json").write_text(json.dumps(peaks), encoding="utf-8")
    (pdir / "audio" / "analysis.json").write_text(json.dumps(analysis), encoding="utf-8")
    had_audio = bool(p.get("audio"))
    a = {"path": storage.rel(dest), "filename": filename, **info, "tempo": analysis.get("tempo"),
         "beats_count": len(analysis.get("beats") or []), "uploaded_at": now()}
    D().update("projects", pid, {"audio": a, "updated_at": now()})
    # lời chưa có mốc -> gợi ý mốc nháp
    lines = p["lyrics"].get("lines") or []
    if lines and all(l.get("draft") for l in lines):
        lyr.draft_timing(lines, info["duration"], analysis)
        D().update("projects", pid, {"lyrics": {**p["lyrics"], "lines": lines}})
    scenes = alive_scenes(pid)
    if scenes and not had_audio:
        fit_scenes_to_audio(pid)  # cảnh phác thảo trước khi có nhạc -> gắn thời gian
    elif scenes:
        _clamp_last(pid, info["duration"])
    touch(pid)
    return get_project(pid)


def audio_peaks(pid: str) -> dict:
    f = storage.project_dir(pid) / "audio" / "peaks.json"
    return json.loads(f.read_text()) if f.exists() else {"per_sec": 50, "data": []}


def audio_analysis(pid: str) -> dict:
    """Phân tích nhịp đã lưu + chỉnh tay của người dựng (nhịp ×2/÷2, đặt phách mạnh)."""
    f = storage.project_dir(pid) / "audio" / "analysis.json"
    a = json.loads(f.read_text()) if f.exists() else {}
    if not a.get("beats"):
        return a
    st = (D().get("projects", pid) or {}).get("settings") or {}
    factor = float(st.get("tempo_factor") or 1)
    beats = list(a["beats"])
    if factor == 2:
        beats = sorted(beats + [round((x + y) / 2, 3) for x, y in zip(beats, beats[1:])])
    elif factor == 0.5:
        beats = beats[::2]
    a["beats"] = beats
    if a.get("tempo"):
        a["tempo"] = round(a["tempo"] * factor, 2)
    anchor = st.get("downbeat_anchor")
    if anchor is not None:
        k = min(range(len(beats)), key=lambda i: abs(beats[i] - float(anchor)))
        a["downbeats"] = [beats[i] for i in range(k % 4, len(beats), 4)]
    elif factor != 1 and a.get("downbeats"):
        d0 = a["downbeats"][0]
        k = min(range(len(beats)), key=lambda i: abs(beats[i] - d0))
        a["downbeats"] = [beats[i] for i in range(k % 4, len(beats), 4)]
    return a


def _duration(p: dict) -> float | None:
    return (p.get("audio") or {}).get("duration")


# =================================================================== lời

def set_lyrics(pid: str, raw: str) -> dict:
    p = get_project(pid)
    parsed = lyr.parse(raw)
    lines = parsed["lines"]
    dur = _duration(p)
    if parsed["format"] == "txt" and dur:
        lyr.draft_timing(lines, dur, audio_analysis(pid))
    elif dur:
        lyr.fill_ends(lines, dur)
    D().update("projects", pid, {"lyrics": {"raw": raw, "format": parsed["format"], "lines": lines}, "updated_at": now()})
    touch(pid)
    return get_project(pid)["lyrics"]


def update_lyric_lines(pid: str, lines: list[dict]) -> dict:
    p = get_project(pid)
    old = {l["id"]: l for l in p["lyrics"].get("lines") or []}
    out = []
    for l in lines:
        base = old.get(l.get("id")) or {"id": "ly_" + uuid.uuid4().hex[:8], "draft": False, "section": None}
        merged = {**base, **{k: l[k] for k in ("text", "start", "end", "draft", "section", "words", "words_manual") if k in l}}
        if merged.get("start") is not None:
            merged["start"] = round(max(0.0, float(merged["start"])), 3)
        out.append(merged)
    out.sort(key=lambda x: (x.get("start") is None, x.get("start") or 0))
    D().update("projects", pid, {"lyrics": {**p["lyrics"], "lines": out}, "updated_at": now()})
    touch(pid)
    return get_project(pid)["lyrics"]


def redraft_lyrics(pid: str, vocal_start: float | None, vocal_end: float | None) -> dict:
    p = get_project(pid)
    dur = _duration(p)
    if not dur:
        raise BadRequest("Cần nhạc để gợi ý mốc lời.")
    lines = p["lyrics"].get("lines") or []
    keep = [l for l in lines if not l.get("draft")]
    drafts = [l for l in lines if l.get("draft")]
    lyr.draft_timing(drafts, dur, audio_analysis(pid), vocal_start, vocal_end)
    allx = sorted(keep + drafts, key=lambda x: x.get("start") or 0)
    D().update("projects", pid, {"lyrics": {**p["lyrics"], "lines": allx}})
    touch(pid)
    return get_project(pid)["lyrics"]


# =================================================================== cảnh

def alive_scenes(pid: str) -> list[dict]:
    return D().all("scenes", "project_id=? AND deleted=0", (pid,), order="position")


def get_scene(pid: str, sid: str) -> dict:
    s = D().get("scenes", sid)
    if not s or s["project_id"] != pid:
        raise NotFound("Không tìm thấy cảnh")
    return s


def _new_scene(pid: str, pos: int, start: float, end: float, label: str = "", data: dict | None = None) -> dict:
    d = {"options": [], "chosen_option_id": None, "desc": {}, "image_prompt": "", "image_prompt_auto": True,
         "negative_prompt": prompts.NEGATIVE_DEFAULT, "ref_ids": None,
         "motion": {"subject": "", "environment": "", "camera": ""}, "motion_auto": True,
         "hold_still": False, "still_motion": "none", "fit": {"mode": "freeze", "source_in": 0.0}, "crop": None,
         "notes": ""}
    d.update(data or {})
    return D().insert("scenes", {"id": new_id("sc"), "project_id": pid, "position": pos, "start": round(start, 3),
                                 "end": round(end, 3), "label": label, "data": d, "created_at": now(),
                                 "updated_at": now()})


def _save_times(scenes: list[dict]) -> None:
    for i, s in enumerate(scenes):
        D().update("scenes", s["id"], {"position": i, "start": round(s["start"], 3), "end": round(s["end"], 3),
                                       "updated_at": now()})


def _relayout_no_audio(scenes: list[dict]) -> None:
    t = 0.0
    for s in scenes:
        dur = max(MIN_SCENE, (s["data"] or {}).get("planned_duration") or (s["end"] - s["start"]) or DEFAULT_PLANNED)
        s["start"], s["end"] = t, t + dur
        t += dur


def sung_seconds(p: dict, start: float, end: float) -> float:
    """Số giây có giọng hát trong [start, end]: theo phân tích giọng thật nếu có, nếu không theo mốc câu hát."""
    voice = ((p.get("audio") or {}).get("voice") or {}).get("regions")
    if voice:
        spans = [(r["start"], r["end"]) for r in voice]
    else:
        spans = [(l["start"], l.get("end") or l["start"] + 2.0) for l in (p["lyrics"].get("lines") or [])
                 if l.get("start") is not None]
    return sum(max(0.0, min(end, b) - max(start, a)) for a, b in spans)


def classify_section(p: dict, start: float, end: float) -> str:
    """'hat' (có giọng hát — ưu tiên thấy rõ miệng ca sĩ) hoặc 'dao' (nhạc dạo / không lời)."""
    sec = sung_seconds(p, start, end)
    return "hat" if sec >= min(1.0, 0.3 * (end - start)) else "dao"


def apply_sections(pid: str) -> list[dict]:
    """Đánh dấu cảnh hát / nhạc dạo (giữ lựa chọn người dựng đã sửa tay)."""
    p = get_project(pid)
    singer = project_mode(p) == "singer" and clip_workflow()  # 1.5 mặc định: không đánh dấu hát nhép
    for s in alive_scenes(pid):
        d = dict(s["data"])
        if d.get("section_manual"):
            continue
        sec = classify_section(p, s["start"], s["end"])
        changed = d.get("section") != sec
        d["section"] = sec
        if singer and "lipsync_manual" not in d:
            d["lipsync"] = sec == "hat"
            changed = True
        if changed:
            D().update("scenes", s["id"], {"data": d, "updated_at": now()})
    return alive_scenes(pid)


def segment_song(pid: str, count: int | None = None, replace: bool = True) -> list[dict]:
    """Gợi ý chia bài thành cảnh theo lời + nhịp. replace=True thay toàn bộ cảnh hiện có.
    Điểm cắt người dựng đã KHÓA được giữ nguyên: chỉ gợi ý lại trong từng khoảng giữa các mốc khóa."""
    p = get_project(pid)
    dur = _duration(p)
    if not dur:
        raise BadRequest("Cần tải nhạc trước khi chia cảnh theo nhạc.")
    old_scenes = alive_scenes(pid)
    locked = sorted({round(s["end"], 3) for s in old_scenes[:-1] if s["data"].get("cut_locked")}) if replace else []
    lines = p["lyrics"].get("lines") or []
    analysis = audio_analysis(pid)
    total = count or segmentation.auto_scene_count(dur)
    bounds = [0.0] + [t for t in locked if 0 < t < dur] + [round(dur, 3)]
    segs: list[dict] = []
    for a, b in zip(bounds, bounds[1:]):
        k = max(1, round(total * (b - a) / dur))
        part = segmentation.suggest_boundaries(b - a, [{**l, "start": l["start"] - a, "end": (l.get("end") - a) if l.get("end") is not None else None}
                                                       for l in lines if l.get("start") is not None and a - 0.05 <= l["start"] < b],
                                               _shift_analysis(analysis, a, b), k)
        for sg in part:
            segs.append({**sg, "start": round(sg["start"] + a, 3), "end": round(sg["end"] + a, 3),
                         "locked_end": abs(sg["end"] + a - b) < 1e-3 and b in locked})
    regions = ((p.get("audio") or {}).get("voice") or {}).get("regions")
    if regions:  # không cắt giữa lúc đang hát: dời điểm cắt vào khoảng nghỉ của giọng thật
        beats = (analysis or {}).get("beats") or []
        for i in range(len(segs) - 1):
            if segs[i].get("locked_end"):
                continue
            lo = segs[i]["start"] + 0.5
            hi = segs[i + 1]["end"] - 0.5
            t = _voice_safe_cut(segs[i]["end"], regions, beats, lo, hi)
            segs[i]["end"] = segs[i + 1]["start"] = round(t, 3)
        segmentation.label_segments(segs, lines)  # nhãn đoạn theo câu thật sự nằm trong cảnh sau khi dời
    with D().transaction():
        if replace:
            D().conn.execute("UPDATE scenes SET deleted=1, updated_at=? WHERE project_id=? AND deleted=0", (now(), pid))
    for i, sg in enumerate(segs):
        sc = _new_scene(pid, i, sg["start"], sg["end"], sg["label"])
        if sg.get("locked_end"):
            update_scene(pid, sc["id"], {"data": {"cut_locked": True}})
    apply_sections(pid)
    touch(pid)
    return alive_scenes(pid)


def _voice_safe_cut(t: float, regions: list[dict], beats: list[float], lo: float, hi: float) -> float:
    """Điểm cắt rơi vào giữa vùng đang hát -> dời vào khoảng nghỉ gần nhất (trước hoặc sau vùng đó).
    Trong khoảng nghỉ: ưu tiên phách gần điểm cắt cũ nhất, không có phách thì ngay trước chữ đầu câu kế (−40 ms)."""
    idx = next((k for k, r in enumerate(regions) if r["start"] + 0.02 < t < r["end"] - 0.02), None)
    if idx is None:
        return t
    r = regions[idx]
    prev_end = regions[idx - 1]["end"] if idx > 0 else 0.0
    next_start = regions[idx + 1]["start"] if idx + 1 < len(regions) else float("inf")
    options = []
    for pa, pb in ((prev_end, r["start"]), (r["end"], next_start)):
        pa2, pb2 = max(pa, lo), min(pb, hi)
        if pb2 - pa2 < 0.02:
            continue
        bs = [x for x in beats if pa2 <= x <= pb2 - 0.02]
        if bs:
            options.append(min(bs, key=lambda x: abs(x - t)))
        else:
            options.append(max(pa2, pb2 - 0.04) if pb2 == pb else (pa2 + pb2) / 2)
    return min(options, key=lambda c: abs(c - t)) if options else t


def _shift_analysis(an: dict, a: float, b: float) -> dict:
    an = an or {}
    out = {}
    for k in ("beats", "downbeats"):
        out[k] = [t - a for t in an.get(k) or [] if a <= t < b]
    out["novelty"] = [{**n, "t": n["t"] - a} for n in an.get("novelty") or [] if a <= n["t"] < b]
    out["tempo"] = an.get("tempo")
    return out


def create_draft_scenes(pid: str, count: int, planned: float = DEFAULT_PLANNED) -> list[dict]:
    """Bắt đầu từ ý tưởng khi chưa có nhạc: tạo N cảnh có thời lượng dự kiến."""
    p = get_project(pid)
    existing = alive_scenes(pid)
    t = existing[-1]["end"] if existing else 0.0
    for i in range(count):
        _new_scene(pid, len(existing) + i, t, t + planned, "Cảnh phác thảo", {"planned_duration": planned})
        t += planned
    if _duration(p):
        fit_scenes_to_audio(pid)
    touch(pid)
    return alive_scenes(pid)


def fit_scenes_to_audio(pid: str) -> list[dict]:
    """Gắn thời gian theo nhạc cho các cảnh đã có (giữ thứ tự & nội dung)."""
    p = get_project(pid)
    dur = _duration(p)
    scenes = alive_scenes(pid)
    if not dur or not scenes:
        return scenes
    segs = segmentation.retime_existing(len(scenes), dur, p["lyrics"].get("lines") or [], audio_analysis(pid))
    while len(segs) < len(scenes):  # bài quá ngắn so với số cảnh: chia đều
        segs = [{"start": dur * i / len(scenes), "end": dur * (i + 1) / len(scenes), "label": ""} for i in range(len(scenes))]
    for s, sg in zip(scenes, segs):
        s["start"], s["end"] = sg["start"], sg["end"]
        if not s["label"] or s["label"] == "Cảnh phác thảo":
            D().update("scenes", s["id"], {"label": sg.get("label") or s["label"]})
    _save_times(scenes)
    touch(pid)
    return alive_scenes(pid)


def _clamp_last(pid: str, dur: float) -> None:
    scenes = alive_scenes(pid)
    if not scenes:
        return
    keep = [s for s in scenes if s["start"] < dur - MIN_SCENE]
    for s in scenes[len(keep):]:
        D().update("scenes", s["id"], {"deleted": 1})
    if keep:
        keep[0]["start"] = 0.0
        keep[-1]["end"] = dur
        _save_times(keep)


def add_scene(pid: str, after_id: str | None = None) -> dict:
    p = get_project(pid)
    scenes = alive_scenes(pid)
    if _duration(p) and scenes:
        target = next((s for s in scenes if s["id"] == after_id), scenes[-1])
        mid = (target["start"] + target["end"]) / 2
        return split_scene(pid, target["id"], mid, copy_content=False)
    idx = next((i for i, s in enumerate(scenes) if s["id"] == after_id), len(scenes) - 1) + 1
    new = _new_scene(pid, idx, 0, DEFAULT_PLANNED, "Cảnh mới", {"planned_duration": DEFAULT_PLANNED})
    scenes.insert(idx, new)
    _relayout_no_audio(scenes)
    _save_times(scenes)
    touch(pid)
    return get_scene(pid, new["id"])


def update_scene(pid: str, sid: str, patch: dict) -> dict:
    s = get_scene(pid, sid)
    data = dict(s["data"])
    vals: dict = {}
    if "label" in patch:
        vals["label"] = patch["label"] or ""
    dp = patch.get("data") or {}
    if "desc" in dp:
        data["desc"] = {**(data.get("desc") or {}), **(dp["desc"] or {})}
        data["desc_source"] = "user"
        if data.get("image_prompt_auto", True):
            data["prompt_stale"] = True
    if "image_prompt" in dp:
        data["image_prompt"] = dp["image_prompt"]
        data["image_prompt_auto"] = False
        data["prompt_stale"] = False
    if "motion" in dp:
        data["motion"] = {**(data.get("motion") or {}), **(dp["motion"] or {})}
        data["motion_auto"] = False
    for k in ("negative_prompt", "ref_ids", "hold_still", "still_motion", "crop", "notes", "planned_duration",
              "transition_in", "transition_out", "lipsync", "cut_locked", "no_singer", "needs_update"):
        if k in dp:
            data[k] = dp[k]
    if "lipsync" in dp:
        data["lipsync_manual"] = True
    if "section" in dp and dp["section"] in ("hat", "dao"):
        data["section"], data["section_manual"] = dp["section"], True
    if "lipsync_offset_frames" in dp:  # dịch riêng khẩu hình theo số khung (+ = hình chậm lại, - = hình sớm lên)
        data["lipsync_offset_frames"] = max(-48, min(48, int(dp["lipsync_offset_frames"] or 0)))
    if "cast" in dp:  # nhân vật, bộ trang phục theo phân đoạn, ảnh chủ bối cảnh
        data["cast"] = {**(data.get("cast") or {}), **(dp["cast"] or {})}
    if "lipsync_review" in dp:  # checklist nghiệm thu từng câu của người duyệt
        data["lipsync_review"] = {**(data.get("lipsync_review") or {}), **(dp["lipsync_review"] or {})}
    if "fit" in dp:
        data["fit"] = {**(data.get("fit") or {}), **(dp["fit"] or {})}
    if "crops" in dp:  # vùng cắt theo tỷ lệ khung: {"9:16": {...}, "1:1": {...}}
        crops = {**(data.get("crops") or {}), **(dp["crops"] or {})}
        data["crops"] = {k: v for k, v in crops.items() if v}
    vals["data"] = data
    vals["updated_at"] = now()
    D().update("scenes", sid, vals)
    if "planned_duration" in dp and not _duration(get_project(pid)):
        scenes = alive_scenes(pid)
        _relayout_no_audio(scenes)
        _save_times(scenes)
    touch(pid)
    return get_scene(pid, sid)


def choose_option(pid: str, sid: str, option_id: str | None, custom: dict | None = None) -> dict:
    s = get_scene(pid, sid)
    p = get_project(pid)
    data = dict(s["data"])
    if custom is not None:
        opt = {"id": "op_" + uuid.uuid4().hex[:6], "source": "user", **custom}
        data["options"] = (data.get("options") or []) + [opt]
    else:
        opt = next((o for o in data.get("options") or [] if o.get("id") == option_id), None)
        if not opt:
            raise NotFound("Không tìm thấy phương án")
    data["chosen_option_id"] = opt["id"]
    data["desc"] = {k: opt.get(k, "") for k in ("title", "characters", "location", "action", "shot_size",
                                                  "link_prev", "link_next", "mood", "purpose", "lyric_link")}
    data["desc_source"] = "option"
    if data.get("image_prompt_auto", True) or not data.get("image_prompt"):
        data["image_prompt"] = prompts.compose_image_prompt(opt, p["bible"] or {}, p["brief"])
        data["image_prompt_auto"] = True
        data["prompt_stale"] = False
    if data.get("motion_auto", True):
        data["motion"] = {"subject": opt.get("motion_subject", ""), "environment": opt.get("motion_environment", ""),
                          "camera": opt.get("motion_camera", "")}
    D().update("scenes", sid, {"data": data, "updated_at": now()})
    touch(pid)
    return get_scene(pid, sid)


def compose_prompt_now(pid: str, sid: str) -> dict:
    """Ghép lại prompt ảnh từ mô tả hiện tại (không gọi AI)."""
    s = get_scene(pid, sid)
    p = get_project(pid)
    data = dict(s["data"])
    desc = dict(data.get("desc") or {})
    desc["image_prompt"] = ""
    data["image_prompt"] = prompts.compose_image_prompt(desc, p["bible"] or {}, p["brief"])
    data["image_prompt_auto"] = True
    data["prompt_stale"] = False
    D().update("scenes", sid, {"data": data, "updated_at": now()})
    return get_scene(pid, sid)


def set_cut(pid: str, sid: str, new_end: float) -> list[dict]:
    """Dời điểm cắt giữa cảnh sid và cảnh kế tiếp."""
    p = get_project(pid)
    scenes = alive_scenes(pid)
    i = next((k for k, s in enumerate(scenes) if s["id"] == sid), None)
    if i is None:
        raise NotFound("Không tìm thấy cảnh")
    if scenes[i]["data"].get("cut_locked"):
        raise BadRequest("Điểm cắt này đang khóa. Bấm biểu tượng khóa trên timeline để mở trước khi dời.")
    dur = _duration(p)
    if dur:
        if i == len(scenes) - 1:
            raise BadRequest("Cảnh cuối luôn kết thúc cùng bài hát.")
        lo, hi = scenes[i]["start"] + MIN_SCENE, scenes[i + 1]["end"] - MIN_SCENE
        t = round(min(max(new_end, lo), hi), 3)
        scenes[i]["end"] = scenes[i + 1]["start"] = t
    else:
        t = max(scenes[i]["start"] + MIN_SCENE, new_end)
        d = scenes[i]["data"]
        d["planned_duration"] = round(t - scenes[i]["start"], 3)
        D().update("scenes", sid, {"data": d})
        _relayout_no_audio(scenes)
    _save_times(scenes)
    touch(pid)
    return alive_scenes(pid)


def split_scene(pid: str, sid: str, t: float | None = None, copy_content: bool = True) -> dict:
    p = get_project(pid)
    scenes = alive_scenes(pid)
    i = next((k for k, s in enumerate(scenes) if s["id"] == sid), None)
    if i is None:
        raise NotFound("Không tìm thấy cảnh")
    s = scenes[i]
    if t is None:
        t = (s["start"] + s["end"]) / 2
    if not (s["start"] + MIN_SCENE <= t <= s["end"] - MIN_SCENE):
        raise BadRequest("Điểm tách phải nằm trong cảnh và cách hai đầu ít nhất 0,5 giây.")
    data = json.loads(json.dumps(s["data"])) if copy_content else {}
    data.pop("planned_duration", None)
    if not _duration(p):
        data["planned_duration"] = round(s["end"] - t, 3)
        sd = s["data"]
        sd["planned_duration"] = round(t - s["start"], 3)
        D().update("scenes", s["id"], {"data": sd})
    new = _new_scene(pid, i + 1, t, s["end"], s["label"], data)
    if s["data"].get("cut_locked"):  # mốc khóa cũ giờ là điểm cuối của phần sau; điểm tách mới chưa khóa
        D().update("scenes", s["id"], {"data": {**get_scene(pid, s["id"])["data"], "cut_locked": False}})
    if copy_content and s.get("approved_image_id"):
        im = D().get("images", s["approved_image_id"])
        if im:
            cp = add_image_record(pid, new["id"], storage.abs_path(im["path"]), "copy", copy_file=True,
                                  prompt=im.get("prompt"), provider=im.get("provider"), model=im.get("model"),
                                  seed=im.get("seed"), note=f"Tách từ cảnh {sid} (ảnh v{im['version']})")
            D().update("scenes", new["id"], {"approved_image_id": cp["id"]})
    s["end"] = t
    scenes.insert(i + 1, get_scene(pid, new["id"]))
    _save_times(scenes)
    touch(pid)
    return get_scene(pid, new["id"])


def merge_next(pid: str, sid: str) -> dict:
    scenes = alive_scenes(pid)
    i = next((k for k, s in enumerate(scenes) if s["id"] == sid), None)
    if i is None or i == len(scenes) - 1:
        raise BadRequest("Không có cảnh kế tiếp để gộp.")
    a, b = scenes[i], scenes[i + 1]
    a["end"] = b["end"]
    if not _duration(get_project(pid)):
        d = a["data"]
        d["planned_duration"] = round((d.get("planned_duration") or 0) + (b["data"].get("planned_duration") or 0), 3)
        D().update("scenes", a["id"], {"data": d})
    D().update("scenes", b["id"], {"deleted": 1, "updated_at": now()})
    scenes.pop(i + 1)
    _save_times(scenes)
    touch(pid)
    return get_scene(pid, sid)


def delete_scene(pid: str, sid: str) -> list[dict]:
    p = get_project(pid)
    scenes = alive_scenes(pid)
    i = next((k for k, s in enumerate(scenes) if s["id"] == sid), None)
    if i is None:
        raise NotFound("Không tìm thấy cảnh")
    if len(scenes) == 1:
        raise BadRequest("MV cần ít nhất một cảnh.")
    gone = scenes.pop(i)
    D().update("scenes", sid, {"deleted": 1, "updated_at": now()})
    if _duration(p):
        if i > 0:
            scenes[i - 1]["end"] = gone["end"]
        else:
            scenes[0]["start"] = 0.0
    else:
        _relayout_no_audio(scenes)
    _save_times(scenes)
    touch(pid)
    return alive_scenes(pid)


def reorder_scenes(pid: str, order: list[str]) -> list[dict]:
    """Đổi thứ tự NỘI DUNG cảnh. Khi đã có nhạc, các điểm cắt (khe thời gian) giữ nguyên
    để vẫn khớp nhạc; cảnh mang nội dung (ảnh, clip, ý tưởng) sang khe mới."""
    p = get_project(pid)
    scenes = alive_scenes(pid)
    by_id = {s["id"]: s for s in scenes}
    if sorted(order) != sorted(by_id):
        raise BadRequest("Danh sách thứ tự không khớp các cảnh hiện có.")
    new = [by_id[i] for i in order]
    if _duration(p):
        bounds = [(s["start"], s["end"]) for s in scenes]
        for s, (a, b) in zip(new, bounds):
            s["start"], s["end"] = a, b
    else:
        _relayout_no_audio(new)
    _save_times(new)
    touch(pid)
    return alive_scenes(pid)


# =================================================================== ngân sách

FLOW_PROVIDERS = ("google_flow", "flow_auto")


def flow_credit_price(kind: str) -> float:
    """Credit Flow ước tính cho MỘT lượt tạo (cấu hình [pricing.flow_credits]; phụ thuộc model Flow đang dùng)."""
    return float((get_settings().get("pricing", "flow_credits") or {}).get(kind, 0) or 0)


def budget_status(pid: str) -> dict:
    """Hai ngân sách tách riêng: TIỀN API (ước tính theo đơn giá, gồm cả lượt lỗi) và CREDIT FLOW (gói Google AI)."""
    p = get_project(pid)
    st = p.get("settings") or {}
    budget = st.get("budget")
    spent = 0.0
    verified = 0.0
    for j in D().all("jobs", "project_id=?", (pid,)):
        if j["status"] == "cancelled" and not j.get("provider_job_id"):
            continue
        if j.get("provider") in FLOW_PROVIDERS:
            continue  # credit gói, không phải tiền API
        spent += float(j.get("cost_estimate") or 0)
        if j.get("cost_actual") is not None:
            verified += float(j["cost_actual"] or 0)
    spent += _thumbnail_ai_spent(pid)
    imgs = sum(1 for i in D().all("images", "project_id=?", (pid,)) if i.get("provider") in FLOW_PROVIDERS)
    clips = sum(1 for c in D().all("clips", "project_id=?", (pid,)) if c.get("provider") in FLOW_PROVIDERS)
    credits = imgs * flow_credit_price("image") + clips * flow_credit_price("video")
    fb = st.get("budget_flow_credits")
    return {"budget": float(budget) if budget not in (None, "") else None, "spent": round(spent, 4),
            "spent_basis": "uoc_tinh", "spent_verified": round(verified, 4),
            "currency": get_settings().get("pricing", "currency"),
            "remaining": round(float(budget) - spent, 4) if budget not in (None, "") else None,
            "flow": {"takes_image": imgs, "takes_video": clips, "credits_used": round(credits, 1),
                     "credits_budget": float(fb) if fb not in (None, "") else None,
                     "credits_remaining": round(float(fb) - credits, 1) if fb not in (None, "") else None,
                     "basis": "uoc_tinh"}}


def _thumbnail_ai_spent(pid: str) -> float:
    """Tiền Claude API của "Claude đề xuất" ở các ảnh bìa gắn dự án (kể cả ảnh bìa đã xóa: tiền đã tiêu)."""
    try:
        rows = D().all("thumbnails", "project_id=?", (pid,))
    except sqlite3.OperationalError:  # bảng ảnh bìa chưa tạo
        return 0.0
    return sum(float((t.get("ai") or {}).get("cost_usd") or 0) for t in rows)


def check_budget(pid: str, extra: float) -> None:
    if not extra:
        return
    b = budget_status(pid)
    if b["budget"] is not None and b["spent"] + extra > b["budget"] + 1e-9:
        raise BadRequest(f"Vượt ngân sách dự án: đã dùng {b['spent']:.2f} {b['currency']}, yêu cầu này ~{extra:.2f}, "
                         f"ngân sách {b['budget']:.2f}. Quản trị có thể nâng ngân sách ở bước 7.")


def check_flow_credits(pid: str, takes: int, kind: str) -> None:
    b = budget_status(pid)["flow"]
    need = takes * flow_credit_price(kind)
    if need and b["credits_budget"] is not None and b["credits_used"] + need > b["credits_budget"] + 1e-9:
        raise BadRequest(f"Vượt ngân sách credit Flow của dự án: đã dùng ~{b['credits_used']:.0f}, lượt này ~{need:.0f}, "
                         f"ngân sách {b['credits_budget']:.0f} credit.")


# =================================================================== ảnh

def _thumb_rel(im: dict) -> str:
    return im["path"].rsplit("/", 1)[0] + "/thumbs/" + im["id"] + ".jpg"


def _make_thumb(src: Path, dest: Path, width: int = 480) -> None:
    dest.parent.mkdir(parents=True, exist_ok=True)
    with Image.open(src) as im:
        im = im.convert("RGB")
        im.thumbnail((width, width))
        im.save(dest, "JPEG", quality=82)


def add_image_record(pid: str, sid: str | None, src: Path, source: str, copy_file: bool = False, **meta) -> dict:
    pdir = storage.project_dir(pid)
    iid = new_id("im")
    ver = 1
    if sid:
        row = D().execute("SELECT COALESCE(MAX(version),0) FROM images WHERE scene_id=?", (sid,)).fetchone()
        ver = int(row[0]) + 1
    ext = src.suffix.lower() if src.suffix.lower() in (".png", ".jpg", ".jpeg", ".webp") else ".png"
    sub = "images" if sid else "refs"
    dest = pdir / sub / f"{sid or 'ref'}_v{ver:02d}_{iid}{ext}"
    if copy_file:
        shutil.copy2(src, dest)
    else:
        shutil.move(str(src), dest)
    with Image.open(dest) as im:
        w, h = im.size
    rec = {"id": iid, "project_id": pid, "scene_id": sid, "version": ver, "path": storage.rel(dest), "width": w,
           "height": h, "source": source, "created_at": now(), "refs": meta.pop("refs", []),
           "params": meta.pop("params", {}), **{k: v for k, v in meta.items() if k in (
               "provider", "model", "prompt", "negative_prompt", "seed", "cost", "job_id", "note")}}
    D().insert("images", rec)
    _make_thumb(dest, storage.data_dir() / _thumb_rel(rec))
    return D().get("images", iid)  # type: ignore[return-value]


def upload_image(pid: str, sid: str, src: Path, filename: str, origin: str | None = None) -> dict:
    s = get_scene(pid, sid)
    try:
        with Image.open(src) as im:
            im.verify()
    except Exception as e:  # noqa: BLE001
        raise BadRequest(f"Tệp không phải ảnh hợp lệ: {e}") from e
    ext = storage.safe_ext(filename, {".png", ".jpg", ".jpeg", ".webp"}, ".png")
    tmp = src.with_suffix(ext)
    src.rename(tmp)
    if origin == "flow":
        p = get_project(pid)
        rec = add_image_record(pid, sid, tmp, "ai", provider="google_flow", model="Google Flow (credit gói)",
                               prompt=scene_image_prompt(p, s), refs=[r["id"] for r in scene_refs(p, s, s["data"].get("ref_ids"))],
                               note=f"Tạo trong Google Flow: {filename}")
    else:
        rec = add_image_record(pid, sid, tmp, "upload", note=f"Tải lên: {filename}")
    touch(pid)
    return rec


def _check_seen(s: dict, field: str, expected: str | None) -> None:
    """expected: giá trị người dùng đã thấy lúc bấm ('' = chưa có). Khác giá trị hiện tại -> người khác vừa đổi."""
    if expected is None:
        return
    if (s.get(field) or "") != (expected or ""):
        raise Conflict("Cảnh này vừa được người khác cập nhật. Đã tải lại — hãy xem lại trước khi duyệt.")


def approve_image(pid: str, sid: str, iid: str, expected: str | None = None) -> dict:
    s = get_scene(pid, sid)
    _check_seen(s, "approved_image_id", expected)
    im = D().get("images", iid)
    if not im or im["scene_id"] != sid:
        raise NotFound("Ảnh không thuộc cảnh này")
    if s.get("image_locked") and s.get("approved_image_id") and s["approved_image_id"] != iid:
        raise BadRequest("Ảnh duyệt của cảnh đang khóa. Bấm 'Mở khóa để đổi ảnh' trước khi duyệt ảnh khác.")
    vals: dict = {"approved_image_id": iid, "image_locked": 1, "updated_at": now()}
    if s.get("approved_clip_id"):
        cl = D().get("clips", s["approved_clip_id"])
        if cl and cl.get("image_id") != iid:
            vals["approved_clip_id"] = None  # clip cũ thuộc ảnh trước -> không dùng tự động nữa
            vals["data"] = {**s["data"], "needs_update": True}
    D().update("scenes", sid, vals)
    touch(pid)
    return get_scene(pid, sid)


def unlock_image(pid: str, sid: str) -> dict:
    get_scene(pid, sid)
    D().update("scenes", sid, {"image_locked": 0, "updated_at": now()})
    return get_scene(pid, sid)


def add_ref(pid: str, src: Path, filename: str, entity_type: str, entity_key: str, label: str = "") -> dict:
    get_project(pid)
    _singer_guard(pid, entity_key)
    ext = storage.safe_ext(filename, {".png", ".jpg", ".jpeg", ".webp"}, ".png")
    rid = new_id("rf")
    dest = storage.project_dir(pid) / "refs" / f"{storage.slugify(entity_key)}_{rid}{ext}"
    shutil.move(str(src), dest)
    with Image.open(dest) as im:
        im.verify()
    D().insert("refs", {"id": rid, "project_id": pid, "entity_type": entity_type, "entity_key": entity_key,
                        "label": label or filename, "path": storage.rel(dest), "created_at": now()})
    touch(pid)
    return D().get("refs", rid)  # type: ignore[return-value]


def delete_ref(pid: str, rid: str) -> None:
    r = D().get("refs", rid)
    if r and r["project_id"] == pid:
        _singer_guard(pid, r["entity_key"])
        D().delete("refs", rid)
        touch(pid)


def _auto_refs(p: dict, scene: dict) -> list[dict]:
    """Chọn ảnh tham chiếu theo nhân vật / địa điểm có trong mô tả cảnh."""
    refs = D().all("refs", "project_id=?", (p["id"],), order="created_at")
    ids = scene["data"].get("ref_ids")
    singer: list[dict] = []
    from . import look
    if look.has_singer(p, scene):  # 1.4: chỉ cảnh có ca sĩ; bộ ảnh chuẩn (chính diện, 3/4) đứng đầu; + trang phục đoạn, bối cảnh nền
        singer = look.order_singer_refs(p, [r for r in refs if r["entity_key"] == SINGER_KEY])
        singer += [r for r in look.extra_refs(p, scene, refs) if r not in singer]
    if ids is not None:
        return singer + [r for r in refs if r["id"] in ids and r not in singer]
    cast = scene["data"].get("cast") or {}
    picked = [r for r in refs if r["id"] in (cast.get("costume_ref_id"), cast.get("location_ref_id"))]
    picked += [r for r in refs if r["entity_key"] in (cast.get("characters") or []) and r not in picked]
    if singer or picked:
        rest = [r for r in refs if r["entity_type"] == "style"]
        return singer + [r for r in picked if r not in singer] + [r for r in rest if r not in singer and r not in picked]
    desc = scene["data"].get("desc") or {}
    text = f"{desc.get('characters', '')} {desc.get('location', '')} {desc.get('action', '')}".lower()
    tokens = set(re.split(r"[\s,;/()]+", f"{desc.get('characters', '')} {desc.get('location', '')}".lower()))
    bible = p.get("bible") or {}
    keys = set()
    for ent in bible.get("characters", []) + bible.get("locations", []):
        name = (ent.get("name") or "").lower()
        key = (ent.get("key") or "").lower()
        if (name and name in text) or (key and key in tokens):  # LLM có thể ghi tên hoặc mã
            keys.add(ent.get("key"))
    out = [r for r in refs if r["entity_key"] in keys]
    out += [r for r in refs if r["entity_type"] == "style" and r not in out]
    return out


def scene_image_prompt(p: dict, s: dict) -> str:
    text = (s["data"].get("image_prompt") or "").strip()
    text = text or prompts.compose_image_prompt(s["data"].get("desc") or {}, p["bible"] or {}, p["brief"])
    from . import look
    return look.prompt_suffix(p, s, text)


def scene_refs(p: dict, s: dict, ref_ids: list[str] | None = None) -> list[dict]:
    if ref_ids is not None:
        return [r for r in D().all("refs", "project_id=?", (p["id"],)) if r["id"] in ref_ids]
    return _auto_refs(p, s)


def model_preview(pid: str, service: str, prov) -> str | None:
    """Model sẽ dùng: model đã ghim của dự án, nếu chưa ghim thì model cấu hình chọn (không ghi gì)."""
    pin = ((get_project(pid).get("settings") or {}).get("pinned_models") or {}).get(f"{service}:{prov.name}")
    if pin:
        return pin
    try:
        return prov.model() if hasattr(prov, "model") else (prov.cfg.get("model") or None)
    except ProviderError:
        return None


def pin_model(pid: str, service: str, prov) -> str | None:
    """Ghim model cho dự án TRƯỚC lần tạo có phí đầu tiên ('auto' -> tên model cụ thể). Model đã ghim không còn
    trong tài khoản -> dừng, để người dựng quyết định đổi (không tự chuyển sang model khác)."""
    if not prov.paid or getattr(prov, "manual", False):
        return None
    p = get_project(pid)
    pins = dict((p.get("settings") or {}).get("pinned_models") or {})
    key = f"{service}:{prov.name}"
    if pins.get(key):
        model = pins[key]
        if hasattr(prov, "available_models"):
            try:
                avail = prov.available_models()
            except ProviderError:
                avail = []
            if avail and model not in avail:
                raise BadRequest(f"Model đã ghim cho dự án ({model}) không còn khả dụng ở {prov.label}. "
                                 "Chọn model khác trong hộp thoại (Đổi model) — app không tự đổi.")
        return model
    model = model_preview(pid, service, prov)
    if model:
        pins[key] = model
        update_project(pid, {"settings": {"pinned_models": pins}})
    return model


MANUAL_MSG = "Dịch vụ Google Flow làm thủ công: mở Bảng Google Flow để tạo trong Flow rồi nhập kết quả về."
APP_VIDEO_OFF_MSG = ("App không tự tạo video: nhân viên làm chuyển động bằng công cụ của mình (Google Flow, Kling, Runway…) "
                     "theo gói làm chuyển động, rồi nhập clip về hoặc dựng thẳng trong Premiere. "
                     "Quản trị bật lại bằng [video] app_generation = true trong config.toml.")


def app_video_generation() -> bool:
    """App có tự tạo video (gửi dịch vụ) không. Mặc định KHÔNG: phần chuyển động do nhân viên tự làm."""
    return bool(get_settings().get("video", "app_generation", default=False))


def _require_app_video() -> None:
    if not app_video_generation():
        raise BadRequest(APP_VIDEO_OFF_MSG)


CLIP_OFF_MSG = ("App chỉ dùng để lên ý tưởng và tạo ảnh: đã bỏ hát nhép, giao / nhận / duyệt clip và xuất MV có clip. "
                "Dùng gói bàn giao và bộ Premiere (ảnh tĩnh) ở khu Bàn giao. "
                "Quản trị bật lại cách làm cũ bằng [app] clip_workflow = true trong config.toml.")


def clip_workflow() -> bool:
    """1.5: mặc định KHÔNG — app dừng ở ảnh đã duyệt + gói bàn giao. true = luồng clip / hát nhép như bản 1.4."""
    return bool(get_settings().get("app", "clip_workflow", default=False))


def require_clip_workflow() -> None:
    if not clip_workflow():
        raise BadRequest(CLIP_OFF_MSG)


def request_images(pid: str, sid: str, provider: str | None, count: int, idem: str, prompt: str | None = None,
                   seed: int | None = None, ref_ids: list[str] | None = None) -> list[dict]:
    p = get_project(pid)
    s = get_scene(pid, sid)
    prov = get_provider("image", provider)
    if prov.manual:
        raise BadRequest(MANUAL_MSG)
    data = s["data"]
    if prompt is not None and prompt != data.get("image_prompt"):
        update_scene(pid, sid, {"data": {"image_prompt": prompt}})
        s = get_scene(pid, sid)
    text = prompt if prompt is not None and prompt.strip() else scene_image_prompt(p, s)
    refs = scene_refs(p, s, ref_ids)
    if not prov.supports_refs:
        refs_used = []
    else:
        refs_used = refs[: prov.max_refs]
    jobs = []
    check_budget(pid, price("image", prov.name) * max(1, min(int(count), 8)))
    if prov.name in FLOW_PROVIDERS:
        check_flow_credits(pid, max(1, min(int(count), 8)), "image")
    model = pin_model(pid, "image", prov)
    base_seed = seed if seed is not None else random.randint(1, 2**31 - 1)
    for k in range(max(1, min(int(count), 8))):
        req = {"scene_id": sid, "prompt": text, "negative_prompt": data.get("negative_prompt") or "",
               "seed": base_seed + k, "ref_ids": [r["id"] for r in refs_used],
               "ref_paths": [r["path"] for r in refs_used], "scene_text": data.get("desc") or {},
               "provider_label": prov.label, **({"model": model} if model else {})}
        job, _ = get_manager().create(kind="image", idempotency_key=f"{idem}:{k}", project_id=pid, scene_id=sid,
                                      provider=prov.name, paid=prov.paid, request=req,
                                      cost_estimate=price("image", prov.name))
        jobs.append(job)
    return jobs


def _media_job(ctx: JobContext, service: str, build_req, out_path: Path, timeout: float):
    job = ctx.job
    prov = get_provider(service, job["provider"])
    req = build_req(job["request"])
    if prov.is_async:
        pjid = job.get("provider_job_id")
        if not pjid:
            ctx.mark_submitting()
            pjid = prov.submit(req, client_ref=job["id"])
            ctx.mark_submitted(pjid)
        ctx.set_status("running", f"Dịch vụ đang xử lý (mã {pjid})")
        t0 = time.time()
        while True:
            ctx.check_cancel()
            st = prov.poll(pjid)
            if st["status"] == "completed":
                break
            if st["status"] == "failed":
                raise ProviderError(st.get("error") or "Dịch vụ báo lỗi")
            if time.time() - t0 > timeout:
                raise ProviderError("Quá thời gian chờ dịch vụ. Bấm 'Kiểm tra trạng thái' để theo dõi lại.")
            el = time.time() - t0
            if st.get("message"):  # dịch vụ tự báo tiến độ (vd. trình chạy Google Flow)
                ctx.progress(min(0.95, max(0.05, float(st.get("progress") or 0))), f"{st['message']} ({int(el)}s)")
            else:
                ctx.progress(min(0.9, 0.1 + el / max(60.0, timeout / 4)),
                             f"{'Đang chạy' if st['status'] == 'running' else 'Đang xếp hàng'} ở dịch vụ (mã {pjid}, {int(el)}s)")
            time.sleep(float(get_settings().get("jobs", "poll_seconds", default=3)))
        ctx.set_status("downloading", "Đang tải kết quả về")
        res = prov.fetch(pjid, out_path)
    else:
        if prov.paid:
            # dịch vụ trả phí chạy đồng bộ (không có mã yêu cầu): ghi "đang gửi" trước khi gọi để
            # nếu app tắt giữa chừng thì tác vụ chuyển "Chưa rõ", KHÔNG tự gửi lại (tránh trả tiền hai lần)
            ctx.mark_submitting()
        res = prov.run(req, out_path, ctx.progress)
    return prov, res


def handle_image_job(ctx: JobContext) -> dict:
    job = ctx.job
    existing = D().one("images", "job_id=?", (job["id"],))
    if existing:
        return {"image_id": existing["id"], "message": "Đã có ảnh"}
    r = job["request"]
    pid = job["project_id"]
    out = storage.project_dir(pid) / "cache" / f"{job['id']}.png"

    def build(r):
        return ImageRequest(prompt=r["prompt"], negative_prompt=r.get("negative_prompt", ""), seed=r.get("seed"),
                            ref_paths=[storage.abs_path(x) for x in r.get("ref_paths") or []],
                            scene_text=r.get("scene_text") or {}, model=r.get("model"))

    prov, res = _media_job(ctx, "image", build, out, float(prov_timeout("image", job["provider"])))
    ctx.ensure_owner()  # worker đã mất quyền giữ việc thì không lưu ảnh trùng
    rec = add_image_record(pid, r["scene_id"], res.path, "ai" if prov.is_ai else "sketch", provider=prov.name,
                           model=res.model, prompt=r["prompt"], negative_prompt=r.get("negative_prompt"),
                           seed=res.seed if res.seed is not None else r.get("seed"), refs=r.get("ref_ids") or [],
                           params=res.params, cost=job.get("cost_estimate"), job_id=job["id"])
    touch(pid)
    return {"image_id": rec["id"], "version": rec["version"], "cost": job.get("cost_estimate"),
            "message": f"Đã tạo ảnh v{rec['version']}"}


def prov_timeout(service: str, name: str) -> float:
    return float(get_settings().section(service, name).get("timeout", 1800))


# =================================================================== clip / chuyển động

def add_clip_record(pid: str, sid: str, src: Path, source: str, image_id: str | None, copy_file: bool = False,
                    **meta) -> dict:
    pdir = storage.project_dir(pid)
    cid = new_id("cl")
    row = D().execute("SELECT COALESCE(MAX(version),0) FROM clips WHERE scene_id=?", (sid,)).fetchone()
    ver = int(row[0]) + 1
    ext = src.suffix.lower() if src.suffix.lower() in (".mp4", ".mov", ".webm", ".mkv") else ".mp4"
    dest = pdir / "clips" / f"{sid}_v{ver:02d}_{cid}{ext}"
    if copy_file:
        shutil.copy2(src, dest)
    else:
        shutil.move(str(src), dest)
    info = render.probe_media(dest)
    if not info.get("has_video"):
        dest.unlink(missing_ok=True)
        raise BadRequest("Tệp không có hình video.")
    poster = pdir / "clips" / "thumbs" / f"{cid}.jpg"
    poster.parent.mkdir(parents=True, exist_ok=True)
    try:
        render.run(["ffmpeg", "-y", "-v", "error", "-i", str(dest), "-frames:v", "1", "-vf", "scale=480:-2", str(poster)])
    except render.RenderError:
        pass
    rec = {"id": cid, "project_id": pid, "scene_id": sid, "image_id": image_id, "version": ver,
           "path": storage.rel(dest), "duration": info.get("video_duration") or info["duration"],
           "width": info.get("width"), "height": info.get("height"), "fps": info.get("fps"),
           "has_audio": int(bool(info.get("has_audio"))), "source": source, "created_at": now(),
           "motion": meta.pop("motion", {}), "params": meta.pop("params", {}),
           **{k: v for k, v in meta.items() if k in ("provider", "model", "motion_prompt", "seed", "cost", "job_id")}}
    D().insert("clips", rec)
    return D().get("clips", cid)  # type: ignore[return-value]


def upload_clip(pid: str, sid: str, src: Path, filename: str, image_id: str | None = None, origin: str | None = None) -> dict:
    s = get_scene(pid, sid)
    ext = storage.safe_ext(filename, {".mp4", ".mov", ".webm", ".mkv"}, ".mp4")
    if origin:
        from . import flow_pack
        code, label, is_ai = flow_pack.tool_info(origin)  # công cụ lạ -> 400 trước khi đụng tới tệp
    tmp = src.with_suffix(ext)
    src.rename(tmp)
    if origin:  # clip nhân viên tự làm bằng công cụ riêng (Google Flow, Kling, Runway…), nhập theo mã lượt
        rec = add_clip_record(pid, sid, tmp, "ai" if is_ai else "upload", image_id, provider=code, model=label,
                              motion_prompt=flow_pack.flow_prompt(s), motion=dict(s["data"].get("motion") or {}),
                              params={"file": filename, "made_with": origin})
    else:
        rec = add_clip_record(pid, sid, tmp, "upload", image_id, motion_prompt=f"Tải lên: {filename}")
    touch(pid)
    return rec


def approve_clip(pid: str, sid: str, cid: str | None, expected: str | None = None) -> dict:
    s = get_scene(pid, sid)
    _check_seen(s, "approved_clip_id", expected)
    if cid:
        cl = D().get("clips", cid)
        if not cl or cl["scene_id"] != sid:
            raise NotFound("Clip không thuộc cảnh này")
    data = dict(s["data"])
    chain = [cid] if cid else []
    parent = (cl.get("params") or {}).get("parent_clip_id") if cid else None
    if parent:  # clip nối tiếp: giữ đoạn trích của clip gốc, nối thêm vào chuỗi
        prev = data.get("clip_chain") or [parent]
        if prev[-1] != parent:
            prev = clip_lineage(parent)
        chain = prev + [cid]
    else:
        data["fit"] = {**(data.get("fit") or {}), "source_in": 0.0}
    data["clip_chain"] = chain
    if cid:
        data["hold_still"] = False
        if cl.get("image_id") and cl["image_id"] == s.get("approved_image_id"):
            data["needs_update"] = False
        if (cl.get("params") or {}).get("lipsync"):
            data["fit"] = {**(data.get("fit") or {}), "mode": "freeze"}  # hát nhép: luôn phát 1x, không làm chậm
    D().update("scenes", sid, {"approved_clip_id": cid, "data": data, "updated_at": now()})
    touch(pid)
    return get_scene(pid, sid)


def clip_lineage(cid: str) -> list[str]:
    """Chuỗi clip từ clip gốc tới cid (theo parent_clip_id)."""
    out = []
    cur = D().get("clips", cid)
    while cur and len(out) < 20:
        out.insert(0, cur["id"])
        par = (cur.get("params") or {}).get("parent_clip_id")
        cur = D().get("clips", par) if par else None
    return out


def chain_seconds(chain: list[str], source_in: float) -> float:
    total = 0.0
    for i, c in enumerate(chain):
        cl = D().get("clips", c)
        if cl:
            total += max(0.0, (cl["duration"] or 0) - (source_in if i == 0 else 1 / 24))
    return total


def lipsync_audio_source(p: dict) -> str:
    """'vocal' chỉ khi stem giọng chính đã được kiểm tra khớp mốc bắt đầu + độ dài với bản phối; ngược lại 'mix'."""
    a = p.get("audio") or {}
    return "vocal" if a.get("vocal_path") and (a.get("vocal_check") or {}).get("ok") else "mix"


def _audio_slice(pid: str, start: float, end: float, source: str | None = None) -> str | None:
    """Cắt ĐÚNG đoạn audio của cảnh theo mốc tuyệt đối trên bản phối (đồng hồ của cả bài) để gửi model hát nhép."""
    p = get_project(pid)
    a = p.get("audio") or {}
    source = source or lipsync_audio_source(p)
    src = storage.abs_path(a.get("vocal_path") if source == "vocal" else a.get("path"))
    if not src:
        return None
    st = Path(src).stat()  # khóa cache gồm cả tệp nguồn: thay bản thu / khớp lại stem thì cắt lại, không dùng đoạn cũ
    tag = hashlib.sha1(f"{Path(src).name}|{st.st_size}|{st.st_mtime_ns}".encode()).hexdigest()[:10]
    out = storage.project_dir(pid) / "cache" / "audio_slices" / f"{source}_{tag}_{start:.3f}_{end:.3f}.wav"
    out.parent.mkdir(parents=True, exist_ok=True)
    if not out.exists():
        # -ss sau -i: cắt chính xác tới mẫu (không lệch theo khung mp3)
        render.run(["ffmpeg", "-y", "-v", "error", "-i", str(src), "-ss", f"{start:.4f}", "-t", f"{end - start:.4f}",
                    "-ac", "1", "-ar", "24000", str(out)])
    return storage.rel(out)


def set_vocal(pid: str, src: Path, filename: str) -> dict:
    """Tải giọng hát đã tách (stem) để model hát nhép bám theo giọng rõ hơn."""
    p = get_project(pid)
    if not p.get("audio"):
        raise BadRequest("Hãy tải nhạc gốc trước.")
    info = audio_mod.probe(src)
    if abs(info["duration"] - p["audio"].get("container_duration", p["audio"]["duration"])) > 1.0:
        raise BadRequest("Giọng hát tách phải cùng độ dài với nhạc gốc.")
    ext = storage.safe_ext(filename, {".mp3", ".wav", ".m4a", ".flac"}, ".wav")
    dest = storage.project_dir(pid) / "audio" / f"giong_hat_{int(time.time())}{ext}"
    shutil.move(str(src), dest)
    D().update("projects", pid, {"audio": {**p["audio"], "vocal_path": storage.rel(dest), "vocal_filename": filename}})
    touch(pid)
    return get_project(pid)


# =================================================================== giọng hát thật (bám bản thu)

def vocal_check(pid: str) -> dict:
    """Kiểm tra stem giọng chính có khớp mốc bắt đầu + độ dài với bản phối (đồng hồ của cả bài)."""
    from . import vocal
    p = get_project(pid)
    a = p.get("audio") or {}
    if not a.get("vocal_path"):
        raise BadRequest("Chưa tải stem giọng chính.")
    fps = int(get_settings().get("export", "fps", default=24))
    res = vocal.check_stem_alignment(storage.abs_path(a["path"]), storage.abs_path(a["vocal_path"]), fps=fps)
    res["checked_at"] = now()
    D().update("projects", pid, {"audio": {**a, "vocal_check": res}})
    touch(pid)
    return res


def vocal_fix(pid: str) -> dict:
    """Dịch/cắt/đệm stem cho khớp bản phối (giữ tệp gốc), rồi kiểm tra lại."""
    from . import vocal
    p = get_project(pid)
    a = p.get("audio") or {}
    chk = a.get("vocal_check") or vocal_check(pid)
    dest = storage.project_dir(pid) / "audio" / f"giong_hat_khop_{int(time.time())}.wav"
    vocal.align_stem(storage.abs_path(a["vocal_path"]), float(chk.get("offset_ms") or 0), float(chk["mix_duration"]), dest)
    a = {**get_project(pid)["audio"], "vocal_path": storage.rel(dest), "vocal_original_path": a.get("vocal_original_path") or a["vocal_path"],
         "vocal_check": None}
    D().update("projects", pid, {"audio": a})
    return vocal_check(pid)


def analyze_voice(pid: str) -> dict:
    """Vùng có giọng hát thật (từ stem đã khớp; không có thì ước lượng từ bản phối), khoảng nghỉ, chữ ngân, câu nhanh."""
    from . import vocal
    p = get_project(pid)
    a = p.get("audio") or {}
    if not a.get("path"):
        raise BadRequest("Cần tải bản thu trước.")
    src = lipsync_audio_source(p)
    res = vocal.vocal_activity(storage.abs_path(a["vocal_path"] if src == "vocal" else a["path"]),
                               source="stem" if src == "vocal" else "mix")
    res["analyzed_at"] = now()
    D().update("projects", pid, {"audio": {**a, "voice": res}})
    apply_sections(pid)
    touch(pid)
    return res


def snap_lyrics_to_voice(pid: str) -> dict:
    """Mốc câu theo giọng thật (ca sĩ vào chậm / hát khác lời vẫn bám đúng). Giữ mốc LRC gốc để xem lại."""
    from . import vocal
    p = get_project(pid)
    voice = ((p.get("audio") or {}).get("voice")) or analyze_voice(pid)
    lines = [l for l in p["lyrics"].get("lines") or [] if l.get("start") is not None]
    snapped = {l["id"]: l for l in vocal.snap_lines([{k: l.get(k) for k in ("id", "start", "end", "text")} for l in lines], voice)}
    out = []
    for l in p["lyrics"].get("lines") or []:
        sl = snapped.get(l["id"])
        if sl and sl.get("matched") and not l.get("voice_locked"):
            l = {**l, "lrc_start": l.get("lrc_start", l.get("start")), "lrc_end": l.get("lrc_end", l.get("end")),
                 "start": round(sl["voice_start"], 3), "end": round(sl["voice_end"], 3),
                 "late": bool(sl.get("late")), "draft": False}
            if not l.get("words_manual"):
                l.pop("words", None)  # chia lại mốc chữ karaoke theo mốc câu mới
        out.append(l)
    D().update("projects", pid, {"lyrics": {**p["lyrics"], "lines": out}})
    apply_sections(pid)
    touch(pid)
    return {"lines": len(out), "late": sum(1 for l in out if l.get("late"))}


def split_at_pause(pid: str, sid: str, max_len: float | None = None) -> list[dict]:
    """Cảnh hát dài hơn khả năng của model hát nhép: tách ở khoảng nghỉ của giọng (không cắt giữa chữ)."""
    from . import vocal
    p = get_project(pid)
    s = get_scene(pid, sid)
    voice = ((p.get("audio") or {}).get("voice")) or analyze_voice(pid)
    max_len = float(max_len or get_settings().get("lipsync", "max_seconds", default=8.0))
    pts = [t for t in vocal.split_points(s["start"], s["end"], voice, max_len=max_len) if s["start"] + 0.5 < t < s["end"] - 0.5]
    if not pts:
        raise BadRequest("Không tìm thấy khoảng nghỉ phù hợp trong cảnh này.")
    cur = sid
    for t in sorted(pts):
        cur = split_scene(pid, cur, t)["id"]
    apply_sections(pid)
    return alive_scenes(pid)


def motion_plan(pid: str, scene_ids: list[str], provider: str | None, variants: int) -> dict:
    p = get_project(pid)
    prov = get_provider("video", provider)
    unit = price("video", prov.name)
    rows, missing, total_sec = [], [], 0.0
    for sid in scene_ids:
        s = get_scene(pid, sid)
        if not s.get("approved_image_id"):
            missing.append(sid)
            continue
        dur = s["end"] - s["start"]
        gen = prov.plan_duration(dur, bool(s["data"].get("lipsync")) and prov.supports_lipsync)
        lip = bool(s["data"].get("lipsync"))
        note = ("Clip ngắn hơn cảnh: mặc định giữ khung cuối" if gen < dur - 0.05 else
                "Clip dài hơn cảnh: sẽ cắt đoạn trích" if gen > dur + 0.05 else "")
        if lip:
            note = ("Hát nhép theo đoạn nhạc của cảnh. " if prov.supports_lipsync else
                    "Dịch vụ này không hát nhép — sẽ tạo chuyển động thường. ") + note
        rows.append({"scene_id": sid, "scene_seconds": round(dur, 2), "generate_seconds": round(gen, 2),
                     "variants": variants, "image_id": s["approved_image_id"], "lipsync": lip and prov.supports_lipsync,
                     "note": note})
        total_sec += round(gen, 2) * variants  # cùng số giây làm tròn như từng việc -> ước tính = tổng đã ghi
    info = prov.info()
    return {"provider": prov.name, "provider_label": prov.label, "paid": prov.paid, "is_ai": prov.is_ai,
            "available": info["available"], "status": info["status"], "scenes": len(rows),
            "clips": len(rows) * variants, "seconds_total": round(total_sec, 2), "unit_price": unit,
            "currency": get_settings().get("pricing", "currency"), "cost_total": round(total_sec * unit, 4),
            "rows": rows, "missing_image": missing, "budget": budget_status(pid),
            "model": model_preview(pid, "video", prov) if prov.paid else None,
            "model_pinned": bool(((p.get("settings") or {}).get("pinned_models") or {}).get(f"video:{prov.name}"))}


def request_motion(pid: str, scene_ids: list[str], provider: str | None, variants: int, idem: str) -> list[dict]:
    _require_app_video()
    p = get_project(pid)
    prov = get_provider("video", provider)
    if prov.manual:
        raise BadRequest(MANUAL_MSG)
    plan = motion_plan(pid, scene_ids, provider, variants)
    if plan["missing_image"]:
        raise BadRequest("Các cảnh chưa duyệt ảnh: " + ", ".join(plan["missing_image"]))
    check_budget(pid, plan["cost_total"])
    if prov.name in FLOW_PROVIDERS:
        check_flow_credits(pid, plan["clips"], "video")
    model = pin_model(pid, "video", prov)
    jobs = []
    for row in plan["rows"]:
        row["model"] = model
        s = get_scene(pid, row["scene_id"])
        im = D().get("images", s["approved_image_id"])
        motion = dict(s["data"].get("motion") or {})
        text = prompts.compose_motion_prompt(motion, s["data"].get("desc"))
        for v in range(max(1, min(int(variants), 4))):
            req = {"scene_id": s["id"], "image_id": im["id"], "image_version": im["version"], "image_path": im["path"],
                   "prompt": text, "motion": motion, "duration": row["generate_seconds"],
                   "scene_seconds": row["scene_seconds"], "seed": random.randint(1, 2**31 - 1),
                   "provider_label": prov.label, "lipsync": row.get("lipsync", False)}
            if req["lipsync"]:
                req["audio_source"] = lipsync_audio_source(p)
                req["audio_path"] = _audio_slice(pid, s["start"], s["end"], req["audio_source"])
                req["audio_start"], req["audio_end"] = s["start"], s["end"]
            if row.get("model"):
                req["model"] = row["model"]
            job, _ = get_manager().create(kind="video", idempotency_key=f"{idem}:{s['id']}:{v}", project_id=pid,
                                          scene_id=s["id"], provider=prov.name, paid=prov.paid, request=req,
                                          cost_estimate=round(row["generate_seconds"] * plan["unit_price"], 4))
            jobs.append(job)
    return jobs


def handle_video_job(ctx: JobContext) -> dict:
    job = ctx.job
    existing = D().one("clips", "job_id=?", (job["id"],))
    if existing:
        return {"clip_id": existing["id"], "message": "Đã có clip"}
    r = job["request"]
    pid = job["project_id"]
    out = storage.project_dir(pid) / "cache" / f"{job['id']}.mp4"

    def build(r):
        return VideoRequest(image_path=storage.abs_path(r.get("image_path")), prompt=r["prompt"], duration=float(r["duration"]),
                            seed=r.get("seed"), motion=r.get("motion") or {},
                            negative_prompt="text, watermark, morphing face, extra limbs, flicker",
                            lipsync=bool(r.get("lipsync")), audio_path=storage.abs_path(r.get("audio_path")),
                            model=r.get("model"), video_path=storage.abs_path(r.get("video_path")))

    prov, res = _media_job(ctx, "video", build, out, float(prov_timeout("video", job["provider"])))
    extra: dict = {}
    if r.get("lipsync"):
        fps = int(get_settings().get("export", "fps", default=24))
        take = sum(1 for c in D().all("clips", "scene_id=?", (r["scene_id"],)) if (c.get("params") or {}).get("lipsync")) + 1
        # đủ thông tin để tái tạo đúng câu: công cụ, model, đầu vào hình, đoạn audio nguồn, khung đầu/cuối
        extra["lipsync_take"] = {"take": take, "tool": prov.name, "tool_label": prov.label, "model": res.model,
                                 "base": {"kind": "clip" if r.get("base_clip_id") else "image",
                                          "id": r.get("base_clip_id") or r.get("image_id"), "image_version": r.get("image_version")},
                                 "audio": {"source": r.get("audio_source", "mix"), "start": r.get("audio_start"),
                                           "end": r.get("audio_end"), "file": r.get("audio_path")},
                                 "frames": {"start": int(round(float(r.get("audio_start") or 0) * fps)),
                                            "end": int(round(float(r.get("audio_end") or 0) * fps)), "fps": fps}}
    # gắn vào ĐÚNG ảnh đầu vào lúc gửi (r['image_id']), không phải ảnh hiện tại của cảnh
    ctx.ensure_owner()  # worker đã mất quyền giữ việc thì không lưu clip trùng
    rec = add_clip_record(pid, r["scene_id"], res.path, "ai" if prov.is_ai else "local", r["image_id"],
                          provider=prov.name, model=res.model, motion_prompt=r["prompt"], motion=r.get("motion") or {},
                          seed=res.seed if res.seed is not None else r.get("seed"),
                          params={**res.params, "requested_duration": r["duration"], "lipsync": bool(r.get("lipsync")),
                                  "cost_basis": "uoc_tinh", **extra,
                                  **({"parent_clip_id": r["parent_clip_id"]} if r.get("parent_clip_id") else {})},
                          cost=job.get("cost_estimate"),
                          job_id=job["id"])
    sc = D().get("scenes", r["scene_id"])
    if sc and r.get("image_id") and sc.get("approved_image_id") and sc["approved_image_id"] != r["image_id"]:
        # ảnh duyệt đã đổi trong lúc clip đang tạo: clip nằm trong lịch sử ảnh cũ, cảnh cần cập nhật
        d = dict(sc["data"])
        d["needs_update"] = True
        D().update("scenes", sc["id"], {"data": d})
    touch(pid)
    return {"clip_id": rec["id"], "version": rec["version"], "image_id": r["image_id"], "cost": job.get("cost_estimate"),
            "message": f"Đã tạo clip v{rec['version']} (từ ảnh v{r.get('image_version')})"}


def request_extension(pid: str, sid: str, cid: str, provider: str | None, idem: str) -> dict:
    """Clip ngắn hơn cảnh: tạo clip NỐI TIẾP từ khung cuối của clip (giữ liền mạch hành động)."""
    _require_app_video()
    s = get_scene(pid, sid)
    cl = D().get("clips", cid)
    if not cl or cl["scene_id"] != sid:
        raise NotFound("Clip không thuộc cảnh này")
    prov = get_provider("video", provider)
    if prov.manual:
        raise BadRequest(MANUAL_MSG + " Cảnh dài hơn 8 giây: dùng 'Extend' trong Flow rồi tải bản dài lên.")
    chain = s["data"].get("clip_chain") if s.get("approved_clip_id") == cid else clip_lineage(cid)
    chain = chain or [cid]
    have = chain_seconds(chain, float((s["data"].get("fit") or {}).get("source_in") or 0))
    need = (s["end"] - s["start"]) - have
    if need <= 0.05:
        raise BadRequest("Chuỗi clip đã đủ dài cho cảnh.")
    frame = storage.project_dir(pid) / "clips" / "frames" / f"{cid}_cuoi.png"
    frame.parent.mkdir(parents=True, exist_ok=True)
    if not frame.exists():
        render.run(["ffmpeg", "-y", "-v", "error", "-sseof", "-0.08", "-i", str(storage.abs_path(cl["path"])),
                    "-frames:v", "1", "-update", "1", str(frame)])
    motion = dict(s["data"].get("motion") or {})
    gen = prov.plan_duration(need + 0.2)
    check_budget(pid, gen * price("video", prov.name))
    req = {"scene_id": sid, "image_id": cl.get("image_id"), "image_version": None, "image_path": storage.rel(frame),
           "prompt": prompts.compose_motion_prompt(motion, s["data"].get("desc")) + ". Tiếp tục liền mạch hành động.",
           "motion": motion, "duration": gen, "scene_seconds": round(need, 2), "seed": random.randint(1, 2**31 - 1),
           "provider_label": prov.label, "parent_clip_id": cid}
    if cl.get("image_id"):
        im = D().get("images", cl["image_id"])
        req["image_version"] = im["version"] if im else None
    job, _ = get_manager().create(kind="video", idempotency_key=idem, project_id=pid, scene_id=sid, provider=prov.name,
                                  paid=prov.paid, request=req, cost_estimate=round(gen * price("video", prov.name), 4),
                                  message="Đang chờ tạo clip nối tiếp")
    return job


def request_lipsync_on_clip(pid: str, sid: str, cid: str, provider: str | None, idem: str) -> dict:
    """Bước hát nhép cho cảnh có lời khi clip nền làm bằng Veo/Flow: cắt đúng phần clip dùng trong cảnh +
    đúng đoạn audio theo mốc tuyệt đối, gửi dịch vụ hát nhép nhận clip + audio. Clip kết quả thay thế từ đầu cảnh."""
    _require_app_video()
    p = get_project(pid)
    s = get_scene(pid, sid)
    base = D().get("clips", cid)
    if not base or base["scene_id"] != sid:
        raise NotFound("Clip không thuộc cảnh này")
    prov = get_provider("video", provider)
    if not prov.supports_video_lipsync:
        raise BadRequest(f"{prov.label} không hát nhép trên clip có sẵn. Chọn dịch vụ có 'hát nhép trên clip'.")
    dur = s["end"] - s["start"]
    src_in = float((s["data"].get("fit") or {}).get("source_in") or 0) if s.get("approved_clip_id") == cid else 0.0
    if base["duration"] - src_in < dur - 0.05:
        raise BadRequest(f"Clip nền ngắn hơn cảnh ({base['duration'] - src_in:.2f}s < {dur:.2f}s): tạo lại clip dài hơn "
                         "hoặc tách cảnh ở điểm nghỉ trước khi hát nhép.")
    fps = int(get_settings().get("export", "fps", default=24))
    piece = storage.project_dir(pid) / "cache" / "lipsync_base" / f"{cid}_{src_in:.3f}_{dur:.3f}.mp4"
    piece.parent.mkdir(parents=True, exist_ok=True)
    if not piece.exists():
        render.run(["ffmpeg", "-y", "-v", "error", "-i", str(storage.abs_path(base["path"])), "-ss", f"{src_in:.4f}",
                    "-t", f"{dur:.4f}", "-an", "-vf", f"fps={fps}", "-c:v", "libx264", "-pix_fmt", "yuv420p", str(piece)])
    check_budget(pid, dur * price("video", prov.name))
    model = pin_model(pid, "video", prov)
    src = lipsync_audio_source(p)
    im = D().get("images", base["image_id"]) if base.get("image_id") else None
    req = {"scene_id": sid, "image_id": base.get("image_id"), "image_version": im["version"] if im else None,
           "image_path": im["path"] if im else None, "base_clip_id": cid, "video_path": storage.rel(piece),
           "prompt": base.get("motion_prompt") or "", "motion": base.get("motion") or {}, "duration": round(dur, 3),
           "scene_seconds": round(dur, 3), "seed": random.randint(1, 2**31 - 1), "provider_label": prov.label,
           "lipsync": True, "audio_source": src, "audio_path": _audio_slice(pid, s["start"], s["end"], src),
           "audio_start": s["start"], "audio_end": s["end"], **({"model": model} if model else {})}
    job, _ = get_manager().create(kind="video", idempotency_key=idem, project_id=pid, scene_id=sid, provider=prov.name,
                                  paid=prov.paid, request=req, cost_estimate=round(dur * price("video", prov.name), 4),
                                  message="Đang chờ hát nhép trên clip nền")
    return job


# =================================================================== kiểm tra khẩu hình (gợi ý cho người duyệt)

def _lip_audio(pid: str) -> Path | None:
    p = get_project(pid)
    a = p.get("audio") or {}
    return storage.abs_path(a.get("vocal_path") if lipsync_audio_source(p) == "vocal" else a.get("path"))


def request_lipsync_check(pid: str, sid: str, idem: str) -> dict:
    s = get_scene(pid, sid)
    if not s.get("approved_clip_id"):
        raise BadRequest("Cảnh chưa chọn clip để kiểm tra khẩu hình.")
    job, _ = get_manager().create(kind="lipsync_check", idempotency_key=idem, project_id=pid, scene_id=sid, provider="local",
                                  paid=False, request={"scene_id": sid, "clip_id": s["approved_clip_id"]},
                                  message="Đang phân tích khẩu hình")
    return job


def handle_lipsync_check(ctx: JobContext) -> dict:
    """So chuyển động miệng với độ lớn giọng hát theo từng khung: độ lệch đều (khung), tương quan, có thật sự hát
    hay chỉ chuyển động đầu/máy quay. Chỉ là gợi ý — người duyệt nghe/xem lại ở tốc độ 1x."""
    from . import lipsync_check
    job = ctx.job
    pid, r = job["project_id"], job["request"]
    s = get_scene(pid, r["scene_id"])
    cl = D().get("clips", r["clip_id"])
    fps = int(get_settings().get("export", "fps", default=24))
    off = int(s["data"].get("lipsync_offset_frames") or 0)
    ctx.progress(0.2, "Đang đọc khung hình và giọng hát")
    fb = (cl.get("params") or {}).get("face_box_rel")  # dịch vụ biết vị trí mặt thì dùng, không thì tự dò
    res = lipsync_check.analyze_clip(storage.abs_path(cl["path"]), _lip_audio(pid), audio_start=s["start"] + off / fps,
                                     face_box=fb)
    lag = int(res.get("lag_frames") or 0)
    out = {k: res.get(k) for k in ("lag_frames", "lag_ms", "corr", "corr_at_zero", "mouth_activity", "verdict", "message")}
    out.update(checked_at=now(), clip_id=cl["id"], offset_at_check=off, suggested_offset=off - lag if lag else off)
    d = get_scene(pid, s["id"])["data"]
    D().update("scenes", s["id"], {"data": {**d, "lipsync_auto": out}})
    touch(pid)
    return {**out, "message": out.get("message") or "Đã phân tích khẩu hình"}


def _export_face_box(pid: str, s: dict):
    """Vị trí mặt trong bản xuất 16:9 khi clip báo face_box (không có vùng cắt tùy chỉnh thì bằng tỷ lệ của clip)."""
    cl = D().get("clips", s["approved_clip_id"]) if s.get("approved_clip_id") else None
    fb = ((cl or {}).get("params") or {}).get("face_box_rel")
    if not fb or s["data"].get("crop"):
        return None
    w, h = float(cl.get("width") or 16), float(cl.get("height") or 9)
    if abs(w / h - 16 / 9) < 0.02:
        return fb
    # clip khác 16:9: khi xuất được cắt giữa theo chiều cao/rộng -> đổi tọa độ
    if w / h > 16 / 9:
        keep = (h * 16 / 9) / w
        return [(fb[0] - (1 - keep) / 2) / keep, fb[1], fb[2] / keep, fb[3]]
    keep = (w * 9 / 16) / h
    return [fb[0], (fb[1] - (1 - keep) / 2) / keep, fb[2], fb[3] / keep]


def request_lipsync_drift(pid: str, idem: str) -> dict:
    job, _ = get_manager().create(kind="lipsync_drift", idempotency_key=idem, project_id=pid, provider="local", paid=False,
                                  request={}, message="Đang kiểm tra lệch đầu / giữa / cuối bài")
    return job


def handle_lipsync_drift(ctx: JobContext) -> dict:
    """Lệch tích lũy: lấy cảnh hát ở đầu, giữa, cuối bài TRÊN BẢN MV CUỐI (nếu đã xuất) — đúng thứ khán giả xem —
    so với bản phối; chưa xuất thì so trên clip từng cảnh."""
    from . import lipsync_check
    job = ctx.job
    pid = job["project_id"]
    p = get_project(pid)
    fps = int(get_settings().get("export", "fps", default=24))
    sung = [s for s in alive_scenes(pid) if s["data"].get("section") == "hat" and s.get("approved_clip_id")
            and ((D().get("clips", s["approved_clip_id"]) or {}).get("params") or {}).get("lipsync")]
    if not sung:
        raise ProviderError("Chưa có cảnh hát nào đã chọn clip hát nhép.")
    picks = {"dau": sung[0], "giua": sung[len(sung) // 2], "cuoi": sung[-1]}
    final = D().one("exports", "project_id=? AND kind='final' ORDER BY created_at DESC", (pid,))
    tmpd = storage.project_dir(pid) / "cache" / "drift"
    tmpd.mkdir(parents=True, exist_ok=True)
    rows = []
    for k, (pos, s) in enumerate(picks.items()):
        ctx.progress(0.1 + 0.8 * k / 3, f"Đang kiểm tra cảnh {pos}")
        if final:
            seg = tmpd / f"{final['id']}_{s['id']}.mp4"
            if not seg.exists():
                render.run(["ffmpeg", "-y", "-v", "error", "-i", str(storage.abs_path(final["path"])), "-ss", f"{s['start']:.4f}",
                            "-t", f"{s['end'] - s['start']:.4f}", "-an", "-c:v", "libx264", "-preset", "ultrafast", str(seg)])
            res = lipsync_check.analyze_clip(seg, _lip_audio(pid), audio_start=s["start"], face_box=_export_face_box(pid, s))
            src = "ban_xuat"
        else:
            cl = D().get("clips", s["approved_clip_id"])
            off = int(s["data"].get("lipsync_offset_frames") or 0)
            res = lipsync_check.analyze_clip(storage.abs_path(cl["path"]), _lip_audio(pid), audio_start=s["start"] + off / fps,
                                             face_box=(cl.get("params") or {}).get("face_box_rel"))
            src = "clip"
        rows.append({"position": pos, "scene_id": s["id"], "start": s["start"], "source": src,
                     **{x: res.get(x) for x in ("lag_frames", "corr", "verdict", "message")}})
    good = [r["lag_frames"] for r in rows if r.get("verdict") in ("ok", "lech_deu") and r.get("lag_frames") is not None]
    drift = (max(good) - min(good)) if len(good) >= 2 else None
    out = {"checked_at": now(), "export_id": final["id"] if final else None, "rows": rows, "drift_frames": drift,
           "ok": drift is not None and drift < 2}
    update_project(pid, {"settings": {"lipsync_drift": out}})
    msg = (f"Lệch tích lũy đầu–cuối: {drift} khung" if drift is not None else "Không đủ cảnh đo được để tính lệch tích lũy")
    return {**out, "message": msg}


def trim_scene_to_clip(pid: str, sid: str) -> list[dict]:
    """Clip ngắn hơn cảnh: chỉnh điểm cắt cho cảnh kết thúc đúng lúc clip hết."""
    s = get_scene(pid, sid)
    if not s.get("approved_clip_id"):
        raise BadRequest("Cảnh chưa chọn clip.")
    cl = D().get("clips", s["approved_clip_id"])
    src_in = float((s["data"].get("fit") or {}).get("source_in") or 0)
    return set_cut(pid, sid, s["start"] + max(MIN_SCENE, cl["duration"] - src_in))


# =================================================================== kịch bản (AI hoặc mẫu)

def _segments_for(p: dict, scenes: list[dict]) -> list[dict]:
    lines = p["lyrics"].get("lines") or []
    out = []
    for i, s in enumerate(scenes):
        ls = lyr.lines_in(lines, s["start"], s["end"]) if p.get("audio") else []
        desc = s["data"].get("desc") or {}
        out.append({"scene_id": s["id"], "index": i, "start": s["start"], "end": s["end"], "label": s["label"],
                    "lyrics": " / ".join(l["text"] for l in ls), "current": desc.get("action", ""),
                    "section": s["data"].get("section") or (classify_section(p, s["start"], s["end"]) if p.get("audio") else "hat")})
    return out


def request_script(pid: str, kind: str, provider: str | None, idem: str, **params) -> dict:
    get_project(pid)
    prov = get_provider("script", provider)
    job, _ = get_manager().create(kind=f"script_{kind}", idempotency_key=idem, project_id=pid,
                                  scene_id=params.get("scene_id"), provider=prov.name, paid=prov.paid,
                                  request={"params": params, "provider_label": prov.label},
                                  cost_estimate=price("script", prov.name))
    return job


def handle_align_job(ctx: JobContext) -> dict:
    """Căn lời tới từng chữ bằng ElevenLabs forced alignment (dịch vụ tính phí)."""
    from . import karaoke as kar
    job = ctx.job
    pid = job["project_id"]
    p = get_project(pid)
    a = p.get("audio") or {}
    if not a:
        raise ProviderError("Cần nhạc để căn lời.")
    lines = [l for l in (p["lyrics"].get("lines") or [])]
    if not lines:
        raise ProviderError("Chưa có lời.")
    cfg = get_settings().section("video", "elevenlabs")
    ctx.mark_submitting()
    src = storage.abs_path(a.get("vocal_path") or a["path"])
    aligned = kar.align_elevenlabs(src, lines, cfg.get("base_url", "https://api.elevenlabs.io"), kar.el_key())
    D().update("projects", pid, {"lyrics": {**p["lyrics"], "lines": aligned}, "updated_at": now()})
    touch(pid)
    return {"message": f"Đã căn lời {sum(1 for l in aligned if l.get('words_manual'))}/{len(aligned)} câu tới từng chữ"}


def handle_script_job(ctx: JobContext) -> dict:
    job = ctx.job
    kind = job["kind"][len("script_"):]
    pid = job["project_id"]
    p = get_project(pid)
    prm = job["request"].get("params") or {}
    prov = get_provider("script", job["provider"])
    lines = p["lyrics"].get("lines") or []
    ctx.progress(0.05, f"Đang gọi {prov.label}")
    if kind == "story":
        opts = prov.story_options(p["brief"], lines, int(prm.get("n", 3)), prm.get("feedback", ""), seed=int(time.time()))
        for o in opts:
            o.pop("_usage", None)
            o["id"] = "st_" + uuid.uuid4().hex[:6]
            o["source"] = prov.name
        story = dict(p["story"])
        story["options"] = opts + [o for o in story.get("options", []) if o.get("source") == "user"]
        D().update("projects", pid, {"story": story})
        touch(pid)
        return {"count": len(opts), "message": f"Đã gợi ý {len(opts)} cách kể"}
    if kind == "translate":
        from . import assignments
        return assignments.handle_translate(ctx, prov)
    if kind == "arc":
        from . import look
        secs = look.sections(pid)
        if not secs:
            raise ProviderError("Chưa có cảnh. Hãy chia cảnh theo nhạc trước.")
        for sec in secs:
            sec["lyrics"] = " / ".join(l["text"] for l in lines if l.get("start") is not None and sec["start"] - 0.05 <= l["start"] < sec["end"])
        if hasattr(prov, "emotion_arc"):
            items = prov.emotion_arc(p["brief"], (p["story"] or {}).get("chosen") or {}, secs)
        else:
            items = look.arc_template(pid)
        look.save_arc(pid, items, prov.name, prov.label)
        return {"message": f"Đã gợi ý diễn biến cảm xúc cho {len(items)} đoạn"}
    if kind == "bible":
        chosen = (p["story"] or {}).get("chosen")
        if not chosen:
            raise ProviderError("Hãy chốt cách kể trước khi lập hồ sơ hình ảnh.")
        bible = prov.visual_bible(p["brief"], chosen, lines)
        bible.pop("_usage", None)
        D().update("projects", pid, {"bible": bible})
        touch(pid)
        return {"message": "Đã lập hồ sơ hình ảnh"}
    if kind == "scenes":
        scenes = alive_scenes(pid)
        if not scenes:
            raise ProviderError("Chưa có cảnh. Hãy chia cảnh theo nhạc hoặc tạo cảnh phác thảo trước.")
        ids = prm.get("scene_ids") or [s["id"] for s in scenes]
        done = set(((job.get("result") or {}).get("done")) or [])  # tiếp tục sau gián đoạn
        segs_all = _segments_for(p, scenes)
        segs = [s for s in segs_all if s["scene_id"] in ids and s["scene_id"] not in done]
        story = (p["story"] or {}).get("chosen") or {}
        from . import look
        arc = look.get_arc(p)["items"]
        if arc:  # diễn biến cảm xúc đã chốt -> phương án phải phục vụ đúng mạch
            story = {**story, "dien_bien_cam_xuc": arc}
        seg_by = {x["scene_id"]: x for x in segs_all}
        order = [x["scene_id"] for x in segs_all]

        def persist(chunk: dict):
            for sid, opts in chunk.items():
                if sid not in ids:
                    continue
                s = get_scene(pid, sid)
                data = dict(s["data"])
                i = order.index(sid) if sid in order else -1
                prev_desc = (get_scene(pid, order[i - 1])["data"].get("desc") or None) if i > 0 else None
                look.enrich_options(p, seg_by.get(sid) or {}, opts, prev_desc)
                for o in opts:
                    o["id"] = "op_" + uuid.uuid4().hex[:6]
                    o["source"] = prov.name
                keep = [o for o in data.get("options") or [] if o.get("source") == "user" or o.get("id") == data.get("chosen_option_id")]
                data["options"] = keep + opts
                D().update("scenes", sid, {"data": data, "updated_at": now()})
                done.add(sid)
            ctx.checkpoint({"done": sorted(done)})
            touch(pid)

        kw = dict(n=int(prm.get("n", 3)), feedback=prm.get("feedback", ""), seed=int(time.time()), all_segments=segs_all)
        if project_mode(p) == "singer":
            p = {**p, "brief": {**p["brief"], "_mode": "singer", "_singer": singer_info(p).get("name") or "ca sĩ",
                                "_lipsync": clip_workflow()}}
        if hasattr(prov, "chunk"):
            kw["progress"] = ctx.progress
            kw["on_chunk"] = persist
            prov.scene_options(p["brief"], story, p["bible"] or {}, segs, **kw)
        elif segs:
            persist(prov.scene_options(p["brief"], story, p["bible"] or {}, segs, **kw))
        return {"count": len(done), "done": sorted(done), "message": f"Đã gợi ý phương án cho {len(done)} cảnh"}
    if kind == "image_prompt":
        sid = prm["scene_id"]
        s = get_scene(pid, sid)
        if not hasattr(prov, "image_prompt"):
            compose_prompt_now(pid, sid)
            return {"message": "Đã ghép prompt từ mô tả (không dùng AI)"}
        text = prov.image_prompt(p["bible"] or {}, s["data"].get("desc") or {}, p["brief"])
        data = dict(get_scene(pid, sid)["data"])
        data.update({"image_prompt": text, "image_prompt_auto": True, "prompt_stale": False})
        D().update("scenes", sid, {"data": data, "updated_at": now()})
        return {"message": "Đã viết lại prompt ảnh"}
    raise ProviderError(f"Loại tác vụ kịch bản không hỗ trợ: {kind}")


def choose_story(pid: str, option_id: str | None, custom: dict | None) -> dict:
    p = get_project(pid)
    story = dict(p["story"])
    if custom is not None:
        opt = {"id": "st_" + uuid.uuid4().hex[:6], "source": "user", **custom}
        story["options"] = (story.get("options") or []) + [opt]
    else:
        opt = next((o for o in story.get("options") or [] if o["id"] == option_id), None)
        if not opt:
            raise NotFound("Không tìm thấy cách kể")
    story["chosen"] = {k: v for k, v in opt.items()}
    story["chosen_id"] = opt["id"]
    D().update("projects", pid, {"story": story, "updated_at": now()})
    touch(pid)
    return get_project(pid)


# =================================================================== xuất MV

ASPECTS = {"16:9": (16, 9), "9:16": (9, 16), "1:1": (1, 1)}


def _export_cfg(kind: str, aspect: str = "16:9") -> dict:
    e = get_settings().get("export")
    if kind == "draft":
        cfg = {"width": e["draft_width"], "height": e["draft_height"], "fps": e["fps"], "crf": e["draft_crf"],
               "preset": e["draft_preset"], "audio_bitrate": "128k"}
    else:
        cfg = {"width": e["width"], "height": e["height"], "fps": e["fps"], "crf": e["crf"], "preset": e["preset"],
               "audio_bitrate": e["audio_bitrate"]}
    long_side = max(cfg["width"], cfg["height"])
    short_side = min(cfg["width"], cfg["height"])
    if aspect == "9:16":
        cfg["width"], cfg["height"] = short_side, long_side
    elif aspect == "1:1":
        cfg["width"] = cfg["height"] = short_side
    return cfg


def _crop_for(data: dict, aspect: str) -> dict | None:
    if aspect == "16:9":
        return data.get("crop")
    return (data.get("crops") or {}).get(aspect)


def build_export_plan(pid: str, kind: str, aspect: str = "16:9") -> tuple[list[render.SegmentSpec], list[dict], list[dict], dict]:
    if aspect not in ASPECTS:
        raise BadRequest("Tỷ lệ khung không hỗ trợ")
    p = get_project(pid)
    cfg = _export_cfg(kind, aspect)
    scenes = alive_scenes(pid)
    if not scenes:
        raise BadRequest("Chưa có cảnh nào.")
    dur = _duration(p) or scenes[-1]["end"]
    fr = render.frame_plan([(s["start"], s["end"]) for s in scenes], dur, cfg["fps"])
    lines = p["lyrics"].get("lines") or []
    specs, snapshot, rows, warnings = [], [], [], []
    for i, (s, (f0, f1)) in enumerate(zip(scenes, fr), 1):
        n = f1 - f0
        data = s["data"]
        clip = D().get("clips", s["approved_clip_id"]) if s.get("approved_clip_id") else None
        im = D().get("images", s["approved_image_id"]) if s.get("approved_image_id") else None
        if not im:
            im = D().one("images", "scene_id=? ORDER BY version DESC", (s["id"],))
            if im:
                warnings.append(f"Cảnh {i:02d} chưa duyệt ảnh — dùng ảnh mới nhất v{im['version']}")
        fit = data.get("fit") or {}
        entry = {"index": i, "scene_id": s["id"], "frames": n, "start_frame": f0, "end_frame": f1,
                 "image_id": im["id"] if im else None, "image_version": im["version"] if im else None,
                 "clip_id": None, "clip_version": None, "kind": "black"}
        # 1.5: app chỉ ý tưởng + ảnh -> bộ Premiere luôn dựng bằng ảnh đã duyệt (clip cũ của dự án 1.4 không dùng)
        use_clip = kind == "final" and clip_workflow() and clip is not None and not data.get("hold_still")
        if use_clip:
            if im and clip.get("image_id") and clip["image_id"] != s.get("approved_image_id"):
                warnings.append(f"Cảnh {i:02d}: clip v{clip['version']} thuộc ảnh trước")
            chain = [c for c in (data.get("clip_chain") or []) if c] or [clip["id"]]
            if chain[-1] != clip["id"]:
                chain = [clip["id"]]
            crop = _crop_for(data, aspect)
            if len(chain) > 1:
                pieces = [storage.abs_path(D().get("clips", c)["path"]) for c in chain]
                spec = render.SegmentSpec("chain", n, None, crop, float(fit.get("source_in") or 0), "freeze",
                                          meta={"scene_id": s["id"]}, pieces=pieces)
                avail = chain_seconds(chain, spec.source_in)
                entry["chain"] = chain
            elif (clip.get("params") or {}).get("lipsync"):
                # hát nhép: clip bắt đầu ĐÚNG mốc đầu cảnh trên bản phối, phát 1x; chỉ dịch theo số khung người dựng chọn
                off = int(data.get("lipsync_offset_frames") or 0)
                spec = render.SegmentSpec("clip", n, storage.abs_path(clip["path"]), crop, max(0.0, -off / cfg["fps"]),
                                          "freeze", meta={"scene_id": s["id"]}, pre_pad=max(0, off))
                avail = max(0.0, clip["duration"] - spec.source_in) + spec.pre_pad / cfg["fps"]
                entry["lipsync"] = {"offset_frames": off, "take": ((clip.get("params") or {}).get("lipsync_take") or {}).get("take")}
            else:
                spec = render.SegmentSpec("clip", n, storage.abs_path(clip["path"]), crop,
                                          float(fit.get("source_in") or 0), fit.get("mode", "freeze"),
                                          meta={"scene_id": s["id"]})
                avail = max(0.0, clip["duration"] - spec.source_in)
            entry.update(kind="clip", clip_id=clip["id"], clip_version=clip["version"],
                         source_in=spec.source_in, fit=spec.fit)
            if avail < n / cfg["fps"] - 1e-3:
                entry["fit_note"] = "làm chậm" if spec.fit == "slow" else f"giữ khung cuối {n / cfg['fps'] - avail:.2f}s"
                if entry.get("lipsync"):
                    warnings.append(f"Cảnh {i:02d}: clip hát nhép ngắn hơn cảnh {n / cfg['fps'] - avail:.2f}s — tạo lại "
                                    "hoặc tách cảnh ở điểm nghỉ (nút 'Tách ở điểm nghỉ')")
        elif im:
            motion = data.get("still_motion", "none") if kind == "final" else "none"
            spec = render.SegmentSpec("image", n, storage.abs_path(im["path"]), _crop_for(data, aspect), still_motion=motion,
                                      meta={"scene_id": s["id"]})
            entry.update(kind="image")
        else:
            spec = render.SegmentSpec("black", n, meta={"scene_id": s["id"]})
            warnings.append(f"Cảnh {i:02d} chưa có ảnh — để màn đen")
        fade_frames = int(round(float(get_settings().get("export", "fade_seconds", default=0.5)) * cfg["fps"]))
        nxt = scenes[i]["data"] if i < len(scenes) else {}
        if data.get("transition_in") == "fade":
            spec.fade_in = min(fade_frames, n // 2)
        if data.get("transition_out") == "fade" or nxt.get("transition_in") == "fade":
            spec.fade_out = min(fade_frames, n // 2)
        entry["fade"] = [spec.fade_in, spec.fade_out]
        specs.append(spec)
        snapshot.append(entry)
        tl_in, tl_out = f0 / cfg["fps"], f1 / cfg["fps"]
        ls = lyr.lines_in(lines, s["start"], s["end"])
        row = {"index": i, "scene_id": s["id"], "label": s["label"], "kind": entry["kind"] if entry["kind"] != "black" else "none",
               "path": storage.abs_path(clip["path"] if entry["kind"] == "clip" else im["path"]) if entry["kind"] != "black" else None,
               "source_in": 0.0, "source_out": tl_out - tl_in, "tl_in": tl_in, "tl_out": tl_out,
               "fit": entry.get("fit_note", ""), "lyrics": " / ".join(l["text"] for l in ls)}
        if entry["kind"] == "clip":
            row["source_in"] = entry["source_in"]
            row["source_out"] = min(clip["duration"], entry["source_in"] + (tl_out - tl_in))
            if entry.get("lipsync"):
                row["lipsync_offset"] = entry["lipsync"]["offset_frames"]
                row["pre_pad"] = max(0, entry["lipsync"]["offset_frames"])
        rows.append(row)
    return specs, snapshot, rows, {"cfg": cfg, "duration": dur, "warnings": warnings, "aspect": aspect}


def request_export(pid: str, kind: str, idem: str, aspect: str = "16:9", karaoke: bool | None = None,
                   temp_ack: list[str] | None = None, by: str | None = None) -> dict:
    if kind not in ("draft", "final", "premiere"):
        raise BadRequest("Loại xuất không hợp lệ")
    if kind == "final" and not clip_workflow():
        raise BadRequest("App không xuất MV hoàn chỉnh nữa: xuất bản xem thử (ảnh tĩnh) hoặc bộ Premiere để dựng MV. "
                         "Quản trị bật lại cách làm cũ bằng [app] clip_workflow = true trong config.toml.")
    if aspect not in ASPECTS:
        raise BadRequest("Tỷ lệ khung không hỗ trợ")
    p = get_project(pid)
    if karaoke is None:
        karaoke = bool(((p.get("settings") or {}).get("karaoke") or {}).get("enabled"))
    req = {"kind": kind, "aspect": aspect, "karaoke": karaoke}
    if temp_ack is not None:
        req["temp_ack"] = {"scenes": list(temp_ack), "by": by, "at": now()}
    job, _ = get_manager().create(kind="export", idempotency_key=idem, project_id=pid, provider="ffmpeg",
                                  request=req, message="Đang chờ dựng")
    return job


def karaoke_files(p: dict, width: int, height: int) -> tuple[str, str]:
    from . import karaoke as kar
    lines = kar.ensure_words([dict(l) for l in (p["lyrics"].get("lines") or [])])
    style = ((p.get("settings") or {}).get("karaoke") or {})
    return kar.build_ass(lines, width, height, style, _duration(p)), kar.build_srt(lines)


def handle_export_job(ctx: JobContext) -> dict:
    job = ctx.job
    pid = job["project_id"]
    kind = job["request"]["kind"]
    p = get_project(pid)
    pdir = storage.project_dir(pid)
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    slug = storage.slugify(p["name"])
    audio_path = storage.abs_path((p.get("audio") or {}).get("path"))
    eid = new_id("ex")
    aspect = job["request"].get("aspect", "16:9")
    karaoke = bool(job["request"].get("karaoke"))
    asp_tag = {"16:9": "", "9:16": "_doc", "1:1": "_vuong"}[aspect]
    if kind == "premiere":
        specs, snapshot, rows, meta = build_export_plan(pid, "final", aspect)
        ctx.progress(0.2, "Đang gom media cho Premiere")
        out_dir = pdir / "exports" / f"{slug}_premiere{asp_tag}_{stamp}"
        out_dir.mkdir(parents=True, exist_ok=True)
        if p["lyrics"].get("lines"):
            ass, srt = karaoke_files(p, meta["cfg"]["width"], meta["cfg"]["height"])
            (out_dir / "loi_karaoke.ass").write_text(ass, encoding="utf-8")
            (out_dir / "loi_bai_hat.srt").write_text(srt, encoding="utf-8")
        from . import flow_pack
        flow_pack.write_motion_notes(pid, out_dir)  # ảnh gốc + chỉ dẫn chuyển động để nhân viên tự làm trong Premiere
        zpath = render.premiere_package(rows, audio_path, out_dir, meta["cfg"]["fps"], p["name"])
        D().insert("exports", {"id": eid, "project_id": pid, "kind": kind, "path": storage.rel(zpath), "status": "ok",
                               "report": {"folder": storage.rel(out_dir), "files": sorted(x.name for x in out_dir.iterdir()),
                                          "warnings": meta["warnings"]},
                               "snapshot": snapshot, "job_id": job["id"], "created_at": now()})
        return {"export_id": eid, "message": "Đã xuất bộ dựng Premiere"}
    specs, snapshot, rows, meta = build_export_plan(pid, kind, aspect)
    out = pdir / "exports" / f"{slug}_{'nhap' if kind == 'draft' else 'mv'}{asp_tag}{'_karaoke' if karaoke else ''}_{stamp}.mp4"
    ass = None
    if p["lyrics"].get("lines"):
        ass_text, srt = karaoke_files(p, meta["cfg"]["width"], meta["cfg"]["height"])
        out.with_suffix(".srt").write_text(srt, encoding="utf-8")  # phụ đề cho YouTube
        if karaoke:
            ass = ass_text
            out.with_suffix(".ass").write_text(ass_text, encoding="utf-8")
    timing = render.export_video(specs, audio_path, out, pdir / "cache" / "segments", meta["cfg"],
                                 progress=lambda pr, m: ctx.progress(pr, m), title=p["name"], subtitles_ass=ass)
    report = render.verify_export(out, (p.get("audio") or {}).get("duration") if audio_path else None, meta["cfg"])
    scenes_now = {x["id"]: x for x in alive_scenes(pid)}
    temp = [r["scene_id"] for r in snapshot if r["kind"] == "image"
            and not ((scenes_now.get(r["scene_id"]) or {}).get("data") or {}).get("hold_still")]
    report.update({"timing": timing, "warnings": meta["warnings"], "size_mb": round(out.stat().st_size / 1e6, 2),
                   "aspect": aspect, "karaoke": karaoke,
                   "temp_stills": temp if kind == "final" else [], "temp_ack": job["request"].get("temp_ack"),
                   "counts": {"clip": sum(1 for r in snapshot if r["kind"] == "clip"),
                              "still": sum(1 for r in snapshot if r["kind"] == "image"), "temp": len(temp)},
                   "srt": storage.rel(out.with_suffix(".srt")) if out.with_suffix(".srt").exists() else None})
    D().insert("exports", {"id": eid, "project_id": pid, "kind": kind, "path": storage.rel(out),
                           "status": "ok" if report["ok"] else "warning", "report": report, "snapshot": snapshot,
                           "job_id": job["id"], "created_at": now()})
    return {"export_id": eid, "ok": report["ok"],
            "message": f"Đã xuất {'bản nháp' if kind == 'draft' else 'MV'} ({timing['seconds_total']}s, dựng lại {timing['rendered']}/{timing['segments']} đoạn)"}


# =================================================================== trạng thái đầy đủ cho giao diện

def _image_out(im: dict, approved_id: str | None) -> dict:
    return {"id": im["id"], "version": im["version"], "url": storage.media_url(im["path"]),
            "thumb": storage.media_url(_thumb_rel(im)), "source": im["source"], "provider": im.get("provider"),
            "model": im.get("model"), "prompt": im.get("prompt"), "seed": im.get("seed"), "refs": im.get("refs"),
            "cost": im.get("cost"), "created_at": im["created_at"], "note": im.get("note"),
            "width": im.get("width"), "height": im.get("height"), "approved": im["id"] == approved_id,
            "job_id": im.get("job_id"), "params": im.get("params")}


def _clip_out(cl: dict, scene: dict, img_versions: dict) -> dict:
    return {"id": cl["id"], "version": cl["version"], "url": storage.media_url(cl["path"]),
            "poster": storage.media_url(cl["path"].rsplit("/", 1)[0] + f"/thumbs/{cl['id']}.jpg"),
            "image_id": cl.get("image_id"), "image_version": img_versions.get(cl.get("image_id")),
            "from_current_image": cl.get("image_id") == scene.get("approved_image_id"),
            "duration": cl.get("duration"), "width": cl.get("width"), "height": cl.get("height"), "fps": cl.get("fps"),
            "has_audio": bool(cl.get("has_audio")), "source": cl["source"], "provider": cl.get("provider"),
            "model": cl.get("model"), "motion_prompt": cl.get("motion_prompt"), "motion": cl.get("motion"),
            "seed": cl.get("seed"), "cost": cl.get("cost"), "created_at": cl["created_at"],
            "approved": cl["id"] == scene.get("approved_clip_id"), "job_id": cl.get("job_id"), "params": cl.get("params")}


def project_state(pid: str) -> dict:
    p = get_project(pid)
    scenes = alive_scenes(pid)
    images = D().all("images", "project_id=?", (pid,), order="version DESC")
    clips = D().all("clips", "project_id=?", (pid,), order="version DESC")
    img_versions = {im["id"]: im["version"] for im in images}
    from . import karaoke as kar
    lines = kar.ensure_words([dict(l) for l in (p["lyrics"].get("lines") or [])])
    p = {**p, "lyrics": {**p["lyrics"], "lines": lines}}
    out_scenes = []
    from . import look as look_mod
    for i, s in enumerate(scenes, 1):
        ims = [_image_out(im, s.get("approved_image_id")) for im in images if im["scene_id"] == s["id"]]
        cls = [_clip_out(c, s, img_versions) for c in clips if c["scene_id"] == s["id"]]
        approved_img = next((x for x in ims if x["approved"]), None)
        current_img = approved_img or (ims[0] if ims else None)
        approved_clip = next((x for x in cls if x["approved"]), None)
        out_scenes.append({
            "id": s["id"], "index": i, "number": f"{i:02d}", "start": s["start"], "end": s["end"],
            "duration": round(s["end"] - s["start"], 3), "label": s["label"], "data": s["data"],
            "approved_image_id": s.get("approved_image_id"), "approved_clip_id": s.get("approved_clip_id"),
            "image_locked": bool(s.get("image_locked")),
            "lyrics": lyr.lines_in(lines, s["start"], s["end"]) if p.get("audio") else [],
            "images": ims, "clips": cls, "current_image": current_img, "approved_clip": approved_clip,
            "has_singer": look_mod.has_singer(p, s),
        })
    refs = [{**r, "url": storage.media_url(r["path"])} for r in D().all("refs", "project_id=?", (pid,), order="created_at")]
    exports = [{**e, "url": storage.media_url(e["path"])} for e in
               D().all("exports", "project_id=?", (pid,), order="created_at DESC")]
    jobs = D().all("jobs", "project_id=?", (pid,), order="created_at DESC LIMIT 80")
    try:
        comments = D().all("comments", "project_id=?", (pid,), order="created_at")
    except Exception:  # noqa: BLE001 (bảng chưa tạo trong công cụ dòng lệnh)
        comments = []
    from . import review as review_mod
    review = review_mod.review_status(pid, p, scenes)
    audio = p.get("audio")
    if audio:
        audio = {**audio, "url": storage.media_url(audio["path"])}
    return {"project": {**{k: p[k] for k in ("id", "name", "brief", "lyrics", "story", "bible", "settings",
                                            "created_at", "updated_at", "rev")}, "audio": audio},
            "scenes": out_scenes, "refs": refs, "exports": exports, "jobs": jobs, "comments": comments,
            "review": review, "budget": budget_status(pid)}

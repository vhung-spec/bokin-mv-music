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

import json
import random
import re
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


def D():
    return get_db()


# =================================================================== dự án

def create_project(name: str, brief: dict | None = None) -> dict:
    pid = new_id("pj")
    storage.project_dir(pid)
    b = {"title": name, "idea": "", "genre": "Bolero", "mv_type": "Kể chuyện", "setting": "", "region": "",
         "era": "", "visual_style": "Điện ảnh chân thực, màu phim ấm", "notes": ""}
    b.update({k: v for k, v in (brief or {}).items() if v is not None})
    D().insert("projects", {"id": pid, "name": name or b.get("title") or "MV mới", "brief": b, "audio": None,
                            "lyrics": {"lines": [], "format": None, "raw": ""}, "story": {"options": [], "chosen": None},
                            "bible": {}, "settings": {"fps": 24}, "created_at": now(), "updated_at": now()})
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
    if vals:
        vals["updated_at"] = now()
        D().update("projects", pid, vals)
        touch(pid)
    return get_project(pid)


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


def segment_song(pid: str, count: int | None = None, replace: bool = True) -> list[dict]:
    """Gợi ý chia bài thành cảnh theo lời + nhịp. replace=True thay toàn bộ cảnh hiện có."""
    p = get_project(pid)
    dur = _duration(p)
    if not dur:
        raise BadRequest("Cần tải nhạc trước khi chia cảnh theo nhạc.")
    segs = segmentation.suggest_boundaries(dur, p["lyrics"].get("lines") or [], audio_analysis(pid), count)
    with D().transaction():
        if replace:
            D().conn.execute("UPDATE scenes SET deleted=1, updated_at=? WHERE project_id=? AND deleted=0", (now(), pid))
    for i, sg in enumerate(segs):
        _new_scene(pid, i, sg["start"], sg["end"], sg["label"])
    touch(pid)
    return alive_scenes(pid)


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
              "transition_in", "transition_out", "lipsync"):
        if k in dp:
            data[k] = dp[k]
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
                                                  "link_prev", "link_next", "mood")}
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

def budget_status(pid: str) -> dict:
    p = get_project(pid)
    budget = (p.get("settings") or {}).get("budget")
    spent = 0.0
    for j in D().all("jobs", "project_id=?", (pid,)):
        if j["status"] == "cancelled" and not j.get("provider_job_id"):
            continue
        spent += float(j.get("cost_estimate") or 0)
    return {"budget": float(budget) if budget not in (None, "") else None, "spent": round(spent, 4),
            "currency": get_settings().get("pricing", "currency"),
            "remaining": round(float(budget) - spent, 4) if budget not in (None, "") else None}


def check_budget(pid: str, extra: float) -> None:
    if not extra:
        return
    b = budget_status(pid)
    if b["budget"] is not None and b["spent"] + extra > b["budget"] + 1e-9:
        raise BadRequest(f"Vượt ngân sách dự án: đã dùng {b['spent']:.2f} {b['currency']}, yêu cầu này ~{extra:.2f}, "
                         f"ngân sách {b['budget']:.2f}. Quản trị có thể nâng ngân sách ở bước 7.")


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


def approve_image(pid: str, sid: str, iid: str) -> dict:
    s = get_scene(pid, sid)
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
    D().update("scenes", sid, vals)
    touch(pid)
    return get_scene(pid, sid)


def unlock_image(pid: str, sid: str) -> dict:
    get_scene(pid, sid)
    D().update("scenes", sid, {"image_locked": 0, "updated_at": now()})
    return get_scene(pid, sid)


def add_ref(pid: str, src: Path, filename: str, entity_type: str, entity_key: str, label: str = "") -> dict:
    get_project(pid)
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
        D().delete("refs", rid)
        touch(pid)


def _auto_refs(p: dict, scene: dict) -> list[dict]:
    """Chọn ảnh tham chiếu theo nhân vật / địa điểm có trong mô tả cảnh."""
    refs = D().all("refs", "project_id=?", (p["id"],), order="created_at")
    ids = scene["data"].get("ref_ids")
    if ids is not None:
        return [r for r in refs if r["id"] in ids]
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
    return text or prompts.compose_image_prompt(s["data"].get("desc") or {}, p["bible"] or {}, p["brief"])


def scene_refs(p: dict, s: dict, ref_ids: list[str] | None = None) -> list[dict]:
    if ref_ids is not None:
        return [r for r in D().all("refs", "project_id=?", (p["id"],)) if r["id"] in ref_ids]
    return _auto_refs(p, s)


MANUAL_MSG = "Dịch vụ Google Flow làm thủ công: mở Bảng Google Flow để tạo trong Flow rồi nhập kết quả về."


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
    base_seed = seed if seed is not None else random.randint(1, 2**31 - 1)
    for k in range(max(1, min(int(count), 8))):
        req = {"scene_id": sid, "prompt": text, "negative_prompt": data.get("negative_prompt") or "",
               "seed": base_seed + k, "ref_ids": [r["id"] for r in refs_used],
               "ref_paths": [r["path"] for r in refs_used], "scene_text": data.get("desc") or {},
               "provider_label": prov.label}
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
                            scene_text=r.get("scene_text") or {})

    prov, res = _media_job(ctx, "image", build, out, float(prov_timeout("image", job["provider"])))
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
    tmp = src.with_suffix(ext)
    src.rename(tmp)
    if origin == "flow":
        from . import flow_pack
        rec = add_clip_record(pid, sid, tmp, "ai", image_id, provider="google_flow", model="Google Flow (credit gói)",
                              motion_prompt=flow_pack.flow_prompt(s), motion=dict(s["data"].get("motion") or {}),
                              params={"file": filename})
    else:
        rec = add_clip_record(pid, sid, tmp, "upload", image_id, motion_prompt=f"Tải lên: {filename}")
    touch(pid)
    return rec


def approve_clip(pid: str, sid: str, cid: str | None) -> dict:
    s = get_scene(pid, sid)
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


def _audio_slice(pid: str, start: float, end: float) -> str | None:
    """Cắt đúng đoạn nhạc của cảnh (ưu tiên giọng hát tách sẵn) để gửi cho model hát nhép."""
    p = get_project(pid)
    a = p.get("audio") or {}
    src = storage.abs_path(a.get("vocal_path") or a.get("path"))
    if not src:
        return None
    out = storage.project_dir(pid) / "cache" / "audio_slices" / f"{'vocal' if a.get('vocal_path') else 'mix'}_{start:.3f}_{end:.3f}.wav"
    out.parent.mkdir(parents=True, exist_ok=True)
    if not out.exists():
        render.run(["ffmpeg", "-y", "-v", "error", "-ss", f"{start:.3f}", "-t", f"{end - start:.3f}", "-i", str(src),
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
        total_sec += gen * variants
    info = prov.info()
    return {"provider": prov.name, "provider_label": prov.label, "paid": prov.paid, "is_ai": prov.is_ai,
            "available": info["available"], "status": info["status"], "scenes": len(rows),
            "clips": len(rows) * variants, "seconds_total": round(total_sec, 2), "unit_price": unit,
            "currency": get_settings().get("pricing", "currency"), "cost_total": round(total_sec * unit, 4),
            "rows": rows, "missing_image": missing, "budget": budget_status(pid)}


def request_motion(pid: str, scene_ids: list[str], provider: str | None, variants: int, idem: str) -> list[dict]:
    p = get_project(pid)
    prov = get_provider("video", provider)
    if prov.manual:
        raise BadRequest(MANUAL_MSG)
    plan = motion_plan(pid, scene_ids, provider, variants)
    if plan["missing_image"]:
        raise BadRequest("Các cảnh chưa duyệt ảnh: " + ", ".join(plan["missing_image"]))
    check_budget(pid, plan["cost_total"])
    jobs = []
    for row in plan["rows"]:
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
                req["audio_path"] = _audio_slice(pid, s["start"], s["end"])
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
        return VideoRequest(image_path=storage.abs_path(r["image_path"]), prompt=r["prompt"], duration=float(r["duration"]),
                            seed=r.get("seed"), motion=r.get("motion") or {},
                            negative_prompt="text, watermark, morphing face, extra limbs, flicker",
                            lipsync=bool(r.get("lipsync")), audio_path=storage.abs_path(r.get("audio_path")))

    prov, res = _media_job(ctx, "video", build, out, float(prov_timeout("video", job["provider"])))
    # gắn vào ĐÚNG ảnh đầu vào lúc gửi (r['image_id']), không phải ảnh hiện tại của cảnh
    rec = add_clip_record(pid, r["scene_id"], res.path, "ai" if prov.is_ai else "local", r["image_id"],
                          provider=prov.name, model=res.model, motion_prompt=r["prompt"], motion=r.get("motion") or {},
                          seed=res.seed if res.seed is not None else r.get("seed"),
                          params={**res.params, "requested_duration": r["duration"], "lipsync": bool(r.get("lipsync")),
                                  **({"parent_clip_id": r["parent_clip_id"]} if r.get("parent_clip_id") else {})},
                          cost=job.get("cost_estimate"),
                          job_id=job["id"])
    touch(pid)
    return {"clip_id": rec["id"], "version": rec["version"], "image_id": r["image_id"], "cost": job.get("cost_estimate"),
            "message": f"Đã tạo clip v{rec['version']} (từ ảnh v{r.get('image_version')})"}


def request_extension(pid: str, sid: str, cid: str, provider: str | None, idem: str) -> dict:
    """Clip ngắn hơn cảnh: tạo clip NỐI TIẾP từ khung cuối của clip (giữ liền mạch hành động)."""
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
                    "lyrics": " / ".join(l["text"] for l in ls), "current": desc.get("action", "")})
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

        def persist(chunk: dict):
            for sid, opts in chunk.items():
                if sid not in ids:
                    continue
                s = get_scene(pid, sid)
                data = dict(s["data"])
                for o in opts:
                    o["id"] = "op_" + uuid.uuid4().hex[:6]
                    o["source"] = prov.name
                keep = [o for o in data.get("options") or [] if o.get("source") == "user" or o.get("id") == data.get("chosen_option_id")]
                data["options"] = keep + opts
                D().update("scenes", sid, {"data": data, "updated_at": now()})
                done.add(sid)
            D().update("jobs", job["id"], {"result": {"done": sorted(done)}})
            touch(pid)

        kw = dict(n=int(prm.get("n", 3)), feedback=prm.get("feedback", ""), seed=int(time.time()), all_segments=segs_all)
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
        use_clip = kind == "final" and clip is not None and not data.get("hold_still")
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
            else:
                spec = render.SegmentSpec("clip", n, storage.abs_path(clip["path"]), crop,
                                          float(fit.get("source_in") or 0), fit.get("mode", "freeze"),
                                          meta={"scene_id": s["id"]})
                avail = max(0.0, clip["duration"] - spec.source_in)
            entry.update(kind="clip", clip_id=clip["id"], clip_version=clip["version"],
                         source_in=spec.source_in, fit=spec.fit)
            if avail < n / cfg["fps"] - 1e-3:
                entry["fit_note"] = "làm chậm" if spec.fit == "slow" else f"giữ khung cuối {n / cfg['fps'] - avail:.2f}s"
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
        rows.append(row)
    return specs, snapshot, rows, {"cfg": cfg, "duration": dur, "warnings": warnings, "aspect": aspect}


def request_export(pid: str, kind: str, idem: str, aspect: str = "16:9", karaoke: bool | None = None) -> dict:
    if kind not in ("draft", "final", "premiere"):
        raise BadRequest("Loại xuất không hợp lệ")
    if aspect not in ASPECTS:
        raise BadRequest("Tỷ lệ khung không hỗ trợ")
    p = get_project(pid)
    if karaoke is None:
        karaoke = bool(((p.get("settings") or {}).get("karaoke") or {}).get("enabled"))
    job, _ = get_manager().create(kind="export", idempotency_key=idem, project_id=pid, provider="ffmpeg",
                                  request={"kind": kind, "aspect": aspect, "karaoke": karaoke}, message="Đang chờ dựng")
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
    report.update({"timing": timing, "warnings": meta["warnings"], "size_mb": round(out.stat().st_size / 1e6, 2),
                   "aspect": aspect, "karaoke": karaoke,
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
        })
    refs = [{**r, "url": storage.media_url(r["path"])} for r in D().all("refs", "project_id=?", (pid,), order="created_at")]
    exports = [{**e, "url": storage.media_url(e["path"])} for e in
               D().all("exports", "project_id=?", (pid,), order="created_at DESC")]
    jobs = D().all("jobs", "project_id=?", (pid,), order="created_at DESC LIMIT 80")
    try:
        comments = D().all("comments", "project_id=?", (pid,), order="created_at")
    except Exception:  # noqa: BLE001 (bảng chưa tạo trong công cụ dòng lệnh)
        comments = []
    audio = p.get("audio")
    if audio:
        audio = {**audio, "url": storage.media_url(audio["path"])}
    return {"project": {**{k: p[k] for k in ("id", "name", "brief", "lyrics", "story", "bible", "settings",
                                            "created_at", "updated_at", "rev")}, "audio": audio},
            "scenes": out_scenes, "refs": refs, "exports": exports, "jobs": jobs, "comments": comments,
            "budget": budget_status(pid)}

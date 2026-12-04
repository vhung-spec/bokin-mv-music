"""Chụp "dấu vân tay" một dự án để so trước / sau nâng cấp, chỉnh sửa, đóng gói rồi mở lại.

Đọc thẳng CSDL SQLite (không cần app chạy, không ghi gì). Ghi ra JSON gồm:
  - ID cảnh theo thứ tự, mốc đầu/cuối, khung cắt (24 fps), ảnh/clip đang chọn (id + phiên bản)
  - lịch sử ảnh/clip của từng cảnh (id + phiên bản + nguồn)
  - SHA-256 tệp nhạc gốc (và stem giọng nếu có)

Dùng:
  python tools/project_fingerprint.py snapshot --db data/bokin.db --data data --project pj_xxx > truoc.json
  python tools/project_fingerprint.py diff truoc.json sau.json
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sqlite3
import sys
from pathlib import Path

FPS = 24


def sha256(p: Path) -> str | None:
    if not p.is_file():
        return None
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def snapshot(db: Path, data: Path, pid: str) -> dict:
    con = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    con.row_factory = sqlite3.Row
    p = con.execute("SELECT * FROM projects WHERE id=?", (pid,)).fetchone()
    if not p:
        raise SystemExit(f"Không thấy dự án {pid}")
    audio = json.loads(p["audio"] or "null") or {}
    scenes = con.execute("SELECT * FROM scenes WHERE project_id=? AND deleted=0 ORDER BY position", (pid,)).fetchall()
    images = con.execute("SELECT id, scene_id, version, source FROM images WHERE project_id=? ORDER BY version", (pid,)).fetchall()
    clips = con.execute("SELECT id, scene_id, version, source FROM clips WHERE project_id=? ORDER BY version", (pid,)).fetchall()
    ver = {r["id"]: r["version"] for r in images}
    cver = {r["id"]: r["version"] for r in clips}
    out = []
    for i, s in enumerate(scenes, 1):
        out.append({
            "n": i, "id": s["id"], "start": round(s["start"], 3), "end": round(s["end"], 3),
            "frames": [int(round(s["start"] * FPS)), int(round(s["end"] * FPS))],
            "image": [s["approved_image_id"], ver.get(s["approved_image_id"])],
            "clip": [s["approved_clip_id"], cver.get(s["approved_clip_id"])],
            "images": [[r["id"], r["version"], r["source"]] for r in images if r["scene_id"] == s["id"]],
            "clips": [[r["id"], r["version"], r["source"]] for r in clips if r["scene_id"] == s["id"]],
        })
    return {"project": pid, "name": p["name"], "scenes": out,
            "audio": {"file": audio.get("filename"), "duration": audio.get("duration"),
                      "sha256": sha256(data / audio["path"]) if audio.get("path") else None,
                      "vocal_sha256": sha256(data / audio["vocal_path"]) if audio.get("vocal_path") else None}}


def diff(a: dict, b: dict) -> list[str]:
    msgs = []
    if a["audio"] != b["audio"]:
        msgs.append(f"Nhạc khác: {a['audio']} -> {b['audio']}")
    ia, ib = [s["id"] for s in a["scenes"]], [s["id"] for s in b["scenes"]]
    if ia != ib:
        msgs.append(f"Thứ tự / ID cảnh khác: thêm {sorted(set(ib) - set(ia))}, mất {sorted(set(ia) - set(ib))}")
    sb = {s["id"]: s for s in b["scenes"]}
    for s in a["scenes"]:
        t = sb.get(s["id"])
        if not t:
            continue
        for k, label in (("frames", "khung cắt"), ("image", "ảnh chọn"), ("clip", "clip chọn")):
            if s[k] != t[k]:
                msgs.append(f"Cảnh {s['n']:02d} {s['id']}: {label} {s[k]} -> {t[k]}")
        lost_i = {x[0] for x in s["images"]} - {x[0] for x in t["images"]}
        lost_c = {x[0] for x in s["clips"]} - {x[0] for x in t["clips"]}
        if lost_i or lost_c:
            msgs.append(f"Cảnh {s['n']:02d}: MẤT lịch sử ảnh {sorted(lost_i)} clip {sorted(lost_c)}")
        new_i = {x[0] for x in t["images"]} - {x[0] for x in s["images"]}
        new_c = {x[0] for x in t["clips"]} - {x[0] for x in s["clips"]}
        if new_i or new_c:
            msgs.append(f"Cảnh {s['n']:02d}: thêm phiên bản ảnh {len(new_i)} / clip {len(new_c)} (lịch sử cũ giữ nguyên)")
    return msgs


def main() -> None:
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("snapshot")
    s.add_argument("--db", required=True, type=Path)
    s.add_argument("--data", required=True, type=Path)
    s.add_argument("--project", required=True)
    d = sub.add_parser("diff")
    d.add_argument("a", type=Path)
    d.add_argument("b", type=Path)
    a = ap.parse_args()
    if a.cmd == "snapshot":
        json.dump(snapshot(a.db, a.data, a.project), sys.stdout, ensure_ascii=False, indent=1)
    else:
        m = diff(json.loads(a.a.read_text()), json.loads(a.b.read_text()))
        print("\n".join(m) if m else "GIỐNG HỆT: ID cảnh, khung cắt, ảnh/clip chọn, lịch sử, nhạc gốc")


if __name__ == "__main__":
    main()

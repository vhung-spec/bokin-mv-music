"""Đóng gói / nhập dự án (.bokin.zip) để chuyển giữa các máy.

Gói gồm project.json (mọi bản ghi của dự án: cảnh, ảnh, clip, tham chiếu, bản xuất, tác vụ)
và thư mục media (nhạc, ảnh, clip, ảnh tham chiếu, MP4 đã xuất). Bỏ qua cache render.
ID giữ nguyên nên ảnh/clip đã duyệt, phiên bản cũ và lịch sử tạo đều còn nguyên khi mở lại.
"""
from __future__ import annotations

import json
import zipfile
from pathlib import Path

from . import storage
from .db import get_db, now

TABLES = ("scenes", "images", "clips", "refs", "exports", "jobs", "comments", "reviews", "assignments",
          "cost_entries")
FORMAT = "bokin-project-v1"


def export_bundle(pid: str, out: Path, include_exports: str = "latest") -> Path:
    db = get_db()
    p = db.get("projects", pid)
    if not p:
        raise KeyError(pid)
    data = {"format": FORMAT, "created_at": now(), "project": p,
            **{t: db.all(t, "project_id=?", (pid,)) for t in TABLES}}
    pdir = storage.data_dir() / "projects" / pid
    keep_exports: set[str] = set()
    if include_exports in ("latest", "final"):
        for kind in (("final",) if include_exports == "final" else ("final", "draft", "premiere")):
            e = next((x for x in sorted(data["exports"], key=lambda x: x["created_at"], reverse=True) if x["kind"] == kind), None)
            if e and e.get("path"):
                keep_exports.add(Path(e["path"]).name)
        data["exports"] = [e for e in data["exports"] if e.get("path") and Path(e["path"]).name in keep_exports]
    out.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(out, "w", zipfile.ZIP_STORED) as z:
        z.writestr("project.json", json.dumps(data, ensure_ascii=False, indent=1))
        for f in sorted(pdir.rglob("*")):
            if not f.is_file():
                continue
            rel = f.relative_to(pdir)
            if rel.parts[0] == "cache" or f.name.endswith(".part.mp4"):
                continue
            if rel.parts[0] == "exports":
                if include_exports == "none":
                    continue
                if include_exports in ("latest", "final") and f.name not in keep_exports:
                    continue
            z.write(f, f"media/{rel.as_posix()}")
    return out


def import_bundle(zpath: Path) -> str:
    db = get_db()
    try:
        z = zipfile.ZipFile(zpath)
    except zipfile.BadZipFile as e:
        raise ValueError("Tệp không phải gói .bokin.zip hợp lệ") from e
    with z:
        data = json.loads(z.read("project.json"))
        if data.get("format") != FORMAT:
            raise ValueError("Không phải gói dự án BOKIN MV Studio")
        pid = data["project"]["id"]
        if db.get("projects", pid) and not db.get("projects", pid).get("archived"):
            raise ValueError("Dự án này đã có trên máy (cùng ID). Hãy xóa bản cũ trước khi nhập lại.")
        pdir = storage.project_dir(pid)
        for name in z.namelist():
            if not name.startswith("media/") or name.endswith("/"):
                continue
            rel = Path(name[len("media/"):])
            if ".." in rel.parts:
                continue
            dest = pdir / rel
            dest.parent.mkdir(parents=True, exist_ok=True)
            with z.open(name) as src, open(dest, "wb") as out:
                out.write(src.read())
    with db.transaction():
        db.conn.execute("DELETE FROM projects WHERE id=?", (pid,))
        for t in TABLES:
            db.conn.execute(f"DELETE FROM {t} WHERE project_id=?", (pid,))
    proj = dict(data["project"])
    proj["archived"] = 0
    db.insert("projects", proj)
    for t in TABLES:
        for row in data.get(t, []):
            if t == "jobs" and row["status"] not in ("succeeded", "failed", "cancelled"):
                row["status"] = "failed"
                row["message"] = "Tác vụ dang dở khi đóng gói — không tiếp tục trên máy mới"
            db.insert(t, row)
    return pid

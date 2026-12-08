"""Ảnh bìa YouTube: ảnh nền + thiết kế (JSON của bộ vẽ trên trình duyệt) + các bản xuất JPG.

Máy chủ không vẽ chữ: trình duyệt vẽ và xuất JPG, máy chủ chỉ lưu ảnh nền, thiết kế, các phiên bản xuất, tìm mặt ca sĩ
(gợi ý đặt chữ bên nào, cảnh báo chữ đè mặt), giữ danh mục chữ (bài hát / ca sĩ / nhạc sĩ) và logo kênh.

Dữ liệu (đường dẫn tương đối so với data_dir, sao lưu cùng thư mục dữ liệu):
    thumbnails/<id>/background.jpg   ảnh nền đã chuẩn hóa (xoay theo EXIF, RGB, rộng ≤ 3840)
    thumbnails/<id>/v<n>.jpg         các bản xuất (không bao giờ ghi đè)
    brand/logo.png                   logo kênh (RGBA, cạnh dài ≤ 1024)
    thumbnail_catalog.json           danh mục do quản trị sửa (không có thì dùng defaults/thumbnail_catalog.json)
"""
from __future__ import annotations

import io
import json
import logging
import os
import re
import shutil
import tempfile
import threading
import unicodedata
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlparse

from PIL import Image, ImageOps

from . import service as S
from . import storage
from .db import get_db, new_id, now

log = logging.getLogger("bokin.thumbnails")

SCHEMA = """
CREATE TABLE IF NOT EXISTS thumbnails (
  id TEXT PRIMARY KEY,
  name TEXT NOT NULL,
  project_id TEXT,
  scene_id TEXT,
  background TEXT,
  bg_width INTEGER,
  bg_height INTEGER,
  faces TEXT NOT NULL DEFAULT '[]',
  design TEXT,
  hints TEXT NOT NULL DEFAULT '{}',
  versions TEXT NOT NULL DEFAULT '[]',
  youtube TEXT NOT NULL DEFAULT '[]',
  ai TEXT NOT NULL DEFAULT '{}',
  rev INTEGER NOT NULL DEFAULT 0,
  deleted INTEGER NOT NULL DEFAULT 0,
  created_by TEXT,
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_thumbnails_project ON thumbnails(project_id, deleted, updated_at);
"""

MIN_W, MIN_H = 640, 360            # YouTube: rộng ≥ 640
MAX_BG_WIDTH = 3840                # ảnh nền rộng hơn thì thu nhỏ (giữ tỉ lệ)
MAX_EXPORT_BYTES = 2 * 1024 * 1024  # YouTube nhận ≤ 2 MB với mọi cách tải lên
MAX_DESIGN_BYTES = 300 * 1024
LOGO_MAX_SIDE = 1024
DEFAULT_NAME = "Ảnh bìa mới"
DEFAULT_CATALOG = Path(__file__).parent / "defaults" / "thumbnail_catalog.json"
YT_ID = re.compile(r"^[A-Za-z0-9_-]{11}$")


def ensure_schema() -> None:
    db = get_db()
    with db.lock:
        db.conn.executescript(SCHEMA)
        cols = {r[1] for r in db.conn.execute("PRAGMA table_info(thumbnails)")}
        if "ai" not in cols:  # dữ liệu tạo trước khi có "Claude đề xuất"
            db.conn.execute("ALTER TABLE thumbnails ADD COLUMN ai TEXT NOT NULL DEFAULT '{}'")
            db.conn.commit()


def thumbs_dir(tid: str) -> Path:
    d = storage.data_dir() / "thumbnails" / tid
    d.mkdir(parents=True, exist_ok=True)
    return d


def _mtime_tag(p: Path) -> str:
    try:
        return str(p.stat().st_mtime_ns // 1_000_000)
    except OSError:
        return "0"


def _clean(s: Any, maxlen: int = 200) -> str:
    """Chuỗi người dùng gõ: chuẩn hóa NFC (bộ gõ macOS hay ra NFD), gộp khoảng trắng."""
    if not isinstance(s, str):
        return ""
    return re.sub(r"\s+", " ", unicodedata.normalize("NFC", s)).strip()[:maxlen]


# =================================================================== ảnh nền

def normalize_background(data: bytes, dst: Path) -> tuple[int, int]:
    """Kiểm tra + chuẩn hóa ảnh nền: xoay theo EXIF, RGB (nền trong suốt -> đen), rộng ≤ 3840, JPEG chất lượng 95."""
    try:
        with Image.open(io.BytesIO(data)) as src:
            if src.format not in ("JPEG", "PNG", "WEBP", "MPO"):
                raise S.BadRequest("Ảnh nền phải là JPG, PNG hoặc WebP")
            im = ImageOps.exif_transpose(src)
            im.load()
    except S.BadRequest:
        raise
    except Image.DecompressionBombError as e:
        raise S.BadRequest("Ảnh quá lớn (quá nhiều điểm ảnh)") from e
    except Exception as e:  # noqa: BLE001
        raise S.BadRequest("Tệp không phải ảnh hợp lệ (cần JPG, PNG hoặc WebP)") from e
    w, h = im.size
    if w < MIN_W or h < MIN_H:
        raise S.BadRequest(f"Ảnh nền quá nhỏ (tối thiểu {MIN_W}×{MIN_H})")
    if im.mode in ("RGBA", "LA", "PA") or (im.mode == "P" and "transparency" in im.info):
        rgba = im.convert("RGBA")
        im = Image.new("RGB", rgba.size, (0, 0, 0))
        im.paste(rgba, mask=rgba.getchannel("A"))
    elif im.mode != "RGB":
        im = im.convert("RGB")
    if w > MAX_BG_WIDTH:
        im = im.resize((MAX_BG_WIDTH, max(1, round(h * MAX_BG_WIDTH / w))), Image.LANCZOS)
    dst.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=dst.parent, suffix=".jpg")
    os.close(fd)
    try:
        im.save(tmp, "JPEG", quality=95)
        os.replace(tmp, dst)
    finally:
        Path(tmp).unlink(missing_ok=True)
    return im.size


# =================================================================== tìm mặt (OpenCV Haar, có sẵn trong opencv-python-headless)

DETECT_WIDTH = 960      # tìm trên bản xám thu nhỏ: đủ chính xác cho ảnh bìa, ~0,3 giây
MAX_FACES = 5
MIN_HITS = 8            # tổng số lần phát hiện chồng nhau (neighbors) tối thiểu của một cụm
STRONG_HITS = 25        # cụm yếu hơn mức này phải có màu da ở giữa khung (loại micro, hoa, chữ ánh kim)
_CASCADES: dict[str, Any] = {}
_CV_LOCK = threading.Lock()  # CascadeClassifier dùng chung không an toàn khi nhiều luồng gọi cùng lúc


def _cascade(name: str):
    import cv2
    c = _CASCADES.get(name)
    if c is None:
        c = cv2.CascadeClassifier(str(Path(cv2.data.haarcascades) / name))
        if c.empty():
            raise RuntimeError(f"Không nạp được {name}")
        _CASCADES[name] = c
    return c


def _hits(cc, gray, min_side: int, mirror_w: int = 0) -> list[tuple[tuple[int, int, int, int], int]]:
    boxes, counts = cc.detectMultiScale2(gray, scaleFactor=1.1, minNeighbors=5, minSize=(min_side, min_side))
    out = []
    for (x, y, w, h), k in zip(boxes, counts):
        if mirror_w:
            x = mirror_w - x - w
        out.append(((int(x), int(y), int(w), int(h)), int(k)))
    return out


def _rotated_hits(cc, gray, min_side: int, angle: float):
    """Mặt nghiêng đầu nhiều (hay gặp ở ảnh bìa): xoay ảnh rồi tìm, đổi tâm khung về ảnh gốc."""
    import cv2
    H, W = gray.shape
    M = cv2.getRotationMatrix2D((W / 2, H / 2), angle, 1.0)
    rot = cv2.warpAffine(gray, M, (W, H), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
    Mi = cv2.invertAffineTransform(M)
    out = []
    for (x, y, w, h), k in _hits(cc, rot, min_side):
        cx, cy = x + w / 2, y + h / 2
        ox = Mi[0, 0] * cx + Mi[0, 1] * cy + Mi[0, 2]
        oy = Mi[1, 0] * cx + Mi[1, 1] * cy + Mi[1, 2]
        out.append(((int(ox - w / 2), int(oy - h / 2), w, h), k))
    return out


def _overlap(a, b) -> tuple[float, float]:
    """(IoU, phần giao / diện tích khung nhỏ hơn)."""
    ax, ay, aw, ah = a
    bx, by, bw, bh = b
    iw = max(0, min(ax + aw, bx + bw) - max(ax, bx))
    ih = max(0, min(ay + ah, by + bh) - max(ay, by))
    inter = iw * ih
    if not inter:
        return 0.0, 0.0
    return inter / (aw * ah + bw * bh - inter), inter / min(aw * ah, bw * bh)


def _merge(cands) -> list[tuple[tuple[float, float, float, float], int]]:
    """Gộp khung chồng nhau (IoU > 0,3 hoặc khung nhỏ nằm gần trọn trong khung lớn). Khung đại diện = trung bình
    các khung thành viên theo trọng số số lần phát hiện; điểm tin cậy = tổng số lần phát hiện."""
    clusters: list[dict] = []
    for box, k in sorted(cands, key=lambda c: -c[1]):
        for c in clusters:
            iou, cover = _overlap(box, c["box"])
            if iou > 0.3 or cover > 0.6:
                c["members"].append((box, k))
                tot = sum(m[1] for m in c["members"])
                c["box"] = tuple(sum(m[0][i] * m[1] for m in c["members"]) / tot for i in range(4))
                break
        else:
            clusters.append({"box": tuple(float(v) for v in box), "members": [(box, k)]})
    return [(c["box"], sum(m[1] for m in c["members"])) for c in clusters]


def _skin_ratio(rgb, box) -> float:
    import cv2
    x, y, w, h = (int(round(v)) for v in box)
    H, W = rgb.shape[:2]
    x0, y0 = max(0, x + w // 4), max(0, y + h // 4)
    x1, y1 = min(W, x + 3 * w // 4), min(H, y + 3 * h // 4)
    if x1 <= x0 or y1 <= y0:
        return 0.0
    ycc = cv2.cvtColor(rgb[y0:y1, x0:x1], cv2.COLOR_RGB2YCrCb)
    cr, cb = ycc[..., 1], ycc[..., 2]
    return float(((cr >= 133) & (cr <= 180) & (cb >= 70) & (cb <= 135)).mean())


def detect_faces(path: Path | str) -> list[dict]:
    """Khung mặt chuẩn hóa 0..1 theo kích thước ảnh, lớn nhất trước, tối đa 5. Không bao giờ ném lỗi (lỗi -> [])."""
    try:
        return _detect_faces(Path(path))
    except Exception:  # noqa: BLE001
        log.warning("Không tìm được mặt trong %s", path, exc_info=True)
        return []


def _detect_faces(path: Path) -> list[dict]:
    import cv2
    import numpy as np
    with Image.open(path) as src:
        im = ImageOps.exif_transpose(src).convert("RGB")
    if im.width > DETECT_WIDTH:
        im = im.resize((DETECT_WIDTH, max(1, round(im.height * DETECT_WIDTH / im.width))), Image.BILINEAR, reducing_gap=2.0)
    rgb = np.asarray(im)
    H, W = rgb.shape[:2]
    gray = cv2.equalizeHist(cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY))
    min_side = max(24, int(H * 0.10))
    with _CV_LOCK:
        front = _cascade("haarcascade_frontalface_default.xml")
        prof = _cascade("haarcascade_profileface.xml")
        cands = _hits(front, gray, min_side) + _hits(prof, gray, min_side) \
            + _hits(prof, cv2.flip(gray, 1), min_side, mirror_w=W)
        if not cands:
            for angle in (-25, 25):
                cands += _rotated_hits(front, gray, min_side, angle)
    is_gray = float(cv2.cvtColor(rgb, cv2.COLOR_RGB2HSV)[..., 1].mean()) < 20  # ảnh đen trắng: bỏ kiểm tra màu da
    kept = [(b, k) for b, k in _merge(cands)
            if k >= MIN_HITS and (k >= STRONG_HITS or is_gray or _skin_ratio(rgb, b) >= 0.3)]
    if kept:  # mặt nhỏ hơn 1/3 mặt lớn nhất (thường là micro, hoa, người rất xa) không ảnh hưởng bố cục chữ
        top = max(b[3] for b, _ in kept)
        kept = [(b, k) for b, k in kept if b[3] * 3 >= top]
    if len(kept) > 1:  # cụm yếu ở 40 % dưới ảnh khi đã có mặt khác: thường là tay cầm micro, hoa cài áo
        kept.sort(key=lambda o: o[0][2] * o[0][3], reverse=True)
        kept = [(b, k) for b, k in kept if k >= STRONG_HITS or b[1] + b[3] / 2 <= 0.6 * H] or kept[:1]
    kept.sort(key=lambda o: o[0][2] * o[0][3], reverse=True)
    out = []
    for (x, y, w, h), k in kept[:MAX_FACES]:
        x0, y0 = max(0.0, x / W), max(0.0, y / H)
        x1, y1 = min(1.0, (x + w) / W), min(1.0, (y + h) / H)
        out.append({"x": round(x0, 4), "y": round(y0, 4), "w": round(x1 - x0, 4), "h": round(y1 - y0, 4),
                    "score": round(min(1.0, k / 40), 2)})
    return out


# =================================================================== bản ghi

def _public_version(tid: str, v: dict) -> dict:
    return {"n": v["n"], "url": storage.media_url(v["path"]),
            "download_url": f"/api/thumbnails/{tid}/versions/{v['n']}/download", "filename": v["filename"],
            "width": v.get("width"), "height": v.get("height"), "bytes": v.get("bytes"),
            "created_at": v.get("created_at"), "created_by": v.get("created_by")}


def _bg_url(t: dict) -> str | None:
    if not t.get("background"):
        return None
    return f"{storage.media_url(t['background'])}?v={_mtime_tag(storage.abs_path(t['background']))}"


def record(t: dict) -> dict:
    return {
        "id": t["id"], "name": t["name"], "project_id": t.get("project_id"), "scene_id": t.get("scene_id"),
        "background": {"url": _bg_url(t), "width": t.get("bg_width"), "height": t.get("bg_height")}
        if t.get("background") else None,
        "faces": t.get("faces") or [], "design": t.get("design"), "hints": t.get("hints") or {},
        "rev": t.get("rev") or 0,
        "versions": [_public_version(t["id"], v) for v in (t.get("versions") or [])],
        "youtube": t.get("youtube") or [],
        "ai": t.get("ai") or {},
        "created_at": t["created_at"], "updated_at": t["updated_at"], "created_by": t.get("created_by"),
    }


def get_row(tid: str) -> dict:
    t = get_db().get("thumbnails", tid)
    if not t or t.get("deleted"):
        raise S.NotFound("Không có ảnh bìa này")
    return t


def list_items(project_id: str | None = None) -> list[dict]:
    where, params = "deleted=0", []
    if project_id:
        where += " AND project_id=?"
        params.append(project_id)
    out = []
    for t in get_db().all("thumbnails", where, params, order="updated_at DESC"):
        vs = t.get("versions") or []
        out.append({"id": t["id"], "name": t["name"], "project_id": t.get("project_id"), "background_url": _bg_url(t),
                    "latest_url": storage.media_url(vs[-1]["path"]) if vs else None, "versions": len(vs),
                    "updated_at": t["updated_at"], "created_by": t.get("created_by")})
    return out


def project_hints(p: dict) -> dict:
    """Gợi ý điền sẵn: tên bài = tên dự án, ca sĩ (chế độ một ca sĩ), nhạc sĩ (brief.composer nếu có)."""
    hints = {"title": _clean(p.get("name"))}
    singer = _clean(S.singer_info(p).get("name"))
    if singer:
        hints["singer"] = singer
    composer = _clean((p.get("brief") or {}).get("composer"))
    if composer:
        hints["composer"] = composer
    return {k: v for k, v in hints.items() if v}


def check_design(design: Any) -> Any:
    if design is None:
        return None
    if not isinstance(design, dict):
        raise S.BadRequest("Thiết kế phải là một đối tượng JSON")
    if len(json.dumps(design, ensure_ascii=False).encode("utf-8")) > MAX_DESIGN_BYTES:
        raise S.BadRequest(f"Thiết kế quá lớn (tối đa {MAX_DESIGN_BYTES // 1024} KB)")
    return design


def _name_from_file(filename: str | None) -> str:
    stem = Path(filename or "").stem
    pretty = _clean(re.sub(r"[_\-.]+", " ", stem), 120)
    if not pretty or pretty.casefold() in ("image", "blob", "untitled", "clipboard", "screenshot", "background",
                                           "anh", "ảnh", "anh nen", "ảnh nền", "nen", "nền"):  # tên dán / mặc định
        return DEFAULT_NAME
    return pretty[:1].upper() + pretty[1:]


def _insert(tid: str, name: str, project_id: str | None, scene_id: str | None, size: tuple[int, int],
            faces: list, hints: dict, design: Any, user: str | None) -> dict:
    t = now()
    get_db().insert("thumbnails", {
        "id": tid, "name": name, "project_id": project_id, "scene_id": scene_id,
        "background": storage.rel(thumbs_dir(tid) / "background.jpg"), "bg_width": size[0], "bg_height": size[1],
        "faces": faces, "design": design, "hints": hints, "versions": [], "youtube": [], "rev": 0, "deleted": 0,
        "created_by": user, "created_at": t, "updated_at": t})
    return get_row(tid)


def _new_from_bytes(data: bytes, name: str, project_id: str | None, scene_id: str | None, hints: dict,
                    user: str | None) -> dict:
    tid = new_id("thb")
    d = thumbs_dir(tid)
    try:
        size = normalize_background(data, d / "background.jpg")
    except Exception:
        shutil.rmtree(d, ignore_errors=True)
        raise
    return _insert(tid, name, project_id, scene_id, size, detect_faces(d / "background.jpg"), hints, None, user)


def create(data: bytes, filename: str | None, name: str | None, project_id: str | None, user: str | None) -> dict:
    hints: dict = {}
    if project_id:
        hints = project_hints(S.get_project(project_id))
    name = _clean(name) or _name_from_file(filename)
    return _new_from_bytes(data, name, project_id or None, None, hints, user)


def create_from_scene(project_id: str, scene_id: str | None, user: str | None) -> dict:
    p = S.get_project(project_id)
    scenes = S.alive_scenes(project_id)
    if scene_id:
        s = next((x for x in scenes if x["id"] == scene_id), None)
        if not s:
            raise S.NotFound("Không tìm thấy cảnh")
        if not s.get("approved_image_id"):
            raise S.BadRequest("Cảnh này chưa có ảnh đã duyệt")
    else:
        s = next((x for x in scenes if x.get("approved_image_id")), None)
        if not s:
            raise S.BadRequest("Dự án chưa có ảnh cảnh nào đã duyệt")
    im = get_db().get("images", s["approved_image_id"])
    src = storage.abs_path(im["path"]) if im else None
    if not src or not src.is_file():
        raise S.BadRequest("Không thấy tệp ảnh đã duyệt của cảnh")
    return _new_from_bytes(src.read_bytes(), _clean(p["name"]) or DEFAULT_NAME, project_id, s["id"], project_hints(p), user)


def update(tid: str, patch: dict) -> dict:
    """patch: name?, design? (có khóa design = ghi, kể cả null), base_rev? (khác rev hiện tại -> 409)."""
    db = get_db()
    with db.lock:
        t = get_row(tid)
        base = patch.get("base_rev")
        if base is not None and int(base) != int(t["rev"] or 0):
            raise S.Conflict("Ảnh bìa vừa được người khác sửa — tải lại để xem bản mới")
        vals: dict = {}
        if patch.get("name") is not None:
            name = _clean(patch["name"])
            if not name:
                raise S.BadRequest("Tên ảnh bìa không được để trống")
            vals["name"] = name
        if "design" in patch:
            vals["design"] = check_design(patch["design"])  # None -> NULL (xóa thiết kế)
        vals.update(rev=(t["rev"] or 0) + 1, updated_at=now())
        db.update("thumbnails", tid, vals)
        return get_row(tid)


def replace_background(tid: str, data: bytes) -> dict:
    get_row(tid)
    d = thumbs_dir(tid)
    staging = d / f"background.{new_id('new')}.jpg"  # tên riêng: hai lần đổi nền cùng lúc không giẫm nhau
    try:
        size = normalize_background(data, staging)
        faces = detect_faces(staging)
        db = get_db()
        with db.lock:
            t = get_row(tid)
            os.replace(staging, d / "background.jpg")
            db.update("thumbnails", tid, {"background": storage.rel(d / "background.jpg"), "bg_width": size[0],
                                          "bg_height": size[1], "faces": faces, "rev": (t["rev"] or 0) + 1,
                                          "updated_at": now()})
    finally:
        staging.unlink(missing_ok=True)
    return get_row(tid)


def check_export(data: bytes) -> tuple[int, int]:
    """Ảnh trình duyệt xuất: JPEG, rộng ≥ 640, 16:9 (sai số 1 %). Giới hạn 2 MB kiểm ở lúc nhận tệp."""
    try:
        with Image.open(io.BytesIO(data)) as im:
            fmt, size = im.format, im.size
            im.verify()
    except Exception as e:  # noqa: BLE001
        raise S.BadRequest("Ảnh xuất không đọc được (cần tệp JPG)") from e
    if fmt != "JPEG":
        raise S.BadRequest("Ảnh xuất phải là JPG")
    w, h = size
    if w < MIN_W:
        raise S.BadRequest(f"Ảnh xuất phải rộng tối thiểu {MIN_W} px")
    if not h or abs(w / h - 16 / 9) > 0.01 * 16 / 9:
        raise S.BadRequest("Ảnh xuất phải đúng tỉ lệ 16:9")
    return w, h


def add_version(tid: str, data: bytes, design: Any, user: str | None, has_design: bool) -> tuple[dict, dict]:
    w, h = check_export(data)
    if has_design:
        check_design(design)
    db = get_db()
    with db.lock:
        t = get_row(tid)
        versions = list(t.get("versions") or [])
        d = thumbs_dir(tid)
        n = max([v["n"] for v in versions] or [0]) + 1
        while (d / f"v{n}.jpg").exists():  # tệp sót lại (lần trước lỗi giữa chừng): không ghi đè
            n += 1
        out = d / f"v{n}.jpg"
        out.write_bytes(data)
        v = {"n": n, "path": storage.rel(out), "filename": f"{storage.slugify(t['name'])}_bia_v{n}.jpg",
             "width": w, "height": h, "bytes": len(data), "created_at": now(), "created_by": user}
        if has_design and design is not None:
            v["design"] = design
        versions.append(v)
        vals: dict = {"versions": versions, "rev": (t["rev"] or 0) + 1, "updated_at": now()}
        if has_design and design is not None:
            vals["design"] = design
        db.update("thumbnails", tid, vals)
        return _public_version(tid, v), get_row(tid)


def version_file(tid: str, n: int) -> tuple[Path, str]:
    t = get_row(tid)
    v = next((x for x in t.get("versions") or [] if x["n"] == n), None)
    p = storage.abs_path(v["path"]) if v else None
    if not p or not p.is_file():
        raise S.NotFound(f"Không có phiên bản v{n}")
    return p, v["filename"]


def duplicate(tid: str, name: str | None, user: str | None) -> dict:
    t = get_row(tid)
    nid = new_id("thb")
    d = thumbs_dir(nid)
    src = storage.abs_path(t["background"])
    if not src or not src.is_file():
        shutil.rmtree(d, ignore_errors=True)
        raise S.BadRequest("Ảnh bìa gốc thiếu tệp ảnh nền")
    shutil.copy2(src, d / "background.jpg")
    return _insert(nid, _clean(name) or f"{t['name']} (bản 2)", t.get("project_id"), t.get("scene_id"),
                   (t["bg_width"], t["bg_height"]), t.get("faces") or [], t.get("hints") or {}, t.get("design"), user)


def delete(tid: str) -> None:
    get_row(tid)
    get_db().update("thumbnails", tid, {"deleted": 1, "updated_at": now()})


# =================================================================== đặt ảnh bìa cho video YouTube có sẵn

def parse_video_id(text: str) -> str | None:
    """Mã 11 ký tự, hoặc link watch?v=, youtu.be/, /shorts/, /live/, /embed/, m.youtube.com, studio.youtube.com/video/."""
    s = (text or "").strip()
    if YT_ID.match(s):
        return s
    try:
        u = urlparse(s if "://" in s else "https://" + s)
    except ValueError:
        return None
    host = (u.hostname or "").lower()
    parts = [x for x in u.path.split("/") if x]
    cand = None
    if host in ("youtu.be", "www.youtu.be"):
        cand = parts[0] if parts else None
    elif host == "youtube.com" or host.endswith(".youtube.com") or host.endswith("youtube-nocookie.com"):
        v = parse_qs(u.query).get("v")
        if v:
            cand = v[0]
        elif len(parts) >= 2 and parts[0] in ("shorts", "live", "embed", "v", "e", "video"):
            cand = parts[1]
    return cand if cand and YT_ID.match(cand) else None


def set_youtube_thumbnail(tid: str, video: str, version: int | None, user: str | None) -> dict:
    import httpx

    from . import youtube
    vid = parse_video_id(video)
    if not vid:
        raise S.BadRequest("Không đọc được mã video YouTube")
    t = get_row(tid)
    versions = t.get("versions") or []
    if not versions:
        raise S.BadRequest("Chưa xuất ảnh bìa nào")
    v = versions[-1] if version is None else next((x for x in versions if x["n"] == version), None)
    if not v:
        raise S.BadRequest(f"Không có phiên bản v{version}")
    path = storage.abs_path(v["path"])
    if not path or not path.is_file():
        raise S.BadRequest(f"Thiếu tệp ảnh của phiên bản v{v['n']}")
    ok, msg = youtube.status()
    if not ok:
        raise S.BadRequest(msg)
    c = youtube.cfg()
    tok = youtube.access_token()  # ProviderError -> 400 (bộ xử lý lỗi chung trong main.py)
    try:
        r = httpx.post(f"{c['upload_base']}/youtube/v3/thumbnails/set", params={"videoId": vid},
                       headers={"Authorization": f"Bearer {tok}", "Content-Type": "image/jpeg"},
                       content=path.read_bytes(), timeout=120)
    except httpx.HTTPError as e:
        raise S.BadRequest(f"Không kết nối được YouTube: {e}") from e
    if r.status_code >= 300:
        short = r.text[:200]
        try:
            short = (r.json().get("error") or {}).get("message") or short
        except Exception:  # noqa: BLE001
            pass
        raise S.BadRequest(f"YouTube từ chối ({r.status_code}): {short}")
    db = get_db()
    with db.lock:
        t = get_row(tid)
        hist = list(t.get("youtube") or []) + [{"video_id": vid, "version": v["n"], "at": now(), "by": user}]
        db.update("thumbnails", tid, {"youtube": hist, "updated_at": now()})
    return {"ok": True, "video_id": vid, "message": f"Đã đặt ảnh bìa cho video {vid}", "thumbnail": record(get_row(tid))}


# =================================================================== danh mục chữ (bài hát / ca sĩ / nhạc sĩ)

def _catalog_file() -> Path:
    return storage.data_dir() / "thumbnail_catalog.json"


def get_catalog() -> dict:
    for p in (_catalog_file(), DEFAULT_CATALOG):
        if p.is_file():
            try:
                return clean_catalog(json.loads(p.read_text(encoding="utf-8")))
            except (ValueError, OSError, S.BadRequest):
                log.warning("Danh mục ảnh bìa %s lỗi, bỏ qua", p, exc_info=True)
    return {"songs": [], "singers": [], "composers": []}


def _str_list(raw: Any, field: str, limit: int) -> list[str]:
    if raw is None:
        return []
    if not isinstance(raw, list) or not all(isinstance(x, str) for x in raw):
        raise S.BadRequest(f"Danh mục: '{field}' phải là danh sách chữ")
    out, seen = [], set()
    for x in raw:
        s = _clean(x)
        if s and s.casefold() not in seen:
            seen.add(s.casefold())
            out.append(s)
    if len(out) > limit:
        raise S.BadRequest(f"Danh mục: '{field}' tối đa {limit} mục")
    return out


def clean_catalog(raw: Any) -> dict:
    """Kiểm tra + chuẩn hóa: bỏ dòng trống, gộp trùng (không phân biệt hoa thường), cắt khoảng trắng."""
    if not isinstance(raw, dict):
        raise S.BadRequest("Danh mục phải là một đối tượng JSON")
    songs_raw = raw.get("songs") or []
    if not isinstance(songs_raw, list):
        raise S.BadRequest("Danh mục: 'songs' phải là danh sách {title, composer}")
    songs, seen = [], set()
    for x in songs_raw:
        if isinstance(x, str):
            x = {"title": x}
        if not isinstance(x, dict) or not isinstance(x.get("title", ""), str) \
                or not isinstance(x.get("composer") or "", str):
            raise S.BadRequest("Danh mục: mỗi bài hát phải có dạng {title, composer}")
        title, composer = _clean(x.get("title")), _clean(x.get("composer") or "")
        key = (title.casefold(), composer.casefold())
        if title and key not in seen:
            seen.add(key)
            songs.append({"title": title, "composer": composer})
    if len(songs) > 5000:
        raise S.BadRequest("Danh mục: tối đa 5000 bài hát")
    return {"songs": songs, "singers": _str_list(raw.get("singers"), "singers", 1000),
            "composers": _str_list(raw.get("composers"), "composers", 1000)}


def save_catalog(raw: Any) -> dict:
    cat = clean_catalog(raw)
    p = _catalog_file()
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(cat, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp, p)
    return cat


# =================================================================== logo kênh

def _logo_file() -> Path:
    return storage.data_dir() / "brand" / "logo.png"


def brand() -> dict:
    p = _logo_file()
    return {"logo_url": f"{storage.media_url('brand/logo.png')}?v={_mtime_tag(p)}" if p.is_file() else None}


def save_logo(data: bytes) -> dict:
    try:
        with Image.open(io.BytesIO(data)) as src:
            if src.format not in ("PNG", "WEBP", "JPEG", "MPO"):
                raise S.BadRequest("Logo phải là PNG, WebP hoặc JPG (nên dùng PNG nền trong suốt)")
            im = ImageOps.exif_transpose(src).convert("RGBA")
    except S.BadRequest:
        raise
    except Exception as e:  # noqa: BLE001
        raise S.BadRequest("Tệp logo không phải ảnh hợp lệ") from e
    im.thumbnail((LOGO_MAX_SIDE, LOGO_MAX_SIDE), Image.LANCZOS)
    p = _logo_file()
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(".tmp.png")
    im.save(tmp, "PNG", optimize=True)
    os.replace(tmp, p)
    return brand()


def delete_logo() -> dict:
    _logo_file().unlink(missing_ok=True)
    return brand()

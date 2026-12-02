"""Thư viện dùng lại giữa các dự án: nhân vật, bối cảnh, đạo cụ (kèm ảnh tham chiếu) và phong cách mẫu."""
from __future__ import annotations

import json
import shutil
from pathlib import Path

from . import storage
from .db import get_db, new_id, now

SCHEMA = """
CREATE TABLE IF NOT EXISTS library (
  id TEXT PRIMARY KEY, kind TEXT NOT NULL, name TEXT NOT NULL,
  data TEXT NOT NULL DEFAULT '{}', refs TEXT NOT NULL DEFAULT '[]', created_at TEXT NOT NULL
);
"""

KIND_BIBLE = {"character": "characters", "location": "locations", "prop": "props"}

STYLE_PRESETS = [
    {"id": "bolero_hoai_co", "name": "Bolero hoài cổ",
     "visual_style": "Phim nhựa hoài cổ, hạt nhiễu nhẹ, màu ấm",
     "palette": "nâu sepia, vàng nắng chiều, xanh lá úa; đen sâu", "lighting": "nắng xiên chiều, đèn dầu, ánh lửa bếp",
     "camera_style": "máy quay chậm, nhiều cảnh tĩnh, cận chi tiết đồ vật cũ",
     "consistency_rules": ["Không dùng đồ vật hiện đại (điện thoại, xe đời mới)", "Màu ấm thống nhất toàn MV"]},
    {"id": "que_huong_mien_tay", "name": "Quê hương miền Tây",
     "visual_style": "Điện ảnh chân thực, màu xanh tươi, nhiều nắng",
     "palette": "xanh dừa nước, nâu phù sa, vàng lúa chín", "lighting": "nắng sớm và hoàng hôn trên sông",
     "camera_style": "toàn cảnh sông nước, flycam nhẹ, lia theo xuồng",
     "consistency_rules": ["Nhà gỗ/nhà lá ven kênh, xuồng ba lá, áo bà ba", "Không có kiến trúc miền Bắc"]},
    {"id": "ballad_thanh_thi", "name": "Ballad thành thị",
     "visual_style": "Tông lạnh, đèn đường, mưa đêm",
     "palette": "xanh lam đêm, cam đèn đường, phản chiếu neon", "lighting": "đèn đường, đèn xe, cửa kính mưa",
     "camera_style": "cầm tay nhẹ, xóa phông, cận mặt nhiều",
     "consistency_rules": ["Bối cảnh đô thị Việt Nam hiện đại", "Mưa và mặt đường ướt nhất quán"]},
    {"id": "phong_canh_ha_noi_thu", "name": "Phong cảnh Hà Nội mùa thu",
     "visual_style": "Màu nước nhẹ, sương sớm",
     "palette": "vàng lá sấu, xám tường cũ, xanh hồ", "lighting": "sương sớm, nắng nhạt",
     "camera_style": "toàn cảnh tĩnh, lia chậm phố cổ, hồ Gươm",
     "consistency_rules": ["Kiến trúc phố cổ Hà Nội", "Không xuất hiện biển hiệu tiếng nước ngoài"]},
]


def ensure_schema():
    db = get_db()
    with db.lock:
        db.conn.executescript(SCHEMA)
    from .db import JSON_COLS
    JSON_COLS["library"] = {"data", "refs"}


def lib_dir() -> Path:
    d = storage.data_dir() / "library"
    d.mkdir(parents=True, exist_ok=True)
    return d


def list_items() -> list[dict]:
    ensure_schema()
    out = []
    for it in get_db().all("library", order="created_at DESC"):
        it["ref_urls"] = [storage.media_url(r) for r in it.get("refs") or []]
        out.append(it)
    return out


def save_entity(pid: str, kind: str, key: str) -> dict:
    """Lưu một nhân vật/bối cảnh/đạo cụ của dự án (kèm ảnh tham chiếu) vào thư viện."""
    from . import service as S
    ensure_schema()
    p = S.get_project(pid)
    if kind not in KIND_BIBLE:
        raise S.BadRequest("Loại không hợp lệ")
    ent = next((e for e in (p["bible"] or {}).get(KIND_BIBLE[kind], []) if e.get("key") == key), None)
    if not ent:
        raise S.NotFound("Không thấy mục này trong hồ sơ hình ảnh")
    iid = new_id("lb")
    d = lib_dir() / iid
    d.mkdir(parents=True, exist_ok=True)
    refs = []
    for r in get_db().all("refs", "project_id=? AND entity_key=?", (pid, key)):
        src = storage.abs_path(r["path"])
        if src and src.exists():
            dest = d / src.name
            shutil.copy2(src, dest)
            refs.append(storage.rel(dest))
    get_db().insert("library", {"id": iid, "kind": kind, "name": ent.get("name") or key, "data": ent, "refs": refs,
                                "created_at": now()})
    return get_db().get("library", iid)


def use_item(pid: str, item_id: str) -> dict:
    """Thêm mục thư viện vào hồ sơ hình ảnh của dự án và chép ảnh tham chiếu."""
    from . import service as S
    ensure_schema()
    it = get_db().get("library", item_id)
    if not it:
        raise S.NotFound("Không thấy mục thư viện")
    p = S.get_project(pid)
    bible = dict(p["bible"] or {})
    lst = list(bible.get(KIND_BIBLE[it["kind"]], []))
    ent = dict(it["data"])
    keys = {e.get("key") for e in lst}
    base = ent.get("key") or storage.slugify(it["name"]).replace("-", "_")
    k, n = base, 2
    while k in keys:
        k, n = f"{base}_{n}", n + 1
    ent["key"] = k
    lst.append(ent)
    bible[KIND_BIBLE[it["kind"]]] = lst
    S.update_project(pid, {"bible": bible})
    import tempfile
    for r in it.get("refs") or []:
        src = storage.abs_path(r)
        if src and src.exists():
            tmp = Path(tempfile.mkdtemp()) / src.name
            shutil.copy2(src, tmp)
            S.add_ref(pid, tmp, src.name, it["kind"], k, f"Thư viện: {it['name']}")
    return S.get_project(pid)


def delete_item(item_id: str) -> None:
    ensure_schema()
    get_db().delete("library", item_id)
    shutil.rmtree(lib_dir() / item_id, ignore_errors=True)


def apply_style(pid: str, preset_id: str) -> dict:
    from . import service as S
    pr = next((x for x in STYLE_PRESETS if x["id"] == preset_id), None)
    if not pr:
        raise S.NotFound("Không có phong cách mẫu này")
    p = S.get_project(pid)
    bible = {**(p["bible"] or {}), **{k: pr[k] for k in ("palette", "lighting", "camera_style")}}
    rules = list(dict.fromkeys((bible.get("consistency_rules") or []) + pr["consistency_rules"]))
    bible["consistency_rules"] = rules
    return S.update_project(pid, {"bible": bible, "brief": {"visual_style": pr["visual_style"]}})
